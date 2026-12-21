"""client.py - Who's the Bug? on a player's PC: input, movement (client-authoritative), interpolation of the
others (~100 ms behind), vision, drawing the office, the HUD, task popups and the big moments.

Reads input only through ctx.controls; sounds through ctx.audio (listener = camera centre every frame).
"""
import math
import random
from collections import deque

import pygame

from games import avatar, ui
from games.base import GameClient
from games.common import H, W

from . import art, screens, world
from .light import Light
from .server import KILL_RANGE, REPORT_RANGE, VENT_RANGE, norm_opts
from .tasks import TASK_PANELS, LightsFix, MeltFix
from .world import TILE, WH, WW

SEND_HZ = 25
INTERP = 0.10
S = 4                       # crab pixel size in the world
USE_R = 85
BUTTON_R = 200
PANEL_R = 115
KILL_R = KILL_RANGE - 20
REPORT_R = REPORT_RANGE - 15
VENT_R = VENT_RANGE - 15


class Client(GameClient):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.audio = ctx.audio
        self.me = ctx.me
        self.players = {int(k): dict(v) for k, v in (ctx.players or {}).items()}
        self.order = sorted(self.players)
        self.office = world.office()
        self.mapart = art.MapArt(self.office)
        self.light = Light()
        self.opts = norm_opts(ctx.opts)
        self.speed = 270.0 if self.opts["speed"] == "normal" else 345.0
        self.vision = [430, 560, 140]
        self.role = None
        self.bugs = []
        self.nbugs = 1
        self.tasks, self.done = [], set()
        self.phase = "wait"
        self.alive = True
        self.dead, self.gone, self.ejected = set(), set(), set()
        seat = self.office.seats[self.order.index(self.me) % len(self.office.seats)] if self.me in self.order else \
            self.office.seats[0]
        self.x, self.y = float(seat[0]), float(seat[1])
        self.vx = self.vy = 0.0
        self.face = 1
        self.moving = False
        self.walk_d = 0.0
        self.steps = 0
        self.seq = 0
        self.send_t = 0.0
        self.last_sent = None
        self.cam = [self.x - W / 2, self.y - 20 - H / 2]
        self.snaps = deque()
        self.remote = {}
        self.bodies = {}
        self.sab = {"lights": False, "melt": None, "held": [], "doors": {}}
        self.melt_end = None
        self.door_until = {}
        self.door_since = {}
        self.cds = {"kill": 0.0, "sab": 0.0, "door": 0.0}
        self.vent = None
        self.em_left = self.opts["meetings"]
        self.prog = (0, 0)
        self.chat = []
        self.gchat_log = []
        self.screen = None
        self.meeting = None
        self.menu = None
        self.panel = None
        self.fx = []
        self.decals = []
        self.shake = 0.0
        self.kill_anim = {}
        self.vent_fx = []
        self.laptop_prog = {}
        self.toasts = []
        self.now = 0.0
        self.vr = 430.0
        self.flicker = 1.0
        self.inited = False
        self.targets = {}
        self.btns = {}
        self.hover_btn = None
        self.ready_played = False
        self.foot_t = {}
        self.gchat = ui.TextInput((20, H - 170, 380, 40), "", "Ghost chat (Enter)", 100, on_enter=self.send_gchat,
                                  size=17)
        self.rng = random.Random(self.me)
        self.perf = deque(maxlen=240)
        self.send({"t": "g.hi"})

    # ------------------------------------------------------------ small helpers
    def send(self, msg):
        try:
            self.ctx.send(msg)
        except Exception:
            pass

    def name(self, pid):
        if pid is None:
            return "?"
        p = self.players.get(pid)
        return p.get("name", f"P{pid}") if p else f"P{pid}"

    def outfit(self, pid):
        p = self.players.get(pid)
        return p.get("outfit") if p else {}

    def alive_set(self):
        return {p for p in self.order if p not in self.dead and p not in self.gone}

    def closed_doors(self):
        return [d for d, t in self.door_until.items() if t > self.now]

    def toast(self, text, colour=ui.FG, secs=2.6):
        self.toasts.append([text, self.now + secs, colour, self.now])
        self.toasts = self.toasts[-4:]

    def is_bug(self):
        return self.role == "bug"

    def hold_panel(self, panel, on):
        self.send({"t": "g.hold", "p": panel, "on": 1 if on else 0})

    def send_gchat(self, value):
        v = value.strip()
        if v:
            self.send({"t": "g.chat", "x": v[:100]})
        self.gchat.value = ""
        self.gchat.focus = False

    def busy(self):
        """Is something covering the office (no walking / actions)?"""
        return (self.screen is not None or self.meeting is not None or self.panel is not None or
                self.menu is not None or self.phase != "play")

    # ------------------------------------------------------------ messages
    def message(self, msg):
        t = msg.get("t", "")
        h = getattr(self, "m_" + t[2:], None)
        if h:
            h(msg)

    def m_init(self, m):
        self.role = m.get("role")
        self.bugs = list(m.get("bugs", []))
        self.nbugs = m.get("nb", 1)
        self.tasks = list(m.get("tasks", []))
        self.done |= set(m.get("done", []))
        self.alive = bool(m.get("alive", True))
        self.dead = set(m.get("dead", []))
        self.gone = set(m.get("gone", []))
        self.prog = tuple(m.get("prog", (0, 0)))
        self.em_left = m.get("em", self.em_left)
        self.opts = m.get("opts", self.opts)
        self.speed = float(m.get("speed", self.speed))
        self.vision = m.get("vis", self.vision)
        self.seq = m.get("seq", self.seq)
        for k, v in (m.get("names") or {}).items():
            self.players.setdefault(int(k), {"pid": int(k), "name": v, "outfit": {}})
        self.order = sorted(self.players)
        pos = (m.get("pos") or {}).get(str(self.me))
        if pos and not self.inited:
            self.x, self.y = float(pos[0]), float(pos[1])
            self.cam = [self.x - W / 2, self.y - 20 - H / 2]
        self.bodies = {b[0]: {"x": b[1], "y": b[2], "t": self.now - 5} for b in m.get("bodies", [])}
        self.m_sab(m)
        if "kcd" in m:
            self.cds["kill"] = m["kcd"]
        ph = m.get("ph", "play")
        if not self.inited:
            self.inited = True
            if ph == "reveal":
                self.screen = screens.RoleReveal(self)
                self.screen.t = max(0.0, screens.RoleReveal.DUR - float(m.get("pt", 5.5)))
        self.phase = "play" if ph == "reveal" and self.screen is None else ph
        if ph == "reveal":
            self.phase = "reveal"

    def m_phase(self, m):
        if m.get("ph") == "play":
            self.phase = "play"
            self.toast("Find your tasks: yellow markers, M for the map" if not self.is_bug() else
                       "Blend in. Q: take out, V: vents, Tab: sabotage", screens.BUGC if self.is_bug() else ui.GOLD, 4)

    def m_s(self, m):
        snap = {}
        for e in m.get("p", []):
            snap[e[0]] = e
        self.snaps.append((self.now, snap))
        while len(self.snaps) > 2 and self.snaps[1][0] < self.now - 1.0:
            self.snaps.popleft()

    def m_tp(self, m):
        s = m.get("s", 0)
        if s >= self.seq:
            self.seq = s
            far = math.hypot(m["x"] - self.x, m["y"] - self.y) > 400
            self.x, self.y = float(m["x"]), float(m["y"])
            self.vx = self.vy = 0.0
            if far:
                self.cam = [self.x - W / 2, self.y - 20 - H / 2]

    def m_cds(self, m):
        for k in ("kill", "sab", "door"):
            if k in m:
                self.cds[k] = float(m[k])
        self.ready_played = self.cds["kill"] <= 0

    def m_kill(self, m):
        v, k = m.get("v"), m.get("k")
        x, y = m.get("x", 0), m.get("y", 0)
        self.bodies[v] = {"x": x, "y": y, "t": self.now}
        self.dead.add(v)
        self.remote.pop(v, None)
        if v == self.me:
            self.alive = False
            self.close_panel()
            self.menu = None
            self.screen = screens.Victim(self, k)
            self.audio.play("kill")
            return
        if k is not None:
            self.kill_anim[k] = (self.now, x, y)
            self.blood(x, y)
            self.audio.play("kill", pos=(x, y))
            d = math.hypot(x - self.x, y - self.y)
            if k == self.me:
                self.shake = max(self.shake, 16)
                self.face = 1 if x > self.x else -1
            elif d < 700:
                self.shake = max(self.shake, 10 * (1 - d / 700) + 3)

    def m_sab(self, m):
        prev_lights = self.sab.get("lights")
        self.sab["lights"] = bool(m.get("lights"))
        melt = m.get("melt")
        self.sab["melt"] = melt
        self.melt_end = None if melt is None else self.now + float(melt)
        self.sab["held"] = list(m.get("held", []))
        doors = {int(k): float(v) for k, v in (m.get("doors") or {}).items()}
        newly = [d for d in doors if self.door_until.get(d, 0) <= self.now]
        self.door_until = {d: self.now + v for d, v in doors.items()}
        for d in newly:
            self.door_since[d] = self.now
        if newly and self.inited:
            d = self.office.doors[newly[0]]
            x0, y0, x1, y1 = d["rect"]
            self.audio.play("door_close", pos=((x0 + x1) / 2, (y0 + y1) / 2))
        if self.inited and prev_lights is not None and prev_lights != self.sab["lights"]:
            if self.sab["lights"]:
                self.audio.play("lights_off")
                if not self.is_bug():
                    self.shake = max(self.shake, 5)
            else:
                self.audio.play("lights_on")
        if self.panel and isinstance(self.panel, MeltFix) and melt is None:
            self.close_panel()
        if self.panel and isinstance(self.panel, LightsFix) and not self.sab["lights"]:
            self.close_panel()

    def m_alarm(self, m):
        k = m.get("k")
        if k == "melt":
            self.shake = max(self.shake, 8)
            self.toast("SERVER MELTDOWN! Run to the cooling panels", screens.BUGC, 4)
        elif k == "lights":
            self.toast("Lights out!", screens.BUGC, 3)
        elif k == "doors":
            self.toast(f"Doors locked: {world.ROOM_NAMES.get(m.get('r'), '?')}", ui.GOLD, 3)

    def m_fixed(self, m):
        if m.get("k") == "melt":
            self.toast("Meltdown averted!", ui.GOOD, 3)
            self.audio.play("task_complete")
            self.audio.stop_loop("bug:alarm")
        else:
            self.toast("Lights restored", ui.GOOD, 2.5)

    def m_vent(self, m):
        v = m.get("v")
        if v is not None:
            if self.vent is None:
                self.audio.play("vent_enter")
                self.vent_fx.append([self.office.vents[v]["x"], self.office.vents[v]["y"], self.now, 1, self.me])
            self.vent = v
            self.x, self.y = float(self.office.vents[v]["x"]), float(self.office.vents[v]["y"])
            self.close_panel()
        else:
            if self.vent is not None:
                vv = self.office.vents[self.vent]
                self.audio.play("vent_exit")
                self.vent_fx.append([vv["x"], vv["y"], self.now, 0, self.me])
            self.vent = None

    def m_vfx(self, m):
        self.vent_fx.append([m["x"], m["y"], self.now, m.get("in", 1), m.get("k")])
        self.audio.play("vent_enter" if m.get("in") else "vent_exit", pos=(m["x"], m["y"]))

    def m_tdone(self, m):
        self.done.add(m.get("i"))

    def m_prog(self, m):
        self.prog = (m.get("d", 0), m.get("n", 0))

    def m_meet(self, m):
        self.close_panel()
        self.menu = None
        self.gchat.focus = False
        self.vent = None
        self.dead |= set(m.get("dead", []))
        self.phase = "meeting"
        self.meeting = screens.Meeting(self, m)
        self.screen = screens.MeetingIntro(self, m.get("why"), m.get("by"), m.get("body"))
        self.audio.play("body_report" if m.get("why") == "body" else "emergency_meeting")
        self.audio.stop_loop("bug:alarm")
        if m.get("by") == self.me and m.get("why") == "button":
            self.em_left = max(0, self.em_left - 1)
        self.sab["lights"] = False
        self.sab["melt"] = None
        self.melt_end = None
        self.door_until = {}
        self.chat = []

    def m_mph(self, m):
        if not self.meeting:
            return
        ph = m.get("ph")
        self.meeting.set_phase(ph, m.get("t2", 5))
        if ph == "eject" and self.meeting.res is not None:
            self.screen = screens.Ejection(self, self.meeting.res, m.get("t2", 7))

    def m_voted(self, m):
        if self.meeting:
            self.meeting.voted.add(m.get("pid"))
            self.audio.play("vote_cast", volume=0.6)

    def m_res(self, m):
        if self.meeting:
            self.meeting.res = m
            self.meeting.res_t = self.meeting.t
            self.meeting.sel = None
        self.audio.play("vote_reveal")
        ej = m.get("ej")
        if ej is not None:
            self.dead.add(ej)
            self.ejected.add(ej)
            if ej == self.me:
                self.alive = False

    def m_mend(self, m):
        self.meeting = None
        if not isinstance(self.screen, screens.GameOver):
            self.screen = None
        self.phase = "play"
        self.bodies = {}
        self.decals = []
        self.kill_anim = {}
        self.snaps.clear()
        if not self.alive:
            self.audio.play("ghost")

    def m_chat(self, m):
        pid = m.get("pid")
        line = (pid, str(m.get("x", "")), bool(m.get("g")))
        self.chat.append(line)
        self.chat = self.chat[-60:]
        if m.get("g") and self.phase == "play":
            self.gchat_log.append((self.now, line))
            self.gchat_log = self.gchat_log[-6:]
        if pid != self.me:
            self.audio.play("chat_message", volume=0.7)

    def m_left(self, m):
        pid = m.get("pid")
        self.gone.add(pid)
        self.dead.add(pid)
        self.remote.pop(pid, None)
        self.toast(f"{self.name(pid)} left the game", ui.MUTED, 3)

    def m_over(self, m):
        self.phase = "over"
        self.close_panel()
        self.menu = None
        self.meeting = None
        self.audio.stop_loop("bug:alarm")
        self.bugs = list(m.get("bugs", self.bugs))
        self.screen = screens.GameOver(self, m)

    # ------------------------------------------------------------ input
    def event(self, ev):
        c = self.ctx.controls
        if isinstance(self.screen, (screens.RoleReveal, screens.Victim, screens.MeetingIntro, screens.Ejection,
                                    screens.GameOver)):
            return ev.type != pygame.KEYDOWN or ev.key != pygame.K_ESCAPE
        if self.meeting:
            return self.meeting.event(ev)
        if self.gchat.focus:
            if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
                self.gchat.focus = False
                return True
            self.gchat.event(ev)
            return True
        if self.panel:
            if ev.type == pygame.KEYDOWN and (ev.key == pygame.K_ESCAPE or c.pressed(ev, "use")):
                if ev.key == pygame.K_ESCAPE:
                    self.close_panel()
                return True
            if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and (self.panel.close_hit(ev.pos) or
                                                                          not self.panel.rect.collidepoint(ev.pos)):
                self.close_panel()
                return True
            self.panel.event(ev)
            return True
        if self.menu:
            return self.menu.event(ev)
        if ev.type == pygame.MOUSEMOTION:
            hov = None
            for k, (r, en) in self.btns.items():
                if (ev.pos[0] - r.centerx) ** 2 + (ev.pos[1] - r.centery) ** 2 < (r.w / 2) ** 2:
                    hov = k
            if hov != self.hover_btn and hov and self.btns[hov][1]:
                self.audio.play("ui_hover", volume=0.4)
            self.hover_btn = hov
            return False
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            for k, (r, en) in self.btns.items():
                if (ev.pos[0] - r.centerx) ** 2 + (ev.pos[1] - r.centery) ** 2 < (r.w / 2) ** 2:
                    if en:
                        self.do(k)
                    else:
                        self.audio.play("ui_error", volume=0.5)
                    return True
            if self.vent is not None:
                for j, r in self.vent_arrows():
                    if r.collidepoint(ev.pos):
                        self.send({"t": "g.vent", "a": "go", "v": j})
                        self.audio.play("ui_click", volume=0.6)
                        return True
        if ev.type not in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN):
            return False
        if self.phase != "play":
            return False
        if self.vent is not None and ev.type == pygame.KEYDOWN:
            d = None
            for act, vec in (("up", (0, -1)), ("down", (0, 1)), ("left", (-1, 0)), ("right", (1, 0))):
                if c.pressed(ev, act):
                    d = vec
            if d:
                best, bd = None, 0.3
                cur = self.office.vents[self.vent]
                for j in self.office.vent_links[self.vent]:
                    v = self.office.vents[j]
                    dx, dy = v["x"] - cur["x"], v["y"] - cur["y"]
                    n = math.hypot(dx, dy) or 1
                    dot = (dx * d[0] + dy * d[1]) / n
                    if dot > bd:
                        best, bd = j, dot
                if best is not None:
                    self.send({"t": "g.vent", "a": "go", "v": best})
                return True
        for act in ("use", "report", "kill", "vent", "sabotage", "map"):
            if c.pressed(ev, act):
                self.do(act, key=True)
                return True
        if c.pressed(ev, "chat") and not self.alive:
            self.gchat.focus = True
            pygame.key.start_text_input()
            return True
        return False

    def do(self, act, key=False):
        t = self.targets
        if act == "map":
            self.menu = screens.MapOverlay(self)
            self.audio.play("ui_click", volume=0.6)
        elif act == "sabotage":
            if self.is_bug() and self.alive and self.vent is None:
                self.menu = screens.SabotageMenu(self)
                self.audio.play("ui_click", volume=0.6)
        elif act == "use":
            u = t.get("use")
            if self.vent is not None:
                self.send({"t": "g.vent", "a": "out"})
            elif u:
                self.use(u)
        elif act == "report":
            if t.get("report") is not None:
                self.send({"t": "g.report", "b": t["report"]})
        elif act == "kill":
            if t.get("kill") is not None:
                self.send({"t": "g.kill", "v": t["kill"]})
        elif act == "vent":
            if self.vent is not None:
                self.send({"t": "g.vent", "a": "out"})
            elif t.get("vent") is not None:
                self.send({"t": "g.vent", "a": "in"})

    def use(self, u):
        kind = u[0]
        if kind == "task":
            i = u[1]
            typ = self.office.tasks[i]["type"]
            self.panel = TASK_PANELS[typ](self, task=i, seed=self.rng.random())
            self.panel_kind = ("task", i)
        elif kind == "button":
            self.send({"t": "g.emergency"})
        elif kind == "lights":
            self.panel = LightsFix(self, seed=self.rng.random())
            self.panel_kind = ("lights",)
        elif kind == "melt":
            self.panel = MeltFix(self, task=u[1])
            self.panel_kind = ("melt", u[1])
        self.audio.play("ui_click", volume=0.6)

    def close_panel(self):
        if self.panel is not None:
            if isinstance(self.panel, MeltFix):
                self.panel.release()
            self.panel = None
            self.audio.stop_loop("bug:pour")

    # ------------------------------------------------------------ update
    def update(self, dt):
        import time as _t
        t0 = _t.perf_counter()
        self.now += dt
        if self.screen is not None and not self.screen.update(dt):
            self.screen = None
        if self.meeting:
            self.meeting.update(dt)
        for k in ("kill", "sab", "door"):
            if self.cds[k] > 0 and self.phase == "play":
                self.cds[k] = max(0.0, self.cds[k] - dt)
        if self.is_bug() and self.alive and self.cds["kill"] <= 0 and not self.ready_played and self.phase == "play":
            self.ready_played = True
            self.audio.play("cooldown_ready", volume=0.6)
        self.move(dt)
        self.net_send(dt)
        self.interpolate()
        self.update_fx(dt)
        self.find_targets()
        if self.panel:
            self.panel.update(dt)
            if self.panel.done and self.panel.done_t > 0.65:
                self.finish_panel()
            elif self.panel_kind[0] == "task":
                tk = self.office.tasks[self.panel_kind[1]]
                if math.hypot(tk["x"] - self.x, tk["y"] - self.y) > 170:
                    self.close_panel()
        cx, cy = self.cam[0] + W / 2, self.cam[1] + H / 2
        self.audio.listener = (cx, cy)
        if self.sab.get("melt") is not None and self.phase == "play":
            self.audio.loop("bug:alarm", "sabotage_alarm", volume=0.55)
        target_r = self.vision[1] if self.is_bug() else (self.vision[2] if self.sab.get("lights") else self.vision[0])
        self.vr += (target_r - self.vr) * min(1.0, dt * (2.5 if target_r < self.vr else 1.5))
        if self.sab.get("lights") and not self.is_bug():
            if self.rng.random() < 0.04:
                self.flicker = self.rng.uniform(0.55, 0.85)
            self.flicker += (1 - self.flicker) * min(1, dt * 6)
        else:
            self.flicker = 1.0
        self.toasts = [t for t in self.toasts if t[1] > self.now]
        self.perf.append((_t.perf_counter() - t0) * 1000)

    def finish_panel(self):
        p, kind = self.panel, self.panel_kind
        self.panel = None
        self.audio.stop_loop("bug:pour")
        if kind[0] == "task":
            i = kind[1]
            if self.is_bug():
                self.done.add(i)
            else:
                self.send({"t": "g.task", "i": i})
                self.done.add(i)
            self.fx_burst(self.office.tasks[i]["sx"], self.office.tasks[i]["sy"], (255, 214, 70), 18)
        elif kind[0] == "lights":
            self.send({"t": "g.fix", "k": "lights"})

    def move(self, dt):
        c = self.ctx.controls
        ghost = not self.alive
        can = self.phase == "play" and not self.busy() and self.vent is None and not self.gchat.focus
        if ghost and self.phase == "meeting":
            can = False
        ix = iy = 0
        if can:
            ix = (1 if c.down("right") else 0) - (1 if c.down("left") else 0)
            iy = (1 if c.down("down") else 0) - (1 if c.down("up") else 0)
        n = math.hypot(ix, iy)
        sp = self.speed * (1.3 if ghost else 1.0)
        tx, ty = (ix / n * sp, iy / n * sp) if n else (0.0, 0.0)
        k = min(1.0, dt * (16 if n else 20))
        self.vx += (tx - self.vx) * k
        self.vy += (ty - self.vy) * k
        if abs(self.vx) < 2 and abs(self.vy) < 2 and not n:
            self.vx = self.vy = 0.0
        dx, dy = self.vx * dt, self.vy * dt
        ox, oy = self.x, self.y
        closed = self.closed_doors()
        if ghost:
            self.x = min(max(self.x + dx, 20), WW - 20)
            self.y = min(max(self.y + dy, 30), WH - 10)
        elif dx or dy:
            self.x, self.y = self.office.move(self.x, self.y, dx, dy, closed)
        if not ghost and closed and self.office.blocked(self.x, self.y, closed):
            self.x, self.y = self.office.free_spot(self.x, self.y, closed)
        moved = math.hypot(self.x - ox, self.y - oy)
        self.moving = moved > 0.4
        if abs(self.vx) > 20:
            self.face = 1 if self.vx > 0 else -1
        if self.moving:
            self.walk_d += moved
            if self.walk_d > 34:
                self.walk_d = 0
                self.steps += 1
                if not ghost:
                    if self.steps % 2 == 0:
                        self.audio.play("footstep_office", pos=(self.x, self.y), volume=0.45)
                    self.fx.append([self.x - self.face * 8, self.y - 2, -self.face * 20, -12, 0.0, 0.45, "dust"])

    def net_send(self, dt):
        self.send_t += dt
        if self.send_t < 1 / SEND_HZ or self.vent is not None:
            return
        if self.phase not in ("play",) and not (self.phase == "meeting" and not self.alive):
            return
        self.send_t = 0.0
        st = (int(self.x), int(self.y), self.face, int(self.moving))
        if st == self.last_sent and int(self.now * 2) == getattr(self, "_last_keep", -1):
            return
        self._last_keep = int(self.now * 2)
        self.last_sent = st
        self.send({"t": "g.p", "x": round(self.x, 1), "y": round(self.y, 1), "f": self.face,
                   "m": int(self.moving), "s": self.seq})

    def interpolate(self):
        if not self.snaps:
            return
        rt = self.now - INTERP
        s0 = s1 = None
        for i in range(len(self.snaps) - 1, -1, -1):
            if self.snaps[i][0] <= rt:
                s0 = self.snaps[i]
                s1 = self.snaps[i + 1] if i + 1 < len(self.snaps) else self.snaps[i]
                break
        if s0 is None:
            s0 = s1 = self.snaps[0]
        span = s1[0] - s0[0]
        k = 0.0 if span <= 0 else min(1.0, max(0.0, (rt - s0[0]) / span))
        seen = set()
        for pid, e1 in s1[1].items():
            if pid == self.me:
                continue
            e0 = s0[1].get(pid, e1)
            x0, y0, x1, y1 = e0[1], e0[2], e1[1], e1[2]
            if abs(x1 - x0) + abs(y1 - y0) > 300:
                x, y = x1, y1
            else:
                x, y = x0 + (x1 - x0) * k, y0 + (y1 - y0) * k
            r = self.remote.get(pid)
            if r is None:
                r = self.remote[pid] = {"x": x, "y": y, "f": e1[3], "m": e1[4], "fl": e1[5], "wt": 0.0}
            r["x"], r["y"], r["f"], r["m"], r["fl"] = x, y, e1[3], e1[4], e1[5]
            seen.add(pid)
        for pid in [p for p in self.remote if p not in seen]:
            del self.remote[pid]

    def update_fx(self, dt):
        self.shake = max(0.0, self.shake - dt * 30)
        out = []
        for p in self.fx:
            p[4] += dt
            if p[4] >= p[5]:
                if p[6] == "blood":
                    self.decals.append((p[0], p[1], self.rng.randrange(2, 5)))
                continue
            if p[6] == "blood":
                p[3] += 900 * dt
                p[0] += p[2] * dt
                p[1] += p[3] * dt
                if p[3] > 0 and p[1] >= p[7]:
                    p[4] = p[5]
            else:
                p[0] += p[2] * dt
                p[1] += p[3] * dt
            out.append(p)
        self.fx = out[-400:]
        self.decals = self.decals[-200:]
        self.vent_fx = [v for v in self.vent_fx if self.now - v[2] < 0.8]
        # camera
        if self.vent is not None:
            v = self.office.vents[self.vent]
            fx, fy = v["x"], v["y"]
        else:
            fx, fy = self.x, self.y
        tx, ty = fx - W / 2, fy - 24 - H / 2
        k = min(1.0, dt * 9)
        self.cam[0] += (tx - self.cam[0]) * k
        self.cam[1] += (ty - self.cam[1]) * k
        self.cam[0] = min(max(self.cam[0], -200), WW - W + 200)
        self.cam[1] = min(max(self.cam[1], -200), WH - H + 200)

    def blood(self, x, y):
        for _ in range(34):
            a = self.rng.uniform(-math.pi, 0)
            v = self.rng.uniform(80, 360)
            self.fx.append([x + self.rng.uniform(-6, 6), y - 24, math.cos(a) * v, math.sin(a) * v - 120, 0.0,
                            self.rng.uniform(0.5, 1.2), "blood", y + self.rng.uniform(-14, 18)])

    def fx_burst(self, x, y, colour, n):
        for _ in range(n):
            a = self.rng.uniform(0, 6.283)
            v = self.rng.uniform(60, 200)
            self.fx.append([x, y, math.cos(a) * v, math.sin(a) * v - 60, 0.0, self.rng.uniform(0.4, 0.8), colour])

    def find_targets(self):
        t = {}
        o = self.office
        if self.phase != "play" or self.busy():
            self.targets = t
            return
        x, y = self.x, self.y
        if self.vent is not None:
            t["vent"] = "out"
            self.targets = t
            return
        best = None
        for i in self.tasks:
            if i in self.done:
                continue
            tk = o.tasks[i]
            d = math.hypot(tk["x"] - x, tk["y"] - y)
            if d < USE_R and (best is None or d < best[0]):
                best = (d, ("task", i))
        if self.alive:
            if self.sab.get("lights"):
                px_, py_ = o.panels["lights"]
                d = math.hypot(px_ - x, py_ + 40 - y)
                if d < PANEL_R and (best is None or d < best[0]):
                    best = (d, ("lights",))
            if self.sab.get("melt") is not None:
                for p in ("meltA", "meltB"):
                    px_, py_ = o.panels[p]
                    d = math.hypot(px_ - x, py_ + 40 - y)
                    if d < PANEL_R and (best is None or d < best[0]):
                        best = (d, ("melt", p))
            bx, by = o.button
            d = math.hypot(bx - x, by - y)
            if d < BUTTON_R and (best is None or d < best[0] + 60) and self.sab.get("melt") is None:
                best = (d, ("button",))
        if best:
            t["use"] = best[1]
        if self.alive:
            rb = None
            for pid, b in self.bodies.items():
                d = math.hypot(b["x"] - x, b["y"] - y)
                if d < REPORT_R and (rb is None or d < rb[0]):
                    rb = (d, pid)
            if rb:
                t["report"] = rb[1]
        if self.is_bug() and self.alive:
            if self.cds["kill"] <= 0:
                kb = None
                for pid, r in self.remote.items():
                    if pid in self.bugs or pid in self.dead or r["fl"]:
                        continue
                    d = math.hypot(r["x"] - x, r["y"] - y)
                    if d < KILL_R and (kb is None or d < kb[0]) and self.visible(r["x"], r["y"]):
                        kb = (d, pid)
                if kb:
                    t["kill"] = kb[1]
            for v in o.vents:
                if math.hypot(v["x"] - x, v["y"] - y) < VENT_R:
                    t["vent"] = v["i"]
        self.targets = t

    def visible(self, x, y):
        if not self.alive:
            return True
        segs = getattr(self, "_segs", None)
        if segs is None:
            return True
        r = self.vr * self.flicker
        if (x - self.x) ** 2 + (y - self.y) ** 2 > (r * 0.92) ** 2:
            return False
        return self.office.clear_line(segs, self.x, self.y - 6, x, y - 12)

    def vent_arrows(self):
        if self.vent is None:
            return []
        cur = self.office.vents[self.vent]
        sx, sy = cur["x"] - self.cam[0], cur["y"] - self.cam[1]
        out = []
        for j in self.office.vent_links[self.vent]:
            v = self.office.vents[j]
            dx, dy = v["x"] - cur["x"], v["y"] - cur["y"]
            n = math.hypot(dx, dy) or 1
            ax, ay = sx + dx / n * 120, sy - 20 + dy / n * 110
            out.append((j, pygame.Rect(int(ax) - 34, int(ay) - 34, 68, 68)))
        return out

    # ------------------------------------------------------------ draw
    def draw(self, surf):
        import time as _t
        t0 = _t.perf_counter()
        if self.screen is not None and not isinstance(self.screen, screens.GameOver) and \
                isinstance(self.screen, (screens.RoleReveal, screens.Victim, screens.MeetingIntro, screens.Ejection)):
            self.screen.draw(surf)
            self._draw_ms = (_t.perf_counter() - t0) * 1000
            return
        if isinstance(self.screen, screens.GameOver):
            self.screen.draw(surf)
            return
        if self.meeting is not None:
            self.meeting.draw(surf)
            return
        self.draw_world(surf)
        self.draw_hud(surf)
        if self.panel:
            self.panel.draw(surf)
        if self.menu:
            self.menu.draw(surf)
        self._draw_ms = (_t.perf_counter() - t0) * 1000

    def draw_world(self, surf):
        sx = self.rng.uniform(-self.shake, self.shake) if self.shake > 0.5 else 0
        sy = self.rng.uniform(-self.shake, self.shake) if self.shake > 0.5 else 0
        cx, cy = int(self.cam[0] + sx), int(self.cam[1] + sy)
        self._cam = (cx, cy)
        surf.fill((8, 9, 14))
        cp = self.mapart.chunk_px
        for gy in range(max(0, cy // cp), (cy + H) // cp + 1):
            for gx in range(max(0, cx // cp), (cx + W) // cp + 1):
                ch = self.mapart.chunks.get((gx, gy))
                if ch:
                    surf.blit(ch, (gx * cp - cx, gy * cp - cy))
        ghost = not self.alive
        ex, ey = (self.x, self.y)
        if self.vent is not None:
            v = self.office.vents[self.vent]
            ex, ey = v["x"], v["y"]
        r = self.vr * self.flicker
        self._segs = None if ghost else self.office.facing_segments(ex, ey - 6, r + 40, self.closed_doors())
        t = self.now
        # floor decals: blood pools / splats / slash marks
        for pid, b in self.bodies.items():
            if not self.visible(b["x"], b["y"]):
                continue
            grow = min(1.0, (t - b["t"]) / 1.8)
            pool = art.blood_pool(pid * 13 + 1, 0.25 + 0.75 * grow)
            surf.blit(pool, pool.get_rect(center=(b["x"] - cx, b["y"] - cy - 4)))
            sl = art.slash_mark(pid)
            surf.blit(sl, (b["x"] - cx + 14, b["y"] - cy - 26))
        for (x, y, rr) in self.decals:
            if -10 < x - cx < W + 10 and -10 < y - cy < H + 10:
                surf.fill((140, 18, 26), (int(x - cx), int(y - cy), rr * 2, rr))
        self.draw_props(surf, cx, cy)
        # entities, sorted by feet y
        ents = []
        for pid, b in self.bodies.items():
            if self.visible(b["x"], b["y"]):
                ents.append((b["y"] - 2, "body", pid, b))
        for pid, rm in self.remote.items():
            if rm["fl"] & 2:
                continue
            if rm["fl"] & 1 and not ghost:
                continue
            if pid in self.dead and not (rm["fl"] & 1):
                continue
            if not self.visible(rm["x"], rm["y"]):
                continue
            ents.append((rm["y"], "p", pid, rm))
        if self.vent is None:
            ents.append((self.y, "me", self.me, None))
        ents.sort(key=lambda e: e[0])
        tags = []
        for _y, kind, pid, data in ents:
            if kind == "body":
                img, (ax, ay) = avatar.frame(self.outfit(pid), "dead", S)
                rot = art.cached(("deadrot", id(img)), lambda: pygame.transform.rotate(img, 90))
                surf.blit(rot, rot.get_rect(center=(data["x"] - cx, data["y"] - cy - 14)))
            elif kind == "p":
                gh = bool(data["fl"] & 1)
                self.draw_crab(surf, pid, data["x"], data["y"], data["f"], data["m"], cx, cy, gh)
                tags.append((pid, data["x"], data["y"], gh))
                if data["m"] and not gh and not ghost:
                    ft = self.foot_t.get(pid, 0)
                    if t - ft > 0.36:
                        self.foot_t[pid] = t
                        self.audio.play("footstep_office", pos=(data["x"], data["y"]), volume=0.35)
            else:
                self.draw_crab(surf, self.me, self.x, self.y, self.face, self.moving, cx, cy, ghost, me=True)
                tags.append((self.me, self.x, self.y, ghost))
        # particles
        for p in self.fx:
            x, y = int(p[0] - cx), int(p[1] - cy)
            if not (-20 < x < W + 20 and -20 < y < H + 20):
                continue
            if p[6] == "dust":
                k = p[4] / p[5]
                img = art.dust(3 if k < 0.4 else 2 if k < 0.75 else 1)
                img.set_alpha(int(160 * (1 - k)))
                surf.blit(img, (x - 12, y - 12))
            elif p[6] == "blood":
                surf.fill((170, 20, 30), (x, y, 6, 6))
                surf.fill((220, 50, 60), (x, y, 3, 3))
            else:
                k = 1 - p[4] / p[5]
                surf.fill(p[6], (x, y, max(2, int(7 * k)), max(2, int(7 * k))))
        # darkness
        if not ghost:
            lights = self.sab.get("lights") and not self.is_bug()
            amb = (16, 18, 30) if lights else (56, 62, 94)
            if lights and self.flicker < 0.8:
                amb = (8, 8, 14)
            glows = [g for g in self.office.lights]
            bx, by = self.office.button
            glows.append((bx, by, (200, 40, 30), 90))
            if self.sab.get("melt") is not None:
                pulse = 0.5 + 0.5 * math.sin(t * 8)
                for p in ("meltA", "meltB"):
                    px_, py_ = self.office.panels[p]
                    glows.append((px_, py_ + 20, (int(200 * pulse) + 40, 30, 20), 160))
            if self.sab.get("lights"):
                px_, py_ = self.office.panels["lights"]
                glows.append((px_, py_ + 20, (180, 150, 30), 130))
            tint = None
            if self.sab.get("melt") is not None:
                pulse = 0.5 + 0.5 * math.sin(t * 6)
                tint = (255, int(255 - 60 * pulse), int(255 - 70 * pulse))
            self.light.render(surf, (cx, cy), (ex, ey - 6), r, self._segs, amb, glows, tint)
        else:
            if self.sab.get("melt") is not None:
                ov = art.cached(("redov",), lambda: _solid((255, 40, 30, 30)))
                surf.blit(ov, (0, 0))
        # name tags (only for what we can see)
        for pid, x, y, gh in tags:
            self.name_tag(surf, pid, x - cx, y - cy, gh)
        if self.vent is not None:
            self.draw_vent_ui(surf, cx, cy)
        # interaction hint
        u = self.targets.get("use")
        if u and self.vent is None:
            label = {"task": "Use: " + (self.office.tasks[u[1]]["name"] if u[0] == "task" else ""),
                     "button": f"Use: emergency meeting ({self.em_left} left)", "lights": "Use: fix the lights",
                     "melt": "Use: hold the cooling panel"}[u[0]]
            if u[0] == "button" and self.em_left <= 0:
                label = "No emergency meetings left"
            ui.text(surf, label, (int(self.x - cx), int(self.y - cy) + 26), 17, ui.GOLD, bold=True,
                    anchor="midtop", shadow=True)

    def draw_crab(self, surf, pid, x, y, f, moving, cx, cy, ghost, me=False):
        t = self.now
        o = self.outfit(pid)
        ka = self.kill_anim.get(pid)
        killing = ka is not None and t - ka[0] < 0.75
        if moving:
            pose = "walk0" if int(t * 8 + pid) % 2 else "walk1"
        else:
            pose = "blink" if (t + pid * 1.7) % 3.6 < 0.12 else "idle"
        if killing:
            pose = "angry"
        flip = f < 0
        if ghost:
            pose = "idle"
            img, (ax, ay) = avatar.frame(o, pose, S, flip)
            g = art.cached(("ghost", id(img)), lambda: _ghostify(img))
            bob = math.sin(t * 2.4 + pid) * 5
            surf.blit(g, (x - cx - ax, y - cy - ay - 10 + bob))
            return
        sh_ = art.shadow_ellipse(46, 12, 80)
        surf.blit(sh_, (x - cx - 23, y - cy - 6))
        img, (ax, ay) = avatar.frame(o, pose, S, flip)
        oy = -3 if moving and pose == "walk1" else 0
        lunge = 0
        if killing:
            k = (t - ka[0]) / 0.75
            lunge = int(math.sin(min(1.0, k * 3) * math.pi) * 14) * (1 if ka[1] > x else -1)
        surf.blit(img, (x - cx - ax + lunge, y - cy - ay + oy))
        if killing:
            k = (t - ka[0]) / 0.75
            side = 1 if ka[1] >= x else -1
            sw = min(1.0, k * 3)
            ang = (-70 + 160 * sw) if side > 0 else (180 + 70 - 160 * sw)
            kn = art.knife(ang, S)
            kr = kn.get_rect(center=(x - cx + side * 11 * S + lunge, y - cy - 10 * S))
            surf.blit(kn, kr)
            if 0.12 < k < 0.45:
                a0 = -1.2 if side > 0 else math.pi - 0.3
                rect = pygame.Rect(int(x - cx + side * 12 - 58 + lunge), int(y - cy - 96), 116, 116)
                pygame.draw.arc(surf, (255, 255, 255), rect, a0, a0 + 1.5, 4)

    def name_tag(self, surf, pid, sx, sy, ghost):
        col = ui.FG
        if self.is_bug() and pid in self.bugs:
            col = screens.BUGC
        if ghost:
            col = (180, 196, 255)
        key = ("tag", pid, col)

        def make():
            f = ui.font(16, True)
            txt = f.render(self.name(pid), True, col)
            sh_ = f.render(self.name(pid), True, (0, 0, 0))
            s = pygame.Surface((txt.get_width() + 2, txt.get_height() + 2), pygame.SRCALPHA)
            s.blit(sh_, (2, 2))
            s.blit(txt, (0, 0))
            return s
        img = art.cached(key, make)
        surf.blit(img, (int(sx - img.get_width() / 2), int(sy - avatar.head_y(S) - 22 - (10 if ghost else 0))))

    def draw_props(self, surf, cx, cy):
        o = self.office
        t = self.now
        # rack LEDs
        for (x, y, seed) in self.mapart.leds:
            if cx - 10 < x < cx + W + 10 and cy - 10 < y < cy + H + 10:
                ph = math.sin(t * (2 + seed * 6) + seed * 40)
                if ph > -0.2:
                    c = (90, 255, 120) if seed < 0.7 else ((255, 190, 60) if seed < 0.85 else (90, 170, 255))
                    if self.sab.get("melt") is not None and seed < 0.5:
                        c = (255, 70, 50)
                    surf.fill(c, (x - cx, y - cy, 3, 3))
        # aquarium fish
        for it in o.furniture:
            if it["k"] == "aquarium" and cx - 200 < it["x"] < cx + W and cy - 100 < it["y"] < cy + H:
                for k in range(3):
                    fx_ = it["x"] + 12 + ((t * (20 + k * 9) + k * 50) % (it["w"] - 30))
                    fy = it["y"] + 12 + k * 9 + math.sin(t * 2 + k) * 3
                    surf.fill((255, 150, 60) if k != 1 else (255, 230, 90), (int(fx_ - cx), int(fy - cy), 9, 5))
        # emergency button glow
        bx, by = o.button
        if cx - 50 < bx < cx + W + 50 and cy - 50 < by < cy + H + 50:
            pulse = 0.5 + 0.5 * math.sin(t * 3)
            pygame.draw.circle(surf, (120, 20, 20), (bx - cx, by - cy + 3), 15)
            pygame.draw.circle(surf, (int(200 + 55 * pulse), 40, 40), (bx - cx, by - cy), 13)
            pygame.draw.circle(surf, (255, 160, 150), (bx - cx - 4, by - cy - 4), 4)
        # vents (lid animations)
        for v in self.vent_fx:
            x, y, t0, entering, pid = v
            k = (t - t0) / 0.8
            open_ = math.sin(min(1.0, k * 1.3) * math.pi)
            lid = art.vent_lid(open_)
            surf.blit(lid, (x - cx - 27, y - cy - 30))
            if 0.1 < k < 0.9:
                for i in range(2):
                    surf.blit(art.dust(2), (x - cx - 14 + i * 16 + int(k * 10), y - cy - 30 - int(k * 30)))
            if pid is not None and k < 0.6:
                kk = k / 0.6
                sink = kk if entering else 1 - kk
                img, (ax, ay) = avatar.frame(self.outfit(pid), "scared", S)
                h = int(img.get_height() * (1 - sink))
                if h > 2:
                    part = img.subsurface((0, 0, img.get_width(), h))
                    surf.blit(part, (x - cx - ax, y - cy - h + int(sink * 4)))
        # doors
        for d, until in self.door_until.items():
            if until <= t:
                continue
            door = o.doors[d]
            x0, y0, x1, y1 = door["rect"]
            if not (cx - 200 < x0 < cx + W + 50 and cy - 200 < y0 < cy + H + 50):
                continue
            frac = min(1.0, (t - self.door_since.get(d, t - 1)) / 0.25)
            img = art.door_panel(door["horiz"], (x1 - x0) if door["horiz"] else (y1 - y0), frac)
            if door["horiz"]:
                surf.blit(img, (x0 - cx, y0 - cy))
            else:
                surf.blit(img, (x0 - cx, y0 - cy))
            left = until - t
            if left < 3 and int(t * 6) % 2:
                pygame.draw.rect(surf, (255, 200, 60), (x0 - cx, y0 - cy, x1 - x0, y1 - y0), 2)
        # sabotage panels
        if self.sab.get("melt") is not None or self.sab.get("lights"):
            keys = ["meltA", "meltB"] if self.sab.get("melt") is not None else ["lights"]
            for k_ in keys:
                px_, py_ = o.panels[k_]
                pulse = 0.5 + 0.5 * math.sin(t * 8)
                held = k_ in self.sab.get("held", [])
                c = (90, 240, 140) if held else (255, int(60 + 80 * pulse), 40)
                pygame.draw.rect(surf, c, (px_ - cx - 32, py_ - cy - 24, 64, 44), 3, border_radius=5)
                if not held:
                    ui.text(surf, "!", (px_ - cx, py_ - cy - 50 - int(pulse * 6)), 30, c, bold=True, anchor="center",
                            shadow=True)
        # my task markers
        for i in self.tasks:
            if i in self.done:
                continue
            tk = o.tasks[i]
            x, y = tk["sx"] - cx, tk["sy"] - cy
            if -60 < x < W + 60 and -60 < y < H + 60:
                bounce = abs(math.sin(t * 3 + i)) * 8
                pygame.draw.circle(surf, (255, 214, 70), (int(x), int(y)), int(24 + 3 * math.sin(t * 4)), 2)
                m = art.marker(t)
                surf.blit(m, (int(x - m.get_width() / 2), int(y - 66 - bounce)))
        # vents glow for Bugs nearby
        if self.is_bug() and self.alive and self.targets.get("vent") not in (None, "out"):
            v = o.vents[self.targets["vent"]]
            pygame.draw.rect(surf, (90, 255, 140), (v["x"] - cx - 27, v["y"] - cy - 18, 54, 36), 2, border_radius=4)
        # report: highlight the nearest body
        if self.targets.get("report") is not None:
            b = self.bodies.get(self.targets["report"])
            if b:
                pygame.draw.circle(surf, (255, 80, 70), (int(b["x"] - cx), int(b["y"] - cy - 10)),
                                   int(44 + 4 * math.sin(t * 6)), 3)

    def draw_vent_ui(self, surf, cx, cy):
        cur = self.office.vents[self.vent]
        x, y = cur["x"] - cx, cur["y"] - cy
        pygame.draw.circle(surf, (90, 255, 140), (int(x), int(y)), 30, 2)
        for j, r in self.vent_arrows():
            v = self.office.vents[j]
            dx, dy = v["x"] - cur["x"], v["y"] - cur["y"]
            a = math.atan2(dy, dx)
            c = (90, 255, 140)
            pts = [(r.centerx + math.cos(a) * 26, r.centery + math.sin(a) * 26),
                   (r.centerx + math.cos(a + 2.4) * 22, r.centery + math.sin(a + 2.4) * 22),
                   (r.centerx + math.cos(a - 2.4) * 22, r.centery + math.sin(a - 2.4) * 22)]
            pygame.draw.circle(surf, (14, 30, 20), r.center, 32)
            pygame.draw.circle(surf, c, r.center, 32, 3)
            pygame.draw.polygon(surf, c, pts)
            ui.text(surf, world.ROOM_NAMES.get(v["room"], ""), (r.centerx, r.bottom + 6), 15, c, bold=True,
                    anchor="midtop", shadow=True)
        ui.text(surf, "In the vents: arrows to move, V / E to climb out", (W // 2, H - 150), 18, (140, 255, 170),
                bold=True, anchor="center", shadow=True)

    # ------------------------------------------------------------ HUD
    def draw_hud(self, surf):
        t = self.now
        bug = self.is_bug()
        # task list
        lines = []
        for i in self.tasks:
            tk = self.office.tasks[i]
            lines.append((world.ROOM_NAMES[tk["room"]] + ": " + tk["name"], i in self.done))
        h = 50 + len(lines) * 24 + (26 if bug else 0)
        box = pygame.Rect(14, 14, 360, h)
        _panel(surf, box)
        head = "FAKE TASKS" if bug else "TASKS"
        ui.text(surf, head, (box.x + 14, box.y + 10), 18, screens.BUGC if bug else ui.GOLD, bold=True)
        if not self.alive:
            ui.text(surf, "ghost", (box.right - 14, box.y + 12), 15, (170, 190, 255), anchor="topright")
        y = box.y + 38
        if bug:
            ui.text(surf, "Sabotage and take out the Team.", (box.x + 14, y), 15, (255, 150, 140))
            y += 26
        for text, d in lines:
            col = ui.GOOD if d else (ui.FG if not bug else (230, 200, 200))
            if not d and self.sab.get("lights") and not bug:
                col = (200, 200, 200)
            cb = pygame.Rect(box.x + 16, y + 3, 15, 15)
            if d:
                pygame.draw.rect(surf, (60, 170, 100), cb, border_radius=4)
                pygame.draw.lines(surf, (255, 255, 255), False, [(cb.x + 3, cb.centery), (cb.x + 6, cb.bottom - 4),
                                                                (cb.right - 3, cb.y + 3)], 2)
            else:
                pygame.draw.rect(surf, col, cb, 2, border_radius=4)
            ui.text(surf, text, (box.x + 42, y), 15, col)
            y += 24
        # progress bar
        d, n = self.prog
        bar = pygame.Rect(W // 2 - 220, 16, 440, 30)
        _panel(surf, bar.inflate(12, 12), radius=12)
        pygame.draw.rect(surf, (30, 34, 44), bar, border_radius=8)
        if n:
            pygame.draw.rect(surf, (80, 200, 110), (bar.x, bar.y, int(bar.w * d / n), bar.h), border_radius=8)
            for k in range(1, 10):
                xx = bar.x + bar.w * k // 10
                pygame.draw.line(surf, (30, 34, 44), (xx, bar.y + 4), (xx, bar.bottom - 4), 1)
        ui.text(surf, "TEAM TASKS", bar.center, 15, (255, 255, 255), bold=True, anchor="center", shadow=True)
        # room label + map hint
        room = self.office.room_at(self.x, self.y)
        rn = world.ROOM_NAMES.get(room, "")
        mr = pygame.Rect(W - 64, 14, 50, 50)
        self.btns["map"] = (mr, True)
        _panel(surf, mr, radius=12)
        surf.blit(art.icon("map", 26, (220, 224, 236)), (mr.x + 12, mr.y + 8))
        ui.text(surf, "M", (mr.centerx, mr.bottom - 8), 12, ui.MUTED, bold=True, anchor="center")
        if rn:
            f = ui.font(20, True)
            w = f.size(rn)[0] + 30
            rr = pygame.Rect(mr.x - 10 - w, 18, w, 42)
            _panel(surf, rr, radius=12)
            ui.text(surf, rn, rr.center, 20, ui.FG, bold=True, anchor="center")
        # sabotage alerts
        ay = 72
        if self.sab.get("melt") is not None and self.melt_end is not None:
            left = max(0.0, self.melt_end - t)
            blink = int(t * 3) % 2 == 0
            r = pygame.Rect(W // 2 - 300, ay, 600, 64)
            pygame.draw.rect(surf, (150, 20, 20) if blink else (110, 14, 14), r, border_radius=12)
            ui.text(surf, f"SERVER MELTDOWN  {left:4.1f}s", (r.centerx, r.y + 18), 26, (255, 240, 230), bold=True,
                    anchor="center")
            held = len(self.sab.get("held", []))
            ui.text(surf, f"Hold the cooling panels in Server Room + IT Helpdesk together  ({held}/2 held)",
                    (r.centerx, r.y + 46), 15, (255, 210, 200), anchor="center")
            ay += 72
            vg = art.cached(("vignette",), _vignette)
            vg.set_alpha(int(110 + 90 * math.sin(t * 6)))
            surf.blit(vg, (0, 0))
        if self.sab.get("lights"):
            r = pygame.Rect(W // 2 - 240, ay, 480, 40)
            pygame.draw.rect(surf, (60, 50, 10), r, border_radius=10)
            ui.text(surf, "LIGHTS OUT - fix the electrical panel in Mail & Storage", r.center, 16, (255, 220, 120),
                    bold=True, anchor="center")
            ay += 48
        locked = {}
        for dd in self.closed_doors():
            for rid in self.office.doors[dd]["rooms"]:
                locked[rid] = max(locked.get(rid, 0), self.door_until[dd] - t)
        if locked:
            txt = "Doors locked: " + ", ".join(f"{world.ROOM_NAMES[r]} {int(math.ceil(v))}s" for r, v in locked.items())
            r = pygame.Rect(W // 2 - 260, ay, 520, 34)
            pygame.draw.rect(surf, (50, 40, 20), r, border_radius=10)
            ui.text(surf, txt, r.center, 15, ui.GOLD, bold=True, anchor="center")
        # role badge
        rb = pygame.Rect(14, H - 64, 250, 50)
        _panel(surf, rb, radius=14)
        if bug:
            ui.text(surf, "BUG", (rb.x + 16, rb.y + 8), 22, screens.BUGC, bold=True)
            mates = [self.name(p) for p in self.bugs if p != self.me]
            ui.text(surf, ("with " + ", ".join(mates)) if mates else "solo", (rb.x + 70, rb.y + 13), 15, (255, 170, 160))
        else:
            ui.text(surf, "TEAM", (rb.x + 16, rb.y + 8), 22, screens.TEAMC, bold=True)
            ui.text(surf, f"{self.nbugs} Bug{'s' if self.nbugs != 1 else ''} hidden", (rb.x + 84, rb.y + 13), 15,
                    ui.MUTED)
        if not self.alive:
            ui.text(surf, "ghost", (rb.right - 12, rb.y + 15), 15, (170, 190, 255), anchor="topright")
        # ghost chat
        if not self.alive:
            yy = H - 190
            for (when, (pid, text, g)) in reversed(self.gchat_log):
                if self.now - when > 12:
                    continue
                ui.text(surf, f"{self.name(pid)}: {text}", (22, yy), 16, (190, 205, 255), shadow=True, max_w=560)
                yy -= 22
            if self.gchat.focus:
                self.gchat.draw(surf, 1 / 60)
            elif self.phase == "play":
                ui.text(surf, "Enter: ghost chat", (22, H - 92), 14, (150, 165, 210))
        # action buttons
        self.draw_buttons(surf)
        # toasts
        y = H - 232
        for text, until, colr, born in reversed(self.toasts):
            k = min(1.0, (until - t) * 2, (t - born) * 5)
            f = ui.font(22, True)
            w = f.size(text)[0] + 40
            r = pygame.Rect(W // 2 - w // 2, y, w, 44)
            s = pygame.Surface(r.size, pygame.SRCALPHA)
            pygame.draw.rect(s, (12, 14, 20, int(200 * k)), s.get_rect(), border_radius=12)
            surf.blit(s, r)
            ui.text(surf, text, r.center, 22, colr, bold=True, anchor="center", alpha=int(255 * k))
            y -= 52

    def draw_buttons(self, surf):
        t = self.targets
        bug = self.is_bug() and self.alive
        acts = ["use", "report"]
        if bug:
            acts += ["kill", "vent", "sabotage"]
        self.btns = {k: v for k, v in self.btns.items() if k == "map"}
        R = 40
        x = W - 62
        for act in acts:
            en = {"use": t.get("use") is not None or self.vent is not None, "report": t.get("report") is not None,
                  "kill": t.get("kill") is not None, "vent": t.get("vent") is not None,
                  "sabotage": self.vent is None and self.phase == "play"}[act]
            if act == "use" and t.get("use") == ("button",) and self.em_left <= 0:
                en = False
            if self.phase != "play" or self.panel or self.menu:
                en = False
            cy = H - 70
            r = pygame.Rect(x - R, cy - R, 2 * R, 2 * R)
            self.btns[act] = (r, en)
            colr = {"use": (240, 200, 80), "report": (240, 90, 80), "kill": (230, 60, 60), "vent": (90, 220, 130),
                    "sabotage": (200, 100, 230)}[act]
            hov = self.hover_btn == act and en
            pygame.draw.circle(surf, (8, 9, 14), (x + 3, cy + 4), R)
            pygame.draw.circle(surf, (40, 44, 58) if en else (26, 28, 36), (x, cy), R)
            if en:
                pulse = 2 if act == "kill" else 0
                pygame.draw.circle(surf, colr, (x, cy), R + (2 if hov else 0) + int(pulse * math.sin(self.now * 8)), 4)
            ic = art.icon(act, 36, (255, 255, 255) if en else (90, 94, 108))
            surf.blit(ic, (x - 18, cy - 24))
            label = {"use": "USE", "report": "REPORT", "kill": "KILL", "vent": "VENT", "sabotage": "SABOTAGE"}[act]
            ui.text(surf, label, (x, cy + 18), 12, colr if en else (90, 94, 108), bold=True, anchor="center")
            key = self.ctx.controls.label(act).split(" / ")[0]
            kr = pygame.Rect(x + R - 22, cy - R - 2, 26, 20)
            pygame.draw.rect(surf, (20, 22, 30), kr, border_radius=6)
            ui.text(surf, key[:3], kr.center, 12, ui.MUTED, bold=True, anchor="center")
            if act == "kill" and self.cds["kill"] > 0:
                k = min(1.0, self.cds["kill"] / max(1, self.opts.get("kill_cd", 30)))
                s = art.cached(("pie", int(k * 60)), lambda: _pie(R, k))
                surf.blit(s, (x - R, cy - R))
                ui.text(surf, str(int(math.ceil(self.cds["kill"]))), (x, cy - 4), 30, (255, 255, 255), bold=True,
                        anchor="center", shadow=True)
            if act == "sabotage" and self.cds["sab"] > 0 and en:
                ui.text(surf, str(int(math.ceil(self.cds["sab"]))), (x, cy - R - 12), 14, (220, 180, 240), bold=True,
                        anchor="center")
            x -= 2 * R + 16

    def close(self):
        try:
            self.close_panel()
            self.audio.stop_loop("bug:alarm")
            self.audio.stop_loop("bug:pour")
        except Exception:
            pass


# ---------------------------------------------------------------- module helpers
def _panel(surf, rect, radius=14, alpha=190):
    key = ("panel", rect.w, rect.h, radius, alpha)

    def make():
        s = pygame.Surface(rect.size, pygame.SRCALPHA)
        pygame.draw.rect(s, (14, 16, 24, alpha), s.get_rect(), border_radius=radius)
        pygame.draw.rect(s, (70, 76, 100, 160), s.get_rect(), 2, border_radius=radius)
        return s
    surf.blit(art.cached(key, make), rect.topleft)


def _solid(rgba):
    s = pygame.Surface((W, H), pygame.SRCALPHA)
    s.fill(rgba)
    return s


def _vignette():
    s = pygame.Surface((W, H), pygame.SRCALPHA)
    for i in range(40):
        a = int(140 * (1 - i / 40) ** 2)
        pygame.draw.rect(s, (220, 20, 20, a), (i * 3, i * 3, W - i * 6, H - i * 6), 3)
    return s


def _pie(R, k):
    s = pygame.Surface((2 * R, 2 * R), pygame.SRCALPHA)
    pts = [(R, R)]
    steps = max(2, int(40 * k))
    for i in range(steps + 1):
        a = -math.pi / 2 + 6.283 * k * i / steps
        pts.append((R + math.cos(a) * R, R + math.sin(a) * R))
    if len(pts) >= 3:
        pygame.draw.polygon(s, (0, 0, 0, 160), pts)
    return s


def _ghostify(img):
    g = img.copy()
    g.fill((200, 215, 255, 255), special_flags=pygame.BLEND_RGBA_MULT)
    g.fill((40, 50, 80, 0), special_flags=pygame.BLEND_RGBA_ADD)
    g.set_alpha(120)
    return g
