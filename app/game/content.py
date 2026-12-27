"""
Breach — game content: puzzle types, consumables, (rare) permanent gear, skills.

Design:
- Puzzles have a difficulty that scales with the TARGET level.
- The player's budget (turns / time / hints) scales with their OWN level +
  skills + gear. Low level => high targets are effectively impossible.
- Consumables are single-use and the ONLY thing the shop sells.
- Permanent gear is rare and only won via puzzle drops (never sold).
"""

# --- puzzle types -------------------------------------------------------------
# Each: base difficulty parameters + which budget limits it.
PUZZLE_TYPES = {
    "code_crack": {
        "name": "Code Crack",
        "icon": "🔐",
        "desc": "Deduce the access code from exact/partial hints before your turns run out.",
        "limit": "turns",       # limited by number of guesses
        "base_turns": 4,        # base guesses before level/skills/gear
        "turns_per_level": 0.5,
    },
    "grid_breach": {
        "name": "Grid Breach",
        "icon": "🔌",
        "desc": "Flip every port shut before the timer runs out. Clicking flips neighbours too.",
        "limit": "time",        # limited by seconds
        "base_time": 25,        # base seconds before level/skills/gear
        "time_per_level": 2.0,
    },
    # "signal_sequence": added later (Simon-says memory).
}


def target_difficulty(puzzle_type: str, target_level: int) -> dict:
    """Difficulty parameters for a target of `target_level`."""
    L = max(1, target_level)
    if puzzle_type == "code_crack":
        return {
            "digits": min(6, 3 + (L - 1) // 4),       # 3..6 digits
            "symbols": min(10, 6 + (L - 1) // 3),     # 6..10 symbols
        }
    if puzzle_type == "grid_breach":
        return {
            "size": min(5, 3 + (L - 1) // 8),         # 3..5
            "scramble": min(12, 4 + (L - 1) // 3),    # scramble moves
        }
    return {}


# --- consumables (single-use; the ONLY things the shop sells) -----------------
CONSUMABLES = {
    "hint": {
        "name": "Hint Chip", "icon": "💡", "price": 120,
        "desc": "Reveal one correct move / digit hint for the current puzzle. Single use.",
        "effect": "hint",
    },
    "extra_turn": {
        "name": "Extra Turn", "icon": "🔁", "price": 180,
        "desc": "+2 guesses on a Code Crack puzzle. Single use.",
        "effect": "turns", "amount": 2,
    },
    "extra_time": {
        "name": "Time Extension", "icon": "⏱️", "price": 180,
        "desc": "+15 seconds on a Grid Breach puzzle. Single use.",
        "effect": "time", "amount": 15,
    },
}

# --- permanent gear (RARE drops only — never sold) -----------------------------
GEAR = {
    "gear_time": {
        "name": "Chrono Core", "icon": "⏳", "rarity": "rare",
        "desc": "+8 seconds base time on every Grid Breach. Permanent.",
        "effect": "time", "amount": 8,
    },
    "gear_turns": {
        "name": "Logic Lens", "icon": "🔍", "rarity": "rare",
        "desc": "+1 base guess on every Code Crack. Permanent.",
        "effect": "turns", "amount": 1,
    },
    "gear_hint": {
        "name": "Oracle Chip", "icon": "🔮", "rarity": "epic",
        "desc": "Start every puzzle with 1 free hint. Permanent.",
        "effect": "hint", "amount": 1,
    },
    "gear_all": {
        "name": "Overclock Matrix", "icon": "🧠", "rarity": "legendary",
        "desc": "+1 turn AND +5 seconds base on all puzzles. Permanent.",
        "effects": {"turns": 1, "time": 5},
    },
}

# drop chance for permanent gear when solving a puzzle (kept rare)
GEAR_DROP_CHANCE = 0.06          # 6% base
GEAR_DROP_CHANCE_HIGH_TIER = 0.12  # up to 12% for much-higher-level targets


# --- skills (permanent, bought with skill points) ------------------------------
SKILLS = {
    "focus": {
        "name": "Focus", "icon": "⏱️", "max_rank": 5, "per_rank": 4,
        "effect": "time", "desc": "+4 seconds base time per rank.",
        "unlock_level": 1,
    },
    "logic": {
        "name": "Logic", "icon": "🔁", "max_rank": 5, "per_rank": 1,
        "effect": "turns", "desc": "+1 base guess per rank.",
        "unlock_level": 1,
    },
    "intuition": {
        "name": "Intuition", "icon": "💡", "max_rank": 3, "per_rank": 1,
        "effect": "hint", "desc": "Start puzzles with +1 free hint per rank.",
        "unlock_level": 3,
    },
}


def xp_for_level(level: int) -> int:
    return int(60 * (1.18 ** (level - 1)))
