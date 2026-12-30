"""Tests for V2: gang reactions and the 10-level campaign."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import main
from shadow_ledger import campaign, gang, solver
from shadow_ledger.engine import WON, Game, GameState
from shadow_ledger.loader import load_case

LEVELS = Path(__file__).resolve().parent.parent / "data" / "levels"


class GangTests(unittest.TestCase):
    def setUp(self):
        self.game = Game(load_case(LEVELS / "level01.json"))

    def test_quiet_start(self):
        self.assertEqual(self.game.heat, 0)
        self.assertEqual(self.game.gang_reactions, [])

    def test_heat_from_each_action(self):
        state = GameState(level=1, unlocked=["C4"], failed_warrants=1,
                          wrong_accusations=1, questions=[{}])
        self.assertEqual(gang.heat_of(state), 10 + 25 + 35 + 15)

    def test_heat_is_capped(self):
        self.assertEqual(gang.heat_of(GameState(level=1, failed_warrants=50)), 100)

    def test_thresholds(self):
        for heat, count in ((39, 0), (40, 1), (69, 1), (70, 2), (99, 2), (100, 3)):
            self.assertEqual(len(gang.reactions_for(heat)), count, heat)

    def test_first_reaction_costs_a_minute(self):
        self.game.state.failed_warrants = 2
        self.assertEqual(self.game.seconds_left, 900 - 180 - 60)

    def test_second_reaction_costs_a_question(self):
        self.game.state.failed_warrants = 3
        self.assertEqual(self.game.questions_left, 2)

    def test_questions_never_negative(self):
        self.game.case.settings.questions = 0
        self.game.state.failed_warrants = 3
        self.assertEqual(self.game.questions_left, 0)

    def test_fire_costs_two_more_minutes(self):
        self.game.state.failed_warrants = 4
        self.assertEqual(self.game.seconds_left, 900 - 360 - 180)


class CampaignTests(unittest.TestCase):
    def test_every_level_loads_and_has_one_answer(self):
        for n in range(1, 11):
            case = load_case(campaign.level_path(LEVELS, n))
            self.assertEqual(case.level, n)
            self.assertTrue(solver.is_fair(case), n)

    def test_every_level_can_be_won(self):
        for n in range(1, 11):
            game = Game(load_case(campaign.level_path(LEVELS, n)))
            s = game.case.solution
            game.accuse(s.killer, s.weapon, s.place)
            self.assertEqual(game.state.status, WON)

    def test_every_clue_is_affordable(self):
        for n in range(1, 11):
            case = load_case(campaign.level_path(LEVELS, n))
            self.assertLessEqual(sum(c.cost for c in case.clues), case.settings.actions)

    def test_harder_cases_get_more_time(self):
        times = [load_case(campaign.level_path(LEVELS, n)).settings.time_limit
                 for n in range(1, 11)]
        self.assertTrue(all(480 <= t <= 900 for t in times))
        self.assertEqual(times[0], max(times))

    def test_bad_level_number(self):
        for n in (0, 11):
            with self.assertRaises(ValueError):
                campaign.level_path(LEVELS, n)

    def test_unlock_order(self):
        self.assertTrue(campaign.is_open(1, set()))
        self.assertFalse(campaign.is_open(2, set()))
        self.assertTrue(campaign.is_open(2, {1}))
        self.assertFalse(campaign.is_open(4, {1, 2}))

    def test_progress_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "saves" / "progress.json"
            campaign.mark_solved(path, 2)
            campaign.mark_solved(path, 1)
            campaign.mark_solved(path, 4821)
            self.assertEqual(campaign.load_solved(path), {1, 2})

    def test_missing_or_broken_progress(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "progress.json"
            self.assertEqual(campaign.load_solved(path), set())
            for text in ("{ nope", "[]", "{}"):
                path.write_text(text)
                self.assertEqual(campaign.load_solved(path), set())


class TextInterfaceTests(unittest.TestCase):
    def run_game(self, answers, *args):
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch("builtins.input", side_effect=answers), \
                contextlib.redirect_stdout(out):
            main.main(["--level", str(LEVELS / "level01.json"),
                       "--save", str(Path(folder) / "s.json"), *args])
        return out.getvalue()

    def test_win(self):
        out = self.run_game(["10", "4", "1", "1"])
        self.assertIn("CASE CLOSED", out)

    def test_wrong_accusations_raise_heat(self):
        out = self.run_game(["10", "1", "2", "2"] * 3)
        self.assertIn("Heat 70/100", out)
        self.assertIn("THE KILLER GOT AWAY", out)

    def test_interrogate(self):
        out = self.run_game(["6", "2", "7", "q"])
        self.assertIn('"Yes."', out)

    def test_quit_saves(self):
        self.assertIn("Progress saved", self.run_game(["q"]))


if __name__ == "__main__":
    unittest.main()
