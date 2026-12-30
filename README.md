# Shadow Ledger

Shadow Ledger is a single-player detective game written in Python. Each case
is a logic puzzle with exactly one answer: read the evidence, fill in the
deduction grid, and name the killer, the weapon and the place before the
clock runs out.

Intro to Python Programming, MSc AI M1, CentraleSupélec, 2026-2027.
Team: Srilakshmi Madadi, Tarasha Dugar, Shweta Chatterjee.
Code: https://github.com/srilakshmimadadi22-tech/digital-footprint

## Contents

| Path | Content |
|---|---|
| `v0/` | Core game: one case, deduction grid, clues, hints, accusations, saving, in a simple window or the terminal |
| `v1/` | V0 + generated cases, three new clue types, warrants, interrogation, suspect photos |
| `v2/` | V1 + full window interface, 10-case story campaign, gang reactions, photos for every case, full tests |
| `report.pdf` | Project report |
| `requirements.txt` | Dependencies |

Each version runs on its own and has a README describing what it adds.

## Requirements

- Python 3.9 or newer with Tkinter for the window (included in the python.org installer)
- Optional: `Faker`, for more varied names in generated cases

```
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Running

Commands are run from inside a version folder. Every version opens a window with `gui.py`; `main.py` plays the same game in the terminal.

```
cd v0
python3 gui.py              # simple window, case 1 (continues a saved game)
python3 gui.py --new        # start the case again

cd ../v1
python3 gui.py              # window with photos, case 1
python3 gui.py --random     # a new generated case
python3 gui.py --seed 42    # generated case number 42

cd ../v2
python3 gui.py              # window version, case 1
python3 gui.py --case 4     # story case 4 (1 to 10)
python3 gui.py --random     # a generated case
python3 main.py             # terminal version
python3 main.py --help      # all options
```

## How to play

1. Read the case file: the victim, the four suspects, their statements and
   the free clues. The forensic report gives the murder place but not the
   exact weapon (only two possible weapons, or one that was not used).
2. Mark the clues in the deduction grid: click a square once for a cross
   (no), twice for a tick (yes), a third time to clear it. A tick crosses out
   the rest of its row and column.
3. Open locked leads for more clues. Each costs one action and one minute;
   some need a warrant (answer the judge's question from the clues).
4. Ask for hints if stuck; each one costs more time than the last.
5. When every suspect has one weapon and one place, accuse the killer, the
   weapon and the place. The killer is the one with the murder weapon at the
   murder place, and always lies in their statement.

The clock depends on how hard the case is: from 8 minutes for the easiest
cases to 15 minutes for the hardest (case 1). Progress is saved
automatically; `--new` (or Restart in V2) starts a case again.

## Tests

```
cd v2
python3 -m unittest discover -s tests -t .
```

V0 has 24 tests, V1 38 and V2 68. The 10 window tests in V2 are skipped
automatically on a computer without a display.

## Code structure

- `shadow_ledger/`: game logic (data classes, case loader, solver, deduction
  grid, rules engine, saving; plus the generator in V1 and the gang and
  campaign modules in V2). This package never draws anything.
- `gui.py`: Tkinter window. `main.py`: terminal version. Both use the same
  rules from `shadow_ledger`.
- `data/levels/`: cases as JSON files. `tests/`: unit tests.

Suspect portraits were generated with Dreamina AI.
