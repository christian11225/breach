#!/usr/bin/env python3
"""Standalone tests for Circuit Route and Packet Path.

Run from any directory with:
    ~/dark-echo/venv/bin/python /home/christian/breach/test_puzzle_circuit_packet.py
"""

import copy
import json
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.game import content
from app.game.puzzles import circuit_route, packet_path


def fresh_circuit(target_level=1, budget=None, seed=11):
    state = {}
    budget = {"turns": 100, "hints": 2} if budget is None else budget
    result = circuit_route.start(state, target_level, budget, random.Random(seed))
    if not result.get("ok"):
        raise AssertionError(result)
    return state, result


def fresh_packet(target_level=1, budget=None, seed=11):
    state = {}
    budget = {"turns": 100, "scans": 2, "hints": 2} if budget is None else budget
    result = packet_path.start(state, target_level, budget, random.Random(seed))
    if not result.get("ok"):
        raise AssertionError(result)
    return state, result


def cells(values):
    return [tuple(value) for value in values]


class CircuitRouteTests(unittest.TestCase):
    def test_start_generation_and_private_view(self):
        for seed in range(12):
            state, result = fresh_circuit(seed=seed)
            active = state["active"]
            diff = content.target_difficulty("circuit_route", 1)
            size = diff["size"]
            self.assertEqual(active["size"], size)
            self.assertEqual(active["turns_left"], 100)
            self.assertEqual(active["turns_max"], 100)
            self.assertEqual(active["hints_left"], 2)
            self.assertEqual(active["status"], "active")
            self.assertIsInstance(active["started_at"], int)
            self.assertEqual(active["history"], [])
            self.assertIsNone(active["hint"])

            path = cells(active["solution_path"])
            self.assertEqual(path[0], (0, 0))
            self.assertEqual(path[-1], (size - 1, size - 1))
            self.assertEqual(len(path), len(set(path)))
            for first, second in zip(path, path[1:]):
                self.assertEqual(abs(first[0] - second[0]) + abs(first[1] - second[1]), 1)
            self.assertTrue(circuit_route.is_connected(active["solution"], size))
            self.assertFalse(circuit_route.is_connected(active["grid"], size))
            # Scrambling changes orientations, not the number of connectors.
            for r in range(size):
                for c in range(size):
                    self.assertEqual(
                        bin(active["grid"][r][c]).count("1"),
                        bin(active["solution"][r][c]).count("1"),
                    )
            public = result["view"]
            for private in ("solution", "solution_path", "history"):
                self.assertNotIn(private, public)
            json.dumps(public)

        self.assertIsNone(circuit_route.view({}))
        self.assertIsNone(circuit_route.view({"active": {"type": "packet_path"}}))

    def test_rotation_hint_history_undo_and_turn_consumable(self):
        state, _ = fresh_circuit(budget={"turns": 20, "hints": 1})
        active = state["active"]
        hint_result = circuit_route.apply_hint(active)
        self.assertTrue(hint_result["ok"])
        hint = tuple(hint_result["hint"])
        self.assertIn(hint, cells(active["solution_path"]))
        r, c = hint
        self.assertNotEqual(active["grid"][r][c], active["solution"][r][c])
        self.assertEqual(active["hint"], list(hint))

        old_mask = active["grid"][r][c]
        old_turns = active["turns_left"]
        result = circuit_route.rotate(state, r, c, random.Random(1))
        self.assertTrue(result["ok"])
        self.assertEqual(active["grid"][r][c], circuit_route.rotate_mask(old_mask))
        self.assertEqual(active["turns_left"], old_turns - 1)
        self.assertEqual(active["history"][-1]["previous"], old_mask)
        self.assertIsNone(active["hint"])
        self.assertNotIn("history", result["view"])

        result = circuit_route.apply_consumable(active, content.CONSUMABLES["undo"])
        self.assertTrue(result["ok"])
        self.assertEqual(active["grid"][r][c], old_mask)
        self.assertEqual(active["turns_left"], old_turns)
        self.assertEqual(active["history"], [])
        self.assertFalse(circuit_route.apply_consumable(
            active, content.CONSUMABLES["undo"])["ok"])

        old_left, old_max = active["turns_left"], active["turns_max"]
        amount = content.CONSUMABLES["extra_turn"]["amount"]
        self.assertTrue(circuit_route.apply_consumable(
            active, content.CONSUMABLES["extra_turn"])["ok"])
        self.assertEqual(active["turns_left"], old_left + amount)
        self.assertEqual(active["turns_max"], old_max + amount)
        self.assertFalse(circuit_route.apply_consumable(
            active, content.CONSUMABLES["decoy"])["ok"])

    def test_rotation_validation_loss_and_post_game_rejection(self):
        state, _ = fresh_circuit(budget={"turns": 4})
        active = state["active"]
        before = copy.deepcopy(active)
        for r, c in ((-1, 0), (0, -1), (99, 0), (0, 99), (0.5, 0), (True, 0)):
            self.assertFalse(circuit_route.rotate(state, r, c, random.Random(1))["ok"])
        self.assertEqual(active["grid"], before["grid"])
        self.assertEqual(active["turns_left"], before["turns_left"])
        self.assertEqual(active["history"], [])

        # An empty board cannot connect, so the final turn is a loss.
        active["grid"] = [[0] * active["size"] for _ in range(active["size"])]
        active["turns_left"] = 1
        result = circuit_route.rotate(state, 0, 0, random.Random(1))
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "lost")
        self.assertEqual(active["status"], "lost")
        self.assertFalse(circuit_route.rotate(state, 0, 0, random.Random(1))["ok"])
        self.assertFalse(circuit_route.apply_hint(active)["ok"])
        self.assertFalse(circuit_route.apply_consumable(
            active, content.CONSUMABLES["extra_turn"])["ok"])

    def test_win_uses_actual_reciprocal_connectivity(self):
        state, _ = fresh_circuit()
        active = state["active"]
        # A two-cell route which is deliberately different from the private
        # solution.  The source's eastward link is reciprocal; a one-way link
        # must not count.
        active["size"] = 2
        active["grid"] = [[circuit_route.E, circuit_route.S | circuit_route.W],
                          [0, circuit_route.N]]
        active["solution"] = [[0, 0], [0, 0]]
        active["solution_path"] = [[0, 0], [0, 1], [1, 1]]
        active["turns_left"] = 1
        active["turns_max"] = 1
        active["history"] = []
        self.assertTrue(circuit_route.is_connected(active["grid"], 2))
        self.assertFalse(circuit_route.is_connected(
            [[circuit_route.E, 0], [0, circuit_route.N]], 2))
        # Rotating an empty decoy leaves the alternate route intact and wins
        # even though it consumes the final turn.
        result = circuit_route.rotate(state, 1, 0, random.Random(1))
        self.assertEqual(result["status"], "won")
        self.assertEqual(active["status"], "won")


class PacketPathTests(unittest.TestCase):
    def test_start_generation_and_private_view(self):
        for seed in range(12):
            state, result = fresh_packet(seed=seed)
            active = state["active"]
            diff = content.target_difficulty("packet_path", 1)
            size = diff["size"]
            path = cells(active["safe_path"])
            honeypots = set(cells(active["honeypots"]))
            self.assertEqual(active["size"], size)
            self.assertEqual(active["position"], [0, 0])
            self.assertEqual(active["goal"], [size - 1, size - 1])
            self.assertEqual(active["turns_left"], 100)
            self.assertEqual(active["scans_left"], 2)
            self.assertEqual(active["scans_max"], 2)
            self.assertEqual(active["shield"], 0)
            self.assertEqual(active["hints_left"], 2)
            self.assertEqual(active["status"], "active")
            self.assertIsInstance(active["started_at"], int)
            self.assertEqual(path[0], (0, 0))
            self.assertEqual(path[-1], (size - 1, size - 1))
            self.assertEqual(len(path), len(set(path)))
            for first, second in zip(path, path[1:]):
                self.assertEqual(abs(first[0] - second[0]) + abs(first[1] - second[1]), 1)
            self.assertEqual(len(honeypots), diff["honeypots"])
            self.assertFalse(honeypots.intersection(path))
            self.assertNotIn((0, 0), honeypots)
            self.assertNotIn((size - 1, size - 1), honeypots)
            public = result["view"]
            self.assertNotIn("honeypots", public)
            self.assertNotIn("safe_path", public)
            json.dumps(public)

        self.assertIsNone(packet_path.view({}))
        self.assertIsNone(packet_path.view({"active": {"type": "circuit_route"}}))

    def test_scan_reveals_node_and_neighbour_clues(self):
        state, _ = fresh_packet(budget={"turns": 10, "scans": 1})
        active = state["active"]
        r = c = 0
        honeypots = set(cells(active["honeypots"]))
        old_turns = active["turns_left"]
        result = packet_path.action(state, r, c, "scan", random.Random(1))
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "active")
        self.assertEqual(active["scans_left"], 0)
        self.assertEqual(active["turns_left"], old_turns)
        key = f"{r},{c}"
        expected = "honeypot" if (r, c) in honeypots else "safe"
        self.assertEqual(active["revealed"][key], expected)
        self.assertIn([r, c], active["scanned"])
        for dr, dc in ((-1, 0), (0, 1), (1, 0), (0, -1)):
            nr, nc = r + dr, c + dc
            if 0 <= nr < active["size"] and 0 <= nc < active["size"]:
                expected_count = sum(
                    (nr + ar, nc + ac) in honeypots
                    for ar, ac in ((-1, 0), (0, 1), (1, 0), (0, -1))
                    if 0 <= nr + ar < active["size"] and 0 <= nc + ac < active["size"]
                )
                self.assertEqual(active["clues"][f"{nr},{nc}"], expected_count)
        self.assertFalse(packet_path.action(state, 0, 0, "scan", random.Random(1))["ok"])
        self.assertEqual(active["scans_left"], 0)

    def test_move_validation_safe_win_and_turn_loss(self):
        state, _ = fresh_packet(budget={"turns": 100, "scans": 1})
        active = state["active"]
        before = copy.deepcopy(active)
        self.assertFalse(packet_path.action(state, 0, 0, "move", random.Random(1))["ok"])
        self.assertFalse(packet_path.action(state, 2, 2, "move", random.Random(1))["ok"])
        self.assertFalse(packet_path.action(state, 0, 1, "invalid", random.Random(1))["ok"])
        self.assertFalse(packet_path.action(state, -1, 0, "scan", random.Random(1))["ok"])
        self.assertEqual(active["position"], before["position"])
        self.assertEqual(active["turns_left"], before["turns_left"])
        self.assertEqual(active["scans_left"], before["scans_left"])

        path = cells(active["safe_path"])
        for r, c in path[1:]:
            result = packet_path.action(state, r, c, "move", random.Random(1))
            self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "won")
        self.assertFalse(packet_path.action(state, 0, 0, "scan", random.Random(1))["ok"])
        self.assertFalse(packet_path.apply_hint(active)["ok"])

        state, _ = fresh_packet(budget={"turns": 1, "scans": 1}, seed=4)
        active = state["active"]
        next_cell = cells(active["safe_path"])[1]
        result = packet_path.action(state, *next_cell, "move", random.Random(1))
        self.assertEqual(result["status"], "lost")
        self.assertEqual(active["turns_left"], 0)

    def test_honeypot_shield_and_loss(self):
        state, _ = fresh_packet(budget={"turns": 5, "scans": 1})
        active = state["active"]
        active["honeypots"] = [[0, 1]]
        active["position"] = [0, 0]
        active["goal"] = [active["size"] - 1, active["size"] - 1]
        active["shield"] = 0
        result = packet_path.action(state, 0, 1, "move", random.Random(1))
        self.assertEqual(result["status"], "lost")
        self.assertEqual(active["position"], [0, 1])

        state, _ = fresh_packet(budget={"turns": 5, "scans": 1})
        active = state["active"]
        active["honeypots"] = [[0, 1]]
        active["position"] = [0, 0]
        active["shield"] = 1
        result = packet_path.action(state, 0, 1, "move", random.Random(1))
        self.assertEqual(result["status"], "active")
        self.assertEqual(active["shield"], 0)
        self.assertEqual(active["position"], [0, 1])
        self.assertEqual(active["turns_left"], 4)

    def test_hint_is_safe_bfs_next_step_and_clears_after_move(self):
        state, _ = fresh_packet(budget={"turns": 100, "scans": 1}, seed=8)
        active = state["active"]
        honeypots = set(cells(active["honeypots"]))
        for _ in range(active["size"] * active["size"] + 1):
            if active["status"] == "won":
                break
            result = packet_path.apply_hint(active)
            self.assertTrue(result["ok"], result)
            r, c = result["hint"]
            position = tuple(active["position"])
            self.assertEqual(abs(r - position[0]) + abs(c - position[1]), 1)
            self.assertNotIn((r, c), honeypots)
            self.assertEqual(active["hint"], [r, c])
            moved = packet_path.action(state, r, c, "move", random.Random(1))
            self.assertTrue(moved["ok"])
            self.assertIsNone(active["hint"])
        self.assertEqual(active["status"], "won")

    def test_consumables_and_json_roundtrip(self):
        state, _ = fresh_packet(budget={"turns": 5, "scans": 1, "hints": 0})
        active = state["active"]
        self.assertTrue(packet_path.apply_consumable(
            active, content.CONSUMABLES["extra_turn"])["ok"])
        self.assertEqual(active["turns_left"], 7)
        self.assertEqual(active["turns_max"], 7)
        self.assertTrue(packet_path.apply_consumable(
            active, content.CONSUMABLES["deep_scan"])["ok"])
        self.assertEqual(active["scans_left"], 3)
        self.assertEqual(active["scans_max"], 3)
        self.assertTrue(packet_path.apply_consumable(
            active, content.CONSUMABLES["decoy"])["ok"])
        self.assertEqual(active["shield"], 1)
        self.assertFalse(packet_path.apply_consumable(
            active, content.CONSUMABLES["undo"])["ok"])

        # Persisted tuples become lists; the public/private helpers must still
        # work after a normal JSON state roundtrip.
        restored = json.loads(json.dumps(state))
        self.assertIsNotNone(packet_path.view(restored))
        hint = packet_path.apply_hint(restored["active"])
        self.assertTrue(hint["ok"])
        self.assertFalse(packet_path.apply_consumable(
            restored["active"], {"effect": "bogus", "amount": 1})["ok"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
