"""paint.py - how Clawd Chess looks on screen: the layout, and every draw_* method of the Client (a mixin, so
client.py keeps only state, messages and input).

Layout (1280x720 logical px):
    top strip                table, time control, rated; "All tables" when there are several
    BOARD (left, 8 x SQ)     full height; the eval bar left of it during review
    bottom strip             Clawd standing in his corner (SPOT, buddy.py) and the status line ("Your move")
    OPP_R (right, top)       the player at the top of the board: avatar, name, rating, captures, clock
    MID_R (right, middle)    header (opening name, Moves | Review), the move grid (COLS full moves a row, click one),
                             the note on the shown move (book move / grade, Clawd's words), |< < > >| and tools;
                             the chat drawer slides over it (💬)
    ME_R (right, bottom)     the player at the bottom: the same card + 💬 chat, Clawd-face reactions, game buttons
Cards are flat panels with a 1 px border (art.card) in the current palette (art.set_ui: dark / light, orange / neon).
Text uses three sizes (SMALL, BODY, HEAD) and bold only for names, clocks, headings and buttons.
Animation stays quiet: pieces slide with a small lift (knights hop), fade in at the start, the mated king tips
over; fading move dots, a pulsing check, the newest move slides in, review grades pop, a smooth eval bar, a
self-drawing graph, a result card that eases in. Effects (fx.py) are drawn over the board.
Everything clickable is laid out by the *_rects() helpers below, which client.py uses for hit-testing.
"""
import math

import pygame

from games import avatar
from games.common import H, W

from . import art, hud, library, openings, ratings, rules
from .fx import out_back, out_bounce, out_cubic
from .review import GRADE_COLOR, GRADE_NAME, SYMBOL

VOL_GROUPS = (("pieces", "Pieces"), ("clawd", "Clawd"), ("fx", "Effects"))

SMALL, BODY, HEAD = 13, 15, 20
SQ = 80
BOARD = pygame.Rect(40, 40, SQ * 8, SQ * 8)
EVAL_R = pygame.Rect(16, BOARD.y, 12, BOARD.h)
SPOT = (BOARD.x + 22, H - 5)                    # Clawd's feet, in the bottom-left corner under the board
RX = BOARD.right + 24                            # right column
RW = W - RX - 24
OPP_R = pygame.Rect(RX, BOARD.y, RW, 68)
ME_R = pygame.Rect(RX, BOARD.bottom - 112, RW, 112)
MID_R = pygame.Rect(RX, OPP_R.bottom + 12, RW, ME_R.y - 12 - OPP_R.bottom - 12)
HEAD_H = 44                                      # the middle panel's header
NAV_Y = MID_R.bottom - 44                        # |< < > >| and the tools
NOTE_H = 92
NOTE_R = pygame.Rect(MID_R.x + 12, NAV_Y - 8 - NOTE_H, MID_R.w - 24, NOTE_H)
LIST_TOP = MID_R.y + HEAD_H + 8
ROW_H = 28
COLS = 3                                          # full moves per row of the move grid
CELL_W = (MID_R.w - 24 - 10) // COLS
LIST_ROWS = (NOTE_R.y - 8 - LIST_TOP) // ROW_H
CHAT_IN = (MID_R.x + 12, MID_R.bottom - 48, MID_R.w - 24 - 44, 36)
CLOCK_W = 116
LIB_R = pygame.Rect(W // 2 - 400, 60, 800, 600)
LIB_ROWS = 13
THEME_R = pygame.Rect(W // 2 - 330, 40, 660, 640)
SLIDE = 0.22
LOW_TIME = 10.0
CAT_LABEL = ratings.CAT_NAMES
KEY_GRADES = ("brilliant", "great", "miss", "mistake", "blunder")
DARK = (20, 20, 18)
LIGHT_SQ = (238, 236, 230)


class Painter:
    # ------------------------------------------------------------ buttons (rebuilt every frame)
    def action_specs(self, T):
        """[(label, fn, accent, enabled, tip)] for the game buttons in my card."""
        playing = self.mine(T) and T["res"] is None and self.my_side and self.phase == "play"
        specs = []
        if self.reviewing and T is not self.archive:
            specs.append(("Exit review", self.close_review, False, True, "Esc"))
        elif T is self.archive:
            if not self.reviewing:
                specs.append(("Review", self.start_review, True, len(T["ucis"]) > 0, "Clawd goes through the game"))
            else:
                specs.append(("Exit review", self.close_review, False, True, "Esc"))
            if not self.offline:
                specs.append(("Back", self.close_saved, False, True, "Back to the match"))
            else:
                specs.append(("Home", self.leave_viewer, False, True, ""))
        elif playing:
            offer = T["offer"]
            if offer and offer != self.my_side:
                specs.append(("Accept draw", lambda: self.send({"t": "g.draw", "b": T["id"]}), True, True, ""))
                specs.append(("Decline", lambda: self.send({"t": "g.nodraw", "b": T["id"]}), False, True, ""))
            else:
                specs.append(("Draw sent" if offer else "Draw", lambda: self.send({"t": "g.draw", "b": T["id"]}),
                              False, not offer and len(T["ucis"]) >= 2, "Offer a draw"))
                arm = self.now < self.resign_armed
                specs.append(("Sure?" if arm else ("Vote resign" if self.voting(T) else "Resign"), self.resign,
                              arm, True, "Click twice to resign"))
        else:
            specs.append(("Review", self.start_review, True, len(T["ucis"]) > 0, "Clawd goes through the game"))
            if self.can_rematch(T):
                want = T.get("rm") or []
                if self.my_side in want:
                    specs.append(("Sent...", None, False, False, "Rematch asked"))
                else:
                    specs.append(("Accept" if want else "Rematch", self.rematch, bool(want), True,
                                  "Play again, colours swap"))
            if self.my_tb and self.view_id != self.my_tb:
                specs.append(("My board", lambda: self.set_view(self.my_tb), False, True, ""))
            finished = (self.my_tb is None or self.tables[self.my_tb]["res"] is not None)
            if finished:
                specs.append(("Lobby" if not self.sent_done else "Waiting", self.back_to_lobby, False,
                              not self.sent_done, "Back to the lobby"))
        return specs

    def make_buttons(self):
        T = self.tb()
        out = []
        if not T:
            return out
        r = ME_R                                                     # my card, second row
        y, h = r.bottom - 40, 30
        x = r.x + 12
        if not self.offline:
            out.append(hud.Btn((x, y, 70, h), "💬 Chat", self.toggle_chat, size=13, kind="ghost", on=self.chat_open,
                               badge=self.unread and not self.chat_open, tip="Chat (Enter)"))
            x += 78
            for i, (label, _f) in enumerate(hud.FACES):                 # Clawd-face reactions
                out.append(hud.Btn((x + i * 34, y, 32, h), "", (lambda i=i: self.emote(i)), kind="ghost",
                                   face=i, tip=f"{label} ({i + 1})"))
            x += len(hud.FACES) * 34 + 6
        specs = self.action_specs(T)
        if specs:
            gap = 6
            room = r.right - 12 - x
            w = min(108, (room - gap * (len(specs) - 1)) / len(specs))
            x0 = r.right - 12 - (w * len(specs) + gap * (len(specs) - 1))
            for i, (label, fn, accent, enabled, tip) in enumerate(specs):
                out.append(hud.Btn((x0 + i * (w + gap), y, w, h), hud.fit(label, 13, w - 8, True), fn, accent,
                                   enabled, size=13, tip=tip))
        m = MID_R                                                    # header: Moves | Review
        if self.review or T is self.archive:
            for i, (pane, label) in enumerate((("moves", "Moves"), ("review", "Review"))):
                out.append(hud.Btn((m.right - 12 - (2 - i) * 76, m.y + 8, 72, 28), label,
                                   (lambda p=pane: self.set_pane(p)), size=13, kind="tab", on=self.pane == pane))
        if self.chat_open and not self.offline:              # the drawer covers the panel: only its own buttons
            out.append(hud.Btn((m.right - 44, m.y + 8, 32, 28), "✕", self.toggle_chat, size=13, kind="ghost",
                               tip="Close chat (Esc)"))
            out.append(hud.Btn((m.right - 52, CHAT_IN[1], 40, 36), "🙂",
                               lambda: setattr(self, "picker", not self.picker), kind="ghost", size=17, tip="Emoji"))
            return self.table_button(out, T)
        nav = [("first", lambda: self.step(-999), "Start"), ("prev", lambda: self.step(-1), "Back (←)"),
               ("next", lambda: self.step(1), "Forward (→)"), ("last", lambda: self.step(999), "Now")]
        for i, (icon, fn, tip) in enumerate(nav):
            out.append(hud.Btn((m.x + 12 + i * 46, NAV_Y, 42, 32), "", fn, icon=icon, tip=tip))
        tools = [("🔄", "Flip the board (F)", self.flip, True, False),
                 ("🔇" if self.muted else "🔊", "Sound on / off (M)", self.toggle_mute, True, self.muted),
                 ("🎨", "Look & sound", self.open_theme, True, False),
                 ("📊", "Ratings", lambda: setattr(self, "dash_open", True), True, False),
                 ("📒", "My games", self.open_library, self.can_open_library(), False)]
        for i, (icon, tip, fn, enabled, on) in enumerate(tools):
            out.append(hud.Btn((m.right - 12 - (len(tools) - i) * 40 + 4, NAV_Y, 36, 32), icon, fn, enabled=enabled,
                               size=16, tip=tip, kind="ghost", on=on))
        return self.table_button(out, T)

    def table_button(self, out, T):
        if len(self.tables) > 1 and T is not self.archive:
            out.append(hud.Btn((RX + RW - 120, 6, 120, 28), "All tables (Tab)",
                               lambda: setattr(self, "overview", not self.overview), size=13, kind="ghost"))
        return out

    # ------------------------------------------------------------ the frame
    def draw(self, surf):
        surf.fill(art.BG)
        T = self.tb()
        if self.board_img is None:
            self.board_img = art.board(self.view, self.look["board"])
        surf.blit(self.board_img, BOARD.topleft)
        pygame.draw.rect(surf, art.PANEL_LINE, BOARD.inflate(2, 2), 1)
        if not T:
            hud.rich(surf, "Setting up the boards...", BOARD.center, HEAD, (255, 255, 255), True, "center", shadow=True)
            return
        if self.reviewing:
            self.draw_eval_bar(surf, T)
        self.draw_marks(surf, T)
        self.draw_pieces(surf, T)
        self.draw_arrows(surf, T)
        self.draw_strips(surf, T)
        top = "b" if not self.view.flip else "w"
        self.draw_card(surf, OPP_R, T, top)
        self.draw_card(surf, ME_R, T, rules.other(top))
        self.draw_mid(surf, T)
        self.buddy.draw(surf)
        self.fx.draw(surf)
        mouse = pygame.mouse.get_pos()
        for b in self.buttons:
            b.draw(surf, mouse)
        if self.picker and self.chat_open:
            self.draw_picker(surf)
        if self.promo:
            self.draw_promo(surf)
        if self.result_card and self.result_card.get("open"):
            self.draw_result(surf, T)
        if self.phase == "intro":
            self.draw_intro(surf, T)
        if self.overview or self.tab_held:
            self.draw_overview(surf)
        if self.dash_open:
            self.draw_dash(surf)
        if self.lib_open:
            self.draw_lib(surf)
        if self.theme_open:
            self.draw_theme(surf)
        self.draw_toasts(surf)
        for b in self.buttons:
            b.draw_tip(surf, mouse)
        dx, dy = self.fx.offset()
        if dx or dy:
            surf.scroll(dx, dy)

    def draw_strips(self, surf, T):
        """Above the board: what's being played. Below it: Clawd's corner and the status line."""
        bits = []
        if T is self.archive:
            bits.append("Saved game" + (f" · {self.date_label(T['saved'])}" if T.get("saved") else ""))
        else:
            if len(self.tables) > 1:
                bits.append(f"Table {T['id']}")
            if self.o["clock"]:
                bits.append(f"{CAT_LABEL.get(self.cat, '')} {self.o['clock']}+{self.o['inc']}".strip())
            else:
                bits.append("No clock")
            bits.append("Rated" if T.get("rated") else "Casual")
            if self.o["mode"] == "teams":
                bits.append("Team vote")
        if T["start"] != rules.START:
            bits.append("Chess960")
        hud.rich(surf, "  ·  ".join(bits), (BOARD.x, BOARD.y - 12), SMALL, art.MUTED, False, "bottomleft")
        status, col = self.status(T)
        if status:
            x, y = SPOT[0] + 44, (BOARD.bottom + H) // 2
            pulse = 0.65 + 0.35 * math.sin(self.now * 5) if col == art.ACCENT else 1
            pygame.draw.circle(surf, art.mix(art.BG, col, pulse), (x + 4, y), 4)
            hud.rich(surf, hud.fit(status, BODY, BOARD.right - x - 16), (x + 16, y), BODY, art.TEXT, False, "midleft")
        if self.reviewing or self.browse is not None:
            hud.rich(surf, "← → step through the moves", (BOARD.right, (BOARD.bottom + H) // 2), SMALL, art.FAINT,
                     False, "midright")

    # ------------------------------------------------------------ the board
    def draw_marks(self, surf, T):
        v, pos = self.view, self.shown_pos(T)
        ply = self.shown_ply(T)
        if ply > 0 and not self.retry_shows_try():
            mv = rules.from_uci(T["ucis"][ply - 1])
            for sq in mv[:2]:
                art.square_fill(surf, v, sq, (*art.HILITE, 105))
        if pos.in_check():
            k = pos.king(pos.turn)
            if k >= 0:
                x, y = v.center(k)
                g = art.glow(int(SQ * 0.62), art.CHECK).copy()
                g.set_alpha(int(180 + 75 * math.sin(self.now * 7)))
                surf.blit(g, (x - g.get_width() / 2, y - g.get_height() / 2))
        if self.sel != self.sel_was:
            self.sel_was, self.sel_t = self.sel, self.now
        if self.sel is not None:
            art.square_fill(surf, v, self.sel, (*art.HILITE, 140))
            play = self.play_pos()
            a = int(60 * out_cubic((self.now - self.sel_t) / 0.15)) // 6 * 6       # steps: few cached images
            for t in self.targets(self.sel):
                if play.b[t] != "." and rules.side_of(play.b[t]) != rules.side_of(play.b[self.sel]):
                    art.ring(surf, v, t, alpha=a)
                elif play.b[self.sel] in "Pp" and t == play.ep:
                    art.ring(surf, v, t, alpha=a)
                else:
                    art.dot(surf, v, t, alpha=a)
        if self.drag and self.drag["moved"]:
            hv = v.pick(*self.drag["pos"])
            if hv is not None and hv in self.targets(self.drag["sq"]):
                pygame.draw.rect(surf, (255, 255, 255), v.rect(hv), 3)

    def piece_at_scale(self, p, sx, sy):
        img = art.piece_img(p, SQ, self.look["pieces"])
        if abs(sx - 1) < 0.01 and abs(sy - 1) < 0.01:
            return img
        return pygame.transform.smoothscale(img, (max(1, int(SQ * sx)), max(1, int(SQ * sy))))

    def blit_piece(self, surf, p, cx, bottom, sx=1.0, sy=1.0, shadow=0.0, rot=0.0, alpha=None):
        """A piece standing with its base at (cx, bottom) (scaled / rotated about its base), with a lift shadow."""
        if shadow > 0:
            w = int(SQ * 0.55)
            sh = pygame.Surface((w, 12), pygame.SRCALPHA)
            pygame.draw.ellipse(sh, (0, 0, 0, int(60 * shadow)), sh.get_rect())
            surf.blit(sh, (cx - w / 2, bottom - 14 + shadow * 8))
        img = self.piece_at_scale(p, sx, sy)
        if rot:
            img = pygame.transform.rotate(img, rot)
        if alpha is not None:
            img = img.copy()
            img.set_alpha(alpha)
        if rot:
            surf.blit(img, img.get_rect(midbottom=(cx + rot * 0.25, bottom + abs(rot) * 0.12)))
        else:
            surf.blit(img, img.get_rect(midbottom=(cx, bottom)))

    def draw_pieces(self, surf, T):
        v, pos, style = self.view, self.shown_pos(T), self.look["pieces"]
        moving = {a["to"]: a for a in self.anims}
        hidden = set(moving)
        if self.drag and self.drag["moved"]:
            hidden.add(self.drag["sq"])
        mouse = pygame.mouse.get_pos()
        hover = v.pick(*mouse) if (not self.drag and self.can_input()) else None
        if hover is not None and not self.own(hover):
            hover = None
        drop = self.now - self.drop_t0 if self.drop_t0 is not None else 9.0
        tip = None                                            # the mated king tips over
        if T["why"] == "checkmate" and self.shown_ply(T) == len(T["ucis"]) and T.get("end_t") is not None:
            tip = (pos.king(pos.turn), out_bounce(min(1.0, (self.now - T["end_t"] - 0.25) / 0.7)))
        for sq in range(64):
            p = pos.b[sq]
            if p == ".":
                continue
            r = v.rect(sq)
            if sq in hidden:
                a = moving.get(sq)
                if a and a.get("cap"):                       # the captured piece fades as the attacker arrives
                    k = min(1.0, (self.now - a["t0"]) / SLIDE)
                    self.blit_piece(surf, a["cap"], r.centerx, r.bottom - 4, alpha=int(255 * (1 - k)))
                continue
            cx, bottom = r.centerx, r.bottom - 4
            if drop < 1.0:                                    # the opening: rank by rank from my side, fading in
                c, row = v.cell(sq)
                k = (drop - 0.03 * (7 - row) - 0.01 * c) / 0.3
                if k <= 0:
                    continue
                if k < 1:
                    self.blit_piece(surf, p, cx, bottom - (1 - out_cubic(k)) * 14, alpha=int(255 * min(1, k)))
                    continue
            if tip and sq == tip[0] and tip[1] > 0:
                self.blit_piece(surf, p, cx, bottom, rot=-78 * tip[1] if not v.flip else 78 * tip[1])
                continue
            if sq == hover:
                self.blit_piece(surf, p, cx, bottom - 3, 1.03, 1.03, shadow=0.5)
                continue
            surf.blit(art.piece_img(p, SQ, style), r)
        if self.drag and self.drag["moved"]:
            hv = v.pick(*self.drag["pos"])
            if hv is not None and hv in self.targets(self.drag["sq"]):
                surf.blit(art.ghost(pos.b[self.drag["sq"]], SQ, style, 110), v.rect(hv))
        for i, a in enumerate(self.anims):
            k = min(1.0, (self.now - a["t0"]) / SLIDE)
            e = out_cubic(k)
            (x0, y0), (x1, y1) = v.center(a["fr"]), v.center(a["to"])
            p = pos.b[a["to"]] if pos.b[a["to"]] != "." else a["p"]
            x, y = x0 + (x1 - x0) * e, y0 + (y1 - y0) * e
            arc = math.sin(math.pi * k)
            lift = arc * 6                                    # every piece lifts a little as it slides
            if p.lower() == "n":
                lift = arc * SQ * 0.3                        # knights hop
            if len(self.anims) == 2:                         # castling: king and rook pass each other
                lift += arc * SQ * 0.12 * (1 if i == 0 else -1)
            self.blit_piece(surf, p, x, y + SQ / 2 - 4 - lift, 1 + 0.04 * arc, 1 + 0.04 * arc, shadow=arc)
        if self.drag and self.drag["moved"]:
            mx, my = self.drag["pos"]
            big = int(SQ * 1.1)
            surf.blit(art.piece_img(pos.b[self.drag["sq"]], big, style), (mx - big / 2, my - big / 2))

    def draw_arrows(self, surf, T):
        v = self.view
        if self.mine(T) and self.voting(T) and T["votes"] and self.browse is None:
            for pid, u in T["votes"]:
                mv = rules.from_uci(u)
                if mv:
                    col = self.color_of(pid)
                    if sum(col) > 600:                            # a very pale crab: keep its arrow visible
                        col = art.ORANGE
                    art.arrow(surf, v.center(mv[0]), v.center(mv[1]), col, 13, 170, SQ * 0.3)
        best = self.best_hint(T)
        if best:
            bm, piece_letter = best
            art.arrow(surf, v.center(bm[0]), v.center(bm[1]), art.ARROWS["g"], 15, 170, SQ * 0.3)
            surf.blit(art.ghost(piece_letter, SQ, self.look["pieces"], 120), v.rect(bm[1]))
        for (fr, to), col in self.marks["arrows"].items():
            art.arrow(surf, v.center(fr), v.center(to), art.ARROWS[col], 15, 165, SQ * 0.3)
        for sq, col in self.marks["circles"].items():
            art.circle_mark(surf, v, sq, art.ARROWS[col])
        if self.rdrag and self.rdrag.get("to") not in (None, self.rdrag["sq"]):
            art.arrow(surf, v.center(self.rdrag["sq"]), v.center(self.rdrag["to"]), art.ARROWS[self.rdrag["col"]],
                      15, 120, SQ * 0.3)
        e = self.shown_grade(T)
        if e and not self.retry_shows_try():
            badge = SYMBOL[e["cls"]] or {"book": "📖", "good": "✓"}.get(e["cls"], "")
            if badge:
                mv = rules.from_uci(e["uci"])
                r = v.rect(mv[1])
                bx, by = r.right - 4, r.y + 4
                pygame.draw.circle(surf, (255, 255, 255), (bx, by), 14)
                pygame.draw.circle(surf, GRADE_COLOR[e["cls"]], (bx, by), 12)
                hud.rich(surf, badge, (bx, by), 13 if len(badge) < 2 else 12, (255, 255, 255), True, "center")

    def draw_eval_bar(self, surf, T):
        rv = self.review
        r = EVAL_R
        pygame.draw.rect(surf, (52, 52, 56), r, border_radius=3)
        if not rv or not rv.evals:
            return
        i = min(self.browse or 0, len(rv.evals) - 1)
        cp = rv.evals[i]
        target = 1 / (1 + math.exp(-cp / 260))            # white's share
        self.eval_disp += (target - self.eval_disp) * 0.18  # glide (per frame)
        wh = int(r.h * self.eval_disp)
        top = (r.x, r.y, r.w, wh) if self.view.flip else (r.x, r.bottom - wh, r.w, wh)
        pygame.draw.rect(surf, LIGHT_SQ, top, border_radius=3)
        pygame.draw.rect(surf, art.PANEL_LINE, r, 1, border_radius=3)
        txt = "M" if abs(cp) >= 1400 else f"{abs(cp) / 100:.1f}"
        white_low = not self.view.flip
        y = r.bottom - 4 if (cp >= 0) == white_low else r.y + 4
        hud.rich(surf, txt, (r.centerx, y), 9, DARK if (cp >= 0) else (230, 230, 230), True,
                 "midbottom" if y > r.centery else "midtop")

    # ------------------------------------------------------------ player cards
    def draw_card(self, surf, rect, T, side):
        """A player's card: avatar, name, rating, captures and clock (the bottom one has a second row of buttons,
        see make_buttons)."""
        active = T["res"] is None and self.phase == "play" and T["pos"][-1].turn == side and T is not self.archive
        art.card(surf, rect, border=art.ACCENT if active else None)
        if active:
            pygame.draw.rect(surf, art.ACCENT, (rect.x, rect.y + 10, 3, 48), border_radius=2)
        pids = self.humans_on(T, side) if T["bot"] != side else []
        name = self.side_label(T, side)
        pose, dy = self.crab_pose(T, side, rect)
        box = pygame.Rect(rect.x + 12, rect.y + 10, 48, 48)
        pygame.draw.rect(surf, art.PANEL_HI, box, border_radius=4)
        if T["bot"] == side or (T.get("names") and name.startswith("Codex")):
            img, (ax, ay) = avatar.frame({}, pose, 3, kind="codex")
        else:
            show = pids[:1] or T[side][:1]
            img, (ax, ay) = avatar.frame(self.outfit(show[0]) if show else {}, pose, 3)
        clip = surf.get_clip()
        surf.set_clip(box.clip(clip))
        surf.blit(img, (box.centerx - ax, box.bottom + 2 - ay + dy))       # head and body fill the tile
        surf.set_clip(clip)
        x = box.right + 12
        nr = hud.rich(surf, hud.fit(name, BODY, 210, True), (x, rect.y + 12), BODY, art.TEXT, True)
        sub = ""
        if T["bot"] == side:
            sub = {"easy": "~800", "normal": "~1300", "hard": "~1700"}.get(self.o["skill"], "")
        elif len(pids) == 1 and self.cat and T is not self.archive:
            r = self.rating_of(pids[0])
            sub = ratings.show(r) if r else "1200?"
        if sub:
            nr = nr.union(hud.rich(surf, sub, (nr.right + 8, rect.y + 14), SMALL, art.MUTED))
        if pids == [self.me] and self.rate_fx and self.now - self.rate_fx[2] < 5:
            k = (self.now - self.rate_fx[2]) / 5
            hud.rich(surf, self.rate_fx[0], (nr.right + 8, rect.y + 13), SMALL, self.rate_fx[1], True,
                     alpha=int(255 * min(1, 2 * (1 - k))))
        self.draw_captured(surf, T, side, x, rect.y + 38)
        cr = pygame.Rect(rect.right - 12 - CLOCK_W, rect.y + 12, CLOCK_W, 44)
        if T is not self.archive:
            self.draw_clock(surf, cr, T, side, active)
        if T["bot"] == side and self.bot_say and self.bot_say[1] > self.now:
            self.draw_bot_say(surf, nr.right + 14, cr.x - 10, rect.y + 34)
        for pid in pids:
            b = self.bubbles.get(pid)
            if b:
                self.draw_reaction(surf, box, b)

    def draw_clock(self, surf, cr, T, side, active):
        secs = self.clock(T, side)
        low = secs is not None and secs < LOW_TIME and active
        pulse = 0.5 + 0.5 * math.sin(self.now * (10 if secs is not None and secs < 5 else 6)) if low else 0
        if low:
            bg, fg, line = art.mix(art.BAD, (0, 0, 0), 0.15 * pulse), (255, 255, 255), None
        elif active:
            bg, fg, line = art.TEXT, art.BG, None
        else:
            bg, fg, line = art.PANEL_HI, art.MUTED, art.PANEL_LINE
        pygame.draw.rect(surf, bg, cr, border_radius=4)
        if line:
            pygame.draw.rect(surf, line, cr, 1, border_radius=4)
        if active and not low:
            pygame.draw.circle(surf, art.ACCENT, (cr.x + 14, cr.centery), 4)
        hud.clock(surf, hud.clock_text(secs) if T["clk"] else "∞", (cr.right - 12, cr.centery), 24, fg)

    def draw_reaction(self, surf, avatar_box, b):
        """A Clawd-face reaction popping up over the sender's avatar (b = (face index, until, t0))."""
        face, until, t0 = b[0], b[1], b[2] if len(b) > 2 else self.now
        k = out_back(min(1.0, (self.now - t0) / 0.25))
        fade = min(1.0, (until - self.now) * 3)
        w = int(40 * max(0.2, k))
        img = hud.face_img(face, w).copy()
        img.set_alpha(int(255 * fade))
        pill = pygame.Rect(0, 0, w + 14, int(w * 7 / 12) + 12)
        pill.center = (avatar_box.centerx, avatar_box.y - int(4 * min(1, (self.now - t0) / 0.6)))
        art.panel(surf, pill, art.PANEL, int(255 * fade), 6, art.PANEL_LINE)
        surf.blit(img, img.get_rect(center=pill.center))

    def crab_pose(self, T, side, rect):
        """(pose, y offset) for a player's avatar in their card: blinks, a small hop after moving, a smile after a
        win and a slump after a loss."""
        cr, t = self.crab[side], self.now
        pose = "blink" if (t + rect.y * 0.13) % 4.1 < 0.13 else "idle"
        dy = 0.0
        if T["res"] in ("1-0", "0-1", "1/2-1/2"):
            sc = 0.5 if T["res"] == "1/2-1/2" else (1 if (T["res"] == "1-0") == (side == "w") else 0)
            if sc == 1:
                pose = "happy"
            elif sc == 0:
                pose = {"eyes": "worried", "mouth": "flat", "la": -2, "ra": -2}
        if t - cr["hop"] < 0.25:
            dy -= math.sin(math.pi * (t - cr["hop"]) / 0.25) * 3
        return pose, int(dy)

    def draw_bot_say(self, surf, x0, x1, cy):
        """Codex's banter: a quiet speech pill between its name and its clock."""
        if x1 - x0 < 60:
            return
        text = hud.fit(self.bot_say[0], SMALL, x1 - x0 - 20)
        br = pygame.Rect(0, 0, hud.width(text, SMALL) + 20, 24)
        br.midright = (x1, cy)
        art.panel(surf, br, art.PANEL_HI, 255, 12, art.PANEL_LINE)
        hud.rich(surf, text, br.center, SMALL, art.TEXT, False, "center")

    def draw_captured(self, surf, T, side, x, y):
        pos = self.shown_pos(T)
        foe = rules.other(side)
        start = {"p": 8, "n": 2, "b": 2, "r": 2, "q": 1}
        val = {"p": 1, "n": 3, "b": 3, "r": 5, "q": 9}
        have = rules.material(pos)
        diff = 0
        for k in "qrbnp":
            letter = k.upper() if foe == "w" else k
            n = max(0, start[k] - have.get(letter, 0))
            mine = k.upper() if side == "w" else k
            diff += val[k] * (have.get(mine, 0) - have.get(letter, 0))
            for i in range(n):
                surf.blit(art.piece_img(letter, 20, self.look["pieces"]), (x + i * 8, y))
            if n:
                x += 8 * (n - 1) + 22
        if diff > 0:
            hud.rich(surf, f"+{diff}", (x + 2, y + 3), SMALL, art.MUTED)

    # ------------------------------------------------------------ the middle panel
    def draw_mid(self, surf, T):
        m = MID_R
        art.card(surf, m)
        if self.chat_open and not self.offline:
            return self.draw_chat(surf)
        if self.pane == "review" and (self.review or T is self.archive):
            hud.rich(surf, "Game review", (m.x + 14, m.y + 22), BODY, art.TEXT, True, "midleft")
            self.draw_review(surf, T)
        else:
            self.draw_header(surf, T)
            self.draw_moves(surf, T)
        pygame.draw.line(surf, art.PANEL_LINE, (m.x, m.y + HEAD_H), (m.right - 1, m.y + HEAD_H))
        self.draw_note(surf, T)

    def draw_header(self, surf, T):
        m = MID_R
        hit = openings.book().name_at(T["pos"][:self.shown_ply(T) + 1]) if T["start"] == rules.START else None
        room = m.w - 28 - (160 if (self.review or T is self.archive) else 0)
        if hit:
            er = hud.rich(surf, hit[1], (m.x + 14, m.y + 22), SMALL, art.MUTED, False, "midleft")
            hud.rich(surf, hud.fit(hit[2], BODY, room - er.w - 10, True), (er.right + 10, m.y + 22), BODY, art.TEXT,
                     True, "midleft")
        else:
            label = "Starting position" if not T["ucis"] else ("Chess960" if T["start"] != rules.START else
                                                                "Out of the book")
            hud.rich(surf, label, (m.x + 14, m.y + 22), BODY, art.TEXT, True, "midleft")

    def grid_rows(self, T):
        return ((len(T["sans"]) + 1) // 2 + COLS - 1) // COLS

    @staticmethod
    def ply_row(ply):
        """The move grid row of a ply (1 = White's first move)."""
        return max(0, (ply - 1) // 2) // COLS

    def draw_moves(self, surf, T):
        m = MID_R
        rows = self.grid_rows(T)
        first = self.sheet_first_row(T)
        cur = self.shown_ply(T)
        rv = self.review if self.reviewing else None
        mouse = pygame.mouse.get_pos()
        self.sheet_rows = []
        for i in range(first, min(rows, first + LIST_ROWS)):
            y = LIST_TOP + (i - first) * ROW_H
            for c in range(COLS):
                full = i * COLS + c                               # 0-based full move
                if full * 2 >= len(T["sans"]):
                    break
                x = m.x + 12 + c * CELL_W
                hud.rich(surf, f"{full + 1}.", (x + 4, y + ROW_H // 2), SMALL, art.FAINT, False, "midleft")
                for j in (0, 1):
                    ply = full * 2 + j + 1
                    if ply > len(T["sans"]):
                        break
                    rr = pygame.Rect(x + 30 + j * ((CELL_W - 34) // 2), y + 2, (CELL_W - 38) // 2, ROW_H - 4)
                    if ply == cur:
                        pygame.draw.rect(surf, art.PANEL_HI, rr, border_radius=4)
                        pygame.draw.rect(surf, art.ACCENT, (rr.x, rr.bottom - 2, rr.w, 2))
                    elif rr.collidepoint(mouse):
                        pygame.draw.rect(surf, art.SOFT, rr, border_radius=4)
                    k = 1.0
                    if ply == len(T["sans"]) and T.get("mv_t") is not None:
                        k = out_cubic((self.now - T["mv_t"]) / 0.25)      # the newest move slides in
                    text = T["sans"][ply - 1]
                    tr = hud.rich(surf, text, (rr.x + 6 + int(10 * (1 - k)), rr.centery), BODY, art.TEXT,
                                  ply == cur, "midleft", alpha=None if k >= 1 else int(255 * k))
                    if rv and ply - 1 < len(rv.moves):
                        self.draw_grade_mark(surf, rv.moves[ply - 1], ply, (tr.right + 3, rr.centery))
                    self.sheet_rows.append((rr, ply))
        if rows > LIST_ROWS:
            h = LIST_ROWS * ROW_H
            bh = max(20, h * LIST_ROWS / rows)
            by = LIST_TOP + (h - bh) * first / max(1, rows - LIST_ROWS)
            pygame.draw.rect(surf, art.PANEL_LINE, (m.right - 8, by, 3, bh), border_radius=2)
        if not T["sans"]:
            hud.rich(surf, "Every move is written here.", (m.centerx, LIST_TOP + 40), SMALL, art.FAINT, False,
                     "center")

    def draw_grade_mark(self, surf, e, ply, pos):
        sym = SYMBOL[e["cls"]]
        seen = self.grade_seen.setdefault(ply, self.now)
        if seen == self.now and self.now - self.grade_tick > 0.05:
            self.grade_tick = self.now
            self.sfx("chess_grade")
        if sym:
            g = min(1.0, (self.now - seen) / 0.25)
            hud.rich(surf, sym, pos, SMALL + int(4 * (1 - g)), GRADE_COLOR[e["cls"]], True, "midleft")

    def note_parts(self, T):
        """(chip text, chip colour, move label, words) for the note under the moves."""
        ply = self.shown_ply(T)
        chip, col, label = "", art.MUTED, ""
        if ply > 0 and ply <= len(T["sans"]):
            label = f"{(ply + 1) // 2}{'.' if ply % 2 else '...'} {T['sans'][ply - 1]}"
            e = self.review.moves[ply - 1] if (self.reviewing and self.review and ply - 1 < len(self.review.moves)) \
                else None
            if e:
                chip, col = GRADE_NAME[e["cls"]], GRADE_COLOR[e["cls"]]
            elif T["start"] == rules.START and openings.book().in_book(T["pos"][ply]):
                chip, col = "Book move", GRADE_COLOR["book"]
            elif "#" in T["sans"][ply - 1]:
                chip, col = "Checkmate", art.BAD
            elif "+" in T["sans"][ply - 1]:
                chip, col = "Check", art.GOLD
        if self.retry:
            chip, col, label = "Retry", art.ACCENT, "Find a better move"
        words = self.coach.text or "I'll say what I think of the moves here. Click me for a tip!"
        return chip, col, label, words

    def draw_note(self, surf, T):
        """The note on the shown move: its grade or "Book move", and what Clawd says about it."""
        r = NOTE_R
        pygame.draw.rect(surf, art.SOFT, r, border_radius=4)
        pygame.draw.rect(surf, art.PANEL_LINE, r, 1, border_radius=4)
        chip, col, label, words = self.note_parts(T)
        x = r.x + 12
        if chip:
            w = hud.width(chip, SMALL, True) + 16
            cr = pygame.Rect(x, r.y + 10, w, 22)
            pygame.draw.rect(surf, col, cr, border_radius=11)
            hud.rich(surf, chip, cr.center, SMALL, (255, 255, 255), True, "center")
            x = cr.right + 10
        if label:
            hud.rich(surf, label, (x, r.y + 21), BODY, art.TEXT, True, "midleft")
        face = 0 if self.coach.pose in ("happy", "wave0", "wave1") else (3 if self.coach.pose in ("sad", "scared")
                                                                          else None)
        img = hud.face_img(face if face is not None else 0, 22)
        y0 = r.y + (40 if (chip or label) else 12)
        surf.blit(img, (r.x + 12, y0 + 3))
        talking = self.coach.busy()
        lines = hud.wrap(words, 14, r.w - 56)
        room = max(1, (r.bottom - 6 - y0) // 19)
        if len(lines) > room:
            lines = lines[:room - 1] + [hud.fit(" ".join(lines[room - 1:]), 14, r.w - 56)]
        for i, line in enumerate(lines):
            hud.rich(surf, line, (r.x + 44, y0 + i * 19), 14, art.TEXT if talking else art.MUTED)

    def status(self, T):
        if self.retry:
            return "Retry: find a better move", art.ACCENT
        if self.reviewing:
            rv = self.review
            if rv and not rv.done:
                return f"Clawd is analysing... {int(rv.progress * 100)}%", art.ACCENT
            return f"Review · move {self.browse or 0} of {len(T['ucis'])}", art.MUTED
        if T is self.archive:
            if not T["ucis"]:
                return "Open a game from My games", art.MUTED
            return "Saved game", art.GOLD
        if self.browse is not None:
            return f"Looking at move {self.browse} · → to catch up", art.GOLD
        if T["res"]:
            return f"Game over · {T['res']} · {T['why']}", art.GOLD
        if self.phase != "play":
            return "Get ready...", art.MUTED
        turn = T["pos"][-1].turn
        if self.mine(T) and turn == self.my_side:
            if self.voting(T):
                left = max(0, int((T["vend"] or self.now) - self.now))
                votes = len(T["votes"])
                return f"Your team's move · vote! {left}s · {votes} vote{'s' if votes != 1 else ''}", art.ACCENT
            return "Your move", art.ACCENT
        who = self.side_label(T, turn)
        if self.o["mode"] == "teams" and T["vcount"]:
            return f"{who} are voting ({T['vcount']})...", art.MUTED
        return f"{who} {'are' if self.o['mode'] == 'teams' and T['bot'] != turn else 'is'} thinking...", art.MUTED

    # ------------------------------------------------------------ chat drawer
    def draw_chat(self, surf):
        m = MID_R
        k = out_cubic((self.now - self.chat_t0) / 0.18)
        if k < 1:                                               # slides in from the right
            surf.set_clip(m)
            m = m.move(int(30 * (1 - k)), 0)
        hud.rich(surf, "Chat", (m.x + 14, m.y + 22), BODY, art.TEXT, True, "midleft")
        if self.o["mode"] == "teams":
            hud.rich(surf, "team only", (m.x + 64, m.y + 22), SMALL, art.FAINT, False, "midleft")
        pygame.draw.line(surf, art.PANEL_LINE, (m.x, m.y + HEAD_H), (m.right - 1, m.y + HEAD_H))
        width = m.w - 32
        lines = []                                               # (name, text or None, face or None, colour)
        for msg in self.chat[-30:]:
            nm = msg["name"]
            if msg.get("face") is not None:
                lines.append((nm, None, msg["face"], self.color_of(msg["pid"])))
                continue
            first = True
            for part in hud.wrap(msg["text"], BODY, width - hud.width(nm + "  ", BODY, True)):
                lines.append((nm if first else "", part, None, self.color_of(msg["pid"])))
                first = False
        if not lines:
            hud.rich(surf, "Say hi! Enter to type, 1-6 to react with Clawd's face.", (m.x + 14, m.y + HEAD_H + 16),
                     SMALL, art.FAINT)
        room = (CHAT_IN[1] - 12 - (m.y + HEAD_H + 12)) // 24
        y = m.y + HEAD_H + 12
        indent = m.x + 26
        for nm, part, face, col in lines[-room:]:
            x = m.x + 14
            if nm:
                x = indent = hud.rich(surf, nm, (x, y), BODY, col, True).right + 8
            else:
                x = indent                                      # a wrapped line lines up with the text above
            if face is not None:
                img = hud.face_img(face, 30)
                surf.blit(img, (x, y + 2))
                hud.rich(surf, hud.FACES[face][0], (x + 38, y + 1), SMALL, art.MUTED)
            else:
                hud.rich(surf, part, (x, y), BODY, art.TEXT)
            y += 24
        surf.set_clip(None)
        self.chat_in.draw(surf, 1 / 60)

    def draw_picker(self, surf):
        pr = pygame.Rect(self.picker_rect())
        art.card(surf, pr)
        mouse = pygame.mouse.get_pos()
        for rr, e in hud.emoji_grid(self.picker_origin()):
            if rr.collidepoint(mouse):
                pygame.draw.rect(surf, art.PANEL_HI, rr, border_radius=4)
            hud.rich(surf, e, rr.center, 20, art.TEXT, False, "center")

    def picker_origin(self):
        return (MID_R.right - 12 - 8 * 36, CHAT_IN[1] - 10 - 4 * 36)

    def picker_rect(self):
        x, y = self.picker_origin()
        return (x - 8, y - 8, 8 * 36 + 12, 4 * 36 + 12)

    # ------------------------------------------------------------ review pane
    def graph_rect(self):
        return pygame.Rect(MID_R.x + 12, MID_R.y + HEAD_H + 64, MID_R.w - 24, 64)

    def key_moments(self):
        """[(ply index, entry)] worth a look: brilliant / great finds, misses, mistakes, blunders, and the move that
        left the book."""
        rv = self.review
        if not rv:
            return []
        out = [(e["ply"], e) for e in rv.moves if e["cls"] in KEY_GRADES]
        if rv.left_book and rv.left_book < len(rv.moves):
            e = rv.moves[rv.left_book - 1] if rv.left_book > 0 else None
            if e:
                out.append((e["ply"], dict(e, cls="book")))
        return sorted(out)

    def moment_rects(self):
        out = []
        y0 = self.graph_rect().bottom + 30
        rows = max(1, (NOTE_R.y - 8 - y0) // 30)
        w = (MID_R.w - 24 - 8) // 2
        for k, (ply, e) in enumerate(self.key_moments()[:rows * 2]):
            out.append((ply, e, pygame.Rect(MID_R.x + 12 + (k % 2) * (w + 8), y0 + (k // 2) * 30, w, 28)))
        return out

    def draw_review(self, surf, T):
        m, rv = MID_R, self.review
        if not rv:
            y = m.y + HEAD_H + 20
            hud.rich(surf, "Clawd checks every move, grades it, shows the better ones", (m.x + 14, y), BODY, art.MUTED)
            hud.rich(surf, "and names the opening. Press Review below to start.", (m.x + 14, y + 22), BODY, art.MUTED)
            if not T["ucis"]:
                hud.rich(surf, "Play some moves first.", (m.x + 14, y + 56), BODY, art.FAINT)
            return
        s = rv.summary()
        acc = s["accuracy"]
        half = (m.w - 24 - 8) // 2
        for k, side in enumerate("wb"):
            box = pygame.Rect(m.x + 12 + k * (half + 8), m.y + HEAD_H + 10, half, 44)
            pygame.draw.rect(surf, LIGHT_SQ if side == "w" else (44, 44, 48), box, border_radius=4)
            pygame.draw.rect(surf, art.PANEL_LINE, box, 1, border_radius=4)
            fg = DARK if side == "w" else (236, 236, 240)
            a = acc.get(side)
            ar = hud.rich(surf, f"{a:.1f}" if a is not None else "...", (box.x + 12, box.centery), HEAD, fg, True,
                          "midleft")
            hud.rich(surf, hud.fit(self.side_label(T, side), SMALL, half - ar.w - 40) + " · accuracy",
                     (ar.right + 10, box.centery), SMALL, (90, 88, 84) if side == "w" else (160, 160, 168), False,
                     "midleft")
        g = self.graph_rect()
        if rv.done and self.graph_t0 is None:
            self.graph_t0 = self.now
        clip = surf.get_clip()
        if self.graph_t0 is not None:                     # draws itself left to right once the analysis is done
            reveal = out_cubic((self.now - self.graph_t0) / 0.9)
            surf.set_clip(pygame.Rect(g.x, g.y - 6, int(g.w * reveal) + 1, g.h + 12).clip(clip))
        self.draw_graph(surf, g, rv)
        surf.set_clip(clip)
        if not rv.done:
            pygame.draw.rect(surf, art.PANEL_HI, (g.x, g.bottom + 12, g.w, 4), border_radius=2)
            pygame.draw.rect(surf, art.ACCENT, (g.x, g.bottom + 12, g.w * rv.progress, 4), border_radius=2)
            hud.rich(surf, f"Analysing with {s['engine']}...", (g.x, g.bottom + 22), SMALL, art.MUTED)
            return
        c = s["counts"]
        bits = []
        for grade in ("brilliant", "great", "mistake", "miss", "blunder"):
            n = c["w"].get(grade, 0) + c["b"].get(grade, 0)
            if n:
                bits.append(f"{n} {GRADE_NAME[grade].lower()}")
        hud.rich(surf, "Key moments" + ("   ·   " + ", ".join(bits) if bits else ""), (m.x + 14, g.bottom + 8),
                 SMALL, art.MUTED)
        mouse = pygame.mouse.get_pos()
        rows = self.moment_rects()
        if not rows:
            hud.rich(surf, "No big mistakes. Clean game!", (m.x + 14, g.bottom + 32), BODY, art.TEXT)
        for ply, e, rr in rows:
            if rr.collidepoint(mouse) or self.browse == ply + 1:
                pygame.draw.rect(surf, art.PANEL_HI, rr, border_radius=4)
            col = GRADE_COLOR[e["cls"]]
            pygame.draw.circle(surf, col, (rr.x + 14, rr.centery), 9)
            sym = SYMBOL[e["cls"]] or ("📖" if e["cls"] == "book" else "")
            hud.rich(surf, sym, (rr.x + 14, rr.centery), 10, (255, 255, 255), True, "center")
            num = f"{ply // 2 + 1}{'.' if e['side'] == 'w' else '...'}{e['san']}"
            tr = hud.rich(surf, num, (rr.x + 30, rr.centery), BODY, art.TEXT, True, "midleft")
            hud.rich(surf, GRADE_NAME[e["cls"]].lower(), (tr.right + 8, rr.centery), SMALL, col, False, "midleft")
            if self.can_retry(e):
                br = self.retry_rect(rr)
                pygame.draw.rect(surf, art.PANEL_LINE if br.collidepoint(mouse) else art.PANEL_HI, br,
                                 border_radius=4)
                pygame.draw.rect(surf, art.PANEL_LINE, br, 1, border_radius=4)
                hud.rich(surf, "Retry", br.center, SMALL, art.TEXT, True, "center")

    @staticmethod
    def retry_rect(rr):
        return pygame.Rect(rr.right - 56, rr.y + 3, 52, rr.h - 6)

    def draw_graph(self, surf, g, rv):
        pygame.draw.rect(surf, (44, 44, 48), g, border_radius=4)
        ev = rv.evals
        if len(ev) >= 2:
            n = len(ev) - 1
            pts = []
            for i, cp in enumerate(ev):
                k = 1 / (1 + math.exp(-max(-1500, min(1500, cp)) / 260))
                pts.append((g.x + g.w * i / max(1, n), g.bottom - g.h * k))
            poly = [(g.x, g.bottom)] + pts + [(pts[-1][0], g.bottom)]
            pygame.draw.polygon(surf, (232, 230, 224), poly)
            pygame.draw.line(surf, (120, 120, 126), (g.x, g.centery), (g.right, g.centery))
            for e in rv.moves:
                if e["cls"] in ("mistake", "blunder", "miss", "brilliant", "great"):
                    x, y = pts[min(len(pts) - 1, e["ply"] + 1)]
                    pygame.draw.circle(surf, GRADE_COLOR[e["cls"]], (int(x), int(y)), 4)
            cur = self.browse if self.browse is not None else len(ev) - 1
            x = g.x + g.w * min(cur, n) / max(1, n)
            pygame.draw.line(surf, art.ACCENT, (x, g.y), (x, g.bottom), 2)
        pygame.draw.rect(surf, art.PANEL_LINE, g, 1, border_radius=4)

    # ------------------------------------------------------------ overlays
    def promo_rects(self):
        """A column of four squares at the promotion square, toward my side (like lichess)."""
        if not self.promo:
            return []
        fr, to = self.promo
        side = self.play_pos().turn
        c, r = self.view.cell(to)
        down = 1 if r == 0 else -1
        out = []
        for i, p in enumerate("QNRB"):
            rr = pygame.Rect(BOARD.x + c * SQ, BOARD.y + (r + down * i) * SQ, SQ, SQ)
            out.append((rr, p if side == "w" else p.lower()))
        return out

    def draw_promo(self, surf):
        art.shade(surf, (*art.SHADE, 110))
        mouse = pygame.mouse.get_pos()
        for r, p in self.promo_rects():
            pygame.draw.rect(surf, LIGHT_SQ if not r.collidepoint(mouse) else art.mix(LIGHT_SQ, art.ACCENT, 0.35), r)
            pygame.draw.rect(surf, art.PANEL_LINE, r, 1)
            surf.blit(art.piece_img(p, SQ, self.look["pieces"]), r)

    def result_rects(self):
        card = pygame.Rect(0, 0, 340, 200)
        card.center = BOARD.center
        btn_w = (card.w - 48 - 10) // 2
        return {"card": card, "close": pygame.Rect(card.right - 40, card.y + 10, 30, 28),
                "review": pygame.Rect(card.x + 24, card.bottom - 58, btn_w, 38),
                "rematch": pygame.Rect(card.x + 34 + btn_w, card.bottom - 58, btn_w, 38)}

    def draw_result(self, surf, T):
        rc = self.result_card
        rr = self.result_rects()
        card = rr["card"]
        k = min(1.0, (self.now - rc["t0"]) / 0.3)
        lift = int((1 - out_cubic(k)) * 16)                  # eases up into place
        if lift:
            card = card.move(0, lift)
            rr = {n: r.move(0, lift) for n, r in rr.items()}
        art.card(surf, card)
        pygame.draw.rect(surf, rc["col"], (card.x, card.y, card.w, 4), border_top_left_radius=6,
                         border_top_right_radius=6)
        hud.rich(surf, rc["title"], (card.centerx, card.y + 28), 26, art.TEXT, True, "midtop")
        hud.rich(surf, rc["why"], (card.centerx, card.y + 66), BODY, art.MUTED, False, "midtop")
        if self.rate_fx and rc.get("rated"):
            hud.rich(surf, f"Rating {self.rate_fx[0]}", (card.centerx, card.y + 92), BODY, self.rate_fx[1], True,
                     "midtop")
        mouse = pygame.mouse.get_pos()
        hud.Btn(rr["close"], "✕", None, size=13, kind="ghost").draw(surf, mouse)
        hud.Btn(rr["review"], "Game review", None, True, size=14).draw(surf, mouse)
        want = T.get("rm") or []
        if self.can_rematch(T):
            label = "Rematch sent" if self.my_side in want else ("Accept rematch" if want else "Rematch")
            hud.Btn(rr["rematch"], label, None, False, self.my_side not in want, size=14).draw(surf, mouse)
        else:
            hud.Btn(rr["rematch"], "Lobby", None, False, not self.sent_done, size=14).draw(surf, mouse)

    def draw_intro(self, surf, T):
        left = max(0, self.phase_end - self.now)
        if self.my_side:
            title = f"You play {'White' if self.my_side == 'w' else 'Black'}"
            opp = self.side_label(T, rules.other(self.my_side))
            sub = f"vs {opp}" + ("  ·  rated" if T.get("rated") else "")
        else:
            title, sub = "You're watching", f"{self.side_label(T, 'w')} vs {self.side_label(T, 'b')}"
        card = pygame.Rect(0, 0, 360, 168)
        card.center = BOARD.center
        art.card(surf, card)
        hud.rich(surf, title, (card.centerx, card.y + 24), 28, art.TEXT, True, "midtop")
        hud.rich(surf, sub, (card.centerx, card.y + 64), BODY, art.MUTED, False, "midtop")
        hud.rich(surf, str(int(left) + 1), (card.centerx, card.y + 96), 40, art.ACCENT, True, "midtop")

    def overview_rects(self):
        ids = sorted(self.tables)
        cols = min(3, len(ids))
        out = []
        for i, tid in enumerate(ids):
            c, rr = i % cols, i // cols
            out.append((tid, pygame.Rect(W // 2 - cols * 125 + c * 250, 110 + rr * 300, 236, 288)))
        return out

    def draw_overview(self, surf):
        art.shade(surf)
        hud.rich(surf, "All tables · click one to watch", (W // 2, 70), HEAD, art.TEXT, True, "center")
        mouse = pygame.mouse.get_pos()
        for tid, r in self.overview_rects():
            T = self.tables[tid]
            art.card(surf, r, art.PANEL_HI if r.collidepoint(mouse) else None,
                     art.ACCENT if tid == self.view_id else None)
            last = rules.from_uci(T["ucis"][-1])[:2] if T["ucis"] else None
            hud.mini_board(surf, (r.x + 18, r.y + 34, 200, 200), T["pos"][-1], last, self.my_side == "b",
                           self.look)
            hud.rich(surf, f"Table {tid}" + ("  (you)" if tid == self.my_tb else ""), (r.x + 18, r.y + 9), BODY,
                     art.TEXT, True)
            hud.rich(surf, hud.fit(f"{self.side_label(T, 'w')} v {self.side_label(T, 'b')}", BODY, 200),
                     (r.x + 18, r.y + 242), BODY, art.TEXT)
            state = f"{T['res']} · {T['why']}" if T["res"] else f"move {len(T['ucis']) // 2 + 1}"
            hud.rich(surf, hud.fit(state, SMALL, 200), (r.x + 18, r.y + 264), SMALL, art.MUTED)

    def dash_buttons(self):
        out = [hud.Btn((W // 2 + 296, 92, 32, 28), "✕", lambda: setattr(self, "dash_open", False), size=13,
                       kind="ghost")]
        for i, c in enumerate(ratings.CATS):
            out.append(hud.Btn((W // 2 - 316 + i * 104, 136, 96, 30), CAT_LABEL[c],
                               (lambda c=c: setattr(self, "dash_cat", c)), size=14, kind="tab",
                               on=c == self.dash_cat))
        return out

    def draw_dash(self, surf):
        art.shade(surf)
        r = pygame.Rect(W // 2 - 340, 80, 680, 560)
        art.card(surf, r)
        hud.rich(surf, "Ratings", (r.x + 24, r.y + 16), HEAD, art.TEXT, True)
        mouse = pygame.mouse.get_pos()
        for b in self.dash_buttons():
            b.draw(surf, mouse)
        cols = [("#", 24), ("Player", 64), ("Rating", 330), ("Games", 430), ("W / L / D", 520)]
        y0 = r.y + 112
        for label, x in cols:
            hud.rich(surf, label, (r.x + x, y0), SMALL, art.MUTED)
        pygame.draw.line(surf, art.PANEL_LINE, (r.x + 14, y0 + 22), (r.right - 14, y0 + 22))
        rows = self.dash_rows()
        for i, d in enumerate(rows[:13]):
            y = y0 + 32 + i * 30
            if d["me"]:
                pygame.draw.rect(surf, art.PANEL_HI, (r.x + 14, y - 5, r.w - 28, 28), border_radius=4)
            rt = d["r"]
            hud.rich(surf, str(i + 1), (r.x + 24, y), BODY, art.MUTED)
            nm = d["name"] + ("  (you)" if d["me"] else "")
            x = hud.rich(surf, hud.fit(nm, BODY, 220), (r.x + 64, y), BODY, art.TEXT, d["me"]).right
            if d["here"]:
                pygame.draw.circle(surf, art.GOOD, (x + 10, y + 9), 4)
            hud.rich(surf, ratings.show(rt) if d["played"] else "-", (r.x + 330, y), BODY,
                     art.GOLD if i == 0 and d["played"] else art.TEXT, True)
            hud.rich(surf, str(rt["n"]), (r.x + 430, y), BODY, art.TEXT)
            hud.rich(surf, f"{rt['w']} / {rt['l']} / {rt['d']}", (r.x + 520, y), BODY, art.TEXT)
        pygame.draw.circle(surf, art.GOOD, (r.x + 30, r.bottom - 42), 4)
        hud.rich(surf, "here now   ·   ? = provisional (few games)   ·   Glicko-2, like the big chess sites",
                 (r.x + 42, r.bottom - 50), SMALL, art.MUTED)
        hud.rich(surf, "Each PC keeps its own rating; the host shares everyone's here. Bot games aren't rated.",
                 (r.x + 24, r.bottom - 28), SMALL, art.MUTED)

    def lib_rects(self):
        out = []
        for i, g in enumerate(self.lib[self.lib_first:self.lib_first + LIB_ROWS]):
            out.append((g, pygame.Rect(LIB_R.x + 16, LIB_R.y + 104 + i * 34, LIB_R.w - 32, 32)))
        return out

    def lib_buttons(self):
        r = LIB_R
        return [hud.Btn((r.right - 48, r.y + 16, 32, 28), "✕", lambda: setattr(self, "lib_open", False), size=13,
                        kind="ghost"),
                hud.Btn((r.right - 180, r.y + 16, 124, 28), "Open folder", self.open_folder, size=13)]

    def draw_lib(self, surf):
        art.shade(surf)
        r = LIB_R
        art.card(surf, r)
        hud.rich(surf, "My games", (r.x + 24, r.y + 16), HEAD, art.TEXT, True)
        hud.rich(surf, f"{len(self.lib)} saved on this PC · newest first", (r.x + 24, r.y + 46), SMALL, art.MUTED)
        mouse = pygame.mouse.get_pos()
        for b in self.lib_buttons():
            b.draw(surf, mouse)
        cols = [("Date", 12), ("White", 120), ("Black", 270), ("Result", 420), ("Moves", 510), ("Opening", 576)]
        for label, x in cols:
            hud.rich(surf, label, (r.x + 16 + x, r.y + 80), SMALL, art.MUTED)
        pygame.draw.line(surf, art.PANEL_LINE, (r.x + 16, r.y + 100), (r.right - 16, r.y + 100))
        if not self.lib:
            hud.rich(surf, "No saved games yet. Finish a game and it shows up here.", (r.centerx, r.y + 200), BODY,
                     art.MUTED, False, "center")
        for g, rr in self.lib_rects():
            if rr.collidepoint(mouse):
                pygame.draw.rect(surf, art.PANEL_HI, rr, border_radius=4)
            y = rr.y + 7
            hud.rich(surf, self.date_label(g), (rr.x + 12, y), SMALL, art.MUTED)
            for x, side in ((120, "w"), (270, "b")):
                me = g.get("side") == side
                hud.rich(surf, hud.fit(g.get("white" if side == "w" else "black") or "?", BODY, 140), (rr.x + x, y),
                         BODY, art.TEXT, me)
            sc = library.my_score(g)
            word, col = {1: ("Won", art.GOOD), 0: ("Lost", art.BAD), 0.5: ("Draw", art.GOLD)}.get(
                sc, (g.get("res", "*"), art.TEXT))
            hud.rich(surf, word, (rr.x + 420, y), BODY, col, True)
            hud.rich(surf, str(g.get("moves", 0)), (rr.x + 510, y), BODY, art.TEXT)
            label = (g.get("opening") or "-") + ("  · 960" if g.get("variant") == "chess960" else "")
            hud.rich(surf, hud.fit(label, SMALL, 190), (rr.x + 576, y + 1), SMALL, art.MUTED)
        if len(self.lib) > LIB_ROWS:
            last = min(len(self.lib), self.lib_first + LIB_ROWS)
            hud.rich(surf, f"{self.lib_first + 1}-{last} of {len(self.lib)} · scroll for more",
                     (r.right - 24, r.y + 56), SMALL, art.MUTED, False, "topright")
        hud.rich(surf, "Click a game to open it. Files are standard PGN: chess.com and lichess open them too.",
                 (r.x + 24, r.bottom - 30), SMALL, art.MUTED)

    # ------------------------------------------------------------ look & sound
    def theme_rects(self):
        r = THEME_R
        boards = [(name, pygame.Rect(r.x + 24 + i * 88, r.y + 164, 76, 76)) for i, name in enumerate(art.THEMES)]
        sets = [(name, pygame.Rect(r.x + 24 + i * 184, r.y + 298, 172, 84)) for i, name in enumerate(art.PIECE_SETS)]
        return boards, sets, pygame.Rect(r.right - 48, r.y + 14, 32, 28)

    def ui_rects(self):
        """[(("mode" | "accent"), value, rect)] for the Appearance row."""
        r = THEME_R
        out = []
        for i, mode in enumerate(art.UI_MODES):
            out.append(("mode", mode, pygame.Rect(r.x + 24 + i * 100, r.y + 84, 94, 32)))
        for i, acc in enumerate(art.UI_ACCENTS):
            out.append(("accent", acc, pygame.Rect(r.x + 256 + i * 110, r.y + 84, 104, 32)))
        return out

    def sound_rects(self):
        """[(group, minus, bar, plus)] and the mute toggle, in the Look & sound card."""
        r = THEME_R
        rows = []
        for i, (g, _label) in enumerate(VOL_GROUPS):
            y = r.y + 472 + i * 38
            rows.append((g, pygame.Rect(r.x + 130, y, 30, 28), pygame.Rect(r.x + 170, y + 10, 200, 8),
                         pygame.Rect(r.x + 380, y, 30, 28)))
        return rows, pygame.Rect(r.right - 150, r.y + 510, 126, 32)

    def draw_theme(self, surf):
        art.shade(surf)
        r = THEME_R
        art.card(surf, r)
        hud.rich(surf, "Look & sound", (r.x + 24, r.y + 18), HEAD, art.TEXT, True)
        boards, sets, close = self.theme_rects()
        mouse = pygame.mouse.get_pos()
        hud.Btn(close, "✕", None, size=13, kind="ghost").draw(surf, mouse)
        hud.rich(surf, "Appearance", (r.x + 24, r.y + 60), SMALL, art.MUTED)
        labels = dict(art.UI_MODES, **art.UI_ACCENTS)
        for kind, value, rr in self.ui_rects():
            on = art.UI[kind] == value
            hud.Btn(rr, ("    " if kind == "accent" else "") + labels[value], None, on, size=13).draw(surf, mouse)
            if kind == "accent":                               # a swatch of that accent
                col = art.ACCENTS[(art.UI["mode"], value)][0]
                pygame.draw.circle(surf, art.ON_ACCENT if on else col, (rr.x + 26, rr.centery), 6)
        hud.rich(surf, "Board", (r.x + 24, r.y + 140), SMALL, art.MUTED)
        for name, rr in boards:
            light, dark = art.theme(name)
            h = rr.w // 2
            for i in range(4):
                pygame.draw.rect(surf, light if i in (0, 3) else dark, (rr.x + (i % 2) * h, rr.y + (i // 2) * h, h, h))
            surf.blit(art.piece_img("N", h, self.look["pieces"]), (rr.x + h, rr.y + h))
            on = self.look["board"] == name
            pygame.draw.rect(surf, art.ACCENT if on else art.PANEL_LINE, rr.inflate(6, 6), 2 if on else 1,
                             border_radius=4)
            hud.rich(surf, art.THEMES[name][0], (rr.centerx, rr.bottom + 8), SMALL, art.TEXT if on else art.MUTED,
                     on, "midtop")
        hud.rich(surf, "Pieces", (r.x + 24, r.y + 274), SMALL, art.MUTED)
        light, dark = art.theme(self.look["board"])
        for name, rr in sets:
            pygame.draw.rect(surf, light, (rr.x, rr.y, rr.w // 2, rr.h))
            pygame.draw.rect(surf, dark, (rr.x + rr.w // 2, rr.y, rr.w - rr.w // 2, rr.h))
            for i, p in enumerate("Kn"):
                surf.blit(art.piece_img(p, 72, name), (rr.x + 8 + i * 86, rr.y + 6))
            on = self.look["pieces"] == name
            pygame.draw.rect(surf, art.ACCENT if on else art.PANEL_LINE, rr.inflate(6, 6), 2 if on else 1,
                             border_radius=4)
            hud.rich(surf, art.PIECE_SETS[name], (rr.centerx, rr.bottom + 8), SMALL, art.TEXT if on else art.MUTED,
                     on, "midtop")
        hud.rich(surf, "Sound", (r.x + 24, r.y + 444), SMALL, art.MUTED)
        rows, mute = self.sound_rects()
        labels = dict(VOL_GROUPS)
        for g, minus, bar, plus in rows:
            hud.rich(surf, labels[g], (r.x + 24, minus.centery), BODY, art.FAINT if self.muted else art.TEXT, False,
                     "midleft")
            hud.Btn(minus, "-", None, size=16).draw(surf, mouse)
            hud.Btn(plus, "+", None, size=16).draw(surf, mouse)
            pygame.draw.rect(surf, art.PANEL_HI, bar, border_radius=4)
            fill = bar.copy()
            fill.w = int(bar.w * self.vol[g])
            if fill.w:
                pygame.draw.rect(surf, art.FAINT if self.muted else art.ACCENT, fill, border_radius=4)
            hud.rich(surf, f"{int(self.vol[g] * 100)}%", (plus.right + 10, plus.centery), SMALL, art.MUTED, False,
                     "midleft")
        hud.Btn(mute, "🔇 Muted (M)" if self.muted else "🔊 Mute (M)", None, self.muted, size=13).draw(surf, mouse)
        hud.rich(surf, "Saved on this PC. Blunder Storm uses the same look.", (r.x + 24, r.bottom - 30), SMALL,
                 art.FAINT)

    def draw_toasts(self, surf):
        for i, (text, until, col) in enumerate(reversed(self.toasts)):
            a = int(255 * min(1.0, (until - self.now) * 3))
            r = pygame.Rect(0, 0, hud.width(text, BODY) + 40, 36)
            r.midbottom = (BOARD.centerx, BOARD.bottom - 16 - i * 42)
            art.panel(surf, r, art.PANEL, min(250, a), 6, art.PANEL_LINE)
            pygame.draw.rect(surf, col, (r.x, r.y + 8, 3, r.h - 16), border_radius=2)
            hud.rich(surf, text, (r.centerx + 4, r.centery), BODY, art.TEXT, False, "center", alpha=a)
