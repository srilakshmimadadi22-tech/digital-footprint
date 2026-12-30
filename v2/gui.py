"""Shadow Ledger V2: graphical interface with a live countdown.

Run from anywhere:
    python3 gui.py              # continue the saved game (or start one)
    python3 gui.py --new        # start the level again

Everything is on one screen, so the player never has to switch tabs:

    top bar   -- live clock (mm:ss), actions, clues, chances, buttons
    left      -- case briefing, suspects (mugshots) and their statements
    middle    -- evidence board
    right     -- deduction grid, accusation and partner's notebook
    bottom    -- breaking-news ticker
    (window)  -- murder board, opened with a button, can sit beside

The window only displays and forwards clicks: every rule lives in the
``shadow_ledger`` package. Custom portraits can be added as
``assets/portraits/<suspect id>.png`` (for example ``S1.png``); without
them, a police line-up mugshot is drawn.
"""

import argparse
import json
import logging
import math
import random
import sys
import tkinter as tk
from pathlib import Path
from tkinter import font as tkfont
from tkinter import ttk

from shadow_ledger import campaign, gang, persistence, solver
from shadow_ledger.engine import WON, Game, GameError, WarrantDenied
from shadow_ledger.grid import CROSS, EMPTY, TICK
from shadow_ledger.generator import case_label, generate_case
from shadow_ledger.loader import CaseFormatError, load_case

HERE = Path(__file__).resolve().parent
DEFAULT_LEVEL = HERE / "data" / "levels" / "level01.json"
DEFAULT_SAVE = HERE / "saves" / "slot1.json"
LEVELS = HERE / "data" / "levels"
PROGRESS = HERE / "saves" / "progress.json"
PORTRAITS = HERE / "assets" / "portraits"

C = {
    "bg": "#0d121c", "panel": "#151c2a", "card": "#1c2536",
    "line": "#2a3447", "text": "#e6e9ef", "muted": "#8a94a7",
    "teal": "#5DCAA5", "red": "#E2574C", "amber": "#EFA22F",
    "paper": "#efe9dc", "ink": "#2a2620", "tag": "#8a3b2a",
    "hover": "#243045", "cork": "#3b2e24", "news": "#7a1f1a",
}
CLOTHES = ["#534AB7", "#993C1D", "#0F6E56", "#854F0B", "#993556",
           "#185FA5"]
SKIN = ["#e8c4a0", "#a86f4c", "#f1d3b8", "#8d5a3b", "#c68e65"]
HAIR = ["#2b2118", "#5a3a22", "#1a1a1a", "#8a5a2b", "#9c968c"]
CELL_TEXT = {EMPTY: "", CROSS: "✗", TICK: "✓"}
F = {}

logger = logging.getLogger("shadow_ledger.gui")


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------

def setup_fonts(root):
    """Pick fonts that exist on this computer (typewriter if possible)."""
    families = set(tkfont.families(root))

    def pick(*names):
        return next((n for n in names if n in families), names[-1])

    sans = pick("Helvetica Neue", "Helvetica", "Arial", "TkDefaultFont")
    typewriter = pick("American Typewriter", "Courier New", "Courier")
    mono = pick("Menlo", "Consolas", "DejaVu Sans Mono", "Courier")
    F.update({
        "body": (sans, 13), "small": (sans, 11), "tiny": (sans, 10),
        "bold": (sans, 13, "bold"), "small_bold": (sans, 11, "bold"),
        "head": (sans, 11, "bold"), "title": (sans, 20, "bold"),
        "type": (typewriter, 13), "type_big": (typewriter, 24, "bold"),
        "clock": (mono, 26, "bold"), "mono": mono, "cell": (sans, 12, "bold"),
        "card": (typewriter, 12), "card_title": (sans, 12, "bold"),
        "huge": (sans, 48, "bold"), "type_head": (typewriter, 28, "bold"),
        "big_clock": (mono, 54, "bold"), "button": (sans, 14, "bold"),
    })
    F["card_font"] = tkfont.Font(root, family=typewriter, size=12)
    F["fonts"] = {key: tkfont.Font(root, font=F[key])
                  for key in ("card_title", "small_bold", "tiny", "card")}


def flat_button(parent, text, command, color=None, bg=None, font=None):
    """Return a label that behaves like a button.

    ``tk.Button`` ignores colours on macOS, so a styled label with click
    and hover bindings is used instead.
    """
    color = color or C["teal"]
    bg = bg or parent.cget("bg")
    btn = tk.Label(parent, text=text, fg=color, bg=bg,
                   font=font or F["small"], padx=10, pady=4,
                   cursor="hand2", highlightthickness=1,
                   highlightbackground=color)
    btn.bind("<Button-1>", lambda _e: command())
    btn.bind("<Enter>", lambda _e: btn.configure(bg=C["hover"]))
    btn.bind("<Leave>", lambda _e: btn.configure(bg=bg))
    return btn


def heading(parent, text):
    """Return a small coloured section heading."""
    return tk.Label(parent, text=text.upper(), fg=C["teal"],
                    bg=parent.cget("bg"), font=F["head"], anchor="w")


def typewrite(label, text, delay=14, shown=0):
    """Reveal ``text`` in ``label`` a few characters at a time."""
    try:
        if not label.winfo_exists():
            return
        label.configure(text=text[:shown])
    except tk.TclError:
        return
    if shown < len(text):
        label.after(delay, typewrite, label, text, delay, shown + 3)


def format_clock(seconds):
    """Turn 3754 into '01:02:34' (hours:minutes:seconds)."""
    hours, rest = divmod(max(0, seconds), 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def format_penalty(seconds):
    """Turn 30 into '30 s', 60 into '1 min' and 90 into '1 min 30 s'."""
    minutes, secs = divmod(seconds, 60)
    if not minutes:
        return f"{secs} s"
    return f"{minutes} min" + (f" {secs} s" if secs else "")


def shorten(text, limit):
    """Cut ``text`` to ``limit`` characters, adding an ellipsis."""
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


class Portraits:
    """Draws suspect portraits as photos: a custom image from
    ``assets/portraits`` if one exists, otherwise a drawn line-up mugshot."""

    def __init__(self, root):
        self.root = root
        self.cache = {}

    def draw(self, canvas, x, y, w, h, index, suspect):
        """Draw the portrait of ``suspect`` as a photo in the box
        (x, y, w, h): a white photo border around the picture."""
        border = max(2, int(w * 0.05))
        canvas.create_rectangle(x, y, x + w, y + h, fill="#f4f1ea",
                                outline="")
        ix, iy = x + border, y + border
        iw, ih = w - 2 * border, h - 2 * border
        case = getattr(self.root, "case", None)
        level = getattr(case, "level", 0)
        image = self._image(level, suspect.id, iw, ih)
        if image is None and level > 10:
            image = self._cold_case_image(level, suspect, iw, ih)
        if image is not None:
            canvas.create_rectangle(ix, iy, ix + iw, iy + ih,
                                    fill="#1b2230", outline="")
            canvas.create_image(ix + iw / 2, iy + ih / 2, image=image)
        else:
            self._mugshot(canvas, ix, iy, iw, ih, index, suspect)

    def _photo_pool(self):
        """Every story-case photo, sorted into "he" and "she" lists, so a
        random cold case can borrow faces from them."""
        if getattr(self, "pool", None) is None:
            self.pool = {"he": [], "she": []}
            for path in sorted(LEVELS.glob("level*.json")):
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                level = data.get("level", 0)
                for s in data.get("suspects", []):
                    if (PORTRAITS / f"case{level:02d}" / f"{s['id']}.png").exists() \
                            or (level == 1 and (PORTRAITS / f"{s['id']}.png").exists()):
                        self.pool.setdefault(s.get("pronoun", "he"), []).append(
                            (level, s["id"]))
        return self.pool

    def _cold_case_image(self, level, suspect, w, h):
        """Give a generated case real faces: the case number picks, without
        repeats, photos of the right gender from the 10 story cases."""
        pool = self._photo_pool()
        case = getattr(self.root, "case", None)
        rng = random.Random(level)
        picks, used = {}, set()
        for s in getattr(case, "suspects", [suspect]):
            choices = [c for c in pool.get(s.pronoun, []) if c not in used]
            if choices:
                picks[s.id] = rng.choice(choices)
                used.add(picks[s.id])
        if suspect.id not in picks:
            return None
        src_level, src_id = picks[suspect.id]
        return self._image(src_level, src_id, w, h)

    def _image(self, level, suspect_id, w, h):
        """Load this case's photo of a suspect, cropped to the box's shape
        (keeping the top, where the face is) and shrunk.

        Each case has its own folder, ``assets/portraits/case02/G1.png``,
        because suspects in different cases can share an id. Case 1 also
        accepts the older ``assets/portraits/S1.png``.
        """
        key = (level, suspect_id, w, h)
        if key in self.cache:
            return self.cache[key]
        image = None
        folders = [PORTRAITS / f"case{level:02d}"]
        if level == 1:
            folders.append(PORTRAITS)
        candidates = [folder / f"{suspect_id}{ext}" for folder in folders
                      for ext in (".png", ".gif")]
        for path in candidates:
            if not path.exists():
                continue
            try:
                raw = tk.PhotoImage(master=self.root, file=str(path))
                rw, rh = raw.width(), raw.height()
                factor = max(1, min(rw // max(1, w), rh // max(1, h)))
                cw, ch = min(rw, w * factor), min(rh, h * factor)
                left, top = (rw - cw) // 2, (rh - ch) // 4
                image = tk.PhotoImage(master=self.root)
                image.tk.call(image, "copy", raw, "-from", left, top,
                              left + cw, top + ch, "-subsample", factor,
                              factor)
            except tk.TclError as err:
                logger.warning("Could not load portrait %s: %s", path, err)
                image = None
            break
        self.cache[key] = image
        return image

    @staticmethod
    def _mugshot(canvas, x, y, w, h, index, suspect):
        """A line-up photo: height lines, silhouette and a number board."""
        canvas.create_rectangle(x, y, x + w, y + h, fill="#26303f",
                                outline="")
        step = max(7, h // 9)
        for line_y in range(int(y + step), int(y + h), step):
            canvas.create_line(x, line_y, x + w, line_y, fill="#323c4d")
            canvas.create_line(x, line_y, x + w * 0.12, line_y,
                               fill="#55617a")
        cx = x + w / 2
        skin = SKIN[index % len(SKIN)]
        hair = HAIR[(index * 2 + 1) % len(HAIR)]
        cloth = CLOTHES[index % len(CLOTHES)]
        style = index % 3
        hw, hh = w * 0.34, h * 0.36
        top = y + h * 0.17
        if style == 1:
            canvas.create_oval(cx - hw * 0.62, top - hh * 0.06,
                               cx + hw * 0.62, top + hh * 1.3,
                               fill=hair, outline="")
        canvas.create_arc(cx - w * 0.44, y + h * 0.68, cx + w * 0.44,
                          y + h * 1.32, start=0, extent=180, style="chord",
                          fill=cloth, outline="")
        canvas.create_rectangle(cx - hw * 0.17, top + hh * 0.8,
                                cx + hw * 0.17, y + h * 0.74,
                                fill=skin, outline="")
        canvas.create_oval(cx - hw / 2, top, cx + hw / 2, top + hh,
                           fill=skin, outline="")
        canvas.create_arc(cx - hw / 2, top - hh * 0.08, cx + hw / 2,
                          top + hh * 0.62, start=0, extent=180,
                          fill=hair, outline="")
        if style == 2:
            canvas.create_oval(cx - hw * 0.2, top - hh * 0.3,
                               cx + hw * 0.2, top + hh * 0.06,
                               fill=hair, outline="")
        eye_y = top + hh * 0.52
        for dx in (-hw * 0.17, hw * 0.17):
            canvas.create_oval(cx + dx - 1.7, eye_y - 1.7, cx + dx + 1.7,
                               eye_y + 1.7, fill="#222222", outline="")
        canvas.create_line(cx - hw * 0.12, top + hh * 0.78, cx + hw * 0.12,
                           top + hh * 0.78, fill="#6b3b2a", width=1.5)
        board_h = h * 0.15
        canvas.create_rectangle(cx - w * 0.34, y + h - board_h - 3,
                                cx + w * 0.34, y + h - 3, fill="#111111",
                                outline="")
        number = suspect.card_ending or f"{index + 1:04d}"
        canvas.create_text(cx, y + h - board_h / 2 - 3, text=f"PV-{number}",
                           fill="white",
                           font=(F["mono"], max(7, int(h * 0.075))))


class ScrollFrame(tk.Frame):
    """A frame whose content (``self.inner``) scrolls vertically."""

    def __init__(self, parent, bg, fit_content=False, centre=False):
        super().__init__(parent, bg=bg)
        # fit_content: the column grows to the width its content needs.
        # centre: content shorter than the view is centred vertically.
        self.fit_content = fit_content
        self.centre = centre
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0)
        bar = ttk.Scrollbar(self, orient="vertical",
                            command=self.canvas.yview)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self.inner.bind("<Configure>", self._update_region)
        self._window = self.canvas.create_window((0, 0), window=self.inner,
                                                 anchor="nw")
        self.canvas.bind("<Configure>", self._fit_width)
        self.canvas.configure(yscrollcommand=bar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.bar = bar          # packed only when the content is too tall

    def scroll(self, steps):
        """Scroll by a number of lines (negative = up)."""
        self.canvas.yview_scroll(steps, "units")

    def clear(self):
        """Remove every widget inside the scrolling area."""
        for child in self.inner.winfo_children():
            child.destroy()

    def _update_region(self, _event):
        if self.fit_content:
            wanted = self.inner.winfo_reqwidth()
            if int(float(self.canvas.cget("width"))) != wanted:
                self.canvas.configure(width=wanted)
        if self.centre:
            self._fit_height(self.canvas.winfo_height())
        self._show_bar_if_needed(self.canvas.winfo_height())
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _fit_width(self, event):
        self.canvas.itemconfigure(self._window, width=event.width)
        if self.centre:
            self._fit_height(event.height)
        self._show_bar_if_needed(event.height)

    def _show_bar_if_needed(self, view_height):
        """Show the scrollbar only when the content is taller than the view."""
        needed = self.inner.winfo_reqheight() > view_height + 1
        if needed and not self.bar.winfo_ismapped():
            self.bar.pack(side="right", fill="y", before=self.canvas)
        elif not needed and self.bar.winfo_ismapped():
            self.bar.pack_forget()
            self.canvas.yview_moveto(0)

    def _fit_height(self, view_height):
        """Make the content at least as tall as the view, so pack() can
        centre it; taller content simply scrolls."""
        wanted = max(view_height, self.inner.winfo_reqheight())
        self.canvas.itemconfigure(self._window, height=wanted)


class ChoiceButton(tk.Label):
    """A dropdown that looks the same on every system."""

    def __init__(self, parent, placeholder, items):
        super().__init__(parent, bg=C["card"], font=F["body"], anchor="w",
                         padx=10, pady=3, cursor="hand2",
                         highlightthickness=1,
                         highlightbackground=C["line"])
        self.placeholder = placeholder
        self.items = items
        self.choice = None
        self.reset()
        self.bind("<Button-1>", self._open)

    def select(self, item):
        """Choose an item."""
        self.choice = item
        self.configure(text=f"{item.name}   ▾", fg=C["text"])

    def reset(self):
        """Go back to the placeholder text."""
        self.choice = None
        self.configure(text=f"{self.placeholder}   ▾", fg=C["muted"])

    def _open(self, event):
        menu = tk.Menu(self, tearoff=0)
        for item in self.items:
            menu.add_command(label=item.name,
                             command=lambda i=item: self.select(i))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()


# ----------------------------------------------------------------------
# Panels
# ----------------------------------------------------------------------

class StatusBar(tk.Frame):
    """Top bar: case name, live clock, counters and buttons."""

    def __init__(self, parent, app):
        super().__init__(parent, bg=C["bg"], padx=16, pady=8)
        left = tk.Frame(self, bg=C["bg"])
        left.pack(side="left")
        tk.Label(left, text="SHADOW LEDGER", fg="white", bg=C["bg"],
                 font=F["title"]).pack(anchor="w")
        self.subtitle = tk.Label(left, fg=C["muted"], bg=C["bg"],
                                 font=F["small"])
        self.subtitle.pack(anchor="w")

        right = tk.Frame(self, bg=C["bg"])
        right.pack(side="right")
        self.stats = {}
        for key, caption, color in (
                ("actions", "ACTIONS", C["text"]),
                ("clues", "CLUES", C["text"]),
                ("chances", "ACCUSATIONS", C["red"])):
            block = tk.Frame(right, bg=C["bg"], padx=7)
            block.pack(side="left")
            tk.Label(block, text=caption, fg=C["muted"], bg=C["bg"],
                     font=F["tiny"]).pack()
            label = tk.Label(block, fg=color, bg=C["bg"], font=F["bold"])
            label.pack()
            self.stats[key] = label
        flat_button(right, "Rules ?", app.open_rules, C["text"]).pack(
            side="left", padx=(14, 4))
        self.pause_btn = flat_button(right, "Pause", app.toggle_pause,
                                     C["amber"])
        self.pause_btn.pack(side="left", padx=4)
        flat_button(right, "Restart", app.restart, C["muted"]).pack(
            side="left", padx=4)
        flat_button(right, "Save & quit", app.save_and_quit).pack(
            side="left", padx=4)
        links = tk.Frame(left, bg=C["bg"])
        links.pack(anchor="w", pady=(3, 0))
        for text, command, colour in (
                ("Case map (10 cases)", app.open_case_map, C["teal"]),
                ("Random cold case", app.new_random_case, C["amber"])):
            link = flat_button(links, text, command, colour, font=F["tiny"])
            link.configure(highlightthickness=0, padx=0)  # a plain text link
            link.pack(side="left", padx=(0, 16))

        heat = tk.Frame(right, bg=C["bg"], padx=7)
        heat.pack(side="left", before=right.winfo_children()[3])
        tk.Label(heat, text="GANG HEAT", fg=C["muted"], bg=C["bg"],
                 font=F["tiny"]).pack()
        self.heat = tk.Canvas(heat, width=84, height=14, bg=C["card"],
                              highlightthickness=0)
        self.heat.pack(pady=(4, 0))
        self.heat_value = tk.Label(heat, fg=C["muted"], bg=C["bg"],
                                   font=F["tiny"])
        self.heat_value.pack()

        middle = tk.Frame(self, bg=C["bg"])
        # centred between the title and the buttons; packed before the
        # buttons so the clock is never the part that gets squeezed
        middle.pack(side="left", expand=True, padx=18, before=right)
        tk.Label(middle, text="KILLER ESCAPES IN",
                 fg=C["muted"], bg=C["bg"], font=F["tiny"]).pack()
        self.clock = tk.Label(middle, text="00:15:00", fg=C["amber"],
                              bg=C["bg"], font=F["clock"])
        self.clock.pack()

    def refresh(self, game):
        """Update the counters from the game."""
        case = game.case
        self.subtitle.configure(
            text=f"{case_label(case)} · {case.title} · Port Varenne")
        self.heat_value.configure(text=f"{game.heat} / 100")
        self.stats["actions"].configure(text=str(game.actions_left))
        self.stats["clues"].configure(
            text=f"{len(game.visible_clues())} of {len(case.clues)}")
        self.heat.delete("all")
        color = (C["teal"] if game.heat < 40 else
                 C["amber"] if game.heat < 70 else C["red"])
        self.heat.create_rectangle(0, 0, 84 * game.heat / 100, 14,
                                   fill=color, outline="")
        for reaction in gang.REACTIONS[:-1]:
            x = 84 * reaction.threshold / 100
            self.heat.create_line(x, 0, x, 14, fill=C["bg"])
        lost = case.settings.chances - game.chances_left
        self.stats["chances"].configure(
            text="●" * game.chances_left + "○" * lost)

    def set_clock(self, text, color):
        """Show the countdown."""
        self.clock.configure(text=text, fg=color)


class CasePanel(ScrollFrame):
    """Left column: briefing, then each suspect with their statement."""

    WRAP = 250

    def __init__(self, parent, app):
        super().__init__(parent, bg=C["panel"])
        self.app = app
        case = app.case
        box = self.inner
        heading(box, "Case briefing").pack(fill="x", padx=12, pady=(12, 6))
        tk.Label(box, text=case.intro, bg=C["paper"], fg=C["ink"],
                 font=F["card"], wraplength=self.WRAP, justify="left",
                 anchor="nw", padx=12, pady=12).pack(fill="x", padx=12)
        tk.Label(box, text="Rules: " + case.rules, bg=C["panel"],
                 fg=C["muted"], font=F["tiny"], wraplength=self.WRAP + 20,
                 justify="left", anchor="w").pack(fill="x", padx=12,
                                                  pady=(8, 0))

        heading(box, "Suspects · click to interrogate").pack(
            fill="x", padx=12, pady=(16, 6))
        statements = {s.suspect: s.text for s in case.statements}
        for index, suspect in enumerate(case.suspects):
            self._suspect_card(box, index, suspect,
                               statements.get(suspect.id, ""))
        if case.statement_rule:
            tk.Label(box, text=case.statement_rule, fg=C["amber"],
                     bg=C["panel"], font=F["small"],
                     wraplength=self.WRAP + 20, justify="left").pack(
                fill="x", padx=12, pady=(6, 14))

    def _suspect_card(self, parent, index, suspect, statement):
        card = tk.Frame(parent, bg=C["card"], padx=8, pady=8,
                        cursor="hand2")
        card.pack(fill="x", padx=12, pady=4)
        photo = tk.Canvas(card, width=64, height=74, bg=C["card"],
                          highlightthickness=0)
        self.app.portraits.draw(photo, 0, 0, 64, 74, index, suspect)
        photo.pack(side="left", anchor="n")
        text = tk.Frame(card, bg=C["card"], padx=10)
        text.pack(side="left", fill="x", expand=True)
        widgets = [card, photo, text]
        for value, font, color in (
                (suspect.name, F["bold"], C["text"]),
                (f"{suspect.job} · {suspect.relation}", F["tiny"],
                 C["muted"]),
                (f"“{statement}”", (F["small"][0], 11, "italic"),
                 "#cfd5df")):
            label = tk.Label(text, text=value, fg=color, bg=C["card"],
                             font=font, anchor="w", justify="left",
                             wraplength=170)
            label.pack(fill="x")
            widgets.append(label)
        for widget in widgets:
            widget.bind("<Button-1>",
                        lambda _e, i=index, s=suspect:
                        self.app.open_dossier(i, s))


class FlipCard(tk.Canvas):
    """A card that turns over with a short animation when clicked.

    Subclasses decide what each side looks like by implementing
    ``draw_front`` (the side shown after flipping) and ``draw_back`` (the
    side shown first), plus ``side_colour`` for the animation.
    """

    STEPS = 6

    def __init__(self, parent, width, height, face_up=False):
        super().__init__(parent, width=width, height=height,
                         bg=parent.cget("bg"), highlightthickness=0,
                         cursor="hand2")
        self.w, self.h = width, height
        self.face_up = face_up
        self.animating = False
        self.bind("<Button-1>", lambda _e: self.on_click())

    # ----- to be provided by subclasses -------------------------------

    def draw_front(self):
        """Draw the revealed side."""
        raise NotImplementedError

    def draw_back(self):
        """Draw the hidden side."""
        raise NotImplementedError

    def side_colour(self):
        """Main colour of the visible side (used while turning)."""
        return C["card"]

    def on_click(self):
        """What a click does. By default the card simply turns over."""
        self.flip()

    # ----- shared behaviour -------------------------------------------

    def flip(self):
        """Turn the card over with an animation."""
        if not self.animating:
            self.animating = True
            self._animate(0)

    def redraw(self):
        """Draw the side that is currently visible."""
        self.delete("all")
        if self.face_up:
            self.draw_front()
        else:
            self.draw_back()

    def set_width(self, width):
        """Resize the card (for example when the window is resized)."""
        if width != self.w:
            self.w = width
            self.configure(width=width)
            self.redraw()

    def set_height(self, height):
        """Change the card's height to fit its content."""
        if height != self.h:
            self.h = height
            self.configure(height=height)

    def _animate(self, step):
        total = 2 * self.STEPS
        if step == self.STEPS:
            self.face_up = not self.face_up
        if step >= total:
            self.animating = False
            self.redraw()
            return
        scale = abs(self.STEPS - step) / self.STEPS
        half = max(1.0, self.w * scale / 2)
        self.delete("all")
        self.create_rectangle(self.w / 2 - half, 2, self.w / 2 + half,
                              self.h - 2, fill=self.side_colour(),
                              outline=C["line"])
        self.after(16, self._animate, step + 1)


class EvidenceCard(FlipCard):
    """One clue. Hidden side: a small classified file (or a locked lead).
    Revealed side: the clue written on paper. Heights adapt to the text so
    nothing is ever cut off."""

    PAD = 12

    def __init__(self, parent, app, clue, width):
        self.app = app
        self.clue = clue
        super().__init__(parent, width, 66, face_up=clue.id in app.face_up)
        self.redraw()

    @property
    def is_locked(self):
        """True while this clue still needs police work."""
        return (self.clue.locked
                and self.clue.id not in self.app.game.state.unlocked)

    def on_click(self):
        if not self.animating:
            self.app.evidence_clicked(self)

    def side_colour(self):
        return C["paper"] if self.face_up else "#1f2a3d"

    def _height_of(self, font_key, text, width):
        """Pixel height that ``text`` needs when wrapped to ``width``."""
        font = F["fonts"][font_key]
        lines = max(1, math.ceil(font.measure(text) * 1.1 / max(40, width)))
        return lines * font.metrics("linespace")

    def draw_back(self):
        if self.is_locked:
            self._draw_locked()
            return
        pad, text_w = self.PAD, self.w - 2 * self.PAD
        title_h = self._height_of("card_title", self.clue.label.upper(),
                                  text_w)
        self.set_height(pad + title_h + 6 + 16 + pad)
        w, h = self.w, self.h
        self.create_rectangle(1, 1, w - 1, h - 1, fill="#1f2a3d",
                              outline=C["teal"])
        for x in range(-h, w, 12):
            self.create_line(x, h - 2, x + h - 4, 2, fill="#243149")
        self.create_text(pad, pad, text=self.clue.label.upper(),
                         anchor="nw", fill=C["text"], font=F["card_title"],
                         width=text_w)
        self.create_text(pad, h - pad, text="classified · click to read ↻",
                         anchor="sw", fill=C["teal"], font=F["tiny"],
                         width=text_w)

    def _draw_locked(self):
        confirming = self.app.confirming == self.clue.id
        settings = self.app.case.settings
        cost = (f"{self.clue.cost} action · "
                f"{format_penalty(settings.seconds_per_unlock)}")
        if self.clue.warrant:
            cost += " · needs a warrant"
        if confirming:
            lines = [(f"Spend {cost}?", C["text"], "small_bold"),
                     ("Click again to confirm", C["amber"], "tiny")]
        else:
            lines = [(self.clue.unlock_label, C["teal"], "small_bold"),
                     (f"costs {cost}", C["muted"], "tiny")]
        title = f"LOCKED · {self.clue.label}"
        pad, text_w = self.PAD, self.w - 2 * self.PAD
        rows = [(title, C["amber"], "card_title")] + lines
        heights = [self._height_of(key, text, text_w)
                   for text, _colour, key in rows]
        self.set_height(pad + sum(heights) + 4 * (len(rows) - 1) + pad)
        self.create_rectangle(1, 1, self.w - 1, self.h - 1,
                              fill="#2b2410" if confirming else C["card"],
                              outline=C["amber"] if confirming else C["line"],
                              dash=() if confirming else (4, 3))
        y = pad
        for (text, colour, key), height in zip(rows, heights):
            self.create_text(pad, y, text=text, anchor="nw", fill=colour,
                             font=F[key], width=text_w)
            y += height + 4

    def draw_front(self):
        pad, text_w = self.PAD, self.w - 2 * self.PAD
        is_new = self.clue.id == self.app.newest
        title_h = self._height_of("card_title", self.clue.label.upper(),
                                  text_w - (50 if is_new else 0))
        body_h = self._height_of("card", self.clue.text, text_w)
        self.set_height(pad + title_h + 8 + body_h + 8 + 14 + pad)
        w, h = self.w, self.h
        self.create_rectangle(1, 1, w - 1, h - 1, fill=C["paper"],
                              outline=C["red"] if is_new else "#d8cfbd",
                              width=2 if is_new else 1)
        self.create_text(pad, pad, text=self.clue.label.upper(), anchor="nw",
                         fill=C["tag"], font=F["card_title"],
                         width=text_w - (50 if is_new else 0))
        if is_new:
            self.create_rectangle(w - 52, 8, w - 8, 26, fill=C["red"],
                                  outline="")
            self.create_text(w - 30, 17, text="NEW", fill="white",
                             font=F["tiny"])
        self.create_text(pad, pad + title_h + 8, text=self.clue.text,
                         anchor="nw", fill=C["ink"], font=F["card"],
                         width=text_w)
        self.create_text(w - pad, h - 6, text="turn over ↻", anchor="se",
                         fill="#9a8f7a", font=F["tiny"])


class SuspectCard(FlipCard):
    """A suspect on the intro screen. Hidden side: their photo.
    Revealed side: who they are and what they told the police."""

    def __init__(self, parent, app, index, suspect, statement):
        self.app = app
        self.index = index
        self.suspect = suspect
        self.statement = statement
        super().__init__(parent, 210, 300)
        self.redraw()

    def side_colour(self):
        return C["paper"] if self.face_up else "#f4f1ea"

    def draw_back(self):
        w, h = self.w, self.h
        self.create_rectangle(2, 2, w - 2, h - 2, fill="#f4f1ea",
                              outline="")
        self.app.portraits.draw(self, 12, 12, w - 24, h - 92, self.index,
                                self.suspect)
        self.create_text(w / 2, h - 66, text=self.suspect.name,
                         fill=C["ink"], font=F["card_title"])
        self.create_text(w / 2, h - 44, text=self.suspect.job,
                         fill="#5f5e5a", font=F["tiny"])
        self.create_text(w / 2, h - 18, text="click to flip ↻",
                         fill=C["tag"], font=F["tiny"])

    def draw_front(self):
        w, h = self.w, self.h
        self.create_rectangle(2, 2, w - 2, h - 2, fill=C["paper"],
                              outline="#d8cfbd")
        self.create_text(14, 14, text=self.suspect.name, anchor="nw",
                         fill=C["ink"], font=F["card_title"])
        details = (f"{self.suspect.job}\n{self.suspect.relation}\n"
                   f"pronoun: {self.suspect.pronoun}")
        self.create_text(14, 40, text=details, anchor="nw",
                         fill="#5f5e5a", font=F["tiny"], width=w - 28)
        self.create_text(14, 112, text="WHAT THEY TOLD US", anchor="nw",
                         fill=C["tag"], font=F["tiny"])
        self.create_text(14, 132, text=f"“{self.statement}”", anchor="nw",
                         fill=C["ink"], font=F["card"], width=w - 28)
        self.create_text(w - 12, h - 10, text="click to flip back ↻",
                         anchor="se", fill="#9a8f7a", font=F["tiny"])


class EvidencePanel(tk.Frame):
    """Middle column: every clue as a flip card, in a fixed grid. Locked
    leads stay in place, so nothing moves when a clue is unlocked."""

    GAP = 12

    def __init__(self, parent, app):
        super().__init__(parent, bg=C["panel"])
        self.app = app
        top = tk.Frame(self, bg=C["panel"])
        top.pack(fill="x", padx=14, pady=(12, 4))
        heading(top, "Evidence board").pack(side="left")
        tk.Label(top, text="click a card to turn it over", fg=C["muted"],
                 bg=C["panel"], font=F["tiny"]).pack(side="right")
        self.scroller = ScrollFrame(self, C["panel"])
        self.scroller.pack(fill="both", expand=True)
        self.cards = {}
        self.columns = 2
        self.card_w = 180
        self.scroller.canvas.bind("<Configure>", self._resize, add="+")

    def refresh(self, game, new_clue_id=None):
        """Rebuild the cards. A newly unlocked clue turns itself over."""
        self.scroller.clear()
        self.cards = {}
        for clue in game.case.clues:
            if clue.id == new_clue_id:
                self.app.face_up.discard(clue.id)
            card = EvidenceCard(self.scroller.inner, self.app, clue,
                                self.card_w)
            self.cards[clue.id] = card
            if clue.id == new_clue_id:
                self.app.face_up.add(clue.id)
                card.after(150, card.flip)
        self._place()

    def redraw_card(self, clue_id):
        """Redraw one card (used when a confirmation is cancelled)."""
        if clue_id in self.cards:
            self.cards[clue_id].redraw()

    def _place(self):
        for i, card in enumerate(self.cards.values()):
            card.grid(row=i // self.columns, column=i % self.columns,
                      padx=(self.GAP, 0), pady=(0, self.GAP), sticky="n")

    def _resize(self, event):
        width = event.width
        columns = 2 if width >= 2 * 140 + 3 * self.GAP else 1
        card_w = max(120, (width - (columns + 1) * self.GAP) // columns)
        if columns != self.columns:
            self.columns = columns
            self._place()
        self.card_w = card_w
        for card in self.cards.values():
            card.set_width(card_w)


class GridPanel(tk.Frame):
    """Right column, top: the deduction grid (always visible)."""

    def __init__(self, parent, app):
        super().__init__(parent, bg=C["panel"], padx=12, pady=6)
        self.app = app
        self.cells = {}
        self.auto_cross = tk.BooleanVar(value=True)
        case = app.case
        suspects = [s.name.split()[0] for s in case.suspects]
        weapons = [w.name for w in case.weapons]
        places = [p.name for p in case.places]
        n = len(suspects)
        self.longest = max(weapons + places, key=len)

        top = tk.Frame(self, bg=C["panel"])
        top.pack(fill="x")
        heading(top, "Deduction grid").pack(side="left")
        flat_button(top, "Open murder board ↗", app.open_board).pack(
            side="right")

        table = tk.Frame(self, bg=C["panel"])
        table.pack(anchor="w", pady=(4, 0))
        self._label(table, "WEAPONS", 0, 1, n, C["teal"], F["tiny"])
        self._label(table, "PLACES", 0, n + 2, n, C["teal"], F["tiny"])
        for c, name in enumerate(weapons):
            self._column(table, name, c + 1)
        for c, name in enumerate(places):
            self._column(table, name, n + 2 + c)
        tk.Frame(table, bg=C["panel"], width=10).grid(row=1, column=n + 1)
        for r, name in enumerate(suspects):
            self._row(table, name, r + 2)
            for c in range(n):
                self._cell(table, "SW", r, c, r + 2, c + 1)
                self._cell(table, "SP", r, c, r + 2, n + 2 + c)
        tk.Frame(table, bg=C["panel"], height=10).grid(row=n + 2, column=0)
        for r, name in enumerate(places):
            self._row(table, name, n + 3 + r)
            for c in range(n):
                self._cell(table, "PW", r, c, n + 3 + r, c + 1)

        bar = tk.Frame(self, bg=C["panel"])
        bar.pack(fill="x", pady=(4, 0))
        ttk.Checkbutton(bar, text="Auto-cross on ✓",
                        variable=self.auto_cross,
                        style="Dark.TCheckbutton").pack(side="left")
        tk.Label(bar, text="click: empty → ✗ → ✓", fg=C["muted"],
                 bg=C["panel"], font=F["tiny"]).pack(side="left", padx=10)
        flat_button(bar, "Clear", app.clear_grid, C["muted"]).pack(
            side="right")

    def refresh(self, game):
        """Show the current value of every cell."""
        for (key, r, c), label in self.cells.items():
            value = game.grid.get(key, r, c)
            label.configure(
                text=CELL_TEXT[value],
                fg={EMPTY: C["text"], CROSS: C["red"],
                    TICK: C["teal"]}[value],
                bg="#1d3a35" if value == TICK else C["card"])

    def _cell(self, table, key, r, c, row, col):
        label = tk.Label(table, width=2, bg=C["card"], font=F["cell"],
                         cursor="hand2", highlightthickness=1, bd=0,
                         highlightbackground=C["line"])
        label.grid(row=row, column=col, padx=1, pady=1, ipadx=1, ipady=0,
                   sticky="nsew")
        label.bind("<Button-1>",
                   lambda _e: self.app.cycle_cell(key, r, c,
                                                  self.auto_cross.get()))
        label.bind("<Enter>",
                   lambda _e: label.configure(highlightbackground=C["teal"]))
        label.bind("<Leave>",
                   lambda _e: label.configure(highlightbackground=C["line"]))
        self.cells[(key, r, c)] = label

    def _label(self, table, text, row, col, span, color, font):
        tk.Label(table, text=text, fg=color, bg=C["panel"], font=font).grid(
            row=row, column=col, columnspan=span)

    def _column(self, table, text, col):
        """Column title written bottom-to-top, like a printed logic grid."""
        height = F["fonts"]["tiny"].measure(self.longest) + 10
        canvas = tk.Canvas(table, width=28, height=height, bg=C["panel"],
                           highlightthickness=0)
        try:
            canvas.create_text(15, height - 4, text=text, angle=90,
                               anchor="w", fill=C["muted"], font=F["tiny"])
        except tk.TclError:      # very old Tk: no rotated text
            canvas.destroy()
            canvas = tk.Label(table, text=text.replace(" ", "\n"),
                              fg=C["muted"], bg=C["panel"], font=F["tiny"])
        canvas.grid(row=1, column=col, sticky="s", pady=(0, 3))

    def _row(self, table, text, row):
        tk.Label(table, text=text, fg=C["muted"], bg=C["panel"],
                 font=F["small"], anchor="e").grid(
            row=row, column=0, sticky="e", padx=(0, 6))


class ActionPanel(tk.Frame):
    """Right column, bottom: accusation and the partner's notebook."""

    def __init__(self, parent, app):
        super().__init__(parent, bg=C["panel"], padx=12, pady=6)
        self.app = app
        case = app.case
        self.columnconfigure(0, weight=1, uniform="half")
        self.columnconfigure(1, weight=1, uniform="half")

        left = tk.Frame(self, bg=C["panel"])
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        heading(left, "Final accusation").pack(fill="x")
        self.choices = [ChoiceButton(left, "Who?", case.suspects),
                        ChoiceButton(left, "With what?", case.weapons),
                        ChoiceButton(left, "Where?", case.places)]
        for choice in self.choices:
            choice.pack(fill="x", pady=2)
        flat_button(left, "ACCUSE", app.accuse, C["red"],
                    font=F["bold"]).pack(fill="x", pady=(6, 0))
        self.message = tk.Label(left, fg=C["text"], bg=C["panel"],
                                font=F["small"], wraplength=220,
                                justify="left", anchor="w")
        self.message.pack(fill="x", pady=(8, 0))

        right = tk.Frame(self, bg=C["panel"])
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        heading(right, "Partner's notebook").pack(fill="x")
        self.hint_title = tk.Label(right, fg=C["amber"], bg=C["panel"],
                                   font=F["small_bold"], anchor="w")
        self.hint_title.pack(fill="x", pady=(4, 0))
        self.hint_text = tk.Label(right, fg=C["text"], bg=C["panel"],
                                  font=F["small"], wraplength=220,
                                  justify="left", anchor="w")
        self.hint_text.pack(fill="x")
        self.hint_btn = flat_button(right, "Ask for a hint",
                                    app.hint, C["muted"])
        self.hint_btn.pack(anchor="w", pady=(6, 0))
        self.warning = tk.Label(right, fg=C["amber"], bg=C["panel"],
                                font=F["small"], wraplength=220,
                                justify="left", anchor="w")
        self.warning.pack(fill="x", pady=(10, 0))
        left.bind("<Configure>", lambda e: self._wrap(e, self.message))
        right.bind("<Configure>",
                   lambda e: self._wrap(e, self.hint_text, self.warning))

    @staticmethod
    def _wrap(event, *labels):
        """Wrap text to the width of its column, whatever the window size."""
        for label in labels:
            label.configure(wraplength=max(120, event.width - 4))

    def selected_ids(self):
        """Return (suspect, weapon, place) ids, or None if one is missing."""
        if any(choice.choice is None for choice in self.choices):
            return None
        return tuple(choice.choice.id for choice in self.choices)

    def reset(self):
        """Clear the dropdowns and the message."""
        for choice in self.choices:
            choice.reset()
        self.show_message("")
        self.hint_btn.pack(anchor="w", pady=(6, 0), after=self.hint_text)

    def show_message(self, text, color=None):
        """Show feedback under the accuse button."""
        self.message.configure(text=text, fg=color or C["text"])

    def refresh(self, game):
        """Show the latest hint and any warnings."""
        hints = game.revealed_hints()
        total = len(game.case.hints)
        if hints:
            self.hint_title.configure(text=f"Hint {len(hints)} of {total}")
            self.hint_text.configure(text=hints[-1])
        else:
            self.hint_title.configure(text="")
            self.hint_text.configure(
                text="Stuck? Your partner can walk you through it step by "
                     "step. Hints cost time, and each one costs more than "
                     "the last.")
        price = format_penalty(game.next_hint_cost)
        label = "Next hint" if hints else "Ask for a hint"
        self.hint_btn.configure(text=f"{label} (−{price})")
        if len(hints) >= total:
            self.hint_btn.pack_forget()
        warnings = []
        if game.chances_left == 1:
            warnings.append("⚠ One more wrong accusation and the killer "
                            "escapes.")
        if game.actions_left == 0 and game.locked_clues():
            warnings.append("No actions left for police work.")
        self.warning.configure(text="\n".join(warnings))


class NewsTicker(tk.Canvas):
    """A scrolling 'breaking news' strip at the bottom of the window."""

    def __init__(self, parent):
        super().__init__(parent, height=28, bg=C["news"],
                         highlightthickness=0)
        self.headlines = []
        self.text_id = None
        self.after(40, self._step)

    def set_headlines(self, headlines):
        """Replace all headlines."""
        self.headlines = list(headlines)
        self._render()

    def add(self, headline):
        """Put a new headline first."""
        self.headlines.insert(0, headline)
        self._render()

    def _render(self):
        self.delete("all")
        text = "      •      ".join(self.headlines)
        start = max(self.winfo_width(), 400)
        self.text_id = self.create_text(start, 14, text=text, anchor="w",
                                        fill="white", font=F["small_bold"])
        self.create_rectangle(0, 0, 96, 28, fill="#b3261e", outline="",
                              tags=("badge",))
        self.create_text(48, 14, text="BREAKING", fill="white",
                         font=F["small_bold"], tags=("badge",))

    def _step(self):
        if self.text_id is not None:
            self.move(self.text_id, -2, 0)
            box = self.bbox(self.text_id)
            if box and box[2] < 0:
                self.coords(self.text_id, self.winfo_width(), 14)
            self.tag_raise("badge")
        self.after(30, self._step)


class BoardWindow(tk.Toplevel):
    """Murder board in its own window: drag cards, tie strings.

    A thinking aid only: it does not change the game and is not saved.
    """

    W, H = 180, 96
    MARGIN = 16

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Murder board")
        width = min(1240, self.winfo_screenwidth() - 80)
        height = min(780, self.winfo_screenheight() - 140)
        self.geometry(f"{width}x{height}+60+60")
        self.board_w, self.board_h = width - 24, height - 70
        self.configure(bg=C["panel"])
        self.positions = app.board_positions
        self.links = app.board_links
        self.rng = random.Random(app.case.level * 7919)
        self.link_mode = False
        self.link_start = None
        self.drag = None

        bar = tk.Frame(self, bg=C["panel"], padx=12, pady=8)
        bar.pack(fill="x")
        self.link_btn = flat_button(bar, "Tie string", self.toggle_link)
        self.link_btn.pack(side="left")
        flat_button(bar, "Clear strings", self.clear_links, C["red"]).pack(
            side="left", padx=6)
        flat_button(bar, "Scatter cards", self.scatter, C["muted"]).pack(
            side="left")
        self.hint = tk.Label(bar, fg=C["muted"], bg=C["panel"],
                             font=F["small"], anchor="w")
        self.hint.pack(side="left", padx=14, fill="x", expand=True)
        self._set_hint()

        self.canvas = tk.Canvas(self, bg=C["cork"], highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._move)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.refresh(app.game)

    def refresh(self, game):
        """Redraw every card and string."""
        self.canvas.delete("all")
        cards = [("S", s.id, s.name, s.job, i, s)
                 for i, s in enumerate(game.case.suspects)]
        cards += [("C", c.id, c.label, shorten(c.text, 60), None, None)
                  for c in game.visible_clues()]
        for kind, item_id, title, sub, index, suspect in cards:
            key = f"{kind}:{item_id}"
            if key not in self.positions:
                self.positions[key] = self._free_spot()
            self._draw_card(key, title, sub, index, suspect)
        for a, b in self.links:
            self._draw_link(a, b)
        self.canvas.tag_raise("card")

    def toggle_link(self):
        """Switch 'tie a string' mode on or off."""
        self.link_mode = not self.link_mode
        self.link_start = None
        self.canvas.delete("selected")
        self.link_btn.configure(
            text="Cancel" if self.link_mode else "Tie string")
        self._set_hint()

    def clear_links(self):
        """Remove every string."""
        self.links.clear()
        self.refresh(self.app.game)

    def scatter(self):
        """Throw all the cards at new random places on the board."""
        self.positions.clear()
        self.rng = random.Random()
        self.refresh(self.app.game)

    def _free_spot(self):
        """Pick a random place on the board that does not cover another
        card (a real board is messy, not a neat table)."""
        max_x = max(self.MARGIN, self.board_w - self.W - self.MARGIN)
        max_y = max(self.MARGIN + 10, self.board_h - self.H - self.MARGIN)
        spot = (self.MARGIN, self.MARGIN + 10)
        for _ in range(400):
            spot = (self.rng.randint(self.MARGIN, max_x),
                    self.rng.randint(self.MARGIN + 10, max_y))
            if all(abs(spot[0] - x) > self.W + 12
                   or abs(spot[1] - y) > self.H + 20
                   for x, y in self.positions.values()):
                return spot
        return spot

    def _set_hint(self, text=None):
        default = ("Click the first card…" if self.link_mode else
                   "Drag cards around · “Tie string” links two cards")
        self.hint.configure(text=text or default)

    def _draw_card(self, key, title, sub, index, suspect):
        x, y = self.positions[key]
        tags = ("card", f"k={key}")
        self.canvas.create_rectangle(x + 3, y + 3, x + self.W + 3,
                                     y + self.H + 3, fill="#2a201a",
                                     outline="", tags=tags)
        self.canvas.create_rectangle(x, y, x + self.W, y + self.H,
                                     fill=C["paper"], outline="#b9ae98",
                                     tags=tags)
        text_x = x + 10
        if suspect is not None:
            before = set(self.canvas.find_all())
            self.app.portraits.draw(self.canvas, x + 6, y + 8, 50, 70,
                                    index, suspect)
            for item in set(self.canvas.find_all()) - before:
                for tag in tags:
                    self.canvas.addtag_withtag(tag, item)
            text_x = x + 64
        width = x + self.W - text_x - 8
        self.canvas.create_text(text_x, y + 10, text=title, anchor="nw",
                                fill=C["ink"], font=F["small_bold"],
                                width=width, tags=tags)
        self.canvas.create_text(text_x, y + 32, text=sub, anchor="nw",
                                fill="#5f5e5a", font=F["tiny"],
                                width=width, tags=tags)
        self.canvas.create_oval(x + self.W / 2 - 6, y - 6,
                                x + self.W / 2 + 6, y + 6, fill=C["red"],
                                outline="#7a1f1a", tags=tags)

    def _draw_link(self, a, b):
        ax, ay = self.positions[a]
        bx, by = self.positions[b]
        self.canvas.create_line(ax + self.W / 2, ay, bx + self.W / 2, by,
                                fill=C["red"], width=2, tags=("link",))

    def _key_at(self, x, y):
        for item in reversed(self.canvas.find_overlapping(x, y, x, y)):
            for tag in self.canvas.gettags(item):
                if tag.startswith("k="):
                    return tag[2:]
        return None

    def _press(self, event):
        key = self._key_at(event.x, event.y)
        if key is None:
            return
        if self.link_mode:
            self._pick(key)
        else:
            self.drag = (key, event.x, event.y)
            self.canvas.tag_raise(f"k={key}")

    def _pick(self, key):
        if self.link_start is None:
            self.link_start = key
            x, y = self.positions[key]
            self.canvas.create_rectangle(x - 4, y - 4, x + self.W + 4,
                                         y + self.H + 4,
                                         outline=C["teal"], width=3,
                                         tags=("selected",))
            self._set_hint("…now click the second card.")
            return
        if key != self.link_start:
            pair = (self.link_start, key)
            if pair not in self.links and pair[::-1] not in self.links:
                self.links.append(pair)
        self.toggle_link()
        self.refresh(self.app.game)

    def _move(self, event):
        if not self.drag:
            return
        key, last_x, last_y = self.drag
        dx, dy = event.x - last_x, event.y - last_y
        self.canvas.move(f"k={key}", dx, dy)
        x, y = self.positions[key]
        self.positions[key] = (x + dx, y + dy)
        self.drag = (key, event.x, event.y)
        if any(key in pair for pair in self.links):
            self.canvas.delete("link")
            for a, b in self.links:
                self._draw_link(a, b)
            self.canvas.tag_raise("card")

    def _release(self, _event):
        self.drag = None


class RulesWindow(tk.Toplevel):
    """The how-to-play page, reopened during the game. The clock is paused
    while it is open."""

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("How to play · Shadow Ledger")
        self.configure(bg=C["bg"], padx=30, pady=22)
        self.transient(app)
        build_rules(self, app.case, 640)
        bottom = tk.Frame(self, bg=C["bg"])
        bottom.pack(fill="x", pady=(18, 0))
        tk.Label(bottom, text="⏸ The clock is paused while you read.",
                 fg=C["muted"], bg=C["bg"], font=F["small"]).pack(
            side="left")
        flat_button(bottom, "Back to the case ▸", self.close,
                    font=F["button"]).pack(side="right")
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda _e: self.close())

    def close(self):
        """Close the window and let the clock run again."""
        self.app.rules_closed()
        self.destroy()


class DossierWindow(tk.Toplevel):
    """A suspect's file: big mugshot, details and their statement."""

    def __init__(self, app, index, suspect):
        super().__init__(app)
        self.title(f"Dossier · {suspect.name}")
        self.configure(bg=C["paper"], padx=22, pady=18)
        self.transient(app)
        self.app = app
        self.suspect = suspect
        statement = next((s.text for s in app.case.statements
                          if s.suspect == suspect.id), "")
        photo = tk.Canvas(self, width=170, height=200, bg=C["paper"],
                          highlightthickness=0)
        app.portraits.draw(photo, 0, 0, 170, 200, index, suspect)
        photo.grid(row=0, column=0, rowspan=2, sticky="n")
        info = tk.Frame(self, bg=C["paper"], padx=18)
        info.grid(row=0, column=1, sticky="nw")
        tk.Label(info, text="PORT VARENNE POLICE · CONFIDENTIAL",
                 fg=C["tag"], bg=C["paper"], font=F["tiny"]).pack(anchor="w")
        tk.Label(info, text=suspect.name, fg=C["ink"], bg=C["paper"],
                 font=F["type_big"]).pack(anchor="w")
        for line in (f"Occupation: {suspect.job}",
                     f"Link to victim: {suspect.relation}",
                     f"Pronoun: {suspect.pronoun}",
                     f"Phone: {suspect.phone or 'unknown'}",
                     f"Card ending: {suspect.card_ending or 'unknown'}"):
            tk.Label(info, text=line, fg=C["ink"], bg=C["paper"],
                     font=F["type"]).pack(anchor="w")
        tk.Label(info, text="STATEMENT", fg=C["tag"], bg=C["paper"],
                 font=F["small_bold"]).pack(anchor="w", pady=(12, 0))
        said = tk.Label(info, fg=C["ink"], bg=C["paper"],
                        font=(F["type"][0], 14, "italic"), wraplength=360,
                        justify="left")
        said.pack(anchor="w")
        typewrite(said, f"“{statement}”", delay=25)
        room = tk.Frame(info, bg=C["paper"])
        room.pack(anchor="w", fill="x", pady=(14, 0))
        tk.Label(room, text="INTERROGATION ROOM", fg=C["tag"], bg=C["paper"],
                 font=F["small_bold"]).grid(row=0, column=0, columnspan=4,
                                            sticky="w")
        for row, items in ((1, app.case.weapons), (2, app.case.places)):
            for col, item in enumerate(items):
                flat_button(room, shorten(item.name, 16) + "?",
                            lambda i=item: self._ask(i), C["ink"],
                            font=F["tiny"]).grid(row=row, column=col,
                                                 padx=2, pady=2, sticky="we")
        self.answers = tk.Label(room, fg=C["ink"], bg=C["paper"],
                                font=F["type"], justify="left",
                                wraplength=420)
        self.answers.grid(row=3, column=0, columnspan=4, sticky="w",
                          pady=(6, 0))
        self._show()
        flat_button(self, "Close", self.destroy, C["ink"]).grid(
            row=1, column=1, sticky="se", pady=(10, 0))

    def _ask(self, item):
        try:
            self.app.game.ask(self.suspect.id, item.id)
        except GameError as err:
            self._show(str(err))
            return
        self._show()
        self.app._after_action()

    def _show(self, message=""):
        game, case = self.app.game, self.app.case
        lines = []
        for q in game.state.questions:
            if q["suspect"] == self.suspect.id:
                verb = "Did you have" if q["item"].startswith("W") else "Were you at"
                lines.append(f"{verb} the {case.name_of(q['item'])}?  "
                             f"“{'Yes.' if q['answer'] else 'No.'}”")
        price = format_penalty(case.settings.seconds_per_question)
        lines.append(message or f"{game.questions_left} question(s) left, "
                                f"{price} each.")
        self.answers.configure(text="\n".join(lines))


class GangWindow(tk.Toplevel):
    """Shown when the gang hits back."""

    def __init__(self, app, reaction):
        super().__init__(app)
        self.reaction = reaction
        self.title("The gang")
        self.configure(bg="#120606", padx=34, pady=26)
        self.transient(app)
        tk.Label(self, text="THE GANG REACTS", fg=C["red"], bg="#120606",
                 font=F["small_bold"]).pack()
        tk.Label(self, text=reaction.title, fg="white", bg="#120606",
                 font=F["type_big"]).pack(pady=(6, 10))
        body = tk.Label(self, fg="#d9d2c3", bg="#120606", font=F["type"],
                        wraplength=400, justify="center", height=4)
        body.pack()
        typewrite(body, reaction.text, delay=20)
        flat_button(self, "Keep going", self.destroy, C["red"]).pack(
            pady=(10, 0))


class CaseMap(tk.Frame):
    """Full-window level select: ten case files, opened one by one."""

    def __init__(self, app):
        super().__init__(app, bg=C["bg"])
        col = tk.Frame(self, bg=C["bg"])
        col.place(relx=0.5, rely=0.5, anchor="center")
        tk.Label(col, text="THE PORT VARENNE FILES", fg="white", bg=C["bg"],
                 font=F["type_head"]).pack()
        solved = campaign.load_solved(PROGRESS)
        tk.Label(col, text=f"{len(solved)} of {campaign.LEVEL_COUNT} cases closed",
                 fg=C["muted"], bg=C["bg"], font=F["body"]).pack(pady=(4, 20))
        grid = tk.Frame(col, bg=C["bg"])
        grid.pack()
        for n in range(1, campaign.LEVEL_COUNT + 1):
            case = load_case(campaign.level_path(LEVELS, n))
            is_open = campaign.is_open(n, solved)
            card = tk.Canvas(grid, width=190, height=170, bg=C["bg"],
                             highlightthickness=0,
                             cursor="hand2" if is_open else "")
            card.grid(row=(n - 1) // 5, column=(n - 1) % 5, padx=8, pady=8)
            fill = C["paper"] if is_open else C["panel"]
            ink = C["ink"] if is_open else C["muted"]
            card.create_rectangle(2, 2, 188, 168, fill=fill, outline=C["line"])
            card.create_text(16, 16, anchor="nw", text=f"CASE {n:02d}",
                             fill=C["tag"] if is_open else C["muted"],
                             font=F["small_bold"])
            card.create_text(16, 46, anchor="nw", width=160, fill=ink,
                             text=case.title if is_open else "Classified",
                             font=F["type"])
            status = ("CLOSED" if n in solved else
                      "OPEN ▸" if is_open else f"Solve case {n - 1} first")
            card.create_text(16, 150, anchor="sw", text=status,
                             fill="#2f7d52" if n in solved else ink,
                             font=F["small_bold"])
            if is_open:
                card.bind("<Button-1>",
                          lambda _e, k=n: app.go_to(("level", k)))
        row = tk.Frame(col, bg=C["bg"])
        row.pack(pady=(20, 0))
        flat_button(row, "Play a random case", app.new_random_case,
                    C["amber"], font=F["button"]).pack(side="left")
        flat_button(row, "Back", app.close_case_map, C["muted"],
                    font=F["button"]).pack(side="left", padx=10)


class WarrantWindow(tk.Toplevel):
    """The judge asks one question before granting a search warrant."""

    def __init__(self, app, clue):
        super().__init__(app)
        self.title("Search warrant")
        self.configure(bg=C["paper"], padx=26, pady=20)
        self.transient(app)
        tk.Label(self, text="APPLICATION FOR A WARRANT", fg=C["tag"],
                 bg=C["paper"], font=F["small_bold"]).pack()
        tk.Label(self, text=f"The judge asks: where was "
                 f"{app.case.name_of(clue.warrant)} that night?",
                 fg=C["ink"], bg=C["paper"], font=F["type"],
                 wraplength=360).pack(pady=(8, 4))
        penalty = format_penalty(app.case.settings.seconds_per_failed_warrant)
        tk.Label(self, text=f"A wrong answer costs {penalty}.", fg=C["tag"],
                 bg=C["paper"], font=F["tiny"]).pack(pady=(0, 10))
        for place in app.case.places:
            flat_button(self, place.name,
                        lambda p=place.id: self._answer(app, clue.id, p),
                        C["ink"]).pack(fill="x", pady=3)
        flat_button(self, "Not yet", self.destroy, C["tag"]).pack(pady=(10, 0))

    def _answer(self, app, clue_id, place_id):
        self.destroy()
        app.unlock(clue_id, place_id)


def build_rules(col, case, wrap):
    """Fill ``col`` with the how-to-play steps. Used by the intro and by
    the Rules window, so both always say the same thing."""
    settings = case.settings
    unlock = format_penalty(settings.seconds_per_unlock)
    wrong = format_penalty(settings.seconds_per_wrong)
    tk.Label(col, text="HOW TO SOLVE A CASE", fg="white", bg=C["bg"],
             font=F["type_head"]).pack(pady=(0, 16))
    steps = (
        ("Read the evidence", "Clues are cards. Click one to turn it "
         "over and read it, click again to turn it back."),
        ("Do police work", f"Locked leads cost 1 action and {unlock} "
         f"of your time. You have {settings.actions} actions."),
        ("Fill the deduction grid", "Click a cell to mark ✗ (not "
         "possible) or ✓ (a match). Each row and column has one ✓."),
        ("Question the suspects", "Click a suspect to open their file. "
         f"You can ask {settings.questions} yes/no questions in total, "
         f"{format_penalty(settings.seconds_per_question)} each. The "
         "innocent tell the truth; the killer lies."),
        ("Get a warrant", "Some leads need a judge's approval: prove you "
         "know where a suspect was. A wrong answer costs "
         f"{format_penalty(settings.seconds_per_failed_warrant)}."),
        ("Watch the heat", "Unlocking leads, asking questions and wrong "
         "moves attract the gang. When the heat bar fills, they hit back."),
        ("Make your accusation", "Name who, with what and where before "
         f"the clock hits 00:00:00. A wrong guess costs {wrong}; after "
         f"{settings.chances} wrong guesses the killer escapes."),
        ("Ask your partner", "Stuck? Your partner can give hints, but "
         "each one costs time: "
         f"{format_penalty(settings.seconds_per_hint)} for the first, then "
         "more each time."),
    )
    for number, (title, text) in enumerate(steps, start=1):
        row = tk.Frame(col, bg=C["bg"])
        row.pack(fill="x", pady=6)
        badge = tk.Canvas(row, width=40, height=40, bg=C["bg"],
                          highlightthickness=0)
        badge.create_oval(2, 2, 38, 38, fill=C["teal"], outline="")
        badge.create_text(20, 20, text=str(number), fill=C["bg"],
                          font=F["bold"])
        badge.pack(side="left", anchor="n")
        text_box = tk.Frame(row, bg=C["bg"], padx=14)
        text_box.pack(side="left", fill="x")
        tk.Label(text_box, text=title, fg=C["text"], bg=C["bg"],
                 font=F["bold"], anchor="w").pack(fill="x")
        tk.Label(text_box, text=text, fg=C["muted"], bg=C["bg"],
                 font=F["body"], wraplength=wrap - 80,
                 justify="left", anchor="w").pack(fill="x")
    tk.Label(col, text="The golden rule: " + case.rules,
             fg=C["amber"], bg=C["bg"], font=F["body"],
             wraplength=wrap, justify="left").pack(
        fill="x", pady=(14, 0))


# ----------------------------------------------------------------------
# Intro: title, story, suspects, how to play, ready
# ----------------------------------------------------------------------

class IntroFlow(tk.Frame):
    """The screens shown before the investigation starts.

    Pages: title -> story -> meet the suspects -> how to play -> ready.
    Arrow keys or Enter move between pages. The clock only starts when
    the player presses "Start investigation".
    """

    @property
    def WRAP(self):
        """Text width for the intro pages: up to 760 px, narrower when the
        window is small."""
        width = min(self.app.winfo_width(), self.winfo_width() + 40)
        if width < 300:          # window not drawn yet
            width = self.app.winfo_width()
        if width < 300:
            return 760
        return max(420, min(760, width - 140))

    def _on_resize(self, _event):
        """Redraw the page when the window width changes a lot."""
        if abs(self.WRAP - getattr(self, "wrap_used", self.WRAP)) < 40:
            return
        if getattr(self, "resize_job", None):
            self.after_cancel(self.resize_job)
        self.resize_job = self.after(250, lambda: self.show(self.page))

    def __init__(self, app, continuing=False):
        super().__init__(app, bg=C["bg"])
        self.app = app
        self.case = app.case
        self.continuing = continuing
        self.pages = [self._title, self._story, self._suspects, self._rules,
                      self._ready]
        self.page = 0
        self.body = tk.Frame(self, bg=C["bg"])
        self.body.pack(fill="both", expand=True)
        self.nav = tk.Frame(self, bg=C["bg"], padx=30, pady=16)
        self.nav.pack(fill="x", side="bottom")
        app.bind("<Right>", lambda _e: self.next())
        app.bind("<Return>", lambda _e: self.next())
        app.bind("<Left>", lambda _e: self.back())
        self.bind("<Configure>", self._on_resize)
        self.show(0)

    # ----- navigation ---------------------------------------------------

    def show(self, index):
        """Display page number ``index``."""
        self.page = index
        for child in self.body.winfo_children():
            child.destroy()
        self.wrap_used = self.WRAP
        scroller = ScrollFrame(self.body, C["bg"], centre=True)
        scroller.pack(fill="both", expand=True)
        column = tk.Frame(scroller.inner, bg=C["bg"])
        column.pack(expand=True, pady=24, padx=20)
        self.pages[index](column)
        self._draw_nav()

    def next(self):
        """Go to the next page, or start the game after the last one."""
        if self.page < len(self.pages) - 1:
            self.show(self.page + 1)
        else:
            self.app.start_game()

    def back(self):
        """Go to the previous page."""
        if self.page > 0:
            self.show(self.page - 1)

    def close(self):
        """Remove the intro and its key bindings."""
        for key in ("<Right>", "<Return>", "<Left>"):
            self.app.unbind(key)
        self.destroy()

    def _draw_nav(self):
        for child in self.nav.winfo_children():
            child.destroy()
        if self.page == 0:
            return
        flat_button(self.nav, "◂ Back", self.back, C["muted"],
                    font=F["body"]).pack(side="left")
        dots = tk.Frame(self.nav, bg=C["bg"])
        dots.pack(side="left", expand=True)
        for i in range(1, len(self.pages)):
            tk.Label(dots, text="●" if i == self.page else "○",
                     fg=C["teal"] if i == self.page else C["muted"],
                     bg=C["bg"], font=F["body"]).pack(side="left", padx=4)
        if self.page < len(self.pages) - 1:
            flat_button(self.nav, "Next ▸", self.next,
                        font=F["button"]).pack(side="right")
            flat_button(self.nav, "Skip intro", self.app.start_game,
                        C["muted"], font=F["small"]).pack(side="right",
                                                         padx=12)

    @staticmethod
    def _big_button(parent, text, command, color):
        return flat_button(parent, text, command, color, font=F["button"])

    # ----- pages ----------------------------------------------------------

    def _title(self, col):
        tk.Label(col, text="PORT VARENNE POLICE · HOMICIDE DIVISION",
                 fg=C["muted"], bg=C["bg"], font=F["small_bold"]).pack()
        tk.Label(col, text="SHADOW LEDGER", fg="white", bg=C["bg"],
                 font=F["huge"]).pack(pady=(10, 0))
        tagline = tk.Label(col, fg=C["amber"], bg=C["bg"],
                           font=(F["type"][0], 16, "italic"))
        tagline.pack(pady=(4, 18))
        typewrite(tagline, "Port Varenne never sleeps. "
                           "Neither do its secrets.", delay=30)
        tk.Frame(col, bg=C["red"], height=2, width=360).pack(pady=(0, 24))
        file_card = tk.Frame(col, bg=C["paper"], padx=34, pady=18)
        file_card.pack()
        tk.Label(file_card, text=case_label(self.case).upper(),
                 fg=C["tag"], bg=C["paper"], font=F["small_bold"]).pack()
        tk.Label(file_card, text=self.case.title, fg=C["ink"],
                 bg=C["paper"], font=F["type_head"]).pack()
        tk.Label(file_card, text=f"Victim: {self.case.victim.name}",
                 fg="#5f5e5a", bg=C["paper"], font=F["card"]).pack()
        buttons = tk.Frame(col, bg=C["bg"])
        buttons.pack(pady=(28, 0))
        if self.continuing:
            self._big_button(buttons, "Continue investigation ▸",
                             self.app.start_game, C["teal"]).pack(
                side="left", padx=8)
            self._big_button(buttons, "Read the briefing again", self.next,
                             C["muted"]).pack(side="left", padx=8)
        else:
            self._big_button(buttons, "Open the case file ▸", self.next,
                             C["teal"]).pack()
        tk.Label(col, text="Tip: use the arrow keys or Enter to move on",
                 fg=C["muted"], bg=C["bg"], font=F["tiny"]).pack(
            pady=(18, 0))

    def _story(self, col):
        headline = (self.case.headlines[0] if self.case.headlines
                    else f"{self.case.victim.name} found dead")
        tk.Label(col, text="PORT VARENNE EVENING POST · LATE EDITION",
                 fg=C["muted"], bg=C["bg"], font=F["small_bold"]).pack()
        tk.Label(col, text=headline.upper(), fg="white", bg=C["bg"],
                 font=F["type_head"], wraplength=self.WRAP,
                 justify="center").pack(pady=(6, 18))
        paper = tk.Frame(col, bg=C["paper"], padx=28, pady=20)
        paper.pack()
        story = tk.Label(paper, fg=C["ink"], bg=C["paper"],
                         font=(F["type"][0], 15), wraplength=self.WRAP - 60,
                         justify="left", anchor="nw",
                         height=len(self.case.intro) // 60 + 2)
        story.pack(fill="x")
        typewrite(story, self.case.intro, delay=18)
        victim = self.case.victim
        facts = tk.Frame(col, bg=C["bg"])
        facts.pack(pady=(18, 0))
        for label, value in (("VICTIM", victim.name),
                             ("AGE", str(victim.age)),
                             ("JOB", victim.job),
                             ("FOUND AT", victim.found_at),
                             ("CAUSE OF DEATH", victim.cause_of_death)):
            if value in ("", "0", None):
                continue        # unknown facts are left out, not shown as 0
            box = tk.Frame(facts, bg=C["card"], padx=14, pady=8)
            per_row = 5 if self.WRAP >= 600 else 3
            box.grid(row=len(facts.grid_slaves()) // per_row,
                     column=len(facts.grid_slaves()) % per_row,
                     padx=5, pady=4, sticky="n")
            tk.Label(box, text=label, fg=C["muted"], bg=C["card"],
                     font=F["tiny"]).pack(anchor="w")
            tk.Label(box, text=value, fg=C["text"], bg=C["card"],
                     font=F["small_bold"], wraplength=170,
                     justify="left").pack(anchor="w")

    def _suspects(self, col):
        tk.Label(col, text="MEET THE SUSPECTS", fg="white", bg=C["bg"],
                 font=F["type_head"]).pack()
        tk.Label(col, text=f"{len(self.case.suspects)} people were out that "
                           "night. Click a card to read their file.",
                 fg=C["muted"], bg=C["bg"], font=F["body"]).pack(
            pady=(4, 20))
        row = tk.Frame(col, bg=C["bg"])
        row.pack()
        statements = {s.suspect: s.text for s in self.case.statements}
        for index, suspect in enumerate(self.case.suspects):
            per_row = 4 if self.WRAP >= 740 else 2
            SuspectCard(row, self.app, index, suspect,
                        statements.get(suspect.id, "")).grid(
                row=index // per_row, column=index % per_row, padx=10,
                pady=8)
        if self.case.statement_rule:
            tk.Label(col, text=self.case.statement_rule, fg=C["amber"],
                     bg=C["bg"], font=F["bold"]).pack(pady=(22, 0))

    def _rules(self, col):
        build_rules(col, self.case, self.WRAP)

    def _ready(self, col):
        tk.Label(col, text="YOUR CLOCK STARTS NOW", fg=C["muted"],
                 bg=C["bg"], font=F["small_bold"]).pack()
        tk.Label(col, text=format_clock(self.app.game.seconds_left),
                 fg=C["amber"], bg=C["bg"], font=F["big_clock"]).pack(
            pady=(6, 10))
        tk.Label(col, text="The night ferry leaves at dawn. If the killer "
                           "is on it, the case goes cold.",
                 fg=C["text"], bg=C["bg"], font=(F["type"][0], 15),
                 wraplength=self.WRAP).pack()
        tk.Label(col, text="Hints from your partner cost time. "
                           "Good luck, detective.",
                 fg=C["muted"], bg=C["bg"], font=F["body"],
                 wraplength=self.WRAP).pack(pady=(8, 28))
        self._big_button(col, "START INVESTIGATION ▸", self.app.start_game,
                         C["red"]).pack(ipadx=20, ipady=6)


class EndScreen(tk.Frame):
    """Full-window ending: an arrest with the killer's photo, or a cold
    case with an unknown silhouette. Replaces the investigation screen."""

    BG = "#07090e"

    def __init__(self, app):
        super().__init__(app, bg=self.BG)
        self.app = app
        game, case = app.game, app.case
        self.won = game.state.status == WON
        width = app.winfo_width() if app.winfo_width() > 300 else 1400
        narrow = width < 1000                 # photo goes above the text
        self.WRAP = max(360, min(560, width - 120 if narrow else width - 470))
        scroller = ScrollFrame(self, self.BG, centre=True)
        scroller.pack(fill="both", expand=True)
        col = tk.Frame(scroller.inner, bg=self.BG)
        col.pack(expand=True, pady=24)

        photo = tk.Canvas(col, width=300, height=400, bg=self.BG,
                          highlightthickness=0)
        if narrow:
            photo.grid(row=0, column=0, pady=(0, 16))
        else:
            photo.grid(row=0, column=0, sticky="n", padx=(0, 44))
        if self.won:
            killer = case.suspect(case.solution.killer)
            index = case.suspects.index(killer)
            app.portraits.draw(photo, 20, 16, 260, 330, index, killer)
            photo.create_text(150, 370, text=killer.name.upper(),
                              fill="white", font=F["bold"])
            photo.create_text(150, 190, text="ARRESTED", angle=16,
                              fill="#c0281f",
                              font=(F["type_big"][0], 38, "bold"))
        else:
            self._draw_unknown(photo, 20, 16, 260, 330)
            photo.create_text(150, 370, text="IDENTITY UNKNOWN",
                              fill=C["muted"], font=F["bold"])
            photo.create_text(150, 190, text="ESCAPED", angle=16,
                              fill="#c0281f",
                              font=(F["type_big"][0], 40, "bold"))

        right = tk.Frame(col, bg=self.BG)
        if narrow:
            right.grid(row=1, column=0, sticky="n")
        else:
            right.grid(row=0, column=1, sticky="nw")
        self.stamp = tk.Canvas(right, width=self.WRAP, height=110,
                               bg=self.BG, highlightthickness=0)
        self.stamp.pack(anchor="w")
        self.stamp_id = self.stamp.create_text(
            self.WRAP / 2 - 30, 58,
            text="CASE CLOSED" if self.won else "COLD CASE", angle=5,
            fill="#3fa36b" if self.won else "#d1352b",
            font=(F["type_big"][0], 90, "bold"))
        self.after(60, self._thump, 90)

        tk.Label(right, text="PORT VARENNE EVENING POST · BREAKING",
                 fg=C["muted"], bg=self.BG, font=F["tiny"]).pack(anchor="w")
        if self.won:
            weapon = case.weapon(case.solution.weapon).name
            place = case.place(case.solution.place).name
            headline = (f"{killer.name} arrested for the murder of "
                        f"{case.victim.name}")
        else:
            headline = f"{case.victim.name}'s killer still at large"
        tk.Label(right, text=headline.upper(), fg="white", bg=self.BG,
                 font=(F["type"][0], 20, "bold"), wraplength=self.WRAP,
                 justify="left").pack(anchor="w", pady=(2, 12))

        if self.won:
            chips = tk.Frame(right, bg=self.BG)
            chips.pack(anchor="w", pady=(0, 12))
            for label, value in (("WHO", killer.name), ("WITH", weapon),
                                 ("WHERE", place)):
                self._chip(chips, label, value, "#1d3a35", C["teal"])
            story = " ".join(filter(None, (case.endings.get("win"),
                                           case.endings.get("explanation"))))
        elif game.state.lost_reason == "time":
            story = case.endings.get("lose_time", "Time ran out.")
        else:
            story = case.endings.get("lose", "You ran out of accusations.")
        text = tk.Label(right, fg="#d9d2c3", bg=self.BG, font=F["type"],
                        wraplength=self.WRAP, justify="left", anchor="w")
        text.pack(anchor="w", fill="x")
        typewrite(text, story, delay=10)

        summary = tk.Frame(right, bg=self.BG)
        summary.pack(anchor="w", pady=(16, 0))
        found = f"{len(game.visible_clues())} of {len(case.clues)}"
        for label, value in (("TIME LEFT", format_clock(game.seconds_left)),
                             ("WRONG ACCUSATIONS",
                              str(game.state.wrong_accusations)),
                             ("HINTS USED", str(game.state.hints_used)),
                             ("CLUES FOUND", found)):
            self._chip(summary, label, value, C["card"], C["text"])

        if self.won and case.endings.get("cliffhanger"):
            tk.Label(right, text=case.endings["cliffhanger"],
                     fg=C["amber"], bg=self.BG,
                     font=(F["type"][0], 13, "italic"), wraplength=self.WRAP,
                     justify="left").pack(anchor="w", pady=(16, 0))
            if case.endings.get("next_level"):
                tk.Label(right, text="NEXT · " + case.endings["next_level"],
                         fg=C["muted"], bg=self.BG,
                         font=F["small_bold"]).pack(anchor="w", pady=(6, 0))

        buttons = tk.Frame(right, bg=self.BG)
        buttons.pack(anchor="w", pady=(22, 0))
        flat_button(buttons, "Play again" if self.won else "Try again ▸",
                    app.play_again, C["teal"], font=F["button"]).pack(
            side="left")
        if self.won and case.level < campaign.LEVEL_COUNT:
            flat_button(buttons, "Next case ▸",
                        lambda: app.go_to(("level", case.level + 1)),
                        C["amber"], font=F["button"]).pack(side="left", padx=(10, 0))
        flat_button(buttons, "Case map", app.open_case_map, C["muted"],
                    font=F["button"]).pack(side="left", padx=(10, 0))
        flat_button(buttons, "Back to title", app.back_to_title, C["muted"],
                    font=F["button"]).pack(side="left", padx=10)
        flat_button(buttons, "Quit", app.save_and_quit, C["muted"],
                    font=F["button"]).pack(side="left")

    def _thump(self, size):
        """Shrink the big stamp quickly, like a rubber stamp hitting paper."""
        try:
            self.stamp.itemconfigure(
                self.stamp_id, font=(F["type_big"][0], size, "bold"))
        except tk.TclError:
            return
        if size > 46:
            self.after(25, self._thump, size - 8)

    def _chip(self, parent, label, value, bg, fg):
        box = tk.Frame(parent, bg=bg, padx=12, pady=6)
        box.pack(side="left", padx=(0, 8))
        tk.Label(box, text=label, fg=C["muted"], bg=bg,
                 font=F["tiny"]).pack(anchor="w")
        tk.Label(box, text=value, fg=fg, bg=bg, font=F["bold"]).pack(
            anchor="w")

    @staticmethod
    def _draw_unknown(canvas, x, y, w, h):
        """A dark 'unknown suspect' silhouette with a question mark."""
        canvas.create_rectangle(x - 6, y - 6, x + w + 6, y + h + 6,
                                fill="#f4f1ea", outline="")
        canvas.create_rectangle(x, y, x + w, y + h, fill="#1c2433",
                                outline="")
        step = max(8, h // 10)
        for line_y in range(int(y + step), int(y + h), step):
            canvas.create_line(x, line_y, x + w * 0.1, line_y,
                               fill="#3a465c")
        cx = x + w / 2
        canvas.create_oval(cx - w * 0.42, y + h * 0.66, cx + w * 0.42,
                           y + h * 1.25, fill="#0b0f17", outline="")
        canvas.create_rectangle(x - 6, y + h, x + w + 6, y + h + 6,
                                fill="#f4f1ea", outline="")
        canvas.create_rectangle(x - 6, y + h + 6, x + w + 6, y + h * 1.3,
                                fill=EndScreen.BG, outline="")
        canvas.create_oval(cx - w * 0.2, y + h * 0.18, cx + w * 0.2,
                           y + h * 0.62, fill="#0b0f17", outline="")
        canvas.create_text(cx, y + h * 0.4, text="?", fill="#e6e9ef",
                           font=(F["title"][0], 64, "bold"))


# ----------------------------------------------------------------------
# Main window
# ----------------------------------------------------------------------

class ShadowLedgerApp(tk.Tk):
    """The main window. Owns the game and connects panels to it."""

    def __init__(self, case, save_path, state=None):
        super().__init__()
        setup_fonts(self)
        self.case = case
        self.save_path = save_path
        self.game = Game(case, state)
        self.portraits = Portraits(self)
        self.paused = False
        self.ticks = 0
        self.board = None
        self.board_positions = {}
        self.board_links = []
        self.face_up = set()
        self.confirming = None
        self.rules_window = None
        self.paused_by_rules = False
        self.end_screen = None
        self.tick_job = None
        self.newest = None
        self.started = False
        self.next_target = None
        self.case_map = None
        self.paused_by_map = False
        self.seen_reactions = {r.threshold for r in self.game.gang_reactions}

        self.title(f"Shadow Ledger · {case_label(case)}: {case.title}")
        width = min(1480, self.winfo_screenwidth() - 40)
        height = min(900, self.winfo_screenheight() - 90)
        self.geometry(f"{width}x{height}+20+20")
        self.minsize(1100, 680)
        self.configure(bg=C["bg"])
        self.protocol("WM_DELETE_WINDOW", self.save_and_quit)
        self._style()
        self.bind_all("<MouseWheel>", self._wheel)
        self.bind_all("<Button-4>", lambda e: self._wheel(e, -1))
        self.bind_all("<Button-5>", lambda e: self._wheel(e, 1))
        self.intro = IntroFlow(self, continuing=self._has_progress())
        self.intro.pack(fill="both", expand=True)

    def go_to(self, target):
        """Close this case and open another: ("level", n) or ("seed", n)."""
        self.next_target = target
        self._stop_ticking()
        self.save_and_quit()

    def new_random_case(self):
        """Close this case and open a freshly generated one."""
        self.go_to(("seed", random.randint(1000, 99999)))

    def open_case_map(self):
        """Cover the window with the level select; the clock pauses."""
        if self.case_map is not None:
            return
        self.paused_by_map = (self.started and not self.paused
                              and not self.game.is_over
                              and self.end_screen is None)
        if self.paused_by_map:
            self.toggle_pause()
        self.case_map = CaseMap(self)
        self.case_map.place(x=0, y=0, relwidth=1, relheight=1)

    def close_case_map(self):
        """Return to the case underneath the level select."""
        self.case_map.destroy()
        self.case_map = None
        if self.paused_by_map and self.paused:
            self.toggle_pause()
        self.paused_by_map = False

    def _check_gang(self):
        """Show a popup for any reaction the player has not seen yet."""
        for reaction in self.game.gang_reactions:
            if reaction.threshold not in self.seen_reactions:
                self.seen_reactions.add(reaction.threshold)
                self.ticker.add(reaction.title)
                GangWindow(self, reaction)

    def destroy(self):
        """Cancel pending animations first, so none fires on a dead window."""
        try:
            for job in self.tk.splitlist(self.tk.call("after", "info")):
                self.tk.call("after", "cancel", job)
        except tk.TclError:
            pass
        super().destroy()

    def _has_progress(self):
        """True if the save shows the player already started this case."""
        state = self.game.state
        return bool(state.unlocked or state.elapsed or state.hints_used
                    or state.questions or state.failed_warrants
                    or state.wrong_accusations or state.status != "playing")

    def start_game(self):
        """Leave the intro and open the investigation screen; the clock
        starts now."""
        if self.started:
            return
        self.started = True
        self.intro.close()
        self.intro = None
        self._build()
        self.refresh()
        self._update_clock()
        if self.game.is_over:
            self.after(300, self.show_ending)
        self._schedule_tick()

    # ----- layout -----------------------------------------------------

    def _style(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Dark.TCheckbutton", background=C["panel"],
                        foreground=C["muted"], font=F["tiny"])
        style.map("Dark.TCheckbutton", background=[("active", C["panel"])])
        style.configure("Vertical.TScrollbar", background=C["card"],
                        troughcolor=C["panel"], bordercolor=C["panel"],
                        lightcolor=C["card"], darkcolor=C["card"],
                        arrowcolor=C["muted"])

    def _build(self):
        self.status = StatusBar(self, self)
        self.status.pack(fill="x")
        self.ticker = NewsTicker(self)
        self.ticker.pack(fill="x", side="bottom")
        self.ticker.set_headlines(self.case.headlines or [
            f"{self.case.victim.name} found dead in Port Varenne"])

        body = self.body = tk.Frame(self, bg=C["bg"], padx=10)
        body.pack(fill="both", expand=True, pady=(0, 8))
        body.columnconfigure(0, minsize=290)
        body.columnconfigure(1, weight=1, minsize=330)
        body.columnconfigure(2, minsize=450)
        body.rowconfigure(0, weight=1)

        CasePanel(body, self).grid(row=0, column=0, sticky="nsew",
                                   padx=(0, 8))
        self.evidence = EvidencePanel(body, self)
        self.evidence.grid(row=0, column=1, sticky="nsew")
        right = ScrollFrame(body, C["bg"], fit_content=True)
        right.grid(row=0, column=2, sticky="nsew", padx=(8, 0))
        self.grid_panel = GridPanel(right.inner, self)
        self.grid_panel.pack(fill="x")
        self.actions = ActionPanel(right.inner, self)
        self.actions.pack(fill="x", pady=(6, 0))

    def refresh(self, new_clue_id=None):
        """Redraw every panel from the current game state."""
        self.status.refresh(self.game)
        self.evidence.refresh(self.game, new_clue_id)
        self.grid_panel.refresh(self.game)
        self.actions.refresh(self.game)
        if self.board is not None:
            self.board.refresh(self.game)

    # ----- the live clock ---------------------------------------------

    def _schedule_tick(self):
        if self.tick_job is None:
            self.tick_job = self.after(1000, self._tick)

    def _stop_ticking(self):
        if self.tick_job is not None:
            self.after_cancel(self.tick_job)
            self.tick_job = None

    def _tick(self):
        """Called every second: advance the countdown."""
        self.tick_job = None
        if self.end_screen is not None:
            return
        if not self.paused and not self.game.is_over:
            self.game.tick(1)
            self.ticks += 1
            if self.game.is_over:
                self._save()
                self.refresh()
                self.show_ending()
                return
            if self.ticks % 10 == 0:
                self._save()
        self._update_clock()
        self._schedule_tick()

    def _update_clock(self):
        seconds = self.game.seconds_left
        if self.paused:
            self.status.set_clock("PAUSED", C["muted"])
            return
        color = C["amber"]
        if seconds <= 120:
            color = C["red"]
        if seconds <= 60 and seconds % 2 and not self.game.is_over:
            color = "white"
        self.status.set_clock(format_clock(seconds), color)

    def toggle_pause(self):
        """Stop or restart the clock."""
        if self.game.is_over:
            return
        self.paused = not self.paused
        self.status.pause_btn.configure(
            text="Resume" if self.paused else "Pause")
        self._update_clock()

    # ----- actions (each one calls the engine, then saves) ------------

    def evidence_clicked(self, card):
        """Flip a readable card; a locked card asks for confirmation first,
        then is unlocked on the second click."""
        clue = card.clue
        if not card.is_locked:
            self.confirming = None
            if clue.id in self.face_up:
                self.face_up.discard(clue.id)
            else:
                self.face_up.add(clue.id)
            card.flip()
            return
        if self.confirming != clue.id:
            previous = self.confirming
            self.confirming = clue.id
            self.evidence.redraw_card(previous)
            card.redraw()
            return
        self.confirming = None
        self.unlock(clue.id)

    def unlock(self, clue_id, place_id=None):
        """Spend actions and time on a locked clue."""
        clue = self.case.clue(clue_id)
        if clue.warrant and place_id is None and not self.game.is_over:
            self.evidence.redraw_card(clue_id)
            WarrantWindow(self, clue)
            return
        try:
            clue = self.game.unlock(clue_id, place_id)
        except WarrantDenied as err:
            penalty = format_penalty(self.case.settings.seconds_per_failed_warrant)
            self.actions.show_message(f"{err} (−{penalty})", C["red"])
            self._after_action()
            return
        except GameError as err:
            self.actions.show_message(str(err), C["amber"])
            return
        penalty = format_penalty(self.case.settings.seconds_per_unlock)
        self.actions.show_message(f"New evidence: {clue.label} (−{penalty})",
                                  C["teal"])
        self.newest = clue_id
        self.face_up.add(clue_id)
        self.ticker.add(f"Detective on the case: {clue.unlock_label.lower()}")
        self._after_action(new_clue_id=clue_id)

    def cycle_cell(self, key, row, col, auto_cross):
        """Move one grid cell to its next value."""
        value = (self.game.grid.get(key, row, col) + 1) % 3
        try:
            self.game.mark(key, row, col, value, auto_cross)
        except GameError as err:
            self.actions.show_message(str(err), C["amber"])
            return
        self._save()
        self.grid_panel.refresh(self.game)

    def clear_grid(self):
        """Empty the whole grid."""
        self.game.grid.clear()
        self._save()
        self.grid_panel.refresh(self.game)

    def hint(self):
        """Reveal the next hint. Each hint costs time, more every time."""
        game = self.game
        cost = format_penalty(game.next_hint_cost)
        try:
            game.next_hint()
        except GameError as err:
            self.actions.show_message(str(err), C["amber"])
            return
        self.actions.show_message(f"Hint {game.state.hints_used} cost you "
                                  f"{cost}.", C["amber"])
        self._after_action()

    def accuse(self):
        """Judge the accusation chosen in the dropdowns."""
        ids = self.actions.selected_ids()
        if ids is None:
            self.actions.show_message("Choose a suspect, a weapon and a "
                                      "place first.", C["amber"])
            return
        try:
            result = self.game.accuse(*ids)
        except GameError as err:
            self.actions.show_message(str(err), C["amber"])
            return
        if not self.game.is_over:
            penalty = format_penalty(self.case.settings.seconds_per_wrong)
            self.actions.show_message(
                f"Wrong (−{penalty}). {result.matches} of your 3 choices fit "
                f"the evidence. {self.game.chances_left} chance(s) left.",
                C["red"])
            self.ticker.add("Police make an arrest… suspect released "
                            "hours later")
        self._after_action()

    def _after_action(self, new_clue_id=None):
        self._save()
        self.refresh(new_clue_id)
        self._update_clock()
        if self.game.is_over:
            self.show_ending()
        else:
            self._check_gang()

    def restart(self):
        """Start the level again from scratch."""
        self._reset_game()
        self.status.pause_btn.configure(text="Pause")
        self.actions.reset()
        self.ticker.set_headlines(self.case.headlines)
        self.refresh()
        self._update_clock()

    def save_and_quit(self):
        """Save progress and close the window."""
        self._save()
        self.destroy()

    # ----- extra windows ----------------------------------------------

    def open_board(self):
        """Open the murder board window (or bring it to the front)."""
        if self.board is not None and self.board.winfo_exists():
            self.board.lift()
            return
        self.board = BoardWindow(self)
        self.board.protocol("WM_DELETE_WINDOW", self._close_board)

    def _close_board(self):
        self.board.destroy()
        self.board = None

    def open_rules(self):
        """Show the rules again; the clock pauses until they are closed."""
        if self.rules_window is not None and self.rules_window.winfo_exists():
            self.rules_window.lift()
            return
        self.paused_by_rules = not self.paused and not self.game.is_over
        if self.paused_by_rules:
            self.toggle_pause()
        self.rules_window = RulesWindow(self)

    def rules_closed(self):
        """Called by the Rules window: restart the clock if it paused it."""
        self.rules_window = None
        if self.paused_by_rules and self.paused:
            self.toggle_pause()
        self.paused_by_rules = False

    def open_dossier(self, index, suspect):
        """Open a suspect's dossier."""
        DossierWindow(self, index, suspect)

    def show_ending(self):
        """Replace the investigation screen with the full-window ending."""
        if self.end_screen is not None:
            return
        if self.game.state.status == WON:
            campaign.mark_solved(PROGRESS, self.case.level)
        self._stop_ticking()
        self._close_popups()
        for widget in (self.status, self.body, self.ticker):
            widget.destroy()
        self.end_screen = EndScreen(self)
        self.end_screen.pack(fill="both", expand=True)

    def play_again(self):
        """From the ending: start the same case again, straight away."""
        self._leave_ending()
        self._build()
        self.refresh()
        self._update_clock()
        self._schedule_tick()

    def back_to_title(self):
        """From the ending: reset the case and go back to the title."""
        self._leave_ending()
        self.started = False
        self.intro = IntroFlow(self, continuing=False)
        self.intro.pack(fill="both", expand=True)

    def _leave_ending(self):
        self.end_screen.destroy()
        self.end_screen = None
        self._reset_game()

    def _reset_game(self):
        """Forget all progress on this case (save file included)."""
        persistence.delete_state(self.save_path)
        self.game = Game(self.case)
        self.seen_reactions = set()
        self.paused = False
        self.board_links.clear()
        self.board_positions.clear()
        self.face_up.clear()
        self.confirming = None
        self.newest = None

    def _close_popups(self):
        for window in (self.board, self.rules_window):
            if window is not None and window.winfo_exists():
                window.destroy()
        self.board = None
        self.rules_window = None
        self.paused_by_rules = False

    # ----- helpers ----------------------------------------------------

    def _save(self):
        persistence.save_state(self.game.snapshot(), self.save_path)

    def _wheel(self, event, direction=None):
        widget = self.winfo_containing(event.x_root, event.y_root)
        while widget is not None and not isinstance(widget, ScrollFrame):
            widget = widget.master
        if widget is None:
            return
        if direction is None:
            delta = event.delta
            direction = -delta if sys.platform == "darwin" else -delta // 120
        widget.scroll(direction)


def parse_args(argv=None):
    """Read command-line options."""
    parser = argparse.ArgumentParser(description="Shadow Ledger (window)")
    parser.add_argument("--level", default=str(DEFAULT_LEVEL),
                        help="path to a level JSON file")
    parser.add_argument("--save", default=str(DEFAULT_SAVE),
                        help="path to the save file")
    parser.add_argument("--case", type=int,
                        choices=range(1, campaign.LEVEL_COUNT + 1),
                        help="open this campaign case (1 to 10)")
    parser.add_argument("--random", action="store_true",
                        help="play a new randomly generated case")
    parser.add_argument("--seed", type=int,
                        help="play (or continue) the generated case with this number")
    parser.add_argument("--new", action="store_true",
                        help="ignore any save and start the level again")
    parser.add_argument("--log-level", default="WARNING",
                        choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    return parser.parse_args(argv)


def main(argv=None):
    """Load the level and saved progress, then open the window."""
    args = parse_args(argv)
    logging.basicConfig(level=args.log_level,
                        format="%(levelname)s %(name)s: %(message)s")
    seed = args.seed
    if args.case:
        args.level = str(campaign.level_path(LEVELS, args.case))
        if args.case != 1:
            args.save = str(HERE / "saves" / f"level{args.case:02d}.json")
    if args.random and seed is None:
        seed = random.randint(1, 99999)
    while True:
        save_path = Path(args.save)
        try:
            if seed is not None:
                case = generate_case(seed)
                save_path = HERE / "saves" / f"case_{seed}.json"
            else:
                case = load_case(args.level)
        except (FileNotFoundError, CaseFormatError) as err:
            print(f"Could not load the level: {err}")
            return 1
        if not solver.is_fair(case):
            logger.warning("This level does not have exactly one answer.")
        if args.new:
            persistence.delete_state(save_path)
            args.new = False
        state = persistence.load_state(save_path)
        if state and state.level != case.level:
            state = None
        app = ShadowLedgerApp(case, save_path, state)
        app.mainloop()
        if app.next_target is None:
            return 0
        kind, number = app.next_target
        if kind == "seed":
            seed = number
        else:
            seed = None
            args.level = str(campaign.level_path(LEVELS, number))
            args.save = str(DEFAULT_SAVE if number == 1 else
                            HERE / "saves" / f"level{number:02d}.json")


if __name__ == "__main__":
    sys.exit(main())
