"""server.py - the host-side referee for Clawd Chess (runs in the room thread, 60 ticks/s, never draws, never waits).

Authoritative for: pairing, every move (checked with rules.py), clocks, team votes, draws, resigning, results
and rating changes. Codex (the bot) thinks in a daemon thread (engine.Think) and the tick only polls it.

Messages (client -> server):
    g.hi    rt={"uid", "ratings"}           please send me everything (sent once by every Client)
    g.mv    b=table id, m="e2e4"            a move (team mode: my vote for my team's move)
    g.draw  b                               offer a draw, or accept the one on the table
    g.nodraw b                              decline the offer
    g.resign b                              resign (team mode: a vote; everyone on the team must agree)
    g.chat  x="text with emoji"             tables: everyone reads it; teams: only my team (and spectators: spectators)
    g.emote e=0..3                          a quick bubble over my crab
    g.rematch b                             after a finished game (tables mode): again, colours swapped. When
                                            both sides asked (Codex always agrees) the table starts over
    g.done                                  I'm finished reviewing: back to the lobby (when everyone is, or after
                                            POST_MAX, the room shows the results)
Server -> clients: g.init, g.go (play starts), g.b (a move was played), g.clk (clocks), g.votes, g.offer, g.rv
    (resign votes), g.end (a table finished), g.rate (my new rating), g.dash (the room's ratings dashboard),
    g.chat, g.emote, g.err, g.sync (a whole table, after an illegal move), g.pj (someone joined to watch), g.over,
    g.rm {id, sides} (who asked for a rematch), g.new {tb, me} (a table started over: the rematch).
Every table state carries "start" (its start FEN: Chess960 tables differ) and "n" (game number at that table).
Moves are matched with rules.match_move, so a castle may come as e1g1 or king-onto-rook (e1h1).
"""
import random

from games.base import GameServer

from . import ratings, rules
from .engine import BOT_NAMES, Think, best_move, evaluate
from .rules import Position

INTRO = 3.0
POST_MAX = 300.0            # s after the last game ends: time to review and chat before everyone's sent back
CLOCK_EVERY = 0.5
INC = {3: 2, 5: 3, 10: 5, 0: 0}
BOT_DELAY = (0.7, 1.8)        # s: Codex never moves instantly (feels like thinking)
EMOTES = ["nice", "haha", "wow", "oops", "grr", "dizzy"]   # Clawd-face reactions (hud.FACES), by index
FIRST_MOVE = 40.0            # s each side gets for its first move before the game is aborted


def norm_opts(opts):
    o = opts or {}
    mode = o.get("mode") if o.get("mode") in ("tables", "teams") else "tables"
    try:
        clock = int(o.get("clock", 5))
    except (TypeError, ValueError):
        clock = 5
    clock = clock if clock in INC else 5
    try:
        vote = int(o.get("vote", 20))
    except (TypeError, ValueError):
        vote = 20
    vote = vote if vote in (10, 20, 40) else 20
    skill = o.get("skill") if o.get("skill") in BOT_NAMES else "normal"
    variant = o.get("variant") if o.get("variant") in ("standard", "chess960") else "standard"
    return {"mode": mode, "clock": clock, "inc": INC[clock], "vote": vote, "skill": skill, "variant": variant}


def score_of(result, side):
    """1 / 0.5 / 0 for `side` ("w"/"b") in a finished game."""
    if result == "1/2-1/2":
        return 0.5
    return 1.0 if (result == "1-0") == (side == "w") else 0.0


class Table:
    def __init__(self, tid, white, black, bot, o, now, start=rules.START):
        self.id = tid
        self.n = 1                                           # game number at this table (rematches count up)
        self.history = []                                    # earlier games here: {"res", "w": [pids], "b": [pids]}
        self.rm = set()                                      # sides asking for a rematch
        self.setup(white, black, bot, o, now, start)

    def setup(self, white, black, bot, o, now, start):
        self.side = {"w": list(white), "b": list(black)}     # human pids (team mode: several)
        self.bot = bot                                       # "", "w" or "b": the side Codex plays
        self.start = start
        self.pos = Position.from_fen(start)
        self.ucis, self.sans = [], []
        self.keys = [self.pos.key()]
        self.legal = self.pos.legal()
        self.clock = [o["clock"] * 60.0, o["clock"] * 60.0] if o["clock"] else None
        self.inc = o["inc"]
        self.result = self.why = None
        self.offer = None                 # side that offered a draw
        self.votes = {}                   # pid -> uci (team mode, the side to move); insertion order = time
        self.vote_end = now
        self.picked = {}                  # pid -> how many of their votes were played
        self.resign_votes = set()
        self.job = None
        self.bot_ready = now
        self.rated = None                 # rating category when the game counts, else None
        self.bot_name = BOT_NAMES[o["skill"]] if bot else ""
        self.turn_start = now
        self.changes = {}                 # pid -> (rating before the first game here, rating now) once rated
        self.was_rated = None             # the category, kept when a game is aborted (a rematch can be rated)

    def turn(self):
        return self.pos.turn

    def state(self, gone=()):
        return {"id": self.id, "n": self.n, "start": self.start, "rm": sorted(self.rm),
                "w": self.side["w"], "b": self.side["b"], "bot": self.bot, "bn": self.bot_name, "mv": list(self.ucis),
                "fen": self.pos.fen(), "clk": [round(c, 2) for c in self.clock] if self.clock else None,
                "res": self.result, "why": self.why, "offer": self.offer, "rated": self.rated,
                "gone": [p for p in self.side["w"] + self.side["b"] if p in gone]}


class Server(GameServer):
    def __init__(self, room, players, opts):
        super().__init__(room, players, opts)
        self.o = norm_opts(opts)
        self.rng = random.Random((opts or {}).get("seed"))
        self.sync_bots = bool((opts or {}).get("_sync_bots"))     # tests: think in the tick, no threads
        self.t = 0.0
        self.phase = "intro"
        self.phase_end = INTRO
        self.tables = []
        self.seat = {}               # pid -> (Table, side)
        self.spect = set()
        self.gone = set()
        self.rinfo = {}              # pid -> {"uid", "ratings"} as the player's PC sent them
        self.last_emote = {}
        self.clk_next = 0.0
        self.ended = False
        self.over = None
        self.done = set()
        self.deal()

    # ------------------------------------------------------------ set-up
    def deal(self):
        pids = list(self.players)
        self.rng.shuffle(pids)
        o = self.o
        if o["mode"] == "teams":
            w, b = pids[0::2], pids[1::2]
            bot = "" if b else "b"
            if not b and self.rng.random() < 0.5:           # alone: play either colour against Codex
                w, b, bot = [], w, "w"
            self.add_table(w, b, bot)
        else:
            while len(pids) >= 2:
                a, c = pids.pop(), pids.pop()
                self.add_table([a], [c], "")
            if pids:
                p = pids.pop()
                if self.rng.random() < 0.5:
                    self.add_table([p], [], "b")
                else:
                    self.add_table([], [p], "w")
        cat = ratings.category(o["clock"], o["inc"])
        for tb in self.tables:
            if o["mode"] == "tables" and not tb.bot and cat:
                tb.rated = cat

    def start_fen(self):
        return rules.random_960(self.rng) if self.o["variant"] == "chess960" else rules.START

    def add_table(self, w, b, bot):
        tb = Table(len(self.tables) + 1, w, b, bot, self.o, self.t, self.start_fen())
        self.tables.append(tb)
        for pid in w:
            self.seat[pid] = (tb, "w")
        for pid in b:
            self.seat[pid] = (tb, "b")
        return tb

    def table(self, tid):
        for tb in self.tables:
            if tb.id == tid:
                return tb
        return None

    def humans(self, tb, side):
        return [p for p in tb.side[side] if p not in self.gone]

    def name(self, pid):
        p = self.players.get(pid)
        return p.get("name", f"P{pid}") if p else f"P{pid}"

    def side_name(self, tb, side):
        if tb.bot == side:
            return BOT_NAMES.get(self.o["skill"], "Codex")
        names = [self.name(p) for p in tb.side[side]]
        if self.o["mode"] == "teams":
            return "White crabs" if side == "w" else "Black crabs"
        return names[0] if names else "?"

    # ------------------------------------------------------------ sending
    def send(self, pid, msg):
        if pid not in self.gone:
            self.room.send(pid, msg)

    def bcast(self, msg):
        self.room.broadcast(msg)

    def init_msg(self, pid):
        seat = self.seat.get(pid)
        return {"t": "g.init", "mode": self.o["mode"], "clock": self.o["clock"], "inc": self.o["inc"],
                "vote": self.o["vote"], "skill": self.o["skill"], "phase": self.phase,
                "left": max(0.0, self.phase_end - self.t),
                "me": {"tb": seat[0].id if seat else None, "side": seat[1] if seat else None},
                "tables": [tb.state(self.gone) for tb in self.tables],
                "players": {str(p): {"name": v.get("name"), "outfit": v.get("outfit")} for p, v in self.players.items()},
                "dash": self.dash_rows(), "variant": self.o["variant"]}

    def dash_rows(self):
        rows = []
        for pid, info in self.rinfo.items():
            if pid in self.gone:
                continue
            rows.append({"pid": pid, "uid": info.get("uid"), "name": self.name(pid),
                         "ratings": {c: {k: round(v, 1) if isinstance(v, float) else v for k, v in r.items()}
                                     for c, r in info.get("ratings", {}).items()}})
        return rows

    def push_dash(self):
        self.bcast({"t": "g.dash", "rows": self.dash_rows()})

    def team_of(self, pid):
        seat = self.seat.get(pid)
        return seat[1] if seat else None

    def send_votes(self, tb):
        side = tb.turn()
        v = [[p, u] for p, u in tb.votes.items()]
        left = round(max(0.0, tb.vote_end - self.t), 1)
        for pid in self.players:
            if pid in self.gone:
                continue
            seat = self.seat.get(pid)
            if seat and seat[0] is tb and seat[1] == side:
                self.send(pid, {"t": "g.votes", "id": tb.id, "v": v, "end": left})
            else:
                self.send(pid, {"t": "g.votes", "id": tb.id, "n": len(v), "end": left})

    # ------------------------------------------------------------ GameServer
    def join(self, player):
        pid = player["pid"]
        self.players[pid] = dict(player)
        self.spect.add(pid)
        self.gone.discard(pid)
        self.bcast({"t": "g.pj", "pid": pid, "name": player.get("name"), "outfit": player.get("outfit")})
        return True                       # watch now; play next round

    def leave(self, pid):
        self.gone.add(pid)
        self.spect.discard(pid)
        self.push_dash()
        seat = self.seat.get(pid)
        if seat and self.phase != "over":
            tb, side = seat
            tb.votes.pop(pid, None)
            tb.resign_votes.discard(pid)
            if tb.result is None and not self.humans(tb, side):
                foe = rules.other(side)
                if self.humans(tb, foe) or tb.bot == foe:
                    who = self.side_name(tb, side)
                    self.end_table(tb, "1-0" if side == "b" else "0-1", f"{who} left")
                else:
                    self.end_table(tb, "1/2-1/2", "everyone left")
        if all(p in self.gone for p in self.players) and not self.ended:
            self.ended = True
            self.room.end(self.results())
        elif self.phase == "over":
            self.maybe_close()               # the last one still reviewing may have been them

    def message(self, pid, msg):
        t = msg.get("t", "")
        fn = getattr(self, "on_" + t[2:], None) if t.startswith("g.") else None
        if fn:
            fn(pid, msg)

    # ------------------------------------------------------------ handlers
    def on_hi(self, pid, msg):
        rt = msg.get("rt") if isinstance(msg.get("rt"), dict) else {}
        uid = rt.get("uid") if isinstance(rt.get("uid"), str) else f"pid{pid}"
        rs = rt.get("ratings") if isinstance(rt.get("ratings"), dict) else {}
        self.rinfo[pid] = {"uid": uid[:40], "ratings": {c: ratings.clean(r) for c, r in rs.items() if c in ratings.CATS}}
        self.send(pid, self.init_msg(pid))
        self.push_dash()

    def my_table(self, pid, msg):
        seat = self.seat.get(pid)
        if not seat or self.phase != "play":
            return None, None
        tb, side = seat
        if tb.id != msg.get("b") or tb.result is not None:
            return None, None
        return tb, side

    def on_mv(self, pid, msg):
        tb, side = self.my_table(pid, msg)
        if not tb:
            return
        m = rules.from_uci(msg.get("m"))
        m = rules.match_move(tb.pos, m, tb.legal) if m else None
        if tb.turn() != side or m is None:
            self.send(pid, {"t": "g.err", "x": "That move isn't possible right now."})
            self.send(pid, {"t": "g.sync", "tb": tb.state(self.gone)})
            return
        if self.o["mode"] == "teams" and len(self.humans(tb, side)) > 1:
            tb.votes.pop(pid, None)                       # a changed vote goes to the back of the queue
            tb.votes[pid] = rules.to_uci(m)
            self.send_votes(tb)
            if set(tb.votes) >= set(self.humans(tb, side)):
                self.resolve_votes(tb)
            return
        tb.picked[pid] = tb.picked.get(pid, 0) + 1
        self.apply(tb, m, pid)

    def on_draw(self, pid, msg):
        tb, side = self.my_table(pid, msg)
        if not tb or len(tb.ucis) < 2:
            return
        foe = rules.other(side)
        if tb.offer == foe:
            return self.end_table(tb, "1/2-1/2", "agreement")
        if tb.offer is None:
            tb.offer = side
            self.bcast({"t": "g.offer", "id": tb.id, "side": side, "pid": pid})
            if tb.bot == foe:                              # Codex takes a draw only when it's worse
                pos = tb.pos
                ev = evaluate(pos) * (1 if pos.turn == foe else -1)
                if ev < -150:
                    self.end_table(tb, "1/2-1/2", "agreement")
                else:
                    tb.offer = None
                    self.bcast({"t": "g.offer", "id": tb.id, "side": None, "no": foe})

    def on_nodraw(self, pid, msg):
        tb, side = self.my_table(pid, msg)
        if tb and tb.offer and tb.offer != side:
            tb.offer = None
            self.bcast({"t": "g.offer", "id": tb.id, "side": None, "no": side})

    def on_resign(self, pid, msg):
        tb, side = self.my_table(pid, msg)
        if not tb:
            return
        team = self.humans(tb, side)
        tb.resign_votes.add(pid)
        if set(tb.resign_votes) >= set(team):
            who = self.side_name(tb, side)
            self.end_table(tb, "0-1" if side == "w" else "1-0", f"{who} resigned")
        else:
            for p in team:
                self.send(p, {"t": "g.rv", "id": tb.id, "n": len(tb.resign_votes), "of": len(team)})

    def on_rematch(self, pid, msg):
        seat = self.seat.get(pid)
        if not seat or self.o["mode"] != "tables" or pid in self.done:
            return
        tb, side = seat
        if tb.id != msg.get("b") or tb.result is None:
            return
        tb.rm.add(side)
        if tb.bot:
            tb.rm.add(tb.bot)                              # Codex is always up for another
        other = rules.other(side)
        if other not in tb.rm and not self.humans(tb, other):
            return self.send(pid, {"t": "g.err", "x": "Your opponent has left."})
        self.bcast({"t": "g.rm", "id": tb.id, "sides": sorted(tb.rm)})
        if tb.rm >= {"w", "b"}:
            self.restart(tb)

    def restart(self, tb):
        """The rematch: same table, colours swapped, same start position (fair in Chess960 too)."""
        tb.history.append({"res": tb.result, "w": list(tb.side["w"]), "b": list(tb.side["b"])})
        rated, changes = tb.rated or tb.was_rated, tb.changes
        tb.n += 1
        tb.rm = set()
        bot = {"w": "b", "b": "w"}.get(tb.bot, "")
        tb.setup(tb.side["b"], tb.side["w"], bot, self.o, self.t, tb.start)
        tb.rated, tb.changes = rated, changes
        for side in "wb":
            for p in tb.side[side]:
                self.seat[p] = (tb, side)
                self.done.discard(p)
        if self.phase == "over":
            self.phase, self.over = "play", None
        tb.bot_ready = self.t + self.rng.uniform(*BOT_DELAY)
        st = tb.state(self.gone)
        for p in self.players:
            seat = self.seat.get(p)
            self.send(p, {"t": "g.new", "tb": st, "me": {"tb": seat[0].id if seat else None,
                                                          "side": seat[1] if seat else None}})

    def on_chat(self, pid, msg):
        text = str(msg.get("x", "")).strip()[:200]
        if not text:
            return
        out = {"t": "g.chat", "pid": pid, "x": text}
        if self.o["mode"] == "teams" and pid in self.seat:
            out["team"] = self.team_of(pid)
            for p in self.players:
                if self.team_of(p) == out["team"]:
                    self.send(p, out)
        elif self.o["mode"] == "teams":
            out["team"] = "spect"
            for p in self.players:
                if p not in self.seat:
                    self.send(p, out)
        else:
            self.bcast(out)

    def on_done(self, pid, msg):
        if self.phase == "over":
            self.done.add(pid)
            self.bcast({"t": "g.done", "pid": pid})
            self.maybe_close()
        elif pid in self.spect or (pid in self.seat and self.seat[pid][0].result is not None):
            self.done.add(pid)                 # finished early: counts once everything is over

    def maybe_close(self):
        here = [p for p in self.players if p not in self.gone]
        if not self.ended and (self.t >= self.phase_end or all(p in self.done for p in here)):
            self.ended = True
            self.room.end(self.results())

    def on_emote(self, pid, msg):
        try:
            e = int(msg.get("e"))
        except (TypeError, ValueError):
            return
        if 0 <= e < len(EMOTES) and self.t - self.last_emote.get(pid, -9) > 1.0:
            self.last_emote[pid] = self.t
            self.bcast({"t": "g.emote", "pid": pid, "e": e})

    # ------------------------------------------------------------ the game
    def resolve_votes(self, tb):
        count = {}
        for u in tb.votes.values():
            count[u] = count.get(u, 0) + 1
        top = max(count.values())
        pick = next(u for u in tb.votes.values() if count[u] == top)      # ties: the earliest vote wins
        for p, u in tb.votes.items():
            if u == pick:
                tb.picked[p] = tb.picked.get(p, 0) + 1
        self.apply(tb, rules.from_uci(pick), None, votes=count[pick])

    def apply(self, tb, m, by, votes=None):
        pos = tb.pos
        side = pos.turn
        s = rules.san(pos, m, tb.legal)
        cap = pos.is_capture(m)
        if tb.clock and len(tb.ucis) >= 1:
            tb.clock[0 if side == "w" else 1] += tb.inc
        tb.pos = pos.play(m)
        tb.ucis.append(rules.to_uci(m))
        tb.sans.append(s)
        tb.keys.append(tb.pos.key())
        tb.legal = tb.pos.legal()
        tb.votes.clear()
        tb.resign_votes.clear()
        tb.job = None
        if tb.offer and tb.offer != side:                  # moving instead of answering declines the offer
            tb.offer = None
        tb.vote_end = self.t + self.o["vote"]
        tb.turn_start = self.t
        tb.bot_ready = self.t + self.rng.uniform(*BOT_DELAY)
        msg = {"t": "g.b", "id": tb.id, "m": rules.to_uci(m), "san": s, "ply": len(tb.ucis), "fen": tb.pos.fen(),
               "clk": [round(c, 2) for c in tb.clock] if tb.clock else None, "cap": cap, "by": by,
               "offer": tb.offer}
        if votes:
            msg["votes"] = votes
        self.bcast(msg)
        st = rules.status(tb.pos, tb.keys, tb.legal)
        if st:
            self.end_table(tb, *st)

    def bot_turn(self, tb):
        if tb.job is None:
            if self.sync_bots:
                class Done:
                    done = True
                Done.move = best_move(tb.pos, self.o["skill"], self.rng, tb.keys)
                tb.job = Done()
            else:
                tb.job = Think(tb.pos, self.o["skill"], tb.keys, self.rng.random()).start()
        if tb.job.done and self.t >= tb.bot_ready:
            m = tb.job.move
            tb.job = None
            if m not in tb.legal:
                m = self.rng.choice(tb.legal) if tb.legal else None
            if m:
                self.apply(tb, m, None)

    def end_table(self, tb, result, why):
        if tb.result is not None:
            return
        tb.result, tb.why = result, why
        tb.job = None
        tb.offer = None
        if tb.rated and len(tb.ucis) < 2 and why not in ("checkmate", "agreement"):
            tb.was_rated, tb.rated = tb.rated, None                                # aborted before both sides moved: doesn't count
            why = tb.why = why + " (aborted, unrated)"
        self.bcast({"t": "g.end", "id": tb.id, "res": result, "why": why})
        if tb.rated:
            self.rate(tb)
        if all(t.result is not None for t in self.tables) and self.phase != "over":
            self.finish()

    def rate(self, tb):
        cat = tb.rated
        w, b = (tb.side["w"] or [None])[0], (tb.side["b"] or [None])[0]
        if w is None or b is None:
            return
        rw = ratings.clean(self.rinfo.get(w, {}).get("ratings", {}).get(cat))
        rb = ratings.clean(self.rinfo.get(b, {}).get("ratings", {}).get(cat))
        for pid, side, mine, theirs in ((w, "w", rw, rb), (b, "b", rb, rw)):
            new = ratings.update(mine, theirs, score_of(tb.result, side))
            tb.changes[pid] = (tb.changes.get(pid, (mine,))[0], new)
            self.rinfo.setdefault(pid, {"uid": f"pid{pid}", "ratings": {}})["ratings"][cat] = new
            opp = b if side == "w" else w
            self.send(pid, {"t": "g.rate", "cat": cat, "old": mine, "new": new, "opp": self.name(opp),
                            "res": tb.result, "side": side})
        self.push_dash()

    def finish(self):
        self.phase = "over"
        self.phase_end = self.t + POST_MAX
        self.over = True
        self.bcast({"t": "g.over", "tables": [[tb.id, tb.result, tb.why] for tb in self.tables]})

    def tick(self, dt):
        self.t += dt
        if self.phase == "intro":
            if self.t >= self.phase_end:
                self.phase = "play"
                for tb in self.tables:
                    tb.vote_end = self.t + self.o["vote"]
                    tb.turn_start = self.t
                    tb.bot_ready = self.t + self.rng.uniform(*BOT_DELAY)
                self.bcast({"t": "g.go"})
            return
        if self.phase == "over":
            self.maybe_close()
            return
        for tb in self.tables:
            if tb.result is not None:
                continue
            side = tb.turn()
            if tb.clock and len(tb.ucis) >= 1:             # the clock starts with White's first move
                i = 0 if side == "w" else 1
                tb.clock[i] -= dt
                if tb.clock[i] <= 0:
                    tb.clock[i] = 0.0
                    foe = rules.other(side)
                    if rules.can_mate(tb.pos, foe):
                        self.end_table(tb, "1-0" if foe == "w" else "0-1", "time")
                    else:
                        self.end_table(tb, "1/2-1/2", "time v insufficient material")
                    continue
            if len(tb.ucis) < 2 and tb.bot != side and self.t - tb.turn_start > FIRST_MOVE:
                self.end_table(tb, "0-1" if side == "w" else "1-0", f"{self.side_name(tb, side)} didn't move")
                continue
            if tb.bot == side:
                self.bot_turn(tb)
            elif self.o["mode"] == "teams" and tb.votes:
                humans = self.humans(tb, side)
                if self.t >= tb.vote_end or set(tb.votes) >= set(humans):
                    self.resolve_votes(tb)
        if self.t >= self.clk_next:
            self.clk_next = self.t + CLOCK_EVERY
            clk = [[tb.id] + [round(c, 2) for c in tb.clock] for tb in self.tables if tb.clock and tb.result is None]
            if clk:
                self.bcast({"t": "g.clk", "c": clk})
            for tb in self.tables:
                if self.o["mode"] == "teams" and tb.result is None and tb.bot != tb.turn() \
                        and len(self.humans(tb, tb.turn())) > 1:
                    self.send_votes(tb)

    # ------------------------------------------------------------ results
    def results(self):
        rows = []
        teams = self.o["mode"] == "teams"
        tb0 = self.tables[0] if self.tables else None
        best_picker = None
        if teams and tb0 and tb0.result and tb0.result != "1/2-1/2":
            win_side = "w" if tb0.result == "1-0" else "b"
            cands = [(tb0.picked.get(p, 0), p) for p in tb0.side[win_side]]
            if cands and max(cands)[0] > 0:
                best_picker = max(cands)[1]
        for pid, (tb, side) in self.seat.items():
            res = tb.result
            sc = score_of(res, side) if res else 0.5
            outcome = "Won" if sc == 1 else ("Draw" if sc == 0.5 else "Lost")
            if res is None:
                outcome = "-"
            if tb.history:                                 # rematches: the match score over every game here
                games = tb.history + ([{"res": res, "w": tb.side["w"], "b": tb.side["b"]}] if res else [])
                tot = sum(score_of(g["res"], "w" if pid in g["w"] else "b") for g in games if g["res"])
                sc = 1 if tot * 2 > len(games) else (0.5 if tot * 2 == len(games) else 0)
                outcome = f"{tot:g} / {len(games)}"
            gone = pid in self.gone
            if teams:
                values = ["White" if side == "w" else "Black", outcome, tb.picked.get(pid, 0)]
                pts = (2 if sc == 1 else (1 if sc == 0.5 else 0)) + (1 if pid == best_picker else 0)
            else:
                ch = tb.changes.get(pid)
                if ch:
                    d = round(ch[1]["r"]) - round(ch[0]["r"])
                    rt = f"{ratings.show(ch[1])} ({'+' if d >= 0 else ''}{d})"
                else:
                    rt = "unrated"
                values = ["White" if side == "w" else "Black", self.side_name(tb, rules.other(side)), outcome,
                          (len(tb.ucis) + 1) // 2, rt]
                pts = 3 if sc == 1 else (1 if sc == 0.5 else 0)
            rows.append({"pid": pid, "name": self.name(pid) + (" (left)" if gone else ""), "values": values,
                         "points": 0 if gone else pts, "winner": sc == 1 and not gone, "_k": (sc, pts, -len(tb.ucis))})
        rows.sort(key=lambda r: r.pop("_k"), reverse=True)
        if teams:
            cols = ["Team", "Result", "Votes played"]
            if tb0 and tb0.result:
                win = {"1-0": "White crabs win", "0-1": "Black crabs win"}.get(tb0.result, "A draw")
                winner = f"{win} ({tb0.why})!"
            else:
                winner = "No result."
        else:
            cols = ["Colour", "Opponent", "Result", "Moves", "Rating"]
            wins = [r["name"] for r in rows if r["winner"]]
            if len(self.tables) == 1 and tb0 and tb0.history and rows:
                top = rows[0]
                winner = (f"{top['name']} wins the match {top['values'][2]}!" if top["winner"]
                          else f"The match is level after {len(tb0.history) + (1 if tb0.result else 0)} games.")
            elif len(self.tables) == 1 and tb0 and tb0.result:
                if tb0.result == "1/2-1/2":
                    winner = f"Draw ({tb0.why})."
                else:
                    ws = "w" if tb0.result == "1-0" else "b"
                    winner = f"{self.side_name(tb0, ws)} wins ({tb0.why})!"
            elif wins:
                winner = "Winners: " + ", ".join(wins[:5]) + ("..." if len(wins) > 5 else "")
            else:
                winner = "Nobody won tonight. Draws all round!"
        return {"title": "Clawd Chess", "winner": winner, "columns": cols, "rows": rows}
