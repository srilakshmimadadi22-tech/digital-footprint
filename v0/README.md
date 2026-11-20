# Shadow Ledger, V0

The first playable version: one murder case, played in a window with a
live countdown, or in the terminal.

## Run

```
cd v0
python3 gui.py              # the window (continues a saved game)
python3 gui.py --new        # start the level again
python3 main.py             # the same game in the terminal
python3 main.py --help      # all options
```

Options for both: `--level PATH` (level file), `--save PATH` (save
file), `--new` (ignore the save), `--log-level INFO` (show what the
engine does).

If `python3 -m tkinter` does not open a small test window, install a
Python that includes Tkinter (python.org or Anaconda; with Homebrew:
`brew install python-tk`).

## Test

```
cd v0
python3 -m unittest discover -s tests -t .
```

## What V0 does

- Loads a case from `data/levels/level01.json` and checks at start-up
  that it has exactly one answer
- Live countdown (15:00): unlocking a clue costs 1:00, a wrong
  accusation 2:00; at 00:00 the killer escapes. Pause button
- An intro before the game: title screen, the story as a newspaper and
  case file, "meet the suspects" flip cards, how to play, then
  "Start investigation" (the clock starts only then). A saved game
  offers "Continue investigation"
- One screen: briefing and suspects, evidence board, deduction grid,
  accusation and hints
- Evidence as flip cards in a fixed grid: click to read, click again to
  turn back; locked leads ask for confirmation before spending an action
- Locked clues cost actions and time to unlock
- Deduction grid (suspects x weapons, suspects x places, places x
  weapons) with auto-crossing
- Murder board in its own window: cards scattered at random, drag them,
  tie strings, scatter again
- Police line-up mugshots, suspect dossiers with their statement,
  typewriter text, "NEW" evidence stamps, breaking-news ticker
- Hints cost time, more each time (30 s, 1 min, 1 min 30, ...)
- 3 accusations; stamped ending with a case summary (time left, wrong
  accusations, hints used)
- "Rules ?" button: reopens how to play at any time (the clock pauses
  while you read)
- Autosaves after every action to `saves/slot1.json`

## Files

| File | Role | Owner |
|---|---|---|
| `shadow_ledger/models.py` | Data classes (Suspect, Clue, Case, ...) | all |
| `shadow_ledger/loader.py` | Level JSON to `Case` | A |
| `shadow_ledger/solver.py` | Fairness check, accusation check | B |
| `shadow_ledger/grid.py` | Deduction grid | C |
| `shadow_ledger/engine.py` | Game rules and countdown (`Game`, `GameState`) | C |
| `shadow_ledger/persistence.py` | Save and load progress | C |
| `gui.py` | Window interface | C |
| `main.py` | Text interface, argparse, logging | C |
| `tests/` | Unit tests | each owner |

The engine never draws anything: `gui.py` and `main.py` only display the
game and forward the player's choices.

## Custom portraits

Put a PNG (or GIF) named after the suspect id in `assets/portraits/`:
`S1.png` Léo Durand, `S2.png` Sara Roux, `S3.png` Marc Blanc,
`S4.png` Nina Petit. Any size works; square images look best. The
picture is cropped to fit and shown in a photo frame on the suspect
cards, the dossiers and the murder board. Without an image, a drawn
mugshot is used. JPG files must be converted to PNG first (on a Mac:
open in Preview, then File > Export > PNG).
