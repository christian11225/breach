"""Puzzle type dispatcher."""

from . import code_crack, grid_breach, signal_sequence, circuit_route, logic_lock, packet_path

_MODULES = {
    "code_crack": code_crack,
    "grid_breach": grid_breach,
    "signal_sequence": signal_sequence,
    "circuit_route": circuit_route,
    "logic_lock": logic_lock,
    "packet_path": packet_path,
}


def get_puzzle(puzzle_type: str):
    return _MODULES[puzzle_type]
