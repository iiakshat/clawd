"""fx.py - the little bits of juice in Clawd Chess: particles (capture chips, sparkles, confetti, zZz), floating
text ("+3s", "+1"), expanding rings and a screen shake. One FX per Client; positions in logical px (1280x720).

    fx = FX()
    fx.chips((x, y), (240, 240, 230))        # a captured piece pops into chips of its colour
    fx.sparkle((x, y)); fx.confetti(rect)    # promotion / a win
    fx.float_text("+3s", (x, y), colour)     # rises and fades
    fx.ring((x, y), colour)                  # an expanding circle (a check, a solved puzzle)
    fx.shake(0.35, 8)                        # checkmate thump; fx.offset() -> (dx, dy) for the whole frame
    fx.update(dt); fx.draw(surf)

Easing helpers (out_cubic, out_back, out_bounce) take k in 0..1. Pure pygame, nothing here raises on bad input.
"""
import math
import random

import pygame

from . import hud

MAX_PARTS = 600
CONFETTI = [(244, 196, 48), (129, 182, 76), (92, 140, 220), (232, 92, 80), (190, 120, 220), (250, 250, 245)]


# ---------------------------------------------------------------- easing

def out_cubic(k):
    k = max(0.0, min(1.0, k))
    return 1 - (1 - k) ** 3


def out_back(k, s=1.7):
    k = max(0.0, min(1.0, k)) - 1
    return 1 + (s + 1) * k ** 3 + s * k ** 2


def out_bounce(k):
    k = max(0.0, min(1.0, k))
    if k < 1 / 2.75:
        return 7.5625 * k * k
    if k < 2 / 2.75:
        k -= 1.5 / 2.75
        return 7.5625 * k * k + 0.75
    if k < 2.5 / 2.75:
        k -= 2.25 / 2.75
        return 7.5625 * k * k + 0.9375
    k -= 2.625 / 2.75
    return 7.5625 * k * k + 0.984375


class FX:
    def __init__(self, seed=None):
        self.rng = random.Random(seed)
        self.parts = []          # {"x", "y", "vx", "vy", "g", "life", "age", "size", "col", "kind", "spin", "a"}
        self.texts = []          # {"text", "x", "y", "col", "age", "life", "size"}
        self.rings = []          # {"x", "y", "col", "age", "life", "r"}
        self.shake_t = self.shake_amp = 0.0
        self.shake_dur = 1.0

    # ------------------------------------------------------------ spawners
    def _add(self, **p):
        if len(self.parts) < MAX_PARTS:
            p.setdefault("age", 0.0)
            p.setdefault("g", 900.0)
            p.setdefault("spin", 0.0)
            p.setdefault("a", 0.0)
            self.parts.append(p)

    def chips(self, pos, col, n=12):
        """A captured piece bursts into chips of its colour."""
        x, y = pos
        for _ in range(n):
            ang = self.rng.uniform(0, math.tau)
            sp = self.rng.uniform(120, 340)
            self._add(x=x, y=y, vx=math.cos(ang) * sp, vy=math.sin(ang) * sp - 160, life=self.rng.uniform(0.4, 0.7),
                      size=self.rng.uniform(3, 6), col=col, kind="chip", spin=self.rng.uniform(-9, 9))
        self.ring(pos, col, 0.3, 34)

    def sparkle(self, pos, col=(255, 236, 150), n=16):
        x, y = pos
        for _ in range(n):
            ang = self.rng.uniform(0, math.tau)
            sp = self.rng.uniform(40, 200)
            self._add(x=x, y=y, vx=math.cos(ang) * sp, vy=math.sin(ang) * sp, g=-40.0,
                      life=self.rng.uniform(0.5, 0.9), size=self.rng.uniform(2, 4), col=col, kind="star")

    def confetti(self, rect, n=120):
        r = pygame.Rect(rect)
        for _ in range(n):
            self._add(x=self.rng.uniform(r.x, r.right), y=r.y - self.rng.uniform(0, 80),
                      vx=self.rng.uniform(-90, 90), vy=self.rng.uniform(40, 260), g=260.0,
                      life=self.rng.uniform(1.8, 3.0), size=self.rng.uniform(4, 8), col=self.rng.choice(CONFETTI),
                      kind="paper", spin=self.rng.uniform(-8, 8), a=self.rng.uniform(0, 6))

    def flame(self, pos, w=40, n=2):
        x, y = pos
        for _ in range(n):
            self._add(x=x + self.rng.uniform(-w / 2, w / 2), y=y, vx=self.rng.uniform(-15, 15),
                      vy=self.rng.uniform(-110, -50), g=-60.0, life=self.rng.uniform(0.3, 0.6),
                      size=self.rng.uniform(3, 6), col=(255, self.rng.randint(120, 200), 40), kind="flame")

    def zzz(self, pos):
        self.texts.append({"text": "z", "x": pos[0], "y": pos[1], "col": (200, 200, 220), "age": 0.0, "life": 1.6,
                           "size": self.rng.choice((12, 14, 16)), "vx": 14, "vy": -26})

    def float_text(self, text, pos, col, size=18, life=1.1, vy=-40):
        self.texts.append({"text": text, "x": pos[0], "y": pos[1], "col": col, "age": 0.0, "life": life,
                           "size": size, "vx": 0, "vy": vy})

    def ring(self, pos, col, life=0.45, r=46):
        self.rings.append({"x": pos[0], "y": pos[1], "col": col, "age": 0.0, "life": life, "r": r})

    def shake(self, dur=0.35, amp=8.0):
        self.shake_t = self.shake_dur = dur
        self.shake_amp = amp

    def offset(self):
        if self.shake_t <= 0:
            return 0, 0
        a = self.shake_amp * self.shake_t / self.shake_dur
        return int(self.rng.uniform(-a, a)), int(self.rng.uniform(-a, a))

    def clear(self):
        self.parts, self.texts, self.rings = [], [], []

    # ------------------------------------------------------------ frame
    def update(self, dt):
        self.shake_t = max(0.0, self.shake_t - dt)
        keep = []
        for p in self.parts:
            p["age"] += dt
            if p["age"] >= p["life"]:
                continue
            p["vy"] += p["g"] * dt
            if p["kind"] == "paper":
                p["vx"] *= 0.98
                p["vy"] = min(p["vy"], 140)
            p["x"] += p["vx"] * dt
            p["y"] += p["vy"] * dt
            p["a"] += p["spin"] * dt
            keep.append(p)
        self.parts = keep
        for t in self.texts:
            t["age"] += dt
            t["x"] += t["vx"] * dt
            t["y"] += t["vy"] * dt
        self.texts = [t for t in self.texts if t["age"] < t["life"]]
        for r in self.rings:
            r["age"] += dt
        self.rings = [r for r in self.rings if r["age"] < r["life"]]

    def draw(self, surf):
        for r in self.rings:
            k = r["age"] / r["life"]
            rad = int(r["r"] * out_cubic(k)) + 4
            s = pygame.Surface((rad * 2 + 4, rad * 2 + 4), pygame.SRCALPHA)
            pygame.draw.circle(s, (*r["col"], int(200 * (1 - k))), (rad + 2, rad + 2), rad, max(1, int(5 * (1 - k))))
            surf.blit(s, (r["x"] - rad - 2, r["y"] - rad - 2))
        for p in self.parts:
            k = p["age"] / p["life"]
            x, y, sz = int(p["x"]), int(p["y"]), p["size"]
            if p["kind"] == "paper":
                w = max(1, int(abs(math.cos(p["a"])) * sz))
                pygame.draw.rect(surf, p["col"], (x - w // 2, y - sz // 2, w, int(sz * 0.6) + 1))
            elif p["kind"] == "star":
                s = max(1, int(sz * (1 - k) + 1))
                pygame.draw.line(surf, p["col"], (x - s, y), (x + s, y))
                pygame.draw.line(surf, p["col"], (x, y - s), (x, y + s))
            elif p["kind"] == "flame":
                rad = max(1, int(sz * (1 - k)))
                pygame.draw.circle(surf, (p["col"][0], int(p["col"][1] * (1 - k * 0.6)), p["col"][2]), (x, y), rad)
            else:
                s = max(1, int(sz * (1 - k * 0.5)))
                pygame.draw.rect(surf, p["col"], (x - s // 2, y - s // 2, s, s))
                pygame.draw.rect(surf, (40, 40, 36), (x - s // 2, y - s // 2, s, s), 1)
        for t in self.texts:
            k = t["age"] / t["life"]
            a = int(255 * min(1.0, (1 - k) * 2.5))
            pop = 1 + 0.25 * max(0.0, 1 - t["age"] * 8)
            hud.rich(surf, t["text"], (int(t["x"]), int(t["y"])), int(t["size"] * pop), t["col"], True, "center",
                     alpha=a, shadow=True)
