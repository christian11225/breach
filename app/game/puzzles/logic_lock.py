"""
Logic Lock — truth-table puzzle.
The lock is a chain of binary logic gates: the value starts at input[0] and
each slot applies its chosen gate to the running value and the next input.
The player sees the required truth table (all 2**inputs rows) and must pick
one gate per slot so their chain reproduces every row. Limited by TURNS.
Any chain that reproduces the full table wins — not just the private solution.
"""

import itertools
import random
import time
from .. import content

GATE_NAMES = ["AND", "OR", "XOR", "NAND", "NOR", "XNOR"]


def _apply_gate(name: str, a: int, b: int) -> int:
    if name == "AND":
        return a & b
    if name == "OR":
        return a | b
    if name == "XOR":
        return a ^ b
    if name == "NAND":
        return 1 - (a & b)
    if name == "NOR":
        return 1 - (a | b)
    if name == "XNOR":
        return 1 - (a ^ b)
    raise ValueError(f"Unknown gate: {name}")


def run_chain(gates: list, inputs: list) -> int:
    """Evaluate a gate chain over one input row: value = inputs[0], then each
    slot's gate combines the running value with the next input. Returns 0/1."""
    if len(inputs) != len(gates) + 1:
        raise ValueError("A chain of N gates needs exactly N+1 inputs.")
    value = inputs[0]
    for i, gate in enumerate(gates):
        value = _apply_gate(gate, value, inputs[i + 1])
    return value


def start(state: dict, target_level: int, budget: dict, rng: random.Random) -> dict:
    diff = content.target_difficulty("logic_lock", target_level)
    gates_count = diff["gates"]
    inputs = diff["inputs"]
    options = GATE_NAMES[: diff["options"]]
    solution = [rng.choice(options) for _ in range(gates_count)]
    table = []
    for combo in itertools.product((0, 1), repeat=inputs):
        row = list(combo)
        table.append({"inputs": row, "output": run_chain(solution, row)})
    turns = max(1, int(budget.get("turns") or 1))
    state["active"] = {
        "type": "logic_lock",
        "target_level": target_level,
        "gates_count": gates_count,
        "inputs": inputs,
        "options": options,
        "table": table,
        "current_gates": [None] * gates_count,
        "turns_left": turns,
        "turns_max": turns,
        "hints_left": budget.get("hints", 0),
        "history": [],
        "solution": solution,  # private: never included in view()
        "hint": None,
        "status": "active",
        "started_at": int(time.time()),
    }
    return {"ok": True, "view": view(state)}


def view(state: dict) -> dict | None:
    a = state.get("active")
    if not a or a.get("type") != "logic_lock":
        return None
    return {
        "type": "logic_lock",
        "target_level": a["target_level"],
        "gates_count": a["gates_count"],
        "inputs": a["inputs"],
        "options": a["options"],
        "table": a["table"],
        "current_gates": a["current_gates"],
        "turns_left": a["turns_left"],
        "turns_max": a["turns_max"],
        "hints_left": a.get("hints_left", 0),
        "history": a["history"],
        "hint": a.get("hint"),
        "status": a["status"],
    }


def submit(state: dict, gates: list, rng: random.Random) -> dict:
    """Submit one gate per slot. Validates the submission, spends a turn and
    evaluates the player's chain over the full truth table. Matching every row
    wins; running out of turns without a full match loses."""
    a = state.get("active")
    if not a or a.get("type") != "logic_lock":
        return {"ok": False, "error": "No active Logic Lock."}
    if a["status"] != "active":
        return {"ok": False, "error": "This puzzle is already over."}
    if not isinstance(gates, (list, tuple)) or len(gates) != a["gates_count"]:
        return {"ok": False, "error": f"Choose exactly {a['gates_count']} gates."}
    gates = [str(g) for g in gates]
    if any(g not in a["options"] for g in gates):
        return {"ok": False, "error": f"Gates must be one of: {', '.join(a['options'])}."}
    a["current_gates"] = list(gates)
    a["hint"] = None
    a["turns_left"] -= 1
    actual = [run_chain(gates, row["inputs"]) for row in a["table"]]
    matches = sum(1 for row, out in zip(a["table"], actual) if row["output"] == out)
    total = len(a["table"])
    a["history"].append({"gates": list(gates), "matches": matches,
                         "total": total, "actual": actual})
    if matches == total:
        a["status"] = "won"
        return {"ok": True, "status": "won", "view": view(state)}
    if a["turns_left"] <= 0:
        a["status"] = "lost"
        return {"ok": True, "status": "lost", "view": view(state)}
    return {"ok": True, "status": "active", "view": view(state)}


def apply_hint(active: dict) -> dict:
    """Reveal the solution gate for one slot where the current choice differs."""
    if active.get("status") != "active":
        return {"ok": False, "error": "This puzzle is already over."}
    current = active.get("current_gates") or [None] * active["gates_count"]
    solution = active["solution"]
    candidates = [i for i in range(active["gates_count"]) if current[i] != solution[i]]
    if not candidates:
        return {"ok": False, "error": "Everything is already revealed."}
    i = random.choice(candidates)
    active["hint"] = {"slot": i, "gate": solution[i]}
    return {"ok": True, "message": f"Slot {i + 1} should be {solution[i]}.",
            "hint": active["hint"]}


def apply_consumable(active: dict, item: dict) -> dict:
    """Only the 'turns' effect is supported (+amount turns_left/turns_max)."""
    if not active or active.get("type") != "logic_lock":
        return {"ok": False, "error": "No active Logic Lock."}
    if active.get("status") != "active":
        return {"ok": False, "error": "This puzzle is already over."}
    if item.get("effect") != "turns":
        return {"ok": False, "error": "Cannot use that here."}
    amount = int(item.get("amount", 2))
    active["turns_left"] += amount
    active["turns_max"] += amount
    return {"ok": True, "message": f"+{amount} turns. Turns left: {active['turns_left']}."}
