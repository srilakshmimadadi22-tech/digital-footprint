# Shadow Ledger, V1

V1 keeps everything from V0 and adds generated cases, new clue types,
warrants and interrogation, and the window gets suspect photos and a
"New random case" button.

## Run

```
cd v1
pip install -r requirements.txt     # optional: Faker, for more names
python3 gui.py                      # window, case 1
python3 gui.py --random             # a new generated case
python3 gui.py --seed 42            # generated case number 42
python3 main.py --random            # the same options in the terminal
```

## Test

```
python3 -m unittest discover -s tests -t .
```

## What V1 adds

- **Generated cases** (`--random`, `--seed`). The generator adds clues until
  the solver finds exactly one answer; the same seed always gives the same case.
- **Three new clue types:** either/or, if/then, and "was not a man/woman".
- **Warrants.** Some locked clues need a judge's approval: the player must say
  where a given suspect was. A wrong answer costs 1:30.
- **Interrogation.** Yes/no questions about a weapon or a place, 3 per case,
  0:45 each. Innocent suspects tell the truth; the killer lies.
- **Window additions:** suspect photos, a warrant pop-up, an interrogation
  panel and a "New random case" button.

## New and changed files

| File | Change |
|---|---|
| `shadow_ledger/generator.py` | new: random case generator |
| `shadow_ledger/solver.py` | three new clue types |
| `shadow_ledger/engine.py` | warrants and questions |
| `shadow_ledger/models.py`, `loader.py` | warrant field, new settings |
| `data/levels/level01.json` | one clue now needs a warrant |
| `gui.py` | photos, warrant pop-up, interrogation, `--random`, `--seed` |
| `assets/portraits/` | photos of the case 1 suspects |
| `main.py` | `--random`, `--seed`, menu entries for the new actions |
| `tests/test_v1.py` | new tests (38 in total) |
