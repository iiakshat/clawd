"""popmenu.py - Clawd's right-click menu: dark, rounded, icons, hover submenus. Closes on a click anywhere else.

Drop-in for the tk.Menu calls the pet uses:
    m = popmenu.Menu(root, title="Clawd", accent="#d97757")
    m.add_command(label="Dance", command=..., icon="♪", accelerator="hint", state="disabled")
    m.add_cascade(label="Games", menu=popmenu.Menu(m), icon="♟")
    m.add_checkbutton(label="Speech bubbles", variable=bool_var, command=...)
    m.add_radiobutton(label="Small", variable=int_var, value=4, command=...)
    m.add_separator()
    m.tk_popup(x, y)
Why not tk.Menu: a native popup menu owned by a click-through, always-on-top pet window often never sees the
click that should close it, so it stayed open until you clicked the pet again. This one watches the mouse itself.
"""
import ctypes
import tkinter as tk
import tkinter.font as tkfont

import sensors

KEY = "#ff00fd"                 # transparent corners (differs from the pet's own key on purpose)
BG, BORDER, SHADOW = "#1d1f26", "#3a3e4b", "#07080b"
FG, MUTED, DIS, SEP = "#eeeae3", "#8d92a0", "#5b606d", "#2e323d"
HOVER_FG = "#1e1915"

_u32 = ctypes.WinDLL("user32")
_GetAsyncKeyState = _u32.GetAsyncKeyState
_GetAsyncKeyState.argtypes = [ctypes.c_int]
_GetAsyncKeyState.restype = ctypes.c_short

_open = []                      # the views on screen, root menu first


def close_all():
    while _open:
        _open.pop().destroy()


def is_open():
    return bool(_open)


class Menu:
    def __init__(self, master=None, tearoff=0, title=None, accent="#d97757", **_kw):
        self.master = master
        self.items = []
        self.title = title
        self.accent = accent

    def _root(self):
        m = self.master
        while isinstance(m, Menu):
            m = m.master
        return m

    def add_command(self, label="", command=None, accelerator=None, state="normal", icon=None, **_kw):
        self.items.append({"kind": "cmd", "label": label, "cmd": command, "hint": accelerator or "",
                           "enabled": state != "disabled" and command is not None, "icon": icon})

    def add_cascade(self, label="", menu=None, icon=None, state="normal", **_kw):
        enabled = state != "disabled" and menu is not None and bool(menu.items)
        self.items.append({"kind": "sub", "label": label, "menu": menu, "enabled": enabled, "icon": icon, "hint": ""})

    def add_checkbutton(self, label="", variable=None, command=None, onvalue=True, offvalue=False, icon=None, **_kw):
        self.items.append({"kind": "check", "label": label, "var": variable, "cmd": command, "on": onvalue,
                           "off": offvalue, "enabled": variable is not None, "icon": icon, "hint": ""})

    def add_radiobutton(self, label="", variable=None, value=None, command=None, icon=None, **_kw):
        self.items.append({"kind": "radio", "label": label, "var": variable, "value": value, "cmd": command,
                           "enabled": variable is not None, "icon": icon, "hint": ""})

    def add_separator(self):
        if self.items and self.items[-1]["kind"] != "sep":
            self.items.append({"kind": "sep", "enabled": False})

    def add_header(self, text):
        self.items.append({"kind": "head", "label": text, "enabled": False})

    def tk_popup(self, x, y, *_a):
        close_all()
        _View(self, self._root(), x, y, None)


class _View:
    def __init__(self, menu, root, x, y, parent, align_row=None):
        self.menu, self.root, self.parent = menu, root, parent
        self.child = None
        self.hover = None
        self.pending = None
        self.alive = True
        sc = max(1.0, root.winfo_fpixels("1i") / 96.0)
        self.sc = sc
        self.f = tkfont.Font(root=root, family="Segoe UI", size=10)
        self.fb = tkfont.Font(root=root, family="Segoe UI Semibold", size=10)
        self.fi = tkfont.Font(root=root, family="Segoe UI Symbol", size=10)
        self.fs = tkfont.Font(root=root, family="Segoe UI", size=9)
        self.items = [it for it in menu.items]
        while self.items and self.items[-1]["kind"] == "sep":
            self.items.pop()
        S = lambda v: int(round(v * sc))      # noqa: E731
        self.S = S
        self.pad, self.row_h, self.sep_h, self.head_h = S(6), S(30), S(9), S(40) if menu.title else 0
        self.icon_w = S(28)
        label_w = max([self.fb.measure(it["label"]) for it in self.items if it["kind"] not in ("sep",)] + [0])
        hint_w = max([self.fs.measure(it.get("hint", "")) for it in self.items] + [0])
        has_sub = any(it["kind"] == "sub" for it in self.items)
        right = max(hint_w + S(14) if hint_w else 0, S(18) if has_sub else 0)
        title_w = self.fb.measure(menu.title or "") + S(46)
        self.w = max(S(210), S(14) + self.icon_w + label_w + S(26) + right + S(10), title_w)
        self.rows = []                         # (y0, y1, item index)
        yy = self.pad + self.head_h
        for i, it in enumerate(self.items):
            h = self.sep_h if it["kind"] == "sep" else self.row_h
            self.rows.append((yy, yy + h, i))
            yy += h
        self.h = yy + self.pad
        sh = S(5)                              # shadow room
        win = self.win = tk.Toplevel(root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=KEY)
        win.attributes("-transparentcolor", KEY)
        try:
            win.attributes("-alpha", 0.0)
        except tk.TclError:
            pass
        self.c = tk.Canvas(win, width=self.w + sh, height=self.h + sh, bg=KEY, highlightthickness=0, bd=0)
        self.c.pack()
        # place it on the monitor under the pointer, flipping left/up when there's no room
        L, T, R, B = sensors.work_area(x, y)
        if parent is None:
            px = x if x + self.w + sh <= R else x - self.w
            py = y if y + self.h + sh <= B else y - self.h
        else:
            px = x if x + self.w + sh <= R else parent.x - self.w + S(4)
            py = min(y, B - self.h - sh)
        self.x, self.y = max(L, px), max(T, py)
        win.geometry(f"{self.w + sh}x{self.h + sh}+{self.x}+{self.y}")
        self.draw()
        self.c.bind("<Motion>", self.on_motion)
        self.c.bind("<Leave>", self.on_leave)
        self.c.bind("<ButtonRelease-1>", self.on_click)
        self.c.bind("<ButtonRelease-3>", self.on_click)
        for k in ("<Up>", "<Down>", "<Left>", "<Right>", "<Return>", "<space>", "<Escape>"):
            win.bind(k, self.on_key)
        _open.append(self)
        if parent is None:
            self.buttons = self.mouse_buttons()
            self.root.after(30, self.watch)
            win.after(10, lambda: self.alive and win.focus_force())
        self.fade(0.0)

    # ---- drawing
    def fade(self, a):
        if not self.alive:
            return
        a = min(1.0, a + 0.25)
        try:
            self.win.attributes("-alpha", a)
        except tk.TclError:
            return
        if a < 1.0:
            self.win.after(15, lambda: self.fade(a))

    def rrect(self, x0, y0, x1, y1, r, **kw):
        pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1, x0 + r, y1,
               x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
        return self.c.create_polygon(pts, smooth=True, **kw)

    def draw(self):
        c, S, m = self.c, self.S, self.menu
        c.delete("all")
        sh = S(5)
        self.rrect(sh, sh, self.w + sh - 1, self.h + sh - 1, S(12), fill=SHADOW, outline="")
        self.rrect(0, 0, self.w - 1, self.h - 1, S(12), fill=BG, outline=BORDER, width=1)
        if m.title:
            hx, hy = S(16), self.pad + self.head_h // 2
            self.mini_clawd(hx, hy, m.accent)
            c.create_text(hx + S(26), hy, text=m.title, anchor="w", font=self.fb, fill=FG)
            c.create_line(S(12), self.pad + self.head_h - S(4), self.w - S(12), self.pad + self.head_h - S(4),
                          fill=SEP)
        for (y0, y1, i) in self.rows:
            it = self.items[i]
            if it["kind"] == "sep":
                c.create_line(S(12), (y0 + y1) // 2, self.w - S(12), (y0 + y1) // 2, fill=SEP)
                continue
            if it["kind"] == "head":
                c.create_text(S(14), (y0 + y1) // 2, text=it["label"].upper(), anchor="w", font=self.fs, fill=MUTED)
                continue
            hot = i == self.hover and it["enabled"]
            if hot:
                self.rrect(S(6), y0 + S(2), self.w - S(7), y1 - S(2), S(8), fill=m.accent, outline="")
            fg = HOVER_FG if hot else (FG if it["enabled"] else DIS)
            sub = HOVER_FG if hot else MUTED
            cy = (y0 + y1) // 2
            mark = it.get("icon") or ""
            if it["kind"] == "check":
                mark = "✓" if it["var"].get() == it["on"] else ""
            elif it["kind"] == "radio":
                mark = "●" if it["var"].get() == it["value"] else ""
            if mark:
                c.create_text(S(14) + self.icon_w // 2 - S(2), cy, text=mark, font=self.fi,
                              fill=fg if it["kind"] in ("check", "radio") or hot else (m.accent if it["enabled"] else DIS))
            c.create_text(S(14) + self.icon_w, cy, text=it["label"], anchor="w", font=self.f, fill=fg)
            if it["kind"] == "sub":
                c.create_text(self.w - S(16), cy, text="›", anchor="e", font=self.fb, fill=sub)
            elif it.get("hint"):
                c.create_text(self.w - S(16), cy, text=it["hint"], anchor="e", font=self.fs, fill=sub)

    def mini_clawd(self, x, y, color):
        """A tiny Clawd next to the title, in his body colour."""
        p = max(2, self.S(2))
        for r, line in enumerate(["..........", ".########.", ".#.####.#.", "##########", ".########.", ".#.#..#.#."]):
            for col, ch in enumerate(line):
                if ch == "#":
                    self.c.create_rectangle(x - 5 * p + col * p, y - 3 * p + r * p, x - 4 * p + col * p,
                                            y - 2 * p + r * p, fill=color, outline="")
        for ex in (2, 7):
            self.c.create_rectangle(x - 5 * p + ex * p, y - p, x - 4 * p + ex * p, y, fill="#1e1915", outline="")

    # ---- hit testing
    def row_at(self, y):
        for (y0, y1, i) in self.rows:
            if y0 <= y < y1:
                return i
        return None

    def contains(self, sx, sy):
        return self.x <= sx < self.x + self.w and self.y <= sy < self.y + self.h

    # ---- mouse
    def on_motion(self, ev):
        i = self.row_at(ev.y)
        if i is not None and not self.items[i]["enabled"]:
            i = None
        self.set_hover(i)

    def on_leave(self, _ev):
        if not (self.child and self.child.alive):
            self.set_hover(None)

    def set_hover(self, i):
        if i == self.hover:
            return
        self.hover = i
        self.draw()
        if self.pending:
            self.win.after_cancel(self.pending)
            self.pending = None
        it = self.items[i] if i is not None else None
        if it and it["kind"] == "sub" and it["enabled"]:
            self.pending = self.win.after(140, lambda: self.open_child(i))
        elif self.child:
            self.pending = self.win.after(260, self.close_child)

    def on_click(self, ev):
        i = self.row_at(ev.y)
        if i is not None:
            self.activate(i)

    def on_key(self, ev):
        k = ev.keysym
        view = self
        while view.child and view.child.alive and view.child.hover is not None:
            view = view.child
        actionable = [i for i, it in enumerate(view.items) if it["enabled"]]
        if k == "Escape":
            if view.parent:
                view.parent.close_child()
            else:
                close_all()
        elif k in ("Up", "Down") and actionable:
            cur = view.hover if view.hover in actionable else (-1 if k == "Down" else len(view.items))
            nxt = [i for i in actionable if (i > cur if k == "Down" else i < cur)]
            view.set_hover((nxt[0] if k == "Down" else nxt[-1]) if nxt else actionable[0 if k == "Down" else -1])
        elif k == "Right" and view.hover is not None and view.items[view.hover]["kind"] == "sub":
            view.open_child(view.hover)
            if view.child:
                first = [i for i, it in enumerate(view.child.items) if it["enabled"]]
                if first:
                    view.child.set_hover(first[0])
        elif k == "Left" and view.parent:
            view.parent.close_child()
        elif k in ("Return", "space") and view.hover is not None:
            view.activate(view.hover)

    def activate(self, i):
        it = self.items[i]
        if not it["enabled"]:
            return
        if it["kind"] == "sub":
            return self.open_child(i)
        if it["kind"] == "check":
            it["var"].set(it["off"] if it["var"].get() == it["on"] else it["on"])
        elif it["kind"] == "radio":
            it["var"].set(it["value"])
        cmd = it.get("cmd")
        close_all()
        if cmd:
            self.root.after(10, cmd)

    # ---- submenus
    def open_child(self, i):
        self.pending = None
        if not self.alive:
            return
        it = self.items[i]
        if self.child and self.child.alive:
            if self.child.menu is it["menu"]:
                return
            self.close_child()
        y0 = next(r[0] for r in self.rows if r[2] == i)
        self.child = _View(it["menu"], self.root, self.x + self.w - self.S(6), self.y + y0 - self.pad, self)
        self.hover = i
        self.draw()

    def close_child(self):
        self.pending = None
        if self.child:
            ch, self.child = self.child, None
            ch.close_child()
            if ch in _open:
                _open.remove(ch)
            ch.destroy()

    # ---- closing: a click anywhere outside every open menu closes them all
    @staticmethod
    def mouse_buttons():
        return tuple(bool(_GetAsyncKeyState(vk) & 0x8000) for vk in (1, 2, 4))

    def watch(self):
        if not self.alive:
            return
        now = self.mouse_buttons()
        pressed = any(n and not b for n, b in zip(now, self.buttons))
        self.buttons = now
        self.ticks = getattr(self, "ticks", 0) + 1
        if self.ticks % 10 == 0:              # pets keep re-asserting "topmost": stay above them
            for v in _open:
                try:
                    v.win.lift()
                    v.win.attributes("-topmost", True)
                except tk.TclError:
                    pass
        if pressed:
            sx, sy = sensors.cursor_pos()
            if not any(v.contains(sx, sy) for v in _open):
                close_all()
                return
        self.root.after(30, self.watch)

    def destroy(self):
        if not self.alive:
            return
        self.alive = False
        if self.child:
            self.close_child()
        try:
            self.win.destroy()
        except tk.TclError:
            pass
