# Shadow Ledger, V2

Builds on V1.

## What's new

- **10 levels.** A campaign through Port Varenne. Click "All cases" for
  the case map; each case opens once you solve the one before. The clock
  gets shorter as you go, and from case 6 you get fewer questions.
- **Gang reactions.** A heat meter at the top fills as you unlock leads
  (+10), interrogate (+15), get a warrant denied (+25) or accuse the wrong
  person (+35). At 40 you lose a minute, at 70 you lose a question, at
  100 you lose two more minutes.
- **Graphical interface.** The V0 window, extended with the case map,
  the heat meter and gang pop-ups. Still plain Tkinter.
- **Full tests.** Engine, solver, generator, all 10 levels, gang rules,
  campaign progress, text interface, and smoke tests for the window.

Levels 2 to 10 were produced with the V1 generator, given their own story
and saved as JSON, so they are the same for every player. Every one is
checked by the solver to have exactly one answer.

## Run

```
cd v2
pip install -r requirements.txt     # optional (Faker, for random cases)
python3 gui.py                      # case 1; "All cases" for the others
python3 gui.py --case 4             # jump to a case (useful for a demo)
python3 gui.py --random             # a generated case
python3 main.py                     # terminal version
```

## Test

```
cd v2
python3 -m unittest discover -s tests -t .
```

## New and changed files

| File | Change |
|---|---|
| `shadow_ledger/gang.py` | new: heat and gang reactions |
| `shadow_ledger/campaign.py` | new: level order and progress |
| `shadow_ledger/engine.py` | applies gang penalties |
| `data/levels/level02-10.json` | new: nine cases |
| `gui.py` | case map, heat meter, gang pop-up, next-case button |
| `main.py` | shows heat and reactions |
| `tests/test_v2.py`, `tests/test_gui.py` | new tests |
