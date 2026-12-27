#!/usr/bin/env python3
"""Standalone tests for the signal_sequence and logic_lock puzzle modules.
Run from anywhere: python test_puzzle_signal_logic.py"""
import sys, os, random, itertools
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.game import content
from app.game.puzzles import signal_sequence, logic_lock

passed = failed = 0
def check(name, cond):
    global passed, failed
    if cond:
        passed += 1; print(f"  ✓ {name}")
    else:
        failed += 1; print(f"  ✗ FAIL: {name}")


def fresh_signal(target_level=1, budget=None, seed=42):
    state = {}
    bud = {"lives": 2, "replays": 1, "hints": 1} if budget is None else budget
    res = signal_sequence.start(state, target_level, bud, random.Random(seed))
    return state, res


def fresh_logic(target_level=1, budget=None, seed=7):
    state = {}
    bud = {"turns": 3, "hints": 1} if budget is None else budget
    res = logic_lock.start(state, target_level, bud, random.Random(seed))
    return state, res


def chain_matches(active, combo):
    """How many table rows a gate combo reproduces."""
    return sum(1 for row in active["table"]
               if logic_lock.run_chain(list(combo), row["inputs"]) == row["output"])


# ============================ signal_sequence ============================
print("== signal_sequence start & view ==")
state, res = fresh_signal()
a = state["active"]
d1 = content.target_difficulty("signal_sequence", 1)
check("start ok", res.get("ok") is True)
check("start returns view", res.get("view", {}).get("type") == "signal_sequence")
check("active stored on state", a is not None and a["type"] == "signal_sequence")
check("target_level stored", a["target_level"] == 1)
check("status active", a["status"] == "active")
check("started_at is int", isinstance(a["started_at"], int))
check("sequence length from difficulty", len(a["sequence"]) == d1["length"])
check("sequence colors in range",
      all(isinstance(c, int) and 0 <= c < d1["colors"] for c in a["sequence"]))
check("lives from budget", a["lives_left"] == 2 and a["lives_max"] == 2)
check("replays from budget", a["replays_left"] == 1)
check("speed_ms from difficulty", a["speed_ms"] == d1["speed_ms"])
check("playback_id starts at 1", a["playback_id"] == 1)
check("position starts at 0", a["position"] == 0)
check("hint starts None", a["hint"] is None)
check("hints_left from budget", a["hints_left"] == 1)
v = signal_sequence.view(state)
for key in ("sequence", "position", "lives_left", "lives_max", "replays_left",
            "speed_ms", "playback_id", "hint", "status", "hints_left"):
    check(f"view has {key}", key in v)
check("view None without active", signal_sequence.view({}) is None)
check("view None for other type",
      signal_sequence.view({"active": {"type": "code_crack"}}) is None)

print("== signal_sequence budget minimums ==")
s2, _ = fresh_signal(budget={})
check("missing lives budget -> minimum 1",
      s2["active"]["lives_left"] == 1 and s2["active"]["lives_max"] == 1)
check("missing replays budget -> 0", s2["active"]["replays_left"] == 0)
check("missing hints budget -> 0", s2["active"]["hints_left"] == 0)
s3, _ = fresh_signal(budget={"lives": 0, "replays": 0})
check("zero lives budget -> minimum 1", s3["active"]["lives_left"] == 1)

print("== signal_sequence difficulty scaling ==")
s_hi, _ = fresh_signal(target_level=20, budget={"lives": 3})
d_hi = content.target_difficulty("signal_sequence", 20)
check("higher target -> longer sequence", len(s_hi["active"]["sequence"]) == d_hi["length"])
check("length caps at 12", d_hi["length"] == 12)
check("higher target -> faster playback", s_hi["active"]["speed_ms"] == d_hi["speed_ms"])
check("speed floors at 250", d_hi["speed_ms"] == 250)

print("== signal_sequence input validation ==")
state, _ = fresh_signal()
a = state["active"]
rng = random.Random(1)
for bad in (-1, 4, 99, "x", 1.5, True, None):
    r = signal_sequence.input(state, bad, rng)
    check(f"invalid color {bad!r} rejected", r.get("ok") is False and "error" in r)
check("invalid input costs no life", a["lives_left"] == 2)
check("invalid input does not move position", a["position"] == 0)
other = {"active": {"type": "logic_lock", "status": "active"}}
check("input on wrong type rejected",
      signal_sequence.input(other, 0, rng).get("ok") is False)
check("input with no active rejected", signal_sequence.input({}, 0, rng).get("ok") is False)

print("== signal_sequence play ==")
state, _ = fresh_signal()
a = state["active"]
seq = a["sequence"]
r = signal_sequence.input(state, seq[0], rng)
check("correct input ok", r.get("ok") is True and r.get("status") == "active")
check("correct input advances position", a["position"] == 1)
check("action returns view", r.get("view", {}).get("position") == 1)
wrong = (seq[1] + 1) % a["colors"]
r = signal_sequence.input(state, wrong, rng)
check("wrong input is a valid action", r.get("ok") is True and r.get("status") == "active")
check("wrong input costs a life", a["lives_left"] == 1)
check("wrong input keeps position", a["position"] == 1)

print("== signal_sequence hint ==")
state, _ = fresh_signal()
a = state["active"]
r = signal_sequence.apply_hint(a)
check("hint ok with message", r.get("ok") is True and "message" in r)
check("hint reveals next expected color", a["hint"] == a["sequence"][a["position"]])
check("hint visible in view", signal_sequence.view(state)["hint"] == a["hint"])
signal_sequence.input(state, a["sequence"][0], rng)
check("hint cleared after correct input", a["hint"] is None)
signal_sequence.apply_hint(a)
signal_sequence.input(state, (a["sequence"][a["position"]] + 1) % a["colors"], rng)
check("hint cleared after wrong input", a["hint"] is None)

print("== signal_sequence win ==")
state, _ = fresh_signal()
a = state["active"]
for c in a["sequence"]:
    r = signal_sequence.input(state, c, rng)
check("completing the sequence wins", r.get("ok") is True and r.get("status") == "won")
check("status stored as won", a["status"] == "won")
check("view shows won", signal_sequence.view(state)["status"] == "won")
check("input after win rejected", signal_sequence.input(state, 0, rng).get("ok") is False)
check("replay after win rejected", signal_sequence.replay(state).get("ok") is False)
check("hint after win rejected", signal_sequence.apply_hint(a).get("ok") is False)
check("consumable after win rejected",
      signal_sequence.apply_consumable(a, content.CONSUMABLES["extra_life"]).get("ok") is False)

print("== signal_sequence loss ==")
state, _ = fresh_signal(budget={"lives": 1})
a = state["active"]
wrong = (a["sequence"][0] + 1) % a["colors"]
r = signal_sequence.input(state, wrong, rng)
check("zero lives -> lost", r.get("ok") is True and r.get("status") == "lost")
check("lives_left at zero", a["lives_left"] == 0)
check("input after loss rejected",
      signal_sequence.input(state, a["sequence"][0], rng).get("ok") is False)
check("replay after loss rejected", signal_sequence.replay(state).get("ok") is False)

print("== signal_sequence replay ==")
state, _ = fresh_signal(budget={"lives": 2, "replays": 1})
a = state["active"]
r = signal_sequence.replay(state)
check("replay ok", r.get("ok") is True and r.get("status") == "active")
check("replay consumes replays_left", a["replays_left"] == 0)
check("replay increments playback_id", a["playback_id"] == 2)
check("replay view has playback_id", r.get("view", {}).get("playback_id") == 2)
check("replay keeps position/lives", a["position"] == 0 and a["lives_left"] == 2)
r = signal_sequence.replay(state)
check("replay with none left rejected", r.get("ok") is False)
check("playback_id unchanged after rejection", a["playback_id"] == 2)
check("replay on wrong type rejected", signal_sequence.replay(other).get("ok") is False)

print("== signal_sequence consumables ==")
state, _ = fresh_signal(budget={"lives": 1, "replays": 0})
a = state["active"]
r = signal_sequence.apply_consumable(a, content.CONSUMABLES["extra_life"])
check("extra life ok", r.get("ok") is True)
check("extra life raises lives_left and lives_max",
      a["lives_left"] == 2 and a["lives_max"] == 2)
pid = a["playback_id"]
r = signal_sequence.apply_consumable(a, content.CONSUMABLES["replay"])
check("replay chip ok", r.get("ok") is True)
check("replay chip increments playback_id immediately", a["playback_id"] == pid + 1)
check("replay chip does not add replays_left", a["replays_left"] == 0)
speed = a["speed_ms"]
r = signal_sequence.apply_consumable(a, content.CONSUMABLES["slow_motion"])
check("slow motion ok", r.get("ok") is True)
check("slow motion adds amount ms",
      a["speed_ms"] == speed + content.CONSUMABLES["slow_motion"]["amount"])
check("turns effect rejected",
      signal_sequence.apply_consumable(a, content.CONSUMABLES["extra_turn"]).get("ok") is False)
check("hint effect rejected",
      signal_sequence.apply_consumable(a, content.CONSUMABLES["hint"]).get("ok") is False)
check("unknown effect rejected",
      signal_sequence.apply_consumable(a, {"effect": "bogus", "amount": 5}).get("ok") is False)
check("consumable on wrong type rejected",
      signal_sequence.apply_consumable({"type": "logic_lock", "status": "active"},
                                       content.CONSUMABLES["extra_life"]).get("ok") is False)

# ============================ logic_lock ============================
print("== logic_lock start & view ==")
state, res = fresh_logic()
a = state["active"]
d1 = content.target_difficulty("logic_lock", 1)
check("start ok", res.get("ok") is True)
check("start returns view", res.get("view", {}).get("type") == "logic_lock")
check("active stored on state", a is not None and a["type"] == "logic_lock")
check("gates_count from difficulty", a["gates_count"] == d1["gates"])
check("inputs from difficulty", a["inputs"] == d1["inputs"] == a["gates_count"] + 1)
check("options are first N gate names", a["options"] == logic_lock.GATE_NAMES[: d1["options"]])
check("level 1 has 4 options", a["options"] == ["AND", "OR", "XOR", "NAND"])
check("table covers all 2**inputs combos", len(a["table"]) == 2 ** a["inputs"])
check("table rows shaped {inputs, output}",
      all(set(row) == {"inputs", "output"} and len(row["inputs"]) == a["inputs"]
          and row["output"] in (0, 1) and
          all(bit in (0, 1) for bit in row["inputs"]) for row in a["table"]))
check("table matches private solution",
      all(logic_lock.run_chain(a["solution"], row["inputs"]) == row["output"]
          for row in a["table"]))
check("solution is one gate per slot",
      len(a["solution"]) == a["gates_count"] and all(g in a["options"] for g in a["solution"]))
check("current_gates starts as nulls", a["current_gates"] == [None] * a["gates_count"])
check("turns from budget", a["turns_left"] == 3 and a["turns_max"] == 3)
check("history starts empty", a["history"] == [])
check("hint starts None", a["hint"] is None)
check("hints_left from budget", a["hints_left"] == 1)
check("status active", a["status"] == "active")
check("started_at is int", isinstance(a["started_at"], int))
v = logic_lock.view(state)
check("view excludes solution", "solution" not in v)
for key in ("gates_count", "inputs", "options", "table", "current_gates",
            "turns_left", "turns_max", "history", "hint", "status", "hints_left"):
    check(f"view has {key}", key in v)
check("view None without active", logic_lock.view({}) is None)
check("view None for other type",
      logic_lock.view({"active": {"type": "signal_sequence"}}) is None)
s_min, _ = fresh_logic(budget={})
check("missing turns budget -> minimum 1", s_min["active"]["turns_left"] == 1)

print("== logic_lock difficulty scaling ==")
s_hi, _ = fresh_logic(target_level=10, budget={"turns": 4})
a_hi = s_hi["active"]
d_hi = content.target_difficulty("logic_lock", 10)
check("level 10 unlocks all 6 options", a_hi["options"] == logic_lock.GATE_NAMES)
check("level 10 gates/inputs from difficulty",
      a_hi["gates_count"] == d_hi["gates"] and a_hi["inputs"] == d_hi["inputs"])
check("level 10 table size", len(a_hi["table"]) == 2 ** a_hi["inputs"])

print("== logic_lock submit validation ==")
state, _ = fresh_logic()
a = state["active"]
rng = random.Random(1)
check("wrong slot count rejected",
      logic_lock.submit(state, ["AND"], rng).get("ok") is False)
check("too many slots rejected",
      logic_lock.submit(state, ["AND"] * (a["gates_count"] + 1), rng).get("ok") is False)
bad_gates = list(a["options"][: a["gates_count"]])
bad_gates[0] = "NOPE"
check("unknown gate rejected", logic_lock.submit(state, bad_gates, rng).get("ok") is False)
check("non-list rejected", logic_lock.submit(state, "ANDOR", rng).get("ok") is False)
check("None rejected", logic_lock.submit(state, None, rng).get("ok") is False)
check("invalid submits cost no turns", a["turns_left"] == 3)
check("invalid submits add no history", a["history"] == [])
check("invalid submits leave current_gates nulls",
      a["current_gates"] == [None] * a["gates_count"])
check("submit on wrong type rejected",
      logic_lock.submit({"active": {"type": "signal_sequence", "status": "active"}},
                        ["AND", "AND"], rng).get("ok") is False)

print("== logic_lock submit & history ==")
state, _ = fresh_logic()
a = state["active"]
combos = list(itertools.product(a["options"], repeat=a["gates_count"]))
wrong_combo = next(c for c in combos if chain_matches(a, c) < len(a["table"]))
r = logic_lock.submit(state, list(wrong_combo), rng)
total = len(a["table"])
check("valid submit ok and still active", r.get("ok") is True and r.get("status") == "active")
check("submit decrements turns", a["turns_left"] == 2)
check("submit updates current_gates", a["current_gates"] == list(wrong_combo))
check("history entry added", len(a["history"]) == 1)
h = a["history"][0]
check("history records gates", h["gates"] == list(wrong_combo))
check("history records matches/total",
      h["matches"] == chain_matches(a, wrong_combo) and h["total"] == total)
check("history records per-row actual outputs",
      h["actual"] == [logic_lock.run_chain(list(wrong_combo), row["inputs"])
                      for row in a["table"]])
check("view exposes history", logic_lock.view(state)["history"] == a["history"])

print("== logic_lock hint ==")
state, _ = fresh_logic()
a = state["active"]
r = logic_lock.apply_hint(a)
check("hint ok with message", r.get("ok") is True and "message" in r)
check("hint shape {slot, gate}",
      isinstance(a["hint"], dict) and set(a["hint"]) == {"slot", "gate"})
check("hint slot in range", 0 <= a["hint"]["slot"] < a["gates_count"])
check("hint reveals the solution gate", a["hint"]["gate"] == a["solution"][a["hint"]["slot"]])
check("hint visible in view", logic_lock.view(state)["hint"] == a["hint"])
combos = list(itertools.product(a["options"], repeat=a["gates_count"]))
wrong_combo = next(c for c in combos if chain_matches(a, c) < len(a["table"]))
logic_lock.submit(state, list(wrong_combo), rng)
check("hint cleared after submit", a["hint"] is None)
a["current_gates"] = list(a["solution"])
check("hint with nothing left to reveal rejected",
      logic_lock.apply_hint(a).get("ok") is False)

print("== logic_lock win with private solution ==")
state, _ = fresh_logic()
a = state["active"]
r = logic_lock.submit(state, list(a["solution"]), rng)
check("submitting the solution wins", r.get("ok") is True and r.get("status") == "won")
check("status stored as won", a["status"] == "won")
check("view still excludes solution after win", "solution" not in logic_lock.view(state))
check("submit after win rejected",
      logic_lock.submit(state, list(a["solution"]), rng).get("ok") is False)
check("hint after win rejected", logic_lock.apply_hint(a).get("ok") is False)
check("consumable after win rejected",
      logic_lock.apply_consumable(a, content.CONSUMABLES["extra_turn"]).get("ok") is False)

print("== logic_lock alternative solution wins ==")
# At level 1 (AND/OR/XOR/NAND, 2 slots) every chain yields a distinct table, so
# alternatives only exist once NOR/XNOR unlock (level >= 10): e.g. [XNOR, XNOR]
# and [XOR, XOR] both compute 3-input parity. Search level-10 instances.
found = False
for seed in range(500):
    state, _ = fresh_logic(target_level=10, budget={"turns": 5}, seed=seed)
    a = state["active"]
    combos = list(itertools.product(a["options"], repeat=a["gates_count"]))
    matching = [c for c in combos if chain_matches(a, c) == len(a["table"])]
    alt = next((c for c in matching if list(c) != a["solution"]), None)
    if alt is not None:
        found = True
        check("alternative chain differs from private solution", list(alt) != a["solution"])
        r = logic_lock.submit(state, list(alt), random.Random(1))
        check("alternative chain reproducing the table wins",
              r.get("ok") is True and r.get("status") == "won")
        break
check("found an instance with an alternative solution", found)

print("== logic_lock loss ==")
state, _ = fresh_logic(budget={"turns": 1, "hints": 0})
a = state["active"]
combos = list(itertools.product(a["options"], repeat=a["gates_count"]))
wrong_combo = next(c for c in combos if chain_matches(a, c) < len(a["table"]))
r = logic_lock.submit(state, list(wrong_combo), rng)
check("last turn without full match -> lost",
      r.get("ok") is True and r.get("status") == "lost")
check("turns exhausted", a["turns_left"] == 0)
check("submit after loss rejected",
      logic_lock.submit(state, list(a["solution"]), rng).get("ok") is False)
check("hint after loss rejected", logic_lock.apply_hint(a).get("ok") is False)

print("== logic_lock consumables ==")
state, _ = fresh_logic(budget={"turns": 2})
a = state["active"]
r = logic_lock.apply_consumable(a, content.CONSUMABLES["extra_turn"])
check("extra turn ok", r.get("ok") is True)
check("extra turn raises turns_left and turns_max",
      a["turns_left"] == 2 + content.CONSUMABLES["extra_turn"]["amount"] and
      a["turns_max"] == 2 + content.CONSUMABLES["extra_turn"]["amount"])
check("lives effect rejected",
      logic_lock.apply_consumable(a, content.CONSUMABLES["extra_life"]).get("ok") is False)
check("slow effect rejected",
      logic_lock.apply_consumable(a, content.CONSUMABLES["slow_motion"]).get("ok") is False)
check("unknown effect rejected",
      logic_lock.apply_consumable(a, {"effect": "bogus"}).get("ok") is False)
check("consumable on wrong type rejected",
      logic_lock.apply_consumable({"type": "signal_sequence", "status": "active"},
                                  content.CONSUMABLES["extra_turn"]).get("ok") is False)

print(f"\nPASSED: {passed} FAILED: {failed}")
sys.exit(1 if failed else 0)
