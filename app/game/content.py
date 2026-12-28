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
        "limit": "time", "base_time": 90, "time_per_level": 4.0,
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
        "limit": "turns", "base_turns": 10, "turns_per_level": 0.8,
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
        # Keep the deduction game readable on mobile: five digits arrive later,
        # and the timer floor leaves room for a careful solve at high tiers.
        return {"digits": min(5, 3 + int(L >= 10) + int(L >= 20)),
                "symbols": 6,
                "time_mult": max(0.75, 1.0 - (L - 1) * 0.02)}
    if puzzle_type == "grid_breach":
        return {"size": min(5, 3 + (L - 1) // 8),
                "scramble": min(12, 4 + (L - 1) // 3)}
    if puzzle_type == "signal_sequence":
        return {"length": min(12, 3 + (L - 1) // 2),
                "speed_ms": max(250, 900 - (L - 1) * 40), "colors": 4}
    if puzzle_type == "circuit_route":
        size = min(6, 3 + (L - 1) // 6)
        # Every board has a long route, unusable blocked cells and (from 4x4)
        # two ordinary decoys.  The generator caps rotation pressure to the
        # starting budget, so a generated board always has a route solvable at start.
        return {"size": size,
                "scramble": 5 + L,
                "blocked": size - 1,
                "decoys": 0 if size <= 3 else 2}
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
    # One-time unlocks. Existing save files keep these IDs and their unlocks.
    "unlock_signal": {"kind": "puzzle", "target": "signal_sequence", "level": 5, "data": 600,
                      "name": "Signal Sequence", "desc": "Adds a memory puzzle where you repeat a growing color sequence. This unlocks the puzzle type, not extra lives or replays."},
    "unlock_circuit": {"kind": "puzzle", "target": "circuit_route", "level": 10, "data": 2500,
                       "name": "Circuit Route", "desc": "Adds a spatial puzzle where you rotate tiles to build a route. This unlocks the puzzle type, not extra moves."},
    "unlock_logic": {"kind": "puzzle", "target": "logic_lock", "level": 16, "data": 7000,
                     "name": "Logic Lock", "desc": "Adds a deduction puzzle where logic gates must reproduce a truth table. This unlocks the puzzle type, not extra attempts."},
    "unlock_packet": {"kind": "puzzle", "target": "packet_path", "level": 20, "data": 12000,
                      "name": "Packet Path", "desc": "Adds a risk-management puzzle where scans reveal a safe route through hidden honeypots. This unlocks the puzzle type, not extra scans."},
    "mod_encrypted": {"kind": "modifier", "target": "encrypted", "level": 3, "data": 250,
                      "name": "Encrypted targets", "desc": "Allows higher-risk Encrypted targets to appear randomly. Normal targets remain available; scan a target to inspect its modifier before starting."},
    "mod_no_hints": {"kind": "modifier", "target": "no_hints", "level": 5, "data": 500,
                     "name": "No Hints targets", "desc": "Allows targets that disable every hint in exchange for better rewards. Other consumables still work."},
    "mod_bonus": {"kind": "modifier", "target": "bonus", "level": 6, "data": 700,
                  "name": "Bonus Objective targets", "desc": "Allows targets with an extra objective: finish with enough budget remaining to earn bonus crypto."},
    "mod_unstable": {"kind": "modifier", "target": "unstable", "level": 8, "data": 1000,
                     "name": "Unstable targets", "desc": "Allows targets whose starting budget is randomized. The exact range and reward bonus are shown after scanning."},
    "mod_honeypot": {"kind": "modifier", "target": "honeypot", "level": 10, "data": 1600,
                     "name": "Honeypot targets", "desc": "Allows dangerous targets that cost credits when you fail. They offer higher rewards, so only take them when you can afford the risk."},
    "mod_lockdown": {"kind": "modifier", "target": "lockdown", "level": 18, "data": 10000,
                     "name": "Lockdown targets", "desc": "Allows elite targets that combine a smaller starting budget with disabled hints. They are intended for experienced players seeking a large reward multiplier."},
    "bp_slow": {"kind": "blueprint", "target": "slow_motion", "level": 8, "data": 800,
                "name": "Slow Motion blueprint", "desc": "Allows Slow Motion to appear in the Shop, crafting and random drops. Each item is single-use and only affects the current Signal Sequence."},
    "bp_deep_scan": {"kind": "blueprint", "target": "deep_scan", "level": 12, "data": 1800,
                     "name": "Deep Scan blueprint", "desc": "Allows Deep Scan to appear in the Shop, crafting and random drops. Each item is single-use and only adds scans to the current Packet Path."},
    "bp_overclock": {"kind": "blueprint", "target": "overclock", "level": 14, "data": 2500,
                     "name": "Overclock blueprint", "desc": "Allows the risky Overclock Chip to appear in the Shop, crafting and random drops. It is single-use and trades remaining budget for higher rewards."},
    "bp_time_plus": {"kind": "blueprint", "target": "time_plus", "level": 11, "data": 3500,
                     "name": "Chrono Surge blueprint", "desc": "Unlocks a stronger single-use time item for Code Crack and Grid Breach. It does not permanently increase your timer."},
    "bp_turn_plus": {"kind": "blueprint", "target": "turn_plus", "level": 13, "data": 5000,
                     "name": "Turn Capacitor blueprint", "desc": "Unlocks a stronger single-use move item for Circuit Route, Logic Lock and Packet Path. It does not permanently increase your turns."},
    "bp_life_plus": {"kind": "blueprint", "target": "life_plus", "level": 15, "data": 6500,
                     "name": "Life Support blueprint", "desc": "Unlocks a single-use item that restores two lives during one Signal Sequence. It has no effect on other puzzle types."},
    "bp_scan_plus": {"kind": "blueprint", "target": "scan_plus", "level": 17, "data": 8000,
                     "name": "Scan Array blueprint", "desc": "Unlocks a single-use item that adds four scans to one Packet Path attempt. It does not permanently increase your scan budget."},
    "bp_slow_plus": {"kind": "blueprint", "target": "slow_plus", "level": 19, "data": 10000,
                     "name": "Time Dilation blueprint", "desc": "Unlocks a powerful single-use item that slows every signal in one Sequence. It is deliberately expensive and temporary."},

    # Repeatable upgrades. Cost and level requirement rise after every rank.
    "upgrade_reroll": {"kind": "upgrade", "target": "reroll_cost", "level": 6, "data": 600,
                       "max_rank": 5, "cost_mult": 1.65, "level_step": 3, "per_rank": 0.08,
                       "effect_percent": True, "effect_template": "Target Board reroll discount: {total}%.",
                       "name": "Reroll Algorithms", "desc": "Each rank reduces only the data cost of rerolling the Target Board by 8%. Scan costs, puzzle budgets and rewards do not change."},
    "upgrade_scanner": {"kind": "upgrade", "target": "scan_cost", "level": 8, "data": 800,
                        "max_rank": 5, "cost_mult": 1.7, "level_step": 3, "per_rank": 0.08,
                        "effect_percent": True, "effect_template": "Modifier scan discount: {total}%.",
                        "name": "Modifier Decryption", "desc": "Each rank reduces the data cost of scanning one target modifier by 8%. It does not reveal modifiers automatically and does not change reroll costs."},
    "upgrade_crafting": {"kind": "upgrade", "target": "craft_cost", "level": 10, "data": 1000,
                         "max_rank": 5, "cost_mult": 1.75, "level_step": 4, "per_rank": 0.04,
                         "effect_percent": True, "effect_template": "Crafting credit and data discount: {total}%.",
                         "name": "Fabrication Optimization", "desc": "Each rank reduces both the credit and data cost of crafting consumables by 4%. Shop prices and item effects do not change."},
    "upgrade_salvage": {"kind": "upgrade", "target": "duplicate_gear", "level": 7, "data": 700,
                        "max_rank": 5, "cost_mult": 1.6, "level_step": 3, "per_rank": 0.10,
                        "effect_percent": True, "effect_template": "Bonus data from duplicate gear: +{total}%.",
                        "name": "Salvage Analysis", "desc": "Each rank gives 10% more data when duplicate permanent gear is converted. It does not increase puzzle data rewards or duplicate cosmetic values."},
    "upgrade_respec": {"kind": "upgrade", "target": "respec_cost", "level": 5, "data": 500,
                       "max_rank": 5, "cost_mult": 1.5, "level_step": 2, "per_rank": 0.10,
                       "effect_percent": True, "effect_template": "Skill respec discount: {total}%.",
                       "name": "Skill Recursion", "desc": "Each rank reduces the data cost of resetting all skills by 10%. You still receive the same skill-point refund."},
    "upgrade_daily": {"kind": "upgrade", "target": "daily_reward", "level": 12, "data": 1000,
                      "max_rank": 5, "cost_mult": 1.55, "level_step": 4, "per_rank": 0.15,
                      "effect_percent": True, "effect_template": "Daily Challenge data and crypto bonus: +{total}%.",
                      "name": "Daily Optimization", "desc": "Each rank increases only the bonus data and crypto from the Daily Challenge by 15%. Normal puzzle and Mainframe rewards do not change. A failed Daily Challenge can be retried; a completed one cannot."},
    "upgrade_targets": {"kind": "upgrade", "target": "target_choices", "level": 16, "data": 4000,
                        "max_rank": 2, "cost_mult": 2.5, "level_step": 5, "per_rank": 1,
                        "effect_percent": False, "effect_template": "Target choices per puzzle type: up to 4 + {total} (duplicates collapse).",
                        "name": "Target Uplink", "desc": "Each rank can add one more target choice per puzzle type, up to 5 and finally 6. Duplicate target levels collapse, so a board can show fewer. This gives options, not higher rewards or bigger budgets."},
    "upgrade_clean_data": {"kind": "upgrade", "target": "clean_data", "level": 14, "data": 1200,
                           "max_rank": 5, "cost_mult": 1.65, "level_step": 4, "per_rank": 0.03,
                           "effect_percent": True, "effect_template": "Data bonus on zero-hint wins: +{total}%.",
                           "name": "Clean-Room Analysis", "desc": "Each rank gives 3% more data when you win without using any hints. Using even one hint removes this bonus for that puzzle; credits and XP are unchanged."},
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
    "lockdown": {"name": "Lockdown", "icon": "⛔", "research": "mod_lockdown",
                 "desc": "20% less starting budget and all hints disabled; 80% more rewards.",
                 "reward_mult": 1.8, "budget_mult": 0.8, "no_hints": True},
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
                  "desc": "Double rewards, but lose about 25% of remaining turns, lives or time (turns/lives: at least 1). Requires more than 1 turn/life. Single use.",
                  "puzzles": ALL_PUZZLES, "blueprint": "bp_overclock"},
    "time_plus": {"name": "Chrono Surge", "icon": "⏳", "price": 600, "effect": "time", "amount": 45,
                  "drop_weight": 0.35, "desc": "+45 seconds on Code Crack or Grid Breach. Single use; no permanent timer bonus.",
                  "puzzles": TIME_PUZZLES, "blueprint": "bp_time_plus"},
    "turn_plus": {"name": "Turn Capacitor", "icon": "🔋", "price": 550, "effect": "turns", "amount": 4,
                  "drop_weight": 0.35, "desc": "+4 moves or attempts on Circuit Route, Logic Lock or Packet Path. Single use.",
                  "puzzles": TURN_PUZZLES, "blueprint": "bp_turn_plus"},
    "life_plus": {"name": "Life Support", "icon": "💚", "price": 600, "effect": "lives", "amount": 2,
                  "drop_weight": 0.35, "desc": "+2 lives on the current Signal Sequence. Single use.",
                  "puzzles": ["signal_sequence"], "blueprint": "bp_life_plus"},
    "scan_plus": {"name": "Scan Array", "icon": "🛰️", "price": 550, "effect": "scans", "amount": 4,
                  "drop_weight": 0.35, "desc": "+4 scans on the current Packet Path. Single use; no permanent scan bonus.",
                  "puzzles": ["packet_path"], "blueprint": "bp_scan_plus"},
    "slow_plus": {"name": "Time Dilation", "icon": "🐌", "price": 700, "effect": "slow", "amount": 600,
                  "drop_weight": 0.35, "desc": "+600 ms per signal in the current Sequence. Single use.",
                  "puzzles": ["signal_sequence"], "blueprint": "bp_slow_plus"},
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
                  "desc": "Rank 1 grants 1 free hint per puzzle. Every rank also reduces the credit/XP penalty per hint by 2%; free hints still count toward that penalty.",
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
     "desc": "Credits only: small prizes, stake back and a rare credit jackpot. No consumables or permanent gear.",
     "odds": {"nothing": 82.5, "consolation": 10, "break_even": 5, "jackpot": 2.5},
     "consolation_credits": 25, "jackpot_credits": 1000, "jackpot_data": 0, "jackpot_crypto": 0},
    {"id": "silver", "name": "Silver Slots", "icon": "🎰", "price": 500,
     "desc": "Credit/data/crypto jackpots plus a 2.5% chance of a random consumable. No permanent gear.",
     "odds": {"nothing": 78, "consolation": 15, "break_even": 3, "jackpot": 1.5, "consumable": 2.5},
     "consolation_credits": 100, "jackpot_credits": 5000, "jackpot_data": 150, "jackpot_crypto": 3},
    {"id": "gold", "name": "Gold Slots", "icon": "🎰", "price": 2500,
     "desc": "The highest stake: a huge jackpot, consumables and a 1.5% total chance of permanent gear.",
     "odds": {"nothing": 81, "consolation": 10, "break_even": 3, "jackpot": 1.5, "consumable": 3,
              "gear_rare": 0.25, "gear_epic": 0.5, "gear_legendary": 0.75},
     "consolation_credits": 500, "jackpot_credits": 25000, "jackpot_data": 500, "jackpot_crypto": 10},
]

SLOT_SYMBOLS = {
    "cherry": {"icon": "🍒", "name": "Cherry", "outcome": "consolation"},
    "lemon": {"icon": "🍋", "name": "Lemon", "outcome": None},
    "bell": {"icon": "🔔", "name": "Bell", "outcome": None},
    "battery": {"icon": "🔋", "name": "Battery", "outcome": "break_even"},
    "seven": {"icon": "7️⃣", "name": "Lucky Seven", "outcome": "jackpot"},
    "consumable": {"icon": "🎁", "name": "Consumable Cache", "outcome": "consumable"},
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
    "consumable": [["consumable", "consumable", "consumable"]],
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

# Core visual themes are always available. Cosmetic themes remain crate rewards.
CORE_THEMES = {
    "hacker": {"id": "hacker", "name": "Hacker", "desc": "The original dark terminal theme.", "core": True},
    "fernanda": {"id": "fernanda", "name": "Fernanda", "desc": "A colorful, playful pastel theme.", "core": True},
}
COSMETIC_THEMES = {
    item["id"]: {"id": item["id"], "name": item["name"].replace(" Terminal", ""), "desc": item["desc"], "core": False}
    for item in COSMETICS if item["type"] == "theme"
}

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
