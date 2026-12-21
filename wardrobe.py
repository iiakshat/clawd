"""wardrobe.py - the "Dress me up" window: pick hair, hats, face, jewellery, clothes and colours.

Every click shows on the big preview and on the pet itself right away (on_change), and is saved by the caller.
Thumbnails show each item on top of the current outfit, so you see the combination before you pick it.
"""
import random
import tkinter as tk
from tkinter import colorchooser

import outfit
import sprite

BG, PANEL, CARD, FG, MUTED, ACCENT = "#1f2128", "#272a33", "#30343f", "#f1ede6", "#9aa0ab", "#d97757"
BACKDROP, FLOOR = "#efe9df", "#d9d0c2"
KINDS = [("clawd", "Clawd"), ("clawdia", "Clawdia"), ("codex", "Codex")]
FONT = ("Segoe UI", 10)
FONT_B = ("Segoe UI Semibold", 10)
FONT_H = ("Segoe UI Semibold", 13)
TW, TH, TS = 62, 60, 3            # thumbnail size and cell size
PS = 10                           # preview cell size

# preview animation: (pose, seconds)
ANIM = [({}, 0.9), ({"look": (-1, 0)}, 0.5), ({"look": (1, 0)}, 0.5), ({"eyes": "happy", "mouth": "smile"}, 0.7),
        ({"ra": 4, "eyes": "happy"}, 0.2), ({"ra": 5, "eyes": "happy"}, 0.2), ({"ra": 4, "eyes": "happy"}, 0.2),
        ({"ra": 5, "eyes": "happy"}, 0.2), ({"legs": "walkA"}, 0.18), ({"legs": "walkB"}, 0.18),
        ({"legs": "walkA"}, 0.18), ({"legs": "walkB"}, 0.18), ({"eyes": "closed"}, 0.15),
        ({"legs": "air0", "la": 5, "ra": 5, "eyes": "wide", "mouth": "o", "bob": -2}, 0.35),
        ({"legs": "stand", "squash": 1}, 0.12)]


def draw_sprite(canvas, o, kind, S, cx, foot_y, extra=None, tag="sprite"):
    """Draw a character wearing o; cx = pixel x of the body centre, foot_y = pixel y of the floor line."""
    pal = sprite.palette(kind, o)
    p = sprite.pose(kind=kind, outfit=o or None, pal=pal, color=pal["body"], **(extra or {}))
    (L, top, R, bottom), cells = sprite.build_sprite(p)
    ox = cx - sprite.CX * S
    oy = foot_y - sprite.FOOT * S
    canvas.create_rectangle(ox + L * S, oy + top * S, ox + (R + 1) * S, oy + (bottom + 1) * S, fill=p["color"],
                            outline="", width=0, tags=tag)
    for c, r, col in cells:
        x, y = ox + c * S, oy + r * S
        canvas.create_rectangle(x, y, x + S, y + S, fill=col, outline="", width=0, tags=tag)


class Wardrobe:
    def __init__(self, root, get_outfit, on_change, kind="clawd", icon=None, kinds=None):
        self.root, self.get_outfit, self.on_change = root, get_outfit, on_change
        self.kinds = [k for k in KINDS if not kinds or k[0] in kinds]
        self.kind = kind
        self.o = dict(get_outfit(kind))
        self.tab = "Colour"
        self.frame_i, self.closed = 0, False
        top = self.top = tk.Toplevel(root)
        top.title("Clawd's wardrobe")
        top.configure(bg=BG)
        top.attributes("-topmost", True)
        if icon:
            try:
                top.iconbitmap(icon)
            except tk.TclError:
                pass
        top.protocol("WM_DELETE_WINDOW", self.close)
        top.bind("<Escape>", lambda _e: self.close())

        left = tk.Frame(top, bg=BG)
        left.pack(side="left", fill="y", padx=(16, 8), pady=16)
        tk.Label(left, text="Dress me up!", bg=BG, fg=FG, font=FONT_H).pack(anchor="w")
        who = tk.Frame(left, bg=BG)
        who.pack(anchor="w", pady=(8, 8))
        self.who_btns = {}
        for k, label in self.kinds:
            b = tk.Label(who, text=label, bg=CARD, fg=FG, font=FONT, padx=10, pady=4, cursor="hand2")
            b.pack(side="left", padx=(0, 6))
            b.bind("<Button-1>", lambda _e, k=k: self.switch_kind(k))
            self.who_btns[k] = b
        self.preview = tk.Canvas(left, width=270, height=300, bg=BACKDROP, highlightthickness=0)
        self.preview.pack()
        btns = tk.Frame(left, bg=BG)
        btns.pack(fill="x", pady=(10, 0))
        self.button(btns, "Random", self.randomize).pack(side="left")
        self.button(btns, "Reset", self.reset).pack(side="left", padx=6)
        self.button(btns, "Done", self.close, accent=True).pack(side="right")
        tk.Label(left, text="He wears it on your desktop\nand in the LAN games.", bg=BG, fg=MUTED, font=FONT,
                 justify="left").pack(anchor="w", pady=(10, 0))

        right = tk.Frame(top, bg=PANEL)
        right.pack(side="left", fill="both", expand=True, padx=(8, 16), pady=16)
        tabs = tk.Frame(right, bg=PANEL)
        tabs.pack(fill="x", padx=10, pady=(10, 4))
        self.tab_btns = {}
        for name, _slots in outfit.TABS:
            b = tk.Label(tabs, text=name, bg=PANEL, fg=MUTED, font=FONT_B, padx=10, pady=6, cursor="hand2")
            b.pack(side="left")
            b.bind("<Button-1>", lambda _e, n=name: self.show_tab(n))
            self.tab_btns[name] = b
        # scrollable area for the items
        holder = tk.Frame(right, bg=PANEL)
        holder.pack(fill="both", expand=True, padx=(10, 0), pady=(0, 10))
        self.scroll = tk.Canvas(holder, bg=PANEL, highlightthickness=0, width=7 * (TW + 8) + 10, height=470)
        bar = tk.Scrollbar(holder, orient="vertical", command=self.scroll.yview)
        self.scroll.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.scroll.pack(side="left", fill="both", expand=True)
        self.body = tk.Frame(self.scroll, bg=PANEL)
        self.scroll.create_window(0, 0, window=self.body, anchor="nw")
        self.body.bind("<Configure>", lambda _e: self.scroll.configure(scrollregion=self.scroll.bbox("all")))
        top.bind("<MouseWheel>", lambda e: self.scroll.yview_scroll(int(-e.delta / 120), "units"))

        self.thumbs = []                     # (canvas, slot, item)
        self.switch_kind(kind)
        top.update_idletasks()
        x = root.winfo_pointerx() - top.winfo_width() // 2
        y = root.winfo_pointery() - top.winfo_height() // 2
        sw, sh = top.winfo_screenwidth(), top.winfo_screenheight()
        top.geometry(f"+{max(0, min(x, sw - top.winfo_width()))}+{max(0, min(y, sh - top.winfo_height() - 40))}")
        top.focus_force()
        self.animate()

    # ---- widgets

    def button(self, parent, text, cmd, accent=False):
        b = tk.Label(parent, text=text, bg=ACCENT if accent else CARD, fg="#1e1915" if accent else FG,
                     font=FONT_B, padx=14, pady=6, cursor="hand2")
        b.bind("<Button-1>", lambda _e: cmd())
        return b

    def switch_kind(self, kind):
        self.kind = kind
        self.o = dict(self.get_outfit(kind))
        for k, b in self.who_btns.items():
            b.configure(bg=ACCENT if k == kind else CARD, fg="#1e1915" if k == kind else FG)
        self.show_tab(self.tab)

    def show_tab(self, name):
        self.tab = name
        for n, b in self.tab_btns.items():
            b.configure(fg=FG if n == name else MUTED, bg=CARD if n == name else PANEL)
        for w in self.body.winfo_children():
            w.destroy()
        self.thumbs = []
        slots = dict(outfit.TABS)[name]
        for slot in slots:
            if slot == "body":
                self.build_colours()
            else:
                self.build_slot(slot)
        self.scroll.yview_moveto(0)
        self.refresh()

    def build_colours(self):
        tk.Label(self.body, text="Body colour", bg=PANEL, fg=FG, font=FONT_B).pack(anchor="w", pady=(6, 4))
        grid = tk.Frame(self.body, bg=PANEL)
        grid.pack(anchor="w")
        own = sprite.PALETTES[self.kind]["body"]
        choices = [("Original", None, own)] + [(n, c, c) for n, c in outfit.BODY_COLORS if c != own]
        for i, (label, value, shown) in enumerate(choices):
            cell = tk.Frame(grid, bg=PANEL)
            cell.grid(row=i // 6, column=i % 6, padx=4, pady=4)
            cv = tk.Canvas(cell, width=TW, height=TH, bg=BACKDROP, highlightthickness=2, cursor="hand2",
                           highlightbackground=PANEL)
            cv.pack()
            tk.Label(cell, text=label, bg=PANEL, fg=MUTED, font=("Segoe UI", 8)).pack()
            cv.bind("<Button-1>", lambda _e, v=value: self.set_body(v))
            self.thumbs.append((cv, "body", value))
        self.custom_button(self.body, lambda c: self.set_body(c))

    def build_slot(self, slot):
        label, _col, items = outfit.SLOTS[slot]
        tk.Label(self.body, text=label, bg=PANEL, fg=FG, font=FONT_B).pack(anchor="w", pady=(10, 2))
        grid = tk.Frame(self.body, bg=PANEL)
        grid.pack(anchor="w")
        for i, (iid, ilabel) in enumerate(items):
            cell = tk.Frame(grid, bg=PANEL)
            cell.grid(row=i // 7, column=i % 7, padx=3, pady=3)
            cv = tk.Canvas(cell, width=TW, height=TH, bg=BACKDROP, highlightthickness=2, cursor="hand2",
                           highlightbackground=PANEL)
            cv.pack()
            tk.Label(cell, text=ilabel, bg=PANEL, fg=MUTED, font=("Segoe UI", 7), wraplength=TW).pack()
            cv.bind("<Button-1>", lambda _e, s=slot, it=iid: self.set_item(s, it))
            self.thumbs.append((cv, slot, iid))
        row = tk.Frame(self.body, bg=PANEL)
        row.pack(anchor="w", pady=(2, 0))
        for c in outfit.SWATCHES:
            sw = tk.Canvas(row, width=16, height=16, bg=c, highlightthickness=1, highlightbackground=PANEL,
                           cursor="hand2")
            sw.pack(side="left", padx=1)
            sw.bind("<Button-1>", lambda _e, s=slot, c=c: self.set_color(s, c))
        self.custom_button(row, lambda c, s=slot: self.set_color(s, c), side="left")

    def custom_button(self, parent, apply, side=None):
        def pick():
            self.top.attributes("-topmost", False)
            got = colorchooser.askcolor(parent=self.top, title="Pick a colour")[1]
            self.top.attributes("-topmost", True)
            if got:
                apply(got)
        b = tk.Label(parent, text="Custom...", bg=CARD, fg=FG, font=("Segoe UI", 8), padx=6, pady=1,
                     cursor="hand2")
        b.bind("<Button-1>", lambda _e: pick())
        if side:
            b.pack(side=side, padx=(6, 0))
        else:
            b.pack(anchor="w", pady=(6, 0))

    # ---- changes

    def set_body(self, c):
        if c:
            self.o["body"] = c
        else:
            self.o.pop("body", None)
        self.changed()

    def set_item(self, slot, item):
        if item == "none":
            self.o.pop(slot, None)
        else:
            if self.o.get(slot) != item and not self.o.get(slot + "_color"):
                self.o[slot + "_color"] = outfit.default_color(slot, item)
            self.o[slot] = item
        self.changed()

    def set_color(self, slot, c):
        self.o[slot + "_color"] = c
        if self.o.get(slot, "none") == "none":     # picking a colour with nothing on: put the first item on
            self.o[slot] = outfit.SLOTS[slot][2][1][0]
        self.changed()

    def randomize(self):
        self.o = outfit.random_outfit(random)
        self.changed()

    def reset(self):
        self.o = {}
        self.changed()

    def changed(self):
        try:
            self.on_change(self.kind, outfit.clean(self.o))
        except Exception:
            pass
        self.refresh()

    # ---- drawing

    def refresh(self):
        o = outfit.clean(self.o)
        for cv, slot, value in self.thumbs:
            cv.delete("all")
            if slot == "body":
                trial = dict(o)
                if value:
                    trial["body"] = value
                else:
                    trial.pop("body", None)
                chosen = o.get("body") == value if value else "body" not in o
            else:
                trial = dict(o)
                if value == "none":
                    trial.pop(slot, None)
                else:
                    trial[slot] = value
                    trial.setdefault(slot + "_color", self.o.get(slot + "_color") or outfit.default_color(slot, value))
                chosen = o.get(slot, "none") == value
            cv.create_rectangle(0, TH - 12, TW + 4, TH + 4, fill=FLOOR, outline="")
            # hats and back items sit high / wide: zoom out a touch for those slots
            draw_sprite(cv, outfit.clean(trial), self.kind, TS, TW // 2 + 2, TH - 10 if slot != "hat" else TH - 8)
            cv.configure(highlightbackground=ACCENT if chosen else PANEL)
        self.draw_preview()

    def draw_preview(self):
        cv = self.preview
        cv.delete("all")
        cv.create_rectangle(0, 250, 270, 300, fill=FLOOR, outline="")
        cv.create_oval(85, 238, 185, 258, fill="#cfc5b5", outline="")
        extra = ANIM[self.frame_i % len(ANIM)][0]
        draw_sprite(cv, outfit.clean(self.o), self.kind, PS, 135, 252, extra)

    def animate(self):
        if self.closed:
            return
        try:
            if not self.top.winfo_exists():
                return
            self.draw_preview()
            delay = ANIM[self.frame_i % len(ANIM)][1]
            self.frame_i += 1
            self.top.after(int(delay * 1000), self.animate)
        except tk.TclError:
            pass

    def close(self):
        self.closed = True
        try:
            self.top.destroy()
        except tk.TclError:
            pass
