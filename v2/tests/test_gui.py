"""Smoke tests for the window. Skipped when Tkinter or a display is missing."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    import tkinter
    _root = tkinter.Tk()
    _root.destroy()
    import gui
except Exception:  # no tkinter, or no display
    gui = None

from shadow_ledger import campaign
from shadow_ledger.generator import generate_case
from shadow_ledger.loader import load_case


@unittest.skipIf(gui is None, "needs Tkinter and a display")
class WindowTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        patcher = mock.patch.object(gui, "PROGRESS", self.folder / "progress.json")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.app = self.open(load_case(gui.DEFAULT_LEVEL))

    def open(self, case):
        app = gui.ShadowLedgerApp(case, self.folder / "save.json")
        app.update()
        app.start_game()
        app.update()
        self.addCleanup(self.close, app)
        return app

    @staticmethod
    def close(app):
        try:
            app.destroy()
        except tkinter.TclError:
            pass

    def popups(self, kind):
        return [w for w in self.app.winfo_children() if isinstance(w, kind)]

    def test_every_level_opens(self):
        self.app.destroy()
        for n in range(1, 11):
            app = self.open(load_case(campaign.level_path(gui.LEVELS, n)))
            app.destroy()

    def test_random_case_opens(self):
        self.app.destroy()
        self.open(generate_case(5))

    def test_warrant_asks_first(self):
        self.app.unlock("C5")
        self.assertEqual(len(self.popups(gui.WarrantWindow)), 1)
        self.assertNotIn("C5", self.app.game.state.unlocked)

    def test_wrong_then_right_warrant(self):
        self.app.unlock("C5", "P1")
        self.assertEqual(self.app.game.state.failed_warrants, 1)
        self.app.unlock("C5", "P3")
        self.assertIn("C5", self.app.game.state.unlocked)

    def test_interrogation(self):
        d = gui.DossierWindow(self.app, 1, self.app.case.suspects[1])
        d._ask(self.app.case.places[2])
        self.assertIn("Yes", d.answers.cget("text"))

    def test_gang_popup_shows_once(self):
        self.app.game.state.failed_warrants = 2
        self.app._after_action()
        self.app._after_action()
        self.assertEqual(len(self.popups(gui.GangWindow)), 1)

    def test_case_map_pauses_the_clock(self):
        self.app.open_case_map()
        self.assertTrue(self.app.paused)
        self.app.close_case_map()
        self.assertFalse(self.app.paused)

    def test_winning_records_progress(self):
        self.app.game.accuse("S4", "W1", "P1")
        self.app._after_action()
        self.assertEqual(campaign.load_solved(gui.PROGRESS), {1})

    def test_losing_records_nothing(self):
        for _ in range(3):
            self.app.game.accuse("S1", "W2", "P2")
        self.app._after_action()
        self.assertEqual(campaign.load_solved(gui.PROGRESS), set())

    def test_go_to_sets_target(self):
        self.app.go_to(("level", 2))
        self.assertEqual(self.app.next_target, ("level", 2))


if __name__ == "__main__":
    unittest.main()
