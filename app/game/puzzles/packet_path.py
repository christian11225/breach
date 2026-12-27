"""
Packet Path — scan a network and route a packet to its goal.

A generated safe path guarantees that every board is solvable.  Honeypots are
private and are placed only outside that path; scans reveal individual nodes
and adjacent-honeypot clues without exposing the rest of the board.
"""

import random
import time
from collections import deque

from .. import content

_ORTHOGONAL = ((-1, 0), (0, 1), (1, 0), (0, -1))


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _cell(value):
    """Convert persisted coordinate forms to an (r, c) tuple."""
    if isinstance(value, dict):
        value = [value.get("r"), value.get("c")]
    if isinstance(value, str):
        parts = value.split(",")
        if len(parts) != 2:
            return None
        try:
            value = [int(parts[0].strip()), int(parts[1].strip())]
        except (TypeError, ValueError):
            return None
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    r, c = value
    if not _is_int(r) or not _is_int(c):
        return None
    return r, c


def _cell_set(values):
    """Read a private coordinate collection, returning None if malformed."""
    if values is None:
        return set()
    single = _cell(values)
    if single is not None:
        return {single}
    if isinstance(values, dict):
        values = list(values.keys())
    elif isinstance(values, str):
        values = [values]
    try:
        iterator = iter(values)
    except TypeError:
        return None
    result = set()
    for value in iterator:
        cell = _cell(value)
        if cell is None:
            return None
        result.add(cell)
    return result


def _public_cell(value):
    cell = _cell(value)
    return list(cell) if cell is not None else None


def _inside(cell, size) -> bool:
    return (cell is not None and _is_int(size) and size > 0
            and 0 <= cell[0] < size and 0 <= cell[1] < size)


def _neighbours(cell, size):
    r, c = cell
    for dr, dc in _ORTHOGONAL:
        rr, cc = r + dr, c + dc
        if 0 <= rr < size and 0 <= cc < size:
            yield rr, cc


def _random_path(size, rng, max_length=None):
    """Return a random simple path, optionally bounded by its cell count."""
    source = (0, 0)
    sink = (size - 1, size - 1)
    path = [source]
    visited = {source}

    def visit(cell):
        if cell == sink:
            return True
        if max_length is not None and len(path) >= max_length:
            return False
        r, c = cell
        candidates = []
        for dr, dc in _ORTHOGONAL:
            nxt = (r + dr, c + dc)
            if (0 <= nxt[0] < size and 0 <= nxt[1] < size
                    and nxt not in visited):
                candidates.append(nxt)
        rng.shuffle(candidates)
        for nxt in candidates:
            visited.add(nxt)
            path.append(nxt)
            if visit(nxt):
                return True
            path.pop()
            visited.remove(nxt)
        return False

    return path if visit(source) else None


def _monotonic_path(size, rng):
    """Fallback random simple path using only down/right moves."""
    if size == 1:
        return [(0, 0)]
    moves = [(1, 0)] * (size - 1) + [(0, 1)] * (size - 1)
    rng.shuffle(moves)
    r = c = 0
    path = [(r, c)]
    for dr, dc in moves:
        r += dr
        c += dc
        path.append((r, c))
    return path


def _generate(size, requested_honeypots, rng):
    """Return a safe path and honeypots outside it."""
    total = size * size
    shortest = max(1, 2 * size - 1)
    # Content levels are chosen so the requested count fits.  Capping also
    # keeps custom difficulties valid when a board is too small to fit them.
    count = min(requested_honeypots, max(0, total - shortest))
    max_path_length = total - count
    path = _random_path(size, rng, max_length=max_path_length)
    if path is None:
        path = _monotonic_path(size, rng)
    # The fallback is shortest, so this is only a defensive guard for custom
    # RNG/difficulty combinations.
    if len(path) > max_path_length:
        path = _monotonic_path(size, rng)
        count = min(count, max(0, total - len(path)))

    on_path = set(path)
    candidates = [(r, c) for r in range(size) for c in range(size)
                  if (r, c) not in on_path]
    count = min(count, len(candidates))
    honeypots = rng.sample(candidates, count) if count else []
    return path, honeypots


def _nonnegative_int(value):
    if not _is_int(value) or value < 0:
        return None
    return value


def start(state: dict, target_level: int, budget: dict, rng: random.Random) -> dict:
    if not isinstance(state, dict) or not isinstance(budget, dict):
        return {"ok": False, "error": "Invalid puzzle state or budget."}
    if not _is_int(target_level) or target_level < 1:
        return {"ok": False, "error": "Invalid target level."}
    try:
        diff = content.target_difficulty("packet_path", target_level)
        size = diff["size"]
        requested_honeypots = diff["honeypots"]
    except (KeyError, TypeError, AttributeError):
        return {"ok": False, "error": "Invalid Packet Path difficulty."}
    if (not _is_int(size) or size < 1
            or not _is_int(requested_honeypots) or requested_honeypots < 0):
        return {"ok": False, "error": "Invalid Packet Path difficulty."}
    turns = _nonnegative_int(budget.get("turns", 8))
    scans = _nonnegative_int(budget.get("scans", 1))
    hints = _nonnegative_int(budget.get("hints", 0))
    shield = _nonnegative_int(budget.get("shield", 0))
    if turns is None or scans is None or hints is None or shield is None:
        return {"ok": False, "error": "Invalid puzzle budget."}
    try:
        path, honeypots = _generate(size, requested_honeypots, rng)
    except (AttributeError, TypeError, ValueError, IndexError):
        return {"ok": False, "error": "Invalid random generator."}

    state["active"] = {
        "type": "packet_path",
        "target_level": target_level,
        "size": size,
        "position": [0, 0],
        "goal": [size - 1, size - 1],
        "turns_left": turns,
        "turns_max": turns,
        "scans_left": scans,
        "scans_max": scans,
        "scanned": [],
        "revealed": {},
        "clues": {},
        "shield": shield,
        "hint": None,
        "hints_left": hints,
        # Private generation data; view() never includes these fields.
        "honeypots": [[r, c] for r, c in honeypots],
        "safe_path": [[r, c] for r, c in path],
        "status": "active",
        "started_at": int(time.time()),
    }
    return {"ok": True, "view": view(state)}


def view(state: dict) -> dict | None:
    if not isinstance(state, dict):
        return None
    a = state.get("active")
    if not isinstance(a, dict) or a.get("type") != "packet_path":
        return None
    scanned = a.get("scanned", [])
    if not isinstance(scanned, (list, tuple)):
        scanned = []
    revealed = a.get("revealed", {})
    clues = a.get("clues", {})
    return {
        "type": "packet_path",
        "target_level": a.get("target_level"),
        "size": a.get("size"),
        "position": _public_cell(a.get("position")),
        "goal": _public_cell(a.get("goal")),
        "turns_left": a.get("turns_left", 0),
        "turns_max": a.get("turns_max", 0),
        "scans_left": a.get("scans_left", 0),
        "scans_max": a.get("scans_max", 0),
        "scanned": [_public_cell(value) for value in scanned],
        "revealed": dict(revealed) if isinstance(revealed, dict) else {},
        "clues": dict(clues) if isinstance(clues, dict) else {},
        "shield": a.get("shield", 0),
        "hints_left": a.get("hints_left", 0),
        "hint": _public_cell(a.get("hint")),
        "status": a.get("status"),
        "started_at": a.get("started_at"),
    }


def _action_active(state):
    if not isinstance(state, dict):
        return None, {"ok": False, "error": "No active Packet Path."}
    a = state.get("active")
    if not isinstance(a, dict) or a.get("type") != "packet_path":
        return None, {"ok": False, "error": "No active Packet Path."}
    if a.get("status") != "active":
        return None, {"ok": False, "error": "This puzzle is already over."}
    return a, None


def _result(state, active):
    return {"ok": True, "status": active["status"], "view": view(state)}


def _target(a, r, c):
    size = a.get("size")
    if not _is_int(size) or size < 1 or not _is_int(r) or not _is_int(c):
        return None
    if not (0 <= r < size and 0 <= c < size):
        return None
    return r, c


def _adjacent_honeypot_count(cell, size, honeypots):
    return sum(1 for neighbour in _neighbours(cell, size) if neighbour in honeypots)


def _scan(state, a, r, c):
    scans = a.get("scans_left")
    if not _is_int(scans) or scans < 0:
        return {"ok": False, "error": "Invalid scan budget."}
    if scans == 0:
        return {"ok": False, "error": "No scans left."}
    size = a["size"]
    honeypots = _cell_set(a.get("honeypots", []))
    if honeypots is None:
        return {"ok": False, "error": "Invalid honeypot data."}
    scanned = a.get("scanned")
    revealed = a.get("revealed")
    clues = a.get("clues")
    if not isinstance(scanned, list) or not isinstance(revealed, dict) or not isinstance(clues, dict):
        return {"ok": False, "error": "Invalid scan state."}

    a["scans_left"] = scans - 1
    key = f"{r},{c}"
    revealed[key] = "honeypot" if (r, c) in honeypots else "safe"
    if not any(_cell(value) == (r, c) for value in scanned):
        scanned.append([r, c])
    # Each orthogonal neighbour receives its own adjacent-honeypot count.
    for neighbour in _neighbours((r, c), size):
        nr, nc = neighbour
        clues[f"{nr},{nc}"] = _adjacent_honeypot_count(neighbour, size, honeypots)
    a["hint"] = None
    return _result(state, a)


def _move(state, a, r, c):
    size = a["size"]
    position = _cell(a.get("position"))
    goal = _cell(a.get("goal"))
    if not _inside(position, size) or not _inside(goal, size):
        return {"ok": False, "error": "Invalid packet position."}
    if abs(r - position[0]) + abs(c - position[1]) != 1:
        return {"ok": False, "error": "Move to an orthogonally adjacent node."}
    turns = a.get("turns_left")
    shield = a.get("shield", 0)
    if not _is_int(turns) or not _is_int(shield) or shield < 0:
        return {"ok": False, "error": "Invalid move budget."}
    honeypots = _cell_set(a.get("honeypots", []))
    if honeypots is None:
        return {"ok": False, "error": "Invalid honeypot data."}
    if turns <= 0:
        a["status"] = "lost"
        a["hint"] = None
        return _result(state, a)

    a["turns_left"] = turns - 1
    a["position"] = [r, c]
    a["hint"] = None

    if (r, c) in honeypots:
        if shield > 0:
            a["shield"] = shield - 1
        else:
            a["status"] = "lost"
            return _result(state, a)
    if (r, c) == goal:
        # Reaching the goal on the last turn is still a win.
        a["status"] = "won"
    elif a["turns_left"] <= 0:
        a["status"] = "lost"
    return _result(state, a)


def action(state: dict, r: int, c: int, mode: str, rng: random.Random) -> dict:
    """Perform a ``move`` or ``scan`` at an orthogonal grid coordinate."""
    a, error = _action_active(state)
    if error:
        return error
    if mode not in ("move", "scan"):
        return {"ok": False, "error": "Mode must be 'move' or 'scan'."}
    target = _target(a, r, c)
    if target is None:
        return {"ok": False, "error": "Invalid cell."}
    r, c = target
    if mode == "scan":
        return _scan(state, a, r, c)
    return _move(state, a, r, c)


def apply_hint(active: dict) -> dict:
    """Reveal the next cell on a safe BFS route from the current position."""
    if not isinstance(active, dict) or active.get("type") != "packet_path":
        return {"ok": False, "error": "No active Packet Path."}
    if active.get("status") != "active":
        return {"ok": False, "error": "This puzzle is already over."}
    size = active.get("size")
    start_cell = _cell(active.get("position"))
    goal = _cell(active.get("goal"))
    if not _inside(start_cell, size) or not _inside(goal, size):
        return {"ok": False, "error": "Invalid packet position."}
    honeypots = _cell_set(active.get("honeypots", []))
    if honeypots is None:
        return {"ok": False, "error": "Invalid honeypot data."}
    if start_cell == goal:
        return {"ok": False, "error": "The packet is already at the goal."}

    # The current cell is allowed as the BFS origin even if a shielded move
    # brought the packet onto a honeypot; all subsequent cells must be safe.
    queue = deque([start_cell])
    parent = {start_cell: None}
    while queue and goal not in parent:
        current = queue.popleft()
        for neighbour in _neighbours(current, size):
            if neighbour in parent or neighbour in honeypots:
                continue
            parent[neighbour] = current
            queue.append(neighbour)
            if neighbour == goal:
                break
    if goal not in parent:
        return {"ok": False, "error": "No safe route to the goal."}

    route = []
    current = goal
    while current is not None:
        route.append(current)
        current = parent[current]
    route.reverse()
    if len(route) < 2:
        return {"ok": False, "error": "No safe route to the goal."}
    r, c = route[1]
    hint = [r, c]
    active["hint"] = hint
    return {
        "ok": True,
        "message": f"Move to row {r + 1}, column {c + 1}.",
        "hint": hint,
    }


def _item_details(item):
    if isinstance(item, str):
        item = content.CONSUMABLES.get(item)
    if not isinstance(item, dict):
        return None, None
    effect = item.get("effect")
    default_amount = 2 if effect in ("turns", "scans") else 1
    return effect, item.get("amount", default_amount)


def apply_consumable(active: dict, item) -> dict:
    """Apply Extra Turn, Deep Scan, or Decoy to an active Packet Path."""
    if not isinstance(active, dict) or active.get("type") != "packet_path":
        return {"ok": False, "error": "No active Packet Path."}
    if active.get("status") != "active":
        return {"ok": False, "error": "This puzzle is already over."}
    effect, amount = _item_details(item)
    if effect not in ("turns", "scans", "shield"):
        return {"ok": False, "error": "Cannot use that here."}
    if not _is_int(amount) or amount <= 0:
        return {"ok": False, "error": "Invalid consumable amount."}

    if effect == "turns":
        left, maximum = active.get("turns_left"), active.get("turns_max")
        if not _is_int(left) or not _is_int(maximum):
            return {"ok": False, "error": "Invalid turn budget."}
        active["turns_left"] = left + amount
        active["turns_max"] = maximum + amount
        message = f"Added {amount} turns."
    elif effect == "scans":
        left, maximum = active.get("scans_left"), active.get("scans_max")
        if not _is_int(left) or not _is_int(maximum):
            return {"ok": False, "error": "Invalid scan budget."}
        active["scans_left"] = left + amount
        active["scans_max"] = maximum + amount
        message = f"Added {amount} scans."
    else:
        shield = active.get("shield", 0)
        if not _is_int(shield) or shield < 0:
            return {"ok": False, "error": "Invalid shield budget."}
        active["shield"] = shield + amount
        message = f"Added {amount} shield."
    return {"ok": True, "message": message, "amount": amount}
