# Shadow Ledger

A one-player murder investigation game in the port town of Port Varenne.
Each level is a logic puzzle: read the evidence, fill the deduction grid,
and name the killer, the weapon and the place before time runs out.

## Versions

| Folder | Stage | Status |
|---|---|---|
| `v0/` | Minimal playable version: one case, text interface | done |
| `v1/` | Generated cases, more puzzle types, warrants, interrogation | planned |
| `v2/` | Graphical interface, gang reactions, 10 levels, full tests | planned |

Each folder runs on its own. See the README inside each one.

## Install

```
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Quick start

```
cd v0
python main.py
```
