"""hub.py - the LAN party window: find or host a room, lobby (players, chat, game + options), play, results.

Started by the desktop pet as `Clawd.exe --games` (or `python clawd.py --games`). One pygame window, 1280x720
logical pixels scaled to the screen (F11 = fullscreen). The host's PC runs the room (net.Host); everybody,
the host included, talks to it as a net.Client.
"""
import math
import os
import random
import sys
import threading
import time
import traceback
import types

import pygame

import games
from games import avatar, net, ui
from games.audio import Audio
from games.common import FPS, H, W, default_name, load_cfg, log, my_outfit, save_cfg
from games.controls import Controls, binding_of_event, pretty


class Context(types.SimpleNamespace):
    """What a GameClient gets (see games/base.py)."""


# ---------------------------------------------------------------- background

class Backdrop:
    def __init__(self):
        rng = random.Random(7)
        self.dots = [(rng.uniform(0, W), rng.uniform(0, H), rng.uniform(6, 26), rng.choice((2, 3, 4)))
                     for _ in range(70)]
        self.t = 0.0
        self.base = pygame.Surface((W, H))
        for y in range(H):
            k = y / H
            self.base.fill((int(17 + 10 * k), int(19 + 6 * k), int(26 + 16 * k)), (0, y, W, 1))

    def draw(self, surf, dt):
        self.t += dt
        surf.blit(self.base, (0, 0))
        for x, y, sp, s in self.dots:
            yy = (y - self.t * sp) % H
            pygame.draw.rect(surf, (44, 49, 66), (x, yy, s, s))


# ---------------------------------------------------------------- scenes

class Scene:
    def __init__(self, app):
        self.app = app
        self.buttons = []

    def event(self, ev):
        for b in self.buttons:
            if b.event(ev, self.app.audio):
                return True
        return False

    def update(self, dt):
        pass

    def draw(self, surf, dt):
        pass


class Home(Scene):
    def __init__(self, app):
        super().__init__(app)
        self.name = ui.TextInput((70, 470, 330, 48), app.name, "Your name", 14, on_enter=lambda v: None)
        self.ip_box = None
        self.t = 0.0
        self.room_btns = []
        self.next_look = 0.0
        self.buttons = [
            ui.Button((70, 540, 330, 56), "Host a room", self.host, accent=True, size=24),
            ui.Button((70, 606, 160, 44), "Join by IP", self.ask_ip, size=19),
            ui.Button((240, 606, 160, 44), "Controls", lambda: app.push(ControlsScene(app)), size=19),
            ui.Button((W - 200, H - 64, 150, 44), "Quit", app.quit, size=19),
        ]
        viewers = [(gid, games.meta(gid).get("viewer")) for gid in games.GAMES if games.meta(gid).get("viewer")]
        for i, (gid, label) in enumerate(viewers[:2]):           # e.g. "My chess games", top right
            self.buttons.append(ui.Button((W - 300 - i * 260, 56, 250, 48), label,
                                          lambda g=gid: app.push(Viewer(app, g)), size=19))

    def host(self):
        self.save_name()
        self.app.host_room()

    def ask_ip(self):
        self.save_name()
        last = self.app.cfg.get("last_ip", "")
        self.ip_box = ui.TextInput((W // 2 - 200, H // 2 - 10, 400, 52), last, "e.g. 192.168.1.23", 21,
                                   on_enter=self.join_ip)
        self.ip_box.focus = True
        self.ip_btn = ui.Button((W // 2 - 200, H // 2 + 56, 190, 48), "Join", lambda: self.join_ip(self.ip_box.value),
                                accent=True)
        self.ip_cancel = ui.Button((W // 2 + 10, H // 2 + 56, 190, 48), "Cancel", self.close_ip)

    def close_ip(self):
        self.ip_box = None

    def join_ip(self, value):
        value = value.strip()
        if not value:
            return
        ip, _, port = value.partition(":")
        self.app.cfg["last_ip"] = value
        save_cfg(self.app.cfg)
        self.ip_box = None
        self.app.join(ip, int(port) if port.isdigit() else net.GAME_PORT, ip)

    def save_name(self):
        name = self.name.value.strip()[:14] or default_name()
        self.name.value = name
        if name != self.app.name:
            self.app.name = name
            self.app.cfg["name"] = name
            save_cfg(self.app.cfg)

    def event(self, ev):
        if self.ip_box:
            if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
                self.ip_box = None
                return True
            self.ip_box.event(ev)
            self.ip_btn.event(ev, self.app.audio)
            self.ip_cancel.event(ev, self.app.audio)
            return True
        if self.name.event(ev):
            return True
        if ev.type == pygame.MOUSEBUTTONDOWN and not self.name.rect.collidepoint(getattr(ev, "pos", (0, 0))):
            self.save_name()
        for b in self.room_btns:
            if b.event(ev, self.app.audio):
                return True
        return super().event(ev)

    def update(self, dt):
        self.t += dt
        app = self.app
        app.browser_poll()
        if self.t >= self.next_look:              # pick up wardrobe changes made on the desktop
            self.next_look = self.t + 2.0
            app.outfit = my_outfit()
        rooms = app.browser.rooms() if app.browser else []
        self.room_btns = []
        for i, card in enumerate(rooms[:6]):
            ok = card.get("proto") == net.PROTO and not (card.get("players", 0) >= card.get("max", 10))
            label = "Join" if ok else ("Full" if card.get("proto") == net.PROTO else "Other version")
            self.room_btns.append(ui.Button((W - 200, 190 + i * 84, 130, 48), label,
                                            lambda c=card: app.join(c["ip"], c["port"], c.get("name", "room")),
                                            accent=ok, enabled=ok, size=19))
        ui.sync_hover(self.room_btns)

    def draw(self, surf, dt):
        app = self.app
        ui.text(surf, "Clawd LAN party", (70, 50), 46, ui.FG, bold=True)
        ui.text(surf, "Play with friends on the same Wi-Fi", (72, 108), 21, ui.MUTED)
        # me
        ui.panel(surf, (50, 160, 370, 510))
        pose = "wave0" if int(self.t * 3) % 2 else "wave1"
        if int(self.t) % 5 != 0:
            pose = "blink" if (self.t % 3.1) < 0.12 else "idle"
        img, (ax, ay) = avatar.frame(app.outfit, pose, S=9)
        pygame.draw.ellipse(surf, (22, 24, 32), (235 - 80, 410, 160, 26))
        surf.blit(img, (235 - ax, 422 - ay))
        ui.text(surf, "Your name", (72, 442), 17, ui.MUTED)
        self.name.draw(surf, dt)
        ui.text(surf, "New look? Right-click Clawd on your", (235, 178), 14, ui.MUTED, anchor="midtop")
        ui.text(surf, "desktop > Dress me up", (235, 196), 14, ui.MUTED, anchor="midtop")
        # rooms
        ui.panel(surf, (460, 160, W - 510, 440))
        ui.text(surf, "Rooms on your Wi-Fi", (490, 180), 26, ui.FG, bold=True)
        rooms = app.browser.rooms() if app.browser else []
        if not rooms:
            dots = "." * (1 + int(self.t * 2) % 3)
            ui.text(surf, "Looking for rooms" + dots, (490, 240), 21, ui.MUTED)
            ui.para(surf, "No rooms yet: host one, or ask the host for their IP and use Join by IP.", (490, 276),
                    W - 510 - 60, 17, ui.MUTED)
        for i, card in enumerate(rooms[:6]):
            y = 180 + i * 84 + 4
            r = pygame.Rect(480, y, W - 550, 72)
            ui.panel(surf, r, ui.CARD, 12)
            meta = games.meta(card.get("game", ""))
            ui.text(surf, card.get("name", "Room"), (500, y + 10), 22, ui.FG, bold=True, max_w=W - 230 - 500)
            sub = f"{meta.get('name', card.get('game'))}  ·  {card.get('players', 0)}/{card.get('max', 10)} players"
            sub += "  ·  playing now" if card.get("playing") else "  ·  in the lobby"
            ui.text(surf, sub, (500, y + 42), 16, ui.MUTED, max_w=W - 230 - 500)
        for b in self.room_btns:
            b.draw(surf)
        # online: coming soon
        r = pygame.Rect(460, 616, W - 510 - 170, 54)
        ui.panel(surf, r, ui.PANEL, 12, border=ui.LINE)
        ui.text(surf, "Online rooms (play across different networks)", (r.x + 20, r.centery), 19, ui.MUTED,
                anchor="midleft")
        badge = pygame.Rect(r.right - 150, r.y + 12, 130, 30)
        pygame.draw.rect(surf, ui.GOLD, badge, border_radius=15)
        ui.text(surf, "Coming soon", badge.center, 16, (40, 30, 10), bold=True, anchor="center")
        for b in self.buttons:
            b.draw(surf)
        ui.text(surf, "Hosting? If Windows asks about network access, allow it on private networks.",
                (70, H - 22), 14, ui.MUTED, anchor="midleft")
        if self.ip_box:
            ui.shade(surf, 170)
            box = pygame.Rect(W // 2 - 240, H // 2 - 110, 480, 240)
            ui.panel(surf, box, ui.PANEL, 16, border=ui.LINE)
            ui.text(surf, "Join by IP", (box.x + 40, box.y + 26), 26, ui.FG, bold=True)
            ui.text(surf, "The host sees their IP at the top of the lobby.", (box.x + 40, box.y + 64), 16,
                    ui.MUTED)
            self.ip_box.draw(surf, dt)
            self.ip_btn.draw(surf)
            self.ip_cancel.draw(surf)


class Lobby(Scene):
    def __init__(self, app):
        super().__init__(app)
        self.chat = ui.TextInput((W - 390, H - 112, 360, 40), "", "Say something...", 120, on_enter=self.send_chat,
                                 size=16)
        self.t = 0.0
        self.dynamic = []
        self.last_chat = 0

    def send_chat(self, value):
        if value.strip():
            self.app.send({"t": "chat", "text": value.strip()})
        self.chat.value = ""

    @property
    def room(self):
        return self.app.room or {}

    def is_host(self):
        return self.app.client and self.room.get("host") == self.app.client.pid

    def me(self):
        pid = self.app.client.pid if self.app.client else None
        return next((p for p in self.room.get("players", []) if p["pid"] == pid), None)

    def build(self):
        app, room = self.app, self.room
        host = self.is_host()
        b = [ui.Button((W - 150, 24, 120, 38), "Leave", app.leave_room, size=16)]
        # game cards
        for i, gid in enumerate(games.GAMES):
            rect = (40, self.CARD_Y + i * (self.CARD_H + 8), 380, self.CARD_H)
            btn = ui.Button(rect, "", (lambda g=gid: app.send({"t": "pick", "game": g})) if host else None)
            btn.gid = gid
            b.append(btn)
        # options (host: click to cycle)
        meta = games.meta(room.get("game", "commando"))
        opts = room.get("opts", {})
        options = meta.get("options", [])
        step = max(24, min(34, (H - 96 - self.opts_y() - 26) // max(1, len(options))))
        for i, o in enumerate(options):
            choices = o["choices"]
            cur = opts.get(o["key"], o["default"])
            idx = next((j for j, c in enumerate(choices) if c[0] == cur), 0)
            label = dict((c[0], c[1]) for c in choices).get(cur, str(cur))
            nxt = choices[(idx + 1) % len(choices)][0]
            btn = ui.Button((220, self.opts_y() + 26 + i * step, 200, step - 6), label,
                            (lambda k=o["key"], v=nxt: app.send({"t": "opt", "key": k, "value": v})) if host else None,
                            size=14, enabled=True, bold=False)
            btn.opt_label = o["label"]
            b.append(btn)
        me = self.me()
        if host:
            n = len(room.get("players", []))
            need = meta.get("min_players", 1)
            b.append(ui.Button((self.MID_X - 150, H - 80, 300, 52), "Start game" if n >= need else f"Need {need} players",
                               lambda: app.send({"t": "start"}), accent=True, size=20, enabled=n >= need))
            for i, p in enumerate(room.get("players", [])):
                if p["pid"] != room.get("host"):
                    x, y = self.slot(i)
                    kb = ui.Button((x + 74, y + 4, 20, 20), "x", lambda pid=p["pid"]: app.send({"t": "kick", "pid": pid}),
                                   size=12)
                    b.append(kb)
        elif me:
            ready = me.get("ready")
            b.append(ui.Button((self.MID_X - 150, H - 80, 300, 52), "Not ready" if ready else "I'm ready!",
                               lambda r=ready: app.send({"t": "ready", "on": not r}), accent=not ready, size=20,
                               sound="ready"))
        self.buttons = b
        ui.sync_hover(b)

    # ---------------------------------------------------------------- layout (1280 x 720)
    CARD_Y, CARD_H = 124, 66                 # game cards in the left column, one per game
    MID_X = 448 + 2 * 104 - 4                # centre of the players' column

    def opts_y(self):
        return self.CARD_Y + len(games.GAMES) * (self.CARD_H + 8) + 14

    @staticmethod
    def slot(i):
        return 448 + (i % 4) * 104, 124 + (i // 4) * 136

    def event(self, ev):
        if self.chat.event(ev):
            return True
        if ev.type == pygame.KEYDOWN and ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and not self.chat.focus:
            self.chat.focus = True
            return True
        return super().event(ev)

    def update(self, dt):
        self.t += dt
        if self.t >= getattr(self, "next_look", 0):        # wardrobe changes on the desktop show up here too
            self.next_look = self.t + 2.0
            look = my_outfit()
            if look != self.app.outfit:
                self.app.outfit = look
                self.app.send({"t": "outfit", "outfit": look})
        self.build()
        n = len(self.room.get("chat", []))
        if n > self.last_chat and self.last_chat:
            self.app.audio.play("chat", volume=0.6)
        self.last_chat = n

    def draw(self, surf, dt):
        app, room = self.app, self.room
        ui.text(surf, room.get("name", "Room"), (40, 22), 28, ui.FG, bold=True, max_w=560)
        hostp = next((p for p in room.get("players", []) if p["pid"] == room.get("host")), None)
        sub = f"Host: {hostp['name']}" if hostp else ""
        if room.get("ip"):
            port = f":{room['port']}" if room.get("port") != net.GAME_PORT else ""
            sub += f"   ·   friends can join by IP: {room['ip']}{port}"
        ui.text(surf, sub, (41, 60), 15, ui.MUTED, max_w=W - 260 - 41)
        if room.get("playing"):
            ui.text(surf, "A game is running: you'll join the next round.", (W - 170, 43), 14, ui.GOLD,
                    anchor="midright")
        host = self.is_host()
        # left column: the games, then the chosen game's options
        ui.text(surf, "Game" + ("" if host else "  ·  the host picks"), (40, self.CARD_Y - 24), 14, ui.MUTED)
        for b in self.buttons:
            gid = getattr(b, "gid", None)
            if gid is None:
                continue
            meta = games.meta(gid)
            chosen = room.get("game") == gid
            ui.panel(surf, b.rect, ui.CARD_HI if (b.hover and host) or chosen else ui.CARD, 10,
                     border=ui.ACCENT if chosen else None)
            x, y = b.rect.x + 16, b.rect.y
            ui.text(surf, meta.get("name", gid), (x, y + 11), 18, ui.FG if chosen else ui.MUTED, bold=chosen)
            ui.text(surf, f"{meta.get('min_players', 1)}-{meta.get('max_players', 10)} players",
                    (b.rect.right - 14, y + 14), 13, ui.MUTED, anchor="topright")
            ui.text(surf, ui.fit(meta.get("tagline", ""), 14, b.rect.w - 32), (x, y + 38), 14, ui.MUTED)
        meta = games.meta(room.get("game", "commando"))
        oy = self.opts_y()
        if meta.get("options"):
            ui.text(surf, "Options", (40, oy), 14, ui.MUTED)
        for b in self.buttons:
            if hasattr(b, "opt_label"):
                ui.text(surf, b.opt_label, (42, b.rect.centery + 1), 15, ui.FG, anchor="midleft", max_w=170)
                b.draw(surf)
        # middle: players
        players = room.get("players", [])
        ui.text(surf, f"Players  {len(players)}/{meta.get('max_players', 10)}", (448, self.CARD_Y - 24), 14,
                ui.MUTED)
        for i, p in enumerate(players):
            x, y = self.slot(i)
            r = pygame.Rect(x, y, 96, 128)
            mine = app.client and p["pid"] == app.client.pid
            ui.panel(surf, r, ui.CARD, 10, border=ui.ACCENT if mine else None)
            pose = "happy" if p.get("ready") or p["pid"] == room.get("host") else \
                ("blink" if (self.t + i) % 3.3 < 0.12 else "idle")
            img, (ax, ay) = avatar.frame(p.get("outfit"), pose, S=3)
            surf.blit(img, (x + 48 - ax, y + 80 - ay))
            ui.text(surf, ui.fit(p["name"], 14, 88), (x + 48, y + 88), 14, ui.FG, anchor="midtop")
            if p["pid"] == room.get("host"):
                tag, col = "host", ui.GOLD
            elif p.get("ready"):
                tag, col = "ready", ui.GOOD
            else:
                tag, col = "not ready", ui.MUTED
            ui.text(surf, tag, (x + 48, y + 107), 12, col, anchor="midtop")
        # right column: leaderboard, then how to play + chat. Help and chat wrap inside the 380 px column.
        rx, rw = W - 410, 380
        rows = [r for r in room.get("session", []) if r.get("games")][:5]
        lb_y, lb_h = self.CARD_Y - 24, 52 + 24 * max(1, len(rows))
        ui.panel(surf, (rx, lb_y, rw, lb_h), ui.PANEL, 12)
        ui.text(surf, "Tonight's leaderboard", (rx + 18, lb_y + 14), 16, ui.FG, bold=True)
        if not rows:
            ui.text(surf, "Play a game to get on the board.", (rx + 18, lb_y + 44), 14, ui.MUTED)
        for i, r in enumerate(rows):
            y = lb_y + 44 + i * 24
            ui.text(surf, ui.fit(f"{i + 1}. {r['name']}", 15, 200), (rx + 18, y), 15, ui.GOLD if i == 0 else ui.FG)
            ui.text(surf, f"{r['points']} pts  ·  {r['wins']} wins", (rx + rw - 18, y), 14, ui.MUTED,
                    anchor="topright")
        top, bottom = lb_y + lb_h + 14, H - 124
        ui.panel(surf, (rx, top, rw, bottom - top), ui.PANEL, 12)
        y = top + 14
        ui.text(surf, "How to play", (rx + 18, y), 14, ui.FG, bold=True)
        y += 22
        for line in meta.get("help", []):
            parts = ui.wrap(line, 13, rw - 48)
            if y + 18 * len(parts) > bottom - 90:      # always leave room for a few chat lines
                break
            pygame.draw.circle(surf, ui.MUTED, (rx + 22, y + 9), 2)
            for part in parts:
                ui.text(surf, part, (rx + 32, y), 13, ui.MUTED)
                y += 18
            y += 2
        pygame.draw.line(surf, ui.LINE, (rx + 18, y + 6), (rx + rw - 18, y + 6))
        chat_top, y = y + 12, bottom - 8
        for c in reversed(room.get("chat", [])[-12:]):
            who = c.get("from")
            lines = ui.wrap(f"{who}: {c['text']}" if who else c["text"], 14, rw - 36)
            room_for = int((y - chat_top) // 20)
            if len(lines) > room_for:
                if y < bottom - 8 or room_for < 1:
                    break
                lines = lines[:room_for]               # the newest message always shows, cut if it's huge
            y -= 20 * len(lines)
            for j, part in enumerate(lines):
                ui.text(surf, part, (rx + 18, y + j * 20), 14, ui.FG if who else ui.MUTED)
        self.chat.draw(surf, dt)
        for b in self.buttons:
            if getattr(b, "gid", None) is None and not hasattr(b, "opt_label"):
                b.draw(surf)


class Play(Scene):
    def __init__(self, app, client):
        super().__init__(app)
        self.client = client
        self.menu = False
        self.crashed = None
        self.menu_btns = []

    def open_menu(self):
        app = self.app
        self.menu = True
        bx = W // 2 - 160
        self.menu_btns = [ui.Button((bx, 260, 320, 54), "Resume", self.close_menu, accent=True),
                          ui.Button((bx, 324, 320, 54), "Controls", lambda: app.push(ControlsScene(app, app.game_id))),
                          ui.Button((bx, 388, 320, 54), "Leave room", app.leave_room)]
        if app.is_host():
            self.menu_btns.append(ui.Button((bx, 452, 320, 54), "End game for everyone",
                                            lambda: app.send({"t": "stop"})))

    def close_menu(self):
        self.menu = False

    def guard(self, what, fn, *a):
        if self.crashed:
            return None
        try:
            return fn(*a)
        except Exception:
            self.crashed = traceback.format_exc()
            log(f"game client {what}: {self.crashed}")
            self.open_menu()
            return None

    def event(self, ev):
        if self.menu:
            if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE and not self.crashed:
                self.menu = False
                return True
            for b in self.menu_btns:
                b.event(ev, self.app.audio)
            return True
        used = self.guard("event", self.client.event, ev)
        if not used and ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
            self.open_menu()
            return True
        return bool(used)

    def update(self, dt):
        self.guard("update", self.client.update, dt)

    def draw(self, surf, dt):
        self.guard("draw", self.client.draw, surf)
        if self.menu:
            ui.shade(surf, 175)
            ui.text(surf, "Paused (the game keeps going)" if not self.crashed else "The game hit a bug",
                    (W // 2, 190), 30, ui.FG, bold=True, anchor="center")
            if self.crashed:
                ui.text(surf, "Details are in games.log in the Clawd settings folder.", (W // 2, 226), 17,
                        ui.MUTED, anchor="center")
            for b in self.menu_btns:
                b.draw(surf)


class Viewer(Scene):
    """A game's Client on its own, without a room (META "viewer"): e.g. chess's saved games. Esc goes back."""

    def __init__(self, app, gid):
        super().__init__(app)
        self.client = None
        try:
            ctx = Context(send=lambda msg: None, me=0, players={}, opts={}, audio=app.audio,
                          controls=app.controls_for(gid), late=False, is_host=False, offline=True,
                          close=self.close, log=lambda m: log(f"[{gid} viewer] {m}"))
            self.client = games.load(gid).Client(ctx)
        except Exception:
            log("viewer: " + traceback.format_exc())
            app.show("Couldn't open that (see games.log).")

    def close(self):
        if self.app.scene is self:
            if self.client:
                try:
                    self.client.close()
                except Exception:
                    pass
            self.app.pop()

    def guard(self, fn, *a):
        try:
            return fn(*a)
        except Exception:
            log("viewer: " + traceback.format_exc())
            self.client = None
            self.app.show("That hit a bug (see games.log).")
            return None

    def event(self, ev):
        used = self.guard(self.client.event, ev) if self.client else False
        if not used and ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
            self.close()
            return True
        return bool(used)

    def update(self, dt):
        if not self.client:
            return self.close()
        self.guard(self.client.update, dt)

    def draw(self, surf, dt):
        if self.client:
            self.guard(self.client.draw, surf)


class Results(Scene):
    def __init__(self, app, results):
        super().__init__(app)
        self.r = results or {}
        self.t = 0.0
        me = app.client.pid if app.client else None
        self.won = any(row.get("winner") and row.get("pid") == me for row in self.r.get("rows", []))
        self.confetti = []
        if self.won:
            rng = random.Random()
            cols = [ui.ACCENT, ui.GOLD, ui.GOOD, ui.BLUE, (240, 120, 200)]
            self.confetti = [[rng.uniform(0, W), rng.uniform(-H, 0), rng.uniform(-40, 40), rng.uniform(120, 260),
                              rng.choice(cols), rng.uniform(0, 6)] for _ in range(140)]
        self.buttons = [ui.Button((W // 2 - 150, H - 86, 300, 58), "Back to the lobby", app.pop, accent=True, size=22)]
        app.audio.play("crew_win" if self.won else "match_end")

    def update(self, dt):
        self.t += dt
        for c in self.confetti:
            c[0] += c[2] * dt
            c[1] += c[3] * dt
            c[5] += dt * 5
        if self.t > 25:
            self.app.pop()

    def draw(self, surf, dt):
        r = self.r
        for x, y, _vx, _vy, col, ph in self.confetti:
            if 0 <= y <= H:
                pygame.draw.rect(surf, col, (x, y, 6, 4 + 3 * abs(math.sin(ph))))
        ui.text(surf, r.get("title", "Results"), (W // 2, 70), 40, ui.FG, bold=True, anchor="center", max_w=W - 80)
        ui.text(surf, r.get("winner", ""), (W // 2, 120), 26, ui.GOLD if self.won else ui.ACCENT, bold=True,
                anchor="center", max_w=W - 80)
        cols = r.get("columns", [])
        x0, y0 = 220, 180
        colw = 500 // max(1, len(cols))
        colx = [x0 + 330 + i * colw for i in range(len(cols))]
        ui.text(surf, "Player", (x0, y0), 16, ui.MUTED)
        for c, x in zip(cols, colx):
            ui.text(surf, c, (x, y0), 16, ui.MUTED, anchor="midtop", max_w=colw - 8)
        me = self.app.client.pid if self.app.client else None
        for i, row in enumerate(r.get("rows", [])[:12]):
            y = y0 + 32 + i * 36
            show = min(1.0, max(0.0, (self.t - i * 0.08) * 4))
            if show <= 0:
                continue
            rect = pygame.Rect(x0 - 16, y - 4, 860, 32)
            if row.get("pid") == me and me is not None:
                pygame.draw.rect(surf, ui.CARD_HI, rect, border_radius=8)
            name = f"{i + 1}. {row.get('name', '?')}" + ("  (bot)" if row.get("bot") else "")
            ui.text(surf, name, (x0, y), 20, ui.GOLD if row.get("winner") else ui.FG, bold=bool(row.get("winner")),
                    max_w=(colx[0] - x0 - 60) if colx else 820)
            for v, x in zip(row.get("values", []), colx):
                ui.text(surf, v, (x, y), 20, ui.FG, anchor="midtop", max_w=colw)
        for b in self.buttons:
            b.draw(surf)


class ControlsScene(Scene):
    def __init__(self, app, game_id=None):
        super().__init__(app)
        self.gid = game_id or app.cfg.get("controls_tab") or next(iter(games.GAMES))
        self.waiting = None              # (action, slot)
        self.scroll = 0
        self.build()

    def ctl(self):
        return self.app.controls_for(self.gid)

    def build(self):
        app = self.app
        b = [ui.Button((40, 30, 120, 44), "Back", app.pop, size=19)]
        for i, gid in enumerate(games.GAMES):
            btn = ui.Button((190 + i * 250, 30, 236, 44), games.meta(gid).get("name", gid),
                            lambda g=gid: self.switch(g), accent=gid == self.gid, size=18)
            b.append(btn)
        b.append(ui.Button((W - 260, 30, 220, 44), "Reset to defaults", self.reset, size=18))
        c = self.ctl()
        rh = self.row_h()
        for i, (action, label) in enumerate(c.actions):
            y = self.TOP + i * rh - self.scroll
            if y < self.TOP - 2 or y + rh > self.BOTTOM + 2:
                continue
            for slot in (0, 1):
                bs = c.binds.get(action, [])
                cur = bs[slot] if slot < len(bs) else ""
                txt = "press a key..." if self.waiting == (action, slot) else (pretty(cur) if cur else "+")
                b.append(ui.Button((560 + slot * 250, y, 230, rh - 6), txt, lambda a=action, s=slot: self.wait(a, s),
                                   size=16 if rh >= 36 else 15, accent=self.waiting == (action, slot)))
        vol = self.app.audio.volume
        b.append(ui.Button((560, H - 80, 60, 44), "-", lambda: self.volume(-0.1), size=22))
        b.append(ui.Button((780, H - 80, 60, 44), "+", lambda: self.volume(0.1), size=22))
        self.vol_label = f"Volume {int(round(vol * 100))}%"
        self.buttons = b
        ui.sync_hover(b)

    TOP, BOTTOM = 108, H - 96               # the list of actions lives between these

    def row_h(self):
        n = max(1, len(self.ctl().actions))
        return max(32, min(42, (self.BOTTOM - self.TOP) // n))

    def max_scroll(self):
        return max(0, len(self.ctl().actions) * self.row_h() - (self.BOTTOM - self.TOP))

    def switch(self, gid):
        self.gid = gid
        self.app.cfg["controls_tab"] = gid
        self.waiting = None
        self.scroll = 0
        self.build()

    def wait(self, action, slot):
        self.waiting = (action, slot)
        self.build()

    def reset(self):
        self.ctl().reset()
        self.app.save_controls(self.gid)
        self.build()

    def volume(self, d):
        a = self.app.audio
        a.volume = max(0.0, min(1.0, round(a.volume + d, 2)))
        self.app.cfg["volume"] = a.volume
        save_cfg(self.app.cfg)
        a.play("ui_click")
        self.build()

    def event(self, ev):
        if self.waiting:
            if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
                self.waiting = None
                self.build()
                return True
            if ev.type == pygame.KEYDOWN and ev.key in (pygame.K_BACKSPACE, pygame.K_DELETE):
                action, slot = self.waiting
                self.ctl().set(action, slot, None)
                self.waiting = None
                self.app.save_controls(self.gid)
                self.build()
                return True
            b = binding_of_event(ev)
            if b:
                action, slot = self.waiting
                self.ctl().set(action, slot, b)
                self.waiting = None
                self.app.save_controls(self.gid)
                self.app.audio.play("ui_click")
                self.build()
                return True
            if ev.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN, pygame.MOUSEWHEEL):
                return True
        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
            self.app.pop()
            return True
        if ev.type == pygame.MOUSEWHEEL and not self.waiting:
            self.scroll = max(0, min(self.max_scroll(), self.scroll - ev.y * self.row_h()))
            self.build()
            return True
        return super().event(ev)

    def draw(self, surf, dt):
        c = self.ctl()
        ui.text(surf, "Click a box, then press the key or mouse button you want. Backspace clears, Esc cancels.",
                (W // 2, 90), 16, ui.MUTED, anchor="center", max_w=W - 80)
        rh = self.row_h()
        for i, (action, label) in enumerate(c.actions):
            y = self.TOP + i * rh - self.scroll
            if y < self.TOP - 2 or y + rh > self.BOTTOM + 2:
                continue
            size = ui.fit_size(label, 19 if rh >= 36 else 17, 360, smallest=14)
            ui.text(surf, label, (180, y + (rh - 6) // 2), size, ui.FG, anchor="midleft", max_w=360)
        top = self.max_scroll()
        if top:                                   # scroll bar + hint, so nobody misses the hidden rows
            track = pygame.Rect(1064, self.TOP, 6, self.BOTTOM - self.TOP)
            pygame.draw.rect(surf, ui.CARD, track, border_radius=3)
            frac = (self.BOTTOM - self.TOP) / (self.BOTTOM - self.TOP + top)
            hh = max(30, int(track.h * frac))
            hy = track.y + int((track.h - hh) * self.scroll / top)
            pygame.draw.rect(surf, ui.MUTED, (track.x, hy, track.w, hh), border_radius=3)
            if self.scroll < top:
                ui.text(surf, "scroll for more", (180, self.BOTTOM + 2), 14, ui.MUTED)
        for b in self.buttons:
            b.draw(surf)
        ui.text(surf, self.vol_label, (700, H - 58), 19, ui.FG, anchor="center")


# ---------------------------------------------------------------- the app

class App:
    def __init__(self, dev=None):
        self.dev = dev or {}
        headless = bool(self.dev.get("headless"))
        pygame.init()
        ui.reset()
        flags = pygame.SCALED | pygame.RESIZABLE
        try:
            self.screen = pygame.display.set_mode((W, H), flags, vsync=0 if headless else 1)
        except pygame.error:
            self.screen = pygame.display.set_mode((W, H), flags)
        pygame.display.set_caption("Clawd LAN party")
        self.set_icon()
        self.clock = pygame.time.Clock()
        self.cfg = load_cfg()
        self.name = self.cfg.get("name") or default_name()
        self.outfit = my_outfit()
        self.audio = Audio(float(self.cfg.get("volume", 0.8)))
        self.backdrop = Backdrop()
        self.browser = None
        self.host = None
        self.client = None
        self.room = None
        self.game_id = None
        self.connecting = None
        self.toast = None
        self.controls = {}
        self.dummies = []
        self.running = True
        self.stack = [Home(self)]
        self.frames = 0

    def set_icon(self):
        base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        try:
            pygame.display.set_icon(pygame.image.load(os.path.join(base, "clawd.ico")))
        except Exception:
            pass

    # ---- scenes
    @property
    def scene(self):
        return self.stack[-1]

    def push(self, scene):
        self.stack.append(scene)

    def pop(self):
        if len(self.stack) > 1:
            self.stack.pop()

    def show(self, msg, secs=4.0, bad=True):
        self.toast = (msg, time.monotonic() + secs, bad)
        if bad:
            self.audio.play("ui_error")

    # ---- settings
    def controls_for(self, gid):
        c = self.controls.get(gid)
        if c is None:
            saved = self.cfg.get("controls", {}).get(gid, {})
            c = self.controls[gid] = Controls(gid, games.meta(gid).get("actions", []), saved)
        return c

    def save_controls(self, gid):
        self.cfg.setdefault("controls", {})[gid] = self.controls_for(gid).to_save()
        save_cfg(self.cfg)

    # ---- networking
    def browser_poll(self):
        if self.browser is None:
            try:
                self.browser = net.Browser()
            except OSError as e:
                log(f"browser: {e!r}")
                self.browser = False
        if self.browser:
            self.browser.poll()

    def send(self, msg):
        if self.client and not self.client.closed:
            self.client.send(msg)

    def is_host(self):
        return bool(self.host) and self.client is not None and (self.room or {}).get("host") == self.client.pid

    def host_room(self):
        if self.connecting:
            return
        try:
            gid = self.cfg.get("last_game") if self.cfg.get("last_game") in games.GAMES else next(iter(games.GAMES))
            self.host = net.Host(f"{self.name}'s room", self.name, gid)
        except OSError as e:
            self.show(f"Couldn't open a room: {e}")
            return
        self.join("127.0.0.1", self.host.port, "your room", token=self.host.token)

    def join(self, ip, port, label, token=None):
        if self.connecting:
            return
        self.connecting = (label, None)

        def work():
            try:
                c = net.Client(ip, port, self.name, self.outfit, token=token)
                self.connecting = (label, c)
            except OSError as e:
                self.connecting = (label, e)
        threading.Thread(target=work, daemon=True).start()

    def finish_connect(self):
        label, res = self.connecting
        if res is None:
            return
        self.connecting = None
        if isinstance(res, Exception):
            self.show(f"Couldn't reach {label}. Same Wi-Fi? ({res.__class__.__name__})")
            self.close_host()
            return
        self.client = res
        if not self.host:
            self.cfg["last_ip"] = f"{res.ip}" + (f":{res.port}" if res.port != net.GAME_PORT else "")
            save_cfg(self.cfg)

    def close_host(self):
        if self.host:
            self.host.close()
            self.host = None

    def leave_room(self):
        play = next((s for s in self.stack if isinstance(s, Play)), None)
        if play:
            play.guard("close", play.client.close)
        self.audio.stop_all()
        if self.client:
            self.client.close()
        self.client = None
        self.room = None
        for d in self.dummies:
            d.close()
        self.dummies = []
        self.close_host()
        self.stack = [Home(self)]

    def on_net(self, msg):
        t = msg.get("t", "")
        play = next((s for s in reversed(self.stack) if isinstance(s, Play)), None)
        if t.startswith("g."):
            if play:
                play.guard("message", play.client.message, msg)
            return
        if t == "room":
            first = self.room is None
            if not first:
                old = {p["pid"] for p in self.room.get("players", [])}
                new = {p["pid"] for p in msg.get("players", [])}
                if new - old:
                    self.audio.play("player_join", volume=0.7)
                if old - new:
                    self.audio.play("player_leave", volume=0.7)
            self.room = msg
            if self.is_host():
                self.cfg["last_game"] = msg.get("game")
            if first:
                self.stack = [Home(self), Lobby(self)]
                self.audio.play("player_join")
                if self.dev.get("game") and self.is_host():
                    self.dev_start()
        elif t == "start":
            self.start_game(msg)
        elif t == "end":
            if play:
                play.guard("close", play.client.close)
            self.audio.stop_all()
            while isinstance(self.scene, (Play, ControlsScene)):
                self.stack.pop()
            if not isinstance(self.scene, Lobby):
                self.stack = [Home(self), Lobby(self)]
            self.push(Results(self, msg.get("results")))
        elif t in ("refused", "closed", "disconnected"):
            why = msg.get("why") or "Lost the connection to the room."
            had_room = self.client is not None
            self.leave_room()
            if had_room:
                self.show(why)

    def start_game(self, msg):
        gid = msg.get("game")
        self.game_id = gid
        try:
            mod = games.load(gid)
            ctx = Context(send=self.send, me=self.client.pid, players={p["pid"]: p for p in msg.get("players", [])},
                          opts=msg.get("opts", {}), audio=self.audio, controls=self.controls_for(gid),
                          late=bool(msg.get("late")), is_host=self.is_host(), log=lambda m: log(f"[{gid}] {m}"))
            client = mod.Client(ctx)
        except Exception:
            log("start game: " + traceback.format_exc())
            self.show("Couldn't start the game on this PC (see games.log).")
            return
        while isinstance(self.scene, (Results, ControlsScene, Play)):
            self.stack.pop()
        self.push(Play(self, client))
        self.audio.play("match_start", volume=0.8)

    # ---- dev runner hooks (games/dev.py)
    def dev_start(self):
        d = self.dev
        for i in range(int(d.get("dummies", 0))):
            try:
                self.dummies.append(net.Client("127.0.0.1", self.host.port, f"Dummy {i + 1}", {"body": random.choice(
                    ["#4f8be8", "#5cbf5a", "#9b6ee0", "#f2c84b", "#3fb8a6", "#f28fb8"])}))
            except OSError as e:
                log(f"dummy: {e!r}")
        if d.get("game") in games.GAMES:
            self.send({"t": "pick", "game": d["game"]})
        specs = {o["key"]: o for o in games.meta(d.get("game") or "").get("options", [])}
        for k, v in d.get("opts", {}).items():
            choice = next((c[0] for c in specs.get(k, {}).get("choices", []) if str(c[0]) == str(v)), v)
            self.send({"t": "opt", "key": k, "value": choice})
        self.dev_start_at = time.monotonic() + 0.4

    # ---- main loop
    def quit(self):
        self.running = False

    def step(self, dt):
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                self.running = False
                continue
            if ev.type == pygame.KEYDOWN and ev.key == pygame.K_F11:
                pygame.display.toggle_fullscreen()
                continue
            self.scene.event(ev)
        if self.connecting:
            self.finish_connect()
        if self.client:
            for msg in self.client.poll():
                self.on_net(msg)
                if not self.client:
                    break
        for d in self.dummies:
            d.poll()
        if getattr(self, "dev_start_at", None) and time.monotonic() >= self.dev_start_at:
            if len((self.room or {}).get("players", [])) < int(self.dev.get("wait") or 0):
                self.dev_start_at = time.monotonic() + 0.2
            else:
                self.dev_start_at = None
                self.send({"t": "start"})
        self.scene.update(dt)
        self.keep_cursor()
        if not isinstance(self.scene, Play):
            self.backdrop.draw(self.screen, dt)
        self.scene.draw(self.screen, dt)
        if self.connecting:
            ui.shade(self.screen, 140)
            ui.text(self.screen, f"Connecting to {self.connecting[0]}...", (W // 2, H // 2), 28, ui.FG, bold=True,
                    anchor="center")
        if self.toast:
            msg, until, bad = self.toast
            if time.monotonic() > until:
                self.toast = None
            else:
                msg = ui.fit(msg, 19, W - 160, True)
                w = ui.width(msg, 19, True) + 48
                r = pygame.Rect(W // 2 - w // 2, H - 140, w, 46)
                pygame.draw.rect(self.screen, ui.BAD if bad else ui.GOOD, r, border_radius=12)
                ui.text(self.screen, msg, r.center, 19, (255, 255, 255), bold=True, anchor="center")
        self.audio.tick()

    def keep_cursor(self):
        """Menus and hub screens always show the mouse. A game may hide it (crosshair); when its own screen is back
        on top, put back what the game had chosen, so its cached cursor state stays true."""
        scene = self.scene
        need = not isinstance(scene, Play) or scene.menu
        forced = getattr(self, "cursor_forced", None)
        try:
            if need and forced is None:
                play = next((s for s in reversed(self.stack) if isinstance(s, Play)), None)
                self.cursor_forced = (play, pygame.mouse.get_visible())
                pygame.mouse.set_visible(True)
            elif not need and forced is not None:
                self.cursor_forced = None
                pygame.mouse.set_visible(forced[1] if forced[0] is scene else True)
        except pygame.error:
            pass

    def run(self):
        d = self.dev
        if d.get("join"):
            ip, _, port = d["join"].partition(":")
            self.join(ip, int(port) if port.isdigit() else net.GAME_PORT, ip)
        elif d.get("game"):
            self.host_room()
        max_frames = d.get("frames")
        shots = dict(d.get("shots", {}))     # frame number -> path
        dt = 1 / FPS
        while self.running:
            self.step(dt)
            self.frames += 1
            if self.frames in shots:
                pygame.image.save(self.screen, shots[self.frames])
            if max_frames and self.frames >= max_frames:
                break
            pygame.display.flip()
            ms = self.clock.tick(FPS if not d.get("headless") else 0)
            dt = min(0.05, ms / 1000.0) if not d.get("headless") else 1 / FPS
        self.leave_room()
        if self.browser:
            self.browser.close()
        pygame.quit()


def main(dev=None):
    try:
        App(dev).run()
    except Exception:
        log("hub: " + traceback.format_exc())
        raise
    return 0
