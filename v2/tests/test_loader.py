"""Tests for loading level files."""

import json
import tempfile
import unittest
from pathlib import Path

from shadow_ledger.loader import CaseFormatError, load_case

LEVEL1 = Path(__file__).resolve().parent.parent / "data/levels/level01.json"


class LoaderTests(unittest.TestCase):
    """Check that level files load correctly and bad files are refused."""

    def test_level1_loads(self):
        case = load_case(LEVEL1)
        self.assertEqual(case.level, 1)
        self.assertEqual(len(case.suspects), 4)
        self.assertEqual(len(case.clues), 7)
        self.assertEqual(case.solution.killer, "S4")

    def test_missing_file(self):
        with self.assertRaises(FileNotFoundError):
            load_case("does/not/exist.json")

    def test_missing_section_is_refused(self):
        data = json.loads(LEVEL1.read_text(encoding="utf-8"))
        del data["clues"]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaises(CaseFormatError):
                load_case(path)

    def test_invalid_json_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "broken.json"
            path.write_text("{ not json", encoding="utf-8")
            with self.assertRaises(CaseFormatError):
                load_case(path)


if __name__ == "__main__":
    unittest.main()
