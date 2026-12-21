"""bots.py - computer crabs. They run on the server: A* over the level's nav grid plus walking, jumping and the
jetpack, pick up weapons and health, aim with a reaction delay and human-like error, and throw grenades."""
import math
import random

from .consts import BOT_SKILL, NADE, PROJ, WEAPONS

PREF_RANGE = {"pi": 420, "sm": 320, "ar": 480, "sg": 170, "sn": 850, "rl": 480, "gl": 420, "ft": 150, "mg": 380,
              "lz": 650}


def _wrap(a):
    while a > math.pi:
        a -= 2 * math.pi
    while a < -math.pi:
        a += 2 * math.pi
    return a


class Brain:
    def __init__(self, srv, f, skill):
        self.s, self.f = srv, f
        self.k = BOT_SKILL.get(skill, BOT_SKILL["normal"])
        self.rng = random.Random()
        self.aim = 0.0
        self.reset()

    def reset(self):
        r = self.rng
        self.path = []
        self.goal = None
        self.goal_kind = None
        self.replan_t = 0.0
        self.target = None
        self.visible = False
        self.seen_t = 0.0
        self.lost_t = 0.0
        self.err = 0.0
        self.err_t = 0.0
        self.think_t = r.uniform(0, 0.3)
        self.stuck_t = 0.0
        self.best_d = 1e9
        self.unstick_t = 0.0
        self.strafe = r.choice((-1, 1))
        self.strafe_t = 0.0
        self.burst_t = 0.0
        self.pause_t = 0.0
        self.refuel = False
        self.nade_cd = r.uniform(3, 8)
        self.melee_cd = 0.0
        self.hop_t = r.uniform(0.5, 2.0)
        self.mode = "path"
        self.jumped = False

    # ------------------------------------------------------------ the brain
    def think(self, dt):
        s = self.s
        out = {"left": False, "right": False, "jump": False, "jet": False, "down": False, "aim": self.aim,
               "fire": False, "reload": False, "switch": None, "nade": None, "melee": False}
        if s.phase == "over":
            return out
        self.think_t -= dt
        if self.think_t <= 0:
            self.think_t = 0.22 + self.rng.random() * 0.12
            self.perceive()
            self.choose_goal()
        if s.phase == "play" or self.rng.random() < 0.5:
            self.move(out, dt)
        self.combat(out, dt)
        out["aim"] = self.aim
        return out

    def perceive(self):
        f, s = self.f, self.s
        lv = s.lv
        see = self.k["see"]
        cands = []
        for g in s.f.values():
            if g is f or not g.alive or (s.teams and g.team == f.team):
                continue
            d = math.hypot(g.x - f.x, g.y - f.y)
            if d < see:
                cands.append((d + (400 if g.protect > 0 else 0), g))
        cands.sort(key=lambda c: c[0])
        vis = None
        ex, ey = f.x, f.y - 20
        for _d, g in cands[:4]:
            if lv.los(ex, ey, g.x, g.y - 16) or lv.los(ex, ey, g.x, g.y - 28):
                vis = g
                break
        if vis is not None:
            if vis is not self.target:
                self.target = vis
                self.seen_t = 0.0
            self.visible = True
            self.lost_t = 0.0
        else:
            self.visible = False
            if self.target is not None:
                self.lost_t += 0.3
                if self.lost_t > 1.5 or not self.target.alive:
                    self.target = None

    def choose_goal(self):
        f, s = self.f, self.s
        tier = max(WEAPONS[w]["tier"] for w in f.slots if w)
        goal, kind = None, None
        if f.hp < 45:
            goal = self.nearest_item(lambda k: k == "hp", 2400)
            kind = "item" if goal else None
        if goal is None and (tier < 2 or (f.slots[1] is None and not self.visible)):
            goal = self.nearest_item(lambda k: k.startswith("w:") and WEAPONS[k[2:]]["tier"] > tier, 1900)
            kind = "item" if goal else None
        if goal is None and f.nades < 2 and not self.visible:
            goal = self.nearest_item(lambda k: k == "gr", 900)
            kind = "item" if goal else None
        if goal is None and self.visible and self.target is not None:
            t = self.target
            d = math.hypot(t.x - f.x, t.y - f.y)
            pref = PREF_RANGE.get(f.slots[f.sel] or "pi", 400)
            if d > pref + 160:
                goal, kind = (t.x, t.y), "chase"
            else:
                self.mode = "fight"
                return
        if goal is None:
            enemies = [g for g in s.f.values() if g is not f and g.alive and not (s.teams and g.team == f.team)]
            if enemies:
                g = min(enemies, key=lambda g: math.hypot(g.x - f.x, g.y - f.y))
                goal, kind = (g.x, g.y), "hunt"
            elif self.goal is None or self.rng.random() < 0.02:
                x, y = self.rng.choice(s.lv.spawns)
                goal, kind = (x, y), "wander"
            else:
                goal, kind = self.goal, self.goal_kind
        self.mode = "path"
        self.replan_t -= 0.3
        moved = self.goal is None or math.hypot(goal[0] - self.goal[0], goal[1] - self.goal[1]) > 160
        if moved or self.replan_t <= 0 or not self.path:
            self.goal, self.goal_kind = goal, kind
            self.replan_t = 1.6 + self.rng.random()
            p = s.lv.nav().path(f.x, f.y - 8, goal[0], goal[1] - 8)
            self.path = p[1:] if p and len(p) > 1 else (p or [])
            self.best_d = 1e9
            self.stuck_t = 0.0

    def nearest_item(self, want, maxd):
        f, s = self.f, self.s
        best, best_d = None, maxd
        for it in s.items:
            if it["up"] and want(it["kind"]):
                d = math.hypot(it["x"] - f.x, it["y"] - f.y)
                if d < best_d:
                    best, best_d = (it["x"], it["y"]), d
        for d_ in s.drops.values():
            if want("w:" + d_["wid"]):
                d = math.hypot(d_["x"] - f.x, d_["y"] - f.y)
                if d < best_d:
                    best, best_d = (d_["x"], d_["y"]), d
        return best

    # ------------------------------------------------------------ moving
    def move(self, out, dt):
        f = self.f
        b = f.body
        if b.fuel < 4:
            self.refuel = True
        if self.refuel and b.ground and b.fuel > 55:
            self.refuel = False
        if self.unstick_t > 0:
            self.unstick_t -= dt
            out["jet"] = not self.refuel
            out["left" if self.strafe < 0 else "right"] = True
            if b.ground:
                out["jump"] = True
            return
        if self.mode == "fight" and self.target is not None:
            self.fight_move(out, dt)
            return
        path = self.path
        while path:
            wx, wy = path[0]
            if abs(wx - f.x) < 18 and abs(wy - f.y) < 30:
                path.pop(0)
                self.best_d = 1e9
                self.stuck_t = 0.0
            else:
                break
        if not path:
            return
        wx, wy = path[0]
        dx, dy = wx - f.x, wy - f.y
        if dx < -8:
            out["left"] = True
        elif dx > 8:
            out["right"] = True
        if dy < -26:
            if b.ground and dy > -95 and abs(dx) < 150:
                out["jump"] = True
            elif not self.refuel and (not b.ground or dy < -95 or abs(dx) >= 150):
                out["jet"] = True
        elif dy > 26:
            if b.ground and abs(dx) < 30:
                out["down"] = True
                out["jump"] = True
        else:
            if not b.ground and b.vy > 80 and not self.refuel:
                out["jet"] = True
        # bumping into a wall: hop
        if (out["left"] or out["right"]) and abs(b.vx) < 5:
            if b.ground:
                out["jump"] = True
            elif not self.refuel:
                out["jet"] = True
        # stuck?
        d = math.hypot(dx, dy)
        if d < self.best_d - 6:
            self.best_d = d
            self.stuck_t = 0.0
        else:
            self.stuck_t += dt
            if self.stuck_t > 1.3:
                self.stuck_t = 0.0
                self.unstick_t = 0.45
                self.strafe = self.rng.choice((-1, 1))
                self.replan_t = 0.0
                if len(path) > 1 and self.rng.random() < 0.5:
                    path.pop(0)
        if out["jump"]:
            if self.jumped:
                out["jump"] = False
            self.jumped = not self.jumped and out["jump"]
        else:
            self.jumped = False

    def fight_move(self, out, dt):
        f, t = self.f, self.target
        b = f.body
        r = self.rng
        wid = f.slots[f.sel] or "pi"
        pref = PREF_RANGE.get(wid, 400)
        d = math.hypot(t.x - f.x, t.y - f.y)
        self.strafe_t -= dt
        if self.strafe_t <= 0 or (abs(b.vx) < 5 and b.ground and self.strafe_t < 0.35):
            self.strafe = -self.strafe if r.random() < 0.7 else self.strafe
            self.strafe_t = r.uniform(0.45, 1.3)
            if d > pref + 80:
                self.strafe = 1 if t.x > f.x else -1
            elif d < pref - 120:
                self.strafe = -1 if t.x > f.x else 1
        out["left" if self.strafe < 0 else "right"] = True
        self.hop_t -= dt
        if self.hop_t <= 0:
            self.hop_t = r.uniform(0.7, 2.4)
            if b.ground:
                out["jump"] = True
        if t.y < f.y - 90 and not self.refuel:
            out["jet"] = True
        elif not b.ground and b.vy > 150 and not self.refuel and r.random() < 0.6:
            out["jet"] = True
        if b.ground and abs(b.vx) < 5:
            out["jump"] = True
        if wid == "sn" and b.ground and self.k["react"] < 0.3 and d > 500:
            out["left"] = out["right"] = False
            out["down"] = True

    # ------------------------------------------------------------ shooting
    def combat(self, out, dt):
        f, s = self.f, self.s
        t = self.target
        gx, gy = f.gun()
        wid = f.slots[f.sel] or "pi"
        W = WEAPONS[wid]
        ammo = f.ammo.get(wid, [W["mag"], W["reserve"]])
        self.melee_cd -= dt
        self.nade_cd -= dt
        best = max((k for k in (0, 1) if f.slots[k] and (f.ammo.get(f.slots[k], [1, 1])[0] > 0 or
                                                        f.ammo.get(f.slots[k], [1, 1])[1] != 0)),
                   key=lambda k: WEAPONS[f.slots[k]]["tier"], default=0)
        if best != f.sel and f.reload_t <= 0 and self.burst_t <= 0:
            out["switch"] = best
        if t is not None and t.alive and self.visible:
            self.seen_t += dt
            tx, ty = t.x, t.y - 16
            d = math.hypot(tx - gx, ty - gy)
            if W["kind"] == "proj":
                tt = d / W["speed"]
                tx += t.vx * tt * 0.7
                ty = t.y - 6 + (t.vy * tt * 0.3 if t.vy < 0 else 0)
            elif W["kind"] == "hit" and self.k["react"] < 0.5:
                tx += t.vx * 0.05
            want = math.atan2(ty - gy, tx - gx)
            if W.get("proj") == "gl":
                want = self.lob(gx, gy, tx, ty, W["speed"], PROJ["gl"]["grav"], want)
            self.err_t -= dt
            if self.err_t <= 0:
                self.err_t = 0.3 + self.rng.random() * 0.25
                calm = 1.7 if self.seen_t < 0.8 else 1.0
                self.err = self.rng.gauss(0, self.k["err"]) * calm
            want += math.radians(self.err)
            self.turn(want, dt)
            off = abs(_wrap(want - self.aim))
            rng_ok = d < (W.get("range", 1200) * 0.95 if W["kind"] != "proj" else 1300)
            if self.seen_t >= self.k["react"] and rng_ok and off < math.radians(9 + W["spread"]):
                if ammo[0] <= 0:
                    out["reload"] = True
                elif W["auto"]:
                    if self.pause_t > 0:
                        self.pause_t -= dt
                    else:
                        out["fire"] = True
                        self.burst_t += dt
                        if self.burst_t > 0.35 + self.rng.random() * 0.9 * self.k["burst"]:
                            self.burst_t = 0.0
                            self.pause_t = 0.12 + self.rng.random() * 0.4 * (1.5 - self.k["burst"])
                else:
                    out["fire"] = True
            if d < 48 and self.melee_cd <= 0 and self.seen_t > self.k["react"]:
                out["melee"] = True
                self.melee_cd = 0.6
            if (f.nades > 0 and self.nade_cd <= 0 and 200 < d < 640 and self.seen_t > self.k["react"] + 0.3
                    and s.phase == "play"):
                self.nade_cd = self.rng.uniform(5, 11)
                if self.rng.random() < self.k["nade"] * 8:
                    v = self.toss(gx, gy, t.x, t.y - 8)
                    if v:
                        out["nade"] = v
        else:
            b = f.body
            want = 0.0 if b.vx >= 0 else math.pi
            if abs(b.vx) < 20:
                want = self.aim
            self.turn(want, dt, 0.35)
            self.burst_t = 0.0
            if ammo[0] < W["mag"] * 0.5 and ammo[1] != 0 and f.reload_t <= 0:
                out["reload"] = True

    def turn(self, want, dt, k=1.0):
        diff = _wrap(want - self.aim)
        lim = math.radians(self.k["turn"]) * dt * k
        self.aim = _wrap(self.aim + max(-lim, min(lim, diff)))

    @staticmethod
    def lob(x0, y0, x1, y1, v, g, fallback):
        dx, dy = x1 - x0, -(y1 - y0)
        if abs(dx) < 1:
            return fallback
        v2 = v * v
        disc = v2 * v2 - g * (g * dx * dx + 2 * dy * v2)
        if disc < 0:
            return math.atan2(-1, 1 if dx > 0 else -1) if dx > 0 else math.atan2(-1, -1)
        th = math.atan((v2 - math.sqrt(disc)) / (g * abs(dx)))
        return math.atan2(-math.sin(th), math.cos(th) * (1 if dx > 0 else -1))

    def toss(self, x0, y0, x1, y1):
        dx, dy = x1 - x0, y1 - y0
        c = math.sqrt(0.5)
        h = dy + abs(dx)
        if h <= 10:
            return None
        g = PROJ["fr"]["grav"]
        tt = math.sqrt(2 * h / g)
        v = abs(dx) / (c * tt)
        v = max(NADE["speed_min"], min(NADE["speed_max"], v * self.rng.uniform(0.9, 1.1)))
        return (c * v * (1 if dx > 0 else -1), -c * v)
