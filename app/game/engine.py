"""
Breach — game engine.

Difficulty scales with the target level; budget scales with the player's own
level, skills and gear. This module also implements research, modifiers,
crafting, crypto crates, daily challenges, Mainframe operations and mastery.
"""

import hashlib
import random
import time
from datetime import datetime, timezone

from . import state as st
from . import content


# --- unlock helpers ---------------------------------------------------------------

def research_rank(state: dict, item_id: str) -> int:
    """Return a clamped rank while preserving the legacy one-time research list."""
    item = content.RESEARCH.get(item_id)
    if item and int(item.get("max_rank", 1)) > 1:
        try:
            rank = int(state.get("research_ranks", {}).get(item_id, 0))
        except (TypeError, ValueError, OverflowError):
            rank = 0
        return max(0, min(rank, int(item["max_rank"])))
    return 1 if item_id in (state.get("research") or []) else 0


def has_research(state: dict, item_id: str) -> bool:
    return research_rank(state, item_id) > 0


def research_bonus(state: dict, item_id: str) -> float:
    item = content.RESEARCH.get(item_id) or {}
    return research_rank(state, item_id) * float(item.get("per_rank", 0))


def research_cost(item: dict, rank: int) -> int:
    multiplier = max(1.0, float(item.get("cost_mult", 1.0)))
    return max(1, int(round(item["data"] * multiplier ** max(0, rank))))


def research_level(item: dict, rank: int) -> int:
    return int(item["level"]) + int(item.get("level_step", 0)) * max(0, rank)


def _research_discount(state: dict, item_id: str, base_cost: int) -> int:
    # The safety cap is above every configured maximum and protects future content.
    discount = min(0.75, max(0.0, research_bonus(state, item_id)))
    return max(1, int(base_cost * (1.0 - discount) + 0.5))


def research_effect_text(item: dict, rank: int) -> str:
    template = item.get("effect_template")
    if template:
        multiplier = 100 if item.get("effect_percent") else 1
        per_rank = float(item.get("per_rank", 0)) * multiplier
        total = rank * per_rank
        return template.format(rank=rank, max_rank=int(item.get("max_rank", 1)),
                               per_rank=f"{per_rank:g}", total=f"{total:g}")
    kind, target = item.get("kind"), item.get("target")
    if kind == "puzzle" and target in content.PUZZLE_TYPES:
        puzzle = content.PUZZLE_TYPES[target]
        return f"Unlocks {puzzle['name']} on the Targets tab. {puzzle['desc']}"
    if kind == "modifier" and target in content.MODIFIERS:
        modifier = content.MODIFIERS[target]
        return f"Adds {modifier['name']} targets to the random Target Board. {modifier['desc']}"
    if kind == "blueprint" and target in content.CONSUMABLES:
        consumable = content.CONSUMABLES[target]
        return f"Unlocks {consumable['name']} in the Shop, crafting and random drops. {consumable['desc']}"
    return item.get("effect", item["desc"])


def puzzle_unlocked(state: dict, puzzle_type: str) -> bool:
    ptype = content.PUZZLE_TYPES.get(puzzle_type)
    if not ptype:
        return False
    req = ptype.get("research")
    return not req or has_research(state, req)


def modifier_unlocked(state: dict, modifier_id: str) -> bool:
    mod = content.MODIFIERS.get(modifier_id)
    return bool(mod) and (not mod.get("research") or has_research(state, mod["research"]))


def consumable_unlocked(state: dict, item_id: str) -> bool:
    item = content.CONSUMABLES.get(item_id)
    if not item:
        return False
    blueprint = item.get("blueprint")
    return not blueprint or has_research(state, blueprint)


def research_view(state: dict) -> list[dict]:
    player_level = state.get("level", 1)
    out = []
    for item_id, item in content.RESEARCH.items():
        rank = research_rank(state, item_id)
        max_rank = int(item.get("max_rank", 1))
        maxed = rank >= max_rank
        required_level = research_level(item, rank)
        cost = research_cost(item, rank)
        current_effect = research_effect_text(item, rank)
        out.append({
            "id": item_id, "kind": item["kind"], "target": item["target"],
            "name": item["name"], "desc": item["desc"],
            "level": required_level, "data": cost,
            "researched": rank > 0, "rank": rank, "max_rank": max_rank,
            "repeatable": max_rank > 1, "maxed": maxed,
            "effect": current_effect, "current_effect": current_effect,
            "next_effect": research_effect_text(item, rank + 1) if not maxed and max_rank > 1 else "",
            "level_ok": player_level >= required_level,
            "affordable": state.get("data", 0) >= cost,
        })
    return out


def research_item(state: dict, item_id: str) -> dict:
    item = content.RESEARCH.get(item_id)
    if not item:
        return {"ok": False, "error": "Unknown research item."}
    rank = research_rank(state, item_id)
    max_rank = int(item.get("max_rank", 1))
    if rank >= max_rank:
        return {"ok": False, "error": "Already at max rank." if max_rank > 1 else "Already researched."}
    required_level = research_level(item, rank)
    cost = research_cost(item, rank)
    if state.get("level", 1) < required_level:
        return {"ok": False, "error": f"Requires level {required_level}."}
    if state.get("data", 0) < cost:
        return {"ok": False, "error": f"Requires {cost} data."}
    state["data"] -= cost
    if max_rank > 1:
        state.setdefault("research_ranks", {})[item_id] = rank + 1
    else:
        state.setdefault("research", []).append(item_id)
    rank_text = f" to rank {rank + 1}/{max_rank}" if max_rank > 1 else ""
    st.add_log(state, f"Researched {item['name']}{rank_text} (-{cost} data).", "research")
    result = {"ok": True, "name": item["name"], "spent": cost,
              "rank": rank + 1, "max_rank": max_rank, "repeatable": max_rank > 1}
    if item.get("kind") in ("puzzle", "modifier") or item_id == "upgrade_targets":
        result["message"] = "Target options updated. Paid modifier scans are preserved; new targets need a new scan."
        st.add_log(state, "Target options updated; scanned modifier snapshots preserved.", "research")
    return result


# --- budget ----------------------------------------------------------------------

def gear_bonus(state: dict, effect: str, puzzle_type: str | None = None) -> float:
    total = 0.0
    equipped = set(state.get("equipped", []))
    for gear in state.get("gear", []):
        if gear.get("uid") not in equipped:
            continue
        item = content.GEAR.get(gear.get("id"))
        if not item:
            continue
        if puzzle_type and item.get("puzzles") and puzzle_type not in item["puzzles"]:
            continue
        if "effects" in item:
            total += item["effects"].get(effect, 0)
        elif item.get("effect") == effect:
            total += item.get("amount", 0)
    return total


def _specialist_bonus(state: dict, puzzle_type: str, effect: str) -> float:
    if state.get("specialization") != puzzle_type:
        return 0.0
    rank = st.skill_rank(state, "specialist")
    if not rank:
        return 0.0
    return rank * {"turns": 1, "time": 3, "lives": 0.5, "scans": 1, "replays": 0.5}.get(effect, 0)


def budget(state: dict, puzzle_type: str) -> dict:
    level = state.get("level", 1)
    ptype = content.PUZZLE_TYPES[puzzle_type]
    out = {"turns": 0, "time": 0, "hints": 0, "lives": 0, "scans": 0, "replays": 0}
    # Intuition rank 1 is a real, visible benefit without making hints
    # abundant: later ranks improve only the reward-penalty reduction.
    intuition_hint = 1 if st.skill_rank(state, "intuition") >= 1 else 0
    out["hints"] = intuition_hint + int(gear_bonus(state, "hint", puzzle_type))

    def scaled(base_key: str, per_key: str, effect: str, minimum: int) -> int:
        total = ptype.get(base_key, 0) + level * ptype.get(per_key, 0)
        total += st.skill_bonus(state, effect, content)
        total += gear_bonus(state, effect, puzzle_type)
        total += _specialist_bonus(state, puzzle_type, effect)
        return max(minimum, int(total + 0.5))

    if "base_turns" in ptype:
        out["turns"] = scaled("base_turns", "turns_per_level", "turns", 1)
    if "base_time" in ptype:
        out["time"] = scaled("base_time", "time_per_level", "time", 5)
    if "base_lives" in ptype:
        out["lives"] = scaled("base_lives", "lives_per_level", "lives", 1)
    if "base_scans" in ptype:
        out["scans"] = scaled("base_scans", "scans_per_level", "scans", 0)
    if "base_replays" in ptype:
        out["replays"] = scaled("base_replays", "replays_per_level", "replays", 0)
    return out


# --- target board ------------------------------------------------------------------

def _target_key(puzzle_type: str, target_level: int, seed: int) -> str:
    return f"{puzzle_type}:{target_level}:{seed}"


def targets(state: dict) -> list[dict]:
    level = state.get("level", 1)
    seed = int(state.get("target_seed") or 1)
    snapshot_migration = not isinstance(state.get("scanned_modifiers"), dict)
    if snapshot_migration:
        state["scanned_modifiers"] = {}
    scanned_modifiers = state["scanned_modifiers"]
    rng = random.Random(seed)
    unlocked_mods = [mid for mid in content.MODIFIERS if modifier_unlocked(state, mid)]
    out = []
    target_rank = research_rank(state, "upgrade_targets")
    offsets = [-1, 0, 2, 5]
    if target_rank >= 1:
        offsets.insert(0, -3)
    if target_rank >= 2:
        offsets.insert(-1, 3)
    for ptype_id, ptype in content.PUZZLE_TYPES.items():
        bud = budget(state, ptype_id)
        locked = not puzzle_unlocked(state, ptype_id)
        seen = set()
        for offset in offsets:
            tl = max(1, min(level + 5, level + offset + rng.choice((-1, 0, 1))))
            if tl in seen:
                continue
            seen.add(tl)
            key = _target_key(ptype_id, tl, seed)
            modifier_id = None
            if not locked and unlocked_mods and rng.random() < 0.45:
                modifier_id = rng.choice(unlocked_mods)
            if snapshot_migration and key in state.get("scanned_targets", []):
                # Preserve what legacy players actually paid to reveal.
                scanned_modifiers[key] = modifier_id
            if key in scanned_modifiers:
                # Research may add options, but can never launder a paid scan.
                modifier_id = scanned_modifiers[key]
            scanned = key in state.get("scanned_targets", [])
            mod = content.MODIFIERS.get(modifier_id) if modifier_id else None
            modifier_view = None
            if mod:
                modifier_view = {
                    "id": modifier_id, "name": mod["name"], "icon": mod["icon"],
                    "desc": mod["desc"] if scanned else "Unscanned modifier — spend data to reveal its exact effect.",
                    "scanned": scanned,
                    "reward_mult": mod["reward_mult"] if scanned else None,
                }
            research_id = ptype.get("research")
            out.append({
                "key": key, "type": ptype_id, "name": ptype["name"], "icon": ptype["icon"],
                "desc": ptype["desc"], "limit": ptype["limit"], "target_level": tl,
                "difficulty": content.target_difficulty(ptype_id, tl), "budget": bud,
                "risk": "low" if tl <= level else ("medium" if tl <= level + 2 else "high"),
                "locked": locked, "research_id": research_id,
                "research": content.RESEARCH.get(research_id) if locked and research_id else None,
                "modifier": modifier_view,
                "modifier_id": modifier_id,
                "reward_mult": mod["reward_mult"] if mod and scanned else (1.0 if not mod else None),
                "scanned": scanned,
            })
    return out


def reroll_cost(state: dict) -> int:
    base = content.REROLL_BASE_DATA + state.get("level", 1) * content.REROLL_DATA_PER_LEVEL
    return _research_discount(state, "upgrade_reroll", base)


def scan_cost(state: dict) -> int:
    base = content.SCAN_BASE_DATA + state.get("level", 1) * content.SCAN_DATA_PER_LEVEL
    return _research_discount(state, "upgrade_scanner", base)


def reroll_targets(state: dict, rng: random.Random) -> dict:
    cost = reroll_cost(state)
    if state.get("data", 0) < cost:
        return {"ok": False, "error": f"Requires {cost} data."}
    state["data"] -= cost
    state["target_seed"] = rng.randrange(1, 2**31)
    state["scanned_targets"] = []
    state["scanned_modifiers"] = {}
    st.add_log(state, f"Rerolled target board (-{cost} data).", "research")
    return {"ok": True, "spent": cost, "targets": targets(state)}


def scan_target(state: dict, key: str) -> dict:
    target = next((t for t in targets(state) if t["key"] == key), None)
    if not target:
        return {"ok": False, "error": "Target is no longer on the board."}
    if target["locked"]:
        return {"ok": False, "error": "Research this puzzle type first."}
    if not target.get("modifier"):
        return {"ok": False, "error": "This target has no modifier to scan."}
    if target["scanned"]:
        return {"ok": False, "error": "This target is already scanned."}
    cost = scan_cost(state)
    if state.get("data", 0) < cost:
        return {"ok": False, "error": f"Requires {cost} data."}
    state["data"] -= cost
    state.setdefault("scanned_targets", []).append(key)
    state["scanned_targets"] = state["scanned_targets"][-200:]
    state.setdefault("scanned_modifiers", {})[key] = target.get("modifier_id")
    state["scanned_modifiers"] = dict(list(state["scanned_modifiers"].items())[-200:])
    st.add_log(state, f"Scanned a target modifier (-{cost} data).", "research")
    return {"ok": True, "spent": cost, "target": next(t for t in targets(state) if t["key"] == key)}


# --- starting puzzles and modifiers -------------------------------------------------

def _scale_budget(bud: dict, factor: float):
    for key in ("turns", "time", "lives", "scans", "replays"):
        if key not in bud:
            continue
        minimum = 1 if key in ("turns", "time", "lives") and bud[key] > 0 else 0
        bud[key] = max(minimum, int(bud[key] * factor + 0.5))


def start_puzzle(state: dict, puzzle_type: str, target_level: int, rng: random.Random,
                 modifier_id: str = "", special: dict | None = None,
                 allow_locked: bool = False) -> dict:
    from .puzzles import get_puzzle
    if puzzle_type not in content.PUZZLE_TYPES:
        return {"ok": False, "error": "Unknown puzzle type."}
    if not allow_locked and not puzzle_unlocked(state, puzzle_type):
        return {"ok": False, "error": "Research this puzzle type first."}
    level = state.get("level", 1)
    if target_level < 1 or target_level > level + 5:
        return {"ok": False, "error": f"Target level must be between 1 and {level + 5}."}
    active = state.get("active")
    if active and active.get("status") == "active":
        return {"ok": False, "error": "Finish or abandon your current puzzle first."}

    mod = content.MODIFIERS.get(modifier_id) if modifier_id else None
    if modifier_id and not mod:
        return {"ok": False, "error": "Unknown modifier."}
    if mod and not modifier_unlocked(state, modifier_id):
        return {"ok": False, "error": "Research this modifier first."}
    if mod and not special:
        assigned = any(t["type"] == puzzle_type and t["target_level"] == target_level
                       and t.get("modifier_id") == modifier_id for t in targets(state))
        if not assigned:
            return {"ok": False, "error": "That modifier is not assigned to this target."}

    bud = budget(state, puzzle_type)
    if mod:
        if mod.get("budget_mult"):
            _scale_budget(bud, mod["budget_mult"])
        if mod.get("unstable"):
            _scale_budget(bud, rng.uniform(0.75, 1.25))
        if mod.get("no_hints"):
            bud["hints"] = 0

    result = get_puzzle(puzzle_type).start(state, target_level, bud, rng)
    if not result.get("ok"):
        return result
    active = state["active"]
    active["hints_used"] = 0
    active["modifier"] = modifier_id or None
    active["reward_mult"] = float(mod["reward_mult"]) if mod else 1.0
    active["no_hints"] = bool(mod and mod.get("no_hints"))
    active["bonus"] = bool(mod and mod.get("bonus"))
    if special:
        for key, value in special.items():
            active[key] = value
    if active.get("mainframe"):
        active["hints_used"] = int(active["mainframe"].get("hints_used", 0))
    return result


# --- consumables ------------------------------------------------------------------

def add_consumable(state: dict, item_id: str, count: int = 1):
    inv = state.setdefault("consumables", {})
    inv[item_id] = inv.get(item_id, 0) + count


def consumable_count(state: dict, item_id: str) -> int:
    return int(state.get("consumables", {}).get(item_id, 0))


def random_consumable(state: dict, rng: random.Random) -> str:
    """Pick an unlocked drop using its rarity weight (hints are deliberately rare)."""
    available = [cid for cid in content.CONSUMABLES if consumable_unlocked(state, cid)]
    if not available:
        return "hint"
    weights = [content.CONSUMABLES[cid].get("drop_weight", 1.0) for cid in available]
    return rng.choices(available, weights=weights, k=1)[0]


def buy_consumable(state: dict, item_id: str) -> dict:
    item = content.CONSUMABLES.get(item_id)
    if not item:
        return {"ok": False, "error": "Unknown item."}
    if not consumable_unlocked(state, item_id):
        return {"ok": False, "error": "Research the blueprint first."}
    price = item["price"]
    if state["credits"] < price:
        return {"ok": False, "error": "Not enough credits."}
    state["credits"] -= price
    add_consumable(state, item_id, 1)
    st.add_log(state, f"Bought {item['name']} for {price} credits.", "market")
    return {"ok": True, "item": item["name"], "spent": price}


def craft_costs(state: dict, item_id: str) -> dict:
    item = content.CONSUMABLES.get(item_id)
    if not item:
        return {"credits": 0, "data": 0}
    recipe = item["craft"]
    return {
        "credits": _research_discount(state, "upgrade_crafting", int(recipe["credits"])),
        "data": _research_discount(state, "upgrade_crafting", int(recipe["data"])),
    }


def craft_consumable(state: dict, item_id: str) -> dict:
    item = content.CONSUMABLES.get(item_id)
    if not item:
        return {"ok": False, "error": "Unknown item."}
    if not consumable_unlocked(state, item_id):
        return {"ok": False, "error": "Research the blueprint first."}
    recipe = craft_costs(state, item_id)
    if state["credits"] < recipe["credits"] or state.get("data", 0) < recipe["data"]:
        return {"ok": False, "error": f"Requires {recipe['credits']} credits and {recipe['data']} data."}
    state["credits"] -= recipe["credits"]
    state["data"] -= recipe["data"]
    add_consumable(state, item_id, 1)
    st.add_log(state, f"Crafted {item['name']} (-{recipe['credits']}cr -{recipe['data']} data).", "market")
    return {"ok": True, "item": item["name"], "spent_credits": recipe["credits"],
            "spent_data": recipe["data"]}


def _apply_overclock(active: dict) -> dict:
    # Never double the multiplier when no real budget can be sacrificed.
    if active.get("turns_max"):
        remaining = int(active.get("turns_left", 0))
        if remaining <= 1:
            return {"ok": False, "error": "Overclock requires at least 2 turns."}
    elif active.get("lives_max"):
        remaining = int(active.get("lives_left", 0))
        if remaining <= 1:
            return {"ok": False, "error": "Overclock requires at least 2 lives."}
    elif active.get("time_max"):
        remaining = max(0, active.get("deadline", time.time()) - time.time())
        if remaining <= 0:
            return {"ok": False, "error": "Overclock requires remaining time."}
    else:
        return {"ok": False, "error": "This puzzle has no budget to overclock."}

    active["reward_mult"] = float(active.get("reward_mult", 1.0)) * 2
    if active.get("turns_max"):
        lost = max(1, int(remaining * 0.25 + 0.5))
        active["turns_left"] = max(1, remaining - lost)
    elif active.get("lives_max"):
        lost = max(1, int(remaining * 0.25 + 0.5))
        active["lives_left"] = max(1, remaining - lost)
    else:
        active["deadline"] = time.time() + remaining * 0.75
    return {"ok": True, "message": "Overclocked: double rewards, about 25% less remaining budget."}


def use_consumable(state: dict, item_id: str, rng: random.Random | None = None) -> dict:
    from .puzzles import get_puzzle
    active = state.get("active")
    if not active:
        return {"ok": False, "error": "No active puzzle."}
    if active.get("status") != "active":
        return {"ok": False, "error": "This puzzle is already over."}
    if consumable_count(state, item_id) <= 0:
        return {"ok": False, "error": "You have none left."}
    item = content.CONSUMABLES.get(item_id)
    if not item:
        return {"ok": False, "error": "Unknown item."}
    if active["type"] not in item.get("puzzles", content.ALL_PUZZLES):
        return {"ok": False, "error": "That item does not work on this puzzle."}
    if item["effect"] == "hint":
        return {"ok": False, "error": "Use the 💡 Hint button in the puzzle screen."}

    if item["effect"] == "overclock":
        result = _apply_overclock(active)
    else:
        puzzle = get_puzzle(active["type"])
        if not hasattr(puzzle, "apply_consumable"):
            return {"ok": False, "error": "Cannot use that here."}
        result = puzzle.apply_consumable(active, item)
    if not result.get("ok"):
        return result

    efficient = st.skill_bonus(state, "efficient", content)
    if rng and efficient > 0 and rng.random() < efficient:
        result["efficient"] = True
        result["message"] = result.get("message", "Used item.") + " Efficient: item not consumed!"
    else:
        state["consumables"][item_id] -= 1
        if state["consumables"][item_id] <= 0:
            del state["consumables"][item_id]
    st.add_log(state, f"Used {item['name']}.", "info")
    result["ok"] = True
    return result


def _record_hint_use(state: dict, active: dict, result: dict) -> dict:
    if result.get("ok"):
        active["hints_used"] = int(active.get("hints_used", 0)) + 1
        result["hints_used"] = active["hints_used"]
        result["hint_reward_mult"] = hint_reward_multiplier(state, active)
    return result


def use_hint(state: dict) -> dict:
    from .puzzles import get_puzzle
    active = state.get("active")
    if not active:
        return {"ok": False, "error": "No active puzzle."}
    if active.get("status") != "active":
        return {"ok": False, "error": "This puzzle is already over."}
    if active.get("no_hints"):
        return {"ok": False, "error": "This target disables all hints."}
    puzzle = get_puzzle(active["type"])
    if active.get("hints_left", 0) > 0:
        result = puzzle.apply_hint(active)
        if result.get("ok"):
            active["hints_left"] -= 1
        return _record_hint_use(state, active, result)
    if consumable_count(state, "hint") > 0:
        result = puzzle.apply_hint(active)
        if not result.get("ok"):
            return result
        state["consumables"]["hint"] -= 1
        if state["consumables"]["hint"] <= 0:
            del state["consumables"]["hint"]
        st.add_log(state, "Used a Hint Chip.", "info")
        result["used_chip"] = True
        return _record_hint_use(state, active, result)
    return {"ok": False, "error": "No hints left. Buy a Hint Chip in the shop."}


# --- skills -------------------------------------------------------------------------

def upgrade_skill(state: dict, skill_id: str) -> dict:
    skill = content.SKILLS.get(skill_id)
    if not skill:
        return {"ok": False, "error": "Unknown skill."}
    if state.get("level", 1) < skill.get("unlock_level", 1):
        return {"ok": False, "error": f"Unlocks at level {skill['unlock_level']}."}
    rank = st.skill_rank(state, skill_id)
    if rank >= skill["max_rank"]:
        return {"ok": False, "error": "Already at max rank."}
    if state.get("skill_points", 0) <= 0:
        return {"ok": False, "error": "No skill points available."}
    state["skill_points"] -= 1
    state.setdefault("skills", {})[skill_id] = rank + 1
    st.add_log(state, f"Skill {skill['name']} upgraded to rank {rank + 1}.", "success")
    return {"ok": True, "skill": skill["name"], "rank": rank + 1}


def set_specialization(state: dict, puzzle_type: str) -> dict:
    if puzzle_type not in content.PUZZLE_TYPES or not puzzle_unlocked(state, puzzle_type):
        return {"ok": False, "error": "Unknown or locked puzzle type."}
    if st.skill_rank(state, "specialist") <= 0:
        return {"ok": False, "error": "Unlock the Specialist skill first."}
    state["specialization"] = puzzle_type
    return {"ok": True, "specialization": puzzle_type}


def respec_cost(state: dict) -> int:
    ranks = sum(state.get("skills", {}).values())
    base = content.RESPEC_BASE_DATA + ranks * content.RESPEC_DATA_PER_RANK
    return _research_discount(state, "upgrade_respec", base)


def respec_skills(state: dict) -> dict:
    ranks = sum(state.get("skills", {}).values())
    if not ranks:
        return {"ok": False, "error": "No skills to reset."}
    cost = respec_cost(state)
    if state.get("data", 0) < cost:
        return {"ok": False, "error": f"Requires {cost} data."}
    state["data"] -= cost
    state["skill_points"] = state.get("skill_points", 0) + ranks
    state["skills"] = {}
    state["specialization"] = ""
    st.add_log(state, f"Reset all skills for {cost} data; {ranks} points refunded.", "research")
    return {"ok": True, "spent": cost, "refunded": ranks}


# --- gear ----------------------------------------------------------------------------

def gear_view(state: dict) -> list[dict]:
    """Refresh stored drop metadata so repurposed gear never shows stale instructions."""
    out = []
    for drop in state.get("gear", []):
        item = content.GEAR.get(drop.get("id"))
        merged = dict(drop)
        if item:
            for key in ("name", "icon", "rarity", "desc"):
                merged[key] = item[key]
        out.append(merged)
    return out


def toggle_equip(state: dict, uid: str) -> dict:
    item = next((g for g in state.get("gear", []) if g.get("uid") == uid), None)
    if not item:
        return {"ok": False, "error": "Gear not found."}
    equipped = state.setdefault("equipped", [])
    if uid in equipped:
        equipped.remove(uid)
        return {"ok": True, "equipped": False, "name": item["name"]}
    equipped.append(uid)
    return {"ok": True, "equipped": True, "name": item["name"]}


def grant_gear(state: dict, gear_id: str, rng: random.Random) -> dict | None:
    item = content.GEAR.get(gear_id)
    if not item:
        return None
    existing = next((g for g in state.get("gear", []) if g.get("id") == gear_id), None)
    if existing:
        base_value = content.RARITY_DATA_VALUE.get(item["rarity"], 50)
        value = int(base_value * (1.0 + research_bonus(state, "upgrade_salvage")) + 0.5)
        state["data"] = state.get("data", 0) + value
        return {"uid": existing.get("uid"), "id": gear_id, "name": item["name"],
                "icon": item["icon"], "rarity": item["rarity"], "desc": item["desc"],
                "duplicate": True, "data": value}
    drop = {"uid": rng.randbytes(6).hex(), "id": gear_id, "name": item["name"],
            "icon": item["icon"], "rarity": item["rarity"], "desc": item["desc"],
            "duplicate": False}
    state.setdefault("gear", []).append(drop)
    return drop


def roll_gear(state: dict, target_level: int, rng: random.Random) -> dict | None:
    level = state.get("level", 1)
    chance = content.GEAR_DROP_CHANCE_HIGH_TIER if target_level > level + 3 else content.GEAR_DROP_CHANCE
    chance += st.skill_bonus(state, "drop", content) + gear_bonus(state, "drop")
    if rng.random() > chance:
        return None
    return grant_gear(state, rng.choice(list(content.GEAR)), rng)


# --- rewards --------------------------------------------------------------------------

def hint_penalty_per_hint(state: dict) -> float:
    reduction = st.skill_bonus(state, "hint_mastery", content)
    return round(max(content.HINT_PENALTY_MIN_PER_HINT,
                     content.HINT_REWARD_PENALTY_PER_HINT - reduction), 4)


def hint_reward_multiplier(state: dict, active: dict) -> float:
    used = max(0, int(active.get("hints_used", 0)))
    multiplier = 1.0 - used * hint_penalty_per_hint(state)
    return round(max(content.HINT_REWARD_MIN_MULT, multiplier), 4)


def budget_ratio(active: dict) -> float:
    if active.get("turns_max"):
        return max(0.0, active.get("turns_left", 0) / max(1, active["turns_max"]))
    if active.get("lives_max"):
        return max(0.0, active.get("lives_left", 0) / max(1, active["lives_max"]))
    if active.get("time_max"):
        remaining = max(0.0, active.get("deadline", 0) - time.time())
        return max(0.0, remaining / max(1, active["time_max"]))
    return 0.0


def reward_puzzle(state: dict, puzzle_type: str, target_level: int, rng: random.Random,
                  active_override: dict | None = None) -> dict:
    level = state.get("level", 1)
    active = active_override if active_override is not None else (state.get("active") or {})
    mult = float(active.get("reward_mult", 1.0))
    if active.get("mainframe"):
        mult *= content.MAINFRAME_REWARD_MULT
    diff_mult = max(0.5, target_level / max(1, level))
    credits_before_hints = int(rng.uniform(80, 160) * target_level * diff_mult * mult)
    base_data = int(rng.uniform(40, 90) * target_level * diff_mult * mult)
    xp_before_hints = int(rng.uniform(30, 60) * (1 + target_level * 0.2) * mult)
    hints_used = max(0, int(active.get("hints_used", 0)))
    clean_data_bonus = 0
    data = base_data
    if hints_used == 0:
        data = int(base_data * (1.0 + research_bonus(state, "upgrade_clean_data")) + 0.5)
        clean_data_bonus = data - base_data
    hint_mult = hint_reward_multiplier(state, active)
    credits = int(credits_before_hints * hint_mult)
    xp = int(xp_before_hints * hint_mult)
    crypto = 0
    if rng.random() < min(0.6, 0.08 * target_level):
        crypto = int((rng.randint(3, 8) + target_level // 3) * mult)

    state["credits"] += credits
    state["data"] += data
    state["crypto"] = int(state.get("crypto", 0)) + crypto
    levels = st.grant_xp(state, xp)
    state["breaches_won"] = state.get("breaches_won", 0) + 1
    solved = state.setdefault("puzzles_solved", {})
    solved[puzzle_type] = solved.get(puzzle_type, 0) + 1

    consumable_drop = None
    drop_chance = 0.35 + st.skill_bonus(state, "drop", content) + gear_bonus(state, "drop")
    if rng.random() < drop_chance:
        cid = random_consumable(state, rng)
        add_consumable(state, cid, 1)
        consumable_drop = content.CONSUMABLES[cid]["name"]
    gear_drop = roll_gear(state, target_level, rng)

    bonus_crypto = 0
    if active.get("bonus") and budget_ratio(active) >= 0.25:
        bonus_crypto = 2 + target_level // 2
        state["crypto"] += bonus_crypto

    st.add_log(state, f"Solved {puzzle_type} (lv {target_level}): +{credits}cr +{data}data +{xp}xp"
               + (f" +{crypto}crypto" if crypto else "")
               + (f" (hints: {hints_used}, credit/XP ×{hint_mult:.0%})" if hints_used else ""), "success")
    return {"credits": credits, "data": data, "xp": xp, "crypto": crypto,
            "levels_gained": levels, "consumable_drop": consumable_drop,
            "gear_drop": gear_drop, "reward_mult": mult, "bonus_crypto": bonus_crypto,
            "hints_used": hints_used, "hint_reward_mult": hint_mult,
            "clean_data_bonus": clean_data_bonus,
            "credits_before_hints": credits_before_hints, "xp_before_hints": xp_before_hints}


def record_loss(state: dict, puzzle_type: str, target_level: int,
                active_override: dict | None = None) -> dict:
    state["breaches_lost"] = state.get("breaches_lost", 0) + 1
    active = active_override if active_override is not None else (state.get("active") or {})
    credits_lost = 0
    mod = content.MODIFIERS.get(active.get("modifier") or "")
    if mod and mod.get("loss_credit_loss"):
        credits_lost = int(state.get("credits", 0) * mod["loss_credit_loss"])
        state["credits"] -= credits_lost
    st.add_log(state, f"Failed {puzzle_type} (lv {target_level})."
               + (f" Honeypot cost {credits_lost} credits." if credits_lost else ""), "fail")
    return {"credits_lost": credits_lost}


def tick_active(state: dict):
    from .puzzles import get_puzzle
    active = state.get("active")
    if not active:
        return
    active.setdefault("hints_used", 0)
    if active.get("status") != "active":
        return
    puzzle = get_puzzle(active["type"])
    if hasattr(puzzle, "check_timeout"):
        puzzle.check_timeout(active)
    if active.get("status") == "active" and hasattr(puzzle, "check_win"):
        puzzle.check_win(active)


# --- crypto crates ---------------------------------------------------------------------

def _utc_date() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def weekly_cosmetic() -> dict:
    now = datetime.now(timezone.utc)
    key = f"{now.isocalendar().year}-W{now.isocalendar().week:02d}"
    digest = hashlib.sha256(f"Breach-weekly:{key}".encode()).hexdigest()
    return content.COSMETICS[int(digest[:8], 16) % len(content.COSMETICS)]


def crate_view(state: dict) -> dict:
    return {"crates": content.CRATES, "pity": state.get("crate_pity", {}),
            "weekly_cosmetic": weekly_cosmetic(), "cosmetics": state.get("cosmetics", [])}


def _weighted_outcome(odds: dict, rng: random.Random) -> str:
    outcomes = list(odds)
    weights = [odds[key] for key in outcomes]
    return rng.choices(outcomes, weights=weights, k=1)[0]


def _grant_cosmetic(state: dict, cosmetic: dict) -> dict:
    if cosmetic["id"] in state.get("cosmetics", []):
        state["data"] = state.get("data", 0) + 100
        return {**cosmetic, "duplicate": True, "data": 100}
    state.setdefault("cosmetics", []).append(cosmetic["id"])
    if cosmetic["type"] == "title" and cosmetic["name"] not in state.setdefault("titles", []):
        state["titles"].append(cosmetic["name"])
    return {**cosmetic, "duplicate": False}


def open_crate(state: dict, crate_id: str, rng: random.Random) -> dict:
    crate = content.CRATES.get(crate_id)
    if not crate:
        return {"ok": False, "error": "Unknown crate."}
    if state.get("crypto", 0) < crate["price"]:
        return {"ok": False, "error": f"Requires {crate['price']} crypto."}
    state["crypto"] -= crate["price"]
    stats = state.setdefault("stats", {})
    stats["crates_opened"] = stats.get("crates_opened", 0) + 1
    pity = state.get("crate_pity", {}).get(crate_id, 0) + 1
    forced = pity >= crate["pity"]
    outcome = ("gear_epic" if rng.random() < 0.8 else "gear_legendary") if forced else _weighted_outcome(crate["odds"], rng)
    result = {"outcome": outcome, "forced_by_pity": forced}

    if outcome == "credits":
        amount = int(rng.randint(150, 400) * (1 + state.get("level", 1) * 0.08))
        state["credits"] += amount
        result.update(kind="credits", amount=amount)
    elif outcome == "data":
        amount = int(rng.randint(80, 220) * (1 + state.get("level", 1) * 0.08))
        state["data"] += amount
        result.update(kind="data", amount=amount)
    elif outcome == "consumable":
        cid = random_consumable(state, rng)
        add_consumable(state, cid, 1)
        result.update(kind="consumable", item_id=cid, name=content.CONSUMABLES[cid]["name"],
                      icon=content.CONSUMABLES[cid]["icon"])
    elif outcome.startswith("gear_"):
        rarity = outcome.split("_", 1)[1]
        pool = [gid for gid, item in content.GEAR.items() if item["rarity"] == rarity]
        gear = grant_gear(state, rng.choice(pool), rng)
        result.update(kind="gear", gear=gear)
    elif outcome == "cosmetic":
        cosmetic = weekly_cosmetic() if crate_id == "blackmarket" else rng.choice(content.COSMETICS)
        result.update(kind="cosmetic", cosmetic=_grant_cosmetic(state, cosmetic))

    if outcome in ("gear_epic", "gear_legendary"):
        pity = 0
    state.setdefault("crate_pity", {})[crate_id] = pity
    st.add_log(state, f"Opened {crate['name']}: {outcome}.", "market")
    result["pity"] = pity
    return {"ok": True, "result": result}


# --- credit slots ------------------------------------------------------------------------

def _slot_center_result(center) -> tuple[bool, str | None]:
    """Validate a center row and return (three_of_a_kind, configured outcome)."""
    if not isinstance(center, (list, tuple)) or len(center) != 3:
        raise ValueError("A Slots payline needs three symbols")
    if any(symbol not in content.SLOT_SYMBOLS for symbol in center):
        raise ValueError("Unknown Slots symbol")
    matched = center[0] == center[1] == center[2]
    outcome = content.SLOT_SYMBOLS[center[0]].get("outcome") if matched else None
    return matched, outcome


def _build_slot_reels(outcome: str, rng: random.Random) -> list[list[str]]:
    """Build three top/center/bottom reels whose center row determines the prize."""
    patterns = content.SLOT_CENTER_PATTERNS.get(outcome)
    symbols = content.SLOT_REEL_SYMBOLS
    if not isinstance(patterns, list) or not patterns or len(symbols) < 3:
        raise ValueError("Slots reels are not configured correctly")
    center = list(rng.choice(patterns))
    matched, payline_outcome = _slot_center_result(center)
    if outcome == "nothing":
        if matched:
            raise ValueError("A losing Slots payline cannot contain three equal symbols")
    elif not matched or payline_outcome != outcome:
        raise ValueError("Slots payline and outcome do not agree")

    # Top and bottom rows are decoration. Avoid accidental three-of-a-kind there
    # so the highlighted center payline is the only possible winning row.
    for _attempt in range(128):
        reels = [[rng.choice(symbols), center[column], rng.choice(symbols)]
                 for column in range(3)]
        if any(len({reels[column][row] for column in range(3)}) == 1 for row in (0, 2)):
            continue
        return reels
    raise ValueError("Could not build non-winning outer Slots rows")


def play_gokast(state: dict, bet_id: str, rng: random.Random) -> dict:
    bet = next((item for item in content.GOKAST_BETS if item["id"] == bet_id), None)
    if not bet:
        return {"ok": False, "error": "Unknown Slots bet."}
    odds = bet.get("odds", {})
    if (not odds or any(not isinstance(weight, (int, float)) or weight < 0 for weight in odds.values())
            or abs(sum(odds.values()) - 100.0) > 0.0001):
        return {"ok": False, "error": "Slots odds are not configured correctly."}
    for outcome in odds:
        if outcome not in content.SLOT_CENTER_PATTERNS:
            return {"ok": False, "error": "Slots paylines are not configured correctly."}
        if outcome.startswith("gear_"):
            rarity = outcome.split("_", 1)[1]
            if not any(item["rarity"] == rarity for item in content.GEAR.values()):
                return {"ok": False, "error": "Slots gear is not configured correctly."}
    try:
        price = int(bet["price"])
        consolation_credits = int(bet["consolation_credits"])
        jackpot_credits = int(bet["jackpot_credits"])
        jackpot_data = int(bet["jackpot_data"])
        jackpot_crypto = int(bet["jackpot_crypto"])
    except (KeyError, TypeError, ValueError, OverflowError):
        return {"ok": False, "error": "Slots stakes or prizes are not configured correctly."}
    if price <= 0 or min(consolation_credits, jackpot_credits, jackpot_data, jackpot_crypto) < 0:
        return {"ok": False, "error": "Slots stakes or prizes are not configured correctly."}
    if state.get("credits", 0) < price:
        return {"ok": False, "error": f"Requires {price} credits."}

    # Generate and validate the complete result and its prize before charging.
    # In particular, a compromised RNG cannot turn a Bronze spin into gear or
    # a Silver spin into permanent loot by returning an outcome outside its odds.
    try:
        outcome = _weighted_outcome(odds, rng)
        if outcome not in odds or odds[outcome] <= 0:
            raise ValueError("Slots outcome is not enabled for this stake")
        reels = _build_slot_reels(outcome, rng)
        payline = [reel[1] for reel in reels]
        matched, payline_outcome = _slot_center_result(payline)
        if (outcome == "nothing" and matched) or (outcome != "nothing" and
                (not matched or payline_outcome != outcome)):
            raise ValueError("Slots result failed payline validation")
        prize = {}
        if outcome == "consumable":
            item_id = random_consumable(state, rng)
            item = content.CONSUMABLES[item_id]
            prize = {"item_id": item_id, "item_name": item["name"], "item_icon": item["icon"]}
        elif outcome.startswith("gear_"):
            rarity = outcome.split("_", 1)[1]
            pool = [gid for gid, item in content.GEAR.items() if item["rarity"] == rarity]
            gear_id = rng.choice(pool)
            if gear_id not in content.GEAR:
                raise ValueError("Slots gear prize is invalid")
            prize = {"gear_id": gear_id}
    except (KeyError, IndexError, TypeError, ValueError):
        return {"ok": False, "error": "Slots reels or prizes are not configured correctly."}

    state["credits"] -= price
    tracking = state.setdefault("gokast", {})
    tracking["plays"] = int(tracking.get("plays", 0)) + 1
    tracking["wagered"] = int(tracking.get("wagered", 0)) + price
    result = {"bet_id": bet_id, "name": bet["name"], "icon": bet["icon"],
              "outcome": outcome, "kind": "nothing", "spent": price, "credit_return": 0,
              "reels": reels, "payline": payline, "payline_index": 1,
              "win": outcome != "nothing"}

    if outcome == "consolation":
        amount = consolation_credits
        state["credits"] += amount
        result.update(kind="credits", amount=amount, credit_return=amount)
    elif outcome == "break_even":
        state["credits"] += price
        result.update(kind="credits", amount=price, credit_return=price)
    elif outcome == "jackpot":
        credits = jackpot_credits
        data = jackpot_data
        crypto = jackpot_crypto
        state["credits"] += credits
        state["data"] = state.get("data", 0) + data
        state["crypto"] = int(state.get("crypto", 0)) + crypto
        tracking["jackpots"] = int(tracking.get("jackpots", 0)) + 1
        result.update(kind="jackpot", amount=credits, data=data, crypto=crypto, credit_return=credits)
    elif outcome == "consumable":
        item_id = prize["item_id"]
        add_consumable(state, item_id, 1)
        result.update(kind="consumable", item_id=item_id, item_name=prize["item_name"],
                      item_icon=prize["item_icon"], amount=1)
    elif outcome.startswith("gear_"):
        gear = grant_gear(state, prize["gear_id"], rng)
        result.update(kind="gear", gear=gear)

    st.add_log(state, f"Played {bet['name']} (-{price}cr): {outcome}.", "market")
    return {"ok": True, "gokast": result}


# --- daily challenge ---------------------------------------------------------------------

def daily_info(state: dict) -> dict:
    date = _utc_date()
    ptype = content.DAILY_PUZZLES[int(date.replace("-", "")) % len(content.DAILY_PUZZLES)]
    level = state.get("level", 1)
    seed = int(hashlib.sha256(f"Breach-daily:{date}:{ptype}:{level}".encode()).hexdigest()[:16], 16)
    completed = state.get("daily", {}).get("date") == date and state.get("daily", {}).get("best_score", 0) > 0
    return {"date": date, "puzzle_type": ptype, "target_level": level, "seed": seed,
            "completed": completed,
            "best_score": state.get("daily", {}).get("best_score", 0) if state.get("daily", {}).get("date") == date else 0}


def start_daily(state: dict) -> dict:
    info = daily_info(state)
    if info["completed"]:
        return {"ok": False, "error": "Today's daily challenge is already completed."}
    special = {"daily": {"date": info["date"]}}
    return start_puzzle(state, info["puzzle_type"], info["target_level"],
                        random.Random(info["seed"]), special=special, allow_locked=True)


def record_daily(state: dict, active: dict) -> dict:
    daily = active.get("daily") or {}
    date = daily.get("date") or _utc_date()
    score = int(active.get("target_level", 1) * 100 + budget_ratio(active) * 100)
    reward_mult = 1.0 + research_bonus(state, "upgrade_daily")
    crypto = int((2 + active.get("target_level", 1) // 3) * reward_mult + 0.5)
    data = int((25 + active.get("target_level", 1) * 5) * reward_mult + 0.5)
    state["crypto"] = state.get("crypto", 0) + crypto
    state["data"] = state.get("data", 0) + data
    record = state.setdefault("daily", {})
    if record.get("date") != date:
        record.update({"date": date, "best_score": 0, "attempts": 0, "wins": 0})
    record["best_score"] = max(record.get("best_score", 0), score)
    record["attempts"] = record.get("attempts", 0) + 1
    record["wins"] = record.get("wins", 0) + 1
    state.setdefault("stats", {})["daily_wins"] = state.get("stats", {}).get("daily_wins", 0) + 1
    st.add_log(state, f"Daily challenge complete: {score} points.", "success")
    return {"score": score, "crypto": crypto, "data": data, "date": date,
            "research_mult": reward_mult}


# --- Mainframe ---------------------------------------------------------------------

def mainframe_info(state: dict) -> dict:
    level = state.get("level", 1)
    tier = (level // 5) * 5
    today = _utc_date()
    unlocked = [pt for pt in content.ALL_PUZZLES if puzzle_unlocked(state, pt)]
    seed = int(hashlib.sha256(f"Breach-mainframe:{tier}:{today}".encode()).hexdigest()[:16], 16)
    rng = random.Random(seed)
    stages = [rng.choice(unlocked), rng.choice(unlocked)] if unlocked else ["code_crack", "grid_breach"]
    if len(unlocked) > 1 and stages[0] == stages[1]:
        stages[1] = next(pt for pt in unlocked if pt != stages[0])
    return {"available": level >= 5, "tier": tier, "attempted_today": state.get("mainframe_last") == today,
            "stages": stages, "wins": state.get("mainframe_wins", 0), "date": today}


def start_mainframe(state: dict, rng: random.Random) -> dict:
    info = mainframe_info(state)
    if not info["available"]:
        return {"ok": False, "error": "Mainframe unlocks at level 5."}
    if info["attempted_today"]:
        return {"ok": False, "error": "Today's Mainframe attempt has already been used."}
    special = {"mainframe": {"tier": info["tier"], "stage": 1,
                             "stages": info["stages"], "date": info["date"]}}
    result = start_puzzle(state, info["stages"][0], info["tier"], rng, special=special)
    if result.get("ok"):
        state["mainframe_last"] = info["date"]
        st.add_log(state, f"Mainframe tier {info['tier']} started: stage 1/2.", "info")
    return result


def advance_mainframe(state: dict, rng: random.Random) -> dict:
    active = state.get("active") or {}
    mainframe = active.get("mainframe") or {}
    stage = int(mainframe.get("stage", 1)) + 1
    stages = mainframe.get("stages") or ["code_crack", "grid_breach"]
    if stage > len(stages):
        return {"ok": False, "error": "Invalid Mainframe stage."}
    special = {"mainframe": {"tier": mainframe.get("tier", 5), "stage": stage,
                             "stages": stages, "date": mainframe.get("date") or _utc_date(),
                             "hints_used": int(active.get("hints_used", 0))}}
    result = start_puzzle(state, stages[stage - 1], int(mainframe.get("tier", 5)), rng, special=special)
    if result.get("ok"):
        st.add_log(state, f"Mainframe stage {stage}/2 started.", "info")
    return result


# --- mastery and titles -----------------------------------------------------------------

def check_mastery(state: dict) -> list[dict]:
    unlocked = []
    for ptype, solved in state.get("puzzles_solved", {}).items():
        if ptype not in content.PUZZLE_TYPES:
            continue
        for tier in content.MASTERY_TIERS:
            key = f"{ptype}:{tier['count']}"
            if solved < tier["count"] or key in state.get("mastery", []):
                continue
            state.setdefault("mastery", []).append(key)
            state["data"] = state.get("data", 0) + tier["data"]
            state["crypto"] = state.get("crypto", 0) + tier["crypto"]
            title = f"{content.PUZZLE_TYPES[ptype]['name']} {tier['suffix']}"
            if title not in state.setdefault("titles", []):
                state["titles"].append(title)
            unlocked.append({"key": key, "title": title, "data": tier["data"], "crypto": tier["crypto"]})
            st.add_log(state, f"Mastery unlocked: {title}.", "achievement")
    return unlocked


def set_title(state: dict, title: str) -> dict:
    if title and title not in state.get("titles", []):
        return {"ok": False, "error": "Title not unlocked."}
    state["active_title"] = title
    return {"ok": True, "title": title}


# --- visual themes ---------------------------------------------------------------

def selected_theme(state: dict) -> str:
    theme = state.get("theme", "hacker")
    if not isinstance(theme, str):
        return "hacker"
    if theme in content.CORE_THEMES:
        return theme
    if theme in content.COSMETIC_THEMES and theme in state.get("cosmetics", []):
        return theme
    return "hacker"


def set_theme(state: dict, theme: str) -> dict:
    if not isinstance(theme, str) or (theme not in content.CORE_THEMES and theme not in content.COSMETIC_THEMES):
        return {"ok": False, "error": "Unknown theme."}
    if theme in content.COSMETIC_THEMES and theme not in state.get("cosmetics", []):
        return {"ok": False, "error": "Theme not unlocked."}
    state["theme"] = theme
    return {"ok": True, "theme": selected_theme(state)}
