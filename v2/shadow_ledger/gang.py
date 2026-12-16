"""The gang behind the murders, and how it reacts to the detective.

Noisy police work raises *heat*. When heat crosses a threshold the gang
hits back once. Heat is worked out from the saved actions, so it needs no
extra state and a reloaded game is always consistent.
"""

from dataclasses import dataclass

HEAT_PER_UNLOCK = 10
HEAT_PER_QUESTION = 15
HEAT_PER_FAILED_WARRANT = 25
HEAT_PER_WRONG_ACCUSATION = 35
MAX_HEAT = 100


@dataclass(frozen=True)
class Reaction:
    """What the gang does once heat reaches ``threshold``."""

    threshold: int
    title: str
    text: str
    seconds_lost: int = 0
    questions_lost: int = 0


REACTIONS = (
    Reaction(40, "They know your name",
             "A tip-off reached the docks. The killer is packing early. "
             "You lose 1 minute.", seconds_lost=60),
    Reaction(70, "A witness goes quiet",
             "Someone paid the suspects a visit. You lose 1 interrogation "
             "question.", questions_lost=1),
    Reaction(100, "Evidence room fire",
             "The gang set fire to the evidence room. You lose 2 minutes.",
             seconds_lost=120),
)


def heat_of(state):
    """Heat (0 to 100) produced by everything done so far in ``state``."""
    heat = (HEAT_PER_UNLOCK * len(state.unlocked)
            + HEAT_PER_QUESTION * len(state.questions)
            + HEAT_PER_FAILED_WARRANT * state.failed_warrants
            + HEAT_PER_WRONG_ACCUSATION * state.wrong_accusations)
    return min(MAX_HEAT, heat)


def reactions_for(heat):
    """Every reaction the gang has made by the time heat is ``heat``."""
    return [r for r in REACTIONS if heat >= r.threshold]
