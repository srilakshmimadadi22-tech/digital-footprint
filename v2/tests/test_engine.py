"""Tests for the game engine, the grid and saving."""

import tempfile
import unittest
from pathlib import Path

from shadow_ledger import persistence
from shadow_ledger.engine import LOST, WON, Game, GameError
from shadow_ledger.grid import CROSS, TICK, DeductionGrid
from shadow_ledger.loader import load_case

LEVEL1 = Path(__file__).resolve().parent.parent / "data/levels/level01.json"


class EngineTests(unittest.TestCase):
    """Check actions, clues, hints and accusations."""

    def setUp(self):
        self.game = Game(load_case(LEVEL1))

    def test_start_state(self):
        self.assertEqual(self.game.actions_left, 4)
        self.assertEqual(len(self.game.visible_clues()), 3)
        self.assertEqual(len(self.game.locked_clues()), 4)

    def test_unlock_spends_an_action_and_time(self):
        self.game.unlock("C4")
        self.assertEqual(self.game.actions_left, 3)
        self.assertEqual(self.game.seconds_left,
                         900 - self.game.case.settings.seconds_per_unlock)
        self.assertEqual(len(self.game.visible_clues()), 4)

    def test_cannot_unlock_twice(self):
        self.game.unlock("C4")
        with self.assertRaises(GameError):
            self.game.unlock("C4")

    def test_correct_accusation_wins(self):
        self.game.accuse("S4", "W1", "P1")
        self.assertEqual(self.game.state.status, WON)

    def test_wrong_guess_costs_time_and_a_chance(self):
        self.game.accuse("S1", "W1", "P1")
        self.assertEqual(self.game.chances_left, 2)
        self.assertEqual(self.game.seconds_left, 900 - 120)

    def test_hints_cost_growing_time(self):
        self.assertEqual(self.game.next_hint_cost, 30)
        self.game.next_hint()
        self.assertEqual(self.game.next_hint_cost, 60)
        self.game.next_hint()
        self.assertEqual(self.game.seconds_left, 900 - 30 - 60)

    def test_three_wrong_accusations_lose(self):
        for _ in range(3):
            self.game.accuse("S1", "W2", "P2")
        self.assertEqual(self.game.state.status, LOST)
        with self.assertRaises(GameError):
            self.game.accuse("S4", "W1", "P1")

    def test_save_and_continue(self):
        self.game.unlock("C6")
        self.game.mark("SP", 1, 2, TICK)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "slot.json"
            persistence.save_state(self.game.snapshot(), path)
            restored = Game(load_case(LEVEL1), persistence.load_state(path))
        self.assertEqual(restored.state.unlocked, ["C6"])
        self.assertEqual(restored.grid.get("SP", 1, 2), TICK)


class TimerTests(unittest.TestCase):
    """Check the live countdown added in V1."""

    def setUp(self):
        self.game = Game(load_case(LEVEL1))

    def test_starts_at_fifteen_minutes(self):
        self.assertEqual(self.game.seconds_left, 900)

    def test_ticks_and_penalties(self):
        self.game.tick(30)
        self.game.unlock("C4")
        self.game.accuse("S1", "W2", "P2")
        self.assertEqual(self.game.seconds_left, 900 - 30 - 60 - 120 - 60)  # -60: gang reaction at heat 45

    def test_time_out_loses(self):
        self.game.tick(900)
        self.assertEqual(self.game.state.status, LOST)
        self.assertEqual(self.game.state.lost_reason, "time")

    def test_no_ticking_after_the_end(self):
        self.game.accuse("S4", "W1", "P1")
        self.game.tick(1000)
        self.assertEqual(self.game.state.status, WON)


class GridTests(unittest.TestCase):
    """Check the deduction grid."""

    def test_tick_crosses_row_and_column(self):
        grid = DeductionGrid(4)
        grid.set("SW", 0, 0, TICK)
        self.assertEqual(grid.get("SW", 0, 3), CROSS)
        self.assertEqual(grid.get("SW", 3, 0), CROSS)
        self.assertEqual(grid.get("SW", 1, 1), 0)
        grid.set("SW", 2, 2, TICK)
        grid.set("SW", 0, 0, 0)          # taking the tick away again
        self.assertEqual(grid.get("SW", 0, 3), 0)
        self.assertEqual(grid.get("SW", 3, 0), 0)
        self.assertEqual(grid.get("SW", 0, 2), CROSS)   # still due to (2, 2)

    def test_cycle(self):
        grid = DeductionGrid(4)
        self.assertEqual(grid.cycle("PW", 2, 2), CROSS)
        self.assertEqual(grid.cycle("PW", 2, 2), TICK)
        self.assertEqual(grid.cycle("PW", 2, 2), 0)

    def test_round_trip(self):
        grid = DeductionGrid(4)
        grid.set("SP", 1, 1, TICK)
        copy = DeductionGrid.from_dict(grid.to_dict())
        self.assertEqual(copy.to_dict(), grid.to_dict())


if __name__ == "__main__":
    unittest.main()
