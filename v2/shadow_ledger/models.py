"""Data classes describing a murder case.

Every class here is a plain container: it holds data and offers small
lookup helpers, but contains no game rules. Rules live in ``solver`` and
``engine``. This keeps the model easy to load, save and test.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class Suspect:
    """A person who could have committed the murder."""

    id: str
    name: str
    initials: str
    pronoun: str
    job: str
    relation: str
    card_ending: str = ""
    phone: str = ""


@dataclass
class Weapon:
    """An item one suspect was carrying on the night of the murder."""

    id: str
    name: str
    forensic_sign: str = ""


@dataclass
class Place:
    """A location in town where one suspect was on the night."""

    id: str
    name: str
    description: str = ""


@dataclass
class Clue:
    """One piece of evidence.

    ``text`` is what the player reads. ``logic`` is the same fact in a
    machine-readable form, used by the solver, for example
    ``{"kind": "is", "a": "S2", "b": "P3"}`` ("S2 was at P3").
    Locked clues must be unlocked by spending ``cost`` actions.
    """

    id: str
    type: str
    label: str
    text: str
    logic: Dict[str, str]
    locked: bool = False
    cost: int = 0
    hours: int = 0
    unlock_label: str = ""
    # Suspect id. If set, the judge only grants this clue once the player
    # names the place where that suspect was.
    warrant: str = ""


@dataclass
class Statement:
    """What a suspect says during interrogation."""

    suspect: str
    text: str
    is_lie: bool = False
    claims_place: Optional[str] = None


@dataclass
class Victim:
    """The person who was killed."""

    name: str
    age: int
    job: str
    found_at: str
    cause_of_death: str
    motive: str = ""


@dataclass
class Solution:
    """The hidden truth of the case.

    ``assignments`` maps each suspect id to a ``(weapon_id, place_id)`` pair.
    """

    assignments: Dict[str, tuple]
    killer: str
    weapon: str
    place: str


@dataclass
class Settings:
    """Difficulty settings of a level."""

    actions: int = 4
    hours: int = 48
    hours_lost_per_wrong_accusation: int = 8
    chances: int = 3
    time_limit: int = 900
    seconds_per_unlock: int = 60
    seconds_per_wrong: int = 120
    seconds_per_hint: int = 30
    questions: int = 3
    seconds_per_question: int = 45
    seconds_per_failed_warrant: int = 90


@dataclass
class Case:
    """A complete level: story, people, items, places, evidence and answer."""

    level: int
    title: str
    victim: Victim
    intro: str
    rules: str
    suspects: List[Suspect]
    weapons: List[Weapon]
    places: List[Place]
    clues: List[Clue]
    statements: List[Statement]
    solution: Solution
    hints: List[str] = field(default_factory=list)
    endings: Dict[str, str] = field(default_factory=dict)
    settings: Settings = field(default_factory=Settings)
    statement_rule: str = ""
    headlines: List[str] = field(default_factory=list)

    def suspect(self, suspect_id: str) -> Suspect:
        """Return the suspect with this id (KeyError if unknown)."""
        return _find(self.suspects, suspect_id, "suspect")

    def weapon(self, weapon_id: str) -> Weapon:
        """Return the weapon with the given id (raises KeyError if unknown)."""
        return _find(self.weapons, weapon_id, "weapon")

    def place(self, place_id: str) -> Place:
        """Return the place with the given id (raises KeyError if unknown)."""
        return _find(self.places, place_id, "place")

    def clue(self, clue_id: str) -> Clue:
        """Return the clue with the given id (raises KeyError if unknown)."""
        return _find(self.clues, clue_id, "clue")

    def name_of(self, item_id: str) -> str:
        """Return the display name of any suspect, weapon or place id."""
        for group in (self.suspects, self.weapons, self.places):
            for item in group:
                if item.id == item_id:
                    return item.name
        return item_id


def _find(items, item_id, kind):
    """Find the item whose ``id`` equals ``item_id`` in a list."""
    for item in items:
        if item.id == item_id:
            return item
    raise KeyError(f"Unknown {kind} id: {item_id}")
