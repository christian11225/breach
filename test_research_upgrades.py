#!/usr/bin/env python3
"""Regression tests for repeatable Research ranks, effects and save migration."""
import os
import random
import sys

sys.path.insert(0, ".")
os.environ["BREACH_DB"] = "/tmp/test_breach_research.db"
os.environ["TURNSTILE_SECRET"] = ""
os.environ["COOKIE_SECURE"] = "0"
if os.path.exists("/tmp/test_breach_research.db"):
    os.remove("/tmp/test_breach_research.db")

from fastapi.testclient import TestClient
from app.main import app
from app import database as db
from app.game import content, engine, state as st

passed = failed = 0


def check(name, condition):
    global passed, failed
    if condition:
        passed += 1
        print(f"  ✓ {name}")
    else:
        failed += 1
        print(f"  ✗ FAIL: {name}")


def fresh(level=30, data=1000000, credits=100000):
    state = st.default_state()
    state["level"] = level
    state["data"] = data
    state["credits"] = credits
    state["research"] = list(content.RESEARCH)
    return state


def ranked(state, item_id, rank):
    state.setdefault("research_ranks", {})[item_id] = rank
    return state


print("== content and descriptions ==")
upgrades = {key: item for key, item in content.RESEARCH.items() if item.get("max_rank", 1) > 1}
one_time = {key: item for key, item in content.RESEARCH.items() if item.get("max_rank", 1) == 1}
check("Research contains 26 entries", len(content.RESEARCH) == 26)
check("Research contains 8 repeatable upgrades and 18 one-time unlocks", len(upgrades) == 8 and len(one_time) == 18)
check("every item has a clear name, description, level and cost",
      all(item.get("name") and len(item.get("desc", "")) >= 60 and item.get("level", 0) > 0 and item.get("data", 0) > 0
          for item in content.RESEARCH.values()))
check("every upgrade has rising cost, rising level and an effect template",
      all(item.get("cost_mult", 1) > 1 and item.get("level_step", 0) > 0 and item.get("per_rank", 0) > 0
          and "{total}" in item.get("effect_template", "") for item in upgrades.values()))
check("research targets reference real puzzles, modifiers and consumables",
      all((item["kind"] == "puzzle" and item["target"] in content.PUZZLE_TYPES) or
          (item["kind"] == "modifier" and item["target"] in content.MODIFIERS) or
          (item["kind"] == "blueprint" and item["target"] in content.CONSUMABLES) or
          item["kind"] == "upgrade" for item in content.RESEARCH.values()))
check("all consumable blueprint references are valid",
      all(not item.get("blueprint") or item["blueprint"] in content.RESEARCH for item in content.CONSUMABLES.values()))
check("all modifier research references are valid",
      all(not item.get("research") or item["research"] in content.RESEARCH for item in content.MODIFIERS.values()))
check("new-player unlock pacing is slower", content.RESEARCH["unlock_signal"]["level"] == 5
      and content.RESEARCH["unlock_signal"]["data"] == 600
      and content.RESEARCH["unlock_packet"]["level"] == 20
      and content.RESEARCH["unlock_packet"]["data"] == 12000)
check("one-time research is a substantial long-term data sink", sum(item["data"] for item in one_time.values()) >= 70000)
check("advanced blueprint items remain single-use consumables",
      all(content.CONSUMABLES[item_id].get("blueprint") == blueprint and content.CONSUMABLES[item_id].get("amount", 0) > 0
          for item_id, blueprint in (("time_plus", "bp_time_plus"), ("turn_plus", "bp_turn_plus"),
                                     ("life_plus", "bp_life_plus"), ("scan_plus", "bp_scan_plus"),
                                     ("slow_plus", "bp_slow_plus"))))

print("== save migration and rank purchases ==")
legacy = st.default_state()
legacy["version"] = 2
legacy["research"] = ["unlock_signal", "bp_slow", "unlock_signal"]
del legacy["research_ranks"]
legacy = st.migrate(legacy)
check("legacy saves migrate to version 3 with an empty rank map",
      legacy["version"] == 3 and legacy["research_ranks"] == {})
check("legacy one-time unlocks are preserved and deduplicated",
      legacy["research"] == ["unlock_signal", "bp_slow"] and engine.has_research(legacy, "unlock_signal"))
check("legacy saves start repeatable upgrades at rank zero", engine.research_rank(legacy, "upgrade_reroll") == 0)
legacy["research_ranks"] = {"upgrade_reroll": "bad", "upgrade_scanner": -4, "upgrade_daily": "3"}
legacy = st.migrate(legacy)
check("invalid ranks are sanitized without damaging valid ranks",
      "upgrade_reroll" not in legacy["research_ranks"] and engine.research_rank(legacy, "upgrade_scanner") == 0
      and engine.research_rank(legacy, "upgrade_daily") == 3)

state = fresh(level=6, data=600)
state["research"] = []
state["research_ranks"] = {}
view = next(item for item in engine.research_view(state) if item["id"] == "upgrade_reroll")
check("rank zero view shows first cost, level and next effect",
      view["rank"] == 0 and view["data"] == 600 and view["level"] == 6 and "8%" in view["next_effect"])
result = engine.research_item(state, "upgrade_reroll")
check("first repeatable rank purchases successfully",
      result.get("ok") is True and result.get("rank") == 1 and result.get("spent") == 600 and state["data"] == 0)
check("repeatable rank is stored separately from one-time unlocks",
      engine.research_rank(state, "upgrade_reroll") == 1 and "upgrade_reroll" not in state["research"])
view = next(item for item in engine.research_view(state) if item["id"] == "upgrade_reroll")
check("rank one view shows current and next effects plus scaling requirements",
      view["level"] == 9 and view["data"] == 990 and "8%" in view["current_effect"] and "16%" in view["next_effect"])
state["data"] = 5000
result = engine.research_item(state, "upgrade_reroll")
check("next rank cannot be bought before its level requirement",
      result.get("ok") is False and "level 9" in result.get("error", "") and state["data"] == 5000)
state["level"] = 9
state["data"] = 989
result = engine.research_item(state, "upgrade_reroll")
check("next rank cannot be bought without enough data",
      result.get("ok") is False and "990" in result.get("error", "") and state["data"] == 989)
state["data"] = 990
result = engine.research_item(state, "upgrade_reroll")
check("second rank charges the increased price", result.get("ok") is True and result.get("rank") == 2 and state["data"] == 0)
ranked(state, "upgrade_reroll", 5)
state["data"] = 50000
result = engine.research_item(state, "upgrade_reroll")
view = next(item for item in engine.research_view(state) if item["id"] == "upgrade_reroll")
check("maximum rank rejects another purchase without charging",
      result.get("ok") is False and state["data"] == 50000 and view["maxed"] is True and view["next_effect"] == "")
check("unknown research is rejected", engine.research_item(state, "not_real").get("ok") is False)

state = fresh(level=5, data=600)
state["research"] = []
result = engine.research_item(state, "unlock_signal")
check("one-time unlock still uses the legacy research list",
      result.get("ok") is True and "unlock_signal" in state["research"] and engine.has_research(state, "unlock_signal"))
result = engine.research_item(state, "unlock_signal")
check("one-time unlock cannot be purchased twice", result.get("ok") is False and state["data"] == 0)

print("== upgrade effects ==")
state = fresh(level=20)
base_reroll = content.REROLL_BASE_DATA + 20 * content.REROLL_DATA_PER_LEVEL
check("reroll rank zero preserves the original cost", engine.reroll_cost(state) == base_reroll)
ranked(state, "upgrade_reroll", 2)
check("reroll rank two applies exactly 16% discount", engine.reroll_cost(state) == int(base_reroll * 0.84 + 0.5))
ranked(state, "upgrade_reroll", 5)
check("reroll maximum rank applies exactly 40% discount", engine.reroll_cost(state) == int(base_reroll * 0.60 + 0.5))
base_scan = content.SCAN_BASE_DATA + 20 * content.SCAN_DATA_PER_LEVEL
ranked(state, "upgrade_scanner", 5)
check("scanner maximum rank applies exactly 40% discount", engine.scan_cost(state) == int(base_scan * 0.60 + 0.5))
state["skills"] = {"focus": 2}
ranked(state, "upgrade_respec", 5)
check("respec maximum rank applies exactly 50% discount", engine.respec_cost(state) == 100)

state = fresh()
ranked(state, "upgrade_crafting", 5)
costs = engine.craft_costs(state, "slow_motion")
check("crafting maximum rank discounts both currencies by 20%",
      costs == {"credits": 80, "data": 16})
state["credits"] = 1000
state["data"] = 1000
result = engine.craft_consumable(state, "slow_motion")
check("crafting charges the discounted server-side cost",
      result.get("ok") is True and result.get("spent_credits") == 80 and result.get("spent_data") == 16
      and state["credits"] == 920 and state["data"] == 984 and state["consumables"].get("slow_motion") == 1)

state = fresh()
state["gear"] = [{"uid": "existing", "id": "gear_time"}]
ranked(state, "upgrade_salvage", 5)
duplicate = engine.grant_gear(state, "gear_time", random.Random(1))
check("salvage maximum rank gives 50% more duplicate-gear data",
      duplicate.get("duplicate") is True and duplicate.get("data") == 90 and state["data"] == 1000090)
state = fresh()
state["gear"] = [{"uid": "existing", "id": "gear_time"}]
duplicate = engine.grant_gear(state, "gear_time", random.Random(1))
check("salvage rank zero preserves original duplicate value", duplicate.get("data") == 60)


def daily_result(rank):
    state = fresh()
    ranked(state, "upgrade_daily", rank)
    before_data, before_crypto = state["data"], state["crypto"]
    active = {"target_level": 10, "daily": {"date": engine._utc_date()}}
    result = engine.record_daily(state, active)
    return result, state["data"] - before_data, state["crypto"] - before_crypto


base_daily, _, _ = daily_result(0)
boosted_daily, data_delta, crypto_delta = daily_result(5)
check("daily rank zero preserves original bonus", base_daily["crypto"] == 5 and base_daily["data"] == 75)
check("daily maximum rank adds 75% data and crypto",
      boosted_daily["crypto"] == 9 and boosted_daily["data"] == 131
      and data_delta == 131 and crypto_delta == 9 and boosted_daily["research_mult"] == 1.75)


def target_counts(rank, seed):
    state = fresh(level=20)
    ranked(state, "upgrade_targets", rank)
    state["target_seed"] = seed
    targets = engine.targets(state)
    return {ptype: sum(1 for target in targets if target["type"] == ptype) for ptype in content.PUZZLE_TYPES}


for rank in (0, 1, 2):
    maximums = {ptype: 0 for ptype in content.PUZZLE_TYPES}
    for seed in range(1, 80):
        counts = target_counts(rank, seed)
        for ptype, count in counts.items():
            maximums[ptype] = max(maximums[ptype], count)
    check(f"Target Uplink rank {rank} can provide {4 + rank} choices for every puzzle",
          all(count == 4 + rank for count in maximums.values()))

print("== paid scan snapshots ==")
scan_case = False
for seed in range(1, 80):
    state = fresh(level=20)
    state["target_seed"] = seed
    target = next((target for target in engine.targets(state) if target.get("modifier_id")), None)
    if not target:
        continue
    key, original = target["key"], target["modifier_id"]
    state["scanned_targets"].append(key)
    state["scanned_modifiers"][key] = original
    ranked(state, "upgrade_targets", 2)
    preserved = next((target for target in engine.targets(state) if target["key"] == key), None)
    control = fresh(level=20)
    control["target_seed"] = seed
    ranked(control, "upgrade_targets", 2)
    unprotected = next((target for target in engine.targets(control) if target["key"] == key), None)
    if preserved and unprotected and unprotected.get("modifier_id") != original:
        scan_case = preserved.get("modifier_id") == original and preserved.get("scanned") is True
        break
check("Target Uplink cannot launder a paid scan into a different modifier", scan_case)

legacy = fresh(level=20)
legacy["target_seed"] = 2
target = next(target for target in engine.targets(legacy) if target.get("modifier_id"))
key, original = target["key"], target["modifier_id"]
legacy["scanned_targets"] = [key]
del legacy["scanned_modifiers"]
legacy = st.migrate(legacy)
check("legacy scan migration waits for a board snapshot", legacy["scanned_modifiers"] is None)
engine.targets(legacy)
check("first board view preserves the legacy paid modifier",
      legacy["scanned_modifiers"].get(key) == original)
ranked(legacy, "upgrade_targets", 2)
preserved = next((target for target in engine.targets(legacy) if target["key"] == key), None)
check("legacy snapshot also survives later board changes",
      preserved is not None and preserved.get("modifier_id") == original and preserved.get("scanned") is True)


def clean_reward(rank, hints):
    state = fresh(level=10)
    ranked(state, "upgrade_clean_data", rank)
    active = {"reward_mult": 1.0, "hints_used": hints}
    result = engine.reward_puzzle(state, "code_crack", 5, random.Random(42), active_override=active)
    return result


base_clean = clean_reward(0, 0)
boosted_clean = clean_reward(5, 0)
check("clean-data maximum rank adds 15% data on a zero-hint win",
      boosted_clean["data"] == int(base_clean["data"] * 1.15 + 0.5)
      and boosted_clean["clean_data_bonus"] == boosted_clean["data"] - base_clean["data"])
check("clean-data upgrade does not change credits or XP",
      boosted_clean["credits"] == base_clean["credits"] and boosted_clean["xp"] == base_clean["xp"])
base_hinted = clean_reward(0, 1)
boosted_hinted = clean_reward(5, 1)
check("using a hint removes the clean-data bonus", boosted_hinted["data"] == base_hinted["data"]
      and boosted_hinted["clean_data_bonus"] == 0)

print("== new modifier and consumables ==")
lockdown = content.MODIFIERS["lockdown"]
check("Lockdown has clear budget, hint and reward rules",
      lockdown["budget_mult"] == 0.8 and lockdown["no_hints"] is True and lockdown["reward_mult"] == 1.8)
found_lockdown = False
for seed in range(1, 80):
    state = fresh(level=20)
    state["research"] = [key for key, item in content.RESEARCH.items() if item["kind"] == "puzzle"] + ["mod_lockdown"]
    state["target_seed"] = seed
    target = next((target for target in engine.targets(state) if target.get("modifier_id") == "lockdown"), None)
    if target:
        result = engine.start_puzzle(state, target["type"], target["target_level"], random.Random(7), modifier_id="lockdown")
        found_lockdown = result.get("ok") is True and state["active"].get("no_hints") is True \
            and state["active"].get("reward_mult") == 1.8
        break
check("researched Lockdown can be assigned and started with its rules", found_lockdown)


def consumable_state(puzzle_type, item_id):
    state = fresh(level=20)
    state["consumables"] = {item_id: 1}
    result = engine.start_puzzle(state, puzzle_type, 1, random.Random(11))
    assert result.get("ok"), (puzzle_type, result)
    return state


state = consumable_state("code_crack", "time_plus")
before = state["active"]["deadline"]
maximum = state["active"]["time_max"]
result = engine.use_consumable(state, "time_plus")
check("Chrono Surge adds 45 seconds once", result.get("ok") is True
      and abs(state["active"]["deadline"] - before - 45) < 0.01 and state["active"]["time_max"] == maximum + 45
      and "time_plus" not in state["consumables"])
state = consumable_state("logic_lock", "turn_plus")
left, maximum = state["active"]["turns_left"], state["active"]["turns_max"]
result = engine.use_consumable(state, "turn_plus")
check("Turn Capacitor adds four attempts once", result.get("ok") is True
      and state["active"]["turns_left"] == left + 4 and state["active"]["turns_max"] == maximum + 4)
state = consumable_state("signal_sequence", "life_plus")
left, maximum = state["active"]["lives_left"], state["active"]["lives_max"]
result = engine.use_consumable(state, "life_plus")
check("Life Support adds two lives once", result.get("ok") is True
      and state["active"]["lives_left"] == left + 2 and state["active"]["lives_max"] == maximum + 2)
state = consumable_state("packet_path", "scan_plus")
left, maximum = state["active"]["scans_left"], state["active"]["scans_max"]
result = engine.use_consumable(state, "scan_plus")
check("Scan Array adds four scans once", result.get("ok") is True
      and state["active"]["scans_left"] == left + 4 and state["active"]["scans_max"] == maximum + 4)
state = consumable_state("signal_sequence", "slow_plus")
speed = state["active"]["speed_ms"]
playback = state["active"]["playback_id"]
result = engine.use_consumable(state, "slow_plus")
check("Time Dilation adds 600ms and replays at the new speed once", result.get("ok") is True
      and state["active"]["speed_ms"] == speed + 600 and state["active"]["playback_id"] == playback + 1
      and result.get("playback_id") == playback + 1)

print("== Overclock floor protection ==")
state = fresh()
state["active"] = {"type": "logic_lock", "status": "active", "turns_left": 1, "turns_max": 10, "reward_mult": 1.0}
state["consumables"] = {"overclock": 1}
result = engine.use_consumable(state, "overclock")
check("Overclock cannot double rewards at the one-turn floor",
      result.get("ok") is False and state["active"]["reward_mult"] == 1.0
      and state["active"]["turns_left"] == 1 and state["consumables"].get("overclock") == 1)
state["active"]["turns_left"] = 2
result = engine.use_consumable(state, "overclock")
check("Overclock at two turns sacrifices a real turn", result.get("ok") is True
      and state["active"]["turns_left"] == 1 and state["active"]["reward_mult"] == 2.0)
state["consumables"] = {"overclock": 1}
result = engine.use_consumable(state, "overclock")
check("a second Overclock at one turn is rejected without a free multiplier or chip loss",
      result.get("ok") is False and state["active"]["reward_mult"] == 2.0
      and state["consumables"].get("overclock") == 1)
state["active"] = {"type": "signal_sequence", "status": "active", "lives_left": 1, "lives_max": 3, "reward_mult": 1.0}
state["consumables"] = {"overclock": 1}
result = engine.use_consumable(state, "overclock")
check("Overclock cannot double rewards at the one-life floor",
      result.get("ok") is False and state["active"]["reward_mult"] == 1.0
      and state["active"]["lives_left"] == 1 and state["consumables"].get("overclock") == 1)

print("== API and frontend ==")
with TestClient(app) as client:
    db.create_user("research", "researchpass123")
    user = db.get_user_by_username("research")
    client.post("/api/login", json={"username": "research", "password": "researchpass123"})
    db.save_game_state(user["id"], fresh())
    response = client.post("/api/research", json={"item_id": "upgrade_reroll"})
    payload = response.json()
    check("research API buys a repeatable rank",
          response.status_code == 200 and payload.get("ok") is True and payload.get("rank") == 1
          and payload["state"]["research_ranks"].get("upgrade_reroll") == 1)
    check("public state includes exact crafting costs for every consumable",
          len(payload["state"].get("craft_costs", {})) == len(content.CONSUMABLES))
    response = client.get("/api/research")
    items = response.json().get("items", [])
    item = next((item for item in items if item["id"] == "upgrade_reroll"), {})
    check("research API returns rank, current effect, next effect and scaling cost",
          len(items) == 26 and item.get("rank") == 1 and item.get("data") == 990 and item.get("level") == 9
          and bool(item.get("current_effect")) and bool(item.get("next_effect")))

js = open("app/static/js/game.js", encoding="utf-8").read()
html = open("app/static/index.html", encoding="utf-8").read()
css = open("app/static/css/style.css", encoding="utf-8").read()
check("Research frontend has filters, groups, rank pips and current/next effects",
      all(marker in js for marker in ('researchFilter: "all"', 'action === "research-filter"', "data-research-id",
                                      "current_effect", "next_effect", "research-pips", "research-summary"))
      and all(marker in html for marker in ('data-filter="upgrade"', 'data-filter="unlock"', 'data-filter="blueprint"',
                                            'id="research-summary"', 'id="help-research"')))
check("all advanced consumables have puzzle UI buttons and no-hints is explicit",
      all(item_id in js for item_id in ("time_plus", "turn_plus", "life_plus", "scan_plus", "slow_plus"))
      and "hideEmpty = false" in js and "active.no_hints" in js and "Hints disabled" in js)
check("Research styling and Shop craft-cost markers exist",
      all(marker in css for marker in (".research-filters", ".research-effect", ".research-next", ".research-requirements",
                                      ".research-buy-row button.btn"))
      and "craft_costs" in js)

print(f"\nPASSED: {passed} FAILED: {failed}")
sys.exit(1 if failed else 0)
