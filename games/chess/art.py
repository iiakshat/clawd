"""art.py - the look of Clawd Chess: a flat, straight-on board in a choice of themes, two piece sets (the crisp
flat "Clawd" set from pieces.py and the shaded "Classic 3D" turned pieces drawn here), lichess-style markers
(last move, legal-move dots, capture rings, right-click arrows and circles), the UI palettes (dark / light with an
orange or neon accent: set_ui), and the sounds.

    view = View(x=40, y=56, sq=76, flip=False)      # board's top-left corner and square size, px
    view.rect(sq) -> pygame.Rect    view.center(sq) -> (x, y)    view.pick(x, y) -> square or None
    img = board(view, "orange")                      # the squares + coordinates (redraw when the view changes)
    set_ui("light", "neon")                          # swap the palette: art.BG, art.TEXT, art.ACCENT... change
    card(surf, rect)                                 # a panel with a clear 1 px border
    img = piece_img("N", 76, "clawd")                # a 76x76 surface, the piece standing in it ("classic" too)
    ghost("N", 76, "clawd")                          # hologram (dragging, Clawd's best move)
    dot(surf, view, sq) / ring(surf, view, sq) / arrow(surf, a, b, colour) / circle_mark(surf, view, sq, colour)
    add_sounds(audio)                                # once: chess_move, chess_capture, chess_castle, chess_check...

Classic pieces are surfaces of revolution: a radius profile per height (piecewise lines + spheres), shaded per
pixel (Lambert + Blinn highlight + a soft rim light on the dark set), drawn 2x and smoothed down. Everything is
cached, so it's cheap per frame.
"""
import math
import random
from array import array

import pygame

from . import pieces

# ---------------------------------------------------------------- UI colours (set_ui() picks a palette)
# Every module reads these as art.NAME at draw time, so set_ui() can swap them while the game runs.

PALETTES = {
    "dark": {"BG": (24, 24, 27), "PANEL": (33, 33, 37), "PANEL_HI": (45, 45, 50), "PANEL_LINE": (60, 60, 67),
             "TEXT": (236, 236, 240), "MUTED": (158, 158, 168), "FAINT": (108, 108, 118), "INK": (30, 30, 33),
             "SHADE": (8, 8, 10), "SOFT": (40, 40, 45)},
    "light": {"BG": (240, 238, 234), "PANEL": (255, 255, 255), "PANEL_HI": (238, 236, 232),
              "PANEL_LINE": (216, 213, 207), "TEXT": (28, 28, 31), "MUTED": (102, 100, 98), "FAINT": (150, 148, 144),
              "INK": (28, 28, 31), "SHADE": (40, 38, 34), "SOFT": (247, 246, 243)},
}
ACCENTS = {                 # (mode, accent) -> (accent, hover, text on it)
    ("dark", "orange"): ((222, 124, 88), (236, 146, 112), (255, 255, 255)),
    ("light", "orange"): ((206, 104, 68), (222, 124, 88), (255, 255, 255)),
    ("dark", "neon"): ((40, 232, 196), (120, 255, 226), (10, 22, 20)),
    ("light", "neon"): ((0, 160, 146), (0, 184, 168), (255, 255, 255)),
}
UI_MODES = {"dark": "Dark", "light": "Light"}
UI_ACCENTS = {"orange": "Orange", "neon": "Neon"}

BG, PANEL, PANEL_HI, PANEL_LINE = (24, 24, 27), (33, 33, 37), (45, 45, 50), (60, 60, 67)   # = dark
TEXT, MUTED, FAINT, INK = (236, 236, 240), (158, 158, 168), (108, 108, 118), (30, 30, 33)
SHADE, SOFT = (8, 8, 10), (40, 40, 45)
ACCENT, ACCENT_HI, ON_ACCENT = ACCENTS[("dark", "orange")]
UI = {"mode": "dark", "accent": "orange"}
ORANGE, ORANGE_HI = (217, 119, 87), (232, 140, 108)                 # Clawd's own colour (always)
GOOD, BAD, GOLD = (110, 180, 90), (226, 88, 78), (230, 184, 76)
CHECK = (236, 70, 70)
ARROWS = {"g": (21, 120, 27), "r": (204, 48, 36), "b": (0, 48, 136), "y": (230, 160, 0)}   # lichess-like


def set_ui(mode="dark", accent="orange"):
    """Switch the UI palette: mode "dark" / "light", accent "orange" / "neon" (unknown values: the default)."""
    global BG, PANEL, PANEL_HI, PANEL_LINE, TEXT, MUTED, FAINT, INK, SHADE, SOFT, ACCENT, ACCENT_HI, ON_ACCENT
    mode = mode if mode in PALETTES else "dark"
    accent = accent if accent in UI_ACCENTS else "orange"
    p = PALETTES[mode]
    BG, PANEL, PANEL_HI, PANEL_LINE = p["BG"], p["PANEL"], p["PANEL_HI"], p["PANEL_LINE"]
    TEXT, MUTED, FAINT, INK, SHADE, SOFT = p["TEXT"], p["MUTED"], p["FAINT"], p["INK"], p["SHADE"], p["SOFT"]
    ACCENT, ACCENT_HI, ON_ACCENT = ACCENTS[(mode, accent)]
    UI.update(mode=mode, accent=accent)
    for k in [k for k in _cache if k[0] == "g"]:                      # holograms are drawn in the accent
        del _cache[k]


def mix(a, b, k):
    """Colour a blended toward b by k (0..1)."""
    return tuple(int(x + (y - x) * k) for x, y in zip(a, b))


# ---------------------------------------------------------------- board themes: (name, light, dark)

THEMES = {
    "orange": ("Clawd", (244, 228, 206), (208, 136, 96)),
    "neon": ("Neon", (222, 240, 246), (72, 132, 178)),
    "green": ("Green", (235, 236, 208), (119, 149, 86)),
    "brown": ("Wood", (240, 217, 181), (181, 136, 99)),
    "blue": ("Blue", (222, 227, 230), (140, 162, 173)),
    "grey": ("Grey", (220, 220, 214), (152, 150, 144)),
    "purple": ("Lilac", (232, 226, 240), (150, 128, 182)),
}
PIECE_SETS = {"clawd": "Clawd (flat)", "classic": "Classic 3D"}
HILITE = (246, 246, 105)                                            # last move / selected square (blended)
HINT = (20, 24, 16)                                                 # legal-move dots and rings
WHITE_SET = {"base": (246, 243, 236), "amb": 0.44, "kd": 0.6, "spec": (255, 255, 255), "ks": 0.5,
             "rim": (0, 0, 0), "kr": 0.0, "line": (92, 88, 80)}
BLACK_SET = {"base": (58, 55, 52), "amb": 0.55, "kd": 0.75, "spec": (235, 235, 225), "ks": 0.7,
             "rim": (150, 150, 140), "kr": 0.3, "line": (14, 13, 12)}

UNIT = 0.66                # classic pieces: px per profile unit at scale 1
SUPER = 2                  # drawn this much bigger, then smoothed down


def theme(name):
    """(light, dark) square colours of a board theme (unknown names give the Clawd orange one)."""
    t = THEMES.get(name) or THEMES["orange"]
    return t[1], t[2]


# ---------------------------------------------------------------- the board's geometry


class View:
    """Where the board is on screen: top-left corner, square size, and whether Black is at the bottom (flip)."""

    def __init__(self, x=40, y=56, sq=76, flip=False):
        self.x, self.y, self.sq, self.flip = x, y, sq, flip
        self.sq_w = sq

    def size(self):
        return self.sq * 8

    def frame(self):
        return pygame.Rect(self.x, self.y, self.sq * 8, self.sq * 8)

    def cell(self, sq):
        """(column from the left, row from the TOP) of a square on screen."""
        f, r = sq % 8, sq // 8
        return (7 - f, r) if self.flip else (f, 7 - r)

    def square_at(self, c, r):
        """The square at (column from the left, row from the top) as seen."""
        return (r * 8 + (7 - c)) if self.flip else ((7 - r) * 8 + c)

    def rect(self, sq):
        c, r = self.cell(sq)
        return pygame.Rect(self.x + c * self.sq, self.y + r * self.sq, self.sq, self.sq)

    def center(self, sq):
        c, r = self.cell(sq)
        return (self.x + (c + 0.5) * self.sq, self.y + (r + 0.5) * self.sq)

    def pick(self, sx, sy):
        c, r = int((sx - self.x) // self.sq), int((sy - self.y) // self.sq)
        if not (0 <= c < 8 and 0 <= r < 8) or sx < self.x or sy < self.y:
            return None
        return self.square_at(c, r)


# ---------------------------------------------------------------- piece shapes

def _lin(points):
    def r(h):
        if h < points[0][0] or h > points[-1][0]:
            return 0.0
        for (h0, r0), (h1, r1) in zip(points, points[1:]):
            if h0 <= h <= h1:
                return r0 + (r1 - r0) * ((h - h0) / (h1 - h0) if h1 > h0 else 0)
        return 0.0
    return r


def _ball(c, rad, sx=1.0):
    def r(h):
        d = rad * rad - (h - c) ** 2
        return math.sqrt(d) * sx if d > 0 else 0.0
    return r


BASE = [(0, 32), (5, 32), (6, 29), (11, 28), (13, 23)]
SHAPES = {
    "p": ([_lin([(0, 29), (5, 29), (6, 26), (10, 25), (12, 21), (31, 12), (33, 18), (37, 18), (39, 10), (46, 9)]),
           _ball(58, 14.5)], 73),
    "r": ([_lin(BASE + [(56, 19), (58, 25), (79, 25)])], 79),
    "b": ([_lin([(0, 30), (5, 30), (6, 27), (10, 26), (12, 21), (48, 10), (50, 17), (54, 17), (56, 9), (60, 9)]),
           _ball(73, 16, 0.82), _ball(93, 5)], 98),
    "q": ([_lin(BASE + [(56, 11), (58, 19), (62, 19), (64, 11), (68, 12), (84, 23), (94, 23)]), _ball(98, 5)], 103),
    "k": ([_lin([(0, 34), (5, 34), (6, 31), (11, 30), (13, 24), (60, 12), (62, 21), (66, 21), (68, 12), (72, 13),
                 (88, 22), (92, 22), (94, 15), (95, 0)])], 116),
    "n": ([_lin(BASE + [(22, 21), (25, 25), (29, 25), (30, 18)])], 104),
}
KNIGHT_HEAD = [(17, 28), (21, 46), (20, 63), (16, 77), (9, 89), (8, 101), (1, 93), (-6, 90), (-18, 82), (-28, 72),
               (-31, 63), (-26, 57), (-14, 59), (-6, 55), (-12, 44), (-16, 28)]


def _mask(kind, h, t):
    """Cut details into the turned shape: rook battlements, queen crown points, bishop mitre slit."""
    if kind == "r" and h > 70:
        return not (0.2 < abs(t) < 0.44)
    if kind == "q" and h > 85:
        w = 0.15 * (1 - (h - 85) / 10)
        return w > 0 and any(abs(t - c) < w for c in (-0.78, -0.39, 0, 0.39, 0.78))
    return True


def _shade(st, n, tint=1.0):
    """Lit colour of a surface normal n (unit, camera looks along -z) for a piece set."""
    lx, ly, lz = -0.52, 0.62, 0.59
    nx, ny, nz = n
    dif = max(0.0, nx * lx + ny * ly + nz * lz)
    hx, hy, hz = lx, ly + 0.25, lz + 1.0
    hl = math.sqrt(hx * hx + hy * hy + hz * hz)
    spec = max(0.0, (nx * hx + ny * hy + nz * hz) / hl) ** 36
    rim = (1 - max(0.0, nz)) ** 2.2
    light = (st["amb"] + st["kd"] * dif) * tint
    out = []
    for i in range(3):
        v = st["base"][i] * light + st["spec"][i] * spec * st["ks"] + st["rim"][i] * rim * st["kr"]
        out.append(max(0, min(255, int(v))))
    return out


def _render(p):
    """The piece at SUPER x UNIT px per unit, as (surface, anchor x, anchor y = bottom)."""
    kind, st = p.lower(), (WHITE_SET if p.isupper() else BLACK_SET)
    funcs, top = SHAPES[kind]
    ppu = UNIT * SUPER
    w, h = int(36 * 2 * ppu) + 4, int((top + 4) * ppu) + 4
    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    cx, base_y = w / 2, h - 2

    def radius(hh):
        return max(f(hh) for f in funcs)
    px = pygame.PixelArray(surf)
    for y in range(h):
        hh = (base_y - y) / ppu
        if hh < 0 or hh > top + 2:
            continue
        r = radius(hh)
        if r <= 0.4:
            continue
        slope = (radius(hh + 0.6) - radius(hh - 0.6)) / 1.2
        up = max(-1.8, min(1.8, -slope))
        rpx = r * ppu
        for x in range(int(cx - rpx), int(cx + rpx) + 1):
            if not 0 <= x < w:
                continue
            t = (x + 0.5 - cx) / rpx
            if abs(t) > 1 or not _mask(kind, hh, t):
                continue
            nz = math.sqrt(max(0.0, 1 - t * t))
            n = (t, up * 0.55 * nz + 0.08, nz)
            ln = math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2)
            c = _shade(st, (n[0] / ln, n[1] / ln, n[2] / ln))
            if kind == "b" and 62 < hh < 82 and abs(t - (0.05 + (hh - 66) * 0.028)) < 0.07:
                c = [int(v * 0.45) for v in st["base"]]                       # the mitre's slit
            px[x, y] = (*c, 255)
    if kind == "k":                                                           # the cross
        for (x0, x1, h0, h1) in ((-3.2, 3.2, 94, 116), (-10, 10, 102, 108)):
            for y in range(int(base_y - h1 * ppu), int(base_y - h0 * ppu)):
                for x in range(int(cx + x0 * ppu), int(cx + x1 * ppu)):
                    t = (x - cx) / (10 * ppu)
                    tv = (base_y - y) / ppu
                    nz = 0.9
                    c = _shade(st, (t * 0.4, 0.15 if tv > 110 else 0.05, nz))
                    px[x, y] = (*c, 255)
    if kind == "n":
        _knight_head(px, w, h, cx, base_y, ppu, st)
    del px
    if kind == "n":                                            # mane: little dark notches down the neck
        for i in range(7):
            mx, my = cx + (15 - i * 0.6) * ppu, int(base_y - (82 - i * 7) * ppu)
            for x in range(int(mx), int(mx + 2.4 * ppu)):
                if 0 <= x < w and 0 <= my < h:
                    c = surf.get_at((x, my))
                    if c.a:
                        surf.set_at((x, my), (int(c.r * 0.7), int(c.g * 0.7), int(c.b * 0.7), 255))
    return surf, (cx, base_y)


def _knight_head(px, w, h, cx, base_y, ppu, st):
    poly = [(cx + x * ppu, base_y - y * ppu) for x, y in KNIGHT_HEAD]
    ys = [p[1] for p in poly]
    for y in range(int(min(ys)), int(max(ys)) + 1):
        xs = []
        for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
            if (y0 <= y < y1) or (y1 <= y < y0):
                xs.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
        xs.sort()
        for a, b in zip(xs[0::2], xs[1::2]):
            span = max(1.0, b - a)
            for x in range(int(a), int(b) + 1):
                if not 0 <= x < w or not 0 <= y < h:
                    continue
                t = 2 * (x + 0.5 - a) / span - 1
                nz = math.sqrt(max(0.0, 1 - t * t))
                hh = (base_y - y) / ppu
                c = _shade(st, (t * 0.9, 0.25 if hh > 85 else 0.05, max(0.25, nz)))
                px[x, y] = (*c, 255)
    dark = tuple(int(v * 0.3) for v in st["base"]) if st is WHITE_SET else (20, 18, 26)
    eye = (cx - 11 * ppu, base_y - 80 * ppu)
    for dx in range(-int(2.2 * ppu), int(2.2 * ppu) + 1):
        for dy in range(-int(1.6 * ppu), int(1.6 * ppu) + 1):
            x, y = int(eye[0] + dx), int(eye[1] + dy)
            if 0 <= x < w and 0 <= y < h and (dx / (2.2 * ppu)) ** 2 + (dy / (1.6 * ppu)) ** 2 <= 1:
                px[x, y] = (*dark, 255)
    nos = (cx - 27 * ppu, base_y - 64 * ppu)
    for dx in range(-int(1.4 * ppu), int(1.4 * ppu) + 1):
        for dy in range(-int(1.2 * ppu), int(1.2 * ppu) + 1):
            x, y = int(nos[0] + dx), int(nos[1] + dy)
            if 0 <= x < w and 0 <= y < h:
                px[x, y] = (*dark, 255)


_cache = {}


def _base(p):
    key = ("base", p)
    hit = _cache.get(key)
    if hit is None:
        surf, (ax, ay) = _render(p)
        # a thin dark contour for readability on every square colour
        st = WHITE_SET if p.isupper() else BLACK_SET
        mask = pygame.mask.from_surface(surf)
        line = mask.to_surface(setcolor=(*st["line"], 255), unsetcolor=(0, 0, 0, 0))
        out = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
        for d in ((-SUPER, 0), (SUPER, 0), (0, -SUPER), (0, SUPER)):
            out.blit(line, d)
        out.blit(surf, (0, 0))
        hit = _cache[key] = (out, (ax, ay))
    return hit


def _classic(p, size):
    """A classic (turned) piece fitted into a size x size square, standing on its lower edge."""
    surf, (ax, ay) = _base(p)
    k = size * 0.9 / surf.get_height()
    img = pygame.transform.smoothscale(surf, (max(1, int(surf.get_width() * k)), max(1, int(surf.get_height() * k))))
    out = pygame.Surface((size, size), pygame.SRCALPHA)
    out.blit(img, ((size - img.get_width()) // 2, size - img.get_height() - int(size * 0.04)))
    return out


def fast(surf):
    """surf in the display's pixel format (blits ~40x faster than a raw RGBA SVG render); as is without a display."""
    try:
        if pygame.display.get_surface() is not None:
            return surf.convert_alpha()
    except Exception:
        pass
    return surf


def piece_img(p, size, style="clawd"):
    """Piece letter p (upper case = White) as a size x size surface in the chosen set ("clawd" / "classic")."""
    size = max(8, int(size))
    key = ("pi", p, size, style)
    hit = _cache.get(key)
    if hit is None:
        hit = _cache[key] = fast(_classic(p, size) if style == "classic" else pieces.piece_img(p, size))
    return hit


def ghost(p, size, style="clawd", alpha=150):
    """The piece as a translucent green hologram (where a dragged piece would land, Clawd's best move)."""
    key = ("g", p, int(size), style, alpha, ACCENT)
    hit = _cache.get(key)
    if hit is None:
        surf = piece_img(p, size, style)
        mask = pygame.mask.from_surface(surf, 40)
        g = mask.to_surface(setcolor=(*ACCENT, alpha), unsetcolor=(0, 0, 0, 0))
        for x, y in mask.outline(2):
            g.set_at((x, y), (*ACCENT_HI, 230))
        hit = _cache[key] = fast(g)
    return hit


def warm(size=76, style="clawd"):
    """Render every piece once (call at start so the first frames don't stutter)."""
    for p in "KQRBNPkqrbnp":
        piece_img(p, size, style)


# ---------------------------------------------------------------- board & markers

def board(view, name="orange"):
    """The squares with coordinates inside the edge squares, in the other square colour (like lichess)."""
    light, dark = theme(name)
    n = view.sq
    surf = pygame.Surface((n * 8, n * 8))
    font = pygame.font.Font(None, max(14, int(n * 0.24)))
    for sq in range(64):
        is_light = (sq % 8 + sq // 8) % 2 == 1
        r = view.rect(sq).move(-view.x, -view.y)
        surf.fill(light if is_light else dark, r)
        c, row = view.cell(sq)
        ink = dark if is_light else light
        if row == 7:
            t = font.render("abcdefgh"[sq % 8], True, ink)
            surf.blit(t, (r.right - t.get_width() - 3, r.bottom - t.get_height() - 1))
        if c == 0:
            t = font.render(str(sq // 8 + 1), True, ink)
            surf.blit(t, (r.x + 3, r.y + 2))
    return surf


def square_fill(surf, view, sq, rgba):
    """Tint one square (last move, selection, check)."""
    layer = pygame.Surface((view.sq, view.sq), pygame.SRCALPHA)
    layer.fill(rgba)
    surf.blit(layer, view.rect(sq))


def dot(surf, view, sq, color=HINT, alpha=60):
    """A legal quiet move: a soft dot in the middle of the square."""
    key = ("dot", view.sq, color, alpha)
    img = _cache.get(key)
    if img is None:
        img = _cache[key] = pygame.Surface((view.sq, view.sq), pygame.SRCALPHA)
        r = view.sq * 0.17
        _aa_circle(img, (view.sq / 2, view.sq / 2), r, (*color, alpha))
    surf.blit(img, view.rect(sq))


def ring(surf, view, sq, color=HINT, alpha=60):
    """A legal capture: a ring around the square's edge."""
    key = ("ring", view.sq, color, alpha)
    img = _cache.get(key)
    if img is None:
        n = view.sq
        big = pygame.Surface((n * 4, n * 4), pygame.SRCALPHA)
        pygame.draw.circle(big, (*color, alpha), (n * 2, n * 2), n * 2, int(n * 0.36))
        img = _cache[key] = pygame.transform.smoothscale(big, (n, n))
    surf.blit(img, view.rect(sq))


def circle_mark(surf, view, sq, color, alpha=200):
    """A right-click circle around a square."""
    key = ("cm", view.sq, color, alpha)
    img = _cache.get(key)
    if img is None:
        n = view.sq
        big = pygame.Surface((n * 4, n * 4), pygame.SRCALPHA)
        pygame.draw.circle(big, (*color, alpha), (n * 2, n * 2), int(n * 1.9), int(n * 0.24))
        img = _cache[key] = pygame.transform.smoothscale(big, (n, n))
    surf.blit(img, view.rect(sq))


def _aa_circle(surf, c, r, rgba):
    """A filled anti-aliased circle (drawn 4x and smoothed down)."""
    k = 4
    w, h = surf.get_size()
    big = pygame.Surface((w * k, h * k), pygame.SRCALPHA)
    pygame.draw.circle(big, rgba, (c[0] * k, c[1] * k), r * k)
    surf.blit(pygame.transform.smoothscale(big, (w, h)), (0, 0))


def shadow(w, h, alpha=70):
    """A soft dark ellipse w x h px to stand a figure on."""
    key = ("shadow", w, h, alpha)
    img = _cache.get(key)
    if img is None:
        img = pygame.Surface((w, h), pygame.SRCALPHA)
        for i in range(4):
            pygame.draw.ellipse(img, (0, 0, 0, alpha // 4), img.get_rect().inflate(-i * w // 8, -i * h // 8))
        _cache[key] = img
    return img


def glow(r, color):
    key = ("glow", r, color)
    img = _cache.get(key)
    if img is None:
        img = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
        for i in range(r, 0, -2):
            a = int(200 * (1 - i / r) ** 1.4)
            pygame.draw.circle(img, (*color, a), (r, r), i)
        _cache[key] = img
    return img


def arrow(surf, a, b, color, width=14, alpha=170, start_gap=0.0):
    """A thick smooth translucent arrow from screen point a to b (drawn 3x and smoothed). start_gap px: begin a
    little away from a, so the piece under it stays visible (right-click arrows)."""
    ax, ay = a
    bx, by = b
    d = math.hypot(bx - ax, by - ay)
    if d < 1:
        return
    ux, uy = (bx - ax) / d, (by - ay) / d
    ax, ay = ax + ux * start_gap, ay + uy * start_gap
    head = min(width * 2.2, d * 0.5)
    ex, ey = bx - ux * head, by - uy * head
    nx, ny = -uy, ux
    k, pad = 3, width * 2
    x0, y0 = min(ax, bx) - pad, min(ay, by) - pad
    w, h = int(abs(bx - ax) + pad * 2), int(abs(by - ay) + pad * 2)
    big = pygame.Surface((w * k, h * k), pygame.SRCALPHA)
    hw = width / 2
    pts = [(ax + nx * hw, ay + ny * hw), (ex + nx * hw, ey + ny * hw), (ex + nx * hw * 2.3, ey + ny * hw * 2.3),
           (bx, by), (ex - nx * hw * 2.3, ey - ny * hw * 2.3), (ex - nx * hw, ey - ny * hw), (ax - nx * hw, ay - ny * hw)]
    pygame.draw.polygon(big, (*color, 255), [((x - x0) * k, (y - y0) * k) for x, y in pts])
    layer = pygame.transform.smoothscale(big, (w, h))
    layer.set_alpha(alpha)
    surf.blit(layer, (x0, y0))


def panel(surf, rect, color=None, alpha=255, radius=6, border=None, width=1):
    """A rounded panel (cached by size and look, so drawing many each frame is cheap). border: a 1 px line colour."""
    r = pygame.Rect(rect)
    color = PANEL if color is None else color
    key = ("panel", r.size, tuple(color), alpha, radius, tuple(border) if border else None, width)
    layer = _cache.get(key)
    if layer is None:
        layer = pygame.Surface(r.size, pygame.SRCALPHA)
        pygame.draw.rect(layer, (*color, alpha), layer.get_rect(), border_radius=radius)
        if border:
            pygame.draw.rect(layer, (*border, 255), layer.get_rect(), width, border_radius=radius)
        if len(_cache) > 3000:
            _cache.clear()
        _cache[key] = layer
    surf.blit(layer, r.topleft)


def card(surf, rect, color=None, border=None, radius=6):
    """The standard UI card: a panel with a clear 1 px border in the current palette."""
    panel(surf, rect, PANEL if color is None else color, 255, radius, PANEL_LINE if border is None else border)


def shade(surf, rgba=None):
    """Dim the whole screen behind an overlay (in the palette's shade colour unless rgba is given)."""
    rgba = rgba or (*SHADE, 150)
    key = ("shade", surf.get_size(), tuple(rgba))
    layer = _cache.get(key)
    if layer is None:
        layer = _cache[key] = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
        layer.fill(rgba)
    surf.blit(layer, (0, 0))


# ---------------------------------------------------------------- sounds (synthesized, standard library only)
# A part is (kind, freq, amp, decay /s, start s[, freq2]):
#   "s" sine (freq2: glide to it), "b" bell (sine + 2 inharmonic partials), "q" soft square (Clawd's voice),
#   "n" white noise, "l" low-passed noise (freq = cutoff Hz; freq2: cutoff glide), "h" a gentle swell (no attack)
# SOUNDS[name] = (list of variants (each a list of parts), length s, gain). Variants are picked at random.
# Built in a daemon thread at SYNTH_RATE and cached in %APPDATA%\Clawd\chess_sfx.bin, so start-up stays quick.

SYNTH_RATE = 22050


def _thock(p=1.0, amp=1.0, t=0.0):
    """Wood on wood: a low knock, a hollow body and a short click."""
    return [("l", 1700 * p, 0.9 * amp, 55, t), ("s", 170 * p, 0.7 * amp, 38, t), ("s", 410 * p, 0.35 * amp, 70, t),
            ("n", 0, 0.35 * amp, 420, t)]


def _notes(freqs, gap, decay=5.0, amp=0.5, kind="b"):
    return [(kind, f, amp, decay, i * gap) for i, f in enumerate(freqs)]


PENTA = [523, 587, 659, 784, 880, 1047, 1175, 1319]
SOUNDS = {
    "chess_move": ([_thock(p) for p in (0.94, 1.0, 1.07)], 0.16, 0.6),
    "chess_capture": ([_thock(p * 0.85, 1.0) + _thock(p * 1.1, 0.8, 0.05) for p in (0.95, 1.05)], 0.24, 0.75),
    "chess_castle": ([_thock(1.0, 0.9) + _thock(1.12, 0.8, 0.11)], 0.26, 0.6),
    "chess_drop": ([_thock(p, 0.6) for p in (1.1, 1.2, 1.3, 1.4)], 0.12, 0.28),
    "chess_land": ([_thock(0.8, 0.8)], 0.14, 0.35),
    "chess_check": ([_notes([1046, 1568], 0.07, 7, 0.45)], 0.7, 0.4),
    "chess_promote": ([_notes([523, 659, 784, 1047, 1319], 0.06, 6, 0.4)], 0.9, 0.45),
    "chess_illegal": ([[("s", 190, 0.6, 16, 0, 160), ("s", 180, 0.4, 16, 0.08, 150)]], 0.3, 0.35),
    "chess_tick": ([[("s", 1500, 0.5, 70, 0), ("n", 0, 0.2, 500, 0)]], 0.06, 0.3),
    "chess_tock": ([[("s", 1900, 0.5, 70, 0), ("n", 0, 0.25, 500, 0)]], 0.06, 0.4),
    "chess_heart": ([[("s", 62, 1.0, 14, 0), ("l", 300, 0.5, 30, 0), ("s", 58, 0.8, 14, 0.16), ("l", 260, 0.4, 30, 0.16)]],
                    0.45, 0.7),
    "chess_vote": ([_notes([740, 988], 0.05, 25, 0.4, "s")], 0.2, 0.4),
    "chess_pop": ([[("s", 900, 0.5, 40, 0, 1500), ("s", 1770, 0.2, 50, 0.02)]], 0.12, 0.4),
    "chess_grade": ([[("s", 1300, 0.4, 60, 0), ("s", 1950, 0.2, 70, 0.015)]], 0.09, 0.22),
    "chess_count": ([[("s", 1400, 0.4, 60, 0)]], 0.05, 0.2),
    "chess_whoosh": ([[("l", 300, 0.9, 6, 0, 3200), ("h", 0, 0, 0, 0)]], 0.32, 0.3),
    "chess_flip": ([[("l", 500, 0.8, 9, 0, 4000)]], 0.25, 0.3),
    "chess_squeak": ([[("s", 820, 0.6, 14, 0, 1400)], [("s", 1100, 0.6, 14, 0, 700)]], 0.14, 0.35),
    "chess_sparkle": ([_notes([2093, 2637, 3136, 2349, 3520], 0.04, 18, 0.25, "s")], 0.4, 0.25),
    "chess_gong": ([[("b", 196, 0.6, 2.6, 0), ("b", 294, 0.35, 3.2, 0.02), ("l", 600, 0.3, 20, 0)]], 1.3, 0.35),
    "chess_win": ([_notes([523, 659, 784, 1047], 0.11, 3.5, 0.45) + [("b", 1319, 0.3, 3, 0.44)]], 1.4, 0.5),
    "chess_loss": ([_notes([392, 311, 262], 0.22, 3.0, 0.45)], 1.3, 0.45),
    "chess_draw": ([_notes([523, 523], 0.2, 4.0, 0.4) + [("b", 392, 0.3, 4, 0.4)]], 1.0, 0.4),
    "chess_snore": ([[("l", 400, 0.6, 3, 0, 900)]], 0.5, 0.12),
    "chess_babble": ([[("q", f, 0.5, 18, 0, f * g)] for f, g in ((520, 1.12), (580, 0.92), (640, 1.08), (700, 0.9),
                                                                    (600, 1.2), (560, 1.0), (760, 0.86))], 0.085, 0.16),
}
SOUNDS.update({f"chess_note{i}": ([_notes([f, f * 2], 0.0, 6, 0.4)], 0.5, 0.35) for i, f in enumerate(PENTA)})
_built = {}                      # name -> [array of mono int16 samples at SYNTH_RATE] (process-wide)


def _synth(parts, length, rate=SYNTH_RATE):
    n = int(rate * length)
    out = [0.0] * n
    rng = random.Random(len(parts) * 7 + int(length * 1000))
    two_pi = 2 * math.pi
    for part in parts:
        kind, freq, amp, decay, start = part[:5]
        f2 = part[5] if len(part) > 5 else None
        if kind == "h" or amp == 0:
            continue
        s0 = int(start * rate)
        if s0 >= n:
            continue
        phase, lp = 0.0, 0.0
        span = max(1, n - s0)
        for i in range(s0, n):
            t = (i - s0) / rate
            env = math.exp(-decay * t) * min(1.0, t * 1200)
            if env < 0.0008 and t > 0.01:
                break
            f = freq if f2 is None else freq + (f2 - freq) * ((i - s0) / span)
            if kind == "n":
                v = rng.random() * 2 - 1
            elif kind == "l":
                a = min(1.0, two_pi * f / rate)
                lp += a * ((rng.random() * 2 - 1) - lp)
                v = lp * 2.2
                if f2 is not None:                       # a swell for sweeps
                    env = math.sin(math.pi * min(1.0, (i - s0) / span)) * min(1.0, math.exp(-decay * t) * 3)
            else:
                phase += two_pi * f / rate
                if kind == "s":
                    v = math.sin(phase)
                elif kind == "b":
                    v = math.sin(phase) + 0.45 * math.sin(phase * 2.76) + 0.25 * math.sin(phase * 5.4)
                else:                                      # "q": a rounded square with a little vibrato
                    x = math.sin(phase + 0.3 * math.sin(t * 40))
                    v = max(-0.6, min(0.6, x * 1.8)) + 0.2 * math.sin(phase * 2)
            out[i] += amp * env * v
    peak = max(1e-6, max(abs(v) for v in out))
    tail = min(n, int(rate * 0.006))                       # fade the very end: no click
    for i in range(tail):
        out[n - 1 - i] *= i / tail
    return array("h", (int(v / peak * 0.9 * 32000) for v in out))


def _sig():
    import zlib
    return f"{zlib.crc32(repr(sorted((k, repr(v)) for k, v in SOUNDS.items())).encode()):08x}/{SYNTH_RATE}"


def _load_cache(path):
    try:
        with open(path, "rb") as f:
            head = f.readline().decode("utf-8").split("\t")
            if head[0] != "clawd-chess-sfx-1":
                return {}
            out = {}
            for item in head[1:]:
                name, count = item.rsplit(":", 1)
                vs = []
                for n in count.split(","):
                    a = array("h")
                    a.frombytes(f.read(int(n) * 2))
                    vs.append(a)
                out[name] = vs
            return out
    except Exception:
        return {}


def _save_cache(path, built):
    try:
        import os
        os.makedirs(os.path.dirname(path), exist_ok=True)
        names = sorted(built)
        head = "clawd-chess-sfx-1\t" + "\t".join(f"{k}:" + ",".join(str(len(a)) for a in built[k]) for k in names)
        with open(path, "wb") as f:
            f.write(head.encode("utf-8") + b"\n")
            for k in names:
                for a in built[k]:
                    f.write(a.tobytes())
    except Exception:
        pass


def _cache_path():
    import os
    from games.common import APP_DIR
    return os.path.join(APP_DIR, "chess_sfx.bin")


def _register(audio, name, variants):
    """Hand pygame each variant as a little in-memory WAV: SDL converts rate and channels in C (fast)."""
    import io
    import wave
    snds = []
    for a in variants:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SYNTH_RATE)
            w.writeframes(a.tobytes())
        buf.seek(0)
        snds.append(pygame.mixer.Sound(file=buf))
    audio.add(name, snds, SOUNDS[name][2])


def _build(audio):
    import time
    try:
        path = _cache_path()
        sig = _sig()
        if not _built:
            cached = _load_cache(path)
            if cached.get("_sig") and cached["_sig"][0].tobytes().decode("utf-8", "ignore").strip() == sig:
                _built.update({k: v for k, v in cached.items() if k != "_sig"})
        fresh = False
        order = ["chess_move", "chess_capture", "chess_check", "chess_babble"] + sorted(SOUNDS)
        for name in dict.fromkeys(order):
            if name not in _built:
                variants, length, _gain = SOUNDS[name]
                _built[name] = [_synth(v, length) for v in variants]
                fresh = True
                time.sleep(0)
            if not audio.has(name):
                _register(audio, name, _built[name])
        if fresh:
            tag = array("h")
            tag.frombytes((sig + (" " if len(sig) % 2 else "")).encode("utf-8"))
            _save_cache(path, dict(_built, _sig=[tag]))
    except Exception:
        pass


def add_sounds(audio):
    """Register the synthesized sounds with games.audio.Audio (in the background; silently skipped without a
    mixer). Names: see SOUNDS (chess_move, chess_capture, chess_babble, chess_note0..7, chess_win...)."""
    if not getattr(audio, "ok", False) or not hasattr(audio, "add") or getattr(audio, "_chess_sfx", False):
        return None
    try:
        init = pygame.mixer.get_init()
        if not init or init[1] != -16:
            return None
        audio._chess_sfx = True
        import threading
        th = threading.Thread(target=_build, args=(audio,), daemon=True, name="chess-sfx")
        th.start()
        return th
    except Exception:
        return None
