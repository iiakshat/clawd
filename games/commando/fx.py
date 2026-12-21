"""fx.py - client-side juice: particles, blood and scorch decals, explosions, tracers, laser beams, muzzle
flashes, shell casings, gibs, tumbling corpses, damage numbers and additive lights. Cartoony pixel style."""
import math
import random

import pygame

from . import render as R
from .consts import TILE

BLOOD = ((178, 22, 34), (206, 34, 40), (150, 14, 28), (226, 54, 54))
MAX_PARTS = 1100
MAX_DECALS = 260
MAX_SCORCH = 28
DECAL_LIFE = 30.0


class FX:
    def __init__(self, lv, sprites):
        self.lv = lv
        self.sp = sprites
        self.rng = random.Random()
        # particle: [x, y, vx, vy, life, max_life, col, size, grav, kind]
        self.parts = []
        # smoke: [x, y, vx, vy, life, max, r0, r1, shade]
        self.smoke = []
        self.decals = []        # [surf, x, y, born, life]
        self.scorch = []
        self.tracers = []       # [x0, y0, dx, dy, dist, head, speed, col, width, trail]
        self.beams = []         # [x0, y0, x1, y1, t, col]
        self.flashes = []       # [x, y, ang, t, size]
        self.booms = []         # [x, y, r, t]
        self.shells = []        # [x, y, vx, vy, life, rest]
        self.gibs = []          # [x, y, vx, vy, life, surf, col, spin]
        self.corpses = []       # dict
        self.numbers = []       # [x, y, surf, t]
        self.lights = []        # [x, y, r, col, t, ttl]
        self.swings = []        # [x, y, ang, t, face]
        self.t = 0.0
        self.glows = {}
        self._splats = self._make_splats()

    # ------------------------------------------------------------ spawning
    def _make_splats(self):
        out = []
        r = random.Random(5)
        for size in (1, 2, 3, 4):
            for _ in range(5):
                n = size + 2
                s = pygame.Surface((n * 2 * 3 + 3, n * 2 * 3 + 3), pygame.SRCALPHA)
                for _k in range(size * 4 + 2):
                    a = r.uniform(0, 6.28)
                    d = r.uniform(0, n) * r.random()
                    cx, cy = int(n + math.cos(a) * d), int(n + math.sin(a) * d)
                    s.fill(r.choice(BLOOD), (cx * 3, cy * 3, 3, 3))
                out.append((size, s))
        return out

    def blood(self, x, y, dx, dy, n=10, speed=260, spread=0.7):
        """Spray of red pixels in the bullet's direction."""
        r = self.rng
        if len(self.parts) > MAX_PARTS:
            n = max(2, n // 3)
        base = math.atan2(dy, dx) if (dx or dy) else -math.pi / 2
        for _ in range(n):
            a = base + r.uniform(-spread, spread)
            v = speed * r.uniform(0.3, 1.2)
            self.parts.append([x, y, math.cos(a) * v, math.sin(a) * v - 60, r.uniform(0.5, 1.1), 1.0,
                               r.choice(BLOOD), r.choice((3, 3, 3, 6)), 900.0, "b"])
        # mist
        for _ in range(n // 3):
            a = base + r.uniform(-1.2, 1.2)
            v = speed * 0.25
            self.parts.append([x, y, math.cos(a) * v, math.sin(a) * v, r.uniform(0.15, 0.3), 0.3,
                               (240, 70, 70), 3, 100.0, "m"])
        # splatter on the wall behind (interiors)
        lv = self.lv
        tx, ty = int(x // TILE), int(y // TILE)
        if 0 <= tx < lv.w and 0 <= ty < lv.h and lv.b[ty * lv.w + tx] and r.random() < 0.6:
            self.decal(x + dx * 18, y + dy * 18, r.choice((2, 3)), back=True)

    def decal(self, x, y, size, back=False):
        """A blood splat stuck to the terrain (or the back wall)."""
        lv = self.lv
        cands = [s for sz, s in self._splats if sz == size]
        src = self.rng.choice(cands)
        w, h = src.get_size()
        x0, y0 = int(x - w / 2) // 3 * 3, int(y - h / 2) // 3 * 3
        # mask to where there is something to stick to
        s = src.copy()
        for yy in range(0, h, 6):
            for xx in range(0, w, 6):
                wx, wy = x0 + xx + 1, y0 + yy + 1
                tx, ty = int(wx // TILE), int(wy // TILE)
                ok = False
                if 0 <= tx < lv.w and 0 <= ty < lv.h:
                    i = ty * lv.w + tx
                    ok = lv.solid[i] == 1 or (back and lv.b[i] and lv.solid[i] == 0)
                if not ok:
                    s.fill((0, 0, 0, 0), (xx, yy, 6, 6))
        if len(self.decals) >= MAX_DECALS:
            self.decals.pop(0)
        self.decals.append([s, x0, y0, self.t, DECAL_LIFE])

    def pool(self, x, y):
        """Big splat on the floor under a dead crab."""
        gy = self.lv.ground_below(x, y - 6, 60)
        if gy is not None:
            for k in range(-2, 3):
                self.decal(x + k * 9, gy + 3, 4 if abs(k) < 2 else 3)

    def sparks(self, x, y, dx=0.0, dy=-1.0, n=6, col=(255, 230, 140), speed=320):
        r = self.rng
        base = math.atan2(dy, dx)
        for _ in range(n):
            a = base + r.uniform(-1.1, 1.1)
            v = speed * r.uniform(0.4, 1.0)
            self.parts.append([x, y, math.cos(a) * v, math.sin(a) * v, r.uniform(0.12, 0.35), 0.35, col, 3, 700.0, "s"])

    def dust(self, x, y, n=4, col=(120, 110, 100)):
        r = self.rng
        for _ in range(n):
            self.smoke.append([x + r.uniform(-6, 6), y, r.uniform(-30, 30), r.uniform(-40, -10), 0.0,
                               r.uniform(0.3, 0.6), 3, 9, col])

    def puff(self, x, y, r0=6, r1=18, life=0.8, col=(90, 90, 100), vx=0.0, vy=-30.0):
        self.smoke.append([x, y, vx, vy, 0.0, life, r0, r1, col])

    def fire(self, x, y, vx, vy, life=0.5, size=6):
        self.parts.append([x, y, vx, vy, life, life, (255, 220, 120), size, -150.0, "f"])

    def explosion(self, x, y, radius, kind):
        r = self.rng
        blobs = []
        for i in range(9):
            a = r.uniform(0, 6.28)
            d = r.uniform(0, radius * 0.42) if i else 0.0
            blobs.append((math.cos(a) * d, math.sin(a) * d - r.uniform(0, radius * 0.15),
                          radius * r.uniform(0.26, 0.42) * (1.3 if i == 0 else 1.0), r.uniform(-0.03, 0.06)))
        self.booms.append([x, y, radius, 0.0, blobs])
        self.lights.append([x, y, int(radius * 2.4), (255, 170, 80), 0.0, 0.45])
        n = 14 if len(self.parts) < MAX_PARTS else 5
        for _ in range(n):
            a = r.uniform(0, 6.28)
            v = r.uniform(250, 650)
            self.parts.append([x, y, math.cos(a) * v, math.sin(a) * v - 150, r.uniform(0.3, 0.7), 0.7,
                               r.choice(((255, 240, 160), (255, 200, 80), (255, 255, 230))), 3, 500.0, "s"])
        for _ in range(n // 2 + 4):
            a = r.uniform(3.4, 6.0)
            v = r.uniform(200, 520)
            self.parts.append([x, y, math.cos(a) * v, math.sin(a) * v, r.uniform(0.8, 1.6), 1.6,
                               r.choice(((60, 52, 50), (90, 80, 70), (40, 36, 40))), r.choice((3, 6)), 1300.0, "d"])
        for _ in range(8):
            a = r.uniform(0, 6.28)
            d = r.uniform(0, radius * 0.4)
            self.smoke.append([x + math.cos(a) * d, y + math.sin(a) * d, math.cos(a) * 60, math.sin(a) * 40 - 50,
                               0.0, r.uniform(1.0, 2.0), radius * 0.2, radius * 0.55, (70, 64, 70)])
        for _ in range(10):
            a = r.uniform(0, 6.28)
            v = r.uniform(40, 220)
            self.fire(x, y, math.cos(a) * v, math.sin(a) * v - 60, r.uniform(0.25, 0.55), 9)
        self.scorch_mark(x, y, radius * 0.45)

    def scorch_mark(self, x, y, rad):
        lv = self.lv
        rad = int(rad)
        n = rad // 3
        s = pygame.Surface((n * 6 + 3, n * 6 + 3), pygame.SRCALPHA)
        r = self.rng
        x0, y0 = int(x) // 3 * 3 - n * 3, int(y) // 3 * 3 - n * 3
        any_px = False
        for cy in range(-n, n + 1):
            for cx in range(-n, n + 1):
                d = math.hypot(cx, cy) / max(1, n)
                if d > 1 or r.random() < d * 0.7:
                    continue
                wx, wy = x0 + (cx + n) * 3, y0 + (cy + n) * 3
                tx, ty = int(wx // TILE), int(wy // TILE)
                if not (0 <= tx < lv.w and 0 <= ty < lv.h):
                    continue
                i = ty * lv.w + tx
                if lv.solid[i] == 1 or lv.b[i]:
                    a = int(200 * (1 - d * 0.7))
                    s.fill((16, 12, 12, a), ((cx + n) * 3, (cy + n) * 3, 3, 3))
                    any_px = True
        if any_px:
            if len(self.scorch) >= MAX_SCORCH:
                self.scorch.pop(0)
            self.scorch.append([s, x0, y0, self.t, 60.0])

    def tracer(self, x0, y0, ang, dist, col, speed=3000, width=2, trail=False):
        self.tracers.append([x0, y0, math.cos(ang), math.sin(ang), dist, 0.0, speed or 4000, col, width, trail])

    def beam(self, x0, y0, x1, y1, col):
        self.beams.append([x0, y0, x1, y1, 0.0, col])
        self.lights.append([x1, y1, 60, (80, 220, 220), 0.0, 0.25])

    def flash(self, x, y, ang, size=1.0):
        self.flashes.append([x, y, ang, 0.0, size])
        self.lights.append([x, y, int(70 * size), (255, 200, 110), 0.0, 0.07])

    def shell(self, x, y, face, big=False):
        r = self.rng
        if len(self.shells) > 90:
            self.shells.pop(0)
        self.shells.append([x, y, -face * r.uniform(60, 160), r.uniform(-300, -180), 0.0, False, big])

    def spawn_gibs(self, x, y, body_col, n=7, dx=0.0, dy=-1.0):
        r = self.rng
        shade = tuple(int(c * 0.7) for c in body_col)
        for i in range(n):
            w, h = r.choice(((9, 6), (6, 6), (9, 9), (6, 9)))
            s = pygame.Surface((w, h), pygame.SRCALPHA)
            s.fill(body_col if i % 3 else shade)
            s.fill(r.choice(BLOOD), (r.randrange(0, w - 2) // 3 * 3, r.randrange(0, h - 2) // 3 * 3, 3, 3))
            a = math.atan2(dy, dx) + r.uniform(-1.4, 1.4) if (dx or dy) else r.uniform(3.5, 6.0)
            v = r.uniform(250, 620)
            self.gibs.append([x, y, math.cos(a) * v, math.sin(a) * v - 220, r.uniform(2.5, 4.0), s, body_col, 0.0])

    def corpse(self, x, y, outfit, flip, vx, vy, va, team_col=None):
        self.corpses.append({"x": x, "y": y, "vx": vx, "vy": vy, "a": 0.0, "va": va, "t": 0.0, "o": outfit,
                             "flip": flip, "rest": False, "cache": {}})
        if len(self.corpses) > 14:
            self.corpses.pop(0)

    def number(self, x, y, surf):
        self.numbers.append([x, y, surf, 0.0])
        if len(self.numbers) > 30:
            self.numbers.pop(0)

    def swing(self, x, y, ang, face):
        self.swings.append([x, y, ang, 0.0, face])

    # ------------------------------------------------------------ update
    def update(self, dt):
        self.t += dt
        lv = self.lv
        solid = lv.solid
        W, H = lv.w, lv.h
        keep = []
        decal_budget = 6
        for p in self.parts:
            p[4] -= dt
            if p[4] <= 0:
                continue
            p[3] += p[8] * dt
            nx, ny = p[0] + p[2] * dt, p[1] + p[3] * dt
            tx, ty = int(nx // TILE), int(ny // TILE)
            hit = (0 <= tx < W and 0 <= ty < H and solid[ty * W + tx] == 1)
            if hit:
                k = p[9]
                if k == "b":
                    if decal_budget > 0 and self.rng.random() < 0.55:
                        decal_budget -= 1
                        self.decal(nx, ny, 1 if p[7] == 3 else 2)
                    continue
                if k == "d":
                    if not (0 <= int(p[0] // TILE) < W and 0 <= int(ny // TILE) < H and
                            solid[int(ny // TILE) * W + int(p[0] // TILE)] == 1):
                        p[2] = -p[2] * 0.4
                        p[1] = ny
                    else:
                        p[3] = -p[3] * 0.35
                        p[2] *= 0.6
                    keep.append(p)
                    continue
                if k == "f":
                    p[2] *= -0.2
                    p[3] *= -0.2
                    keep.append(p)
                    continue
                continue
            p[0], p[1] = nx, ny
            if p[9] == "f":
                p[2] *= 1 - 2.0 * dt
                p[3] *= 1 - 2.0 * dt
            keep.append(p)
        self.parts = keep
        sm = []
        for s in self.smoke:
            s[4] += dt
            if s[4] < s[5]:
                s[0] += s[2] * dt
                s[1] += s[3] * dt
                s[2] *= 1 - 1.5 * dt
                sm.append(s)
        self.smoke = sm[-260:]
        self.tracers = [tr for tr in self.tracers if self._tracer_step(tr, dt)]
        for b in self.beams:
            b[4] += dt
        self.beams = [b for b in self.beams if b[4] < 0.35]
        for f in self.flashes:
            f[3] += dt
        self.flashes = [f for f in self.flashes if f[3] < 0.06]
        for b in self.booms:
            b[3] += dt
        self.booms = [b for b in self.booms if b[3] < 0.6]
        for li in self.lights:
            li[4] += dt
        self.lights = [li for li in self.lights if li[4] < li[5]]
        for n in self.numbers:
            n[3] += dt
            n[1] -= 50 * dt
        self.numbers = [n for n in self.numbers if n[3] < 0.9]
        for s in self.swings:
            s[3] += dt
        self.swings = [s for s in self.swings if s[3] < 0.18]
        # shells
        for s in self.shells:
            s[4] += dt
            if s[5]:
                continue
            s[3] += 1100 * dt
            nx, ny = s[0] + s[2] * dt, s[1] + s[3] * dt
            if lv.solid_px(nx, ny) or (s[3] > 0 and lv.sol(int(nx // TILE), int(ny // TILE)) == 2
                                       and int(ny // TILE) != int(s[1] // TILE)):
                if abs(s[3]) < 120:
                    s[5] = True
                s[3] = -s[3] * 0.35
                s[2] *= 0.5
            else:
                s[0], s[1] = nx, ny
        self.shells = [s for s in self.shells if s[4] < 4.0]
        # gibs bounce and bleed
        gk = []
        for g in self.gibs:
            g[4] -= dt
            if g[4] <= 0:
                continue
            g[3] += 1300 * dt
            g[7] += dt
            nx, ny = g[0] + g[2] * dt, g[1] + g[3] * dt
            if lv.solid_px(nx, ny):
                if abs(g[3]) > 200 and self.rng.random() < 0.7:
                    self.decal(nx, ny, 2)
                if lv.solid_px(nx, g[1]):
                    g[2] = -g[2] * 0.4
                else:
                    g[3] = -g[3] * 0.4
                    g[2] *= 0.7
            else:
                g[0], g[1] = nx, ny
                if abs(g[2]) + abs(g[3]) > 120 and self.rng.random() < dt * 30:
                    self.parts.append([g[0], g[1], 0.0, 0.0, 0.6, 0.6, self.rng.choice(BLOOD), 3, 300.0, "b"])
            gk.append(g)
        self.gibs = gk
        # corpses tumble then rest and fade
        ck = []
        for c in self.corpses:
            c["t"] += dt
            if c["t"] > 6.0:
                continue
            if not c["rest"]:
                c["vy"] += 1400 * dt
                c["a"] += c["va"] * dt
                nx, ny = c["x"] + c["vx"] * dt, c["y"] + c["vy"] * dt
                if lv.solid_px(nx, ny) or (c["vy"] > 0 and lv.sol(int(nx // TILE), int(ny // TILE)) == 2 and
                                           int(ny // TILE) != int(c["y"] // TILE)):
                    if lv.solid_px(nx, c["y"]) and not lv.solid_px(c["x"], ny):
                        c["vx"] = -c["vx"] * 0.4
                        c["x"] = c["x"]
                    else:
                        c["vy"] = -c["vy"] * 0.3
                        c["vx"] *= 0.6
                        c["va"] *= 0.5
                        if abs(c["vy"]) < 90:
                            c["vy"] = 0.0
                            c["rest"] = True
                            c["y"] = (int(ny // TILE)) * TILE if lv.sol(int(nx // TILE), int(ny // TILE)) else ny
                            self.pool(c["x"], c["y"])
                else:
                    c["x"], c["y"] = nx, ny
                if c["y"] > lv.h * TILE + 100:
                    continue
            else:
                # settle on the side
                target = 90.0 if (c["a"] % 360) < 180 else 270.0
                da = (target - c["a"] % 360)
                c["a"] += da * min(1.0, dt * 8)
            ck.append(c)
        self.corpses = ck

    def _tracer_step(self, tr, dt):
        tr[5] += tr[6] * dt
        tail = tr[5] - (260 if tr[9] else 130)
        return tail < tr[4]

    # ------------------------------------------------------------ drawing
    def draw_decals(self, surf, cx, cy, vw, vh):
        t = self.t
        for lst in (self.scorch, self.decals):
            keep = []
            for d in lst:
                age = t - d[3]
                if age > d[4]:
                    continue
                keep.append(d)
                x, y = d[1] - cx, d[2] - cy
                s = d[0]
                if x < -s.get_width() or y < -s.get_height() or x > vw or y > vh:
                    continue
                fade = d[4] - age
                a = 255 if fade > 10 else int(255 * fade / 10)
                s.set_alpha(a)
                surf.blit(s, (x, y))
            lst[:] = keep

    def draw_back(self, surf, cx, cy, vw, vh, avatar_frame):
        """Corpses, gibs, shells (under the players)."""
        for c in self.corpses:
            x, y = c["x"] - cx, c["y"] - cy
            if -80 < x < vw + 80 and -80 < y < vh + 80:
                step = int(c["a"] // 15) % 24
                img = c["cache"].get(step)
                if img is None:
                    base, _anc = avatar_frame(c["o"], "dead", 3, c["flip"], arms=True)
                    img = pygame.transform.rotate(base, -step * 15)
                    c["cache"][step] = img
                if c["t"] > 5.0:
                    img.set_alpha(int(255 * max(0.0, 6.0 - c["t"])))
                else:
                    img.set_alpha(255)
                surf.blit(img, (x - img.get_width() // 2, y - img.get_height() // 2 - 12))
        for g in self.gibs:
            x, y = g[0] - cx, g[1] - cy
            if -20 < x < vw + 20 and -20 < y < vh + 20:
                s = g[5]
                if g[4] < 0.6:
                    s.set_alpha(int(255 * g[4] / 0.6))
                surf.blit(s, (x, y))
        for s in self.shells:
            x, y = s[0] - cx, s[1] - cy
            if 0 < x < vw and 0 < y < vh:
                col = (230, 190, 80) if not s[6] else (200, 60, 40)
                if s[5] or int(s[4] * 20) % 2:
                    surf.fill(col, (x, y, 4 if not s[6] else 6, 2))
                else:
                    surf.fill(col, (x, y, 2, 4))

    def draw_front(self, surf, cx, cy, vw, vh):
        sp = self.sp
        fill = surf.fill
        for s in self.smoke:
            k = s[4] / s[5]
            r = s[6] + (s[7] - s[6]) * k
            a = int(170 * (1 - k))
            if a < 12:
                continue
            x, y = s[0] - cx, s[1] - cy
            if -r < x < vw + r and -r < y < vh + r:
                img = sp.circle(int(r) // 3 * 3, s[8], a // 16 * 16)
                surf.blit(img, (x - img.get_width() // 2, y - img.get_height() // 2))
        for p in self.parts:
            x, y = p[0] - cx, p[1] - cy
            if x < -10 or y < -10 or x > vw or y > vh:
                continue
            k = p[9]
            if k == "f":
                life = p[4] / p[5]
                if life > 0.7:
                    col = (255, 240, 170)
                elif life > 0.45:
                    col = (255, 180, 60)
                elif life > 0.25:
                    col = (230, 90, 30)
                else:
                    col = (90, 60, 60)
                sz = max(3, int(p[7] * (0.4 + life)) // 3 * 3)
                fill(col, (x - sz // 2, y - sz // 2, sz, sz))
            elif k == "s":
                fill(p[6], (x, y, 3, 3))
                fill(p[6], (x - p[2] * 0.012, y - p[3] * 0.012, 2, 2))
            else:
                fill(p[6], (x, y, p[7], p[7]))
        for tr in self.tracers:
            x0, y0, dx, dy, dist, head, _sp, col, width, trail = tr
            h = min(head, dist)
            tl = max(0.0, head - (260 if trail else 130))
            if tl >= h:
                continue
            ax, ay = x0 + dx * tl - cx, y0 + dy * tl - cy
            bx, by = x0 + dx * h - cx, y0 + dy * h - cy
            pygame.draw.line(surf, col, (ax, ay), (bx, by), width)
            if head < dist:
                fill((255, 255, 240), (bx - 1, by - 1, 3, 3))
        for b in self.beams:
            x0, y0, x1, y1, t, col = b
            k = 1 - t / 0.35
            w = max(1, int(9 * k))
            pygame.draw.line(surf, col, (x0 - cx, y0 - cy), (x1 - cx, y1 - cy), w)
            pygame.draw.line(surf, (240, 255, 255), (x0 - cx, y0 - cy), (x1 - cx, y1 - cy), max(1, w // 3))
        for f in self.flashes:
            x, y, a, t, size = f
            ca, sa = math.cos(a), math.sin(a)
            L = 22 * size
            pts = [(x - cx + ca * L, y - cy + sa * L),
                   (x - cx - sa * 7 * size, y - cy + ca * 7 * size),
                   (x - cx + ca * 4, y - cy + sa * 4),
                   (x - cx + sa * 7 * size, y - cy - ca * 7 * size)]
            pygame.draw.polygon(surf, (255, 210, 90), pts)
            pygame.draw.circle(surf, (255, 250, 220), (x - cx + ca * 5, y - cy + sa * 5), 5 * size)
        for s in self.swings:
            x, y, a, t, face = s
            k = t / 0.18
            for j in range(4):
                aa = a - 1.0 * face + (k * 2.0 + j * 0.12) * face
                r0 = 30
                fill((255, 255, 255), (x - cx + math.cos(aa) * r0, y - cy + math.sin(aa) * r0, 4, 4))
        for b in self.booms:
            self._draw_boom(surf, b, cx, cy)
        for n in self.numbers:
            s = n[2]
            a = 255 if n[3] < 0.5 else int(255 * (0.9 - n[3]) / 0.4)
            s.set_alpha(max(0, a))
            surf.blit(s, (n[0] - cx - s.get_width() // 2, n[1] - cy))

    def _draw_boom(self, surf, b, cx, cy):
        x, y, r, t, blobs = b
        x -= cx
        y -= cy
        if not (-2 * r < x < 1280 + 2 * r and -2 * r < y < 720 + 2 * r):
            return
        sp = self.sp
        if t < 0.3:
            k = t / 0.3
            pygame.draw.circle(surf, (255, 236, 190), (x, y), r * (0.35 + 1.15 * k), max(2, int(9 * (1 - k))))
        if t < 0.06:
            img = sp.circle(int(r * 0.85) // 3 * 3, (255, 255, 240), 255)
            surf.blit(img, (x - img.get_width() // 2, y - img.get_height() // 2))
            return
        for bx, by, br, delay in blobs:
            tt = t - 0.04 - delay
            if tt <= 0:
                continue
            grow = min(1.0, tt / 0.1)
            shrink = max(0.0, 1.0 - max(0.0, tt - 0.12) / 0.38)
            rad = br * (0.4 + 0.6 * grow) * (0.25 + 0.75 * shrink)
            if rad < 3:
                continue
            if tt < 0.08:
                col = (255, 250, 210)
            elif tt < 0.17:
                col = (255, 214, 80)
            elif tt < 0.28:
                col = (246, 132, 42)
            elif tt < 0.38:
                col = (200, 64, 36)
            else:
                col = (84, 70, 72)
            rise = -tt * 40
            img = sp.circle(int(rad) // 3 * 3, col, 255)
            surf.blit(img, (x + bx - img.get_width() // 2, y + by + rise - img.get_height() // 2))
            if tt < 0.2 and rad > 12:
                img = sp.circle(int(rad * 0.5) // 3 * 3, (255, 248, 200), 255)
                surf.blit(img, (x + bx - img.get_width() // 2, y + by + rise - img.get_height() // 2))

    def draw_lights(self, surf, cx, cy, vw, vh):
        for li in self.lights:
            x, y, r, col, t, ttl = li
            k = 1 - t / ttl
            rr = max(12, int(r * (0.6 + 0.4 * k)) // 12 * 12)
            key = (rr, col, int(k * 4))
            g = self.glows.get(key)
            if g is None:
                g = R.glow(rr, col, 0.25 + 0.75 * int(k * 4) / 4)
                if len(self.glows) > 300:
                    self.glows.clear()
                self.glows[key] = g
            sx, sy = x - cx - rr, y - cy - rr
            if -2 * rr < sx < vw and -2 * rr < sy < vh:
                surf.blit(g, (sx, sy), special_flags=pygame.BLEND_RGB_ADD)
