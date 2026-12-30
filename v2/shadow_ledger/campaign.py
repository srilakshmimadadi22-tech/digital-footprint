"""The 10-level campaign: where the levels live and which are open."""

import json
from pathlib import Path

LEVEL_COUNT = 10


def level_path(levels_dir, number):
    """Path of the JSON file for level ``number``."""
    if not 1 <= number <= LEVEL_COUNT:
        raise ValueError(f"Level must be between 1 and {LEVEL_COUNT}")
    return Path(levels_dir) / f"level{number:02d}.json"


def load_solved(path):
    """Return the set of solved level numbers (empty if no usable file)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return {n for n in data["solved"]
                if isinstance(n, int) and 1 <= n <= LEVEL_COUNT}
    except (OSError, ValueError, KeyError, TypeError):
        return set()


def mark_solved(path, number):
    """Remember that level ``number`` was solved."""
    if not 1 <= number <= LEVEL_COUNT:
        return  # random cases are not part of the campaign
    path = Path(path)
    solved = load_solved(path) | {number}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"solved": sorted(solved)}), encoding="utf-8")
    tmp.replace(path)


def is_open(number, solved):
    """Level 1 is always open; each later level opens after the one before."""
    return number == 1 or number in solved or (number - 1) in solved
