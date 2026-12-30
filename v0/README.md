# Shadow Ledger, V0

The minimal playable version: one murder case, played in a simple window
(`gui.py`) or in the terminal (`main.py`).

## Run

```
cd v0
python3 gui.py             # window (continues a saved game)
python3 gui.py --new       # start the case again
python3 main.py            # same game in the terminal
python3 main.py --help     # all options
```

Options: `--level PATH` (case file), `--save PATH` (save file), `--new`
(ignore the save), `--log-level INFO` (show what the engine does).

## Test

```
python3 -m unittest discover -s tests -t .
```

## What V0 contains

- Loads `data/levels/level01.json` and checks that the case has exactly one answer
- Free clues, and locked clues that cost 1 action and 1 minute to unlock
- Deduction grid (suspects x weapons, suspects x places, places x weapons) with auto-crossing
- Hints that cost more time each time (30 s, 60 s, 90 s, ...)
- Three accusations and a 15-minute countdown; playing time, unlocked clues, hints and wrong accusations all use it up
- Saving after every action to `saves/slot1.json`
- A simple window: case file on the left, clickable grid and accusation on the
  right, live countdown at the top

## Files

| File | Role |
|---|---|
| `shadow_ledger/models.py` | Data classes (Suspect, Clue, Case, ...) |
| `shadow_ledger/loader.py` | JSON file to `Case`, with validation |
| `shadow_ledger/solver.py` | Fairness check and accusation check |
| `shadow_ledger/grid.py` | Deduction grid |
| `shadow_ledger/engine.py` | Rules of play (`Game`, `GameState`) |
| `shadow_ledger/persistence.py` | Save and load |
| `gui.py` | Simple Tkinter window |
| `main.py` | Terminal interface (argparse, logging) |
| `tests/` | Unit tests (24) |
