"""client.py - Clawd Commandos on every player's PC: input, your own crab's physics (client-authoritative),
interpolation of everyone else ~100 ms behind, projectiles, camera, sound and drawing."""
import math
import random
import time
from collections import deque

import pygame

from .. import avatar, ui
from ..base import GameClient
from . import level as L
from . import render as R
from .consts import (BARREL, F_BURN, F_CROUCH, F_DEAD, F_FIRE, F_GROUND, F_JET, F_LEFT, F_PROT, F_RELOAD, F_ZOOM,
                     GUN_X, GUN_Y, GUN_Y_CROUCH, HB_W, MELEE_COOLDOWN, NADE, PH, PH_CROUCH, PROJ, RESPAWN, TEAM_COL,
                     TILE, WEAPONS, WORLD_H, WORLD_W)
from .fx import FX
from .hud import HUD
from .physics import JUMPED, LANDED, Body, step as phys_step
from .server import ray_box

VW, VH = 1280, 720
STEP = 1 / 60
SEND_EVERY = 1 / 30
INTERP = 0.1
CROUCH_POSE = {"legs": "tuck", "squash": 1}
WNAME = {wid: w["name"] for wid, w in WEAPONS.items()}
WNAME.update({"kn": "the Knife", "nd": "a Grenade", "br": "an exploding barrel", "ft": "the Flamethrower",
              "fall": "gravity"})


def _rgb(h):
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


class Crab:
    """Another fighter (or me, for the roster) as this client sees it."""

    def __init__(self, pid, name, outfit, team=0, bot=False):
        self.pid, self.name, self.outfit, self.team, self.bot = pid, name, outfit or {}, team, bot
        self.buf = deque(maxlen=40)
        self.x = self.y = 0.0
        self.vx = self.vy = 0.0
        self.aim = 0.0
        self.flags = F_GROUND
        self.wid = "pi"
        self.hp = 100
        self.armor = 0
        self.alive = False
        self.walk = 0.0
        self.step_d = 0.0
        self.hit_t = 0.0
        self.shot_t = -99.0
        self.kick = 0.0
        self.blink = random.uniform(1, 4)
        self.col = _rgb(avatar.color(outfit or {}))
        self.name_img = None
        self.last_hurt = -99.0


class Client(GameClient):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.lv = L.get()
        self.audio = ctx.audio
        self.controls = ctx.controls
        self.sprites = R.Sprites()
        self.bd = R.Backdrop()
        self.terrain = R.Terrain(self.lv)
        self.fx = FX(self.lv, self.sprites)
        self.me = ctx.me
        self.teams = ctx.opts.get("mode") == "teams"
        self.kill_limit = 20
        self.time_left = 0.0
        self.fighters = {}
        self.names = {}
        for pid, p in (ctx.players or {}).items():
            self.fighters[pid] = Crab(pid, p.get("name", "Crab"), p.get("outfit"))
            self.names[pid] = p.get("name", "Crab")
        self.my_name = self.names.get(self.me, "You")
        self.my_team = 0
        self.ready = False
        self.phase, self.phase_t, self.play_t = "count", 3.0, 0.0
        self.over_t = 5.0
        self.over_info = {}
        self.timescale = 1.0
        self.items_up = [True] * len(self.lv.items)
        self.drops = {}
        self.barrels_up = [True] * len(self.lv.barrels)
        self.scores = []
        self.team_score = [0, 0]
        self.proj = {}
        self.lproj = {}
        self.next_cid = 1
        # my crab
        self.body = Body()
        self.alive = False
        self.hp, self.armor = 100, 0
        self.protect = 0.0
        self.burning = False
        self.slots = [["pi", 12, -1], None]
        self.sel = 0
        self.nades = 2
        self.reload_t = 0.0
        self.switch_t = 0.0
        self.fire_cd = 0.0
        self.spin = 0.0
        self.bloom = 0.0
        self.kick = 0.0
        self.melee_cd = 0.0
        self.nade_hold = None
        self.clicked = False
        self.fire_pressed = False
        self.jump_q = False
        self.aim = 0.0
        self.elev = 0.0
        self.face = 1
        self.kb_aim = False
        self.mouse_ref = None
        self.fake_mouse = None          # tests: (x, y) screen position used instead of the real mouse
        self.acc = 0.0
        self.send_t = 0.0
        self.step_vis = 0.0
        self.walk = 0.0
        self.foot_t = 0.0
        self.respawn_in = 0.0
        self.death_info = None
        self.death_sub = None
        self.killer = None
        self.prompt = None
        self.show_scores = False
        self.menu_open = False
        self.cursor_hidden = None
        # clock: server time = perf_counter() + offset
        self.offset = None
        self.clock = time.perf_counter     # tests swap in a simulated clock
        self.local_t = 0.0
        self.cam_x, self.cam_y = 0.0, float(WORLD_H - VH)
        self.shake = 0.0
        self.shake_xy = (0, 0)
        self.last_count = None
        self.smoke_t = 0.0
        self.claws = {}
        self.outlines = {}
        self.icons = {}
        self.jetpack = R.art_surface([".kkk.", "kllgk", "klggk", "klggk", "kgggk", ".kok."])
        self.jetpack_f = pygame.transform.flip(self.jetpack, True, False)
        self.lamp_glow = R.glow(96, (255, 196, 120), 0.5)
        self.small_glow = R.glow(48, (120, 230, 230), 0.6)
        self.red_glow = R.glow(18, (255, 60, 50), 1.0)
        self.item_glow = R.glow(36, (255, 200, 90), 0.55)
        self.item_glow2 = R.glow(36, (90, 255, 140), 0.45)
        self.lights_deco = [(x, y) for k, x, y, _e in self.lv.deco if k == "antenna_light"]
        self.smokers = [(x, y) for k, x, y, _e in self.lv.deco if k == "smoke"]
        self.hud = HUD(self)
        self.stats = {"frames": 0}
        ctx.send({"t": "g.hi"})

    # ------------------------------------------------------------ helpers
    def name_of(self, pid):
        if pid in self.fighters:
            return self.fighters[pid].name
        return self.names.get(pid, self.names.get(str(pid), "someone"))

    def ctl_label(self, action):
        try:
            return self.controls.label(action)
        except Exception:
            return action

    def server_now(self):
        return self.clock() + (self.offset or 0.0)

    def cur_wid(self):
        s = self.slots[self.sel]
        return s[0] if s else "pi"

    def zoomed(self):
        return self.alive and self.controls.down("zoom")

    def can_act(self):
        return self.alive and self.ready and self.phase == "play" and self.switch_t <= 0

    def score_rows(self):
        rows = list(self.scores)
        if self.teams:
            rows.sort(key=lambda r: (-r[4], -r[1], r[2]))
        else:
            rows.sort(key=lambda r: (-r[1], r[2], -r[4]))
        return rows

    def spread_now(self):
        wid = self.cur_wid()
        W = WEAPONS[wid]
        sp = W["spread"]
        if wid == "sn" and self.zoomed():
            sp = W["spread_zoom"]
        b = self.body
        if b.crouch:
            sp *= 0.55
        elif abs(b.vx) > 40:
            sp *= 1.25
        if not b.ground:
            sp *= 1.3
        return sp + self.bloom

    def cross_pos(self):
        if not self.kb_aim:
            return self.mouse()
        gx, gy = self.pivot()
        d = 220 if not self.zoomed() else 380
        return gx + math.cos(self.aim) * d - self.cam_x, gy + math.sin(self.aim) * d - self.cam_y

    def mouse(self):
        return self.fake_mouse if self.fake_mouse is not None else pygame.mouse.get_pos()

    def pivot(self, x=None, y=None, crouch=None, face=None):
        b = self.body
        x = b.x if x is None else x
        y = b.y if y is None else y
        crouch = b.crouch if crouch is None else crouch
        face = self.face if face is None else face
        return x + face * GUN_X, y - (GUN_Y_CROUCH if crouch else GUN_Y)

    def muzzle(self, wid, x, y, aim, crouch, face, kick=0.0):
        gx, gy = x + face * GUN_X, y - (GUN_Y_CROUCH if crouch else GUN_Y)
        hx, hy = gx + math.cos(aim) * (5 - kick * 3), gy + math.sin(aim) * (5 - kick * 3)
        img, grip, muz = self.sprites.gun_rot(wid, aim, face < 0)
        return hx, hy, hx - grip[0] + muz[0], hy - grip[1] + muz[1], img, grip

    def nade_power(self):
        return min(1.0, 0.25 + (self.nade_hold or 0.0) * 0.9)

    def avatar_icon(self, f, big=False):
        key = (f.pid, big)
        hit = self.icons.get(key)
        if hit is None:
            hit = avatar.frame(f.outfit, "happy" if big else "idle", 4 if big else 2, False)
            self.icons[key] = hit
        return hit

    # ------------------------------------------------------------ network
    def message(self, msg):
        t = msg.get("t")
        if t == "g.init":
            self.on_init(msg)
        elif not self.ready:
            return
        elif t == "g.s":
            self.on_snap(msg)
        elif t == "g.ev":
            for e in msg.get("e", []):
                try:
                    self.on_event(e)
                except (IndexError, KeyError, TypeError, ValueError) as ex:
                    self.ctx.log(f"bad event {e!r}: {ex!r}")
        elif t == "g.sc":
            self.scores = msg.get("r", [])
            self.team_score = msg.get("ts", [0, 0])
            self.time_left = msg.get("left", self.time_left)
        elif t == "g.you":
            self.on_you(msg)
        elif t == "g.kb":
            if self.alive:
                self.body.vx += msg.get("vx", 0)
                self.body.vy += msg.get("vy", 0)
                self.body.ground = False
        elif t == "g.over":
            self.phase = "over"
            self.over_t = 5.0
            self.over_info = msg
            self.timescale = 0.25
            self.audio.play("match_end")
            self.nade_hold = None

    def on_init(self, m):
        self.ready = True
        self.teams = bool(m.get("teams"))
        self.kill_limit = m.get("kl", 20)
        self.time_left = m.get("left", 0)
        self.phase = m.get("phase", "play")
        self.phase_t = m.get("pt", 0.0)
        self.offset = m.get("tm", 0.0) - self.clock()
        for pid, name, outfit, team, bot, alive, x, y in m.get("f", []):
            f = self.fighters.get(pid)
            if f is None:
                f = self.fighters[pid] = Crab(pid, name, outfit, team, bool(bot))
            f.name, f.outfit, f.team, f.bot, f.alive = name, outfit or {}, team, bool(bot), bool(alive)
            f.col = _rgb(avatar.color(f.outfit))
            f.x, f.y = float(x), float(y)
            f.name_img = None
            self.names[pid] = name
            if pid == self.me:
                self.my_team = team
                self.my_name = name
                if alive:
                    self.spawn_me(x, y)
        for k, v in (m.get("names") or {}).items():
            self.names[int(k)] = v
        it = m.get("it", [])
        self.items_up = [bool(v) for v in it] + [True] * (len(self.lv.items) - len(it))
        self.drops = {i: (wid, x, y) for i, wid, x, y in m.get("dr", [])}
        br = m.get("br", [])
        self.barrels_up = [bool(v) for v in br] + [True] * (len(self.lv.barrels) - len(br))
        self.scores = m.get("sc", [])
        self.team_score = m.get("ts", [0, 0])

    def on_snap(self, m):
        tm = m.get("tm", 0.0)
        est = tm - self.clock()
        if self.offset is None or est > self.offset:
            self.offset = est
        else:
            self.offset += (est - self.offset) * 0.02
        self.time_left = m.get("left", self.time_left)
        for e in m.get("p", []):
            pid = e[0]
            f = self.fighters.get(pid)
            if f is None:
                continue
            flags = e[6]
            if pid == self.me:
                self.hp, self.armor = e[8], e[9]
                self.protect = 1.0 if flags & F_PROT else 0.0
                self.burning = bool(flags & F_BURN)
                f.alive = not flags & F_DEAD
                continue
            if flags & F_DEAD:
                f.alive = False
                f.buf.clear()
                continue
            if not f.alive:
                f.alive = True
                f.buf.clear()
            if f.buf and math.hypot(e[1] - f.buf[-1][1], e[2] - f.buf[-1][2]) > 300:
                f.buf.clear()
            if f.buf and tm <= f.buf[-1][0]:
                continue
            f.buf.append((tm, e[1], e[2], e[3], e[4], e[5], flags, e[7], e[8], e[9]))
            if e[8] < f.hp:
                f.last_hurt = self.local_t
            f.hp, f.armor = e[8], e[9]
        now = self.local_t
        seen = set()
        for pid_, kind, x, y, vx, vy in m.get("r", []):
            seen.add(pid_)
            p = self.proj.get(pid_)
            if p is None:
                p = self.proj[pid_] = {"kind": kind, "x": x, "y": y, "vx": vx, "vy": vy, "t": 0.0, "owner": None,
                                       "ox": 0.0, "oy": 0.0, "beep": 0.0}
            else:
                # blend towards the server's position without popping
                p["ox"] += p["x"] - x
                p["oy"] += p["y"] - y
                p["x"], p["y"], p["vx"], p["vy"] = x, y, vx, vy
            p["seen"] = now
        for pid_ in [k for k, p in self.proj.items() if now - p.get("seen", now) > 0.4 and k not in seen]:
            self.proj.pop(pid_, None)

    def on_you(self, m):
        if m.get("reset"):
            ws = m.get("w", [])
            self.slots = [list(w) if w else None for w in ws] + [None] * (2 - len(ws))
            self.sel = m.get("s", 0)
            self.reload_t = 0.0
            self.spin = 0.0
        if "set" in m:
            s, wid, mag, res = m["set"]
            self.slots[s] = [wid, mag, res]
            self.sel = s
            self.reload_t = 0.0
            self.switch_t = 0.2
            self.spin = 0.0
            self.audio.play("weapon_pickup")
            self.hud.toast(f"Picked up the {WEAPONS[wid]['name']}", ui.ACCENT)
        if "ammo" in m:
            s, add = m["ammo"]
            if self.slots[s] and self.slots[s][2] >= 0:
                self.slots[s][2] += add
                self.audio.play("weapon_pickup", volume=0.6)
        if "g" in m:
            if m["g"] > self.nades:
                self.audio.play("weapon_pickup", volume=0.6)
            self.nades = m["g"]

    def spawn_me(self, x, y):
        self.body = Body(x, y)
        self.body.ground = True
        self.alive = True
        self.hp, self.armor = 100, 0
        self.protect = 2.0
        self.death_info = None
        self.killer = None
        self.reload_t = 0.0
        self.spin = 0.0
        self.nade_hold = None
        self.cam_x = min(max(0.0, x - VW / 2), WORLD_W - VW) if self.local_t < 0.5 else self.cam_x

    def on_event(self, e):
        k = e[0]
        au = self.audio
        if k == "sh":
            _k, pid, wid, x, y, angs, dists = e
            f = self.fighters.get(pid)
            if pid == self.me or f is None:
                return
            f.shot_t = self.local_t
            f.kick = min(1.0, f.kick + WEAPONS[wid]["kick"] * 0.3)
            W = WEAPONS[wid]
            for a10, d in zip(angs, dists):
                a = math.radians(a10 / 10)
                self.visual_shot(wid, x, y, a, d, remote=True)
            a0 = math.radians(angs[0] / 10)
            self.fx.flash(x, y, a0, 1.3 if wid in ("sg", "sn") else 1.0)
            if W.get("shell"):
                self.fx.shell(x, y, -1 if math.cos(a0) < 0 else 1, wid == "sg")
            if wid != "mg" or random.random() < 0.5:
                au.play(W["sound"], pos=(x, y))
            # bullet whiz
            if self.alive:
                mx, my = self.body.x, self.body.y - 16
                for a10, d in zip(angs, dists):
                    a = math.radians(a10 / 10)
                    t = (mx - x) * math.cos(a) + (my - y) * math.sin(a)
                    if 40 < t < d:
                        px, py = x + math.cos(a) * t, y + math.sin(a) * t
                        if math.hypot(px - mx, py - my) < 60:
                            au.play("bullet_whiz", volume=0.8)
                            break
        elif k == "pr":
            _k, i, kind, x, y, vx, vy, owner, cid = e
            p = {"kind": kind, "x": x, "y": y, "vx": vx, "vy": vy, "t": 0.0, "owner": owner, "ox": 0.0, "oy": 0.0,
                 "beep": 0.0, "seen": self.local_t}
            if owner == self.me and cid in self.lproj:
                lp = self.lproj.pop(cid)
                p["ox"], p["oy"] = lp["x"] - x, lp["y"] - y
                p["t"] = lp["t"]
            elif owner != self.me:
                f = self.fighters.get(owner)
                if kind == "fr":
                    au.play("grenade_throw", pos=(x, y))
                else:
                    wid = "rl" if kind == "rk" else "gl"
                    au.play(WEAPONS[wid]["sound"], pos=(x, y))
                    self.fx.flash(x, y, math.atan2(vy, vx), 1.4)
                    if f:
                        f.shot_t = self.local_t
                        f.kick = 1.0
            self.proj[i] = p
        elif k == "bo":
            _k, i, x, y, vx, vy = e
            p = self.proj.get(i)
            if p:
                p["ox"] += p["x"] - x
                p["oy"] += p["y"] - y
                p["x"], p["y"], p["vx"], p["vy"] = x, y, vx, vy
                if abs(vy) > 60 or abs(vx) > 60:
                    au.play("grenade_bounce", pos=(x, y), volume=0.7)
        elif k == "px":
            self.proj.pop(e[1], None)
        elif k == "ex":
            _k, x, y, rad, kind, pid_ = e
            self.proj.pop(pid_, None)
            self.fx.explosion(x, y, rad, kind)
            au.play("explosion", pos=(x, y))
            d = math.hypot(x - (self.cam_x + VW / 2), y - (self.cam_y + VH / 2))
            self.shake = max(self.shake, 22 * max(0.0, 1 - d / 1100))
        elif k == "h":
            self.on_hit(e)
        elif k == "k":
            self.on_kill(e)
        elif k == "sp":
            _k, pid, x, y = e
            f = self.fighters.get(pid)
            if f:
                f.alive = True
                f.buf.clear()
                f.x, f.y = float(x), float(y)
                f.hp = 100
            if pid == self.me:
                self.spawn_me(x, y)
                au.play("respawn")
            self.fx.puff(x, y - 16, 6, 30, 0.5, (200, 230, 255))
            self.fx.sparks(x, y - 20, 0, -1, 10, (180, 230, 255), 200)
        elif k == "it":
            _k, i, up = e
            if 0 <= i < len(self.items_up):
                was = self.items_up[i]
                self.items_up[i] = bool(up)
                kind, x, y = self.lv.items[i]
                if not up and was and self.alive and abs(self.body.x - x) < 70 and abs(self.body.y - y) < 70:
                    if kind in ("hp", "ar"):
                        au.play("health_pickup")
                        self.hud.toast("+50 health" if kind == "hp" else "+60 armor", ui.GOOD)
                    elif kind == "gr":
                        self.hud.toast("+2 grenades", ui.GOOD)
                if up:
                    self.fx.sparks(x, y - 20, 0, -1, 6, (255, 240, 180), 160)
        elif k == "dr":
            _k, i, wid, x, y = e
            self.drops[i] = (wid, x, y)
        elif k == "dx":
            self.drops.pop(e[1], None)
        elif k == "br":
            _k, i, up = e
            if 0 <= i < len(self.barrels_up):
                self.barrels_up[i] = bool(up)
        elif k == "an":
            _k, pid, text = e
            if pid == self.me:
                self.hud.announce(text, ui.GOLD)
                au.play("kill_confirm", volume=0.8)
            else:
                self.hud.toast(f"{self.name_of(pid)}: {text}", (230, 200, 160))
        elif k == "ml":
            _k, pid, a10 = e
            f = self.fighters.get(pid)
            if f and pid != self.me:
                a = math.radians(a10 / 10)
                self.fx.swing(f.x, f.y - 16, a, -1 if math.cos(a) < 0 else 1)
                au.play("melee_swing", pos=(f.x, f.y))
        elif k == "j":
            _k, pid, name, outfit, team, bot = e
            self.fighters[pid] = Crab(pid, name, outfit, team, bool(bot))
            self.names[pid] = name
            self.hud.toast(f"{name} joined the fight", (180, 220, 255))
        elif k == "l":
            f = self.fighters.pop(e[1], None)
            if f:
                self.hud.toast(f"{f.name} left", (180, 180, 196))
        elif k == "ph":
            if e[1] == "play":
                self.phase = "play"
                self.play_t = 0.0
                au.play("match_start")

    def on_hit(self, e):
        _k, vic, att, dmg, x, y, dx, dy, hs, wid = e
        dx, dy = dx / 100, dy / 100
        W = WEAPONS.get(wid)
        predicted = att == self.me and W is not None and W["kind"] in ("hit", "beam")
        f = self.fighters.get(vic)
        if f:
            f.hit_t = 0.09
            f.last_hurt = self.local_t
        if not predicted and wid != "ft":
            n = 8 + min(14, dmg // 6)
            self.fx.blood(x, y, dx, dy, n, 300 if wid not in ("rl", "gl", "nd", "br") else 380)
        elif wid == "ft":
            self.fx.fire(x, y, 0, -40, 0.4, 9)
        if wid == "kn":
            self.audio.play("melee_hit", pos=(x, y))
            self.fx.blood(x, y, dx, dy, 16, 340)
        if vic == self.me:
            self.audio.play("hit_player", volume=0.9)
            if att and att != self.me:
                src = self.fighters.get(att)
                if src:
                    ang = math.atan2(src.y - self.body.y, src.x - self.body.x)
                    self.hud.hits_dir.append([self.hud.t, ang])
            self.shake = max(self.shake, 3 + dmg * 0.08)
        elif att == self.me:
            self.hud.hitmark = 0.25
            col = ui.GOLD if hs else (255, 255, 255)
            surf = self.hud.tx.get(str(dmg) + ("!" if hs else ""), 22 if hs else 18, col)
            self.fx.number(x + random.uniform(-8, 8), y - 30, surf)
            if hs:
                self.audio.play("headshot")
            else:
                self.audio.play("hit_player", pos=(x, y), volume=0.6)
        else:
            self.audio.play("hit_player", pos=(x, y), volume=0.5)

    def on_kill(self, e):
        _k, vic, killer, wid, hs, expl, x, y, dx, dy = e
        dx, dy = dx / 100, dy / 100
        f = self.fighters.get(vic)
        vname = self.name_of(vic)
        kname = self.name_of(killer) if killer and killer != vic else ""
        kf = self.fighters.get(killer)
        kcol = TEAM_COL.get(kf.team, (245, 242, 236)) if (self.teams and kf) else (
            ui.GOLD if killer == self.me else (245, 242, 236))
        vcol = TEAM_COL.get(f.team, (245, 242, 236)) if (self.teams and f) else (
            ui.GOLD if vic == self.me else (245, 242, 236))
        self.hud.add_kill(kname, kcol, wid, vname, vcol, bool(hs), bool(expl))
        # where is the body right now?
        if vic == self.me:
            bx, by = self.body.x, self.body.y
            outfit = f.outfit if f else {}
            flip = self.face < 0
        elif f:
            bx, by = f.x, f.y
            outfit = f.outfit
            flip = bool(f.flags & F_LEFT)
        else:
            bx, by, outfit, flip = x, y, {}, False
        if f:
            f.alive = False
            f.buf.clear()
        r = random.uniform
        if expl:
            self.fx.corpse(bx, by, outfit, flip, dx * 650 + r(-80, 80), -520 + dy * 200, r(600, 1000) * (1 if dx >= 0 else -1))
            col = f.col if f else (217, 119, 87)
            self.fx.spawn_gibs(bx, by - 16, col, 7, dx, dy)
            self.fx.blood(bx, by - 16, dx, dy - 0.5, 40, 520, 1.5)
        else:
            self.fx.corpse(bx, by, outfit, flip, dx * 260 + r(-40, 40), -260 + dy * 60, r(250, 520) * (1 if dx >= 0 else -1))
            self.fx.blood(bx, by - 18, dx, dy, 26, 360, 0.9)
            if hs:
                self.fx.blood(bx, by - 26, dx, -0.6, 18, 300, 1.2)
        self.audio.play("death", pos=(bx, by))
        if vic == self.me:
            self.alive = False
            self.respawn_in = RESPAWN
            self.killer = killer if killer and killer != vic else None
            self.nade_hold = None
            if not killer or killer == vic:
                self.death_info = "You blew yourself up!" if expl else "You took yourself out."
                self.death_sub = None
            else:
                how = WNAME.get(wid, "a weapon")
                if wid in WEAPONS:
                    how = "the " + how
                self.death_info = f"Killed by {kname} with {how}" + (" (headshot!)" if hs else "")
                kr = next((row for row in self.scores if row[0] == killer), None)
                self.death_sub = f"{kname} has {kr[1] + 1} kills" + (" - payback time" if kr else "") if kr else None
            self.shake = max(self.shake, 10)
        if killer == self.me and vic != self.me:
            self.hud.killmark = 0.5
            self.audio.play("kill_confirm")
            self.hud.toast(f"You fragged {vname}" + (" - headshot!" if hs else ""), (255, 236, 200))

    # ------------------------------------------------------------ input
    def event(self, ev):
        c = self.controls
        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
            self.menu_open = True
            self.set_cursor(True)
            return False
        self.menu_open = False
        used = False
        if ev.type == pygame.MOUSEMOTION:
            if self.kb_aim:
                if self.mouse_ref is None:
                    self.mouse_ref = ev.pos
                elif math.hypot(ev.pos[0] - self.mouse_ref[0], ev.pos[1] - self.mouse_ref[1]) > 12:
                    self.kb_aim = False
                    self.mouse_ref = None
            return True
        if ev.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN, pygame.MOUSEWHEEL):
            if c.pressed(ev, "jump"):
                self.jump_q = True
                used = True
            if c.pressed(ev, "fire"):
                self.fire_pressed = True
                self.clicked = False
                used = True
            if c.pressed(ev, "reload"):
                self.start_reload()
                used = True
            wheel_switch = ev.type == pygame.MOUSEWHEEL and any(b in ("wheelup", "wheeldown")
                                                                 for b in c.binds.get("switch", []))
            if c.pressed(ev, "switch") or wheel_switch:
                self.switch()
                used = True
            if c.pressed(ev, "pickup"):
                self.pickup()
                used = True
            if c.pressed(ev, "melee"):
                self.do_melee()
                used = True
            if c.pressed(ev, "grenade"):
                if self.can_act() and self.nades > 0:
                    self.nade_hold = 0.0
                used = True
            if c.pressed(ev, "zoom"):
                if self.cur_wid() == "sn" and self.alive:
                    self.audio.play("scope", volume=0.7)
                used = True
            if c.pressed(ev, "aim_up") or c.pressed(ev, "aim_down"):
                if not self.kb_aim:
                    self.kb_aim = True
                    self.mouse_ref = None
                    self.elev = math.atan2(math.sin(self.aim), abs(math.cos(self.aim)))
                used = True
            if c.pressed(ev, "scores"):
                used = True
            if c.pressed(ev, "left") or c.pressed(ev, "right") or c.pressed(ev, "jet") or c.pressed(ev, "down"):
                used = True
        elif ev.type in (pygame.KEYUP, pygame.MOUSEBUTTONUP):
            if c.released(ev, "grenade"):
                self.throw_nade()
                used = True
            if c.released(ev, "fire"):
                self.clicked = False
        return used

    def set_cursor(self, visible):
        if self.cursor_hidden is None or self.cursor_hidden == visible:
            try:
                pygame.mouse.set_visible(visible)
            except pygame.error:
                pass
            self.cursor_hidden = not visible

    def start_reload(self):
        s = self.slots[self.sel]
        if not s or not self.alive or self.reload_t > 0:
            return
        wid, mag, res = s
        if mag >= WEAPONS[wid]["mag"] or res == 0:
            return
        self.reload_t = WEAPONS[wid]["reload"]
        self.spin = 0.0
        self.audio.play("reload")

    def switch(self):
        other = 1 - self.sel
        if not self.alive or not self.slots[other]:
            return
        self.sel = other
        self.reload_t = 0.0
        self.switch_t = 0.25
        self.spin = 0.0
        self.audio.play("weapon_pickup", volume=0.4)
        self.ctx.send({"t": "g.slot", "s": self.sel})

    def near_pickup(self):
        b = self.body
        best, best_d = None, 64.0
        for i, (kind, x, y) in enumerate(self.lv.items):
            if self.items_up[i] and kind.startswith("w:"):
                d = math.hypot(x - b.x, (y - b.y) * 0.8)
                if d < best_d:
                    best, best_d = (i, kind[2:]), d
        for i, (wid, x, y) in self.drops.items():
            d = math.hypot(x - b.x, (y - b.y) * 0.8)
            if d < best_d:
                best, best_d = (i, wid), d
        return best

    def pickup(self):
        if not self.alive:
            return
        n = self.near_pickup()
        if n:
            self.ctx.send({"t": "g.pick", "i": n[0]})

    def do_melee(self):
        if not self.can_act() or self.melee_cd > 0:
            return
        self.melee_cd = MELEE_COOLDOWN
        gx, gy = self.pivot()
        self.fx.swing(gx, gy, self.aim, self.face)
        self.audio.play("melee_swing")
        self.ctx.send({"t": "g.melee", "a": round(math.degrees(self.aim), 1)})

    def throw_nade(self):
        if self.nade_hold is None:
            return
        power = self.nade_power()
        self.nade_hold = None
        if not self.can_act() or self.nades <= 0:
            return
        sp = NADE["speed_min"] + (NADE["speed_max"] - NADE["speed_min"]) * power
        gx, gy = self.pivot()
        vx = math.cos(self.aim) * sp + self.body.vx * 0.3
        vy = math.sin(self.aim) * sp + self.body.vy * 0.2
        cid = self.next_cid
        self.next_cid += 1
        self.lproj[cid] = {"kind": "fr", "x": gx, "y": gy, "vx": vx, "vy": vy, "t": 0.0, "owner": self.me,
                           "ox": 0.0, "oy": 0.0, "beep": 0.0}
        self.nades -= 1
        self.audio.play("grenade_throw")
        self.ctx.send({"t": "g.nade", "x": round(gx, 1), "y": round(gy, 1), "vx": round(vx), "vy": round(vy),
                       "c": cid})

    # ------------------------------------------------------------ update
    def update(self, dt):
        self.stats["frames"] += 1
        self.local_t += dt
        self.hud.update(dt)
        want_cursor = self.menu_open or not self.ready
        self.set_cursor(want_cursor)
        if self.phase == "over":
            self.over_t -= dt
            self.timescale = min(1.0, self.timescale + dt * 0.35) if self.over_t < 3.5 else 0.25
        fdt = dt * self.timescale
        if not self.ready:
            return
        c = self.controls
        self.show_scores = c.down("scores")
        if self.phase == "count":
            self.phase_t -= dt
            n = math.ceil(max(0.0, self.phase_t))
            if n != self.last_count and n > 0:
                self.last_count = n
                self.audio.play("countdown")
            if self.phase_t <= -0.5:
                self.phase = "play"
        elif self.phase == "play":
            self.play_t += dt
        self.update_me(dt, c)
        now_s = self.server_now() - INTERP
        for f in self.fighters.values():
            if f.pid != self.me:
                self.interp(f, now_s, dt)
        self.update_proj(fdt)
        self.update_world_fx(fdt)
        self.fx.update(fdt)
        self.update_camera(dt)
        self.audio.listener = (self.cam_x + VW / 2, self.cam_y + VH / 2)

    def update_me(self, dt, c):
        b = self.body
        self.melee_cd -= dt
        if self.switch_t > 0:
            self.switch_t -= dt
        if not self.alive:
            self.respawn_in -= dt
            self.prompt = None
            self.jump_q = False
            self.fire_pressed = False
            return
        if self.protect > 0:
            self.protect -= dt
        # aim
        if self.kb_aim:
            up, dn = c.down("aim_up"), c.down("aim_down")
            self.elev = max(-1.5, min(1.5, self.elev + ((1 if dn else 0) - (1 if up else 0)) * 2.4 * dt))
            if c.down("left") and not c.down("right"):
                self.face = -1
            elif c.down("right") and not c.down("left"):
                self.face = 1
            self.aim = math.atan2(math.sin(self.elev), math.cos(self.elev) * self.face)
        else:
            mx, my = self.mouse()
            gx, gy = self.pivot()
            wx, wy = mx + self.cam_x, my + self.cam_y
            if abs(wx - gx) + abs(wy - gy) > 4:
                self.aim = math.atan2(wy - gy, wx - gx)
            self.face = -1 if math.cos(self.aim) < 0 else 1
        # physics (fixed steps)
        wid = self.cur_wid()
        W = WEAPONS[wid]
        firing = c.down("fire") and self.can_act()
        slow = W.get("slow", 1.0) if (W.get("spin") and self.spin > 0) else 1.0
        self.acc = min(0.1, self.acc + dt)
        while self.acc >= STEP:
            self.acc -= STEP
            ev = phys_step(b, self.lv, STEP, left=c.down("left"), right=c.down("right"), jump=self.jump_q,
                           jet=c.down("jet"), down=c.down("down"), slow=slow)
            self.jump_q = False
            if ev & JUMPED:
                self.audio.play("jump", volume=0.6)
                self.fx.dust(b.x, b.y, 3)
            if ev & LANDED and b.land_v > 380:
                self.audio.play("land", volume=min(1.0, b.land_v / 900))
                self.fx.dust(b.x, b.y, 6)
                self.shake = max(self.shake, b.land_v / 220)
            if b.step_dy:
                self.step_vis += b.step_dy
            if b.ground and abs(b.vx) > 30:
                self.walk += abs(b.vx) * STEP
                self.foot_t += abs(b.vx) * STEP
                if self.foot_t > 70:
                    self.foot_t = 0.0
                    self.audio.play("footstep", volume=0.45)
        self.step_vis *= math.exp(-dt * 14)
        if b.jet:
            self.audio.loop("jet:me", "jetpack")
        # weapon
        self.bloom = max(0.0, self.bloom - dt * 10)
        self.kick *= math.exp(-dt * 14)
        self.fire_cd = max(-0.05, self.fire_cd - dt)
        if self.reload_t > 0:
            self.reload_t -= dt
            if self.reload_t <= 0:
                self.reload_t = 0.0
                s = self.slots[self.sel]
                if s:
                    need = WEAPONS[s[0]]["mag"] - s[1]
                    take = need if s[2] < 0 else min(need, s[2])
                    s[1] += take
                    if s[2] >= 0:
                        s[2] -= take
        if W.get("spin"):
            if firing and self.reload_t <= 0:
                self.spin = min(W["spin"], self.spin + dt)
                if self.spin < W["spin"]:
                    self.audio.loop("spin:me", "minigun", volume=0.35)
            else:
                self.spin = max(0.0, self.spin - dt * 1.5)
        if firing and (W["auto"] or self.fire_pressed):
            n = 0
            while self.fire_cd <= 0 and n < 3 and self.try_fire():
                n += 1
                if not W["auto"]:
                    break
        self.fire_pressed = False
        if W["kind"] == "flame" and firing and self.slots[self.sel] and self.slots[self.sel][1] > 0 \
                and self.reload_t <= 0:
            self.audio.loop("flame:me", "flamethrower")
        if self.nade_hold is not None:
            self.nade_hold += dt
        # pickup prompt
        self.prompt = None
        n = self.near_pickup()
        if n:
            have = [s[0] for s in self.slots if s]
            if n[1] not in have and None not in self.slots:
                self.prompt = f"{self.ctl_label('pickup')}: swap {WEAPONS[self.cur_wid()]['name']} for the " \
                              f"{WEAPONS[n[1]]['name']}"
        # send my state
        self.send_t -= dt
        if self.send_t <= 0:
            self.send_t = SEND_EVERY
            flags = (F_LEFT if self.face < 0 else 0) | (F_CROUCH if b.crouch else 0) | (F_JET if b.jet else 0) | (
                F_GROUND if b.ground else 0) | (F_FIRE if (firing and (W["kind"] == "flame" or W.get("spin")))
                                                else 0) | (F_RELOAD if self.reload_t > 0 else 0) | (
                F_ZOOM if self.zoomed() else 0)
            self.ctx.send({"t": "g.st", "s": [round(b.x, 1), round(b.y, 1), round(b.vx), round(b.vy),
                                              round(math.degrees(self.aim)) % 360, flags, self.cur_wid()]})
        me = self.fighters.get(self.me)
        if me:
            me.x, me.y = b.x, b.y
            me.alive = True

    def try_fire(self):
        if not self.can_act() or self.reload_t > 0:
            return False
        s = self.slots[self.sel]
        if not s:
            return False
        wid, mag, res = s
        W = WEAPONS[wid]
        if self.fire_cd > 0:
            return False
        if W.get("spin") and self.spin < W["spin"]:
            return False
        if mag <= 0:
            if not self.clicked:
                self.audio.play("empty_click")
                self.clicked = True
            if res != 0:
                self.start_reload()
            return False
        self.fire_cd += 1.0 / W["rate"]
        s[1] -= 1
        self.protect = 0.0
        b = self.body
        spread = self.spread_now()
        hx, hy, mx, my, _img, _grip = self.muzzle(wid, b.x, b.y, self.aim, b.crouch, self.face)
        gx, gy = self.pivot()
        if not self.lv.los(gx, gy, mx, my):
            mx, my = gx, gy
        n = W.get("pellets", 1)
        r = random.Random()
        if n > 1:
            angles = [self.aim + math.radians(spread * (2 * (k + r.random()) / n - 1)) for k in range(n)]
        else:
            angles = [self.aim + math.radians(r.gauss(0, spread * 0.5))]
        kind = W["kind"]
        cid = 0
        if kind in ("hit", "beam"):
            for a in angles:
                d = self.local_ray(wid, mx, my, a, pierce=(kind == "beam"))
                self.visual_shot(wid, mx, my, a, d, remote=False)
        elif kind == "proj":
            cid = self.next_cid
            self.next_cid += 1
            sp = W["speed"]
            a = angles[0]
            vx, vy = math.cos(a) * sp, math.sin(a) * sp
            if W["proj"] == "rk":
                vx += b.vx * 0.15
            self.lproj[cid] = {"kind": W["proj"], "x": mx, "y": my, "vx": vx, "vy": vy, "t": 0.0, "owner": self.me,
                               "ox": 0.0, "oy": 0.0, "beep": 0.0}
        elif kind == "flame":
            for _ in range(3):
                a = angles[0] + r.uniform(-0.12, 0.12)
                v = W["speed"] * r.uniform(0.7, 1.15)
                self.fx.fire(mx, my, math.cos(a) * v + b.vx * 0.5, math.sin(a) * v + b.vy * 0.3, r.uniform(0.35, 0.6),
                             r.choice((6, 9, 12)))
        if kind != "flame":
            self.fx.flash(mx, my, self.aim, 1.4 if wid in ("sg", "sn", "rl") else 1.0)
            self.audio.play(W["sound"], volume=0.9)
            if W.get("shell"):
                self.fx.shell(hx, hy, self.face, wid == "sg")
        self.kick = min(1.5, self.kick + W["kick"] * 0.35)
        self.bloom = min(12.0, self.bloom + W["recoil"] * 0.28)
        self.shake = max(self.shake, W.get("shake", 1.0))
        if wid == "sg" and not b.ground:
            b.vx -= math.cos(self.aim) * 140
            b.vy -= math.sin(self.aim) * 140
        if wid == "rl":
            b.vx -= math.cos(self.aim) * 90
        me = self.fighters.get(self.me)
        if me:
            me.shot_t = self.local_t
        self.ctx.send({"t": "g.fire", "w": wid, "x": round(mx, 1), "y": round(my, 1),
                       "a": [round(math.degrees(a) * 10) for a in angles], "c": cid,
                       "rt": round(self.server_now() - INTERP, 3)})
        if s[1] <= 0 and s[2] != 0:
            self.start_reload()
        return True

    def local_ray(self, wid, ox, oy, a, pierce=False):
        """Where my bullet stops (walls, crabs as I see them, barrels) + instant impact effects."""
        W = WEAPONS[wid]
        dx, dy = math.cos(a), math.sin(a)
        rng = W["range"]
        dwall = self.lv.raycast(ox, oy, dx, dy, rng)
        hits = []
        for f in self.fighters.values():
            if f.pid == self.me or not f.alive or (self.teams and f.team == self.my_team):
                continue
            h = PH_CROUCH if f.flags & F_CROUCH else PH
            t = ray_box(ox, oy, dx, dy, f.x - HB_W / 2, f.y - h, f.x + HB_W / 2, f.y)
            if t is not None and t < dwall:
                hits.append((t, f))
        for i, (x, y) in enumerate(self.lv.barrels):
            if self.barrels_up[i]:
                t = ray_box(ox, oy, dx, dy, x - BARREL["w"] / 2, y - BARREL["h"], x + BARREL["w"] / 2, y)
                if t is not None and t < dwall:
                    hits.append((t, None))
        hits.sort(key=lambda h: h[0])
        end = dwall
        for t, f in hits:
            px, py = ox + dx * t, oy + dy * t
            if f is not None:
                f.hit_t = 0.09
                if not (f.flags & F_PROT):
                    self.fx.blood(px, py, dx, dy, 10 if wid != "sg" else 5, 320)
            else:
                self.fx.sparks(px, py, -dx, -dy, 5, (255, 200, 120))
            if not pierce:
                end = t
                break
        if end >= dwall - 0.5 and dwall < rng:
            px, py = ox + dx * dwall, oy + dy * dwall
            self.fx.sparks(px - dx * 2, py - dy * 2, -dx, -dy, 4)
            self.fx.puff(px - dx * 4, py - dy * 4, 3, 9, 0.4, (130, 124, 120))
            if random.random() < 0.3:
                self.audio.play("hit_wall", pos=(px, py), volume=0.5)
        return end

    def visual_shot(self, wid, x, y, a, d, remote):
        W = WEAPONS[wid]
        if W["kind"] == "beam":
            self.fx.beam(x, y, x + math.cos(a) * d, y + math.sin(a) * d, W["tracer"])
        else:
            self.fx.tracer(x, y, a, d, W.get("tracer", (255, 230, 150)), W.get("speed", 3000),
                           3 if wid in ("sn", "sg") else 2, trail=(wid == "sn"))
        if remote and d < W.get("range", 1000) - 1:
            px, py = x + math.cos(a) * d, y + math.sin(a) * d
            if not any(f.alive and abs(f.x - px) < 20 and -36 < py - f.y < 4 for f in self.fighters.values()):
                self.fx.sparks(px, py, -math.cos(a), -math.sin(a), 3)

    def interp(self, f, rt, dt):
        buf = f.buf
        if not buf or not f.alive:
            return
        ox = f.x
        if rt <= buf[0][0]:
            e = buf[0]
            f.x, f.y, f.vx, f.vy, f.aim, f.flags, f.wid = e[1], e[2], e[3], e[4], math.radians(e[5]), e[6], e[7]
        elif rt >= buf[-1][0]:
            e = buf[-1]
            ex = min(0.12, rt - e[0])
            f.x, f.vx, f.vy, f.aim, f.flags, f.wid = e[1] + e[3] * ex, e[3], e[4], math.radians(e[5]), e[6], e[7]
            f.y = e[2] if e[6] & F_GROUND else e[2] + e[4] * ex
        else:
            i = len(buf) - 2
            while i > 0 and buf[i][0] > rt:
                i -= 1
            a, b = buf[i], buf[i + 1]
            span = b[0] - a[0]
            k = (rt - a[0]) / span if span > 1e-6 else 1.0
            f.x = a[1] + (b[1] - a[1]) * k
            f.y = a[2] + (b[2] - a[2]) * k
            f.vx = a[3] + (b[3] - a[3]) * k
            f.vy = a[4] + (b[4] - a[4]) * k
            da = (b[5] - a[5] + 540) % 360 - 180
            f.aim = math.radians(a[5] + da * k)
            src = b if k > 0.5 else a
            f.flags, f.wid = src[6], src[7]
        moved = abs(f.x - ox)
        if f.flags & F_GROUND and moved > 0.3:
            f.walk += moved
            f.step_d += moved
            if f.step_d > 80:
                f.step_d = 0.0
                self.audio.play("footstep", pos=(f.x, f.y), volume=0.35)
        f.hit_t = max(0.0, f.hit_t - dt)
        f.kick *= math.exp(-dt * 12)

    def update_proj(self, dt):
        lv = self.lv
        for store in (self.proj, self.lproj):
            for p in list(store.values()):
                p["t"] += dt
                spec = PROJ[p["kind"]]
                p["vy"] += spec["grav"] * dt
                nx, ny = p["x"] + p["vx"] * dt, p["y"] + p["vy"] * dt
                if lv.solid_px(nx, ny):
                    if p["kind"] == "rk":
                        p["vx"] = p["vy"] = 0.0
                    else:
                        if lv.solid_px(nx, p["y"]):
                            p["vx"] *= -spec["bounce"]
                        else:
                            p["vy"] *= -spec["bounce"]
                            p["vx"] *= 0.75
                            if abs(p["vy"]) < 90:
                                p["vy"] = 0.0
                else:
                    p["x"], p["y"] = nx, ny
                p["ox"] *= math.exp(-dt * 10)
                p["oy"] *= math.exp(-dt * 10)
                x, y = p["x"] + p["ox"], p["y"] + p["oy"]
                if p["kind"] == "rk":
                    if random.random() < 0.9:
                        self.fx.puff(x - p["vx"] * 0.02, y - p["vy"] * 0.02, 3, 15, 0.7, (150, 146, 150),
                                     random.uniform(-15, 15), random.uniform(-25, 5))
                    self.fx.fire(x - p["vx"] * 0.015, y - p["vy"] * 0.015, -p["vx"] * 0.1, -p["vy"] * 0.1, 0.12, 6)
                elif p["kind"] == "fr":
                    p["beep"] -= dt
                    left = NADE["fuse"] - p["t"]
                    if p["beep"] <= 0 and left > 0:
                        p["beep"] = 0.5 if left > 1.0 else 0.18
                        self.audio.play("countdown", pos=(x, y), volume=0.35)
                if p["t"] > 6 or y > WORLD_H + 100:
                    store.pop(next(k for k, v in store.items() if v is p), None)
        # predicted projectiles the server never confirmed
        for cid in [k for k, p in self.lproj.items() if p["t"] > 0.5]:
            self.lproj.pop(cid, None)

    def update_world_fx(self, dt):
        r = random.random
        # factory smoke, burning crabs, jet flames, flamethrowers
        self.smoke_t -= dt
        if self.smoke_t <= 0:
            self.smoke_t = 0.12
            for x, y in self.smokers:
                if abs(x - self.cam_x - VW / 2) < 1200:
                    self.fx.puff(x + random.uniform(-10, 10), y - 6, 9, 42, 3.5, (60, 58, 66),
                                 random.uniform(10, 30), random.uniform(-60, -40))
        for f in self.fighters.values():
            if f.pid == self.me:
                x, y, flags, aim, wid = self.body.x, self.body.y, self.my_flags(), self.aim, self.cur_wid()
                alive = self.alive
            else:
                x, y, flags, aim, wid, alive = f.x, f.y, f.flags, f.aim, f.wid, f.alive
            if not alive:
                continue
            onscreen = -100 < x - self.cam_x < VW + 100 and -100 < y - self.cam_y < VH + 100
            face = -1 if flags & F_LEFT else 1
            if flags & F_JET:
                if onscreen:
                    jx, jy = x - face * 15, y - 8
                    self.fx.fire(jx + random.uniform(-3, 3), jy, random.uniform(-30, 30), random.uniform(200, 320),
                                 0.22, 9)
                    if r() < 0.4:
                        self.fx.puff(jx, jy + 10, 3, 12, 0.6, (120, 116, 124), random.uniform(-20, 20), 60)
                if f.pid != self.me:
                    self.audio.loop(f"jet:{f.pid}", "jetpack", pos=(x, y), volume=0.7)
            if flags & F_BURN and onscreen and r() < 0.7:
                self.fx.fire(x + random.uniform(-12, 12), y - random.uniform(4, 28), 0, -60, 0.4, 9)
            if f.pid != self.me and flags & F_FIRE and wid == "ft":
                gx, gy = x + face * GUN_X, y - (GUN_Y_CROUCH if flags & F_CROUCH else GUN_Y)
                mx, my = gx + math.cos(aim) * 40, gy + math.sin(aim) * 40
                if onscreen:
                    for _ in range(2):
                        a = aim + random.uniform(-0.12, 0.12)
                        v = WEAPONS["ft"]["speed"] * random.uniform(0.7, 1.15)
                        self.fx.fire(mx, my, math.cos(a) * v, math.sin(a) * v, random.uniform(0.35, 0.55),
                                     random.choice((6, 9, 12)))
                self.audio.loop(f"flame:{f.pid}", "flamethrower", pos=(x, y))
            if f.pid != self.me and flags & F_FIRE and wid == "mg":
                f.walk += 0

    def my_flags(self):
        b = self.body
        return (F_LEFT if self.face < 0 else 0) | (F_CROUCH if b.crouch else 0) | (F_JET if b.jet else 0) | (
            F_GROUND if b.ground else 0) | (F_BURN if self.burning else 0)

    def update_camera(self, dt):
        if self.alive:
            tx, ty = self.body.x, self.body.y - 50
            zoom = self.zoomed()
            if self.kb_aim:
                look = 430 if zoom else 130
                tx += math.cos(self.aim) * look
                ty += math.sin(self.aim) * look * 0.8
            else:
                mx, my = self.mouse()
                k = (1.1 if self.cur_wid() == "sn" else 0.75) if zoom else 0.28
                tx += (mx - VW / 2) * k
                ty += (my - VH / 2) * k
            tx += self.body.vx * 0.12
        else:
            kf = self.fighters.get(self.killer) if self.killer else None
            if kf and kf.alive:
                tx, ty = kf.x, kf.y - 50
            else:
                tx, ty = self.cam_x + VW / 2, self.cam_y + VH / 2
        tx -= VW / 2
        ty -= VH / 2
        k = 1 - math.exp(-dt * (6.0 if self.alive else 2.5))
        self.cam_x += (tx - self.cam_x) * k
        self.cam_y += (ty - self.cam_y) * k
        self.cam_x = min(max(0.0, self.cam_x), WORLD_W - VW)
        self.cam_y = min(max(0.0, self.cam_y), WORLD_H - VH)
        self.shake *= math.exp(-dt * 9)
        if self.shake > 0.3:
            s = self.shake
            self.shake_xy = (random.uniform(-s, s), random.uniform(-s, s))
        else:
            self.shake_xy = (0, 0)

    # ------------------------------------------------------------ drawing
    def draw(self, surf):
        t0 = time.perf_counter()
        cx = int(self.cam_x + self.shake_xy[0])
        cy = int(self.cam_y + self.shake_xy[1])
        cx = min(max(0, cx), WORLD_W - VW)
        cy = min(max(0, cy), WORLD_H - VH)
        t = self.local_t
        self.bd.draw(surf, cx, cy, t)
        self.terrain.draw(surf, cx, cy)
        self.draw_lamps(surf, cx, cy, t)
        self.fx.draw_decals(surf, cx, cy, VW, VH)
        self.draw_items(surf, cx, cy, t)
        self.fx.draw_back(surf, cx, cy, VW, VH, avatar.frame)
        for f in self.fighters.values():
            if f.pid != self.me and f.alive:
                self.draw_crab(surf, cx, cy, f, f.x, f.y, f.aim, f.flags, f.wid, f.kick, f.walk, f.hit_t)
        if self.alive and self.ready:
            me = self.fighters.get(self.me)
            if me is None:
                me = self.fighters[self.me] = Crab(self.me, self.my_name, {})
            me.hit_t = max(0.0, me.hit_t - 1 / 60)
            flags = self.my_flags() | (F_PROT if self.protect > 0 else 0)
            self.draw_crab(surf, cx, cy, me, self.body.x, self.body.y + self.step_vis, self.aim, flags,
                           self.cur_wid(), self.kick, self.walk, me.hit_t, mine=True)
        self.draw_proj(surf, cx, cy)
        self.fx.draw_front(surf, cx, cy, VW, VH)
        if self.nade_hold is not None and self.alive:
            self.draw_arc(surf, cx, cy)
        self.fx.draw_lights(surf, cx, cy, VW, VH)
        self.draw_tags(surf, cx, cy)
        self.hud.draw(surf)
        self.stats["draw_ms"] = (time.perf_counter() - t0) * 1000

    def draw_lamps(self, surf, cx, cy, t):
        for x, y in self.lv.lamps:
            sx, sy = x - cx, y - cy
            if -110 < sx < VW + 110 and -110 < sy < VH + 110:
                g = self.lamp_glow if y < 47 * TILE or y > 55 * TILE else self.lamp_glow
                if y > 54 * TILE:
                    g = self.small_glow
                surf.blit(g, (sx - g.get_width() // 2, sy - g.get_height() // 2 + 20),
                          special_flags=pygame.BLEND_RGB_ADD)
        if int(t * 1.5) % 2 == 0:
            for x, y in self.lights_deco:
                sx, sy = x + 12 - cx, y - cy
                if -20 < sx < VW + 20 and -20 < sy < VH + 20:
                    surf.fill((255, 60, 50), (sx - 3, sy - 3, 6, 6))
                    surf.blit(self.red_glow, (sx - 18, sy - 18), special_flags=pygame.BLEND_RGB_ADD)

    def draw_items(self, surf, cx, cy, t):
        sp = self.sprites
        for i, (kind, x, y) in enumerate(self.lv.items):
            sx, sy = x - cx, y - cy
            if not (-60 < sx < VW + 60 and -60 < sy < VH + 60):
                continue
            if not self.items_up[i]:
                surf.fill((70, 70, 90), (sx - 12, sy - 3, 24, 3))
                continue
            bob = math.sin(t * 3 + i) * 4
            g = self.item_glow if kind.startswith("w:") else self.item_glow2
            surf.blit(g, (sx - g.get_width() // 2, sy - 16 - g.get_height() // 2), special_flags=pygame.BLEND_RGB_ADD)
            surf.fill((255, 230, 150) if kind.startswith("w:") else (120, 255, 160), (sx - 14, sy - 3, 28, 3))
            if kind.startswith("w:"):
                img = sp.gun[kind[2:]]
            else:
                img = {"hp": sp.hp, "ar": sp.armor, "gr": sp.nadebox}[kind]
            surf.blit(img, (sx - img.get_width() // 2, sy - 16 - img.get_height() // 2 + bob))
        for i, (wid, x, y) in self.drops.items():
            sx, sy = x - cx, y - cy
            if -60 < sx < VW + 60 and -60 < sy < VH + 60:
                img = sp.gun[wid]
                surf.blit(img, (sx - img.get_width() // 2, sy - img.get_height() - 2))
        for i, (x, y) in enumerate(self.lv.barrels):
            if self.barrels_up[i]:
                sx, sy = x - cx, y - cy
                if -40 < sx < VW + 40 and -40 < sy < VH + 40:
                    img = sp.barrel
                    surf.blit(img, (sx - img.get_width() // 2, sy - img.get_height()))

    def claw(self, col):
        c = self.claws.get(col)
        if c is None:
            shade = tuple(int(v * 0.7) for v in col)
            c = R.art_surface([".kkk.", "kbbsk", "kbkk.", "kbbsk", ".kkk."], 3 if False else 2,
                              pal={"k": (14, 12, 20), "b": col, "s": shade})
            c = pygame.transform.scale(c, (12, 12))
            self.claws[col] = c
        return c

    def outline(self, img, col):
        key = (id(img), col)
        o = self.outlines.get(key)
        if o is None:
            m = pygame.mask.from_surface(img)
            o = m.to_surface(setcolor=(*col, 255), unsetcolor=(0, 0, 0, 0))
            if len(self.outlines) > 600:
                self.outlines.clear()
            self.outlines[key] = o
        return o

    def draw_crab(self, surf, cx, cy, f, x, y, aim, flags, wid, kick, walk, hit_t, mine=False):
        sx, sy = x - cx, y - cy
        if not (-80 < sx < VW + 80 and -90 < sy < VH + 60):
            return
        if flags & F_PROT and int(self.local_t * 10) % 2 == 0:
            alpha = 110
        else:
            alpha = None
        left = bool(flags & F_LEFT)
        face = -1 if left else 1
        crouch = bool(flags & F_CROUCH)
        if crouch:
            pose = CROUCH_POSE
        elif not flags & F_GROUND:
            pose = "jet" if flags & F_JET else ("air0" if (f.vy if not mine else self.body.vy) < 0 else "air1")
        elif abs(f.vx if not mine else self.body.vx) > 25:
            pose = "walk0" if int(walk / 22) % 2 else "walk1"
        else:
            f.blink -= 1 / 60
            if f.blink < 0:
                f.blink = random.uniform(2, 5)
            pose = "blink" if f.blink < 0.12 else "idle"
        sa = math.sin(aim)
        dy = -1 if sa < -0.55 else (1 if sa > 0.55 else 0)
        tint = "#ffffff" if hit_t > 0 else None
        img, (ax, ay) = avatar.frame(f.outfit, pose, 3, left, arms=False, look=(1, dy), tint=tint)
        bx, by = sx - ax, sy - ay
        # jetpack on the back
        jp = self.jetpack_f if left else self.jetpack
        surf.blit(jp, (sx - face * 19 - jp.get_width() // 2, sy - (24 if not crouch else 18)))
        o = self.outline(img, TEAM_COL[f.team] if (self.teams and f.team) else (14, 12, 20))
        d = 3 if self.teams else 2
        for ox, oy in ((-d, 0), (d, 0), (0, -d), (0, d)):
            surf.blit(o, (bx + ox, by + oy))
        if alpha:
            img.set_alpha(alpha)
            surf.blit(img, (bx, by))
            img.set_alpha(255)
        else:
            surf.blit(img, (bx, by))
        # gun + claws
        hx, hy, mx, my, gimg, grip = self.muzzle(wid, x, y, aim, crouch, face, kick)
        hx, hy = hx - cx, hy - cy
        col = f.col
        claw = self.claw(col)
        shade = tuple(int(v * 0.62) for v in col)
        shx, shy = sx + face * 13, sy - (14 if not crouch else 9)
        ca, sa2 = math.cos(aim), math.sin(aim)
        if wid != "pi":
            fx2, fy2 = hx + ca * 14, hy + sa2 * 14
            pygame.draw.line(surf, (14, 12, 20), (shx, shy - 3), (fx2, fy2), 7)
            pygame.draw.line(surf, shade, (shx, shy - 3), (fx2, fy2), 3)
            surf.blit(claw, (fx2 - 6, fy2 - 6))
        surf.blit(gimg, (hx - grip[0], hy - grip[1]))
        pygame.draw.line(surf, (14, 12, 20), (shx - face * 3, shy + 2), (hx, hy), 7)
        pygame.draw.line(surf, col, (shx - face * 3, shy + 2), (hx, hy), 3)
        surf.blit(claw, (hx - 6, hy - 6))
        if wid == "mg" and flags & F_FIRE:
            mxs, mys = mx - cx, my - cy
            if int(self.local_t * 30) % 2:
                surf.fill((255, 240, 200), (mxs - 2, mys - 2, 4, 4))
        if mine and self.reload_t > 0:
            k = 1 - self.reload_t / WEAPONS[wid]["reload"]
            pygame.draw.arc(surf, ui.GOLD, (sx - 14, sy - 74, 28, 28), math.pi / 2, math.pi / 2 + k * 2 * math.pi, 3)

    def draw_tags(self, surf, cx, cy):
        tx = self.hud.tx
        for f in self.fighters.values():
            if f.pid == self.me or not f.alive:
                continue
            sx, sy = f.x - cx, f.y - cy
            if not (-60 < sx < VW + 60 and -90 < sy < VH + 40):
                continue
            if f.name_img is None:
                col = TEAM_COL.get(f.team, (245, 242, 236)) if self.teams else (245, 242, 236)
                f.name_img = tx.get(f.name + (" [bot]" if f.bot else ""), 14, col)
            img = f.name_img
            surf.blit(img, (sx - img.get_width() // 2, sy - 70))
            ally = self.teams and f.team == self.my_team
            if ally or self.local_t - f.last_hurt < 3.0 or f.hp < 100:
                w = 34
                surf.fill((14, 14, 20), (sx - w // 2 - 1, sy - 52, w + 2, 5))
                c = ui.GOOD if f.hp > 60 else (ui.GOLD if f.hp > 30 else ui.BAD)
                surf.fill(c, (sx - w // 2, sy - 51, int(w * max(0, f.hp) / 100), 3))

    def draw_proj(self, surf, cx, cy):
        sp = self.sprites
        for store in (self.proj, self.lproj):
            for p in store.values():
                x, y = p["x"] + p["ox"] - cx, p["y"] + p["oy"] - cy
                if not (-30 < x < VW + 30 and -30 < y < VH + 30):
                    continue
                k = p["kind"]
                if k == "rk":
                    a = math.degrees(math.atan2(p["vy"], p["vx"]))
                    step = int(round(a / 10)) % 36
                    key = ("rk", step)
                    img = sp.circles.get(key)
                    if img is None:
                        img = pygame.transform.rotate(sp.rocket, -step * 10)
                        sp.circles[key] = img
                    surf.blit(img, (x - img.get_width() // 2, y - img.get_height() // 2))
                else:
                    img = sp.nade if k == "fr" else sp.shell
                    surf.blit(img, (x - img.get_width() // 2, y - img.get_height() // 2))
                    if k == "fr" and int(p["t"] * (4 if NADE["fuse"] - p["t"] > 1 else 12)) % 2 == 0:
                        surf.fill((255, 60, 50), (x - 1, y - 6, 3, 3))

    def draw_arc(self, surf, cx, cy):
        power = self.nade_power()
        sp = NADE["speed_min"] + (NADE["speed_max"] - NADE["speed_min"]) * power
        gx, gy = self.pivot()
        vx = math.cos(self.aim) * sp + self.body.vx * 0.3
        vy = math.sin(self.aim) * sp + self.body.vy * 0.2
        g = PROJ["fr"]["grav"]
        x, y = gx, gy
        for i in range(28):
            for _ in range(3):
                vy += g * 0.02
                nx, ny = x + vx * 0.02, y + vy * 0.02
                if self.lv.solid_px(nx, ny):
                    surf.fill((255, 80, 60), (x - cx - 4, y - cy - 4, 8, 8))
                    return
                x, y = nx, ny
            if i % 2 == 0:
                surf.fill((255, 255, 255), (x - cx - 2, y - cy - 2, 4, 4))

    def close(self):
        try:
            self.audio.stop_all()
        except Exception:
            pass
        try:
            pygame.mouse.set_visible(True)
        except pygame.error:
            pass
