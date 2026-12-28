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


def _blocked_cells(blocked, size):
    """Return a validated set of blocked coordinates, or None if malformed.

    Blocked cells are stored separately from the bit masks so old saves (which
    have no ``blocked`` field) keep their original ordinary empty decoys.
    """
    if blocked is None:
        return set()
    if not isinstance(blocked, (list, tuple, set)) or not _is_int(size) or size < 1:
        return None
    result = set()
    endpoints = _endpoints(size)
    for value in blocked:
        cell = _cell(value)
        if cell is None:
            return None
        r, c = cell
        if not (0 <= r < size and 0 <= c < size) or cell in endpoints or cell in result:
            return None
        result.add(cell)
    return result


def _connection_data(grid, size, blocked=None) -> dict:
    """Return usable links and the cells actually powered from SOURCE.

    SOURCE and SINK are fixed endpoints.  On an edge touching an endpoint,
    only the ordinary tile has to point toward that endpoint; the endpoint's
    own decorative mask is deliberately ignored.  Between two ordinary tiles
    both sides must still point at each other.  Blocked cells never participate
    in a link, a powered route, a hint or a rotation.
    """
    empty = {"links": [], "powered": [], "connected": False, "link_count": 0}
    if not _valid_grid(grid, size):
        return empty
    blocked_set = _blocked_cells(blocked, size)
    if blocked_set is None:
        return empty
    links = [[0] * size for _ in range(size)]
    endpoints = _endpoints(size)
    for r in range(size):
        for c in range(size):
            if (r, c) in blocked_set:
                continue
            for bit, dr, dc in _DIRECTIONS:
                rr, cc = r + dr, c + dc
                if not (0 <= rr < size and 0 <= cc < size) or (rr, cc) in blocked_set:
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


def is_connected(grid, size=None, blocked=None) -> bool:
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
    return _connection_data(grid, size, blocked)["connected"]


def check_win(active: dict):
    """Mark any currently valid route as won, including alternate routes."""
    if not isinstance(active, dict) or active.get("type") != "circuit_route":
        return
    if active.get("status") != "active":
        return
    size = active.get("size")
    if (_valid_grid(active.get("grid"), size)
            and is_connected(active["grid"], size, active.get("blocked"))):
        active["status"] = "won"
        active["hint"] = None


def _random_shortest_path(size, rng):
    """Retain the original helper's short random path for legacy callers."""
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
            nxt = (r + dr, c + dc)
            if 0 <= nxt[0] < size and 0 <= nxt[1] < size and nxt not in visited:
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

    visit(source)
    return path


def _random_path(size, rng, target_cells=None):
    """Find a random simple path, optionally with an exact long length.

    The reachability prune keeps the search small on 6x6 boards.  A deterministic
    snake/shortcut fallback below is used if a random search hits its node cap.
    """
    if target_cells is None:
        return _random_shortest_path(size, rng)
    source = (0, 0)
    sink = (size - 1, size - 1)
    path = [source]
    visited = {source}
    nodes = 0
    node_limit = 6000

    def reachable(start):
        seen = set()
        stack = [start]
        while stack:
            r, c = stack.pop()
            for _bit, dr, dc in _DIRECTIONS:
                cell = (r + dr, c + dc)
                if (0 <= cell[0] < size and 0 <= cell[1] < size
                        and cell not in visited and cell not in seen):
                    seen.add(cell)
                    stack.append(cell)
        return seen

    def visit(cell):
        nonlocal nodes
        nodes += 1
        if nodes > node_limit:
            return False
        if cell == sink:
            return len(path) == target_cells
        needed = target_cells - len(path)
        if needed <= 0:
            return False
        r, c = cell
        candidates = []
        for _bit, dr, dc in _DIRECTIONS:
            nxt = (r + dr, c + dc)
            if not (0 <= nxt[0] < size and 0 <= nxt[1] < size) or nxt in visited:
                continue
            if nxt == sink and needed != 1:
                continue
            candidates.append(nxt)
        rng.shuffle(candidates)

        def degree(value):
            if value == sink:
                return 0
            return sum(
                1 for _bit, dr, dc in _DIRECTIONS
                if 0 <= value[0] + dr < size and 0 <= value[1] + dc < size
                and (value[0] + dr, value[1] + dc) not in visited
            )

        # Constrained cells first produces long routes without making the
        # generator deterministic; shuffling above randomizes equal degrees.
        candidates.sort(key=degree)
        for nxt in candidates:
            visited.add(nxt)
            path.append(nxt)
            if len(reachable(nxt)) >= target_cells - len(path) and visit(nxt):
                return True
            path.pop()
            visited.remove(nxt)
        return False

    return path if visit(source) else None


def _snake_path(size):
    """Return a long deterministic SOURCE-to-SINK path for the fallback."""
    sink = (size - 1, size - 1)
    path = []
    for r in range(size):
        columns = range(size) if r % 2 == 0 else range(size - 1, -1, -1)
        for c in columns:
            cell = (r, c)
            path.append(cell)
            if cell == sink:
                return path
    return path


def _shortcut_path(path, target_cells, rng):
    """Shorten a snake by replacing three sides of a square with one edge.

    Each shortcut removes two cells while preserving a simple orthogonal path
    and both endpoints.  This gives a guaranteed long-path fallback with blocked
    cells, rather than falling back to an easy shortest route.
    """
    result = list(path)
    while len(result) > target_cells:
        if len(result) - target_cells < 2:
            raise ValueError("Circuit path has an invalid parity")
        candidates = []
        for i in range(len(result) - 3):
            a, _b, _c, d = result[i:i + 4]
            if abs(a[0] - d[0]) + abs(a[1] - d[1]) == 1:
                candidates.append(i)
        if not candidates:
            raise ValueError("Could not construct a long Circuit path")
        i = candidates[rng.randrange(len(candidates))]
        result = result[:i + 1] + result[i + 3:]
    return result


def _build_solution(size, path, rng, decoys=True, blocked=None):
    """Build solved masks for a path, with blocked cells and ordinary decoys."""
    grid = [[0] * size for _ in range(size)]
    blocked_set = set(blocked or ())
    for (r, c), (rr, cc) in zip(path, path[1:]):
        dr, dc = rr - r, cc - c
        bit = next(bit for bit, br, bc in _DIRECTIONS if (br, bc) == (dr, dc))
        grid[r][c] |= bit
        grid[rr][cc] |= _OPPOSITE[bit]
    on_path = set(path)
    if decoys:
        for r in range(size):
            for c in range(size):
                if (r, c) not in on_path and (r, c) not in blocked_set:
                    # Crosspieces would make it impossible to guarantee a
                    # disconnected starting board at SOURCE; other decoys rotate.
                    grid[r][c] = rng.randrange(1, _ALL_BITS)
    return grid


def _copy_grid(grid):
    return [list(row) for row in grid]


def _points_toward_source(cell, mask):
    return (cell == (0, 1) and bool(mask & W)) or (cell == (1, 0) and bool(mask & N))


def _rotation_options(mask, cell):
    """Return (clockwise cost, current mask) choices for one tile."""
    variants = {}
    current = mask
    for _ in range(4):
        probe = current
        cost = 0
        while probe != mask and cost < 4:
            probe = rotate_mask(probe)
            cost += 1
        if probe == mask and cost < 4:
            if current not in variants or cost < variants[current]:
                variants[current] = cost
        current = rotate_mask(current)
    return [(cost, current) for current, cost in variants.items()]


def _scramble_grid(solution, path, blocked, size, scramble, turns, rng):
    """Scramble orientations while retaining a provably solvable long route.

    The stored route needs at most the starting moves.  SOURCE neighbours are
    deliberately pointed away from SOURCE, so the initial board cannot already
    be won through an accidental shortcut.
    """
    endpoints = _endpoints(size)
    blocked_set = set(blocked)
    source_neighbours = {(0, 1), (1, 0)}
    ordinary_path = [cell for cell in path if cell not in endpoints]
    if not ordinary_path:
        raise ValueError("Circuit Route needs ordinary path tiles")

    def options_for(cell):
        mask = solution[cell[0]][cell[1]]
        options = _rotation_options(mask, cell)
        if cell in source_neighbours:
            options = [option for option in options
                       if not _points_toward_source(cell, option[1])]
        if not options:
            raise ValueError("Circuit tile has no safe orientation")
        rng.shuffle(options)
        return options

    path_options = [(cell, options_for(cell)) for cell in ordinary_path]
    max_cost = sum(max(cost for cost, _mask in options) for _cell, options in path_options)
    desired = min(max(1, int(scramble)), max_cost, max(1, int(turns)))
    # Dynamic programming chooses real orientations, accounting for straight
    # tiles' two-position symmetry instead of pretending every rotation costs 3.
    states = {0: []}
    for cell, options in path_options:
        next_states = {}
        for total, chosen in states.items():
            for cost, mask in options:
                value = total + cost
                if value <= desired and value not in next_states:
                    next_states[value] = chosen + [(cell, mask)]
        states = next_states
        if not states:
            raise ValueError("Could not scramble Circuit route")
    achievable = [value for value in states if value <= desired]
    required = max(achievable) if achievable else min(states)
    if required <= 0 and any(value > 0 for value in states):
        required = min(value for value in states if value > 0)
    chosen = states[required]
    grid = _copy_grid(solution)
    for cell, mask in chosen:
        grid[cell[0]][cell[1]] = mask

    # Decoys are ordinary rotatable tiles, never blocked cells.  They may make
    # alternate routes, but cannot connect to SOURCE in the initial position.
    on_path = set(path)
    for r in range(size):
        for c in range(size):
            cell = (r, c)
            if cell in endpoints or cell in on_path or cell in blocked_set:
                continue
            options = options_for(cell)
            _cost, mask = options[rng.randrange(len(options))]
            grid[r][c] = mask
    for r, c in blocked_set:
        grid[r][c] = 0
    if is_connected(grid, size, blocked_set):
        raise ValueError("Circuit scramble started solved")
    # Recompute from the actual masks for an independent solvability assertion.
    actual = 0
    for cell in ordinary_path:
        r, c = cell
        target = solution[r][c]
        current = grid[r][c]
        cost = 0
        while current != target and cost < 4:
            current = rotate_mask(current)
            cost += 1
        if current != target:
            raise ValueError("Circuit route is not restorable")
        actual += cost
    if actual != required or actual > max(1, int(turns)):
        raise ValueError("Circuit rotation budget mismatch")
    return grid, required


def _generate(size, scramble, rng, blocked_count=None, decoy_count=None, turns=10):
    """Return grid, solution, path, blocked cells and required rotations."""
    if not _is_int(size) or size < 2:
        raise ValueError("Circuit Route needs at least a 2x2 grid")
    blocked_count = size - 1 if blocked_count is None else blocked_count
    decoy_count = (0 if size <= 3 else 2) if decoy_count is None else decoy_count
    if (not _is_int(blocked_count) or not _is_int(decoy_count)
            or blocked_count < 0 or decoy_count < 0):
        raise ValueError("Invalid Circuit cell counts")
    target_cells = size * size - blocked_count - decoy_count
    if target_cells < 3 or target_cells % 2 == 0:
        raise ValueError("Circuit path length has an invalid parity")
    all_cells = {(r, c) for r in range(size) for c in range(size)}
    endpoints = _endpoints(size)

    def assemble(path):
        off_path = sorted(all_cells - set(path))
        if len(off_path) != blocked_count + decoy_count:
            raise ValueError("Circuit path has an invalid off-path count")
        blocked = set(rng.sample(off_path, blocked_count)) if blocked_count else set()
        if blocked & endpoints:
            raise ValueError("Circuit endpoints cannot be blocked")
        solution = _build_solution(size, path, rng, decoys=True, blocked=blocked)
        grid, required = _scramble_grid(
            solution, path, blocked, size, scramble, turns, rng)
        return grid, solution, path, blocked, required

    for _attempt in range(8):
        path = _random_path(size, rng, target_cells)
        if path is None:
            continue
        try:
            return assemble(path)
        except ValueError:
            continue

    # Guaranteed fallback: snake + square shortcuts always retains a long route.
    fallback = _snake_path(size)
    if len(fallback) < target_cells or (len(fallback) - target_cells) % 2:
        raise ValueError("Circuit fallback path has an invalid length or parity")
    for _attempt in range(8):
        try:
            path = _shortcut_path(fallback, target_cells, rng)
            return assemble(path)
        except ValueError:
            continue
    raise ValueError("Could not generate a solvable Circuit Route")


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
        blocked_count = diff.get("blocked", size - 1)
        decoy_count = diff.get("decoys", 0 if size <= 3 else 2)
    except (KeyError, TypeError, AttributeError):
        return {"ok": False, "error": "Invalid Circuit Route difficulty."}
    if (not _is_int(size) or size < 2 or not _is_int(scramble) or scramble < 0
            or not _is_int(blocked_count) or blocked_count < 0
            or not _is_int(decoy_count) or decoy_count < 0):
        return {"ok": False, "error": "Invalid Circuit Route difficulty."}
    turns = _nonnegative_int(budget.get("turns", 10))
    hints = _nonnegative_int(budget.get("hints", 0))
    if turns is None or hints is None or turns <= 0:
        return {"ok": False, "error": "Invalid puzzle budget."}
    try:
        grid, solution, path, blocked, required = _generate(
            size, scramble, rng, blocked_count, decoy_count, turns)
    except ValueError as exc:
        return {"ok": False, "error": f"Could not generate Circuit Route: {exc}"}
    except (AttributeError, TypeError, IndexError, OverflowError):
        return {"ok": False, "error": "Invalid random generator."}

    state["active"] = {
        "type": "circuit_route",
        "target_level": target_level,
        "size": size,
        "grid": grid,
        "blocked": [list(cell) for cell in sorted(blocked)],
        "required_rotations": required,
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
    blocked = _blocked_cells(a.get("blocked"), size)
    connections = _connection_data(grid, size, a.get("blocked"))
    return {
        "type": "circuit_route",
        "target_level": a.get("target_level"),
        "size": size,
        "grid": _copy_grid(grid) if isinstance(grid, (list, tuple)) else [],
        "blocked": [list(cell) for cell in sorted(blocked)] if blocked is not None else [],
        "route_length": len(a.get("solution_path", [])),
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
    blocked = _blocked_cells(a.get("blocked"), size)
    if blocked is None:
        return {"ok": False, "error": "Invalid blocked circuit cells."}
    if (r, c) in _endpoints(size):
        return {"ok": False, "error": "SOURCE and SINK are fixed endpoints; rotate an ordinary tile.",
                "view": view(state)}
    if (r, c) in blocked:
        return {"ok": False, "error": "Blocked cells cannot be rotated or used in a route.",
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
    blocked = _blocked_cells(active.get("blocked"), size)
    if (not _valid_grid(grid, size) or not _valid_grid(solution, size)
            or blocked is None):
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
        if (r, c) in _endpoints(size) or (r, c) in blocked:
            continue  # fixed endpoints and blocked cells never need rotation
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
    size = active.get("size")
    grid = active.get("grid")
    blocked = _blocked_cells(active.get("blocked"), size)
    if not _is_int(size) or not _valid_grid(grid, size) or blocked is None:
        return {"ok": False, "error": "Invalid rotation history."}
    # Old saves can contain endpoint rotations from before endpoints became
    # fixed. Discard only those inert entries and continue to the latest real
    # ordinary rotation; malformed entries still fail closed without a refund.
    while history:
        entry = history[-1]
        if isinstance(entry, dict):
            r, c = entry.get("r"), entry.get("c")
            previous = entry.get("previous", entry.get("previous_mask", entry.get("mask")))
        elif isinstance(entry, (list, tuple)) and len(entry) == 3:
            r, c, previous = entry
        else:
            return {"ok": False, "error": "Invalid rotation history."}
        if (not _is_int(r) or not _is_int(c)
                or not (0 <= r < size and 0 <= c < size)
                or not _is_int(previous) or not 0 <= previous <= _ALL_BITS):
            return {"ok": False, "error": "Invalid rotation history."}
        if (r, c) in _endpoints(size) or (r, c) in blocked:
            history.pop()
            continue
        break
    if not history:
        return {"ok": False, "error": "No rotation to undo."}
    turns = active.get("turns_left")
    if not _is_int(turns):
        return {"ok": False, "error": "Invalid turn budget."}

    history.pop()
    grid[r][c] = previous
    active["turns_left"] = turns + 1
    active["hint"] = None
    check_win(active)
    return {"ok": True, "message": "Undid the last rotation.", "undone": [r, c]}
