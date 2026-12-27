"""
Signal Sequence — memory puzzle (Simon says).
A sequence of colored signals plays back; the player must repeat it from
memory. A wrong input costs a life; zero lives fails the breach. Replays
re-play the sequence (bumping playback_id so the frontend replays it), and
consumables can grant extra lives, an instant replay or slower playback.
Difficulty (length/speed/colors) scales with the TARGET level; lives and
replays scale with the player's own budget.
"""

import random
import time
from .. import content


def start(state: dict, target_level: int, budget: dict, rng: random.Random) -> dict:
    diff = content.target_difficulty("signal_sequence", target_level)
    colors = diff["colors"]
    sequence = [rng.randrange(colors) for _ in range(diff["length"])]
    lives = max(1, int(budget.get("lives") or 1))
    state["active"] = {
        "type": "signal_sequence",
        "target_level": target_level,
        "sequence": sequence,
        "position": 0,
        "colors": colors,
        "lives_left": lives,
        "lives_max": lives,
        "replays_left": max(0, int(budget.get("replays") or 0)),
        "speed_ms": diff["speed_ms"],
        "playback_id": 1,
        "hint": None,
        "hints_left": budget.get("hints", 0),
        "status": "active",
        "started_at": int(time.time()),
    }
    return {"ok": True, "view": view(state)}


def view(state: dict) -> dict | None:
    a = state.get("active")
    if not a or a.get("type") != "signal_sequence":
        return None
    return {
        "type": "signal_sequence",
        "target_level": a["target_level"],
        # the sequence is public on purpose: the frontend needs it for playback
        "sequence": a["sequence"],
        "position": a["position"],
        "colors": a["colors"],
        "lives_left": a["lives_left"],
        "lives_max": a["lives_max"],
        "replays_left": a.get("replays_left", 0),
        "speed_ms": a["speed_ms"],
        "playback_id": a["playback_id"],
        "hint": a.get("hint"),
        "hints_left": a.get("hints_left", 0),
        "status": a["status"],
    }


def input(state: dict, value, rng: random.Random) -> dict:
    """Input one color. Correct advances the position (full sequence wins);
    wrong costs a life (zero lives loses). Invalid colors are rejected without
    costing a life."""
    a = state.get("active")
    if not a or a.get("type") != "signal_sequence":
        return {"ok": False, "error": "No active Signal Sequence."}
    if a["status"] != "active":
        return {"ok": False, "error": "This puzzle is already over."}
    colors = a["colors"]
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < colors:
        return {"ok": False, "error": f"Invalid color. Pick a number from 0 to {colors - 1}."}
    a["hint"] = None
    if value == a["sequence"][a["position"]]:
        a["position"] += 1
        if a["position"] >= len(a["sequence"]):
            a["status"] = "won"
            return {"ok": True, "status": "won", "view": view(state)}
        return {"ok": True, "status": "active", "view": view(state)}
    a["lives_left"] -= 1
    if a["lives_left"] <= 0:
        a["status"] = "lost"
        return {"ok": True, "status": "lost", "view": view(state)}
    return {"ok": True, "status": "active", "view": view(state)}


def replay(state: dict) -> dict:
    """Spend one replay to re-play the sequence (increments playback_id)."""
    a = state.get("active")
    if not a or a.get("type") != "signal_sequence":
        return {"ok": False, "error": "No active Signal Sequence."}
    if a["status"] != "active":
        return {"ok": False, "error": "This puzzle is already over."}
    if a.get("replays_left", 0) <= 0:
        return {"ok": False, "error": "No replays left."}
    a["replays_left"] -= 1
    a["playback_id"] += 1
    return {"ok": True, "status": "active", "view": view(state)}


def apply_hint(active: dict) -> dict:
    """Reveal the next expected color."""
    if active.get("status") != "active":
        return {"ok": False, "error": "This puzzle is already over."}
    sequence = active["sequence"]
    position = active.get("position", 0)
    if position >= len(sequence):
        return {"ok": False, "error": "The sequence is already complete."}
    color = sequence[position]
    active["hint"] = color
    return {"ok": True, "message": f"Signal {position + 1} is color {color}.",
            "hint": color}


def apply_consumable(active: dict, item: dict) -> dict:
    """Supported effects: 'lives' (+amount lives), 'replay' (instant replay)
    and 'slow' (+amount ms playback speed). Anything else is rejected."""
    if not active or active.get("type") != "signal_sequence":
        return {"ok": False, "error": "No active Signal Sequence."}
    if active.get("status") != "active":
        return {"ok": False, "error": "This puzzle is already over."}
    effect = item.get("effect")
    if effect == "lives":
        amount = int(item.get("amount", 1))
        active["lives_left"] += amount
        active["lives_max"] += amount
        return {"ok": True, "message": f"+{amount} life. Lives: {active['lives_left']}."}
    if effect == "replay":
        active["playback_id"] += 1
        return {"ok": True, "message": "Replaying the sequence.",
                "playback_id": active["playback_id"]}
    if effect == "slow":
        amount = int(item.get("amount", 300))
        active["speed_ms"] += amount
        active["playback_id"] += 1  # replay immediately so the new speed is audible
        return {"ok": True, "message": f"Playback slowed by {amount} ms per signal; replaying now.",
                "speed_ms": active["speed_ms"], "playback_id": active["playback_id"]}
    return {"ok": False, "error": "Cannot use that here."}
