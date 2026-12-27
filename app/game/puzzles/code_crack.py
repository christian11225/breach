"""
Code Crack — deduction puzzle (Mastermind-style).
Guess the access code; each guess returns exact (right digit, right place) and
partial (right digit, wrong place) counts. Limited by a number of TURNS that
scales with the player's level/skills/gear — low level means too few turns.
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


def start(state: dict, target_level: int, budget: dict, rng: random.Random) -> dict:
    diff = content.target_difficulty("code_crack", target_level)
    digits = diff["digits"]
    symbols = diff["symbols"]
    code = [rng.choice(SYMBOLS[:symbols]) for _ in range(digits)]
    turns = max(1, budget.get("turns", 4))
    state["active"] = {
        "type": "code_crack",
        "target_level": target_level,
        "code": code,
        "digits": digits,
        "symbols": symbols,
        "turns_left": turns,
        "turns_max": turns,
        "hints_left": budget.get("hints", 0),
        "history": [],
        "revealed": [None] * digits,
        "status": "active",
        "started_at": int(time.time()),
    }
    return {"ok": True, "view": view(state)}


def view(state: dict) -> dict | None:
    a = state.get("active")
    if not a or a.get("type") != "code_crack":
        return None
    return {
        "type": "code_crack",
        "target_level": a["target_level"],
        "digits": a["digits"],
        "symbols": a["symbols"],
        "symbols_list": SYMBOLS[: a["symbols"]],
        "turns_left": a["turns_left"],
        "turns_max": a["turns_max"],
        "hints_left": a.get("hints_left", 0),
        "history": a["history"],
        "revealed": a.get("revealed", [None] * a["digits"]),
        "status": a["status"],
        "revealed_code": a.get("code") if a["status"] != "active" else None,
    }


def guess(state: dict, guess: list, rng: random.Random) -> dict:
    a = state.get("active")
    if not a or a["type"] != "code_crack" or a["status"] != "active":
        return {"ok": False, "error": "No active Code Crack."}
    guess = [str(g) for g in guess]
    if len(guess) != a["digits"] or any(g not in SYMBOLS[: a["symbols"]] for g in guess):
        return {"ok": False, "error": f"Enter {a['digits']} digits from 0-{a['symbols'] - 1}."}
    exact, partial = _score(a["code"], guess)
    a["turns_left"] -= 1
    a["history"].append({"guess": guess, "exact": exact, "partial": partial})

    if exact == a["digits"]:
        a["status"] = "won"
        return {"ok": True, "status": "won", "view": view(state)}
    if a["turns_left"] <= 0:
        a["status"] = "lost"
        return {"ok": True, "status": "lost", "view": view(state)}
    return {"ok": True, "status": "active", "view": view(state)}


def apply_hint(active: dict) -> dict:
    """Reveal one correct digit in its correct position."""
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
    if active.get("status") != "active":
        return {"ok": False, "error": "This puzzle is already over."}
    if item.get("effect") != "turns":
        return {"ok": False, "error": "That item does not work on Code Crack."}
    amount = int(item.get("amount", 2))
    active["turns_left"] = active.get("turns_left", 0) + amount
    active["turns_max"] = active.get("turns_max", 0) + amount
    return {"ok": True, "message": f"Added {amount} guesses."}
