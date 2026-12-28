"""
Breach — player state.
A puzzle-combat game: levels, currencies, consumables (single-use), gear
(permanent, rare), skills, research, crates and special operations.
"""

import time

STATE_VERSION = 3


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
        "specialization": "",   # puzzle type boosted by the Specialist skill
        # --- inventory ---
        "consumables": {},       # consumable_id -> count (single-use)
        "gear": [],              # permanent items (rare drops): {uid,id,name,...}
        "equipped": [],          # gear uids currently active
        "cosmetics": [],         # unlocked cosmetic ids
        "titles": [],            # unlocked titles
        "active_title": "",
        "theme": "hacker",         # hacker, fernanda or an owned cosmetic theme
        # --- research and targets ---
        "research": [],          # one-time puzzle/modifier/blueprint ids
        "research_ranks": {},    # repeatable research_id -> current rank
        "target_seed": 0,
        "scanned_targets": [],   # target keys whose modifier has been revealed
        "scanned_modifiers": {}, # target key -> scanned modifier snapshot (None means unmodified)
        # --- crates and credit gokast ---
        "crate_pity": {},        # crate_id -> opens since an epic/legendary result
        "gokast": {"plays": 0, "jackpots": 0, "wagered": 0},
        # --- puzzle stats ---
        "breaches_won": 0,
        "breaches_lost": 0,
        "puzzles_solved": {},    # puzzle_type -> count solved
        "mastery": [],           # unlocked mastery keys: puzzle_type:threshold
        # --- special operations ---
        "daily": {"date": "", "best_score": 0, "attempts": 0, "wins": 0},
        "mainframe_last": "",   # UTC date of the last Mainframe attempt
        "mainframe_wins": 0,
        # --- active puzzle session ---
        "active": None,
        # --- misc ---
        "seen_hints": [],
        "log": [],
        "achievements": [],
        "stats": {"crates_opened": 0, "daily_wins": 0},
    }


def migrate(state: dict) -> dict:
    legacy_scanned_modifiers = "scanned_modifiers" not in state
    base = default_state()
    for k, v in base.items():
        state.setdefault(k, v)
    if not isinstance(state.get("cosmetics"), list):
        state["cosmetics"] = []
    valid_themes = {"hacker", "fernanda", "theme_amber", "theme_blue", "theme_violet"}
    theme = state.get("theme")
    if not isinstance(theme, str) or theme not in valid_themes or (
        theme.startswith("theme_") and theme not in state["cosmetics"]
    ):
        state["theme"] = "hacker"
    if not isinstance(state.get("research"), list):
        state["research"] = []
    else:
        state["research"] = list(dict.fromkeys(item for item in state["research"] if isinstance(item, str)))
    if not isinstance(state.get("research_ranks"), dict):
        state["research_ranks"] = {}
    else:
        clean_ranks = {}
        for item_id, rank in state["research_ranks"].items():
            if not isinstance(item_id, str):
                continue
            try:
                clean_ranks[item_id] = max(0, int(rank))
            except (TypeError, ValueError, OverflowError):
                continue
        state["research_ranks"] = clean_ranks
    if legacy_scanned_modifiers:
        # The engine snapshots the current modifier on the first board view.
        state["scanned_modifiers"] = None
    elif state.get("scanned_modifiers") is not None and not isinstance(state.get("scanned_modifiers"), dict):
        state["scanned_modifiers"] = {}
    elif isinstance(state.get("scanned_modifiers"), dict):
        state["scanned_modifiers"] = {
            key: modifier for key, modifier in state["scanned_modifiers"].items()
            if isinstance(key, str) and (modifier is None or isinstance(modifier, str))
        }
    if not isinstance(state.get("daily"), dict):
        state["daily"] = base["daily"]
    for k, v in base["daily"].items():
        state["daily"].setdefault(k, v)
    if not isinstance(state.get("gokast"), dict):
        state["gokast"] = base["gokast"]
    for k, v in base["gokast"].items():
        state["gokast"].setdefault(k, v)
    if not isinstance(state.get("stats"), dict):
        state["stats"] = base["stats"]
    for k, v in base["stats"].items():
        state["stats"].setdefault(k, v)
    state["version"] = STATE_VERSION
    state["log"] = state.get("log", [])[:50]
    state["scanned_targets"] = state.get("scanned_targets", [])[-200:]
    if isinstance(state.get("scanned_modifiers"), dict):
        state["scanned_modifiers"] = dict(list(state["scanned_modifiers"].items())[-200:])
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
