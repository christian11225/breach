"""
Breach — main application.
FastAPI app serving the game frontend and JSON API.

Breach is a puzzle-combat game: the main loop is solving puzzles (Code Crack,
Grid Breach) instead of turn-based combat. Accounts are NOT open for
registration: the first admin is created from environment variables
(ADMIN_USERNAME / ADMIN_PASSWORD) on first start, and additional accounts can
only be created via one-time invite links generated on the /admin page.
"""

import copy
import os
import re
import secrets
import time
import logging
import threading
import random
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, Response, HTTPException, Depends
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import database as db
from . import auth as auth_mod
from . import totp as totp_mod
from . import emailer
from .game import state as st
from .game import engine, content
from .game.puzzles import get_puzzle

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("breach")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")

COOKIE_NAME = "breach_session"
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "1") == "1"

ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
PUBLIC_URL = os.environ.get("PUBLIC_URL", "").strip().rstrip("/")

MAX_TARGET_AHEAD = 5  # a target may be at most this many levels above the player

# Short-lived one-time tokens bridging step 1 (password + Turnstile) and step 2 (TOTP)
TOTP_PENDING_TTL = 120
_totp_pending_lock = threading.Lock()
_totp_pending: dict[str, tuple[int, float]] = {}


def _create_totp_pending(user_id: int) -> str:
    now = time.monotonic()
    tok = secrets.token_urlsafe(24)
    with _totp_pending_lock:
        expired = [k for k, (_, exp) in _totp_pending.items() if exp <= now]
        for k in expired:
            del _totp_pending[k]
        _totp_pending[tok] = (user_id, now + TOTP_PENDING_TTL)
    return tok


def _peek_totp_pending(tok: str) -> int | None:
    if not tok:
        return None
    now = time.monotonic()
    with _totp_pending_lock:
        entry = _totp_pending.get(tok)
        if not entry or entry[1] <= now:
            _totp_pending.pop(tok, None)
            return None
        return entry[0]


def _consume_totp_pending(tok: str):
    with _totp_pending_lock:
        _totp_pending.pop(tok, None)


# --- bootstrap ------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    db.purge_expired_sessions()
    if db.count_users() == 0:
        if ADMIN_USERNAME and ADMIN_PASSWORD:
            db.create_user(ADMIN_USERNAME, ADMIN_PASSWORD, is_admin=True)
            log.info("Created initial admin account '%s' from environment.", ADMIN_USERNAME)
        else:
            log.warning("No users and no ADMIN_USERNAME/ADMIN_PASSWORD set! "
                        "Set both env vars to create the first admin account.")
    yield


app = FastAPI(title="Breach", lifespan=lifespan)


@app.middleware("http")
async def no_cache_static(request: Request, call_next):
    """Prevent browsers from serving stale JS/CSS/HTML after a deploy."""
    response = await call_next(request)
    path = request.url.path
    if path.endswith((".js", ".css", ".html")) or path in (
            "/", "/game", "/login", "/admin", "/invite", "/setup"):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# --- auth dependencies ------------------------------------------------------------

def get_session_token(request: Request) -> str:
    return request.cookies.get(COOKIE_NAME, "")


def current_user(request: Request) -> dict:
    user = db.get_session_user(get_session_token(request))
    if not user:
        raise HTTPException(status_code=401, detail="Not logged in.")
    return user


def full_user(user: dict = Depends(current_user)) -> dict:
    """Like current_user, but blocks accounts that must still finish first-login setup."""
    if user.get("must_change_password") or user.get("must_setup_totp"):
        raise HTTPException(status_code=403, detail="Complete account setup first.",
                            headers={"X-Setup-Required": "1"})
    return user


def admin_user(user: dict = Depends(full_user)) -> dict:
    if not user.get("is_admin"):
        raise HTTPException(status_code=403, detail="Admin only.")
    return user


def set_session_cookie(response: Response, token: str):
    response.set_cookie(COOKIE_NAME, token, max_age=db.SESSION_TTL_SECONDS,
                        httponly=True, samesite="lax", secure=COOKIE_SECURE,
                        path="/")


# --- login rate limiting & client IP ------------------------------------------------

LOGIN_RATE_LIMIT = 10
LOGIN_RATE_WINDOW = 300  # 5 minutes
_login_attempts_lock = threading.Lock()
_login_attempts: dict[str, deque[float]] = defaultdict(deque)


def get_client_ip(request: Request) -> str:
    cf_ip = request.headers.get("cf-connecting-ip", "").strip()
    if cf_ip:
        return cf_ip
    xff = request.headers.get("x-forwarded-for", "").strip()
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else ""


def _check_login_rate_limit(ip: str):
    now = time.monotonic()
    with _login_attempts_lock:
        q = _login_attempts[ip]
        while q and now - q[0] > LOGIN_RATE_WINDOW:
            q.popleft()
        if len(q) >= LOGIN_RATE_LIMIT:
            raise HTTPException(
                status_code=429,
                detail="Too many login attempts. Please wait a few minutes.",
            )
        q.append(now)


def _clear_login_rate_limit(ip: str):
    with _login_attempts_lock:
        _login_attempts.pop(ip, None)


# --- state helper -------------------------------------------------------------------

def _settle(state: dict, payload: dict, active_override: dict | None = None):
    """Grant rewards / record losses exactly once when a puzzle finishes."""
    active = active_override if active_override is not None else state.get("active")
    if not active or active.get("rewarded"):
        return
    if active.get("status") == "won":
        active["rewarded"] = True
        mainframe = active.get("mainframe")
        if mainframe and int(mainframe.get("stage", 1)) < len(mainframe.get("stages", [])):
            result = engine.advance_mainframe(state, random)
            if result.get("ok"):
                payload["mainframe_stage"] = int(mainframe.get("stage", 1)) + 1
                payload["view"] = result.get("view")
                return
            payload["error"] = result.get("error", "Could not start the next Mainframe stage.")
            return
        payload["reward"] = engine.reward_puzzle(state, active["type"], active["target_level"], random,
                                                 active_override=active)
        if active.get("daily"):
            payload["daily"] = engine.record_daily(state, active)
        if mainframe:
            state["mainframe_wins"] = state.get("mainframe_wins", 0) + 1
            payload["mainframe_complete"] = mainframe
    elif active.get("status") == "lost":
        active["rewarded"] = True
        payload["loss"] = engine.record_loss(state, active["type"], active["target_level"],
                                             active_override=active)
        payload["lost"] = True
        daily = active.get("daily")
        if daily:
            record = state.setdefault("daily", {})
            if record.get("date") == daily.get("date"):
                record["attempts"] = record.get("attempts", 0) + 1


def _pending_mainframe_stage(active: dict | None) -> bool:
    """Whether a won, unrewarded Mainframe stage still needs to advance."""
    if not active or active.get("status") != "won" or active.get("rewarded"):
        return False
    mainframe = active.get("mainframe")
    if not isinstance(mainframe, dict):
        return False
    try:
        return int(mainframe.get("stage", 1)) < len(mainframe.get("stages", []))
    except (TypeError, ValueError):
        return False


def with_state(user: dict, fn):
    """Load state, run fn(state), settle results, save and return a fresh state view."""
    user_id = user["id"]
    with db.get_user_lock(user_id):
        state = db.load_game_state(user_id)
        if state is None:
            state = st.default_state()
        else:
            state = st.migrate(state)
        engine.tick_active(state)
        previous_active = state.get("active")
        # If a request replaces an unfinished Mainframe, roll back that request
        # and advance the old stage instead of silently discarding its progress.
        mainframe_snapshot = copy.deepcopy(state) if _pending_mainframe_stage(previous_active) else None
        payload = fn(state) or {}
        if (previous_active and previous_active.get("status") in ("lost", "won")
                and state.get("active") is not previous_active):
            if mainframe_snapshot is not None:
                state = mainframe_snapshot
                previous_active = state.get("active")
                payload = {"ok": False, "error": "Finish the current Mainframe stage first."}
                _settle(state, payload, previous_active)
            else:
                # Reward/loss calculations must use the replaced puzzle, not the
                # newly started one (modifier, hints, bonus and Mainframe multiplier).
                _settle(state, payload, previous_active)
        _settle(state, payload)
        clear_active = payload.pop("_clear_active_after_settle", False)
        # An abandon that settles a Mainframe stage must not erase the newly
        # advanced stage. Final-stage completes have no mainframe_stage payload
        # and can still be cleared normally.
        if clear_active and not payload.get("mainframe_stage"):
            state["active"] = None
        mastery = engine.check_mastery(state)
        if mastery:
            payload["mastery_unlocked"] = mastery
        db.save_game_state(user_id, state)
        payload["state"] = public_state(state, user)
        return payload


def public_state(state: dict, user: dict) -> dict:
    """Serialize the full game state for the frontend."""
    active = state.get("active")
    active_view = None
    if active:
        active_view = get_puzzle(active["type"]).view(state)
        if active_view:
            for key in ("modifier", "reward_mult", "no_hints", "bonus", "daily", "mainframe", "rewarded"):
                if key in active:
                    active_view[key] = active[key]
            active_view["hints_used"] = int(active.get("hints_used", 0))
            active_view["hint_reward_mult"] = engine.hint_reward_multiplier(state, active)
    xp_need = st.xp_for_level(state["level"])
    return {
        "user": {"username": user["username"], "is_admin": bool(user["is_admin"]),
                 "title": state.get("active_title", "")},
        "resources": {
            "credits": int(state["credits"]), "data": int(state["data"]),
            "crypto": int(state.get("crypto", 0)), "xp": state["xp"],
            "xp_need": xp_need, "level": state["level"],
        },
        "skill_points": state.get("skill_points", 0),
        "skills": state.get("skills", {}),
        "specialization": state.get("specialization", ""),
        "consumables": state.get("consumables", {}),
        "gear": engine.gear_view(state),
        "equipped": state.get("equipped", []),
        "research": state.get("research", []),
        "research_ranks": state.get("research_ranks", {}),
        "scanned_targets": state.get("scanned_targets", []),
        "scanned_modifiers": state.get("scanned_modifiers") or {},
        "cosmetics": state.get("cosmetics", []),
        "titles": state.get("titles", []),
        "active_title": state.get("active_title", ""),
        "theme": engine.selected_theme(state),
        "mastery": state.get("mastery", []),
        "crate_pity": state.get("crate_pity", {}),
        "gokast": state.get("gokast", {"plays": 0, "jackpots": 0, "wagered": 0}),
        "budgets": {pt: engine.budget(state, pt) for pt in content.PUZZLE_TYPES},
        "craft_costs": {item_id: engine.craft_costs(state, item_id) for item_id in content.CONSUMABLES},
        "reroll_cost": engine.reroll_cost(state),
        "scan_cost": engine.scan_cost(state),
        "respec_cost": engine.respec_cost(state),
        "daily": _public_daily(state),
        "mainframe": engine.mainframe_info(state),
        "stats": {
            "breaches_won": state.get("breaches_won", 0),
            "breaches_lost": state.get("breaches_lost", 0),
            "puzzles_solved": state.get("puzzles_solved", {}),
            "crates_opened": state.get("stats", {}).get("crates_opened", 0),
            "daily_wins": state.get("stats", {}).get("daily_wins", 0),
            "mainframe_wins": state.get("mainframe_wins", 0),
        },
        "log": state.get("log", [])[:20],
        "active": active_view,
        "turnstile_enabled": auth_mod.TURNSTILE_ENABLED,
    }


# --- public pages -------------------------------------------------------------------

@app.get("/")
def root(request: Request):
    return FileResponse(os.path.join(STATIC_DIR, "landing.html"))


@app.get("/login")
def login_page(request: Request):
    user = db.get_session_user(get_session_token(request))
    if user:
        return RedirectResponse("/game")
    return FileResponse(os.path.join(STATIC_DIR, "login.html"))


@app.get("/game")
def game_page(request: Request):
    user = db.get_session_user(get_session_token(request))
    if not user:
        return RedirectResponse("/login")
    if user.get("must_change_password") or user.get("must_setup_totp"):
        return RedirectResponse("/setup")
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


@app.get("/admin")
def admin_page(request: Request):
    user = db.get_session_user(get_session_token(request))
    if not user:
        return RedirectResponse("/login")
    if user.get("must_change_password") or user.get("must_setup_totp"):
        return RedirectResponse("/setup")
    if not user.get("is_admin"):
        raise HTTPException(status_code=403, detail="Admin only.")
    return FileResponse(os.path.join(STATIC_DIR, "admin.html"))


# --- auth API ---------------------------------------------------------------------

@app.get("/api/config")
def api_config():
    """Public runtime config for the login page (safe to expose)."""
    return {
        "turnstile_enabled": auth_mod.TURNSTILE_ENABLED,
        "turnstile_sitekey": auth_mod.TURNSTILE_SITEKEY if auth_mod.TURNSTILE_ENABLED else "",
    }


class LoginBody(BaseModel):
    username: str = ""
    password: str = ""
    turnstile_token: str = ""
    totp_code: str = ""
    totp_token: str = ""


@app.post("/api/login")
def api_login(body: LoginBody, request: Request, response: Response):
    client_ip = get_client_ip(request)
    _check_login_rate_limit(client_ip)
    # Step 2 of 2FA login: exchange short-lived pre-auth token + TOTP code (no second Turnstile)
    if body.totp_token:
        uid = _peek_totp_pending(body.totp_token)
        if uid is None:
            raise HTTPException(status_code=401, detail="Login session expired. Please sign in again.")
        user = db.get_user_by_id(uid)
        if not user or not user.get("totp_enabled"):
            _consume_totp_pending(body.totp_token)
            raise HTTPException(status_code=401, detail="Invalid login session.")
        if not totp_mod.verify_code(user, body.totp_code):
            raise HTTPException(status_code=401, detail="Invalid authenticator code.")
        _consume_totp_pending(body.totp_token)
    else:
        if not auth_mod.verify_turnstile(body.turnstile_token, client_ip):
            raise HTTPException(status_code=400, detail="Turnstile verification failed.")
        user = db.get_user_by_username(body.username.strip())
        if not user or not db.verify_password(body.password, user["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid username or password.")
        # TOTP second factor
        if user.get("totp_enabled"):
            if not body.totp_code:
                return {"ok": False, "totp_required": True,
                        "totp_token": _create_totp_pending(user["id"])}
            if not totp_mod.verify_code(user, body.totp_code):
                raise HTTPException(status_code=401, detail="Invalid authenticator code.")
    _clear_login_rate_limit(client_ip)
    token = db.create_session(user["id"])
    set_session_cookie(response, token)
    needs_setup = bool(user.get("must_change_password") or user.get("must_setup_totp"))
    return {"ok": True, "username": user["username"], "is_admin": bool(user["is_admin"]),
            "setup_required": needs_setup}


# --- first-login setup (change password + email + TOTP enrolment) -------------------

def _needs_setup(user: dict) -> bool:
    return bool(user.get("must_change_password") or user.get("must_setup_totp"))


@app.get("/setup")
def setup_page(request: Request):
    user = db.get_session_user(get_session_token(request))
    if not user:
        return RedirectResponse("/login")
    if not _needs_setup(user):
        return RedirectResponse("/game")
    return FileResponse(os.path.join(STATIC_DIR, "setup.html"))


@app.get("/api/setup/info")
def api_setup_info(user: dict = Depends(current_user)):
    """Provide a fresh TOTP secret + QR for enrolment during setup."""
    if not _needs_setup(user):
        raise HTTPException(status_code=403, detail="Account setup is already complete.")
    totp_enabled = bool(user.get("totp_enabled"))
    secret = user.get("totp_secret", "")
    # Never overwrite an already-enabled TOTP secret!
    if not totp_enabled and not secret:
        secret = totp_mod.generate_secret()
        db.set_totp_secret(user["id"], secret, enabled=False)
    return {
        "username": user["username"],
        "email": user.get("email", ""),
        "totp_enabled": totp_enabled,
        "must_change_password": bool(user.get("must_change_password")),
        "totp_secret": "" if totp_enabled else secret,
        "qr_data_uri": "" if totp_enabled else totp_mod.qr_code_data_uri(user["username"], secret),
        "smtp_configured": emailer.is_configured(),
    }


class SetupBody(BaseModel):
    new_password: str = ""
    email: str = ""
    totp_code: str = ""


@app.post("/api/setup")
def api_setup(body: SetupBody, user: dict = Depends(current_user)):
    if not _needs_setup(user):
        raise HTTPException(status_code=403, detail="Account setup is already complete.")
    errors = []
    if user.get("must_change_password"):
        if len(body.new_password) < 8:
            errors.append("Password must be at least 8 characters.")
    email = body.email.strip()
    if not email or "@" not in email or "." not in email.split("@")[-1]:
        errors.append("A valid email address is required.")
    secret = user.get("totp_secret", "")
    if not user.get("totp_enabled"):
        if not secret:
            errors.append("No TOTP enrolment in progress. Reload the page.")
        elif not totp_mod.verify_fresh_secret(secret, body.totp_code):
            errors.append("Invalid authenticator code. Scan the QR and enter the 6-digit code.")
    if errors:
        raise HTTPException(status_code=400, detail=" ".join(errors))

    if user.get("must_change_password"):
        db.update_password(user["id"], body.new_password, clear_must_change=True)
    db.set_email(user["id"], email)
    if not user.get("totp_enabled"):
        db.set_totp_secret(user["id"], secret, enabled=True)
        db.update_totp_step(user["id"], -1)
    db.set_must_setup_totp(user["id"], False)
    log.info("User %s completed first-login setup.", user["username"])
    return {"ok": True}


# --- forgot / reset password ---------------------------------------------------------

@app.get("/forgot")
def forgot_page(request: Request):
    user = db.get_session_user(get_session_token(request))
    if user:
        return RedirectResponse("/game")
    return FileResponse(os.path.join(STATIC_DIR, "forgot.html"))


@app.get("/reset")
def reset_page(request: Request):
    return FileResponse(os.path.join(STATIC_DIR, "reset.html"))


class ForgotBody(BaseModel):
    email: str
    turnstile_token: str = ""


@app.post("/api/forgot")
def api_forgot(body: ForgotBody, request: Request):
    client_ip = get_client_ip(request)
    _check_login_rate_limit(client_ip)
    if not auth_mod.verify_turnstile(body.turnstile_token, client_ip):
        raise HTTPException(status_code=400, detail="Turnstile verification failed.")
    email = body.email.strip()
    user = db.get_user_by_email(email)
    if user:
        token = db.create_reset_token(user["id"])
        # Prefer explicit PUBLIC_URL env var to prevent Host header injection.
        if PUBLIC_URL:
            base_url = PUBLIC_URL
        else:
            host = request.headers.get("host", "").strip()
            if not host or not re.fullmatch(r"[A-Za-z0-9.\-:]+", host):
                raise HTTPException(status_code=400, detail="Invalid Host header.")
            scheme = "https" if request.headers.get("x-forwarded-proto", "https") == "https" else "http"
            base_url = f"{scheme}://{host}"
        link = f"{base_url}/reset?token={token}"
        ok, msg = emailer.send_email(
            email,
            "Breach — password reset",
            f"Hello operator {user['username']},\n\n"
            f"A password reset was requested for your Breach account.\n\n"
            f"Reset link (valid 1 hour):\n{link}\n\n"
            f"If you did not request this, you can ignore this email.\n\n"
            f"— Breach")
        if not ok:
            log.error("Failed to send reset email to %s: %s", email, msg)
    # Always return ok to prevent account enumeration.
    return {"ok": True, "message": "If that email is registered, a reset link is on its way."}


class ResetBody(BaseModel):
    token: str
    new_password: str
    reset_totp: bool = False


@app.post("/api/reset")
def api_reset(body: ResetBody):
    if len(body.new_password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters.")
    row = db.get_reset_token(body.token)
    if not row:
        raise HTTPException(status_code=400, detail="Reset link is invalid or expired.")
    db.update_password(row["user_id"], body.new_password, clear_must_change=True)
    if body.reset_totp:
        db.clear_totp(row["user_id"])
        db.set_must_setup_totp(row["user_id"], True)
    db.use_reset_token(body.token)
    # kill existing sessions so the old password/sessions can't be reused
    conn = db._connect()
    conn.execute("DELETE FROM sessions WHERE user_id = ?", (row["user_id"],))
    conn.commit()
    log.info("Password reset completed for user id %d (totp_reset=%s)",
             row["user_id"], body.reset_totp)
    return {"ok": True}


# --- invites: self-service registration via a one-time link ---------------------------

@app.get("/invite")
def invite_page(request: Request):
    user = db.get_session_user(get_session_token(request))
    if user:
        return RedirectResponse("/game")
    return FileResponse(os.path.join(STATIC_DIR, "invite.html"))


@app.get("/api/invite/info")
def api_invite_info(token: str = ""):
    """Validate an invite token and provide a fresh TOTP secret/QR (used only if
    the registrant opts into 2FA)."""
    inv = db.get_invite(token)
    if not inv:
        raise HTTPException(status_code=400, detail="This invite link is invalid, used or expired.")
    secret = totp_mod.generate_secret()
    return {
        "valid": True,
        "is_admin": bool(inv.get("is_admin")),
        "expires_at": inv["expires_at"],
        "totp_secret": secret,
        "qr_data_uri": totp_mod.qr_code_data_uri("new-operator", secret),
    }


class InviteAcceptBody(BaseModel):
    token: str
    username: str
    password: str
    email: str
    enable_totp: bool = False
    totp_secret: str = ""
    totp_code: str = ""


@app.post("/api/invite/accept")
def api_invite_accept(body: InviteAcceptBody, request: Request, response: Response):
    client_ip = get_client_ip(request)
    _check_login_rate_limit(client_ip)
    inv = db.get_invite(body.token)
    if not inv:
        raise HTTPException(status_code=400, detail="This invite link is invalid, used or expired.")

    username = body.username.strip()
    email = body.email.strip()
    if len(username) < 3:
        raise HTTPException(status_code=400, detail="Username must be at least 3 characters.")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", username):
        raise HTTPException(status_code=400, detail="Username may only contain letters, numbers, dots, dashes and underscores.")
    if len(body.password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters.")
    if not email or "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="A valid email address is required.")
    if db.get_user_by_username(username):
        raise HTTPException(status_code=409, detail="Username already taken.")
    if db.get_user_by_email(email):
        raise HTTPException(status_code=409, detail="That email is already registered.")

    # Optional 2FA: only verified + enabled if the registrant opted in.
    totp_secret = ""
    totp_enabled = False
    if body.enable_totp:
        if not body.totp_secret or not totp_mod.verify_fresh_secret(body.totp_secret, body.totp_code):
            raise HTTPException(status_code=400, detail="Invalid authenticator code. Scan the QR and enter the 6-digit code, or leave 2FA off.")
        totp_secret = body.totp_secret
        totp_enabled = True

    # Create the account. Invite registrations choose their own password/email,
    # so no forced setup afterwards.
    new_user = db.create_user(username, body.password, is_admin=bool(inv.get("is_admin")),
                              email=email, must_change_password=False)
    if totp_enabled:
        db.set_totp_secret(new_user["id"], totp_secret, enabled=True)
        db.update_totp_step(new_user["id"], -1)
    # consume the invite (one-time use)
    if not db.use_invite(body.token, new_user["id"]):
        raise HTTPException(status_code=400, detail="This invite was already used.")

    _clear_login_rate_limit(client_ip)
    token = db.create_session(new_user["id"])
    set_session_cookie(response, token)
    log.info("New account '%s' registered via invite (admin=%s, 2fa=%s).",
             username, bool(inv.get("is_admin")), totp_enabled)
    return {"ok": True, "username": username, "is_admin": bool(inv.get("is_admin"))}


@app.post("/api/logout")
def api_logout(request: Request, response: Response):
    db.delete_session(get_session_token(request))
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@app.get("/api/me")
def api_me(user: dict = Depends(current_user)):
    return {"id": user["id"], "username": user["username"], "is_admin": bool(user["is_admin"])}


# --- game API ------------------------------------------------------------------------

@app.get("/api/state")
def api_state(user: dict = Depends(full_user)):
    return with_state(user, lambda s: {})


@app.get("/api/content")
def api_content(user: dict = Depends(full_user)):
    return {
        "puzzle_types": content.PUZZLE_TYPES,
        "consumables": content.CONSUMABLES,
        "gear": content.GEAR,
        "skills": content.SKILLS,
        "research": content.RESEARCH,
        "modifiers": {mid: {"name": mod["name"], "icon": mod["icon"]}
                      for mid, mod in content.MODIFIERS.items()},
        "crates": content.CRATES,
        "gokast_bets": content.GOKAST_BETS,
        "slot_symbols": content.SLOT_SYMBOLS,
        "slot_reel_symbols": content.SLOT_REEL_SYMBOLS,
        "cosmetics": content.COSMETICS,
        "themes": list(content.CORE_THEMES.values()) + list(content.COSMETIC_THEMES.values()),
        "mastery_tiers": content.MASTERY_TIERS,
        "max_target_ahead": MAX_TARGET_AHEAD,
    }


@app.get("/api/targets")
def api_targets(user: dict = Depends(full_user)):
    return with_state(user, lambda s: {"targets": engine.targets(s)})


class PuzzleStartBody(BaseModel):
    type: str
    target_level: int
    modifier_id: str = ""


@app.post("/api/puzzle/start")
def api_puzzle_start(body: PuzzleStartBody, user: dict = Depends(full_user)):
    return with_state(user, lambda s: engine.start_puzzle(
        s, body.type, body.target_level, random, modifier_id=body.modifier_id))


@app.get("/api/puzzle")
def api_puzzle_view(user: dict = Depends(full_user)):
    return with_state(user, lambda s: {"view": (
        get_puzzle(s["active"]["type"]).view(s) if s.get("active") else None)})


class GuessBody(BaseModel):
    guess: list[str]


@app.post("/api/puzzle/guess")
def api_puzzle_guess(body: GuessBody, user: dict = Depends(full_user)):
    def fn(s):
        active = s.get("active")
        if not active or active["type"] != "code_crack":
            return {"ok": False, "error": "No active Code Crack puzzle."}
        return get_puzzle("code_crack").guess(s, body.guess, random)
    return with_state(user, fn)


class ClickBody(BaseModel):
    r: int
    c: int


@app.post("/api/puzzle/click")
def api_puzzle_click(body: ClickBody, user: dict = Depends(full_user)):
    def fn(s):
        active = s.get("active")
        if not active or active["type"] != "grid_breach":
            return {"ok": False, "error": "No active Grid Breach puzzle."}
        return get_puzzle("grid_breach").click(s, body.r, body.c, random)
    return with_state(user, fn)


class SignalBody(BaseModel):
    value: int


@app.post("/api/puzzle/signal")
def api_puzzle_signal(body: SignalBody, user: dict = Depends(full_user)):
    def fn(s):
        active = s.get("active")
        if not active or active["type"] != "signal_sequence":
            return {"ok": False, "error": "No active Signal Sequence puzzle."}
        return get_puzzle("signal_sequence").input(s, body.value, random)
    return with_state(user, fn)


@app.post("/api/puzzle/replay")
def api_puzzle_replay(user: dict = Depends(full_user)):
    def fn(s):
        active = s.get("active")
        if not active or active["type"] != "signal_sequence":
            return {"ok": False, "error": "No active Signal Sequence puzzle."}
        return get_puzzle("signal_sequence").replay(s)
    return with_state(user, fn)


@app.post("/api/puzzle/rotate")
def api_puzzle_rotate(body: ClickBody, user: dict = Depends(full_user)):
    def fn(s):
        active = s.get("active")
        if not active or active["type"] != "circuit_route":
            return {"ok": False, "error": "No active Circuit Route puzzle."}
        return get_puzzle("circuit_route").rotate(s, body.r, body.c, random)
    return with_state(user, fn)


class LogicBody(BaseModel):
    gates: list[str]


@app.post("/api/puzzle/logic")
def api_puzzle_logic(body: LogicBody, user: dict = Depends(full_user)):
    def fn(s):
        active = s.get("active")
        if not active or active["type"] != "logic_lock":
            return {"ok": False, "error": "No active Logic Lock puzzle."}
        return get_puzzle("logic_lock").submit(s, body.gates, random)
    return with_state(user, fn)


class PacketBody(BaseModel):
    r: int
    c: int
    mode: str = "move"


@app.post("/api/puzzle/packet")
def api_puzzle_packet(body: PacketBody, user: dict = Depends(full_user)):
    def fn(s):
        active = s.get("active")
        if not active or active["type"] != "packet_path":
            return {"ok": False, "error": "No active Packet Path puzzle."}
        return get_puzzle("packet_path").action(s, body.r, body.c, body.mode, random)
    return with_state(user, fn)


@app.post("/api/puzzle/hint")
def api_puzzle_hint(user: dict = Depends(full_user)):
    return with_state(user, lambda s: engine.use_hint(s))


@app.post("/api/puzzle/abandon")
def api_puzzle_abandon(user: dict = Depends(full_user)):
    def fn(s):
        # Settle a just-expired loss before clearing; intentional abandons have no loss to settle.
        return {"ok": True, "_clear_active_after_settle": True}
    return with_state(user, fn)


class BuyBody(BaseModel):
    item_id: str


@app.post("/api/shop/buy")
def api_shop_buy(body: BuyBody, user: dict = Depends(full_user)):
    return with_state(user, lambda s: engine.buy_consumable(s, body.item_id))


@app.post("/api/shop/craft")
def api_shop_craft(body: BuyBody, user: dict = Depends(full_user)):
    return with_state(user, lambda s: engine.craft_consumable(s, body.item_id))


@app.post("/api/consumable/use")
def api_consumable_use(body: BuyBody, user: dict = Depends(full_user)):
    return with_state(user, lambda s: engine.use_consumable(s, body.item_id, random))


class ResearchBody(BaseModel):
    item_id: str


@app.get("/api/research")
def api_research_view(user: dict = Depends(full_user)):
    return with_state(user, lambda s: {"items": engine.research_view(s),
                                       "respec_cost": engine.respec_cost(s),
                                       "reroll_cost": engine.reroll_cost(s),
                                       "scan_cost": engine.scan_cost(s)})


@app.post("/api/research")
def api_research_unlock(body: ResearchBody, user: dict = Depends(full_user)):
    return with_state(user, lambda s: engine.research_item(s, body.item_id))


@app.post("/api/targets/reroll")
def api_targets_reroll(user: dict = Depends(full_user)):
    return with_state(user, lambda s: engine.reroll_targets(s, random))


class ScanBody(BaseModel):
    key: str


@app.post("/api/targets/scan")
def api_targets_scan(body: ScanBody, user: dict = Depends(full_user)):
    return with_state(user, lambda s: engine.scan_target(s, body.key))


class SkillBody(BaseModel):
    skill_id: str


@app.post("/api/skill/upgrade")
def api_skill_upgrade(body: SkillBody, user: dict = Depends(full_user)):
    return with_state(user, lambda s: engine.upgrade_skill(s, body.skill_id))


class SpecializeBody(BaseModel):
    puzzle_type: str


@app.post("/api/skill/specialize")
def api_skill_specialize(body: SpecializeBody, user: dict = Depends(full_user)):
    return with_state(user, lambda s: engine.set_specialization(s, body.puzzle_type))


@app.post("/api/skill/respec")
def api_skill_respec(user: dict = Depends(full_user)):
    return with_state(user, lambda s: engine.respec_skills(s))


class GearBody(BaseModel):
    uid: str


@app.post("/api/gear/toggle")
def api_gear_toggle(body: GearBody, user: dict = Depends(full_user)):
    return with_state(user, lambda s: engine.toggle_equip(s, body.uid))


class CrateBody(BaseModel):
    crate_id: str


@app.get("/api/crates")
def api_crates(user: dict = Depends(full_user)):
    return with_state(user, lambda s: engine.crate_view(s))


@app.post("/api/crates/open")
def api_crate_open(body: CrateBody, user: dict = Depends(full_user)):
    return with_state(user, lambda s: engine.open_crate(s, body.crate_id, random))


class GokastBody(BaseModel):
    bet_id: str


@app.post("/api/gokast/play")
def api_gokast_play(body: GokastBody, user: dict = Depends(full_user)):
    return with_state(user, lambda s: engine.play_gokast(s, body.bet_id, random))


class TitleBody(BaseModel):
    title: str = ""


@app.post("/api/title")
def api_title(body: TitleBody, user: dict = Depends(full_user)):
    return with_state(user, lambda s: engine.set_title(s, body.title))


class ThemeBody(BaseModel):
    theme: str = "hacker"


@app.post("/api/theme")
def api_theme(body: ThemeBody, user: dict = Depends(full_user)):
    return with_state(user, lambda s: engine.set_theme(s, body.theme))


def _public_daily(state: dict) -> dict:
    return {k: v for k, v in engine.daily_info(state).items() if k != "seed"}


@app.get("/api/daily")
def api_daily(user: dict = Depends(full_user)):
    return with_state(user, lambda s: {"daily": _public_daily(s)})


@app.post("/api/daily/start")
def api_daily_start(user: dict = Depends(full_user)):
    return with_state(user, lambda s: engine.start_daily(s))


@app.get("/api/daily/leaderboard")
def api_daily_leaderboard(user: dict = Depends(full_user)):
    today = engine._utc_date()
    rows = []
    for entry in db.list_game_states():
        state = entry["state"]
        daily = state.get("daily", {})
        if daily.get("date") != today or daily.get("best_score", 0) <= 0:
            continue
        player = db.get_user_by_id(entry["user_id"])
        if not player:
            continue
        rows.append({"username": player["username"], "score": daily["best_score"],
                     "level": state.get("level", 1), "title": state.get("active_title", "")})
    rows.sort(key=lambda row: row["score"], reverse=True)
    return {"date": today, "leaders": rows[:20]}


@app.get("/api/mainframe")
def api_mainframe(user: dict = Depends(full_user)):
    return with_state(user, lambda s: {"mainframe": engine.mainframe_info(s)})


@app.post("/api/mainframe/start")
def api_mainframe_start(user: dict = Depends(full_user)):
    return with_state(user, lambda s: engine.start_mainframe(s, random))


# --- admin: users ---------------------------------------------------------------------

@app.get("/api/admin/users")
def api_admin_users(user: dict = Depends(admin_user)):
    users = db.list_users()
    for u in users:
        gs = db.load_game_state(u["id"])
        u["level"] = gs.get("level", 1) if gs else 1
        u["credits"] = int(gs.get("credits", 0)) if gs else 0
        u["totp_enabled"] = bool(u.get("totp_enabled"))
        u["must_change_password"] = bool(u.get("must_change_password"))
    return {"users": users}


class CreateUserBody(BaseModel):
    username: str
    email: str = ""
    is_admin: bool = False


@app.post("/api/admin/users")
def api_admin_create_user(body: CreateUserBody, user: dict = Depends(admin_user)):
    username = body.username.strip()
    if len(username) < 3:
        raise HTTPException(status_code=400, detail="Username must be at least 3 characters.")
    if db.get_user_by_username(username):
        raise HTTPException(status_code=409, detail="Username already exists.")
    # Always generate a random temporary password; the player picks their own
    # password + TOTP at first login. Admins never choose passwords directly.
    password = db.generate_random_password()
    new_user = db.create_user(username, password, body.is_admin,
                              email=body.email.strip(),
                              must_change_password=True)
    log.info("Admin %s created user %s (admin=%s)", user["username"], username, body.is_admin)
    return {"ok": True, "user": new_user, "temporary_password": password}


@app.post("/api/admin/users/{user_id}/reset-game")
def api_admin_reset_game(user_id: int, user: dict = Depends(admin_user)):
    target = db.get_user_by_id(user_id)
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")
    db.reset_game_state(user_id)
    log.info("Admin %s reset game progress for user %s (id %d)",
             user["username"], target["username"], user_id)
    return {"ok": True}


@app.post("/api/admin/users/{user_id}/reset-password")
def api_admin_reset_password(user_id: int, user: dict = Depends(admin_user)):
    target = db.get_user_by_id(user_id)
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")
    new_pw = db.generate_random_password()
    db.update_password(user_id, new_pw, clear_must_change=False)
    db.set_must_change_password(user_id, True)
    db.set_must_setup_totp(user_id, True)
    # kill sessions so the old password stops working immediately
    conn = db._connect()
    conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    conn.commit()
    log.info("Admin %s reset password for user %s (id %d)",
             user["username"], target["username"], user_id)
    return {"ok": True, "temporary_password": new_pw}


@app.post("/api/admin/users/{user_id}/reset-totp")
def api_admin_reset_totp(user_id: int, user: dict = Depends(admin_user)):
    target = db.get_user_by_id(user_id)
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")
    db.clear_totp(user_id)
    db.set_must_setup_totp(user_id, True)
    log.info("Admin %s reset TOTP for user %s (id %d)",
             user["username"], target["username"], user_id)
    return {"ok": True}


# --- admin: invites (one-time registration links) -------------------------------------

def _invite_url(request: Request, token: str) -> str:
    if PUBLIC_URL:
        base = PUBLIC_URL
    else:
        host = request.headers.get("host", "").strip()
        scheme = "https" if request.headers.get("x-forwarded-proto", "https") == "https" else "http"
        base = f"{scheme}://{host}"
    return f"{base}/invite?token={token}"


class InviteCreateBody(BaseModel):
    is_admin: bool = False


@app.post("/api/admin/invites")
def api_admin_create_invite(body: InviteCreateBody, request: Request, user: dict = Depends(admin_user)):
    token = db.create_invite(created_by=user["id"], is_admin=body.is_admin)
    log.info("Admin %s created an invite (admin=%s).", user["username"], body.is_admin)
    return {"ok": True, "token": token, "url": _invite_url(request, token),
            "expires_in_hours": db.INVITE_TTL_SECONDS // 3600}


@app.get("/api/admin/invites")
def api_admin_list_invites(user: dict = Depends(admin_user)):
    invites = db.list_invites()
    now = int(time.time())
    for inv in invites:
        inv["active"] = (not inv["used"]) and inv["expires_at"] > now
        inv["expired"] = inv["expires_at"] <= now
    return {"invites": invites}


@app.post("/api/admin/invites/{token}/revoke")
def api_admin_revoke_invite(token: str, user: dict = Depends(admin_user)):
    db.revoke_invite(token)
    log.info("Admin %s revoked invite %s.", user["username"], token[:8])
    return {"ok": True}


# --- admin: SMTP settings -----------------------------------------------------------

@app.get("/api/admin/settings/smtp")
def api_admin_get_smtp(user: dict = Depends(admin_user)):
    cfg = emailer.smtp_config()
    return {"smtp": {
        "host": cfg["host"], "port": cfg["port"], "user": cfg["user"],
        "has_password": bool(cfg["pass"]), "from": cfg["from"],
    }}


class SmtpBody(BaseModel):
    host: str = ""
    port: int = 587
    user: str = ""
    password: str = ""
    sender: str = ""


@app.post("/api/admin/settings/smtp")
def api_admin_set_smtp(body: SmtpBody, user: dict = Depends(admin_user)):
    db.set_setting("smtp_host", body.host.strip())
    db.set_setting("smtp_port", str(body.port))
    db.set_setting("smtp_user", body.user.strip())
    if body.password:
        db.set_setting("smtp_pass", body.password)
    db.set_setting("smtp_from", body.sender.strip())
    log.info("Admin %s updated SMTP settings.", user["username"])
    return {"ok": True}


@app.post("/api/admin/settings/smtp/test")
def api_admin_test_smtp(user: dict = Depends(admin_user)):
    ok, msg = emailer.test_connection()
    return {"ok": ok, "message": msg}


@app.delete("/api/admin/users/{user_id}")
def api_admin_delete_user(user_id: int, user: dict = Depends(admin_user)):
    if user_id == user["id"]:
        raise HTTPException(status_code=400, detail="You cannot delete your own account.")
    if not db.get_user_by_id(user_id):
        raise HTTPException(status_code=404, detail="User not found.")
    db.delete_user(user_id)
    log.info("Admin %s deleted user id %d", user["username"], user_id)
    return {"ok": True}


class PasswordBody(BaseModel):
    password: str


@app.post("/api/admin/users/{user_id}/password")
def api_admin_set_password(user_id: int, body: PasswordBody, user: dict = Depends(admin_user)):
    if len(body.password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters.")
    if not db.get_user_by_id(user_id):
        raise HTTPException(status_code=404, detail="User not found.")
    db.update_password(user_id, body.password, clear_must_change=False)
    db.set_must_change_password(user_id, True)
    return {"ok": True}


class AdminFlagBody(BaseModel):
    is_admin: bool


@app.post("/api/admin/users/{user_id}/admin")
def api_admin_set_admin(user_id: int, body: AdminFlagBody, user: dict = Depends(admin_user)):
    if user_id == user["id"] and not body.is_admin:
        raise HTTPException(status_code=400, detail="You cannot remove your own admin rights.")
    if not db.get_user_by_id(user_id):
        raise HTTPException(status_code=404, detail="User not found.")
    db.set_admin(user_id, body.is_admin)
    return {"ok": True}


@app.get("/api/admin/stats")
def api_admin_stats(user: dict = Depends(admin_user)):
    users = db.list_users()
    total = len(users)
    admins = sum(1 for u in users if u["is_admin"])
    return {"total_users": total, "admins": admins,
            "turnstile_enabled": auth_mod.TURNSTILE_ENABLED}
