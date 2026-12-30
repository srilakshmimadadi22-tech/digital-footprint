"""Shadow Ledger V2: text interface.

Run:
    python main.py                      # play level 1, continue if saved
    python main.py --new                # start the level again
    python main.py --level data/levels/level01.json --log-level INFO

This file only reads input and prints output. All rules are in the
``shadow_ledger`` package.
"""

import argparse
import logging
import random
import sys
import textwrap

from shadow_ledger import persistence, solver
from shadow_ledger.engine import Game, GameError, WON
from shadow_ledger.grid import CROSS, EMPTY, SYMBOLS, TICK
from shadow_ledger.generator import generate_case
from shadow_ledger.loader import CaseFormatError, load_case
from shadow_ledger.generator import case_label

WIDTH = 72
SUBGRID_NAMES = {"SW": "suspects x weapons", "SP": "suspects x places",
                 "PW": "places x weapons"}


def parse_args(argv=None):
    """Read command-line options."""
    parser = argparse.ArgumentParser(description="Shadow Ledger V2")
    parser.add_argument("--level", default="data/levels/level01.json",
                        help="path to a level JSON file")
    parser.add_argument("--save", default="saves/slot1.json",
                        help="path to the save file")
    parser.add_argument("--random", action="store_true",
                        help="play a new randomly generated case")
    parser.add_argument("--seed", type=int,
                        help="play (or continue) the generated case with this number")
    parser.add_argument("--new", action="store_true",
                        help="ignore any save and start the level again")
    parser.add_argument("--log-level", default="WARNING",
                        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
                        help="how much logging to show")
    return parser.parse_args(argv)


def say(text=""):
    """Print text wrapped to the screen width."""
    print(textwrap.fill(text, WIDTH) if text else "")


def title(text):
    """Print a section title."""
    print("\n" + "=" * WIDTH + f"\n {text}\n" + "=" * WIDTH)


def choose(prompt, options):
    """Ask the player to pick one option by number; return it or None."""
    for number, label in enumerate(options, start=1):
        print(f"  {number}. {label}")
    answer = input(f"{prompt} (number, Enter to cancel): ").strip()
    if not answer:
        return None
    if answer.isdigit() and 1 <= int(answer) <= len(options):
        return int(answer) - 1
    print("  Not a valid choice.")
    return None


def clock(seconds):
    """Format seconds as MM:SS, the same way the window shows time."""
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def show_status(game):
    """Print the bar with time, actions, clues and chances."""
    clues = f"{len(game.visible_clues())}/{len(game.case.clues)}"
    print(f"\n[ {case_label(game.case)} | Time left {clock(game.seconds_left)} | "
          f"Actions {game.actions_left} | Clues {clues} | "
          f"Chances {game.chances_left} | Heat {game.heat}/100 ]")
    shown = getattr(game, "reactions_shown", 0)
    for reaction in game.gang_reactions[shown:]:       # only new ones
        print(f"  ! {reaction.title}: {reaction.text}")
    game.reactions_shown = len(game.gang_reactions)


def show_story(case):
    """Print the case briefing and rules."""
    title(f"{case_label(case)}: {case.title}")
    say(case.intro)
    print()
    say("Rules: " + case.rules)


def show_suspects(case):
    """Print the suspect list."""
    title("Suspects")
    for s in case.suspects:
        print(f"  {s.name} ({s.pronoun}) - {s.job}, {s.relation}")


def show_clues(game):
    """Print visible clues and list the locked ones."""
    title("Evidence board")
    for clue in game.visible_clues():
        say(f"[{clue.label}] {clue.text}")
        print()
    for clue in game.locked_clues():
        print(f"  LOCKED [{clue.label}] - {clue.unlock_label} "
              f"(costs {clue.cost} action, "
              f"{clock(game.case.settings.seconds_per_unlock)})")


def show_statements(case):
    """Print interrogation statements."""
    title("Interrogation statements")
    for st in case.statements:
        say(f"{case.name_of(st.suspect)}: \"{st.text}\"")
    print()
    say("Detective's rule: " + case.statement_rule)


def labels(case, subgrid):
    """Return (row names, column names) for one sub-grid."""
    suspects = [s.name.split()[0] for s in case.suspects]
    weapons = [w.name for w in case.weapons]
    places = [p.name for p in case.places]
    return {"SW": (suspects, weapons), "SP": (suspects, places),
            "PW": (places, weapons)}[subgrid]


def show_grid(game):
    """Print the three sub-grids."""
    title("Deduction grid   (. empty   x no   V yes)")
    for key in ("SW", "SP", "PW"):
        rows, cols = labels(game.case, key)
        print(f"\n  {SUBGRID_NAMES[key]}")
        print(" " * 16 + "".join(f"{c[:10]:>12}" for c in cols))
        for r, name in enumerate(rows):
            cells = "".join(f"{SYMBOLS[game.grid.get(key, r, c)]:>12}"
                            for c in range(len(cols)))
            print(f"  {name[:14]:<14}{cells}")


def mark_grid(game):
    """Let the player set one grid cell."""
    keys = ["SW", "SP", "PW"]
    k = choose("Which grid?", [SUBGRID_NAMES[x] for x in keys])
    if k is None:
        return
    rows, cols = labels(game.case, keys[k])
    r = choose("Row", rows)
    if r is None:
        return
    c = choose("Column", cols)
    if c is None:
        return
    v = choose("Mark", ["V yes", "x no", ". clear"])
    if v is None:
        return
    game.mark(keys[k], r, c, [TICK, CROSS, EMPTY][v])
    show_grid(game)


def unlock_clue(game):
    """Let the player spend actions on a locked clue."""
    locked = game.locked_clues()
    if not locked:
        print("  Every clue is already on the board.")
        return
    i = choose("Which lead?", [f"{c.unlock_label} ({c.cost} action)"
                               for c in locked])
    if i is None:
        return
    chosen, place_id = locked[i], None
    if chosen.warrant:
        places = game.case.places
        p = choose(f"The judge asks: where was {game.case.name_of(chosen.warrant)}"
                   " that night?", [x.name for x in places])
        if p is None:
            return
        place_id = places[p].id
    clue = game.unlock(chosen.id, place_id)
    print()
    say(f"NEW EVIDENCE [{clue.label}] {clue.text}")


def interrogate(game):
    """Ask one suspect a yes/no question about a weapon or a place."""
    case = game.case
    print(f"  Questions left: {game.questions_left} "
          f"(each costs {case.settings.seconds_per_question} s)")
    for q in game.state.questions:
        print(f"  {case.name_of(q['suspect'])} on the {case.name_of(q['item'])}: "
              f"{'Yes' if q['answer'] else 'No'}")
    s = choose("Question whom?", [x.name for x in case.suspects])
    if s is None:
        return
    items = case.weapons + case.places
    i = choose("Ask about", [f"Did you have the {x.name}?" for x in case.weapons]
               + [f"Were you at the {x.name}?" for x in case.places])
    if i is None:
        return
    answer = game.ask(case.suspects[s].id, items[i].id)
    say(f'{case.suspects[s].name}: "{"Yes." if answer else "No."}"')


def accuse(game):
    """Ask for suspect, weapon and place, then judge the accusation."""
    case = game.case
    s = choose("Who?", [x.name for x in case.suspects])
    if s is None:
        return
    w = choose("With what?", [x.name for x in case.weapons])
    if w is None:
        return
    p = choose("Where?", [x.name for x in case.places])
    if p is None:
        return
    result = game.accuse(case.suspects[s].id, case.weapons[w].id,
                         case.places[p].id)
    if not result.correct and not game.is_over:
        say(f"Wrong. {result.matches} of your 3 choices fit the evidence. "
            f"You lose time, and you have {game.chances_left} chance(s) "
            f"left before the killer flees.")


def show_ending(game):
    """Print the win or lose screen."""
    endings = game.case.endings
    if game.state.status == WON:
        title("CASE CLOSED")
        for key in ("win", "explanation", "cliffhanger"):
            if endings.get(key):
                say(endings[key])
                print()
        if endings.get("next_level"):
            say("Next: " + endings["next_level"])
    else:
        title("THE KILLER GOT AWAY")
        say(endings.get("lose", "You ran out of chances."))


MENU = [
    ("Read the case briefing", lambda g: show_story(g.case)),
    ("See the suspects", lambda g: show_suspects(g.case)),
    ("See the evidence board", show_clues),
    ("Unlock a clue (police work)", unlock_clue),
    ("Read interrogation statements", lambda g: show_statements(g.case)),
    ("Interrogate a suspect", interrogate),
    ("See the deduction grid", show_grid),
    ("Mark the grid", mark_grid),
    ("Ask your partner for a hint",
     lambda g: say("HINT: " + g.next_hint())),
    ("Make your accusation", accuse),
]


def play(game, save_path):
    """Main loop: show the menu, run the chosen action, autosave."""
    show_story(game.case)
    while not game.is_over:
        show_status(game)
        for number, (label, _) in enumerate(MENU, start=1):
            print(f"  {number}. {label}")
        print("  q. Save and quit")
        answer = input("> ").strip().lower()
        if answer == "q":
            persistence.save_state(game.snapshot(), save_path)
            print("Progress saved. Come back soon, detective.")
            return
        if not (answer.isdigit() and 1 <= int(answer) <= len(MENU)):
            print("  Choose a number from the menu.")
            continue
        try:
            MENU[int(answer) - 1][1](game)
        except GameError as err:
            print(f"  {err}")
        persistence.save_state(game.snapshot(), save_path)
    show_ending(game)


def main(argv=None):
    """Entry point: load the level, restore progress, start the game."""
    args = parse_args(argv)
    logging.basicConfig(level=args.log_level,
                        format="%(levelname)s %(name)s: %(message)s")
    if args.random and args.seed is None:
        args.seed = random.randint(1, 99999)
    try:
        if args.seed is not None:
            case = generate_case(args.seed)
            args.save = f"saves/case_{args.seed}.json"
            print(f"Case number {args.seed} (play it again with --seed {args.seed})")
        else:
            case = load_case(args.level)
    except (FileNotFoundError, CaseFormatError) as err:
        print(f"Could not load the level: {err}")
        return 1
    if not solver.is_fair(case):
        logging.warning("This level does not have exactly one answer.")

    if args.new:
        persistence.delete_state(args.save)
    state = persistence.load_state(args.save)
    if state and state.level != case.level:
        state = None
    game = Game(case, state)
    if state:
        print("Welcome back, detective. Continuing where you stopped.")
    try:
        play(game, args.save)
    except (KeyboardInterrupt, EOFError):
        persistence.save_state(game.snapshot(), args.save)
        print("\nProgress saved.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
