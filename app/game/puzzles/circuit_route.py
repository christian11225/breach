"""
Circuit Route — rotate tiles to connect the source to the sink.

Tiles are bit masks: N=1, E=2, S=4 and W=8.  Ordinary adjoining tiles must
point at one another.  SOURCE and SINK are fixed endpoints: an ordinary tile
only needs to point toward the endpoint, whose decorative mask is ignored.
The private solved grid is used for hints, while winning is always determined
from the current grid.
"""

import random
import time
from collections import deque

from .. import content

N, E, S, W = 1, 2, 4, 8
_ALL_BITS = N | E | S | W
_DIRECTIONS = ((N, -1, 0), (E, 0, 1), (S, 1, 0), (W, 0, -1))
_OPPOSITE = {N: S, E: W, S: N, W: E}


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def rotate_mask(mask: int) -> int:
    """Rotate one tile clockwise (N -> E -> S -> W -> N)."""
    return ((mask << 1) & _ALL_BITS) | (N if mask & W else 0)


def _cell(value):
    """Return an (r, c) tuple for the coordinate representations we persist."""
    if isinstance(value, str):
        parts = value.split(",")
        if len(parts) != 2:
            return None
        try:
            value = [int(parts[0]), int(parts[1])]
        except (TypeError, ValueError):
            return None
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    r, c = value
    if not _is_int(r) or not _is_int(c):
        return None
    return r, c


def _valid_grid(grid, size) -> bool:
    if not _is_int(size) or size < 1 or not isinstance(grid, (list, tuple)):
        return False
    if len(grid) != size:
        return False
    for row in grid:
        if not isinstance(row, (list, tuple)) or len(row) != size:
            return False
        for mask in row:
            if not _is_int(mask) or not 0 <= mask <= _ALL_BITS:
                return False
    return True


def _endpoints(size):
    return {(0, 0), (size - 1, size - 1)}


def _connection_data(grid, size) -> dict:
    """Return usable links and the cells actually powered from SOURCE.

    SOURCE and SINK are fixed endpoints.  On an edge touching an endpoint,
    only the ordinary tile has to point toward that endpoint; the endpoint's
    own decorative mask is deliberately ignored.  Between two ordinary tiles
    both sides must still point at each other.
    """
    if not _valid_grid(grid, size):
        return {"links": [], "powered": [], "connected": False, "link_count": 0}
    links = [[0] * size for _ in range(size)]
    endpoints = _endpoints(size)
    for r in range(size):
        for c in range(size):
            for bit, dr, dc in _DIRECTIONS:
                rr, cc = r + dr, c + dc
                if not (0 <= rr < size and 0 <= cc < size):
                    continue
                here_fixed = (r, c) in endpoints
                there_fixed = (rr, cc) in endpoints
                if here_fixed and there_fixed:
                    connected = True
                elif here_fixed:
                    connected = bool(grid[rr][cc] & _OPPOSITE[bit])
                elif there_fixed:
                    connected = bool(grid[r][c] & bit)
                else:
                    connected = bool(grid[r][c] & bit and grid[rr][cc] & _OPPOSITE[bit])
                if connected:
                    links[r][c] |= bit
                    links[rr][cc] |= _OPPOSITE[bit]

    source = (0, 0)
    sink = (size - 1, size - 1)
    queue = deque([source])
    seen = {source}
    while queue:
        r, c = queue.popleft()
        for bit, dr, dc in _DIRECTIONS:
            if not links[r][c] & bit:
                continue
            rr, cc = r + dr, c + dc
            if (rr, cc) not in seen:
                seen.add((rr, cc))
                queue.append((rr, cc))
    link_count = sum(mask.bit_count() for row in links for mask in row) // 2
    return {"links": links, "powered": [list(cell) for cell in sorted(seen)],
            "connected": sink in seen, "link_count": link_count}


def is_connected(grid, size=None) -> bool:
    """Return whether usable connections join SOURCE and SINK.

    Ordinary links are reciprocal; fixed endpoints accept an ordinary neighbour
    pointing toward them. This deliberately does not compare against a stored
    solution: decoys and player-created alternate routes count as well.
    """
    if size is None:
        try:
            size = len(grid)
        except (TypeError, AttributeError):
            return False
    return _connection_data(grid, size)["connected"]


def check_win(active: dict):
    """Mark any currently valid route as won, including alternate routes."""
    if not isinstance(active, dict) or active.get("type") != "circuit_route":
        return
    if active.get("status") != "active":
        return
    size = active.get("size")
    if _valid_grid(active.get("grid"), size) and is_connected(active["grid"], size):
        active["status"] = "won"
        active["hint"] = None


def _random_path(size, rng):
    """Find a random simple orthogonal path from source to sink with DFS."""
    source = (0, 0)
    sink = (size - 1, size - 1)
    path = [source]
    visited = {source}

    def visit(cell):
        if cell == sink:
            return True
        r, c = cell
        candidates = []
        for _bit, dr, dc in _DIRECTIONS:
            rr, cc = r + dr, c + dc
            if 0 <= rr < size and 0 <= cc < size and (rr, cc) not in visited:
                candidates.append((rr, cc))
        rng.shuffle(candidates)
        for nxt in candidates:
            visited.add(nxt)
            path.append(nxt)
            if visit(nxt):
                return True
            path.pop()
            visited.remove(nxt)
        return False

    visit(source)
    return path


def _build_solution(size, path, rng, decoys=True):
    """Build the solved masks for a path, optionally filling other tiles."""
    grid = [[0] * size for _ in range(size)]
    for (r, c), (rr, cc) in zip(path, path[1:]):
        dr, dc = rr - r, cc - c
        bit = next(bit for bit, br, bc in _DIRECTIONS if (br, bc) == (dr, dc))
        grid[r][c] |= bit
        grid[rr][cc] |= _OPPOSITE[bit]
    on_path = set(path)
    if decoys:
        for r in range(size):
            for c in range(size):
                if (r, c) not in on_path:
                    # Empty decoys are allowed too, but nonzero tiles make the
                    # board more interesting; all masks remain rotatable.
                    grid[r][c] = rng.randrange(1, _ALL_BITS + 1)
    return grid


def _copy_grid(grid):
    return [list(row) for row in grid]


def _generate(size, scramble, rng):
    """Return (scrambled grid, solved grid, path), never initially solved."""
    # A solved scramble is rejected and regenerated.  The limit is only a
    # safeguard for unusual RNG implementations; the fallback below is still
    # random-path based and guaranteed to be unsolved.
    for _attempt in range(128):
        path = _random_path(size, rng)
        solution = _build_solution(size, path, rng, decoys=True)
        grid = _copy_grid(solution)
        ordinary = [(r, c) for r in range(size) for c in range(size)
                    if (r, c) not in _endpoints(size)]
        if not ordinary:
            raise ValueError("Circuit Route needs ordinary tiles")
        for _ in range(max(1, scramble)):
            r, c = ordinary[rng.randrange(len(ordinary))]
            grid[r][c] = rotate_mask(grid[r][c])
        if not is_connected(grid, size):
            return grid, solution, path

    # With no decoy connections, rotating every ordinary path tile once breaks
    # the unique route while preserving every tile's connector count.  Fixed
    # endpoints are never scrambled, so a new board never asks for an endpoint
    # rotation and the fallback remains solvable through the stored solution.
    path = _random_path(size, rng)
    solution = _build_solution(size, path, rng, decoys=False)
    grid = _copy_grid(solution)
    for r, c in path:
        if (r, c) not in _endpoints(size):
            grid[r][c] = rotate_mask(grid[r][c])
    return grid, solution, path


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
        diff = content.target_difficulty("circuit_route", target_level)
        size = diff["size"]
        scramble = diff["scramble"]
    except (KeyError, TypeError, AttributeError):
        return {"ok": False, "error": "Invalid Circuit Route difficulty."}
    if not _is_int(size) or size < 2 or not _is_int(scramble) or scramble < 0:
        return {"ok": False, "error": "Invalid Circuit Route difficulty."}
    turns = _nonnegative_int(budget.get("turns", 10))
    hints = _nonnegative_int(budget.get("hints", 0))
    if turns is None or hints is None:
        return {"ok": False, "error": "Invalid puzzle budget."}
    try:
        grid, solution, path = _generate(size, scramble, rng)
    except (AttributeError, TypeError, ValueError, IndexError):
        return {"ok": False, "error": "Invalid random generator."}

    state["active"] = {
        "type": "circuit_route",
        "target_level": target_level,
        "size": size,
        "grid": grid,
        "turns_left": turns,
        "turns_max": turns,
        "history": [],
        # Private solution material; view() never includes these fields.
        "solution": solution,
        "solution_path": [[r, c] for r, c in path],
        "hint": None,
        "hints_left": hints,
        "status": "active",
        "started_at": int(time.time()),
    }
    return {"ok": True, "view": view(state)}


def view(state: dict) -> dict | None:
    if not isinstance(state, dict):
        return None
    a = state.get("active")
    if not isinstance(a, dict) or a.get("type") != "circuit_route":
        return None
    grid = a.get("grid", [])
    size = a.get("size")
    connections = _connection_data(grid, size)
    return {
        "type": "circuit_route",
        "target_level": a.get("target_level"),
        "size": size,
        "grid": _copy_grid(grid) if isinstance(grid, (list, tuple)) else [],
        "fixed_endpoints": [[0, 0], [size - 1, size - 1]] if _is_int(size) and size >= 1 else [],
        "links": connections["links"],
        "powered": connections["powered"],
        "connected": connections["connected"],
        "link_count": connections["link_count"],
        "turns_left": a.get("turns_left", 0),
        "turns_max": a.get("turns_max", 0),
        "hints_left": a.get("hints_left", 0),
        "hint": list(a["hint"]) if isinstance(a.get("hint"), (list, tuple)) else a.get("hint"),
        "status": a.get("status"),
        "started_at": a.get("started_at"),
    }


def _action_active(state):
    if not isinstance(state, dict):
        return None, {"ok": False, "error": "No active Circuit Route."}
    a = state.get("active")
    if not isinstance(a, dict) or a.get("type") != "circuit_route":
        return None, {"ok": False, "error": "No active Circuit Route."}
    if a.get("status") != "active":
        return None, {"ok": False, "error": "This puzzle is already over."}
    return a, None


def _result(state, active):
    return {"ok": True, "status": active["status"], "view": view(state)}


def rotate(state: dict, r: int, c: int, rng: random.Random) -> dict:
    """Rotate one ordinary tile clockwise, spending one turn.

    SOURCE and SINK are fixed and reject rotation without spending a turn.
    """
    a, error = _action_active(state)
    if error:
        return error
    size = a.get("size")
    if not _is_int(r) or not _is_int(c) or not _is_int(size):
        return {"ok": False, "error": "Invalid cell."}
    if not (0 <= r < size and 0 <= c < size):
        return {"ok": False, "error": "Invalid cell."}
    grid = a.get("grid")
    if not _valid_grid(grid, size):
        return {"ok": False, "error": "Invalid circuit grid."}
    if (r, c) in _endpoints(size):
        return {"ok": False, "error": "SOURCE and SINK are fixed endpoints; rotate an ordinary tile.",
                "view": view(state)}
    turns = a.get("turns_left")
    if not _is_int(turns):
        return {"ok": False, "error": "Invalid turn budget."}
    if turns <= 0:
        a["status"] = "lost"
        a["hint"] = None
        return _result(state, a)

    previous = grid[r][c]
    a.setdefault("history", []).append({"r": r, "c": c, "previous": previous})
    grid[r][c] = rotate_mask(previous)
    a["turns_left"] = turns - 1
    a["hint"] = None

    # A winning rotation wins even when it consumes the final turn.
    check_win(a)
    if a["status"] == "active" and a["turns_left"] <= 0:
        a["status"] = "lost"
    return _result(state, a)


def apply_hint(active: dict) -> dict:
    """Reveal one path tile whose mask is not yet the solved mask."""
    if not isinstance(active, dict) or active.get("type") != "circuit_route":
        return {"ok": False, "error": "No active Circuit Route."}
    if active.get("status") != "active":
        return {"ok": False, "error": "This puzzle is already over."}
    size = active.get("size")
    grid = active.get("grid")
    solution = active.get("solution")
    if not _valid_grid(grid, size) or not _valid_grid(solution, size):
        return {"ok": False, "error": "Invalid circuit grid."}
    path = active.get("solution_path", [])
    if not isinstance(path, (list, tuple)):
        return {"ok": False, "error": "Invalid solution path."}
    for value in path:
        cell = _cell(value)
        if cell is None:
            return {"ok": False, "error": "Invalid solution path."}
        r, c = cell
        if not (0 <= r < size and 0 <= c < size):
            return {"ok": False, "error": "Invalid solution path."}
        if (r, c) in _endpoints(size):
            continue  # fixed endpoints never need a rotation hint
        if grid[r][c] != solution[r][c]:
            hint = [r, c]
            active["hint"] = hint
            return {
                "ok": True,
                "message": f"Rotate row {r + 1}, column {c + 1} toward the solved circuit.",
                "hint": hint,
            }
    return {"ok": False, "error": "The stored route is already aligned."}


def _item_details(item):
    if isinstance(item, str):
        item = content.CONSUMABLES.get(item)
    if not isinstance(item, dict):
        return None, None
    effect = item.get("effect")
    default_amount = 2 if effect == "turns" else 1
    return effect, item.get("amount", default_amount)


def apply_consumable(active: dict, item) -> dict:
    """Apply Extra Turn or Undo Chip to an active Circuit Route."""
    if not isinstance(active, dict) or active.get("type") != "circuit_route":
        return {"ok": False, "error": "No active Circuit Route."}
    if active.get("status") != "active":
        return {"ok": False, "error": "This puzzle is already over."}
    effect, amount = _item_details(item)
    if effect not in ("turns", "undo"):
        return {"ok": False, "error": "Cannot use that here."}

    if effect == "turns":
        if not _is_int(amount) or amount <= 0:
            return {"ok": False, "error": "Invalid consumable amount."}
        turns_left = active.get("turns_left")
        turns_max = active.get("turns_max")
        if not _is_int(turns_left) or not _is_int(turns_max):
            return {"ok": False, "error": "Invalid turn budget."}
        active["turns_left"] = turns_left + amount
        active["turns_max"] = turns_max + amount
        return {"ok": True, "message": f"Added {amount} turns.", "amount": amount}

    history = active.get("history")
    if not isinstance(history, list) or not history:
        return {"ok": False, "error": "No rotation to undo."}
    entry = history[-1]
    if isinstance(entry, dict):
        r, c = entry.get("r"), entry.get("c")
        previous = entry.get("previous", entry.get("previous_mask", entry.get("mask")))
    elif isinstance(entry, (list, tuple)) and len(entry) == 3:
        r, c, previous = entry
    else:
        return {"ok": False, "error": "Invalid rotation history."}
    size = active.get("size")
    grid = active.get("grid")
    if (not _is_int(r) or not _is_int(c) or not _is_int(size)
            or not (0 <= r < size and 0 <= c < size)
            or not _is_int(previous) or not 0 <= previous <= _ALL_BITS
            or not _valid_grid(grid, size)):
        return {"ok": False, "error": "Invalid rotation history."}
    if (r, c) in _endpoints(size):
        return {"ok": False, "error": "Fixed endpoints cannot be rotated or undone."}
    turns = active.get("turns_left")
    if not _is_int(turns):
        return {"ok": False, "error": "Invalid turn budget."}

    history.pop()
    grid[r][c] = previous
    active["turns_left"] = turns + 1
    active["hint"] = None
    check_win(active)
    return {"ok": True, "message": "Undid the last rotation.", "undone": [r, c]}
