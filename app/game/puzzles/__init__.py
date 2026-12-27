"""Puzzle type dispatcher."""

from . import code_crack, grid_breach

_MODULES = {
    "code_crack": code_crack,
    "grid_breach": grid_breach,
}


def get_puzzle(puzzle_type: str):
    return _MODULES[puzzle_type]
