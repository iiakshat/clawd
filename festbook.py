"""festbook.py - the Festivals window: every festival on Clawd's calendar, what they wear and the story they act
out, with buttons to play it all (or one act) right now, or to celebrate it all day today.

    book = FestBook(root, get_outfit, on_play, on_calendar, previewing, icon=None, select="holi", on_add=None)
    # get_outfit(kind) -> the saved wardrobe outfit; on_play(eid, acts) -> wear it and play those acts now, Clawd
    # telling you about it (acts: a tuple of "solo" / "duo" / "codex"); on_calendar() -> back to today's look;
    # previewing() -> id or None; on_add(eid) -> make it today's festival (outfits + background all day)
    book.select("diwali"); book.close(); book.closed

The list is in calendar order from today. On the day the pets dress up and the background changes by themselves
(festival.py); the story only plays when asked (here or right-click > Festivals; clawd.py FestScene).
Tk only, main thread. No public method raises.
"""
import datetime
import random
import tkinter as tk

import festival
import outfit
from wardrobe import ACCENT, BG, CARD, FG, FONT, FONT_B, MUTED, PANEL, draw_sprite

FONT_T = ("Segoe UI Semibold", 18)
FONT_S = ("Segoe UI", 9)
LIST_W = 30                       # list width, characters
CW, CH, CS = 560, 210, 6          # card picture size (px) and its cell size
SKIES = {"night": "#1d2033", "spooky": "#221a33", "snow": "#cfdcea"}
SKY = "#e9e3d6"
KINDS = [("clawd", "Clawd"), ("clawdia", "Clawdia"), ("codex", "Codex")]


def nice_date(day, today=None):
    """'Fri, Dec 25 - tomorrow' / '... - today!' / '... - in 23 days' (the year is shown when it's not this year)."""
    if not day:
        return "date not known yet"
    today = today or datetime.date.today()
    text = day.strftime("%a, %b %d").replace(" 0", " ") + (day.strftime(", %Y") if day.year != today.year else "")
    n = (day - today).days
    return text + (" - today!" if n == 0 else " - tomorrow" if n == 1 else f" - in {n} days" if n > 0 else "")


def draw_art(cv, name, S, cx, bottom, colors=None):
    """An ART thing from festival.py drawn as rectangles, centred on cx, standing on bottom."""
    rows = festival.ART.get(name)
    if not rows:
        return
    pal = dict(festival.COLORS, **(colors or {}))
    w = max(map(len, rows))
    x0, y0 = cx - w * S / 2, bottom - len(rows) * S
    for r, row in enumerate(rows):
        for c, ch in enumerate(row):
            col = pal.get(ch)
            if col:
                cv.create_rectangle(x0 + c * S, y0 + r * S, x0 + c * S + S, y0 + r * S + S, fill=col, width=0)


class FestBook:
    def __init__(self, root, get_outfit, on_play, on_calendar, previewing, icon=None, select=None, on_add=None):
        self.root, self.get_outfit, self.on_play, self.on_add = root, get_outfit, on_play, on_add
        self.on_calendar, self.previewing = on_calendar, previewing
        self.closed = False
        self.rows = [(day, ev) for day, ev in festival.upcoming(n=99)]
        self.ev = None
        top = self.top = tk.Toplevel(root)
        top.title("Clawd's festivals")
        top.configure(bg=BG)
        if icon:
            try:
                top.iconbitmap(icon)
            except tk.TclError:
                pass
        top.protocol("WM_DELETE_WINDOW", self.close)
        top.bind("<Escape>", lambda _e: self.close())

        # ---------------------------------------------------------------- left: the calendar
        left = tk.Frame(top, bg=BG)
        left.pack(side="left", fill="y", padx=(16, 8), pady=16)
        tk.Label(left, text="Festivals", bg=BG, fg=FG, font=("Segoe UI Semibold", 13)).pack(anchor="w")
        tk.Label(left, text="On the day they dress up by\nthemselves. Stories play when\nyou click Play.", bg=BG, fg=MUTED, font=FONT,
                 justify="left").pack(anchor="w", pady=(2, 10))
        box = tk.Frame(left, bg=PANEL)
        box.pack(fill="y", expand=True)
        self.list = tk.Listbox(box, bg=PANEL, fg=FG, font=FONT, width=LIST_W, height=22, bd=0, highlightthickness=0,
                               selectbackground=ACCENT, selectforeground="#1e1915", activestyle="none")
        bar = tk.Scrollbar(box, orient="vertical", command=self.list.yview)
        self.list.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.list.pack(side="left", fill="y", padx=(6, 0), pady=6)
        today = datetime.date.today()
        for day, ev in self.rows:
            tag = "   today" if day == today else ""
            self.list.insert("end", f" {day.strftime('%b %d')}   {ev['name']}{tag}")
        self.list.bind("<<ListboxSelect>>", lambda _e: self.picked())
        self.list.bind("<Return>", lambda _e: self.play())
        self.list.bind("<Double-Button-1>", lambda _e: self.play())

        # ---------------------------------------------------------------- right: the card
        right = self.right = tk.Frame(top, bg=PANEL)
        right.pack(side="left", fill="both", expand=True, padx=(8, 16), pady=16)
        head = tk.Frame(right, bg=PANEL)
        head.pack(fill="x", padx=18, pady=(14, 0))
        self.title = tk.Label(head, text="", bg=PANEL, fg=FG, font=FONT_T)
        self.title.pack(anchor="w")
        self.date = tk.Label(head, text="", bg=PANEL, fg=MUTED, font=FONT)
        self.date.pack(anchor="w")
        self.pic = tk.Canvas(right, width=CW, height=CH, bg=SKY, highlightthickness=0)
        self.pic.pack(padx=18, pady=(10, 6))
        self.wear = tk.Label(right, text="", bg=PANEL, fg=MUTED, font=FONT_S, justify="left", wraplength=CW)
        self.wear.pack(anchor="w", padx=18)
        tk.Label(right, text="The story", bg=PANEL, fg=FG, font=FONT_B).pack(anchor="w", padx=18, pady=(10, 2))
        self.acts = []
        for i, act in enumerate(("solo", "duo", "codex")):
            row = tk.Frame(right, bg=CARD)
            row.pack(fill="x", padx=18, pady=3)
            tk.Label(row, text=str(i + 1), bg=ACCENT, fg="#1e1915", font=FONT_B, width=2).pack(side="left", padx=8,
                                                                                               pady=8)
            txt = tk.Frame(row, bg=CARD)
            txt.pack(side="left", fill="x", expand=True, pady=6)
            tk.Label(txt, text=festival.ACT_NAMES[act], bg=CARD, fg=FG, font=FONT_B).pack(anchor="w")
            desc = tk.Label(txt, text="", bg=CARD, fg=MUTED, font=FONT, justify="left", wraplength=CW - 130)
            desc.pack(anchor="w")
            self.button(row, "▶ Play", lambda a=act: self.play((a,))).pack(side="right", padx=8)
            self.acts.append(desc)
        btns = tk.Frame(right, bg=PANEL)
        btns.pack(fill="x", padx=18, pady=(12, 14))
        self.button(btns, "▶  Play the whole story", self.play, accent=True).pack(side="left")
        if on_add:
            self.button(btns, "Add to today", self.add).pack(side="left", padx=(8, 0))
        self.back = self.button(btns, "Back to today's look", self.calendar)
        self.button(btns, "Close", self.close).pack(side="right")
        self.note = tk.Label(right, text="", bg=PANEL, fg=MUTED, font=FONT_S, justify="left", wraplength=CW)
        self.note.pack(anchor="w", padx=18, pady=(0, 12))

        ids = [ev["id"] for _, ev in self.rows]
        self.select(select if select in ids else (ids[0] if ids else None))
        top.update_idletasks()
        x = root.winfo_pointerx() - top.winfo_width() // 2
        y = root.winfo_pointery() - top.winfo_height() // 2
        sw, sh = top.winfo_screenwidth(), top.winfo_screenheight()
        top.geometry(f"+{max(0, min(x, sw - top.winfo_width()))}+{max(0, min(y, sh - top.winfo_height() - 60))}")
        top.focus_force()
        self.list.focus_set()
        self.tick()

    # ---------------------------------------------------------------- widgets
    def button(self, parent, text, cmd, accent=False):
        b = tk.Label(parent, text=text, bg=ACCENT if accent else CARD, fg="#1e1915" if accent else FG,
                     font=FONT_B, padx=14, pady=6, cursor="hand2")
        b.bind("<Button-1>", lambda _e: cmd())
        return b

    # ---------------------------------------------------------------- actions
    def select(self, eid):
        try:
            i = next((i for i, (_, ev) in enumerate(self.rows) if ev["id"] == eid), None)
            if i is None:
                return
            self.list.selection_clear(0, "end")
            self.list.selection_set(i)
            self.list.activate(i)
            self.list.see(i)
            self.picked()
        except tk.TclError:
            pass

    def picked(self):
        sel = self.list.curselection()
        if not sel:
            return
        day, ev = self.rows[sel[0]]
        self.ev = ev
        st = festival.story(ev)
        self.title.configure(text=ev["name"])
        self.date.configure(text=nice_date(day) + ("   (the date may shift by a day)"
                                                   if ev.get("verified") is False else ""))
        for desc, act in zip(self.acts, ("solo", "duo", "codex")):
            desc.configure(text=st[act].get("text", ""))
        names = {s: {i: label for i, label in items} for s, (_l, _c, items) in outfit.SLOTS.items()}
        wear = []
        for kind, label in KINDS:
            o = ev["outfits"].get(kind, {})
            items = [names[s].get(v, v).lower() for s, v in o.items() if not s.endswith("_color") and s in names]
            wear.append(f"{label}: {', '.join(items) or 'party mood'}")
        self.wear.configure(text="   ·   ".join(wear))
        self.note.configure(text=f"On {day.strftime('%b %d').replace(' 0', ' ')} they dress up and the background "
                                 f"changes by themselves, all day. The story plays only when you click Play. "
                                 f"Playing it on another day dresses everyone up while it plays. "
                                 f"Add to today keeps this festival's look for the rest of today.")
        self.draw()

    def draw(self):
        """The three of them dressed for it, on the festival's ground, with a few of its things."""
        cv, ev = self.pic, self.ev
        cv.delete("all")
        ground = ev.get("ground", "grass")
        cv.configure(bg=SKIES.get(ground, SKY))
        top_c, body, _speck = festival.GROUNDS.get(ground, festival.GROUNDS["grass"])
        gy = CH - 34
        cv.create_rectangle(0, gy, CW, CH, fill=body[0], width=0)
        cv.create_rectangle(0, gy, CW, gy + 6, fill=top_c, width=0)
        if "snow" in ev.get("sky", []) or ground in ("night", "spooky"):
            rng = random.Random(ev["id"])
            for _ in range(40):
                x, y = rng.uniform(0, CW), rng.uniform(0, gy - 10)
                cv.create_rectangle(x, y, x + 3, y + 3, fill="#ffffff" if ground == "snow" else "#ffe9a8", width=0)
        for moon in ("moon", "moon_full"):
            if moon in ev.get("deco", []):
                draw_art(cv, moon, 5, CW - 70, 70, {"w": "#fff3c4"})
        st = festival.story(ev)
        things = [n for n in ev.get("deco", []) + [st["solo"].get("prop"), st["duo"].get("prop")]
                  if n in festival.ART and n not in ("handi", "moon", "moon_full")]
        for n, x in zip(things[:3], (60, CW - 60, CW - 120)):
            draw_art(cv, n, 4 if len(festival.ART[n]) > 8 else 5, x, gy + 4)
        for (kind, _), x in zip(KINDS, (CW / 2 - 140, CW / 2, CW / 2 + 140)):
            o = outfit.clean(festival.dress(ev, kind, self.get_outfit(kind)))
            draw_sprite(cv, o, kind, CS, x, gy + 4, {"eyes": "happy"} if kind != "codex" else None)

    def play(self, acts=("solo", "duo", "codex")):
        if self.ev:
            try:
                self.on_play(self.ev["id"], acts)
            except Exception:
                pass

    def add(self):
        if self.ev and self.on_add:
            try:
                self.on_add(self.ev["id"])
            except Exception:
                pass

    def calendar(self):
        try:
            self.on_calendar()
        except Exception:
            pass

    def tick(self):
        """Show "Back to the calendar" only while a preview is on."""
        if self.closed:
            return
        try:
            on = bool(self.previewing())
            if on != bool(self.back.winfo_ismapped()):
                if on:
                    self.back.pack(side="left", padx=8)
                else:
                    self.back.pack_forget()
            self.top.after(500, self.tick)
        except Exception:
            pass

    def close(self):
        self.closed = True
        try:
            self.top.destroy()
        except tk.TclError:
            pass
