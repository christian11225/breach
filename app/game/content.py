"""
Breach — game content.

Puzzle difficulty scales with the TARGET level. The player's budget scales with
their OWN level, skills and equipped gear. Consumables are single-use; permanent
gear is rare and never sold as a fixed-price item. Data unlocks research options,
crypto buys loot crates and cosmetics; credits also fund the random Slots game.
"""

# --- puzzle types -------------------------------------------------------------
PUZZLE_TYPES = {
    "code_crack": {
        "name": "Code Crack", "icon": "🔐",
        "desc": "Deduce a short access code from exact/partial clues before the timer runs out.",
        "limit": "time", "base_time": 75, "time_per_level": 4.0,
    },
    "grid_breach": {
        "name": "Grid Breach", "icon": "🔌",
        "desc": "Flip every port shut before the timer runs out. Clicking flips neighbours too.",
        "limit": "time", "base_time": 25, "time_per_level": 2.0,
    },
    "signal_sequence": {
        "name": "Signal Sequence", "icon": "📡",
        "desc": "Watch a sequence of signals and repeat it without running out of lives.",
        "limit": "lives", "base_lives": 1, "lives_per_level": 0.5,
        "base_replays": 0, "replays_per_level": 0.2,
        "research": "unlock_signal",
    },
    "circuit_route": {
        "name": "Circuit Route", "icon": "🧭",
        "desc": "Rotate ordinary tiles to connect fixed SOURCE and SINK endpoints before your moves run out.",
        "limit": "turns", "base_turns": 10, "turns_per_level": 1.0,
        "research": "unlock_circuit",
    },
    "logic_lock": {
        "name": "Logic Lock", "icon": "🧮",
        "desc": "Choose the right logic gates to reproduce the required truth table.",
        "limit": "turns", "base_turns": 3, "turns_per_level": 0.5,
        "research": "unlock_logic",
    },
    "packet_path": {
        "name": "Packet Path", "icon": "🕸️",
        "desc": "Scan network nodes and route your packet to the goal without hitting honeypots.",
        "limit": "turns", "base_turns": 8, "turns_per_level": 0.75,
        "base_scans": 1, "scans_per_level": 0.34,
        "research": "unlock_packet",
    },
}

TIME_PUZZLES = ["code_crack", "grid_breach"]
TURN_PUZZLES = ["circuit_route", "logic_lock", "packet_path"]
ALL_PUZZLES = list(PUZZLE_TYPES)


def target_difficulty(puzzle_type: str, target_level: int) -> dict:
    """Difficulty parameters for a target of `target_level`."""
    L = max(1, target_level)
    if puzzle_type == "code_crack":
        return {"digits": min(5, 3 + (L - 1) // 8),
                "symbols": 6,
                "time_mult": max(0.65, 1.0 - (L - 1) * 0.025)}
    if puzzle_type == "grid_breach":
        return {"size": min(5, 3 + (L - 1) // 8),
                "scramble": min(12, 4 + (L - 1) // 3)}
    if puzzle_type == "signal_sequence":
        return {"length": min(12, 3 + (L - 1) // 2),
                "speed_ms": max(250, 900 - (L - 1) * 40), "colors": 4}
    if puzzle_type == "circuit_route":
        return {"size": min(5, 3 + (L - 1) // 6),
                "scramble": min(20, 4 + (L - 1) // 2)}
    if puzzle_type == "logic_lock":
        gates = min(4, 2 + (L - 1) // 5)
        return {"gates": gates, "inputs": gates + 1,
                "options": 6 if L >= 10 else 4}
    if puzzle_type == "packet_path":
        return {"size": min(5, 3 + (L - 1) // 6),
                "honeypots": min(12, 2 + (L - 1) // 2)}
    return {}


# --- research -----------------------------------------------------------------
RESEARCH = {
    "unlock_signal": {"kind": "puzzle", "target": "signal_sequence", "level": 4, "data": 400,
                      "name": "Signal Sequence", "desc": "Unlock the memory-based Signal Sequence puzzle."},
    "unlock_circuit": {"kind": "puzzle", "target": "circuit_route", "level": 8, "data": 1500,
                       "name": "Circuit Route", "desc": "Unlock the tile-rotation Circuit Route puzzle."},
    "unlock_logic": {"kind": "puzzle", "target": "logic_lock", "level": 12, "data": 4000,
                     "name": "Logic Lock", "desc": "Unlock the truth-table Logic Lock puzzle."},
    "unlock_packet": {"kind": "puzzle", "target": "packet_path", "level": 16, "data": 8000,
                      "name": "Packet Path", "desc": "Unlock the network routing Packet Path puzzle."},
    "mod_encrypted": {"kind": "modifier", "target": "encrypted", "level": 2, "data": 150,
                      "name": "Encrypted targets", "desc": "Add Encrypted targets to the board."},
    "mod_no_hints": {"kind": "modifier", "target": "no_hints", "level": 3, "data": 250,
                     "name": "No Hints targets", "desc": "Add No Hints targets to the board."},
    "mod_bonus": {"kind": "modifier", "target": "bonus", "level": 4, "data": 300,
                  "name": "Bonus Objective targets", "desc": "Add Bonus Objective targets to the board."},
    "mod_unstable": {"kind": "modifier", "target": "unstable", "level": 5, "data": 400,
                     "name": "Unstable targets", "desc": "Add Unstable targets to the board."},
    "mod_honeypot": {"kind": "modifier", "target": "honeypot", "level": 7, "data": 700,
                     "name": "Honeypot targets", "desc": "Add dangerous Honeypot targets to the board."},
    "bp_slow": {"kind": "blueprint", "target": "slow_motion", "level": 6, "data": 450,
                "name": "Slow Motion blueprint", "desc": "Unlock Slow Motion in the shop and crafting."},
    "bp_deep_scan": {"kind": "blueprint", "target": "deep_scan", "level": 9, "data": 900,
                     "name": "Deep Scan blueprint", "desc": "Unlock Deep Scan in the shop and crafting."},
    "bp_overclock": {"kind": "blueprint", "target": "overclock", "level": 10, "data": 1200,
                     "name": "Overclock blueprint", "desc": "Unlock the risky Overclock Chip."},
}

# --- target modifiers -----------------------------------------------------------
MODIFIERS = {
    "encrypted": {"name": "Encrypted", "icon": "🔒", "research": "mod_encrypted",
                  "desc": "20% less budget, but 50% more rewards.", "reward_mult": 1.5,
                  "budget_mult": 0.8},
    "no_hints": {"name": "No Hints", "icon": "🚫", "research": "mod_no_hints",
                 "desc": "Hints and Hint Chips are disabled; 40% more rewards.", "reward_mult": 1.4,
                 "no_hints": True},
    "unstable": {"name": "Unstable", "icon": "⚡", "research": "mod_unstable",
                 "desc": "Random 75–125% budget; 30% more rewards.", "reward_mult": 1.3,
                 "unstable": True},
    "honeypot": {"name": "Honeypot", "icon": "🍯", "research": "mod_honeypot",
                 "desc": "Failure costs 10% of your credits; 60% more rewards.", "reward_mult": 1.6,
                 "loss_credit_loss": 0.10},
    "bonus": {"name": "Bonus Objective", "icon": "🎯", "research": "mod_bonus",
              "desc": "Finish with at least 25% budget left for bonus crypto; 20% more rewards.",
              "reward_mult": 1.2, "bonus": True},
}

# --- consumables (single-use) ---------------------------------------------------
CONSUMABLES = {
    "hint": {"name": "Hint Chip", "icon": "💡", "price": 400, "effect": "hint", "drop_weight": 0.25,
             "desc": "Reveal one correct move, digit, gate or safe node. Single use; hints reduce credit/XP rewards.",
             "puzzles": ALL_PUZZLES},
    "extra_turn": {"name": "Extra Turn", "icon": "🔁", "price": 180, "effect": "turns", "amount": 2,
                   "desc": "+2 moves or attempts on turn-limited puzzles. Single use.",
                   "puzzles": TURN_PUZZLES},
    "extra_time": {"name": "Time Extension", "icon": "⏱️", "price": 180, "effect": "time", "amount": 15,
                   "desc": "+15 seconds on Code Crack or Grid Breach. Single use.", "puzzles": TIME_PUZZLES},
    "extra_life": {"name": "Extra Life", "icon": "❤️", "price": 220, "effect": "lives", "amount": 1,
                   "desc": "+1 life on Signal Sequence. Single use.", "puzzles": ["signal_sequence"]},
    "replay": {"name": "Replay Chip", "icon": "🔂", "price": 160, "effect": "replay", "amount": 1,
               "desc": "Immediately replay the current Signal Sequence. Single use.",
               "puzzles": ["signal_sequence"]},
    "slow_motion": {"name": "Slow Motion", "icon": "🐢", "price": 200, "effect": "slow", "amount": 300,
                    "desc": "+300 ms per signal in the current Sequence. Single use.",
                    "puzzles": ["signal_sequence"], "blueprint": "bp_slow"},
    "undo": {"name": "Undo Chip", "icon": "↩️", "price": 140, "effect": "undo", "amount": 1,
             "desc": "Undo your last Circuit Route rotation and refund the move. Single use.",
             "puzzles": ["circuit_route"]},
    "deep_scan": {"name": "Deep Scan", "icon": "🔎", "price": 200, "effect": "scans", "amount": 2,
                  "desc": "+2 scans on Packet Path. Single use.", "puzzles": ["packet_path"],
                  "blueprint": "bp_deep_scan"},
    "decoy": {"name": "Decoy", "icon": "🛡️", "price": 240, "effect": "shield", "amount": 1,
              "desc": "Ignore the next honeypot on Packet Path. Single use.", "puzzles": ["packet_path"]},
    "overclock": {"name": "Overclock Chip", "icon": "🧨", "price": 300, "effect": "overclock", "amount": 1,
                  "desc": "Double rewards, but immediately lose 25% of your remaining budget. Single use.",
                  "puzzles": ALL_PUZZLES, "blueprint": "bp_overclock"},
}

for _item in CONSUMABLES.values():
    _item.setdefault("craft", {"credits": max(40, _item["price"] // 2),
                               "data": max(10, _item["price"] // 10)})
    _item.setdefault("drop_weight", 1.0)

# --- permanent gear (rare drops, crates and Slots prizes only) ------------------
GEAR = {
    "gear_time": {"name": "Chrono Core", "icon": "⏳", "rarity": "rare",
                  "desc": "+8 seconds base time on Grid Breach. Permanent.",
                  "effect": "time", "amount": 8, "puzzles": ["grid_breach"]},
    "gear_turns": {"name": "Logic Lens", "icon": "🔍", "rarity": "rare",
                   "desc": "+10 seconds base time on Code Crack. Permanent.",
                   "effect": "time", "amount": 10, "puzzles": ["code_crack"]},
    "gear_hint": {"name": "Oracle Chip", "icon": "🔮", "rarity": "epic",
                  "desc": "Start every puzzle with 1 free hint. Permanent; using it still reduces credit/XP rewards.",
                  "effect": "hint", "amount": 1},
    "gear_all": {"name": "Overclock Matrix", "icon": "🧠", "rarity": "legendary",
                 "desc": "+1 turn on turn-limited puzzles AND +5 seconds on timed puzzles. Permanent.",
                 "effects": {"turns": 1, "time": 5}},
    "gear_sequence": {"name": "Sequence Buffer", "icon": "📼", "rarity": "rare",
                      "desc": "+1 free replay on Signal Sequence. Permanent.",
                      "effect": "replays", "amount": 1, "puzzles": ["signal_sequence"]},
    "gear_router": {"name": "Router Cache", "icon": "🧭", "rarity": "rare",
                    "desc": "+3 moves on Circuit Route. Permanent.",
                    "effect": "turns", "amount": 3, "puzzles": ["circuit_route"]},
    "gear_logic": {"name": "Logic Coprocessor", "icon": "🧮", "rarity": "rare",
                   "desc": "+1 attempt on Logic Lock. Permanent.",
                   "effect": "turns", "amount": 1, "puzzles": ["logic_lock"]},
    "gear_packet": {"name": "Packet Sniffer", "icon": "🕸️", "rarity": "rare",
                    "desc": "+2 scans on Packet Path. Permanent.",
                    "effect": "scans", "amount": 2, "puzzles": ["packet_path"]},
    "gear_salvage": {"name": "Salvage Rig", "icon": "♻️", "rarity": "epic",
                     "desc": "+5% consumable and gear drop chance. Permanent.",
                     "effect": "drop", "amount": 0.05},
}

GEAR_DROP_CHANCE = 0.06
GEAR_DROP_CHANCE_HIGH_TIER = 0.12
RARITY_DATA_VALUE = {"rare": 60, "epic": 150, "legendary": 400}
HINT_REWARD_PENALTY_PER_HINT = 0.10
HINT_REWARD_MIN_MULT = 0.25
HINT_PENALTY_MIN_PER_HINT = 0.02

# --- skills ---------------------------------------------------------------------
SKILLS = {
    "focus": {"name": "Focus", "icon": "⏱️", "max_rank": 5, "per_rank": 4,
              "effect": "time", "desc": "+4 seconds base time per rank on Code Crack and Grid Breach.",
              "unlock_level": 1, "puzzles": TIME_PUZZLES},
    "logic": {"name": "Logic", "icon": "🔁", "max_rank": 5, "per_rank": 1,
              "effect": "turns", "desc": "+1 base turn per rank on turn-limited puzzles.", "unlock_level": 1,
              "puzzles": TURN_PUZZLES},
    "intuition": {"name": "Intuition", "icon": "💡", "max_rank": 3, "per_rank": 0.02,
                  "effect": "hint_mastery",
                  "desc": "No free hints. Each rank reduces the credit/XP penalty per hint by 2%.",
                  "unlock_level": 3, "puzzles": ALL_PUZZLES},
    "coolhead": {"name": "Coolhead", "icon": "❤️", "max_rank": 2, "per_rank": 1,
                 "effect": "lives", "desc": "+1 life on Signal Sequence per rank.", "unlock_level": 6,
                 "puzzles": ["signal_sequence"]},
    "scanner": {"name": "Scanner", "icon": "🔎", "max_rank": 3, "per_rank": 1,
                "effect": "scans", "desc": "+1 scan on Packet Path per rank.", "unlock_level": 8,
                "puzzles": ["packet_path"]},
    "replay": {"name": "Muscle Memory", "icon": "🔂", "max_rank": 2, "per_rank": 1,
               "effect": "replays", "desc": "+1 free Sequence replay per rank.", "unlock_level": 10,
               "puzzles": ["signal_sequence"]},
    "scavenger": {"name": "Scavenger", "icon": "♻️", "max_rank": 3, "per_rank": 0.03,
                  "effect": "drop", "desc": "+3% consumable and gear drop chance per rank.", "unlock_level": 5,
                  "puzzles": ALL_PUZZLES},
    "specialist": {"name": "Specialist", "icon": "🎯", "max_rank": 3, "per_rank": 1,
                   "effect": "specialist", "desc": "Boost your chosen puzzle type per rank.", "unlock_level": 6,
                   "puzzles": ALL_PUZZLES},
    "efficient": {"name": "Efficient", "icon": "⚙️", "max_rank": 3, "per_rank": 0.05,
                  "effect": "efficient", "desc": "+5% chance not to consume a consumable per rank.",
                  "unlock_level": 9, "puzzles": ALL_PUZZLES},
}

# --- crypto crates ---------------------------------------------------------------
CRATES = {
    "standard": {"name": "Standard Crate", "icon": "📦", "price": 3, "pity": 12,
                 "desc": "A small gamble with mostly useful supplies.",
                 "odds": {"credits": 35, "data": 20, "consumable": 25, "gear_rare": 15,
                          "gear_epic": 4, "gear_legendary": 1}},
    "advanced": {"name": "Advanced Crate", "icon": "🧰", "price": 8, "pity": 10,
                 "desc": "Better gear odds and more consumables.",
                 "odds": {"credits": 15, "data": 15, "consumable": 30, "gear_rare": 25,
                          "gear_epic": 12, "gear_legendary": 3}},
    "blackmarket": {"name": "Black Market Crate", "icon": "🕳️", "price": 15, "pity": 8,
                    "desc": "High-risk gear and a small chance of a weekly cosmetic.",
                    "odds": {"consumable": 20, "gear_rare": 30, "gear_epic": 30,
                             "gear_legendary": 15, "cosmetic": 5}},
}

# --- credit slots (fixed stakes, server-side reels, intentional credit sink) -----
GOKAST_BETS = [
    {"id": "bronze", "name": "Bronze Slots", "icon": "🎰", "price": 100,
     "desc": "A small stake with a rare credit jackpot and a 0.5% chance of rare gear.",
     "odds": {"nothing": 82, "consolation": 10, "break_even": 5, "jackpot": 2.5, "gear_rare": 0.5},
     "consolation_credits": 25, "jackpot_credits": 1000, "jackpot_data": 50, "jackpot_crypto": 1},
    {"id": "silver", "name": "Silver Slots", "icon": "🎰", "price": 500,
     "desc": "A bigger stake with a 1.5% jackpot chance and a 0.5% chance of epic gear.",
     "odds": {"nothing": 80, "consolation": 15, "break_even": 3, "jackpot": 1.5, "gear_epic": 0.5},
     "consolation_credits": 100, "jackpot_credits": 5000, "jackpot_data": 150, "jackpot_crypto": 3},
    {"id": "gold", "name": "Gold Slots", "icon": "🎰", "price": 2500,
     "desc": "The highest stake: a huge but rare jackpot and a 0.5% chance of legendary gear.",
     "odds": {"nothing": 85, "consolation": 10, "break_even": 3, "jackpot": 1.5, "gear_legendary": 0.5},
     "consolation_credits": 500, "jackpot_credits": 25000, "jackpot_data": 500, "jackpot_crypto": 10},
]

SLOT_SYMBOLS = {
    "cherry": {"icon": "🍒", "name": "Cherry", "outcome": "consolation"},
    "lemon": {"icon": "🍋", "name": "Lemon", "outcome": None},
    "bell": {"icon": "🔔", "name": "Bell", "outcome": None},
    "battery": {"icon": "🔋", "name": "Battery", "outcome": "break_even"},
    "seven": {"icon": "7️⃣", "name": "Lucky Seven", "outcome": "jackpot"},
    "gear_rare": {"icon": "🔧", "name": "Rare Gear", "outcome": "gear_rare"},
    "gear_epic": {"icon": "🧬", "name": "Epic Gear", "outcome": "gear_epic"},
    "gear_legendary": {"icon": "👑", "name": "Legendary Gear", "outcome": "gear_legendary"},
}
SLOT_REEL_SYMBOLS = list(SLOT_SYMBOLS)
SLOT_CENTER_PATTERNS = {
    "nothing": [["lemon", "cherry", "bell"], ["cherry", "cherry", "lemon"], ["bell", "lemon", "cherry"]],
    "consolation": [["cherry", "cherry", "cherry"]],
    "break_even": [["battery", "battery", "battery"]],
    "jackpot": [["seven", "seven", "seven"]],
    "gear_rare": [["gear_rare", "gear_rare", "gear_rare"]],
    "gear_epic": [["gear_epic", "gear_epic", "gear_epic"]],
    "gear_legendary": [["gear_legendary", "gear_legendary", "gear_legendary"]],
}

COSMETICS = [
    {"id": "title_ghost", "type": "title", "name": "Ghost in the Machine", "desc": "A rare operator title."},
    {"id": "title_null", "type": "title", "name": "Null Pointer", "desc": "A rare operator title."},
    {"id": "title_phantom", "type": "title", "name": "Phantom Packet", "desc": "A rare operator title."},
    {"id": "theme_amber", "type": "theme", "name": "Amber Terminal", "desc": "An amber interface accent."},
    {"id": "theme_blue", "type": "theme", "name": "Blue Terminal", "desc": "A blue interface accent."},
    {"id": "theme_violet", "type": "theme", "name": "Violet Terminal", "desc": "A violet interface accent."},
]

# --- mastery ---------------------------------------------------------------------
MASTERY_TIERS = [
    {"count": 10, "data": 100, "crypto": 0, "suffix": "Initiate"},
    {"count": 50, "data": 300, "crypto": 3, "suffix": "Adept"},
    {"count": 100, "data": 800, "crypto": 10, "suffix": "Master"},
]

DAILY_PUZZLES = ALL_PUZZLES
MAINFRAME_REWARD_MULT = 2.5
REROLL_BASE_DATA = 25
REROLL_DATA_PER_LEVEL = 5
SCAN_BASE_DATA = 20
SCAN_DATA_PER_LEVEL = 2
RESPEC_BASE_DATA = 100
RESPEC_DATA_PER_RANK = 50


def xp_for_level(level: int) -> int:
    return int(60 * (1.18 ** (level - 1)))
