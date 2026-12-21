"""sim.py - run Who's the Bug? in one process without a network: the real Server, the real Client for "me" and
simple bots for everyone else. Used by tests/test_bug.py (smoke run + timings) and for screenshots:

    python -m games.bug.sim shots <folder>      save PNGs of the key moments (headless)
    python -m games.bug.sim bench               time client frames with 10 players
"""
import json
import math
import os
import random
import sys
import time
from collections import deque

if __name__ == "__main__":
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import pygame

from games.common import H, W
from games.controls import Controls

from . import META, world
from .client import Client
from .server import Server

DT = 1 / 60


class SilentAudio:
    def __init__(self):
        self.listener = (0.0, 0.0)
        self.played = []

    def play(self, name, pos=None, volume=1.0, pitch_var=True):
        self.played.append(name)

    def loop(self, key, name, pos=None, volume=1.0):
        pass

    def stop_loop(self, key, fade_ms=120):
        pass

    def tick(self):
        pass

    def stop_all(self):
        pass


class ScriptControls(Controls):
    """Real Controls (labels, pressed()) whose held state the script sets."""

    def __init__(self):
        super().__init__("bug", META["actions"])
        self.held = set()

    def down(self, action):
        return action in self.held


class Ctx:
    pass


class Router:
    """Stands in for net.RoomAPI: Server -> clients (JSON round trip, like the wire)."""

    def __init__(self, sim, players):
        self.sim = sim
        self._players = {p["pid"]: p for p in players}
        self.results = None
        self.time = 0.0
        self.logs = []

    @property
    def players(self):
        return dict(self._players)

    def send(self, pid, msg):
        self.sim.deliver(pid, json.loads(json.dumps(msg)))

    def broadcast(self, msg, exclude=None):
        m = json.loads(json.dumps(msg))
        for pid in self._players:
            if pid != exclude:
                self.sim.deliver(pid, m)

    def end(self, results):
        self.results = results

    def log(self, msg):
        self.logs.append(msg)


class Bot:
    def __init__(self, sim, pid, rng):
        self.sim, self.pid, self.rng = sim, pid, rng
        self.path = deque()
        self.wait = rng.uniform(0.5, 2.0)
        self.task = None
        self.voted = False
        self.send_t = 0.0

    @property
    def seat(self):
        return self.sim.srv.seats[self.pid]

    def plan(self, tx, ty):
        self.path = deque(self.sim.path((self.seat.x, self.seat.y), (tx, ty)))

    def act(self, dt):
        srv, s = self.sim.srv, self.seat
        if s.gone or srv.phase == "over":
            return
        if srv.phase == "meeting":
            self.path.clear()
            if srv.mphase == "vote" and s.alive and not self.voted and self.rng.random() < 0.02:
                self.voted = True
                alive = [q.pid for q in srv.living()]
                srv.message(self.pid, {"t": "g.vote", "v": self.rng.choice(alive + [-1, -1])})
            return
        self.voted = False
        if srv.phase != "play" or self.sim.freeze_bots:
            return
        if s.vent is not None:
            return
        if self.path:
            tx, ty = self.path[0]
            d = math.hypot(tx - s.x, ty - s.y)
            sp = srv.speed * (1.3 if not s.alive else 1.0) * dt
            if d <= sp:
                nx, ny = tx, ty
                self.path.popleft()
            else:
                nx, ny = s.x + (tx - s.x) / d * sp, s.y + (ty - s.y) / d * sp
            self.send_t += dt
            if self.send_t >= 0.04:
                self.send_t = 0
                srv.message(self.pid, {"t": "g.p", "x": nx, "y": ny, "f": 1 if tx >= s.x else -1, "m": 1,
                                       "s": s.seq})
            else:
                s.x, s.y = nx, ny
            return
        if self.wait > 0:
            self.wait -= dt
            if self.send_t >= 0:
                self.send_t = -1
                srv.message(self.pid, {"t": "g.p", "x": s.x, "y": s.y, "f": s.f, "m": 0, "s": s.seq})
            return
        self.send_t = 0.0
        if self.task is not None and not s.bug:
            srv.message(self.pid, {"t": "g.task", "i": self.task})
            self.task = None
        todo = [i for i in s.tasks if i not in s.done]
        if s.bug and s.alive and s.kill_cd <= 0 and self.sim.bots_kill:
            for q in srv.living("team"):
                if math.hypot(q.x - s.x, q.y - s.y) < 120 and q.pid != self.sim.me:
                    srv.message(self.pid, {"t": "g.kill", "v": q.pid})
                    break
        if todo:
            self.task = self.rng.choice(todo)
            t = self.sim.office.tasks[self.task]
            self.plan(t["x"], t["y"])
            self.wait = self.rng.uniform(1.5, 4.0)
        else:
            r = self.sim.office.rooms[self.rng.choice(world.LOCKABLE)]
            x0, y0, x1, y1 = r["rect"]
            self.plan((x0 + x1) / 2, (y0 + y1) / 2)
            self.wait = self.rng.uniform(1, 3)


class Sim:
    def __init__(self, n=8, seed=1, opts=None, me_role=None, bots_kill=False, screen=None):
        import outfit
        rng = random.Random(seed)
        names = ["Asha", "Ben", "Chen", "Dara", "Eli", "Fay", "Gus", "Hana", "Ivo", "June"]
        self.players = [{"pid": i + 1, "name": names[i % len(names)], "outfit": outfit.random_outfit(rng)}
                        for i in range(n)]
        self.me = 1
        self.inbox = deque()
        self.room = Router(self, self.players)
        o = {"seed": seed}
        o.update(opts or {})
        self.srv = Server(self.room, self.players, o)
        if me_role:
            seats = self.srv.seats
            bugs = [p for p, s in seats.items() if s.bug]
            if me_role == "bug" and not seats[1].bug:
                seats[bugs[0]].role, seats[1].role = "team", "bug"
            elif me_role == "team" and seats[1].bug:
                other = next(p for p, s in seats.items() if not s.bug)
                seats[other].role, seats[1].role = "bug", "team"
        self.office = world.office()
        self.screen = screen or pygame.display.get_surface() or pygame.display.set_mode((W, H))
        ctx = Ctx()
        ctx.send = self.client_send
        ctx.me = self.me
        ctx.players = {p["pid"]: p for p in self.players}
        ctx.opts = dict(o)
        ctx.audio = SilentAudio()
        ctx.controls = ScriptControls()
        ctx.late = False
        ctx.is_host = True
        ctx.log = lambda m: None
        self.ctx = ctx
        self.outq = deque()
        self.client = Client(ctx)
        self.bots = {p["pid"]: Bot(self, p["pid"], random.Random(seed * 100 + p["pid"])) for p in self.players
                     if p["pid"] != self.me}
        self.freeze_bots = False
        self.bots_kill = bots_kill
        self.frame_ms = []
        self.update_ms = []
        self.draw_ms = []
        self.tick_ms = []
        self._grid = None

    # ---- plumbing
    def deliver(self, pid, msg):
        if pid == self.me:
            self.inbox.append(msg)

    def client_send(self, msg):
        self.outq.append(json.loads(json.dumps(msg)))

    def step(self, frames=1, draw=True):
        for _ in range(frames):
            while self.outq:
                self.srv.message(self.me, self.outq.popleft())
            for b in self.bots.values():
                b.act(DT)
            t0 = time.perf_counter()
            self.srv.tick(DT)
            self.tick_ms.append((time.perf_counter() - t0) * 1000)
            while self.inbox:
                self.client.message(self.inbox.popleft())
            t1 = time.perf_counter()
            self.client.update(DT)
            t2 = time.perf_counter()
            if draw:
                self.client.draw(self.screen)
            t3 = time.perf_counter()
            self.update_ms.append((t2 - t1) * 1000)
            self.draw_ms.append((t3 - t2) * 1000)
            self.frame_ms.append((t3 - t1) * 1000)
            self.ctx.audio.tick()

    def run(self, secs, draw=True):
        self.step(max(1, int(secs / DT)), draw)

    def shot(self, path):
        self.client.draw(self.screen)
        pygame.image.save(self.screen, path)

    def place(self, pid, x, y):
        """Teleport a player (server + the right client state)."""
        s = self.srv.seats[pid]
        if pid == self.me:
            self.srv.teleport(s, x, y)
        else:
            s.x, s.y = float(x), float(y)
            self.bots[pid].path.clear()
            self.bots[pid].wait = 999

    def path(self, a, b):
        """Coarse BFS path on a 24 px grid (for bots)."""
        G = 24
        o = self.office
        if self._grid is None:
            gw, gh = world.WW // G, world.WH // G
            self._grid = (gw, gh, bytearray(0 if not o.blocked(x * G + 12, y * G + 12) else 1
                                            for y in range(gh) for x in range(gw)))
        gw, gh, grid = self._grid
        sx, sy = int(a[0] // G), int(a[1] // G)
        tx, ty = int(b[0] // G), int(b[1] // G)
        prev = {(sx, sy): None}
        q = deque([(sx, sy)])
        while q:
            c = q.popleft()
            if c == (tx, ty):
                break
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (c[0] + dx, c[1] + dy)
                if 0 <= n[0] < gw and 0 <= n[1] < gh and n not in prev and not grid[n[1] * gw + n[0]]:
                    prev[n] = c
                    q.append(n)
        if (tx, ty) not in prev:
            return []
        out = []
        c = (tx, ty)
        while c is not None:
            out.append((c[0] * G + 12, c[1] * G + 12))
            c = prev[c]
        out.reverse()
        return out[1:] + [b]


def stats(ms):
    if not ms:
        return 0.0, 0.0, 0.0
    s = sorted(ms)
    return sum(s) / len(s), s[int(len(s) * 0.95)], s[-1]


def smoke(n=8, frames=420):
    """For tests: reveal -> play -> kill -> report -> meeting; returns timings and ok."""
    pygame.init()
    if pygame.display.get_surface() is None:
        pygame.display.set_mode((W, H))
    try:
        sim = Sim(n=n, seed=4, me_role="bug", opts={"discuss": 15, "vote": 30})
        sim.run(6.0)
        sim.frame_ms.clear()
        me = sim.srv.seats[1]
        o = sim.office
        r = o.rooms["office"]["rect"]
        sim.place(1, r[0] + 300, r[1] + 330)
        sim.run(0.5)
        ctl = sim.ctx.controls
        ctl.held = {"right"}
        sim.run(1.0)
        ctl.held = {"down"}
        sim.run(1.0)
        ctl.held = set()
        sim.step(frames)
        avg, p95, worst = stats(sim.frame_ms)
        victim = next(s for s in sim.srv.seats.values() if not s.bug)
        sim.place(victim.pid, me.x + 50, me.y)
        me.kill_cd = 0
        sim.client.cds["kill"] = 0
        sim.run(0.3)
        sim.client.do("kill")
        sim.run(1.0)
        ok = not victim.alive
        reporter = next(s for s in sim.srv.seats.values() if s.alive and not s.bug)
        reporter.x, reporter.y = me.x, me.y
        sim.srv.on_report(reporter, {"b": victim.pid})
        sim.run(8.0)
        ok = ok and sim.client.meeting is not None
        return {"ok": ok, "avg": avg, "p95": p95, "worst": worst}
    except Exception:
        import traceback
        return {"ok": False, "err": traceback.format_exc(), "avg": 0, "p95": 0, "worst": 0}
