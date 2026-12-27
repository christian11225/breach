"""
Grid Breach — Lights-Out style puzzle against a timer.
Every port (cell) starts OPEN (1); the goal is to shut them all (0).
Clicking a cell flips it and its orthogonal neighbours. The grid is generated
by scrambling an all-shut grid, so it is always solvable. The timer scales with
the player's level/skills/gear — low level means too little time.
"""

import random
import time
from .. import content

NEIGHBOURS = ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))


def _toggle(grid, r, c):
    n = len(grid)
    for dr, dc in NEIGHBOURS:
        rr, cc = r + dr, c + dc
        if 0 <= rr < n and 0 <= cc < n:
            grid[rr][cc] ^= 1


def _all_shut(grid) -> bool:
    return all(v == 0 for row in grid for v in row)


def solve_grid(grid) -> list | None:
    """Return a list of (r, c) clicks that shuts every cell, or None if the
    configuration is unsolvable. GF(2) Gaussian elimination (reduced row
    echelon); free variables are set to 0."""
    n = len(grid)
    N = n * n
    # Equation per cell: sum (mod 2) of clicks affecting it = current state.
    rows = []
    for r in range(n):
        for c in range(n):
            mask = 0
            for dr, dc in NEIGHBOURS:
                rr, cc = r + dr, c + dc
                if 0 <= rr < n and 0 <= cc < n:
                    mask |= 1 << (rr * n + cc)
            rows.append([mask, grid[r][c] & 1])

    pivot_row_for_col = {}
    row_idx = 0
    for col in range(N):
        piv = None
        for i in range(row_idx, N):
            if (rows[i][0] >> col) & 1:
                piv = i
                break
        if piv is None:
            continue  # free variable
        rows[row_idx], rows[piv] = rows[piv], rows[row_idx]
        for i in range(N):
            if i != row_idx and (rows[i][0] >> col) & 1:
                rows[i][0] ^= rows[row_idx][0]
                rows[i][1] ^= rows[row_idx][1]
        pivot_row_for_col[col] = row_idx
        row_idx += 1

    for i in range(row_idx, N):
        if rows[i][0] == 0 and rows[i][1] == 1:
            return None  # inconsistent: unsolvable

    clicks = []
    for col, i in pivot_row_for_col.items():
        if rows[i][1]:
            clicks.append((col // n, col % n))
    return clicks


def start(state: dict, target_level: int, budget: dict, rng: random.Random) -> dict:
    diff = content.target_difficulty("grid_breach", target_level)
    size = diff["size"]
    scramble = diff["scramble"]
    grid = [[0] * size for _ in range(size)]
    for _ in range(scramble):
        _toggle(grid, rng.randrange(size), rng.randrange(size))
    if _all_shut(grid):
        _toggle(grid, rng.randrange(size), rng.randrange(size))
    seconds = max(5, budget.get("time", 25))
    state["active"] = {
        "type": "grid_breach",
        "target_level": target_level,
        "size": size,
        "grid": grid,
        "deadline": time.time() + seconds,
        "time_max": seconds,
        "hints_left": budget.get("hints", 0),
        "moves": 0,
        "hint": None,
        "status": "active",
        "started_at": int(time.time()),
    }
    return {"ok": True, "view": view(state)}


def check_timeout(active: dict):
    if active.get("status") == "active" and time.time() > active.get("deadline", 0):
        active["status"] = "lost"
        active["hint"] = None


def view(state: dict) -> dict | None:
    a = state.get("active")
    if not a or a.get("type") != "grid_breach":
        return None
    check_timeout(a)
    return {
        "type": "grid_breach",
        "target_level": a["target_level"],
        "size": a["size"],
        "grid": a["grid"],
        "time_left": max(0.0, round(a["deadline"] - time.time(), 1)),
        "time_max": a["time_max"],
        "hints_left": a.get("hints_left", 0),
        "moves": a["moves"],
        "hint": a.get("hint"),
        "status": a["status"],
    }


def click(state: dict, r: int, c: int, rng: random.Random) -> dict:
    a = state.get("active")
    if not a or a["type"] != "grid_breach":
        return {"ok": False, "error": "No active Grid Breach."}
    check_timeout(a)
    if a["status"] != "active":
        return {"ok": False, "error": "This puzzle is already over."}
    n = a["size"]
    if not (0 <= r < n and 0 <= c < n):
        return {"ok": False, "error": "Invalid cell."}
    _toggle(a["grid"], r, c)
    a["moves"] += 1
    a["hint"] = None
    if _all_shut(a["grid"]):
        a["status"] = "won"
        return {"ok": True, "status": "won", "view": view(state)}
    return {"ok": True, "status": "active", "view": view(state)}


def apply_hint(active: dict) -> dict:
    """Compute the optimal solution and reveal ONE correct next click."""
    check_timeout(active)
    if active.get("status") != "active":
        return {"ok": False, "error": "This puzzle is already over."}
    solution = solve_grid(active["grid"])
    if not solution:
        return {"ok": False, "error": "No solution found (should not happen)."}
    r, c = solution[0]
    active["hint"] = [r, c]
    return {"ok": True, "message": f"Click row {r + 1}, column {c + 1}.",
            "hint": [r, c], "solution_length": len(solution)}


def apply_consumable(active: dict, item: dict) -> dict:
    """Apply a Grid Breach consumable to the active session."""
    check_timeout(active)
    if active.get("status") != "active":
        return {"ok": False, "error": "This puzzle is already over."}
    if item.get("effect") != "time":
        return {"ok": False, "error": "That item does not work on Grid Breach."}
    amount = int(item.get("amount", 15))
    active["deadline"] = active.get("deadline", time.time()) + amount
    active["time_max"] = active.get("time_max", 0) + amount
    return {"ok": True, "message": f"Added {amount} seconds."}
