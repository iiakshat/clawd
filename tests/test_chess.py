"""tests/test_chess.py - Clawd Chess: rules (perft), bot, ratings, openings, review, the server's rules (headless,
base.FakeRoom) and the real Client driven against the real Server (lockstep, no network).

    python tests/test_chess.py              (from the project root)
    python tests/test_chess.py shots DIR    also save screenshots of the client's screens to DIR

Prints PASS/FAIL per check and "SUMMARY passed / total" at the end; exit code 1 when anything failed.
"""
import os
import random
import sys
import tempfile
import time
import traceback
import types

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
os.makedirs(os.path.join(ROOT, "build"), exist_ok=True)
TMP = tempfile.mkdtemp(prefix="clawd_chess_", dir=os.path.join(ROOT, "build"))   # next to the code, not on C:
os.environ["APPDATA"] = TMP                    # ratings / pet events go to a scratch folder, not the real one
os.environ["CLAWD_HOME"] = os.path.join(TMP, "Clawd")    # (also when a portable ClawdData folder exists)

from games.base import FakeRoom  # noqa: E402
from games.chess import engine, openings, ratings, rules  # noqa: E402
from games.chess import server as S  # noqa: E402
from games.chess.rules import Position, from_uci  # noqa: E402

RESULTS = []
DT = 1 / 60
SHOTS = None


def check(name, cond, info=""):
    RESULTS.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   [{info}]"))
    return cond


# ---------------------------------------------------------------- harness
def players(n, start=1):
    import outfit
    rng = random.Random(n)
    return [{"pid": start + i, "name": f"P{start + i}", "outfit": outfit.random_outfit(rng)} for i in range(n)]


def make(n=2, **opts):
    o = {"mode": "tables", "clock": 5, "vote": 20, "skill": "easy", "seed": 3, "_sync_bots": True}
    o.update(opts)
    ps = players(n)
    room = FakeRoom(ps)
    srv = S.Server(room, ps, o)
    return srv, room


def run(srv, secs):
    for _ in range(max(1, int(round(secs / DT)))):
        srv.tick(DT)
        if srv.room.results is not None:
            break


def to_play(srv):
    run(srv, S.INTRO + 0.05)
    assert srv.phase == "play", srv.phase


def inbox(room, pid):
    return [m for p, m in room.sent if p is None or p == pid]


def mover(srv, tb):
    """The pid whose turn it is on a 1 v 1 table."""
    return tb.side[tb.turn()][0]


def play(srv, tb, uci):
    srv.message(mover(srv, tb), {"t": "g.mv", "b": tb.id, "m": uci})
    srv.tick(DT)


def perft(p, d):
    if d == 0:
        return 1
    ms = p.legal()
    return len(ms) if d == 1 else sum(perft(p.play(m), d - 1) for m in ms)


# ---------------------------------------------------------------- rules / engine / data
def test_perft():
    cases = [(rules.START, 3, 8902),
             ("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1", 2, 2039),
             ("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", 4, 43238),
             ("r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1", 3, 9467),
             ("rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8", 3, 62379)]
    for fen, d, want in cases:
        got = perft(Position.from_fen(fen), d)
        check(f"perft {fen[:22]}... depth {d} = {want}", got == want, got)


def test_chess960():
    R = rules
    check("960: start 518 is the normal start", R.start_960(518) == R.START, R.start_960(518))
    known = {0: "bbqnnrkr/pppppppp/8/8/8/8/PPPPPPPP/BBQNNRKR w HFhf - 0 1",
             959: "rkrnnqbb/pppppppp/8/8/8/8/PPPPPPPP/RKRNNQBB w CAca - 0 1",
             1: "bqnbnrkr/pppppppp/8/8/8/8/PPPPPPPP/BQNBNRKR w HFhf - 0 1",
             2: "bqnnrbkr/pppppppp/8/8/8/8/PPPPPPPP/BQNNRBKR w HEhe - 0 1"}
    for n, want in known.items():
        check(f"960: start {n}", R.start_960(n) == want, R.start_960(n))
    bad, rows = [], set()
    for n in range(960):
        fen = R.start_960(n)
        p = Position.from_fen(fen)
        row = fen.split("/")[-1].split()[0]
        bs, rs, k = [f for f in range(8) if row[f] == "B"], [f for f in range(8) if row[f] == "R"], row.find("K")
        rows.add(row)
        if sorted(row) != sorted("RNBQKBNR") or (bs[0] + bs[1]) % 2 != 1 or not rs[0] < k < rs[1] \
                or len(p.castle) != 4 or p.fen() != fen or len(p.legal()) < 18:
            bad.append(n)
    check("960: all 960 starts are distinct and legal-looking", not bad and len(rows) == 960, (bad[:5], len(rows)))
    # Chess960 perft, https://www.chessprogramming.org/Chess960_Perft_Results (positions 1, 3, 4, 7, 10, 11, 14,
    # 15, 18; depth 1..4)
    cases = [("bqnb1rkr/pp3ppp/3ppn2/2p5/5P2/P2P4/NPP1P1PP/BQ1BNRKR w HFhf - 2 9", (21, 528, 12189, 326672)),
             ("b1q1rrkb/pppppppp/3nn3/8/P7/1PPP4/4PPPP/BQNNRKRB w GE - 1 9", (20, 479, 10471, 273318)),
             ("qbbnnrkr/2pp2pp/p7/1p2pp2/8/P3PP2/1PPP1KPP/QBBNNR1R w hf - 0 9", (22, 593, 13440, 382958)),
             ("q1bnrkr1/ppppp2p/2n2p2/4b1p1/2NP4/8/PPP1PPPP/QNB1RRKB w ge - 1 9", (30, 860, 24566, 732757)),
             ("qn1rbbkr/ppp2p1p/1n1pp1p1/8/3P4/P6P/1PP1PPPK/QNNRBB1R w hd - 2 9", (28, 811, 23175, 679699)),
             ("qnr1bkrb/pppp2pp/3np3/5p2/8/P2P2P1/NPP1PP1P/QN1RBKRB w GDg - 3 9", (33, 823, 26895, 713420)),
             ("1qnrkbbr/1pppppp1/p1n4p/8/P7/1P1N1P2/2PPP1PP/QN1RKBBR w HDhd - 0 9", (37, 883, 32187, 815535)),
             ("qn1rkrbb/pp1p1ppp/2p1p3/3n4/4P2P/2NP4/PPP2PP1/Q1NRKRBB w FDfd - 1 9", (24, 585, 14769, 356950)),
             ("bnqnrbkr/1pp2pp1/p7/3pP2p/4P1P1/8/PPPP3P/BNQNRBKR w HEhe d6 0 9", (31, 984, 28677, 962591))]
    for i, (fen, want) in enumerate(cases):
        p = Position.from_fen(fen)
        d = 4 if i < 3 else 3
        got = perft(p, d)
        check(f"960 perft {fen[:22]}... depth {d} = {want[d - 1]}", got == want[d - 1] and p.fen() == fen, got)
    # castle encoding + helpers
    p = Position.from_fen("4k3/8/8/8/8/8/8/1K5R w H - 0 1")
    check("960: rights stay as rook files", p.castle == "H" and p.is960(), p.castle)
    m = (1, 7, "")
    check("960: king b1 + rook h1 castle is b1h1", m in p.legal() and R.is_castle(p, m) and R.san(p, m) == "O-O")
    check("960: castle_squares b1h1", R.castle_squares(p, m) == (1, 6, 7, 5), R.castle_squares(p, m))
    after = p.play(m)
    check("960: after O-O king g1 rook f1, rights gone", after.b[6] == "K" and after.b[5] == "R" and after.b[1] == "."
          and after.b[7] == "." and after.castle == "", after.fen())
    check("960: drag king to g1 means the castle", R.match_move(p, (1, 6, "")) == m)
    check("960: king b1 to c1 stays a king move", R.match_move(p, (1, 2, "")) == (1, 2, "") and
          not R.is_castle(p, (1, 2, "")))
    s = Position.from_fen("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
    check("standard: e1g1 is a castle", R.is_castle(s, (4, 6, "")) and R.castle_squares(s, (4, 6, "")) == (4, 6, 7, 5)
          and R.castle_squares(s, (4, 2, "")) == (4, 2, 0, 3) and not s.is960())
    check("standard: e1h1 maps to e1g1", R.match_move(s, (4, 7, "")) == (4, 6, "") and
          not R.is_castle(s, (4, 5, "")) and R.castle_squares(s, (7, 5, "")) is None)
    check("standard: no capture flag on castles", not s.is_capture((4, 6, "")) and not p.is_capture(m))
    x = Position.from_fen("bbqnnrkr/pppppppp/8/8/8/8/PPPPPPPP/BBQNNRKR w KQkq - 0 1")
    check("960: X-FEN KQkq reads as the outer rooks", x.castle == "HFhf", x.castle)
    e = Position.from_fen("rbbqkrnn/pppppppp/8/8/8/8/PPPPPPPP/RBBQKRNN w AFaf - 0 1")
    check("960: e-file king with a/f rooks stays 960", e.castle == "FAfa" and e.is960(), e.castle)
    k1 = Position.from_fen("rkr5/8/8/8/8/8/8/RKR5 w CAca - 0 1")
    k2 = Position.from_fen("rkr5/8/8/8/8/8/8/RKR5 w KQkq - 0 1")
    check("960: KQkq and CAca give the same position", k1.key() == k2.key() and k1.fen() == k2.fen(), k2.fen())
    # a 960 game with both castles, round trip through SAN / UCI / replay
    found = 0
    for seed in range(200):
        rng = random.Random(seed)
        fen = R.random_960(rng)
        pos, ucis, sans, castles = Position.from_fen(fen), [], [], set()
        for _ in range(80):
            legal = pos.legal()
            if not legal or R.status(pos, legal=legal):
                break
            cs = [o for o in legal if R.is_castle(pos, o)]
            m = rng.choice(cs) if cs else rng.choice(legal)
            if cs:
                castles.add(R.san(pos, m, legal))
            sans.append(R.san(pos, m, legal))
            ucis.append(R.to_uci(m))
            pos = pos.play(m)
        if castles != {"O-O", "O-O-O"}:
            continue
        found += 1
        ps = R.replay(ucis, fen)
        back, q = [], Position.from_fen(fen)
        for t in sans:
            mm = R.parse_san(q, t)
            back.append(R.to_uci(mm) if mm else "?")
            q = q.play(mm) if mm else q
        ok = len(ps) == len(ucis) + 1 and ps[-1].key() == pos.key() and back == ucis
        if not check(f"960: game {seed} with O-O and O-O-O round trips (san / parse_san / replay)", ok,
                     (fen, ucis, sans)):
            break
        if found >= 3:
            break
    check("960: found games with both castles", found >= 3, found)


def test_notation_and_endings():
    p = Position.start()
    check("fen round trip", Position.from_fen(rules.START).fen() == rules.START)
    m = rules.parse_san(p, "Nf3")
    check("parse SAN Nf3", m == (6, 21, ""), m)
    pos = rules.replay("e2e4 e7e5 f1c4 b8c6 d1h5 g8f6 h5f7".split())[-1]
    check("scholar's mate is checkmate", rules.status(pos) == ("1-0", "checkmate"), rules.status(pos))
    st = Position.from_fen("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
    check("stalemate", rules.status(st) == ("1/2-1/2", "stalemate"))
    check("K+N v K is insufficient", rules.insufficient(Position.from_fen("8/8/4k3/8/8/2N5/8/4K3 w - - 0 1")))
    check("K+R v K is not insufficient", not rules.insufficient(Position.from_fen("8/8/4k3/8/8/2R5/8/4K3 w - - 0 1")))
    ps = rules.replay("g1f3 g8f6 f3g1 f6g8 g1f3 g8f6 f3g1 f6g8".split())
    keys = [q.key() for q in ps]
    check("threefold repetition", rules.status(ps[-1], keys) == ("1/2-1/2", "threefold repetition"))
    amb = Position.from_fen("4k3/8/8/8/8/8/4K3/R6R w - - 0 1")
    cas = Position.from_fen("4k3/8/8/8/8/8/8/R3K2R w KQ - 0 1")
    check("SAN disambiguation + castling", rules.san(amb, (0, 3, "")) == "Rad1" and
          rules.san(cas, (4, 6, "")) == "O-O" and rules.san(cas, (4, 2, "")) == "O-O-O",
          (rules.san(amb, (0, 3, "")), rules.san(cas, (4, 6, ""))))
    promo = Position.from_fen("8/P6k/8/8/8/8/8/K7 w - - 0 1")
    check("promotion SAN", rules.san(promo, (48, 56, "q")) == "a8=Q", rules.san(promo, (48, 56, "q")))


def test_engine():
    mate1 = Position.from_fen("6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1")
    m = engine.best_move(mate1, "normal", random.Random(1))
    check("engine finds back-rank mate", m == (3, 59, ""), m)
    hang = Position.from_fen("4k3/8/8/3q4/8/8/8/3RK3 w - - 0 1")
    m = engine.best_move(hang, "normal", random.Random(1))
    check("engine takes a free queen", m == (3, 35, ""), m)
    t = time.perf_counter()
    engine.best_move(Position.start(), "hard", random.Random(1))
    check("hard bot stays inside its time budget", time.perf_counter() - t < engine.SKILLS["hard"]["time"] + 1.0)
    job = engine.Think(Position.start(), "easy").start()
    end = time.time() + 5
    while not job.done and time.time() < end:
        time.sleep(0.02)
    check("Think runs in a thread and returns a legal move", job.done and job.move in Position.start().legal())


def test_ratings():
    a, b = ratings.fresh(), ratings.fresh()
    up = ratings.update(a, b, 1.0)
    down = ratings.update(b, a, 0.0)
    check("new player beats new player: big gain", 120 < up["r"] - 1200 < 260, up["r"])
    check("symmetric loss", abs((up["r"] - 1200) + (down["r"] - 1200)) < 1, (up["r"], down["r"]))
    check("RD shrinks after a game", up["rd"] < 350)
    strong = dict(ratings.fresh(), r=1900, rd=60)
    weak = dict(ratings.fresh(), r=1200, rd=60)
    check("upset win gains more than expected win",
          ratings.update(weak, strong, 1)["r"] - 1200 > ratings.update(strong, weak, 1)["r"] - 1900)
    check("draw between equals barely moves", abs(ratings.update(dict(weak), dict(weak), 0.5)["r"] - 1200) < 1)
    check("time controls", ratings.category(3, 2) == "blitz" and ratings.category(10, 5) == "rapid" and
          ratings.category(1, 0) == "bullet" and ratings.category(0, 0) is None)
    check("provisional shows ?", ratings.show(ratings.fresh()) == "1200?" and ratings.show(dict(weak)) == "1200")
    st = ratings.Store(os.path.join(TMP, "r.json"))
    st.save_result("blitz", up, "Bob", "1-0", a)
    st2 = ratings.Store(os.path.join(TMP, "r.json"))
    check("ratings saved and loaded", round(st2.rating("blitz")["r"]) == round(up["r"]) and st2.uid == st.uid)
    st2.remember([{"uid": "abc", "name": "Bob", "ratings": {"blitz": down}}])
    check("dashboard remembers other players", ratings.Store(os.path.join(TMP, "r.json")).known()[0][1] == "Bob")
    check("bad rating data is cleaned", ratings.clean({"r": "x", "rd": float("nan")})["r"] == 1200)


def test_openings():
    b = openings.book()
    g = rules.replay("e2e4 c7c5 g1f3 d7d6 d2d4 c5d4 f3d4 g8f6 b1c3 a7a6".split())
    hit = b.name_at(g)
    check("Najdorf recognised", hit and "Najdorf" in hit[2] and hit[1] == "B90", hit)
    t = rules.replay("d2d4 g8f6 c2c4 e7e6 b1c3 f8b4".split())
    check("Nimzo-Indian named", "Nimzo-Indian" in (b.name_at(t) or ("", "", ""))[2], b.name_at(t))
    tr = rules.replay("g1f3 d7d5 d2d4".split())                         # transposes into a d4 line
    check("transposition found in book", b.in_book(tr[-1]))
    check("opening idea text", "...a6" in openings.idea("Sicilian Defense: Najdorf Variation"))
    check("King's Indian not mistaken for Indian Defense",
          openings.idea("King's Indian Defense") == openings.IDEAS["King's Indian Defense"])


def test_review():
    from games.chess.review import Review
    rv = Review("e2e4 e7e5 f1c4 b8c6 d1h5 g8f6 h5f7".split(), secs=0.15)
    rv.run()
    cls = [e["cls"] for e in rv.moves]
    check("review grades every move", len(rv.moves) == 7 and rv.done, len(rv.moves))
    check("opening moves are book", cls[0] == "book" and cls[1] == "book", cls)
    check("Nf6?? is a blunder", cls[5] == "blunder", cls)
    check("Qxf7# punishes the blunder: great", cls[6] == "great", cls)
    lines = " ".join(rv.lines(5))
    check("Clawd explains the blunder (mate in one)", "mate in one" in lines and "Qxf7" in lines, lines)
    check("Clawd names the book move", "King's Pawn" in " ".join(rv.lines(0)), rv.lines(0))
    s = rv.summary()
    check("accuracy: white > black", s["accuracy"]["w"] > s["accuracy"]["b"], s["accuracy"])


# ---------------------------------------------------------------- server
def test_pairing():
    srv, room = make(5)
    humans = sorted(p for tb in srv.tables for s in "wb" for p in tb.side[s])
    check("5 players: 3 tables, every player seated once", len(srv.tables) == 3 and humans == [1, 2, 3, 4, 5])
    check("odd player gets Codex", sum(1 for tb in srv.tables if tb.bot) == 1)
    check("human v human tables are rated (blitz)", all(tb.rated == "blitz" for tb in srv.tables if not tb.bot))
    check("bot table is unrated", all(tb.rated is None for tb in srv.tables if tb.bot))
    srv, room = make(7, mode="teams")
    tb = srv.tables[0]
    check("teams: one board, 4 v 3", len(srv.tables) == 1 and sorted((len(tb.side["w"]), len(tb.side["b"]))) == [3, 4])
    srv, room = make(1)
    check("alone: a game against Codex", len(srv.tables) == 1 and srv.tables[0].bot in "wb" and srv.tables[0].bot)


def test_moves():
    srv, room = make(2)
    for pid in (1, 2):
        srv.message(pid, {"t": "g.hi", "rt": {"uid": f"u{pid}", "ratings": {}}})
    check("g.hi answers with g.init", any(m["t"] == "g.init" for m in inbox(room, 1)))
    tb = srv.tables[0]
    w, b = tb.side["w"][0], tb.side["b"][0]
    srv.message(w, {"t": "g.mv", "b": tb.id, "m": "e2e4"})
    check("no moves during the intro", tb.ucis == [])
    to_play(srv)
    room.sent.clear()
    srv.message(b, {"t": "g.mv", "b": tb.id, "m": "e7e5"})
    check("moving out of turn is refused", tb.ucis == [] and any(m["t"] == "g.err" for m in inbox(room, b)))
    srv.message(w, {"t": "g.mv", "b": tb.id, "m": "e2e5"})
    check("illegal move refused + board re-sent", tb.ucis == [] and any(m["t"] == "g.sync" for m in inbox(room, w)))
    play(srv, tb, "e2e4")
    check("legal move played and broadcast", tb.ucis == ["e2e4"] and any(m["t"] == "g.b" for m in inbox(room, b)))
    c0 = list(tb.clock)
    run(srv, 2.0)
    check("clock runs for the side to move only", tb.clock[1] < c0[1] - 1.9 and tb.clock[0] == c0[0], tb.clock)
    for u in "e7e5 f1c4 b8c6 d1h5 g8f6 h5f7".split():
        play(srv, tb, u)
    check("checkmate ends the table", tb.result == "1-0" and tb.why == "checkmate", (tb.result, tb.why))
    check("checkmate: rating updates sent", any(m["t"] == "g.rate" for m in inbox(room, w)))
    rate = next(m for m in inbox(room, w) if m["t"] == "g.rate")
    check("winner's rating went up", rate["new"]["r"] > rate["old"]["r"])
    check("dashboard shows the new ratings", any(m["t"] == "g.dash" and any(
        (r.get("ratings") or {}).get("blitz", {}).get("r", 0) > 1200 for r in m["rows"]) for m in inbox(room, 1)))
    check("game stays open for review", srv.phase == "over" and room.results is None)
    srv.message(1, {"t": "g.done"})
    srv.tick(DT)
    check("waits for everyone", room.results is None)
    srv.message(2, {"t": "g.done"})
    srv.tick(DT)
    r = room.results
    check("results after everyone is done", r is not None and r["rows"][0]["winner"] and
          "Rating" in r["columns"], r and r["rows"])


def test_draws_resign_flag():
    srv, room = make(2)
    to_play(srv)
    tb = srv.tables[0]
    w, b = tb.side["w"][0], tb.side["b"][0]
    play(srv, tb, "e2e4")
    play(srv, tb, "e7e5")
    srv.message(w, {"t": "g.draw", "b": tb.id})
    check("draw offered", tb.offer == "w")
    srv.message(b, {"t": "g.draw", "b": tb.id})
    check("draw accepted", tb.result == "1/2-1/2" and tb.why == "agreement")

    srv, room = make(2)
    to_play(srv)
    tb = srv.tables[0]
    w, b = tb.side["w"][0], tb.side["b"][0]
    play(srv, tb, "d2d4")
    srv.message(b, {"t": "g.nodraw", "b": tb.id})
    srv.message(w, {"t": "g.draw", "b": tb.id})
    check("can't offer a draw before both have moved", tb.offer is None)
    play(srv, tb, "d7d5")
    srv.message(w, {"t": "g.draw", "b": tb.id})
    srv.message(b, {"t": "g.nodraw", "b": tb.id})
    check("draw declined", tb.offer is None and tb.result is None)
    srv.message(b, {"t": "g.resign", "b": tb.id})
    check("resign", tb.result == "1-0" and "resigned" in tb.why, (tb.result, tb.why))

    srv, room = make(2, clock=3)
    to_play(srv)
    tb = srv.tables[0]
    play(srv, tb, "e2e4")
    play(srv, tb, "e7e5")
    run(srv, 3 * 60 + 5)
    check("flag: white runs out of time", tb.result == "0-1" and tb.why == "time", (tb.result, tb.why))

    srv, room = make(2)
    to_play(srv)
    run(srv, S.FIRST_MOVE + 1)
    tb = srv.tables[0]
    check("no first move: aborted, unrated", tb.result and "aborted" in tb.why and tb.rated is None, tb.why)


def test_teams():
    srv, room = make(4, mode="teams", vote=10)
    to_play(srv)
    tb = srv.tables[0]
    a, c = tb.side["w"]
    srv.message(a, {"t": "g.mv", "b": tb.id, "m": "e2e4"})
    check("one vote doesn't move yet", tb.ucis == [] and tb.votes == {a: "e2e4"})
    other_side = tb.side["b"]
    check("the other team only sees a count", all("v" not in m for m in inbox(room, other_side[0])
                                                  if m["t"] == "g.votes"))
    srv.message(c, {"t": "g.mv", "b": tb.id, "m": "d2d4"})
    check("all voted: tie goes to the earliest vote", tb.ucis == ["e2e4"], tb.ucis)
    x, y = tb.side["b"]
    srv.message(x, {"t": "g.mv", "b": tb.id, "m": "c7c5"})
    run(srv, 10.2)
    check("vote timer plays the leading move", tb.ucis == ["e2e4", "c7c5"], tb.ucis)
    srv.message(a, {"t": "g.chat", "x": "let's go 🔥"})
    got_b = [m for m in inbox(room, x) if m["t"] == "g.chat"]
    got_w = [m for m in inbox(room, c) if m["t"] == "g.chat"]
    check("team chat stays in the team (emoji intact)", not got_b and got_w and got_w[-1]["x"] == "let's go 🔥")
    srv.message(a, {"t": "g.resign", "b": tb.id})
    check("one resign vote isn't enough", tb.result is None)
    srv.leave(c)
    srv.message(a, {"t": "g.resign", "b": tb.id})
    check("team resigns when everyone left agrees", tb.result == "0-1", (tb.result, tb.why))
    r = None
    srv.message(x, {"t": "g.done"})
    srv.message(y, {"t": "g.done"})
    srv.message(a, {"t": "g.done"})
    srv.tick(DT)
    r = room.results
    check("team results: winners first", r and r["rows"][0]["winner"] and "Black crabs win" in r["winner"], r)


def test_bot_game():
    srv, room = make(1, skill="easy")
    to_play(srv)
    tb = srv.tables[0]
    me = tb.side["w"][0] if tb.side["w"] else tb.side["b"][0]
    rng = random.Random(5)
    for _ in range(400):
        if tb.result:
            break
        if tb.turn() != tb.bot:
            m = rng.choice(tb.legal)
            srv.message(me, {"t": "g.mv", "b": tb.id, "m": rules.to_uci(m)})
        run(srv, 2.0)
    check("a whole game against Codex finishes", tb.result is not None, len(tb.ucis))
    check("bot games are unrated", not any(m["t"] == "g.rate" for _p, m in room.sent))


def test_leaving():
    srv, room = make(2)
    to_play(srv)
    tb = srv.tables[0]
    w, b = tb.side["w"][0], tb.side["b"][0]
    play(srv, tb, "e2e4")
    play(srv, tb, "e7e5")
    srv.leave(b)
    check("opponent leaves: you win", tb.result == "1-0" and "left" in tb.why, (tb.result, tb.why))
    srv.message(w, {"t": "g.done"})
    srv.tick(DT)
    check("room ends when the only one left is done", room.results is not None)
    srv, room = make(2)
    late = {"pid": 9, "name": "Late", "outfit": {}}
    room._players[9] = late
    check("late joiner watches", srv.join(late) is True and 9 in srv.spect)


def test_fuzz():
    srv, room = make(4, mode="teams")
    rng = random.Random(2)
    to_play(srv)
    junk = [{"t": "g.mv", "b": 1, "m": "zz"}, {"t": "g.mv", "b": 99, "m": "e2e4"}, {"t": "g.mv"},
            {"t": "g.chat", "x": None}, {"t": "g.emote", "e": "x"}, {"t": "g.resign"}, {"t": "g.draw", "b": "1"},
            {"t": "g.hi", "rt": {"uid": 5, "ratings": {"blitz": {"r": "high"}}}}, {"t": "g.nope"}]
    ok = True
    try:
        for i in range(800):
            pid = rng.randint(1, 4)
            if rng.random() < 0.3:
                srv.message(pid, rng.choice(junk))
            else:
                tb = srv.tables[0]
                if tb.legal and tb.result is None:
                    srv.message(pid, {"t": "g.mv", "b": tb.id, "m": rules.to_uci(rng.choice(tb.legal))})
            srv.tick(DT)
    except Exception:
        traceback.print_exc()
        ok = False
    check("fuzzed messages never crash the server", ok)


# ---------------------------------------------------------------- client (lockstep with the real server)
class Audio:
    ok = False

    def __init__(self):
        self.played = []
        self.listener = (0, 0)

    def play(self, name, pos=None, volume=1.0, pitch_var=True):
        self.played.append(name)

    def loop(self, *a, **k):
        pass

    def stop_loop(self, *a, **k):
        pass

    def stop_all(self):
        pass

    def has(self, name):
        return False

    def add(self, *a):
        pass


class Lockstep:
    def __init__(self, n=2, **opts):
        import pygame
        from games.controls import Controls
        import games.chess as gc
        pygame.init()
        self.pg = pygame
        self.screen = pygame.display.set_mode((1280, 720))
        o = {"mode": "tables", "clock": 5, "vote": 20, "skill": "easy", "seed": 4, "_sync_bots": True}
        o.update(opts)
        self.ps = players(n)
        self.room = FakeRoom(self.ps)
        self.srv = gc.Server(self.room, self.ps, o)
        self.clients, self.queues = {}, {}
        self.audio = Audio()
        for p in self.ps:
            q = []
            ctx = types.SimpleNamespace(send=q.append, me=p["pid"], players={x["pid"]: x for x in self.ps}, opts=o,
                                        audio=self.audio, controls=Controls("chess", gc.META["actions"]),
                                        late=False, is_host=p["pid"] == 1, log=lambda *a: None)
            self.clients[p["pid"]] = gc.Client(ctx)
            self.queues[p["pid"]] = q
        self.ms = []

    def step(self, frames=1, draw=True):
        for _ in range(frames):
            for pid, q in self.queues.items():
                batch, q[:] = list(q), []
                for m in batch:
                    self.srv.message(pid, m)
            self.srv.tick(DT)
            sent, self.room.sent = self.room.sent, []
            for pid, m in sent:
                for cpid, cl in self.clients.items():
                    if pid is None or pid == cpid:
                        cl.message(m)
            for cl in self.clients.values():
                cl.update(DT)
            if draw:
                t = time.perf_counter()
                self.clients[1].draw(self.screen)
                self.ms.append((time.perf_counter() - t) * 1000)

    def shot(self, name, pid=1):
        if SHOTS:
            self.clients[pid].draw(self.screen)
            self.pg.image.save(self.screen, os.path.join(SHOTS, name + ".png"))

    def click(self, pid, pos, up=None):
        pg = self.pg
        cl = self.clients[pid]
        cl.event(pg.event.Event(pg.MOUSEBUTTONDOWN, button=1, pos=pos))
        cl.event(pg.event.Event(pg.MOUSEMOTION, pos=up or pos, rel=(0, 0), buttons=(1, 0, 0)))
        cl.event(pg.event.Event(pg.MOUSEBUTTONUP, button=1, pos=up or pos))

    def move(self, pid, uci, drag=True):
        cl = self.clients[pid]
        m = from_uci(uci)
        a, b = cl.view.center(m[0]), cl.view.center(m[1])
        if drag:
            self.click(pid, a, b)
        else:
            self.click(pid, a)
            self.click(pid, b)

    def key(self, pid, k):
        pg = self.pg
        self.clients[pid].event(pg.event.Event(pg.KEYDOWN, key=k, mod=0, unicode="", scancode=0))


def test_client():
    try:
        ls = Lockstep(2)
    except Exception:
        traceback.print_exc()
        check("client: starts", False)
        return
    c1 = ls.clients[1]
    ls.step(5)
    check("client: got the table", c1.tb() is not None and c1.my_side in "wb", c1.my_side)
    ls.shot("1_intro")
    ls.step(int(S.INTRO * 60) + 5)
    tb = ls.srv.tables[0]
    w = tb.side["w"][0]
    b = tb.side["b"][0]
    check("client: black's board is flipped", ls.clients[b].view.flip and not ls.clients[w].view.flip)
    picks = [ls.clients[w].view.pick(*ls.clients[w].view.center(sq)) == sq for sq in range(64)]
    picks_b = [ls.clients[b].view.pick(*ls.clients[b].view.center(sq)) == sq for sq in range(64)]
    check("client: mouse picking hits every square (both sides)", all(picks) and all(picks_b))
    game = "e2e4 e7e5 g1f3 b8c6 f1c4 g8f6 f3g5 d7d5 e4d5 f6d5 g5f7".split()
    for i, u in enumerate(game):
        pid = w if i % 2 == 0 else b
        ls.move(pid, u, drag=i % 3 != 0)
        ls.step(20)
    check("client: drag and click moves reach the server", tb.ucis == game, tb.ucis)
    check("client: both boards agree", ls.clients[w].tb()["ucis"] == game == ls.clients[b].tb()["ucis"])
    check("client: Clawd named the opening", "Two Knights" in ls.clients[w].coach.text or
          any("Two Knights" in n or "Italian" in n for n in ls.clients[w].coach.named), ls.clients[w].coach.named)
    ls.step(30)
    ls.shot("2_game", w)
    before = list(tb.ucis)
    ls.move(w, "a2a5")
    ls.step(5)
    check("client: illegal drag does nothing", tb.ucis == before)
    ls.clients[w].send_chat("good game so far 😅🔥")
    ls.step(5)
    check("client: chat with emoji arrives", ls.clients[b].chat and ls.clients[b].chat[-1]["text"] ==
          "good game so far 😅🔥")
    ls.clients[b].picker = True
    ls.key(w, ls.pg.K_1)
    ls.step(5)
    check("client: emote bubble", w in ls.clients[b].bubbles)
    ls.shot("3_chat_emoji", b)
    ls.clients[b].picker = False
    ls.clients[w].dash_open = True
    ls.step(2)
    ls.shot("4_dashboard", w)
    ls.clients[w].dash_open = False
    ls.clients[b].resign()
    ls.clients[b].resign()
    ls.step(10)
    check("client: resign (two clicks) ends the game", tb.result == "1-0", tb.result)
    check("client: winner's rating saved on their PC", ls.clients[w].store.rating("blitz")["n"] == 1)
    from games.chess import library
    saved = library.games()
    check("client: both players' PCs saved the game (PGN)", len(saved) == 2 and {g["side"] for g in saved} == {"w", "b"}
          and all(g["res"] == "1-0" and g["moves"] == 6 and g["opening"] for g in saved), saved)
    check("client: saved game has every move", library.load(saved[0]["path"])["ucis"] == game)
    ls.step(30)
    ls.shot("5_result", w)
    cw = ls.clients[w]
    rr = [r for r, ply in cw.sheet_rows if ply == 3]
    ls.click(w, rr[0].center if rr else (0, 0))
    check("client: clicking a move on the scoresheet shows that position", cw.browse == 3, cw.browse)
    ls.key(w, ls.pg.K_RIGHT)
    check("client: arrow steps on from there", cw.browse == 4, cw.browse)
    cw.browse = None
    cw.review = None
    cw.start_review()
    end = time.time() + 60
    while not cw.review.done and time.time() < end:
        time.sleep(0.05)
    check("client: review finishes", cw.review.done and len(cw.review.moves) == len(game) + 0, len(cw.review.moves))
    for _ in range(9):
        ls.key(w, ls.pg.K_RIGHT)
    ls.step(3)
    check("client: Clawd talks through the review", cw.coach.text != "", cw.coach.text)
    ls.shot("6_review", w)
    ls.clients[w].dash_open = True
    ls.step(2)
    ls.shot("7_dashboard_after", w)
    ls.clients[w].dash_open = False
    for pid in (1, 2):
        ls.clients[pid].back_to_lobby()
    ls.step(5, draw=False)
    check("client: Lobby button ends the game for the room", ls.room.results is not None)
    ms = sorted(ls.ms)
    p95 = ms[int(len(ms) * 0.95)] if ms else 0
    print(f"      client frame p95 {p95:.2f} ms (dummy video driver)")
    check("perf: client frame < 16 ms (p95)", p95 < 16, f"{p95:.1f}")
    check("client: pet was told about the game", os.path.exists(os.path.join(TMP, "Clawd", "game_events.jsonl")))


def test_client_overview():
    ls = Lockstep(4)
    ls.step(int(S.INTRO * 60) + 10)
    c = ls.clients[1]
    c.overview = True
    ls.step(2)
    ls.shot("8_tables")
    check("client: overview lists every table", len(c.overview_rects()) == 2)
    tid, r = c.overview_rects()[1]
    ls.click(1, r.center)
    check("client: clicking a table watches it", c.view_id == tid and not c.overview)


def test_client_teams():
    ls = Lockstep(4, mode="teams")
    ls.step(int(S.INTRO * 60) + 10)
    tb = ls.srv.tables[0]
    a = tb.side["w"][0]
    ls.move(a, "e2e4")
    ls.step(3)
    check("client: my vote arrow shows for my team", any(p == a for p, _u in ls.clients[tb.side["w"][1]].tb()["votes"]))
    ls.shot("9_team_vote", tb.side["w"][1])


def test_library():
    from games.chess import library
    g = {"white": 'An "x" na', "black": "Codex", "res": "0-1", "why": "checkmate", "side": "w", "clock": "180+2",
         "ucis": "f2f3 e7e5 g2g4 d8h4".split(), "eco": "A00", "opening": "Barnes Opening"}
    text = library.to_pgn(g)
    back = library.parse_pgn(text)
    check("library: PGN round trip", back["ucis"] == g["ucis"] and back["res"] == "0-1" and back["side"] == "w"
          and back["clock"] == "180+2", back)
    check("library: PGN is standard", "1. f3 e5 2. g4 Qh4# 0-1" in text and '[Result "0-1"]' in text, text)
    other = library.parse_pgn('[White "A"]\n[Black "B"]\n\n1. e4 {best by test} e5 (1... c5 2. Nf3 (2. c3 d5)) '
                              '2. Nf3 $1 Nc6?! 3. Bb5 a6 *')
    check("library: reads PGN from other sites (comments, variations, NAGs)",
          other["ucis"] == "e2e4 e7e5 g1f3 b8c6 f1b5 a7a6".split(), other["ucis"])
    check("library: my result from my side", library.my_score(back) == 0 and library.my_score(dict(back, side="b")) == 1
          and library.my_score(dict(back, side="")) is None)
    old, old_dir = library.MAX_GAMES, library.DIR
    library.MAX_GAMES, library.DIR = 3, os.path.join(TMP, "lib_test")
    for i in range(5):
        library.save(dict(g, t=1e9 + i))
    check("library: keeps the newest MAX_GAMES", len(library.games()) == 3 and library.games()[0]["path"].find("2001-09")
          > 0, [x["path"] for x in library.games()])
    check("library: no moves, no file", library.save(dict(g, ucis=[])) is None)
    library.MAX_GAMES, library.DIR = old, old_dir


def test_my_games():
    from games.chess import library
    library.save({"white": "Asha", "black": "Codex", "res": "1-0", "why": "checkmate", "side": "w", "clock": "300+3",
                  "ucis": "e2e4 e7e5 f1c4 b8c6 d1h5 g8f6 h5f7".split(), "opening": "Italian Game"})
    ls = Lockstep(2)
    ls.step(int(S.INTRO * 60) + 5)
    tb = ls.srv.tables[0]
    w, b = tb.side["w"][0], tb.side["b"][0]
    c = ls.clients[w]
    c.open_library()
    check("my games: closed while my game runs", not c.lib_open)
    ls.move(w, "d2d4")
    ls.step(5)
    ls.move(b, "d7d5")
    ls.step(5)
    ls.clients[b].resign()
    ls.clients[b].resign()
    ls.step(10)
    c.open_library()
    ls.step(2)
    check("my games: lists saved games after the game", c.lib_open and any(g["moves"] == 1 and g["side"] == "w"
          and g["res"] == "1-0" for g in c.lib), c.lib)
    ls.shot("10_my_games", w)
    row = next((r for g, r in c.lib_rects() if g["white"] == "Asha"), None)
    ls.click(w, row.center if row else (0, 0))
    T = c.tb()
    check("my games: opening one shows it", T is c.archive and T["ucis"][-1] == "h5f7" and not c.lib_open)
    check("my games: a saved game can't be played on", not c.can_move())
    ls.key(w, ls.pg.K_LEFT)
    check("my games: arrows step through it", c.browse == 6, c.browse)
    c.start_review()
    end = time.time() + 30
    while not c.review.done and time.time() < end:
        time.sleep(0.05)
    for _ in range(3):
        ls.key(w, ls.pg.K_RIGHT)
    ls.step(2)
    check("my games: Clawd reviews a saved game", c.review.done and len(c.review.moves) == 7)
    ls.shot("11_saved_game", w)
    ls.key(w, ls.pg.K_ESCAPE)
    ls.key(w, ls.pg.K_ESCAPE)
    check("my games: Esc goes back to the match", c.archive is None and c.tb() is ls.clients[w].tables[tb.id])


def test_viewer():
    import pygame
    from games.controls import Controls
    import games.chess as gc
    closed, sent = [], []
    ctx = types.SimpleNamespace(send=sent.append, me=0, players={}, opts={}, audio=Audio(), offline=True,
                                controls=Controls("chess", gc.META["actions"]), late=False, is_host=False,
                                close=lambda: closed.append(1), log=lambda *a: None)
    c = gc.Client(ctx)
    screen = pygame.display.get_surface() or pygame.display.set_mode((1280, 720))
    c.update(DT)
    c.draw(screen)
    check("viewer: opens on My games, talks to no server", c.lib_open and not sent and c.lib)
    c.open_saved(c.lib[0])
    c.update(DT)
    c.draw(screen)
    if SHOTS:
        pygame.image.save(screen, os.path.join(SHOTS, "12_viewer.png"))
    check("viewer: shows a saved game", c.tb() is c.archive and c.archive["ucis"])
    used = c.event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0, unicode="", scancode=0))
    check("viewer: Esc is left to the hub (it closes the viewer)", not used)
    import games.hub as hub
    app = types.SimpleNamespace(audio=Audio(), controls_for=lambda g: Controls(g, gc.META["actions"]),
                                show=lambda *a, **k: None, pop=lambda: closed.append("pop"))
    app.scene = v = hub.Viewer(app, "chess")
    v.update(DT)
    v.draw(screen, DT)
    v.event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0, unicode="", scancode=0))
    v.event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0, unicode="", scancode=0))
    check("viewer: the hub's My chess games scene opens and closes", v.client is not None and "pop" in closed, closed)
    check("viewer: META asks the hub for the button", gc.META.get("viewer") == "My chess games")


def test_rematch():
    srv, room = make(2)
    to_play(srv)
    tb = srv.tables[0]
    w, b = tb.side["w"][0], tb.side["b"][0]
    play(srv, tb, "e2e4")
    play(srv, tb, "e7e5")
    srv.message(b, {"t": "g.resign", "b": tb.id})
    srv.tick(DT)
    check("rematch: game over", tb.result == "1-0" and srv.phase == "over")
    srv.message(w, {"t": "g.rematch", "b": tb.id})
    srv.tick(DT)
    check("rematch: one ask is announced", tb.n == 1 and any(m["t"] == "g.rm" and m["sides"] == ["w"]
                                                             for m in inbox(room, b)))
    srv.message(b, {"t": "g.rematch", "b": tb.id})
    srv.tick(DT)
    check("rematch: both asked: new game, colours swapped", tb.n == 2 and tb.side["w"] == [b] and tb.side["b"] == [w]
          and tb.result is None and not tb.ucis and srv.phase == "play", (tb.n, tb.side))
    news = [m for m in inbox(room, w) if m["t"] == "g.new"]
    check("rematch: everyone hears it, with their new seat", news and news[-1]["me"] == {"tb": tb.id, "side": "b"})
    check("rematch: still rated", tb.rated == "blitz")
    play(srv, tb, "d2d4")
    play(srv, tb, "d7d5")
    srv.message(b, {"t": "g.resign", "b": tb.id})            # b is White now: 0-1, w wins again
    srv.tick(DT)
    check("rematch: second game ends the room again", tb.result == "0-1" and srv.phase == "over")
    for p in (w, b):
        srv.message(p, {"t": "g.done"})
    srv.tick(DT)
    res = room.results
    top = res["rows"][0] if res else {}
    check("rematch: results count the match", res and top.get("pid") == w and top["values"][2] == "2 / 2"
          and "wins the match" in res["winner"], res)
    srv, room = make(1)
    to_play(srv)
    tb = srv.tables[0]
    me = (tb.side["w"] or tb.side["b"])[0]
    srv.message(me, {"t": "g.resign", "b": tb.id})
    srv.tick(DT)
    srv.message(me, {"t": "g.rematch", "b": tb.id})
    srv.tick(DT)
    check("rematch: Codex always says yes", tb.n == 2 and me in tb.side["w" if tb.bot == "b" else "b"])


def test_960_server():
    srv, room = make(2, variant="chess960", seed=11)
    to_play(srv)
    tb = srv.tables[0]
    st = tb.state()
    check("960: the table has its own start", tb.start != rules.START and st["start"] == tb.start
          and Position.from_fen(tb.start).is960(), tb.start)
    srv.message(1, {"t": "g.hi", "rt": {}})
    init = next(m for m in inbox(room, 1) if m["t"] == "g.init")
    check("960: clients get the start FEN", init["tables"][0]["start"] == tb.start and init["variant"] == "chess960")
    rng = random.Random(5)
    plies = 0
    while tb.result is None and plies < 120:
        m = rng.choice(tb.legal)
        u = rules.to_uci(m)
        play(srv, tb, u)
        plies += 1
    check("960: a random game plays out on the server", plies > 10 and len(tb.ucis) == plies, plies)
    check("960: the game replays from its start", rules.replay(tb.ucis, tb.start)[-1].fen() == tb.pos.fen())
    fen = rules.start_960(0)                                 # BBQNNRKR: castle king-side = g1 onto h1
    srv, room = make(2, variant="chess960")
    tb = srv.tables[0]
    tb.setup(tb.side["w"], tb.side["b"], "", srv.o, 0, fen)
    to_play(srv)
    for u in ("f2f4", "f7f5", "f1f3", "f8f6", "g1h1"):
        play(srv, tb, u)
    check("960: castling as king-onto-rook", tb.pos.b[6] == "K" and tb.pos.b[5] == "R", tb.pos.fen())
    from games.chess import library
    text = library.to_pgn({"white": "a", "black": "b", "res": "*", "ucis": tb.ucis, "fen": fen})
    g = library.parse_pgn(text)
    check("960: PGN has the Chess960 tags and reads back", '[Variant "Chess960"]' in text and "O-O" in text
          and g["ucis"] == tb.ucis and g["fen"] == fen and g["variant"] == "chess960", text)


def test_client_extras():
    import games.chess.client as cm
    saved_cfg = []
    cm.save_cfg = saved_cfg.append                           # don't touch the real games.json
    ls = Lockstep(2)
    ls.step(int(S.INTRO * 60) + 5)
    tb = ls.srv.tables[0]
    w, b = tb.side["w"][0], tb.side["b"][0]
    cw, pg = ls.clients[w], ls.pg
    e2, e4 = cw.view.center(12), cw.view.center(28)
    cw.event(pg.event.Event(pg.MOUSEBUTTONDOWN, button=3, pos=e2))
    cw.event(pg.event.Event(pg.MOUSEMOTION, pos=e4, rel=(0, 0), buttons=(0, 0, 1)))
    cw.event(pg.event.Event(pg.MOUSEBUTTONUP, button=3, pos=e4))
    cw.event(pg.event.Event(pg.MOUSEBUTTONDOWN, button=3, pos=e4))
    cw.event(pg.event.Event(pg.MOUSEBUTTONUP, button=3, pos=e4))
    check("arrows: right-drag draws an arrow, right-click a circle",
          cw.marks["arrows"] == {(12, 28): "g"} and cw.marks["circles"] == {28: "g"}, cw.marks)
    ls.step(1)
    ls.shot("13_arrows", w)
    ls.move(w, "e2e4")
    ls.step(3)
    check("arrows: cleared by a move", not cw.marks["arrows"] and not cw.marks["circles"])
    cw.set_look("board", "blue")
    cw.set_look("pieces", "classic")
    ls.step(2)
    check("theme: picked and saved", cw.look == {"board": "blue", "pieces": "classic"}
          and saved_cfg[-1]["chess"]["board"] == "blue")
    cw.open_theme()
    ls.step(1)
    ls.shot("14_theme", w)
    cw.theme_open = False
    cw.set_look("board", "green")
    cw.set_look("pieces", "clawd")
    ls.move(b, "e7e5")
    ls.step(3)
    ls.clients[b].resign()
    ls.clients[b].resign()
    ls.step(5)
    check("rematch: offered on the result card", cw.can_rematch(cw.tb()) and cw.result_card["open"])
    cw.rematch()
    ls.step(3)
    check("rematch: the other side hears about it", ls.clients[b].tb()["rm"] == ["w"], ls.clients[b].tb()["rm"])
    ls.clients[b].rematch()
    ls.step(3)
    T = cw.tb()
    check("rematch: both clients start game 2 with colours swapped", T["n"] == 2 and cw.my_side == "b"
          and ls.clients[b].my_side == "w" and cw.view.flip and not T["ucis"] and cw.result_card is None)
    ls.move(b, "d2d4")
    ls.step(3)
    check("rematch: game 2 plays", cw.tb()["ucis"] == ["d2d4"], cw.tb()["ucis"])
    ls = Lockstep(2, variant="chess960", seed=8)
    ls.step(int(S.INTRO * 60) + 5)
    tb = ls.srv.tables[0]
    c = ls.clients[tb.side["w"][0]]
    check("960 client: board from the table's start", c.tb()["start"] == tb.start
          and c.tb()["pos"][0].fen() == tb.pos.fen())
    ls.shot("15_chess960", tb.side["w"][0])


STORM_PZ = [   # (made by storm.build; fixed here so the tests don't depend on puzzles.json)
    {"fen": "rnbqk1nr/p1pp2pp/4pb2/5p2/B3P3/1P6/P1PPNPPP/RNBQK2R w KQkq - 1 6", "bl": "h2h3", "ans": "f6a1", "lv": 1},
    {"fen": "rnbqkb1r/p1pppp1p/1p3np1/8/P7/4PPP1/1PPP3P/RNBQKBNR b KQkq a3 0 4", "bl": "f6e4", "ans": "f3e4", "lv": 1},
    {"fen": "1rbq1k1r/1ppp3p/2n1p1pn/p4p2/2NP1P1P/6P1/PPP1PN2/R2QKB1R w KQ a6 0 12", "bl": "c4b6", "ans": "c7b6",
     "lv": 1},
    {"fen": "1nb1k1nr/rppp2pp/8/p1bp4/4Pp2/P1P3PP/1P1N1P2/R1BK1BNR b k - 0 12", "bl": "c5d4", "ans": "c3d4", "lv": 1},
]


def test_storm():
    from games.chess import storm
    import games.chess as gc
    real = storm.puzzles
    storm.puzzles = lambda: [dict(p, src="") for p in STORM_PZ]
    try:
        pz = STORM_PZ[0]
        check("storm: the answer is right", storm.answer_ok(pz, "f6a1"))
        check("storm: another move is wrong", not storm.answer_ok(pz, "f6e5") and not storm.answer_ok(pz, "zz"))
        mate = {"fen": "6k1/5ppp/8/7n/8/2b5/5PPP/R5K1 b - - 0 1", "bl": "c3d4", "ans": "a1a8"}
        check("storm: any checkmate counts", storm.answer_ok(mate, "a1a8"))
        got = storm.check_puzzle(Position.from_fen("6k1/5ppp/8/7n/8/2b5/5PPP/R5K1 b - - 0 1"), from_uci("c3d4"))
        check("storm: back-rank mate makes a puzzle", got and got["ans"] == "a1a8", got)
        check("storm: a quiet move makes none", storm.check_puzzle(Position.start(), from_uci("g1f3")) is None)
        check("storm: bundled file loads", isinstance(real(), list))
        start = Position.from_fen("6k1/5ppp/8/7n/8/2b5/5PPP/R5K1 b - - 0 1")
        fake = types.SimpleNamespace(positions=[start, start.play(from_uci("c3d4"))],
                                     moves=[{"cls": "blunder", "ply": 0, "uci": "c3d4"}])
        storm.harvest(fake, "Asha").join(30)
        check("storm: reviewed blunders become my puzzles", ("a1a8", "Asha") in [(p["ans"], p["src"])
                                                                               for p in storm.mine()], storm.mine())
        ps = players(2)
        room = FakeRoom(ps)
        srv = gc.Server(room, ps, {"mode": "storm", "seed": 2, "_storm_dur": 30})
        check("storm: mode picks the storm server", isinstance(srv, storm.StormServer))
        own = {"fen": "6k1/5ppp/8/7n/8/2b5/5PPP/R5K1 b - - 0 1", "bl": "c3d4", "ans": "a1a8", "lv": 1, "src": "P1"}
        srv.message(1, {"t": "g.hi", "pz": [own, {"fen": "junk"}]})
        run(srv, storm.INTRO + 0.05)
        check("storm: the run starts with everyone's puzzles", srv.phase == "play" and len(srv.seq) == 5
              and any(p.get("src") == "P1" for p in srv.seq), len(srv.seq))
        srv.message(1, {"t": "g.sv", "i": 0, "m": srv.seq[0]["ans"]})
        srv.message(1, {"t": "g.sv", "i": 1, "m": "a1a1"})
        srv.message(1, {"t": "g.sv", "i": 1, "m": srv.seq[1]["ans"]})        # stale index: ignored
        st = srv.st[1]
        check("storm: solved +1, a miss costs time", st["ok"] == 1 and st["miss"] == 1 and st["i"] == 2
              and srv.left(1) < 30 - storm.MISS_COST + 0.5, st)
        srs = [m for p, m in room.sent if p == 1 and m["t"] == "g.sr"]
        check("storm: answers are confirmed", [m["ok"] for m in srs] == [True, False])
        run(srv, 40)
        res = room.results
        check("storm: ends when time is up, most solved wins", res and res["rows"][0]["pid"] == 1
              and res["rows"][0]["values"][0] == 1 and res["rows"][0]["winner"], res)
        ls = Lockstep(2, mode="storm", _storm_dur=60)
        c = ls.clients[1]
        check("storm: mode picks the storm client", isinstance(c, storm.StormClient))
        ls.step(5)
        ls.shot("16_storm_intro")
        ls.step(int(storm.INTRO * 60) + 40)
        check("storm: client gets the run and shows the blunder", c.seq and c.stage == "solve", (len(c.seq), c.stage))
        first = c.seq[0]
        before = Position.from_fen(first["fen"])
        after = before.play(rules.match_move(before, from_uci(first["bl"])))
        check("storm: board shows the position after the blunder", c.pos.fen() == after.fen())
        a = from_uci(first["ans"])
        ls.click(1, c.view.center(a[0]), c.view.center(a[1]))
        ls.step(3)
        check("storm: dragging the answer solves it", c.dots == [True] and ls.srv.st[1]["ok"] == 1, c.dots)
        ls.step(60)
        check("storm: next puzzle comes up", c.i == 1 and c.stage == "solve", (c.i, c.stage))
        legal = [m for m in c.pos.legal() if rules.to_uci(m) != c.seq[1]["ans"]]
        ls.click(1, c.view.center(legal[0][0]), c.view.center(legal[0][1]))
        ls.step(10)
        check("storm: a wrong move shows the answer and costs time", c.dots == [True, False] and c.answer
              and c.left() < 60 - storm.MISS_COST, (c.dots, c.left()))
        ls.shot("17_storm_miss")
        ls.step(60)
        ls.shot("18_storm")
    finally:
        storm.puzzles = real


def test_juice():
    import pygame
    from games.chess import art, buddy as B, paint
    from games.chess.fx import FX, out_back, out_bounce, out_cubic
    check("fx: easing ends at 1", abs(out_cubic(1) - 1) < 1e-9 and abs(out_back(1) - 1) < 1e-9
          and abs(out_bounce(1) - 1) < 1e-6 and out_cubic(0) == 0)
    fx = FX(1)
    screen = pygame.display.set_mode((1280, 720))
    fx.chips((100, 100), (240, 240, 230))
    fx.confetti((0, 0, 600, 600))
    fx.sparkle((200, 200))
    fx.float_text("+3s", (300, 300), (0, 255, 0))
    fx.zzz((10, 10))
    fx.shake(0.3, 8)
    shook = any(fx.offset() != (0, 0) for _ in range(10))
    for _ in range(20):
        fx.update(DT)
    fx.draw(screen)
    busy = len(fx.parts)
    for _ in range(300):
        fx.update(DT)
    check("fx: particles live, then clear", busy > 60 and not fx.parts and not fx.texts and not fx.rings, busy)
    check("fx: shake moves the frame, then stops", shook and fx.offset() == (0, 0))
    sizes = {k: [len(art._synth(v, l)) for v in vs] for k, (vs, l, g) in art.SOUNDS.items()}
    check("sounds: every synthesized sound renders", all(n and all(x > 100 for x in n) for n in sizes.values())
          and "chess_babble" in sizes and "chess_note7" in sizes, [k for k, n in sizes.items() if not n])
    b = B.Buddy({}, (60, 715), seed=1, size=2)

    def run_b(secs, mouse=(640, 360)):
        evs = []
        for _ in range(int(secs * 60)):
            b.update(DT, mouse)
            evs += b.take_events()
        return evs
    run_b(1)
    check("buddy: stays in his corner", (b.x, b.y) == (60, 715))
    check("buddy: looks toward the mouse", b.face == 1 and b.look is not None)
    b.do("hide", 1.0)
    run_b(0.3)
    check("buddy: covers his eyes on a check", b.pose()[0].get("eyes") == "closed")
    run_b(1.1)
    b.thinking(13)
    yawn = b.act == "yawn"
    b.thinking(26)
    evs = run_b(2)
    check("buddy: yawns, then falls asleep (zZz)", yawn and b.sleeping and any(e[0] == "zzz" for e in evs))
    b.thinking(0)
    check("buddy: wakes up when it's not my turn", not b.sleeping)
    run_b(1)
    n = [b.poke() for _ in range(3)]
    check("buddy: three pokes make him grumpy", n == [1, 2, 3] and b.act == "angry")
    b.do("flip", 0.7)
    check("buddy: old big acts become a small cheer", b.act == "cheer")
    b.do("moonwalk", 1)
    check("buddy: unknown acts are ignored", b.act == "cheer")
    run_b(3)
    check("buddy: never moved", (b.x, b.y) == (60, 715))
    b.draw(screen)
    from games.chess import hud
    imgs = [hud.face_img(i, 36) for i in range(len(hud.FACES))]
    check("faces: every Clawd-face reaction draws", all(im.get_width() == 36 and im.get_height() == 21 for im in imgs))
    for mode in ("light", "dark"):
        for acc in ("neon", "orange"):
            art.set_ui(mode, acc)
            check(f"theme: {mode} + {acc}", art.UI == {"mode": mode, "accent": acc}
                  and (sum(art.BG) > 600) == (mode == "light"))

    import games.chess.client as cm
    saved = []
    cm.save_cfg = saved.append
    ls = Lockstep(2)
    ls.step(int(S.INTRO * 60) + 5)
    tb = ls.srv.tables[0]
    w, b2 = tb.side["w"][0], tb.side["b"][0]
    cw = ls.clients[w]
    check("game: pieces drop in at the start", cw.drop_t0 is not None)
    for i, u in enumerate("e2e4 d7d5 e4d5".split()):
        ls.move(w if i % 2 == 0 else b2, u)
        ls.step(4 if i < 2 else 14)
    check("game: capture chips fly", len(cw.fx.parts) > 0)
    check("game: Clawd stays in his corner (never on the board)", (cw.buddy.x, cw.buddy.y) == paint.SPOT)
    ls.step(200)
    check("game: the capturer's avatar hopped", cw.crab["w"]["hop"] > 0)
    for i, u in enumerate("d8d5 b1c3 d5e5".split()):
        ls.move(b2 if i % 2 == 0 else w, u)
        ls.step(6)
    cb = ls.clients[b2]
    check("game: check sends my Clawd hiding (I'm the one in check)", cw.tb()["pos"][-1].in_check()
          and cw.buddy.act == "hide", (cw.tb()["sans"], cw.buddy.act))
    cw.set_vol("pieces", 0.3)
    check("sound: a group's volume is saved", cw.vol["pieces"] == 0.3 and saved[-1]["chess"]["vol"]["pieces"] == 0.3)
    ls.key(w, ls.pg.K_m)
    check("sound: M mutes (and is saved)", cw.muted and saved[-1]["chess"]["mute"] is True)
    ls.key(w, ls.pg.K_m)
    cw.theme_open = True
    ls.step(1)
    ls.shot("19_sound_picker", w)
    rows, mute = cw.sound_rects()
    ls.click(w, rows[1][3].center)
    check("sound: + in the picker turns Clawd's group up", cw.vol["clawd"] == 1.0)
    ls.click(w, rows[1][1].center)
    check("sound: - turns it down", abs(cw.vol["clawd"] - 0.9) < 1e-9, cw.vol)
    for kind, value, r in cw.ui_rects():
        if (kind, value) == ("mode", "light"):
            ls.click(w, r.center)
    check("theme: the picker switches to light mode (saved)", art.UI["mode"] == "light"
          and saved[-1]["chess"]["ui"]["mode"] == "light")
    ls.step(1)
    ls.shot("19b_light", w)
    for kind, value, r in cw.ui_rects():
        if (kind, value) == ("accent", "neon"):
            ls.click(w, r.center)
    ls.step(1)
    ls.shot("19c_light_neon", w)
    cw.set_ui("mode", "dark")
    ls.step(1)
    ls.shot("19d_dark_neon", w)
    cw.set_ui("accent", "orange")
    cw.theme_open = False
    pg = ls.pg
    old = cw.coach.text
    bx, by = cw.buddy.rect().center
    cw.event(pg.event.Event(pg.MOUSEBUTTONDOWN, button=1, pos=(bx, by)))
    check("game: clicking Clawd gives a tip", cw.coach.text != old and cw.coach.text.startswith("Tip"), cw.coach.text)
    mute = [x for x in cw.buttons if "Sound" in x.tip]
    was = cw.muted
    if mute:
        ls.click(w, mute[0].rect.center)
    check("game: the mute button is on the main screen", mute and cw.muted != was)
    if mute:
        cw.toggle_mute()
    chat = [x for x in cw.buttons if x.label.endswith("Chat")]
    if chat:
        ls.click(w, chat[0].rect.center)
    check("chat: the chat button opens the drawer", chat and cw.chat_open)
    cb.send_chat("hello from black")
    faces = [x for x in ls.clients[b2].buttons if x.face == 2]
    if faces:
        ls.click(b2, faces[0].rect.center)
    ls.step(4)
    check("chat: a Clawd-face reaction shows on the card and in the chat", b2 in cw.bubbles
          and cw.chat[-1].get("face") == 2, cw.chat[-1:])
    ls.shot("19e_chat_drawer", w)
    ls.key(w, pg.K_ESCAPE)
    check("chat: Esc closes the drawer", not cw.chat_open)
    cb.resign()
    cb.resign()
    ls.step(20)
    check("game: winning brings a little confetti and a cheer", len(cw.fx.parts) > 10 and cw.buddy.act == "cheer")
    ls.shot("20_win_confetti", w)
    ls = Lockstep(1)
    ls.step(int(S.INTRO * 60) + 5)
    c = ls.clients[1]
    check("codex: banter at the start of a bot game", c.bot_say and c.bot_say[0])
    T = c.tb()
    if T["pos"][-1].turn == c.my_side:
        c.turn_t0 = c.now - 30
        ls.step(2)
        check("codex: gets chatty when you think long", c.think_banter and c.buddy.yawned)
    ls.shot("21_codex", 1)


TESTS = [test_perft, test_chess960, test_notation_and_endings, test_engine, test_ratings, test_openings, test_review,
         test_pairing, test_moves, test_draws_resign_flag, test_teams, test_bot_game, test_leaving, test_fuzz, test_client,
         test_client_overview, test_client_teams, test_library, test_my_games, test_viewer, test_rematch, test_960_server,
         test_client_extras, test_storm, test_juice]


def main():
    global SHOTS
    args = sys.argv[1:]
    if args[:1] == ["shots"]:
        SHOTS = args[1] if len(args) > 1 else os.path.join(TMP, "shots")
        os.makedirs(SHOTS, exist_ok=True)
        args = args[2:]
    for t in TESTS:
        if args and not any(o in t.__name__ for o in args):
            continue
        try:
            t()
        except Exception:
            traceback.print_exc()
            check(t.__name__ + " (crashed)", False)
    passed = sum(RESULTS)
    print(f"SUMMARY {passed} / {len(RESULTS)}")
    if SHOTS:
        print("screenshots in", SHOTS)
    else:
        import shutil
        shutil.rmtree(TMP, ignore_errors=True)            # leave nothing behind
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
