"""tasks.py - the Team's mini-games (a popup panel each, played with the mouse) and the sabotage fix panels.

Every panel: event(ev) -> bool, update(dt), draw(surf). It sets self.done when finished (the client then tells the
Server and closes it after a short "done" flash). Bugs can open them too (fake tasks): nothing is sent.
"""
import math
import random

import pygame

from games import avatar, ui
from games.common import H, W

from .art import OUT, dot, ell, mix, sh

PW, PH = 720, 470
INK = (24, 26, 34)


def _ease(t):
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


class Panel:
    title = "Task"
    hint = ""

    def __init__(self, client, task=None, seed=None):
        self.c = client
        self.task = task
        self.rng = random.Random(seed)
        self.rect = pygame.Rect((W - PW) // 2, (H - PH) // 2 + 6, PW, PH)
        self.body = pygame.Rect(self.rect.x + 20, self.rect.y + 64, PW - 40, PH - 84)
        self.t = 0.0
        self.done = False
        self.done_t = 0.0
        self.msg = ""
        self.msg_t = 0.0
        self.msg_col = ui.FG
        self.mouse = (0, 0)
        self.held = False
        self.setup()

    # ---- hooks
    def setup(self):
        pass

    def on_down(self, pos):
        pass

    def on_up(self, pos):
        pass

    def on_move(self, pos):
        pass

    def step(self, dt):
        pass

    def paint(self, s, b):
        pass

    # ---- plumbing
    def sound(self, name, **kw):
        a = getattr(self.c, "audio", None)
        if a:
            a.play(name, **kw)

    def say(self, text, colour=ui.FG, secs=1.6):
        self.msg, self.msg_col, self.msg_t = text, colour, secs

    def finish(self):
        if not self.done:
            self.done = True
            self.done_t = 0.0
            self.sound("task_complete")

    def fail(self, text):
        self.say(text, ui.BAD)
        self.sound("task_fail")

    def event(self, ev):
        if self.done:
            return ev.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEMOTION)
        if ev.type == pygame.MOUSEMOTION:
            self.mouse = ev.pos
            self.on_move(ev.pos)
            return True
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            self.mouse = ev.pos
            if not self.rect.collidepoint(ev.pos):
                return False
            self.held = True
            self.on_down(ev.pos)
            return True
        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
            self.mouse = ev.pos
            was = self.held
            self.held = False
            if was:
                self.on_up(ev.pos)
            return True
        return False

    def update(self, dt):
        self.t += dt
        if self.msg_t > 0:
            self.msg_t -= dt
        if self.done:
            self.done_t += dt
        else:
            self.step(dt)

    def draw(self, surf):
        k = _ease(self.t / 0.22)
        ui.shade(surf, int(120 * k))
        r = self.rect.move(0, int((1 - k) * 40))
        body = self.body.move(0, int((1 - k) * 40))
        sh_ = pygame.Rect(r.x + 6, r.y + 8, r.w, r.h)
        pygame.draw.rect(surf, (6, 7, 10), sh_, border_radius=18)
        pygame.draw.rect(surf, (40, 44, 58), r, border_radius=18)
        pygame.draw.rect(surf, (64, 70, 90), r, 3, border_radius=18)
        pygame.draw.rect(surf, (30, 33, 44), body, border_radius=12)
        ui.text(surf, self.title, (r.x + 24, r.y + 18), 26, ui.FG, bold=True)
        if self.hint:
            ui.text(surf, self.hint, (r.right - 70, r.y + 24), 16, ui.MUTED, anchor="topright")
        # close cross
        cx, cy = r.right - 34, r.y + 32
        pygame.draw.circle(surf, (64, 70, 90), (cx, cy), 15)
        pygame.draw.line(surf, ui.FG, (cx - 6, cy - 6), (cx + 6, cy + 6), 3)
        pygame.draw.line(surf, ui.FG, (cx - 6, cy + 6), (cx + 6, cy - 6), 3)
        clip = surf.get_clip()
        surf.set_clip(body)
        self.paint(surf, body)
        surf.set_clip(clip)
        if self.msg_t > 0 and self.msg:
            a = min(1.0, self.msg_t * 3)
            f = ui.font(22, True)
            w = f.size(self.msg)[0] + 40
            box = pygame.Rect(body.centerx - w // 2, body.bottom - 56, w, 40)
            pygame.draw.rect(surf, (20, 22, 30), box, border_radius=10)
            ui.text(surf, self.msg, box.center, 22, self.msg_col, bold=True, anchor="center", alpha=int(255 * a))
        if self.done:
            k2 = _ease(self.done_t / 0.3)
            ov = pygame.Surface(body.size, pygame.SRCALPHA)
            ov.fill((40, 160, 90, int(150 * k2)))
            surf.blit(ov, body.topleft)
            ui.text(surf, "DONE!", body.center, int(40 + 30 * k2), (255, 255, 255), bold=True, anchor="center",
                    shadow=True)

    def close_hit(self, pos):
        cx, cy = self.rect.right - 34, self.rect.y + 32
        return (pos[0] - cx) ** 2 + (pos[1] - cy) ** 2 < 18 ** 2


def big_button(s, rect, label, colour, pressed=False, enabled=True):
    rect = pygame.Rect(rect)
    c = colour if enabled else (70, 74, 86)
    if not pressed:
        pygame.draw.rect(s, sh(c, 0.6), rect.move(0, 5), border_radius=12)
    r = rect.move(0, 4 if pressed else 0)
    pygame.draw.rect(s, c, r, border_radius=12)
    pygame.draw.rect(s, sh(c, 1.2), (r.x + 6, r.y + 4, r.w - 12, 4), border_radius=3)
    ui.text(s, label, r.center, 22, (255, 255, 255) if enabled else ui.MUTED, bold=True, anchor="center")


# ================================================================ 1. printer jam
class Printer(Panel):
    title = "Clear the printer jam"
    hint = "drag the paper out"

    def setup(self):
        b = self.body
        self.mouth = pygame.Rect(b.centerx - 170, b.y + 120, 340, 120)
        self.wads = []
        for i in range(4):
            self.wads.append({"x": self.mouth.x + 40 + i * 85 + self.rng.randint(-10, 10),
                              "y": self.mouth.y + 50 + self.rng.randint(-25, 25), "out": False,
                              "seed": self.rng.random(), "vy": 0.0})
        self.drag = None
        self.printed = -1.0

    def on_down(self, pos):
        for w in reversed(self.wads):
            if not w["out"] and math.hypot(pos[0] - w["x"], pos[1] - w["y"]) < 34:
                self.drag = (w, pos[0] - w["x"], pos[1] - w["y"])
                self.sound("task_click")
                return
        if all(w["out"] for w in self.wads) and self.printed < 0 and self.btn().collidepoint(pos):
            self.printed = 0.0
            self.sound("task_beep")

    def btn(self):
        return pygame.Rect(self.body.centerx - 110, self.body.bottom - 70, 220, 50)

    def on_move(self, pos):
        if self.drag:
            w, ox, oy = self.drag
            w["x"], w["y"] = pos[0] - ox, pos[1] - oy

    def on_up(self, pos):
        if self.drag:
            w = self.drag[0]
            self.drag = None
            if not self.mouth.inflate(20, 20).collidepoint(w["x"], w["y"]):
                w["out"] = True
                self.sound("task_click")

    def step(self, dt):
        for w in self.wads:
            if w["out"] and (not self.drag or self.drag[0] is not w):
                w["vy"] += 900 * dt
                w["y"] += w["vy"] * dt
        if self.printed >= 0:
            self.printed += dt
            if self.printed > 1.3:
                self.finish()

    def paint(self, s, b):
        body = pygame.Rect(b.centerx - 220, b.y + 40, 440, 250)
        pygame.draw.rect(s, OUT, body.inflate(8, 8), border_radius=16)
        pygame.draw.rect(s, (196, 200, 210), body, border_radius=14)
        pygame.draw.rect(s, (226, 230, 236), (body.x + 10, body.y + 8, body.w - 20, 18), border_radius=6)
        pygame.draw.rect(s, (40, 44, 54), self.mouth, border_radius=8)
        for i in range(5):
            pygame.draw.rect(s, (70, 74, 86), (self.mouth.x + 10, self.mouth.y + 12 + i * 22, self.mouth.w - 20, 8),
                             border_radius=4)
        pygame.draw.rect(s, (90, 220, 110) if all(w["out"] for w in self.wads) else (230, 70, 60),
                         (body.right - 50, body.y + 40, 18, 18), border_radius=9)
        tray = pygame.Rect(body.x + 60, body.bottom - 6, body.w - 120, 40)
        pygame.draw.rect(s, (150, 156, 168), tray, border_radius=6)
        if self.printed >= 0:
            k = _ease(self.printed / 0.9)
            page = pygame.Rect(tray.x + 30, tray.y - 10 + int(k * 60) - 60, tray.w - 60, 80)
            pygame.draw.rect(s, (250, 250, 246), page)
            ui.text(s, "TEST PAGE  OK", page.center, 20, (40, 140, 80), bold=True, anchor="center")
        for w in self.wads:
            self._wad(s, w)
        if all(w["out"] for w in self.wads) and self.printed < 0:
            big_button(s, self.btn(), "Print test page", (60, 170, 100))

    def _wad(self, s, w):
        rng = random.Random(w["seed"])
        x, y = int(w["x"]), int(w["y"])
        pts = []
        for i in range(10):
            a = i / 10 * 6.283
            r = rng.uniform(20, 30)
            pts.append((x + math.cos(a) * r, y + math.sin(a) * r * 0.8))
        pygame.draw.polygon(s, (150, 150, 150), [(px_ + 2, py_ + 3) for px_, py_ in pts])
        pygame.draw.polygon(s, (246, 246, 240), pts)
        for i in range(4):
            a = rng.uniform(0, 6.28)
            pygame.draw.line(s, (196, 196, 190), (x, y), (x + math.cos(a) * 18, y + math.sin(a) * 14), 2)


# ================================================================ 2. coffee
class Coffee(Panel):
    title = "Refill the coffee machine"
    hint = "hold POUR, stop at the line"

    def setup(self):
        self.level = 0.0
        self.target = self.rng.uniform(0.62, 0.8)
        self.band = 0.07
        self.pour = False
        self.drip = 0.0
        self.spill = 0.0

    def lever(self):
        return pygame.Rect(self.body.x + 70, self.body.y + 150, 170, 90)

    def on_down(self, pos):
        if self.spill <= 0 and self.lever().collidepoint(pos):
            self.pour = True

    def on_up(self, pos):
        if self.pour:
            self.pour = False
            self.drip = 0.18

    def step(self, dt):
        if self.spill > 0:
            self.spill -= dt
            if self.spill <= 0:
                self.level = 0.0
            return
        if self.pour:
            self.level += dt * (0.22 + self.level * 0.25)
            self.c.audio and self.c.audio.loop("bug:pour", "task_pour")
        elif self.drip > 0:
            self.drip -= dt
            self.level += dt * 0.12
            if self.drip <= 0:
                if abs(self.level - self.target) <= self.band / 2:
                    self.finish()
                elif self.level > self.target + self.band / 2:
                    self.fail("Overflow! Mop it up...")
                    self.spill = 1.2
        if self.level > self.target + self.band / 2 + 0.08:
            self.pour = False
            self.fail("Overflow! Mop it up...")
            self.spill = 1.2

    def paint(self, s, b):
        m = pygame.Rect(b.x + 40, b.y + 20, 240, 300)
        pygame.draw.rect(s, OUT, m.inflate(8, 8), border_radius=14)
        pygame.draw.rect(s, (54, 58, 70), m, border_radius=12)
        pygame.draw.rect(s, (80, 86, 100), (m.x + 12, m.y + 12, m.w - 24, 70), border_radius=8)
        ui.text(s, "BREW-O-MATIC", (m.centerx, m.y + 46), 22, (240, 200, 120), bold=True, anchor="center")
        lv = self.lever()
        big_button(s, lv, "POUR", (190, 90, 50), pressed=self.pour, enabled=self.spill <= 0)
        nozzle = (m.right + 10, b.y + 70)
        pygame.draw.rect(s, (40, 40, 46), (m.right - 6, nozzle[1] - 10, 60, 20))
        jug = pygame.Rect(b.x + 360, b.y + 120, 220, 220)
        if self.pour and self.spill <= 0:
            pygame.draw.rect(s, (110, 64, 36), (m.right + 34, nozzle[1] + 10, 10, jug.y - nozzle[1] + 10))
        pygame.draw.rect(s, OUT, jug.inflate(10, 10), border_radius=18)
        pygame.draw.rect(s, (200, 220, 232), jug, border_radius=16)
        fill_h = int(jug.h * min(1.0, self.level))
        if fill_h > 0:
            fr = pygame.Rect(jug.x + 6, jug.bottom - fill_h, jug.w - 12, fill_h - 6)
            pygame.draw.rect(s, (110, 64, 36), fr, border_radius=10)
            pygame.draw.rect(s, (200, 150, 100), (fr.x, fr.y, fr.w, 6), border_radius=3)
        ty = jug.bottom - int(jug.h * self.target)
        band = int(jug.h * self.band)
        z = pygame.Surface((jug.w + 40, band), pygame.SRCALPHA)
        z.fill((90, 220, 110, 70))
        s.blit(z, (jug.x - 20, ty - band // 2))
        pygame.draw.line(s, (90, 220, 110), (jug.x - 24, ty), (jug.right + 24, ty), 3)
        ui.text(s, "fill line", (jug.right + 28, ty), 16, (90, 220, 110), anchor="midleft")
        pygame.draw.rect(s, (230, 240, 250), (jug.x + 14, jug.y + 14, 10, jug.h - 40), border_radius=5)
        if self.spill > 0:
            for i in range(8):
                pygame.draw.circle(s, (110, 64, 36), (jug.x + 20 + i * 26, jug.bottom + 16 + (i % 3) * 4), 9)


# ================================================================ 3. ID swipe
class Swipe(Panel):
    title = "Swipe your ID card"
    hint = "drag the card through the reader, steadily"

    def setup(self):
        b = self.body
        self.slot = pygame.Rect(b.x + 60, b.y + 190, b.w - 120, 70)
        self.card = [b.x + 70.0, b.y + 60.0]
        self.home = tuple(self.card)
        self.drag = None
        self.t0 = None
        self.screen = "PLEASE SWIPE CARD"
        self.scol = (120, 220, 255)

    def card_rect(self):
        return pygame.Rect(int(self.card[0]), int(self.card[1]), 200, 120)

    def on_down(self, pos):
        if self.card_rect().collidepoint(pos):
            self.drag = (pos[0] - self.card[0], pos[1] - self.card[1])
            self.t0 = None
            self.sound("task_click")

    def on_move(self, pos):
        if not self.drag:
            return
        nx, ny = pos[0] - self.drag[0], pos[1] - self.drag[1]
        in_slot = abs(ny + 60 - self.slot.centery) < 50
        if in_slot:
            ny = self.slot.centery - 60
        self.card = [nx, ny]
        r = self.card_rect()
        if in_slot and self.t0 is None and r.right > self.slot.x + 60:
            self.t0 = self.t
            self.sound("task_swipe")
        if self.t0 is not None and r.x > self.slot.right - 220:
            dt = self.t - self.t0
            self.drag = None
            self.t0 = None
            if dt < 0.35:
                self.screen, self.scol = "TOO FAST. TRY AGAIN.", (255, 120, 110)
                self.sound("task_fail")
            elif dt > 1.1:
                self.screen, self.scol = "TOO SLOW. TRY AGAIN.", (255, 120, 110)
                self.sound("task_fail")
            else:
                self.screen, self.scol = "ACCEPTED. THANK YOU.", (110, 240, 140)
                self.finish()
                return
            self.card = list(self.home)

    def on_up(self, pos):
        if self.drag:
            self.drag = None
            self.t0 = None
            if not self.done:
                self.card = list(self.home)

    def paint(self, s, b):
        scr = pygame.Rect(b.right - 330, b.y + 40, 280, 70)
        pygame.draw.rect(s, OUT, scr.inflate(10, 10), border_radius=10)
        pygame.draw.rect(s, (16, 30, 26), scr, border_radius=8)
        ui.text(s, self.screen, scr.center, 20, self.scol, bold=True, anchor="center")
        pygame.draw.rect(s, (70, 74, 88), self.slot.inflate(30, 40), border_radius=14)
        pygame.draw.rect(s, (24, 26, 32), self.slot, border_radius=10)
        pygame.draw.rect(s, (14, 14, 18), (self.slot.x, self.slot.centery - 4, self.slot.w, 8))
        r = self.card_rect()
        pygame.draw.rect(s, (0, 0, 0), r.move(4, 6), border_radius=10)
        pygame.draw.rect(s, (236, 238, 244), r, border_radius=10)
        pygame.draw.rect(s, (217, 119, 87), (r.x, r.y, r.w, 28), border_top_left_radius=10,
                         border_top_right_radius=10)
        ui.text(s, "CLAWD CORP", (r.x + 12, r.y + 5), 16, (255, 255, 255), bold=True)
        me = self.c.players.get(self.c.me, {}) if hasattr(self.c, "players") else {}
        photo = pygame.Rect(r.x + 10, r.y + 36, 58, 58)
        pygame.draw.rect(s, (196, 214, 236), photo, border_radius=6)
        img, (ax, ay) = avatar.frame(me.get("outfit", {}), "happy", 3)
        clip = s.get_clip()
        s.set_clip(photo)
        s.blit(img, (photo.centerx - ax, photo.bottom + 2 - ay))
        s.set_clip(clip)
        pygame.draw.rect(s, (150, 160, 180), photo, 2, border_radius=6)
        ui.text(s, me.get("name", "Crab")[:12], (r.x + 76, r.y + 46), 18, INK, bold=True)
        ui.text(s, "Developer", (r.x + 76, r.y + 70), 15, (110, 116, 130))
        pygame.draw.rect(s, (30, 30, 36), (r.x, r.bottom - 22, r.w, 10))


# ================================================================ 4. cables
CABLE_COLS = [(230, 70, 60), (70, 140, 240), (240, 200, 60), (80, 200, 110)]


class Cables(Panel):
    title = "Reconnect network cables"
    hint = "drag each cable to its colour"

    def setup(self):
        self.right = list(range(4))
        self.rng.shuffle(self.right)
        self.linked = {}
        self.drag = None

    def left_pt(self, i):
        return (self.body.x + 80, self.body.y + 60 + i * 80)

    def right_pt(self, j):
        return (self.body.right - 80, self.body.y + 60 + j * 80)

    def on_down(self, pos):
        for i in range(4):
            if i not in self.linked and math.hypot(pos[0] - self.left_pt(i)[0], pos[1] - self.left_pt(i)[1]) < 34:
                self.drag = i
                self.sound("task_click")

    def on_up(self, pos):
        if self.drag is None:
            return
        i = self.drag
        self.drag = None
        for j in range(4):
            p = self.right_pt(j)
            if math.hypot(pos[0] - p[0], pos[1] - p[1]) < 40:
                if self.right[j] == i:
                    self.linked[i] = j
                    self.sound("task_beep")
                    if len(self.linked) == 4:
                        self.finish()
                else:
                    self.fail("Wrong port")
                return

    def paint(self, s, b):
        for side in (b.x + 20, b.right - 120):
            pygame.draw.rect(s, (60, 64, 78), (side, b.y + 20, 100, 320), border_radius=10)
        for i in range(4):
            p = self.left_pt(i)
            pygame.draw.rect(s, OUT, (p[0] - 50, p[1] - 14, 50, 28), border_radius=6)
            pygame.draw.rect(s, CABLE_COLS[i], (p[0] - 48, p[1] - 12, 46, 24), border_radius=5)
            pygame.draw.circle(s, (220, 224, 232), p, 12)
            pygame.draw.circle(s, CABLE_COLS[i], p, 8)
        for j in range(4):
            p = self.right_pt(j)
            c = CABLE_COLS[self.right[j]]
            pygame.draw.rect(s, OUT, (p[0], p[1] - 14, 50, 28), border_radius=6)
            pygame.draw.rect(s, c, (p[0] + 2, p[1] - 12, 46, 24), border_radius=5)
            pygame.draw.circle(s, (24, 26, 32), p, 13)
            lit = any(v == j for v in self.linked.values())
            pygame.draw.circle(s, (120, 255, 150) if lit else (60, 64, 74), (p[0] + 25, p[1] - 22), 5)
        for i, j in self.linked.items():
            self._wire(s, self.left_pt(i), self.right_pt(j), CABLE_COLS[i])
        if self.drag is not None:
            self._wire(s, self.left_pt(self.drag), self.mouse, CABLE_COLS[self.drag])

    def _wire(self, s, a, b, c):
        pts = []
        for k in range(17):
            t = k / 16
            x = a[0] + (b[0] - a[0]) * t
            y = a[1] + (b[1] - a[1]) * t + math.sin(t * math.pi) * 26
            pts.append((x, y))
        pygame.draw.lines(s, OUT, False, pts, 14)
        pygame.draw.lines(s, c, False, pts, 10)
        pygame.draw.lines(s, sh(c, 1.3), False, [(x, y - 3) for x, y in pts], 2)
        pygame.draw.circle(s, c, (int(b[0]), int(b[1])), 9)


# ================================================================ 5. plants
class Plants(Panel):
    title = "Water the plants"
    hint = "hold the can over each pot"

    def setup(self):
        self.water = [0.0, 0.0, 0.0]
        self.drops = []

    def pot(self, i):
        b = self.body
        return pygame.Rect(b.x + 70 + i * 200, b.bottom - 150, 140, 110)

    def step(self, dt):
        if self.held:
            for i in range(3):
                p = self.pot(i)
                if p.x - 20 < self.mouse[0] < p.right + 20 and self.mouse[1] < p.y + 10:
                    if self.water[i] < 1:
                        self.water[i] = min(1.0, self.water[i] + dt * 0.55)
                        if self.water[i] >= 1:
                            self.sound("task_beep")
            if self.rng.random() < 0.7:
                self.drops.append([self.mouse[0] - 52 + self.rng.uniform(-6, 6), self.mouse[1] + 18, 0.0])
            self.c.audio and self.c.audio.loop("bug:pour", "task_pour", volume=0.6)
        for d in self.drops:
            d[2] += dt * 900
            d[1] += d[2] * dt
        self.drops = [d for d in self.drops if d[1] < self.body.bottom]
        if all(w >= 1 for w in self.water):
            self.finish()

    def paint(self, s, b):
        for i in range(3):
            p = self.pot(i)
            w = self.water[i]
            stem = mix((150, 120, 60), (60, 160, 70), w)
            droop = (1 - w) * 30
            for k in range(-2, 3):
                tip = (p.centerx + k * 22, p.y - 70 + abs(k) * 10 + droop * (1 if k else 0.4))
                pygame.draw.line(s, stem, (p.centerx, p.y), tip, 5)
                pygame.draw.ellipse(s, mix((170, 140, 60), (80, 190, 90), w), (tip[0] - 12, tip[1] - 7, 24, 14))
            if w >= 1:
                pygame.draw.circle(s, (255, 120, 160), (p.centerx, p.y - 74), 9)
                pygame.draw.circle(s, (255, 220, 90), (p.centerx, p.y - 74), 4)
            pygame.draw.polygon(s, OUT, [(p.x - 4, p.y - 4), (p.right + 4, p.y - 4), (p.right - 16, p.bottom + 4),
                                         (p.x + 16, p.bottom + 4)])
            pygame.draw.polygon(s, (186, 96, 60), [(p.x, p.y), (p.right, p.y), (p.right - 18, p.bottom),
                                                   (p.x + 18, p.bottom)])
            pygame.draw.rect(s, (214, 126, 86), (p.x, p.y, p.w, 12))
            bar = pygame.Rect(p.x + 20, p.bottom - 34, p.w - 40, 12)
            pygame.draw.rect(s, (60, 40, 30), bar, border_radius=6)
            pygame.draw.rect(s, (90, 170, 240), (bar.x, bar.y, int(bar.w * w), bar.h), border_radius=6)
        for d in self.drops:
            pygame.draw.circle(s, (120, 190, 255), (int(d[0]), int(d[1])), 4)
        mx, my = self.mouse
        if b.collidepoint(self.mouse):
            can = pygame.Rect(mx - 20, my - 30, 70, 50)
            pygame.draw.rect(s, OUT, can.inflate(6, 6), border_radius=10)
            pygame.draw.rect(s, (90, 150, 210), can, border_radius=10)
            pygame.draw.line(s, (90, 150, 210), (mx - 20, my - 10), (mx - 52, my + 14), 8)
            pygame.draw.arc(s, (70, 120, 180), (mx - 6, my - 52, 50, 40), 0, 3.14, 6)


# ================================================================ 6. shredder
class Shredder(Panel):
    title = "Empty the shredder"
    hint = "pull the stuck strips, then drag the bin to the bag"

    def setup(self):
        b = self.body
        self.strips = [{"x": b.x + 130 + i * 60, "out": 0.0} for i in range(3)]
        self.bin = [float(b.x + 90), float(b.y + 170)]
        self.home = tuple(self.bin)
        self.drag = None
        self.dumped = -1.0

    def bag(self):
        return pygame.Rect(self.body.right - 220, self.body.y + 150, 170, 190)

    def on_down(self, pos):
        for st in self.strips:
            if st["out"] < 1 and abs(pos[0] - st["x"]) < 18 and self.body.y + 70 < pos[1] < self.body.y + 140:
                st["out"] = 0.01
                self.sound("task_click")
                return
        if all(st["out"] >= 1 for st in self.strips) and self.dumped < 0:
            r = pygame.Rect(int(self.bin[0]), int(self.bin[1]), 200, 150)
            if r.collidepoint(pos):
                self.drag = (pos[0] - self.bin[0], pos[1] - self.bin[1])

    def on_move(self, pos):
        if self.drag:
            self.bin = [pos[0] - self.drag[0], pos[1] - self.drag[1]]

    def on_up(self, pos):
        if self.drag:
            self.drag = None
            r = pygame.Rect(int(self.bin[0]), int(self.bin[1]), 200, 150)
            if r.colliderect(self.bag().inflate(-40, -40)):
                self.dumped = 0.0
                self.sound("task_pour")
            else:
                self.bin = list(self.home)

    def step(self, dt):
        for st in self.strips:
            if 0 < st["out"] < 1:
                st["out"] = min(1.0, st["out"] + dt * 4)
        if self.dumped >= 0:
            self.dumped += dt
            if self.dumped > 0.9:
                self.finish()

    def paint(self, s, b):
        sh_r = pygame.Rect(b.x + 60, b.y + 20, 260, 140)
        pygame.draw.rect(s, OUT, sh_r.inflate(8, 8), border_radius=12)
        pygame.draw.rect(s, (64, 68, 80), sh_r, border_radius=10)
        pygame.draw.rect(s, (20, 20, 24), (sh_r.x + 30, b.y + 66, sh_r.w - 60, 10))
        for st in self.strips:
            if st["out"] >= 1:
                continue
            y = b.y + 70 - int(st["out"] * 60)
            pygame.draw.rect(s, (246, 246, 240), (st["x"] - 8, y, 16, 64))
            for k in range(3):
                pygame.draw.line(s, (180, 180, 186), (st["x"] - 6, y + 12 + k * 16), (st["x"] + 6, y + 14 + k * 16), 2)
        bag = self.bag()
        pygame.draw.rect(s, OUT, bag.inflate(8, 8), border_radius=24)
        pygame.draw.rect(s, (60, 130, 90), bag, border_radius=22)
        ui.text(s, "RECYCLE", (bag.centerx, bag.y + 30), 20, (220, 250, 230), bold=True, anchor="center")
        pygame.draw.polygon(s, (220, 250, 230), [(bag.centerx - 20, bag.centery + 20), (bag.centerx + 20, bag.centery + 20),
                                                 (bag.centerx, bag.centery - 14)], 4)
        if self.dumped < 0:
            r = pygame.Rect(int(self.bin[0]), int(self.bin[1]), 200, 150)
            pygame.draw.rect(s, OUT, r.inflate(8, 8), border_radius=10)
            pygame.draw.rect(s, (90, 96, 110), r, border_radius=8)
            rng = random.Random(4)
            for k in range(46):
                x, y = r.x + rng.randrange(10, r.w - 14), r.y + rng.randrange(8, r.h - 20)
                pygame.draw.line(s, (240, 240, 234), (x, y), (x + rng.randrange(-6, 7), y + 14), 3)
            if all(st["out"] >= 1 for st in self.strips) and not self.drag:
                ui.text(s, "drag me", (r.centerx, r.bottom + 12), 16, ui.GOLD, anchor="midtop")
        else:
            k = _ease(self.dumped / 0.6)
            for i in range(20):
                x = bag.x + 30 + (i * 37) % (bag.w - 60)
                y = bag.y - 60 + int(k * 120) + (i * 13) % 40
                pygame.draw.line(s, (240, 240, 234), (x, y), (x + 4, y + 12), 3)


# ================================================================ 7. laptop update
class Laptop(Panel):
    title = "Update the laptop"
    hint = "stay close until it finishes"
    STEPS = ["Downloading update...", "Verifying crab signatures...", "Installing claw drivers...",
             "Optimising snacks...", "Rebooting..."]

    def setup(self):
        self.prog = self.c.laptop_prog.get(self.task, 0.0) if hasattr(self.c, "laptop_prog") else 0.0
        self.running = self.prog > 0

    def btn(self):
        return pygame.Rect(self.body.centerx - 120, self.body.y + 230, 240, 54)

    def on_down(self, pos):
        if not self.running and self.btn().collidepoint(pos):
            self.running = True
            self.sound("task_beep")

    def step(self, dt):
        if self.running:
            self.prog = min(1.0, self.prog + dt / 8.0)
            if hasattr(self.c, "laptop_prog"):
                self.c.laptop_prog[self.task] = self.prog
            if self.prog >= 1:
                self.finish()

    def paint(self, s, b):
        scr = pygame.Rect(b.x + 80, b.y + 20, b.w - 160, 300)
        pygame.draw.rect(s, OUT, scr.inflate(20, 20), border_radius=16)
        pygame.draw.rect(s, (54, 58, 70), scr.inflate(14, 14), border_radius=14)
        for y in range(scr.y, scr.bottom):
            t = (y - scr.y) / scr.h
            s.fill(mix((30, 60, 120), (90, 50, 130), t), (scr.x, y, scr.w, 1))
        pygame.draw.polygon(s, (200, 204, 212), [(scr.x - 60, scr.bottom + 14), (scr.right + 60, scr.bottom + 14),
                                                 (scr.right + 20, scr.bottom + 50), (scr.x - 20, scr.bottom + 50)])
        ui.text(s, "ClawdOS 26.4", (scr.centerx, scr.y + 50), 34, (255, 255, 255), bold=True, anchor="center")
        if not self.running:
            ui.text(s, "A new update is available.", (scr.centerx, scr.y + 110), 20, (220, 224, 240), anchor="center")
            big_button(s, self.btn(), "Install now", (217, 119, 87))
        else:
            bar = pygame.Rect(scr.x + 50, scr.y + 140, scr.w - 100, 28)
            pygame.draw.rect(s, (20, 24, 40), bar, border_radius=14)
            pygame.draw.rect(s, (110, 220, 140), (bar.x, bar.y, int(bar.w * self.prog), bar.h), border_radius=14)
            ui.text(s, f"{int(self.prog * 100)}%", bar.center, 18, (255, 255, 255), bold=True, anchor="center")
            step = self.STEPS[min(len(self.STEPS) - 1, int(self.prog * len(self.STEPS)))]
            ui.text(s, step, (scr.centerx, bar.bottom + 30), 20, (220, 224, 240), anchor="center")
            a = self.t * 6
            for i in range(8):
                k = (i / 8) * 6.283
                c = 120 + int(120 * ((i + int(a)) % 8) / 8)
                pygame.draw.circle(s, (c, c, 255), (int(scr.centerx + math.cos(k) * 20),
                                                    int(scr.y + 250 + math.sin(k) * 20)), 4)


# ================================================================ 8. mail
DEPTS = [("DEV", (79, 139, 232)), ("HR", (242, 143, 184)), ("SALES", (94, 201, 120)), ("OPS", (242, 193, 78))]


class Mail(Panel):
    title = "Sort the mail"
    hint = "drag each letter to its department"

    def setup(self):
        b = self.body
        self.letters = []
        for i in range(5):
            d = self.rng.randrange(4)
            home = (b.x + 40 + (i % 2) * 20, b.y + 30 + i * 62)
            self.letters.append({"d": d, "x": float(home[0]), "y": float(home[1]), "home": home, "in": False})
        self.drag = None

    def slot(self, j):
        b = self.body
        return pygame.Rect(b.x + 300 + (j % 2) * 180, b.y + 30 + (j // 2) * 170, 160, 140)

    def on_down(self, pos):
        for L in reversed(self.letters):
            if not L["in"] and pygame.Rect(int(L["x"]), int(L["y"]), 150, 80).collidepoint(pos):
                self.drag = (L, pos[0] - L["x"], pos[1] - L["y"])
                self.letters.remove(L)
                self.letters.append(L)
                self.sound("task_click")
                return

    def on_move(self, pos):
        if self.drag:
            L, ox, oy = self.drag
            L["x"], L["y"] = pos[0] - ox, pos[1] - oy

    def on_up(self, pos):
        if not self.drag:
            return
        L = self.drag[0]
        self.drag = None
        for j in range(4):
            if self.slot(j).collidepoint(pos):
                if j == L["d"]:
                    L["in"] = True
                    r = self.slot(j)
                    L["x"], L["y"] = r.x + 5 + self.rng.randrange(0, 10), r.y + 50 + self.rng.randrange(0, 10)
                    self.sound("task_beep")
                    if all(x["in"] for x in self.letters):
                        self.finish()
                else:
                    self.fail("Wrong department")
                    L["x"], L["y"] = L["home"]
                return
        L["x"], L["y"] = L["home"]

    def paint(self, s, b):
        for j, (name, c) in enumerate(DEPTS):
            r = self.slot(j)
            pygame.draw.rect(s, OUT, r.inflate(8, 8), border_radius=10)
            pygame.draw.rect(s, (110, 80, 52), r, border_radius=8)
            pygame.draw.rect(s, (50, 34, 22), r.inflate(-16, -40).move(0, 14), border_radius=6)
            pygame.draw.rect(s, c, (r.x + 10, r.y + 8, r.w - 20, 26), border_radius=6)
            ui.text(s, name, (r.centerx, r.y + 21), 18, (20, 20, 24), bold=True, anchor="center")
        for L in self.letters:
            r = pygame.Rect(int(L["x"]), int(L["y"]), 150, 80)
            pygame.draw.rect(s, (0, 0, 0), r.move(3, 4), border_radius=6)
            pygame.draw.rect(s, (246, 242, 230), r, border_radius=6)
            pygame.draw.line(s, (210, 204, 190), r.topleft, (r.centerx, r.centery), 2)
            pygame.draw.line(s, (210, 204, 190), r.topright, (r.centerx, r.centery), 2)
            name, c = DEPTS[L["d"]]
            pygame.draw.rect(s, c, (r.right - 46, r.y + 8, 36, 28), border_radius=4)
            ui.text(s, name, (r.right - 28, r.y + 22), 12, (20, 20, 24), bold=True, anchor="center")
            pygame.draw.line(s, (120, 116, 110), (r.x + 14, r.bottom - 26), (r.x + 90, r.bottom - 26), 2)
            pygame.draw.line(s, (120, 116, 110), (r.x + 14, r.bottom - 16), (r.x + 70, r.bottom - 16), 2)


# ================================================================ 9. failing test
SNIPPETS = [
    (["def total(prices):", "    s = 0", "    for p in prices:", "        s = p", "    return s"], 3,
     "FAIL test_total: total([4, 6]) expected 10, got 6"),
    (["def can_vote(age):", "    if age > 18:", "        return True", "    return False"], 1,
     "FAIL test_can_vote: can_vote(18) expected True, got False"),
    (["def last(items):", "    n = len(items)", "    return items[n]"], 2,
     "FAIL test_last: IndexError: list index out of range"),
    (["def average(nums):", "    if not nums:", "        return 0", "    return sum(nums) * len(nums)"], 3,
     "FAIL test_average: average([2, 4]) expected 3, got 12"),
    (["def greet(name):", "    msg = 'Hello, ' + name", "    return mgs"], 2,
     "FAIL test_greet: NameError: name 'mgs' is not defined"),
]


class FailTest(Panel):
    title = "Fix the failing test"
    hint = "click the line with the bug"

    def setup(self):
        self.lines, self.bug, self.err = SNIPPETS[self.rng.randrange(len(SNIPPETS))]
        self.flash = {}
        self.fixed = False

    def line_rect(self, i):
        return pygame.Rect(self.body.x + 30, self.body.y + 40 + i * 40, self.body.w - 60, 36)

    def on_down(self, pos):
        if self.fixed:
            return
        for i in range(len(self.lines)):
            if self.line_rect(i).collidepoint(pos):
                if i == self.bug:
                    self.fixed = True
                    self.flash[i] = (0.0, True)
                    self.sound("task_beep")
                    self.t_fix = self.t
                else:
                    self.flash[i] = (0.0, False)
                    self.fail("That line is fine")
                return

    def step(self, dt):
        for k, (t, ok) in list(self.flash.items()):
            self.flash[k] = (t + dt, ok)
        if self.fixed and self.t - self.t_fix > 0.9:
            self.finish()

    def paint(self, s, b):
        ed = pygame.Rect(b.x + 16, b.y + 16, b.w - 32, b.h - 110)
        pygame.draw.rect(s, (22, 24, 32), ed, border_radius=10)
        for i, line in enumerate(self.lines):
            r = self.line_rect(i)
            hov = r.collidepoint(self.mouse) and not self.fixed
            fl = self.flash.get(i)
            if fl and fl[1]:
                pygame.draw.rect(s, (40, 110, 60), r, border_radius=6)
            elif fl and fl[0] < 0.5:
                pygame.draw.rect(s, (130, 40, 40), r, border_radius=6)
            elif hov:
                pygame.draw.rect(s, (44, 48, 64), r, border_radius=6)
            ui.text(s, str(i + 1), (r.x + 8, r.centery), 18, (90, 96, 116), anchor="midleft")
            shown = line
            if fl and fl[1]:
                shown = {"        s = p": "        s += p", "    if age > 18:": "    if age >= 18:",
                         "    return items[n]": "    return items[n - 1]",
                         "    return sum(nums) * len(nums)": "    return sum(nums) / len(nums)",
                         "    return mgs": "    return msg"}.get(line, line)
            self._code(s, shown, (r.x + 44, r.centery))
        out = pygame.Rect(b.x + 16, b.bottom - 84, b.w - 32, 68)
        pygame.draw.rect(s, (14, 14, 18), out, border_radius=10)
        if self.fixed:
            ui.text(s, "PASS  all tests green", (out.x + 16, out.centery), 20, (110, 240, 140), bold=True,
                    anchor="midleft")
        else:
            ui.text(s, self.err, (out.x + 16, out.centery), 18, (255, 120, 110), bold=True, anchor="midleft")

    def _code(self, s, line, pos):
        x, y = pos
        kw = {"def", "return", "for", "in", "if", "not"}
        token = ""
        for ch in line + " ":
            if ch.isalnum() or ch == "_":
                token += ch
                continue
            if token:
                c = (200, 140, 255) if token in kw else ((250, 200, 110) if token.isdigit() else (220, 224, 236))
                r = ui.text(s, token, (x, y), 20, c, anchor="midleft")
                x = r.right
                token = ""
            if ch == " ":
                x += 7
            else:
                c = (140, 220, 160) if ch in "'" else (150, 200, 255)
                r = ui.text(s, ch, (x, y), 20, c, anchor="midleft")
                x = r.right


# ================================================================ 10. whiteboard
class Whiteboard(Panel):
    title = "Wipe the whiteboard"
    hint = "drag the eraser over the scribbles"
    GX, GY = 26, 12

    def setup(self):
        b = self.body
        self.board = pygame.Rect(b.x + 30, b.y + 20, b.w - 60, b.h - 70)
        self.ink = pygame.Surface(self.board.size, pygame.SRCALPHA)
        cw, ch = self.board.w / self.GX, self.board.h / self.GY
        self.cells = set()
        for k in range(9):
            c = self.rng.choice([(220, 60, 60), (40, 90, 200), (40, 140, 80), (30, 30, 36)])
            x, y = self.rng.uniform(40, self.board.w - 80), self.rng.uniform(30, self.board.h - 40)
            pts = []
            for i in range(14):
                x += self.rng.uniform(-10, 34)
                y += self.rng.uniform(-24, 24)
                x = max(14, min(self.board.w - 14, x))
                y = max(14, min(self.board.h - 14, y))
                pts.append((x, y))
            pygame.draw.lines(self.ink, c, False, pts, 6)
            for (x, y) in pts:
                self.cells.add((int(x // cw), int(y // ch)))
        for k in range(3):
            x, y = self.rng.uniform(40, self.board.w - 160), self.rng.uniform(30, self.board.h - 90)
            pygame.draw.rect(self.ink, (40, 90, 200), (x, y, 120, 60), 5)
            for i in range(0, 120, 20):
                self.cells.add((int((x + i) // cw), int(y // ch)))
                self.cells.add((int((x + i) // cw), int((y + 60) // ch)))
        self.total = len(self.cells)

    def step(self, dt):
        if self.held and self.board.collidepoint(self.mouse):
            mx, my = self.mouse[0] - self.board.x, self.mouse[1] - self.board.y
            pygame.draw.circle(self.ink, (0, 0, 0, 0), (mx, my), 34)
            cw, ch = self.board.w / self.GX, self.board.h / self.GY
            for (cx, cy) in list(self.cells):
                if math.hypot((cx + 0.5) * cw - mx, (cy + 0.5) * ch - my) < 40:
                    self.cells.discard((cx, cy))
            if self.rng.random() < 0.08:
                self.sound("task_swipe", volume=0.4)
            if len(self.cells) <= self.total * 0.06:
                self.ink.fill((0, 0, 0, 0))
                self.finish()

    def paint(self, s, b):
        pygame.draw.rect(s, (170, 176, 188), self.board.inflate(16, 16), border_radius=8)
        pygame.draw.rect(s, (248, 250, 252), self.board)
        s.blit(self.ink, self.board.topleft)
        left = 1 - len(self.cells) / max(1, self.total)
        bar = pygame.Rect(self.board.x, self.board.bottom + 18, self.board.w, 10)
        pygame.draw.rect(s, (20, 22, 30), bar, border_radius=5)
        pygame.draw.rect(s, (110, 220, 140), (bar.x, bar.y, int(bar.w * left), bar.h), border_radius=5)
        if b.collidepoint(self.mouse):
            mx, my = self.mouse
            er = pygame.Rect(mx - 40, my - 22, 80, 44)
            pygame.draw.rect(s, OUT, er.inflate(6, 6), border_radius=8)
            pygame.draw.rect(s, (60, 70, 120), er, border_radius=8)
            pygame.draw.rect(s, (236, 236, 236), (er.x, er.bottom - 12, er.w, 12), border_radius=4)


# ================================================================ 11. reboot server
class Reboot(Panel):
    title = "Reboot the server"
    hint = "match the breakers, then hold POWER"

    def setup(self):
        self.target = [self.rng.random() < 0.5 for _ in range(4)]
        if all(self.target) or not any(self.target):
            self.target[0] = not self.target[0]
        self.sw = [self.rng.random() < 0.5 for _ in range(4)]
        if self.sw == self.target:
            self.sw[1] = not self.sw[1]
        self.hold = 0.0
        self.boot = -1.0

    def switch(self, i):
        return pygame.Rect(self.body.x + 60 + i * 100, self.body.y + 140, 70, 120)

    def power(self):
        return pygame.Rect(self.body.right - 200, self.body.y + 140, 140, 140)

    def on_down(self, pos):
        if self.boot >= 0:
            return
        for i in range(4):
            if self.switch(i).collidepoint(pos):
                self.sw[i] = not self.sw[i]
                self.sound("task_click")

    def step(self, dt):
        ok = self.sw == self.target
        if self.boot >= 0:
            self.boot += dt
            if self.boot > 1.4:
                self.finish()
            return
        p = self.power()
        if self.held and ok and (self.mouse[0] - p.centerx) ** 2 + (self.mouse[1] - p.centery) ** 2 < 70 ** 2:
            self.hold += dt
            if self.hold >= 1.5:
                self.boot = 0.0
                self.sound("task_beep")
        else:
            if self.held and not ok and p.collidepoint(self.mouse) and self.hold == 0:
                self.say("Breakers don't match yet", ui.BAD, 0.8)
            self.hold = max(0.0, self.hold - dt * 3)

    def paint(self, s, b):
        scr = pygame.Rect(b.x + 40, b.y + 20, 420, 90)
        pygame.draw.rect(s, (14, 22, 18), scr, border_radius=8)
        ui.text(s, "SET BREAKERS:", (scr.x + 16, scr.y + 14), 18, (110, 240, 140), bold=True)
        for i, on in enumerate(self.target):
            ui.text(s, "ON" if on else "OFF", (scr.x + 30 + i * 100, scr.y + 52), 24,
                    (110, 240, 140) if on == self.sw[i] else (240, 200, 90), bold=True)
        for i in range(4):
            r = self.switch(i)
            pygame.draw.rect(s, OUT, r.inflate(10, 10), border_radius=10)
            pygame.draw.rect(s, (60, 64, 78), r, border_radius=8)
            on = self.sw[i]
            k = pygame.Rect(r.x + 10, r.y + (12 if on else r.h - 62), r.w - 20, 50)
            pygame.draw.rect(s, (110, 220, 140) if on else (200, 80, 70), k, border_radius=8)
            ui.text(s, "ON" if on else "OFF", (r.centerx, r.bottom + 20), 16, ui.MUTED, anchor="center")
        p = self.power()
        ok = self.sw == self.target
        pygame.draw.circle(s, OUT, p.center, 72)
        pygame.draw.circle(s, (200, 60, 50) if ok else (80, 70, 74), p.center, 66)
        pygame.draw.circle(s, (255, 255, 255), p.center, 26, 6)
        pygame.draw.line(s, (255, 255, 255), (p.centerx, p.centery - 36), (p.centerx, p.centery - 4), 8)
        if self.hold > 0:
            pygame.draw.arc(s, (110, 240, 140), p.inflate(24, 24), math.pi / 2,
                            math.pi / 2 + 6.283 * min(1, self.hold / 1.5), 8)
        ui.text(s, "hold POWER", (p.centerx, p.bottom + 22), 16, ui.MUTED, anchor="center")
        if self.boot >= 0:
            for i in range(10):
                on = self.boot * 10 > i
                pygame.draw.rect(s, (110, 240, 140) if on else (40, 44, 54), (scr.right + 30 + (i % 5) * 34,
                                                                             scr.y + 10 + (i // 5) * 36, 26, 26),
                                 border_radius=5)


# ================================================================ 12. thermostat
class Thermostat(Panel):
    title = "Calibrate the thermostat"
    hint = "turn the dial, hold it on target"

    def setup(self):
        self.target = round(self.rng.uniform(18.0, 26.0) * 2) / 2
        self.angle = self.rng.uniform(-2.2, 2.2)
        if abs(self.temp() - self.target) < 2:
            self.angle = -self.angle if abs(self.angle) > 0.6 else 2.0
        self.steady = 0.0
        self.drag = False

    def centre(self):
        return (self.body.x + 220, self.body.y + 200)

    def temp(self):
        return 16.0 + (self.angle + 2.4) / 4.8 * 14.0

    def on_down(self, pos):
        cx, cy = self.centre()
        if math.hypot(pos[0] - cx, pos[1] - cy) < 150:
            self.drag = True
            self.sound("task_click")

    def on_up(self, pos):
        self.drag = False

    def on_move(self, pos):
        if self.drag:
            cx, cy = self.centre()
            a = math.atan2(pos[0] - cx, -(pos[1] - cy))
            self.angle = max(-2.4, min(2.4, a))

    def step(self, dt):
        if abs(self.temp() - self.target) <= 0.3:
            self.steady += dt
            if self.steady >= 1.0:
                self.finish()
        else:
            self.steady = 0.0

    def paint(self, s, b):
        cx, cy = self.centre()
        pygame.draw.circle(s, OUT, (cx, cy), 150)
        pygame.draw.circle(s, (220, 224, 230), (cx, cy), 144)
        for i in range(29):
            a = -2.4 + i / 28 * 4.8
            r0 = 120 if i % 2 else 112
            pygame.draw.line(s, (90, 96, 110), (cx + math.sin(a) * r0, cy - math.cos(a) * r0),
                             (cx + math.sin(a) * 134, cy - math.cos(a) * 134), 3 if i % 2 == 0 else 1)
        ta = (self.target - 16.0) / 14.0 * 4.8 - 2.4
        pygame.draw.arc(s, (90, 210, 120), (cx - 140, cy - 140, 280, 280), math.pi / 2 - ta - 0.06,
                        math.pi / 2 - ta + 0.06, 12)
        pygame.draw.circle(s, (70, 74, 88), (cx, cy), 90)
        pygame.draw.circle(s, (96, 100, 116), (cx, cy), 84)
        a = self.angle
        pygame.draw.line(s, (240, 90, 70), (cx, cy), (cx + math.sin(a) * 78, cy - math.cos(a) * 78), 10)
        pygame.draw.circle(s, (240, 90, 70), (cx, cy), 14)
        scr = pygame.Rect(b.x + 430, b.y + 70, 200, 200)
        pygame.draw.rect(s, (14, 22, 18), scr, border_radius=12)
        ui.text(s, "TARGET", (scr.centerx, scr.y + 24), 16, ui.MUTED, anchor="center")
        ui.text(s, f"{self.target:.1f}°C", (scr.centerx, scr.y + 56), 30, (110, 240, 140), bold=True, anchor="center")
        ui.text(s, "NOW", (scr.centerx, scr.y + 104), 16, ui.MUTED, anchor="center")
        near = abs(self.temp() - self.target) <= 0.3
        ui.text(s, f"{self.temp():.1f}°C", (scr.centerx, scr.y + 138), 30, (110, 240, 140) if near else
                (250, 200, 110), bold=True, anchor="center")
        if near:
            bar = pygame.Rect(scr.x + 20, scr.bottom - 26, int((scr.w - 40) * min(1, self.steady)), 10)
            pygame.draw.rect(s, (110, 240, 140), bar, border_radius=5)


# ================================================================ sabotage fixes
class LightsFix(Panel):
    title = "Electrical panel"
    hint = "flip every breaker back ON"

    def setup(self):
        self.sw = [self.rng.random() < 0.3 for _ in range(6)]
        if all(self.sw):
            self.sw[2] = False
        self.sent = False

    def switch(self, i):
        return pygame.Rect(self.body.x + 50 + i * 100, self.body.y + 120, 70, 150)

    def on_down(self, pos):
        for i in range(6):
            if self.switch(i).collidepoint(pos):
                self.sw[i] = not self.sw[i]
                self.sound("task_click")
                if all(self.sw) and not self.sent:
                    self.sent = True
                    self.finish()

    def paint(self, s, b):
        ui.text(s, "MAIN BREAKERS", (b.centerx, b.y + 40), 24, (250, 210, 60), bold=True, anchor="center")
        for i in range(6):
            r = self.switch(i)
            pygame.draw.rect(s, OUT, r.inflate(12, 12), border_radius=10)
            pygame.draw.rect(s, (70, 74, 88), r, border_radius=8)
            on = self.sw[i]
            k = pygame.Rect(r.x + 10, r.y + (12 if on else r.h - 72), r.w - 20, 60)
            pygame.draw.rect(s, (250, 210, 60) if on else (90, 70, 50), k, border_radius=8)
            pygame.draw.circle(s, (120, 255, 150) if on else (255, 80, 70), (r.centerx, r.bottom + 26), 9)


class MeltFix(Panel):
    title = "Cooling override"
    hint = "hold your hand on the scanner"

    def setup(self):
        self.panel = self.task
        self.on = False

    def pad(self):
        return pygame.Rect(self.body.centerx - 110, self.body.y + 60, 220, 250)

    def on_down(self, pos):
        if self.pad().collidepoint(pos):
            self.on = True
            self.c.hold_panel(self.panel, True)

    def on_up(self, pos):
        if self.on:
            self.on = False
            self.c.hold_panel(self.panel, False)

    def release(self):
        if self.on:
            self.on = False
            self.c.hold_panel(self.panel, False)

    def paint(self, s, b):
        p = self.pad()
        pygame.draw.rect(s, OUT, p.inflate(16, 16), border_radius=20)
        pygame.draw.rect(s, (30, 60, 90) if not self.on else (30, 120, 90), p, border_radius=16)
        scan = (self.t * 1.4) % 1.0
        pygame.draw.rect(s, (120, 230, 255) if not self.on else (120, 255, 170),
                         (p.x + 10, p.y + 10 + int(scan * (p.h - 20)), p.w - 20, 4))
        s.blit(_hand(self.on), (p.centerx - 90, p.centery - 104))
        held = set(getattr(self.c, "sab", {}).get("held", []))
        other = "meltB" if self.panel == "meltA" else "meltA"
        here = "Server Room" if self.panel == "meltA" else "IT Helpdesk"
        there = "IT Helpdesk" if self.panel == "meltA" else "Server Room"
        if self.on and other in held:
            txt, c = "Both panels held! Keep holding...", (110, 240, 140)
        elif self.on:
            txt, c = f"Holding... someone must hold the {there} panel too", (250, 210, 110)
        else:
            txt, c = f"{here} panel: press and hold", ui.FG
        ui.text(s, txt, (b.centerx, b.bottom - 30), 19, c, bold=True, anchor="center")


_hands = {}


def _hand(on):
    """A glowing hand outline for the scanner (palm, four fingers, thumb)."""
    if on in _hands:
        return _hands[on]
    surf = pygame.Surface((180, 210), pygame.SRCALPHA)
    line = (140, 255, 190) if on else (120, 210, 255)
    fill = (60, 170, 120) if on else (40, 100, 150)
    cx, cy = 96, 118
    shapes = [("r", pygame.Rect(cx - 46, cy - 14, 92, 92), 28)]
    for fx, h in ((-44, 66), (-21, 82), (2, 78), (25, 60)):
        shapes.append(("r", pygame.Rect(cx + fx, cy - 4 - h, 21, h + 20), 10))
    thumb = ((cx - 40, cy + 34), (cx - 78, cy - 4))
    for grow, col in ((4, line), (0, fill)):
        for _, r, rad in shapes:
            pygame.draw.rect(surf, col, r.inflate(grow * 2, grow * 2), border_radius=rad + grow)
        pygame.draw.line(surf, col, thumb[0], thumb[1], 22 + grow * 2)
        for e in thumb:
            pygame.draw.circle(surf, col, e, 11 + grow)
    for k in range(4):     # a fingerprint swirl on the palm
        pygame.draw.arc(surf, line, (cx - 30 + k * 6, cy + 4 + k * 6, 60 - k * 12, 50 - k * 12), 0.3, 2.9, 2)
    surf.set_alpha(220)
    _hands[on] = surf
    return surf


TASK_PANELS = {"printer": Printer, "coffee": Coffee, "swipe": Swipe, "cables": Cables, "plants": Plants,
               "shredder": Shredder, "laptop": Laptop, "mail": Mail, "test": FailTest, "whiteboard": Whiteboard,
               "reboot": Reboot, "thermostat": Thermostat}
