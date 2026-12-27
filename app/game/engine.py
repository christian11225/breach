"""
Breach — game engine: budget (level-gating), consumables, rewards, targets.

The core idea: a puzzle's difficulty scales with the TARGET level, while the
player's budget (turns/time/hints) scales with their OWN level + skills + gear.
Low level => high-level targets are effectively impossible. Consumables give a
temporary edge; permanent gear is rare.
"""

import random
import time
from . import state as st
from . import content


# --- budget (level-gating) -----------------------------------------------------

def gear_bonus(state: dict, effect: str) -> float:
    """Sum permanent gear bonuses for an effect (equipped gear only)."""
    total = 0.0
    equipped = set(state.get("equipped", []))
    for g in state.get("gear", []):
        if g.get("uid") not in equipped:
            continue
        item = content.GEAR.get(g.get("id"))
        if not item:
            continue
        if "effects" in item:
            total += item["effects"].get(effect, 0)
        elif item.get("effect") == effect:
            total += item.get("amount", 0)
    return total


def budget(state: dict, puzzle_type: str) -> dict:
    """Compute the player's budget for a puzzle type.
    Returns dict with the relevant limits: turns, time, hints."""
    level = state.get("level", 1)
    ptype = content.PUZZLE_TYPES[puzzle_type]
    out = {"turns": 0, "time": 0, "hints": 0}

    # hints: from skills + gear (start with these free)
    out["hints"] = int(st.skill_bonus(state, "hint", content) + gear_bonus(state, "hint"))

    if ptype["limit"] == "turns":
        total = ptype["base_turns"] + level * ptype["turns_per_level"]
        total += st.skill_bonus(state, "turns", content)
        total += gear_bonus(state, "turns")
        out["turns"] = int(total + 0.5)
    elif ptype["limit"] == "time":
        total = ptype["base_time"] + level * ptype["time_per_level"]
        total += st.skill_bonus(state, "time", content)
        total += gear_bonus(state, "time")
        out["time"] = int(total + 0.5)
    return out


# --- targets ---------------------------------------------------------------------

def targets(state: dict) -> list[dict]:
    """A board of puzzle targets scaled around the player's level.
    Higher target levels = harder puzzles but better rewards. Targets far above
    your level are effectively impossible with your current budget."""
    level = state.get("level", 1)
    out = []
    offsets = [-1, 0, 2, 5]
    for ptype_id, ptype in content.PUZZLE_TYPES.items():
        bud = budget(state, ptype_id)
        seen = set()
        for off in offsets:
            tl = max(1, level + off)
            if tl in seen:
                continue
            seen.add(tl)
            diff = content.target_difficulty(ptype_id, tl)
            out.append({
                "type": ptype_id,
                "name": ptype["name"],
                "icon": ptype["icon"],
                "desc": ptype["desc"],
                "limit": ptype["limit"],
                "target_level": tl,
                "difficulty": diff,
                "budget": bud,
                "risk": ("low" if tl <= level else
                         "medium" if tl <= level + 2 else "high"),
            })
    return out


# --- consumables ----------------------------------------------------------------

def add_consumable(state: dict, item_id: str, count: int = 1):
    inv = state.setdefault("consumables", {})
    inv[item_id] = inv.get(item_id, 0) + count


def consumable_count(state: dict, item_id: str) -> int:
    return int(state.get("consumables", {}).get(item_id, 0))


def buy_consumable(state: dict, item_id: str) -> dict:
    """Shop sells ONLY consumables."""
    item = content.CONSUMABLES.get(item_id)
    if not item:
        return {"ok": False, "error": "Unknown item."}
    price = item["price"]
    if state["credits"] < price:
        return {"ok": False, "error": "Not enough credits."}
    state["credits"] -= price
    add_consumable(state, item_id, 1)
    st.add_log(state, f"Bought {item['name']} for {price} credits.", "market")
    return {"ok": True, "item": item["name"], "spent": price}


def use_consumable(state: dict, item_id: str) -> dict:
    """Apply a consumable to the ACTIVE puzzle. Single use.
    Hint Chips are used via use_hint() (the Hint button) instead."""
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

    effect = item["effect"]
    ptype = active["type"]

    if effect == "hint":
        return {"ok": False, "error": "Use the 💡 Hint button in the puzzle screen."}
    elif effect == "turns":
        if ptype != "code_crack":
            return {"ok": False, "error": "Only works on Code Crack."}
        active["turns_left"] += item.get("amount", 2)
        active["turns_max"] += item.get("amount", 2)
    elif effect == "time":
        if ptype != "grid_breach":
            return {"ok": False, "error": "Only works on Grid Breach."}
        active["deadline"] += item.get("amount", 15)
    else:
        return {"ok": False, "error": "Cannot use that here."}

    # consume one
    state["consumables"][item_id] -= 1
    if state["consumables"][item_id] <= 0:
        del state["consumables"][item_id]
    st.add_log(state, f"Used {item['name']}.", "info")
    return {"ok": True, "message": f"Used {item['name']}."}


def use_hint(state: dict) -> dict:
    """Use a hint on the active puzzle: free hints first, then Hint Chips."""
    from .puzzles import get_puzzle
    active = state.get("active")
    if not active:
        return {"ok": False, "error": "No active puzzle."}
    if active.get("status") != "active":
        return {"ok": False, "error": "This puzzle is already over."}
    pz = get_puzzle(active["type"])

    if active.get("hints_left", 0) > 0:
        res = pz.apply_hint(active)
        if res.get("ok"):
            active["hints_left"] -= 1
        return res
    if consumable_count(state, "hint") > 0:
        res = pz.apply_hint(active)
        if not res.get("ok"):
            return res
        state["consumables"]["hint"] -= 1
        if state["consumables"]["hint"] <= 0:
            del state["consumables"]["hint"]
        st.add_log(state, "Used a Hint Chip.", "info")
        res["used_chip"] = True
        return res
    return {"ok": False, "error": "No hints left. Buy a Hint Chip in the shop."}


# --- skills ----------------------------------------------------------------------

def upgrade_skill(state: dict, skill_id: str) -> dict:
    sk = content.SKILLS.get(skill_id)
    if not sk:
        return {"ok": False, "error": "Unknown skill."}
    if state.get("level", 1) < sk.get("unlock_level", 1):
        return {"ok": False, "error": f"Unlocks at level {sk['unlock_level']}."}
    rank = st.skill_rank(state, skill_id)
    if rank >= sk["max_rank"]:
        return {"ok": False, "error": "Already at max rank."}
    if state.get("skill_points", 0) <= 0:
        return {"ok": False, "error": "No skill points available."}
    state["skill_points"] -= 1
    state.setdefault("skills", {})[skill_id] = rank + 1
    st.add_log(state, f"Skill {sk['name']} upgraded to rank {rank + 1}.", "success")
    return {"ok": True, "skill": sk["name"], "rank": rank + 1}


# --- gear ------------------------------------------------------------------------

def toggle_equip(state: dict, uid: str) -> dict:
    gear = state.get("gear", [])
    item = next((g for g in gear if g.get("uid") == uid), None)
    if not item:
        return {"ok": False, "error": "Gear not found."}
    equipped = state.setdefault("equipped", [])
    if uid in equipped:
        equipped.remove(uid)
        return {"ok": True, "equipped": False, "name": item["name"]}
    equipped.append(uid)
    return {"ok": True, "equipped": True, "name": item["name"]}


# --- rewards -------------------------------------------------------------------

def roll_gear(state: dict, target_level: int, rng: random.Random) -> dict | None:
    """Rare permanent gear drop. Chance rises if the target was above your level."""
    level = state.get("level", 1)
    chance = content.GEAR_DROP_CHANCE
    if target_level > level + 3:
        chance = content.GEAR_DROP_CHANCE_HIGH_TIER
    if rng.random() > chance:
        return None
    gid = rng.choice(list(content.GEAR.keys()))
    item = content.GEAR[gid]
    drop = {
        "uid": rng.randbytes(6).hex(),
        "id": gid,
        "name": item["name"],
        "icon": item["icon"],
        "rarity": item["rarity"],
        "desc": item["desc"],
    }
    state.setdefault("gear", []).append(drop)
    return drop


def reward_puzzle(state: dict, puzzle_type: str, target_level: int, rng: random.Random) -> dict:
    """Grant rewards for solving a puzzle. Returns a summary."""
    level = state.get("level", 1)
    # scale rewards with target level relative to player
    diff_mult = max(0.5, target_level / max(1, level))
    credits = int(rng.uniform(80, 160) * target_level * diff_mult)
    data = int(rng.uniform(40, 90) * target_level * diff_mult)
    xp = int(rng.uniform(30, 60) * (1 + target_level * 0.2))
    crypto = 0
    # crypto chance rises for harder targets
    if rng.random() < min(0.5, 0.08 * target_level):
        crypto = rng.randint(3, 8) + target_level // 3

    state["credits"] += credits
    state["data"] += data
    state["crypto"] = int(state.get("crypto", 0)) + crypto
    levels = st.grant_xp(state, xp)
    state["breaches_won"] = state.get("breaches_won", 0) + 1
    solved = state.setdefault("puzzles_solved", {})
    solved[puzzle_type] = solved.get(puzzle_type, 0) + 1

    # consumable drop (common) — shop items can also be won
    consumable_drop = None
    if rng.random() < 0.35:
        cid = rng.choice(list(content.CONSUMABLES.keys()))
        add_consumable(state, cid, 1)
        consumable_drop = content.CONSUMABLES[cid]["name"]

    # rare permanent gear drop
    gear_drop = roll_gear(state, target_level, rng)

    st.add_log(state, f"Solved {puzzle_type} (lv {target_level}): +{credits}cr +{data}data +{xp}xp"
               + (f" +{crypto}crypto" if crypto else ""), "success")
    return {
        "credits": credits, "data": data, "xp": xp, "crypto": crypto,
        "levels_gained": levels, "consumable_drop": consumable_drop,
        "gear_drop": gear_drop,
    }


def record_loss(state: dict, puzzle_type: str, target_level: int):
    state["breaches_lost"] = state.get("breaches_lost", 0) + 1
    st.add_log(state, f"Failed {puzzle_type} (lv {target_level}).", "fail")


def tick_active(state: dict):
    """Time-based puzzles can expire between requests; mark them lost."""
    from .puzzles import get_puzzle
    active = state.get("active")
    if not active or active.get("status") != "active":
        return
    pz = get_puzzle(active["type"])
    if hasattr(pz, "check_timeout"):
        pz.check_timeout(active)
