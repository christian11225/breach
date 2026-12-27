"""
Code Crack — deduction puzzle (Mastermind-style).
Guess a short access code; each guess returns exact (right digit, right place)
and partial (right digit, wrong place) counts. A server-side deadline replaces
the old turn limit so reloading or polling cannot create extra attempts.
"""

import random
import time
from collections import Counter
from .. import content

SYMBOLS = ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9"]


def _score(code, guess):
    exact = sum(1 for a, b in zip(code, guess) if a == b)
    # partial: right digit, wrong place (multiset intersection minus exact)
    common = sum((Counter(code) & Counter(guess)).values())
    return exact, common - exact


def _ensure_timer(active: dict):
    """Migrate a legacy turn-based active session without discarding it."""
    if "deadline" not in active:
        remaining_turns = max(1, int(active.get("turns_left", 1)))
        original_turns = max(remaining_turns, int(active.get("turns_max", remaining_turns)))
        remaining_seconds = max(15, remaining_turns * 15)
        active["deadline"] = time.time() + remaining_seconds
        active["time_max"] = max(remaining_seconds, original_turns * 15)
        active.pop("turns_left", None)
        active.pop("turns_max", None)


def check_timeout(active: dict):
    _ensure_timer(active)
    if active.get("status") == "active" and time.time() >= active.get("deadline", 0):
        active["status"] = "lost"


def start(state: dict, target_level: int, budget: dict, rng: random.Random) -> dict:
    diff = content.target_difficulty("code_crack", target_level)
    digits = diff["digits"]
    symbols = diff["symbols"]
    code = [rng.choice(SYMBOLS[:symbols]) for _ in range(digits)]
    seconds = max(15, int(budget.get("time", 75) * diff["time_mult"] + 0.5))
    now = time.time()
    state["active"] = {
        "type": "code_crack",
        "target_level": target_level,
        "code": code,
        "digits": digits,
        "symbols": symbols,
        "deadline": now + seconds,
        "time_max": seconds,
        "hints_left": budget.get("hints", 0),
        "history": [],
        "revealed": [None] * digits,
        "status": "active",
        "started_at": now,
    }
    return {"ok": True, "view": view(state)}


def view(state: dict) -> dict | None:
    a = state.get("active")
    if not a or a.get("type") != "code_crack":
        return None
    check_timeout(a)
    return {
        "type": "code_crack",
        "target_level": a["target_level"],
        "digits": a["digits"],
        "symbols": a["symbols"],
        "symbols_list": SYMBOLS[: a["symbols"]],
        "time_left": max(0.0, round(a["deadline"] - time.time(), 1)),
        "time_max": a["time_max"],
        "started_at": a.get("started_at", 0),
        "hints_left": a.get("hints_left", 0),
        "history": a["history"],
        "revealed": a.get("revealed", [None] * a["digits"]),
        "status": a["status"],
        "revealed_code": a.get("code") if a["status"] != "active" else None,
    }


def guess(state: dict, guess: list, rng: random.Random) -> dict:
    a = state.get("active")
    if not a or a["type"] != "code_crack":
        return {"ok": False, "error": "No active Code Crack."}
    check_timeout(a)
    if a["status"] != "active":
        return {"ok": False, "error": "Time expired.", "status": a["status"], "view": view(state)}
    guess = [str(g) for g in guess]
    if len(guess) != a["digits"] or any(g not in SYMBOLS[: a["symbols"]] for g in guess):
        return {"ok": False, "error": f"Enter {a['digits']} digits from 0-{a['symbols'] - 1}."}
    exact, partial = _score(a["code"], guess)
    a["history"].append({"guess": guess, "exact": exact, "partial": partial})

    if exact == a["digits"]:
        a["status"] = "won"
        return {"ok": True, "status": "won", "view": view(state)}
    check_timeout(a)
    if a["status"] == "lost":
        return {"ok": True, "status": "lost", "view": view(state)}
    return {"ok": True, "status": "active", "view": view(state)}


def apply_hint(active: dict) -> dict:
    """Reveal one correct digit in its correct position."""
    check_timeout(active)
    if active.get("status") != "active":
        return {"ok": False, "error": "This puzzle is already over."}
    revealed = active.setdefault("revealed", [None] * active["digits"])
    code = active["code"]
    candidates = [i for i in range(active["digits"]) if revealed[i] is None]
    if not candidates:
        return {"ok": False, "error": "Everything is already revealed."}
    i = random.choice(candidates)
    revealed[i] = code[i]
    return {"ok": True, "message": f"Position {i + 1} is '{code[i]}'."}


def apply_consumable(active: dict, item: dict) -> dict:
    """Apply a Code Crack consumable to the active session."""
    check_timeout(active)
    if active.get("status") != "active":
        return {"ok": False, "error": "This puzzle is already over."}
    if item.get("effect") != "time":
        return {"ok": False, "error": "That item does not work on Code Crack."}
    amount = int(item.get("amount", 15))
    active["deadline"] = active.get("deadline", time.time()) + amount
    active["time_max"] = active.get("time_max", 0) + amount
    return {"ok": True, "message": f"Added {amount} seconds."}
