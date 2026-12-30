"""Logic engine: check that a case is fair and judge accusations.

An *assignment* gives every suspect one weapon and one place, e.g.
``{"S1": ("W3", "P2"), ...}``. With n suspects there are (n!)^2 possible
assignments (576 for a 4x4 case), so we can simply try them all.

A case is *fair* when exactly one assignment agrees with every clue.
"""

import itertools
import logging
from dataclasses import dataclass
from typing import Dict, Iterable, Iterator, List, Optional, Tuple

from .models import Case, Clue

logger = logging.getLogger(__name__)

Assignment = Dict[str, Tuple[str, str]]


@dataclass
class AccusationResult:
    """The outcome of an accusation.

    Attributes:
        correct: True if suspect, weapon and place are all right.
        matches: How many of the three choices were right (0 to 3).
    """

    correct: bool
    matches: int


def all_assignments(case: Case) -> Iterator[Assignment]:
    """Yield every way to give each suspect one weapon and one place."""
    suspect_ids = [s.id for s in case.suspects]
    weapon_ids = [w.id for w in case.weapons]
    place_ids = [p.id for p in case.places]
    for weapons in itertools.permutations(weapon_ids):
        for places in itertools.permutations(place_ids):
            yield {s: (w, p) for s, w, p in zip(suspect_ids, weapons, places)}


def known_card_owners(clues: Iterable[Clue]) -> Dict[str, str]:
    """Return the card endings whose owner is revealed by a clue."""
    return {clue.logic["card"]: clue.logic["a"]
            for clue in clues if clue.logic.get("kind") == "card_owner"}


def satisfies(clue: Clue, assignment: Assignment, case: Case,
              card_owners: Dict[str, str]) -> bool:
    """Return True if ``assignment`` agrees with ``clue``.

    Supported clue kinds:
        is           -- ``a`` and ``b`` belong to the same suspect
        not          -- ``a`` and ``b`` belong to different suspects
        card_has     -- the owner of ``card`` holds ``b``
        card_owner   -- information only: tells who owns a card
        has_pronoun  -- the holder of ``b`` uses ``pronoun``
        not_pronoun  -- the holder of ``b`` does not use ``pronoun``
        either       -- ``a`` belongs with ``b`` or with ``c``
        if_then      -- if ``a`` goes with ``b``, then ``c`` goes with ``d``
    """
    logic = clue.logic
    kind = logic.get("kind")
    if kind == "is":
        return _owner(logic["a"], assignment) == _owner(logic["b"], assignment)
    if kind == "not":
        return _owner(logic["a"], assignment) != _owner(logic["b"], assignment)
    if kind == "card_has":
        owner = card_owners.get(logic["card"])
        return owner is None or owner == _owner(logic["b"], assignment)
    if kind == "card_owner":
        return True
    if kind == "has_pronoun":
        holder = case.suspect(_owner(logic["b"], assignment))
        return holder.pronoun == logic["pronoun"]
    if kind == "not_pronoun":
        holder = case.suspect(_owner(logic["b"], assignment))
        return holder.pronoun != logic["pronoun"]
    if kind == "either":
        return _owner(logic["a"], assignment) in (
            _owner(logic["b"], assignment), _owner(logic["c"], assignment))
    if kind == "if_then":
        if _owner(logic["a"], assignment) != _owner(logic["b"], assignment):
            return True
        return _owner(logic["c"], assignment) == _owner(logic["d"], assignment)
    logger.warning("Unknown clue kind %r in clue %s; ignored", kind, clue.id)
    return True


def find_solutions(case: Case,
                   clues: Optional[List[Clue]] = None) -> List[Assignment]:
    """Return every assignment that agrees with all the given clues.

    Args:
        case: The case to solve.
        clues: Clues to use. Defaults to every clue in the case.
    """
    clues = case.clues if clues is None else clues
    owners = known_card_owners(clues)
    return [a for a in all_assignments(case)
            if all(satisfies(c, a, case, owners) for c in clues)]


def count_solutions(case: Case, clues: Optional[List[Clue]] = None) -> int:
    """Return how many assignments agree with the clues."""
    return len(find_solutions(case, clues))


def is_fair(case: Case) -> bool:
    """Return True if the clues lead to exactly one answer, and it is the
    stored solution."""
    solutions = find_solutions(case)
    fair = (len(solutions) == 1
            and solutions[0] == case.solution.assignments)
    logger.info("Level %s fairness check: %d solution(s), fair=%s",
                case.level, len(solutions), fair)
    return fair


def check_accusation(case: Case, suspect_id: str, weapon_id: str,
                     place_id: str) -> AccusationResult:
    """Compare an accusation with the hidden solution."""
    truth = case.solution
    matches = sum((suspect_id == truth.killer, weapon_id == truth.weapon,
                   place_id == truth.place))
    return AccusationResult(correct=matches == 3, matches=matches)


def _owner(item_id: str, assignment: Assignment) -> str:
    """Return the suspect who holds a weapon or is at a place.

    A suspect id is returned unchanged, so clues can mix suspects,
    weapons and places freely.
    """
    if item_id in assignment:
        return item_id
    for suspect_id, pair in assignment.items():
        if item_id in pair:
            return suspect_id
    raise KeyError(f"Unknown id in clue: {item_id}")
