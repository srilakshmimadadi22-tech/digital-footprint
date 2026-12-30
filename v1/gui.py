"""Shadow Ledger V1: window interface.

Run:
    python gui.py                       # play level 1, continue if saved
    python gui.py --new                 # start the level again
    python gui.py --random              # a new generated case
    python gui.py --seed 42             # generated case number 42

The V0 window with the V1 additions: suspect photos, warrants for some
leads, interrogation (the killer lies), and generated cases with a
"New random case" button. All rules are in the ``shadow_ledger`` package; this file only
shows the game and passes the player's clicks to it.
"""

import argparse
import logging
import random
import sys
from pathlib import Path
import tkinter as tk
from tkinter import font as tkfont
from tkinter import messagebox

from shadow_ledger import persistence, solver
from shadow_ledger.engine import Game, GameError, WON
from shadow_ledger.generator import case_label, generate_case
from shadow_ledger.grid import CROSS, EMPTY, TICK
from shadow_ledger.loader import CaseFormatError, load_case

BG = "#1e1e24"
PANEL = "#2a2a32"
TEXT = "#e8e6e3"
MUTED = "#9a978f"
RED = "#d9534f"
GREEN = "#5cb85c"
GOLD = "#e0b354"

CELL_TEXT = {EMPTY: "", CROSS: "✗", TICK: "✓"}
CELL_COLOUR = {EMPTY: TEXT, CROSS: RED, TICK: GREEN}
PORTRAITS = Path("assets/portraits")
POOL = PORTRAITS / "pool"   # small photos named <pronoun>_<case>_<id>.png


def parse_args(argv=None):
    """Read command-line options."""
    parser = argparse.ArgumentParser(description="Shadow Ledger V1 (window)")
    parser.add_argument("--level", default="data/levels/level01.json",
                        help="path to a level JSON file")
    parser.add_argument("--save", default="saves/slot1.json",
                        help="path to the save file")
    parser.add_argument("--new", action="store_true",
                        help="ignore any save and start the level again")
    parser.add_argument("--random", action="store_true",
                        help="play a new randomly generated case")
    parser.add_argument("--seed", type=int,
                        help="play (or continue) the generated case with this number")
    parser.add_argument("--log-level", default="WARNING",
                        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
                        help="how much logging to show")
    return parser.parse_args(argv)


def clock(seconds):
    """Format seconds as MM:SS."""
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def short_name(suspect):
    """First name of a suspect, used in the grid."""
    return suspect.name.split()[0]


class App:
    """The main window of the V1 game."""

    def __init__(self, root, game, save_path, seed=None):
        """Build the window for ``game`` and start the countdown.

        ``seed`` is the number of a generated case, or None for a level file.
        """
        self.root = root
        self.game = game
        self.save_path = save_path
        self.seed = seed
        self.cells = {}
        self.photos = []
        for widget in root.winfo_children():
            widget.destroy()
        root.title(f"Shadow Ledger - {case_label(game.case)}")
        root.configure(bg=BG)
        root.geometry("1250x780")
        root.minsize(1000, 640)
        root.protocol("WM_DELETE_WINDOW", self.quit)

        self.status = tk.Label(root, bg=PANEL, fg=TEXT, anchor="w",
                               font=("Helvetica", 14, "bold"), padx=16, pady=8)
        self.status.pack(fill="x")

        body = tk.Frame(root, bg=BG)
        body.pack(fill="both", expand=True, padx=16, pady=14)
        body.columnconfigure(0, weight=1, minsize=560)
        body.rowconfigure(0, weight=1)
        self._build_case_file(body)
        self._build_right_side(body)

        self.refresh_case_file()
        self.refresh()
        self.timer = self.root.after(1000, self.tick)

    # ----- building the window ------------------------------------------

    def section(self, parent, text):
        """A gold section title; every section starts with one."""
        tk.Label(parent, text=text, bg=BG, fg=GOLD, anchor="w",
                 font=("Helvetica", 15, "bold")).pack(fill="x", pady=(0, 6))

    def button(self, parent, text, command, width=None):
        """A standard button without the white frame macOS adds."""
        return tk.Button(parent, text=text, command=command, width=width,
                         highlightbackground=BG, font=("Helvetica", 12))

    def _build_case_file(self, body):
        """Left column: the case file as scrollable text, then police work."""
        left = tk.Frame(body, bg=BG)
        left.grid(row=0, column=0, sticky="nsew")
        left.rowconfigure(2, weight=1)
        left.columnconfigure(0, weight=1)
        self.left = left

        self._build_photos(left)
        tk.Label(left, text="Case file", bg=BG, fg=GOLD, anchor="w",
                 font=("Helvetica", 15, "bold")
                 ).grid(row=1, column=0, sticky="ew", pady=(0, 6))
        frame = tk.Frame(left, bg=PANEL)
        frame.grid(row=2, column=0, sticky="nsew")
        self.text = tk.Text(frame, wrap="word", bg=PANEL, fg=TEXT,
                            width=40, height=10,
                            relief="flat", padx=14, pady=10,
                            font=("Helvetica", 13), highlightthickness=0)
        bar = tk.Scrollbar(frame, command=self.text.yview)
        self.text.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.text.tag_configure("h", font=("Helvetica", 15, "bold"),
                                foreground=GOLD, spacing1=10, spacing3=4)
        self.text.tag_configure("label", font=("Helvetica", 13, "bold"))
        self.text.tag_configure("muted", foreground=MUTED)

        work = tk.Frame(left, bg=BG)
        work.grid(row=3, column=0, sticky="ew", pady=(14, 0))
        self.section(work, "Police work")
        self.leads_note = tk.Label(work, bg=BG, fg=MUTED, anchor="w",
                                   font=("Helvetica", 12))
        self.leads_note.pack(fill="x")
        self.leads = tk.Frame(work, bg=BG)
        self.leads.pack(fill="x", pady=(4, 0))
        self.leads.columnconfigure((0, 1), weight=1, uniform="leads")
        self._build_interrogation(work)
        self.buttons = tk.Frame(work, bg=BG)
        self.buttons.pack(fill="x", pady=(8, 0))
        self.button(self.buttons, "Ask your partner for a hint",
                    self.hint).pack(side="left")
        self.button(self.buttons, "New random case",
                    self.new_random_case).pack(side="left", padx=8)

    def _build_photos(self, parent):
        """A row of suspect photos (initials for generated cases)."""
        row = tk.Frame(parent, bg=BG)
        row.grid(row=0, column=0, sticky="w", pady=(0, 12))
        faces = self._faces()
        for s in self.game.case.suspects:
            card = tk.Frame(row, bg=PANEL, padx=4, pady=4)
            card.pack(side="left", padx=(0, 10))
            path = faces.get(s.id)
            if path is not None:
                image = tk.PhotoImage(master=self.root, file=str(path))
                if image.width() > 120:
                    image = image.subsample(max(1, image.width() // 90))
                self.photos.append(image)
                tk.Label(card, image=image, bg=PANEL).pack()
            else:
                tk.Label(card, text=s.initials, width=6, height=3, bg=BG,
                         fg=GOLD, font=("Helvetica", 20, "bold")).pack()
            tk.Label(card, text=s.name, bg=PANEL, fg=TEXT, width=13,
                     wraplength=100, font=("Helvetica", 11)).pack()

    def _faces(self):
        """Photo file for each suspect.

        Case 1 has its own photos. A generated case borrows faces of the
        right gender from the photo pool; the case number decides which,
        so the same case always shows the same faces.
        """
        suspects = self.game.case.suspects
        if self.seed is None:
            return {s.id: PORTRAITS / f"{s.id}.png" for s in suspects
                    if (PORTRAITS / f"{s.id}.png").exists()}
        rng = random.Random(self.seed)
        faces = {}
        for s in suspects:
            choices = [p for p in sorted(POOL.glob(f"{s.pronoun}_*.png"))
                       if p not in faces.values()]
            if choices:
                faces[s.id] = rng.choice(choices)
        return faces

    def _build_interrogation(self, parent):
        """One line to ask a suspect a yes/no question."""
        case = self.game.case
        ask = tk.Frame(parent, bg=BG)
        ask.pack(fill="x", pady=(8, 0))
        tk.Label(ask, text="Interrogate:", bg=BG, fg=TEXT,
                 font=("Helvetica", 12)).pack(side="left", padx=(0, 6))
        self.ask_who = tk.StringVar(value="Whom?")
        who = tk.OptionMenu(ask, self.ask_who, *[s.name for s in case.suspects])
        who.configure(width=11, highlightbackground=BG)
        who.pack(side="left")
        self.ask_what = tk.StringVar(value="About?")
        what = tk.OptionMenu(ask, self.ask_what,
                             *[x.name for x in case.weapons + case.places])
        what.configure(width=11, highlightbackground=BG)
        what.pack(side="left", padx=6)
        self.button(ask, "Ask", self.ask).pack(side="left")
        tk.Label(parent, text="Innocent suspects tell the truth; the killer lies.",
                 bg=BG, fg=MUTED, anchor="w", font=("Helvetica", 12)
                 ).pack(fill="x", pady=(2, 0))

    def _build_right_side(self, body):
        """Right column: the deduction grid, then the accusation."""
        right = tk.Frame(body, bg=BG)
        right.grid(row=0, column=1, sticky="nw", padx=(18, 0))
        self.right = right
        self.section(right, "Deduction grid")
        tk.Label(right, text="Click a square: empty → ✗ → ✓", bg=BG,
                 fg=MUTED, anchor="w", font=("Helvetica", 12)
                 ).pack(fill="x", pady=(0, 4))
        self._build_grid(right)

        self.accusation = tk.Frame(right, bg=BG)
        self.accusation.pack(fill="x", pady=(16, 0))
        self.section(self.accusation, "Accusation")
        form = tk.Frame(self.accusation, bg=BG)
        form.pack(fill="x")
        case = self.game.case
        self.choice = {}
        for row, (kind, question, items) in enumerate((
                ("suspect", "Who?", case.suspects),
                ("weapon", "With what?", case.weapons),
                ("place", "Where?", case.places))):
            tk.Label(form, text=question, bg=BG, fg=TEXT, width=10,
                     anchor="w", font=("Helvetica", 12)
                     ).grid(row=row, column=0, sticky="w", pady=2)
            var = tk.StringVar(value=f"Choose the {kind}")
            menu = tk.OptionMenu(form, var, *[x.name for x in items])
            menu.configure(width=20, highlightbackground=BG)
            menu.grid(row=row, column=1, sticky="w", pady=2)
            self.choice[kind] = (var, items)
        self.button(form, "Accuse", self.accuse, width=10
                    ).grid(row=3, column=1, sticky="w", pady=(6, 0))
        self.message = tk.Label(self.accusation, text="", bg=BG, fg=TEXT,
                                wraplength=420, justify="left", anchor="w",
                                font=("Helvetica", 12))
        self.message.pack(fill="x", pady=(8, 0))

    def _build_grid(self, parent):
        """The classic logic-puzzle grid in one block.

        Suspects are the rows of the top part, with the weapons and then
        the places as columns. Places are the rows of the bottom part,
        with the weapons as columns.
        """
        case = self.game.case
        n = len(case.suspects)
        box = tk.Frame(parent, bg=BG)
        box.pack(anchor="w")
        small = ("Helvetica", 11)
        tk.Label(box, text="Weapons", bg=BG, fg=MUTED, font=small
                 ).grid(row=0, column=1, columnspan=n)
        tk.Label(box, text="Places", bg=BG, fg=MUTED, font=small
                 ).grid(row=0, column=n + 1, columnspan=n)
        columns = ([("SW", c, w) for c, w in enumerate(case.weapons)]
                   + [("SP", c, p) for c, p in enumerate(case.places)])
        # Column titles are written upwards, so a column is only as wide
        # as one square, however long the name of the weapon or place.
        measure = tkfont.Font(root=self.root, family="Helvetica", size=11)
        height = max(measure.measure(item.name) for _k, _c, item in columns) + 8
        for i, (_key, _c, item) in enumerate(columns):
            gap = 10 if i == n else 1
            title = tk.Canvas(box, width=34, height=height, bg=BG,
                              highlightthickness=0)
            title.create_text(17, height - 4, text=item.name, angle=90,
                              anchor="w", fill=TEXT, font=small)
            title.grid(row=1, column=i + 1, padx=(gap, 1), sticky="s")

        def row_label(text, row, top_gap=1):
            tk.Label(box, text=text, bg=BG, fg=TEXT, anchor="e", width=13,
                     font=("Helvetica", 12)
                     ).grid(row=row, column=0, padx=(0, 6), pady=(top_gap, 1))

        def cell(key, r, c, row, col, gap=1, top_gap=1):
            square = tk.Label(box, bg=PANEL, width=3, height=1,
                              font=("Helvetica", 15, "bold"))
            square.grid(row=row, column=col, padx=(gap, 1), pady=(top_gap, 1),
                        sticky="nsew")
            square.bind("<Button-1>",
                        lambda _e: self.click_cell(key, r, c))
            self.cells[(key, r, c)] = square

        for r, suspect in enumerate(case.suspects):
            row_label(short_name(suspect), r + 2)
            for i, (key, c, _item) in enumerate(columns):
                cell(key, r, c, r + 2, i + 1, gap=10 if i == n else 1)
        for r, place in enumerate(case.places):
            top = 10 if r == 0 else 1
            row_label(place.name, r + n + 2, top)
            for c in range(n):
                cell("PW", r, c, r + n + 2, c + 1, top_gap=top)

    # ----- showing the game ---------------------------------------------

    def refresh_case_file(self):
        """Write the briefing, suspects, statements and evidence."""
        case, game = self.game.case, self.game
        t = self.text
        top = t.yview()[0]          # keep the reader's place in the text
        t.configure(state="normal")
        t.delete("1.0", "end")
        t.insert("end", f"{case_label(case)}: {case.title}\n", "h")
        v = case.victim
        t.insert("end", f"Victim: {v.name}, {v.age}, {v.job}. "
                        f"Found at the {v.found_at}. Cause of death: {v.cause_of_death}.\n\n")
        t.insert("end", case.intro + "\n")
        t.insert("end", "Rules: " + case.rules + "\n", "muted")

        t.insert("end", "Suspects\n", "h")
        for s in case.suspects:
            t.insert("end", s.name, "label")
            t.insert("end", f" ({s.pronoun}), {s.job}, {s.relation}\n")

        t.insert("end", "Statements\n", "h")
        for st in case.statements:
            t.insert("end", case.name_of(st.suspect) + ": ", "label")
            t.insert("end", f"\"{st.text}\"\n")
        if case.statement_rule:
            t.insert("end", case.statement_rule + "\n", "muted")

        t.insert("end", "Evidence\n", "h")
        for clue in game.visible_clues():
            t.insert("end", f"[{clue.label}] ", "label")
            t.insert("end", clue.text + "\n\n")

        if game.state.questions:
            t.insert("end", "Interrogation answers\n", "h")
            for q in game.state.questions:
                t.insert("end", f"{case.name_of(q['suspect'])}, on the "
                                f"{case.name_of(q['item'])}: "
                                f"{'Yes' if q['answer'] else 'No'}\n")

        if game.revealed_hints():
            t.insert("end", "Hints\n", "h")
            for hint in game.revealed_hints():
                t.insert("end", "• " + hint + "\n")
        t.configure(state="disabled")
        t.yview_moveto(top)

        for widget in self.leads.winfo_children():
            widget.destroy()
        locked = game.locked_clues()
        self.leads_note.configure(
            text=f"Locked leads: 1 action and "
                 f"{clock(case.settings.seconds_per_unlock)} each"
            if locked else "Every lead has been opened.")
        for i, clue in enumerate(locked):
            label = clue.unlock_label
            if clue.warrant and "warrant" not in label.lower():
                label += " (needs a warrant)"
            self.button(self.leads, label,
                        lambda c=clue: self.unlock(c)
                        ).grid(row=i // 2, column=i % 2, sticky="ew",
                               padx=(0, 8) if i % 2 == 0 else 0, pady=2)

    def refresh(self):
        """Update the status bar and the grid."""
        game = self.game
        colour = RED if game.seconds_left < 120 else TEXT
        self.status.configure(
            fg=colour,
            text=f"{case_label(game.case)}    Time left {clock(game.seconds_left)}"
                 f"    Actions {game.actions_left}"
                 f"    Clues {len(game.visible_clues())}/{len(game.case.clues)}"
                 f"    Questions {game.questions_left}"
                 f"    Chances {game.chances_left}")
        for (key, r, c), cell in self.cells.items():
            value = game.grid.get(key, r, c)
            cell.configure(text=CELL_TEXT[value], fg=CELL_COLOUR[value])

    def say(self, text, colour=TEXT):
        """Show a short message under the accusation."""
        self.message.configure(text=text, fg=colour)

    # ----- player actions -----------------------------------------------

    def click_cell(self, key, r, c):
        """Move a grid cell to its next value."""
        value = (self.game.grid.get(key, r, c) + 1) % 3
        self.run(lambda: self.game.mark(key, r, c, value))

    def unlock(self, clue):
        """Unlock a lead, asking for a warrant first when it needs one."""
        if clue.warrant:
            self.warrant_window(clue)
            return
        found = self.run(lambda: self.game.unlock(clue.id))
        if found:
            self.say(f"New evidence: [{found.label}]", GOLD)

    def warrant_window(self, clue):
        """Ask the judge's question: where was this suspect that night?"""
        case = self.game.case
        win = tk.Toplevel(self.root, bg=BG, padx=16, pady=12)
        win.title("Search warrant")
        win.transient(self.root)
        tk.Label(win, text=f"The judge asks: where was "
                 f"{case.name_of(clue.warrant)} that night?", bg=BG, fg=TEXT,
                 font=("Helvetica", 13)).pack(anchor="w", pady=(0, 8))

        def answer(place_id):
            win.destroy()
            found = self.run(lambda: self.game.unlock(clue.id, place_id))
            if found:
                self.say(f"Warrant granted. New evidence: [{found.label}]", GOLD)

        for place in case.places:
            self.button(win, place.name, lambda p=place.id: answer(p),
                        width=24).pack(pady=2)

    def ask(self):
        """Ask one suspect a yes/no question about a weapon or a place."""
        case = self.game.case
        who = [s for s in case.suspects if s.name == self.ask_who.get()]
        what = [x for x in case.weapons + case.places
                if x.name == self.ask_what.get()]
        if not who or not what:
            self.say("Choose a suspect and a weapon or place first.", RED)
            return
        answer = self.run(lambda: self.game.ask(who[0].id, what[0].id))
        if answer is not None:
            self.say(f'{who[0].name}: "{"Yes." if answer else "No."}"', GOLD)

    def new_random_case(self):
        """Save this game and start a new generated case."""
        persistence.save_state(self.game.snapshot(), self.save_path)
        self.root.after_cancel(self.timer)
        seed = random.randint(1, 99999)
        App(self.root, Game(generate_case(seed)), f"saves/case_{seed}.json", seed)

    def hint(self):
        """Ask for the next hint."""
        if self.run(self.game.next_hint):
            self.say("Your partner's hint is at the end of the case file.",
                     GOLD)

    def accuse(self):
        """Read the three choices and judge the accusation."""
        ids = {}
        for kind, (var, items) in self.choice.items():
            match = [x.id for x in items if x.name == var.get()]
            if not match:
                self.say(f"Choose the {kind} first.", RED)
                return
            ids[kind] = match[0]
        result = self.run(lambda: self.game.accuse(
            ids["suspect"], ids["weapon"], ids["place"]))
        if result and not result.correct and not self.game.is_over:
            self.say(f"Wrong. {result.matches} of your 3 choices fit the "
                     f"evidence. {self.game.chances_left} chance(s) left.", RED)

    def run(self, action):
        """Run one game action, show errors, save, and redraw."""
        try:
            result = action()
        except GameError as err:
            self.say(str(err), RED)
            result = None
        persistence.save_state(self.game.snapshot(), self.save_path)
        self.refresh_case_file()
        self.refresh()
        if self.game.is_over:
            self.end()
        return result

    # ----- time and ending ----------------------------------------------

    def tick(self):
        """Count down one second."""
        if self.game.is_over:
            return
        self.game.tick(1)
        self.refresh()
        if self.game.is_over:
            persistence.save_state(self.game.snapshot(), self.save_path)
            self.end()
            return
        self.timer = self.root.after(1000, self.tick)

    def end(self):
        """Show the win or lose message."""
        endings = self.game.case.endings
        if self.game.state.status == WON:
            text = "\n\n".join(endings[k] for k in
                               ("win", "explanation", "cliffhanger")
                               if endings.get(k))
            messagebox.showinfo("Case closed", text)
        else:
            messagebox.showinfo("The killer got away",
                                endings.get("lose", "You ran out of chances."))
        persistence.delete_state(self.save_path)
        self.root.destroy()

    def quit(self):
        """Save and close the window."""
        persistence.save_state(self.game.snapshot(), self.save_path)
        self.root.destroy()


def main(argv=None):
    """Entry point: load the level, restore progress, open the window."""
    args = parse_args(argv)
    logging.basicConfig(level=args.log_level,
                        format="%(levelname)s %(name)s: %(message)s")
    if args.random and args.seed is None:
        args.seed = random.randint(1, 99999)
    try:
        if args.seed is not None:
            case = generate_case(args.seed)
            args.save = f"saves/case_{args.seed}.json"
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
    if game.is_over:
        game = Game(case)
    root = tk.Tk()
    App(root, game, args.save, args.seed)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
