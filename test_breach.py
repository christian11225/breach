#!/usr/bin/env python3
"""Breach — end-to-end API tests (auth, invites, puzzles, shop, skills, gear, admin)."""
import sys, os, time, random
sys.path.insert(0, ".")
os.environ["BREACH_DB"] = "/tmp/test_breach.db"
os.environ["TURNSTILE_SECRET"] = ""
os.environ["COOKIE_SECURE"] = "0"
if os.path.exists("/tmp/test_breach.db"):
    os.remove("/tmp/test_breach.db")

from fastapi.testclient import TestClient
from app.main import app
from app import database as db
from app.game import state as st, engine, content
from app.game.puzzles import grid_breach

passed = failed = 0
def check(name, cond):
    global passed, failed
    if cond:
        passed += 1; print(f"  ✓ {name}")
    else:
        failed += 1; print(f"  ✗ FAIL: {name}")

with TestClient(app) as c:
    db.create_user("admin1", "adminpass123", is_admin=True)

    print("== auth ==")
    r = c.post("/api/login", json={"username": "admin1", "password": "wrong"})
    check("wrong password rejected", r.status_code == 401)
    r = c.post("/api/login", json={"username": "admin1", "password": "adminpass123"})
    check("admin login", r.status_code == 200 and r.json().get("ok"))
    r = c.get("/api/state")
    check("state returns", r.status_code == 200 and "state" in r.json())
    s = r.json()["state"]
    check("fresh state level 1", s["resources"]["level"] == 1)
    check("fresh state 0 credits", s["resources"]["credits"] == 0)
    check("budgets present", "code_crack" in s["budgets"] and "grid_breach" in s["budgets"])

    print("== content & targets ==")
    r = c.get("/api/content")
    check("content has puzzle types", "code_crack" in r.json()["puzzle_types"])
    check("content has consumables", "hint" in r.json()["consumables"])
    r = c.get("/api/targets")
    targets = r.json()["targets"]
    check("targets returned", len(targets) >= 6)
    check("targets have budget", all("budget" in t for t in targets))
    cc_targets = [t for t in targets if t["type"] == "code_crack"]
    check("code crack targets at/below level+5", all(t["target_level"] <= 6 for t in cc_targets))

    print("== puzzle start validation ==")
    r = c.post("/api/puzzle/start", json={"type": "nope", "target_level": 1})
    check("unknown type rejected", r.json().get("ok") is False)
    r = c.post("/api/puzzle/start", json={"type": "code_crack", "target_level": 99})
    check("too-high target rejected", r.json().get("ok") is False)
    r = c.post("/api/puzzle/start", json={"type": "code_crack", "target_level": 1})
    check("start code crack", r.json().get("ok") is True)
    r = c.post("/api/puzzle/start", json={"type": "grid_breach", "target_level": 1})
    check("second active puzzle blocked", r.json().get("ok") is False)

    print("== code crack play ==")
    r = c.get("/api/state")
    active = r.json()["state"]["active"]
    check("active is code_crack", active["type"] == "code_crack")
    check("code not leaked in view", "code" not in active)
    digits = active["digits"]
    # bad guess rejected
    r = c.post("/api/puzzle/guess", json={"guess": ["9"] * (digits + 2)})
    check("wrong-length guess rejected", r.json().get("ok") is False)
    # hint works with 0 free hints and 0 chips -> error
    r = c.post("/api/puzzle/hint")
    check("hint without chips rejected", r.json().get("ok") is False)
    # buy a hint chip, then use it
    s = db.load_game_state(1)
    s["credits"] = 10000
    db.save_game_state(1, s)
    r = c.post("/api/shop/buy", json={"item_id": "hint"})
    check("buy hint chip", r.json().get("ok") is True)
    r = c.post("/api/puzzle/hint")
    check("hint chip used", r.json().get("ok") is True and r.json().get("used_chip"))
    r = c.get("/api/state")
    active = r.json()["state"]["active"]
    check("hint revealed a digit", any(d is not None for d in active["revealed"]))
    check("chip consumed", (r.json()["state"]["consumables"].get("hint", 0)) == 0)
    check("hint penalty tracked", active["hints_used"] == 1 and active["hint_reward_mult"] == 0.9)
    # Code Crack now uses time extensions instead of extra turns.
    r = c.post("/api/shop/buy", json={"item_id": "extra_time"})
    check("buy extra time", r.json().get("ok") is True)
    before = db.load_game_state(1)["active"]
    r = c.post("/api/consumable/use", json={"item_id": "extra_time"})
    after = db.load_game_state(1)["active"]
    check("extra time applied", r.json().get("ok") is True)
    check("deadline and maximum increased", abs((after["deadline"] - before["deadline"]) - 15) < 0.01
          and after["time_max"] == before["time_max"] + 15)
    # win the puzzle by reading the code from the DB (simulates a perfect player)
    s = db.load_game_state(1)
    code = s["active"]["code"]
    r = c.post("/api/puzzle/guess", json={"guess": code})
    data = r.json()
    check("winning guess wins", data.get("status") == "won")
    check("reward granted", data.get("reward", {}).get("credits", 0) > 0)
    check("xp granted", data["reward"]["xp"] > 0)
    check("hint reduces credits and xp only", data["reward"]["hints_used"] == 1
          and data["reward"]["hint_reward_mult"] == 0.9
          and data["reward"]["credits"] == int(data["reward"]["credits_before_hints"] * 0.9)
          and data["reward"]["xp"] == int(data["reward"]["xp_before_hints"] * 0.9))
    # reward only once
    r = c.get("/api/state")
    check("no double reward on re-view", "reward" not in r.json())
    # close puzzle
    r = c.post("/api/puzzle/abandon")
    check("abandon clears", r.json().get("ok") is True)
    r = c.get("/api/state")
    check("no active puzzle", r.json()["state"]["active"] is None)
    check("win counted", r.json()["state"]["stats"]["breaches_won"] == 1)

    print("== code crack loss ==")
    r = c.post("/api/puzzle/start", json={"type": "code_crack", "target_level": 1})
    check("start second code crack", r.json().get("ok") is True)
    s = db.load_game_state(1)
    a = s["active"]
    wrong = [str((int(d) + 1) % a["symbols"]) for d in a["code"]]
    # make sure the wrong guess is not accidentally correct
    if wrong == a["code"]:
        wrong = [str((int(d) + 2) % a["symbols"]) for d in a["code"]]
    s["active"]["deadline"] = time.time() - 1
    db.save_game_state(1, s)
    r = c.post("/api/puzzle/guess", json={"guess": wrong})
    data = r.json()
    check("timer expired -> lost", data["state"]["active"]["status"] == "lost")
    check("loss recorded", data.get("lost") is True)
    check("guess after timeout rejected", data.get("ok") is False)
    check("code revealed on loss", data["state"]["active"].get("revealed_code") == a["code"])
    c.post("/api/puzzle/abandon")

    print("== grid breach play ==")
    r = c.post("/api/puzzle/start", json={"type": "grid_breach", "target_level": 1})
    check("start grid breach", r.json().get("ok") is True)
    r = c.get("/api/state")
    active = r.json()["state"]["active"]
    check("grid view has time_left", active["time_left"] > 0)
    check("grid view has grid", len(active["grid"]) == active["size"])
    # hint gives a valid click
    s = db.load_game_state(1)
    s["consumables"]["hint"] = 1
    db.save_game_state(1, s)
    r = c.post("/api/puzzle/hint")
    check("grid hint ok", r.json().get("ok") is True and len(r.json().get("hint", [])) == 2)
    # solve via solver (perfect player)
    s = db.load_game_state(1)
    sol = grid_breach.solve_grid(s["active"]["grid"])
    check("generated grid solvable", sol is not None)
    for (rr, cc) in sol:
        r = c.post("/api/puzzle/click", json={"r": rr, "c": cc})
    data = r.json()
    check("grid solved -> won", data.get("status") == "won")
    check("grid reward granted", data.get("reward", {}).get("credits", 0) > 0)
    c.post("/api/puzzle/abandon")

    print("== grid timeout ==")
    r = c.post("/api/puzzle/start", json={"type": "grid_breach", "target_level": 1})
    check("start grid for timeout", r.json().get("ok") is True)
    s = db.load_game_state(1)
    s["active"]["deadline"] = time.time() - 1
    db.save_game_state(1, s)
    r = c.get("/api/state")
    check("timeout marks lost", r.json()["state"]["active"]["status"] == "lost")
    check("timeout recorded as loss", r.json().get("lost") is True)
    r = c.post("/api/puzzle/click", json={"r": 0, "c": 0})
    check("click after timeout rejected", r.json().get("ok") is False)
    c.post("/api/puzzle/abandon")

    print("== time extension consumable ==")
    c.post("/api/puzzle/start", json={"type": "grid_breach", "target_level": 1})
    s = db.load_game_state(1)
    s["consumables"]["extra_time"] = 1
    db.save_game_state(1, s)
    before = db.load_game_state(1)["active"]["deadline"]
    r = c.post("/api/consumable/use", json={"item_id": "extra_time"})
    check("time extension ok", r.json().get("ok") is True)
    after = db.load_game_state(1)["active"]["deadline"]
    check("deadline extended by 15s", abs((after - before) - 15) < 0.01)
    # wrong puzzle type for consumable
    r = c.post("/api/consumable/use", json={"item_id": "extra_turn"})
    check("extra turn rejected on grid", r.json().get("ok") is False)
    c.post("/api/puzzle/abandon")

    print("== skills ==")
    s = db.load_game_state(1)
    s["skill_points"] = 3
    s["level"] = 5
    db.save_game_state(1, s)
    r = c.post("/api/skill/upgrade", json={"skill_id": "logic"})
    check("upgrade logic", r.json().get("ok") is True and r.json().get("rank") == 1)
    r = c.get("/api/state")
    check("skill persisted", r.json()["state"]["skills"].get("logic") == 1)
    check("skill point spent", r.json()["state"]["skill_points"] == 2)
    time_before_focus = r.json()["state"]["budgets"]["code_crack"]["time"]
    r = c.post("/api/skill/upgrade", json={"skill_id": "focus"})
    check("focus unlocks for timed puzzles", r.json().get("ok") is True)
    r = c.get("/api/state")
    check("focus adds code crack time", r.json()["state"]["budgets"]["code_crack"]["time"] == time_before_focus + 4)
    r = c.post("/api/skill/upgrade", json={"skill_id": "intuition"})
    check("intuition unlocks at lv3+", r.json().get("ok") is True)
    r = c.get("/api/state")
    check("intuition rank one gives one free hint", r.json()["state"]["budgets"]["code_crack"]["hints"] == 1)
    check("intuition reduces hint penalty", engine.hint_penalty_per_hint(db.load_game_state(1)) == 0.08)
    # max rank
    s = db.load_game_state(1)
    s["skills"]["logic"] = content.SKILLS["logic"]["max_rank"]
    s["skill_points"] = 5
    db.save_game_state(1, s)
    r = c.post("/api/skill/upgrade", json={"skill_id": "logic"})
    check("max rank blocked", r.json().get("ok") is False)

    print("== gear ==")
    s = db.load_game_state(1)
    s["gear"] = [{"uid": "u1", "id": "gear_time", "name": "Chrono Core", "icon": "⏳",
                  "rarity": "rare", "desc": "+8s"}]
    s["equipped"] = []
    db.save_game_state(1, s)
    r = c.get("/api/state")
    t_before = r.json()["state"]["budgets"]["grid_breach"]["time"]
    r = c.post("/api/gear/toggle", json={"uid": "u1"})
    check("equip gear", r.json().get("ok") is True and r.json().get("equipped") is True)
    r = c.get("/api/state")
    t_after = r.json()["state"]["budgets"]["grid_breach"]["time"]
    check("gear bonus applied", t_after == t_before + 8)
    r = c.post("/api/gear/toggle", json={"uid": "u1"})
    check("unequip gear", r.json().get("equipped") is False)
    r = c.post("/api/gear/toggle", json={"uid": "nope"})
    check("unknown gear rejected", r.json().get("ok") is False)

    print("== shop ==")
    s = db.load_game_state(1)
    s["credits"] = 50
    db.save_game_state(1, s)
    r = c.post("/api/shop/buy", json={"item_id": "hint"})
    check("cannot afford -> rejected", r.json().get("ok") is False)
    r = c.post("/api/shop/buy", json={"item_id": "nonexistent"})
    check("unknown item rejected", r.json().get("ok") is False)
    s = db.load_game_state(1)
    s["credits"] = 1000
    db.save_game_state(1, s)
    r = c.post("/api/shop/buy", json={"item_id": "hint"})
    check("buy with credits", r.json().get("ok") is True)
    check("credits deducted", r.json()["state"]["resources"]["credits"] == 1000 - content.CONSUMABLES["hint"]["price"])

    print("== level gating ==")
    # low-level budget vs high-level target difficulty
    low = st.default_state()
    high = st.default_state(); high["level"] = 30
    b_low = engine.budget(low, "code_crack")["time"]
    b_high = engine.budget(high, "code_crack")["time"]
    check("higher level -> more time", b_high > b_low)
    d_low = content.target_difficulty("code_crack", 1)
    d_high = content.target_difficulty("code_crack", 30)
    check("higher target -> more digits", d_high["digits"] > d_low["digits"])
    check("digits capped at five", d_high["digits"] == 5)
    check("symbols capped at six", d_high["symbols"] == 6 and d_low["symbols"] == 6)
    # xp curve is infinite and growing
    check("xp curve grows", st.xp_for_level(10) > st.xp_for_level(1))
    s = st.default_state()
    levels = st.grant_xp(s, 100000)
    check("grant_xp levels up", levels > 0 and s["level"] > 1)
    check("skill points per level", s["skill_points"] == levels)

    print("== invites & admin ==")
    r = c.post("/api/admin/invites", json={"is_admin": False})
    check("admin creates invite", r.status_code == 200)
    token = r.json()["token"]
    c.post("/api/logout")
    r = c.post("/api/invite/accept", json={
        "token": token, "username": "player2", "password": "playerpass123",
        "email": "p2@example.com", "enable_totp": False})
    check("invite accept registers", r.status_code == 200 and r.json().get("ok"))
    # invite is one-time
    c.post("/api/logout")
    r = c.post("/api/invite/accept", json={
        "token": token, "username": "player3", "password": "playerpass123",
        "email": "p3@example.com", "enable_totp": False})
    check("invite cannot be reused", r.status_code == 400)
    # player2 cannot access admin
    r = c.post("/api/login", json={"username": "player2", "password": "playerpass123"})
    check("player2 login", r.status_code == 200)
    r = c.get("/api/admin/users")
    check("non-admin blocked from admin api", r.status_code == 403)
    # player2 has own fresh state
    r = c.get("/api/state")
    check("player2 fresh state", r.json()["state"]["resources"]["level"] == 1)
    # admin resets player2 game
    c.post("/api/logout")
    c.post("/api/login", json={"username": "admin1", "password": "adminpass123"})
    r = c.get("/api/admin/users")
    users = r.json()["users"]
    p2 = next(u for u in users if u["username"] == "player2")
    r = c.post(f"/api/admin/users/{p2['id']}/reset-game")
    check("admin reset game", r.status_code == 200)
    r = c.get("/api/admin/stats")
    check("admin stats", r.json()["total_users"] >= 2)

    print("== pages ==")
    for path, marker in (("/", b"BREACH"), ("/login", b"BREACH"),
                         ("/game", b"BREACH"), ("/admin", b"BREACH")):
        r = c.get(path)
        check(f"page {path}", r.status_code == 200 and marker in r.content)

print(f"\nPASSED: {passed} FAILED: {failed}")
sys.exit(1 if failed else 0)
