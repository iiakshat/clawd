"""buddy.py - Clawd in person next to the chess board: a small figure standing in one spot (a corner by the board)
who reacts in place. He never walks onto the board. He follows the mouse with his eyes, hops or cheers at good
news, winces, facepalms or shakes his head at bad news, covers up when your king is in check, yawns and dozes off
when you think for a long time, and gets grumpy when poked.

    b = Buddy(outfit, (x, feet_y), seed, size=2)  # size: px per sprite pixel
    b.do("cheer" | "hop" | "facepalm" | "shake" | "wince" | "hide" | "angry" | "yawn", secs)
    b.thinking(secs)                     # how long the player has been thinking (0 = not their turn)
    b.hit(mx, my); b.poke() -> pokes in the last 2.5 s (3 make him angry)
    b.update(dt, mouse, base_pose); b.draw(surf)
    for ev in b.take_events(): ...       # ("sfx", name) / ("zzz", (x, y))

Coordinates are logical px; (x, y) is where his feet touch. Old act names ("flip", "dance") become a cheer. He never
talks: the Coach does that (in the note under the moves) and lends him its mouth pose.
Pure pygame + games.avatar. No method raises on odd input.
"""
import math
import random

import pygame

from games import avatar

S = 2
YAWN_AT, SLEEP_AT = 12.0, 25.0    # s of the player's thinking
ACTS = ("cheer", "hop", "facepalm", "shake", "wince", "hide", "angry", "yawn", "wake")


class Buddy:
    def __init__(self, outfit, spot, seed=None, size=S):
        self.outfit, self.S = outfit or {}, size
        self.x, self.y = spot
        self.rng = random.Random(seed)
        self.face = 1
        self.act, self.act_t, self.act_dur = None, 0.0, 0.0
        self.now = 0.0
        self.pokes = []
        self.yawned = self.sleeping = False
        self.z_next = 0.0
        self.look = None
        self.base = "idle"
        self.events = []

    # ------------------------------------------------------------ orders
    def do(self, act, secs=1.0):
        act = "cheer" if act in ("flip", "dance") else act
        if act not in ACTS:
            return
        self.act, self.act_t, self.act_dur = act, self.now, max(0.1, float(secs))
        if act in ("cheer", "hop"):
            self.wake()

    def thinking(self, secs):
        if secs <= 0:
            self.yawned = False
            if self.sleeping:
                self.wake()
            return
        if secs > YAWN_AT and not self.yawned:
            self.yawned = True
            self.do("yawn", 1.4)
        if secs > SLEEP_AT and not self.sleeping:
            self.sleeping = True
            self.z_next = self.now

    def wake(self):
        if self.sleeping:
            self.sleeping = False
            self.act, self.act_t, self.act_dur = "wake", self.now, 0.5

    # ------------------------------------------------------------ the mouse
    def rect(self):
        return pygame.Rect(self.x - 12 * self.S, self.y - 20 * self.S, 24 * self.S, 21 * self.S)

    def hit(self, mx, my):
        return self.rect().collidepoint(mx, my)

    def poke(self):
        self.pokes = [t for t in self.pokes if self.now - t < 2.5] + [self.now]
        self.wake()
        self.events.append(("sfx", "chess_squeak"))
        self.do("angry" if len(self.pokes) >= 3 else "hop", 1.4 if len(self.pokes) >= 3 else 0.35)
        return len(self.pokes)

    # ------------------------------------------------------------ frame
    def take_events(self):
        out, self.events = self.events, []
        return out

    def update(self, dt, mouse=None, base="idle"):
        self.now += dt
        self.base = base
        if self.act and self.now - self.act_t > self.act_dur:
            self.act = None
        if mouse:
            dx, dy = mouse[0] - self.x, mouse[1] - (self.y - 7 * self.S)
            self.face = 1 if dx >= 0 else -1
            self.look = (0 if abs(dx) < 8 * self.S else (1 if dx > 0 else -1), -1 if dy < -20 * self.S else (1 if dy > 20 * self.S else 0))
        if self.sleeping and self.now >= self.z_next:
            self.z_next = self.now + 1.6
            self.events.append(("zzz", (self.x + 10, self.y - 22 * self.S)))
            if self.rng.random() < 0.3:
                self.events.append(("sfx", "chess_snore"))

    def pose(self):
        """(sprite pose dict, y offset px, rotation degrees)."""
        t, base = self.now, self.base
        p = dict(avatar.POSES.get(base, {})) if isinstance(base, str) else dict(base)
        if self.sleeping:
            return {"legs": "cross", "la": -2, "ra": -2, "eyes": "closed"}, 0.0, 0.0
        a = self.act
        k = min(1.0, (t - self.act_t) / max(0.01, self.act_dur)) if a else 0
        dy, rot = 0.0, 0.0
        if a in ("cheer", "hop"):
            p = dict(avatar.POSES["happy"]) if a == "cheer" else p
            dy = -abs(math.sin(math.pi * k * (2 if a == "cheer" else 1))) * (8 if a == "cheer" else 5)
        elif a == "facepalm":
            p = {"eyes": "closed", "mouth": "flat", "la": 3, "ra": -2}
        elif a == "shake":
            p = {"eyes": "worried", "mouth": "flat", "la": -2, "ra": -2}
            rot = math.sin(t * 16) * 3 * (1 - k)
        elif a == "wince":
            p = dict(avatar.POSES["scared"])
            rot = math.sin(t * 30) * 3 * (1 - k)
        elif a == "angry":
            p = {"eyes": "angry", "mouth": "flat", "la": 2, "ra": 2}
            rot = math.sin(t * 40) * 1.5
        elif a == "yawn":
            p = {"eyes": "closed", "mouth": "open", "la": 4, "ra": 4}
        elif a == "wake":
            p = dict(avatar.POSES["scared"])
            dy = -math.sin(math.pi * k) * 6
        elif a == "hide":
            p = {"eyes": "closed", "mouth": "o", "la": 5, "ra": 5}       # paws over his eyes
        if self.look and "look" not in p:
            p["look"] = self.look
        return p, dy, rot

    def draw(self, surf, piece_img=None):
        p, dy, rot = self.pose()
        img, (ax, ay) = avatar.frame(self.outfit, p, self.S, flip=self.face < 0)
        sh = pygame.Surface((30, 6), pygame.SRCALPHA)
        pygame.draw.ellipse(sh, (0, 0, 0, 50), sh.get_rect())
        surf.blit(sh, (self.x - 15, self.y - 3))
        x, y = self.x, self.y + dy
        if rot:
            big = pygame.transform.rotate(img, rot)
            surf.blit(big, big.get_rect(midbottom=(x - ax + img.get_width() / 2, y - ay + img.get_height())))
        else:
            surf.blit(img, (x - ax, y - ay))
