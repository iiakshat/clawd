"""server.py - the host-side referee for Who's the Bug? (runs in the room thread, 60 ticks/s, never draws).

Authoritative for roles (each client learns only its own role, Bugs also learn each other), kills (range,
cooldown), bodies, tasks, sabotage, vents, meetings, votes and the win. Movement is client-authoritative: clients
report their own position ~25 times a second and the server only clamps absurd jumps.

Secrecy: a Team client is told who killed / who vented only when it could actually see it happen (a witness: in
vision range with a clear line of sight). Snapshots for the living Team never contain Bugs hiding in vents or
ghosts.
"""
import math
import random

from games.base import GameServer

from . import world
from .world import LOCKABLE

KILL_RANGE = 135          # px between feet (the client shows the button at 115)
REPORT_RANGE = 170
USE_RANGE = 130           # task spots (generous: client is stricter)
BUTTON_RANGE = 215
PANEL_RANGE = 130
VENT_RANGE = 100
VISION_TEAM, VISION_BUG, VISION_DARK = 430, 560, 140
SPEEDS = {"normal": 270.0, "fast": 345.0}
MELT_TIME = 40.0
DOOR_TIME = 10.0
SAB_CD, DOOR_CD = 30.0, 20.0
BUTTON_CD = 15.0
REVEAL_TIME = 5.5
INTRO_TIME, RESULT_TIME, EJECT_TIME, NOEJECT_TIME = 3.5, 5.0, 7.5, 4.0
OVER_TIME = 7.0
SNAP_EVERY = 2            # ticks (30 Hz)


def _int(v, default, allowed):
    try:
        v = int(v)
    except (TypeError, ValueError):
        return default
    return v if v in allowed else default


def _on(v, default):
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        if v.lower() in ("on", "true", "yes", "1"):
            return True
        if v.lower() in ("off", "false", "no", "0"):
            return False
    return default


def norm_opts(opts):
    o = opts or {}
    return {
        "bugs": _int(o.get("bugs"), 2, (1, 2, 3)),
        "kill_cd": _int(o.get("kill_cd"), 30, (20, 30, 45)),
        "discuss": _int(o.get("discuss"), 30, (15, 30, 60)),
        "vote": _int(o.get("vote"), 60, (30, 60, 90)),
        "tasks": _int(o.get("tasks"), 6, (4, 6, 8)),
        "confirm": _on(o.get("confirm"), True),
        "anon": _on(o.get("anon"), False),
        "speed": o.get("speed") if o.get("speed") in SPEEDS else "normal",
        "meetings": _int(o.get("meetings"), 1, (1, 2, 3)),
    }


class Seat:
    """One player's state on the server."""

    def __init__(self, p):
        self.pid, self.name, self.outfit = p["pid"], p.get("name", "Crab"), p.get("outfit") or {}
        self.role = "team"
        self.alive = True
        self.gone = False
        self.ejected = False
        self.x, self.y = 0.0, 0.0
        self.f, self.m = 1, 0
        self.last_t = 0.0
        self.seq = 0
        self.tasks = []
        self.done = set()
        self.kills = 0
        self.kill_cd = 0.0
        self.emergencies = 1
        self.vent = None
        self.vent_t = 0.0
        self.chat_t = -9.0

    @property
    def bug(self):
        return self.role == "bug"


class Server(GameServer):
    def __init__(self, room, players, opts):
        super().__init__(room, players, opts)
        self.o = norm_opts(opts)
        self.rng = random.Random((opts or {}).get("seed"))
        self.office = world.office()
        self.seats = {p["pid"]: Seat(p) for p in players}
        self.order = [p["pid"] for p in players]
        n = len(self.order)
        cap = 1 if n <= 5 else (2 if n <= 7 else 3)
        self.nbugs = max(1, min(self.o["bugs"], cap, max(1, n - 1)))
        self.parity = n >= 4                # with fewer (dev) players parity would end the game at once
        for pid in self.rng.sample(self.order, self.nbugs) if n else []:
            self.seats[pid].role = "bug"
        for i, pid in enumerate(self.order):
            s = self.seats[pid]
            s.x, s.y = self.office.seats[i % len(self.office.seats)]
            s.emergencies = self.o["meetings"]
            s.tasks = self._deal_tasks(self.o["tasks"])
        self.speed = SPEEDS[self.o["speed"]]
        self.t = 0.0
        self.ticks = 0
        self.phase = "reveal"
        self.phase_end = REVEAL_TIME
        self.mphase = None
        self.bodies = {}                    # victim pid -> (x, y)
        self.lights_out = False
        self.melt = None                    # seconds left or None
        self.melt_hold = {}                 # panel -> pid
        self.melt_both = 0.0
        self.closed = {}                    # door index -> seconds left
        self.sab_cd = 15.0
        self.door_cd = 10.0
        self.button_cd = BUTTON_CD
        self.meeting = None
        self.over = None
        self.ended = False
        self.started = False
        self._melt_sync = 0.0

    # ------------------------------------------------------------ helpers
    def _deal_tasks(self, n):
        by_type = {}
        for t in self.office.tasks:
            by_type.setdefault(t["type"], []).append(t["i"])
        types = list(by_type)
        self.rng.shuffle(types)
        out = []
        while len(out) < n and types:
            for typ in types:
                if len(out) >= n:
                    break
                choices = [i for i in by_type[typ] if i not in out]
                if choices:
                    out.append(self.rng.choice(choices))
            if len(out) < n and all(all(i in out for i in by_type[t]) for t in types):
                break
        return out

    def living(self, role=None):
        return [s for s in self.seats.values() if s.alive and not s.gone and (role is None or s.role == role)]

    def bug_pids(self):
        return [s.pid for s in self.seats.values() if s.bug]

    def progress(self):
        d = n = 0
        for s in self.seats.values():
            if s.role == "team" and not s.gone:
                n += len(s.tasks)
                d += len(s.done)
        return d, n

    def vision(self, s):
        if s.bug:
            return VISION_BUG
        return VISION_DARK if self.lights_out else VISION_TEAM

    def closed_doors(self):
        return [d for d, left in self.closed.items() if left > 0]

    def witness(self, s, x, y):
        """Could s see the point (x, y) right now?"""
        if s.gone:
            return False
        if not s.alive:
            return (s.x - x) ** 2 + (s.y - y) ** 2 < 800 ** 2
        if s.vent is not None:
            return False
        return self.office.can_see(s.x, s.y, x, y, self.vision(s), self.closed_doors())

    def send(self, pid, msg):
        s = self.seats.get(pid)
        if s and not s.gone:
            self.room.send(pid, msg)

    def bcast(self, msg):
        self.room.broadcast(msg)

    def teleport(self, s, x, y):
        s.x, s.y = float(x), float(y)
        s.seq += 1
        self.send(s.pid, {"t": "g.tp", "x": int(x), "y": int(y), "s": s.seq})

    def sab_state(self):
        return {"t": "g.sab", "lights": self.lights_out,
                "melt": None if self.melt is None else round(self.melt, 2),
                "held": sorted(self.melt_hold),
                "doors": {str(d): round(v, 2) for d, v in self.closed.items() if v > 0}}

    def send_cds(self, s):
        if s.bug:
            self.send(s.pid, {"t": "g.cds", "kill": round(max(0.0, s.kill_cd), 2),
                              "sab": round(max(0.0, self.sab_cd), 2), "door": round(max(0.0, self.door_cd), 2)})

    def init_msg(self, s):
        d, n = self.progress()
        msg = {"t": "g.init", "role": s.role, "nb": self.nbugs, "tasks": list(s.tasks), "done": sorted(s.done),
               "ph": self.phase, "pt": round(max(0.0, self.phase_end - self.t), 2), "alive": s.alive,
               "dead": [q.pid for q in self.seats.values() if not q.alive],
               "gone": [q.pid for q in self.seats.values() if q.gone],
               "pos": {str(q.pid): [int(q.x), int(q.y)] for q in self.seats.values()},
               "bodies": [[pid, int(x), int(y)] for pid, (x, y) in self.bodies.items()],
               "prog": [d, n], "em": s.emergencies, "opts": self.o, "seq": s.seq,
               "vis": [VISION_TEAM, VISION_BUG, VISION_DARK], "speed": self.speed,
               "names": {str(q.pid): q.name for q in self.seats.values()}}
        if s.bug:
            msg["bugs"] = self.bug_pids()
            msg["kcd"] = round(max(0.0, s.kill_cd), 2)
        msg.update({k: v for k, v in self.sab_state().items() if k != "t"})
        return msg

    # ------------------------------------------------------------ framework hooks
    def join(self, player):
        return False

    def leave(self, pid):
        s = self.seats.get(pid)
        if not s or s.gone:
            return
        s.gone = True
        s.alive = False
        s.vent = None
        for k in [k for k, v in self.melt_hold.items() if v == pid]:
            del self.melt_hold[k]
        if self.meeting:
            self.meeting["votes"].pop(pid, None)
        self.bcast({"t": "g.left", "pid": pid})
        d, n = self.progress()
        self.bcast({"t": "g.prog", "d": d, "n": n})
        if self.phase in ("play", "meeting", "reveal"):
            self.check_win()
            if self.phase == "meeting" and self.mphase == "vote":
                self._maybe_all_voted()

    def message(self, pid, msg):
        s = self.seats.get(pid)
        if not s or s.gone or self.phase == "over":
            return
        t = msg.get("t")
        h = getattr(self, "on_" + str(t)[2:], None) if isinstance(t, str) and t.startswith("g.") else None
        if h:
            h(s, msg)

    # ------------------------------------------------------------ client messages
    def on_hi(self, s, msg):
        self.send(s.pid, self.init_msg(s))

    def on_p(self, s, msg):
        if self.phase not in ("play",) and not (self.phase == "meeting" and not s.alive):
            return
        if s.vent is not None or msg.get("s") != s.seq:
            return
        try:
            x, y = float(msg["x"]), float(msg["y"])
        except (KeyError, TypeError, ValueError):
            return
        if not (math.isfinite(x) and math.isfinite(y)):
            return
        x = min(max(x, 0.0), world.WW - 1.0)
        y = min(max(y, 0.0), world.WH - 1.0)
        dt = max(0.02, self.t - s.last_t)
        lim = self.speed * (1.35 if not s.alive else 1.0) * dt * 1.6 + 60
        dx, dy = x - s.x, y - s.y
        d = math.hypot(dx, dy)
        if d > lim:
            x, y = s.x + dx / d * lim, s.y + dy / d * lim
        s.x, s.y = x, y
        s.f = 1 if msg.get("f", 1) >= 0 else -1
        s.m = 1 if msg.get("m") else 0
        s.last_t = self.t

    def on_kill(self, s, msg):
        if self.phase != "play" or not s.alive or not s.bug or s.vent is not None or s.kill_cd > 0:
            return
        v = self.seats.get(msg.get("v"))
        if not v or not v.alive or v.gone or v.bug or v.vent is not None:
            return
        if math.hypot(v.x - s.x, v.y - s.y) > KILL_RANGE:
            return
        kx, ky = s.x, s.y
        bx, by = v.x, v.y
        v.alive = False
        self.bodies[v.pid] = (bx, by)
        s.kills += 1
        s.kill_cd = float(self.o["kill_cd"])
        for k in [k for k, h in self.melt_hold.items() if h == v.pid]:
            del self.melt_hold[k]
        side = -1 if kx < bx else 1
        nx, ny = self.office.free_spot(bx + side * 26, by, self.closed_doors())
        self.teleport(s, nx, ny)
        s.f = -side
        full = {"t": "g.kill", "v": v.pid, "k": s.pid, "x": int(bx), "y": int(by), "kx": int(kx), "ky": int(ky)}
        bare = {"t": "g.kill", "v": v.pid, "x": int(bx), "y": int(by)}
        for q in self.seats.values():
            if q.gone:
                continue
            if q is s or q is v or q.bug or self.witness(q, bx, by):
                self.send(q.pid, full)
            else:
                self.send(q.pid, bare)
        self.send_cds(s)
        self.room.log(f"kill {s.pid} -> {v.pid}")
        self.check_win()

    def on_report(self, s, msg):
        if self.phase != "play" or not s.alive:
            return
        b = msg.get("b")
        if b not in self.bodies:
            return
        bx, by = self.bodies[b]
        if math.hypot(bx - s.x, by - s.y) > REPORT_RANGE:
            return
        self.start_meeting(s, "body", b)

    def on_emergency(self, s, msg):
        if self.phase != "play" or not s.alive or s.emergencies <= 0 or self.melt is not None or self.button_cd > 0:
            return
        if s.vent is not None:
            return
        bx, by = self.office.button
        if math.hypot(bx - s.x, by - s.y) > BUTTON_RANGE:
            return
        s.emergencies -= 1
        self.start_meeting(s, "button", None)

    def on_task(self, s, msg):
        if self.phase != "play" or s.bug or s.gone:
            return
        i = msg.get("i")
        if i not in s.tasks or i in s.done:
            return
        t = self.office.tasks[i]
        if math.hypot(t["x"] - s.x, t["y"] - s.y) > USE_RANGE + (80 if not s.alive else 0):
            return
        s.done.add(i)
        self.send(s.pid, {"t": "g.tdone", "i": i})
        d, n = self.progress()
        self.bcast({"t": "g.prog", "d": d, "n": n})
        self.check_win()

    def on_sab(self, s, msg):
        if self.phase != "play" or not s.alive or not s.bug:
            return
        k = msg.get("k")
        if k in ("lights", "melt"):
            if self.sab_cd > 0 or self.lights_out or self.melt is not None:
                return
            if k == "lights":
                self.lights_out = True
            else:
                self.melt = MELT_TIME
                self.melt_hold = {}
                self.melt_both = 0.0
            self.sab_cd = SAB_CD
            self.bcast(self.sab_state())
            self.bcast({"t": "g.alarm", "k": k})
        elif k == "doors":
            r = msg.get("r")
            if self.door_cd > 0 or r not in LOCKABLE:
                return
            for d in self.office.room_doors.get(r, []):
                self.closed[d] = DOOR_TIME
            self.door_cd = DOOR_CD
            self.bcast(self.sab_state())
            self.bcast({"t": "g.alarm", "k": "doors", "r": r})
        else:
            return
        for q in self.living("bug"):
            self.send_cds(q)

    def on_fix(self, s, msg):
        if self.phase != "play" or not s.alive or msg.get("k") != "lights" or not self.lights_out:
            return
        px_, py_ = self.office.panels["lights"]
        if math.hypot(px_ - s.x, py_ + 40 - s.y) > PANEL_RANGE + 40:
            return
        self.lights_out = False
        self.bcast(self.sab_state())
        self.bcast({"t": "g.fixed", "k": "lights", "by": s.pid})

    def on_hold(self, s, msg):
        if self.phase != "play" or self.melt is None:
            return
        p = msg.get("p")
        if p not in ("meltA", "meltB"):
            return
        if msg.get("on") and s.alive:
            px_, py_ = self.office.panels[p]
            if math.hypot(px_ - s.x, py_ + 40 - s.y) > PANEL_RANGE + 40:
                return
            self.melt_hold[p] = s.pid
        elif self.melt_hold.get(p) == s.pid:
            del self.melt_hold[p]
        self.bcast(self.sab_state())

    def on_vent(self, s, msg):
        if self.phase != "play" or not s.alive or not s.bug or self.t - s.vent_t < 0.45:
            return
        a = msg.get("a")
        vents = self.office.vents
        if a == "in" and s.vent is None:
            best = min(vents, key=lambda v: (v["x"] - s.x) ** 2 + (v["y"] - s.y) ** 2)
            if math.hypot(best["x"] - s.x, best["y"] - s.y) > VENT_RANGE:
                return
            s.vent = best["i"]
            s.vent_t = self.t
            s.x, s.y = best["x"], best["y"]
            for k in [k for k, h in self.melt_hold.items() if h == s.pid]:
                del self.melt_hold[k]
            self.send(s.pid, {"t": "g.vent", "v": s.vent})
            self._vent_fx(s, best, 1)
        elif a == "go" and s.vent is not None:
            j = msg.get("v")
            if j not in self.office.vent_links.get(s.vent, []):
                return
            s.vent = j
            s.vent_t = self.t
            s.x, s.y = vents[j]["x"], vents[j]["y"]
            self.send(s.pid, {"t": "g.vent", "v": j})
        elif a == "out" and s.vent is not None:
            v = vents[s.vent]
            s.vent = None
            s.vent_t = self.t
            self.send(s.pid, {"t": "g.vent", "v": None})
            self.teleport(s, v["x"], v["y"] + 4)
            self._vent_fx(s, v, 0)

    def _vent_fx(self, s, v, entering):
        msg = {"t": "g.vfx", "x": v["x"], "y": v["y"], "in": entering, "k": s.pid}
        for q in self.seats.values():
            if q is s or q.gone:
                continue
            if q.bug or self.witness(q, v["x"], v["y"]):
                self.send(q.pid, msg)

    def on_vote(self, s, msg):
        m = self.meeting
        if self.phase != "meeting" or self.mphase != "vote" or not s.alive or s.pid in m["votes"]:
            return
        v = msg.get("v")
        if v != -1:
            q = self.seats.get(v)
            if not q or not q.alive or q.gone:
                return
        m["votes"][s.pid] = v
        self.bcast({"t": "g.voted", "pid": s.pid})
        self._maybe_all_voted()

    def on_chat(self, s, msg):
        text = " ".join(str(msg.get("x", "")).split())[:120]
        if not text or self.t - s.chat_t < 0.5:
            return
        s.chat_t = self.t
        if not s.alive:
            out = {"t": "g.chat", "pid": s.pid, "x": text, "g": 1}
            for q in self.seats.values():
                if not q.alive and not q.gone:
                    self.send(q.pid, out)
        elif self.phase == "meeting":
            self.bcast({"t": "g.chat", "pid": s.pid, "x": text, "g": 0})

    # ------------------------------------------------------------ meetings
    def start_meeting(self, caller, why, body):
        self.phase = "meeting"
        self.mphase = "intro"
        self.phase_end = self.t + INTRO_TIME
        self.lights_out = False
        self.melt = None
        self.melt_hold = {}
        self.closed = {}
        seats = {}
        i = 0
        for pid in self.order:
            s = self.seats[pid]
            s.vent = None
            if s.alive and not s.gone:
                x, y = self.office.seats[i % len(self.office.seats)]
                i += 1
                seats[str(pid)] = [x, y]
                self.teleport(s, x, y)
                s.f = 1 if x < self.office.button[0] else -1
        self.meeting = {"by": caller.pid, "why": why, "body": body, "votes": {}}
        self.bcast(self.sab_state())
        self.bcast({"t": "g.meet", "by": caller.pid, "why": why, "body": body, "seats": seats,
                    "dead": [q.pid for q in self.seats.values() if not q.alive], "t2": INTRO_TIME})

    def _mphase(self, ph, secs):
        self.mphase = ph
        self.phase_end = self.t + secs
        self.bcast({"t": "g.mph", "ph": ph, "t2": secs})

    def _maybe_all_voted(self):
        m = self.meeting
        if not m or self.mphase != "vote":
            return
        voters = [s.pid for s in self.living()]
        if all(pid in m["votes"] for pid in voters):
            self.phase_end = min(self.phase_end, self.t + 1.0)

    def _tally(self):
        m = self.meeting
        live = {s.pid for s in self.living()}
        votes = {v: t for v, t in m["votes"].items() if v in live}
        counts = {}
        for v, t in votes.items():
            counts[t] = counts.get(t, 0) + 1
        ej = None
        tie = False
        if counts:
            top = max(counts.values())
            leaders = [t for t, c in counts.items() if c == top]
            if len(leaders) > 1:
                tie = True
            elif leaders[0] != -1 and leaders[0] in live:
                ej = leaders[0]
        msg = {"t": "g.res", "ej": ej, "tie": tie}
        if self.o["anon"]:
            msg["counts"] = {str(t): c for t, c in counts.items()}
        else:
            by = {}
            for v, t in votes.items():
                by.setdefault(str(t), []).append(v)
            msg["by"] = by
        msg["bug"] = None
        msg["left"] = None
        if ej is not None:
            s = self.seats[ej]
            s.alive = False
            s.ejected = True
            if self.o["confirm"]:
                msg["bug"] = s.bug
                msg["left"] = len(self.living("bug"))
        m["ej"] = ej
        self.bcast(msg)
        return ej

    def _end_meeting(self):
        self.meeting = None
        self.mphase = None
        self.phase = "play"
        self.bodies = {}
        self.button_cd = BUTTON_CD
        for s in self.seats.values():
            if s.bug and s.alive:
                s.kill_cd = float(self.o["kill_cd"])
        self.sab_cd = max(self.sab_cd, 10.0)
        self.door_cd = max(self.door_cd, 8.0)
        self.bcast({"t": "g.mend"})
        for s in self.living("bug"):
            self.send_cds(s)

    # ------------------------------------------------------------ win
    def check_win(self):
        if self.phase == "over":
            return True
        bugs, team = self.living("bug"), self.living("team")
        if not bugs:
            self.finish("team", "bugs_out")
        elif not team or (self.parity and len(bugs) >= len(team)):
            self.finish("bugs", "parity")
        else:
            d, n = self.progress()
            if n > 0 and d >= n:
                self.finish("team", "tasks")
            else:
                return False
        return True

    def finish(self, side, why):
        if self.phase == "over":
            return
        if self.phase == "meeting" and self.mphase in ("result", "eject") and why != "meltdown":
            # let the ejection cinematic play first; _tick_meeting comes back here
            self.pending_win = (side, why)
            return
        self.phase = "over"
        self.phase_end = self.t + OVER_TIME
        stats = {}
        for s in self.seats.values():
            stats[str(s.pid)] = [s.kills, len(s.done), len(s.tasks), s.alive and not s.gone]
        winners = [s for s in self.seats.values() if (s.role == "team") == (side == "team") and not s.gone]
        mvp = None
        if winners:
            if side == "team":
                best = max(winners, key=lambda s: (len(s.done), s.alive))
                mvp = best.pid if len(best.done) > 0 else None
            else:
                best = max(winners, key=lambda s: (s.kills, s.alive))
                mvp = best.pid if best.kills > 0 else None
        self.over = {"win": side, "why": why, "mvp": mvp}
        self.bcast({"t": "g.over", "win": side, "why": why, "bugs": self.bug_pids(), "stats": stats, "mvp": mvp})

    def results(self):
        side = self.over["win"]
        mvp = self.over["mvp"]
        rows = []
        for s in self.seats.values():
            won = (s.role == "team") == (side == "team")
            pts = (2 if won else 0) + (1 if s.pid == mvp else 0)
            rows.append({"pid": s.pid, "name": s.name + (" (left)" if s.gone else ""),
                         "values": ["Bug" if s.bug else "Team", s.kills if s.bug else "-",
                                    f"{len(s.done)}/{len(s.tasks)}" if not s.bug else "-",
                                    "Yes" if (s.alive and not s.gone) else ("Ejected" if s.ejected else "No")],
                         "points": pts if not s.gone else 0, "winner": won and not s.gone,
                         "_k": (won, pts, s.kills, len(s.done))})
        rows.sort(key=lambda r: r.pop("_k"), reverse=True)
        why = {"tasks": "All tasks done", "bugs_out": "Every Bug was caught", "parity": "The Bugs took over",
               "meltdown": "The servers melted down"}.get(self.over["why"], "")
        return {"title": "Who's the Bug?",
                "winner": ("The Team wins!" if side == "team" else "The Bugs win!") + (f" {why}." if why else ""),
                "columns": ["Role", "Kills", "Tasks", "Survived"], "rows": rows}

    # ------------------------------------------------------------ tick
    def tick(self, dt):
        self.t += dt
        self.ticks += 1
        if not self.started:
            self.started = True
            for s in self.seats.values():
                self.send(s.pid, self.init_msg(s))
        if self.phase == "over":
            if not self.ended and self.t >= self.phase_end:
                self.ended = True
                self.room.end(self.results())
            return
        if self.phase == "reveal":
            if self.t >= self.phase_end:
                self.phase = "play"
                for s in self.seats.values():
                    if s.bug:
                        s.kill_cd = min(float(self.o["kill_cd"]), 15.0)
                self.bcast({"t": "g.phase", "ph": "play"})
                for s in self.living("bug"):
                    self.send_cds(s)
        elif self.phase == "play":
            self._tick_play(dt)
        elif self.phase == "meeting":
            self._tick_meeting()
        if self.phase in ("play", "meeting") and self.ticks % SNAP_EVERY == 0:
            self._snapshots()

    def _tick_play(self, dt):
        for s in self.seats.values():
            if s.bug and s.alive and s.kill_cd > 0:
                s.kill_cd -= dt
        self.sab_cd = max(0.0, self.sab_cd - dt)
        self.door_cd = max(0.0, self.door_cd - dt)
        self.button_cd = max(0.0, self.button_cd - dt)
        if self.closed:
            changed = False
            for d in list(self.closed):
                self.closed[d] -= dt
                if self.closed[d] <= 0:
                    del self.closed[d]
                    changed = True
            if changed:
                self.bcast(self.sab_state())
        if self.melt is not None:
            self.melt -= dt
            for p, pid in list(self.melt_hold.items()):
                s = self.seats.get(pid)
                px_, py_ = self.office.panels[p]
                if not s or not s.alive or s.gone or math.hypot(px_ - s.x, py_ + 40 - s.y) > PANEL_RANGE + 60:
                    del self.melt_hold[p]
                    self.bcast(self.sab_state())
            if len(self.melt_hold) == 2 and len(set(self.melt_hold.values())) == 2:
                self.melt_both += dt
                if self.melt_both >= 0.6:
                    self.melt = None
                    self.melt_hold = {}
                    self.bcast(self.sab_state())
                    self.bcast({"t": "g.fixed", "k": "melt"})
                    return
            else:
                self.melt_both = 0.0
            if self.melt <= 0:
                self.melt = 0.0
                self.bcast(self.sab_state())
                self.finish("bugs", "meltdown")
                return
            self._melt_sync += dt
            if self._melt_sync >= 1.0:
                self._melt_sync = 0.0
                self.bcast(self.sab_state())

    def _tick_meeting(self):
        if self.t < self.phase_end:
            return
        ph = self.mphase
        if ph == "intro":
            self._mphase("discuss", self.o["discuss"])
        elif ph == "discuss":
            self._mphase("vote", self.o["vote"])
        elif ph == "vote":
            self._tally()
            self.pending_win = None
            self._mphase("result", RESULT_TIME)
        elif ph == "result":
            ej = self.meeting.get("ej")
            self._mphase("eject", EJECT_TIME if ej is not None else NOEJECT_TIME)
        elif ph == "eject":
            pending = getattr(self, "pending_win", None)
            self.pending_win = None
            self.mphase = "done"
            if pending:
                self.finish(*pending)
                return
            if not self.check_win():
                self._end_meeting()

    def _snapshots(self):
        team, bug, ghost = [], [], []
        for s in self.seats.values():
            if s.gone:
                continue
            e = [s.pid, int(s.x), int(s.y), s.f, s.m]
            if s.alive:
                if s.vent is None:
                    team.append(e + [0])
                    ghost.append(e + [0])
                    bug.append(e + [0])
                else:
                    bug.append(e + [2])
            else:
                ghost.append(e + [1])
        msgs = {"team": {"t": "g.s", "p": team}, "bug": {"t": "g.s", "p": bug}, "ghost": {"t": "g.s", "p": ghost}}
        for s in self.seats.values():
            if s.gone:
                continue
            key = "ghost" if not s.alive else ("bug" if s.bug else "team")
            self.room.send(s.pid, msgs[key])
