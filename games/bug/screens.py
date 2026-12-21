"""screens.py - full-screen moments: role reveal, "you were taken out", meeting intro, the meeting itself (cards,
votes, chat), the ejection out of the office window, game over; plus the Bugs' sabotage console and the map.
"""
import math
import random

import pygame

from games import avatar, ui
from games.common import H, W

from . import art
from .world import LOCKABLE, ROOM_NAMES

RED, BLUE = (226, 62, 58), (80, 140, 236)
TEAMC, BUGC = (96, 164, 255), (255, 84, 76)


def ease(t):
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def ease_in_out(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def crab(o, pose="idle", S=3, flip=False):
    return avatar.frame(o or {}, pose, S, flip)


_grey = {}


def grey(surf):
    k = id(surf)
    g = _grey.get(k)
    if g is None:
        g = pygame.transform.grayscale(surf)
        g.set_alpha(150)
        _grey[k] = g
    return g


def blit_crab(s, o, pose, S, x, y, flip=False, alpha=None, grey_=False, rot=0):
    img, (ax, ay) = crab(o, pose, S, flip)
    if grey_:
        img = grey(img)
    if rot:
        img2 = pygame.transform.rotate(img, rot)
        r = img2.get_rect(center=(x, y - img.get_height() // 2))
        if alpha is not None:
            img2.set_alpha(alpha)
        s.blit(img2, r)
        return
    if alpha is not None:
        img = img.copy()
        img.set_alpha(alpha)
    s.blit(img, (x - ax, y - ay))


def wrap(text, size, width, bold=False):
    f = ui.font(size, bold)
    words, lines, cur = text.split(" "), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if f.size(t)[0] <= width:
            cur = t
        else:
            if cur:
                lines.append(cur)
            while f.size(w)[0] > width and len(w) > 1:
                k = len(w)
                while k > 1 and f.size(w[:k])[0] > width:
                    k -= 1
                lines.append(w[:k])
                w = w[k:]
            cur = w
    if cur:
        lines.append(cur)
    return lines


def spotlight(s, cx, colour, t):
    """A soft vertical beam of light from the top (role reveal / game over)."""
    beam = art.cached(("beam", colour), lambda: _beam(colour))
    s.blit(beam, (cx - W // 2, 0))
    floor = art.cached(("beamfloor", colour), lambda: _beam_floor(colour))
    s.blit(floor, (cx - floor.get_width() // 2, 516))


def _beam(colour):
    beam = pygame.Surface((W, H), pygame.SRCALPHA)
    cx = W // 2
    for i in range(18):
        k = i / 18
        w = 120 + k * 300
        a = int(22 * (1 - k) ** 1.3)
        pygame.draw.polygon(beam, colour + (a,), [(cx - 50 - k * 50, 0), (cx + 50 + k * 50, 0),
                                                  (cx + w, H), (cx - w, H)])
    return beam


def _beam_floor(colour):
    floor = pygame.Surface((760, 140), pygame.SRCALPHA)
    for i in range(10):
        k = i / 10
        r = pygame.Rect(0, 0, int(760 * (1 - k * 0.8)), int(140 * (1 - k * 0.8)))
        r.center = (380, 70)
        pygame.draw.ellipse(floor, colour + (int(22 + 14 * k),), r)
    pygame.draw.ellipse(floor, art.mix(colour, (255, 255, 255), 0.4) + (70,), (60, 10, 640, 120), 2)
    return floor


# ================================================================ role reveal
class RoleReveal:
    DUR = 5.5

    def __init__(self, c):
        self.c = c
        self.t = 0.0
        self.played = False

    def update(self, dt):
        self.t += dt
        if self.t > 0.7 and not self.played:
            self.played = True
            self.c.audio.play("role_reveal")
        return self.t < self.DUR

    def draw(self, s):
        t = self.t
        bug = self.c.role == "bug"
        colour = BUGC if bug else TEAMC
        s.fill((6, 7, 12))
        fade_out = 1.0 - ease((t - (self.DUR - 0.5)) / 0.5)
        if t < 0.9:
            a = int(255 * min(1, t * 3) * (1 - ease((t - 0.6) / 0.3)))
            ui.text(s, "Shhh... who's the Bug?", (W // 2, H // 2), 36, (200, 200, 210), bold=True, anchor="center",
                    alpha=max(0, a))
            return
        k = ease((t - 0.9) / 0.6)
        spotlight(s, W // 2, colour, t)
        me = self.c.players.get(self.c.me, {})
        if bug:
            mates = [p for p in self.c.bugs if p != self.c.me]
            row = [self.c.me] + mates
            title, sub = "YOU ARE A BUG", "Take out the Team. Sabotage. Don't get caught."
            if mates:
                sub2 = "Fellow Bugs: " + ", ".join(self.c.name(p) for p in mates)
            else:
                sub2 = "You're the only Bug. Good luck."
        else:
            others = [p for p in self.c.order if p != self.c.me]
            row = [self.c.me] + others
            n = self.c.nbugs
            title = "YOU ARE ON THE TEAM"
            sub = f"{n} Bug{'s are' if n != 1 else ' is'} hiding among your colleagues."
            sub2 = "Finish your tasks and vote the Bugs out."
        # crabs: me big in the centre, others smaller behind
        for i, pid in enumerate(row[1:]):
            side = -1 if i % 2 == 0 else 1
            slot = i // 2 + 1
            x = W // 2 + side * (110 + slot * 96)
            y = 560 - slot * 8
            S = 5 if bug else 4
            a = int(255 * k * (0.9 if bug else 0.55))
            blit_crab(s, self.c.outfit(pid), "angry" if bug else "idle", S, x, y + int((1 - k) * 60),
                      flip=side > 0, alpha=a)
            if bug:
                ui.text(s, self.c.name(pid), (x, y + 16), 18, BUGC, bold=True, anchor="midtop", alpha=a)
        bob = math.sin(t * 3) * 4
        blit_crab(s, me.get("outfit"), "angry" if bug else "happy", 8, W // 2, 580 + int((1 - k) * 80) + bob)
        if bug:
            kn = art.knife(-35, 6)
            s.blit(kn, (W // 2 + 70, 470 + bob))
        tk = ease((t - 1.1) / 0.5)
        size = int(64 + 10 * (1 - tk))
        ui.text(s, title, (W // 2, 120 + int((1 - tk) * -30)), size, colour, bold=True, anchor="center", shadow=True,
                alpha=int(255 * tk * fade_out))
        ui.text(s, sub, (W // 2, 190), 26, (230, 230, 236), anchor="center", alpha=int(255 * ease((t - 1.6) / 0.5)))
        ui.text(s, sub2, (W // 2, 226), 22, colour if bug else ui.MUTED, anchor="center",
                alpha=int(255 * ease((t - 2.0) / 0.5)))
        if fade_out < 1:
            ui.shade(s, int(255 * (1 - fade_out)))


# ================================================================ you were taken out
class Victim:
    DUR = 3.4

    def __init__(self, c, killer):
        self.c = c
        self.killer = killer
        self.t = 0.0
        self.rng = random.Random(7)
        self.drops = []
        self.spurted = False

    def update(self, dt):
        self.t += dt
        if self.t > 0.55 and not self.spurted:
            self.spurted = True
            for _ in range(60):
                a = self.rng.uniform(-2.6, -0.2)
                v = self.rng.uniform(200, 900)
                self.drops.append([W * 0.42, H * 0.55, math.cos(a) * v - 150, math.sin(a) * v,
                                   self.rng.uniform(4, 11)])
        for d in self.drops:
            d[3] += 1400 * dt
            d[0] += d[2] * dt
            d[1] += d[3] * dt
        return self.t < self.DUR

    def draw(self, s):
        t = self.t
        flash = max(0.0, 1 - abs(t - 0.6) * 5)
        bg = (int(60 + 140 * flash), int(6 + 40 * flash), int(10 + 40 * flash))
        s.fill(bg)
        cx, cy = W // 2, int(H * 0.62)
        for i in range(24):
            a = i / 24 * 6.283 + t * 0.4
            pygame.draw.line(s, (90, 14, 20), (cx, cy - 80), (cx + math.cos(a) * 900, cy - 80 + math.sin(a) * 900), 10)
        me = self.c.players.get(self.c.me, {})
        k_in = ease(t / 0.45)
        if self.killer is not None:
            kx = int(W + 200 - (W * 0.45 + 140) * k_in)
            if t > 0.55:
                kx -= int(30 * max(0.0, 1 - (t - 0.55) * 4))
            blit_crab(s, self.c.outfit(self.killer), "angry", 9, kx, cy, flip=True)
            ang = -30 + (140 if t > 0.5 else 0) * min(1.0, max(0.0, (t - 0.45) * 6))
            kn = art.knife(180 + ang, 8)
            s.blit(kn, kn.get_rect(center=(kx - 100, cy - 90)))
        else:
            sil = pygame.Surface((200, 220), pygame.SRCALPHA)
            pygame.draw.ellipse(sil, (10, 0, 0, 220), (0, 0, 200, 220))
            s.blit(sil, (int(W - 400 * k_in), cy - 220))
        if t < 0.6:
            blit_crab(s, me.get("outfit"), "scared", 9, int(W * 0.36), cy)
        else:
            fall = ease((t - 0.6) / 0.5)
            blit_crab(s, me.get("outfit"), "dead", 9, int(W * 0.36), cy + int(fall * 30), rot=int(fall * 90))
        if 0.5 < t < 0.85:
            k = (t - 0.5) / 0.35
            pygame.draw.line(s, (255, 255, 255), (int(W * 0.2), int(H * 0.25 + k * 50)),
                             (int(W * 0.62), int(H * 0.75 - k * 50)), int(14 * (1 - k)) + 2)
        for d in self.drops:
            pygame.draw.circle(s, (190, 20, 30), (int(d[0]), int(d[1])), int(d[4]))
        if t > 1.0:
            a = int(255 * ease((t - 1.0) / 0.4))
            ui.text(s, "YOU WERE TAKEN OUT", (W // 2, 110), 70, (255, 240, 236), bold=True, anchor="center",
                    shadow=True, alpha=a)
        if t > 1.6:
            who = self.c.name(self.killer) if self.killer is not None else "a Bug"
            a = int(255 * ease((t - 1.6) / 0.4))
            ui.text(s, f"by {who}.", (W // 2, 180), 30, (255, 200, 190), bold=True, anchor="center", alpha=a)
            line = "You're a ghost now. Keep doing your tasks!" if self.c.role != "bug" else "You're a ghost now."
            ui.text(s, line, (W // 2, 222), 22, (240, 220, 220), anchor="center", alpha=a)
        if t > self.DUR - 0.4:
            ui.shade(s, int(255 * ease((t - (self.DUR - 0.4)) / 0.4)))


# ================================================================ meeting intro splash
class MeetingIntro:
    DUR = 3.3

    def __init__(self, c, why, by, body):
        self.c, self.why, self.by, self.body = c, why, by, body
        self.t = 0.0

    def update(self, dt):
        self.t += dt
        return self.t < self.DUR

    def draw(self, s):
        t = self.t
        body = self.why == "body"
        base = (40, 8, 12) if body else (36, 12, 8)
        s.fill(base)
        cx, cy = W // 2, H // 2
        for i in range(14):
            a = i / 14 * 6.283 + t * (0.8 if body else 2.2)
            col = (90, 16, 22) if body else (120, 70, 10)
            pts = [(cx, cy), (cx + math.cos(a) * 1200, cy + math.sin(a) * 1200),
                   (cx + math.cos(a + 0.2) * 1200, cy + math.sin(a + 0.2) * 1200)]
            pygame.draw.polygon(s, col, pts)
        k = ease(t / 0.35)
        sc = 1.0 + 0.4 * (1 - k)
        title = "BODY FOUND!" if body else "EMERGENCY STAND-UP!"
        ui.text(s, title, (cx, 150), int(78 * sc), (255, 236, 220), bold=True, anchor="center", shadow=True)
        if body and self.body is not None:
            pool = art.blood_pool(self.body * 13 + 1, 1.0)
            pool = pygame.transform.scale(pool, (pool.get_width() * 2, pool.get_height() * 2))
            s.blit(pool, pool.get_rect(center=(cx, cy + 90)))
            blit_crab(s, self.c.outfit(self.body), "dead", 7, cx, cy + 110, rot=90)
        else:
            # a big red button being slammed
            press = 1 if (t % 0.6) < 0.15 else 0
            pygame.draw.ellipse(s, (30, 30, 36), (cx - 130, cy + 40, 260, 90))
            pygame.draw.ellipse(s, (180, 30, 30), (cx - 100, cy + 10 + press * 12, 200, 90))
            pygame.draw.ellipse(s, (240, 70, 60), (cx - 100, cy + press * 12, 200, 80))
            pygame.draw.ellipse(s, (255, 150, 140), (cx - 60, cy + 10 + press * 12, 60, 20))
            ang = t * 7
            for i in range(2):
                a = ang + i * math.pi
                beam = [(cx, cy - 60), (cx + math.cos(a - 0.25) * 900, cy - 60 + math.sin(a - 0.25) * 900),
                        (cx + math.cos(a + 0.25) * 900, cy - 60 + math.sin(a + 0.25) * 900)]
                bs = pygame.Surface((W, H), pygame.SRCALPHA)
                pygame.draw.polygon(bs, (255, 60, 40, 50), beam)
                s.blit(bs, (0, 0))
        who = self.c.name(self.by)
        line = f"{who} reported {self.c.name(self.body)}'s body" if body else f"{who} called a meeting"
        ui.text(s, line, (cx, H - 90), 30, (255, 230, 220), bold=True, anchor="center",
                alpha=int(255 * ease((t - 0.4) / 0.4)))
        if t > self.DUR - 0.35:
            ui.shade(s, int(255 * ease((t - (self.DUR - 0.35)) / 0.35)))


# ================================================================ the meeting
class Meeting:
    CW, CHt = 382, 96

    def __init__(self, c, msg):
        self.c = c
        self.by, self.why, self.body = msg.get("by"), msg.get("why"), msg.get("body")
        self.phase = "intro"
        self.end_t = c.now + float(msg.get("t2", 3.5))
        self.voted = set()
        self.my_vote = None
        self.sel = None
        self.res = None
        self.res_t = None
        self.chat_in = ui.TextInput((836, H - 62, 420, 46), "", "Press Enter to chat", 100, on_enter=self.send,
                                    size=19)
        self.t = 0.0
        self.order = [p for p in c.order if p in c.players and p not in c.gone]
        self.hover = None

    @property
    def can_vote(self):
        return self.phase == "vote" and self.c.alive and self.my_vote is None

    def set_phase(self, ph, secs):
        self.phase = ph
        self.end_t = self.c.now + float(secs)
        if ph == "vote":
            self.c.audio.play("ui_click")

    def send(self, value):
        v = value.strip()
        if v:
            self.c.send({"t": "g.chat", "x": v[:100]})
        self.chat_in.value = ""

    def card_rect(self, i):
        col, row = i % 2, i // 2
        return pygame.Rect(24 + col * (self.CW + 16), 104 + row * (self.CHt + 12), self.CW, self.CHt)

    def skip_rect(self):
        return pygame.Rect(24, H - 60, 200, 46)

    def event(self, ev):
        c = self.c
        if self.chat_in.focus:
            if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
                self.chat_in.focus = False
                return True
            if self.chat_in.event(ev):
                return True
        if ev.type == pygame.KEYDOWN and c.ctx.controls.pressed(ev, "chat") and not self.chat_in.focus:
            self.chat_in.focus = True
            pygame.key.start_text_input()
            return True
        if ev.type == pygame.MOUSEMOTION:
            self.hover = None
            for i, pid in enumerate(self.order):
                if self.card_rect(i).collidepoint(ev.pos):
                    self.hover = pid
            return False
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            if self.chat_in.rect.collidepoint(ev.pos):
                self.chat_in.event(ev)
                pygame.key.start_text_input()
                return True
            self.chat_in.focus = False
            if not self.can_vote:
                return True
            if self.sel is not None:
                i = self.order.index(self.sel) if self.sel in self.order else -1
                r = self.card_rect(i) if i >= 0 else self.skip_rect()
                ok, no = self.confirm_rects(r)
                if ok.collidepoint(ev.pos):
                    self.cast(self.sel)
                    return True
                if no.collidepoint(ev.pos):
                    self.sel = None
                    c.audio.play("ui_click")
                    return True
            if self.skip_rect().collidepoint(ev.pos):
                self.sel = -1
                c.audio.play("ui_click")
                return True
            for i, pid in enumerate(self.order):
                if self.card_rect(i).collidepoint(ev.pos) and pid in c.alive_set():
                    self.sel = pid
                    c.audio.play("ui_click")
                    return True
            self.sel = None
            return True
        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE and self.sel is not None:
            self.sel = None
            return True
        return ev.type in (pygame.KEYDOWN, pygame.TEXTINPUT)

    def cast(self, target):
        self.my_vote = target
        self.sel = None
        self.c.send({"t": "g.vote", "v": target})
        self.c.audio.play("vote_cast")

    def confirm_rects(self, r):
        if r.h < 60:     # the skip button: confirm to its right
            return pygame.Rect(r.right + 12, r.y + 3, 40, 40), pygame.Rect(r.right + 58, r.y + 3, 40, 40)
        return (pygame.Rect(r.right - 104, r.centery - 22, 44, 44), pygame.Rect(r.right - 54, r.centery - 22, 44, 44))

    def update(self, dt):
        self.t += dt
        self.chat_in.blink += 0

    def draw(self, s, dt=0.0):
        c = self.c
        s.fill((16, 19, 28))
        for y in range(0, H, 4):
            s.fill((19, 23, 34), (0, y, W, 1))
        # header
        hdr = pygame.Rect(24, 16, 782, 76)
        pygame.draw.rect(s, (30, 34, 48), hdr, border_radius=14)
        body = self.why == "body"
        title = "Body found: who did it?" if body else "Emergency stand-up"
        ui.text(s, title, (hdr.x + 20, hdr.y + 10), 28, (255, 120, 110) if body else ui.GOLD, bold=True)
        who = c.name(self.by)
        sub = f"{who} reported {c.name(self.body)}'s body." if body else f"{who} pressed the emergency button."
        ui.text(s, sub, (hdr.x + 20, hdr.y + 46), 18, ui.MUTED)
        left = max(0.0, self.end_t - c.now)
        label = {"intro": "Get ready", "discuss": "Discuss", "vote": "Vote now", "result": "Results",
                 "eject": "Results"}.get(self.phase, "")
        pill = pygame.Rect(hdr.right - 190, hdr.y + 14, 172, 48)
        colr = (60, 150, 90) if self.phase == "vote" else (70, 76, 100)
        if self.phase == "vote" and left < 10 and int(c.now * 4) % 2:
            colr = (190, 60, 50)
        pygame.draw.rect(s, colr, pill, border_radius=24)
        ui.text(s, f"{label}  {int(math.ceil(left))}s" if self.phase in ("discuss", "vote") else label, pill.center,
                20, (255, 255, 255), bold=True, anchor="center")
        # cards
        res = self.res or {}
        by = res.get("by") or {}
        counts = res.get("counts") or {}
        alive = c.alive_set()
        for i, pid in enumerate(self.order):
            self.card(s, i, pid, pid in alive, by.get(str(pid)), counts.get(str(pid)))
        # skip
        sk = self.skip_rect()
        en = self.can_vote
        pygame.draw.rect(s, (52, 57, 74) if en else (34, 38, 50), sk, border_radius=12)
        if self.sel == -1:
            pygame.draw.rect(s, ui.ACCENT, sk, 3, border_radius=12)
        ui.text(s, "Skip vote", sk.center, 20, ui.FG if en else ui.MUTED, bold=True, anchor="center")
        if self.sel == -1:
            self.confirm(s, sk)
        if self.res:
            sv = by.get("-1") or []
            n = counts.get("-1", len(sv))
            self.voter_icons(s, sk.right + 16, sk.centery - 12, sv, n)
        # status line
        if self.phase in ("result", "eject"):
            msg = self.result_line()
        elif not c.alive:
            msg = "You're a ghost: you can't vote. Only ghosts see your chat."
        elif self.phase == "discuss":
            msg = f"Talk it over. Voting opens in {int(math.ceil(left))}s."
        elif self.phase == "vote":
            msg = "Click a player to vote, or skip." if self.my_vote is None else "Vote cast. Waiting for others..."
        else:
            msg = ""
        mx = sk.right + 24
        if self.res:
            mx += 30 * min(10, max(len(by.get("-1") or []), counts.get("-1", 0))) + 8
        clip = s.get_clip()
        s.set_clip(pygame.Rect(mx, sk.y - 10, 810 - mx, sk.h + 20))
        ui.text(s, msg, (mx, sk.centery), 18, ui.FG if self.res else ui.MUTED, bold=bool(self.res), anchor="midleft")
        s.set_clip(clip)
        self.draw_chat(s)
        if self.t < 0.3:
            ui.shade(s, int(255 * (1 - ease(self.t / 0.3))))

    def result_line(self):
        r = self.res or {}
        if r.get("ej") is None:
            return "Tie: nobody is ejected." if r.get("tie") else "Nobody is ejected."
        return f"{self.c.name(r['ej'])} is ejected."

    def confirm(self, s, r):
        ok, no = self.confirm_rects(r)
        pygame.draw.rect(s, (60, 170, 100), ok, border_radius=10)
        pygame.draw.lines(s, (255, 255, 255), False, [(ok.x + 11, ok.centery), (ok.x + 19, ok.bottom - 12),
                                                      (ok.right - 10, ok.y + 12)], 4)
        pygame.draw.rect(s, (190, 60, 50), no, border_radius=10)
        pygame.draw.line(s, (255, 255, 255), (no.x + 12, no.y + 12), (no.right - 12, no.bottom - 12), 4)
        pygame.draw.line(s, (255, 255, 255), (no.x + 12, no.bottom - 12), (no.right - 12, no.y + 12), 4)

    def voter_icons(self, s, x, y, voters, n, width=310):
        """One coin per vote: the voter's crab on a disc of their colour (grey coins when votes are anonymous)."""
        k_in = ease((self.t - self.res_t) / 0.8) if self.res_t is not None else 1.0
        total = min(10, len(voters) if voters else n)
        step = min(30, (width - 28) / max(1, total - 1))
        if voters:
            for k, v in enumerate(voters[:10]):
                if k_in < (k + 1) / 10:
                    break
                o = self.c.outfit(v)
                cx, cy = int(x + 13 + k * step), y + 12
                col = art.hexc(avatar.color(o)) if o is not None else (217, 119, 87)
                pygame.draw.circle(s, (12, 14, 20), (cx, cy + 2), 14)
                pygame.draw.circle(s, art.sh(col, 0.55), (cx, cy), 14)
                pygame.draw.circle(s, col, (cx, cy), 14, 2)
                img, (ax, ay) = crab(o, "idle", 1)
                s.blit(img, (cx - ax, cy + 9 - ay))
        else:
            for k in range(min(10, n)):
                if k_in < (k + 1) / 10:
                    break
                cx, cy = int(x + 13 + k * step), y + 12
                pygame.draw.circle(s, (12, 14, 20), (cx, cy + 2), 13)
                pygame.draw.circle(s, (150, 156, 172), (cx, cy), 13)
                pygame.draw.circle(s, (210, 214, 226), (cx, cy), 13, 2)
                ui.text(s, "?", (cx, cy), 15, (40, 44, 56), bold=True, anchor="center")

    def card(self, s, i, pid, alive, voters, count):
        c = self.c
        r = self.card_rect(i)
        hov = self.hover == pid and self.can_vote and alive
        sel = self.sel == pid
        bg = (40, 45, 60) if alive else (30, 32, 40)
        if hov:
            bg = (52, 58, 78)
        pygame.draw.rect(s, bg, r, border_radius=14)
        if sel:
            pygame.draw.rect(s, ui.ACCENT, r, 3, border_radius=14)
        is_bugmate = c.role == "bug" and pid in c.bugs
        tile = pygame.Rect(r.x + 8, r.y + 8, 92, r.h - 16)
        bc = avatar.color(c.outfit(pid)) if c.outfit(pid) is not None else "#d97757"
        tc = art.sh(art.hexc(bc), 0.42) if alive else (36, 38, 46)
        pygame.draw.rect(s, tc, tile, border_radius=10)
        img, (ax, ay) = crab(c.outfit(pid), "idle" if alive else "dead", 3)
        if not alive:
            img = grey(img)
        bob = int(math.sin(c.now * 2 + pid) * 2) if alive else 0
        s.blit(img, (tile.centerx - ax, tile.bottom - 4 - ay + bob))
        if not alive:
            pygame.draw.line(s, (220, 50, 50), (tile.x + 14, tile.y + 12), (tile.right - 14, tile.bottom - 12), 7)
            pygame.draw.line(s, (220, 50, 50), (tile.x + 14, tile.bottom - 12), (tile.right - 14, tile.y + 12), 7)
        name_col = BUGC if is_bugmate else (ui.FG if alive else ui.MUTED)
        ui.text(s, c.name(pid), (tile.right + 14, r.y + 12), 22, name_col, bold=True)
        tags = []
        if pid == c.me:
            tags.append(("YOU", (80, 120, 200)))
        if pid == self.by:
            tags.append(("CALLED IT", (200, 140, 40)))
        if not alive:
            tags.append(("EJECTED" if pid in c.ejected else "DEAD", (120, 50, 50)))
        tx = tile.right + 14
        for label, colr in tags:
            f = ui.font(13, True)
            w = f.size(label)[0] + 14
            pygame.draw.rect(s, colr, (tx, r.y + 44, w, 20), border_radius=10)
            ui.text(s, label, (tx + w // 2, r.y + 54), 13, (255, 255, 255), bold=True, anchor="center")
            tx += w + 6
        if pid in self.voted and self.res is None:
            badge = pygame.Rect(r.right - 92, r.y + 10, 80, 26)
            pygame.draw.rect(s, (60, 170, 100), badge, border_radius=13)
            ui.text(s, "VOTED", badge.center, 14, (255, 255, 255), bold=True, anchor="center")
        if self.res is not None and (voters or count):
            self.voter_icons(s, tile.right + 12, r.bottom - 32, voters or [], count or 0, r.right - 50 - tile.right)
            n = len(voters) if voters else count
            ui.text(s, str(n), (r.right - 20, r.centery), 34, ui.FG, bold=True, anchor="midright")
        if sel:
            self.confirm(s, r)
        if self.my_vote == pid and self.res is None:
            ui.text(s, "your vote", (r.right - 16, r.bottom - 14), 14, ui.GOLD, anchor="midright")

    def draw_chat(self, s):
        c = self.c
        box = pygame.Rect(824, 16, 440, H - 32)
        pygame.draw.rect(s, (26, 30, 42), box, border_radius=14)
        ui.text(s, "Chat", (box.x + 18, box.y + 12), 22, ui.FG, bold=True)
        if not c.alive:
            ui.text(s, "ghost chat", (box.right - 18, box.y + 16), 16, (170, 190, 255), anchor="topright")
        y = box.bottom - 70
        lines = []
        for pid, text, ghost in c.chat[-40:]:
            body = wrap(text, 17, box.w - 76)
            lines.append((pid, body, ghost))
        clip = s.get_clip()
        s.set_clip(pygame.Rect(box.x, box.y + 48, box.w, box.h - 120))
        for pid, body, ghost in reversed(lines):
            h = 24 + len(body) * 21
            y -= h + 6
            if y + h < box.y + 40:
                break
            img, (ax, ay) = crab(c.outfit(pid), "idle", 1)
            s.blit(img, (box.x + 14, y + 4))
            nc = BUGC if (c.role == "bug" and pid in c.bugs) else (170, 190, 255) if ghost else ui.GOLD
            ui.text(s, c.name(pid) + (" (ghost)" if ghost else ""), (box.x + 48, y + 2), 16, nc, bold=True)
            for k, ln in enumerate(body):
                ui.text(s, ln, (box.x + 48, y + 22 + k * 21), 17, ui.FG if not ghost else (200, 210, 240))
        s.set_clip(clip)
        self.chat_in.rect = pygame.Rect(box.x + 12, box.bottom - 58, box.w - 24, 46)
        self.chat_in.draw(s, 1 / 60)


# ================================================================ ejection
class Ejection:
    def __init__(self, c, res, secs):
        self.c = c
        self.res = res
        self.dur = float(secs)
        self.t = 0.0
        self.rng = random.Random(5)
        self.shards = []
        self.burst = False
        self.ej = res.get("ej")
        if self.ej is None:
            self.text = "Nobody was ejected." + (" (Tie)" if res.get("tie") else " (Skipped)")
        elif res.get("bug") is True:
            self.text = f"{c.name(self.ej)} was a Bug."
        elif res.get("bug") is False:
            self.text = f"{c.name(self.ej)} was not a Bug."
        else:
            self.text = f"{c.name(self.ej)} was ejected."
        left = res.get("left")
        self.sub = "" if left is None else (f"{left} Bug{'s' if left != 1 else ''} remain{'s' if left == 1 else ''}."
                                            if left else "No Bugs remain.")

    def update(self, dt):
        self.t += dt
        if self.ej is not None and self.t > 0.6 and not self.burst:
            self.burst = True
            self.c.audio.play("ejected")
            for _ in range(40):
                a = self.rng.uniform(-1.2, 1.0)
                v = self.rng.uniform(200, 700)
                self.shards.append([330, 330 + self.rng.uniform(-60, 60), math.cos(a) * v, math.sin(a) * v - 200,
                                    self.rng.uniform(0, 6.28), self.rng.choice([(180, 220, 255), (230, 245, 255),
                                                                               (140, 190, 240)])])
        for sd in self.shards:
            sd[3] += 900 * dt
            sd[0] += sd[2] * dt
            sd[1] += sd[3] * dt
            sd[4] += dt * 8
        return self.t < self.dur

    def draw(self, s):
        t = self.t
        bg = art.city(W + 200, H, 3)
        s.blit(bg, (-int(t * 12), 0))
        # the office tower on the left, with our window
        tower = pygame.Rect(0, 0, 330, H)
        pygame.draw.rect(s, (24, 26, 40), tower)
        for wy in range(30, H, 70):
            for wx in range(20, 300, 80):
                lit = (wx * 7 + wy) % 3 != 0
                pygame.draw.rect(s, (60, 64, 90) if not lit else (230, 200, 120), (wx, wy, 56, 46))
        win = pygame.Rect(240, 270, 90, 130)
        pygame.draw.rect(s, (255, 230, 160), win)
        pygame.draw.rect(s, (60, 64, 80), win, 6)
        if self.ej is None or t < 0.6:
            pygame.draw.rect(s, (170, 210, 240), win.inflate(-12, -12))
            pygame.draw.line(s, (230, 245, 255), (win.x + 16, win.y + 30), (win.x + 40, win.y + 10), 3)
        else:
            for k in range(5):
                a = k * 1.2
                pygame.draw.line(s, (200, 230, 255), win.center, (win.centerx + math.cos(a) * 60,
                                                                  win.centery + math.sin(a) * 70), 2)
        if self.ej is not None and t > 0.5:
            k = (t - 0.5) / max(0.5, self.dur - 1.6)
            x = 300 + k * 1000
            y = 330 - 260 * k + 900 * k * k
            S = max(1, int(round(5 - 3 * k)))
            img, (ax, ay) = crab(self.c.outfit(self.ej), "scared", S)
            rot = pygame.transform.rotate(img, -t * 420)
            s.blit(rot, rot.get_rect(center=(int(x), int(y))))
        for sd in self.shards:
            pts = [(sd[0] + math.cos(sd[4] + a) * 7, sd[1] + math.sin(sd[4] + a) * 5) for a in (0, 2.1, 4.2)]
            pygame.draw.polygon(s, sd[5], pts)
        # the verdict, typed out
        if t > 1.2:
            n = int((t - 1.2) * 22)
            shown = self.text[:n]
            ui.text(s, shown, (W // 2 + 120, H // 2 - 20), 44, (255, 255, 255), bold=True, anchor="center",
                    shadow=True)
        if self.sub and t > 1.2 + len(self.text) / 22 + 0.4:
            a = int(255 * ease((t - 1.6 - len(self.text) / 22) / 0.5))
            ui.text(s, self.sub, (W // 2 + 120, H // 2 + 36), 26, (220, 220, 236), anchor="center", alpha=a)
        if t < 0.3:
            ui.shade(s, int(255 * (1 - t / 0.3)))
        if t > self.dur - 0.4:
            ui.shade(s, int(255 * ease((t - (self.dur - 0.4)) / 0.4)))


# ================================================================ game over
class GameOver:
    def __init__(self, c, msg):
        self.c = c
        self.win = msg.get("win")
        self.why = msg.get("why")
        self.bugs = msg.get("bugs", [])
        self.mvp = msg.get("mvp")
        self.stats = msg.get("stats", {})
        self.t = 0.0
        mine = (c.role == "bug") == (self.win == "bugs")
        self.victory = mine
        self.rng = random.Random(3)
        self.conf = [[self.rng.uniform(0, W), self.rng.uniform(-H, 0), self.rng.uniform(-40, 40),
                      self.rng.uniform(120, 260), self.rng.choice([(242, 193, 78), (217, 119, 87), (94, 201, 120),
                                                                   (79, 139, 232), (240, 240, 240)]),
                      self.rng.uniform(0, 6)] for _ in range(120)] if mine else []
        c.audio.play("bug_win" if self.win == "bugs" else "crew_win")

    def update(self, dt):
        self.t += dt
        for p in self.conf:
            p[0] += p[2] * dt
            p[1] += p[3] * dt
            p[5] += dt * 5
            if p[1] > H:
                p[1] -= H + 20
        return True

    def draw(self, s):
        c = self.c
        t = self.t
        colour = BUGC if self.win == "bugs" else TEAMC
        top = (40, 8, 12) if self.win == "bugs" else (8, 18, 44)
        for y in range(0, H, 8):
            s.fill(art.mix(top, (6, 7, 12), y / H), (0, y, W, 8))
        spotlight(s, W // 2, colour, t)
        k = ease(t / 0.6)
        ui.text(s, "VICTORY" if self.victory else "DEFEAT", (W // 2, 96), int(86 + 20 * (1 - k)),
                ui.GOLD if self.victory else (200, 200, 210), bold=True, anchor="center", shadow=True)
        head = "The Team wins!" if self.win == "team" else "The Bugs win!"
        why = {"tasks": "Every task got done.", "bugs_out": "Every Bug was caught.",
               "parity": "The Bugs took over the office.", "meltdown": "The servers melted down."}.get(self.why, "")
        ui.text(s, head, (W // 2, 168), 34, colour, bold=True, anchor="center")
        ui.text(s, why, (W // 2, 206), 22, (220, 220, 230), anchor="center")
        winners = [p for p in c.order if p in c.players and p not in c.gone and
                   ((p in self.bugs) == (self.win == "bugs"))]
        n = max(1, len(winners))
        gap = min(150, (W - 200) // n)
        x0 = W // 2 - gap * (n - 1) / 2
        for i, pid in enumerate(winners):
            x = int(x0 + i * gap)
            kk = ease((t - 0.3 - i * 0.08) / 0.4)
            y = 520 + int((1 - kk) * 80) - int(abs(math.sin(t * 4 + i)) * 10)
            blit_crab(s, c.outfit(pid), "happy", 5, x, y, alpha=int(255 * kk))
            ui.text(s, c.name(pid), (x, y + 12), 20, ui.FG, bold=True, anchor="midtop", alpha=int(255 * kk))
            st = self.stats.get(str(pid))
            if st:
                line = f"{st[0]} kills" if pid in self.bugs else f"{st[1]}/{st[2]} tasks"
                ui.text(s, line, (x, y + 36), 16, ui.MUTED, anchor="midtop", alpha=int(255 * kk))
            if pid == self.mvp:
                img, (ax, ay) = crab(c.outfit(pid), "happy", 5)
                top = y - ay + img.get_bounding_rect().top
                _crown(s, x, top - 14, int(255 * kk))
                ui.text(s, "MVP", (x, top - 46), 20, ui.GOLD, bold=True, anchor="center", alpha=int(255 * kk),
                        shadow=True)
        if self.win == "team" and self.bugs:
            ui.text(s, "The Bugs were: " + ", ".join(c.name(p) for p in self.bugs), (W // 2, H - 40), 22, BUGC,
                    bold=True, anchor="center")
        for p in self.conf:
            pygame.draw.rect(s, p[4], (int(p[0]), int(p[1]), 8, 4 + int(abs(math.sin(p[5])) * 6)))
        if t < 0.4:
            ui.shade(s, int(255 * (1 - t / 0.4)))


def _crown(s, x, y, alpha):
    c = pygame.Surface((44, 28), pygame.SRCALPHA)
    gold, dark = (242, 193, 78, alpha), (150, 100, 30, alpha)
    pts = [(2, 26), (2, 6), (12, 16), (22, 2), (32, 16), (42, 6), (42, 26)]
    pygame.draw.polygon(c, gold, pts)
    pygame.draw.polygon(c, dark, pts, 2)
    for gx, col in ((12, (230, 70, 60)), (22, (80, 150, 240)), (32, (90, 200, 110))):
        pygame.draw.circle(c, col + (alpha,), (gx, 21), 3)
    s.blit(c, (x - 22, y - 14))


# ================================================================ sabotage console (Bugs)
class SabotageMenu:
    def __init__(self, c):
        self.c = c
        self.page = "main"
        self.t = 0.0
        self.rect = pygame.Rect(W // 2 - 300, H // 2 - 220, 600, 440)
        self.hover = None

    def rows(self):
        c = self.c
        cd = max(0.0, c.cds.get("sab", 0.0))
        dcd = max(0.0, c.cds.get("door", 0.0))
        busy = c.sab.get("lights") or c.sab.get("melt") is not None
        if self.page == "main":
            return [("lights", "Lights out", "The Team can barely see.", cd <= 0 and not busy, cd),
                    ("melt", "Server meltdown", "40 s to hold both cooling panels, or you win.", cd <= 0 and not busy,
                     cd),
                    ("doors", "Lock doors  >", "Trap a room for 10 s.", dcd <= 0, dcd)]
        return [(r, ROOM_NAMES[r], "", dcd <= 0, dcd) for r in LOCKABLE]

    def row_rect(self, i):
        if self.page == "main":
            return pygame.Rect(self.rect.x + 24, self.rect.y + 80 + i * 96, self.rect.w - 48, 84)
        return pygame.Rect(self.rect.x + 24 + (i % 2) * 280, self.rect.y + 70 + (i // 2) * 48, 268, 42)

    def event(self, ev):
        c = self.c
        if ev.type == pygame.MOUSEMOTION:
            self.hover = None
            for i in range(len(self.rows())):
                if self.row_rect(i).collidepoint(ev.pos):
                    self.hover = i
            return True
        pick = None
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            if not self.rect.collidepoint(ev.pos):
                c.menu = None
                return True
            for i in range(len(self.rows())):
                if self.row_rect(i).collidepoint(ev.pos):
                    pick = i
        if ev.type == pygame.KEYDOWN:
            if ev.key == pygame.K_ESCAPE or c.ctx.controls.pressed(ev, "sabotage"):
                if self.page != "main" and ev.key == pygame.K_ESCAPE:
                    self.page = "main"
                else:
                    c.menu = None
                return True
            if pygame.K_1 <= ev.key <= pygame.K_9:
                pick = ev.key - pygame.K_1
            elif ev.key == pygame.K_BACKSPACE and self.page != "main":
                self.page = "main"
                return True
        if pick is not None:
            rows = self.rows()
            if pick < len(rows):
                key, label, _d, ok, _cd = rows[pick]
                if not ok:
                    c.audio.play("ui_error", volume=0.6)
                elif self.page == "main" and key == "doors":
                    self.page = "doors"
                    c.audio.play("ui_click")
                elif self.page == "main":
                    c.send({"t": "g.sab", "k": key})
                    c.audio.play("ui_click")
                    c.menu = None
                else:
                    c.send({"t": "g.sab", "k": "doors", "r": key})
                    c.audio.play("ui_click")
                    c.menu = None
            return True
        return ev.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP)

    def draw(self, s):
        self.t += 1 / 60
        k = ease(self.t / 0.18)
        ui.shade(s, int(110 * k))
        r = self.rect.move(0, int((1 - k) * 30))
        pygame.draw.rect(s, (4, 6, 4), r.move(6, 8), border_radius=12)
        pygame.draw.rect(s, (10, 14, 12), r, border_radius=12)
        pygame.draw.rect(s, (40, 120, 70), r, 2, border_radius=12)
        bar = pygame.Rect(r.x, r.y, r.w, 40)
        pygame.draw.rect(s, (20, 50, 32), bar, border_top_left_radius=12, border_top_right_radius=12)
        ui.text(s, "bug.exe  -  sabotage console", (r.x + 18, r.y + 9), 19, (120, 255, 160), bold=True)
        ui.text(s, "Tab / Esc to close", (r.right - 18, r.y + 11), 15, (70, 160, 100), anchor="topright")
        g = (120, 255, 160)
        for i, (key, label, desc, ok, cd) in enumerate(self.rows()):
            rr = self.row_rect(i).move(0, int((1 - k) * 30))
            hov = self.hover == i
            pygame.draw.rect(s, (20, 40, 28) if hov and ok else (14, 22, 18), rr, border_radius=8)
            col = g if ok else (70, 110, 80)
            prefix = f"[{i + 1}] " if i < 9 else "    "
            if self.page == "main":
                ui.text(s, prefix + label.upper(), (rr.x + 16, rr.y + 12), 24, col, bold=True)
                ui.text(s, desc, (rr.x + 58, rr.y + 50), 17, (90, 170, 110) if ok else (60, 90, 70))
                if not ok:
                    txt = f"{int(math.ceil(cd))}s" if cd > 0 else "busy"
                    ui.text(s, txt, (rr.right - 16, rr.centery), 22, (230, 120, 90), bold=True, anchor="midright")
            else:
                ui.text(s, prefix + label, (rr.x + 12, rr.centery), 19, col, bold=True, anchor="midleft")
        if self.page == "doors":
            ui.text(s, "Lock which room's doors?   (Esc: back)", (r.x + 24, r.y + 48), 17, (90, 170, 110))
        if int(self.t * 2) % 2:
            ui.text(s, "_", (r.x + 22, r.bottom - 34), 20, g, bold=True)


# ================================================================ map overlay
class MapOverlay:
    def __init__(self, c):
        self.c = c
        self.t = 0.0
        plan = c.mapart.plan
        sc = min(1160 / plan.get_width(), 600 / plan.get_height())
        self.sc = sc
        self.img = pygame.transform.scale(plan, (int(plan.get_width() * sc), int(plan.get_height() * sc)))
        self.pos = ((W - self.img.get_width()) // 2, 78)
        self.k = c.mapart.plan_scale * sc

    def to_screen(self, x, y):
        return (int(self.pos[0] + x * self.k), int(self.pos[1] + y * self.k))

    def event(self, ev):
        c = self.c
        if ev.type == pygame.KEYDOWN and (ev.key == pygame.K_ESCAPE or c.ctx.controls.pressed(ev, "map")):
            c.menu = None
            return True
        if ev.type == pygame.MOUSEBUTTONDOWN:
            c.menu = None
            return True
        return ev.type == pygame.KEYDOWN

    def draw(self, s):
        c = self.c
        self.t += 1 / 60
        k = ease(self.t / 0.2)
        ui.shade(s, int(200 * k))
        x0, y0 = self.pos
        frame = pygame.Rect(x0 - 16, y0 - 16, self.img.get_width() + 32, self.img.get_height() + 32)
        pygame.draw.rect(s, (24, 28, 40), frame, border_radius=16)
        s.blit(self.img, self.pos)
        ui.text(s, "Office map", (frame.x + 4, 24), 26, ui.FG, bold=True)
        ui.text(s, "M / Esc to close", (frame.right - 4, 30), 16, ui.MUTED, anchor="topright")
        o = c.office
        for r in o.rooms.values():
            if r["hall"]:
                continue
            x0r, y0r, x1r, y1r = r["rect"]
            ui.text(s, r["name"], self.to_screen((x0r + x1r) / 2, (y0r + y1r) / 2), 15, (236, 236, 244), bold=True,
                    anchor="center", shadow=True)
        # locked doors
        for d in c.closed_doors():
            x0d, y0d, x1d, y1d = o.doors[d]["rect"]
            a, b = self.to_screen(x0d, y0d), self.to_screen(x1d, y1d)
            pygame.draw.rect(s, (230, 60, 50), (a[0], a[1], max(3, b[0] - a[0]), max(3, b[1] - a[1])))
        # vents (Bugs)
        if c.role == "bug" and c.alive:
            for v in o.vents:
                for j in o.vent_links[v["i"]]:
                    if j > v["i"]:
                        w = o.vents[j]
                        pygame.draw.line(s, (60, 140, 90), self.to_screen(v["x"], v["y"]), self.to_screen(w["x"], w["y"]), 1)
            for v in o.vents:
                p = self.to_screen(v["x"], v["y"])
                pygame.draw.rect(s, (90, 220, 130), (p[0] - 5, p[1] - 3, 10, 6))
        # my tasks
        pulse = 0.5 + 0.5 * math.sin(self.t * 6)
        for i in c.tasks:
            if i in c.done:
                continue
            tk = o.tasks[i]
            p = self.to_screen(tk["sx"], tk["sy"])
            pygame.draw.circle(s, (60, 40, 0), p, 9)
            pygame.draw.circle(s, (255, 214, 70), p, 7)
            ui.text(s, "!", p, 14, (60, 40, 0), bold=True, anchor="center")
        # sabotage spots
        spots = []
        if c.sab.get("lights"):
            spots.append(o.panels["lights"])
        if c.sab.get("melt") is not None:
            spots += [o.panels["meltA"], o.panels["meltB"]]
        for (x, y) in spots:
            p = self.to_screen(x, y + 30)
            pygame.draw.circle(s, (255, 60, 50), p, int(10 + 6 * pulse), 3)
            pygame.draw.circle(s, (255, 60, 50), p, 5)
        # me
        p = self.to_screen(c.x, c.y)
        img, (ax, ay) = crab(c.players.get(c.me, {}).get("outfit"), "idle", 1)
        pygame.draw.circle(s, (255, 255, 255), (p[0], p[1] - 8), int(14 + 3 * pulse), 2)
        s.blit(img, (p[0] - ax, p[1] - ay))
        legend = [((255, 214, 70), "your tasks")]
        if spots:
            legend.append(((255, 60, 50), "sabotage: fix it here"))
        if c.role == "bug" and c.alive:
            legend.append(((90, 220, 130), "vents"))
        lx = frame.x + 4
        for colr, label in legend:
            pygame.draw.circle(s, colr, (lx + 8, H - 28), 7)
            r = ui.text(s, label, (lx + 22, H - 28), 16, ui.FG, anchor="midleft")
            lx = r.right + 26
