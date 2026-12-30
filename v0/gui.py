"""Shadow Ledger V0: window interface.

Run:
    python gui.py                       # play level 1, continue if saved
    python gui.py --new                 # start the level again

A simple Tkinter window for the V0 game: the case file on the left, the
deduction grid and the accusation on the right, and a live countdown at
the top. All rules are in the ``shadow_ledger`` package; this file only
shows the game and passes the player's clicks to it.
"""

import argparse
import logging
import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import messagebox

from shadow_ledger import persistence, solver
from shadow_ledger.engine import Game, GameError, WON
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


def parse_args(argv=None):
    """Read command-line options."""
    parser = argparse.ArgumentParser(description="Shadow Ledger V0 (window)")
    parser.add_argument("--level", default="data/levels/level01.json",
                        help="path to a level JSON file")
    parser.add_argument("--save", default="saves/slot1.json",
                        help="path to the save file")
    parser.add_argument("--new", action="store_true",
                        help="ignore any save and start the level again")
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
    """The main window of the V0 game."""

    def __init__(self, root, game, save_path):
        """Build the window for ``game`` and start the countdown."""
        self.root = root
        self.game = game
        self.save_path = save_path
        self.cells = {}
        root.title(f"Shadow Ledger - Case {game.case.level}")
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
        self.root.after(1000, self.tick)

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
        left.rowconfigure(1, weight=1)
        left.columnconfigure(0, weight=1)
        self.left = left

        tk.Label(left, text="Case file", bg=BG, fg=GOLD, anchor="w",
                 font=("Helvetica", 15, "bold")
                 ).grid(row=0, column=0, sticky="ew", pady=(0, 6))
        frame = tk.Frame(left, bg=PANEL)
        frame.grid(row=1, column=0, sticky="nsew")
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
        work.grid(row=2, column=0, sticky="ew", pady=(14, 0))
        self.section(work, "Police work")
        self.leads_note = tk.Label(work, bg=BG, fg=MUTED, anchor="w",
                                   font=("Helvetica", 12))
        self.leads_note.pack(fill="x")
        self.leads = tk.Frame(work, bg=BG)
        self.leads.pack(fill="x", pady=(4, 0))
        self.leads.columnconfigure((0, 1), weight=1, uniform="leads")
        self.buttons = tk.Frame(work, bg=BG)
        self.buttons.pack(fill="x", pady=(8, 0))
        self.button(self.buttons, "Ask your partner for a hint",
                    self.hint).pack(side="left")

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
        t.insert("end", f"Case {case.level}: {case.title}\n", "h")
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
            self.button(self.leads, clue.unlock_label,
                        lambda cid=clue.id: self.unlock(cid)
                        ).grid(row=i // 2, column=i % 2, sticky="ew",
                               padx=(0, 8) if i % 2 == 0 else 0, pady=2)

    def refresh(self):
        """Update the status bar and the grid."""
        game = self.game
        colour = RED if game.seconds_left < 120 else TEXT
        self.status.configure(
            fg=colour,
            text=f"Case {game.case.level}    Time left {clock(game.seconds_left)}"
                 f"    Actions {game.actions_left}"
                 f"    Clues {len(game.visible_clues())}/{len(game.case.clues)}"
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

    def unlock(self, clue_id):
        """Unlock a lead."""
        clue = self.run(lambda: self.game.unlock(clue_id))
        if clue:
            self.say(f"New evidence: [{clue.label}]", GOLD)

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
        self.root.after(1000, self.tick)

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
    try:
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
    App(root, game, args.save)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
