# Shadow Ledger, V1

Builds on V0 (same window, same level 1) and adds four things.

## What's new

- **Generated cases.** Click "New random case", or run with `--random`.
  Every generated case is checked by the solver to have exactly one
  answer. `--seed 42` replays or continues a specific case.
- **More puzzle types.** Three new clue types: either/or, if/then, and
  "was not a man/woman" (`shadow_ledger/solver.py`).
- **Warrants.** Some locked leads need a judge's approval: you have to
  name where a given suspect was. A wrong answer costs 1:30 (no action
  is spent). On level 1 this is the casino security lead.
- **Interrogation.** Open a suspect's file and ask yes/no questions
  about a weapon or a place. 3 questions per case, 0:45 each. The
  innocent tell the truth, the killer lies.

## Run

```
cd v1
pip install -r requirements.txt     # optional (Faker, for more names)
python3 gui.py                      # level 1, in the window
python3 gui.py --random             # a new generated case
python3 main.py                     # level 1, in the terminal
```

## Test

```
cd v1
python3 -m unittest discover -s tests -t .
```

## New and changed files

| File | Change |
|---|---|
| `shadow_ledger/generator.py` | new: random case generator |
| `shadow_ledger/solver.py` | three new clue types |
| `shadow_ledger/engine.py` | warrant check, interrogation questions |
| `shadow_ledger/models.py`, `loader.py` | warrant field, new settings |
| `data/levels/level01.json` | one lead now needs a warrant |
| `gui.py`, `main.py` | screens and menu options for the above |
| `tests/test_v1.py` | new tests |
