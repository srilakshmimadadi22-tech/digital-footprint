"""Tests for the V1 features: generated cases, new clues, warrants,
interrogation."""

import tempfile
import unittest
from pathlib import Path

from shadow_ledger import persistence, solver
from shadow_ledger.engine import Game, GameError, WarrantDenied
from shadow_ledger.generator import generate_case
from shadow_ledger.loader import load_case
from shadow_ledger.models import Clue

LEVEL1 = Path(__file__).resolve().parent.parent / "data/levels/level01.json"


class GeneratorTests(unittest.TestCase):
    def test_generated_cases_have_one_answer(self):
        for seed in range(40):
            self.assertTrue(solver.is_fair(generate_case(seed)), seed)

    def test_same_seed_same_case(self):
        self.assertEqual(generate_case(7), generate_case(7))

    def test_warrant_is_answerable_from_free_clues(self):
        for seed in range(40):
            case = generate_case(seed)
            free = [c for c in case.clues if not c.locked]
            for clue in case.clues:
                if clue.warrant:
                    places = {a[clue.warrant][1]
                              for a in solver.find_solutions(case, free)}
                    self.assertEqual(len(places), 1)


class PuzzleTypeTests(unittest.TestCase):
    def setUp(self):
        self.case = load_case(LEVEL1)
        self.truth = self.case.solution.assignments

    def check(self, logic):
        clue = Clue("X", "t", "t", "t", logic)
        return solver.satisfies(clue, self.truth, self.case, {})

    def test_either(self):
        self.assertTrue(self.check({"kind": "either", "a": "S2", "b": "P3", "c": "P1"}))
        self.assertFalse(self.check({"kind": "either", "a": "S2", "b": "P2", "c": "P1"}))

    def test_if_then(self):
        self.assertTrue(self.check({"kind": "if_then", "a": "S2", "b": "P3", "c": "S4", "d": "W1"}))
        self.assertFalse(self.check({"kind": "if_then", "a": "S2", "b": "P3", "c": "S4", "d": "W2"}))
        self.assertTrue(self.check({"kind": "if_then", "a": "S2", "b": "P1", "c": "S4", "d": "W2"}))

    def test_not_pronoun(self):
        self.assertTrue(self.check({"kind": "not_pronoun", "b": "W3", "pronoun": "she"}))
        self.assertFalse(self.check({"kind": "not_pronoun", "b": "W3", "pronoun": "he"}))


class WarrantTests(unittest.TestCase):
    def setUp(self):
        self.game = Game(load_case(LEVEL1))

    def test_needs_an_answer(self):
        with self.assertRaises(GameError):
            self.game.unlock("C5")

    def test_wrong_answer_costs_time_not_an_action(self):
        with self.assertRaises(WarrantDenied):
            self.game.unlock("C5", "P1")
        self.assertEqual(self.game.actions_left, 4)
        self.assertEqual(self.game.seconds_left, 810)

    def test_right_answer_unlocks(self):
        self.game.unlock("C5", "P3")
        self.assertIn("C5", self.game.state.unlocked)


class InterrogationTests(unittest.TestCase):
    def setUp(self):
        self.game = Game(load_case(LEVEL1))

    def test_innocent_tells_the_truth(self):
        self.assertTrue(self.game.ask("S2", "P3"))
        self.assertFalse(self.game.ask("S2", "P1"))

    def test_killer_lies(self):
        self.assertFalse(self.game.ask("S4", "W1"))
        self.assertTrue(self.game.ask("S4", "W2"))

    def test_question_limit(self):
        self.game.case.settings.questions = 2
        for item in ("W1", "W2"):
            self.game.ask("S1", item)
        with self.assertRaises(GameError):
            self.game.ask("S1", "W4")

    def test_no_repeat(self):
        self.game.ask("S1", "W1")
        with self.assertRaises(GameError):
            self.game.ask("S1", "W1")

    def test_questions_cost_time_and_are_saved(self):
        self.game.ask("S1", "W1")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "slot.json"
            persistence.save_state(self.game.snapshot(), path)
            restored = Game(load_case(LEVEL1), persistence.load_state(path))
        self.assertEqual(restored.questions_left, 2)
        self.assertEqual(restored.seconds_left, 855)


if __name__ == "__main__":
    unittest.main()
