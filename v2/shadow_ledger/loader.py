"""Load a level JSON file into a :class:`~shadow_ledger.models.Case`.

The loader is the only place that knows the JSON layout. If the file
format changes, only this module needs to change.
"""

import json
import logging
from pathlib import Path
from typing import Union

from .models import (Case, Clue, Place, Settings, Solution, Statement,
                     Suspect, Victim, Weapon)

logger = logging.getLogger(__name__)

REQUIRED_KEYS = ("level", "title", "victim", "story", "suspects",
                 "weapons", "places", "clues", "solution")


class CaseFormatError(ValueError):
    """Raised when a level file is missing data or is badly formed."""


def load_case(path: Union[str, Path]) -> Case:
    """Read a level file and return a :class:`Case`.

    Args:
        path: Path to a level JSON file, e.g. ``data/levels/level01.json``.

    Raises:
        FileNotFoundError: If the file does not exist.
        CaseFormatError: If the JSON is invalid or required data is missing.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Level file not found: {path}")
    try:
        with path.open(encoding="utf-8") as handle:
            data = json.load(handle)
    except json.JSONDecodeError as err:
        raise CaseFormatError(f"{path} is not valid JSON: {err}") from err

    case = case_from_dict(data)
    logger.info("Loaded level %s (%s) from %s", case.level, case.title, path)
    return case


def case_from_dict(data: dict) -> Case:
    """Build a :class:`Case` from an already-parsed JSON dictionary."""
    missing = [key for key in REQUIRED_KEYS if key not in data]
    if missing:
        raise CaseFormatError(f"Level data is missing: {', '.join(missing)}")

    try:
        victim_data = data["victim"]
        victim = Victim(
            name=victim_data["name"],
            age=victim_data.get("age", 0),
            job=victim_data.get("job", ""),
            found_at=victim_data.get("found_at", ""),
            cause_of_death=victim_data.get("cause_of_death", ""),
            motive=victim_data.get("motive", ""),
        )
        suspects = [Suspect(**_pick(s, Suspect)) for s in data["suspects"]]
        weapons = [Weapon(**_pick(w, Weapon)) for w in data["weapons"]]
        places = [Place(**_pick(p, Place)) for p in data["places"]]
        clues = [Clue(**_pick(c, Clue)) for c in data["clues"]]
        statements = [Statement(**_pick(s, Statement))
                      for s in data.get("statements", [])]
        solution = _solution_from_dict(data["solution"])
    except (KeyError, TypeError) as err:
        raise CaseFormatError(f"Badly formed level data: {err}") from err

    ending = data.get("ending", {})
    settings_data = data.get("settings", {})
    settings = Settings(
        actions=settings_data.get("actions", 4),
        hours=settings_data.get("hours", 48),
        hours_lost_per_wrong_accusation=settings_data.get(
            "hours_lost_per_wrong_accusation", 8),
        chances=settings_data.get("chances", 3),
        time_limit=settings_data.get("time_limit_seconds", 900),
        seconds_per_unlock=settings_data.get("seconds_lost_per_unlock", 60),
        seconds_per_wrong=settings_data.get(
            "seconds_lost_per_wrong_accusation", 120),
        seconds_per_hint=settings_data.get("seconds_lost_per_hint", 30),
        questions=settings_data.get("questions", 3),
        seconds_per_question=settings_data.get("seconds_lost_per_question", 45),
        seconds_per_failed_warrant=settings_data.get(
            "seconds_lost_per_failed_warrant", 90),
    )

    case = Case(
        level=data["level"],
        title=data["title"],
        victim=victim,
        intro=data["story"].get("intro", ""),
        rules=data["story"].get("rules", ""),
        suspects=suspects,
        weapons=weapons,
        places=places,
        clues=clues,
        statements=statements,
        solution=solution,
        hints=data.get("hints", []),
        endings=ending,
        settings=settings,
        statement_rule=data.get("statement_rule", ""),
        headlines=data.get("headlines", []),
    )
    _check_consistency(case)
    return case


def _solution_from_dict(data: dict) -> Solution:
    """Convert the JSON solution block into a :class:`Solution`."""
    assignments = {
        suspect_id: (pair["weapon"], pair["place"])
        for suspect_id, pair in data["assignments"].items()
    }
    return Solution(assignments=assignments, killer=data["killer"],
                    weapon=data["weapon"], place=data["place"])


def _pick(data: dict, cls) -> dict:
    """Keep only the keys of ``data`` that are fields of dataclass ``cls``."""
    fields = cls.__dataclass_fields__
    return {key: value for key, value in data.items() if key in fields}


def _check_consistency(case: Case) -> None:
    """Make sure the grid is square and the solution uses known ids."""
    size = len(case.suspects)
    if not size == len(case.weapons) == len(case.places):
        raise CaseFormatError(
            "A case needs the same number of suspects, weapons and places.")
    known = ({s.id for s in case.suspects} | {w.id for w in case.weapons}
             | {p.id for p in case.places})
    for suspect_id, (weapon_id, place_id) in case.solution.assignments.items():
        for item_id in (suspect_id, weapon_id, place_id):
            if item_id not in known:
                raise CaseFormatError(f"Solution uses unknown id: {item_id}")
    killer_pair = case.solution.assignments.get(case.solution.killer)
    if killer_pair != (case.solution.weapon, case.solution.place):
        raise CaseFormatError("The killer's assignment does not match "
                              "the solution's weapon and place.")
