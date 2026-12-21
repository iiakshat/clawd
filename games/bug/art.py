"""art.py - the office's pixel art: floors, walls with depth, furniture, wall decor (pre-rendered once into map
chunks), the dynamic props drawn every frame (doors, vents, blinking server LEDs, task markers, the emergency
button...), effect sprites (knife, blood, dust) and the floor plan for the map overlay.

Everything static is painted at "art scale" (1 art px = 3 screen px, a tile = 16 art px) on one surface, then cut
into 576 px chunks scaled x3 (crisp pixels, cheap to blit).
"""
import math
import random

import pygame

from . import world
from .world import ART, GH, GW, TILE

A = 16                    # art px per tile
CHUNK = 192               # art px per chunk side (576 screen px)
OUT = (22, 24, 32)


def hexc(h):
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def sh(c, f):
    """Scale a colour's brightness."""
    return (max(0, min(255, int(c[0] * f))), max(0, min(255, int(c[1] * f))), max(0, min(255, int(c[2] * f))))


def mix(a, b, t):
    return (int(a[0] + (b[0] - a[0]) * t), int(a[1] + (b[1] - a[1]) * t), int(a[2] + (b[2] - a[2]) * t))


def col(c):
    return hexc(c) if isinstance(c, str) else c


# ---------------------------------------------------------------- floors
FLOOR = {
    "hall": (150, 156, 172), "office": (86, 100, 134), "meeting": (150, 102, 66), "server": (172, 178, 190),
    "it": (72, 100, 132), "ceo": (138, 90, 52), "library": (58, 98, 80), "gym": (60, 63, 72),
    "mail": (148, 144, 136), "game": (88, 72, 138), "restroom": (214, 224, 230), "reception": (222, 216, 204),
    "cafe": (222, 208, 178), "kitchen": (92, 98, 110), "door": (120, 126, 140),
}
FACE = {
    "hall": (172, 178, 194), "office": (196, 188, 170), "meeting": (176, 152, 128), "server": (100, 114, 134),
    "it": (146, 168, 190), "ceo": (124, 62, 66), "library": (92, 118, 94), "gym": (168, 170, 182),
    "mail": (158, 148, 128), "game": (108, 88, 150), "restroom": (196, 214, 224), "reception": (214, 204, 186),
    "cafe": (210, 176, 134), "kitchen": (176, 190, 198),
}
CAP, CAP_EDGE, TRIM = (50, 54, 72), (30, 32, 44), (226, 222, 214)


def _noise(s, rng, base, amt, n):
    w, h = s.get_size()
    for _ in range(n):
        x, y = rng.randrange(w), rng.randrange(h)
        f = 1 + rng.uniform(-amt, amt)
        s.set_at((x, y), sh(base, f))


def floor_tile(style, tx, ty):
    """One 16x16 art tile for a floor style (deterministic per tile)."""
    rng = random.Random(tx * 7919 + ty * 104729 + hash(style) % 1000)
    base = FLOOR.get(style, (120, 120, 120))
    s = pygame.Surface((A, A))
    s.fill(base)
    if style == "hall":
        _noise(s, rng, base, 0.05, 20)
        if tx % 2 == 0:
            s.fill(sh(base, 0.9), (0, 0, 1, A))
        if ty % 2 == 0:
            s.fill(sh(base, 0.9), (0, 0, A, 1))
    elif style == "office":
        _noise(s, rng, base, 0.12, 60)
        if (tx + ty) % 2:
            s.fill((232, 232, 240), special_flags=pygame.BLEND_MULT)
        s.fill(sh(base, 0.85), (0, 0, A, 1))
        s.fill(sh(base, 0.85), (0, 0, 1, A))
        _noise(s, rng, base, 0.15, 40)
    elif style in ("meeting",):
        for row in range(4):
            c = sh(base, rng.uniform(0.9, 1.08))
            s.fill(c, (0, row * 4, A, 4))
            s.fill(sh(base, 0.72), (0, row * 4 + 3, A, 1))
            cut = rng.randrange(A)
            if rng.random() < 0.5:
                s.fill(sh(base, 0.72), (cut, row * 4, 1, 3))
        _noise(s, rng, base, 0.08, 14)
    elif style == "server":
        s.fill(sh(base, 0.7), (0, 0, A, 1))
        s.fill(sh(base, 0.7), (0, 0, 1, A))
        s.fill(sh(base, 1.06), (1, 1, A - 2, 1))
        if (tx * 3 + ty) % 4 == 0:
            for yy in range(3, 14, 3):
                for xx in range(3, 14, 3):
                    s.set_at((xx, yy), sh(base, 0.68))
        _noise(s, rng, base, 0.04, 8)
    elif style == "it":
        _noise(s, rng, base, 0.12, 50)
        for i in range(0, A, 4):
            s.set_at(((i + ty * 4) % A, (i + tx * 4) % A), sh(base, 1.2))
    elif style == "ceo":
        # herringbone parquet
        a, b = base, sh(base, 0.86)
        for yy in range(A):
            for xx in range(A):
                k = ((xx + yy) // 4 + (tx + ty)) % 2
                c = a if k else b
                if (xx - yy) % 8 == 0:
                    c = sh(c, 0.82)
                s.set_at((xx, yy), c)
        _noise(s, rng, base, 0.06, 10)
    elif style == "library":
        _noise(s, rng, base, 0.1, 40)
        if (tx + ty) % 2 == 0:
            for i in range(4):
                s.set_at((8 + i, 8 - i), sh(base, 1.2))
                s.set_at((8 - i, 8 - i), sh(base, 1.2))
    elif style == "gym":
        for _ in range(24):
            s.set_at((rng.randrange(A), rng.randrange(A)), rng.choice([(90, 94, 104), (110, 70, 70), (70, 90, 120)]))
        s.fill(sh(base, 0.8), (0, 0, A, 1))
    elif style == "mail":
        _noise(s, rng, base, 0.09, 70)
        if rng.random() < 0.12:
            x, y = rng.randrange(4, 12), rng.randrange(4, 12)
            for i in range(5):
                s.set_at((x + i, y + (i % 2)), sh(base, 0.75))
        if tx % 3 == 0:
            s.fill(sh(base, 0.85), (0, 0, 1, A))
    elif style == "game":
        c = base if (tx + ty) % 2 else (70, 120, 140)
        s.fill(c)
        _noise(s, rng, c, 0.1, 30)
        s.set_at((4, 4), (230, 200, 90))
        s.set_at((11, 11), (230, 120, 160))
    elif style == "restroom":
        for yy in range(0, A, 4):
            for xx in range(0, A, 4):
                s.fill(sh(base, rng.uniform(0.97, 1.03)), (xx, yy, 4, 4))
        for i in range(0, A, 4):
            s.fill((176, 190, 198), (i, 0, 1, A))
            s.fill((176, 190, 198), (0, i, A, 1))
    elif style == "reception":
        _noise(s, rng, base, 0.03, 20)
        if rng.random() < 0.6:
            x, y = rng.randrange(A), 0
            for yy in range(A):
                x = (x + rng.choice((-1, 0, 1))) % A
                s.set_at((x, yy), sh(base, 0.86))
        if tx % 2 == 0:
            s.fill(sh(base, 0.88), (0, 0, 1, A))
        if ty % 2 == 0:
            s.fill(sh(base, 0.88), (0, 0, A, 1))
    elif style == "cafe":
        c = base if (tx + ty) % 2 else (88, 150, 146)
        s.fill(c)
        _noise(s, rng, c, 0.05, 14)
        s.fill(sh(c, 0.88), (0, A - 1, A, 1))
    elif style == "kitchen":
        for yy in range(0, A, 8):
            off = 4 if (yy // 8) % 2 else 0
            for xx in range(-8, A, 8):
                s.fill(sh(base, rng.uniform(0.92, 1.08)), (xx + off, yy, 8, 8))
                s.fill((70, 74, 84), (xx + off, yy, 1, 8))
            s.fill((70, 74, 84), (0, yy, A, 1))
    elif style == "door":
        s.fill((96, 100, 112))
        for i in range(0, A, 3):
            s.fill((132, 138, 150), (0, i, A, 1))
    return s


# ---------------------------------------------------------------- drawing helpers
def box(s, x, y, w, h, top, front=None, depth=2, out=OUT, hi=True):
    """A 3/4-view block: top surface, darker front face of `depth` px, dark outline."""
    top = col(top)
    x, y, w, h = int(x), int(y), int(w), int(h)
    pygame.draw.rect(s, out, (x, y, w, h))
    s.fill(top, (x + 1, y + 1, w - 2, max(1, h - 2 - depth)))
    if hi:
        s.fill(sh(top, 1.12), (x + 1, y + 1, w - 2, 1))
    if depth > 0:
        s.fill(col(front) if front else sh(top, 0.68), (x + 1, y + h - 1 - depth, w - 2, depth))


def shadow(s, x, y, w, h, k=0.78):
    """Contact shadow under an object's front edge."""
    m = int(255 * k)
    s.fill((m, m, int(m * 1.04) if m < 245 else 255), (int(x) + 1, int(y + h), int(w), 2), special_flags=pygame.BLEND_MULT)
    s.fill((m + 20, m + 20, m + 24), (int(x + w), int(y) + 2, 1, int(h)), special_flags=pygame.BLEND_MULT)


def dot(s, c, x, y, w=1, h=1):
    s.fill(col(c), (int(x), int(y), w, h))


def disc(s, c, x, y, r):
    pygame.draw.circle(s, col(c), (int(x), int(y)), max(1, int(r)))


def ell(s, c, x, y, w, h):
    pygame.draw.ellipse(s, col(c), (int(x), int(y), int(w), int(h)))


def screen_lines(s, rng, x, y, w, h, base=(40, 110, 200), line=(160, 220, 255)):
    s.fill(base, (x, y, w, h))
    for r in range(y + 1, y + h - 1, 2):
        ll = rng.randrange(2, max(3, w - 2))
        ind = rng.randrange(0, 3)
        s.fill(rng.choice([line, (255, 200, 120), (140, 240, 160)]), (x + 1 + ind, r, min(ll, w - 2 - ind), 1))


# ---------------------------------------------------------------- furniture (art coords)
def f_desk(s, x, y, w, h, it, rng):
    wood = rng.random() < 0.35
    top = (172, 126, 84) if wood else (208, 204, 194)
    box(s, x, y, w, h, top, depth=3)
    face = it.get("face", 1)
    mx = x + w // 2 - 6
    if face == 1:
        dot(s, OUT, mx, y + 1, 12, 8)
        if it.get("bug"):
            s.fill((200, 50, 50), (mx + 1, y + 2, 10, 6))
            for r in range(y + 3, y + 7, 2):
                s.fill((255, 170, 170), (mx + 2, r, rng.randrange(3, 8), 1))
        else:
            screen_lines(s, rng, mx + 1, y + 2, 10, 6)
        dot(s, (70, 74, 84), mx + 5, y + 9, 2, 1)
        dot(s, (226, 228, 232), mx + 1, y + 10, 10, 2)
        dot(s, (150, 154, 162), mx + 1, y + 11, 10, 1)
        dot(s, (226, 228, 232), mx + 13, y + 10, 2, 2)
    else:
        dot(s, (226, 228, 232), mx + 1, y + 2, 10, 2)
        dot(s, (54, 58, 68), mx, y + h - 9, 12, 4)
        dot(s, (84, 88, 100), mx + 1, y + h - 9, 10, 1)
    r = rng.random()
    if r < 0.3:
        disc(s, rng.choice([(240, 240, 236), (210, 70, 60), (70, 130, 220)]), x + 4, y + 5, 2)
        dot(s, (90, 60, 40), x + 4, y + 5)
    elif r < 0.55:
        dot(s, (246, 246, 240), x + w - 9, y + 3, 6, 5)
        dot(s, (200, 200, 196), x + w - 8, y + 5, 4, 1)
    elif r < 0.7:
        dot(s, (250, 220, 90), x + 3, y + 3, 3, 3)
        dot(s, (250, 150, 180), x + 7, y + 4, 3, 3)
    elif r < 0.8:
        dot(s, (60, 140, 70), x + w - 6, y + 2, 3, 3)
        dot(s, (180, 100, 60), x + w - 6, y + 5, 3, 2)


def f_chair(s, x, y, w, h, it, rng):
    c = rng.choice([(54, 60, 80), (70, 64, 92), (44, 70, 80), (82, 56, 60)])
    ell(s, OUT, x, y + 1, w, h - 1)
    ell(s, c, x + 1, y + 2, w - 2, h - 3)
    dot(s, sh(c, 1.3), x + 3, y + 3, w - 6, 1)
    dot(s, sh(c, 0.7), x + 2, y + (h - 3 if it.get("down") else 1), w - 4, 2)


def f_mchair(s, x, y, w, h, it, rng):
    c = (64, 82, 110)
    ell(s, OUT, x, y, w, h)
    ell(s, c, x + 1, y + 1, w - 2, h - 2)
    if it.get("down"):
        dot(s, sh(c, 0.65), x + 2, y + h - 4, w - 4, 3)
    else:
        dot(s, sh(c, 0.65), x + 2, y + 1, w - 4, 3)
    dot(s, sh(c, 1.3), x + 3, y + h // 2, w - 6, 1)


def _leaves(s, rng, cx, cy, r, n, greens=((52, 128, 66), (74, 160, 80), (40, 104, 56), (96, 180, 96))):
    for i in range(n):
        a = rng.uniform(0, 6.28)
        d = rng.uniform(0, r * 0.75)
        lx, ly = cx + math.cos(a) * d, cy + math.sin(a) * d * 0.8
        lr = rng.uniform(r * 0.3, r * 0.55)
        disc(s, OUT, lx, ly + 1, lr + 1)
    for i in range(n):
        a = rng.uniform(0, 6.28)
        d = rng.uniform(0, r * 0.75)
        lx, ly = cx + math.cos(a) * d, cy + math.sin(a) * d * 0.8
        lr = rng.uniform(r * 0.3, r * 0.55)
        disc(s, rng.choice(greens), lx, ly, lr)
        dot(s, (150, 210, 130), lx - 1, ly - lr * 0.6)


def f_plant(s, x, y, w, h, it, rng):
    px_, pw = x + w // 2 - 4, 8
    dot(s, OUT, px_, y + h - 7, pw, 7)
    dot(s, (186, 96, 60), px_ + 1, y + h - 6, pw - 2, 5)
    dot(s, (214, 126, 86), px_ + 1, y + h - 6, pw - 2, 1)
    _leaves(s, rng, x + w / 2, y + h / 2 - 3, min(w, h) * 0.55, 9)


def f_bigplant(s, x, y, w, h, it, rng):
    px_, pw = x + w // 2 - 5, 10
    dot(s, OUT, px_, y + h - 8, pw, 8)
    dot(s, (232, 228, 220), px_ + 1, y + h - 7, pw - 2, 6)
    dot(s, (200, 196, 188), px_ + 1, y + h - 3, pw - 2, 2)
    cx, cy = x + w / 2, y + h / 2 - 5
    for i in range(9):
        a = -math.pi / 2 + (i - 4) * 0.42
        for t in range(1, 11):
            lx, ly = cx + math.cos(a) * t * 1.1, cy + math.sin(a) * t * 0.9 + t * t * 0.05
            disc(s, (40, 110, 56) if t % 3 else (70, 150, 76), lx, ly, 2 - t / 10)
    _leaves(s, rng, cx, cy, 6, 6)


def f_couch(s, x, y, w, h, it, rng):
    c = col(it.get("color", "#3b4a6b"))
    box(s, x, y, w, h, c, depth=3)
    dot(s, sh(c, 0.75), x + 1, y + 1, w - 2, 5)
    dot(s, sh(c, 1.15), x + 1, y + 1, w - 2, 1)
    dot(s, sh(c, 0.7), x + 1, y + 6, 4, h - 7)
    dot(s, sh(c, 0.7), x + w - 5, y + 6, 4, h - 7)
    seats = max(1, (w - 10) // 18)
    sw = (w - 10) / seats
    for i in range(1, seats):
        dot(s, sh(c, 0.6), x + 5 + int(i * sw), y + 7, 1, h - 10)
    if w > 30:
        disc(s, (226, 190, 90), x + 9, y + 8, 3)


def f_armchair(s, x, y, w, h, it, rng):
    f_couch(s, x, y, w, h, it, rng)


def f_coffeetable(s, x, y, w, h, it, rng):
    box(s, x, y, w, h, (150, 108, 70), depth=2)
    dot(s, (230, 90, 80), x + 4, y + 3, 6, 4)
    dot(s, (250, 250, 246), x + 5, y + 4, 4, 1)
    disc(s, (240, 240, 236), x + w - 7, y + 5, 2)


def f_cooler(s, x, y, w, h, it, rng):
    box(s, x, y + 5, w, h - 5, (222, 226, 232), depth=4)
    disc(s, OUT, x + w / 2, y + 5, 5)
    disc(s, (96, 168, 236), x + w / 2, y + 5, 4)
    dot(s, (190, 230, 255), x + w / 2 - 2, y + 3, 2, 2)
    dot(s, (220, 60, 60), x + 3, y + h - 6)
    dot(s, (60, 120, 230), x + w - 4, y + h - 6)


def f_printer(s, x, y, w, h, it, rng):
    box(s, x, y, w, h, (200, 204, 212), depth=5)
    dot(s, (44, 48, 56), x + 4, y + 3, w - 8, 3)
    dot(s, (246, 246, 242), x + 6, y + h - 6, w - 12, 2)
    dot(s, (80, 220, 110), x + w - 5, y + h - 4)
    dot(s, (120, 124, 132), x + 3, y + h - 4, 6, 1)


def f_rack(s, x, y, w, h, it, rng):
    dot(s, OUT, x, y, w, h)
    dot(s, (46, 50, 62), x + 1, y + 1, w - 2, 4)
    dot(s, (64, 70, 86), x + 1, y + 1, w - 2, 1)
    dot(s, (26, 29, 37), x + 1, y + 5, w - 2, h - 6)
    for r in range(y + 7, y + h - 2, 3):
        dot(s, (40, 44, 56), x + 2, r, w - 4, 1)
        dot(s, (56, 60, 74), x + 3, r + 1, 3, 1)
    dot(s, (60, 66, 82), x + 1, y + 5, 1, h - 6)


def f_crac(s, x, y, w, h, it, rng):
    box(s, x, y, w, h, (196, 202, 210), depth=8)
    for i in range(3):
        cx = x + 8 + i * ((w - 16) // 2)
        disc(s, (120, 126, 136), cx, y + 6, 4)
        disc(s, (80, 86, 96), cx, y + 6, 2)
    for r in range(y + h - 8, y + h - 1, 2):
        dot(s, (130, 136, 146), x + 2, r, w - 4, 1)
    dot(s, (90, 200, 255), x + w - 6, y + h - 7, 2, 1)


def f_console(s, x, y, w, h, it, rng):
    box(s, x, y, w, h, (74, 80, 94), depth=3)
    for i in range(2):
        mx = x + 4 + i * 16
        dot(s, OUT, mx, y + 1, 14, 9)
        screen_lines(s, rng, mx + 1, y + 2, 12, 7, base=(20, 60, 40), line=(90, 240, 120))
    dot(s, (200, 204, 210), x + 8, y + 12, 18, 2)


def f_patchrack(s, x, y, w, h, it, rng):
    f_rack(s, x, y, w, h, it, rng)
    for r in range(y + 8, y + h - 4, 3):
        for c in range(x + 3, x + w - 3, 2):
            dot(s, rng.choice([(230, 70, 60), (70, 140, 240), (240, 200, 60), (80, 200, 110), (200, 200, 210)]),
                c, r)


def f_cable_run(s, x, y, w, h, it, rng):
    dot(s, (48, 52, 62), x, y, w, h)
    cols = [(220, 70, 60), (70, 140, 240), (240, 200, 60), (80, 200, 110)]
    if w > h:
        for i, c in enumerate(cols[: max(1, h - 1)]):
            dot(s, c, x, y + 1 + i % max(1, h - 1), w, 1) if i < h - 1 else None
    else:
        for i, c in enumerate(cols[: max(1, w - 1)]):
            dot(s, c, x + 1 + i, y, 1, h) if i < w - 1 else None


def f_extinguisher(s, x, y, w, h, it, rng):
    dot(s, OUT, x + 1, y + 2, w, h - 2)
    dot(s, (214, 48, 44), x + 2, y + 3, w - 2, h - 4)
    dot(s, (255, 120, 110), x + 2, y + 3, 1, h - 5)
    dot(s, (30, 30, 34), x + 2, y, 3, 3)


def f_shelf_parts(s, x, y, w, h, it, rng):
    box(s, x, y, w, h, (150, 156, 168), depth=6)
    for i in range(x + 2, x + w - 4, 5):
        c = rng.choice([(176, 128, 80), (70, 120, 200), (60, 64, 72), (220, 220, 214)])
        dot(s, c, i, y + h - 6, 4, 4)
        dot(s, sh(c, 1.2), i, y + h - 6, 4, 1)
    for i in range(x + 2, x + w - 4, 7):
        dot(s, rng.choice([(60, 64, 72), (200, 200, 196), (90, 200, 110)]), i, y + 2, 5, 3)


def f_helpdesk(s, x, y, w, h, it, rng):
    box(s, x, y, w, h, (196, 200, 210), front=(64, 104, 160), depth=7)
    for i in range(3):
        mx = x + 10 + i * (w - 24) // 2
        dot(s, (54, 58, 68), mx, y + 2, 12, 3)
        dot(s, (84, 88, 100), mx, y + 2, 12, 1)
    cx, cy = x + w // 2, y + h - 4
    disc(s, (240, 240, 236), cx, cy, 3)
    dot(s, (64, 104, 160), cx - 1, cy - 2, 2, 1)
    dot(s, (64, 104, 160), cx, cy - 1, 1, 1)
    dot(s, (64, 104, 160), cx, cy + 1, 1, 1)
    dot(s, (120, 170, 230), x + 2, y + h - 7, w - 4, 1)


def _laptop(s, x, y, glow=(80, 160, 230)):
    dot(s, OUT, x, y, 10, 9)
    dot(s, (40, 44, 54), x + 1, y + 1, 8, 4)
    dot(s, glow, x + 2, y + 2, 6, 2)
    dot(s, (196, 200, 208), x + 1, y + 5, 8, 3)
    dot(s, (150, 154, 162), x + 2, y + 6, 6, 1)


def f_workbench(s, x, y, w, h, it, rng):
    box(s, x, y, w, h, (176, 136, 94), depth=4)
    _laptop(s, x + 4, y + 2)
    _laptop(s, x + w - 16, y + 2, (240, 180, 60))
    dot(s, (60, 64, 74), x + w // 2 - 3, y + 5, 6, 3)


def f_devdesk(s, x, y, w, h, it, rng):
    box(s, x, y, w, h, (60, 64, 76), depth=3)
    for i in range(3):
        mx = x + 2 + i * 13
        dot(s, OUT, mx, y + 1, 12, 8)
        screen_lines(s, rng, mx + 1, y + 2, 10, 6, base=(30, 34, 46))
    dot(s, (200, 204, 210), x + 12, y + 11, 16, 2)


def f_boxes(s, x, y, w, h, it, rng):
    box(s, x, y + 4, w, h - 4, (176, 128, 80), depth=4)
    dot(s, (210, 176, 122), x + w // 2 - 1, y + 5, 2, h - 10)
    box(s, x + 3, y, w - 7, 9, (190, 142, 92), depth=3)
    dot(s, (220, 186, 132), x + 3 + (w - 7) // 2, y + 1, 2, 5)


def f_rug(s, x, y, w, h, it, rng):
    c = col(it.get("color", "#7a2e3a"))
    dot(s, sh(c, 0.7), x, y, w, h)
    dot(s, c, x + 2, y + 2, w - 4, h - 4)
    dot(s, sh(c, 1.35), x + 4, y + 4, w - 8, 1)
    dot(s, sh(c, 1.35), x + 4, y + h - 5, w - 8, 1)
    dot(s, sh(c, 1.35), x + 4, y + 4, 1, h - 8)
    dot(s, sh(c, 1.35), x + w - 5, y + 4, 1, h - 8)
    if it.get("logo"):
        cx, cy = x + w // 2, y + h // 2
        crab = ["..##........##..", ".#..#......#..#.", ".#..#......#..#.", "..##.######.##..",
                "....########....", "...##.####.##...", "...##########...", "....########....",
                "....#.#..#.#....", "....#.#..#.#...."]
        for r, row in enumerate(crab):
            for c_, ch in enumerate(row):
                if ch == "#":
                    dot(s, (250, 214, 170), cx - 16 + c_ * 2, cy - 10 + r * 2, 2, 2)
    else:
        for yy in range(y + 8, y + h - 8, 6):
            for xx in range(x + 8, x + w - 8, 6):
                dot(s, sh(c, 1.2), xx, yy)


def f_bookshelf(s, x, y, w, h, it, rng):
    dot(s, OUT, x, y, w, h)
    dot(s, (112, 76, 46), x + 1, y + 1, w - 2, 3)
    dot(s, (134, 94, 58), x + 1, y + 1, w - 2, 1)
    dot(s, (70, 46, 28), x + 1, y + 4, w - 2, h - 5)
    rows = max(1, (h - 6) // 7)
    for r in range(rows):
        by = y + 5 + r * 7
        xx = x + 2
        while xx < x + w - 3:
            bw = rng.choice((1, 2, 2, 3))
            bh = rng.randrange(4, 7)
            c = rng.choice([(180, 60, 56), (60, 110, 180), (70, 150, 90), (220, 180, 70), (140, 80, 160),
                            (230, 230, 220), (200, 110, 60), (60, 60, 70)])
            dot(s, c, xx, by + 6 - bh, bw, bh)
            dot(s, sh(c, 1.3), xx, by + 6 - bh, bw, 1)
            xx += bw + (1 if rng.random() < 0.2 else 0)
        dot(s, (96, 64, 38), x + 1, by + 6, w - 2, 1)


def f_aquarium(s, x, y, w, h, it, rng):
    dot(s, OUT, x, y, w, h)
    dot(s, (54, 58, 66), x + 1, y + 1, w - 2, h - 2)
    for r in range(y + 2, y + h - 3):
        t = (r - y) / h
        dot(s, mix((70, 150, 210), (30, 80, 150), t), x + 2, r, w - 4, 1)
    dot(s, (210, 190, 130), x + 2, y + h - 4, w - 4, 2)
    for i in range(6):
        px_ = x + 4 + i * (w - 8) // 6
        for k in range(rng.randrange(3, 7)):
            dot(s, (60, 170, 90), px_ + (k % 2), y + h - 5 - k)
    dot(s, (200, 230, 255), x + 3, y + 2, w - 6, 1)


def f_ceodesk(s, x, y, w, h, it, rng):
    box(s, x, y, w, h, (104, 62, 40), front=(72, 42, 26), depth=6)
    dot(s, (124, 78, 50), x + 2, y + 2, w - 4, 1)
    dot(s, (54, 58, 68), x + w // 2 - 7, y + 3, 14, 4)
    dot(s, (40, 110, 70), x + 6, y + 3, 6, 3)
    dot(s, (240, 220, 120), x + 7, y + 6, 4, 1)
    dot(s, (246, 246, 240), x + w - 16, y + 4, 8, 6)
    dot(s, (200, 200, 196), x + w - 15, y + 6, 6, 1)
    dot(s, (232, 190, 80), x + w // 2 - 6, y + h - 5, 12, 2)
    dot(s, (230, 200, 120), x + w // 2 - 5, y + h - 5, 10, 1)


def f_execchair(s, x, y, w, h, it, rng):
    c = (70, 44, 34)
    ell(s, OUT, x, y, w, h)
    ell(s, c, x + 1, y + 1, w - 2, h - 2)
    dot(s, sh(c, 1.4), x + 4, y + 2, w - 8, 1)
    dot(s, sh(c, 0.7), x + 3, y + 1, w - 6, 4)


def f_globe(s, x, y, w, h, it, rng):
    dot(s, (110, 80, 50), x + w // 2 - 3, y + h - 3, 6, 2)
    dot(s, (90, 64, 40), x + w // 2, y + h - 6, 1, 3)
    cx, cy = x + w / 2, y + h / 2 - 2
    disc(s, OUT, cx, cy, 6)
    disc(s, (60, 120, 200), cx, cy, 5)
    for (a, b) in ((-2, -2), (1, 0), (-1, 2), (2, -3), (0, 1)):
        dot(s, (80, 170, 90), cx + a, cy + b, 2, 1)
    dot(s, (190, 220, 255), cx - 3, cy - 3)


def f_shredder(s, x, y, w, h, it, rng):
    box(s, x, y, w, h, (64, 68, 78), depth=6)
    dot(s, (24, 26, 32), x + 3, y + 3, w - 6, 1)
    dot(s, (232, 232, 226), x + 3, y + h - 6, w - 6, 3)
    for i in range(x + 3, x + w - 3, 2):
        dot(s, (200, 200, 196), i, y + h - 6 + (i % 3))


def f_trophy(s, x, y, w, h, it, rng):
    dot(s, OUT, x, y, w, h)
    dot(s, (110, 74, 44), x + 1, y + 1, w - 2, h - 2)
    dot(s, (150, 190, 210), x + 2, y + 3, w - 4, h - 6)
    for i, r in enumerate(range(y + 6, y + h - 4, 9)):
        cx = x + w // 2
        dot(s, (232, 190, 70), cx - 2, r, 5, 3)
        dot(s, (232, 190, 70), cx - 1, r + 3, 3, 2)
        dot(s, (255, 230, 140), cx - 2, r, 1, 2)
    dot(s, (220, 240, 255), x + 3, y + 4, 1, h - 10)


def f_readtable(s, x, y, w, h, it, rng):
    box(s, x, y, w, h, (124, 84, 52), depth=3)
    for i in range(3):
        c = rng.choice([(180, 60, 56), (60, 110, 180), (70, 150, 90), (220, 180, 70)])
        dot(s, c, x + 6 + i * 14, y + 4, 7, 5)
        dot(s, (240, 236, 220), x + 7 + i * 14, y + 5, 5, 1)


def f_lamp(s, x, y, w, h, it, rng):
    disc(s, (60, 60, 64), x + w / 2, y + h - 2, 2)
    disc(s, OUT, x + w / 2, y + h / 2 - 1, 4)
    disc(s, (244, 226, 170), x + w / 2, y + h / 2 - 1, 3)
    dot(s, (255, 250, 220), x + w / 2 - 1, y + h / 2 - 2, 2, 1)


def f_treadmill(s, x, y, w, h, it, rng):
    box(s, x, y, w, h, (60, 64, 74), depth=3)
    dot(s, (34, 36, 42), x + 3, y + 8, w - 6, h - 12)
    for r in range(y + 10, y + h - 5, 3):
        dot(s, (48, 50, 58), x + 3, r, w - 6, 1)
    dot(s, (40, 44, 54), x + 2, y + 1, w - 4, 6)
    dot(s, (80, 200, 255), x + 5, y + 2, w - 10, 3)


def f_weights(s, x, y, w, h, it, rng):
    box(s, x, y, w, h, (96, 100, 112), depth=5)
    for i in range(x + 4, x + w - 6, 9):
        disc(s, (30, 30, 36), i, y + 6, 3)
        disc(s, (30, 30, 36), i + 5, y + 6, 3)
        dot(s, (170, 170, 178), i, y + 6, 6, 1)


def f_bench(s, x, y, w, h, it, rng):
    if it.get("long"):
        box(s, x, y, w, h, (156, 116, 74), depth=2, hi=False)
        for i in range(x + 3, x + w - 2, 4):
            dot(s, (130, 94, 58), i, y + 1, 1, h - 3)
        return
    box(s, x, y, w, h, (40, 42, 52), depth=3)
    dot(s, (70, 74, 90), x + 2, y + 2, w - 4, 1)


def f_yogamat(s, x, y, w, h, it, rng):
    c = col(it.get("color", "#4f8be8"))
    dot(s, sh(c, 0.7), x, y, w, h)
    dot(s, c, x + 1, y + 1, w - 2, h - 2)
    dot(s, sh(c, 0.75), x + 1, y + 1, w - 2, 3)
    dot(s, sh(c, 1.25), x + 1, y + 4, w - 2, 1)


def f_punchbag(s, x, y, w, h, it, rng):
    disc(s, OUT, x + w / 2, y + h / 2, 7)
    disc(s, (180, 50, 50), x + w / 2, y + h / 2, 6)
    disc(s, (220, 90, 80), x + w / 2 - 2, y + h / 2 - 2, 2)


def f_cardreader(s, x, y, w, h, it, rng):
    dot(s, OUT, x, y, w, h)
    dot(s, (70, 74, 86), x + 1, y + 1, w - 2, h - 2)
    dot(s, (30, 34, 42), x + 2, y + 2, w - 4, 4)
    dot(s, (90, 230, 120), x + 2, y + 3, w - 4, 1)
    dot(s, (20, 20, 24), x + 2, y + 8, w - 4, 1)


def f_pigeonholes(s, x, y, w, h, it, rng):
    box(s, x, y, w, h, (156, 116, 74), front=(120, 86, 52), depth=12)
    for r in range(3):
        for c in range(x + 2, x + w - 5, 5):
            yy = y + h - 12 + r * 4
            dot(s, (60, 40, 24), c, yy, 4, 3)
            if rng.random() < 0.55:
                dot(s, rng.choice([(246, 246, 240), (240, 220, 160), (200, 220, 250)]), c + 1, yy + 1, 2, 2)


def f_storeshelf(s, x, y, w, h, it, rng):
    box(s, x, y, w, h, (128, 134, 146), depth=8)
    xx = x + 2
    while xx < x + w - 6:
        bw = rng.randrange(5, 9)
        c = rng.choice([(176, 128, 80), (190, 142, 92), (70, 120, 200), (90, 160, 100), (220, 220, 214)])
        dot(s, c, xx, y + h - 8, bw - 1, 6)
        dot(s, sh(c, 1.2), xx, y + h - 8, bw - 1, 1)
        dot(s, c, xx + 1, y + 2, bw - 3, 4)
        xx += bw
    dot(s, (240, 200, 60), x, y + h + 1, w, 1)


def f_handtruck(s, x, y, w, h, it, rng):
    dot(s, (200, 60, 50), x + 1, y, 1, h)
    dot(s, (200, 60, 50), x + w - 2, y, 1, h)
    box(s, x + 1, y + 4, w - 2, h - 6, (176, 128, 80), depth=2)
    disc(s, OUT, x + 2, y + h - 1, 1)


def f_pingpong(s, x, y, w, h, it, rng):
    box(s, x, y, w, h, (36, 116, 80), front=(24, 70, 50), depth=4)
    dot(s, (240, 240, 236), x + 2, y + 2, w - 4, 1)
    dot(s, (240, 240, 236), x + 2, y + h - 6, w - 4, 1)
    dot(s, (240, 240, 236), x + 2, y + 2, 1, h - 7)
    dot(s, (240, 240, 236), x + w - 3, y + 2, 1, h - 7)
    dot(s, (240, 240, 236), x + 2, y + (h - 4) // 2, w - 4, 1)
    dot(s, (30, 30, 36), x + w // 2, y - 2, 1, h - 1)
    dot(s, (240, 240, 236), x + w // 2, y - 2, 1, 1)
    disc(s, (210, 60, 50), x + 10, y + 8, 2)
    disc(s, (60, 100, 210), x + w - 10, y + h - 10, 2)
    disc(s, (255, 250, 240), x + w // 2 + 8, y + 6, 1)


def f_foosball(s, x, y, w, h, it, rng):
    box(s, x, y, w, h, (120, 84, 52), depth=4)
    dot(s, (60, 150, 80), x + 3, y + 3, w - 6, h - 9)
    for i, c in enumerate(range(x + 6, x + w - 4, 7)):
        dot(s, (200, 204, 212), c, y - 1, 1, h - 3)
        for k in range(2):
            dot(s, (220, 60, 50) if i % 2 else (60, 100, 210), c - 1, y + 4 + k * 5, 3, 2)


def f_arcade(s, x, y, w, h, it, rng):
    c = col(it.get("color", "#9b6ee0"))
    box(s, x, y, w, h, c, depth=8)
    dot(s, OUT, x + 3, y + 2, w - 6, 7)
    for r in range(y + 3, y + 8):
        dot(s, mix((255, 120, 220), (80, 220, 255), (r - y) / 8), x + 4, r, w - 8, 1)
    dot(s, (30, 30, 34), x + 3, y + h - 7, w - 6, 3)
    dot(s, (240, 60, 60), x + 5, y + h - 6)
    dot(s, (250, 220, 70), x + 8, y + h - 6)


def f_vending(s, x, y, w, h, it, rng):
    c = col(it.get("color", "#e0413a"))
    box(s, x, y, w, h, c, depth=12)
    dot(s, OUT, x + 2, y + h - 12, w - 9, 10)
    dot(s, (24, 40, 70), x + 3, y + h - 11, w - 11, 8)
    for r in range(3):
        for k in range(4):
            dot(s, rng.choice([(240, 90, 80), (250, 210, 70), (90, 200, 110), (240, 240, 236), (120, 160, 240)]),
                x + 4 + k * 4, y + h - 10 + r * 3, 2, 2)
    dot(s, (200, 204, 212), x + w - 6, y + h - 10, 3, 5)
    dot(s, sh(c, 1.3), x + 2, y + 2, w - 4, 2)


def f_tvstand(s, x, y, w, h, it, rng):
    box(s, x, y + 6, w, h - 6 + 4, (52, 52, 62), depth=3)
    tw = w - 16
    tx = x + 8
    dot(s, OUT, tx, y - 14, tw, 20)
    dot(s, (24, 26, 34), tx + 1, y - 13, tw - 2, 18)
    for r in range(y - 12, y + 4):
        t = (r - y + 12) / 16
        dot(s, mix((70, 130, 230), (110, 200, 120), t), tx + 2, r, tw - 4, 1)
    dot(s, (240, 220, 90), tx + 8, y - 6, 4, 4)
    dot(s, (230, 70, 60), tx + tw - 14, y - 4, 4, 4)
    dot(s, (60, 64, 74), x + w // 2 - 2, y + 6, 4, 2)
    dot(s, (40, 40, 48), x + w // 2 - 6, y + 9, 12, 3)


def f_beanbag(s, x, y, w, h, it, rng):
    c = col(it.get("color", "#f2c14e"))
    ell(s, OUT, x, y + 1, w, h - 1)
    ell(s, c, x + 1, y + 2, w - 2, h - 3)
    ell(s, sh(c, 0.75), x + 5, y + 6, w - 10, h - 11)
    dot(s, sh(c, 1.3), x + 4, y + 3, 4, 1)


def f_mtable(s, x, y, w, h, it, rng):
    pygame.draw.rect(s, OUT, (x, y, w, h), border_radius=10)
    pygame.draw.rect(s, (96, 62, 40), (x + 1, y + 1, w - 2, h - 2), border_radius=9)
    pygame.draw.rect(s, (138, 92, 58), (x + 1, y + 1, w - 2, h - 7), border_radius=9)
    for r in range(y + 4, y + h - 8, 5):
        dot(s, (128, 84, 52), x + 8, r, w - 16, 1)
    dot(s, (160, 112, 72), x + 8, y + 2, w - 16, 1)
    cx, cy = x + w // 2, y + (h - 6) // 2 + 1
    disc(s, OUT, cx, cy, 7)
    disc(s, (70, 74, 86), cx, cy, 6)
    for i in range(4):
        a = i * math.pi / 2 + 0.6
        dot(s, (240, 200, 60), cx + math.cos(a) * 5 - 1, cy + math.sin(a) * 5, 2, 1)
    for k in range(5):
        _laptop(s, x + 14 + k * (w - 38) // 4, y + (8 if k % 2 else h - 20), (200, 200, 220))


def f_sidetable(s, x, y, w, h, it, rng):
    box(s, x, y, w, h, (124, 84, 52), depth=3)
    _laptop(s, x + w // 2 - 5, y + 2)


def f_sinks(s, x, y, w, h, it, rng):
    box(s, x, y, w, h, (220, 224, 230), front=(150, 160, 172), depth=5)
    for i in range(3):
        cx = x + 8 + i * (w - 16) // 2
        ell(s, (170, 192, 206), cx - 5, y + 3, 10, 6)
        ell(s, (196, 214, 226), cx - 4, y + 4, 8, 4)
        dot(s, (150, 156, 166), cx, y + 1, 1, 3)


def f_partition(s, x, y, w, h, it, rng):
    dot(s, OUT, x - 1, y, w + 2, h)
    dot(s, (176, 188, 200), x, y + 1, w, h - 2)
    dot(s, (206, 214, 224), x, y + 1, w, 2)


def f_stalldoor(s, x, y, w, h, it, rng):
    dot(s, OUT, x, y - 1, w, h + 2)
    dot(s, (150, 176, 200), x + 1, y, w - 2, max(1, h))
    dot(s, (200, 60, 60) if rng.random() < 0.3 else (80, 200, 110), x + w - 6, y, 2, 1)


def f_toilet(s, x, y, w, h, it, rng):
    dot(s, OUT, x + 1, y, w - 2, 6)
    dot(s, (236, 238, 242), x + 2, y + 1, w - 4, 4)
    ell(s, OUT, x, y + 4, w, h - 4)
    ell(s, (240, 242, 246), x + 1, y + 5, w - 2, h - 6)
    ell(s, (190, 210, 226), x + 4, y + 7, w - 8, h - 11)


def f_bin(s, x, y, w, h, it, rng):
    disc(s, OUT, x + w / 2, y + h / 2, w / 2)
    disc(s, (120, 126, 136), x + w / 2, y + h / 2, w / 2 - 1)
    disc(s, (60, 64, 72), x + w / 2, y + h / 2, w / 2 - 3)


def f_recdesk(s, x, y, w, h, it, rng):
    pygame.draw.rect(s, OUT, (x, y, w, h), border_radius=6)
    pygame.draw.rect(s, (120, 84, 56), (x + 1, y + 1, w - 2, h - 2), border_radius=6)
    pygame.draw.rect(s, (232, 228, 222), (x + 1, y + 1, w - 2, h - 12), border_radius=6)
    dot(s, (217, 119, 87), x + 10, y + h - 7, w - 20, 2)
    dot(s, (255, 170, 130), x + 10, y + h - 7, w - 20, 1)
    for i in range(2):
        dot(s, (54, 58, 68), x + w // 2 - 20 + i * 28, y + 3, 12, 4)
    dot(s, (250, 250, 246), x + 12, y + 6, 6, 5)
    disc(s, (60, 150, 80), x + w - 12, y + 7, 3)


def f_planter(s, x, y, w, h, it, rng):
    box(s, x, y + 6, w, h - 6 + 2, (150, 110, 70), depth=4)
    for i in range(x + 4, x + w - 3, 6):
        _leaves(s, rng, i, y + 6, 5, 4)
        disc(s, rng.choice([(240, 90, 120), (250, 210, 70), (240, 240, 240)]), i + 1, y + 4, 1)


def f_doormat(s, x, y, w, h, it, rng):
    dot(s, (56, 58, 66), x, y, w, h)
    for i in range(x + 3, x + w - 3, 4):
        dot(s, (76, 80, 90), i, y + 2, 2, h - 4)


def f_servcounter(s, x, y, w, h, it, rng):
    box(s, x, y, w, h, (196, 202, 212), front=(120, 128, 140), depth=7)
    foods = [(110, 190, 90), (240, 200, 90), (220, 90, 70), (240, 230, 210), (190, 120, 70)]
    for i, xx in enumerate(range(x + 4, x + w - 10, 12)):
        dot(s, (150, 156, 166), xx, y + 2, 10, 7)
        dot(s, foods[i % len(foods)], xx + 1, y + 3, 8, 5)
        dot(s, sh(foods[i % len(foods)], 1.2), xx + 2, y + 3, 3, 1)
    dot(s, (190, 230, 250), x + 2, y + 1, w - 4, 1)


def f_coffeestation(s, x, y, w, h, it, rng):
    box(s, x, y, w, h, (110, 80, 56), depth=6)
    dot(s, OUT, x + 6, y - 6, 14, 12)
    dot(s, (40, 40, 46), x + 7, y - 5, 12, 10)
    dot(s, (230, 60, 50), x + 9, y - 3, 2, 1)
    dot(s, (90, 220, 110), x + 13, y - 3, 2, 1)
    dot(s, (200, 204, 212), x + 11, y + 1, 4, 2)
    for i in range(3):
        disc(s, (240, 240, 236), x + w - 8 + (i % 2) * 3, y + 3 + i * 2, 1)


def f_longtable(s, x, y, w, h, it, rng):
    box(s, x, y, w, h, (198, 164, 120), depth=3)
    for i in range(x + 6, x + w - 6, 14):
        if rng.random() < 0.6:
            disc(s, (240, 240, 236), i, y + 6, 3)
            disc(s, rng.choice([(220, 90, 70), (110, 190, 90), (240, 200, 90)]), i, y + 6, 1)
        if rng.random() < 0.4:
            disc(s, (190, 220, 240), i + 6, y + 9, 1)


def f_bins(s, x, y, w, h, it, rng):
    for i, c in enumerate([(60, 120, 210), (70, 160, 90), (110, 114, 122)]):
        bx = x + i * (w // 3)
        box(s, bx, y, w // 3 - 1, h, c, depth=5)
        dot(s, (240, 240, 236), bx + 3, y + h - 4, w // 3 - 7, 1)


def f_counter(s, x, y, w, h, it, rng):
    box(s, x, y, w, h, (214, 216, 222), front=(96, 108, 122), depth=8)
    for i in range(x + 6, x + w - 6, 12):
        dot(s, (150, 160, 170), i, y + h - 5, 4, 1)
    if it.get("sink"):
        ell(s, (150, 164, 176), x + 12, y + 2, 16, 7)
        ell(s, (182, 196, 206), x + 13, y + 3, 14, 5)
        dot(s, (150, 156, 166), x + 19, y + 1, 2, 3)
        box(s, x + w - 26, y - 6, 18, 10, (70, 74, 84), depth=3)
        dot(s, (30, 34, 40), x + w - 23, y - 4, 10, 4)
        dot(s, (90, 220, 110), x + w - 11, y - 3)


def f_fridge(s, x, y, w, h, it, rng):
    box(s, x, y - 6, w, h + 6, (190, 196, 206), depth=14)
    dot(s, (150, 156, 166), x + 2, y + h - 9, w - 4, 1)
    dot(s, (110, 116, 126), x + w - 5, y + h - 13, 1, 4)
    dot(s, (230, 80, 70), x + 4, y + h - 13, 2, 2)
    dot(s, (250, 210, 70), x + 7, y + h - 12, 2, 2)


def f_espresso(s, x, y, w, h, it, rng):
    box(s, x, y, w, h, (110, 80, 56), depth=6)
    dot(s, OUT, x + 6, y - 9, w - 12, 15)
    dot(s, (196, 202, 212), x + 7, y - 8, w - 14, 13)
    dot(s, (230, 236, 244), x + 8, y - 7, w - 16, 2)
    dot(s, (40, 40, 46), x + 10, y - 4, w - 20, 4)
    disc(s, (30, 30, 34), x + 14, y - 1, 2)
    disc(s, (30, 30, 34), x + w - 14, y - 1, 2)
    dot(s, (230, 60, 50), x + w // 2 - 1, y - 6, 2, 1)
    for i in range(4):
        disc(s, (240, 240, 236), x + 4 + i * 3, y + 3, 1)


def f_island(s, x, y, w, h, it, rng):
    box(s, x, y, w, h, (226, 228, 232), front=(120, 84, 56), depth=10)
    disc(s, (240, 240, 236), x + w // 2, y + 8, 5)
    for (a, b, c) in ((-2, -1, (230, 60, 50)), (2, 0, (250, 200, 50)), (0, 2, (100, 190, 80))):
        disc(s, c, x + w // 2 + a, y + 8 + b, 2)
    dot(s, (150, 156, 166), x + 8, y + 5, 10, 1)


def f_stool(s, x, y, w, h, it, rng):
    disc(s, OUT, x + w / 2, y + h / 2, w / 2)
    disc(s, (180, 72, 60), x + w / 2, y + h / 2, w / 2 - 1)
    dot(s, (220, 120, 100), x + w / 2 - 1, y + 2)


def f_cafetable(s, x, y, w, h, it, rng):
    disc(s, OUT, x + w / 2, y + h / 2, w / 2)
    disc(s, (236, 236, 232), x + w / 2, y + h / 2, w / 2 - 1)
    disc(s, (120, 80, 50), x + w / 2 - 3, y + h / 2 - 2, 2)
    disc(s, (240, 240, 236), x + w / 2 + 3, y + h / 2 + 1, 2)


FURN = {k[2:]: v for k, v in globals().items() if k.startswith("f_")}


# ---------------------------------------------------------------- wall decor (on the north wall face)
def w_painting(s, x, y, w, h, it, rng):
    c = col(it.get("color", "#d9a441"))
    dot(s, OUT, x, y + 1, w, h - 3)
    dot(s, c, x + 1, y + 2, w - 2, h - 5)
    dot(s, (90, 140, 210), x + 2, y + 3, w - 4, (h - 7) // 2)
    dot(s, (80, 160, 90), x + 2, y + 3 + (h - 7) // 2, w - 4, (h - 7) - (h - 7) // 2)
    disc(s, (250, 230, 140), x + w - 7, y + 5, 1)
    for i in range(x + 3, x + w - 3, 3):
        dot(s, (60, 130, 70), i, y + 2 + (h - 7) // 2 + (i % 2), 2, 1)


def w_poster(s, x, y, w, h, it, rng):
    c = col(it.get("color", "#3fb8a6"))
    dot(s, (240, 240, 236), x, y + 1, w, h - 3)
    dot(s, c, x + 1, y + 2, w - 2, h - 5)
    dot(s, (240, 240, 236), x + 3, y + 4, w - 6, 1)
    dot(s, (240, 240, 236), x + 3, y + 6, w - 10, 1)


def w_window(s, x, y, w, h, it, rng):
    dot(s, OUT, x, y - 4, w, h + 2)
    for r in range(y - 3, y + h - 3):
        dot(s, mix((20, 26, 56), (44, 40, 86), (r - y + 3) / (h + 2)), x + 1, r, w - 2, 1)
    for i in range(10):
        dot(s, rng.choice([(250, 220, 120), (200, 220, 255), (255, 190, 90)]),
            x + 2 + rng.randrange(max(1, w - 4)), y + rng.randrange(0, max(1, h - 4)))
    for xx in range(x, x + w, 12):
        dot(s, (60, 64, 80), xx, y - 4, 1, h + 2)


def w_mirror(s, x, y, w, h, it, rng):
    dot(s, (170, 176, 188), x, y, w, h - 2)
    dot(s, (176, 206, 226), x + 1, y + 1, w - 2, h - 4)
    for i in range(0, w - 6, 18):
        for k in range(4):
            dot(s, (226, 242, 252), x + 4 + i + k, y + 1 + k, 2, 1)


def w_whiteboard(s, x, y, w, h, it, rng):
    dot(s, (170, 176, 188), x, y - 3, w, h + 1)
    dot(s, (246, 248, 250), x + 1, y - 2, w - 2, h - 1)
    for i in range(5):
        c = rng.choice([(220, 60, 60), (40, 90, 200), (40, 140, 80), (30, 30, 36)])
        xx, yy = x + 3 + rng.randrange(max(1, w - 14)), y - 1 + rng.randrange(max(1, h - 4))
        dot(s, c, xx, yy, rng.randrange(4, 12), 1)
    box_x = x + w // 2
    pygame.draw.rect(s, (40, 90, 200), (box_x, y - 1, 8, 5), 1)
    dot(s, (150, 156, 166), x + 4, y + h - 2, w - 8, 1)


def w_screen(s, x, y, w, h, it, rng):
    dot(s, OUT, x, y - 6, w, h + 4)
    dot(s, (232, 236, 244), x + 2, y - 4, w - 4, h)
    for i in range(5):
        bh = rng.randrange(2, h - 2)
        dot(s, [(217, 119, 87), (79, 139, 232), (94, 201, 120)][i % 3], x + 6 + i * 6, y - 4 + h - bh, 4, bh)
    dot(s, (60, 64, 80), x + w - 26, y - 2, 18, 1)
    dot(s, (60, 64, 80), x + w - 26, y + 1, 14, 1)


def w_kanban(s, x, y, w, h, it, rng):
    dot(s, (196, 160, 110), x, y - 2, w, h)
    for c in range(3):
        for r in range(2):
            if rng.random() < 0.85:
                dot(s, rng.choice([(250, 230, 110), (250, 160, 190), (150, 230, 150), (150, 200, 250)]),
                    x + 3 + c * (w // 3), y - 1 + r * 4, 6, 3)


def w_clock(s, x, y, w, h, it, rng):
    cx, cy = x + w // 2, y + h // 2 - 2
    disc(s, OUT, cx, cy, 5)
    disc(s, (246, 246, 240), cx, cy, 4)
    dot(s, OUT, cx, cy - 3, 1, 3)
    dot(s, OUT, cx, cy, 2, 1)


def w_thermostat(s, x, y, w, h, it, rng):
    dot(s, OUT, x, y, w, h - 4)
    dot(s, (232, 234, 238), x + 1, y + 1, w - 2, h - 6)
    dot(s, (30, 60, 40), x + 3, y + 3, w - 6, 3)
    dot(s, (100, 240, 140), x + 4, y + 4, w - 8, 1)


def w_dartboard(s, x, y, w, h, it, rng):
    cx, cy = x + w // 2, y + h // 2 - 2
    for r, c in ((6, OUT), (5, (30, 30, 30)), (4, (220, 60, 50)), (3, (240, 230, 200)), (2, (60, 150, 80)),
                 (1, (220, 60, 50))):
        disc(s, c, cx, cy, r)


def w_dryer(s, x, y, w, h, it, rng):
    dot(s, OUT, x, y, w, h - 3)
    dot(s, (232, 234, 238), x + 1, y + 1, w - 2, h - 5)
    dot(s, (150, 156, 166), x + w // 2 - 1, y + h - 5, 3, 2)


def w_logo(s, x, y, w, h, it, rng):
    dot(s, (40, 36, 34), x, y - 2, w, h)
    crab = ["#..........#", ".#........#.", "..########..", ".##.####.##.", "..########..", "..#.#..#.#.."]
    for r, row in enumerate(crab):
        for c_, ch in enumerate(row):
            if ch == "#":
                dot(s, (217, 119, 87), x + 4 + c_, y - 1 + r)
    for i in range(x + 20, x + w - 4, 4):
        dot(s, (240, 230, 220), i, y + 2, 3, 2)


def w_menuboard(s, x, y, w, h, it, rng):
    dot(s, (110, 80, 50), x, y - 3, w, h + 1)
    dot(s, (34, 40, 36), x + 1, y - 2, w - 2, h - 1)
    for r in range(3):
        dot(s, rng.choice([(240, 240, 230), (250, 210, 120), (160, 220, 250)]), x + 4, y - 1 + r * 3,
            rng.randrange(10, w - 8), 1)


def w_meltpanel(s, x, y, w, h, it, rng):
    dot(s, OUT, x, y - 4, w, h + 2)
    for i in range(x + 1, x + w - 1):
        dot(s, (240, 200, 40) if ((i - x) // 2) % 2 else (30, 30, 34), i, y - 3, 1, h)
    dot(s, (120, 126, 138), x + 3, y - 1, w - 6, h - 4)
    dot(s, (60, 170, 230), x + w // 2 - 4, y, 8, h - 6)
    dot(s, (160, 230, 255), x + w // 2 - 3, y + 1, 2, 1)


def w_patchpanel(s, x, y, w, h, it, rng):
    dot(s, OUT, x, y - 2, w, h)
    dot(s, (40, 44, 54), x + 1, y - 1, w - 2, h - 2)
    for r in range(y, y + h - 4, 3):
        for c in range(x + 2, x + w - 2, 3):
            dot(s, rng.choice([(230, 70, 60), (70, 140, 240), (240, 200, 60), (80, 200, 110)]), c, r)


def w_elecpanel(s, x, y, w, h, it, rng):
    dot(s, OUT, x, y - 4, w, h + 2)
    dot(s, (150, 156, 168), x + 1, y - 3, w - 2, h)
    dot(s, (120, 126, 138), x + 1, y + h - 5, w - 2, 1)
    bolt = [(3, 0), (2, 1), (1, 2), (2, 2), (3, 2), (2, 3), (1, 4)]
    for a, b in bolt:
        dot(s, (250, 210, 40), x + 4 + a, y - 2 + b)
    for i in range(4):
        dot(s, (40, 44, 54), x + 12 + i * 4, y - 1, 2, 4)
        dot(s, (90, 220, 110), x + 12 + i * 4, y - 1, 2, 1)


WALL = {k[2:]: v for k, v in globals().items() if k.startswith("w_")}


# ---------------------------------------------------------------- the map
class MapArt:
    """Pre-rendered office. chunks[(cx, cy)] = Surface (576 x 576 screen px)."""

    def __init__(self, office, convert=True):
        self.o = office
        aw, ah = GW * A, GH * A
        s = pygame.Surface((aw, ah))
        s.fill((10, 11, 16))
        self.leds = []            # (x, y, seed) world px of rack LEDs
        self._floors(s)
        self._walls(s)
        self._doorframes(s)
        self._furniture(s)
        self._vents(s)
        self.art = s
        self.chunks = {}
        size = CHUNK * ART
        for cy in range(0, ah, CHUNK):
            for cx in range(0, aw, CHUNK):
                w, h = min(CHUNK, aw - cx), min(CHUNK, ah - cy)
                sub = s.subsurface((cx, cy, w, h))
                big = pygame.transform.scale(sub, (w * ART, h * ART))
                if convert and pygame.display.get_surface() is not None:
                    big = big.convert()
                self.chunks[(cx // CHUNK, cy // CHUNK)] = big
        self.chunk_px = size
        self.plan, self.plan_scale = self._plan()

    def _floors(self, s):
        o = self.o
        cache = {}
        for ty in range(GH):
            for tx in range(GW):
                if o.grid[ty][tx]:
                    continue
                a = o.area[ty][tx]
                style = "door" if a == "door" else o.rooms[a]["floor"] if a in o.rooms else "hall"
                key = (style, tx % 4, ty % 4) if style not in ("ceo", "game", "cafe", "office", "hall",
                                                                "reception") else (style, tx % 4, ty % 4)
                t = cache.get(key)
                if t is None:
                    t = floor_tile(style, tx % 4, ty % 4)
                    cache[key] = t
                s.blit(t, (tx * A, ty * A))
        # soft darkening along the foot of every wall (ambient occlusion)
        for ty in range(1, GH):
            for tx in range(GW):
                if not o.grid[ty][tx] and o.grid[ty - 1][tx]:
                    s.fill((150, 150, 165), (tx * A, ty * A, A, 3), special_flags=pygame.BLEND_MULT)
                    s.fill((215, 215, 225), (tx * A, ty * A + 3, A, 2), special_flags=pygame.BLEND_MULT)
        for ty in range(GH):
            for tx in range(1, GW - 1):
                if o.grid[ty][tx]:
                    continue
                if o.grid[ty][tx - 1]:
                    s.fill((200, 200, 212), (tx * A, ty * A, 2, A), special_flags=pygame.BLEND_MULT)
                if o.grid[ty][tx + 1]:
                    s.fill((200, 200, 212), (tx * A + A - 2, ty * A, 2, A), special_flags=pygame.BLEND_MULT)

    def _walls(self, s):
        o = self.o
        W_ = o.wall_at
        for ty in range(GH):
            for tx in range(GW):
                if not o.grid[ty][tx]:
                    continue
                x, y = tx * A, ty * A
                s.fill(CAP, (x, y, A, A))
                if not W_(tx, ty + 1) and ty + 1 < GH:
                    below = o.area[ty + 1][tx]
                    style = o.rooms[below]["floor"] if below in o.rooms else "hall"
                    fc = FACE.get(style, (170, 176, 190))
                    s.fill(fc, (x, y + 6, A, 10))
                    for k in range(0, A, 4):
                        s.fill(sh(fc, 0.94), (x + k + (tx % 2), y + 8, 1, 6))
                    s.fill(TRIM, (x, y + 6, A, 1))
                    s.fill(sh(fc, 1.1), (x, y + 7, A, 1))
                    s.fill(sh(fc, 0.55), (x, y + 14, A, 2))
                    s.fill(sh(CAP, 1.25), (x, y + 5, A, 1))
                if not W_(tx, ty - 1) and ty > 0:
                    s.fill(CAP_EDGE, (x, y, A, 1))
                    s.fill(sh(CAP, 1.3), (x, y + 1, A, 1))
                if not W_(tx - 1, ty) and tx > 0:
                    s.fill(CAP_EDGE, (x, y, 1, A))
                if not W_(tx + 1, ty) and tx < GW - 1:
                    s.fill(CAP_EDGE, (x + A - 1, y, 1, A))
        # windows along the outer north wall (night city outside)
        rng = random.Random(7)
        for tx in range(2, GW - 3):
            if tx % 6 == 3 and not W_(tx, 2) and not W_(tx + 1, 2) and not W_(tx + 2, 2):
                w_window(s, tx * A + 2, A + 6, 3 * A - 4, 10, {}, rng)

    def _doorframes(self, s):
        for d in self.o.doors:
            x, y, w, h = d["tiles"]
            if d["horiz"]:
                # posts at both ends of the opening, on the wall face line
                for xx in (x * A - 2, (x + w) * A):
                    s.fill(OUT, (xx, y * A + 4, 2, A - 4))
                    s.fill((150, 156, 170), (xx, y * A + 5, 1, A - 6))
                s.fill((210, 70, 60), (x * A + w * A // 2 - 3, y * A + 3, 6, 2))
            else:
                for yy in (y * A - 2, (y + h) * A):
                    s.fill(OUT, (x * A + 2, yy, A - 4, 2))
                    s.fill((150, 156, 170), (x * A + 3, yy, A - 6, 1))

    def _furniture(self, s):
        rng = random.Random(1234)
        items = sorted(self.o.furniture, key=lambda it: (not it["k"] in ("rug", "yogamat", "doormat", "cable_run"),
                                                         it["y"] + it["h"]))
        for it in items:
            x, y, w, h = it["x"] // ART, it["y"] // ART, it["w"] // ART, it["h"] // ART
            r = random.Random(it.get("seed", x * 31 + y * 17))
            if it.get("wall"):
                fn = WALL.get(it["k"])
                if fn:
                    fn(s, x, y, w, h, it, r)
                continue
            fn = FURN.get(it["k"])
            if not fn:
                continue
            if it["solid"] and it["k"] not in ("partition",):
                shadow(s, x, y, w, h)
            fn(s, x, y, w, h, it, r)
            if it["k"] in ("rack", "patchrack"):
                for row in range(y + 7, y + h - 2, 3):
                    for k in range(2):
                        self.leds.append(((x + w - 4 - k * 2) * ART, row * ART, rng.random()))

    def _vents(self, s):
        for v in self.o.vents:
            x, y = v["x"] // ART - 8, v["y"] // ART - 5
            dot(s, OUT, x, y, 16, 10)
            dot(s, (120, 126, 138), x + 1, y + 1, 14, 8)
            for k in range(3, 14, 2):
                dot(s, (52, 56, 66), x + k, y + 2, 1, 6)
            dot(s, (170, 176, 188), x + 1, y + 1, 14, 1)

    # ---- the map overlay's floor plan
    def _plan(self):
        o = self.o
        k = 4                         # plan px per tile
        s = pygame.Surface((GW * k, GH * k), pygame.SRCALPHA)
        s.fill((0, 0, 0, 0))
        for ty in range(GH):
            for tx in range(GW):
                if o.grid[ty][tx]:
                    continue
                a = o.area[ty][tx]
                if a == "door":
                    c = (150, 160, 180)
                elif a in o.rooms and o.rooms[a]["hall"]:
                    c = (92, 100, 122)
                else:
                    style = o.rooms[a]["floor"] if a in o.rooms else "hall"
                    c = mix(FLOOR.get(style, (120, 120, 120)), (70, 80, 110), 0.55)
                s.fill(c + (255,), (tx * k, ty * k, k, k))
        for it in o.furniture:
            if it["solid"] and not it.get("wall"):
                r = pygame.Rect(it["x"] * k // TILE, it["y"] * k // TILE, max(1, it["w"] * k // TILE),
                                max(1, it["h"] * k // TILE))
                s.fill((40, 44, 60, 140), r)
        for ty in range(GH):
            for tx in range(GW):
                if o.grid[ty][tx] and any(not o.wall_at(tx + a, ty + b) for a in (-1, 0, 1) for b in (-1, 0, 1)):
                    s.fill((210, 214, 226, 255), (tx * k, ty * k, k, k))
        return s, k / TILE


# ---------------------------------------------------------------- dynamic props (world px)
def scale3(s):
    return pygame.transform.scale(s, (s.get_width() * ART, s.get_height() * ART))


_cache = {}


def cached(key, fn):
    v = _cache.get(key)
    if v is None:
        v = fn()
        _cache[key] = v
    return v


def door_panel(horiz, length, frac):
    """A closed security door (frac 0..1 = how far it has slid shut). Screen px surface."""
    def make():
        if horiz:
            s = pygame.Surface((length // ART, 16), pygame.SRCALPHA)
            w = s.get_width()
            dot(s, OUT, 0, 2, w, 14)
            dot(s, (120, 128, 144), 1, 3, w - 2, 7)
            dot(s, (86, 92, 108), 1, 10, w - 2, 5)
            for i in range(1, w - 1):
                if (i // 3) % 2:
                    dot(s, (230, 190, 40), i, 12, 1, 2)
                else:
                    dot(s, (30, 30, 36), i, 12, 1, 2)
            dot(s, (160, 168, 184), 1, 3, w - 2, 1)
            dot(s, OUT, w // 2, 3, 1, 12)
            dot(s, (230, 60, 50), w // 2 - 2, 6, 4, 3)
            dot(s, (255, 150, 140), w // 2 - 1, 6, 1, 1)
        else:
            s = pygame.Surface((16, length // ART), pygame.SRCALPHA)
            h = s.get_height()
            dot(s, OUT, 3, 0, 10, h)
            dot(s, (110, 118, 134), 4, 1, 8, h - 2)
            for i in range(1, h - 1):
                if (i // 3) % 2:
                    dot(s, (230, 190, 40), 6, i, 4, 1)
            dot(s, OUT, 4, h // 2, 8, 1)
            dot(s, (230, 60, 50), 7, h // 2 - 3, 3, 3)
        return scale3(s)
    full = cached(("door", horiz, length), make)
    if frac >= 1:
        return full
    w, h = full.get_size()
    if horiz:
        return full.subsurface((0, 0, max(1, int(w * frac)), h))
    return full.subsurface((0, 0, w, max(1, int(h * frac))))


def vent_lid(openness):
    """The vent grate lid lifted by openness 0..1 (screen px surface, anchored at the vent centre)."""
    k = int(openness * 4)

    def make():
        s = pygame.Surface((18, 18), pygame.SRCALPHA)
        hgt = max(2, 10 - k * 2)
        y0 = 13 - hgt - k
        dot(s, OUT, 1, y0, 16, hgt)
        dot(s, (150, 156, 170), 2, y0 + 1, 14, max(1, hgt - 2))
        for i in range(4, 15, 2):
            dot(s, (70, 74, 86), i, y0 + 1, 1, max(1, hgt - 2))
        if k:
            dot(s, (8, 8, 12), 2, 13 - 0, 14, 3)
        return scale3(s)
    return cached(("lid", k), make)


def knife(angle=0.0, S=3):
    """The Bug's knife (pointing right at angle 0), screen px, rotated (cached per 15 degrees)."""
    a = int(round(angle / 15.0)) * 15

    def make():
        s = pygame.Surface((14, 5), pygame.SRCALPHA)
        dot(s, (60, 36, 24), 0, 1, 4, 3)
        dot(s, (96, 60, 40), 0, 1, 4, 1)
        dot(s, (40, 40, 46), 4, 0, 1, 5)
        dot(s, OUT, 5, 1, 9, 3)
        dot(s, (214, 220, 230), 5, 1, 8, 2)
        dot(s, (255, 255, 255), 5, 1, 7, 1)
        dot(s, (214, 220, 230), 13, 2, 1, 1)
        img = pygame.transform.scale(s, (14 * S, 5 * S))
        return pygame.transform.rotate(img, -a)
    return cached(("knife", a, S), make)


def blood_pool(seed, size=1.0):
    """A cartoon blood pool (screen px), grown to `size` (0..1)."""
    k = max(1, int(size * 10))

    def base():
        rng = random.Random(seed)
        s = pygame.Surface((40, 22), pygame.SRCALPHA)
        blobs = [(20, 11, 13, 7)] + [(20 + rng.uniform(-11, 11), 11 + rng.uniform(-5, 5), rng.uniform(4, 8),
                                      rng.uniform(3, 5)) for _ in range(6)]
        for (x, y, rx, ry) in blobs:
            ell(s, (110, 14, 20), x - rx - 1, y - ry - 1, rx * 2 + 2, ry * 2 + 2)
        for (x, y, rx, ry) in blobs:
            ell(s, (168, 22, 30), x - rx, y - ry, rx * 2, ry * 2)
        for (x, y, rx, ry) in blobs[:3]:
            ell(s, (196, 34, 40), x - rx * 0.5, y - ry * 0.6, rx, ry * 0.7)
        for i in range(4):
            dot(s, (255, 120, 120), 12 + i * 5 + rng.randrange(3), 7 + rng.randrange(4))
        for i in range(6):
            a = rng.uniform(0, 6.28)
            dot(s, (150, 18, 26), 20 + math.cos(a) * rng.uniform(15, 19), 11 + math.sin(a) * rng.uniform(8, 10), 2, 1)
        return s

    def make():
        b = cached(("pool", seed), base)
        w, h = b.get_size()
        sw, sh_ = max(2, int(w * k / 10)), max(2, int(h * k / 10))
        return scale3(pygame.transform.scale(b, (sw, sh_)))
    return cached(("pool", seed, k), make)


def slash_mark(seed):
    def make():
        rng = random.Random(seed + 99)
        s = pygame.Surface((22, 14), pygame.SRCALPHA)
        for i in range(3):
            x0 = 3 + i * 5 + rng.randrange(2)
            for t in range(9):
                dot(s, (130, 16, 24) if t % 4 else (190, 40, 46), x0 + t, 2 + t + (i % 2), 2, 1)
        return scale3(s)
    return cached(("slash", seed), make)


def dust(r):
    def make():
        s = pygame.Surface((8, 8), pygame.SRCALPHA)
        disc(s, (210, 210, 220), 4, 4, max(1, r))
        return scale3(s)
    return cached(("dust", r), make)


def shadow_ellipse(w=36, h=12, alpha=90):
    def make():
        s = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.ellipse(s, (0, 0, 0, alpha), (0, 0, w, h))
        return s
    return cached(("shadow", w, h, alpha), make)


def marker(t):
    """A bouncing yellow task marker (screen px)."""
    k = int(t * 6) % 6

    def make():
        s = pygame.Surface((9, 11), pygame.SRCALPHA)
        rows = ["..#####..", ".#######.", "##YYYYY##", "##YYYYY##", ".#YYYYY#.", "..#YYY#..", "...#Y#...",
                "....#...."]
        for r, row in enumerate(rows):
            for c, ch in enumerate(row):
                if ch == "#":
                    dot(s, (70, 50, 10), c, r)
                elif ch == "Y":
                    dot(s, (255, 214, 70) if r > 2 or k < 3 else (255, 240, 160), c, r)
        return scale3(s)
    return cached(("marker", k), make)


def icon(name, size=44, color=(241, 237, 230)):
    """HUD button icons drawn in chunky pixels."""
    def make():
        g = {
            "use": ["...##...", "..####..", ".##..##.", "##.##.##", "##.##.##", ".##..##.", "..####..", "...##..."],
            "report": ["..####..", ".#....#.", "#.#..#.#", "#..##..#", "#..##..#", "#.#..#.#", ".#....#.",
                       "..####.."],
            "kill": ["......##", ".....###", "....###.", "...###..", "#.###...", ".###....", "..#.....",
                     ".#.#...."],
            "sabotage": ["...##...", "..#..#..", ".#.##.#.", "#.####.#", "#.####.#", ".#.##.#.", "..#..#..",
                         "...##..."],
            "vent": ["########", "#......#", "#.#.#.##", "#.#.#.##", "#.#.#.##", "#.#.#.##", "#......#",
                     "########"],
            "map": ["#..##..#", "##.##.##", "#.#..#.#", "#.#..#.#", "#.#..#.#", "#.#..#.#", "##.##.##",
                    "#..##..#"],
        }[name]
        s = pygame.Surface((8, 8), pygame.SRCALPHA)
        for r, row in enumerate(g):
            for c, ch in enumerate(row):
                if ch == "#":
                    s.set_at((c, r), color)
        return pygame.transform.scale(s, (size, size))
    return cached(("icon", name, size, color), make)


def city(w, h, seed=3):
    """A night city skyline (screen px) for the ejection cinematic."""
    def make():
        rng = random.Random(seed)
        s = pygame.Surface((w // ART, h // ART))
        sw, sh_ = s.get_size()
        for y in range(sh_):
            t = y / sh_
            s.fill(mix((10, 12, 34), (64, 38, 86), t ** 1.6), (0, y, sw, 1))
        for _ in range(140):
            s.set_at((rng.randrange(sw), rng.randrange(int(sh_ * 0.6))), rng.choice([(220, 220, 255), (150, 150, 200)]))
        disc(s, (240, 236, 210), sw * 0.78, sh_ * 0.18, 12)
        disc(s, (12, 14, 38), sw * 0.78 + 5, sh_ * 0.18 - 3, 10)
        for layer, (shade_, top, wmin, wmax, lit) in enumerate(((0.18, 0.35, 10, 26, 0.08), (0.3, 0.5, 14, 34, 0.18),
                                                                 (0.45, 0.62, 18, 40, 0.3))):
            x = -rng.randrange(10)
            while x < sw:
                bw = rng.randrange(wmin, wmax)
                bh = int(sh_ * rng.uniform(top, top + 0.3))
                c = mix((16, 18, 40), (60, 60, 96), shade_)
                s.fill(c, (x, sh_ - bh, bw - 1, bh))
                for wy in range(sh_ - bh + 3, sh_ - 2, 3):
                    for wx in range(x + 2, x + bw - 3, 3):
                        if rng.random() < lit:
                            s.fill(rng.choice([(250, 220, 120), (255, 240, 190), (180, 210, 255)]), (wx, wy, 1, 1))
                if rng.random() < 0.3:
                    s.fill((230, 60, 50), (x + bw // 2, sh_ - bh - 3, 1, 3))
                x += bw
        return pygame.transform.scale(s, (w, h))
    return cached(("city", w, h, seed), make)
