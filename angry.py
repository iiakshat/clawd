"""angry.py - an "Angry Birds"-style level for the desktop pet: fling Clawd from a slingshot at towers of bugs.

    lvl = AngryLevel(root, scale=5, exclude_hwnds=lambda: [pet.hwnd])   # pets are kept above the overlay
    # loaded: put the pet's feet at lvl.sling.  While the user drags it (pull = pet offset from sling):
    lvl.aim((dx, dy))                       # bands + dotted trajectory; lvl.clamp_pull(p) gives the capped pull
    # on release:
    vx, vy = lvl.launch_velocity((dx, dy)); lvl.aim(None)
    # every frame while the pet flies (after its own air_step moved it):
    vx, vy, events = lvl.collide((l, t, r, b), vx, vy, dt)
    events += lvl.update(dt)                # always, every frame (~30-40 fps)

Events: ("hit", x, y, material) ("break", x, y, material) ("squash", x, y, points) ("clear", level, score)
and ("rest", x, y, material) once per shot when the pet has come to rest on top of a block (the pet's own
physics only knows the floor/windows, so the caller should end the shot on "rest" or when the pet lands).

The level lives on one full-virtual-screen, colour-keyed, click-through, non-activating overlay window (the
arena.py technique).  The pet stays its own window: angry.py owns slingshot, blocks, bugs, scoring and drawing,
and only tells the pet how collisions change its velocity.  Blocks are axis-aligned boxes (no rotation):
gravity, stacking with friction, restitution, sleeping when at rest, a little "slide off the edge" when a block
loses support under its centre, sub-stepped so nothing tunnels.  Coordinates are physical screen pixels (the
process is per-monitor DPI aware).  Standard library only (+ sensors.py).  No public method raises.
"""
import ctypes
import math
import random
import time
import tkinter as tk
from ctypes import wintypes as W

import sensors

KEY = "#ff00fe"            # transparent colour key - never drawn

GRAVITY = 2600.0           # px/s^2 (same as the pet)
MAX_LAUNCH = 3600.0        # px/s hard cap on the launch speed
PULL_CELLS = 32            # max pull = 32 cells (160 px at scale 5)
PET_MASS = 60.0            # in "cell" mass units (a 3x12 wood pillar is 36)
SQUASH_V = 350.0           # bugs pop when hit faster than this (px/s)...
STOMP_V = 140.0            # ...or when the pet comes down on top of them at least this fast
FALL_KILL = 120.0          # ...or when they fall further than this (px)
WAKE_V = 90.0              # impacts slower than this don't wake a sleeping block
SLEEP_V = 20.0             # px/s - slower than this while supported...
SLEEP_T = 0.3              # ...for this long -> sleep
MAX_BODY_V = 2800.0
TIP_V = 170.0              # sideways slide speed of a block whose centre has lost its support
EPS = 1e-4

# material table: density (mass per cell^2), hp, damage = (impact speed - t0) / k, restitution, friction, points
MATS = {
    "glass": {"density": 0.45, "hp": 1.0, "t0": 200.0, "k": 250.0, "e": 0.2, "mu": 0.4, "pts": 50,
              "debris": ("#ffffff", "#d6f1ff", "#a6dcf6", "#6fb6de")},
    "wood": {"density": 1.0, "hp": 3.0, "t0": 600.0, "k": 450.0, "e": 0.25, "mu": 0.6, "pts": 100,
             "debris": ("#e0a666", "#c4803f", "#93562a", "#6b3d1c")},
    "stone": {"density": 3.2, "hp": 8.0, "t0": 1150.0, "k": 420.0, "e": 0.3, "mu": 0.7, "pts": 300,
              "debris": ("#c9ccd2", "#9b9ea6", "#6c6f77", "#4a4d54")},
    "bug": {"density": 0.12, "hp": 1.0, "t0": 1e9, "k": 1.0, "e": 0.1, "mu": 0.8, "pts": 500,
            "debris": ("#b4f08a", "#63c742", "#3f9a2b")},
}

POOF_COLS = ("#ffffff", "#ecfbe2", "#c6eeb0")
CONFETTI = ("#ff5fa2", "#ffd23f", "#4fd1c5", "#7fb2ff", "#ffffff", "#d97757")
PART_EDGE = "#20160f"

BUG_W, BUG_H = 12, 9       # bug collision box in cells (antennae stick out 2 cells above it)
PILLAR_W, PILLAR_H, PLANK_H = 3, 12, 3
MAX_BLOCKS = 26

# ---------------------------------------------------------------- win32

try:
    _u32 = ctypes.WinDLL("user32")
    _GetWindowLong = _u32.GetWindowLongW
    _GetWindowLong.restype, _GetWindowLong.argtypes = W.LONG, (W.HWND, ctypes.c_int)
    _SetWindowLong = _u32.SetWindowLongW
    _SetWindowLong.restype, _SetWindowLong.argtypes = W.LONG, (W.HWND, ctypes.c_int, W.LONG)
    _SetWindowPos = _u32.SetWindowPos
    _SetWindowPos.restype = W.BOOL
    _SetWindowPos.argtypes = (W.HWND, W.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.UINT)
    _ShowWindow = _u32.ShowWindow
    _ShowWindow.restype, _ShowWindow.argtypes = W.BOOL, (W.HWND, ctypes.c_int)
    _GetAncestor = _u32.GetAncestor
    _GetAncestor.restype, _GetAncestor.argtypes = W.HWND, (W.HWND, W.UINT)
except Exception:  # pragma: no cover - non-Windows
    _u32 = None

GWL_EXSTYLE = -20
EX_CLICK_THROUGH = 0x80000 | 0x20 | 0x80 | 0x08000000   # LAYERED | TRANSPARENT | TOOLWINDOW | NOACTIVATE
HWND_TOPMOST = -1
SWP_FLAGS_SHOW = 0x0001 | 0x0002 | 0x0010 | 0x0040      # NOSIZE | NOMOVE | NOACTIVATE | SHOWWINDOW
SWP_FLAGS_RAISE = 0x0001 | 0x0002 | 0x0010              # NOSIZE | NOMOVE | NOACTIVATE
SW_HIDE = 0

# ---------------------------------------------------------------- colours


def _rgb(c):
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _hex(r, g, b):
    s = "#%02x%02x%02x" % (max(0, min(255, int(r))), max(0, min(255, int(g))), max(0, min(255, int(b))))
    return "#fe00fe" if s == KEY else s


def _mix(a, b, t):
    (r1, g1, b1), (r2, g2, b2) = _rgb(a), _rgb(b)
    return _hex(r1 + (r2 - r1) * t, g1 + (g2 - g1) * t, b1 + (b2 - b1) * t)


INK = "#1b1410"
GOLD = "#ffd23f"

# ---------------------------------------------------------------- pixel font (5 rows; same look as arena.py)

FONT = {
    "A": [".##.", "#..#", "####", "#..#", "#..#"], "B": ["###.", "#..#", "###.", "#..#", "###."],
    "C": [".###", "#...", "#...", "#...", ".###"], "D": ["###.", "#..#", "#..#", "#..#", "###."],
    "E": ["####", "#...", "###.", "#...", "####"], "F": ["####", "#...", "###.", "#...", "#..."],
    "G": [".###", "#...", "#.##", "#..#", ".###"], "H": ["#..#", "#..#", "####", "#..#", "#..#"],
    "I": ["###", ".#.", ".#.", ".#.", "###"], "J": ["..##", "...#", "...#", "#..#", ".##."],
    "K": ["#..#", "#.#.", "##..", "#.#.", "#..#"], "L": ["#...", "#...", "#...", "#...", "####"],
    "M": ["#...#", "##.##", "#.#.#", "#...#", "#...#"], "N": ["#..#", "##.#", "#.##", "#..#", "#..#"],
    "O": [".##.", "#..#", "#..#", "#..#", ".##."], "P": ["###.", "#..#", "###.", "#...", "#..."],
    "Q": [".##.", "#..#", "#..#", "#.##", ".###"], "R": ["###.", "#..#", "###.", "#.#.", "#..#"],
    "S": [".###", "#...", ".##.", "...#", "###."], "T": ["#####", "..#..", "..#..", "..#..", "..#.."],
    "U": ["#..#", "#..#", "#..#", "#..#", ".##."], "V": ["#...#", "#...#", ".#.#.", ".#.#.", "..#.."],
    "W": ["#...#", "#...#", "#.#.#", "#.#.#", ".#.#."], "X": ["#..#", "#..#", ".##.", "#..#", "#..#"],
    "Y": ["#...#", ".#.#.", "..#..", "..#..", "..#.."], "Z": ["####", "...#", ".##.", "#...", "####"],
    "0": ["###", "#.#", "#.#", "#.#", "###"], "1": [".#.", "##.", ".#.", ".#.", "###"],
    "2": ["###", "..#", "###", "#..", "###"], "3": ["###", "..#", ".##", "..#", "###"],
    "4": ["#.#", "#.#", "###", "..#", "..#"], "5": ["###", "#..", "###", "..#", "###"],
    "6": ["###", "#..", "###", "#.#", "###"], "7": ["###", "..#", ".#.", ".#.", ".#."],
    "8": ["###", "#.#", "###", "#.#", "###"], "9": ["###", "#.#", "###", "..#", "###"],
    "!": ["#", "#", "#", ".", "#"], "?": ["###.", "...#", ".##.", "....", ".#.."],
    ".": [".", ".", ".", ".", "#"], "-": ["...", "...", "###", "...", "..."], ":": [".", "#", ".", "#", "."],
    "+": ["...", ".#.", "###", ".#.", "..."], "x": ["...", "#.#", ".#.", "#.#", "..."],
    "'": ["#", "#", ".", ".", "."], " ": ["..", "..", "..", "..", ".."],
}


def _outline(g, ch, diag=True):
    """Grow by one cell on every side; empty cells touching filled ones become `ch`."""
    h, w = len(g), len(g[0])
    out = [["."] * (w + 2) for _ in range(h + 2)]
    for y in range(h):
        for x in range(w):
            out[y + 1][x + 1] = g[y][x]
    nb = [(-1, 0), (1, 0), (0, -1), (0, 1)] + ([(-1, -1), (1, -1), (-1, 1), (1, 1)] if diag else [])
    for y in range(h + 2):
        for x in range(w + 2):
            if out[y][x] != ".":
                continue
            for dx, dy in nb:
                yy, xx = y + dy - 1, x + dx - 1
                if 0 <= yy < h and 0 <= xx < w and g[yy][xx] != ".":
                    out[y][x] = ch
                    break
    return out


def _text_grid(s):
    cols = []
    for ch in s:
        rows = FONT.get(ch) or FONT.get(ch.upper()) or FONT[" "]
        w = max(len(r) for r in rows)
        for x in range(w):
            cols.append([("F" if x < len(r) and r[x] == "#" else ".") for r in rows])
        cols.append(["."] * 5)
    if cols:
        cols.pop()
    if not cols:
        return None
    return [[cols[x][y] for x in range(len(cols))] for y in range(5)]


# ---------------------------------------------------------------- procedural pixel art (char rows + palettes)

def _block_art(mat, Wp, Hp, a, crack, seed):
    """Art for a Wp x Hp px block at native resolution with features `a` px big."""
    rnd = random.Random(seed)
    g = [["F"] * Wp for _ in range(Hp)]

    def fill(x0, y0, x1, y1, ch):
        x0, x1 = max(0, int(x0)), min(Wp, int(x1))
        for y in range(max(0, int(y0)), min(Hp, int(y1))):
            row = g[y]
            for x in range(x0, x1):
                row[x] = ch

    def crack_line(ch, steps):
        side = rnd.randrange(4)
        if side == 0:
            x, y, dx, dy = rnd.randrange(2 * a, max(2 * a + 1, Wp - 2 * a)), a, 0, 1
        elif side == 1:
            x, y, dx, dy = rnd.randrange(2 * a, max(2 * a + 1, Wp - 2 * a)), Hp - 2 * a, 0, -1
        elif side == 2:
            x, y, dx, dy = a, rnd.randrange(2 * a, max(2 * a + 1, Hp - 2 * a)), 1, 0
        else:
            x, y, dx, dy = Wp - 2 * a, rnd.randrange(2 * a, max(2 * a + 1, Hp - 2 * a)), -1, 0
        for _ in range(steps):
            fill(x, y, x + a, y + a, ch)
            if rnd.random() < 0.5:      # zig-zag sideways
                x += (rnd.choice((-1, 1)) * a) if dx == 0 else 0
                y += (rnd.choice((-1, 1)) * a) if dy == 0 else 0
            x += dx * a
            y += dy * a
            if not (a <= x < Wp - a and a <= y < Hp - a):
                break

    horiz = Wp >= Hp
    if mat == "glass":
        for y in range(Hp):
            row = g[y]
            for x in range(Wp):
                row[x] = "F" if ((x // a) + (y // a)) % 2 == 0 else "."
        for y in range(Hp):                      # two diagonal glints
            for x in range(Wp):
                d = x + y
                if 3 * a <= d < 4 * a or 5 * a <= d < int(5.5 * a) + 1:
                    g[y][x] = "W"
        fill(a, a, Wp - a, 2 * a, "R")
        fill(a, a, 2 * a, Hp - a, "R")
        for _ in range(crack):
            crack_line("C", rnd.randint(3, 6))
    elif mat == "wood":
        fill(a, a, Wp - a, 2 * a, "L")
        fill(a, a, 2 * a, Hp - a, "L")
        fill(a, Hp - 2 * a, Wp - a, Hp - a, "D")
        fill(Wp - 2 * a, a, Wp - a, Hp - a, "D")
        th = max(1, a // 2)
        long_, short = (Wp, Hp) if horiz else (Hp, Wp)
        u = 3 * a + (short - 6 * a) % (3 * a) // 2
        while u < short - 3 * a + 1:
            v = 2 * a + rnd.randint(0, 3 * a)
            while v < long_ - 2 * a:
                ln = rnd.randint(4 * a, 12 * a)
                e = min(v + ln, long_ - 2 * a)
                if horiz:
                    fill(v, u, e, u + th, "G")
                else:
                    fill(u, v, u + th, e, "G")
                v = e + rnd.randint(2 * a, 5 * a)
            u += 3 * a
        if long_ >= 14 * a and short >= 5 * a:   # a knot
            kv = rnd.randint(4 * a, long_ - 6 * a)
            ku = short // 2 - a
            if horiz:
                fill(kv, ku, kv + 2 * a, ku + a, "G")
                fill(kv + a // 2, ku, kv + a + a // 2, ku + a, "D")
            else:
                fill(ku, kv, ku + a, kv + 2 * a, "G")
                fill(ku, kv + a // 2, ku + a, kv + a + a // 2, "D")
        for _ in range((0, 1, 3)[crack]):
            crack_line("C", rnd.randint(4, 8))
    else:  # stone
        fill(a, a, Wp - a, 2 * a, "L")
        fill(a, a, 2 * a, Hp - a, "L")
        fill(a, Hp - 2 * a, Wp - a, Hp - a, "D")
        fill(Wp - 2 * a, a, Wp - a, Hp - a, "D")
        for y in range(2 * a, Hp - 2 * a, a):
            for x in range(2 * a, Wp - 2 * a, a):
                r = rnd.random()
                if r < 0.07:
                    fill(x, y, x + a, y + a, "S")
                elif r < 0.12:
                    fill(x, y, x + a, y + a, "T")
        crack_line("C", rnd.randint(2, 4))       # stone always has a hairline crack or two
        if Wp * Hp > 400 * a * a / 4:
            crack_line("C", rnd.randint(2, 4))
        for _ in range((0, 2, 4)[crack]):
            crack_line("C", rnd.randint(4, 8))
    # dark outline, rounded corners
    fill(0, 0, Wp, a, "K")
    fill(0, Hp - a, Wp, Hp, "K")
    fill(0, 0, a, Hp, "K")
    fill(Wp - a, 0, Wp, Hp, "K")
    for cx, cy in ((0, 0), (Wp - a, 0), (0, Hp - a), (Wp - a, Hp - a)):
        fill(cx, cy, cx + a, cy + a, ".")
    pal = {
        "glass": {"K": "#1c4a6e", "F": "#a6dcf6", "R": "#e4f6ff", "W": "#ffffff", "C": "#2f6d96"},
        "wood": {"K": "#3b2212", "F": "#c4803f", "L": "#e0a666", "D": "#93562a", "G": "#9f6230", "C": "#2e1a0d"},
        "stone": {"K": "#2a2c31", "F": "#9b9ea6", "L": "#c9ccd2", "D": "#6c6f77", "S": "#868991", "T": "#b3b6bc",
                  "C": "#45484f"},
    }[mat]
    return ["".join(r) for r in g], pal


# Bugs: round green beetles, big eyes looking left (towards the slingshot). 12 x 11 cells: 2 rows of
# antennae above the 12 x 9 collision box.  Frames: 0/1 idle wiggle, 2 surprised.
_BUG = {
    0: ["...o....o...",
        "....k..k....",
        "..KKKKKKKK..",
        ".KHHGGDGGGK.",
        "KHGWWWGWWWDK",
        "KGGPPWGPPWDK",
        "KGGPPWGPPWDK",
        "KGGGGmmGGGDK",
        ".KDDGGGGDDK.",
        "..KKKKKKKK..",
        "..k.k..k.k.."],
    1: ["..o......o..",
        "...k....k...",
        "..KKKKKKKK..",
        ".KHHGGDGGGK.",
        "KHGWWWGWWWDK",
        "KGGPPWGPPWDK",
        "KGGPPWGPPWDK",
        "KGGGGmmGGGDK",
        ".KDDGGGGDDK.",
        "..KKKKKKKK..",
        ".k.k....k.k."],
    2: ["....o..o....",
        "....k..k....",
        "..KKKKKKKK..",
        ".KHWWWGWWWK.",
        "KHGWPWGWPWDK",
        "KGGWWWGWWWDK",
        "KGGGGGGGGGDK",
        "KGGGGmmGGGDK",
        ".KDDGmmGDDK.",
        "..KKKKKKKK..",
        ".k..k..k..k."],
}
_BUG_PAL = {"K": "#1d3313", "k": "#3f7f2a", "G": "#63c742", "H": "#b4f08a", "D": "#3f9a2b", "W": "#ffffff",
            "P": "#141414", "m": "#1d3313", "o": "#ffd84a"}


def _sling_art():
    """Wooden Y slingshot, 10 x 18 cells; returns (rows, pal, (left_tip_x, right_tip_x, tip_y) in cells)."""
    Wc, Hc = 10, 18
    shape = set()
    for r in range(0, 10):                     # two arms converging into the crotch
        cl = 1.5 + min(r, 8) * (3.6 - 1.5) / 8.0
        cr = Wc - cl
        for x in range(Wc):
            if abs(x + 0.5 - cl) <= 1.55 or abs(x + 0.5 - cr) <= 1.55:
                shape.add((x, r))
    for r in range(7, 10):
        for x in range(3, 7):
            shape.add((x, r))
    for r in range(9, Hc):                     # trunk
        for x in range(3, 7):
            shape.add((x, r))
    for x in range(2, 8):                      # little foot
        shape.add((x, Hc - 1))
    g = [["."] * Wc for _ in range(Hc)]
    for (x, y) in shape:
        edge = any((x + dx, y + dy) not in shape for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))
        g[y][x] = "K" if edge else "W"
    for y in range(Hc):                        # light on the left of each wooden run, shade on the right
        row = g[y]
        for x in range(Wc):
            if row[x] == "W":
                if x == 0 or row[x - 1] == "K":
                    row[x] = "L"
                elif x + 1 < Wc and row[x + 1] == "K" and (x == 0 or row[x - 1] != "K"):
                    row[x] = "D"
    for y in (1, 2):                           # rubber wrapped around the fork tips
        for x in range(Wc):
            if g[y][x] in "WLD":
                g[y][x] = "B"
    for (x, y) in ((4, 12), (5, 14), (4, 15)):  # grain on the trunk
        if g[y][x] in "WL":
            g[y][x] = "D"
    pal = {"K": "#2a170d", "W": "#a8662f", "L": "#d08a48", "D": "#7a4520", "B": "#3a1f14"}
    tips = (1.5 + 1 * (3.6 - 1.5) / 8.0, Wc - (1.5 + 1 * (3.6 - 1.5) / 8.0), 1.5)
    return ["".join(r) for r in g], pal, tips


def _star_art(n, filled):
    g = [["."] * n for _ in range(n)]
    c = (n - 1) / 2.0
    R, r = n / 2.0 - 0.3, n / 4.6
    pts = []
    for i in range(10):
        ang = -math.pi / 2 + i * math.pi / 5
        rad = R if i % 2 == 0 else r
        pts.append((c + rad * math.cos(ang), c + 0.35 + rad * math.sin(ang)))

    def inside(px, py):
        hit = False
        j = len(pts) - 1
        for i in range(len(pts)):
            xi, yi = pts[i]
            xj, yj = pts[j]
            if (yi > py) != (yj > py) and px < (xj - xi) * (py - yi) / (yj - yi) + xi:
                hit = not hit
            j = i
        return hit

    for y in range(n):
        for x in range(n):
            if inside(x + 0.5, y + 0.5):
                if filled:
                    g[y][x] = "H" if (x + y) < c * 1.1 and y < c else ("O" if y > c + 1 else "Y")
                else:
                    g[y][x] = "e" if y < c else "E"
    g = _outline(g, "K", diag=False)
    pal = {"K": "#3a2508", "Y": GOLD, "O": "#e89a1c", "H": "#fff4b0", "E": "#5d616a", "e": "#80848d"}
    return ["".join(row) for row in g], pal


# ---------------------------------------------------------------- level generation (cells; y up from floor)

def _structure(rng, x0, bays, floors, mat_for, shrink):
    """A stack of 'huts': pillars + planks.  Returns (blocks, spots, right_edge, top_y)."""
    gaps = [rng.choice((14, 14, 16)) for _ in range(bays)]
    xs = [x0]
    for gp in gaps:
        xs.append(xs[-1] + PILLAR_W + gp)
    lo, hi = 0, len(xs) - 1
    y = 0
    blocks, spots = [], []
    for f in range(floors):
        pm = mat_for("pillar", f)
        for i in range(lo, hi + 1):
            if rng.random() < 0.22:            # a pillar made of two short ones
                blocks.append((pm, xs[i], y, PILLAR_W, PILLAR_H // 2))
                blocks.append((mat_for("pillar", f + 7), xs[i], y + PILLAR_H // 2, PILLAR_W, PILLAR_H // 2))
            else:
                blocks.append((pm, xs[i], y, PILLAR_W, PILLAR_H))
        for i in range(lo, hi):
            spots.append(((xs[i] + PILLAR_W + xs[i + 1]) / 2.0, y, "in", f))
        y += PILLAR_H
        km = mat_for("plank", f)
        for i in range(lo, hi):
            left = xs[i] + (0 if i == lo else 2)
            right = xs[i + 1] + (PILLAR_W if i + 1 == hi else 2)
            blocks.append((km, left, y, right - left, PLANK_H))
        y += PLANK_H
        if f < floors - 1 and shrink and hi - lo >= 2 and rng.random() < 0.6:
            if rng.random() < 0.5:
                lo += 1
            else:
                hi -= 1
    for i in range(lo, hi):
        spots.append(((xs[i] + PILLAR_W + xs[i + 1]) / 2.0, y, "top", floors))
    return blocks, spots, xs[-1] + PILLAR_W, y


def _generate(level, max_w):
    """Procedural, always-resting layout.  Returns (blocks [(mat, x, y, w, h)], bugs [(cx, y)], width) in cells."""
    L = max(1, int(level))
    rng = random.Random(L * 7919 + 13)
    best = None
    for attempt in range(16):
        if L == 1:
            specs = [(2, 1)]
        elif L == 2:
            specs = [(2, 2)]
        elif L == 3:
            specs = [(2, 2), (1, rng.choice((1, 2)))]
        else:
            n = 2 if (L >= 5 or rng.random() < 0.5) else 1
            fmax = min(4, 1 + L // 2)
            specs = [(rng.randint(1, 3), rng.randint(2, fmax)) for _ in range(n)]
            if n == 1:
                specs[0] = (max(2, specs[0][0]), specs[0][1])
        if attempt >= 8:
            specs = [(max(1, b - 1), max(1, f - 1)) for b, f in specs]
        stone_p = 0.0 if L == 1 else min(0.45, 0.08 + 0.07 * L)
        glass_p = 0.5 if L == 1 else 0.32
        cache = {}

        def mat_for(kind, f, _c=cache):
            key = (kind, f)
            if key not in _c:
                r = rng.random()
                _c[key] = "stone" if r < stone_p else "glass" if r < stone_p + glass_p else "wood"
            return _c[key]

        blocks, spots = [], []
        x = 0
        if L >= 4 and rng.random() < 0.6:       # a stone wall in front
            blocks.append(("stone", x, 0, 4, rng.choice((8, 10))))
            x += 4 + rng.randint(7, 10)
        right = x
        for k, (bays, floors) in enumerate(specs):
            if k:
                gap = rng.randint(16, 22)
                spots.append((right + gap / 2.0, 0, "ground", 0))
                x = right + gap
            b, s, right, top = _structure(rng, x, bays, floors, mat_for, shrink=(L >= 3))
            blocks += b
            spots += s
        width = right
        n_bugs = 2 if L == 1 else 3 if L < 4 else min(4, 3 + (L >= 5 or rng.random() < 0.5))
        tops = [s for s in spots if s[2] == "top"]
        ins = [s for s in spots if s[2] == "in"]
        grounds = [s for s in spots if s[2] == "ground"]
        chosen = []
        if L == 1:
            if tops and ins:
                chosen = [rng.choice(tops), max(ins, key=lambda s: s[3])]
        else:
            pool = tops[:]
            rng.shuffle(pool)
            chosen += pool[:max(1, n_bugs // 2)]
            rest = ins + grounds
            rng.shuffle(rest)
            if L >= 3:
                rest.sort(key=lambda s: s[3])        # tougher: bugs on the lower floors first
            for s in rest:
                if len(chosen) >= n_bugs:
                    break
                chosen.append(s)
            for s in pool[len(chosen):]:
                if len(chosen) >= n_bugs:
                    break
                if s not in chosen:
                    chosen.append(s)
        if len(chosen) < 2:
            continue
        # decorate the top bays that have no bug
        for s in tops:
            if s in chosen or len(blocks) >= MAX_BLOCKS - 1:
                continue
            cx, y = s[0], s[1]
            r = rng.random()
            if r < 0.35:
                m = "stone" if rng.random() < stone_p + 0.25 else "wood"
                blocks.append((m, int(cx - 3), y, 6, 6))
            elif r < 0.6:
                blocks.append(("glass", int(cx - 2.5), y, 5, 5))
                blocks.append(("glass", int(cx - 2.5), y + 5, 5, 5))
            elif r < 0.8 and L >= 2:
                blocks.append(("wood", int(cx - 5), y, 3, 7))
                blocks.append(("wood", int(cx + 2), y, 3, 7))
                blocks.append((rng.choice(("glass", "wood")), int(cx - 5), y + 7, 10, 3))
        if len(blocks) > MAX_BLOCKS or width > max_w:
            if best is None or (width <= max_w and len(blocks) < len(best[0])):
                best = (blocks, chosen, width)
            continue
        return blocks, [(s[0], s[1]) for s in chosen], width
    if best is not None and best[2] <= max_w:
        return best[0][:MAX_BLOCKS], [(s[0], s[1]) for s in best[1]], best[2]
    # tiny fallback: one hut, two bugs
    blocks = [("wood", 0, 0, 3, 12), ("wood", 17, 0, 3, 12), ("glass", 0, 12, 20, 3)]
    return blocks, [(10.0, 0), (10.0, 15)], 20


# ---------------------------------------------------------------- bodies & particles

class _Body:
    __slots__ = ("x", "y", "w", "h", "vx", "vy", "mat", "mass", "inv", "hp", "hp0", "awake", "still", "alive",
                 "px", "py", "fx", "fy", "sup", "sl", "sr", "bug", "item", "key", "drawn", "var", "fall_y",
                 "surprise", "phase", "oy")

    def __init__(self, mat, x, y, w, h, mass, var=0):
        self.x, self.y, self.w, self.h = float(x), float(y), float(w), float(h)
        self.vx = self.vy = 0.0
        self.mat = mat
        self.mass = max(1.0, mass)
        self.inv = 1.0 / self.mass
        self.hp = self.hp0 = MATS[mat]["hp"]
        self.awake = False
        self.still = 0.0
        self.alive = True
        self.px, self.py, self.fx, self.fy = self.x, self.y, self.x, self.y
        self.sup = True
        self.sl, self.sr = 1e18, -1e18
        self.bug = mat == "bug"
        self.item = None
        self.key = None
        self.drawn = None
        self.var = var
        self.fall_y = self.y
        self.surprise = 0.0
        self.phase = random.uniform(0, 1)
        self.oy = 0


def _bottom_desc(b):
    return -(b.y + b.h)


class _Part:
    __slots__ = ("x", "y", "vx", "vy", "life", "max", "cols", "size", "g", "drag")

    def __init__(self, x, y, vx, vy, life, cols, size, g, drag):
        self.x, self.y, self.vx, self.vy = x, y, vx, vy
        self.life = self.max = life
        self.cols, self.size, self.g, self.drag = cols, size, g, drag


# ---------------------------------------------------------------- the level

class AngryLevel:
    def __init__(self, root, scale=5, exclude_hwnds=lambda: []):
        self.root = root
        try:
            S = int(scale)
        except Exception:
            S = 5
        self.S = S = max(2, min(12, S))
        self.exclude_hwnds = exclude_hwnds
        self.on_show = None                  # optional callback after the overlay is shown (raise your pets)
        self.air_drag = 0.0                  # set to the pet's horizontal drag (1/s) to bend the predicted path
        self.level, self.score, self.bugs_left, self.cleared, self.shots = 1, 0, 0, False, 0
        self.sling = (0.0, 0.0)
        self._cache = {}
        self._bodies = []
        self._parts = []
        self._pops = []
        self._events = []
        self._removed = []
        self._aim = None
        self._armed = False
        self._last_shot = -9.0
        self._rest_t = 0.0
        self._rest_done = False
        self._pet = None
        self._t = 0.0
        self._last_hit_ev = -9.0
        self._clear_t = None
        self._stars = 0
        self._start_score = 0
        self._bugs_total = 0
        self._fx_items = False
        self._hud_text = None
        self._hud_t = -9.0
        self._warm = []
        self._kept = set()
        self._sling_item = None
        self._dead = False
        self._shown = False
        self._hwnd = None
        self._alpha_put = tk.TkVersion >= 8.7
        self.win = self.cv = None
        self.left = self.top = 0
        self._vmax = 2000.0
        self.timing = []                     # recent update() durations in ms (diagnostics)
        try:
            self._geometry()
        except Exception:
            self.wa, self.floor = (0, 0, 1920, 1040), 1040.0
            self.sling_cx, self.sling = 520.0, (520.0, 1040.0 - 12 * S)
            self.max_pull, self.wl, self.wr = 160.0 * S / 5.0, 0.0, 1920.0
        try:
            self._build_window()
        except Exception:
            self._dead = True
        try:
            self._build_level()
        except Exception:
            pass

    # ------------------------------------------------ geometry / window

    def _geometry(self):
        cx, cy = sensors.cursor_pos()
        l, t, r, b = sensors.work_area(cx, cy)
        S = self.S
        self.wa = (l, t, r, b)
        self.floor = float(b)
        self.wl, self.wr = float(l), float(r)
        Wd = r - l
        self.sling_cx = float(int(l + Wd * 0.27))
        self.sling = (self.sling_cx, self.floor - 12 * S)
        self.max_pull = PULL_CELLS * S
        # fork tips (screen px)
        _, _, tips = _sling_art()
        sl = self.sling_cx - 5 * S
        st = self.floor - 18 * S
        self._tips = ((sl + tips[0] * S, st + tips[2] * S), (sl + tips[1] * S, st + tips[2] * S))
        self._sling_pos = (sl, st)

    def _build_window(self):
        l, t, r, b = sensors.virtual_screen()
        self.left, self.top, self._w, self._h = l, t, r - l, b - t
        win = tk.Toplevel(self.root)
        win.withdraw()
        win.overrideredirect(True)
        win.configure(bg=KEY)
        win.attributes("-topmost", True)
        win.attributes("-transparentcolor", KEY)
        win.geometry("%dx%d%+d%+d" % (self._w, self._h, l, t))
        cv = tk.Canvas(win, width=self._w, height=self._h, bg=KEY, highlightthickness=0, bd=0, takefocus=0)
        cv.pack(fill="both", expand=True)
        self.win, self.cv = win, cv
        self._call, self._cvw = cv.tk.call, cv._w
        # map once so the native window exists, make it click-through / non-activating, then hide it via
        # Win32 (Tk's deiconify uses an activating ShowWindow, which could steal keyboard focus)
        win.deiconify()
        win.update_idletasks()
        self._hwnd = self._find_hwnd()
        self._apply_style()
        if self._hwnd and _u32:
            _ShowWindow(self._hwnd, SW_HIDE)
        else:
            win.withdraw()
        self._shown = False

    def _find_hwnd(self):
        try:
            h = int(self.win.wm_frame(), 16)
            if h:
                return h
        except Exception:
            pass
        try:
            return _GetAncestor(self.win.winfo_id(), 2) or self.win.winfo_id()
        except Exception:
            return None

    def _apply_style(self):
        try:
            if self._hwnd and _u32:
                ex = _GetWindowLong(self._hwnd, GWL_EXSTYLE)
                if (ex & EX_CLICK_THROUGH) != EX_CLICK_THROUGH:
                    _SetWindowLong(self._hwnd, GWL_EXSTYLE, ex | EX_CLICK_THROUGH)
        except Exception:
            pass

    def _show(self):
        if self._shown or self._dead:
            return
        self._apply_style()
        if self._hwnd and _u32:
            _SetWindowPos(self._hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_FLAGS_SHOW)
        else:
            self.win.deiconify()
        self._shown = True
        self.raise_pets()
        if self.on_show:
            try:
                self.on_show()
            except Exception:
                pass

    def raise_pets(self):
        """Put the exclude_hwnds windows (the pets) back above the overlay, without activating them."""
        try:
            if _u32:
                for h in (self.exclude_hwnds() or []):
                    if h:
                        _SetWindowPos(int(h), HWND_TOPMOST, 0, 0, 0, 0, SWP_FLAGS_RAISE)
        except Exception:
            pass

    @property
    def hwnd(self):
        return self._hwnd

    @property
    def visible(self):
        return self._shown

    def ex_style(self):
        try:
            return _GetWindowLong(self._hwnd, GWL_EXSTYLE) & 0xFFFFFFFF
        except Exception:
            return 0

    # ------------------------------------------------ level building

    def _build_level(self):
        S = self.S
        if not self._dead:
            for tag in ("body", "fx", "aim", "clr"):
                self._call(self._cvw, "delete", tag)
        self._bodies, self._parts, self._pops, self._removed = [], [], [], []
        self._fx_items = False
        self._clear_t = None
        self.cleared = False
        self.shots = 0
        self._armed = False
        self._rest_done = False
        self._start_score = self.score
        l, _, r, _ = self.wa
        Wd = r - l
        reg_l, reg_r = l + Wd * 0.52, r - Wd * 0.05
        max_w = max(30, int((reg_r - reg_l) / S))
        blocks, bugs, width = _generate(self.level, max_w)
        cx = l + Wd * 0.73
        base = cx - width * S / 2.0
        base = max(reg_l, min(base, reg_r - width * S))
        base = float(int(base))
        floor = self.floor
        rnd = random.Random(self.level * 31 + 5)
        for (mat, x, y, w, h) in blocks:
            b = _Body(mat, base + x * S, floor - (y + h) * S, w * S, h * S, w * h * MATS[mat]["density"],
                      var=rnd.randrange(3))
            self._bodies.append(b)
        for (bx, y) in bugs:
            b = _Body("bug", float(int(base + bx * S - BUG_W * S / 2.0)), floor - (y + BUG_H) * S, BUG_W * S,
                      BUG_H * S, BUG_W * BUG_H * MATS["bug"]["density"])
            b.oy = -2 * S
            self._bodies.append(b)
        self.bugs_left = self._bugs_total = len(bugs)
        self._level_box = (base, floor - max([(y + h) for (_, _, y, _, h) in blocks] + [20]) * S,
                           base + width * S, floor)
        # launch power: enough to lob the pet a little past the far end of the level
        far = base + width * S + 12 * S - self.sling_cx
        self._vmax = max(1300.0, min(MAX_LAUNCH, math.sqrt(GRAVITY * max(200.0, far)) * 1.12))
        self._prune_cache()
        self._draw_static()
        self._draw_bodies()
        self._draw_aim()
        self._queue_warmup()

    def _prune_cache(self):
        keep = set((b.mat, int(b.w), int(b.h), b.var) for b in self._bodies if not b.bug)
        drop = [k for k in self._cache if k[0] == "blk" and (k[1], k[2], k[3], k[5]) not in keep]
        if drop and not self._dead:
            self._call(self._cvw, "delete", "keep")
            self._kept = set()
        for k in drop:
            del self._cache[k]
    def _queue_warmup(self):
        """Sprites that would otherwise be built mid-shot (crack stages, glyphs, stars): made in idle time."""
        q, seen = [], set()
        for b in self._bodies:
            if b.bug:
                continue
            k = (b.mat, int(b.w), int(b.h), b.var)
            if k in seen:
                continue
            seen.add(k)
            for crack in (1, 2):
                q.append((self._block_sprite, (b.mat, int(b.w), int(b.h), b.var, crack)))
        q.append((self.sprite, (("bug", 2, self.S), _BUG[2], _BUG_PAL, self.S)))
        S = self.S
        zs = [(self._hud_color, self._hud_z, "0123456789LEVSCORBUG"), ("#ffe066", S, "+0123456789"),
              ("#ffffff", max(2, int(round(S * 0.6))), "+0123456789"),
              ("#ffffff", max(2, int(round(S * 0.8))), "BONUS+0123456789"),
              (GOLD, 2 * S, "LEVLCAR!"), (GOLD, int(2.6 * S), "LEVLCAR!")]
        for col, z, chars in zs:
            for ch in chars:
                q.append((self.text_image, (ch, col, z)))
        for size in (13, 15):
            for filled in (True, False):
                q.append((self._star_sprite, (size, filled)))
        cols = set(POOF_COLS) | set(CONFETTI)
        for m in MATS.values():
            cols |= set(m["debris"])
        for c in sorted(cols):
            for k in (1, 2, 3):
                q.append((self._part_sprite, (c, k * S)))
        for f in (0, 1):
            q.append((self.sprite, (("bug", f, S), _BUG[f], _BUG_PAL, S)))
        self._warm = q

    def _do_warmup(self, until):
        call, w = self._call, self._cvw
        while self._warm and time.perf_counter() < until:
            fn, args = self._warm.pop(0)
            try:
                img = fn(*args)
                if isinstance(img, tuple):
                    img = self._cache.get(img)
                if img is not None and str(img) not in self._kept:
                    # a hidden item keeps the image instantiated on this canvas (the first real use is then cheap)
                    call(w, "create", "image", -5000, -5000, "-image", img, "-state", "hidden", "-tags", "keep")
                    self._kept.add(str(img))
            except Exception:
                pass

    def _part_sprite(self, col, s):
        """A crisp s x s px square with a dark 1 px edge (particles: cheaper than canvas rectangles)."""
        key = ("part", col, s)
        img = self._cache.get(key)
        if img is None:
            if s <= 2:
                rows = ["F" * s] * s
            else:
                rows = ["K" * s] + ["K" + "F" * (s - 2) + "K"] * (s - 2) + ["K" * s]
            img = self.sprite(key, rows, {"K": PART_EDGE, "F": col}, 1)
        return img

    def _star_sprite(self, size, filled):
        key = ("star", size, filled, self.S)
        img = self._cache.get(key)
        if img is None:
            rows, pal = _star_art(size, filled)
            img = self.sprite(key, rows, pal, self.S)
        return img

    def _block_sprite(self, mat, w, h, var, crack):
        a = max(2, int(round(self.S * 0.45)))
        key = ("blk", mat, w, h, crack, var, a)
        if key not in self._cache:
            seed = w * 131 + h * 17 + var * 7919 + len(mat)
            rows, pal = _block_art(mat, w, h, a, crack, seed)
            self.sprite(key, rows, pal, 1)
        return key

    # ------------------------------------------------ public API

    def clamp_pull(self, pull):
        """The pull vector capped to the slingshot's maximum stretch (where to show the pet while aiming)."""
        try:
            dx, dy = float(pull[0]), float(pull[1])
            m = math.hypot(dx, dy)
            if m > self.max_pull:
                dx, dy = dx * self.max_pull / m, dy * self.max_pull / m
            lim = self.floor + 8 * self.S - self.sling[1]       # feet may dip a little below the floor line
            if dy > lim:
                dy = lim
            return (dx, dy)
        except Exception:
            return (0.0, 0.0)

    def _velocity(self, pull):
        dx, dy = self.clamp_pull(pull)
        k = self._vmax / self.max_pull
        vx, vy = -dx * k, -dy * k
        sp = math.hypot(vx, vy)
        cap = min(self._vmax, MAX_LAUNCH)
        if sp > cap:
            vx, vy = vx * cap / sp, vy * cap / sp
        return vx, vy

    def launch_velocity(self, pull):
        try:
            vx, vy = self._velocity(pull)
            dx, dy = self.clamp_pull(pull)
            now = time.monotonic()
            if math.hypot(dx, dy) > 8 and (self._armed or now - self._last_shot > 0.6):
                self.shots += 1
                self._armed = False
                self._last_shot = now
                self._rest_done = False
                self._rest_t = 0.0
            return (float(vx), float(vy))
        except Exception:
            return (0.0, 0.0)

    def aim(self, pull):
        try:
            if self._dead:
                return
            if pull is None:
                self._aim = None
            else:
                self._aim = self.clamp_pull(pull)
                self._armed = True
                self._show()
            self._draw_aim()
        except Exception:
            pass

    def collide(self, box, vx, vy, dt):
        try:
            vx, vy = float(vx), float(vy)
        except Exception:
            return (0.0, 0.0, [])
        saved, self._events = self._events, []
        try:
            if not self._dead:
                vx, vy = self._collide(box, vx, vy, dt)
        except Exception:
            pass
        out, self._events = self._events, saved
        return (vx, vy, out)

    def update(self, dt):
        try:
            if self._dead:
                return []
            t0 = time.perf_counter()
            dt = max(0.0, min(float(dt), 0.05))
            self._t += dt
            if not self._shown:
                self._show()
            self._physics(dt)
            self._step_bugs(dt)
            self._step_fx(dt)
            if not self.cleared and self.bugs_left <= 0:
                self._on_clear()
            self._draw()
            if self._warm:
                used = time.perf_counter() - t0
                if used < 0.0015:
                    self._do_warmup(t0 + 0.0025)
            ev, self._events = self._events, []
            self.timing.append((time.perf_counter() - t0) * 1000.0)
            if len(self.timing) > 400:
                del self.timing[:200]
            return ev
        except Exception:
            ev, self._events = self._events, []
            return ev

    def next_level(self):
        try:
            if self.cleared:
                self._start_score = self.score
            self.level += 1
            self._build_level()
        except Exception:
            pass

    def reset_level(self):
        try:
            self.score = self._start_score
            self._build_level()
        except Exception:
            pass

    def destroy(self):
        try:
            self._dead = True
            self._bodies, self._parts, self._pops = [], [], []
            if self.win is not None:
                if self._hwnd and _u32:
                    _ShowWindow(self._hwnd, SW_HIDE)
                self.win.destroy()
        except Exception:
            pass
        self._cache.clear()

    # ------------------------------------------------ pet collisions

    def _collide(self, box, vx, vy, dt):
        l, t, r, b = (float(v) for v in box)
        dt = max(1e-3, min(float(dt), 0.1))
        hw, hh = (r - l) / 2.0, (b - t) / 2.0
        cx, cy = l + hw, t + hh
        px, py = cx - vx * dt, cy - vy * dt
        self._pet = (cx, cy, self._t)
        handled = set()
        resting = False
        for _ in range(5):
            best, best_t, best_axis, best_sign = None, 2.0, 0, 0
            sx0, sx1 = (px, cx) if px <= cx else (cx, px)
            sy0, sy1 = (py, cy) if py <= cy else (cy, py)
            ddx, ddy = cx - px, cy - py
            for o in self._bodies:
                if not o.alive or id(o) in handled:
                    continue
                el, et, er, eb = o.x - hw, o.y - hh, o.x + o.w + hw, o.y + o.h + hh
                if sx1 <= el or sx0 >= er or sy1 <= et or sy0 >= eb:
                    continue
                inside_now = el < cx < er and et < cy < eb
                # slab test of the segment prev -> now against the expanded box
                if abs(ddx) > 1e-9:
                    a1, a2 = (el - px) / ddx, (er - px) / ddx
                    if a1 > a2:
                        a1, a2 = a2, a1
                elif el < px < er:
                    a1, a2 = -1e9, 1e9
                else:
                    continue
                if abs(ddy) > 1e-9:
                    b1, b2 = (et - py) / ddy, (eb - py) / ddy
                    if b1 > b2:
                        b1, b2 = b2, b1
                elif et < py < eb:
                    b1, b2 = -1e9, 1e9
                else:
                    continue
                t_in, t_out = max(a1, b1), min(a2, b2)
                if t_in >= t_out or t_out <= 0 or t_in > 1:
                    continue
                if t_in <= 0:
                    if not inside_now:
                        continue
                    # started inside (resting / sunk in): push out along the least penetration
                    ox = min(r, o.x + o.w) - max(l, o.x)
                    oy = min(b, o.y + o.h) - max(t, o.y)
                    if oy <= ox:
                        axis, sign = 1, (-1 if cy < o.y + o.h / 2 else 1)
                    else:
                        axis, sign = 0, (-1 if cx < o.x + o.w / 2 else 1)
                    tt = 0.0
                else:
                    tt = t_in
                    if a1 >= b1:
                        axis, sign = 0, (-1 if ddx > 0 else 1)
                    else:
                        axis, sign = 1, (-1 if ddy > 0 else 1)
                if tt < best_t:
                    best, best_t, best_axis, best_sign = o, tt, axis, sign
            if best is None:
                break
            o = best
            handled.add(id(o))
            nx, ny = (best_sign, 0.0) if best_axis == 0 else (0.0, best_sign)
            rvx, rvy = vx - o.vx, vy - o.vy
            vn = rvx * nx + rvy * ny
            if vn >= 0:
                if ny < 0 and b - o.y < 6 * self.S:     # resting on top, already separating: keep it there
                    resting = True
                continue
            s = -vn
            speed = math.hypot(rvx, rvy)
            if best_axis == 0:
                hx = o.x if nx < 0 else o.x + o.w
                hy = min(max(cy, o.y), o.y + o.h)
            else:
                hy = o.y if ny < 0 else o.y + o.h
                hx = min(max(cx, o.x), o.x + o.w)
            if o.bug:
                if speed > SQUASH_V or (ny < 0 and s > STOMP_V):
                    self._squash(o)
                    vx *= 0.9
                    vy *= 0.9
                    continue
                m_eff = o.mass
                e = 0.2
            else:
                mat = MATS[o.mat]
                dmg = (s - mat["t0"]) / mat["k"]
                if dmg > 0 and o.hp - dmg <= 0:          # smashed straight through
                    self._break(o, from_pet=True)
                    keep = PET_MASS / (PET_MASS + 0.5 * o.mass)
                    if nx:
                        vx *= keep
                    else:
                        vy *= keep
                    continue
                if dmg > 0:
                    self._hurt(o, dmg)
                m_eff = o.mass * (1.0 if o.awake else 1.5)
                e = min(0.45, mat["e"] + 0.1)
                if s > 120 and self._t - self._last_hit_ev > 0.05:
                    self._emit(("hit", int(hx), int(hy), o.mat))
                    self._last_hit_ev = self._t
            supported = (not o.awake) or o.sup
            ib = 0.0 if (ny < 0 and supported) else 1.0 / m_eff
            ip = 1.0 / PET_MASS
            if s < 260 and ny < 0:
                e = 0.0
            j = (1.0 + e) * s / (ip + ib)
            vx += j * ip * nx
            vy += j * ip * ny
            if ib > 0:
                self._wake(o)
                o.vx -= j * ib * nx
                o.vy -= j * ib * ny
                sp = math.hypot(o.vx, o.vy)
                if sp > MAX_BODY_V:
                    o.vx, o.vy = o.vx * MAX_BODY_V / sp, o.vy * MAX_BODY_V / sp
            # friction along the contact: lose a bit of sliding speed, nudge the block along
            tx, ty = -ny, nx
            vt = rvx * tx + rvy * ty
            vx -= vt * tx * 0.15
            vy -= vt * ty * 0.15
            if ib > 0 and not o.bug:
                o.vx += vt * tx * 0.1 * PET_MASS / m_eff
            if ny < 0 and s < 260:
                resting = True
                pen = b - o.y
                if pen > 0:
                    vy = min(vy, -min(pen / dt * 0.9, 500.0))
                if cx < o.x:
                    vx -= 900.0 * dt
                elif cx > o.x + o.w:
                    vx += 900.0 * dt
        if resting:
            vx *= max(0.0, 1.0 - 7.0 * dt)
            if abs(vx) < 25 and abs(vy) < 400:
                self._rest_t += dt
                if self._rest_t > 0.35 and not self._rest_done:
                    self._rest_done = True
                    under = None
                    for o in self._bodies:
                        if o.alive and o.x < r and o.x + o.w > l and abs(o.y - b) < 8 * self.S:
                            under = o
                            break
                    self._emit(("rest", int(cx), int(b), under.mat if under else "wood"))
            else:
                self._rest_t = 0.0
        else:
            self._rest_t = 0.0
        return vx, vy

    # ------------------------------------------------ physics

    def _wake(self, b):
        if not b.awake and b.alive:
            b.awake = True
            b.still = 0.0
            b.px, b.py = b.x, b.y
            b.sup = True

    def _sleep(self, b):
        b.awake = False
        b.vx = b.vy = 0.0
        b.px, b.py = b.x, b.y
        b.still = 0.0

    def _physics(self, dt):
        bodies = self._bodies
        awake = [b for b in bodies if b.awake and b.alive]
        if awake and dt > 0:
            vm = max(abs(b.vx) + abs(b.vy) for b in awake) + GRAVITY * dt
            n = max(1, min(14, int(vm * dt / (1.2 * self.S)) + 1))
            h = dt / n
            for _ in range(n):
                self._substep(awake, h)
                awake = [b for b in bodies if b.awake and b.alive]
                if not awake:
                    break
            self._supports(awake, dt)
            for b in awake:
                if b.sup and abs(b.vx) < SLEEP_V and abs(b.vy) < SLEEP_V and b.sl <= b.x + b.w * 0.5 <= b.sr:
                    b.still += dt
                    if b.still >= SLEEP_T:
                        self._sleep(b)
                else:
                    b.still = 0.0
        # wake whatever was resting on a block that moved or vanished
        movers = self._removed
        self._removed = []
        for b in bodies:
            if b.alive and (abs(b.x - b.fx) > 0.05 or abs(b.y - b.fy) > 0.05):
                movers.append((b.fx, b.fy, b.w))
            b.fx, b.fy = b.x, b.y
        for (mx, my, mw) in movers:
            for o in bodies:
                if not o.awake and o.alive and abs(o.y + o.h - my) < 1.5 and o.x < mx + mw and o.x + o.w > mx:
                    self._wake(o)
        if any(not b.alive for b in bodies):
            self._bodies = [b for b in bodies if b.alive]

    def _substep(self, awake, h):
        G = GRAVITY
        gh = G * h
        for b in awake:
            b.px, b.py = b.x, b.y
            b.vy += gh
            if b.vy > MAX_BODY_V:
                b.vy = MAX_BODY_V
            b.x += b.vx * h
            b.y += b.vy * h
            b.sup = False
            b.sl, b.sr = 1e18, -1e18
        awake.sort(key=_bottom_desc)
        bodies = self._bodies
        floor, wl, wr = self.floor, self.wl, self.wr
        for _ in range(2):
            for a in awake:
                if not a.alive:
                    continue
                if a.y + a.h > floor:
                    self._floor_hit(a)
                    if not a.alive:
                        continue
                if a.x < wl:
                    a.x = wl
                    if a.vx < 0:
                        a.vx = -a.vx * 0.3
                elif a.x + a.w > wr:
                    a.x = wr - a.w
                    if a.vx > 0:
                        a.vx = -a.vx * 0.3
                ax0, ay0 = a.x, a.y
                ax1, ay1 = ax0 + a.w, ay0 + a.h
                for o in bodies:
                    if o is a or not o.alive:
                        continue
                    if o.x >= ax1 or o.x + o.w <= ax0 or o.y >= ay1 or o.y + o.h <= ay0:
                        continue
                    self._contact(a, o)
                    if not a.alive:
                        break
                    ax0, ay0 = a.x, a.y
                    ax1, ay1 = ax0 + a.w, ay0 + a.h

    def _supports(self, awake, dt):
        """Once per frame: what is each awake body standing on (touch-tolerant)?  A block whose centre is not
        over its supports slides off the edge (there is no rotation, but no impossible cantilevers either)."""
        awake.sort(key=_bottom_desc)
        bodies = self._bodies
        floor = self.floor
        for b in awake:
            if not b.alive:
                continue
            bot = b.y + b.h
            if bot >= floor - 0.75:
                b.sup, b.sl, b.sr = True, -1e18, 1e18
                continue
            x0, x1 = b.x + EPS, b.x + b.w - EPS
            sl, sr = 1e18, -1e18
            for o in bodies:
                if o is b or not o.alive or o.x >= x1 or o.x + o.w <= x0 or abs(o.y - bot) > 0.75:
                    continue
                if o.awake and not o.sup:
                    continue
                l0, r0 = max(o.x, b.x), min(o.x + o.w, b.x + b.w)
                if l0 < sl:
                    sl = l0
                if r0 > sr:
                    sr = r0
            b.sup = sr > sl
            b.sl, b.sr = sl, sr
            if b.sup:
                c = b.x + b.w * 0.5
                if c < sl - 0.5:
                    b.vx = min(b.vx, -TIP_V)
                elif c > sr + 0.5:
                    b.vx = max(b.vx, TIP_V)

    def _floor_hit(self, a):
        a.y = self.floor - a.h
        if a.vy > 0:
            s = a.vy
            m = MATS[a.mat]
            e = m["e"] if s > 220 else 0.0
            a.vy = -s * e
            dv = m["mu"] * s * (1.0 + e)
            a.vx = 0.0 if abs(a.vx) <= dv else a.vx - math.copysign(dv, a.vx)
            if s > 150 and not a.bug:
                self._impact_one(a, s, a.x + a.w / 2, a.y + a.h)
        a.sup = True
        a.sl, a.sr = -1e18, 1e18

    def _contact(self, a, o):
        ox = min(a.x + a.w, o.x + o.w) - max(a.x, o.x)
        oy = min(a.y + a.h, o.y + o.h) - max(a.y, o.y)
        if ox <= EPS or oy <= EPS:
            return
        pox = min(a.px + a.w, o.px + o.w) - max(a.px, o.px)
        poy = min(a.py + a.h, o.py + o.h) - max(a.py, o.py)
        if poy <= 0.05 < pox:
            vert = True
        elif pox <= 0.05 < poy:
            vert = False
        else:
            vert = oy <= ox
        if vert:
            if a.y + a.h * 0.5 <= o.y + o.h * 0.5:
                up, lo = a, o
            else:
                if o.awake:
                    return              # o is above a: resolved when o is visited
                up, lo = o, a
            vrel = lo.vy - up.vy        # < 0: closing
            s = -vrel
            if s > SQUASH_V and up.bug != lo.bug:
                self._squash(up if up.bug else lo)
                return
            if not up.awake and s > WAKE_V:
                self._wake(up)
            iu = up.inv if up.awake else 0.0
            il = 0.0 if (not lo.awake or lo.sup) else lo.inv
            if iu + il <= 0:
                self._wake(up)
                iu = up.inv
            tot = iu + il
            up.y -= oy * iu / tot
            lo.y += oy * il / tot
            if vrel < 0:
                e = max(MATS[up.mat]["e"], MATS[lo.mat]["e"]) if s > 220 else 0.0
                j = (1.0 + e) * s / tot
                up.vy -= j * iu
                lo.vy += j * il
                vt = up.vx - lo.vx
                if vt:
                    lim = 0.5 * (MATS[up.mat]["mu"] + MATS[lo.mat]["mu"]) * j
                    jt = -vt / tot
                    jt = lim if jt > lim else (-lim if jt < -lim else jt)
                    up.vx += jt * iu
                    lo.vx -= jt * il
                if s > 150:
                    self._impact(up, lo, s, up.x + up.w / 2, up.y + up.h)
            if (not lo.awake) or lo.sup:
                up.sup = True
                l0, r0 = max(up.x, lo.x), min(up.x + up.w, lo.x + lo.w)
                if l0 < up.sl:
                    up.sl = l0
                if r0 > up.sr:
                    up.sr = r0
        else:
            if a.x + a.w * 0.5 <= o.x + o.w * 0.5:
                lf, rt = a, o
            else:
                lf, rt = o, a
            vrel = rt.vx - lf.vx        # < 0: closing
            s = -vrel
            if s > SQUASH_V and a.bug != o.bug:
                self._squash(a if a.bug else o)
                return
            if not o.awake and s > WAKE_V:
                self._wake(o)
            ia = a.inv
            io = o.inv if o.awake else 0.0
            il, ir = (ia, io) if lf is a else (io, ia)
            tot = il + ir
            if tot <= 0:
                return
            lf.x -= ox * il / tot
            rt.x += ox * ir / tot
            if vrel < 0:
                e = max(MATS[lf.mat]["e"], MATS[rt.mat]["e"]) if s > 220 else 0.0
                j = (1.0 + e) * s / tot
                lf.vx -= j * il
                rt.vx += j * ir
                vt = rt.vy - lf.vy
                if vt:
                    lim = 0.5 * (MATS[lf.mat]["mu"] + MATS[rt.mat]["mu"]) * j
                    jt = -vt / tot
                    jt = lim if jt > lim else (-lim if jt < -lim else jt)
                    rt.vy += jt * ir
                    lf.vy -= jt * il
                if s > 150:
                    self._impact(lf, rt, s, lf.x + lf.w, (max(lf.y, rt.y) + min(lf.y + lf.h, rt.y + rt.h)) / 2)

    def _impact(self, a, b, s, x, y):
        if a.bug or b.bug:
            return
        if s > 300 and self._t - self._last_hit_ev > 0.07:
            self._emit(("hit", int(x), int(y), a.mat if a.mass <= b.mass else b.mat))
            self._last_hit_ev = self._t
        self._impact_one(a, s, x, y, quiet=True)
        self._impact_one(b, s, x, y, quiet=True)

    def _impact_one(self, b, s, x, y, quiet=False):
        if b.bug or not b.alive:
            return
        m = MATS[b.mat]
        d = (s - m["t0"]) / m["k"]
        if d <= 0:
            return
        if not quiet and s > 300 and self._t - self._last_hit_ev > 0.07:
            self._emit(("hit", int(x), int(y), b.mat))
            self._last_hit_ev = self._t
        if b.hp - d <= 0:
            self._break(b)
        else:
            self._hurt(b, d)

    def _hurt(self, b, d):
        b.hp -= d
        self.score += int(d * 30) // 5 * 5

    def _break(self, b, from_pet=False):
        if not b.alive:
            return
        b.alive = False
        b.awake = False
        self._removed.append((b.x, b.y, b.w))
        self._delete_item(b)
        m = MATS[b.mat]
        pts = m["pts"]
        self.score += pts
        cx, cy = b.x + b.w / 2, b.y + b.h / 2
        self._debris(b)
        self._popup(cx, cy - self.S * 2, "+%d" % pts, "#ffffff", max(2, int(round(self.S * 0.6))), 0.8)
        self._emit(("break", int(cx), int(cy), b.mat))

    def _squash(self, b):
        if not b.alive:
            return
        b.alive = False
        b.awake = False
        self._removed.append((b.x, b.y, b.w))
        self._delete_item(b)
        self.bugs_left = max(0, self.bugs_left - 1)
        pts = MATS["bug"]["pts"]
        self.score += pts
        cx, cy = b.x + b.w / 2, b.y + b.h / 2
        self._poof(cx, cy)
        self._popup(cx, cy - 6 * self.S, "+%d" % pts, "#ffe066", self.S, 1.3)
        self._emit(("squash", int(cx), int(cy), pts))

    def _emit(self, ev):
        self._events.append(ev)

    # ------------------------------------------------ bugs, effects, clear

    def _step_bugs(self, dt):
        S = self.S
        movers = [b for b in self._bodies if b.awake and not b.bug and abs(b.vx) + abs(b.vy) > 60]
        pet = self._pet if (self._pet and self._t - self._pet[2] < 0.2) else None
        for b in self._bodies:
            if not b.bug or not b.alive:
                continue
            bx, by = b.x + b.w / 2, b.y + b.h / 2
            if b.surprise > 0:
                b.surprise -= dt
            if b.awake and abs(b.vx) + abs(b.vy) > 60:
                b.surprise = 0.8
            else:
                for m in movers:
                    if abs(m.x + m.w / 2 - bx) < 34 * S and abs(m.y + m.h / 2 - by) < 34 * S:
                        b.surprise = 0.8
                        break
                if pet and abs(pet[0] - bx) < 44 * S and abs(pet[1] - by) < 44 * S:
                    b.surprise = 0.8
            # falling too far pops a bug
            if not b.awake or b.sup:
                if b.y - b.fall_y > FALL_KILL:
                    self._squash(b)
                    continue
                b.fall_y = b.y
            elif b.y < b.fall_y:
                b.fall_y = b.y
            if b.y > self.floor + 50 or b.x + b.w < self.wl - 50 or b.x > self.wr + 50:
                self._squash(b)

    def _particle(self, x, y, vx, vy, life, cols, size, g=0.0, drag=0.0):
        if len(self._parts) < 150:
            self._parts.append(_Part(x, y, vx, vy, life, cols, size, g, drag))

    def _debris(self, b):
        S = self.S
        cols = MATS[b.mat]["debris"]
        area = (b.w * b.h) / (S * S)
        n = int(max(8, min(22, area / 4)))
        rnd = random.random
        for _ in range(n):
            x = b.x + rnd() * b.w
            y = b.y + rnd() * b.h
            ang = random.uniform(-math.pi * 0.95, -math.pi * 0.05)
            sp = random.uniform(60, 260) * S / 5.0
            c = cols[random.randrange(len(cols))]
            self._particle(x, y, math.cos(ang) * sp + b.vx * 0.4, math.sin(ang) * sp + b.vy * 0.3,
                           random.uniform(0.6, 1.1), (c, c, cols[-1]), random.choice((1, 1, 2)) * S,
                           g=GRAVITY * 0.55, drag=0.6)

    def _poof(self, x, y):
        S = self.S
        for i in range(12):
            ang = i * math.pi / 6 + random.uniform(-0.2, 0.2)
            sp = random.uniform(90, 170) * S / 5.0
            self._particle(x, y, math.cos(ang) * sp, math.sin(ang) * sp - 30 * S / 5.0, random.uniform(0.45, 0.7),
                           POOF_COLS, 3 * S, drag=4.0)
        for _ in range(8):
            ang = random.uniform(-math.pi * 0.9, -math.pi * 0.1)
            sp = random.uniform(120, 260) * S / 5.0
            self._particle(x, y, math.cos(ang) * sp, math.sin(ang) * sp, random.uniform(0.6, 0.9),
                           ("#b4f08a", "#63c742", "#3f9a2b"), S, g=GRAVITY * 0.5)

    def _popup(self, x, y, text, color, z, dur):
        if len(self._pops) < 12:
            self._pops.append([x, y, text, 0.0, dur, color, z])

    def _on_clear(self):
        if self._bugs_total <= 0:
            return
        self.cleared = True
        shots = max(1, self.shots)
        self._stars = 3 if shots <= 2 else 2 if shots <= 4 else 1
        bonus = max(0, 4 - shots) * 1000
        self.score += bonus
        self._clear_t = 0.0
        self._emit(("clear", self.level, self.score))
        cx, cy = self._clear_pos()
        if bonus:
            self._popup(cx, cy + 26 * self.S, "BONUS +%d" % bonus, "#ffffff", max(2, int(round(self.S * 0.8))), 2.5)
        for _ in range(40):
            ang = random.uniform(-math.pi * 0.95, -math.pi * 0.05)
            sp = random.uniform(200, 520) * self.S / 5.0
            c = random.choice(CONFETTI)
            self._particle(cx + random.uniform(-40, 40) * self.S / 5.0, cy, math.cos(ang) * sp, math.sin(ang) * sp,
                           random.uniform(1.0, 1.6), (c, c, c), self.S, g=GRAVITY * 0.35, drag=0.8)

    def _clear_pos(self):
        lb = self._level_box
        return ((self.sling_cx + (lb[0] + lb[2]) / 2) / 2, min(lb[1] - 30 * self.S, self.floor - 60 * self.S))

    def _step_fx(self, dt):
        floor = self.floor
        out = []
        for p in self._parts:
            p.life -= dt
            if p.life <= 0:
                continue
            if p.drag:
                k = max(0.0, 1.0 - p.drag * dt)
                p.vx *= k
                p.vy *= k
            p.vy += p.g * dt
            p.x += p.vx * dt
            p.y += p.vy * dt
            if p.g and p.y > floor - p.size / 2 and p.vy > 0:
                p.y = floor - p.size / 2
                p.vy *= -0.3
                p.vx *= 0.6
            out.append(p)
        self._parts = out
        pops = []
        for q in self._pops:
            q[3] += dt
            if q[3] < q[4]:
                pops.append(q)
        self._pops = pops
        if self._clear_t is not None:
            self._clear_t += dt

    # ------------------------------------------------ drawing

    def _cx(self, x):
        return int(round(x)) - self.left

    def _cy(self, y):
        return int(round(y)) - self.top

    def _draw_static(self):
        if self._dead:
            return
        call, w = self._call, self._cvw
        if self._sling_item is None:
            rows, pal, _ = _sling_art()
            img = self.sprite(("sling", self.S), rows, pal, self.S)
            sl, st = self._sling_pos
            self._sling_item = call(w, "create", "image", self._cx(sl), self._cy(st), "-image", img,
                                    "-anchor", "nw", "-tags", "sling")
            call(w, "lower", "sling")
        self._draw_hud(force=True)

    _hud_color = "#ffffff"

    @property
    def _hud_z(self):
        return max(2, int(round(self.S * 0.6)))

    def _draw_hud(self, force=False):
        text = "LEVEL %d  SCORE %d  BUGS %d" % (self.level, self.score, self.bugs_left)
        if text == self._hud_text and not force:
            return
        if not force and self._t - self._hud_t < 0.12 and self._hud_text is not None:
            return                      # score ticking up fast during a collapse: refresh at most ~8x/s
        self._hud_text = text
        self._hud_t = self._t
        self._call(self._cvw, "delete", "hud")
        self._text_at(self.sling_cx, self.floor - 36 * self.S, text, self._hud_color, self._hud_z, "hud")

    def _text_at(self, cx, cy, s, color, z, tag):
        """Centred pixel text built from cached per-glyph sprites (cheap to change every frame)."""
        sub = 3 if z >= 15 else 2 if z >= 8 else 1
        zz = max(1, int(round(z / float(sub))))
        unit = sub * zz
        widths = []
        for ch in s:
            rows = FONT.get(ch) or FONT.get(ch.upper()) or FONT[" "]
            widths.append(max(len(r) for r in rows))
        total = (sum(widths) + len(s) - 1) * unit
        x = int(round(cx - total / 2.0))
        y = int(round(cy - 2.5 * unit))
        call, w = self._call, self._cvw
        n = 0
        for ch, wch in zip(s, widths):
            if ch != " ":
                img = self.text_image(ch, color, z)
                if img is not None:
                    call(w, "create", "image", self._cx(x - zz), self._cy(y - zz), "-image", img, "-anchor", "nw",
                         "-tags", tag)
                    n += 1
            x += (wch + 1) * unit
        return n

    def _body_image(self, b):
        S = self.S
        if b.bug:
            if b.surprise > 0:
                fr = 2
            else:
                fr = int(self._t * 2.6 + b.phase * 2) % 2
            key = ("bug", fr, S)
            if key not in self._cache:
                self.sprite(key, _BUG[fr], _BUG_PAL, S)
            return key
        frac = b.hp / b.hp0
        crack = 0 if frac > 0.67 else 1 if frac > 0.34 else 2
        return self._block_sprite(b.mat, int(b.w), int(b.h), b.var, crack)

    def _delete_item(self, b):
        try:
            if b.item is not None and not self._dead:
                self._call(self._cvw, "delete", b.item)
        except Exception:
            pass
        b.item = None

    def _draw_bodies(self):
        if self._dead:
            return
        call, w = self._call, self._cvw
        for b in self._bodies:
            if not b.alive:
                continue
            key = self._body_image(b)
            pos = (self._cx(b.x), self._cy(b.y) + b.oy)
            if b.item is None:
                b.item = call(w, "create", "image", pos[0], pos[1], "-image", self._cache[key], "-anchor", "nw",
                              "-tags", "body")
                b.drawn, b.key = pos, key
                if b.bug:
                    call(w, "raise", b.item)
                continue
            if pos != b.drawn:
                call(w, "coords", b.item, pos[0], pos[1])
                b.drawn = pos
            if key != b.key:
                call(w, "itemconfigure", b.item, "-image", self._cache[key])
                b.key = key
        call(w, "raise", "hud")

    def _draw(self):
        self._draw_bodies()
        self._draw_hud()
        call, w = self._call, self._cvw
        S = self.S
        if self._fx_items:
            call(w, "delete", "fx")
            self._fx_items = False
        n = 0
        for p in self._parts:
            u = 1.0 - p.life / p.max
            col = p.cols[min(len(p.cols) - 1, int(u * len(p.cols)))]
            s = int(p.size if u < 0.7 else max(S, p.size - S))
            img = self._part_sprite(col, s)
            call(w, "create", "image", self._cx(p.x - s / 2.0), self._cy(p.y - s / 2.0), "-image", img,
                 "-anchor", "nw", "-tags", "fx")
            n += 1
        for (x, y, text, t, dur, color, z) in self._pops:
            left = dur - t
            if left < 0.3 and int(left * 20) % 2 == 0:
                continue
            n += self._text_at(x, y - min(1.0, t / dur) * 8 * S, text, color, z, "fx")
        if self._clear_t is not None:
            n += self._draw_clear()
        self._fx_items = n > 0

    def _draw_clear(self):
        call, w = self._call, self._cvw
        S = self.S
        t = self._clear_t
        cx, cy = self._clear_pos()
        z = 2 * S if t > 0.12 else int(2.6 * S)
        bob = int(round(math.sin(t * 3.0) * S * 0.6))
        n = self._text_at(cx, cy + bob, "LEVEL CLEAR!", GOLD, z, "fx")
        for i in range(3):
            ts = t - 0.35 - 0.3 * i
            if ts < 0:
                continue
            img = self._star_sprite(15 if ts < 0.08 else 13, i < self._stars)
            sx = cx + (i - 1) * 17 * S
            sy = cy + 14 * S - (3 * S if i == 1 else 0)
            call(w, "create", "image", self._cx(sx), self._cy(sy) + bob, "-image", img, "-tags", "fx")
            n += 1
        return n

    def _line(self, x0, y0, x1, y1, cell, thick, col, tag):
        """Chunky pixel line on a `cell`-sized grid (one rectangle per run)."""
        l, t = self.left, self.top
        ax, ay = int(round((x0 - l) / cell)), int(round((y0 - t) / cell))
        bx, by = int(round((x1 - l) / cell)), int(round((y1 - t) / cell))
        dx, dy = bx - ax, by - ay
        hh = thick // 2
        xmajor = abs(dx) >= abs(dy)
        n = max(abs(dx), abs(dy))
        runs = []
        if n == 0:
            runs.append((ax, ax, ay) if xmajor else (ay, ay, ax))
        else:
            start, cur = (ax, ay) if xmajor else (ay, ax)
            step = 1 if (dx if xmajor else dy) >= 0 else -1
            d_minor = dy if xmajor else dx
            a0 = start
            for i in range(1, n + 1):
                m = (ay if xmajor else ax) + int(round(d_minor * i / n))
                if m != cur:
                    runs.append((a0, start + step * (i - 1), cur))
                    a0, cur = start + step * i, m
            runs.append((a0, start + step * n, cur))
        call, w = self._call, self._cvw
        for p, q, m in runs:
            lo, hi = (p, q) if p <= q else (q, p)
            if xmajor:
                call(w, "create", "rectangle", lo * cell, (m - hh) * cell, (hi + 1) * cell, (m - hh + thick) * cell,
                     "-fill", col, "-outline", "", "-width", 0, "-tags", tag)
            else:
                call(w, "create", "rectangle", (m - hh) * cell, lo * cell, (m - hh + thick) * cell, (hi + 1) * cell,
                     "-fill", col, "-outline", "", "-width", 0, "-tags", tag)

    def predict(self, pull, n=64, step=1.0 / 50):
        """Predicted centre path [(x, y)] of the pet launched with this pull (gravity 2600, optional air_drag)."""
        S = self.S
        dx, dy = self.clamp_pull(pull)
        x, y = self.sling[0] + dx, self.sling[1] + dy - 5 * S
        vx, vy = self._velocity((dx, dy))
        pts = []
        for _ in range(n):
            vy += GRAVITY * step
            if self.air_drag:
                vx *= 1.0 - self.air_drag * step
            x += vx * step
            y += vy * step
            if (y > self.floor - 5 * S and vy > 0) or x < self.wl or x > self.wr:
                break
            pts.append((x, y))
            hit = False
            for o in self._bodies:
                if o.alive and o.x < x < o.x + o.w and o.y < y < o.y + o.h:
                    hit = True
                    break
            if hit:
                break
        return pts

    def _draw_aim(self):
        if self._dead:
            return
        call, w = self._call, self._cvw
        call(w, "delete", "aim")
        S = self.S
        c = max(2, S // 2 + 1)
        (lx, ly), (rx, ry) = self._tips
        band_out, band_in = "#24130c", "#6e3521"
        if self._aim is None:
            mx, my = self.sling_cx, ly + 1.5 * S
            for (ax, ay) in ((lx, ly), (rx, ry)):
                self._line(ax, ay, mx, my, c, 3, band_out, "aim")
                self._line(ax, ay, mx, my, c, 1, band_in, "aim")
            return
        dx, dy = self._aim
        px, py = self.sling[0] + dx, self.sling[1] + dy - 5 * S       # pet centre
        m = math.hypot(dx, dy)
        ux, uy = (dx / m, dy / m) if m > 1 else (-1.0, 0.0)
        kx, ky = px + ux * 7 * S, py + uy * 7 * S                    # pocket, behind the pet
        # back band first, then the pocket, then the front band
        far = (lx, ly) if abs(lx - kx) > abs(rx - kx) else (rx, ry)
        near = (rx, ry) if far == (lx, ly) else (lx, ly)
        self._line(far[0], far[1], kx, ky, c, 3, band_out, "aim")
        self._line(far[0], far[1], kx, ky, c, 1, band_in, "aim")
        x0, y0 = self._cx(kx - 2 * S), self._cy(ky - 1.5 * S)
        call(w, "create", "rectangle", x0, y0, x0 + 4 * S, y0 + 3 * S, "-fill", "#4a2a1a", "-outline", "#1b0f08",
             "-width", 1, "-tags", "aim")
        self._line(near[0], near[1], kx, ky, c, 3, band_out, "aim")
        self._line(near[0], near[1], kx, ky, c, 1, band_in, "aim")
        if m < 6:
            return
        pts = self.predict((dx, dy))
        dc = max(2, int(round(S * 0.6)))
        big = self.sprite(("dot", 1, S), [".KK.", "KWWK", "KWWK", ".KK."], {"K": "#1b1b1b", "W": "#ffffff"}, dc)
        small = self.sprite(("dot", 0, S), [".KK.", "KWWK", "KWWK", ".KK."], {"K": "#1b1b1b", "W": "#ffffff"},
                            max(2, dc - 1))
        k = 0
        lx_, ly_ = px, py
        for (x, y) in pts:
            if math.hypot(x - px, y - py) < 11 * S or math.hypot(x - lx_, y - ly_) < 6 * S:
                continue
            call(w, "create", "image", self._cx(x), self._cy(y), "-image", big if k < 9 else small, "-tags", "aim")
            lx_, ly_ = x, y
            k += 1

    # ------------------------------------------------ sprites

    def sprite(self, key, rows, pal, cell):
        """PhotoImage from char rows ('.' = transparent), each char one cell of `cell` px. Cached."""
        img = self._cache.get(key)
        if img is not None:
            return img
        if len(self._cache) > 3000:
            self._cache.clear()
        h = len(rows)
        w = max(len(r) for r in rows)
        base = tk.PhotoImage(master=self.win, width=w, height=h)
        if self._alpha_put:
            try:
                pal2 = dict((k, v + "ff") for k, v in pal.items())
                data = " ".join("{" + " ".join(pal2.get(ch, "#00000000") for ch in r.ljust(w, ".")) + "}"
                                for r in rows)
                base.put(data, to=(0, 0))
                img = base.zoom(cell, cell) if cell > 1 else base
                self._cache[key] = img
                return img
            except tk.TclError:
                self._alpha_put = False
                base = tk.PhotoImage(master=self.win, width=w, height=h)
        for y, row in enumerate(rows):
            x, n = 0, len(row)
            while x < n:
                ch = row[x]
                if ch == ".":
                    x += 1
                    continue
                x2 = x + 1
                while x2 < n and row[x2] == ch:
                    x2 += 1
                base.put(pal[ch], to=(x, y, x2, y + 1))
                x = x2
        img = base.zoom(cell, cell) if cell > 1 else base
        self._cache[key] = img
        return img

    def text_image(self, s, color, z):
        key = ("text", s, color, z)
        if key in self._cache:
            return self._cache[key]
        g = _text_grid(s)
        if g is None:
            return None
        for y in range(5):
            for x in range(len(g[0])):
                if g[y][x] == "F":
                    g[y][x] = "H" if y == 0 else "S" if y >= 3 else "F"
        sub = 3 if z >= 15 else 2 if z >= 8 else 1
        if sub > 1:
            g = [[ch for ch in row for _ in range(sub)] for row in g for _ in range(sub)]
        g = _outline(g, "K", diag=True)
        for _ in range(1 if sub == 1 else 2):          # drop shadow down-right
            h, w = len(g), len(g[0])
            g = [r + ["."] for r in g] + [["."] * (w + 1)]
            for y in range(h, 0, -1):
                for x in range(w, 0, -1):
                    if g[y][x] == "." and g[y - 1][x - 1] != ".":
                        g[y][x] = "D"
        z = max(1, int(round(z / float(sub))))
        pal = {"F": color, "H": _mix(color, "#ffffff", 0.55), "S": _mix(color, "#000000", 0.25),
               "K": "#141018", "D": "#141018"}
        return self.sprite(key, ["".join(r) for r in g], pal, z)
