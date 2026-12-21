"""level.py - the map "Neon Harbor": a night-time harbour city. Tiles, collision, raycasts and the bot nav grid.

Pure Python (no pygame): the server and every client build the exact same Level from this code.
Coordinates: tiles (tx, ty) are TILE px squares, y grows downwards; pixel positions are floats.
"""
import heapq
import math
import random

from .consts import MAP_H, MAP_W, TILE

# tile types
AIR, ROCK, DIRT, ASPHALT, BRICK, CONCRETE, STEEL, CONTAINER, GLASS, GIRDER, PLANK, CRATE = range(12)
SOLID_TYPES = {ROCK, DIRT, ASPHALT, BRICK, CONCRETE, STEEL, CONTAINER, GLASS, CRATE}
ONEWAY_TYPES = {GIRDER, PLANK}
# back-wall types (drawn behind, never collide)
BK_NONE, BK_BRICK, BK_CAVE, BK_TUNNEL, BK_OFFICE, BK_FACTORY, BK_SHAFT = range(7)

CONTAINER_COLS = [(176, 58, 46), (46, 92, 156), (60, 128, 74), (196, 140, 40), (120, 70, 140)]

G = 44          # street level row


class Level:
    def __init__(self):
        self.w, self.h = MAP_W, MAP_H
        n = MAP_W * MAP_H
        self.t = bytearray(n)           # tile type
        self.b = bytearray(n)           # back wall type
        self.c = bytearray(n)           # colour variant (containers)
        self.deco = []                  # (kind, px, py, extra) drawn by the client
        self.spawns = []                # (px, py) feet positions
        self.items = []                 # (kind, px, py) kind: "w:<wid>", "hp", "ar", "gr"
        self.barrels = []               # (px, py)
        self.lamps = []                 # (px, py) light sources for the client
        self.names = []                 # (px, py, name) area names (minimap / debug)
        build(self)
        self.solid = bytearray(1 if t in SOLID_TYPES else (2 if t in ONEWAY_TYPES else 0) for t in self.t)
        self._nav = None

    # ---- tiles
    def set(self, tx, ty, t, b=None, c=None):
        if 0 <= tx < self.w and 0 <= ty < self.h:
            i = ty * self.w + tx
            self.t[i] = t
            if b is not None:
                self.b[i] = b
            if c is not None:
                self.c[i] = c

    def fill(self, x0, y0, x1, y1, t, b=None, c=None):
        """Tiles x0..x1, y0..y1 inclusive."""
        for ty in range(y0, y1 + 1):
            for tx in range(x0, x1 + 1):
                self.set(tx, ty, t, b, c)

    def back(self, x0, y0, x1, y1, b):
        for ty in range(max(0, y0), min(self.h - 1, y1) + 1):
            for tx in range(max(0, x0), min(self.w - 1, x1) + 1):
                self.b[ty * self.w + tx] = b

    def tile(self, tx, ty):
        if 0 <= tx < self.w and 0 <= ty < self.h:
            return self.t[ty * self.w + tx]
        return ROCK if ty >= self.h or tx < 0 or tx >= self.w else AIR

    def sol(self, tx, ty):
        """1 solid, 2 one-way platform, 0 empty. Outside the map: the sides and floor are solid, the sky is open."""
        if 0 <= tx < self.w and 0 <= ty < self.h:
            return self.solid[ty * self.w + tx]
        return 0 if ty < 0 and 0 <= tx < self.w else 1

    def solid_px(self, x, y):
        return self.sol(int(x // TILE), int(y // TILE)) == 1

    def box_free(self, x0, y0, x1, y1):
        """No solid tile overlaps the pixel box [x0, x1) x [y0, y1)."""
        for ty in range(int(y0 // TILE), int((y1 - 0.001) // TILE) + 1):
            for tx in range(int(x0 // TILE), int((x1 - 0.001) // TILE) + 1):
                if self.sol(tx, ty) == 1:
                    return False
        return True

    def raycast(self, x, y, dx, dy, maxd):
        """Distance along the unit vector (dx, dy) to the first solid tile (one-way platforms don't stop bullets)."""
        tx, ty = int(x // TILE), int(y // TILE)
        if self.sol(tx, ty) == 1:
            return 0.0
        step_x = 1 if dx > 0 else -1
        step_y = 1 if dy > 0 else -1
        inf = 1e9
        if dx != 0:
            nx = (tx + (1 if dx > 0 else 0)) * TILE
            t_max_x = (nx - x) / dx
            t_dx = TILE / abs(dx)
        else:
            t_max_x, t_dx = inf, inf
        if dy != 0:
            ny = (ty + (1 if dy > 0 else 0)) * TILE
            t_max_y = (ny - y) / dy
            t_dy = TILE / abs(dy)
        else:
            t_max_y, t_dy = inf, inf
        sol, w, h = self.solid, self.w, self.h
        while True:
            if t_max_x < t_max_y:
                d = t_max_x
                if d > maxd:
                    return maxd
                tx += step_x
                t_max_x += t_dx
            else:
                d = t_max_y
                if d > maxd:
                    return maxd
                ty += step_y
                t_max_y += t_dy
            if 0 <= tx < w and 0 <= ty < h:
                if sol[ty * w + tx] == 1:
                    return d
            elif not (ty < 0 and 0 <= tx < w):
                return d
            elif ty < -40:
                return maxd

    def los(self, x0, y0, x1, y1):
        d = math.hypot(x1 - x0, y1 - y0)
        if d < 1:
            return True
        return self.raycast(x0, y0, (x1 - x0) / d, (y1 - y0) / d, d) >= d - 0.5

    def ground_below(self, x, y, maxd=400):
        """y of the first floor (solid or platform top) at or below y (pixels), or None."""
        tx = int(x // TILE)
        ty = int(y // TILE)
        for k in range(ty, min(self.h, ty + int(maxd // TILE) + 2)):
            if self.sol(tx, k):
                return k * TILE
        return None

    # ---- navigation for bots: a grid of 2x2-tile cells
    def nav(self):
        if self._nav is None:
            self._nav = Nav(self)
        return self._nav


class Nav:
    """A* over 48 px cells that a crab fits in. Cells just above a floor are cheap (walking), air costs more."""
    C = 2 * TILE

    def __init__(self, lv):
        self.lv = lv
        self.cw, self.ch = lv.w // 2, lv.h // 2
        cw, ch = self.cw, self.ch
        free = bytearray(cw * ch)
        floor = bytearray(cw * ch)
        for cy in range(ch):
            for cx in range(cw):
                tx, ty = cx * 2, cy * 2
                if all(lv.sol(tx + a, ty + b) != 1 for a in (0, 1) for b in (0, 1)):
                    free[cy * cw + cx] = 1
                    if lv.sol(tx, ty + 2) or lv.sol(tx + 1, ty + 2):
                        floor[cy * cw + cx] = 1
        self.free, self.floor = free, floor
        nb = []
        for cy in range(ch):
            for cx in range(cw):
                lst = []
                if free[cy * cw + cx]:
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                        x, y = cx + dx, cy + dy
                        if 0 <= x < cw and 0 <= y < ch and free[y * cw + x]:
                            if dx and dy and not (free[cy * cw + x] and free[y * cw + cx]):
                                continue
                            cost = 1.0 if (floor[y * cw + x] and dy == 0) else (1.6 if dy >= 0 else 2.2)
                            if dx and dy:
                                cost *= 1.41
                            lst.append((y * cw + x, cost))
                nb.append(lst)
        self.nb = nb

    def cell(self, x, y):
        cx = min(self.cw - 1, max(0, int(x // self.C)))
        cy = min(self.ch - 1, max(0, int((y - 1) // self.C)))
        i = cy * self.cw + cx
        if self.free[i]:
            return i
        for r in (1, 2):
            for dy in range(-r, r + 1):
                for dx in range(-r, r + 1):
                    xx, yy = cx + dx, cy + dy
                    if 0 <= xx < self.cw and 0 <= yy < self.ch and self.free[yy * self.cw + xx]:
                        return yy * self.cw + xx
        return i

    def center(self, i):
        cx, cy = i % self.cw, i // self.cw
        return cx * self.C + self.C / 2, cy * self.C + self.C - 2

    def path(self, x0, y0, x1, y1, budget=2500):
        """List of (x, y) waypoints (cell bottoms) from near (x0, y0) to (x1, y1), or None."""
        s, g = self.cell(x0, y0), self.cell(x1, y1)
        if s == g:
            return [(x1, y1)]
        cw = self.cw
        gx, gy = g % cw, g // cw
        openq = [(0.0, 0.0, s)]
        came = {s: -1}
        cost = {s: 0.0}
        nb = self.nb
        n = 0
        best, best_h = s, 1e9
        while openq and n < budget:
            _f, c, cur = heapq.heappop(openq)
            if cur == g:
                best = g
                break
            if c > cost.get(cur, 1e18):
                continue
            n += 1
            for nxt, w in nb[cur]:
                nc = c + w
                if nc < cost.get(nxt, 1e18):
                    cost[nxt] = nc
                    came[nxt] = cur
                    hx, hy = abs(nxt % cw - gx), abs(nxt // cw - gy)
                    h = (hx + hy) * 1.25
                    if h < best_h:
                        best_h, best = h, nxt
                    heapq.heappush(openq, (nc + h * 1.3, nc, nxt))
        out = []
        cur = best
        while cur != -1:
            out.append(self.center(cur))
            cur = came[cur]
        out.reverse()
        if best == g:
            out.append((x1, y1))
        return out if len(out) > 0 else None


# ---------------------------------------------------------------- the map

def build(lv):
    rng = random.Random(1337)
    W, H = lv.w, lv.h
    P = TILE

    # ground, street, bedrock
    lv.fill(0, G, W - 1, H - 1, ROCK)
    lv.fill(0, G, W - 1, G, ASPHALT)
    lv.fill(0, G + 1, W - 1, G + 1, DIRT)

    # subway tunnel (rows 49..53) with access shafts
    lv.fill(6, 49, 209, 53, AIR)
    lv.back(6, 49, 209, 53, BK_TUNNEL)
    lv.deco.append(("rail", 6 * P, 54 * P, 209 * P))
    for x0, x1 in ((22, 24), (65, 67), (150, 152), (199, 201)):
        lv.fill(x0, G, x1, 48, AIR)
        lv.back(x0, G, x1, 48, BK_SHAFT)
        lv.fill(x0, 47, x1, 47, GIRDER)
        lv.fill(x0 - 1, 51, x1 + 1, 51, GIRDER)
        lv.deco.append(("subway_sign", (x0 - 2) * P, (G - 2) * P, 0))
    # construction pit into the tunnel
    lv.fill(119, G, 126, 48, AIR)
    lv.fill(117, G, 118, G, AIR)
    lv.fill(127, G, 128, G, AIR)
    lv.back(117, G, 128, 48, BK_CAVE)
    for tx in (115, 116, 117, 118, 127, 128, 129, 130):
        for ty in range(G + 1, 49):
            if lv.tile(tx, ty) != AIR:
                lv.set(tx, ty, DIRT)
    lv.fill(121, 47, 124, 47, PLANK)
    # parked train in the tunnel (room to pass above it)
    lv.fill(82, 52, 97, 53, STEEL)
    lv.deco.append(("train", 82 * P, 52 * P, 16 * P))
    # tunnel crates
    lv.fill(40, 53, 41, 53, CRATE)
    lv.fill(160, 52, 161, 53, CRATE)
    lv.fill(162, 53, 162, 53, CRATE)
    # caves below the tunnel
    phase = rng.uniform(0, 6)
    for tx in range(100, 152):
        top = 55 + (1 if math.sin(tx * 0.37 + phase) > 0.35 else 0)
        bot = 58 - (1 if math.sin(tx * 0.23 + phase * 2) > 0.6 else 0)
        if tx in (100, 151):
            top, bot = 56, 57
        for ty in range(top, bot + 1):
            lv.set(tx, ty, AIR, BK_CAVE)
    lv.fill(108, 54, 110, 55, AIR, BK_CAVE)
    lv.fill(140, 54, 143, 55, AIR, BK_CAVE)
    lv.fill(124, 56, 126, 56, ROCK)       # a rock pillar to hide behind
    lv.deco.append(("stalactites", 100 * P, 55 * P, 52 * P))
    for tx in range(12, 208, 15):
        lv.deco.append(("tlamp", tx * P, 49 * P, 0))
        lv.lamps.append((tx * P + 15, 49 * P + 12))
    for tx in (103, 114, 131, 146):
        for ty in range(55, 60):
            if lv.tile(tx, ty) == AIR and lv.tile(tx, ty + 1) != AIR:
                lv.deco.append(("crystals", tx * P, (ty + 1) * P, 0))
                lv.lamps.append((tx * P + 9, ty * P + 12))
                break

    # ---- west docks: stacked shipping containers + a radio mast with platforms
    def container(x0, y0, x1, y1, col):
        lv.fill(x0, y0, x1, y1, CONTAINER, c=col)
        lv.deco.append(("container", x0 * P, y0 * P, ((x1 - x0 + 1) * P, (y1 - y0 + 1) * P, col)))
    container(2, 41, 8, 43, 0)
    container(3, 38, 8, 40, 1)
    container(4, 35, 8, 37, 3)
    container(12, 41, 18, 43, 2)
    container(15, 38, 20, 40, 4)
    lv.deco.append(("lattice", 25 * P, 13 * P, (2 * P, (G - 13) * P)))
    for row, (a, b) in ((14, (23, 29)), (21, (24, 29)), (28, (23, 28)), (35, (24, 29))):
        lv.fill(a, row, b, row, GIRDER)
    lv.deco.append(("antenna_light", 26 * P, 6 * P, 0))
    lv.deco.append(("lamp", 11 * P, G * P, 0))
    lv.lamps.append((11 * P, (G - 4) * P))
    lv.names.append((12 * P, 38 * P, "Docks"))

    # ---- apartment block (x 31..56): three floors, windows, doors, roof with a water tower
    lv.fill(30, 18, 57, 19, CONCRETE)
    lv.fill(31, 20, 31, G - 1, BRICK)
    lv.fill(56, 20, 56, G - 1, BRICK)
    lv.back(32, 20, 55, G - 1, BK_BRICK)
    lv.fill(32, 26, 55, 27, CONCRETE)
    lv.fill(49, 26, 52, 27, AIR)
    lv.fill(32, 34, 55, 35, CONCRETE)
    lv.fill(35, 34, 38, 35, AIR)
    for wx in (31, 56):
        lv.fill(wx, 22, wx, 23, AIR, BK_BRICK)
        lv.fill(wx, 30, wx, 31, AIR, BK_BRICK)
        lv.fill(wx, 40, wx, 43, AIR, BK_BRICK)
    lv.fill(57, 32, 60, 32, GIRDER)           # balcony
    lv.fill(27, 24, 30, 24, GIRDER)           # balcony
    for ty in (28, 31):                       # steps to climb between floors
        lv.fill(49, ty, 52, ty, PLANK)
    for ty in (37, 40):
        lv.fill(35, ty, 38, ty, PLANK)
    lv.deco.append(("watertower", 34 * P, 18 * P, 0))
    lv.fill(33, 12, 39, 12, PLANK)            # top of the water tower
    lv.deco.append(("antenna", 52 * P, 18 * P, 8 * P))
    lv.deco.append(("rooms", 32 * P, 20 * P, (24 * P, (G - 20) * P)))
    lv.deco.append(("neon", 41 * P, 15 * P, "CLAW INN"))
    lv.lamps.append((44 * P, 22 * P))
    lv.lamps.append((40 * P, 37 * P))
    lv.names.append((44 * P, 30 * P, "Claw Inn"))

    # ---- highway overpass (x 59..77)
    lv.fill(59, 31, 77, 31, CONCRETE)
    for px in (63, 73):
        lv.deco.append(("pillar", px * P, 32 * P, (P, (G - 32) * P)))
    lv.deco.append(("guardrail", 59 * P, 31 * P, 19 * P))
    lv.fill(68, 42, 72, 43, STEEL)            # parked van
    lv.deco.append(("van", 68 * P, 42 * P, 0))
    lv.deco.append(("lamp", 60 * P, G * P, 0))
    lv.lamps.append((60 * P, (G - 4) * P))

    # ---- neon tower (x 78..88) with a billboard on the roof
    lv.fill(78, 12, 88, G - 1, GLASS)
    lv.fill(79, 14, 87, 17, AIR, BK_OFFICE)        # penthouse
    lv.fill(78, 16, 78, 17, AIR, BK_OFFICE)
    lv.fill(88, 16, 88, 17, AIR, BK_OFFICE)
    lv.fill(79, 40, 87, 43, AIR, BK_OFFICE)        # lobby
    lv.fill(78, 40, 78, 43, AIR, BK_OFFICE)
    lv.fill(88, 40, 88, 43, AIR, BK_OFFICE)
    lv.fill(75, 22, 77, 22, CONCRETE)
    lv.fill(89, 26, 91, 26, CONCRETE)
    lv.fill(75, 33, 77, 33, CONCRETE)
    lv.fill(89, 37, 91, 37, CONCRETE)
    lv.deco.append(("billboard", 79 * P, 4 * P, (9 * P, 6 * P)))
    lv.fill(78, 10, 88, 10, GIRDER)                # billboard catwalk
    lv.deco.append(("glassfront", 78 * P, 12 * P, (11 * P, (G - 12) * P)))
    lv.names.append((83 * P, 20 * P, "Neon Tower"))

    # ---- construction site (x 92..134): scaffold, crane, hanging container, pit
    for row in (22, 28, 34, 40):
        lv.fill(93, row, 109, row, PLANK)
    lv.deco.append(("scaffold", 93 * P, 21 * P, (17 * P, (G - 21) * P)))
    lv.fill(96, 43, 99, 43, DIRT)
    lv.fill(97, 42, 98, 42, DIRT)
    lv.fill(110, 43, 116, 43, CONCRETE)            # crane base
    lv.deco.append(("lattice", 112 * P, 7 * P, (2 * P, (G - 8) * P)))
    lv.fill(95, 6, 134, 6, GIRDER)                 # jib
    lv.fill(111, 7, 115, 8, STEEL)                 # cab
    lv.fill(116, 7, 119, 8, CONCRETE)              # counterweight
    lv.deco.append(("jib", 95 * P, 6 * P, 40 * P))
    lv.deco.append(("cable", 126 * P + 12, 7 * P, 8 * P))
    container(123, 15, 129, 17, 3)
    lv.deco.append(("fence", 92 * P, G * P, 42 * P))
    lv.deco.append(("antenna_light", 113 * P, 3 * P, 0))
    lv.lamps.append((104 * P, 38 * P))
    lv.names.append((112 * P, 30 * P, "Crane Site"))

    # ---- office twins (x 136..167) joined by a skybridge
    lv.fill(136, 14, 147, G - 1, GLASS)
    lv.fill(137, 38, 146, 43, AIR, BK_OFFICE)      # lobby A
    lv.fill(136, 40, 136, 43, AIR, BK_OFFICE)
    lv.fill(147, 40, 147, 43, AIR, BK_OFFICE)
    lv.fill(137, 27, 146, 31, AIR, BK_OFFICE)      # office A
    lv.fill(136, 28, 136, 31, AIR, BK_OFFICE)
    lv.fill(147, 27, 147, 31, AIR, BK_OFFICE)
    lv.fill(156, 18, 167, G - 1, GLASS)
    lv.fill(157, 27, 166, 31, AIR, BK_OFFICE)      # office B
    lv.fill(156, 27, 156, 31, AIR, BK_OFFICE)
    lv.fill(167, 28, 167, 31, AIR, BK_OFFICE)
    lv.fill(157, 40, 166, 43, AIR, BK_OFFICE)      # lobby B
    lv.fill(156, 40, 156, 43, AIR, BK_OFFICE)
    lv.fill(167, 40, 167, 43, AIR, BK_OFFICE)
    lv.fill(148, 32, 155, 32, CONCRETE)            # skybridge floor
    lv.fill(148, 26, 155, 26, CONCRETE)            # skybridge roof
    lv.back(148, 27, 155, 31, BK_OFFICE)
    lv.deco.append(("bridgeglass", 148 * P, 27 * P, (8 * P, 5 * P)))
    lv.deco.append(("glassfront", 136 * P, 14 * P, (12 * P, (G - 14) * P)))
    lv.deco.append(("glassfront", 156 * P, 18 * P, (12 * P, (G - 18) * P)))
    lv.deco.append(("antenna", 141 * P, 14 * P, 9 * P))
    lv.deco.append(("helipad", 158 * P, 18 * P, 8 * P))
    lv.deco.append(("lamp", 152 * P, G * P, 0))
    lv.lamps.append((152 * P, (G - 4) * P))
    lv.lamps.append((142 * P, 29 * P))
    lv.lamps.append((161 * P, 29 * P))
    lv.names.append((152 * P, 24 * P, "Twin Offices"))

    # ---- east rooftops + elevated rail
    lv.fill(170, 34, 177, G - 1, BRICK)
    lv.fill(178, 29, 184, G - 1, BRICK)
    lv.fill(185, 36, 191, G - 1, BRICK)
    for x0, y0, x1 in ((170, 34, 177), (178, 29, 184), (185, 36, 191)):
        lv.deco.append(("facade", x0 * P, y0 * P, ((x1 - x0 + 1) * P, (G - y0) * P)))
    lv.fill(168, 23, 193, 23, GIRDER)
    lv.deco.append(("railbridge", 168 * P, 23 * P, 26 * P))
    lv.deco.append(("ac", 172 * P, 34 * P, 0))
    lv.deco.append(("ac", 187 * P, 36 * P, 0))
    lv.deco.append(("neon", 179 * P, 26 * P, "SNAP!"))
    lv.names.append((180 * P, 32 * P, "Rooftops"))

    # ---- old factory (x 193..215) with a smokestack
    lv.fill(193, 26, 215, 27, STEEL)
    lv.fill(193, 28, 193, G - 1, BRICK)
    lv.fill(215, 28, 215, G - 1, BRICK)
    lv.back(194, 28, 214, G - 1, BK_FACTORY)
    lv.fill(193, 32, 193, 33, AIR, BK_FACTORY)
    lv.fill(193, 40, 193, 43, AIR, BK_FACTORY)
    lv.fill(195, 33, 203, 33, GIRDER)
    lv.fill(206, 37, 213, 37, GIRDER)
    lv.fill(197, 42, 199, 43, STEEL)
    lv.fill(209, 41, 212, 43, STEEL)
    lv.fill(205, 6, 207, 25, BRICK)
    lv.deco.append(("sawroof", 193 * P, 26 * P, 23 * P))
    lv.deco.append(("smoke", 206 * P + 12, 6 * P, 0))
    lv.deco.append(("machines", 194 * P, 28 * P, (21 * P, 16 * P)))
    lv.lamps.append((200 * P, 30 * P))
    lv.lamps.append((209 * P, 34 * P))
    lv.names.append((204 * P, 38 * P, "Factory"))
    lv.deco.append(("lamp", 189 * P, G * P, 0))
    lv.lamps.append((189 * P, (G - 4) * P))
    lv.deco.append(("lamp", 132 * P, G * P, 0))
    lv.lamps.append((132 * P, (G - 4) * P))
    lv.names.append((100 * P, 52 * P, "Subway"))

    # ---- spawns, items, barrels (tile x, row of the floor they stand on)
    def at(tx, row):
        return (tx * P + P // 2, row * P)
    for tx, row in ((6, 35), (27, 44), (26, 14), (40, 44), (44, 26), (40, 34), (44, 18), (69, 31), (84, 10),
                    (101, 28), (103, 44), (126, 15), (141, 14), (142, 32), (161, 32), (161, 18), (181, 29),
                    (205, 44), (210, 37), (30, 54), (130, 54), (190, 54), (60, 44), (176, 34), (83, 18),
                    (152, 32), (198, 33), (105, 22)):
        lv.spawns.append(at(tx, row))
    for kind, tx, row in (("w:sn", 86, 10), ("w:sn", 96, 6), ("w:rl", 89, 52), ("w:mg", 205, 44),
                          ("w:lz", 145, 14), ("w:sg", 36, 44), ("w:sg", 158, 54), ("w:sm", 18, 38),
                          ("w:sm", 174, 34), ("w:ar", 71, 31), ("w:ar", 163, 32), ("w:gl", 102, 22),
                          ("w:ft", 132, 59), ("w:ar", 50, 54), ("w:sm", 154, 44),
                          ("hp", 54, 26), ("hp", 76, 22), ("hp", 150, 32), ("hp", 188, 36), ("hp", 112, 54),
                          ("hp", 213, 44), ("hp", 3, 38), ("hp", 26, 28),
                          ("ar", 44, 34), ("ar", 128, 15), ("ar", 199, 33),
                          ("gr", 13, 41), ("gr", 135, 44), ("gr", 180, 54), ("gr", 84, 44)):
        lv.items.append((kind,) + at(tx, row))
    for tx, row in ((10, 44), (11, 44), (21, 44), (61, 44), (62, 44), (105, 44), (107, 44), (115, 43),
                    (99, 54), (100, 54), (61, 54), (154, 44), (181, 29), (189, 36), (203, 44), (204, 44),
                    (196, 33), (47, 34), (139, 32), (165, 54)):
        lv.barrels.append(at(tx, row))


_LEVEL = None


def get():
    """The (shared, read-only) level, built once per process."""
    global _LEVEL
    if _LEVEL is None:
        _LEVEL = Level()
    return _LEVEL
