"""Save and load the player's progress.

The save file is small JSON, for example ``saves/slot1.json``. It stores
only what changes during play (see :class:`~shadow_ledger.engine.GameState`),
never the case itself, so saves stay small and the case file stays the
single source of truth.
"""

import json
import logging
from dataclasses import asdict
from pathlib import Path
from typing import Optional, Union

from .engine import GameState

logger = logging.getLogger(__name__)


def save_state(state: GameState, path: Union[str, Path]) -> None:
    """Write ``state`` to ``path`` as JSON, creating folders if needed.

    The file is written to a temporary name first and then renamed, so a
    crash in the middle of saving never leaves a half-written save.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        json.dump(asdict(state), handle, indent=2)
    tmp.replace(path)
    logger.debug("Saved progress to %s", path)


def load_state(path: Union[str, Path]) -> Optional[GameState]:
    """Read a saved state, or return None if there is no usable save."""
    path = Path(path)
    if not path.exists():
        return None
    try:
        with path.open(encoding="utf-8") as handle:
            data = json.load(handle)
        state = GameState(**data)
    except (json.JSONDecodeError, TypeError) as err:
        logger.warning("Ignoring unreadable save file %s: %s", path, err)
        return None
    logger.info("Loaded progress from %s", path)
    return state


def delete_state(path: Union[str, Path]) -> None:
    """Remove a save file if it exists (used when starting over)."""
    path = Path(path)
    if path.exists():
        path.unlink()
        logger.info("Deleted save file %s", path)
