"""render.py - the look of Neon Harbor: parallax night sky, pre-rendered terrain chunks and pixel sprites
(weapons with cached rotations, pickups, barrels, projectiles). Everything is 3 px per art pixel like Clawd."""
import math
import random

import pygame

from . import level as L
from .consts import TILE, WORLD_H, WORLD_W

PX = 3                      # screen pixels per art pixel
KEY = (255, 0, 255)
CHUNK = 512


def _shade(c, k):
    return (max(0, min(255, int(c[0] * k))), max(0, min(255, int(c[1] * k))), max(0, min(255, int(c[2] * k))))


def _mix(a, b, t):
    return (int(a[0] + (b[0] - a[0]) * t), int(a[1] + (b[1] - a[1]) * t), int(a[2] + (b[2] - a[2]) * t))


def _hash(x, y, s=0):
    h = (x * 374761393 + y * 668265263 + s * 2246822519) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    return (h ^ (h >> 16)) & 0xFFFF


# ---------------------------------------------------------------- sky & skyline

SKY_TOP = (8, 10, 28)
SKY_MID = (26, 20, 58)
SKY_LOW = (78, 36, 86)
SKY_GLOW = (150, 64, 96)


class Backdrop:
    """Sky gradient, moon and stars (static) + two parallax skyline layers."""

    def __init__(self, W=1280, H=720):
        self.W, self.H = W, H
        rng = random.Random(7)
        sky = pygame.Surface((W, H))
        for y in range(0, H, 3):
            t = y / H
            if t < 0.5:
                c = _mix(SKY_TOP, SKY_MID, t / 0.5)
            elif t < 0.85:
                c = _mix(SKY_MID, SKY_LOW, (t - 0.5) / 0.35)
            else:
                c = _mix(SKY_LOW, SKY_GLOW, (t - 0.85) / 0.15)
            sky.fill(c, (0, y, W, 3))
        # dithered band edges for a pixel-art gradient
        for y in range(0, H, 3):
            for x in range(0, W, 3):
                if _hash(x, y) % 23 == 0:
                    t = y / H
                    c = sky.get_at((x, y))
                    sky.fill(_shade(c, 1.08), (x, y, 3, 3))
        self.stars = []
        for _ in range(170):
            x, y = rng.randrange(0, W // 3) * 3, rng.randrange(0, int(H * 0.62) // 3) * 3
            b = rng.choice((90, 130, 170, 220, 255))
            col = (b, b, min(255, b + 20))
            if rng.random() < 0.85:
                sky.fill(col, (x, y, 3 if b > 200 else 2, 3 if b > 200 else 2))
            else:
                self.stars.append((x, y, col, rng.uniform(0, 6)))
        # moon with craters
        mx, my, r = int(W * 0.78), 120, 42
        for yy in range(-r, r + 1, 3):
            for xx in range(-r, r + 1, 3):
                d = math.hypot(xx, yy)
                if d <= r:
                    lit = 0.85 + 0.15 * (-(xx + yy) / (2 * r))
                    c = _shade((236, 228, 200), lit)
                    if d > r - 4:
                        c = _shade(c, 0.9)
                    sky.fill(c, (mx + xx, my + yy, 3, 3))
        for cx, cy, cr in ((-12, -8, 9), (14, 10, 7), (4, -20, 5), (-18, 16, 5), (20, -10, 4)):
            for yy in range(-cr, cr + 1, 3):
                for xx in range(-cr, cr + 1, 3):
                    if math.hypot(xx, yy) <= cr:
                        sky.fill((206, 196, 170), (mx + cx + xx, my + cy + yy, 3, 3))
        halo = pygame.Surface((r * 6, r * 6), pygame.SRCALPHA)
        for k in range(12, 0, -1):
            pygame.draw.circle(halo, (255, 230, 200, 6), (r * 3, r * 3), r + k * 7)
        sky.blit(halo, (mx - r * 3, my - r * 3))
        self.sky = sky.convert() if pygame.display.get_surface() else sky
        self.far = self._skyline(rng, int(W + (WORLD_W - W) * 0.12) + 60, 560, (30, 26, 62), (64, 56, 92), 0.04,
                                 (70, 170), (140, 380), 0.10)
        self.mid = self._skyline(rng, int(W + (WORLD_W - W) * 0.3) + 60, 600, (20, 18, 44), (40, 36, 70), 0.13,
                                 (60, 150), (110, 300), 0.22, lit_cols=((196, 156, 92), (196, 156, 92),
                                                                         (110, 170, 196), (180, 110, 150)))
        self.lights = []
        for x, y in self._antennas:
            self.lights.append((x, y))

    def _skyline(self, rng, w, h, col, edge, lit, wrange, hrange, base_h, lit_cols=((170, 140, 80),)):
        s = pygame.Surface((w, h))
        s.fill(KEY)
        s.set_colorkey(KEY)
        x = 0
        self._antennas = getattr(self, "_antennas", [])
        while x < w:
            bw = rng.randrange(wrange[0] // 3, wrange[1] // 3) * 3
            bh = rng.randrange(hrange[0] // 3, hrange[1] // 3) * 3
            top = h - bh
            s.fill(col, (x, top, bw, bh))
            s.fill(edge, (x, top, bw, 3))
            # roof shapes
            kind = rng.random()
            if kind < 0.2:
                s.fill(col, (x + bw // 3, top - 24, bw // 3, 24))
                s.fill(edge, (x + bw // 3, top - 24, bw // 3, 3))
            elif kind < 0.32:
                ax = x + bw // 2
                s.fill(col, (ax, top - 60, 3, 60))
            elif kind < 0.42:
                for k in range(0, bw // 2, 3):
                    s.fill(col, (x + k, top - k // 2 - 3, bw - 2 * k, 3))
            # windows
            for wy in range(top + 12, h - 6, 12):
                for wx in range(x + 6, x + bw - 6, 9):
                    if rng.random() < lit:
                        s.fill(rng.choice(lit_cols), (wx, wy, 3, 3 if base_h < 0.15 else 6))
            x += bw + rng.randrange(0, 4) * 3
        return s.convert() if pygame.display.get_surface() else s

    def draw(self, surf, cam_x, cam_y, t):
        surf.blit(self.sky, (0, 0))
        for x, y, col, ph in self.stars:
            k = 0.5 + 0.5 * math.sin(t * 2.2 + ph)
            surf.fill(_shade(col, 0.4 + 0.6 * k), (x, y, 3, 3))
        fy = cam_y / max(1, WORLD_H - self.H)
        surf.blit(self.far, (-int(cam_x * 0.12), self.H - self.far.get_height() + 40 - int(fy * 40) + 30))
        surf.blit(self.mid, (-int(cam_x * 0.3), self.H - self.mid.get_height() + 120 - int(fy * 120) + 40))


# ---------------------------------------------------------------- terrain

def _tile_art(kind, var, mask, depth, cvar=0):
    """24x24 art for one tile. mask bits: 1 top open, 2 bottom open, 4 left open, 8 right open."""
    s = pygame.Surface((TILE, TILE), pygame.SRCALPHA)
    dk = (1.0, 0.9, 0.8, 0.7)[min(3, depth)]

    def px(x, y, c, w=1, h=1):
        s.fill(c, (x * PX, y * PX, w * PX, h * PX))

    r = random.Random(var * 9973 + kind * 31 + mask)
    if kind == L.ROCK:
        base = _shade((62, 50, 50), dk)
        px(0, 0, base, 8, 8)
        for _ in range(7):
            px(r.randrange(8), r.randrange(8), _shade(base, r.choice((0.78, 1.18, 1.3))))
        if r.random() < 0.3:
            x, y = r.randrange(1, 6), r.randrange(1, 6)
            px(x, y, _shade(base, 1.35), 2, 1)
            px(x, y + 1, _shade(base, 0.7), 2, 1)
    elif kind == L.DIRT:
        base = _shade((104, 72, 48), dk)
        px(0, 0, base, 8, 8)
        for _ in range(8):
            px(r.randrange(8), r.randrange(8), _shade(base, r.choice((0.75, 1.2, 0.85))))
        if mask & 1:
            px(0, 0, (140, 100, 62), 8, 1)
            for x in range(8):
                if r.random() < 0.4:
                    px(x, 1, (126, 90, 56))
    elif kind == L.ASPHALT:
        px(0, 0, (54, 54, 62), 8, 8)
        for _ in range(9):
            px(r.randrange(8), r.randrange(1, 8), r.choice(((66, 66, 76), (44, 44, 52))))
        if mask & 1:
            px(0, 0, (104, 104, 114), 8, 1)
            px(0, 1, (76, 76, 86), 8, 1)
            if var % 4 == 0:
                px(1, 3, (220, 190, 70), 6, 1)
    elif kind == L.BRICK:
        mortar = _shade((66, 34, 32), dk)
        px(0, 0, mortar, 8, 8)
        cols = [_shade(c, dk) for c in ((134, 58, 44), (122, 52, 40), (146, 66, 50), (114, 48, 40))]
        for row in range(0, 8, 2):
            off = 0 if (row // 2 + var) % 2 == 0 else 2
            for bx in range(-off, 8, 4):
                x0, x1 = max(0, bx), min(8, bx + 3)
                if x1 > x0:
                    px(x0, row, cols[(bx + row + var) % 4], x1 - x0, 1)
        if mask & 1:
            px(0, 0, (150, 146, 140), 8, 1)
            px(0, 1, (108, 104, 100), 8, 1)
    elif kind == L.CONCRETE:
        base = _shade((116, 118, 128), dk)
        px(0, 0, base, 8, 8)
        px(0, 7, _shade(base, 0.82), 8, 1)
        px(7, 0, _shade(base, 0.88), 1, 8)
        for _ in range(4):
            px(r.randrange(8), r.randrange(8), _shade(base, r.choice((0.9, 1.08))))
        if r.random() < 0.25:
            x = r.randrange(2, 6)
            for y in range(r.randrange(0, 3), r.randrange(4, 8)):
                px(x, y, _shade(base, 0.7))
                x += r.choice((-1, 0, 1))
                x = max(0, min(7, x))
        if mask & 1:
            px(0, 0, (168, 170, 178), 8, 1)
    elif kind == L.STEEL:
        base = _shade((66, 78, 98), dk)
        px(0, 0, base, 8, 8)
        px(0, 0, _shade(base, 1.25), 8, 1)
        px(0, 7, _shade(base, 0.7), 8, 1)
        for x, y in ((1, 1), (6, 1), (1, 6), (6, 6)):
            px(x, y, (128, 142, 160))
        px(0, 3, _shade(base, 0.85), 8, 1)
    elif kind == L.CONTAINER:
        col = L.CONTAINER_COLS[cvar % len(L.CONTAINER_COLS)]
        col = _shade(col, dk)
        px(0, 0, col, 8, 8)
        for x in range(0, 8, 2):
            px(x, 0, _shade(col, 0.78), 1, 8)
        if mask & 1:
            px(0, 0, _shade(col, 1.3), 8, 1)
        if mask & 2:
            px(0, 7, _shade(col, 0.55), 8, 1)
    elif kind == L.GLASS:
        frame = (54, 64, 86)
        px(0, 0, frame, 8, 8)
        lit = r.random()
        if lit < 0.2:
            glass = (226, 196, 120)
        elif lit < 0.3:
            glass = (140, 206, 236)
        else:
            glass = (28, 44, 76)
        px(1, 1, glass, 6, 6)
        if lit >= 0.3:
            px(5, 1, (46, 70, 112), 2, 1)
            px(6, 2, (46, 70, 112), 1, 1)
        else:
            px(1, 6, _shade(glass, 0.8), 6, 1)
        if mask & 1:
            px(0, 0, (120, 132, 156), 8, 1)
    elif kind == L.GIRDER:
        col = (212, 148, 42)
        px(0, 0, (250, 196, 80), 8, 1)
        px(0, 1, col, 8, 2)
        px(0, 3, (130, 84, 24), 8, 1)
        for x in (1, 5):
            px(x, 1, (96, 62, 20), 2, 1)
        px(3, 4, (150, 100, 30), 2, 2)
    elif kind == L.PLANK:
        px(0, 0, (182, 132, 76), 8, 1)
        px(0, 1, (150, 104, 58), 8, 2)
        px(0, 3, (96, 64, 36), 8, 1)
        px(r.randrange(1, 6), 2, (124, 84, 46), 2, 1)
        px(1, 1, (70, 60, 56))
        px(6, 1, (70, 60, 56))
    elif kind == L.CRATE:
        px(0, 0, (88, 58, 30), 8, 8)
        px(1, 1, (150, 104, 54), 6, 6)
        for k in range(6):
            px(1 + k, 1 + k, (110, 74, 38))
        if mask & 1:
            px(0, 0, (176, 128, 70), 8, 1)
    # outlines where the tile meets open space
    if kind not in (L.GIRDER, L.PLANK):
        line = (16, 14, 22)
        if mask & 1:
            s.fill(line, (0, 0, TILE, 2))
        if mask & 2:
            s.fill(line, (0, TILE - 2, TILE, 2))
        if mask & 4:
            s.fill(line, (0, 0, 2, TILE))
        if mask & 8:
            s.fill(line, (TILE - 2, 0, 2, TILE))
    return s


def _back_art(kind, var, ao):
    s = pygame.Surface((TILE, TILE))
    dk = 1.0 - 0.18 * ao

    def px(x, y, c, w=1, h=1):
        s.fill(_shade(c, dk), (x * PX, y * PX, w * PX, h * PX))

    r = random.Random(var * 131 + kind)
    if kind == L.BK_BRICK:            # apartment wallpaper with a stripe
        px(0, 0, (60, 40, 56), 8, 8)
        for x in (1, 5):
            px(x, 0, (70, 48, 64), 1, 8)
        if var % 7 == 0:
            px(2, 2, (84, 60, 74), 2, 3)
    elif kind == L.BK_CAVE:
        px(0, 0, (36, 28, 30), 8, 8)
        for _ in range(6):
            px(r.randrange(8), r.randrange(8), r.choice(((44, 34, 36), (28, 22, 24))))
    elif kind == L.BK_TUNNEL:
        px(0, 0, (54, 62, 70), 8, 8)
        for y in (0, 4):
            px(0, y, (42, 48, 56), 8, 1)
        for x in (0, 4):
            px(x, 0, (42, 48, 56), 1, 8)
    elif kind == L.BK_OFFICE:
        px(0, 0, (38, 46, 64), 8, 8)
        px(0, 7, (30, 36, 52), 8, 1)
        px(7, 0, (30, 36, 52), 1, 8)
    elif kind == L.BK_FACTORY:
        px(0, 0, (52, 46, 44), 8, 8)
        for x in range(0, 8, 2):
            px(x, 0, (44, 38, 38), 1, 8)
    elif kind == L.BK_SHAFT:
        px(0, 0, (46, 46, 54), 8, 8)
        px(3, 0, (70, 70, 80), 2, 1)
        px(3, 4, (70, 70, 80), 2, 1)
    return s


class Terrain:
    """The whole level drawn once into CHUNK x CHUNK colour-keyed surfaces."""

    def __init__(self, lv):
        self.lv = lv
        big = pygame.Surface((WORLD_W, WORLD_H))
        big.fill(KEY)
        w, h = lv.w, lv.h
        # depth: distance to open space (for shading big solid areas)
        depth = bytearray([9] * (w * h))
        from collections import deque
        q = deque()
        for ty in range(h):
            for tx in range(w):
                i = ty * w + tx
                if lv.solid[i] != 1:
                    depth[i] = 0
                    q.append(i)
        while q:
            i = q.popleft()
            d = depth[i]
            if d >= 4:
                continue
            x, y = i % w, i // w
            for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if 0 <= nx < w and 0 <= ny < h:
                    j = ny * w + nx
                    if depth[j] > d + 1:
                        depth[j] = d + 1
                        q.append(j)
        cache = {}
        # back walls
        for ty in range(h):
            for tx in range(w):
                i = ty * w + tx
                b = lv.b[i]
                if b and lv.solid[i] != 1:
                    ao = 0
                    if lv.sol(tx, ty - 1) == 1:
                        ao = 2
                    elif lv.sol(tx, ty - 2) == 1:
                        ao = 1
                    key = ("b", b, _hash(tx, ty) % 8, ao)
                    art = cache.get(key)
                    if art is None:
                        art = cache[key] = _back_art(b, key[2], ao)
                    big.blit(art, (tx * TILE, ty * TILE))
        self.big = big
        draw_deco(big, lv, front=False)
        for ty in range(h):
            for tx in range(w):
                i = ty * w + tx
                t = lv.t[i]
                if not t:
                    continue
                mask = 0
                if lv.sol(tx, ty - 1) != 1 and ty > 0:
                    mask |= 1
                if lv.sol(tx, ty + 1) != 1 and ty < h - 1:
                    mask |= 2
                if lv.sol(tx - 1, ty) != 1 and tx > 0:
                    mask |= 4
                if lv.sol(tx + 1, ty) != 1 and tx < w - 1:
                    mask |= 8
                if t in (L.GIRDER, L.PLANK, L.CONTAINER, L.GLASS):
                    d = 0
                else:
                    d = max(0, depth[i] - 1)
                var = _hash(tx, ty, 3) % (6 if t == L.GLASS else 4)
                if t == L.GLASS:
                    var = _hash(tx, ty, 5) % 40
                key = (t, var, mask, d, lv.c[i])
                art = cache.get(key)
                if art is None:
                    art = cache[key] = _tile_art(t, var, mask, d, lv.c[i])
                big.blit(art, (tx * TILE, ty * TILE))
        draw_deco(big, lv, front=True)
        self.chunks = {}
        conv = pygame.display.get_surface() is not None
        for cy in range(0, WORLD_H, CHUNK):
            for cx in range(0, WORLD_W, CHUNK):
                r = pygame.Rect(cx, cy, min(CHUNK, WORLD_W - cx), min(CHUNK, WORLD_H - cy))
                sub = big.subsurface(r).copy()
                sub.set_colorkey(KEY, pygame.RLEACCEL)
                if conv:
                    sub = sub.convert()
                    sub.set_colorkey(KEY, pygame.RLEACCEL)
                self.chunks[(cx // CHUNK, cy // CHUNK)] = sub
        self.mini = self.minimap(260, 72)
        self.big = None

    def draw(self, surf, cam_x, cam_y, vw=1280, vh=720):
        x0, y0 = int(cam_x) // CHUNK, int(cam_y) // CHUNK
        x1, y1 = int(cam_x + vw) // CHUNK, int(cam_y + vh) // CHUNK
        for cy in range(max(0, y0), y1 + 1):
            for cx in range(max(0, x0), x1 + 1):
                c = self.chunks.get((cx, cy))
                if c:
                    surf.blit(c, (cx * CHUNK - int(cam_x), cy * CHUNK - int(cam_y)))

    def minimap(self, mw, mh):
        lv = self.lv
        s = pygame.Surface((lv.w, lv.h), pygame.SRCALPHA)
        s.fill((10, 12, 26, 200))
        for ty in range(lv.h):
            for tx in range(lv.w):
                i = ty * lv.w + tx
                v = lv.solid[i]
                if v == 1:
                    s.set_at((tx, ty), (120, 116, 140, 255) if lv.sol(tx, ty - 1) != 1 else (70, 66, 90, 255))
                elif v == 2:
                    s.set_at((tx, ty), (200, 150, 60, 255))
                elif lv.b[i]:
                    s.set_at((tx, ty), (34, 34, 54, 230))
        return pygame.transform.scale(s, (mw, mh))


# ---------------------------------------------------------------- decorations (baked into the terrain)

def _rect(s, c, x, y, w, h):
    s.fill(c, (int(x), int(y), int(w), int(h)))


def draw_deco(s, lv, front):
    rng = random.Random(42)
    for kind, x, y, extra in lv.deco:
        if not front:
            if kind == "lattice":
                w, h = extra
                col, dark = (200, 140, 40), (120, 80, 24)
                _rect(s, col, x, y, 6, h)
                _rect(s, col, x + w - 6, y, 6, h)
                for yy in range(int(y), int(y + h), 30):
                    pygame.draw.line(s, dark, (x + 3, yy), (x + w - 3, yy + 30), 3)
                    pygame.draw.line(s, dark, (x + w - 3, yy), (x + 3, yy + 30), 3)
                    _rect(s, col, x, yy, w, 3)
            elif kind == "pillar":
                w, h = extra
                _rect(s, (64, 66, 76), x, y, w, h)
                _rect(s, (84, 86, 98), x, y, 6, h)
                _rect(s, (46, 46, 56), x + w - 6, y, 6, h)
            elif kind == "scaffold":
                w, h = extra
                for xx in range(int(x), int(x + w), 8 * TILE):
                    _rect(s, (150, 150, 160), xx, y, 6, h)
                    for yy in range(int(y), int(y + h), 6 * TILE):
                        pygame.draw.line(s, (110, 110, 120), (xx + 3, yy), (min(x + w, xx + 8 * TILE), yy + 6 * TILE), 3)
                _rect(s, (150, 150, 160), x + w - 6, y, 6, h)
                # safety netting (solid stripes: alpha would mix with the colour key)
                for yy in range(int(y) + 3, int(y + h) - 3, 9):
                    for xx in range(int(x) + 6, int(x + w) - 6, 12):
                        _rect(s, (36, 70, 62), xx, yy, 6, 3)
            elif kind == "billboard":
                w, h = extra
                _rect(s, (40, 40, 50), x + 30, y + h, 6, 2 * TILE)
                _rect(s, (40, 40, 50), x + w - 36, y + h, 6, 2 * TILE)
                _rect(s, (20, 20, 30), x - 6, y - 6, w + 12, h + 12)
                _rect(s, (250, 210, 70), x, y, w, h)
                _rect(s, (217, 119, 87), x + 6, y + 6, w - 12, h - 12)
                f = _pixfont()
                _draw_text(s, f, "CLAWD", x + w // 2, y + 22, (255, 250, 236), scale=PX + 3)
                _draw_text(s, f, "COLA", x + w // 2, y + 70, (60, 20, 16), scale=PX + 1)
                for k in range(0, w, 18):
                    _rect(s, (255, 240, 160), x + k + 4, y + h - 2, 6, 6)
            elif kind == "watertower":
                top = 12 * TILE
                for lx in (12, 7 * TILE - 24):
                    _rect(s, (70, 50, 40), x - TILE + lx + 6, top + 2 * TILE, 6, y - top - 2 * TILE)
                pygame.draw.line(s, (60, 44, 36), (x - 6, top + 2 * TILE + 6), (x + 5 * TILE, y - 6), 3)
                pygame.draw.line(s, (60, 44, 36), (x + 5 * TILE, top + 2 * TILE + 6), (x - 6, y - 6), 3)
                _rect(s, (122, 80, 52), x - TILE + 3, top + 9, 7 * TILE - 6, 2 * TILE - 6)
                for k in range(0, 7 * TILE - 6, 12):
                    _rect(s, (100, 64, 42), x - TILE + 3 + k, top + 9, 3, 2 * TILE - 6)
                _rect(s, (80, 50, 32), x - TILE, top + 2 * TILE, 7 * TILE, 6)
            elif kind == "antenna":
                h = extra
                _rect(s, (90, 96, 110), x + 9, y - h, 6, h)
                for k in range(0, h - 20, 24):
                    _rect(s, (90, 96, 110), x, y - h + 20 + k, 24, 3)
            elif kind == "rooms":
                w, h = extra
                # furniture: shelves, lamps, a sofa, pictures (behind the players)
                for fl_y in (26 * TILE, 34 * TILE, 44 * TILE):
                    _rect(s, (40, 26, 36), x, fl_y - 6, w, 6)
                for (fx, fy, kind2) in ((x + 60, 26 * TILE, "sofa"), (x + 300, 26 * TILE, "plant"),
                                        (x + 420, 34 * TILE, "tv"), (x + 120, 34 * TILE, "shelf"),
                                        (x + 200, 44 * TILE, "sofa"), (x + 470, 44 * TILE, "plant"),
                                        (x + 330, 44 * TILE, "shelf")):
                    _furniture(s, fx, fy, kind2)
                for (px_, py_) in ((x + 200, 21 * TILE + 6), (x + 270, 29 * TILE + 6), (x + 60, 38 * TILE)):
                    _rect(s, (30, 20, 26), px_, py_, 42, 30)
                    _rect(s, rng.choice(((90, 140, 170), (200, 140, 90), (120, 170, 110))), px_ + 3, py_ + 3, 36, 24)
            elif kind == "machines":
                w, h = extra
                for k in range(4):
                    mx = x + 60 + k * 120
                    _rect(s, (60, 64, 70), mx, y + 4 * TILE, 18, 12 * TILE - 4 * TILE)
                pygame.draw.line(s, (80, 84, 90), (x, y + 2 * TILE), (x + w, y + 2 * TILE), 6)
                for k in range(0, w, 90):
                    _rect(s, (90, 90, 100), x + k, y + 2 * TILE, 6, 30)
                    _rect(s, (230, 200, 120), x + k - 6, y + 2 * TILE + 30, 18, 6)
            elif kind == "tlamp":
                _rect(s, (30, 30, 36), x, y, 30, 6)
                _rect(s, (250, 236, 190), x + 3, y + 6, 24, 3)
            elif kind == "crystals":
                for dx_, h_ in ((0, 9), (6, 15), (12, 6)):
                    _rect(s, (60, 200, 210), x + dx_, y - h_, 6, h_)
                    _rect(s, (170, 250, 250), x + dx_, y - h_, 3, 3)
        else:
            if kind == "container":
                w, h, col = extra
                c = L.CONTAINER_COLS[col % len(L.CONTAINER_COLS)]
                _rect(s, _shade(c, 0.55), x + w - 18, y + 9, 3, h - 18)
                _rect(s, _shade(c, 0.55), x + w - 30, y + 9, 3, h - 18)
                _rect(s, (230, 230, 230), x + 12, y + 12, 36, 9)
                _rect(s, _shade(c, 1.35), x + 12, y + 12, 6, 9)
                _rect(s, (20, 18, 26), x, y, w, 2)
            elif kind == "glassfront":
                w, h = extra
                for xx in range(int(x), int(x + w), TILE * 4):
                    _rect(s, (70, 82, 108), xx, y, 3, h)
            elif kind == "bridgeglass":
                w, h = extra
                glass = pygame.Surface((int(w), int(h)), pygame.SRCALPHA)
                glass.fill((140, 200, 240, 40))
                for k in range(0, int(w), 48):
                    glass.fill((180, 220, 250, 70), (k, 0, 3, int(h)))
                s.blit(glass, (x, y))
            elif kind == "guardrail":
                w = extra
                _rect(s, (150, 150, 160), x, y - 15, w, 3)
                for k in range(0, int(w), 24):
                    _rect(s, (150, 150, 160), x + k, y - 15, 3, 15)
                for k in range(0, int(w), 72):
                    _rect(s, (230, 220, 90), x + k + 30, y + 6, 12, 6)
            elif kind == "van":
                _van(s, x, y)
            elif kind == "train":
                _train(s, x, y, extra)
            elif kind == "rail":
                x1 = extra
                _rect(s, (120, 120, 130), x, y - 3, x1 - x, 3)
                for k in range(int(x), int(x1), 18):
                    _rect(s, (70, 56, 46), k, y - 3, 9, 3)
            elif kind == "subway_sign":
                _rect(s, (60, 60, 70), x + 12, y - 2 * TILE, 4, 3 * TILE)
                _rect(s, (30, 90, 160), x, y - 3 * TILE, 30, 24)
                _rect(s, (245, 245, 245), x + 9, y - 3 * TILE + 6, 12, 3)
                _rect(s, (245, 245, 245), x + 9, y - 3 * TILE + 12, 12, 3)
                _rect(s, (245, 245, 245), x + 9, y - 3 * TILE + 6, 3, 9)
                _rect(s, (245, 245, 245), x + 18, y - 3 * TILE + 12, 3, 9)
                _rect(s, (245, 245, 245), x + 9, y - 3 * TILE + 18, 12, 3)
            elif kind == "lamp":
                _rect(s, (50, 52, 62), x + 9, y - 4 * TILE, 6, 4 * TILE)
                _rect(s, (50, 52, 62), x + 9, y - 4 * TILE, 30, 6)
                _rect(s, (255, 236, 170), x + 27, y - 4 * TILE + 6, 12, 6)
            elif kind == "fence":
                w = extra
                for k in range(0, int(w), 6):
                    if (k // 6) % 2 == 0:
                        _rect(s, (90, 96, 104), x + k, y - 30, 3, 30)
                _rect(s, (120, 126, 136), x, y - 30, w, 3)
                _rect(s, (230, 190, 60), x + 200, y - 24, 60, 15)
                _rect(s, (30, 30, 30), x + 206, y - 21, 48, 9)
            elif kind == "jib":
                w = extra
                for k in range(0, int(w), 24):
                    pygame.draw.line(s, (170, 110, 30), (x + k, y + 9), (x + k + 12, y + 21), 3)
                    pygame.draw.line(s, (170, 110, 30), (x + k + 12, y + 21), (x + k + 24, y + 9), 3)
                _rect(s, (200, 140, 40), x, y + 21, w, 3)
                _rect(s, (170, 200, 230), 112 * TILE + 6, 7 * TILE + 6, 18, 15)
            elif kind == "cable":
                h = extra
                _rect(s, (40, 40, 44), x, y, 3, h)
                _rect(s, (90, 90, 96), x - 9, y + h - 6, 21, 6)
            elif kind == "facade":
                w, h = extra
                r2 = random.Random(int(x))
                for wy in range(int(y) + 18, int(y + h) - 30, 48):
                    for wx in range(int(x) + 15, int(x + w) - 24, 42):
                        lit = r2.random()
                        c = (230, 196, 110) if lit < 0.35 else ((40, 30, 40) if lit < 0.85 else (130, 190, 220))
                        _rect(s, (60, 36, 30), wx - 3, wy - 3, 24, 30)
                        _rect(s, c, wx, wy, 18, 24)
                        _rect(s, _shade(c, 0.8), wx, wy + 12, 18, 3)
            elif kind == "railbridge":
                w = extra
                for k in range(0, int(w), 36):
                    pygame.draw.line(s, (160, 110, 40), (x + k, y + 12), (x + k + 18, y + 30), 3)
                    pygame.draw.line(s, (160, 110, 40), (x + k + 18, y + 30), (x + k + 36, y + 12), 3)
                _rect(s, (190, 130, 44), x, y + 30, w, 3)
                _rect(s, (110, 110, 120), x, y - 3, w, 3)
            elif kind == "ac":
                _rect(s, (150, 156, 166), x, y - 30, 48, 30)
                _rect(s, (110, 116, 126), x + 6, y - 24, 24, 18)
                for k in range(0, 18, 4):
                    _rect(s, (80, 84, 92), x + 6, y - 24 + k, 24, 2)
                _rect(s, (60, 60, 66), x + 36, y - 24, 6, 6)
            elif kind == "sawroof":
                w = extra
                for k in range(0, int(w), 72):
                    for j in range(0, 36, 3):
                        _rect(s, (84, 90, 104), x + k + j, y - j * 0.66 - 3, 72 - j * 2 if j < 36 else 0, 3)
                    _rect(s, (150, 200, 230), x + k + 54, y - 21, 12, 15)
            elif kind == "helipad":
                w = extra
                _rect(s, (230, 200, 60), x + 30, y - 3, w - 60, 3)
                _rect(s, (240, 240, 240), x + 60, y - 3, 6, 3)
                _rect(s, (240, 240, 240), x + w - 66, y - 3, 6, 3)
            elif kind == "stalactites":
                w = extra
                r2 = random.Random(3)
                for k in range(0, int(w), 15):
                    if r2.random() < 0.5:
                        tx_, ty_ = int((x + k) // TILE), int(y // TILE)
                        top = None
                        for yy in range(ty_ - 1, ty_ + 4):
                            if lv.sol(tx_, yy) != 1 and lv.sol(tx_, yy - 1) == 1:
                                top = yy * TILE
                                break
                        if top:
                            ln = r2.choice((6, 9, 12))
                            _rect(s, (70, 58, 56), x + k, top, 6, ln)
                            _rect(s, (70, 58, 56), x + k + 1, top + ln, 3, 3)
            elif kind == "neon":
                f = _pixfont()
                tw = len(extra) * 4 * PX + 3 * PX
                floor = lv.ground_below(x + tw // 2, y + 6) or (y + 60)
                _rect(s, (40, 40, 48), x + 6, y + 18, 6, floor - y - 18)
                _rect(s, (40, 40, 48), x + tw - 6, y + 18, 6, floor - y - 18)
                _rect(s, (14, 12, 22), x - 6, y - 9, tw + 6, 30)
                _rect(s, (60, 30, 70), x - 6, y - 9, tw + 6, 3)
                _draw_text(s, f, extra, x, y - 1, (255, 120, 190), scale=PX, outline=(90, 30, 80))
            elif kind == "smoke" or kind == "antenna_light":
                pass


def _furniture(s, x, floor, kind):
    if kind == "sofa":
        _rect(s, (120, 60, 70), x, floor - 30, 72, 30)
        _rect(s, (150, 76, 86), x + 6, floor - 24, 60, 12)
        _rect(s, (100, 48, 58), x, floor - 36, 12, 36)
        _rect(s, (100, 48, 58), x + 60, floor - 36, 12, 36)
    elif kind == "plant":
        _rect(s, (140, 90, 60), x, floor - 18, 18, 18)
        for dx, dy in ((-6, -36), (6, -42), (12, -30), (0, -27)):
            _rect(s, (60, 140, 80), x + dx + 3, floor + dy, 12, 12)
    elif kind == "tv":
        _rect(s, (60, 46, 40), x, floor - 24, 60, 24)
        _rect(s, (20, 20, 26), x + 6, floor - 66, 48, 36)
        _rect(s, (90, 160, 200), x + 9, floor - 63, 42, 30)
    elif kind == "shelf":
        _rect(s, (90, 62, 44), x, floor - 72, 48, 72)
        for k in range(3):
            _rect(s, (60, 42, 30), x + 3, floor - 66 + k * 22, 42, 16)
            for j in range(4):
                _rect(s, ((200, 80, 70), (70, 120, 200), (230, 200, 90), (90, 170, 110))[j], x + 6 + j * 9,
                      floor - 62 + k * 22, 6, 12)


def _van(s, x, y):
    w, h = 5 * TILE, 2 * TILE
    _rect(s, (24, 22, 30), x - 3, y - 3, w + 6, h + 3)
    _rect(s, (236, 236, 232), x, y, w, h - 9)
    _rect(s, (217, 119, 87), x, y + 21, w, 9)
    _rect(s, (120, 170, 210), x + w - 33, y + 6, 27, 15)
    _rect(s, (40, 40, 46), x + 15, y + h - 15, 21, 15)
    _rect(s, (40, 40, 46), x + w - 39, y + h - 15, 21, 15)
    _rect(s, (120, 120, 130), x + 21, y + h - 9, 9, 6)
    _rect(s, (120, 120, 130), x + w - 33, y + h - 9, 9, 6)
    f = _pixfont()
    _draw_text(s, f, "CRAB", x + 45, y + 9, (217, 119, 87), scale=2)


def _train(s, x, y, w):
    h = 2 * TILE
    _rect(s, (20, 20, 28), x - 3, y - 3, w + 6, h + 3)
    _rect(s, (170, 176, 186), x, y, w, h)
    _rect(s, (40, 150, 140), x, y + h - 15, w, 6)
    for k in range(12, int(w) - 30, 42):
        _rect(s, (40, 50, 66), x + k, y + 6, 27, 15)
        _rect(s, (90, 130, 170), x + k + 3, y + 9, 9, 6)
    _rect(s, (230, 220, 150), x + w - 9, y + 12, 6, 9)


# ---------------------------------------------------------------- a tiny pixel font for baked signs

_FONT = None
_GLYPHS = {
    "A": ["010", "101", "111", "101", "101"], "B": ["110", "101", "110", "101", "110"],
    "C": ["011", "100", "100", "100", "011"], "D": ["110", "101", "101", "101", "110"],
    "E": ["111", "100", "110", "100", "111"], "F": ["111", "100", "110", "100", "100"],
    "G": ["011", "100", "101", "101", "011"], "H": ["101", "101", "111", "101", "101"],
    "I": ["111", "010", "010", "010", "111"], "K": ["101", "110", "100", "110", "101"],
    "L": ["100", "100", "100", "100", "111"], "M": ["101", "111", "111", "101", "101"],
    "N": ["101", "111", "111", "111", "101"], "O": ["010", "101", "101", "101", "010"],
    "P": ["110", "101", "110", "100", "100"], "R": ["110", "101", "110", "101", "101"],
    "S": ["011", "100", "010", "001", "110"], "T": ["111", "010", "010", "010", "010"],
    "U": ["101", "101", "101", "101", "111"], "W": ["101", "101", "111", "111", "101"],
    "Y": ["101", "101", "010", "010", "010"], "!": ["010", "010", "010", "000", "010"],
    " ": ["000", "000", "000", "000", "000"],
}


def _pixfont():
    return _GLYPHS


def _draw_text(s, glyphs, text, cx, y, col, scale=3, outline=None):
    w = len(text) * 4 * scale - scale
    x0 = int(cx - w // 2) if outline is None else int(cx)
    for i, ch in enumerate(text.upper()):
        g = glyphs.get(ch, glyphs[" "])
        for ry, row in enumerate(g):
            for rx, v in enumerate(row):
                if v == "1":
                    px, py = x0 + (i * 4 + rx) * scale, y + ry * scale
                    if outline:
                        s.fill(outline, (px - scale, py - scale, scale * 3, scale * 3))
        for ry, row in enumerate(g):
            for rx, v in enumerate(row):
                if v == "1":
                    s.fill(col, (x0 + (i * 4 + rx) * scale, y + ry * scale, scale, scale))


# ---------------------------------------------------------------- sprites

PAL = {"k": (22, 22, 30), "g": (70, 74, 88), "l": (130, 136, 152), "w": (118, 76, 40), "W": (160, 106, 58),
       "r": (200, 50, 44), "R": (240, 90, 70), "o": (230, 130, 40), "y": (250, 210, 80), "c": (90, 240, 230),
       "C": (200, 255, 250), "G": (78, 104, 60), "H": (110, 140, 80), "s": (190, 196, 210), "b": (40, 40, 50),
       "p": (150, 90, 210), "x": (255, 255, 255), "m": (100, 60, 40)}

# weapons face right. grip = where the front claw holds it, muzzle = where bullets leave (art pixels)
GUNS = {
    "pi": (["kkkkkkk", "klllllk", "kggkkk.", "kgk....", "kk....."], (1, 2), (7, 1)),
    "sm": (["..kkkkkkkk.", "kkggggggllk", "kgggkgkkkk.", "kk.kgk.kg..", "....kk..kk."], (4, 2), (11, 1)),
    "ar": (["....kkkkk.....", "kkkkgggggkkkkk", "kWWggggggllllk", "kWk.kgkgkkkk..", "kk..kgk.kgk...",
            "....kk..kk...."], (5, 3), (14, 2)),
    "sg": (["..kkkkkkkkkkkk", "kkWWWggggggggk", "kWWWkWWWWkkkkk", "kWk..kkkk.....", "kk............"],
           (6, 2), (14, 1)),
    "sn": ([".....kkkkkk.......", ".....kbcbbk.......", "kkkkkkkkkkkkkkkkkk", "kGGGHHggggggllllll",
            "kGGk.kgkkkkkkkkkkk", "kGk..kgk..........", "kk...kk..........."], (6, 4), (18, 3)),
    "rl": (["....kkkkkkkkkkk.", "kkkkGGGGGGGGGGGk", "kHHHHHHHHHHHHHHk", "kkkkGGGGGGGGGGGk", "....kkgk.kgkkkk.",
            "......kgk.kgk...", ".......kk..kk..."], (6, 3), (16, 2)),
    "gl": (["..kkkkkkkkkkk", "kkgggggggGGGk", "kWWkbbbkkGGGk", "kWk.kbbbk.kkk", "kk..kgk.k....", "....kk......."],
           (5, 3), (13, 2)),
    "ft": (["...kkk........", "..kRrRk.kkkkkk", "..krrrkkgggllk", "kkkrrrkgggkkkk", "kWWkRkkgk.....",
            "kWk.kk.kk....."], (7, 3), (14, 2)),
    "mg": (["...kkkkkkkkkkkk", "kkkgggkllllllll", "kggggggkkkkkkkk", "kgggggglllllllk", "kggggkgkkkkkkkk",
            "kkkkkkgk.......", ".....kk........"], (6, 4), (15, 3)),
    "lz": (["...kkkkkkkkkk..", "kkkssssssssssk.", "kssscccccccCCCk", "kssskkkkkkksssk", "kssk.kskk..kkk.",
            "kkk..kk........"], (5, 3), (15, 2)),
}


def art_surface(rows, scale=PX, pal=PAL):
    h, w = len(rows), max(len(r) for r in rows)
    s = pygame.Surface((w * scale, h * scale), pygame.SRCALPHA)
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch in pal:
                s.fill(pal[ch], (x * scale, y * scale, scale, scale))
    return s


class Sprites:
    """Weapon sprites with cached rotations, pickups, barrels, projectiles, icons."""

    def __init__(self):
        self.gun = {}
        self.gun_flip = {}
        self.grip = {}
        self.muzzle = {}
        for wid, (rows, grip, muzzle) in GUNS.items():
            s = art_surface(rows)
            self.gun[wid] = s
            self.gun_flip[wid] = pygame.transform.flip(s, False, True)
            self.grip[wid] = ((grip[0] + 0.5) * PX, (grip[1] + 0.5) * PX)
            self.muzzle[wid] = (muzzle[0] * PX, (muzzle[1] + 0.5) * PX)
        self.icons = {wid: art_surface(GUNS[wid][0], 2) for wid in GUNS}
        self.icons_big = {wid: art_surface(GUNS[wid][0], 4) for wid in GUNS}
        self.rot = {}
        self.knife = art_surface(["k......", "kssssss", "kslllll", "kWk....", "kk....."])
        self.hp = art_surface(["kkkkkkkk", "kxxxxxxk", "kxxrrxxk", "krrrrrrk", "krrrrrrk", "kxxrrxxk", "kxxxxxxk",
                               "kkkkkkkk"])
        self.armor = art_surface([".kk..kk.", "kbbkkbbk", "kbccccbk", "kbccccbk", "kbbccbbk", ".kbccbk.",
                                  "..kbbk..", "...kk..."], pal={**PAL, "b": (60, 110, 200), "c": (130, 190, 250)})
        self.nadebox = art_surface(["kkkkkkkk", "kGGGGGGk", "kGkkkkGk", "kGkHHkGk", "kGkHHkGk", "kGkkkkGk",
                                    "kGGGGGGk", "kkkkkkkk"])
        self.nade = art_surface([".kk.", "kHHk", "kGHk", "kGGk", ".kk."], scale=2)
        self.shell = art_surface([".kk.", "kgGk", "kGGk", ".kk."], scale=2)
        self.rocket = art_surface(["..kk....", "kkGGGkk.", "kHHHHHRk", "kkGGGkk.", "..kk...."], scale=2)
        self.barrel = art_surface([".kkkkk.", "krrrrrk", "kRrrrrk", "kyykyyk", "kykkkyk", "kyykyyk", "kRrrrrk",
                                   "krrrrrk", "krrrrrk", ".kkkkk."])
        self.heart = art_surface([".kk.kk.", "kRRkrrk", "kRrrrrk", "krrrrrk", ".krrrk.", "..krk..", "...k..."], 3)
        self.shield = art_surface(["kkkkkk", "kccbbk", "kccbbk", "kcbbbk", ".kbbk.", "..kk.."], 3,
                                  pal={**PAL, "b": (60, 110, 200), "c": (130, 190, 250)})
        self.fuel = art_surface([".kk.", "kook", "koyk", "koyk", "kook", ".kk."], 3)
        self.skull = art_surface([".kkkk.", "kxxxxk", "kkxkxk", "kxxxxk", ".kxkx.", "..kk.."], 2)
        self.boom = art_surface(["..y.y..", ".yoyoy.", "yorRroy", ".oRxRo.", "yorRroy", ".yoyoy.", "..y.y.."], 2)
        self.hs = art_surface(["...R...", ".RRRRR.", ".RxRxR.", "RRRRRRR", ".RxxxR.", ".RRRRR.", "...R..."], 3,
                                pal={**PAL, "R": (240, 70, 60), "x": (20, 16, 20)})
        self.circles = {}

    def gun_rot(self, wid, ang, flip):
        """(surface, grip offset, muzzle offset) for drawing the gun rotated to ang radians."""
        step = int(round(math.degrees(ang) / 4.0)) % 90
        key = (wid, step, flip)
        hit = self.rot.get(key)
        if hit:
            return hit
        base = self.gun_flip[wid] if flip else self.gun[wid]
        w, h = base.get_size()
        gx, gy = self.grip[wid]
        mx, my = self.muzzle[wid]
        if flip:
            gy, my = h - gy, h - my
        a = step * 4.0
        img = pygame.transform.rotate(base, -a)
        cx, cy = w / 2, h / 2
        ra = math.radians(a)
        ca, sa = math.cos(ra), math.sin(ra)

        def rot(px, py):
            dx, dy = px - cx, py - cy
            return (dx * ca - dy * sa + img.get_width() / 2, dx * sa + dy * ca + img.get_height() / 2)

        res = (img, rot(gx, gy), rot(mx, my))
        self.rot[key] = res
        return res

    def circle(self, r, col, alpha=255):
        """A cached pixel-art (3 px grain) filled circle."""
        r = max(1, int(r))
        key = (r, col, alpha)
        s = self.circles.get(key)
        if s is None:
            n = max(1, r // PX)
            small = pygame.Surface((n * 2 + 1, n * 2 + 1), pygame.SRCALPHA)
            pygame.draw.circle(small, (*col, alpha), (n, n), n)
            s = pygame.transform.scale(small, ((n * 2 + 1) * PX, (n * 2 + 1) * PX))
            if len(self.circles) > 1500:
                self.circles.clear()
            self.circles[key] = s
        return s


def glow(radius, col, strength=1.0):
    """A soft radial light for additive blending."""
    s = pygame.Surface((radius * 2, radius * 2))
    s.fill((0, 0, 0))
    for k in range(radius, 0, -3):
        t = 1 - k / radius
        c = tuple(int(v * t * t * strength) for v in col)
        pygame.draw.circle(s, c, (radius, radius), k)
    return s
