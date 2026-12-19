"""arena.py - full-screen, click-through overlay that draws pixel-art superpowers between desktop pets.

    arena = Arena(root, scale=5)
    arena.on_show = lambda: [pet.raise_() for pet in pets]   # keep pets above the overlay
    arena.fire("orb", (x0, y0), lambda: codex.center(), on_hit=lambda x, y: arena.boom(x, y))
    ... and call arena.update(dt) from the app loop (~30-40 fps).

Kinds for fire(): orb, code, beam, lightning, heart, rock.  Extras: boom, shield, big_heart, text.
fire() dst: a zero-arg callable (moving target: homes in, impact burst, on_hit on contact) or a fixed
(x, y) (empty air / a dodge: on_hit fires at that point, then the shot flies on a little and blinks out).
text(..., size=k) scales the comic lettering (A-Z 0-9 ! ? . , : ' - + x < > _ / ; "<3" becomes a heart;
unknown characters render as spaces).

Everything is drawn pixel-crisp on the colour-key background: canvas rectangles and PhotoImage sprites
built from character rows (fully opaque or fully transparent pixels only - never anti-aliased edges,
which would fringe pink against the key).  Coordinates are physical screen pixels (the process is
per-monitor DPI aware).  Standard library only.  No public method raises.
"""
import ctypes
import math
import random
import time
import tkinter as tk
from ctypes import wintypes as W

import sensors

KEY = "#ff00fe"          # transparent colour key - never drawn
MAX_ITEMS = 420          # per-frame canvas item budget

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
SW_HIDE = 0

# ---------------------------------------------------------------- colours


def _rgb(c):
    c = c.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _hex(r, g, b):
    s = "#%02x%02x%02x" % (max(0, min(255, int(r))), max(0, min(255, int(g))), max(0, min(255, int(b))))
    return "#fe00fe" if s == KEY else s


def _mix(a, b, t):
    (r1, g1, b1), (r2, g2, b2) = _rgb(a), _rgb(b)
    return _hex(r1 + (r2 - r1) * t, g1 + (g2 - g1) * t, b1 + (b2 - b1) * t)


def _safe(c, default):
    """Validated '#rrggbb' colour (never the key)."""
    try:
        return _hex(*_rgb(c))
    except Exception:
        return default


def _ramp(color):
    """white -> light -> colour -> dark, for sparks and glows."""
    return ("#ffffff", _mix(color, "#ffffff", 0.55), color, _mix(color, "#000000", 0.35))


ORANGE = "#d97757"
CYAN = "#4fd1c5"
SLATE = "#3a3f4b"
PINK = "#ff5fa2"

# ---------------------------------------------------------------- pixel font (5 rows)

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
    "<": ["..#", ".#.", "#..", ".#.", "..#"], ">": ["#..", ".#.", "..#", ".#.", "#.."],
    "_": ["...", "...", "...", "...", "###"], "{": [".##", ".#.", "#..", ".#.", ".##"],
    "}": ["##.", ".#.", "..#", ".#.", "##."], "/": ["..#", "..#", ".#.", "#..", "#.."],
    ".": [".", ".", ".", ".", "#"], "-": ["...", "...", "###", "...", "..."],
    "'": ["#", "#", ".", ".", "."], " ": ["..", "..", "..", "..", ".."],
    ",": ["..", "..", "..", ".#", "#."], ":": [".", "#", ".", "#", "."],
    "+": ["...", ".#.", "###", ".#.", "..."], "×": ["...", "#.#", ".#.", "#.#", "..."],
    "=": ["...", "###", "...", "###", "..."], "*": ["...", "#.#", ".#.", "#.#", "..."],
    '"': ["#.#", "#.#", "...", "...", "..."], "(": [".#", "#.", "#.", "#.", ".#"], ")": ["#.", ".#", ".#", ".#", "#."],
    "♥": [".#.#.", "#####", "#####", ".###.", "..#.."],    # heart, used for "<3"
}

# bold 7-row glyphs for the Codex bolt (2-cell strokes)
CODE_FONT = {
    "<": ["...##", "..##.", ".##..", "##...", ".##..", "..##.", "...##"],
    ">": ["##...", ".##..", "..##.", "...##", "..##.", ".##..", "##..."],
    "/": ["....##", "...##.", "...##.", "..##..", ".##...", ".##...", "##...."],
    "_": [".....", ".....", ".....", ".....", ".....", "#####", "#####"],
    "{": ["..###", ".##..", ".##..", "##...", ".##..", ".##..", "..###"],
    "}": ["###..", "..##.", "..##.", "...##", "..##.", "..##.", "###.."],
}

# bit glyphs for the Codex trail
BITS = {"0": ["###", "#.#", "#.#", "#.#", "###"], "1": [".#.", "##.", ".#.", ".#.", ".#."]}

ROCK = [
    "...KKKKK..",
    "..KLLLMMK.",
    ".KLLLMMMMK",
    "KLLMMMMCMK",
    "KLMMMMMMDK",
    "KMMCMMMDDK",
    "KMMMMMDDDK",
    ".KMMDDDDK.",
    "..KKKKKK..",
]

SMALL_HEART = [
    ".PP.PP.",
    "PHPPPPP",
    "PPPPPPP",
    ".PPPPP.",
    "..PPP..",
    "...P...",
]

# ---------------------------------------------------------------- grid helpers (lists of lists of chars)


def _grid(rows):
    w = max(len(r) for r in rows)
    return [list(r.ljust(w, ".")) for r in rows]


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


def _rot(g):
    """Rotate 90 degrees clockwise."""
    return [list(r) for r in zip(*g[::-1])]


def _text_grid(s, glyphs=FONT):
    nrow = len(next(iter(glyphs.values())))
    cols = []
    for i, ch in enumerate(s):
        rows = glyphs.get(ch) or glyphs.get(ch.upper()) or glyphs.get(" ")   # unknown -> space
        if rows is None:
            continue
        w = max(len(r) for r in rows)
        mark = "h" if ch == "♥" else "F"
        for x in range(w):
            cols.append([(mark if x < len(r) and r[x] == "#" else ".") for r in rows])
        cols.append(["."] * nrow)
    if cols:
        cols.pop()
    if not cols:
        return None
    return [[cols[x][y] for x in range(len(cols))] for y in range(nrow)]


def _heart_grid(w):
    """Pixel heart mask of odd width w with shading chars P/H/S."""
    h = int(round(w * 0.86))
    r = w / 4.0
    g = [["."] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            cx, cy = x + 0.5, y + 0.5
            if cy <= r * 1.15:
                inside = (math.hypot(cx - r, cy - r) <= r + 0.25) or (math.hypot(cx - 3 * r, cy - r) <= r + 0.25)
            else:
                half = (w / 2.0) * (1 - (cy - r * 1.15) / (h - r * 1.15)) + 0.35
                inside = abs(cx - w / 2.0) <= half
            if inside:
                g[y][x] = "P"
    # shade the lower-right edge, highlight the upper-left lobe
    for y in range(h):
        for x in range(w):
            if g[y][x] == "P" and (y + 1 >= h or x + 1 >= w or g[y + 1][x] == "." or g[y][x + 1] == "."):
                if x >= w // 2 or y > h * 0.55:
                    g[y][x] = "S"
    hx, hy = max(1, int(r * 0.6)), max(1, int(r * 0.6))
    for (x, y) in ((hx, hy), (hx + 1, hy), (hx, hy + 1)):
        if 0 <= y < h and 0 <= x < w and g[y][x] == "P":
            g[y][x] = "H"
    return g


def _ring_cells(r, thick=1.0):
    n = int(r + thick + 2)
    out = []
    for y in range(-n, n + 1):
        for x in range(-n, n + 1):
            d = math.hypot(x, y)
            if abs(d - r) <= thick * 0.5:
                out.append((x, y, d))
    return out, n


# ---------------------------------------------------------------- effects

class _Particle:
    __slots__ = ("x", "y", "vx", "vy", "life", "max", "cols", "size", "g", "drag", "img")

    def __init__(self, x, y, vx, vy, life, cols, size=1, g=0.0, drag=0.0, img=None):
        self.x, self.y, self.vx, self.vy = x, y, vx, vy
        self.life = self.max = life
        self.cols, self.size, self.g, self.drag, self.img = cols, size, g, drag, img


class _Effect:
    layer = 4
    on_hit = None

    def hit(self, x, y):
        cb, self.on_hit = self.on_hit, None
        if cb:
            try:
                cb(int(x), int(y))
            except Exception:
                pass


def _resolve(dst, last):
    try:
        p = dst() if callable(dst) else dst
        return float(p[0]), float(p[1])
    except Exception:
        return last


class _Projectile(_Effect):
    """orb / code / heart - homes in on a (possibly moving) target."""
    layer = 4

    def __init__(self, a, kind, src, dst, on_hit, color, speed):
        self.a, self.kind, self.on_hit = a, kind, on_hit
        self.x, self.y = float(src[0]), float(src[1])
        self.dst = dst
        self.tx, self.ty = _resolve(dst, (self.x, self.y))
        default_speed = {"orb": 800.0, "code": 760.0, "heart": 200.0}[kind]
        self.speed = float(speed) if speed else default_speed
        default_col = {"orb": ORANGE, "code": CYAN, "heart": PINK}[kind]
        self.color = _safe(color, default_col) if color else default_col
        self.t, self.spawn_acc = 0.0, 0.0
        self.phase = random.uniform(0, 6.28)
        self.dir = (1.0, 0.0)
        self.glyph = random.choice([">_", "{}", "</>"]) if kind == "code" else None
        self.ox = self.oy = 0.0
        self.fixed = not callable(dst)   # fixed point = empty air (a dodge): fly on past it, then vanish
        self.past = None
        self.past_dur = max(0.25, min(0.6, 220.0 / self.speed))

    def step(self, dt):
        a, S = self.a, self.a.scale
        self.t += dt
        move = self.speed * dt
        if self.past is not None:           # flying on beyond a fixed dst
            self.past += dt
            ux, uy = self.dir
            self.x += ux * move
            self.y += uy * move
            self.ox *= 0.7
            self.oy *= 0.7
            if self.past >= self.past_dur:
                return False
            self.trail(dt, ux, uy)
            return True
        self.tx, self.ty = _resolve(self.dst, (self.tx, self.ty))
        dx, dy = self.tx - self.x, self.ty - self.y
        d = math.hypot(dx, dy)
        if d <= move + 2 or self.t > 12.0:
            self.x, self.y = self.tx, self.ty
            if self.fixed and self.t <= 12.0:
                self.past = 0.0
                self.hit(self.tx, self.ty)
                return True
            self.arrive()
            return False
        ux, uy = dx / d, dy / d
        self.dir = (ux, uy)
        self.x += ux * move
        self.y += uy * move
        # wobble / bob, fading out near the target so it lands exactly
        fade = min(1.0, d / 120.0)
        if self.kind == "heart":
            self.ox = math.sin(self.t * 3.1 + self.phase) * 1.2 * S * fade
            self.oy = math.sin(self.t * 6.0 + self.phase) * 2.0 * S * fade
        elif self.kind == "orb":
            w = math.sin(self.t * 14.0 + self.phase) * 1.6 * S * fade
            self.ox, self.oy = -uy * w, ux * w
        else:
            w = (2 if int(self.t * 12) % 2 else -2) * 0.3 * S * fade if random.random() < 0.3 else 0
            self.ox, self.oy = -uy * w, ux * w
        self.trail(dt, ux, uy)
        return True

    def trail(self, dt, ux, uy):
        a, S = self.a, self.a.scale
        x, y = self.x + self.ox, self.y + self.oy
        self.spawn_acc += dt
        if self.kind == "orb":
            ramp = _ramp(self.color)
            # afterimage dots left exactly on the path + loose sparks
            a.particle(x, y, 0, 0, 0.22, (ramp[1], ramp[2], ramp[3]), size=2)
            while self.spawn_acc > 1 / 70.0:
                self.spawn_acc -= 1 / 70.0
                ang = random.uniform(0, 6.28)
                sp = random.uniform(10, 40) * S
                a.particle(x + random.uniform(-1.5, 1.5) * S, y + random.uniform(-1.5, 1.5) * S,
                           math.cos(ang) * sp - ux * 30 * S, math.sin(ang) * sp - uy * 30 * S,
                           random.uniform(0.25, 0.5), ramp, size=random.choice((1, 1, 2)), drag=3.0)
        elif self.kind == "code":
            while self.spawn_acc > 1 / 28.0:
                self.spawn_acc -= 1 / 28.0
                a.particle(x - ux * 4 * S + random.uniform(-2, 2) * S, y - uy * 4 * S + random.uniform(-2, 2) * S,
                           -ux * 20 * S + random.uniform(-6, 6) * S, -uy * 20 * S + random.uniform(4, 14) * S,
                           random.uniform(0.45, 0.75), None, drag=2.0, img=("bit", random.choice("01")))
        else:  # heart
            while self.spawn_acc > 1 / 9.0:
                self.spawn_acc -= 1 / 9.0
                a.particle(x + random.uniform(-3, 3) * S, y + random.uniform(-2, 2) * S,
                           random.uniform(-4, 4) * S, random.uniform(-10, -4) * S, random.uniform(0.4, 0.7),
                           ("#ffffff", "#ffd1e6", "#ff8fc0"), size=1)

    def arrive(self):
        a, S = self.a, self.a.scale
        ramp = {"orb": _ramp(self.color), "code": ("#ffffff", "#b8fff6", CYAN, "#2a8f86"),
                "heart": ("#ffffff", "#ffd1e6", PINK)}[self.kind]
        n = 6 if self.kind == "heart" else 12
        for _ in range(n):
            ang = random.uniform(0, 6.28)
            sp = random.uniform(30, 90) * S
            a.particle(self.tx, self.ty, math.cos(ang) * sp, math.sin(ang) * sp, random.uniform(0.2, 0.4),
                       ramp, size=random.choice((1, 2)), drag=4.0)
        self.hit(self.tx, self.ty)

    def draw(self):
        a = self.a
        x, y = self.x + self.ox, self.y + self.oy
        if self.past is not None and self.past > self.past_dur * 0.5 and int(self.past * 30) % 2:
            return                          # blink out
        if self.kind == "orb":
            a.image(x, y, a.star_image(int(self.t * 12) % 2, self.color))
        elif self.kind == "code":
            if random.random() < 0.25:   # glitch scanline
                S = a.scale
                yy = y + random.randint(-3, 3) * S
                a.rect(x - random.randint(4, 9) * S, yy, x + random.randint(2, 6) * S, yy + S, CYAN)
            a.image(x, y, a.code_image(self.glyph, int(self.t * 10) % 3 == 0, self.color))
        else:
            a.image(x, y, a.small_heart_image(self.color))


class _Rock(_Effect):
    layer = 4

    def __init__(self, a, src, dst, on_hit, speed):
        self.a, self.on_hit, self.dst = a, on_hit, dst
        self.sx, self.sy = float(src[0]), float(src[1])
        self.tx, self.ty = _resolve(dst, (self.sx, self.sy))
        dist = math.hypot(self.tx - self.sx, self.ty - self.sy)
        self.T = max(0.35, min(1.6, dist / float(speed))) if speed else max(0.5, min(1.3, dist / 650.0))
        self.H = max(60.0, dist * 0.38)
        self.t, self.acc = 0.0, 0.0
        self.x, self.y = self.sx, self.sy
        self.spin = random.choice((1, -1))
        self.fixed = not callable(dst)

    def step(self, dt):
        S = self.a.scale
        self.t += dt
        self.tx, self.ty = _resolve(self.dst, (self.tx, self.ty))
        u = self.t / self.T
        if not self.fixed:
            u = min(1.0, u)
        self.x = self.sx + (self.tx - self.sx) * u
        self.y = self.sy + (self.ty - self.sy) * u - self.H * 4 * u * (1 - u)
        if self.fixed and u >= 1.0:          # missed: keep tumbling down past the spot, then vanish
            self.hit(self.tx, self.ty)
            if u >= 1.35:
                return False
        elif u >= 1.0:
            for _ in range(9):
                ang = random.uniform(math.pi, 2 * math.pi)
                sp = random.uniform(40, 110) * S
                self.a.particle(self.x, self.y, math.cos(ang) * sp, math.sin(ang) * sp, random.uniform(0.5, 0.8),
                                ("#c3c0b8", "#8d8a84", "#5f5c58"), size=random.choice((1, 2, 2)), g=420.0 * S)
            self.hit(self.x, self.y)
            return False
        self.acc += dt
        while self.acc > 1 / 14.0:
            self.acc -= 1 / 14.0
            self.a.particle(self.x + random.uniform(-2, 2) * S, self.y + random.uniform(-2, 2) * S,
                            random.uniform(-5, 5) * S, random.uniform(-8, 0) * S, random.uniform(0.3, 0.5),
                            ("#d8d4cc", "#b0aca4", "#8d8a84"), size=2, drag=2.0)
        return True

    def draw(self):
        u = self.t / self.T
        if u > 1.18 and int(self.t * 30) % 2:
            return
        frame = int(self.t * 9) % 4
        if self.spin < 0:
            frame = (4 - frame) % 4
        self.a.image(self.x, self.y, self.a.rock_image(frame))


class _Beam(_Effect):
    layer = 0
    DUR = 0.45

    def __init__(self, a, src, dst, color):
        self.a, self.dst = a, dst
        self.sx, self.sy = float(src[0]), float(src[1])
        self.tx, self.ty = _resolve(dst, (self.sx, self.sy))
        self.color = _safe(color, ORANGE) if color else ORANGE
        self.ramp = _ramp(self.color)
        self.t, self.acc = 0.0, 0.0

    def step(self, dt):
        self.t += dt
        if self.t >= self.DUR:
            return False
        self.tx, self.ty = _resolve(self.dst, (self.tx, self.ty))
        S = self.a.scale
        self.acc += dt
        dx, dy = self.sx - self.tx, self.sy - self.ty
        d = math.hypot(dx, dy) or 1.0
        while self.acc > 1 / 60.0:
            self.acc -= 1 / 60.0
            ang = math.atan2(dy, dx) + random.uniform(-1.3, 1.3)
            sp = random.uniform(40, 120) * S
            self.a.particle(self.tx, self.ty, math.cos(ang) * sp, math.sin(ang) * sp - 20 * S,
                            random.uniform(0.2, 0.4), self.ramp, size=random.choice((1, 1, 2)),
                            g=300.0 * S, drag=1.5)
        return True

    def draw(self):
        a, S = self.a, self.a.scale
        t = self.t
        if t > self.DUR - 0.12:          # collapse to a thin flickering line before vanishing
            layers = ((1, self.ramp[1]),) if int(t * 40) % 2 == 0 else ((3, self.ramp[2]), (1, "#ffffff"))
        else:
            glow = random.choice((7, 7, 9)) if t > 0.05 else 3
            layers = ((glow, self.ramp[2]), (3, self.ramp[1]), (1, "#ffffff"))
        # coarser cells for steep, long beams to keep the item count modest
        minor = min(abs(self.tx - self.sx), abs(self.ty - self.sy)) / S
        cell = S * max(1, int(math.ceil(minor / 55.0)))
        for w, c in layers:
            a.line(self.sx, self.sy, self.tx, self.ty, cell, w, c)
        flare = a.flare_image(int(t * 20) % 2, self.color)
        a.image(self.sx, self.sy, flare)
        a.image(self.tx, self.ty, a.flare_image(1 - int(t * 20) % 2, self.color))


class _Lightning(_Effect):
    layer = 0
    # (start, end) windows in which the bolt is visible; a new jagged path for each
    WINDOWS = ((0.0, 0.09), (0.13, 0.24), (0.29, 0.40))

    def __init__(self, a, dst, color):
        self.a, self.dst = a, dst
        self.tx, self.ty = _resolve(dst, (0.0, 0.0))
        self.color = _safe(color, "#7fb2ff") if color else "#7fb2ff"
        self.dark = _mix(self.color, "#0a1030", 0.6)      # outline so it reads on light desktops too
        self.t = 0.0
        self.paths, self.branches = [], []
        for _ in self.WINDOWS:
            self.paths.append(None)
            self.branches.append(None)
        self.sparked = set()

    def make_path(self):
        a, S = self.a, self.a.scale
        top = a.top
        x0 = self.tx + random.uniform(-0.2, 0.2) * (self.ty - top)
        n = max(5, min(14, int((self.ty - top) / (14 * S)) + 3))
        pts = []
        for i in range(n + 1):
            u = i / n
            x = x0 + (self.tx - x0) * u
            y = top + (self.ty - top) * u
            if 0 < i < n:
                x += random.choice((-1, 1)) * random.uniform(2, 6) * S
                y += random.uniform(-1, 1) * S
            pts.append((x, y))
        branches = []
        for _ in range(random.randint(1, 2)):
            i = random.randint(1, max(1, n - 2))
            bx, by = pts[i]
            sgn = random.choice((-1, 1))
            b = [(bx, by)]
            for k in range(random.randint(2, 3)):
                bx += sgn * random.uniform(3, 7) * S
                by += random.uniform(5, 10) * S
                b.append((bx, by))
            branches.append(b)
        return pts, branches

    def step(self, dt):
        self.t += dt
        if self.t >= self.WINDOWS[-1][1]:
            return False
        self.tx, self.ty = _resolve(self.dst, (self.tx, self.ty))
        for i, (s, e) in enumerate(self.WINDOWS):
            if s <= self.t < e and i not in self.sparked:
                self.sparked.add(i)
                S = self.a.scale
                for _ in range(10 if i == 0 else 5):
                    ang = random.uniform(math.pi * 1.05, math.pi * 1.95)
                    sp = random.uniform(60, 160) * S
                    self.a.particle(self.tx, self.ty, math.cos(ang) * sp, math.sin(ang) * sp,
                                    random.uniform(0.25, 0.45), ("#ffffff", "#e6f0ff", self.color),
                                    size=random.choice((1, 2)), g=500.0 * S)
        return True

    def draw(self):
        a, S = self.a, self.a.scale
        for i, (s, e) in enumerate(self.WINDOWS):
            if s <= self.t < e:
                if self.paths[i] is None:
                    self.paths[i], self.branches[i] = self.make_path()
                pts = list(self.paths[i])
                pts[-1] = (self.tx, self.ty)
                light = _mix(self.color, "#ffffff", 0.55)
                for b in self.branches[i]:
                    for p, q in zip(b, b[1:]):
                        a.line(p[0], p[1], q[0], q[1], S, 1, light)
                for w, c in ((5, self.dark), (3, self.color), (1, "#ffffff")):
                    for p, q in zip(pts, pts[1:]):
                        a.line(p[0], p[1], q[0], q[1], S, w, c)
                a.image(self.tx, self.ty, a.flare_image(i % 2, self.color))
                return


class _Boom(_Effect):
    layer = 2
    DUR = 0.5

    def __init__(self, a, x, y, color, size):
        self.a, self.x, self.y = a, float(x), float(y)
        self.color = _safe(color, None) if color else None
        self.R = max(2, int(round(7 * size)))
        self.t = 0.0
        S = a.scale
        pal = a.boom_palette(self.color)
        for _ in range(int(10 + 4 * size)):         # hot sparks
            ang = random.uniform(0, 6.28)
            sp = random.uniform(80, 200) * S * min(1.6, size)
            a.particle(x, y, math.cos(ang) * sp, math.sin(ang) * sp, random.uniform(0.25, 0.5),
                       (pal[0], pal[1], pal[2], pal[3]), size=1, drag=3.0)
        for _ in range(int(6 + 3 * size)):          # debris squares
            ang = random.uniform(math.pi * 1.1, math.pi * 1.9)
            sp = random.uniform(50, 130) * S * min(1.6, size)
            a.particle(x, y, math.cos(ang) * sp, math.sin(ang) * sp, random.uniform(0.55, 0.9),
                       (pal[3], "#5a4a42", "#3b322e"), size=random.choice((1, 2, 2)), g=520.0 * S)

    def step(self, dt):
        self.t += dt
        return self.t < self.DUR

    def draw(self):
        a = self.a
        u = self.t / self.DUR
        k = min(6, int(u * 7))
        rr = self.R * (0.9 + 1.4 * min(1.0, u / 0.75))
        if u < 0.75:
            a.image(self.x, self.y, a.ring_image(2 * int(rr / 2), 1 if u > 0.35 else 0, self.color))
        a.image(self.x, self.y, a.boom_image(self.R, k, self.color))


class _Shield(_Effect):
    layer = 1

    def __init__(self, a, get_pos, duration, color):
        self.a, self.get_pos = a, get_pos
        self.dur = max(0.1, float(duration))
        self.color = _safe(color, "#8ec5ff")
        self.t, self.acc = 0.0, 0.0
        self.x, self.y = _resolve(get_pos, (0.0, 0.0))

    def step(self, dt):
        self.t += dt
        self.x, self.y = _resolve(self.get_pos, (self.x, self.y))
        if self.t >= self.dur:
            return False
        S = self.a.scale
        self.acc += dt
        while self.acc > 1 / 8.0:
            self.acc -= 1 / 8.0
            ang = random.uniform(0, 6.28)
            r = (self.a.SHIELD_R + 0.5) * S
            self.a.particle(self.x + math.cos(ang) * r, self.y + math.sin(ang) * r, 0, -8 * S,
                            random.uniform(0.25, 0.45), ("#ffffff", _mix(self.color, "#ffffff", 0.5)), size=1)
        return True

    def draw(self):
        a = self.a
        R = a.SHIELD_R
        t, left = self.t, self.dur - self.t
        if t < 0.15:
            r = max(3, int(R * t / 0.15))
        else:
            r = R + (1 if int(t * 7) % 2 else 0)
        if left < 0.3 and int(left * 25) % 2 == 0:
            return   # blink out
        a.image(self.x, self.y, a.shield_image(r, int(t * 10) % 8 if t >= 0.15 else 0, self.color))


class _BigHeart(_Effect):
    layer = 5
    DUR = 1.6

    def __init__(self, a, x, y):
        self.a, self.x, self.y = a, float(x), float(y)
        self.t, self.popped = 0.0, False

    def step(self, dt):
        self.t += dt
        a, S = self.a, self.a.scale
        if self.t >= 1.25 and not self.popped:
            self.popped = True
            for i in range(10):
                ang = -math.pi / 2 + (i - 4.5) * 0.33 + random.uniform(-0.1, 0.1)
                sp = random.uniform(50, 110) * S
                a.particle(self.x, self.y, math.cos(ang) * sp, math.sin(ang) * sp - 10 * S, random.uniform(0.8, 1.2),
                           None, drag=2.2, g=-20.0 * S, img=("heart", None))
            for _ in range(14):
                ang = random.uniform(0, 6.28)
                sp = random.uniform(60, 160) * S
                a.particle(self.x, self.y, math.cos(ang) * sp, math.sin(ang) * sp, random.uniform(0.3, 0.6),
                           ("#ffffff", "#ffd1e6", PINK), size=random.choice((1, 2)), drag=3.0)
            a.add(_Ring(a, self.x, self.y, "#ff8fc0"))
        return self.t < self.DUR

    def draw(self):
        if self.popped:
            return
        t = self.t
        if t < 0.18:
            w = (9, 13, 19)[min(2, int(t / 0.06))]      # pop in with overshoot
        else:
            beat = int((t - 0.18) * 6) % 3              # thump-thump-rest
            w = 17 if beat == 0 else 15
        if t > 1.1:
            w = 19
        self.a.image(self.x, self.y + math.sin(t * 5) * self.a.scale * 0.6, self.a.big_heart_image(w))


class _Ring(_Effect):
    layer = 2
    DUR = 0.35

    def __init__(self, a, x, y, color):
        self.a, self.x, self.y, self.color, self.t = a, x, y, color, 0.0

    def step(self, dt):
        self.t += dt
        return self.t < self.DUR

    def draw(self):
        r = 2 * int(3 + 6 * self.t / self.DUR)
        self.a.image(self.x, self.y, self.a.ring_image(r, 1, self.color))


class _Text(_Effect):
    layer = 6

    def __init__(self, a, x, y, s, color, duration, size=1.0):
        self.a, self.x, self.y = a, float(x), float(y)
        self.size = max(0.4, min(6.0, float(size)))
        self.s = str(s).upper().replace("<3", "♥")[:32]
        self.color = _safe(color, "#ffffff")
        self.dur = max(0.2, float(duration))
        self.t = 0.0
        self.jx = self.jy = 0

    def step(self, dt):
        self.t += dt
        return self.t < self.dur

    def draw(self):
        a, S = self.a, self.a.scale
        t, left = self.t, self.dur - self.t
        if left < 0.4 and int(left * (14 if left > 0.2 else 26)) % 2 == 0:
            return                          # fade out by blinking, faster at the very end
        base = max(2, int(round(S * 1.2 * self.size)))
        if t < 0.05:
            z = int(round(base * 1.6))      # pop: big -> overshoot -> settle
        elif t < 0.1:
            z = int(round(base * 1.25))
        elif t < 0.14:
            z = max(2, int(round(base * 0.9)))
        else:
            z = base
        shake = (random.randint(-1, 1) * S // 2) if t < 0.2 else 0
        rise = -min(1.0, t / self.dur) * 6 * S * min(2.0, self.size)
        img = a.text_image(self.s, self.color, z)
        if img is not None:
            a.image(self.x + shake, self.y + rise + shake, img)


# ---------------------------------------------------------------- the overlay

class Arena:
    SHIELD_R = 10   # cells

    def __init__(self, root, scale=5):
        self.root = root
        self.scale = int(scale) if scale else 5
        self.on_show = None
        self._fx = []
        self._parts = []
        self._cache = {}
        self._shown = False
        self._hwnd = None
        self._n = 0
        self._dead = False
        self._alpha_put = tk.TkVersion >= 8.7      # Tk 8.7+/9 photo `put` understands #RRGGBBAA
        self.left = self.top = 0
        self.win = self.cv = None
        self._warm = []          # sprites to pre-build in spare frame time (keeps first fights smooth)
        try:
            self._build_window()
        except Exception:
            self._dead = True
        self._queue_warmup()

    def _queue_warmup(self):
        S, q = self.scale, []
        q += [(self.star_image, (f, ORANGE)) for f in (0, 1)]
        q += [(self.code_image, (g, b, CYAN)) for g in (">_", "{}", "</>") for b in (False, True)]
        q += [(self.bit_image, (c, k)) for c in "01" for k in range(4)]
        q += [(self.small_heart_image, (PINK,)), (self.rock_image, (0,)), (self.rock_image, (1,)),
              (self.rock_image, (2,)), (self.rock_image, (3,))]
        q += [(self.flare_image, (f, c)) for c in (ORANGE, "#7fb2ff", CYAN) for f in (0, 1)]
        for col in (None, CYAN):
            q += [(self.boom_image, (7, k, col)) for k in range(7)]
            q += [(self.ring_image, (r, th, col)) for r in range(6, 18, 2) for th in (0, 1)]
        q += [(self.shield_image, (r, 0, "#8ec5ff")) for r in range(3, self.SHIELD_R + 2)]
        q += [(self.shield_image, (r, gl, "#8ec5ff")) for r in (self.SHIELD_R, self.SHIELD_R + 1) for gl in range(8)]
        q += [(self.big_heart_image, (w,)) for w in (9, 13, 15, 17, 19)]
        q += [(self.ring_image, (r, 1, "#ff8fc0")) for r in range(6, 20, 2)]
        self._warm = q

    def _do_warmup(self, until):
        while self._warm and time.perf_counter() < until:
            fn, args = self._warm.pop(0)
            try:
                fn(*args)
            except Exception:
                pass

    # ------------------------------------------------ window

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
        # Map once so the native wrapper window exists, make it click-through / non-activating, then hide
        # it with Win32 (Tk's deiconify uses an activating ShowWindow, which could steal keyboard focus).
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

    def ex_style(self):
        """Current extended window style (for diagnostics)."""
        try:
            return _GetWindowLong(self._hwnd, GWL_EXSTYLE) & 0xFFFFFFFF
        except Exception:
            return 0

    def _check_geometry(self):
        try:
            l, t, r, b = sensors.virtual_screen()
            if (l, t, r - l, b - t) != (self.left, self.top, self._w, self._h):
                self.left, self.top, self._w, self._h = l, t, r - l, b - t
                self.win.geometry("%dx%d%+d%+d" % (self._w, self._h, l, t))
                self.cv.configure(width=self._w, height=self._h)
        except Exception:
            pass

    def _show(self):
        if self._shown or self._dead:
            return
        self._check_geometry()
        self._apply_style()
        if self._hwnd and _u32:
            _SetWindowPos(self._hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_FLAGS_SHOW)
        else:
            self.win.deiconify()
        self._shown = True
        if self.on_show:
            try:
                self.on_show()
            except Exception:
                pass

    def _hide(self):
        if not self._shown:
            return
        try:
            self._call(self._cvw, "delete", "all")
        except Exception:
            pass
        try:
            if self._hwnd and _u32:
                _ShowWindow(self._hwnd, SW_HIDE)
            else:
                self.win.withdraw()
        except Exception:
            pass
        self._shown = False

    @property
    def visible(self):
        return self._shown

    # ------------------------------------------------ public API

    def add(self, fx):
        self._fx.append(fx)
        self._show()
        return fx

    def fire(self, kind, src, dst, on_hit=None, color=None, speed=None):
        try:
            if self._dead:
                return
            try:
                src = (float(src[0]), float(src[1]))
            except Exception:
                if kind != "lightning":     # lightning comes from the sky; it does not need a source
                    return
            if kind in ("orb", "code", "heart"):
                self.add(_Projectile(self, kind, src, dst, on_hit, color, speed))
            elif kind == "rock":
                self.add(_Rock(self, src, dst, on_hit, speed))
            elif kind == "beam":
                fx = self.add(_Beam(self, src, dst, color))
                fx.on_hit = on_hit
                fx.hit(fx.tx, fx.ty)
            elif kind == "lightning":
                fx = self.add(_Lightning(self, dst, color))
                fx.on_hit = on_hit
                fx.hit(fx.tx, fx.ty)
        except Exception:
            pass

    def boom(self, x, y, color=None, size=1.0):
        try:
            if not self._dead:
                self.add(_Boom(self, x, y, color, max(0.3, min(3.0, float(size)))))
        except Exception:
            pass

    def shield(self, get_pos, duration=1.5, color="#8ec5ff"):
        try:
            if not self._dead:
                self.add(_Shield(self, get_pos, duration, color))
        except Exception:
            pass

    def big_heart(self, x, y):
        try:
            if not self._dead:
                self.add(_BigHeart(self, x, y))
        except Exception:
            pass

    def text(self, x, y, s, color="#ffffff", duration=1.2, size=1.0):
        try:
            if not self._dead:
                self.add(_Text(self, x, y, s, color, duration, size))
        except Exception:
            pass

    @property
    def active(self):
        return bool(self._fx or self._parts)

    def clear(self):
        try:
            self._fx, self._parts = [], []
            self._hide()
        except Exception:
            pass

    def destroy(self):
        try:
            self._fx, self._parts = [], []
            self._dead = True
            if self.win is not None:
                self.win.destroy()
        except Exception:
            pass
        self._cache.clear()

    def update(self, dt):
        try:
            if self._dead:
                return
            t0 = time.perf_counter()
            dt = max(0.0, min(float(dt), 0.1))
            # advance (effects may add effects/particles from callbacks: iterate a snapshot)
            cur, self._fx, keep = self._fx, [], []
            for fx in cur:
                try:
                    if fx.step(dt):
                        keep.append(fx)
                except Exception:
                    pass
            self._fx = keep + self._fx      # + anything on_hit callbacks added meanwhile
            self._step_particles(dt)
            if not self._fx and not self._parts:
                self._hide()
                if self._warm:
                    self._do_warmup(t0 + 0.006)
                return
            self._show()
            self._redraw()
            if self._warm:
                self._do_warmup(t0 + 0.002)
        except Exception:
            pass

    # ------------------------------------------------ internals

    def _step_particles(self, dt):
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
            out.append(p)
        if len(out) > 260:
            out = out[-260:]
        self._parts = out

    def particle(self, x, y, vx, vy, life, cols, size=1, g=0.0, drag=0.0, img=None):
        if len(self._parts) < 300:
            self._parts.append(_Particle(x, y, vx, vy, life, cols, size, g, drag, img))
        if not self._shown:
            self._show()

    def _redraw(self):
        self._n = 0
        self._call(self._cvw, "delete", "all")
        fx = sorted(self._fx, key=lambda f: f.layer)
        drew_parts = False
        for f in fx:
            if f.layer > 3 and not drew_parts:
                self._draw_particles()
                drew_parts = True
            try:
                f.draw()
            except Exception:
                pass
        if not drew_parts:
            self._draw_particles()

    def _draw_particles(self):
        S = self.scale
        for p in self._parts:
            u = 1.0 - p.life / p.max
            if p.img is not None:
                kind, arg = p.img
                if kind == "bit":
                    img = self.bit_image(arg, min(3, int(u * 4)))
                else:
                    if p.life < 0.25 and int(p.life * 25) % 2 == 0:
                        continue
                    img = self.small_heart_image(PINK)
                self.image(p.x, p.y, img)
            else:
                col = p.cols[min(len(p.cols) - 1, int(u * len(p.cols)))]
                s = p.size * S if u < 0.6 else max(1, p.size - 1) * S
                h = s / 2.0
                self.rect(p.x - h, p.y - h, p.x + h, p.y + h, col)

    # drawing primitives (screen coordinates in, canvas items out)

    def rect(self, x0, y0, x1, y1, col):
        if self._n >= MAX_ITEMS:
            return
        self._n += 1
        l, t = self.left, self.top
        self._call(self._cvw, "create", "rectangle", int(x0) - l, int(y0) - t, int(x1) - l, int(y1) - t,
                   "-fill", col, "-outline", "", "-width", 0)

    def image(self, x, y, img):
        if img is None or self._n >= MAX_ITEMS:
            return
        self._n += 1
        self._call(self._cvw, "create", "image", int(x) - self.left, int(y) - self.top, "-image", img)

    def line(self, x0, y0, x1, y1, cell, thick, col):
        """Chunky pixel line on a `cell`-sized grid (merged into runs: one rectangle per run)."""
        l, t = self.left, self.top
        ax, ay = int(round((x0 - l) / cell)), int(round((y0 - t) / cell))
        bx, by = int(round((x1 - l) / cell)), int(round((y1 - t) / cell))
        dx, dy = bx - ax, by - ay
        h = thick // 2
        xmajor = abs(dx) >= abs(dy)
        n = max(abs(dx), abs(dy))
        runs = []
        if n == 0:
            runs.append((ax, ax, ay))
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
            if self._n >= MAX_ITEMS:
                return
            self._n += 1
            lo, hi = (p, q) if p <= q else (q, p)
            if xmajor:
                call(w, "create", "rectangle", lo * cell, (m - h) * cell, (hi + 1) * cell, (m - h + thick) * cell,
                     "-fill", col, "-outline", "", "-width", 0)
            else:
                call(w, "create", "rectangle", (m - h) * cell, lo * cell, (m - h + thick) * cell, (hi + 1) * cell,
                     "-fill", col, "-outline", "", "-width", 0)

    # ------------------------------------------------ sprite cache

    def sprite(self, key, rows, pal, cell):
        """PhotoImage from char rows ('.' = transparent), each char one cell of `cell` px. Cached."""
        img = self._cache.get(key)
        if img is not None:
            return img
        if len(self._cache) > 500:
            self._cache.clear()
        h = len(rows)
        w = max(len(r) for r in rows)
        base = tk.PhotoImage(master=self.win, width=w, height=h)
        if self._alpha_put:
            # one Tcl call: fully transparent '#00000000' for empty cells, opaque colours elsewhere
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
                if ch == "." or ch == " ":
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

    @staticmethod
    def _rows(g):
        return ["".join(r) for r in g]

    def star_image(self, frame, color):
        S = self.scale
        key = ("star", frame, color, S)
        if key in self._cache:
            return self._cache[key]
        # glowing ball + 8 rays (Claude-spark-ish); the two frames swap long/short rays -> twinkle
        lo, ld = (9, 6) if frame == 0 else (7, 8)
        n = 19
        c = n // 2
        g = [["."] * n for _ in range(n)]
        for d in range(4, lo + 1):
            ch = "L" if d <= 5 else "O" if d < lo else "D"
            for (x, y) in ((c + d, c), (c - d, c), (c, c + d), (c, c - d)):
                g[y][x] = ch
        for d in range(3, ld):
            ch = "L" if d <= 3 else "O" if d < ld - 1 else "D"
            for (x, y) in ((c + d, c + d), (c - d, c - d), (c + d, c - d), (c - d, c + d)):
                g[y][x] = ch
        for y in range(n):
            for x in range(n):
                d = math.hypot(x - c, y - c)
                if d <= 1.5:
                    g[y][x] = "W"
                elif d <= 2.6:
                    g[y][x] = "Y"
                elif d <= 3.6:
                    g[y][x] = "L"
                elif d <= 4.4 and g[y][x] == ".":
                    g[y][x] = "O"
        pal = {"W": "#ffffff", "Y": _mix(color, "#fff4d0", 0.75), "L": _mix(color, "#ffd9a0", 0.45),
               "O": color, "D": _mix(color, "#000000", 0.3)}
        return self.sprite(key, self._rows(g), pal, max(2, int(round(S * 0.8))))

    def flare_image(self, frame, color):
        S = self.scale
        key = ("flare", frame, color, S)
        if key in self._cache:
            return self._cache[key]
        if frame == 0:
            rows = ["...O...", "...L...", "..LWL..", "OLWWWLO", "..LWL..", "...L...", "...O..."]
        else:
            rows = [".O...O.", "..L.L..", "..LWL..", "..WWW..", "..LWL..", "..L.L..", ".O...O."]
        pal = {"W": "#ffffff", "L": _mix(color, "#ffffff", 0.55), "O": color}
        return self.sprite(key, rows, pal, S)

    def code_image(self, glyph, bright, color):
        S = self.scale
        key = ("code", glyph, bright, color, S)
        if key in self._cache:
            return self._cache[key]
        g = _text_grid(glyph, CODE_FONT)
        if bright and "_" in glyph:          # blinking terminal cursor
            for row in g[5:]:
                for x, ch in enumerate(row):
                    if ch == "F" and x >= len(row) - 5:
                        row[x] = "."
        for y in range(len(g)):
            for x in range(len(g[0])):
                if g[y][x] == "F" and (y == 0 or g[y - 1][x] == "."):
                    g[y][x] = "H"                # lit top edge of each stroke
        g = _outline(g, "K", diag=True)
        fill = _mix(color, "#ffffff", 0.45) if bright else color
        pal = {"F": fill, "H": "#e6fffb", "K": "#1a1e27"}
        return self.sprite(key, self._rows(g), pal, max(2, int(round(S * 0.8))))

    def bit_image(self, ch, age):
        cell = max(2, int(round(self.scale * 0.6)))
        key = ("bit", ch, age, cell)
        if key in self._cache:
            return self._cache[key]
        col = ("#c9ffbf", "#39d353", "#26a641", "#166b2c")[age]
        return self.sprite(key, BITS[ch], {"#": col}, cell)

    def small_heart_image(self, color):
        S = self.scale
        key = ("sheart", color, S)
        if key in self._cache:
            return self._cache[key]
        g = _outline(_grid(SMALL_HEART), "K", diag=False)
        pal = {"P": color, "H": "#ffe3ef", "K": _mix(color, "#3a0018", 0.6)}
        return self.sprite(key, self._rows(g), pal, S)

    def big_heart_image(self, w):
        S = self.scale
        key = ("bheart", w, S)
        if key in self._cache:
            return self._cache[key]
        g = _outline(_heart_grid(w), "K", diag=False)
        pal = {"P": PINK, "H": "#ffe3ef", "S": "#d93d80", "K": "#6e1236"}
        return self.sprite(key, self._rows(g), pal, S)

    def rock_image(self, frame):
        S = self.scale
        key = ("rock", frame, S)
        if key in self._cache:
            return self._cache[key]
        g = _grid(ROCK)
        for _ in range(frame):
            g = _rot(g)
        pal = {"K": "#2f2f33", "L": "#c9c5bc", "M": "#8f8b84", "D": "#5f5c58", "C": "#4a4844"}
        return self.sprite(key, self._rows(g), pal, S)

    def boom_palette(self, color):
        if not color:
            return ("#fffbe8", "#ffe066", "#ff9a2e", "#e2452b", "#7a6a63", "#463c3a")
        return ("#ffffff", _mix(color, "#ffffff", 0.6), _mix(color, "#ffffff", 0.2), color,
                _mix(color, "#555555", 0.7), "#3b3838")

    def boom_image(self, R, k, color):
        S = self.scale
        key = ("boom", R, k, color, S)
        if key in self._cache:
            return self._cache[key]
        rnd = random.Random(R * 31 + 7)
        ph = [rnd.uniform(0, 6.28) for _ in range(3)]
        rnd = random.Random(R * 131 + k)
        grow = (0.45, 0.75, 1.0, 1.08, 1.13, 1.17, 1.2)[k]
        hollow = (0, 0, 0, 0.2, 0.42, 0.6, 0.75)[k]
        drop = (0, 0, 0, 0.05, 0.18, 0.35, 0.55)[k]
        n = int(R * 1.5) + 2
        letters = "WYORSD"
        g = [["."] * (2 * n + 1) for _ in range(2 * n + 1)]
        for y in range(2 * n + 1):
            for x in range(2 * n + 1):
                dx, dy = x - n, y - n
                d = math.hypot(dx, dy)
                ang = math.atan2(dy, dx)
                noise = 0.16 * math.sin(3 * ang + ph[0]) + 0.1 * math.sin(5 * ang + ph[1]) + 0.07 * math.sin(8 * ang + ph[2])
                re = R * grow * (1 + noise)
                if d > re:
                    continue
                f = d / max(re, 0.01)
                if f < hollow or (drop and rnd.random() < drop):
                    continue
                g[y][x] = letters[max(0, min(5, int(f * 3.2 + k * 0.62)))]
        pal = dict(zip(letters, self.boom_palette(color)))
        return self.sprite(key, self._rows(g), pal, S)

    def ring_image(self, r, thin, color):
        S = self.scale
        r = max(2, int(r))
        key = ("ring", r, thin, color, S)
        if key in self._cache:
            return self._cache[key]
        cells, n = _ring_cells(r, 1.0 if thin else 1.9)
        g = [["."] * (2 * n + 1) for _ in range(2 * n + 1)]
        for x, y, d in cells:
            g[y + n][x + n] = "O" if d >= r else "Y"
        pal = self.boom_palette(color)
        return self.sprite(key, self._rows(g), {"Y": pal[1], "O": pal[2]}, S)

    def shield_image(self, r, glint, color):
        S = self.scale
        key = ("shield", r, glint, color, S)
        if key in self._cache:
            return self._cache[key]
        n = r + 2
        g = [["."] * (2 * n + 1) for _ in range(2 * n + 1)]
        ga = glint * math.pi / 4
        for y in range(-n, n + 1):
            for x in range(-n, n + 1):
                d = math.hypot(x, y)
                ang = math.atan2(y, x)
                if abs(d - r) <= 0.5:
                    da = abs((ang - ga + math.pi) % (2 * math.pi) - math.pi)
                    g[y + n][x + n] = "W" if da < 0.28 else "C"
                elif abs(d - (r + 1)) <= 0.5:
                    g[y + n][x + n] = "K"
                elif abs(d - (r - 1)) <= 0.5 and -2.6 < ang < -1.6:
                    g[y + n][x + n] = "L"          # inner highlight arc, upper-left
                elif abs(d - (r - 2.5)) <= 0.5 and -2.45 < ang < -2.05:
                    g[y + n][x + n] = "W"          # bubble glint
        pal = {"C": color, "K": _mix(color, "#0b1a33", 0.55), "L": _mix(color, "#ffffff", 0.55), "W": "#ffffff"}
        return self.sprite(key, self._rows(g), pal, S)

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
        # big text: draw on a 2x/3x sub-grid so the outline stays a sensible thickness
        sub = 3 if z >= 15 else 2 if z >= 8 else 1
        if sub > 1:
            g = [[ch for ch in row for _ in range(sub)] for row in g for _ in range(sub)]
        g = _outline(g, "K", diag=True)
        # drop shadow down-right
        for _ in range(1 if sub == 1 else 2):
            h, w = len(g), len(g[0])
            g = [r + ["."] for r in g] + [["."] * (w + 1)]
            for y in range(h, 0, -1):
                for x in range(w, 0, -1):
                    if g[y][x] == "." and g[y - 1][x - 1] != ".":
                        g[y][x] = "D"
        z = max(1, int(round(z / float(sub))))
        pal = {"F": color, "H": _mix(color, "#ffffff", 0.55), "S": _mix(color, "#000000", 0.25),
               "K": "#141018", "D": "#141018", "h": PINK}
        return self.sprite(key, self._rows(g), pal, z)
