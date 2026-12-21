"""hud.py - everything drawn over the world: bars, weapon panel, minimap, timer, kill feed, announcements,
crosshair, hit markers, damage direction, low-health vignette, scoreboard, respawn screen and the end banner."""
import math

import pygame

from .. import ui
from .consts import FUEL_MAX, TEAM_COL, TEAM_NAME, WEAPONS, WORLD_H, WORLD_W

W, H = 1280, 720
INK = (12, 12, 20)
WHITE = (245, 242, 236)


class Text:
    """Rendered-text cache (font rendering is slow; the HUD redraws the same strings every frame)."""

    def __init__(self):
        self.cache = {}

    def get(self, s, size, col=WHITE, bold=True, shadow=True):
        key = (s, size, col, bold, shadow)
        img = self.cache.get(key)
        if img is None:
            f = ui.font(size, bold)
            fg = f.render(str(s), True, col)
            if shadow:
                img = pygame.Surface((fg.get_width() + 2, fg.get_height() + 2), pygame.SRCALPHA)
                sh = f.render(str(s), True, (0, 0, 0))
                sh.set_alpha(170)
                img.blit(sh, (2, 2))
                img.blit(fg, (0, 0))
            else:
                img = fg
            if len(self.cache) > 900:
                self.cache.clear()
            self.cache[key] = img
        return img

    def big(self, s, size, col):
        """Chunky outlined title text (cached)."""
        key = ("big", s, size, col)
        img = self.cache.get(key)
        if img is None:
            f = ui.font(size, True)
            fg = f.render(str(s), True, col)
            ol = f.render(str(s), True, (16, 10, 14))
            w, h = fg.get_size()
            img = pygame.Surface((w + 12, h + 14), pygame.SRCALPHA)
            for dx in range(-5, 6, 5):
                for dy in range(-5, 9, 4):
                    img.blit(ol, (6 + dx, 6 + dy))
            img.blit(fg, (6, 6))
            self.cache[key] = img
        return img

    def draw(self, surf, s, pos, size, col=WHITE, anchor="topleft", bold=True, shadow=True, alpha=None):
        img = self.get(s, size, col, bold, shadow)
        r = img.get_rect(**{anchor: pos})
        if alpha is not None:
            img.set_alpha(alpha)
            surf.blit(img, r)
            img.set_alpha(255)
        else:
            surf.blit(img, r)
        return r


def _bar(surf, x, y, w, h, frac, col, back=(30, 30, 42), ghost=None):
    pygame.draw.rect(surf, INK, (x - 3, y - 3, w + 6, h + 6))
    surf.fill(back, (x, y, w, h))
    if ghost is not None and ghost > frac:
        surf.fill((255, 255, 255), (x, y, int(w * ghost), h))
    surf.fill(col, (x, y, int(w * max(0.0, min(1.0, frac))), h))
    surf.fill(tuple(min(255, c + 50) for c in col), (x, y, int(w * max(0.0, min(1.0, frac))), 3))
    for k in range(1, 10):
        surf.fill(INK, (x + w * k // 10, y + h - 4, 2, 4))


class HUD:
    def __init__(self, client):
        self.c = client
        self.tx = Text()
        self.feed = []          # [t, killer_name, killer_col, wid, victim_name, victim_col, hs, expl]
        self.ann = []           # [t, text, col, big]
        self.toasts = []        # [t, text, col]
        self.hitmark = 0.0
        self.killmark = 0.0
        self.hits_dir = []      # [t, angle]
        self.hp_ghost = 1.0
        self.t = 0.0
        self.vignette = self._vignette()
        self.scope = self._scope()
        self.panel = pygame.Surface((W, H), pygame.SRCALPHA)

    def _vignette(self):
        s = pygame.Surface((W, H), pygame.SRCALPHA)
        for k in range(60):
            a = int(160 * (1 - k / 60) ** 2)
            pygame.draw.rect(s, (200, 10, 20, a), (k * 3, k * 3, W - k * 6, H - k * 6), 3)
        return s

    def _scope(self):
        s = pygame.Surface((W, H), pygame.SRCALPHA)
        s.fill((0, 0, 0, 235))
        pygame.draw.circle(s, (0, 0, 0, 0), (W // 2, H // 2), 300)
        pygame.draw.circle(s, (0, 0, 0, 255), (W // 2, H // 2), 300, 6)
        return s

    # ------------------------------------------------------------ feed & announcements
    def add_kill(self, killer, kcol, wid, victim, vcol, hs, expl):
        self.feed.append([self.t, killer, kcol, wid, victim, vcol, hs, expl])
        self.feed = self.feed[-6:]

    def announce(self, text, col=ui.GOLD, big=True):
        self.ann.append([self.t, text, col, big])
        self.ann = self.ann[-3:]

    def toast(self, text, col=WHITE):
        self.toasts.append([self.t, text, col])
        self.toasts = self.toasts[-4:]

    def update(self, dt):
        self.t += dt
        self.hitmark = max(0.0, self.hitmark - dt)
        self.killmark = max(0.0, self.killmark - dt)
        self.hits_dir = [h for h in self.hits_dir if self.t - h[0] < 1.2]
        self.feed = [f for f in self.feed if self.t - f[0] < 7.0]
        self.ann = [a for a in self.ann if self.t - a[0] < 2.6]
        self.toasts = [a for a in self.toasts if self.t - a[0] < 3.0]

    # ------------------------------------------------------------ main
    def draw(self, surf):
        c = self.c
        tx = self.tx
        if c.zoomed() and c.cur_wid() == "sn" and c.alive:
            surf.blit(self.scope, (0, 0))
        hp = c.hp
        # low health
        if c.alive and hp < 35:
            beat = 0.5 + 0.5 * math.sin(self.t * (6 + (35 - hp) * 0.15))
            self.vignette.set_alpha(int(110 + 120 * beat * (1 - hp / 35)))
            surf.blit(self.vignette, (0, 0))
        # damage direction
        for t0, ang in self.hits_dir:
            k = 1 - (self.t - t0) / 1.2
            pts = []
            for da, rr in ((-0.28, 140), (0, 175), (0.28, 140), (0, 150)):
                pts.append((W // 2 + math.cos(ang + da) * rr, H // 2 + math.sin(ang + da) * rr))
            col = (int(255 * k), int(40 * k), int(40 * k))
            pygame.draw.polygon(surf, col, pts)
        self.draw_bars(surf)
        self.draw_weapon(surf)
        self.draw_minimap(surf)
        self.draw_top(surf)
        self.draw_feed(surf)
        self.draw_ann(surf)
        y = H - 120
        for t0, text, col in reversed(self.toasts):
            age = self.t - t0
            a = 255 if age < 2.4 else int(255 * (3.0 - age) / 0.6)
            tx.draw(surf, text, (W // 2, y), 18, col, anchor="center", alpha=max(0, a))
            y -= 26
        if c.prompt:
            r = tx.get(c.prompt, 20, ui.GOLD).get_rect(center=(W // 2, H - 150 - 26 * len(self.toasts)))
            pygame.draw.rect(surf, (12, 12, 22), r.inflate(24, 10), border_radius=8)
            tx.draw(surf, c.prompt, r.center, 20, ui.GOLD, anchor="center")
        if c.alive and c.phase != "over":
            self.draw_crosshair(surf)
        if not c.alive and c.phase != "over" and c.ready:
            self.draw_dead(surf)
        if c.phase == "count":
            n = max(1, math.ceil(c.phase_t))
            k = c.phase_t % 1.0
            tx.draw(surf, "Get ready!", (W // 2, 200), 30, WHITE, anchor="center")
            img = tx.big(str(n), 120, ui.ACCENT)
            sc = 1.0 + 0.6 * k
            img2 = pygame.transform.smoothscale(img, (int(img.get_width() * sc), int(img.get_height() * sc)))
            img2.set_alpha(int(255 * (1 - k * 0.5)))
            surf.blit(img2, img2.get_rect(center=(W // 2, 300)))
        elif c.phase == "play" and c.play_t < 1.2:
            k = c.play_t / 1.2
            img = tx.big("FIGHT!", 100, ui.GOLD)
            sc = 1.8 - 0.8 * min(1.0, k * 6) if k < 0.17 else 1.0 + 0.05 * math.sin(k * 30)
            img2 = pygame.transform.smoothscale(img, (int(img.get_width() * sc), int(img.get_height() * sc)))
            img2.set_alpha(255 if k < 0.6 else int(255 * (1 - k) / 0.4))
            surf.blit(img2, img2.get_rect(center=(W // 2, 280)))
        if c.show_scores or (c.phase == "over" and c.over_t < 2.8):
            self.draw_scores(surf)
        if c.phase == "over":
            self.draw_over(surf)
        if not c.ready:
            ui.shade(surf, 200)
            tx.draw(surf, "Joining the match...", (W // 2, H // 2), 30, WHITE, anchor="center")

    # ------------------------------------------------------------ pieces
    def draw_bars(self, surf):
        c, tx, sp = self.c, self.tx, self.c.sprites
        x, y = 24, H - 86
        hp = max(0, c.hp)
        self.hp_ghost += (hp / 100 - self.hp_ghost) * 0.06
        if hp / 100 > self.hp_ghost:
            self.hp_ghost = hp / 100
        surf.blit(sp.heart, (x, y - 2))
        col = ui.GOOD if hp > 60 else (ui.GOLD if hp > 30 else ui.BAD)
        _bar(surf, x + 34, y, 220, 18, hp / 100, col, ghost=self.hp_ghost)
        tx.draw(surf, str(int(math.ceil(hp))), (x + 264, y + 9), 22, WHITE, anchor="midleft")
        if c.armor > 0:
            surf.blit(sp.shield, (x + 2, y + 26))
            _bar(surf, x + 34, y + 30, 160, 9, c.armor / 100, (90, 150, 240))
        fy = y + 50
        surf.blit(sp.fuel, (x + 6, fy - 4))
        fuel = c.body.fuel / FUEL_MAX
        _bar(surf, x + 34, fy, 160, 9, fuel, (250, 160, 50) if fuel > 0.25 else (240, 80, 50))
        if c.nades > 0 or True:
            for i in range(c.nades):
                surf.blit(sp.nade, (x + 210 + i * 14, fy - 3))

    def draw_weapon(self, surf):
        c, tx, sp = self.c, self.tx, self.c.sprites
        cur = c.slots[c.sel]
        x0, y0 = W - 316, H - 104
        pygame.draw.rect(surf, (12, 12, 22), (x0, y0, 296, 86), border_radius=12)
        pygame.draw.rect(surf, (60, 60, 80), (x0, y0, 296, 86), 2, border_radius=12)
        x0 += 16
        if cur:
            wid, mag, res = cur
            W_ = WEAPONS[wid]
            icon = sp.icons_big[wid]
            surf.blit(icon, (x0 + 16, y0 + 34 - icon.get_height() // 2))
            tx.draw(surf, W_["name"], (x0 + 16, y0 + 58), 17, (200, 200, 214))
            low = mag <= max(1, W_["mag"] // 4)
            col = ui.BAD if mag == 0 else (ui.GOLD if low else WHITE)
            if c.reload_t > 0:
                k = 1 - c.reload_t / W_["reload"]
                tx.draw(surf, "RELOADING", (x0 + 264, y0 + 14), 18, ui.GOLD, anchor="topright")
                surf.fill((60, 60, 80), (x0 + 150, y0 + 40, 114, 6))
                surf.fill(ui.GOLD, (x0 + 150, y0 + 40, int(114 * k), 6))
            else:
                tx.draw(surf, str(mag), (x0 + 210, y0 + 6), 40, col, anchor="topright")
                tx.draw(surf, "/ " + ("inf" if res < 0 else str(res)), (x0 + 214, y0 + 24), 18, (170, 170, 190))
            if W_.get("spin") and c.spin > 0:
                surf.fill((240, 160, 60), (x0 + 150, y0 + 50, int(114 * min(1.0, c.spin / W_["spin"])), 4))
        other = c.slots[1 - c.sel]
        if other:
            icon = sp.icons[other[0]]
            lab = tx.get(c.ctl_label("switch").split(" / ")[0] + ":", 15, (150, 150, 170))
            w = icon.get_width() + lab.get_width() + 30
            bx = W - 20 - w
            pygame.draw.rect(surf, (12, 12, 22), (bx, y0 - 36, w, 30), border_radius=8)
            surf.blit(lab, (bx + 10, y0 - 30))
            surf.blit(icon, (bx + 18 + lab.get_width(), y0 - 21 - icon.get_height() // 2))

    def draw_minimap(self, surf):
        c = self.c
        mm = c.terrain.mini
        x0, y0 = 16, 16
        mw, mh = mm.get_size()
        pygame.draw.rect(surf, INK, (x0 - 3, y0 - 3, mw + 6, mh + 6), border_radius=4)
        surf.blit(mm, (x0, y0))
        sx, sy = mw / WORLD_W, mh / WORLD_H
        # view rectangle
        pygame.draw.rect(surf, (90, 90, 120), (x0 + c.cam_x * sx, y0 + c.cam_y * sy, 1280 * sx, 720 * sy), 1)
        now = c.local_t
        for f in c.fighters.values():
            if f.pid == c.me or not f.alive:
                continue
            ally = c.teams and f.team == c.my_team
            seen = ally or now - f.shot_t < 2.5 or (abs(f.x - c.body.x) < 900 and abs(f.y - c.body.y) < 500)
            if not seen:
                continue
            col = TEAM_COL.get(f.team, (240, 70, 70)) if c.teams else (240, 70, 70)
            surf.fill(col, (x0 + f.x * sx - 2, y0 + f.y * sy - 4, 4, 4))
        for i, (k, x, y) in enumerate(c.lv.items):
            if c.items_up[i] and (k == "hp" or k[2:] in ("rl", "mg", "lz", "sn")):
                surf.fill((90, 230, 110) if k == "hp" else (250, 210, 80), (x0 + x * sx - 1, y0 + y * sy - 3, 3, 3))
        if c.alive:
            blink = int(self.t * 4) % 2
            surf.fill(WHITE if blink else ui.ACCENT, (x0 + c.body.x * sx - 2, y0 + c.body.y * sy - 5, 5, 5))

    def draw_top(self, surf):
        c, tx = self.c, self.tx
        left = max(0, int(c.time_left))
        m, s = divmod(left, 60)
        col = WHITE if left > 30 else ui.BAD
        pygame.draw.rect(surf, (12, 12, 22), (W // 2 - 70, 10, 140, 40), border_radius=10)
        tx.draw(surf, f"{m}:{s:02d}", (W // 2, 30), 28, col, anchor="center")
        rows = c.score_rows()
        if c.teams:
            r, b = c.team_score
            tx.draw(surf, str(r), (W // 2 - 90, 30), 30, TEAM_COL[1], anchor="midright")
            tx.draw(surf, str(b), (W // 2 + 90, 30), 30, TEAM_COL[2], anchor="midleft")
            tx.draw(surf, f"first to {c.kill_limit}", (W // 2, 62), 15, (180, 180, 196), anchor="center")
        else:
            if rows:
                lead = rows[0]
                name = c.name_of(lead[0])
                tx.draw(surf, f"Leader: {name}  {lead[1]}/{c.kill_limit}", (W // 2, 62), 16,
                        ui.GOLD if lead[0] == c.me else (210, 210, 224), anchor="center")
        rank = next((i + 1 for i, r in enumerate(rows) if r[0] == c.me), None)
        mine = next((r for r in rows if r[0] == c.me), None)
        if rank:
            tx.draw(surf, f"#{rank} of {len(rows)}", (16, 98), 20, ui.GOLD if rank == 1 else WHITE)
            if mine:
                tx.draw(surf, f"{mine[1]} kills  {mine[2]} deaths", (16, 122), 15, (180, 180, 196))

    def draw_feed(self, surf):
        c, tx, sp = self.c, self.tx, self.c.sprites
        y = 14
        for t0, killer, kcol, wid, victim, vcol, hs, expl in reversed(self.feed):
            age = self.t - t0
            a = 255 if age < 6 else int(255 * (7 - age))
            vimg = tx.get(victim, 17, vcol)
            icon = sp.icons.get(wid) if wid in sp.icons else (sp.knife if wid == "kn" else
                                                               (sp.nade if wid == "nd" else
                                                                (sp.boom if wid == "br" else sp.skull)))
            parts = []
            if killer:
                parts.append(tx.get(killer, 17, kcol))
            parts.append(icon)
            if hs:
                parts.append(sp.hs)
            if expl and wid not in ("rl", "gl", "nd", "br"):
                parts.append(sp.boom)
            parts.append(vimg)
            w = sum(p.get_width() for p in parts) + 8 * (len(parts) - 1) + 20
            x = W - 16 - w
            bg = pygame.Surface((w, 28), pygame.SRCALPHA)
            mine = killer == c.my_name or victim == c.my_name
            bg.fill((40, 20, 20, 170) if victim == c.my_name else ((60, 50, 20, 170) if mine else (10, 10, 20, 150)))
            bg.set_alpha(a)
            surf.blit(bg, (x, y))
            xx = x + 10
            for p in parts:
                p.set_alpha(a)
                surf.blit(p, (xx, y + 14 - p.get_height() // 2))
                p.set_alpha(255)
                xx += p.get_width() + 8
            y += 32

    def draw_ann(self, surf):
        tx = self.tx
        y = 150
        for t0, text, col, big in self.ann:
            age = self.t - t0
            k = min(1.0, age * 6)
            sc = 1.6 - 0.6 * (1 - (1 - k) ** 3) if big else 1.0
            a = 255 if age < 2.0 else int(255 * (2.6 - age) / 0.6)
            img = tx.big(text, 44, col) if big else tx.get(text, 26, col)
            if sc != 1.0:
                img = pygame.transform.smoothscale(img, (int(img.get_width() * sc), int(img.get_height() * sc)))
            img.set_alpha(max(0, a))
            surf.blit(img, img.get_rect(center=(W // 2, y)))
            img.set_alpha(255)
            y += 54

    def draw_crosshair(self, surf):
        c = self.c
        x, y = c.cross_pos()
        gap = 6 + c.spread_now() * 3.2
        col = (255, 255, 255)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            x0, y0 = x + dx * gap, y + dy * gap
            x1, y1 = x + dx * (gap + 9), y + dy * (gap + 9)
            pygame.draw.line(surf, INK, (x0, y0), (x1, y1), 5)
            pygame.draw.line(surf, col, (x0, y0), (x1, y1), 2)
        surf.fill(col, (x - 1, y - 1, 3, 3))
        if self.hitmark > 0 or self.killmark > 0:
            k = max(self.hitmark / 0.25, self.killmark / 0.5)
            hc = ui.BAD if self.killmark > 0 else (255, 255, 255)
            r0, r1 = 8 + 4 * (1 - k), 18 + 4 * (1 - k)
            for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
                pygame.draw.line(surf, hc, (x + sx * r0, y + sy * r0), (x + sx * r1, y + sy * r1), 3)
        if c.nade_hold is not None:
            k = c.nade_power()
            pygame.draw.rect(surf, INK, (x - 26, y + 28, 52, 8))
            surf.fill(ui.GOLD, (x - 25, y + 29, int(50 * k), 6))

    def draw_dead(self, surf):
        c, tx = self.c, self.tx
        top = pygame.Surface((W, 90), pygame.SRCALPHA)
        top.fill((60, 0, 0, 90))
        surf.blit(top, (0, H - 260))
        panel = pygame.Rect(W // 2 - 300, H - 250, 600, 128)
        pygame.draw.rect(surf, (14, 14, 24), panel, border_radius=16)
        pygame.draw.rect(surf, ui.BAD, panel, 3, border_radius=16)
        tx.draw(surf, "You got pinched!", (W // 2, panel.y + 24), 28, ui.BAD, anchor="center")
        info = c.death_info
        if info:
            tx.draw(surf, info, (W // 2, panel.y + 58), 21, WHITE, anchor="center")
        left = max(0.0, c.respawn_in)
        sub = (c.death_sub + "   ") if c.death_sub else ""
        tx.draw(surf, sub + (f"Back in {left:.1f}" if left > 0 else "Respawning..."), (W // 2, panel.y + 96), 19,
                ui.GOLD, anchor="center")
        k = max(0.0, min(1.0, 1 - left / 3.0))
        surf.fill((50, 20, 24), (panel.x + 20, panel.bottom - 12, panel.w - 40, 4))
        surf.fill(ui.BAD, (panel.x + 20, panel.bottom - 12, int((panel.w - 40) * k), 4))

    def draw_scores(self, surf):
        c, tx = self.c, self.tx
        rows = c.score_rows()
        ui.shade(surf, 200)
        if c.teams:
            cols = [[r for r in rows if r[8] == 1], [r for r in rows if r[8] == 2]]
            for k, lst in enumerate(cols):
                x0 = 36 + k * 618
                tcol = TEAM_COL[k + 1]
                tx.draw(surf, f"{TEAM_NAME[k + 1]} team  {c.team_score[k]}", (x0 + 8, 92), 30, tcol)
                self._score_table(surf, lst, x0, 140, 590, compact=True)
        else:
            tx.draw(surf, "Scoreboard", (W // 2, 70), 32, WHITE, anchor="center")
            self._score_table(surf, rows, 190, 116, 900)

    def _score_table(self, surf, rows, x0, y0, w, compact=False):
        c, tx = self.c, self.tx
        if compact:
            heads = ["K", "D", "A", "Score", "Acc"]
            step = 56
        else:
            heads = ["K", "D", "A", "Score", "K/D", "Streak", "Acc"]
            step = 56
        xs = [x0 + w - 24 - step * (len(heads) - 1) - 6 + i * step for i in range(len(heads))]
        tx.draw(surf, "Player", (x0 + 16, y0), 16, (150, 150, 170))
        for h_, x in zip(heads, xs):
            tx.draw(surf, h_, (x, y0), 16, (150, 150, 170), anchor="midtop")
        for i, r in enumerate(rows[:12]):
            y = y0 + 28 + i * 38
            pid = r[0]
            box = pygame.Rect(x0, y, w, 34)
            if pid == c.me:
                pygame.draw.rect(surf, (70, 56, 40), box, border_radius=8)
            else:
                pygame.draw.rect(surf, (22, 22, 34), box, border_radius=8)
            f = c.fighters.get(pid)
            col = TEAM_COL.get(r[8], WHITE) if c.teams else (ui.GOLD if i == 0 else WHITE)
            if f is not None:
                img, _a = c.avatar_icon(f)
                surf.blit(img, (x0 + 4, y + 20 - img.get_height() // 2))
            nr = tx.draw(surf, f"{i + 1}. {c.name_of(pid)}", (x0 + 44, y + 17), 19, col, anchor="midleft")
            tag = ("bot" if (f and f.bot) else "") + ("  left" if r[9] else "")
            if tag.strip():
                tx.draw(surf, tag.strip(), (nr.right + 8, y + 18), 14, (140, 140, 160), anchor="midleft")
            vals = [r[1], r[2], r[3], r[4]]
            if not compact:
                vals += [f"{r[1] / max(1, r[2]):.1f}", r[5]]
            vals.append(f"{r[7]}%")
            for v, x in zip(vals, xs):
                tx.draw(surf, str(v), (x, y + 17), 19, WHITE, anchor="center")

    def draw_over(self, surf):
        c, tx = self.c, self.tx
        k = min(1.0, (5.0 - c.over_t) / 0.6)
        late = c.over_t < 2.8
        cy = 560 if late else 300
        h = int((150 if late else 210) * (1 - (1 - k) ** 3))
        band = pygame.Surface((W, h), pygame.SRCALPHA)
        band.fill((10, 10, 18, 225))
        surf.blit(band, (0, cy - h // 2))
        surf.fill(ui.GOLD, (0, cy - h // 2, W, 3))
        surf.fill(ui.GOLD, (0, cy + h // 2 - 3, W, 3))
        if k < 0.5:
            return
        tx.draw(surf, "MATCH OVER", (W // 2, cy - 56), 46, ui.GOLD, anchor="center")
        tx.draw(surf, c.over_info.get("win", ""), (W // 2, cy - 12), 26, WHITE, anchor="center")
        mvp = c.over_info.get("mvp")
        if mvp is not None:
            f = c.fighters.get(mvp)
            line = f"MVP: {c.over_info.get('mvp_name', '')}  -  {c.over_info.get('mvp_k', 0)} kills"
            r = tx.draw(surf, line, (W // 2 + 30, cy + 34), 24, ui.ACCENT, anchor="center")
            if f is not None:
                img, _ = c.avatar_icon(f, big=True)
                bob = abs(math.sin(self.t * 5)) * 6
                surf.blit(img, (r.x - img.get_width() - 6, cy + 34 - img.get_height() + 22 - bob))
