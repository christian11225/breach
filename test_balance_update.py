#!/usr/bin/env python3
"""Regression tests for Code Crack timers, hint economy, Slots and settlement."""
import os
import random
import sys
import time
from unittest.mock import patch

sys.path.insert(0, ".")
os.environ["BREACH_DB"] = "/tmp/test_breach_balance.db"
os.environ["TURNSTILE_SECRET"] = ""
os.environ["COOKIE_SECURE"] = "0"
if os.path.exists("/tmp/test_breach_balance.db"):
    os.remove("/tmp/test_breach_balance.db")

from fastapi.testclient import TestClient
from app.main import app
from app import database as db
from app.game import content, engine, state as st
from app.game.puzzles import code_crack, circuit_route

passed = failed = 0


def check(name, condition):
    global passed, failed
    if condition:
        passed += 1
        print(f"  ✓ {name}")
    else:
        failed += 1
        print(f"  ✗ FAIL: {name}")


print("== Code Crack difficulty and timer ==")
expected_digits = {1: 3, 9: 3, 10: 4, 19: 4, 20: 5, 50: 5}
for level, digits in expected_digits.items():
    diff = content.target_difficulty("code_crack", level)
    check(f"level {level} uses {digits} digits and six symbols",
          diff["digits"] == digits and diff["symbols"] == 6)
check("target timer multiplier has a floor",
      content.target_difficulty("code_crack", 1)["time_mult"] == 1.0
      and content.target_difficulty("code_crack", 50)["time_mult"] == 0.75)

state = st.default_state()
state["level"] = 20
result = engine.start_puzzle(state, "code_crack", 20, random.Random(10))
active = state["active"]
check("new Code Crack has a deadline and no turns",
      result["ok"] and active["digits"] == 5 and active["time_max"] > 0
      and "turns_left" not in active and "turns_max" not in active)
check("public Code Crack view hides code and exposes time",
      "code" not in result["view"] and result["view"]["time_left"] > 0
      and "turns_left" not in result["view"])
wrong = [str((int(digit) + 1) % active["symbols"]) for digit in active["code"]]
result = code_crack.guess(state, wrong, random.Random(11))
check("wrong guesses add numbered history without a turn counter",
      result["status"] == "active" and len(active["history"]) == 1
      and "turns_left" not in active)
active["deadline"] = time.time() - 1
check("server deadline marks Code Crack lost", code_crack.view(state)["status"] == "lost")
result = code_crack.guess(state, active["code"], random.Random(12))
check("guess after deadline is rejected", result["ok"] is False and result["status"] == "lost")

legacy = {"type": "code_crack", "target_level": 20, "code": list("123456"), "digits": 6,
          "symbols": 10, "turns_left": 2, "turns_max": 4, "hints_left": 0, "history": [],
          "revealed": [None] * 6, "status": "active", "started_at": time.time()}
legacy_state = {"active": legacy}
legacy_view = code_crack.view(legacy_state)
check("legacy session keeps its original code shape",
      legacy_view["digits"] == 6 and legacy_view["symbols"] == 10)
check("legacy migration preserves remaining/original time ratio",
      legacy["time_max"] == 60 and 25 <= legacy["deadline"] - time.time() <= 31
      and 0.45 <= engine.budget_ratio(legacy) <= 0.55
      and "turns_left" not in legacy)

state = st.default_state()
engine.start_puzzle(state, "code_crack", 1, random.Random(13))
state["consumables"] = {"extra_time": 1, "extra_turn": 1, "overclock": 1}
before = state["active"]["deadline"]
result = engine.use_consumable(state, "extra_time", random.Random(14))
check("Extra Time extends Code Crack deadline and maximum",
      result["ok"] and abs(state["active"]["deadline"] - before - 15) < 0.01
      and state["active"]["time_max"] >= 15)
result = engine.use_consumable(state, "extra_turn", random.Random(15))
check("Extra Turn no longer applies to Code Crack", result["ok"] is False)
before = state["active"]["deadline"]
result = engine.use_consumable(state, "overclock", random.Random(16))
check("Overclock doubles reward and cuts remaining time",
      result["ok"] and state["active"]["reward_mult"] == 2
      and state["active"]["deadline"] < before)

print("== Skills and gear follow timer mechanics ==")
base = st.default_state(); base["level"] = 10
logic = st.default_state(); logic["level"] = 10; logic["skills"] = {"logic": 2}
focus = st.default_state(); focus["level"] = 10; focus["skills"] = {"focus": 2}
check("Logic no longer changes Code Crack time",
      engine.budget(logic, "code_crack")["time"] == engine.budget(base, "code_crack")["time"])
check("Logic still boosts turn-based puzzles",
      engine.budget(logic, "circuit_route")["turns"] > engine.budget(base, "circuit_route")["turns"])
check("Focus boosts Code Crack and Grid Breach time",
      engine.budget(focus, "code_crack")["time"] == engine.budget(base, "code_crack")["time"] + 8
      and engine.budget(focus, "grid_breach")["time"] == engine.budget(base, "grid_breach")["time"] + 8)
check("consumable metadata matches timed and turn puzzles",
      "code_crack" in content.CONSUMABLES["extra_time"]["puzzles"]
      and "code_crack" not in content.CONSUMABLES["extra_turn"]["puzzles"])
gear_state = st.default_state(); gear_state["level"] = 10
gear_state["gear"] = [{"uid": "old", "id": "gear_turns", "name": "Old", "desc": "+1 guess"}]
gear_state["equipped"] = ["old"]
check("legacy Logic Lens now grants ten seconds",
      engine.budget(gear_state, "code_crack")["time"] == engine.budget(base, "code_crack")["time"] + 10)
check("public gear metadata refreshes stale descriptions",
      engine.gear_view(gear_state)[0]["desc"] == content.GEAR["gear_turns"]["desc"])

print("== Hint scarcity and reward penalty ==")
state = st.default_state(); state["skills"] = {"intuition": 3}
check("Intuition grants one free hint at every owned rank", engine.budget(state, "code_crack")["hints"] == 1)
check("Intuition rank three reduces penalty to four percent", engine.hint_penalty_per_hint(state) == 0.04)
state["skills"] = {"intuition": 1}
check("Intuition rank one has an immediate visible budget benefit",
      engine.budget(state, "code_crack")["hints"] == 1
      and engine.hint_penalty_per_hint(state) == 0.08)
state["skills"] = {"intuition": 2}
check("Intuition rank two keeps one hint and improves the penalty",
      engine.budget(state, "code_crack")["hints"] == 1
      and engine.hint_penalty_per_hint(state) == 0.06)
state = st.default_state(); state["skills"] = {"intuition": 1}
engine.start_puzzle(state, "code_crack", 1, random.Random(19))
first_intuition = engine.use_hint(state)
second_intuition = engine.use_hint(state)
check("Intuition free hint is usable once and still reduces rewards",
      first_intuition["ok"] and state["active"]["hints_left"] == 0
      and state["active"]["hints_used"] == 1
      and first_intuition["hint_reward_mult"] == 0.92 and not second_intuition["ok"])
check("hint multiplier has a 25 percent floor",
      engine.hint_reward_multiplier(state, {"hints_used": 99}) == 0.25)
check("Hint Chip is expensive and rare to drop",
      content.CONSUMABLES["hint"]["price"] == 400
      and content.CONSUMABLES["hint"]["craft"] == {"credits": 200, "data": 40}
      and content.CONSUMABLES["hint"]["drop_weight"] == 0.25)

state = st.default_state()
state["gear"] = [{"uid": "oracle", "id": "gear_hint"}]
state["equipped"] = ["oracle"]
state["consumables"] = {"hint": 1}
engine.start_puzzle(state, "code_crack", 1, random.Random(20))
check("Oracle Chip provides only one free hint", state["active"]["hints_left"] == 1)
first = engine.use_hint(state)
second = engine.use_hint(state)
check("free and chip hints both count toward penalty",
      first["ok"] and second["ok"] and second.get("used_chip")
      and state["active"]["hints_used"] == 2 and second["hint_reward_mult"] == 0.8)
state["active"]["revealed"] = list(state["active"]["code"])
state["consumables"]["hint"] = 1
failed_hint = engine.use_hint(state)
check("failed hint does not increment penalty or consume chip",
      failed_hint["ok"] is False and state["active"]["hints_used"] == 2
      and state["consumables"]["hint"] == 1)
state["active"]["no_hints"] = True
blocked = engine.use_hint(state)
check("No Hints modifier still blocks every hint",
      blocked["ok"] is False and state["active"]["hints_used"] == 2)


def rewarded(hints):
    state = st.default_state(); state["level"] = 5
    state["active"] = {"type": "code_crack", "target_level": 5, "status": "won",
                       "reward_mult": 1.0, "hints_used": hints}
    return engine.reward_puzzle(state, "code_crack", 5, random.Random(42))


base_reward = rewarded(0)
penalized_reward = rewarded(2)
check("two hints reduce credits and XP by twenty percent",
      penalized_reward["credits"] == int(base_reward["credits_before_hints"] * 0.8)
      and penalized_reward["xp"] == int(base_reward["xp_before_hints"] * 0.8))
check("hint penalty leaves data and crypto unchanged",
      penalized_reward["data"] == base_reward["data"]
      and penalized_reward["crypto"] == base_reward["crypto"])

class CaptureRng:
    def choices(self, population, weights, k):
        self.population = population
        self.weights = weights
        return [population[0]]


capture = CaptureRng()
engine.random_consumable(st.default_state(), capture)
check("weighted drops make hints four times rarer",
      capture.weights[0] == 0.25 and all(weight == 1.0 for weight in capture.weights[1:]))

print("== Mainframe carries hint usage between stages ==")
state = st.default_state(); state["level"] = 10; state["research"] = list(content.RESEARCH)
special = {"mainframe": {"tier": 5, "stage": 1, "stages": ["code_crack", "grid_breach"],
                         "date": "2026-01-01", "hints_used": 0}}
engine.start_puzzle(state, "code_crack", 5, random.Random(30), special=special)
state["active"]["hints_used"] = 2
state["active"]["status"] = "won"  # _settle advances only a completed stage
result = engine.advance_mainframe(state, random.Random(31))
check("Mainframe stage two inherits stage one hints",
      result["ok"] and state["active"]["type"] == "grid_breach"
      and state["active"]["hints_used"] == 2
      and engine.hint_reward_multiplier(state, state["active"]) == 0.8)

print("== Slots configuration and engine ==")
for bet in content.GOKAST_BETS:
    credit_ev = (bet["odds"].get("consolation", 0) / 100 * bet["consolation_credits"]
                 + bet["odds"].get("break_even", 0) / 100 * bet["price"]
                 + bet["odds"].get("jackpot", 0) / 100 * bet["jackpot_credits"])
    good_chance = (bet["odds"].get("jackpot", 0) + bet["odds"].get("consumable", 0) + sum(
        chance for outcome, chance in bet["odds"].items() if outcome.startswith("gear_")))
    check(f"{bet['id']} odds total 100 with positive house edge and rare good prizes",
          sum(bet["odds"].values()) == 100 and credit_ev < bet["price"] and good_chance <= 6)

bets = {bet["id"]: bet for bet in content.GOKAST_BETS}
check("Bronze is credits only with no consumable or permanent-gear outcome",
      not any(key == "consumable" or key.startswith("gear_") for key in bets["bronze"]["odds"])
      and bets["bronze"]["jackpot_data"] == 0 and bets["bronze"]["jackpot_crypto"] == 0)
check("Silver can award consumables but never permanent gear",
      bets["silver"]["odds"].get("consumable", 0) > 0
      and not any(key.startswith("gear_") for key in bets["silver"]["odds"]))
gold_gear_chance = sum(chance for key, chance in bets["gold"]["odds"].items() if key.startswith("gear_"))
check("Gold has a strictly higher permanent-gear chance than lower stakes",
      gold_gear_chance > 0 and bets["gold"]["odds"].get("consumable", 0) > 0
      and all(not any(key.startswith("gear_") for key in bets[tier]["odds"])
              for tier in ("bronze", "silver")))

state = st.default_state()
check("gokast rejects insufficient credits without charging",
      engine.play_gokast(state, "bronze", random.Random(40))["ok"] is False
      and state["credits"] == 0 and state["gokast"]["plays"] == 0)
check("gokast rejects unknown bets", engine.play_gokast(state, "unknown", random.Random(41))["ok"] is False)

for bet in content.GOKAST_BETS:
    state = st.default_state(); state["credits"] = 100000
    with patch("app.game.engine._weighted_outcome", return_value="jackpot"):
        result = engine.play_gokast(state, bet["id"], random.Random(42))["gokast"]
    check(f"{bet['id']} jackpot pays configured prizes and tracking",
          result["kind"] == "jackpot" and result["amount"] == bet["jackpot_credits"]
          and state["credits"] == 100000 - bet["price"] + bet["jackpot_credits"]
          and state["data"] == bet["jackpot_data"] and state["crypto"] == bet["jackpot_crypto"]
          and state["gokast"]["jackpots"] == 1 and state["gokast"]["wagered"] == bet["price"])

state = st.default_state(); state["credits"] = 1000
with patch("app.game.engine._weighted_outcome", return_value="break_even"):
    result = engine.play_gokast(state, "bronze", random.Random(43))["gokast"]
check("break-even returns exactly the stake", result["credit_return"] == 100 and state["credits"] == 1000)
state = st.default_state(); state["credits"] = 1000
with patch("app.game.engine._weighted_outcome", return_value="gear_rare"):
    response = engine.play_gokast(state, "bronze", random.Random(44))
check("Bronze rejects an out-of-tier gear result before charging",
      response.get("ok") is False and state["credits"] == 1000 and state["gokast"]["plays"] == 0)
state = st.default_state(); state["credits"] = 100000
with patch("app.game.engine._weighted_outcome", return_value="gear_rare"):
    result = engine.play_gokast(state, "gold", random.Random(44))["gokast"]
check("Gold rare gear uses the normal duplicate-aware gear grant",
      result["kind"] == "gear" and result["gear"]["rarity"] == "rare")
state = st.default_state(); state["credits"] = 10000
with patch("app.game.engine._weighted_outcome", return_value="consumable"):
    result = engine.play_gokast(state, "silver", random.Random(44))["gokast"]
check("Silver consumable prize grants one real single-use item",
      result["kind"] == "consumable" and result["payline"] == ["consumable"] * 3
      and state["consumables"].get(result["item_id"]) == 1 and result["item_name"])
state = st.default_state(); state["credits"] = 1000
with patch("app.game.engine._weighted_outcome", return_value="consumable"):
    response = engine.play_gokast(state, "bronze", random.Random(44))
check("Bronze rejects an out-of-tier consumable before charging",
      response.get("ok") is False and state["credits"] == 1000 and not state["consumables"])
with patch("app.game.engine._weighted_outcome", return_value="gear_epic"):
    response = engine.play_gokast(state, "silver", random.Random(44))
check("Silver rejects an out-of-tier permanent-gear result before charging",
      response.get("ok") is False and state["credits"] == 1000 and not state["gear"])

bad_bet = {"id": "bad", "name": "Bad", "icon": "x", "price": 100, "odds": {"nothing": -1}}
state = st.default_state(); state["credits"] = 1000
with patch.object(content, "GOKAST_BETS", [bad_bet]):
    result = engine.play_gokast(state, "bad", random.Random(45))
check("invalid gokast odds fail closed without charging", result["ok"] is False and state["credits"] == 1000)
bad_bet["odds"] = {"gear_impossible": 1}
with patch.object(content, "GOKAST_BETS", [bad_bet]):
    result = engine.play_gokast(state, "bad", random.Random(46))
check("empty gokast gear pool fails closed without charging", result["ok"] is False and state["credits"] == 1000)

for outcome in content.SLOT_CENTER_PATTERNS:
    bet = next(item for item in content.GOKAST_BETS if outcome in item["odds"])
    state = st.default_state(); state["credits"] = 100000
    with patch("app.game.engine._weighted_outcome", return_value=outcome):
        response = engine.play_gokast(state, bet["id"], random.Random(47))
    result = response.get("gokast") or {}
    reels = result.get("reels") or []
    shape = len(reels) == 3 and all(isinstance(reel, list) and len(reel) == 3 for reel in reels)
    center = [reel[1] for reel in reels] if shape else []
    matched = len(center) == 3 and center[0] == center[1] == center[2]
    outer_rows_ok = shape and all(len({reels[column][row] for column in range(3)}) > 1 for row in (0, 2))
    expected_kind = {"nothing": "nothing", "consolation": "credits", "break_even": "credits",
                     "jackpot": "jackpot", "consumable": "consumable", "gear_rare": "gear",
                     "gear_epic": "gear", "gear_legendary": "gear"}[outcome]
    if outcome == "nothing":
        payline_ok = not matched
    else:
        payline_ok = matched and content.SLOT_SYMBOLS[center[0]]["outcome"] == outcome
    check(f"{outcome} reels and payout agree on the center payline",
          response.get("ok") is True and shape and result.get("payline") == center
          and payline_ok and outer_rows_ok and result.get("kind") == expected_kind
          and result.get("win") == (outcome != "nothing"))

pair_patterns = dict(content.SLOT_CENTER_PATTERNS)
pair_patterns["nothing"] = [["cherry", "cherry", "lemon"]]
state = st.default_state(); state["credits"] = 1000
with patch.object(content, "SLOT_CENTER_PATTERNS", pair_patterns), \
        patch("app.game.engine._weighted_outcome", return_value="nothing"):
    response = engine.play_gokast(state, "bronze", random.Random(48))
result = response.get("gokast") or {}
check("a center-row pair is explicitly a losing Slots result",
      response.get("ok") is True and result.get("payline") == ["cherry", "cherry", "lemon"]
      and result.get("kind") == "nothing" and result.get("win") is False
      and result.get("credit_return") == 0 and state["credits"] == 900)

bad_patterns = dict(content.SLOT_CENTER_PATTERNS)
bad_patterns["jackpot"] = [["seven", "seven", "lemon"]]
state = st.default_state(); state["credits"] = 1000
with patch.object(content, "SLOT_CENTER_PATTERNS", bad_patterns), \
        patch("app.game.engine._weighted_outcome", return_value="jackpot"):
    response = engine.play_gokast(state, "bronze", random.Random(49))
check("mismatched reel configuration fails closed before charging",
      response.get("ok") is False and state["credits"] == 1000 and state["gokast"]["plays"] == 0)

bad_prize = dict(content.GOKAST_BETS[0])
bad_prize["id"] = "bad_prize"
bad_prize["jackpot_data"] = "not-a-number"
state = st.default_state(); state["credits"] = 1000
with patch.object(content, "GOKAST_BETS", [bad_prize]):
    response = engine.play_gokast(state, "bad_prize", random.Random(49))
check("invalid prize configuration fails closed before charging",
      response.get("ok") is False and state["credits"] == 1000 and state["gokast"]["plays"] == 0)

print("== API settlement, timeout abandon and frontend wiring ==")
with TestClient(app) as client:
    db.create_user("admin1", "adminpass123", is_admin=True)
    response = client.post("/api/login", json={"username": "admin1", "password": "adminpass123"})
    check("balance API login", response.status_code == 200)

    state = st.default_state(); state["level"] = 20; state["credits"] = 100000
    state["research"] = list(content.RESEARCH)
    db.save_game_state(1, state)
    response = client.get("/api/content")
    content_data = response.json()
    check("content API exposes three Slots bets and reel symbols",
          len(content_data.get("gokast_bets", [])) == 3
          and len(content_data.get("slot_reel_symbols", [])) == len(content.SLOT_SYMBOLS)
          and content_data.get("slot_symbols", {}).get("seven", {}).get("outcome") == "jackpot")
    with patch("app.game.engine._weighted_outcome", return_value="jackpot"):
        response = client.post("/api/gokast/play", json={"bet_id": "bronze"})
    slot_result = response.json().get("gokast", {})
    check("Slots API returns server reels, a matching payline and updated tracking",
          response.json().get("ok") and slot_result.get("kind") == "jackpot"
          and slot_result.get("payline") == [reel[1] for reel in slot_result.get("reels", [])]
          and slot_result.get("payline") == ["seven", "seven", "seven"]
          and response.json()["state"]["gokast"]["jackpots"] == 1)

    state = st.default_state()
    state["active"] = {
        "type": "circuit_route", "target_level": 1, "size": 2,
        "grid": [[circuit_route.E, circuit_route.S | circuit_route.W], [0, circuit_route.N]],
        "solution": [[0, 0], [0, 0]], "solution_path": [[0, 0], [0, 1], [1, 1]],
        "turns_left": 5, "turns_max": 5, "history": [], "hint": None, "hints_left": 0,
        "hints_used": 0, "status": "active", "started_at": int(time.time()),
    }
    db.save_game_state(1, state)
    response = client.get("/api/state")
    first = response.json()
    credits_after_circuit_win = first["state"]["resources"]["credits"]
    check("GET state settles an already connected Circuit Route with powered-route details",
          first.get("reward") is not None and first["state"]["active"]["status"] == "won"
          and first["state"]["active"]["rewarded"] is True
          and first["state"]["active"]["connected"] is True
          and first["state"]["active"]["powered"] == [[0, 0], [0, 1], [1, 1]]
          and first["state"]["stats"]["breaches_won"] == 1)
    response = client.get("/api/state")
    second = response.json()
    check("Circuit Route tick reward is granted exactly once",
          second.get("reward") is None and second["state"]["resources"]["credits"] == credits_after_circuit_win
          and second["state"]["stats"]["breaches_won"] == 1)

    state = st.default_state()
    state["research"] = list(content.RESEARCH)
    state["active"] = {
        "type": "circuit_route", "target_level": 1, "size": 2,
        "grid": [[circuit_route.E, circuit_route.S | circuit_route.W], [0, circuit_route.N]],
        "solution": [[0, 0], [0, 0]], "solution_path": [[0, 0], [0, 1], [1, 1]],
        "turns_left": 5, "turns_max": 5, "history": [], "hint": None, "hints_left": 0,
        "hints_used": 2, "reward_mult": 2.0, "modifier": "bonus", "bonus": True,
        "status": "active", "started_at": int(time.time()),
    }
    db.save_game_state(1, state)
    with patch("app.game.engine.reward_puzzle", wraps=engine.reward_puzzle) as reward_mock:
        response = client.post("/api/puzzle/start", json={"type": "code_crack", "target_level": 1})
    payload = response.json()
    reward = payload.get("reward") or {}
    repeated = client.get("/api/state").json()
    check("start after a pending win rewards the replaced puzzle with its own context",
          payload.get("ok") is True and reward.get("hints_used") == 2
          and reward.get("hint_reward_mult") == 0.8 and reward.get("reward_mult") == 2.0
          and reward.get("bonus_crypto") == 2 and payload["state"]["active"]["type"] == "code_crack"
          and payload["state"]["active"]["hints_used"] == 0
          and payload["state"]["stats"]["breaches_won"] == 1
          and reward_mock.call_args.kwargs.get("active_override", {}).get("hints_used") == 2
          and repeated.get("reward") is None and repeated["state"]["stats"]["breaches_won"] == 1)

    state = st.default_state()
    state["level"] = 5
    state["research"] = list(content.RESEARCH)
    state["mainframe_last"] = ""
    state["active"] = {
        "type": "circuit_route", "target_level": 5, "size": 2,
        "grid": [[circuit_route.E, circuit_route.S | circuit_route.W], [0, circuit_route.N]],
        "solution": [[0, 0], [0, 0]], "solution_path": [[0, 0], [0, 1], [1, 1]],
        "turns_left": 5, "turns_max": 5, "history": [], "hint": None, "hints_left": 0,
        "hints_used": 1, "reward_mult": 1.0, "status": "active", "started_at": int(time.time()),
        "mainframe": {"tier": 5, "stage": 1, "stages": ["circuit_route", "logic_lock"],
                      "date": engine._utc_date(), "hints_used": 1},
    }
    db.save_game_state(1, state)
    response = client.post("/api/mainframe/start")
    payload = response.json()
    check("an unfinished Mainframe cannot be replaced without advancing its old stage",
          payload.get("ok") is False and "Finish the current Mainframe" in payload.get("error", "")
          and payload.get("mainframe_stage") == 2
          and payload["state"]["active"]["type"] == "logic_lock"
          and payload["state"]["active"]["mainframe"]["stage"] == 2
          and payload["state"]["stats"]["breaches_won"] == 0
          and db.load_game_state(1)["mainframe_last"] == "")

    state = st.default_state()
    state["level"] = 5
    state["research"] = list(content.RESEARCH)
    state["mainframe_last"] = engine._utc_date()
    state["active"] = {
        "type": "circuit_route", "target_level": 5, "size": 2,
        "grid": [[circuit_route.E, circuit_route.S | circuit_route.W], [0, circuit_route.N]],
        "solution": [[0, 0], [0, 0]], "solution_path": [[0, 0], [0, 1], [1, 1]],
        "turns_left": 5, "turns_max": 5, "history": [], "hint": None, "hints_left": 0,
        "hints_used": 1, "reward_mult": 1.0, "status": "active", "started_at": int(time.time()),
        "mainframe": {"tier": 5, "stage": 1, "stages": ["circuit_route", "logic_lock"],
                      "date": engine._utc_date(), "hints_used": 1},
    }
    db.save_game_state(1, state)
    response = client.post("/api/puzzle/abandon")
    payload = response.json()
    check("abandon settling a Mainframe stage preserves the advanced active stage",
          payload.get("mainframe_stage") == 2
          and payload["state"]["active"]["type"] == "logic_lock"
          and payload["state"]["active"]["mainframe"]["stage"] == 2
          and db.load_game_state(1)["active"] is not None
          and db.load_game_state(1)["mainframe_last"] == engine._utc_date())

    state = st.default_state(); state["credits"] = 1000
    engine.start_puzzle(state, "code_crack", 1, random.Random(50))
    state["active"]["modifier"] = "honeypot"
    state["active"]["deadline"] = time.time() - 1
    db.save_game_state(1, state)
    response = client.post("/api/puzzle/abandon")
    check("abandon settles a fresh timeout before clearing active",
          response.json().get("lost") is True and response.json()["loss"]["credits_lost"] == 100
          and response.json()["state"]["active"] is None and db.load_game_state(1)["credits"] == 900)
    response = client.post("/api/puzzle/abandon")
    check("second abandon cannot charge the same timeout twice",
          response.json().get("lost") is None and db.load_game_state(1)["credits"] == 900)

    state = st.default_state(); state["credits"] = 1000
    engine.start_puzzle(state, "code_crack", 1, random.Random(51))
    state["active"]["modifier"] = "honeypot"
    state["active"]["deadline"] = time.time() - 1
    db.save_game_state(1, state)
    response = client.post("/api/puzzle/guess", json={"guess": state["active"]["code"]})
    check("guess-after-timeout response includes visible loss details",
          response.json().get("ok") is False and response.json().get("lost") is True
          and response.json()["loss"]["credits_lost"] == 100)

    state = st.default_state(); state["credits"] = 1000
    engine.start_puzzle(state, "code_crack", 1, random.Random(52))
    state["active"]["modifier"] = "honeypot"
    state["active"]["deadline"] = time.time() - 1
    db.save_game_state(1, state)
    response = client.post("/api/puzzle/start", json={"type": "code_crack", "target_level": 1})
    check("starting after timeout settles old loss and starts new puzzle",
          response.json().get("ok") is True and response.json().get("lost") is True
          and response.json()["loss"]["credits_lost"] == 100
          and response.json()["state"]["active"]["status"] == "active"
          and db.load_game_state(1)["credits"] == 900)
    response = client.get("/api/state")
    check("replaced timeout is not charged twice", response.json().get("lost") is None
          and db.load_game_state(1)["credits"] == 900)

    state = st.default_state(); state["credits"] = 1000
    engine.start_puzzle(state, "code_crack", 1, random.Random(53))
    state["active"]["modifier"] = "honeypot"
    state["active"]["deadline"] = time.time() - 1
    state["consumables"]["hint"] = 1
    db.save_game_state(1, state)
    response = client.post("/api/puzzle/hint")
    check("hint after timeout returns loss without charging a hint",
          response.json().get("ok") is False and response.json().get("lost") is True
          and response.json()["loss"]["credits_lost"] == 100
          and response.json()["state"]["active"]["hints_used"] == 0
          and db.load_game_state(1)["credits"] == 900)

    migrated = st.default_state()
    del migrated["gokast"]
    st.migrate(migrated)
    check("old saves gain gokast tracking defaults", migrated["gokast"] == {"plays": 0, "jackpots": 0, "wagered": 0})

js = open("app/static/js/game.js", encoding="utf-8").read()
html = open("app/static/index.html", encoding="utf-8").read()
check("poll avoids unchanged full puzzle renders",
      "function puzzlePollSignature" in js and "delete comparable.time_left" in js
      and "previousSignature !== puzzlePollSignature" in js)
check("Code Crack preserves history and page scroll",
      "data-cc-history" in js and "historyState.scrollTop" in js
      and "window.scrollTo(0, pageScroll)" in js and "cc-history-row" in js)
check("loss and reconnect reward notifications are independent from modal display",
      "if (data.lost)" in js and "refreshState().then(data => applyResult(data))" in js
      and "let initial = window.BreachTheme" in js and "else initial = await refreshState()" in js
      and "initial.reward" in js and "initial.lost" in js
      and "initial.mainframe_stage" in js and "data.mainframe_stage" in js
      and "function applyStartResponse" in js and "applyStartResponse(data)" in js)
css = open("app/static/css/style.css", encoding="utf-8").read()
check("Slots has a separate desktop and mobile menu tab",
      'data-tab="slots"' in html and 'id="tab-slots"' in html and 'id="slots-list"' in html
      and 'slots: "🎰 Slots"' in js and 'G.currentTab === "slots") renderSlots()' in js
      and 'id="gokast-panel"' not in html)
check("Slots frontend has three animated reels sequential stops and a double-click guard",
      all(marker in js for marker in ("function renderSlotMachine", "async function playSlots",
                                      "G.gokastPlaying", "G.slotsSpinning = [true, true, true]",
                                      "for (let index = 0; index < 3; index++)",
                                      "G.slotsReels[index] = result.reels[index].slice()",
                                      "previousReels", "function showSlotsModal", "function slotOddsText"))
      and "slot-reel-strip.spinning" in css and "@keyframes slot-reel-spin" in css
      and "prefers-reduced-motion" in css)
check("Slots UI explains that only three center symbols pay and pairs do not",
      "CENTER PAYLINE" in html and "A pair does not pay" in js
      and "Only three identical symbols" in html and "result.payline" in js)
check("Slots stakes are side-by-side buttons with comparison details below",
      'class="slots-bet-grid"' in js and 'class="slots-bet-details"' in js
      and js.index('class="slots-bet-grid"') < js.index('class="slots-bet-details"')
      and "data-slot-detail-id" in js
      and ".slots-bet-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr));" in css
      and "@media (max-width: 700px)" in css)
check("Circuit Route frontend exposes powered links and fixed endpoints",
      all(marker in js for marker in ("function circuitDirections", "data-powered=", "data-links=",
                                      "data-fixed=", "fixed_endpoints", "a.connected", "a.link_count",
                                      "circuit-legend-powered", "SOURCE and SINK are fixed endpoints")))
check("Circuit Route frontend renders inert blocked cells and long-route information",
      all(marker in js for marker in ("blockedCells", "data-blocked=", "circuit-blocked-mark",
                                      "Blocked cells cannot be rotated", "route_length", "circuit-legend-blocked"))
      and ".circuit-cell.blocked" in css)
check("Slots frontend shows consumable prizes and all three reward tiers",
      all(marker in js for marker in ("consumable: { icon:", "result.kind === \"consumable\"",
                                      "consumableText", "gearKeys", "Permanent gear"))
      and all(marker in html for marker in ("Bronze (100 cr): credits only", "Silver (500 cr):",
                                            "Gold (2500 cr):", "2.5%", "1.5% total")))
check("Slots defers any settled puzzle result until its result modal closes",
      all(marker in js for marker in ("pendingResult: null", "G.pendingResult = responseData",
                                      "setTimeout(() => applyResult(pending), 0)")))
check("help explains Intuition's real free hint and blocked Circuit cells",
      "Intuition rank 1 gives one free hint per puzzle" in html
      and "dashed cells marked <b>×</b> are unusable" in html
      and "timer multiplier never drops below 75%" in html)
check("help explains every puzzle, hint penalties, Slots and fixed Circuit endpoints",
      all(marker in html for marker in ("3–5 digits", "Hint reward penalty", 'id="help-slots"',
                                        'id="help-code-crack"', 'id="help-grid-breach"',
                                        'id="help-signal-sequence"', 'id="help-circuit-route"',
                                        'id="help-logic-lock"', 'id="help-packet-path"',
                                        "both neighbouring tiles point at each other",
                                        "Straight tiles do rotate", "SOURCE and SINK never rotate")))

print(f"\nPASSED: {passed} FAILED: {failed}")
sys.exit(1 if failed else 0)
