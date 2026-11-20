"""Game rules: actions, locked clues, hints, accusations and stars.

The engine never prints anything and never reads the keyboard. A user
interface (the text menu in V0, a window in V2) calls these methods and
shows the results. This separation lets us change the interface without
touching the rules.
"""

import logging
from dataclasses import dataclass, field
from typing import List, Optional

from . import solver
from .grid import DeductionGrid
from .models import Case, Clue

logger = logging.getLogger(__name__)

PLAYING, WON, LOST = "playing", "won", "lost"


class GameError(Exception):
    """Raised when the player tries an action that is not allowed."""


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

    def stars(self) -> int:
        """Stars earned: lose one per wrong accusation and one for using
        hints. A won case always gives at least one star."""
        if self.state.status != WON:
            return 0
        stars = self.case.settings.max_stars - self.state.wrong_accusations
        if self.state.hints_used:
            stars -= 1
        return max(1, stars)

    # ----- player actions ---------------------------------------------

    def unlock(self, clue_id: str) -> Clue:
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
        self.state.unlocked.append(clue_id)
        logger.info("Unlocked clue %s (%d actions left)",
                    clue_id, self.actions_left)
        return clue

    def next_hint(self) -> str:
        """Reveal and return the next hint."""
        self._require_playing()
        if self.state.hints_used >= len(self.case.hints):
            raise GameError("No more hints. You have everything you need.")
        self.state.hints_used += 1
        logger.info("Hint %d used", self.state.hints_used)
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
            logger.info("Case solved with %d star(s)", self.stars())
        else:
            self.state.wrong_accusations += 1
            logger.info("Wrong accusation (%d/3 right)", result.matches)
            if self.chances_left <= 0:
                self.state.status = LOST
                logger.info("Out of chances: the killer escaped")
        return result

    def snapshot(self) -> GameState:
        """Return the current state with the grid included, ready to save."""
        self.state.grid = self.grid.to_dict()
        return self.state

    def _require_playing(self) -> None:
        """Refuse any action once the case is over."""
        if self.is_over:
            raise GameError("This case is already closed.")
