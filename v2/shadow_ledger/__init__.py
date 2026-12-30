"""Shadow Ledger: a logic-grid murder investigation game.

Package layout (V2):
    models       -- data classes for suspects, weapons, places, clues and cases
    loader       -- reads a level JSON file into a Case object
    solver       -- checks a case has one answer; judges accusations
    grid         -- the player's deduction grid (empty / cross / tick)
    engine       -- the Game class: actions, clues, hints, accusations
    generator    -- builds random cases with exactly one answer
    gang         -- heat and how the gang reacts
    campaign     -- the 10 levels and which are unlocked
    persistence  -- saves and loads the player's progress as JSON
"""

__version__ = "2.0.0"
