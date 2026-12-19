"""toys.py - physical toys for the desktop pet.

Kinds (see KINDS): things to FETCH (ball, rubber duck, frisbee), things to EAT (cookie, donut, pizza),
something to DRINK (coffee: gives Clawd the zoomies) and a BALLOON to POP (it floats up and away).

Each Toy is its own small colour-keyed, topmost, non-activating tool window. It falls, bounces,
rolls, lands on window top edges and can be dragged & thrown by the user (the balloon floats instead).
Right-click a toy to put it away. The pet's behaviour (chasing, carrying, eating, popping) lives in
clawd.py: it sets toy.carrier, calls place() / launch() / bite() / pop(), and drives update(dt).

All coordinates are physical pixels (call sensors.enable_dpi_awareness() before creating Tk).
x is the toy's centre, y its BOTTOM. Standard library only. Public methods never raise.
"""
import ctypes
import math
import os
import random
import sys
import time
import tkinter as tk
import traceback
from collections import deque
from ctypes import wintypes as W

import sensors

DEBUG = bool(os.environ.get("CLAWD_DEBUG"))   # print swallowed exceptions to stderr
KEY = "#ff00fe"            # transparent colour key - never used in art
GRAVITY = 2600.0           # px/s^2 (same as the pet)
MAX_FALL = 4200.0
MAX_THROW = 3200.0
ROLL_STEP = math.pi / 4    # ball roll angle per animation frame

# kind -> (role, grid (cols, rows), menu label)
KINDS = {
    "ball":    ("fetch", (10, 8), "Ball"),
    "duck":    ("fetch", (10, 8), "Rubber duck"),
    "frisbee": ("fetch", (12, 5), "Frisbee"),
    "cookie":  ("eat",   (10, 8), "Cookie"),
    "donut":   ("eat",   (10, 8), "Donut"),
    "pizza":   ("eat",   (10, 8), "Pizza slice"),
    "coffee":  ("drink", (10, 8), "Coffee  (zoomies!)"),
    "balloon": ("pop",   (10, 16), "Balloon  (pop it!)"),
}

INK = "#2b2420"
BALL_A, BALL_A_DARK = "#e8483b", "#b9322a"
BALL_B, BALL_B_DARK = "#fff4e6", "#e3cfbb"
SHINE = "#ffffff"
DOUGH, DOUGH_LIGHT, DOUGH_EDGE = "#d9a05b", "#ecc082", "#8a5228"
CHIP = "#4a2a17"
CRUMB_COLORS = (DOUGH, DOUGH_LIGHT, DOUGH_EDGE, CHIP)
DUCK, DUCK_DARK, BEAK = "#ffd23f", "#e0a91a", "#f28a1e"
DISC, DISC_DARK, DISC_RING = "#3fa7f5", "#2276c2", "#bfe3ff"
FROST, FROST_LIGHT = "#f28fb8", "#f9c3da"
SPRINKLES = ("#ffffff", "#6c8ef0", "#ffd24d", "#4fb487")
CHEESE, CHEESE_LIGHT, PEPPERONI, CRUST = "#ffcc4d", "#ffe08a", "#c4372a", "#c98a45"
MUG, MUG_DARK, STEAM, COFFEE = "#d97757", "#b45d3e", "#e9e4df", "#6b3f22"
BALLOON_COLORS = (("#e8483b", "#b9322a"), ("#4a8ef0", "#2f62b5"), ("#f2c14e", "#c9952a"),
                  ("#4fb487", "#2f8762"), ("#f28fb8", "#c9618c"))
CONFETTI = ("#e8483b", "#4a8ef0", "#f2c14e", "#4fb487", "#f28fb8", "#ffffff")

# Per-kind physics.
_FOOD = {"rest": 0.0, "wall": 0.15, "roll_friction": 1100.0, "bounce_min": 1e9, "land_keep": 0.5}
PHYS = {
    "ball":    {"rest": 0.6, "wall": 0.6, "roll_friction": 260.0, "bounce_min": 230.0, "land_keep": 0.9},
    "duck":    {"rest": 0.35, "wall": 0.45, "roll_friction": 900.0, "bounce_min": 380.0, "land_keep": 0.6},
    "frisbee": {"rest": 0.15, "wall": 0.5, "roll_friction": 1500.0, "bounce_min": 700.0, "land_keep": 0.7,
                "glide": True},
    "cookie":  _FOOD,
    "donut":   dict(_FOOD, roll_friction=500.0, land_keep=0.7),   # it's a wheel. it rolls a little
    "pizza":   _FOOD,
    "coffee":  dict(_FOOD, wall=0.1, roll_friction=1600.0, land_keep=0.3),
    "balloon": {"rest": 0.3, "wall": 0.5, "roll_friction": 0.0, "bounce_min": 0.0, "land_keep": 0.0},
}

# ---------------------------------------------------------------- win32 bits (private instances)

_u32 = ctypes.WinDLL("user32")
_GetAncestor = _u32.GetAncestor
_GetAncestor.restype, _GetAncestor.argtypes = W.HWND, (W.HWND, W.UINT)
_GetWindowLong = _u32.GetWindowLongW
_GetWindowLong.restype, _GetWindowLong.argtypes = W.LONG, (W.HWND, ctypes.c_int)
_SetWindowLong = _u32.SetWindowLongW
_SetWindowLong.restype, _SetWindowLong.argtypes = W.LONG, (W.HWND, ctypes.c_int, W.LONG)
_SetWindowPos = _u32.SetWindowPos
_SetWindowPos.restype = W.BOOL
_SetWindowPos.argtypes = (W.HWND, W.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.UINT)
_GetAsyncKeyState = _u32.GetAsyncKeyState
_GetAsyncKeyState.restype, _GetAsyncKeyState.argtypes = ctypes.c_short, (ctypes.c_int,)
_GetSystemMetrics = _u32.GetSystemMetrics
_GetSystemMetrics.restype, _GetSystemMetrics.argtypes = ctypes.c_int, (ctypes.c_int,)
_HWND_TOPMOST = W.HWND(-1)
_SWP_TOP = 0x0001 | 0x0002 | 0x0010          # NOSIZE | NOMOVE | NOACTIVATE
_SWP_MOVE = 0x0001 | 0x0004 | 0x0010         # NOSIZE | NOZORDER | NOACTIVATE
_SWP_RESIZE = 0x0004 | 0x0010                # NOZORDER | NOACTIVATE
_WS_EX_TRANSPARENT, _WS_EX_LAYERED = 0x20, 0x80000
_WS_EX_TOOLWINDOW, _WS_EX_NOACTIVATE = 0x80, 0x08000000


def _oops():
    """Public methods swallow errors; with CLAWD_DEBUG set, show them."""
    if DEBUG:
        try:
            traceback.print_exc(file=sys.stderr)
        except Exception:
            pass


def _button_down():
    """Is the primary (left, or right when swapped) mouse button physically down?"""
    try:
        vk = 2 if _GetSystemMetrics(23) else 1   # SM_SWAPBUTTON
        return bool(_GetAsyncKeyState(vk) & 0x8000)
    except Exception:
        return True   # unknown: rely on Tk's ButtonRelease


def role_of(kind):
    return KINDS.get(kind, KINDS["ball"])[0]


# ---------------------------------------------------------------- pixel art (procedural, cached)

def _ellipse_mask(cols, rows, cx, cy, rx, ry):
    return {(c, r) for r in range(rows) for c in range(cols)
            if ((c + 0.5 - cx) / rx) ** 2 + ((r + 0.5 - cy) / ry) ** 2 <= 1.0}


def _outline(mask):
    return {(c, r) for c, r in mask
            if any((c + dc, r + dr) not in mask for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)))}


def _rows_art(rows, legend):
    """String art -> cells. '.' is empty."""
    return [(c, r, legend[ch]) for r, row in enumerate(rows) for c, ch in enumerate(row) if ch != "."]


def _bite(mask, bites):
    for bx, by, br in bites:
        mask = {(c, r) for c, r in mask if (c + 0.5 - bx) ** 2 + (r + 0.5 - by) ** 2 > br * br}
    return mask


def _ball_cells(frame, squash):
    """frame 0..3 = the ball's stripe turned 0/45/90/135 deg (it repeats every 180 deg); squash = bounce pose."""
    cols, rows = KINDS["ball"][1]
    cx = cols / 2
    rx, ry = (4.6, 3.0) if squash else (4.0, 4.0)
    cy = rows - ry
    mask = _ellipse_mask(cols, rows, cx, cy, rx, ry)
    edge = _outline(mask)
    a = frame * math.pi / 4
    ca, sa = math.cos(a), math.sin(a)
    hl = (int(cx - rx * 0.45), int(cy - ry * 0.5))
    out = []
    for c, r in mask:
        if (c, r) in edge:
            out.append((c, r, INK))
            continue
        dx, dy = (c + 0.5 - cx) / rx, (r + 0.5 - cy) / ry
        stripe = abs(dx * sa - dy * ca) < 0.3       # a band through the middle, rotated by frame
        shade = dx + dy > 0.55                       # lower-right is in shadow
        if (c, r) == hl:
            col = SHINE
        elif stripe:
            col = BALL_B_DARK if shade else BALL_B
        else:
            col = BALL_A_DARK if shade else BALL_A
        out.append((c, r, col))
    return out


_DUCK = [
    ".....kkk..",
    "....kyyyk.",
    "....kykyoo",
    "k...kyyyk.",
    "kk.kyyyyk.",
    "kyyyyddyyk",
    "kyyyyyyyyk",
    ".kkkkkkkk.",
]
_DUCK_SQUASH = [
    "..........",
    ".....kkk..",
    "....kykyoo",
    "kk.kyyyyk.",
    "kyyyyyyyyk",
    "kyyyyddyyk",
    "kyyyyyyyyk",
    ".kkkkkkkk.",
]


def _duck_cells(frame, squash):
    rows = _DUCK_SQUASH if squash else _DUCK
    if frame % 2 and not squash:   # waddle: flip the art (faces the other way)
        rows = [row[::-1] for row in rows]
    return _rows_art(rows, {"k": INK, "y": DUCK, "d": DUCK_DARK, "o": BEAK})


def _frisbee_cells(frame):
    cols, rows = KINDS["frisbee"][1]
    cx, cy = cols / 2, rows - 2.5
    mask = _ellipse_mask(cols, rows, cx, cy, 5.8, 2.4)
    edge = _outline(mask)
    ring = _outline(_ellipse_mask(cols, rows, cx, cy - 0.3, 3.4, 1.3))
    spots = [(cx - 3, cy - 0.6), (cx, cy - 1.2), (cx + 3, cy - 0.6), (cx, cy + 0.6)]
    sx, sy = spots[frame % 4]
    out = []
    for c, r in mask:
        if (c, r) in edge:
            col = INK
        elif abs(c + 0.5 - sx) < 1 and abs(r + 0.5 - sy) < 0.6:
            col = SHINE
        elif (c, r) in ring:
            col = DISC_RING
        elif r + 0.5 > cy + 0.7:
            col = DISC_DARK
        else:
            col = DISC
        out.append((c, r, col))
    return out


_BITES = {   # cumulative circles (cx, cy, r) removed from round food, in cells
    1: ((9.0, 0.8, 2.4),),
    2: ((9.0, 0.8, 2.4), (9.6, 4.2, 3.0), (8.6, 7.6, 2.2)),
}
_PIZZA_BITES = {   # pizza is eaten from the tip
    1: ((10.2, 7.9, 2.8),),
    2: ((10.2, 7.9, 2.8), (7.2, 8.4, 2.9)),
}
_CRUMBS = [(3, 6, DOUGH_EDGE), (4, 6, DOUGH), (4, 7, DOUGH_EDGE), (3, 7, DOUGH_EDGE), (4, 5, DOUGH_LIGHT),
           (6, 7, DOUGH), (7, 7, DOUGH_EDGE), (1, 7, CHIP), (6, 6, CHIP)]
_CHIPS = ((3, 2), (6, 3), (4, 5), (2, 4), (6, 6), (5, 1))
_SPRINKLE_AT = {(3, 2): 0, (6, 1): 1, (7, 3): 2, (2, 3): 3, (5, 1): 2, (4, 3): 1}


def _cookie_cells(stage):
    cols, rows = KINDS["cookie"][1]
    cx, cy = cols / 2, rows - 4.0
    if stage >= 3:   # crumbs
        return list(_CRUMBS)
    mask = _bite(_ellipse_mask(cols, rows, cx, cy, 4.0, 4.0), _BITES.get(stage, ()))
    edge = _outline(mask)
    out = []
    for c, r in mask:
        dx, dy = c + 0.5 - cx, r + 0.5 - cy
        if (c, r) in edge:
            col = DOUGH_EDGE
        elif (c, r) in _CHIPS:
            col = CHIP
        elif dx + dy < -2.5:
            col = DOUGH_LIGHT
        else:
            col = DOUGH
        out.append((c, r, col))
    return out


def _donut_cells(stage):
    cols, rows = KINDS["donut"][1]
    if stage >= 3:
        return [(c, r, FROST if col == DOUGH_LIGHT else col) for c, r, col in _CRUMBS]
    cx, cy = cols / 2, rows - 3.5
    outer = _bite(_ellipse_mask(cols, rows, cx, cy, 4.6, 3.5), _BITES.get(stage, ()))
    hole = _ellipse_mask(cols, rows, cx, cy - 0.3, 1.4, 0.9)
    mask = outer - hole
    edge = _outline(outer) & mask                        # outer rim only; the hole gets a softer rim
    out = []
    for c, r in mask:
        frosted = r + 0.5 - cy < 1.4 + 0.5 * math.sin(c * 1.9)     # wavy frosting on top
        if (c, r) in edge:
            col = DOUGH_EDGE
        elif any((c + dc, r + dr) in hole for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1))):
            col = "#c9618c" if frosted else DOUGH_EDGE
        elif frosted:
            if (c, r) in _SPRINKLE_AT:
                col = SPRINKLES[_SPRINKLE_AT[(c, r)]]
            else:
                col = FROST_LIGHT if (c + 0.5 - cx) + (r + 0.5 - cy) < -3 else FROST
        else:
            col = DOUGH
        out.append((c, r, col))
    return out


def _pizza_cells(stage):
    cols, rows = KINDS["pizza"][1]
    if stage >= 3:
        return [(c, r, CHEESE if col == DOUGH_LIGHT else col) for c, r, col in _CRUMBS]
    mask = {(c, r) for r in range(rows) for c in range(cols) if c + 0.5 <= (r + 1) * cols / rows}
    mask = _bite(mask, _PIZZA_BITES.get(stage, ()))
    edge = _outline(mask)
    pep = ((3.4, 5.4, 0.95), (6.6, 6.4, 0.9), (2.6, 2.9, 0.75))
    out = []
    for c, r in mask:
        if (c, r) in edge:
            col = DOUGH_EDGE
        elif c <= 1:
            col = CRUST
        elif any((c + 0.5 - px) ** 2 + (r + 0.5 - py) ** 2 <= pr * pr for px, py, pr in pep):
            col = PEPPERONI
        elif c + r < 6:
            col = CHEESE_LIGHT
        else:
            col = CHEESE
        out.append((c, r, col))
    return out


_MUG = [
    "..........",
    "..........",
    "kkkkkkk...",
    "kmmmmmkkk.",
    "kmmwmmk.k.",
    "kmmmmmk.k.",
    "kdddddkkk.",
    ".kkkkk....",
]
_STEAM = {0: ((1, 1), (2, 0), (4, 1), (5, 0)), 1: ((2, 1), (1, 0), (5, 1), (4, 0))}


def _coffee_cells(frame, stage):
    out = _rows_art(_MUG, {"k": INK, "m": MUG, "d": MUG_DARK, "w": SHINE})
    wisps = 2 if stage == 0 else (1 if stage == 1 else 0)
    for i, (c, r) in enumerate(_STEAM[frame % 2]):
        if i // 2 < wisps:
            out.append((c, r, STEAM))
    return out


def _balloon_cells(frame, colors):
    cols, rows = KINDS["balloon"][1]
    body, dark = colors
    cx, cy = cols / 2, 4.8
    mask = _ellipse_mask(cols, rows, cx, cy, 3.7, 4.4)
    edge = _outline(mask)
    out = []
    for c, r in mask:
        if (c, r) in edge:
            col = INK
        elif (c, r) in ((3, 2), (3, 3), (4, 1)):
            col = SHINE
        elif (c + 0.5 - cx) + (r + 0.5 - cy) > 2.6:
            col = dark
        else:
            col = body
        out.append((c, r, col))
    out += [(4, 9, dark), (5, 9, dark), (4, 10, INK)]
    string = ((4, 11), (5, 12), (5, 13), (4, 14), (4, 15)) if frame % 2 else ((5, 11), (4, 12), (4, 13), (5, 14), (5, 15))
    out += [(c, r, "#6b625c") for c, r in string]
    return out


_ART = {}


def _art(kind, frame, stage, squash, colors=None):
    key = (kind, frame, stage, squash, colors)
    if key not in _ART:
        if kind == "ball":
            cells = _ball_cells(frame, squash)
        elif kind == "duck":
            cells = _duck_cells(frame, squash)
        elif kind == "frisbee":
            cells = _frisbee_cells(frame)
        elif kind == "donut":
            cells = _donut_cells(stage)
        elif kind == "pizza":
            cells = _pizza_cells(stage)
        elif kind == "coffee":
            cells = _coffee_cells(frame, stage)
        elif kind == "balloon":
            cells = _balloon_cells(frame, colors)
        else:
            cells = _cookie_cells(stage)
        _ART[key] = cells
    return _ART[key]


# ---------------------------------------------------------------- the toy

class Toy:
    """A throwable, fetchable, edible (or poppable) desktop toy. See module docstring."""

    def __init__(self, root, kind, x, y, scale=5, exclude_hwnds=lambda: []):
        self.root = root
        self.kind = kind if kind in KINDS else "ball"
        self.role, (self.cols, self.rows), self.label = KINDS[self.kind]
        self.S = max(1, int(scale))
        self.exclude_hwnds = exclude_hwnds
        self.phys = PHYS[self.kind]
        self.radius = self.cols / 2 - 1            # half the sprite width in cells (walls / edge tests)
        self.x, self.y = float(x), float(y)
        self.vx = self.vy = 0.0
        self.on_ground = False
        self.held = False
        self.carrier = None
        self.alive = True
        self.popped = self.escaped = False         # balloon endings
        self.on_grab = None
        self.on_drop = None
        self.on_land = None                        # fn(toy, impact) - e.g. a squeak
        self.touched = time.perf_counter()         # last time anyone (human or pet) handled it
        self.colors = random.choice(BALLOON_COLORS) if self.kind == "balloon" else None

        self._hwnd = 0
        self._mode = "air"                 # air | ground | held | carried | burst | dead
        self._surface = None               # None = floor, else dict for a window top edge
        self._plats = []
        self._vscreen = sensors.virtual_screen()
        self._now = time.perf_counter()
        self._t0 = self._now
        self._phase = random.uniform(0, 6.28)
        self._next_plats = 0.0
        self._next_floor = 0.0
        self._next_top = self._now + 2.0
        self._press = None
        self._samples = deque()
        self._roll = 0.0                   # ball roll angle (rad)
        self._squash_until = 0.0
        self._stage = 0                    # food bite stage 0..3
        self._drawn = None
        self._pos = None
        self._after = None
        self._burst = []
        self._parts = []
        self._parts_dirty = False

        win = self.win = tk.Toplevel(root)
        win.title("")                      # untitled: never counted as a platform/occluder by sensors
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=KEY)
        win.attributes("-transparentcolor", KEY)
        self.W, self.H = self.cols * self.S, self.rows * self.S
        self.canvas = tk.Canvas(win, width=self.W, height=self.H, bg=KEY, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        win.geometry(f"{self.W}x{self.H}+{self._wx()}+{self._wy()}")
        self._pos = (self._wx(), self._wy())
        win.update_idletasks()
        try:
            self._hwnd = int(_GetAncestor(self.canvas.winfo_id(), 2) or self.canvas.winfo_id())
            ex = _GetWindowLong(self._hwnd, -20)
            _SetWindowLong(self._hwnd, -20, ex | _WS_EX_TOOLWINDOW | _WS_EX_NOACTIVATE)
        except Exception:
            _oops()
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_motion)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Button-3>", self._on_menu)
        self._refresh_plats()
        self._render()

    # ------------------------------------------------------------ public

    @property
    def hwnd(self) -> int:
        return self._hwnd

    def center(self):
        """Screen centre of the toy's body (for a balloon: the balloon, not the string)."""
        if self.kind == "balloon":
            return self.x, self.y - self.H + 4.8 * self.S
        return self.x, self.y - self.H / 2

    def place(self, x, y):
        """Teleport (used while carried). Moves the window immediately."""
        try:
            if not self.alive:
                return
            self.x, self.y = float(x), float(y)
            self.touched = time.perf_counter()
            if self.carrier is None and not self.held:
                self._go_air(0.0, 0.0)
            self._move()
        except Exception:
            _oops()

    def launch(self, vx, vy):
        """Throw it (the pet dropping or tossing it). Clears carrier."""
        try:
            if not self.alive:
                return
            self.carrier = None
            self.held = False
            self._press = None
            self.touched = time.perf_counter()
            self._go_air(float(vx), float(vy))
        except Exception:
            _oops()

    def bite(self) -> bool:
        """Food / drink: eat (sip) the next stage. True when it is all gone (it then bursts into crumbs)."""
        try:
            if self.role not in ("eat", "drink") or not self.alive:
                return False
            self.touched = time.perf_counter()
            if self._stage < 3:
                self._stage += 1
                self._crumbs(4)
                self._render()
                return False
            self._start_burst()
            return True
        except Exception:
            return False

    def pop(self):
        """Balloon: POP! (confetti, then gone)."""
        try:
            if not self.alive:
                return
            self.popped = True
            self._start_burst()
        except Exception:
            _oops()

    def poof(self):
        """Put it away: a little sparkle and it's gone."""
        try:
            if not self.alive:
                return
            self._start_burst(poof=True)
        except Exception:
            self.destroy()

    def update(self, dt):
        """Physics + redraw; call ~30-40 fps."""
        try:
            if not self.alive:
                return
            self._now = now = time.perf_counter()
            dt = min(max(float(dt), 0.0), 0.05)
            if self.held:
                self.touched = now
                if not _button_down():          # missed button-up (released off-window etc.)
                    self._release()
                else:
                    self._drag_to(sensors.cursor_pos())
            if self.held:
                self._mode = "held"
            elif self.carrier is not None:
                self._mode = "carried"
                self.on_ground = False
                self._surface = None
                self.vx = self.vy = 0.0
            else:
                if self._mode in ("carried", "held"):   # carrier let go without launch(): just drop
                    self._go_air(0.0, 0.0)
                if self.kind == "balloon":
                    self._float_step(dt)
                    if not self.alive:
                        return
                elif self._mode == "air":
                    if now >= self._next_plats:
                        self._refresh_plats()
                    self._air_step(dt)
                else:
                    self._ground_step(dt)
            self._step_parts(dt)
            force = now >= self._next_top
            if force:                           # stay above other topmost windows; re-sync position
                self._next_top = now + 2.0
                self._raise()
            self._render()
            self._move(force)
        except Exception:
            _oops()

    def destroy(self):
        try:
            self.alive = False
            self._mode = "dead"
            self.held = False
            self.carrier = None
            if self._after is not None:
                try:
                    self.root.after_cancel(self._after)
                except Exception:
                    _oops()
                self._after = None
            w, self.win = getattr(self, "win", None), None
            if w is not None:
                w.destroy()
        except Exception:
            _oops()

    # ------------------------------------------------------------ geometry

    def _wx(self):
        return int(round(self.x - self.W / 2))

    def _wy(self):
        return int(round(self.y - self.H))

    def _move(self, force=False):
        """Move the window now. SetWindowPos rather than `wm geometry`: Tk applies geometry lazily at idle,
        and any SetWindowPos (e.g. a topmost re-assert) landing in between makes Tk forget the request."""
        if self.win is None:
            return
        pos = (self._wx(), self._wy())
        if pos != self._pos or force:
            self._pos = pos
            if not (self._hwnd and _SetWindowPos(self._hwnd, None, pos[0], pos[1], 0, 0, _SWP_MOVE)):
                self.win.geometry(f"+{pos[0]}+{pos[1]}")

    def _raise(self):
        if self._hwnd:
            _SetWindowPos(self._hwnd, _HWND_TOPMOST, 0, 0, 0, 0, _SWP_TOP)

    # ------------------------------------------------------------ physics

    def _refresh_plats(self):
        self._next_plats = self._now + 0.25
        try:
            excl = list(self.exclude_hwnds() or [])
        except Exception:
            excl = []
        self._plats = sensors.window_platforms(excl + [self._hwnd])
        self._vscreen = sensors.virtual_screen()

    def _go_air(self, vx, vy):
        self._mode = "air"
        self._surface = None
        self.on_ground = False
        self.vx, self.vy = vx, vy
        self._next_plats = 0.0

    def _float_step(self, dt):
        """Balloon: drifts up and sways; bumps off the floor and walls; floats away off the top of the screen."""
        self._mode = "air"
        self.on_ground = False
        self.vy += -90.0 * dt                         # buoyancy...
        self.vy -= self.vy * min(1.0, 2.2 * dt)       # ...against a lot of air drag: rises ~40 px/s
        self.vx += math.sin((self._now - self._t0) * 1.3 + self._phase) * 40.0 * dt
        self.vx -= self.vx * min(1.0, 1.4 * dt)
        nx, ny = self.x + self.vx * dt, self.y + self.vy * dt
        r = self.radius * self.S
        vl, vt, vr, _ = self._vscreen
        if nx < vl + r:
            nx, self.vx = vl + r, abs(self.vx) * 0.5
        elif nx > vr - r:
            nx, self.vx = vr - r, -abs(self.vx) * 0.5
        floor = sensors.work_area(nx, ny - self.H / 2)[3]
        if ny > floor:
            ny, self.vy = float(floor), -abs(self.vy) * 0.3
        self.x, self.y = nx, ny
        if self.y < vt:                               # all of it (string too) is above the screen: gone
            self.escaped = True
            self.destroy()

    def _air_step(self, dt):
        S, ph = self.S, self.phys
        r = self.radius * S
        g = GRAVITY
        if ph.get("glide") and abs(self.vx) > 250:    # frisbee: lift while it's flying fast
            g = GRAVITY * 0.3
            self.vx *= 1 - 0.35 * dt
            self._spin(0.6)
        self.vy = min(self.vy + g * dt, MAX_FALL)
        self.vx *= 1 - 0.12 * dt                      # a little air drag
        ox, oy = self.x, self.y
        nx, ny = ox + self.vx * dt, oy + self.vy * dt
        vl, vt, vr, _ = self._vscreen
        if nx < vl + r:
            nx, self.vx = vl + r, abs(self.vx) * ph["wall"]
        elif nx > vr - r:
            nx, self.vx = vr - r, -abs(self.vx) * ph["wall"]
        if ny - self.H < vt and self.vy < 0:          # ceiling
            ny, self.vy = vt + self.H, -self.vy * max(ph["wall"], 0.2)
        if self.kind == "ball":
            self._spin(self.vx * dt / r * 0.5)          # lazy spin in flight
        if self.vy > 0:
            floor = sensors.work_area(nx, min(oy, ny) - 2)[3]
            best = None
            for seg in self._plats:
                h, py, x1, x2 = seg
                if oy <= py + 1 and ny >= py and x1 + S <= nx <= x2 - S and py < floor:
                    if best is None or py < best[1]:
                        best = seg
            if best:
                self.x, self.y = nx, float(best[1])
                return self._landed(best)
            if ny >= floor:
                self.x, self.y = nx, float(floor)
                return self._landed(None)
        self.x, self.y = nx, ny

    def _spin(self, d):
        """Advance the roll angle; capped below one frame per update so fast rolls never alias backwards."""
        cap = ROLL_STEP * 0.95
        self._roll += max(-cap, min(cap, d))

    def _landed(self, seg):
        impact, ph = self.vy, self.phys
        if impact > 300 and self.on_land is not None:
            try:
                self.on_land(self, impact)
            except Exception:
                _oops()
        if impact > ph["bounce_min"]:                  # ball: boing
            self.vy = -impact * ph["rest"]
            self.vx *= 0.88
            if impact > 700:
                self._squash_until = self._now + 0.07
            return
        if seg:
            r = sensors.window_rect(seg[0]) or (seg[2], seg[1], seg[3], seg[1] + 100)
            self._surface = {"hwnd": seg[0], "rect": r, "x1": seg[2], "x2": seg[3],
                             "next_rect": 0.0, "next_check": self._now + 0.25}
        else:
            self._surface = None
        if self.role != "fetch" and impact > 500:
            self._squash_until = self._now + 0.05
        self._mode = "ground"
        self.on_ground = True
        self.vy = 0.0
        self.vx *= ph["land_keep"]
        self._next_floor = self._now + 0.15

    def _find_seg(self, hwnd):
        for seg in self._plats:
            h, py, x1, x2 = seg
            if h == hwnd and abs(py - self.y) <= 8 and x1 - 2 <= self.x <= x2 + 2:
                return seg
        return None

    def _ground_step(self, dt):
        now, s, ph = self._now, self._surface, self.phys
        if s:
            if now >= s["next_rect"]:                  # ride along when the window moves
                s["next_rect"] = now + 0.04
                r = sensors.window_rect(s["hwnd"])
                if r is None:
                    return self._go_air(self.vx, 0.0)
                dx = r[0] - s["rect"][0]
                if dx:
                    self.x += dx
                    s["x1"] += dx
                    s["x2"] += dx
                self.y = float(r[1])
                s["rect"] = r
            if now >= s["next_check"]:                 # edge still visible under the toy?
                s["next_check"] = now + 0.25
                self._refresh_plats()
                seg = self._find_seg(s["hwnd"])
                if seg is None:
                    return self._go_air(self.vx, 0.0)
                s["x1"], s["x2"] = seg[2], seg[3]
        elif now >= self._next_floor:
            self._next_floor = now + (0.12 if self.vx else 0.5)
            fy = sensors.work_area(self.x, self.y - 5)[3]
            if fy > self.y + 2:
                return self._go_air(self.vx, 0.0)
            self.y = float(fy)
        if not self.vx:
            return
        f = ph["roll_friction"] * dt                   # rolling / sliding friction
        self.vx = 0.0 if abs(self.vx) <= f + 4 else self.vx - math.copysign(f, self.vx)
        nx = self.x + self.vx * dt
        if self.kind in ("ball", "donut"):
            self._spin((nx - self.x) / (self.radius * self.S))
        if s:
            if nx < s["x1"] or nx > s["x2"]:           # rolled off the end of the edge
                self.x = nx
                return self._go_air(self.vx, 0.0)
        r = self.radius * self.S
        vl, _, vr, _ = self._vscreen
        if nx < vl + r:
            nx, self.vx = vl + r, abs(self.vx) * ph["wall"]
        elif nx > vr - r:
            nx, self.vx = vr - r, -abs(self.vx) * ph["wall"]
        self.x = nx

    # ------------------------------------------------------------ input

    def _on_press(self, _e):
        try:
            if not self.alive or self._mode == "burst":
                return
            cx, cy = sensors.cursor_pos()
            self._press = (cx - self.x, cy - self.y)
            self.held = True
            self.carrier = None
            self._mode = "held"
            self._surface = None
            self.on_ground = False
            self.vx = self.vy = 0.0
            self.touched = time.perf_counter()
            self._samples.clear()
            self._samples.append((time.perf_counter(), self.x, self.y))
            self._raise()
            self._call(self.on_grab)
        except Exception:
            _oops()

    def _on_motion(self, _e):
        try:
            if self.held:
                self._drag_to(sensors.cursor_pos())
                self._move()
        except Exception:
            _oops()

    def _on_release(self, _e):
        try:
            if self.held:
                self._release()
        except Exception:
            _oops()

    def _on_menu(self, _e):
        try:
            if not self.alive or self._mode == "burst":
                return
            m = tk.Menu(self.root, tearoff=0)
            m.add_command(label=self.label.split("  ")[0], state="disabled")
            m.add_separator()
            m.add_command(label="Put it away", command=self.poof)
            m.tk_popup(*sensors.cursor_pos())
        except Exception:
            _oops()

    def _drag_to(self, cur):
        if not self._press:
            return
        now = time.perf_counter()
        self.x, self.y = cur[0] - self._press[0], cur[1] - self._press[1]
        self._samples.append((now, self.x, self.y))
        while len(self._samples) > 2 and now - self._samples[0][0] > 0.1:
            self._samples.popleft()

    def _release(self):
        now = time.perf_counter()
        self._drag_to(sensors.cursor_pos())
        vx = vy = 0.0
        if len(self._samples) >= 2:
            t0, x0, y0 = self._samples[0]
            t1, x1, y1 = self._samples[-1]
            if t1 - t0 > 0.01 and now - t1 < 0.08:
                vx, vy = (x1 - x0) / (t1 - t0), (y1 - y0) / (t1 - t0)
        sp = math.hypot(vx, vy)
        if sp > MAX_THROW:
            vx, vy = vx * MAX_THROW / sp, vy * MAX_THROW / sp
        self.held = False
        self._press = None
        self._samples.clear()
        self.touched = now
        self._go_air(vx, vy)
        self._call(self.on_drop)

    def _call(self, fn):
        if fn is not None:
            try:
                fn(self)
            except Exception:
                _oops()

    # ------------------------------------------------------------ drawing

    def _frame(self):
        if self.kind in ("ball", "frisbee", "donut"):
            return int(math.floor(self._roll / ROLL_STEP)) % 4
        if self.kind == "duck":
            return 1 if self.vx < -30 else (0 if self.vx > 30 else (self._drawn[0] if self._drawn else 0))
        if self.kind in ("coffee", "balloon"):
            return int((self._now - self._t0) * 3) % 2
        return 0

    def _render(self):
        if self.win is None or self._mode == "burst":
            return
        squash = self._now < self._squash_until and self._mode != "carried"
        frame = self._frame()
        if self.kind == "donut":
            frame = 0          # the frosting stays on top (it slides rather than visibly spinning)
        key = (frame, self._stage, squash)
        if key != self._drawn:
            self._drawn = key
            self._draw_art(frame, squash)
        self._draw_parts()

    def _draw_art(self, frame, squash):
        c, S = self.canvas, self.S
        c.delete("art")
        for col, row, color in _art(self.kind, frame, self._stage, squash, self.colors):
            x, y = col * S, row * S
            c.create_rectangle(x, y, x + S, y + S, fill=color, outline="", width=0, tags="art")
        c.tag_raise("part")

    # ------------------------------------------------------------ crumbs

    def _crumb_colors(self):
        if self.kind == "coffee":
            return (COFFEE, STEAM, MUG)
        if self.kind == "donut":
            return (DOUGH, FROST, DOUGH_EDGE) + SPRINKLES
        if self.kind == "pizza":
            return (CHEESE, CRUST, PEPPERONI)
        if self.kind == "balloon":
            return self.colors + CONFETTI
        return CRUMB_COLORS

    def _crumbs(self, n):
        """A few crumbs that drop from a bite (particles inside our own window)."""
        S = self.S
        cols = self._crumb_colors()
        for _ in range(n):
            self._parts.append({"x": random.uniform(6, 8.5) * S, "y": random.uniform(1, 3.5) * S,
                                "vx": random.uniform(-40, 60), "vy": random.uniform(-160, -40),
                                "c": random.choice(cols), "s": max(2, S * 3 // 5), "age": 0.0})

    def _step_parts(self, dt):
        if not self._parts:
            return
        alive = []
        for p in self._parts:
            p["age"] += dt
            p["vy"] += GRAVITY * 0.5 * dt
            p["x"] += p["vx"] * dt
            p["y"] += p["vy"] * dt
            if p["y"] + p["s"] >= self.H:
                p["y"], p["vy"], p["vx"] = self.H - p["s"], 0.0, 0.0
            if p["age"] < 0.6:
                alive.append(p)
        self._parts = alive
        self._parts_dirty = True

    def _draw_parts(self):
        if not self._parts_dirty:
            return
        self._parts_dirty = False
        c = self.canvas
        c.delete("part")
        for p in self._parts:
            x, y = int(p["x"]), int(p["y"])
            c.create_rectangle(x, y, x + p["s"], y + p["s"], fill=p["c"], outline="", width=0, tags="part")

    def _start_burst(self, poof=False):
        """Final bite / pop / put away: particles fly out, then the window goes away by itself."""
        self.alive = False
        self.held = False
        self.carrier = None
        self._mode = "burst"
        if self.win is None:
            return
        try:   # click-through while the crumbs fly
            ex = _GetWindowLong(self._hwnd, -20)
            _SetWindowLong(self._hwnd, -20, ex | _WS_EX_TRANSPARENT | _WS_EX_LAYERED)
        except Exception:
            _oops()
        S = self.S
        self._bw, self._bh = 28 * S, max(18, self.rows + 6) * S
        cx_s, cy_s = self.center()
        bottom = cy_s + 3 * S if self.kind == "balloon" else self.y
        bx, by = int(round(self.x - self._bw / 2)), int(round(bottom - self._bh))
        self.canvas.config(width=self._bw, height=self._bh)
        if not (self._hwnd and _SetWindowPos(self._hwnd, None, bx, by, self._bw, self._bh, _SWP_RESIZE)):
            self.win.geometry(f"{self._bw}x{self._bh}+{bx}+{by}")
        if poof:
            cols, n, lo, hi, fan = ("#ffffff", "#ffd24d", "#cfc8c2"), 12, 60, 180, (0.0, 2 * math.pi)
        elif self.kind == "balloon":
            cols, n, lo, hi, fan = self._crumb_colors(), 22, 150, 420, (0.0, 2 * math.pi)
        else:
            cols, n, lo, hi, fan = self._crumb_colors(), 14, 110, 280, (math.pi * 1.15, math.pi * 1.85)
        self._burst = []
        cx = self._bw / 2
        start_y = self._bh - 3 * S if self.kind == "balloon" else self._bh - random.uniform(1, 4) * S
        for _ in range(n):
            ang = random.uniform(*fan)
            sp = random.uniform(lo, hi)
            self._burst.append({"x": cx + random.uniform(-2, 2) * S, "y": start_y - random.uniform(0, 2) * S,
                                "vx": math.cos(ang) * sp, "vy": math.sin(ang) * sp,
                                "c": random.choice(cols), "s": random.choice((S // 2 or 1, S * 3 // 4 or 1, S))})
        self._burst_poof = poof
        self._burst_t0 = self._burst_last = time.perf_counter()
        self._burst_tick()

    def _burst_tick(self):
        self._after = None
        try:
            if self.win is None:
                return
            now = time.perf_counter()
            dt, self._burst_last = min(now - self._burst_last, 0.05), now
            age = now - self._burst_t0
            if age > 0.75:
                return self.destroy()
            c = self.canvas
            c.delete("all")
            floor = self._bh
            grav = GRAVITY * (0.05 if self._burst_poof else 0.6)
            for p in self._burst:
                p["vy"] += grav * dt
                p["vx"] *= 1 - min(1.0, 3.0 * dt)
                p["x"] += p["vx"] * dt
                p["y"] += p["vy"] * dt
                if p["y"] + p["s"] >= floor:
                    p["y"], p["vy"], p["vx"] = floor - p["s"], -p["vy"] * 0.3, p["vx"] * 0.6
                if age > 0.5 and int(age * 20) % 2:   # blink out
                    continue
                x, y = int(p["x"]), int(p["y"])
                c.create_rectangle(x, y, x + p["s"], y + p["s"], fill=p["c"], outline="", width=0)
            self._after = self.root.after(30, self._burst_tick)
        except Exception:
            self.destroy()
