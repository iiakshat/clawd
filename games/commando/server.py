"""server.py - Clawd Commandos on the host: health, damage, deaths, pickups, projectiles, explosions, barrels,
bots and score. Players move their own crab (client-authoritative) and report it ~30 times a second.

Messages (client -> server):
    g.hi                                  please send me the full state (sent once by every Client)
    g.st   s=[x, y, vx, vy, aim_deg, flags, wid]
    g.fire w, x, y, a=[deg*10...], c=client projectile id, rt=render time (server clock) for lag compensation
    g.melee a                             g.nade x, y, vx, vy, c      g.pick i      g.slot s
Server -> clients: g.init, g.s (snapshot), g.ev (batched events), g.sc (scores), g.you (my loadout),
    g.kb (knockback for my crab), g.over (end-of-match moment). See the event list in Server.flush().
"""
import math
import random
from collections import deque

from ..base import GameServer
from . import level as L
from .bots import Brain
from .consts import (ARMOR_ABSORB, ARMOR_MAX, ASSIST_MIN, ASSIST_WINDOW, BARREL, BOT_NAMES, BURN_DPS, BURN_TIME,
                     COUNTDOWN, DROP_TTL, END_SHOW, F_BURN, F_CROUCH, F_DEAD, F_FIRE, F_JET, F_LEFT, F_PROT,
                     FLAME_LIFE, GUN_Y, GUN_Y_CROUCH, HB_W, HEAD, HEAD_CROUCH, HP_MAX, ITEM_RESPAWN, MELEE_BACKSTAB,
                     MELEE_COOLDOWN, MELEE_DMG, MELEE_RANGE, MULTI, MULTI_WINDOW, NADE, NADES_MAX, NADES_START,
                     PH, PH_CROUCH, PROJ, PROTECT, RESPAWN, STREAKS, TEAM_NAME, WEAPONS, WORLD_H, WORLD_W, F_GROUND, GUN_X)
from .physics import Body, step as phys_step

SNAP_EVERY = 2          # ticks (60 / 2 = 30 snapshots a second)
SCORE_EVERY = 1.0


def ray_box(ox, oy, dx, dy, x0, y0, x1, y1):
    """Entry distance of the ray into the box, or None."""
    tmin, tmax = 0.0, 1e9
    if abs(dx) < 1e-9:
        if ox < x0 or ox > x1:
            return None
    else:
        a, b = (x0 - ox) / dx, (x1 - ox) / dx
        if a > b:
            a, b = b, a
        tmin, tmax = max(tmin, a), min(tmax, b)
    if abs(dy) < 1e-9:
        if oy < y0 or oy > y1:
            return None
    else:
        a, b = (y0 - oy) / dy, (y1 - oy) / dy
        if a > b:
            a, b = b, a
        tmin, tmax = max(tmin, a), min(tmax, b)
    return tmin if tmin <= tmax else None


class Fighter:
    def __init__(self, pid, name, outfit, bot=False, team=0):
        self.pid, self.name, self.outfit, self.bot, self.team = pid, name, outfit or {}, bot, team
        self.x = self.y = 0.0
        self.vx = self.vy = 0.0
        self.aim = 0.0
        self.face = 1
        self.crouch = False
        self.flags = 0
        self.wid = "pi"
        self.alive = False
        self.respawn_t = 0.0
        self.protect = 0.0
        self.hp = HP_MAX
        self.armor = 0
        self.slots = ["pi", None]          # weapon ids (humans keep their own ammo; bots use self.ammo)
        self.ammo = {}                     # bots: wid -> [mag, reserve]
        self.sel = 0
        self.nades = NADES_START
        self.kills = self.deaths = self.assists = self.score = 0
        self.streak = self.best = self.hs = self.shots = self.hits = 0
        self.dmg_from = {}
        self.hist = deque(maxlen=48)       # (t, x, y, crouch)
        self.burn = 0.0
        self.burn_by = None
        self.burn_acc = 0.0
        self.multi_n = 0
        self.multi_t = -99.0
        self.last_fire = {}
        self.last_melee = -9.0
        self.body = Body() if bot else None
        self.brain = None
        self.reload_t = 0.0
        self.spin = 0.0
        self.fire_cd = 0.0
        self.firing = False
        self.left = False

    def box(self, x=None, y=None, crouch=None):
        x = self.x if x is None else x
        y = self.y if y is None else y
        h = PH_CROUCH if (self.crouch if crouch is None else crouch) else PH
        return x - HB_W / 2, y - h, x + HB_W / 2, y

    def pos_at(self, t):
        """Where this fighter was at server time t (lag compensation), from the history."""
        h = self.hist
        if t is None or not h or t >= h[-1][0]:
            return self.x, self.y, self.crouch
        prev = None
        for e in reversed(h):
            if e[0] <= t:
                if prev is None:
                    return e[1], e[2], e[3]
                span = prev[0] - e[0]
                k = (t - e[0]) / span if span > 1e-6 else 0.0
                return e[1] + (prev[1] - e[1]) * k, e[2] + (prev[2] - e[2]) * k, e[3]
            prev = e
        e = h[0]
        return e[1], e[2], e[3]

    def gun(self):
        return self.x + self.face * GUN_X, self.y - (GUN_Y_CROUCH if self.crouch else GUN_Y)


class Server(GameServer):
    def __init__(self, room, players, opts):
        super().__init__(room, players, opts)
        self.lv = L.get()
        self.rng = random.Random()
        self.teams = opts.get("mode", "ffa") == "teams"
        kl = _int(opts.get("kills"), 20)
        self.kill_limit = kl * 2 if self.teams else kl
        self.time_limit = _int(opts.get("time"), 8) * 60.0
        self.skill = opts.get("skill", "normal") if opts.get("skill") in ("easy", "normal", "hard") else "normal"
        self.t = 0.0
        self.phase = "count"
        self.phase_t = COUNTDOWN
        self.play_t = 0.0
        self.f = {}
        self.gone = {}                      # fighters who left (kept for the results)
        self.team_kills = {1: 0, 2: 0}
        for p in players:
            self.add(p["pid"], p.get("name", "Crab"), p.get("outfit"), bot=False)
        nb = max(0, min(10, _int(opts.get("bots"), 2)))
        names = list(BOT_NAMES)
        self.rng.shuffle(names)
        import outfit as _outfit
        orng = random.Random(self.rng.random())
        for i in range(nb):
            b = self.add(-(i + 1), names[i % len(names)], _outfit.random_outfit(orng), bot=True)
            b.brain = Brain(self, b, self.skill)
        self.items = [{"kind": k, "x": x, "y": y, "up": True, "t": 0.0} for k, x, y in self.lv.items]
        self.drops = {}
        self.barrels = [{"x": x, "y": y, "hp": BARREL["hp"], "alive": True, "t": 0.0, "owner": None, "boom": -1.0,
                         "wid": "br"} for x, y in self.lv.barrels]
        self.proj = {}
        self.flames = []
        self.events = []
        self.next_id = 1
        self.ticks = 0
        self.score_dirty = True
        self.score_t = 0.0
        self.first_blood = False
        self.over_t = None
        self.results = None
        self.ended = False
        for f in self.f.values():
            self.respawn(f, quiet=True)

    # ------------------------------------------------------------ roster
    def add(self, pid, name, outfit, bot=False):
        team = 0
        if self.teams:
            red = sum(1 for g in self.f.values() if g.team == 1)
            blue = sum(1 for g in self.f.values() if g.team == 2)
            team = 1 if red <= blue else 2
        f = Fighter(pid, name, outfit, bot, team)
        self.f[pid] = f
        return f

    def join(self, player):
        if self.phase == "over":
            return False
        pid = player["pid"]
        self.players[pid] = player
        f = self.add(pid, player.get("name", "Crab"), player.get("outfit"), bot=False)
        f.respawn_t = 1.0
        self.events.append(["j", pid, f.name, f.outfit, f.team, 0])
        self.score_dirty = True
        return True

    def leave(self, pid):
        f = self.f.pop(pid, None)
        self.players.pop(pid, None)
        if f:
            self.gone[pid] = f
            self.events.append(["l", pid])
            self.score_dirty = True

    def humans(self):
        return [f for f in self.f.values() if not f.bot]

    # ------------------------------------------------------------ messages
    def message(self, pid, msg):
        f = self.f.get(pid)
        if f is None:
            return
        t = msg.get("t")
        if t == "g.st":
            s = msg.get("s")
            if not isinstance(s, list) or len(s) < 7 or not f.alive:
                return
            try:
                x, y, vx, vy, aim, flags = (float(s[0]), float(s[1]), float(s[2]), float(s[3]), float(s[4]),
                                            int(s[5]))
            except (TypeError, ValueError):
                return
            f.x = min(WORLD_W, max(0.0, x))
            f.y = min(WORLD_H + 200, max(-200.0, y))
            f.vx, f.vy = vx, vy
            f.aim = math.radians(aim)
            f.crouch = bool(flags & F_CROUCH)
            f.face = -1 if flags & F_LEFT else 1
            f.flags = flags & ~(F_DEAD | F_PROT | F_BURN)
            if s[6] in WEAPONS and s[6] in f.slots:
                f.wid = s[6]
                f.sel = f.slots.index(s[6])
            f.hist.append((self.t, f.x, f.y, f.crouch))
        elif t == "g.hi":
            self.send_init(pid)
        elif t == "g.fire":
            self.on_fire(f, msg)
        elif t == "g.melee":
            self.melee(f, _num(msg.get("a"), 0.0))
        elif t == "g.nade":
            self.throw(f, _num(msg.get("x"), f.x), _num(msg.get("y"), f.y - 20), _num(msg.get("vx"), 0.0),
                       _num(msg.get("vy"), 0.0), msg.get("c"))
        elif t == "g.pick":
            self.pick(f, msg.get("i"))
        elif t == "g.slot":
            s = msg.get("s")
            if s in (0, 1) and f.slots[s]:
                f.sel = s
                f.wid = f.slots[s]

    def send_init(self, pid):
        f = self.f.get(pid)
        roster = [[g.pid, g.name, g.outfit, g.team, 1 if g.bot else 0, 1 if g.alive else 0, round(g.x), round(g.y)]
                  for g in self.f.values()]
        self.room.send(pid, {"t": "g.init", "me": pid, "teams": self.teams, "kl": self.kill_limit,
                             "tl": self.time_limit, "tm": round(self.t, 3), "phase": self.phase,
                             "pt": round(self.phase_t, 2), "left": round(self.time_left(), 1), "f": roster,
                             "it": [1 if it["up"] else 0 for it in self.items],
                             "dr": [[i, d["wid"], round(d["x"]), round(d["y"])] for i, d in self.drops.items()],
                             "br": [1 if b["alive"] else 0 for b in self.barrels],
                             "sc": self.score_rows(), "ts": [self.team_kills[1], self.team_kills[2]],
                             "names": {str(k): g.name for k, g in self.gone.items()}})
        if f:
            self.send_loadout(f)

    def send_loadout(self, f):
        if f.bot:
            return
        w = [[wid, WEAPONS[wid]["mag"], WEAPONS[wid]["reserve"]] if wid else None for wid in f.slots]
        self.room.send(f.pid, {"t": "g.you", "reset": 1, "w": w, "s": f.sel, "g": f.nades})

    # ------------------------------------------------------------ the loop
    def tick(self, dt):
        if self.ended:
            return
        self.t += dt
        self.ticks += 1
        if self.phase == "count":
            self.phase_t -= dt
            if self.phase_t <= 0:
                self.phase = "play"
                self.events.append(["ph", "play", 0])
        elif self.phase == "play":
            self.play_t += dt
            if self.play_t >= self.time_limit:
                self.finish("time")
        elif self.phase == "over":
            self.over_t -= dt
            if self.over_t <= 0:
                self.ended = True
                self.room.end(self.results)
                return
        for f in list(self.f.values()):
            self.update_fighter(f, dt)
        self.update_projectiles(dt)
        self.update_flames(dt)
        self.update_barrels(dt)
        self.update_items(dt)
        if self.ticks % SNAP_EVERY == 0:
            self.snapshot()
        self.score_t -= dt
        if self.score_dirty and self.score_t <= 0:
            self.send_scores()
        self.flush()

    def flush(self):
        """One g.ev message per tick with everything that happened. Event lists (first item = kind):
        sh pid wid x y [deg*10] [dist]  | pr id kind x y vx vy owner cid | bo id x y vx vy | px id
        ex x y radius kind | h victim attacker dmg x y dx dy hs wid | k victim killer wid hs expl x y dx dy
        sp pid x y | it i up | dr id wid x y | dx id | br i alive | an pid text | ml pid deg*10
        j pid name outfit team bot | l pid | ph phase t | nd pid (threw a grenade)"""
        if self.events:
            self.room.broadcast({"t": "g.ev", "e": self.events})
            self.events = []

    def snapshot(self):
        ps = []
        for f in self.f.values():
            if f.alive:
                fl = f.flags | (F_PROT if f.protect > 0 else 0) | (F_BURN if f.burn > 0 else 0)
                ps.append([f.pid, round(f.x, 1), round(f.y, 1), round(f.vx), round(f.vy),
                           round(math.degrees(f.aim)) % 360, fl, f.wid, max(0, math.ceil(f.hp)), round(f.armor)])
            else:
                ps.append([f.pid, round(f.x), round(f.y), 0, 0, 0, F_DEAD, f.wid, 0, 0])
        rs = [[p["id"], p["kind"], round(p["x"], 1), round(p["y"], 1), round(p["vx"]), round(p["vy"])]
              for p in self.proj.values()]
        self.room.broadcast({"t": "g.s", "tm": round(self.t, 3), "p": ps, "r": rs,
                             "left": round(self.time_left(), 1)})

    def time_left(self):
        if self.phase == "count":
            return self.time_limit
        return max(0.0, self.time_limit - self.play_t)

    def score_rows(self):
        out = []
        for f in list(self.f.values()) + list(self.gone.values()):
            acc = round(100 * f.hits / f.shots) if f.shots else 0
            out.append([f.pid, f.kills, f.deaths, f.assists, f.score, f.streak, f.hs, acc, f.team,
                        1 if f.pid in self.gone else 0])
        return out

    def send_scores(self):
        self.score_dirty = False
        self.score_t = SCORE_EVERY
        self.room.broadcast({"t": "g.sc", "r": self.score_rows(), "ts": [self.team_kills[1], self.team_kills[2]],
                             "left": round(self.time_left(), 1)})

    # ------------------------------------------------------------ fighters
    def update_fighter(self, f, dt):
        if not f.alive:
            f.respawn_t -= dt
            if f.respawn_t <= 0 and self.phase != "over":
                self.respawn(f)
            return
        if f.protect > 0:
            f.protect -= dt
        if f.burn > 0:
            f.burn -= dt
            f.burn_acc += BURN_DPS * dt
            if f.burn_acc >= 3.0:
                amt, f.burn_acc = f.burn_acc, 0.0
                self.damage(f, amt, f.burn_by, "ft", hx=f.x, hy=f.y - 16, burn=True)
                if not f.alive:
                    return
        if f.bot:
            self.update_bot(f, dt)
            if self.ticks % 2 == 0:
                f.hist.append((self.t, f.x, f.y, f.crouch))
        if f.y > WORLD_H + 60:
            self.damage(f, 999, f.pid, "fall")

    def update_bot(self, f, dt):
        b = f.body
        inp = f.brain.think(dt)
        wid = f.slots[f.sel] or "pi"
        slow = WEAPONS[wid].get("slow", 1.0) if f.firing else 1.0
        phys_step(b, self.lv, dt, left=inp["left"], right=inp["right"], jump=inp["jump"], jet=inp["jet"],
                  down=inp["down"], slow=slow)
        f.x, f.y, f.vx, f.vy, f.crouch = b.x, b.y, b.vx, b.vy, b.crouch
        f.aim = inp["aim"]
        f.face = -1 if math.cos(f.aim) < 0 else 1
        f.wid = wid
        flags = (F_LEFT if f.face < 0 else 0) | (F_CROUCH if b.crouch else 0) | (F_JET if b.jet else 0) | (
            F_GROUND if b.ground else 0)
        # weapon handling
        W = WEAPONS[wid]
        mag = f.ammo.setdefault(wid, [W["mag"], W["reserve"]])
        f.fire_cd -= dt
        f.firing = False
        if f.reload_t > 0:
            f.reload_t -= dt
            flags |= 256
            if f.reload_t <= 0:
                need = W["mag"] - mag[0]
                take = need if mag[1] < 0 else min(need, mag[1])
                mag[0] += take
                if mag[1] >= 0:
                    mag[1] -= take
        elif inp["fire"] and self.phase == "play":
            if W.get("spin"):
                f.spin = min(W["spin"], f.spin + dt)
            if not W.get("spin") or f.spin >= W["spin"]:
                if mag[0] > 0 and f.fire_cd <= 0:
                    f.fire_cd = 1.0 / W["rate"]
                    mag[0] -= 1
                    self.bot_shoot(f, wid)
                    f.firing = True
                    flags |= F_FIRE
                elif mag[0] <= 0:
                    self.start_reload(f, wid)
            if W.get("spin"):
                f.firing = True
                flags |= F_FIRE
        else:
            f.spin = max(0.0, f.spin - dt * 2)
        if inp.get("reload") and f.reload_t <= 0 and mag[0] < W["mag"]:
            self.start_reload(f, wid)
        if inp.get("switch") is not None and f.slots[inp["switch"]]:
            f.sel = inp["switch"]
            f.reload_t = 0.0
        if inp.get("nade"):
            vx, vy = inp["nade"]
            gx, gy = f.gun()
            self.throw(f, gx, gy, vx, vy, None)
        if inp.get("melee"):
            self.melee(f, f.aim)
        f.flags = flags

    def start_reload(self, f, wid):
        W = WEAPONS[wid]
        mag = f.ammo.setdefault(wid, [W["mag"], W["reserve"]])
        if mag[1] == 0:
            # empty: fall back to the other weapon or the pistol
            other = f.slots[1 - f.sel]
            if other and other != wid:
                f.sel = 1 - f.sel
            else:
                f.slots[f.sel] = "pi"
                f.ammo["pi"] = [WEAPONS["pi"]["mag"], -1]
            return
        if mag[0] < W["mag"]:
            f.reload_t = W["reload"]

    def bot_shoot(self, f, wid):
        W = WEAPONS[wid]
        gx, gy = f.gun()
        sp = W["spread"] * (0.5 if f.crouch else 1.0)
        if wid == "sn":
            sp = W["spread_zoom"] * 4
        angles = []
        for _ in range(W.get("pellets", 1)):
            angles.append(f.aim + math.radians(self.rng.gauss(0, sp * 0.5)))
        mx, my = gx + math.cos(f.aim) * 26, gy + math.sin(f.aim) * 26
        if not self.lv.los(gx, gy, mx, my):
            mx, my = gx, gy
        self.fire(f, wid, mx, my, angles, None, None)

    def respawn(self, f, quiet=False):
        x, y = self.pick_spawn(f)
        f.x, f.y = x, y
        f.vx = f.vy = 0.0
        f.alive = True
        f.hp = HP_MAX
        f.armor = 0
        f.slots = ["pi", None]
        f.sel = 0
        f.wid = "pi"
        f.nades = NADES_START
        f.protect = PROTECT
        f.burn = 0.0
        f.dmg_from = {}
        f.flags = F_GROUND
        f.hist.clear()
        f.reload_t = 0.0
        f.spin = 0.0
        f.ammo = {"pi": [WEAPONS["pi"]["mag"], -1]}
        if f.bot:
            f.body = Body(x, y)
            f.body.ground = True
            f.brain.reset()
        self.events.append(["sp", f.pid, round(x), round(y)])
        if not quiet:
            self.send_loadout(f)

    def pick_spawn(self, f):
        enemies = [g for g in self.f.values() if g.alive and g is not f and (not self.teams or g.team != f.team)]
        friends = [g for g in self.f.values() if g.alive and g is not f and self.teams and g.team == f.team]
        best, best_s = None, -1e9
        for (x, y) in self.lv.spawns:
            d = min((math.hypot(g.x - x, g.y - y) for g in enemies), default=3000.0)
            occupied = any(abs(g.x - x) < 40 and abs(g.y - y) < 40 for g in self.f.values() if g.alive)
            s = min(d, 2400.0) + self.rng.uniform(0, 500) - (800 if occupied else 0)
            if friends:
                s += 200 - min(400, min(math.hypot(g.x - x, g.y - y) for g in friends) / 6)
            if s > best_s:
                best, best_s = (x, y), s
        return best

    # ------------------------------------------------------------ weapons
    def on_fire(self, f, msg):
        wid = msg.get("w")
        if wid not in WEAPONS or not f.alive or self.phase != "play":
            return
        if wid not in f.slots:
            return
        W = WEAPONS[wid]
        last = f.last_fire.get(wid, -9.0)
        if self.t - last < 0.55 / W["rate"]:
            return
        f.last_fire[wid] = self.t
        f.wid = wid
        x, y = _num(msg.get("x"), f.x), _num(msg.get("y"), f.y - 16)
        if math.hypot(x - f.x, y - (f.y - 16)) > 90:
            x, y = f.gun()
        a = msg.get("a")
        if not isinstance(a, list) or not a:
            return
        angles = [math.radians(_num(v, 0.0) / 10.0) for v in a[:12]]
        rt = msg.get("rt")
        rt = _num(rt, None) if rt is not None else None
        if rt is not None:
            rt = min(self.t, max(self.t - 0.35, rt))
        self.fire(f, wid, x, y, angles, msg.get("c"), rt)

    def fire(self, f, wid, x, y, angles, cid, rt):
        W = WEAPONS[wid]
        f.protect = 0.0
        kind = W["kind"]
        if kind in ("hit", "beam"):
            f.shots += 1
            dists = []
            per = {}
            for a in angles:
                d, hits = self.hitscan(f, wid, x, y, a, rt, pierce=(kind == "beam"))
                dists.append(round(d))
                for (g, dmg, hs, hx, hy) in hits:
                    acc = per.setdefault(id(g), [g, 0.0, False, hx, hy, a])
                    acc[1] += dmg
                    acc[2] = acc[2] or hs
            hit_any = False
            for g, dmg, hs, hx, hy, a in per.values():
                if isinstance(g, Fighter):
                    hit_any = True
                    self.damage(g, dmg, f.pid, wid, hs=hs, dirx=math.cos(a), diry=math.sin(a), hx=hx, hy=hy)
                    if wid == "sg":
                        self.knock(g, math.cos(a) * 160, math.sin(a) * 160 - 40)
                else:
                    self.hurt_barrel(g, dmg, f.pid)
            if hit_any:
                f.hits += 1
            self.events.append(["sh", f.pid, wid, round(x), round(y), [round(math.degrees(a) * 10) for a in angles],
                                dists])
        elif kind == "proj":
            a = angles[0]
            sp = W["speed"]
            vx, vy = math.cos(a) * sp, math.sin(a) * sp
            if W["proj"] == "rk":
                vx += f.vx * 0.15
            f.shots += 1
            self.spawn_proj(f, W["proj"], x, y, vx, vy, wid, cid)
        elif kind == "flame":
            a = angles[0]
            sp = W["speed"] * self.rng.uniform(0.85, 1.1)
            self.flames.append([x, y, math.cos(a) * sp + f.vx * 0.5, math.sin(a) * sp + f.vy * 0.3, 0.0, f.pid,
                                set()])

    def hitscan(self, f, wid, ox, oy, a, rt, pierce=False):
        W = WEAPONS[wid]
        dx, dy = math.cos(a), math.sin(a)
        rng = W["range"]
        dwall = self.lv.raycast(ox, oy, dx, dy, rng)
        cands = []
        for g in self.f.values():
            if g is f or not g.alive:
                continue
            if self.teams and g.team == f.team:
                continue
            gx, gy, cr = g.pos_at(rt)
            if abs(gx - ox) > rng + 40 or abs(gy - oy) > rng + 40:
                continue
            x0, y0, x1, y1 = g.box(gx, gy, cr)
            t = ray_box(ox, oy, dx, dy, x0, y0, x1, y1)
            if t is not None and t < dwall:
                hy = oy + dy * t
                head = (HEAD_CROUCH if cr else HEAD)
                if dy < -0.25:      # shot from below: a ray that clips the box top counts by where it exits
                    hs = hy - y0 < head * 0.6
                else:
                    hs = hy - y0 < head
                cands.append((t, g, hs, ox + dx * t, hy))
        for b in self.barrels:
            if not b["alive"]:
                continue
            bw = BARREL["w"] / 2
            t = ray_box(ox, oy, dx, dy, b["x"] - bw, b["y"] - BARREL["h"], b["x"] + bw, b["y"])
            if t is not None and t < dwall:
                cands.append((t, b, False, ox + dx * t, oy + dy * t))
        cands.sort(key=lambda c: c[0])
        out = []
        end = dwall
        for t, g, hs, hx, hy in cands:
            dmg = W["dmg"]
            if W["kind"] == "hit" and t > rng * 0.55:
                dmg *= 1.0 - 0.5 * min(1.0, (t - rng * 0.55) / (rng * 0.45))
            if hs and isinstance(g, Fighter):
                dmg *= W["hs"]
            out.append((g, dmg, hs, hx, hy))
            if not pierce:
                end = t
                break
        return end, out

    def spawn_proj(self, f, kind, x, y, vx, vy, wid, cid):
        i = self.next_id
        self.next_id += 1
        W = WEAPONS.get(wid, {})
        life = W.get("fuse", PROJ[kind]["life"]) if kind != "fr" else NADE["fuse"]
        self.proj[i] = {"id": i, "kind": kind, "x": x, "y": y, "vx": vx, "vy": vy, "t": 0.0, "owner": f.pid,
                        "wid": wid, "life": life, "rest": False}
        self.events.append(["pr", i, kind, round(x, 1), round(y, 1), round(vx), round(vy), f.pid,
                            cid if isinstance(cid, int) else 0])

    def update_projectiles(self, dt):
        lv = self.lv
        for p in list(self.proj.values()):
            p["t"] += dt
            spec = PROJ[p["kind"]]
            if p["t"] >= p["life"]:
                self.proj_explode(p)
                continue
            if not p["rest"]:
                p["vy"] += spec["grav"] * dt
            elif not lv.solid_px(p["x"], p["y"] + 6) and lv.sol(int(p["x"] // 24), int((p["y"] + 6) // 24)) != 2:
                p["rest"] = False
            if p["rest"]:
                continue
            sp = math.hypot(p["vx"], p["vy"]) * dt
            n = int(sp // 8) + 1
            sx, sy = p["vx"] * dt / n, p["vy"] * dt / n
            done = False
            for _ in range(n):
                nx, ny = p["x"] + sx, p["y"] + sy
                if p["kind"] in ("rk", "gl") and p["t"] > 0.03:
                    hit = self.proj_touch(p, nx, ny)
                    if hit:
                        p["x"], p["y"] = nx, ny
                        self.proj_explode(p)
                        done = True
                        break
                if lv.solid_px(nx, ny) or (sy > 0 and _plat_cross(lv, p["y"], ny, nx)):
                    if p["kind"] == "rk":
                        self.proj_explode(p)
                        done = True
                        break
                    b = spec["bounce"]
                    hx = lv.solid_px(nx, p["y"])
                    hy = lv.solid_px(p["x"], ny) or (sy > 0 and _plat_cross(lv, p["y"], ny, p["x"]))
                    if hx:
                        p["vx"] = -p["vx"] * b
                    if hy or not hx:
                        p["vy"] = -p["vy"] * b
                        p["vx"] *= 0.75
                        if hy and sy > 0 and abs(p["vy"]) < 90:
                            p["vy"] = 0.0
                            if abs(p["vx"]) < 40:
                                p["vx"] = 0.0
                                p["rest"] = True
                    self.events.append(["bo", p["id"], round(p["x"], 1), round(p["y"], 1), round(p["vx"]),
                                        round(p["vy"])])
                    break
                p["x"], p["y"] = nx, ny
            if done:
                continue
            if p["x"] < -50 or p["x"] > WORLD_W + 50 or p["y"] > WORLD_H + 50 or p["y"] < -800:
                self.proj.pop(p["id"], None)
                self.events.append(["px", p["id"]])

    def proj_touch(self, p, x, y):
        for g in self.f.values():
            if not g.alive or (g.pid == p["owner"] and p["t"] < 0.3):
                continue
            if self.teams and g.pid != p["owner"]:
                o = self.f.get(p["owner"])
                if o and o.team == g.team:
                    continue
            x0, y0, x1, y1 = g.box()
            if x0 - 3 <= x <= x1 + 3 and y0 - 3 <= y <= y1 + 3:
                return g
        for b in self.barrels:
            if b["alive"] and abs(b["x"] - x) <= BARREL["w"] / 2 + 2 and b["y"] - BARREL["h"] - 2 <= y <= b["y"]:
                return b
        return None

    def proj_explode(self, p):
        if self.proj.pop(p["id"], None) is None:
            return
        W = WEAPONS.get(p["wid"])
        if p["kind"] == "fr":
            dmg, rad, wid = NADE["dmg"], NADE["radius"], "nd"
        else:
            dmg, rad, wid = W["dmg"], W["radius"], p["wid"]
        x, y = p["x"], p["y"]
        if self.lv.solid_px(x, y):
            x -= p["vx"] * 0.01
            y -= p["vy"] * 0.01
        self.explode(x, y, p["owner"], wid, dmg, rad, p["kind"], pid_=p["id"])

    def explode(self, x, y, owner, wid, dmg, radius, kind, pid_=0):
        self.events.append(["ex", round(x), round(y), radius, kind, pid_])
        for g in list(self.f.values()):
            if not g.alive:
                continue
            cx, cy = g.x, g.y - 16
            d = math.hypot(cx - x, cy - y)
            if d > radius + 12:
                continue
            fall = max(0.0, 1.0 - (max(0.0, d - 12) / radius) ** 1.4)
            if not self.lv.los(x, y, cx, cy) and not self.lv.los(x, y, g.x, g.y - 30):
                fall *= 0.3
            if fall <= 0:
                continue
            if d > 1:
                ux, uy = (cx - x) / d, (cy - y) / d
            else:
                ux, uy = 0.0, -1.0
            same_team = self.teams and g.pid != owner and owner in self.f and self.f[owner].team == g.team
            if not same_team:
                kb = 1000 * fall
                self.knock(g, ux * kb, uy * kb - 260 * fall)
            self.damage(g, dmg * fall, owner, wid, dirx=ux, diry=uy, hx=cx, hy=cy, expl=True)
        for b in self.barrels:
            if b["alive"] and b["boom"] < 0:
                d = math.hypot(b["x"] - x, b["y"] - 15 - y)
                if d < radius + 10:
                    self.hurt_barrel(b, dmg * max(0.3, 1 - d / (radius + 10)), owner, delay=True)
        for p in self.proj.values():
            if p["kind"] in ("gl", "fr"):
                d = math.hypot(p["x"] - x, p["y"] - y)
                if 1 < d < radius:
                    k = 500 * (1 - d / radius)
                    p["vx"] += (p["x"] - x) / d * k
                    p["vy"] += (p["y"] - y) / d * k - 100
                    p["rest"] = False

    def knock(self, g, vx, vy):
        if not g.alive:
            return
        if g.bot:
            g.body.vx += vx
            g.body.vy += vy
            g.body.ground = False
        else:
            self.room.send(g.pid, {"t": "g.kb", "vx": round(vx), "vy": round(vy)})

    def hurt_barrel(self, b, dmg, owner, delay=False):
        if not b["alive"] or b["boom"] >= 0:
            return
        b["hp"] -= dmg
        b["owner"] = owner
        if b["hp"] <= 0:
            b["boom"] = self.t + (self.rng.uniform(0.12, 0.22) if delay else 0.0)

    def update_barrels(self, dt):
        for i, b in enumerate(self.barrels):
            if b["alive"]:
                if b["boom"] >= 0 and self.t >= b["boom"]:
                    b["alive"] = False
                    b["boom"] = -1.0
                    b["t"] = BARREL["respawn"]
                    self.events.append(["br", i, 0])
                    self.explode(b["x"], b["y"] - 14, b["owner"], "br", BARREL["dmg"], BARREL["radius"], "br")
            else:
                b["t"] -= dt
                if b["t"] <= 0:
                    if not any(f.alive and abs(f.x - b["x"]) < 30 and abs(f.y - b["y"]) < 40 for f in self.f.values()):
                        b["alive"] = True
                        b["hp"] = BARREL["hp"]
                        b["owner"] = None
                        self.events.append(["br", i, 1])

    def update_flames(self, dt):
        if not self.flames:
            return
        lv = self.lv
        keep = []
        for fl in self.flames:
            fl[4] += dt
            if fl[4] > FLAME_LIFE:
                continue
            nx, ny = fl[0] + fl[2] * dt, fl[1] + fl[3] * dt
            if lv.solid_px(nx, ny):
                fl[2] *= -0.15
                fl[3] *= -0.15
            else:
                fl[0], fl[1] = nx, ny
            drag = 1.0 - min(0.9, 2.4 * dt)
            fl[2] *= drag
            fl[3] = fl[3] * drag - 120 * dt
            r = 10 + fl[4] * 40
            owner = self.f.get(fl[5])
            for g in self.f.values():
                if not g.alive or g.pid == fl[5] or g.pid in fl[6]:
                    continue
                if self.teams and owner and owner.team == g.team:
                    continue
                if abs(g.x - fl[0]) < r + 14 and abs(g.y - 16 - fl[1]) < r + 16:
                    fl[6].add(g.pid)
                    g.burn = BURN_TIME
                    g.burn_by = fl[5]
                    self.damage(g, WEAPONS["ft"]["dmg"], fl[5], "ft", hx=fl[0], hy=fl[1], burn=True,
                                dirx=fl[2] / 400, diry=fl[3] / 400)
            for b in self.barrels:
                if b["alive"] and abs(b["x"] - fl[0]) < r + 10 and abs(b["y"] - 15 - fl[1]) < r + 15:
                    self.hurt_barrel(b, 1.5, fl[5])
            keep.append(fl)
        self.flames = keep

    def melee(self, f, a):
        if not f.alive or self.phase != "play" or self.t - f.last_melee < MELEE_COOLDOWN * 0.8:
            return
        f.last_melee = self.t
        f.protect = 0.0
        self.events.append(["ml", f.pid, round(math.degrees(a) * 10)])
        face = -1 if math.cos(a) < 0 else 1
        best, best_d = None, 1e9
        for g in self.f.values():
            if g is f or not g.alive or (self.teams and g.team == f.team):
                continue
            dx, dy = g.x - f.x, (g.y - 16) - (f.y - 16)
            d = math.hypot(dx, dy)
            if d < MELEE_RANGE + 16 and dx * face > -10 and d < best_d:
                best, best_d = g, d
        if best:
            behind = best.face == face and (best.x - f.x) * face > 0
            dmg = MELEE_BACKSTAB if behind else MELEE_DMG
            self.damage(best, dmg, f.pid, "kn", hs=behind, dirx=face, diry=-0.2, hx=best.x, hy=best.y - 16)
            self.knock(best, face * 320, -160)
            f.hits += 1
        f.shots += 1

    def throw(self, f, x, y, vx, vy, cid):
        if not f.alive or f.nades <= 0 or self.phase != "play":
            return
        f.nades -= 1
        f.protect = 0.0
        sp = math.hypot(vx, vy)
        cap = NADE["speed_max"] * 1.15
        if sp > cap:
            vx, vy = vx / sp * cap, vy / sp * cap
        if math.hypot(x - f.x, y - (f.y - 16)) > 90:
            x, y = f.gun()
        self.spawn_proj(f, "fr", x, y, vx, vy, "nd", cid)
        if not f.bot:
            self.room.send(f.pid, {"t": "g.you", "g": f.nades})

    # ------------------------------------------------------------ damage & death
    def damage(self, v, amount, attacker, wid, hs=False, dirx=0.0, diry=0.0, hx=None, hy=None, expl=False,
               burn=False):
        if not v.alive or amount <= 0 or self.phase == "over":
            return 0
        if v.protect > 0 and attacker != v.pid:
            return 0
        a = self.f.get(attacker)
        if self.teams and a is not None and a is not v and a.team == v.team:
            return 0
        if attacker == v.pid:
            amount *= 0.5
        if v.armor > 0:
            soak = min(v.armor, amount * ARMOR_ABSORB)
            v.armor -= soak
            amount -= soak
        v.hp -= amount
        if attacker is not None and attacker != v.pid:
            prev = v.dmg_from.get(attacker, (0.0, 0.0))
            v.dmg_from[attacker] = (prev[0] + amount, self.t)
        self.events.append(["h", v.pid, attacker if attacker is not None else 0, round(amount), round(hx or v.x),
                            round(hy or v.y - 16), round(dirx * 100), round(diry * 100), 1 if hs else 0, wid])
        if v.hp <= 0:
            self.kill(v, attacker, wid, hs, dirx, diry, expl)
        return amount

    def kill(self, v, killer, wid, hs, dirx, diry, expl):
        v.alive = False
        v.hp = 0
        v.deaths += 1
        v.respawn_t = RESPAWN
        v.streak = 0
        v.burn = 0.0
        v.firing = False
        k = self.f.get(killer)
        suicide = k is None or k is v
        if suicide:
            v.score = max(0, v.score - 50)
        else:
            k.kills += 1
            k.score += 100 + (25 if hs else 0)
            if hs:
                k.hs += 1
            k.streak += 1
            k.best = max(k.best, k.streak)
            if self.t - k.multi_t < MULTI_WINDOW:
                k.multi_n += 1
            else:
                k.multi_n = 1
            k.multi_t = self.t
            if not self.first_blood:
                self.first_blood = True
                self.events.append(["an", k.pid, "First blood!"])
            if k.multi_n in MULTI or (k.multi_n > 5):
                self.events.append(["an", k.pid, MULTI.get(k.multi_n, "Mega kill!")])
            if k.streak in STREAKS:
                self.events.append(["an", k.pid, STREAKS[k.streak]])
            if self.teams:
                self.team_kills[k.team] = self.team_kills.get(k.team, 0) + 1
        for pid, (amt, t) in v.dmg_from.items():
            if pid != killer and pid != v.pid and amt >= ASSIST_MIN and self.t - t < ASSIST_WINDOW:
                a = self.f.get(pid)
                if a and not (self.teams and a.team == v.team):
                    a.assists += 1
                    a.score += 50
        v.dmg_from = {}
        # drop the best weapon the victim had
        best = None
        for w in v.slots:
            if w and w != "pi" and (best is None or WEAPONS[w]["tier"] > WEAPONS[best]["tier"]):
                best = w
        if best:
            self.add_drop(best, v.x, v.y)
        self.events.append(["k", v.pid, killer if killer is not None else 0, wid, 1 if hs else 0, 1 if expl else 0,
                            round(v.x), round(v.y), round(dirx * 100), round(diry * 100)])
        self.score_dirty = True
        self.score_t = min(self.score_t, 0.0)
        if self.phase == "play":
            if self.teams:
                if max(self.team_kills.values()) >= self.kill_limit:
                    self.finish("kills")
            elif k is not None and not suicide and k.kills >= self.kill_limit:
                self.finish("kills")

    # ------------------------------------------------------------ items
    def add_drop(self, wid, x, y):
        gy = self.lv.ground_below(x, y - 8, 1200)
        if gy is None:
            return
        i = 10000 + self.next_id
        self.next_id += 1
        self.drops[i] = {"wid": wid, "x": x, "y": gy, "ttl": DROP_TTL}
        self.events.append(["dr", i, wid, round(x), round(gy)])

    def update_items(self, dt):
        for i, it in enumerate(self.items):
            if not it["up"]:
                it["t"] -= dt
                if it["t"] <= 0:
                    it["up"] = True
                    self.events.append(["it", i, 1])
        for i in [i for i, d in self.drops.items() if d["ttl"] - dt <= 0]:
            self.drops.pop(i)
            self.events.append(["dx", i])
        for d in self.drops.values():
            d["ttl"] -= dt
        if self.ticks % 3:
            return
        for f in self.f.values():
            if not f.alive:
                continue
            for i, it in enumerate(self.items):
                if it["up"] and abs(f.x - it["x"]) < 24 and -44 < f.y - it["y"] < 14:
                    if self.touch(f, it["kind"], auto=True):
                        it["up"] = False
                        k = it["kind"]
                        it["t"] = ITEM_RESPAWN["w"] * (1.4 if k[2:] in ("rl", "mg", "lz") else 1.0) \
                            if k.startswith("w:") else ITEM_RESPAWN[k]
                        self.events.append(["it", i, 0])
            for i, d in list(self.drops.items()):
                if abs(f.x - d["x"]) < 24 and -44 < f.y - d["y"] < 14:
                    if self.touch(f, "w:" + d["wid"], auto=True):
                        self.drops.pop(i)
                        self.events.append(["dx", i])

    def touch(self, f, kind, auto):
        """Give f what an item holds. auto: walking over it (weapons only go into a free slot or refill ammo)."""
        if kind == "hp":
            if f.hp >= HP_MAX:
                return False
            f.hp = min(HP_MAX, f.hp + 50)
            f.burn = 0.0
            return True
        if kind == "ar":
            if f.armor >= ARMOR_MAX:
                return False
            f.armor = min(ARMOR_MAX, f.armor + 60)
            return True
        if kind == "gr":
            if f.nades >= NADES_MAX:
                return False
            f.nades = min(NADES_MAX, f.nades + 2)
            if not f.bot:
                self.room.send(f.pid, {"t": "g.you", "g": f.nades})
            return True
        wid = kind[2:]
        W = WEAPONS[wid]
        if wid in f.slots:
            s = f.slots.index(wid)
            if f.bot:
                a = f.ammo.setdefault(wid, [W["mag"], W["reserve"]])
                if a[1] >= 0:
                    a[1] = min(W["reserve"] * 2, a[1] + W["mag"] * 2)
            elif W["reserve"] >= 0:
                self.room.send(f.pid, {"t": "g.you", "ammo": [s, W["mag"] * 2]})
            return wid != "pi"
        if None in f.slots:
            s = f.slots.index(None)
        elif auto and not (f.bot and self.bot_wants(f, wid)):
            return False
        else:
            s = f.sel
            if f.bot:
                s = min((0, 1), key=lambda k: WEAPONS[f.slots[k]]["tier"])
            old = f.slots[s]
            if old and old != "pi":
                self.add_drop(old, f.x, f.y)
        f.slots[s] = wid
        f.sel = s
        f.wid = wid
        f.ammo[wid] = [W["mag"], W["reserve"]]
        f.reload_t = 0.0
        if not f.bot:
            self.room.send(f.pid, {"t": "g.you", "set": [s, wid, W["mag"], W["reserve"]]})
        return True

    def bot_wants(self, f, wid):
        worst = min(WEAPONS[w]["tier"] for w in f.slots if w)
        return WEAPONS[wid]["tier"] > worst

    def pick(self, f, i):
        if not f.alive or not isinstance(i, int):
            return
        if 0 <= i < len(self.items):
            it = self.items[i]
            if it["up"] and abs(f.x - it["x"]) < 60 and abs(f.y - it["y"]) < 60:
                if self.touch(f, it["kind"], auto=False):
                    it["up"] = False
                    it["t"] = ITEM_RESPAWN["w"] if it["kind"].startswith("w:") else ITEM_RESPAWN[it["kind"]]
                    self.events.append(["it", i, 0])
        elif i in self.drops:
            d = self.drops[i]
            if abs(f.x - d["x"]) < 60 and abs(f.y - d["y"]) < 60:
                if self.touch(f, "w:" + d["wid"], auto=False):
                    self.drops.pop(i, None)
                    self.events.append(["dx", i])

    # ------------------------------------------------------------ the end
    def finish(self, why):
        if self.phase == "over":
            return
        self.phase = "over"
        self.over_t = END_SHOW
        self.results = self.make_results()
        rows = self.results["rows"]
        everyone = list(self.f.values()) + list(self.gone.values())
        mvp = max(everyone, key=lambda g: (g.score, g.kills, -g.deaths)) if everyone else None
        self.events.append(["ph", "over", END_SHOW])
        self.room.broadcast({"t": "g.over", "why": why, "win": self.results["winner"],
                             "mvp": mvp.pid if mvp else None, "mvp_k": mvp.kills if mvp else 0,
                             "mvp_name": mvp.name if mvp else "", "rows": rows[:5]})
        self.send_scores()

    def make_results(self):
        everyone = list(self.f.values()) + list(self.gone.values())
        win_team = None
        if self.teams:
            r, b = self.team_kills[1], self.team_kills[2]
            win_team = 1 if r > b else (2 if b > r else None)
            everyone.sort(key=lambda g: (g.team != win_team, -g.score, -g.kills, g.deaths))
        else:
            everyone.sort(key=lambda g: (-g.kills, g.deaths, -g.score))
        rows = []
        for i, g in enumerate(everyone):
            acc = round(100 * g.hits / g.shots) if g.shots else 0
            if self.teams:
                winner = win_team is not None and g.team == win_team
                points = 2 if winner else (1 if win_team is None else 0)
            else:
                winner = i == 0
                points = (3, 2, 1)[i] if i < 3 else 0
            row = {"pid": g.pid, "name": g.name, "values": [g.kills, g.deaths, g.assists, f"{acc}%", g.hs, g.score],
                   "points": points, "winner": winner}
            if g.bot:
                row["bot"] = True
            if self.teams:
                row["team"] = TEAM_NAME.get(g.team, "")
            rows.append(row)
        if self.teams:
            r, b = self.team_kills[1], self.team_kills[2]
            winner = f"{TEAM_NAME[win_team]} team wins {max(r, b)} to {min(r, b)}!" if win_team else \
                f"It's a draw, {r} all!"
        else:
            winner = f"{everyone[0].name} wins with {everyone[0].kills} kills!" if everyone else "Nobody played"
        return {"title": "Clawd Commandos", "winner": winner,
                "columns": ["Kills", "Deaths", "Assists", "Accuracy", "Headshots", "Score"], "rows": rows}


def _plat_cross(lv, y0, y1, x):
    row = int(y1 // 24)
    return row * 24 >= y0 - 0.01 and row * 24 <= y1 and lv.sol(int(x // 24), row) == 2


def _int(v, default):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _num(v, default):
    try:
        x = float(v)
        return x if math.isfinite(x) else default
    except (TypeError, ValueError):
        return default
