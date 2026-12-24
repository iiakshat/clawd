"""storm.py - Blunder Storm, the party puzzle mode of Clawd Chess: everyone gets the same run of positions where
the opponent just blundered and races to find the move that punishes it. 3 minutes; solved = +1, a miss costs
10 seconds and shows the answer; most solved wins. Players' own blunders (from games they reviewed) join the run.

    StormServer(room, players, opts)    / StormClient(ctx)     (games/chess/__init__.py picks them for mode "storm")
    puzzles()                            the bundled puzzles (puzzles.json next to this file), easiest first
    harvest(review)                      background thread: keep the clear blunders of a finished review as puzzles
    python -m games.chess.storm build 300 [seed]     regenerate puzzles.json with Codex (takes a while)

A puzzle: {"fen": position before the blunder, "bl": the blunder (uci), "ans": the one move that punishes it (uci),
"lv": 1 (seen at a glance) or 2 (needs a deeper look), "src": "" or the player it came from}. Only positions where the answer is
clearly better than every other move (by PUZZLE_GAP centipawns) are kept, so a puzzle has one answer
(or any checkmate).

Messages (client -> server):
    g.hi  pz=[puzzle, ...]          my harvested puzzles (up to 20), sent once on start
    g.sv  i=puzzle index, m="e2e4"  my answer to puzzle i
Server -> clients: g.init {phase, left, dur, seq (once started), sc}, g.go {seq, dur}, g.sr {i, ok, ans}
    (my answer, checked), g.sc {s: [[pid, solved, index, secs left, streak], ...]} (~3/s), g.over.
Movement of time is the server's: each player's clock is dur - elapsed - MISS_COST * misses.
Pure game logic + pygame drawing in the client. No public method raises.
"""
import json
import os
import random
import sys
import threading
import time

from games.base import GameClient, GameServer
from games.common import APP_DIR, log, resource

from . import art, hud, rules
from .buddy import Buddy
from .engine import Search, Timeout, _order
from .fx import FX, out_cubic

DUR = 180.0                 # s per player
MISS_COST = 10.0            # s off the clock for a wrong answer
INTRO = 4.0
OUTRO = 4.0                 # s between everyone finishing and the results screen
SCORE_EVERY = 0.33
PUZZLE_GAP = 200            # cp the answer must beat the second-best move by (= the search window)
PUZZLE_MIN = 250            # cp the answer must win (for the side punishing the blunder)
MINE_FILE = os.path.join(APP_DIR, "chess_puzzles.json")
MINE_MAX = 120
SEND_MAX = 20


# ---------------------------------------------------------------- puzzles

def ranked(pos, depth=3, secs=2.0):
    """[(score, move)] for the side to move, best first, searched to `depth` (or as deep as `secs` allows).
    Scores below the best are upper bounds, which is all a gap test needs."""
    moves = pos.legal()
    if not moves:
        return []
    search = Search(time.perf_counter() + secs, True)
    out = [(0, m) for m in _order(pos, moves)]
    for d in range(1, depth + 1):
        try:
            out = search.root(pos, [m for _s, m in out], d)
        except Timeout:
            break
    return out


def check_puzzle(pos, bl, depth=3, secs=2.0):
    """A puzzle dict when the blunder bl in pos leaves exactly one strong punishment, else None."""
    after = pos.play(bl)
    if rules.status(after):
        return None

    def good(r):
        return len(r) >= 2 and r[0][0] >= PUZZLE_MIN and r[1][0] <= r[0][0] - PUZZLE_GAP and r[1][0] < 150
    quick = ranked(after, 1, secs)                        # depth 1 sees captures, not mates: only for "lv"
    deep = ranked(after, depth, secs)
    if not good(deep):
        return None
    best = deep[0][1]
    lv = 1 if good(quick) and quick[0][1] == best else 2
    return {"fen": pos.fen(), "bl": rules.to_uci(bl), "ans": rules.to_uci(best), "lv": lv, "src": ""}


def build(n, seed=1, out=None):
    """Make n puzzles from Codex playing itself and blundering on purpose; writes puzzles.json."""
    from .engine import analyse, best_move
    rng, got, seen = random.Random(seed), [], set()
    t0 = time.time()
    while len(got) < n:
        pos = rules.Position.start()
        for _ in range(rng.randint(4, 44)):
            m = best_move(pos, "easy", rng)
            if m is None:
                break
            pos = pos.play(m)
        if rules.status(pos) or pos.key() in seen:
            continue
        seen.add(pos.key())
        sc, _ = analyse(pos, 0.4, 3)
        if abs(sc) > 150:
            continue
        legal = pos.legal()
        for bl in rng.sample(legal, min(3, len(legal))):
            pz = check_puzzle(pos, bl)
            if pz:
                got.append(pz)
                print(f"{len(got)}/{n}  lv{pz['lv']}  {time.time() - t0:.0f}s", flush=True)
                break
    got.sort(key=lambda p: p["lv"])
    path = out or os.path.join(os.path.dirname(__file__), "puzzles.json")
    with open(path, "w", encoding="utf-8") as f:
        f.write("[\n" + ",\n".join(json.dumps(p, separators=(",", ":")) for p in got) + "\n]\n")
    return got


def _valid(p):
    try:
        pos = rules.Position.from_fen(p["fen"])
        bl = rules.match_move(pos, rules.from_uci(p["bl"]))
        return bool(bl and rules.match_move(pos.play(bl), rules.from_uci(p["ans"])))
    except Exception:
        return False


def puzzles():
    """The bundled puzzles (easiest first); [] if the file is missing."""
    try:
        with open(resource("chess", "puzzles.json"), encoding="utf-8") as f:
            return [p for p in json.load(f) if isinstance(p, dict) and _valid(p)]
    except Exception as e:
        log(f"chess storm puzzles: {e!r}")
        return []


def mine():
    try:
        with open(MINE_FILE, encoding="utf-8") as f:
            return [p for p in json.load(f) if isinstance(p, dict) and _valid(p)]
    except Exception:
        return []


def harvest(review, who=""):
    """Starts a thread that keeps the review's clear blunders (checked with check_puzzle) in MINE_FILE."""
    def work():
        try:
            new = []
            for e in review.moves:
                if e["cls"] in ("blunder", "mistake"):
                    pos = review.positions[e["ply"]]
                    bl = rules.match_move(pos, rules.from_uci(e["uci"]))
                    pz = check_puzzle(pos, bl) if bl else None
                    if pz:
                        pz["src"] = who[:16]
                        new.append(pz)
            if new:
                old = mine()
                keys = {(p["fen"], p["bl"]) for p in old}
                old += [p for p in new if (p["fen"], p["bl"]) not in keys]
                os.makedirs(APP_DIR, exist_ok=True)
                with open(MINE_FILE, "w", encoding="utf-8") as f:
                    json.dump(old[-MINE_MAX:], f)
        except Exception as e:
            log(f"chess storm harvest: {e!r}")
    t = threading.Thread(target=work, daemon=True, name="chess-harvest")
    t.start()
    return t


def answer_ok(pz, uci):
    """Is uci the answer (any spelling of it), or any move that mates?"""
    try:
        pos = rules.Position.from_fen(pz["fen"])
        pos = pos.play(rules.match_move(pos, rules.from_uci(pz["bl"])))
        m = rules.match_move(pos, rules.from_uci(uci)) if rules.from_uci(uci) else None
        if m is None:
            return False
        ans = rules.match_move(pos, rules.from_uci(pz["ans"]))
        if m == ans or (m[:2] == ans[:2] and m[2] in ("", "q") and ans[2] in ("", "q")):
            return True
        st = rules.status(pos.play(m))
        return bool(st and st[1] == "checkmate")
    except Exception:
        return False


# ---------------------------------------------------------------- server

class StormServer(GameServer):
    def __init__(self, room, players, opts):
        super().__init__(room, players, opts)
        self.rng = random.Random((opts or {}).get("seed"))
        self.dur = float((opts or {}).get("_storm_dur") or DUR)       # tests use a short run
        self.t, self.phase, self.phase_end = 0.0, "intro", INTRO
        self.seq = []
        self.st = {}                 # pid -> {"i", "ok", "miss", "streak", "best", "end"}
        self.offered = []            # puzzles from players' PCs (their own blunders)
        self.gone = set()
        self.sc_next = 0.0
        self.ended = False

    def init_msg(self):
        return {"t": "g.init", "phase": self.phase, "left": max(0.0, self.phase_end - self.t), "dur": self.dur,
                "seq": self.seq if self.phase != "intro" else None, "sc": self.scores()}

    def scores(self):
        return [[pid, s["ok"], s["i"], round(self.left(pid), 1), s["streak"]] for pid, s in self.st.items()]

    def left(self, pid):
        s = self.st.get(pid)
        if not s or self.phase == "intro":
            return self.dur
        if s["i"] >= len(self.seq):
            return 0.0
        return max(0.0, s["end"] - MISS_COST * s["miss"] - self.t)

    def message(self, pid, msg):
        t = msg.get("t", "")
        if t == "g.hi":
            for p in (msg.get("pz") or [])[:SEND_MAX]:
                if isinstance(p, dict) and isinstance(p.get("fen"), str) and _valid(p):
                    self.offered.append({k: p.get(k) for k in ("fen", "bl", "ans", "lv", "src")})
            self.room.send(pid, self.init_msg())
        elif t == "g.sv" and self.phase == "play" and pid in self.st:
            s = self.st[pid]
            if msg.get("i") != s["i"] or self.left(pid) <= 0:
                return
            pz = self.seq[s["i"]]
            ok = answer_ok(pz, str(msg.get("m", "")))
            s["i"] += 1
            if ok:
                s["ok"] += 1
                s["streak"] += 1
                s["best"] = max(s["best"], s["streak"])
            else:
                s["miss"] += 1
                s["streak"] = 0
            self.room.send(pid, {"t": "g.sr", "i": msg["i"], "ok": ok, "ans": pz["ans"]})

    def join(self, player):
        self.players[player["pid"]] = player
        self.room.broadcast({"t": "g.pj", "pid": player["pid"], "name": player.get("name"),
                             "outfit": player.get("outfit")})

    def leave(self, pid):
        self.gone.add(pid)

    def start(self):
        """The run: bundled puzzles easiest first (shuffled within a level), players' own mixed in from the 4th."""
        base = puzzles()
        lv = {}
        for p in base:
            lv.setdefault(p.get("lv", 1), []).append(p)
        seq = []
        for k in sorted(lv):
            self.rng.shuffle(lv[k])
            seq += lv[k]
        seen, own = {(p["fen"], p["bl"]) for p in seq}, []
        for p in self.offered:
            if (p["fen"], p["bl"]) not in seen:
                seen.add((p["fen"], p["bl"]))
                own.append(p)
        self.rng.shuffle(own)
        for j, p in enumerate(own[:30]):
            seq.insert(min(len(seq), 3 + j * 3), p)
        self.seq = seq[:150]
        self.phase = "play"
        for pid in self.players:
            self.st[pid] = {"i": 0, "ok": 0, "miss": 0, "streak": 0, "best": 0, "end": self.t + self.dur}
        self.room.broadcast({"t": "g.go", "seq": self.seq, "dur": self.dur})

    def tick(self, dt):
        self.t += dt
        if self.phase == "intro":
            if self.t >= self.phase_end:
                self.start()
            return
        if self.t >= self.sc_next:
            self.sc_next = self.t + SCORE_EVERY
            self.room.broadcast({"t": "g.sc", "s": self.scores()})
        if self.phase == "play":
            here = [p for p in self.st if p not in self.gone]
            if all(self.left(p) <= 0 for p in here):
                self.phase, self.phase_end = "over", self.t + OUTRO
                self.room.broadcast({"t": "g.over", "s": self.scores()})
        elif self.phase == "over" and self.t >= self.phase_end and not self.ended:
            self.ended = True
            self.room.end(self.results())

    def results(self):
        rows = []
        for pid, s in self.st.items():
            p = self.players.get(pid) or {}
            rows.append({"pid": pid, "name": p.get("name", f"P{pid}") + (" (left)" if pid in self.gone else ""),
                         "values": [s["ok"], s["miss"], s["best"]], "points": 0 if pid in self.gone else s["ok"],
                         "winner": False, "_k": (s["ok"], -s["miss"])})
        rows.sort(key=lambda r: r.pop("_k"), reverse=True)
        if rows and rows[0]["points"] > 0:
            top = rows[0]["points"]
            for r in rows:
                r["winner"] = r["points"] == top
        wins = [r["name"] for r in rows if r["winner"]]
        winner = (f"{' & '.join(wins)} solved {rows[0]['values'][0]}!" if wins else "Nobody solved one. Again?")
        return {"title": "Blunder Storm", "winner": winner, "columns": ["Solved", "Missed", "Best streak"],
                "rows": rows}


# ---------------------------------------------------------------- client

BOARD_X, BOARD_Y, SQ = 40, 40, 80          # the same board spot as a normal game (paint.py)
PANEL_X = BOARD_X + SQ * 8 + 24
SLIDE = 0.16
SHOW_BLUNDER = 0.45          # s before the blunder plays
SHOW_ANSWER = 1.1            # s the answer stays up after a miss
SHOW_OK = 0.35
PUZZLE_SLIDE = 0.28          # s a new puzzle slides in
COUNT_UP = 1.2               # s the final score counts up


class StormClient(GameClient):
    def __init__(self, ctx):
        super().__init__(ctx)
        self.audio, self.me = ctx.audio, ctx.me
        self.players = {int(k): dict(v) for k, v in (ctx.players or {}).items()}
        self.view = art.View(BOARD_X, BOARD_Y, SQ)
        from games.common import load_cfg
        cfg = (load_cfg() or {}).get("chess") or {}
        self.look = {"board": cfg.get("board") if cfg.get("board") in art.THEMES and "ui" in cfg else "orange",
                     "pieces": cfg.get("pieces") if cfg.get("pieces") in art.PIECE_SETS else "clawd"}
        ui = cfg.get("ui") if isinstance(cfg.get("ui"), dict) else {}
        art.set_ui(ui.get("mode", "dark"), ui.get("accent", "orange"))
        self.now, self.phase, self.phase_end, self.dur = 0.0, "intro", INTRO, DUR
        self.seq, self.i = [], 0
        self.pos = rules.Position.start()
        self.stage = "wait"          # wait (before the blunder) / solve / shown (after an answer)
        self.stage_at = 0.0
        self.anim = None             # {"p", "fr", "to", "t0", "cap"}
        self.last = None             # (from, to) highlighted
        self.answer = None           # (from, to) arrow after a miss
        self.flash = None            # (colour, t0)
        self.sel = self.drag = None
        self.dots = []               # True / False per answer
        self.sc = {}                 # pid -> [solved, index, left, streak]
        self.my_left = DUR
        self.left_at = 0.0
        self.pending = None          # an answer sent, waiting for g.sr
        vol = cfg.get("vol") if isinstance(cfg.get("vol"), dict) else {}
        self.vol = {g: float(vol.get(g, 1.0)) if isinstance(vol.get(g, 1.0), (int, float)) else 1.0
                    for g in ("pieces", "clawd", "fx")}
        self.muted = bool(cfg.get("mute"))
        from games.common import my_outfit
        self.buddy = Buddy(my_outfit(), (BOARD_X + 22, 715), seed=self.me, size=3)     # in his corner under the board
        self.fx = FX(seed=self.me)
        self.streak = 0
        self.slide_t0 = -9.0
        self.count_t0 = None
        self.counted = 0
        self.beat = None
        art.warm(SQ, self.look["pieces"])
        art.add_sounds(self.audio)
        self.send({"t": "g.hi", "pz": mine()[-SEND_MAX:]})

    def sfx(self, name, volume=1.0):
        if self.muted:
            return
        group = "pieces" if name in ("chess_move", "chess_capture", "chess_illegal", "chess_land", "chess_drop") else \
            ("clawd" if name in ("chess_squeak", "chess_snore", "chess_flip", "chess_pop") else "fx")
        try:
            self.audio.play(name, volume=volume * self.vol.get(group, 1.0))
        except Exception:
            pass

    def send(self, msg):
        try:
            self.ctx.send(msg)
        except Exception:
            pass

    # ------------------------------------------------------------ messages
    def message(self, msg):
        t = msg.get("t", "")
        if t == "g.init":
            self.phase, self.phase_end, self.dur = msg.get("phase", "intro"), self.now + msg.get("left", 0), \
                msg.get("dur", DUR)
            if msg.get("seq"):
                self.go(msg["seq"])
            self.take_scores(msg.get("sc"))
        elif t == "g.go":
            self.dur = msg.get("dur", DUR)
            self.go(msg.get("seq") or [])
        elif t == "g.sr":
            self.pending = None
        elif t == "g.sc":
            self.take_scores(msg.get("s"))
        elif t == "g.over":
            self.phase = "over"
            self.take_scores(msg.get("s"))
            self.sfx("chess_gong")
            top = max((r[0] for r in self.sc.values()), default=0)
            if top and (self.sc.get(self.me) or [0])[0] == top:
                import pygame
                self.fx.confetti(pygame.Rect(BOARD_X, BOARD_Y, SQ * 8, SQ * 8), 40)
                self.buddy.do("cheer", 1.6)
        elif t == "g.pj":
            self.players[msg["pid"]] = {"name": msg.get("name"), "outfit": msg.get("outfit")}

    def take_scores(self, rows):
        for r in rows or []:
            if len(r) >= 5:
                self.sc[r[0]] = r[1:]
                if r[0] == self.me:
                    self.my_left, self.left_at = r[3], self.now

    def go(self, seq):
        self.seq, self.phase, self.i = seq, "play", 0
        self.my_left, self.left_at = self.dur, self.now
        self.sfx("chess_gong")
        self.load(0)

    def load(self, i):
        self.i = i
        self.sel = self.drag = self.answer = self.anim = self.last = None
        if i >= len(self.seq):
            self.stage = "done"
            return
        self.pos = rules.Position.from_fen(self.seq[i]["fen"])
        self.view.flip = self.pos.turn == "w"            # the solver is the side NOT making the blunder
        self.stage, self.stage_at = "wait", self.now
        self.slide_t0 = self.now
        if i:
            self.sfx("chess_whoosh")

    def left(self):
        if self.phase != "play":
            return self.my_left if self.phase == "over" else self.dur
        return max(0.0, self.my_left - (self.now - self.left_at))

    # ------------------------------------------------------------ play
    def play_move(self, mv, sound=True):
        before = self.pos
        cap = before.b[mv[1]] if before.b[mv[1]] != "." and not rules.castle_squares(before, mv) else None
        self.anim = {"p": before.b[mv[0]], "fr": mv[0], "to": mv[1], "t0": self.now, "cap": cap}
        cs = rules.castle_squares(before, mv)
        if cs:
            self.anim.update(fr=cs[0], to=cs[1], cap=None)
        self.pos = before.play(mv)
        self.last = (self.anim["fr"], self.anim["to"])
        if sound:
            self.sfx("chess_capture" if cap else "chess_move", volume=0.8)

    def answer_with(self, mv):
        pz = self.seq[self.i]
        uci = rules.to_uci(mv)
        ok = answer_ok(pz, uci)
        self.send({"t": "g.sv", "i": self.i, "m": uci})
        self.pending = self.i
        self.dots.append(ok)
        self.sel = None
        if ok:
            self.play_move(mv)
            self.flash = (art.GOOD, self.now)
            self.streak += 1
            self.sfx(f"chess_note{min(7, self.streak - 1)}", 0.8)
            self.fx.ring(self.view.center(mv[1]), art.GOOD, 0.45, 50)
            self.fx.float_text("+1", (PANEL_X + 70, 110), art.ACCENT, 26)
            if self.streak % 5 == 0:
                self.buddy.do("cheer", 0.8)
                self.fx.sparkle(self.view.center(mv[1]), art.GOLD, 12)
                self.sfx("chess_sparkle")
            else:
                self.buddy.do("cheer", 0.6)
        else:
            self.flash = (art.BAD, self.now)
            self.streak = 0
            self.buddy.do("wince", 0.9)
            self.fx.float_text(f"-{int(MISS_COST)}s", (PANEL_X + 400, 110), art.BAD, 22)
            self.my_left = max(0.0, self.left() - MISS_COST)
            self.left_at = self.now
            self.sfx("chess_illegal")
            before = rules.Position.from_fen(pz["fen"])
            after = before.play(rules.match_move(before, rules.from_uci(pz["bl"])))
            a = rules.match_move(after, rules.from_uci(pz["ans"]))
            self.answer = (a[0], a[1]) if a else None
        self.stage, self.stage_at = "shown", self.now

    def can_input(self):
        return self.phase == "play" and self.stage == "solve" and self.left() > 0

    def targets(self, sq):
        out = set()
        for m in self.pos.legal():
            if m[0] == sq:
                out.add(m[1])
                cs = rules.castle_squares(self.pos, m)
                if cs:
                    out.add(cs[1])
        return out

    def try_move(self, fr, to):
        mv = rules.match_move(self.pos, (fr, to, ""))
        if mv is None:
            opts = [m for m in self.pos.legal() if m[0] == fr and m[1] == to]
            mv = next((m for m in opts if m[2] == "q"), opts[0] if opts else None)
        if mv is None:
            self.sfx("chess_illegal", volume=0.5)
            self.sel = None
            return
        self.answer_with(mv)

    def event(self, ev):
        import pygame
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            sq = self.view.pick(*ev.pos)
            if sq is None or not self.can_input():
                return False
            p = self.pos.b[sq]
            if self.sel is not None and sq in self.targets(self.sel) and not (p != "." and
                                                                            rules.side_of(p) == self.pos.turn):
                self.try_move(self.sel, sq)
            elif p != "." and rules.side_of(p) == self.pos.turn:
                self.sel = sq
                self.drag = {"sq": sq, "pos": ev.pos, "moved": False}
            elif self.sel is not None and sq in self.targets(self.sel):
                self.try_move(self.sel, sq)
            else:
                self.sel = None
            return True
        if ev.type == pygame.MOUSEMOTION and self.drag:
            self.drag["pos"], self.drag["moved"] = ev.pos, True
            return True
        if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1 and self.drag:
            d, self.drag = self.drag, None
            to = self.view.pick(*ev.pos)
            if d["moved"] and to is not None and to != d["sq"] and to in self.targets(d["sq"]) and self.can_input():
                self.try_move(d["sq"], to)
            return True
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 3:
            self.sel = self.drag = None
            return True
        return False

    def update(self, dt):
        import pygame
        self.now += dt
        self.fx.update(dt)
        self.buddy.update(dt, pygame.mouse.get_pos(), "idle")
        for ev in self.buddy.take_events():
            if ev[0] == "sfx":
                self.sfx(ev[1], 0.8)
            elif ev[0] == "zzz":
                self.fx.zzz(ev[1])
        if self.phase == "play" and 0 < self.left() < 10:
            beat = int(self.left())
            if beat != self.beat:
                self.beat = beat
                self.sfx("chess_heart" if beat < 5 else "chess_tick")
        if (self.stage == "done" or self.phase == "over") and self.count_t0 is None:
            self.count_t0 = self.now
        if self.count_t0 is not None:
            mine_sc = sum(1 for d in self.dots if d)
            n = min(mine_sc, int(mine_sc * min(1.0, (self.now - self.count_t0) / COUNT_UP)))
            if n > self.counted:
                self.counted = n
                self.sfx("chess_count")
        if self.anim and self.now - self.anim["t0"] > SLIDE:
            self.anim = None
        if self.phase != "play":
            return
        if self.stage == "wait" and self.now - self.stage_at >= SHOW_BLUNDER and self.i < len(self.seq):
            pz = self.seq[self.i]
            self.play_move(rules.match_move(self.pos, rules.from_uci(pz["bl"])))
            self.stage, self.stage_at = "solve", self.now
        elif self.stage == "shown":
            hold = SHOW_OK if self.dots and self.dots[-1] else SHOW_ANSWER
            if self.now - self.stage_at >= hold:
                self.load(self.i + 1)
        if self.left() <= 0 and self.stage in ("solve", "wait"):
            self.stage = "done"

    # ------------------------------------------------------------ drawing
    def draw(self, surf):
        import pygame
        from games import avatar
        surf.fill(art.BG)
        style = self.look["pieces"]
        k = out_cubic((self.now - self.slide_t0) / PUZZLE_SLIDE)
        off = int((1 - k) * 140)                             # a new puzzle slides in from the right
        v = art.View(BOARD_X + off, BOARD_Y, SQ, self.view.flip)
        frame = pygame.Rect(BOARD_X, BOARD_Y, SQ * 8, SQ * 8)
        clip = surf.get_clip()
        surf.set_clip(frame.inflate(12, 12).clip(clip))
        if off:
            pygame.draw.rect(surf, art.PANEL, frame)
        surf.blit(art.board(v, self.look["board"]), (v.x, v.y))
        pygame.draw.rect(surf, art.PANEL_LINE, frame.inflate(2, 2), 1)
        if self.flash and self.now - self.flash[1] < 0.5:
            a = int(110 * (1 - (self.now - self.flash[1]) / 0.5))
            pygame.draw.rect(surf, self.flash[0], v.frame().inflate(10, 10), 5, border_radius=4)
            art.square_fill(surf, v, self.last[1] if self.last else 0, (*self.flash[0], a))
        if self.last:
            for sq in self.last:
                art.square_fill(surf, v, sq, (*art.HILITE, 110))
        if self.sel is not None:
            art.square_fill(surf, v, self.sel, (*art.HILITE, 150))
            for sq in self.targets(self.sel):
                (art.ring if self.pos.b[sq] != "." else art.dot)(surf, v, sq)
        for sq in range(64):
            p = self.pos.b[sq]
            if p == "." or (self.anim and sq == self.anim["to"]) or (self.drag and self.drag["moved"]
                                                                       and sq == self.drag["sq"]):
                continue
            surf.blit(art.piece_img(p, SQ, style), v.rect(sq))
        if self.anim:
            k = min(1.0, (self.now - self.anim["t0"]) / SLIDE)
            e = 1 - (1 - k) ** 3
            (x0, y0), (x1, y1) = v.center(self.anim["fr"]), v.center(self.anim["to"])
            p = self.pos.b[self.anim["to"]]
            if p != ".":
                surf.blit(art.piece_img(p, SQ, style), (x0 + (x1 - x0) * e - SQ / 2, y0 + (y1 - y0) * e - SQ / 2))
        if self.drag and self.drag["moved"]:
            mx, my = self.drag["pos"]
            big = int(SQ * 1.12)
            surf.blit(art.piece_img(self.pos.b[self.drag["sq"]], big, style), (mx - big / 2, my - big / 2))
        if self.answer:
            art.arrow(surf, v.center(self.answer[0]), v.center(self.answer[1]), art.ARROWS["g"], 16, 200)
        surf.set_clip(clip)
        # top line: whose move
        if self.phase == "play" and self.stage in ("solve", "shown", "wait") and self.i < len(self.seq):
            side = "White" if self.view.flip is False else "Black"
            msg = {"wait": "Watch the blunder...", "solve": f"{side} to play: punish it!",
                   "shown": "Solved!" if self.dots and self.dots[-1] else "The answer"}[self.stage]
            hud.rich(surf, msg, (BOARD_X + 64, 700), 15, art.TEXT, False, "midleft")
            src = self.seq[self.i].get("src")
            if src:
                hud.rich(surf, f"from {src}'s game", (BOARD_X + SQ * 8, 28), 13, art.MUTED, anchor="bottomright")
        # right panel
        x, w = PANEL_X, 1280 - PANEL_X - 24
        art.card(surf, pygame.Rect(x, BOARD_Y, w, SQ * 8))
        hud.rich(surf, "Blunder Storm", (x + 20, 56), 20, art.TEXT, True)
        hud.rich(surf, "Find the move that punishes each blunder", (x + 220, 62), 13, art.MUTED)
        left = self.left()
        hud.clock(surf, hud.clock_text(left), (x + w - 20, 116), 40, art.BAD if left < 20 else art.TEXT)
        hud.rich(surf, "time", (x + w - 20, 140), 13, art.MUTED, anchor="topright")
        mine_sc = sum(1 for d in self.dots if d)
        hud.rich(surf, str(mine_sc), (x + 20, 92), 40, art.ACCENT, True)
        hud.rich(surf, "solved", (x + 22, 140), 13, art.MUTED)
        streak = 0
        for d in reversed(self.dots):
            if not d:
                break
            streak += 1
        if streak >= 3:
            hud.rich(surf, f"{streak} in a row", (x + 120, 106), 15, art.GOLD, True)
        for j, d in enumerate(self.dots[-24:]):                  # the last answers as little squares
            pop = 1 - min(1.0, (self.now - self.stage_at) / 0.25) if j == len(self.dots[-24:]) - 1 else 0
            pygame.draw.rect(surf, art.GOOD if d else art.BAD,
                             pygame.Rect(x + 20 + j * 21, 172, 16, 16).inflate(int(6 * pop), int(6 * pop)), border_radius=3)
        meter = pygame.Rect(x + 20, 200, 220, 8)                 # the streak meter fills up to 10 in a row
        pygame.draw.rect(surf, art.PANEL_HI, meter, border_radius=4)
        if self.streak:
            fill = meter.copy()
            fill.w = int(meter.w * min(10, self.streak) / 10)
            hot = min(1.0, self.streak / 10)
            pygame.draw.rect(surf, art.mix(art.GOLD, art.ACCENT, hot), fill, border_radius=4)
        hud.rich(surf, "streak", (meter.right + 10, meter.centery), 12, art.MUTED, False, "midleft")
        pygame.draw.line(surf, art.PANEL_LINE, (x + 20, 222), (x + w - 20, 222))
        hud.rich(surf, "Room", (x + 20, 234), 14, art.MUTED)
        rows = sorted(self.players, key=lambda p: (-(self.sc.get(p) or [0])[0], p))
        for j, pid in enumerate(rows[:10]):
            y = 262 + j * 44
            r = self.sc.get(pid) or [0, 0, self.dur, 0]
            p = self.players.get(pid) or {}
            if pid == self.me:
                pygame.draw.rect(surf, art.PANEL_HI, (x + 10, y - 4, w - 20, 40), border_radius=4)
            img, (ax, ay) = avatar.frame(p.get("outfit") or {}, "idle", S=2)
            surf.blit(img, (x + 34 - ax, y + 30 - ay))
            hud.rich(surf, hud.fit(p.get("name", f"P{pid}"), 15, w - 190), (x + 62, y + 8), 15, art.TEXT)
            hud.rich(surf, hud.clock_text(r[2]), (x + w - 80, y + 10), 13, art.MUTED, anchor="topright")
            hud.rich(surf, str(r[0]), (x + w - 24, y + 4), 20, art.ACCENT if j == 0 else art.TEXT, True,
                     anchor="topright")
        self.buddy.draw(surf)
        self.fx.draw(surf)
        # overlays
        if self.phase == "intro":
            art.shade(surf)
            art.card(surf, pygame.Rect(340, 200, 600, 270))
            hud.rich(surf, "Blunder Storm", (640, 250), 36, art.TEXT, True, anchor="center")
            for j, line in enumerate(["Your opponent just blundered: find the move that punishes it.",
                                      f"{int(self.dur // 60)} minutes. Solved +1, a miss costs {int(MISS_COST)} s.",
                                      "Most solved wins."]):
                hud.rich(surf, line, (640, 310 + j * 28), 17, art.MUTED, anchor="center")
            hud.rich(surf, str(max(1, int(self.phase_end - self.now + 0.999))), (640, 430), 48, art.ACCENT, True,
                     anchor="center")
        elif self.stage == "done" or self.phase == "over":
            art.shade(surf, (*art.SHADE, 120))
            r = pygame.Rect(0, 0, 420, 190)
            r.center = frame.center
            kk = (self.now - self.count_t0) / 0.3 if self.count_t0 is not None else 1
            r.y += int((1 - out_cubic(min(1.0, kk))) * 16)
            art.card(surf, r)
            title = "Time!" if self.left() <= 0 else "That's every puzzle!"
            hud.rich(surf, title, (r.centerx, r.y + 36), 28, art.TEXT, True, anchor="center")
            hud.rich(surf, str(self.counted), (r.centerx, r.y + 88), 48, art.ACCENT, True, anchor="center")
            hud.rich(surf, "solved", (r.centerx, r.y + 120), 13, art.MUTED, anchor="center")
            hud.rich(surf, "Waiting for the others..." if self.phase != "over" else "Results coming up",
                     (r.centerx, r.y + 158), 14, art.MUTED, anchor="center")

    def close(self):
        try:
            self.audio.stop_all()
        except Exception:
            pass


if __name__ == "__main__" and sys.argv[1:2] == ["build"]:
    build(int(sys.argv[2]) if len(sys.argv) > 2 else 300, int(sys.argv[3]) if len(sys.argv) > 3 else 1)
