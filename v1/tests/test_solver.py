"""Tests for the logic solver."""

import unittest
from pathlib import Path

from shadow_ledger import solver
from shadow_ledger.loader import load_case

LEVEL1 = Path(__file__).resolve().parent.parent / "data/levels/level01.json"


class SolverTests(unittest.TestCase):
    """Check fairness and accusation judging on level 1."""

    @classmethod
    def setUpClass(cls):
        cls.case = load_case(LEVEL1)

    def test_level1_has_exactly_one_answer(self):
        self.assertEqual(solver.count_solutions(self.case), 1)
        self.assertTrue(solver.is_fair(self.case))

    def test_free_clues_alone_are_not_enough(self):
        free = [c for c in self.case.clues if not c.locked]
        self.assertGreater(solver.count_solutions(self.case, free), 1)

    def test_correct_accusation(self):
        result = solver.check_accusation(self.case, "S4", "W1", "P1")
        self.assertTrue(result.correct)
        self.assertEqual(result.matches, 3)

    def test_partly_wrong_accusation(self):
        result = solver.check_accusation(self.case, "S1", "W1", "P1")
        self.assertFalse(result.correct)
        self.assertEqual(result.matches, 2)

    def test_number_of_possible_assignments(self):
        total = sum(1 for _ in solver.all_assignments(self.case))
        self.assertEqual(total, 24 * 24)


if __name__ == "__main__":
    unittest.main()
