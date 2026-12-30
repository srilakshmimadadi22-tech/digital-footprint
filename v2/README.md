# Shadow Ledger, V2

The final version. It keeps everything from V1, replaces the simple window
with a full game interface, and adds a 10-case story campaign, gang reactions
and the full test suite.

## Run

```
cd v2
pip install -r requirements.txt     # optional: Faker
python3 gui.py                      # window version, case 1
python3 gui.py --case 4             # story case 4 (1 to 10)
python3 gui.py --random             # a generated "cold case"
python3 main.py                     # terminal version
```

Tkinter is needed for the window (`python3 -m tkinter` should open a test window).

## Test

```
python3 -m unittest discover -s tests -t .
```

68 tests; the 10 window tests are skipped automatically without a display.

## What V2 adds

- **Full window interface** (`gui.py`, replaces the simple V1 window): intro with the story and suspect cards,
  evidence cards, deduction grid, live countdown, suspect files, murder board,
  rules page and end screens.
- **10-case story campaign.** Each case opens once the previous one is solved
  (case map); each ending leads to the next case.
- **Gang heat.** Unlocking clues (+10), questions (+15), refused warrants (+25)
  and wrong accusations (+35) raise the heat. At 40, 70 and 100 the gang
  strikes back (time or a question is lost).
- **Suspect photos** for all 40 story suspects (`assets/portraits/caseNN/`).
- **Cold cases:** generated cases with a case number and title.
- **Robustness:** layout that adapts to the window size, consistent time
  display, full tests for every level, the gang rules, the campaign and both interfaces.

## New files

| File | Content |
|---|---|
| `gui.py` | full window interface |
| `shadow_ledger/gang.py` | heat and gang reactions |
| `shadow_ledger/campaign.py` | case order and progress |
| `data/levels/level02.json` to `level10.json` | nine story cases |
| `assets/portraits/` | suspect photos |
| `tests/test_v2.py`, `tests/test_gui.py` | new tests |
