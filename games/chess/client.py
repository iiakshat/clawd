"""client.py - Clawd Chess on a player's PC: state, server messages and input. How it looks is paint.py (the
Painter mixin); this file decides what happens.

    drag or click a piece to move · right-drag draws an arrow, right-click a square circles it (Shift red,
    Ctrl blue, Alt yellow), a left click on the board clears them · click a move in the grid to look at it,
    ← → step · Review pane: accuracy, eval graph (click it), key moments with Retry · Rematch after a game
    (colours swap) · 💬 chat drawer, 1-6 Clawd-face reactions · 🎨 look & sound: dark / light, orange / neon,
    board themes, piece sets, volumes (saved in games.json under "chess") · 🔊 / M mute · My games (library.py)

Moves are checked here with rules.py and shown at once; the server's g.b confirms them (or g.sync puts the
board back). Chess960 tables carry their start FEN ("start"); castling input goes through rules.match_move, so
dragging the king to g1 / c1 or onto its rook both castle. With ctx.offline the client is only a viewer for saved
games (no server): the hub opens it from its home screen and ctx.close() leaves.
"""
import math
import os
import threading

import pygame

from games import avatar
from games.base import GameClient
from games.common import load_cfg, my_outfit, save_cfg

from . import art, engine, hud, library, openings, ratings, rules, storm
from .buddy import Buddy
from .coach import Coach, codex_line, tell_pet
from .fx import FX
from .paint import (BOARD, CAT_LABEL, CHAT_IN, LIB_R, LIB_ROWS, LIST_ROWS, LOW_TIME, ME_R, MID_R, OPP_R, SLIDE,
                    SPOT, SQ, THEME_R, VOL_GROUPS, Painter)
from .review import Review, win_pct
from .server import EMOTES, norm_opts

RETRY_OK = 6.0            # a retried move is "good" when it loses less than this many points of winning chance
SFX_GROUP = {"chess_move": "pieces", "chess_capture": "pieces", "chess_castle": "pieces", "chess_drop": "pieces",
             "chess_land": "pieces", "chess_check": "pieces", "chess_promote": "pieces", "chess_illegal": "pieces",
             "chess_babble": "clawd", "chess_squeak": "clawd", "chess_snore": "clawd", "chess_flip": "clawd",
             "chess_pop": "clawd"}
THINK_BANTER = 20.0       # s the human thinks before Codex gets chatty


class Client(Painter, GameClient):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.audio = ctx.audio
        self.me = ctx.me
        self.players = {int(k): dict(v) for k, v in (ctx.players or {}).items()}
        self.o = norm_opts(ctx.opts)
        self.cat = ratings.category(self.o["clock"], self.o["inc"])
        self.store = ratings.Store()
        cfg = (load_cfg() or {}).get("chess") or {}
        fresh = "ui" not in cfg                              # before UI v4: move to the Clawd orange board once
        self.look = {"board": cfg.get("board") if cfg.get("board") in art.THEMES and not fresh else "orange",
                     "pieces": cfg.get("pieces") if cfg.get("pieces") in art.PIECE_SETS else "clawd"}
        ui = cfg.get("ui") if isinstance(cfg.get("ui"), dict) else {}
        art.set_ui(ui.get("mode", "dark"), ui.get("accent", "orange"))
        vol = cfg.get("vol") if isinstance(cfg.get("vol"), dict) else {}
        self.vol = {g: max(0.0, min(1.0, float(vol.get(g, 1.0)))) if isinstance(vol.get(g, 1.0), (int, float)) else 1.0
                    for g, _l in VOL_GROUPS}
        self.muted = bool(cfg.get("mute"))
        self.coach = Coach(my_outfit(), seed=self.me, sfx=self.sfx)
        self.buddy = Buddy(my_outfit(), SPOT, seed=self.me, size=3)
        self.fx = FX(seed=self.me)
        self.crab = {"w": {"hop": -9.0, "act": None, "t": -9.0}, "b": {"hop": -9.0, "act": None, "t": -9.0}}
        self.bot_say = None                   # (text, until): Codex's banter bubble
        self.later = []                       # [(time, fn)]: effects that wait for a piece to land
        self.drop_t0 = None                   # when the pieces started dropping onto the board
        self.turn_t0 = 0.0                    # when my turn started (Clawd yawns, Codex gets chatty)
        self.think_banter = False
        self.lands = {}                       # square -> time a piece landed there (a little squash)
        self.grade_seen = {}                  # ply -> when its review grade appeared (pop-in)
        self.grade_tick = 0.0
        self.graph_t0 = None
        self.eval_disp = 0.0
        self.sel_t, self.sel_was = 0.0, None
        self.heart = None
        self.tables = {}
        self.my_tb = self.my_side = None
        self.view_id = None
        self.phase, self.phase_end = "intro", 3.0
        self.now = 0.0
        self.inited = False
        self.view = art.View(BOARD.x, BOARD.y, SQ)
        self.board_img = None
        self.sel = None
        self.drag = None                      # {"sq", "start": (x, y), "pos": (x, y), "moved": bool}
        self.rdrag = None                     # right-button drawing: {"sq", "to", "col"}
        self.marks = {"arrows": {}, "circles": {}}
        self.promo = None                     # (from, to) waiting for a piece choice
        self.anims = []                       # [{"p", "fr", "to", "t0", "cap"}]
        self.browse = None                    # ply shown while replaying (None = live)
        self.review = None
        self.reviewing = False
        self.retry = None                     # {"ply", "tries", "busy", "show", "tried": Position or None}
        self.pane = "moves"                   # the middle panel: "moves" or "review"
        self.chat_open, self.chat_t0 = False, 0.0
        self.unread = False
        self.chat = []
        self.chat_in = hud.ChatInput(CHAT_IN, self.send_chat)
        self.picker = False
        self.bubbles = {}                     # pid -> (text, until)
        self.toasts = []
        self.result_card = None               # {"open", "title", "why", "col", "t0", "rated"}
        self.dash = []
        self.dash_open = False
        self.dash_cat = self.cat or "blitz"
        self.overview = False
        self.tab_held = False
        self.theme_open = False
        self.buttons = []
        self.resign_armed = 0.0
        self.rate_fx = None                   # ("+16", colour, t0)
        self.last_tick = None
        self.sent_done = False
        self.over = False
        self.done_pids = set()
        self.rv = {}
        self.sheet_first = None               # first move row shown when scrolled by hand (None = follow)
        self.sheet_rows = []                  # (rect, ply) of the moves drawn this frame, for clicking
        self.archive = None                   # a saved game being looked at (a table dict), see open_saved
        self.saved = set()                    # (table id, game number) already written to the library
        self.lib_open = False
        self.lib, self.lib_first = [], 0
        self.offline = bool(getattr(ctx, "offline", False))
        art.warm(SQ, self.look["pieces"])
        art.add_sounds(self.audio)
        if self.offline:                      # only a viewer for saved games: no server, no clocks
            self.phase, self.inited, self.over, self.pane = "over", True, True, "review"
            self.archive = self.saved_table({"white": "White", "black": "Black", "ucis": [], "res": "*"})
            self.open_library()
            self.coach.say("Your saved games! Pick one and we'll look at it together.", 6, "happy", True)
        else:
            self.send({"t": "g.hi", "rt": self.store.mine()})

    # ------------------------------------------------------------ helpers
    def send(self, msg):
        try:
            self.ctx.send(msg)
        except Exception:
            pass

    def name(self, pid):
        p = self.players.get(pid)
        return p.get("name", f"P{pid}") if p else f"P{pid}"

    def outfit(self, pid):
        p = self.players.get(pid)
        return (p.get("outfit") if p else None) or {}

    def color_of(self, pid):
        try:
            c = avatar.color(self.outfit(pid))
            return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
        except Exception:
            return art.ORANGE

    def sfx(self, name, volume=1.0):
        """Play a sound at its group's volume (Pieces / Clawd / Effects, set in 🎨; M mutes)."""
        if self.muted:
            return
        v = self.vol.get(SFX_GROUP.get(name, "fx"), 1.0) * volume
        if v > 0.01:
            try:
                self.audio.play(name, volume=v)
            except Exception:
                pass

    def set_vol(self, group, value):
        self.vol[group] = round(max(0.0, min(1.0, value)), 1)
        self.save_look()
        self.sfx("chess_move" if group == "pieces" else ("chess_babble" if group == "clawd" else "chess_note4"))

    def toggle_mute(self):
        self.muted = not self.muted
        self.save_look()
        self.toast("Sound off (M)" if self.muted else "Sound on", art.MUTED, 1.6)

    def save_look(self):
        cfg = load_cfg() or {}
        cfg["chess"] = dict(cfg.get("chess") or {}, **self.look, vol=dict(self.vol), mute=self.muted,
                            ui={"mode": art.UI["mode"], "accent": art.UI["accent"]})
        save_cfg(cfg)

    def set_ui(self, kind, value):
        """Dark / light mode or the orange / neon accent."""
        ui = dict(art.UI, **{kind: value})
        art.set_ui(ui["mode"], ui["accent"])
        self.save_look()

    def at(self, delay, fn):
        self.later.append((self.now + delay, fn))

    def card_rect(self, side):
        top = "b" if not self.view.flip else "w"
        return OPP_R if side == top else ME_R

    def codex(self, kind, secs=3.0):
        T = self.tb()
        if T and T["bot"] and T is not self.archive:
            self.bot_say = (codex_line(kind, self.coach.rng), self.now + secs)

    def toast(self, text, colour=art.TEXT, secs=3.0):
        self.toasts = (self.toasts + [[text, self.now + secs, colour]])[-3:]

    def tb(self, tid=None):
        if tid is None and self.archive is not None:
            return self.archive
        return self.tables.get(self.view_id if tid is None else tid)

    def mine(self, T):
        return T is not None and T["id"] == self.my_tb

    def side_label(self, T, side):
        if T.get("names"):
            return T["names"][side]
        if T["bot"] == side:
            return T["bn"] or "Codex"
        pids = T[side]
        if self.o["mode"] == "teams":
            return ("White crabs" if side == "w" else "Black crabs") + (f" ({len(pids)})" if len(pids) > 1 else "")
        return self.name(pids[0]) if pids else "?"

    def shown_pos(self, T):
        if self.retry and self.retry.get("tried") is not None and T is self.tb():
            return self.retry["tried"]
        if self.browse is not None and T is self.tb():
            return T["pos"][max(0, min(self.browse, len(T["pos"]) - 1))]
        return T["pos"][-1]

    def shown_ply(self, T):
        return self.browse if (self.browse is not None and T is self.tb()) else len(T["ucis"])

    def play_pos(self):
        """The position a move would be made on: the live one, or the one being retried in review."""
        T = self.tb()
        if self.retry and T:
            return T["pos"][self.retry["ply"]]
        return T["pos"][-1] if T else rules.Position.start()

    def humans_on(self, T, side):
        return [p for p in T[side] if p not in T["gone"]]

    def voting(self, T):
        return self.o["mode"] == "teams" and len(self.humans_on(T, self.my_side)) > 1

    def can_move(self):
        T = self.tb()
        return (T is not None and self.mine(T) and self.phase == "play" and T["res"] is None and self.browse is None
                and not self.reviewing and T["pos"][-1].turn == self.my_side)

    def can_input(self):
        return self.can_move() or bool(self.retry and not self.retry["busy"] and self.retry.get("tried") is None)

    def clock(self, T, side):
        if not T["clk"]:
            return None
        v = T["clk"][0 if side == "w" else 1]
        if self.phase == "play" and T["res"] is None and len(T["ucis"]) >= 1 and T["pos"][-1].turn == side:
            v -= self.now - T["clk_at"]
        return max(0.0, v)

    def rating_of(self, pid):
        for row in self.dash:
            if row.get("pid") == pid:
                return (row.get("ratings") or {}).get(self.cat)
        if pid == self.me:
            return self.store.rating(self.cat) if self.cat else None
        return None

    def set_tab(self, tab):
        """"chat" opens the chat drawer; "moves" / "review" pick the middle panel's pane (and close the chat)."""
        if tab == "chat":
            return self.toggle_chat(True)
        self.set_pane(tab)

    def set_pane(self, pane):
        self.pane = pane
        self.toggle_chat(False)

    def toggle_chat(self, on=None):
        on = (not self.chat_open) if on is None else on
        if on and self.offline:
            return
        if on and not self.chat_open:
            self.chat_t0 = self.now
        self.chat_open, self.picker = on, False
        if on:
            self.unread = False
        else:
            self.chat_in.set_focus(False)

    @staticmethod
    def date_label(g):
        """ "Dec 23 15:32" from a saved game's PGN date and time."""
        try:
            y, m, d = (int(x) for x in g.get("date", "").split("."))
            month = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[m - 1]
            return f"{month} {d} {g.get('time', '')[:5]}".strip()
        except (ValueError, IndexError):
            return g.get("date", "?")

    # ------------------------------------------------------------ tables
    def make_table(self, st):
        start = st.get("start") or rules.START
        ucis = list(st.get("mv", []))
        pos = rules.replay(ucis, start)
        if len(pos) - 1 != len(ucis) or (st.get("fen") and pos[-1].fen().split()[0] != st["fen"].split()[0]):
            pos = [rules.Position.from_fen(st["fen"])] if st.get("fen") else pos
            ucis = ucis[:len(pos) - 1] if len(pos) > 1 else []
        sans = []
        for a, u in zip(pos, ucis):
            try:
                sans.append(rules.san(a, rules.match_move(a, rules.from_uci(u))))
            except Exception:
                sans.append(u)
        return {"id": st["id"], "n": st.get("n", 1), "w": list(st.get("w", [])), "b": list(st.get("b", [])),
                "bot": st.get("bot", ""), "bn": st.get("bn", ""), "ucis": ucis, "sans": sans, "pos": pos,
                "start": start, "clk": st.get("clk"), "clk_at": self.now, "res": st.get("res"), "why": st.get("why"),
                "offer": st.get("offer"), "rated": st.get("rated"), "gone": set(st.get("gone", [])), "votes": [],
                "vcount": 0, "vend": None, "names": None, "saved": None, "rm": list(st.get("rm", []))}

    def saved_table(self, g):
        """A table dict for a game from the library (or an empty board in the viewer)."""
        ucis = list(g.get("ucis") or [])
        start = g.get("fen") or rules.START
        T = self.make_table({"id": "saved", "mv": ucis, "start": start})
        T["names"] = {"w": g.get("white") or "White", "b": g.get("black") or "Black"}
        T["res"] = g.get("res") if g.get("res") in ("1-0", "0-1", "1/2-1/2") else ("*" if g.get("ucis") else None)
        T["why"], T["saved"], T["clk"] = g.get("why") or "", g, None
        return T

    def set_view(self, tid):
        if tid in self.tables and (tid != self.view_id or self.archive is not None):
            self.archive = None
            self.view_id = tid
            self.sel = self.drag = self.promo = self.retry = None
            self.anims = []
            self.browse = None
            self.close_review()
            self.clear_marks()
            self.sheet_first = None
            T = self.tb()
            if not self.mine(T):
                self.toast(f"Watching table {tid}: {self.side_label(T, 'w')} v {self.side_label(T, 'b')}", art.ACCENT)

    def flip(self, on=None):
        self.view.flip = (not self.view.flip) if on is None else on
        self.board_img = None

    def clear_marks(self):
        self.marks = {"arrows": {}, "circles": {}}

    # ------------------------------------------------------------ network
    def message(self, msg):
        fn = getattr(self, "m_" + msg.get("t", "")[2:], None)
        if fn:
            fn(msg)

    def m_init(self, m):
        for k, v in (m.get("players") or {}).items():
            self.players.setdefault(int(k), {}).update({kk: vv for kk, vv in v.items() if vv is not None})
        self.o.update({k: m[k] for k in ("mode", "clock", "inc", "vote", "skill", "variant") if k in m})
        self.cat = ratings.category(self.o["clock"], self.o["inc"])
        self.tables = {st["id"]: self.make_table(st) for st in m.get("tables", [])}
        me = m.get("me") or {}
        self.my_tb, self.my_side = me.get("tb"), me.get("side")
        self.view_id = None
        self.set_view(self.my_tb if self.my_tb in self.tables else min(self.tables) if self.tables else None)
        self.toasts = []
        self.flip(self.my_side == "b")
        self.phase = m.get("phase", "play")
        self.phase_end = self.now + float(m.get("left", 0))
        self.m_dash({"rows": m.get("dash", [])})
        if not self.inited:
            self.inited = True
            T = self.tb()
            if T:
                opp = self.side_label(T, rules.other(self.my_side)) if self.my_side else ""
                self.coach.on_start(self.my_side, opp)
                if not T["ucis"]:
                    self.start_drop()
                self.codex("start", 4)
                if T["start"] != rules.START:
                    self.coach.say("Chess960! Shuffled back rows, no books. To castle, drag the king onto its rook.",
                                   7, "happy", True)

    def start_drop(self):
        """The pieces drop onto the board in a wave (with soft clacks), at the start of a game."""
        self.drop_t0 = self.now
        for i in range(8):
            self.at(0.42 + i * 0.07, lambda: self.sfx("chess_drop"))

    def m_go(self, m):
        self.phase = "play"
        for T in self.tables.values():
            T["clk_at"] = self.now
        self.turn_t0 = self.now
        self.sfx("chess_gong")

    def m_b(self, m):
        T = self.tables.get(m.get("id"))
        if not T or m.get("n", T["n"]) != T["n"]:
            return
        ply, u = int(m.get("ply", 0)), m.get("m")
        if ply == len(T["ucis"]) and T["ucis"] and T["ucis"][-1] == u:
            pass                                                        # my own move, already on the board
        elif ply == len(T["ucis"]) + 1:
            before = T["pos"][-1]
            mv = rules.match_move(before, rules.from_uci(u)) if rules.from_uci(u) else None
            if mv is None:
                return self.send({"t": "g.hi", "rt": self.store.mine()})
            self.push_move(T, before, mv)
        else:
            return self.send({"t": "g.hi", "rt": self.store.mine()})        # out of step: get everything again
        if m.get("clk"):
            T["clk"], T["clk_at"] = m["clk"], self.now
            mover = T["pos"][ply - 1].turn if 0 < ply <= len(T["pos"]) else "w"
            if self.o["inc"] and T is self.tb() and ply > 1:
                card = self.card_rect(mover)
                self.fx.float_text(f"+{self.o['inc']}s", (card.right - 150, card.y + 34), art.GOOD, 14)
        T["offer"] = m.get("offer")
        T["votes"], T["vcount"] = [], 0
        if m.get("votes") and self.mine(T):
            self.toast(f"Team played {m.get('san')} ({m['votes']} vote{'s' if m['votes'] > 1 else ''})", art.ACCENT)
        self.last_tick = None

    def push_move(self, T, before, mv, mine=False):
        """Put a move on a table (from the server, or my own prediction): history, animation, sound, Clawd."""
        s = rules.san(before, mv)
        castle = rules.castle_squares(before, mv)
        cap_piece = "." if castle else before.b[mv[1]]
        if before.b[mv[0]] in "Pp" and mv[1] == before.ep and cap_piece == ".":
            cap_piece = "p" if before.turn == "w" else "P"
        after = before.play(mv)
        T["pos"].append(after)
        T["ucis"].append(rules.to_uci(mv))
        T["sans"].append(s)
        T["mv_t"] = self.now
        if T is self.tb() and self.browse is None:
            self.clear_marks()
            self.anims = self.move_anims(before, mv)
            if "#" in s or "+" in s:
                self.sfx("chess_check")
            if "=" in s:
                self.sfx("chess_promote")
            elif castle:
                self.sfx("chess_castle")
            elif cap_piece != ".":
                self.sfx("chess_capture")
            else:
                self.sfx("chess_move")
            who = None
            if self.my_side and self.mine(T):
                who = before.turn == self.my_side
            self.coach.on_move(before, after, s, who, cap_piece if cap_piece != "." else None)
            self.move_juice(T, before, after, mv, s, cap_piece, who)
        if self.my_side and self.mine(T) and after.turn == self.my_side:
            self.turn_t0, self.think_banter = self.now, False
        if self.mine(T):
            self.sel = None

    def move_juice(self, T, before, after, mv, s, cap, mine):
        """What a move sets off besides the slide: chips, Clawd's reaction in his corner, the avatar's hop, banter."""
        mover = before.turn
        to = mv[1]
        land = self.anims[-1]["to"] if self.anims else to
        self.at(SLIDE * 0.9, lambda: self.lands.__setitem__(land, self.now))
        self.crab[mover]["hop"] = self.now
        if cap != ".":
            sq = to if before.b[to] != "." else (to - 8 if mover == "w" else to + 8)     # en passant
            colour = (244, 242, 236) if cap.isupper() else (52, 50, 47)
            self.at(SLIDE * 0.8, lambda: self.fx.chips(self.view.center(sq), colour, 8))
            if mine is not None and cap.lower() in "qr":
                self.buddy.do("cheer" if mine else "wince", 0.8)
            if T["bot"] == mover:
                self.codex("capture")
            elif T["bot"] and cap.lower() in "qrbn":
                self.codex("lost")
        if "=" in s:
            self.at(SLIDE, lambda: (self.fx.ring(self.view.center(to), art.GOLD), self.sfx("chess_sparkle")))
        if "+" in s or "#" in s:
            k = after.king(after.turn)
            if k >= 0:
                self.at(SLIDE, lambda: self.fx.ring(self.view.center(k), art.CHECK, 0.5, 60))
            if mine is False:
                self.buddy.do("hide", 1.6)
            if T["bot"] == mover and "#" not in s:
                self.codex("check")

    def move_anims(self, before, mv):
        """The pieces that slide for a move (castling: the king and the rook)."""
        cs = rules.castle_squares(before, mv)
        if cs:
            kf, kt, rf, rt = cs
            return [{"p": before.b[kf], "fr": kf, "to": kt, "t0": self.now, "cap": None},
                    {"p": before.b[rf], "fr": rf, "to": rt, "t0": self.now, "cap": None}]
        cap = before.b[mv[1]]
        return [{"p": before.b[mv[0]], "fr": mv[0], "to": mv[1], "t0": self.now, "cap": cap if cap != "." else None}]

    def m_sync(self, m):
        st = m.get("tb")
        if st:
            self.tables[st["id"]] = self.make_table(st)
            self.anims = []
            self.sel = None

    def m_new(self, m):
        """A rematch: the table starts over (colours swapped)."""
        st = m.get("tb")
        if not st:
            return
        T = self.make_table(st)
        self.tables[st["id"]] = T
        me = m.get("me") or {}
        if me.get("tb") == st["id"]:
            self.my_tb, self.my_side = st["id"], me.get("side")
        if self.mine(T) or self.view_id == st["id"]:
            if self.review:
                self.review.cancel()
            self.review = self.retry = None
            self.reviewing, self.result_card, self.sel, self.anims, self.browse = False, None, None, [], None
            self.archive, self.sent_done, self.rate_fx = None, False, None
            self.clear_marks()
            self.view_id = st["id"]
            self.flip(self.my_side == "b")
            self.set_pane("moves")
            if self.mine(T):
                self.coach.on_start(self.my_side, self.side_label(T, rules.other(self.my_side)))
                self.toast(f"Rematch! You play {'White' if self.my_side == 'w' else 'Black'} now", art.ACCENT, 4)
        self.phase, self.over = "play", False
        self.fx.clear()
        self.start_drop()
        self.turn_t0 = self.now
        self.sfx("chess_gong")

    def m_rm(self, m):
        T = self.tables.get(m.get("id"))
        if not T:
            return
        T["rm"] = list(m.get("sides", []))
        if self.mine(T) and T["rm"] and self.my_side not in T["rm"]:
            self.toast(f"{self.side_label(T, T['rm'][0])} wants a rematch!", art.ACCENT, 5)
            self.sfx("chat")

    def m_clk(self, m):
        for row in m.get("c", []):
            T = self.tables.get(row[0])
            if T and len(row) >= 3:
                T["clk"], T["clk_at"] = [row[1], row[2]], self.now

    def m_votes(self, m):
        T = self.tables.get(m.get("id"))
        if not T:
            return
        if "v" in m:
            old = len(T["votes"])
            T["votes"] = [(int(p), u) for p, u in m["v"]]
            if len(T["votes"]) > old:
                self.sfx("chess_vote", volume=0.6)
        else:
            T["vcount"] = m.get("n", 0)
        T["vend"] = self.now + float(m.get("end", 0))

    def m_offer(self, m):
        T = self.tables.get(m.get("id"))
        if not T:
            return
        T["offer"] = m.get("side")
        if self.mine(T):
            if T["offer"] and T["offer"] != self.my_side:
                self.toast(f"{self.side_label(T, T['offer'])} offers a draw 🤝", art.GOLD, 5)
                self.sfx("chat")
            elif T["offer"] is None and m.get("no") and m.get("no") != self.my_side:
                self.toast("Draw declined.", art.MUTED)

    def m_rv(self, m):
        self.rv[m.get("id")] = (m.get("n", 0), m.get("of", 1))
        self.toast(f"Resign votes: {m.get('n')}/{m.get('of')} (everyone on the team must agree)", art.GOLD)

    def m_end(self, m):
        T = self.tables.get(m.get("id"))
        if not T:
            return
        T["res"], T["why"] = m.get("res"), m.get("why")
        T["offer"], T["end_t"] = None, self.now
        if T["bot"] and T is self.tb():
            win = {"1-0": "w", "0-1": "b"}.get(T["res"])
            self.codex("draw" if not win else ("win" if win == T["bot"] else "loss"), 5)
        self.drag = self.sel = self.promo = None
        if self.mine(T) and self.my_side:
            self.save_game(T)
        if self.mine(T):
            sc = None
            if self.my_side:
                sc = 0.5 if T["res"] == "1/2-1/2" else (1 if (T["res"] == "1-0") == (self.my_side == "w") else 0)
            title = {1: "You won!", 0: "You lost", 0.5: "Draw"}.get(sc, "Game over")
            col = {1: art.GOOD, 0: art.BAD, 0.5: art.GOLD}.get(sc, art.TEXT)
            self.result_card = {"open": True, "title": title, "why": T["why"], "col": col, "t0": self.now,
                                "rated": bool(T.get("rated"))}
            self.sfx({1: "chess_win", 0: "chess_loss"}.get(sc, "chess_draw"))
            if sc == 1:
                self.fx.confetti(BOARD, 40)
                self.buddy.do("cheer", 1.6)
            elif sc == 0:
                self.buddy.do("wince", 1.2)
            self.coach.on_end(sc, T["why"], self.side_label(T, rules.other(self.my_side)) if self.my_side else "")
            if any(t["res"] is None for t in self.tables.values()):
                self.toast("Hold Tab (or Tables) to watch the other games", art.ACCENT, 5)
        elif T is self.tb():
            self.coach.on_end(None, T["why"], "")

    def m_rate(self, m):
        cat = m.get("cat")
        if cat not in ratings.CATS:
            return
        old, new = ratings.clean(m.get("old")), ratings.clean(m.get("new"))
        self.store.save_result(cat, new, m.get("opp", "?"), m.get("res"), old)
        d = round(new["r"]) - round(old["r"])
        self.rate_fx = (f"{'+' if d >= 0 else ''}{d}", art.GOOD if d >= 0 else art.BAD, self.now)
        self.coach.on_rating(CAT_LABEL[cat], old["r"], new["r"])

    def m_dash(self, m):
        self.dash = [r for r in m.get("rows", []) if isinstance(r, dict)]
        self.store.remember([r for r in self.dash if r.get("pid") != self.me])

    def m_chat(self, m):
        pid = m.get("pid")
        self.chat.append({"pid": pid, "name": self.name(pid), "text": str(m.get("x", ""))[:200],
                          "team": m.get("team"), "t": self.now})
        self.chat = self.chat[-60:]
        if pid != self.me:
            self.sfx("chat_message", volume=0.6)
            if not self.chat_open:
                self.unread = True

    def m_emote(self, m):
        """A Clawd-face reaction: it pops up on the sender's card and goes into the chat."""
        pid, e = m.get("pid"), m.get("e", 0)
        if isinstance(e, int) and 0 <= e < min(len(EMOTES), len(hud.FACES)):
            self.bubbles[pid] = (e, self.now + 2.8, self.now)
            self.chat = (self.chat + [{"pid": pid, "name": self.name(pid), "text": EMOTES[e], "face": e,
                                       "t": self.now}])[-60:]
            self.sfx("chess_pop", volume=0.7)

    def m_err(self, m):
        self.toast(m.get("x", "Not possible"), art.BAD)
        self.sfx("chess_illegal")

    def m_pj(self, m):
        self.players[m["pid"]] = {"name": m.get("name"), "outfit": m.get("outfit")}

    def m_over(self, m):
        self.over = True
        self.phase = "over"

    def m_done(self, m):
        self.done_pids.add(m.get("pid"))

    # ------------------------------------------------------------ actions
    def send_chat(self, text):
        self.send({"t": "g.chat", "x": text})
        self.picker = False

    def emote(self, i):
        self.send({"t": "g.emote", "e": i})

    def commit(self, mv):
        if self.retry:
            return self.check_retry(mv)
        T = self.tb()
        u = rules.to_uci(mv)
        if self.voting(T):
            T["votes"] = [(p, x) for p, x in T["votes"] if p != self.me] + [(self.me, u)]
            self.send({"t": "g.mv", "b": T["id"], "m": u})
            self.sfx("chess_vote")
            self.sel = None
            return
        self.push_move(T, T["pos"][-1], mv, mine=True)
        self.send({"t": "g.mv", "b": T["id"], "m": u})

    def legal_from(self, sq):
        pos = self.play_pos()
        return [m for m in pos.legal() if m[0] == sq]

    def targets(self, sq):
        """Squares the piece on sq may go to (a castling king: its destination and its rook's square)."""
        T = self.tb()
        if not T:
            return set()
        pos, out = self.play_pos(), set()
        for m in self.legal_from(sq):
            out.add(m[1])
            cs = rules.castle_squares(pos, m)
            if cs:
                out.add(cs[1])
        return out

    def own(self, sq):
        p = self.play_pos().b[sq]
        side = self.play_pos().turn if self.retry else self.my_side
        return p != "." and rules.side_of(p) == side

    def try_move(self, fr, to):
        pos = self.play_pos()
        moves = [m for m in self.legal_from(fr) if m[1] == to]
        if not moves:
            mm = rules.match_move(pos, (fr, to, ""))
            moves = [mm] if mm else []
        if not moves:
            self.sfx("chess_illegal", volume=0.6)
            self.sel = None
            return False
        if len(moves) > 1:
            self.promo = (fr, to)
            return True
        self.commit(moves[0])
        return True

    def resign(self):
        if self.now < self.resign_armed:
            self.resign_armed = 0.0
            self.send({"t": "g.resign", "b": self.my_tb})
        else:
            self.resign_armed = self.now + 3.0
            self.toast("Click Resign again to confirm", art.GOLD, 3)

    def can_rematch(self, T):
        return (self.mine(T) and T["res"] is not None and self.o["mode"] == "tables" and not self.offline
                and T is not self.archive and bool(self.my_side) and not self.sent_done)

    def rematch(self):
        T = self.tb()
        if T and self.can_rematch(T):
            self.send({"t": "g.rematch", "b": T["id"]})
            T["rm"] = sorted(set(T.get("rm") or []) | {self.my_side})

    def open_theme(self):
        self.theme_open = True

    def set_look(self, key, value):
        self.look[key] = value
        self.board_img = None
        self.save_look()

    # ------------------------------------------------------------ review
    def start_review(self):
        T = self.tb()
        if not T or len(T["ucis"]) < 1:
            return
        if not self.review or self.review.ucis != T["ucis"]:
            if self.review:
                self.review.cancel()
            self.review = Review(list(T["ucis"]), fen=T["start"]).start()
        self.reviewing = True
        self.retry = None
        self.browse = 0
        self.grade_seen, self.graph_t0 = {}, None
        self.set_pane("review")
        if self.result_card:
            self.result_card["open"] = False
        self.coach.say("Let's look at your game together! Use ← → to step through the moves.", 5, "happy", True)

    def close_review(self):
        self.reviewing = False
        self.retry = None
        if self.browse is not None:
            self.browse = None

    def step(self, d):
        T = self.tb()
        if not T:
            return
        self.retry = None
        n = len(T["ucis"])
        cur = self.browse if self.browse is not None else n
        nxt = max(0, min(n, cur + d))
        if nxt == cur:
            return
        self.anims = []
        if d == 1 and nxt > 0:                     # replay the move with its animation and sound
            before = T["pos"][nxt - 1]
            mv = rules.match_move(before, rules.from_uci(T["ucis"][nxt - 1]))
            if mv:
                self.anims = self.move_anims(before, mv)
                self.sfx("chess_capture" if before.is_capture(mv) else "chess_move", volume=0.7)
        self.browse = None if (nxt == n and not self.reviewing) else nxt
        self.say_move(nxt)

    def go_to(self, ply):
        T = self.tb()
        if not T:
            return
        self.retry = None
        ply = max(0, min(len(T["ucis"]), ply))
        self.browse = None if (ply == len(T["ucis"]) and not self.reviewing and self.archive is None) else ply
        self.anims = []
        self.say_move(ply)

    def say_move(self, ply):
        if not (self.reviewing and self.review):
            return
        if ply == 0:
            return self.coach.say("The starting position. Press → to begin.", 3)
        lines = self.review.lines(ply - 1)
        cls = self.review.moves[ply - 1]["cls"] if ply - 1 < len(self.review.moves) else ""
        pose = {"blunder": "scared", "mistake": "sad", "miss": "sad", "best": "happy", "brilliant": "happy",
                "great": "happy", "excellent": "happy"}.get(cls, "idle")
        self.coach.say(" ".join(lines), 8, pose, cls in ("best", "blunder", "brilliant", "great"))
        act = {"brilliant": ("flip", 0.7), "great": ("cheer", 0.8), "best": ("hop", 0.35), "blunder": ("facepalm", 1.4),
               "mistake": ("facepalm", 1.0), "miss": ("shake", 1.0), "inaccuracy": ("wince", 0.6)}.get(cls)
        if act:
            self.buddy.do(*act)
        if cls == "brilliant":
            T = self.tb()
            mv = rules.from_uci(T["ucis"][ply - 1]) if T else None
            if mv:
                self.fx.sparkle(self.view.center(mv[1]), (120, 230, 235), 24)
            self.sfx("chess_flip")
            self.sfx("chess_sparkle")

    def shown_grade(self, T):
        if not (self.reviewing and self.review and self.browse):
            return None
        i = self.browse - 1
        return self.review.moves[i] if 0 <= i < len(self.review.moves) else None

    def best_hint(self, T):
        """(best move, piece letter) to draw as an arrow + hologram in review, or None."""
        e = self.shown_grade(T)
        if self.retry:
            if not self.retry.get("show"):
                return None
            e = self.review.moves[self.retry["ply"]]
            before = T["pos"][self.retry["ply"]]
            bm = rules.match_move(before, rules.from_uci(e["best_uci"] or e["uci"]))
            return (bm, before.b[bm[0]]) if bm else None
        if not e or not e["best_uci"] or e["cls"] in ("book", "best", "excellent", "brilliant", "great"):
            return None
        before = T["pos"][self.browse - 1]
        bm = rules.match_move(before, rules.from_uci(e["best_uci"]))
        cs = rules.castle_squares(before, bm) if bm else None
        if cs:
            bm = (cs[0], cs[1], "")
        return (bm, before.b[bm[0]]) if bm else None

    def can_retry(self, e):
        """Retry a key moment: a move of mine (or any, in a saved game or when watching) that could be better."""
        if e["cls"] not in ("mistake", "blunder", "miss", "inaccuracy") or not (self.review and self.review.done):
            return False
        return not self.my_side or self.tb() is self.archive or e["side"] == self.my_side

    def start_retry(self, ply):
        T = self.tb()
        self.browse = ply
        self.retry = {"ply": ply, "tries": 0, "busy": False, "show": False, "tried": None}
        side = "White" if T["pos"][ply].turn == "w" else "Black"
        self.coach.say(f"Your turn again! Find a better move for {side}.", 6, "happy", True)

    def check_retry(self, mv):
        """Grade a retried move: the best move or one about as good passes; else try again (2 misses: a hint)."""
        r, rv, T = self.retry, self.review, self.tb()
        before = T["pos"][r["ply"]]
        e = rv.moves[r["ply"]]
        r["tried"] = before.play(mv)
        r["tries"] += 1
        self.sel = None
        self.anims = self.move_anims(before, mv)
        best = e["best_uci"] or e["uci"]
        if rules.to_uci(mv) == best or rules.status(r["tried"]) and rules.status(r["tried"])[1] == "checkmate":
            return self.retry_done(True, "Yes! That's the move ⭐")
        r["busy"] = True
        sign = 1 if before.turn == "w" else -1
        best_win = win_pct(sign * rv.evals[r["ply"]])

        def work():
            try:
                score, _ = engine.analyse(r["tried"], 0.5, polite=True)
                r["result"] = best_win - win_pct(-score)
            except Exception:
                r["result"] = 99.0
        threading.Thread(target=work, daemon=True, name="chess-retry").start()

    def poll_retry(self):
        r = self.retry
        if not r or not r["busy"] or "result" not in r:
            return
        r["busy"] = False
        drop = r.pop("result")
        if drop < RETRY_OK:
            return self.retry_done(True, "Good one! About as strong as the engine's pick 👍")
        msg = "Not quite. Try another!" if r["tries"] < 2 else "Close... here's the idea (green arrow). Try it!"
        r["show"] = r["tries"] >= 2
        self.coach.say(msg, 4, "sad")
        r["undo_at"] = self.now + 0.9

    def retry_done(self, ok, text):
        self.coach.say(text, 5, "happy", True)
        self.buddy.do("cheer", 0.9)
        self.fx.sparkle(BOARD.center, art.GOLD, 20)
        self.sfx("chess_promote" if ok else "chess_illegal", volume=0.7)
        self.retry["ok"] = True
        self.retry["undo_at"] = self.now + 1.6

    def retry_shows_try(self):
        return bool(self.retry and self.retry.get("tried") is not None)

    # ------------------------------------------------------------ my games (library.py)
    def save_game(self, T):
        """Write my finished game to the library once (aborted games and games with no moves are skipped)."""
        key = (T["id"], T["n"])
        if key in self.saved or not T["ucis"] or "(aborted" in str(T["why"]):
            return
        self.saved.add(key)
        hit = openings.book().name_at(T["pos"]) if T["start"] == rules.START else None
        inc = self.o["inc"]
        path = library.save({"white": self.side_label(T, "w"), "black": self.side_label(T, "b"), "res": T["res"],
                             "why": T["why"], "ucis": list(T["ucis"]), "side": self.my_side,
                             "clock": f"{self.o['clock'] * 60}+{inc}" if self.o["clock"] else "-",
                             "rated": T.get("rated") or "", "eco": hit[1] if hit else "",
                             "opening": hit[2] if hit else "", "fen": T["start"]})
        if path:
            self.toast("Game saved to My games", art.ACCENT, 3)

    def can_open_library(self):
        """Not while my own game is running: the move list is the notes for that one."""
        T = self.tables.get(self.my_tb)
        return self.offline or not (T and T["res"] is None and self.phase in ("intro", "play"))

    def open_library(self):
        if not self.can_open_library():
            return self.toast("My games opens when your game is over", art.GOLD)
        self.lib = library.games()
        self.lib_first = 0
        self.lib_open = True

    def open_saved(self, g):
        full = library.load(g["path"])
        if not full:
            return self.toast("Couldn't read that game", art.BAD)
        self.close_review()
        if self.review:
            self.review.cancel()
            self.review = None
        self.archive = self.saved_table(full)
        self.sel = self.drag = self.promo = self.result_card = None
        self.anims, self.sheet_first, self.lib_open = [], None, False
        self.browse = None
        self.clear_marks()
        self.flip(full.get("side") == "b")
        self.set_pane("review")
        T = self.archive
        self.coach.say(f"{T['names']['w']} v {T['names']['b']}, {self.date_label(full)}. "
                       f"Press Game review and I'll go through it with you!", 6, "happy", True)

    def close_saved(self):
        if self.offline:
            return self.open_library()
        self.archive = None
        self.close_review()
        if self.review:
            self.review.cancel()
            self.review = None
        self.anims, self.sheet_first = [], None
        self.flip(self.my_side == "b")

    def open_folder(self):
        try:
            os.makedirs(library.DIR, exist_ok=True)
            os.startfile(library.DIR)
        except Exception:
            self.toast(f"The games are in {library.DIR}", art.MUTED, 5)

    def leave_viewer(self):
        try:
            self.ctx.close()
        except Exception:
            pass

    def back_to_lobby(self):
        if not self.sent_done:
            self.sent_done = True
            self.send({"t": "g.done"})
            self.toast("Waiting for the others to finish reviewing..." if self.over else
                       "OK! You'll go back when every game is over.", art.ACCENT, 5)

    def dash_rows(self):
        cat = self.dash_cat
        rows, seen = [], set()
        for row in self.dash:
            uid = row.get("uid")
            seen.add(uid)
            r = (row.get("ratings") or {}).get(cat)
            rows.append({"name": row.get("name", "?"), "r": ratings.clean(r), "here": True,
                         "me": row.get("pid") == self.me, "played": bool(r)})
        if self.store.uid not in seen:
            rows.append({"name": self.name(self.me), "r": self.store.rating(cat), "here": True, "me": True,
                         "played": cat in self.store.data["ratings"]})
            seen.add(self.store.uid)
        for uid, name, rs, _t in self.store.known():
            if uid not in seen and cat in rs:
                rows.append({"name": name, "r": ratings.clean(rs[cat]), "here": False, "me": False, "played": True})
        rows.sort(key=lambda d: (not d["played"], -d["r"]["r"]))
        return rows

    # ------------------------------------------------------------ the move list
    def sheet_first_row(self, T):
        """The first grid row shown: where the user scrolled to, else following the move on the board."""
        rows = self.grid_rows(T)
        top = max(0, rows - LIST_ROWS)
        if self.sheet_first is not None:
            return max(0, min(top, self.sheet_first))
        return max(0, min(top, self.ply_row(self.shown_ply(T)) - LIST_ROWS + 2))

    def scroll_sheet(self, d):
        T = self.tb()
        if not T:
            return
        rows = self.grid_rows(T)
        first = self.sheet_first_row(T) + d
        top = max(0, rows - LIST_ROWS)
        self.sheet_first = None if first >= top and self.browse is None else max(0, min(top, first))

    def sheet_ply_at(self, pos):
        for rr, ply in self.sheet_rows:
            if rr.collidepoint(pos):
                return ply
        return None

    # ------------------------------------------------------------ input
    def event(self, ev):
        c = self.ctx.controls
        if self.chat_open and not self.offline and self.chat_in.event(ev):
            return True
        if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE:
            for attr in ("promo", "picker", "dash_open", "overview", "lib_open", "theme_open", "chat_open"):
                if getattr(self, attr):
                    if attr == "chat_open":
                        self.toggle_chat(False)
                    else:
                        setattr(self, attr, None if attr == "promo" else False)
                    return True
            if self.result_card and self.result_card["open"]:
                self.result_card["open"] = False
                return True
            if self.retry:
                self.retry = None
                return True
            if self.reviewing:
                self.close_review()
                return True
            if self.sel is not None or self.marks["arrows"] or self.marks["circles"]:
                self.sel = None
                self.clear_marks()
                return True
            if self.archive is not None and not self.offline:
                self.close_saved()
                return True
            return False
        if ev.type == pygame.KEYDOWN:
            if c.pressed(ev, "chat") and not self.offline:
                self.toggle_chat(True)
                self.chat_in.set_focus(True)
                return True
            if c.pressed(ev, "mute"):
                self.toggle_mute()
                return True
            if c.pressed(ev, "flip"):
                self.flip()
                return True
            if c.pressed(ev, "back"):
                self.step(-1)
                return True
            if c.pressed(ev, "fwd"):
                self.step(1)
                return True
            if c.pressed(ev, "tables"):
                self.tab_held = True
                return True
            for i in range(len(hud.FACES)):
                if c.pressed(ev, f"emote{i + 1}"):
                    self.emote(i)
                    return True
        if ev.type == pygame.KEYUP and c.released(ev, "tables"):
            self.tab_held = False
            return True
        if ev.type == pygame.MOUSEWHEEL:
            mp = pygame.mouse.get_pos()
            if self.lib_open:
                self.lib_first = max(0, min(len(self.lib) - LIB_ROWS, self.lib_first - ev.y * 3))
            elif MID_R.collidepoint(mp) and self.pane == "moves" and not self.chat_open:
                self.scroll_sheet(-ev.y)
            elif BOARD.collidepoint(mp) or self.graph_rect().collidepoint(mp):
                self.step(-1 if ev.y > 0 else 1)
            return True
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 3:
            self.drag = self.promo = None
            self.sel = None
            self.picker = False
            sq = self.view.pick(*ev.pos)
            if sq is not None and not self.any_overlay():
                mods = pygame.key.get_mods()
                col = "r" if mods & pygame.KMOD_SHIFT else ("b" if mods & pygame.KMOD_CTRL else
                                                           ("y" if mods & pygame.KMOD_ALT else "g"))
                self.rdrag = {"sq": sq, "to": sq, "col": col}
            return True
        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 3 and self.rdrag:
            d, self.rdrag = self.rdrag, None
            to = self.view.pick(*ev.pos)
            if to is not None:
                self.toggle_mark(d["sq"], to, d["col"])
            return True
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and not self.any_overlay() and not self.picker \
                and self.buddy.hit(*ev.pos):                    # poke Clawd: a tip (3 quick pokes: grumpy)
            if self.buddy.poke() >= 3:
                self.coach.say(self.coach.rng.choice(["hey! stop poking 😠", "i'm watching the game!", "rude."]),
                               2.2, "angry")
            else:
                self.coach.tip()
            return True
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            return self.click(ev.pos)
        if ev.type == pygame.MOUSEMOTION:
            if self.rdrag:
                self.rdrag["to"] = self.view.pick(*ev.pos)
            if self.drag:
                self.drag["pos"] = ev.pos
                if math.hypot(ev.pos[0] - self.drag["start"][0], ev.pos[1] - self.drag["start"][1]) > 5:
                    self.drag["moved"] = True
                return True
        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1 and self.drag:
            d, self.drag = self.drag, None
            if d["moved"]:
                to = self.view.pick(*ev.pos)
                if to is not None and to != d["sq"] and to in self.targets(d["sq"]) and self.can_input():
                    self.try_move(d["sq"], to)
                elif to != d["sq"]:
                    self.sel = None
            return True
        return False

    def toggle_mark(self, fr, to, col):
        if fr == to:
            key, bucket = fr, self.marks["circles"]
        else:
            key, bucket = (fr, to), self.marks["arrows"]
        if bucket.get(key) == col:
            del bucket[key]
        else:
            bucket[key] = col

    def any_overlay(self):
        return bool(self.promo or self.lib_open or self.dash_open or self.overview or self.theme_open or
                    (self.result_card and self.result_card["open"]) or self.phase == "intro")

    def click(self, pos):
        if self.picker:
            for r, e in hud.emoji_grid(self.picker_origin()):
                if r.collidepoint(pos):
                    self.chat_in.add(e)
                    self.sfx("chess_pop", volume=0.5)
                    return True
            if not pygame.Rect(self.picker_rect()).collidepoint(pos):
                self.picker = False
            return True
        if self.promo:
            for r, p in self.promo_rects():
                if r.collidepoint(pos):
                    fr, to = self.promo
                    self.promo = None
                    self.commit((fr, to, p.lower()))
                    return True
            self.promo = None
            return True
        if self.theme_open:
            boards, sets, close = self.theme_rects()
            for name, r in boards:
                if r.collidepoint(pos):
                    self.set_look("board", name)
            for name, r in sets:
                if r.collidepoint(pos):
                    self.set_look("pieces", name)
            for kind, value, r in self.ui_rects():
                if r.collidepoint(pos):
                    self.set_ui(kind, value)
            rows, mute = self.sound_rects()
            for g, minus, bar, plus in rows:
                if minus.collidepoint(pos):
                    self.set_vol(g, self.vol[g] - 0.1)
                elif plus.collidepoint(pos):
                    self.set_vol(g, self.vol[g] + 0.1)
                elif bar.inflate(0, 16).collidepoint(pos):
                    self.set_vol(g, (pos[0] - bar.x) / bar.w)
            if mute.collidepoint(pos):
                self.toggle_mute()
            if close.collidepoint(pos) or not THEME_R.collidepoint(pos):
                self.theme_open = False
            return True
        if self.lib_open:
            for b in self.lib_buttons():
                if b.click(pos, self.audio):
                    return True
            for g, r in self.lib_rects():
                if r.collidepoint(pos):
                    self.sfx("ui_click")
                    self.open_saved(g)
                    return True
            if not LIB_R.collidepoint(pos):
                self.lib_open = False
            return True
        if self.dash_open:
            for b in self.dash_buttons():
                if b.click(pos, self.audio):
                    return True
            return True
        if self.overview:
            for tid, r in self.overview_rects():
                if r.collidepoint(pos):
                    self.set_view(tid)
                    self.overview = False
                    return True
            self.overview = False
            return True
        if self.result_card and self.result_card["open"]:
            rr = self.result_rects()
            if rr["review"].collidepoint(pos):
                self.start_review()
            elif rr["rematch"].collidepoint(pos):
                T = self.tb()
                if self.can_rematch(T):
                    self.rematch()
                else:
                    self.back_to_lobby()
            elif rr["close"].collidepoint(pos) or not rr["card"].collidepoint(pos):
                self.result_card["open"] = False
                if not rr["card"].collidepoint(pos):
                    return self.click(pos)                 # a click elsewhere closes the card and still counts
            return True
        for b in self.buttons:
            if b.click(pos, self.audio):
                return True
        if MID_R.collidepoint(pos):
            if self.chat_open:
                return True
            if self.pane == "review" and (self.review or self.tb() is self.archive):
                return self.click_review(pos)
            ply = self.sheet_ply_at(pos)
            if ply is not None:
                self.go_to(ply)
            return True
        if BOARD.collidepoint(pos):
            return self.click_board(pos)
        return False

    def click_review(self, pos):
        if self.graph_rect().collidepoint(pos) and self.review and self.review.evals:
            g = self.graph_rect()
            n = len(self.review.evals) - 1
            self.go_to(round((pos[0] - g.x) / max(1, g.w) * n))
            return True
        for ply, e, rr in self.moment_rects():
            if rr.collidepoint(pos):
                if self.can_retry(e) and self.retry_rect(rr).collidepoint(pos):
                    self.start_retry(ply)
                else:
                    self.go_to(ply + 1)
                return True
        return True

    def click_board(self, pos):
        T = self.tb()
        if not T:
            return False
        self.clear_marks()
        if self.browse is not None and not self.reviewing and not self.retry and self.archive is None:
            self.browse = None
            return True
        sq = self.view.pick(*pos)
        if sq is None:
            self.sel = None
            return True
        if self.sel is not None and self.can_input() and sq in self.targets(self.sel) and not \
                (self.own(sq) and not rules.castle_squares(self.play_pos(), (self.sel, sq, ""))):
            self.try_move(self.sel, sq)
            return True
        if self.can_input() and self.own(sq):
            self.sel = sq
            self.drag = {"sq": sq, "start": pos, "pos": pos, "moved": False}
            self.sfx("ui_click", volume=0.4)
        elif self.sel is not None and self.can_input() and sq in self.targets(self.sel):
            self.try_move(self.sel, sq)
        else:
            self.sel = None
        return True

    # ------------------------------------------------------------ frame
    def update(self, dt):
        self.now += dt
        self.coach.update(dt)
        self.fx.update(dt)
        due = [f for t, f in self.later if t <= self.now]
        self.later = [(t, f) for t, f in self.later if t > self.now]
        for f in due:
            try:
                f()
            except Exception:
                pass
        self.update_buddy(dt)
        self.anims = [a for a in self.anims if self.now - a["t0"] < SLIDE]
        self.toasts = [t for t in self.toasts if t[1] > self.now]
        self.bubbles = {p: b for p, b in self.bubbles.items() if b[1] > self.now}
        self.poll_retry()
        rv = self.review
        if rv and rv.done and not getattr(rv, "harvested", False):    # my blunders become Blunder Storm puzzles
            rv.harvested = True
            T = self.tb()
            if T and T["start"] == rules.START and (T is self.archive or self.mine(T)) and not self.offline:
                storm.harvest(rv, self.name(self.me))
        r = self.retry
        if r and r.get("undo_at") and self.now >= r["undo_at"]:
            if r.get("ok"):
                self.retry = None
            else:
                r["tried"], r["undo_at"] = None, None
        T = self.tb()
        if T and self.my_side and self.mine(T) and T["res"] is None and self.phase == "play" \
                and T["pos"][-1].turn == self.my_side:
            left = self.clock(T, self.my_side)
            if left is not None and left < LOW_TIME:
                tick = int(left)
                if tick != self.last_tick:
                    self.last_tick = tick
                    self.sfx("chess_heart" if left < 5 else "chess_tick")
                    self.coach.on_low_time()
        self.buttons = self.make_buttons()

    def update_buddy(self, dt):
        """Clawd in his corner: he dozes off when you think for long; his events become sounds and zZz."""
        b, T = self.buddy, self.tb()
        if T and self.my_side and self.mine(T) and T["res"] is None and self.phase == "play" \
                and T["pos"][-1].turn == self.my_side and not self.voting(T):
            think = self.now - self.turn_t0
            b.thinking(think)
            if think > THINK_BANTER and not self.think_banter:
                self.think_banter = True
                self.codex("think", 3.5)
        else:
            b.thinking(0)
        b.update(dt, pygame.mouse.get_pos(), self.coach.frame_pose())
        for ev in b.take_events():
            if ev[0] == "sfx":
                self.sfx(ev[1], 0.8)
            elif ev[0] == "zzz":
                self.fx.zzz(ev[1])

    def close(self):
        T = self.tables.get(self.my_tb)
        if T and T["res"] is None and not self.offline:
            tell_pet("stop")                                     # the desktop pet stops watching
        if self.review:
            self.review.cancel()
        try:
            self.audio.stop_all()
        except Exception:
            pass
