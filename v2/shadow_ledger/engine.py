"""Game rules: actions, locked clues, hints and accusations.

The engine never prints anything and never reads the keyboard. A user
interface (the text menu in V0, a window in V2) calls these methods and
shows the results. This separation lets us change the interface without
touching the rules.
"""

import logging
from dataclasses import dataclass, field
from typing import List, Optional

from . import gang, solver
from .grid import DeductionGrid
from .models import Case, Clue

logger = logging.getLogger(__name__)

PLAYING, WON, LOST = "playing", "won", "lost"


class GameError(Exception):
    """Raised when the player tries an action that is not allowed."""


class WarrantDenied(GameError):
    """Raised when the player gives the judge the wrong answer."""


@dataclass
class GameState:
    """Everything that changes while the player works on a level.

    This is exactly what gets saved, so the player can continue later.
    """

    level: int
    unlocked: List[str] = field(default_factory=list)
    wrong_accusations: int = 0
    hints_used: int = 0
    status: str = PLAYING
    grid: Optional[dict] = None
    elapsed: int = 0
    lost_reason: str = ""
    failed_warrants: int = 0
    questions: List[dict] = field(default_factory=list)


class Game:
    """One play-through of one case."""

    def __init__(self, case: Case, state: Optional[GameState] = None):
        """Start a new game, or continue from a saved ``state``."""
        self.case = case
        self.state = state or GameState(level=case.level)
        if self.state.level != case.level:
            raise GameError("This save belongs to a different level.")
        if self.state.grid:
            self.grid = DeductionGrid.from_dict(self.state.grid)
        else:
            self.grid = DeductionGrid(len(case.suspects))

    # ----- read-only information -------------------------------------

    @property
    def actions_left(self) -> int:
        """Actions still available for unlocking clues."""
        spent = sum(self.case.clue(cid).cost for cid in self.state.unlocked)
        return self.case.settings.actions - spent

    @property
    def hours_left(self) -> int:
        """Time left on the clock, in hours (never below zero)."""
        settings = self.case.settings
        spent = sum(self.case.clue(cid).hours for cid in self.state.unlocked)
        spent += (self.state.wrong_accusations
                  * settings.hours_lost_per_wrong_accusation)
        return max(0, settings.hours - spent)

    @property
    def seconds_left(self) -> int:
        """Live countdown: real seconds left before the killer escapes.

        Playing time, unlocked clues, hints and wrong accusations all use
        it up.
        """
        settings = self.case.settings
        spent = self.state.elapsed
        spent += settings.seconds_per_unlock * sum(
            self.case.clue(cid).cost for cid in self.state.unlocked)
        spent += settings.seconds_per_wrong * self.state.wrong_accusations
        spent += (settings.seconds_per_failed_warrant
                  * self.state.failed_warrants)
        spent += settings.seconds_per_question * len(self.state.questions)
        spent += sum(r.seconds_lost for r in self.gang_reactions)
        spent += sum(self.hint_cost(n)
                     for n in range(1, self.state.hints_used + 1))
        return max(0, settings.time_limit - spent)

    @property
    def heat(self) -> int:
        """How much attention the detective has attracted (0 to 100)."""
        return gang.heat_of(self.state)

    @property
    def gang_reactions(self):
        """Reactions the gang has made so far, in order."""
        return gang.reactions_for(self.heat)

    def hint_cost(self, number: int) -> int:
        """Seconds that hint number ``number`` costs: each hint costs more
        than the one before (30 s, 60 s, 90 s, ... by default)."""
        return self.case.settings.seconds_per_hint * number

    @property
    def next_hint_cost(self) -> int:
        """Seconds the next hint would cost."""
        return self.hint_cost(self.state.hints_used + 1)

    def tick(self, seconds: int = 1) -> None:
        """Let real time pass (called once a second by the window)."""
        if self.is_over:
            return
        self.state.elapsed += seconds
        self._check_time()

    @property
    def chances_left(self) -> int:
        """Wrong accusations the player can still afford."""
        return self.case.settings.chances - self.state.wrong_accusations

    @property
    def is_over(self) -> bool:
        """True once the case is won or lost."""
        return self.state.status != PLAYING

    def visible_clues(self) -> List[Clue]:
        """Clues the player can read: free ones and unlocked ones."""
        return [c for c in self.case.clues
                if not c.locked or c.id in self.state.unlocked]

    def locked_clues(self) -> List[Clue]:
        """Clues that still need to be unlocked."""
        return [c for c in self.case.clues
                if c.locked and c.id not in self.state.unlocked]

    def revealed_hints(self) -> List[str]:
        """Hints the player has asked for so far."""
        return self.case.hints[:self.state.hints_used]

    # ----- player actions ---------------------------------------------

    @property
    def questions_left(self) -> int:
        """Interrogation questions the player can still ask."""
        lost = sum(r.questions_lost for r in self.gang_reactions)
        return max(0, self.case.settings.questions - lost
                   - len(self.state.questions))

    def ask(self, suspect_id: str, item_id: str) -> bool:
        """Ask a suspect "did you have this weapon?" or "were you at this
        place?". Returns their answer (True = yes). The innocent tell the
        truth and the killer lies."""
        self._require_playing()
        items = {x.id for x in self.case.weapons + self.case.places}
        if item_id not in items or suspect_id not in {
                s.id for s in self.case.suspects}:
            raise GameError("You can only ask about a weapon or a place.")
        if any(q["suspect"] == suspect_id and q["item"] == item_id
               for q in self.state.questions):
            raise GameError("You already asked them that.")
        if self.questions_left <= 0:
            raise GameError("Their lawyer arrived. No more questions.")
        truth = item_id in self.case.solution.assignments[suspect_id]
        answer = truth != (suspect_id == self.case.solution.killer)
        self.state.questions.append(
            {"suspect": suspect_id, "item": item_id, "answer": answer})
        self._check_time()
        return answer

    def unlock(self, clue_id: str, place_id: Optional[str] = None) -> Clue:
        """Spend actions to reveal a locked clue and return it."""
        self._require_playing()
        try:
            clue = self.case.clue(clue_id)
        except KeyError as err:
            raise GameError(f"There is no clue {clue_id}.") from err
        if not clue.locked or clue_id in self.state.unlocked:
            raise GameError("This clue is already visible.")
        if clue.cost > self.actions_left:
            raise GameError("Not enough actions left to unlock this clue.")
        if clue.warrant:
            if place_id is None:
                raise GameError("This lead needs a warrant.")
            if place_id != self.case.solution.assignments[clue.warrant][1]:
                self.state.failed_warrants += 1
                self._check_time()
                raise WarrantDenied("Warrant denied. The judge isn't convinced.")
        self.state.unlocked.append(clue_id)
        logger.info("Unlocked clue %s (%d actions left)",
                    clue_id, self.actions_left)
        self._check_time()
        return clue

    def next_hint(self) -> str:
        """Reveal and return the next hint."""
        self._require_playing()
        if self.state.hints_used >= len(self.case.hints):
            raise GameError("No more hints. You have everything you need.")
        self.state.hints_used += 1
        logger.info("Hint %d used (%d s)", self.state.hints_used,
                    self.hint_cost(self.state.hints_used))
        self._check_time()
        return self.case.hints[self.state.hints_used - 1]

    def mark(self, subgrid: str, row: int, col: int, value: int,
             auto_cross: bool = True) -> None:
        """Change one cell of the deduction grid."""
        self._require_playing()
        self.grid.set(subgrid, row, col, value, auto_cross)

    def accuse(self, suspect_id: str, weapon_id: str,
               place_id: str) -> solver.AccusationResult:
        """Name the killer, weapon and place. Updates the game status."""
        self._require_playing()
        try:
            self.case.suspect(suspect_id)
            self.case.weapon(weapon_id)
            self.case.place(place_id)
        except KeyError as err:
            raise GameError(str(err)) from err
        result = solver.check_accusation(self.case, suspect_id,
                                         weapon_id, place_id)
        if result.correct:
            self.state.status = WON
            logger.info("Case solved")
        else:
            self.state.wrong_accusations += 1
            logger.info("Wrong accusation (%d/3 right)", result.matches)
            if self.chances_left <= 0:
                self.state.status = LOST
                self.state.lost_reason = "chances"
                logger.info("Out of chances: the killer escaped")
            else:
                self._check_time()
        return result

    def snapshot(self) -> GameState:
        """Return the current state with the grid included, ready to save."""
        self.state.grid = self.grid.to_dict()
        return self.state

    def _check_time(self) -> None:
        """End the case if the countdown has reached zero."""
        if self.state.status == PLAYING and self.seconds_left <= 0:
            self.state.status = LOST
            self.state.lost_reason = "time"
            logger.info("Time is up: the killer escaped")

    def _require_playing(self) -> None:
        """Refuse any action once the case is over."""
        if self.is_over:
            raise GameError("This case is already closed.")
