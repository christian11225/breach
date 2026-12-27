"""
Breach — player state.
A puzzle-combat game: levels, currencies, consumables (single-use), gear
(permanent, rare) and skills. No turn-based AP/trace combat.
"""

import time

STATE_VERSION = 1


def default_state() -> dict:
    now = int(time.time())
    return {
        "version": STATE_VERSION,
        "created_at": now,
        # --- currencies ---
        "credits": 0.0,
        "data": 0.0,
        "crypto": 0,
        # --- progression ---
        "level": 1,
        "xp": 0,
        "skill_points": 0,
        "skills": {},            # skill_id -> rank
        # --- inventory ---
        "consumables": {},       # consumable_id -> count (single-use)
        "gear": [],              # permanent items (rare drops): {uid,id,name,...}
        "equipped": [],          # gear uids currently active
        # --- puzzle stats ---
        "breaches_won": 0,
        "breaches_lost": 0,
        "puzzles_solved": {},    # puzzle_type -> count solved
        # --- active puzzle session ---
        "active": None,          # active puzzle session dict
        # --- misc ---
        "seen_hints": [],
        "log": [],
        "achievements": [],
    }


def migrate(state: dict) -> dict:
    base = default_state()
    for k, v in base.items():
        state.setdefault(k, v)
    state["version"] = STATE_VERSION
    state["log"] = state.get("log", [])[:50]
    return state


# --- xp / levels -------------------------------------------------------------

def xp_for_level(level: int) -> int:
    """XP needed to go from `level` to `level+1`. Grows steadily, infinite."""
    return int(60 * (1.18 ** (level - 1)))


def grant_xp(state: dict, amount: int) -> int:
    """Add XP, apply level-ups. Returns number of levels gained."""
    state["xp"] += amount
    gained = 0
    while state["xp"] >= xp_for_level(state["level"]):
        state["xp"] -= xp_for_level(state["level"])
        state["level"] += 1
        state["skill_points"] += 1
        gained += 1
    return gained


def add_log(state: dict, msg: str, kind: str = "info"):
    state.setdefault("log", []).insert(0, {"t": int(time.time()), "msg": msg, "kind": kind})
    state["log"] = state["log"][:50]


# --- skills ------------------------------------------------------------------

def skill_rank(state: dict, skill_id: str) -> int:
    return int(state.get("skills", {}).get(skill_id, 0))


def skill_bonus(state: dict, effect: str, content) -> float:
    """Sum per_rank*rank over skills providing `effect`."""
    total = 0.0
    for sid, rank in state.get("skills", {}).items():
        sk = content.SKILLS.get(sid)
        if sk and sk.get("effect") == effect and rank > 0:
            total += sk.get("per_rank", 0) * rank
    return total
