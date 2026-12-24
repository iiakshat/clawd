"""engine.py - Codex, the chess bot: alpha-beta search with quiescence, piece-square tables and a time limit.

    m = best_move(pos, skill="normal")            # blocks for up to SKILLS[skill]["time"] seconds
    job = Think(pos, "hard"); job.start()         # the same in a daemon thread: poll job.done / job.move

Skills: easy (shallow and sloppy), normal (sees tactics a few moves deep), hard (deeper, no randomness).
Pure Python, standard library only. Never raises: a broken search falls back to a random legal move.
"""
import random
import threading
import time

from .rules import EMPTY, Position

VAL = {"p": 100, "n": 320, "b": 330, "r": 500, "q": 900, "k": 0}
MATE = 100000

# piece-square tables, white's view, a1 = index 0 (rank 1 first). Black reads them mirrored.
_PST_TXT = {
    "p": """ 0  0  0  0  0  0  0  0
             5 10 10 -20 -20 10 10  5
             5 -5 -10  0  0 -10 -5  5
             0  0  0 20 20  0  0  0
             5  5 10 25 25 10  5  5
            10 10 20 30 30 20 10 10
            50 50 50 50 50 50 50 50
             0  0  0  0  0  0  0  0""",
    "n": """-50 -40 -30 -30 -30 -30 -40 -50
            -40 -20  0  5  5  0 -20 -40
            -30  5 10 15 15 10  5 -30
            -30  0 15 20 20 15  0 -30
            -30  5 15 20 20 15  5 -30
            -30  0 10 15 15 10  0 -30
            -40 -20  0  0  0  0 -20 -40
            -50 -40 -30 -30 -30 -30 -40 -50""",
    "b": """-20 -10 -10 -10 -10 -10 -10 -20
            -10  5  0  0  0  0  5 -10
            -10 10 10 10 10 10 10 -10
            -10  0 10 10 10 10  0 -10
            -10  5  5 10 10  5  5 -10
            -10  0  5 10 10  5  0 -10
            -10  0  0  0  0  0  0 -10
            -20 -10 -10 -10 -10 -10 -10 -20""",
    "r": """ 0  0  0  5  5  0  0  0
            -5  0  0  0  0  0  0 -5
            -5  0  0  0  0  0  0 -5
            -5  0  0  0  0  0  0 -5
            -5  0  0  0  0  0  0 -5
            -5  0  0  0  0  0  0 -5
             5 10 10 10 10 10 10  5
             0  0  0  0  0  0  0  0""",
    "q": """-20 -10 -10 -5 -5 -10 -10 -20
            -10  0  5  0  0  0  0 -10
            -10  5  5  5  5  5  0 -10
             0  0  5  5  5  5  0 -5
            -5  0  5  5  5  5  0 -5
            -10  0  5  5  5  5  0 -10
            -10  0  0  0  0  0  0 -10
            -20 -10 -10 -5 -5 -10 -10 -20""",
    "k": """ 20 30 10  0  0 10 30 20
             20 20  0  0  0  0 20 20
            -10 -20 -20 -20 -20 -20 -20 -10
            -20 -30 -30 -40 -40 -30 -30 -20
            -30 -40 -40 -50 -50 -40 -40 -30
            -30 -40 -40 -50 -50 -40 -40 -30
            -30 -40 -40 -50 -50 -40 -40 -30
            -30 -40 -40 -50 -50 -40 -40 -30""",
    "k_end": """-50 -30 -30 -30 -30 -30 -30 -50
                -30 -30  0  0  0  0 -30 -30
                -30 -10 20 30 30 20 -10 -30
                -30 -10 30 40 40 30 -10 -30
                -30 -10 30 40 40 30 -10 -30
                -30 -10 20 30 30 20 -10 -30
                -30 -20 -10  0  0 -10 -20 -30
                -50 -40 -30 -20 -20 -30 -40 -50""",
}
PST = {k: [int(x) for x in v.split()] for k, v in _PST_TXT.items()}
assert all(len(v) == 64 for v in PST.values())

SKILLS = {
    "easy": {"depth": 1, "time": 0.4, "noise": 140, "blunder": 0.18, "quiesce": False},
    "normal": {"depth": 3, "time": 1.2, "noise": 25, "blunder": 0.0, "quiesce": True},
    "hard": {"depth": 6, "time": 2.8, "noise": 0, "blunder": 0.0, "quiesce": True},
}
BOT_NAMES = {"easy": "Codex (easy)", "normal": "Codex", "hard": "Codex (hard)"}


class Timeout(Exception):
    pass


def evaluate(pos):
    """Score in centipawns from the side to move's point of view."""
    b = pos.b
    queens = sum(1 for p in b if p in "Qq")
    minors = sum(1 for p in b if p in "NBRnbr")
    endgame = queens == 0 or (queens <= 2 and minors <= 2)
    score = 0
    wb = bb = 0
    for sq in range(64):
        p = b[sq]
        if p == EMPTY:
            continue
        k = p.lower()
        table = PST["k_end"] if (k == "k" and endgame) else PST[k]
        if p.isupper():
            score += VAL[k] + table[sq]
            wb += k == "b"
        else:
            score -= VAL[k] + table[sq ^ 56]          # mirror the rank for black
            bb += k == "b"
    score += 30 if wb >= 2 else 0                     # the bishop pair
    score -= 30 if bb >= 2 else 0
    return score if pos.turn == "w" else -score


def _order(pos, moves):
    b = pos.b

    def key(m):
        v = b[m[1]]
        s = 0
        if v != EMPTY:
            s += 10 * VAL[v.lower()] - VAL[b[m[0]].lower()] // 10 + 1000
        if m[2]:
            s += VAL[m[2]] + 900
        return -s
    return sorted(moves, key=key)


POLITE_WORK, POLITE_REST = 0.0015, 0.002   # s: in a thread, think 1.5 ms, then let the game's threads run


class Search:
    def __init__(self, deadline, quiesce=True, polite=False):
        self.deadline, self.quiesce, self.nodes = deadline, quiesce, 0
        self.polite = polite
        self.slice = time.perf_counter() + POLITE_WORK

    def tick(self):
        self.nodes += 1
        if self.nodes & 63 == 0:
            now = time.perf_counter()
            if now > self.deadline:
                raise Timeout()
            if self.polite and now > self.slice:
                # Python threads share one interpreter lock: a busy search would halve the frame rate of
                # the window (and the host's room thread). Resting a moment hands the lock straight over.
                time.sleep(POLITE_REST)
                self.slice = time.perf_counter() + POLITE_WORK

    def qsearch(self, pos, alpha, beta, depth=0):
        self.tick()
        stand = evaluate(pos)
        if stand >= beta or depth > 6:
            return stand
        alpha = max(alpha, stand)
        side, foe = pos.turn, ("b" if pos.turn == "w" else "w")
        caps = [m for m in pos.pseudo() if pos.is_capture(m) or m[2] == "q"]
        for m in _order(pos, caps):
            nxt = pos.play(m)
            k = nxt.king(side)
            if k < 0 or nxt.attacked(k, foe):
                continue
            s = -self.qsearch(nxt, -beta, -alpha, depth + 1)
            if s >= beta:
                return s
            alpha = max(alpha, s)
        return alpha

    def negamax(self, pos, depth, alpha, beta, ply):
        self.tick()
        if depth <= 0:
            return self.qsearch(pos, alpha, beta) if self.quiesce else evaluate(pos)
        side, foe = pos.turn, ("b" if pos.turn == "w" else "w")
        best, any_legal = -MATE * 2, False
        for m in _order(pos, pos.pseudo()):
            nxt = pos.play(m)
            k = nxt.king(side)
            if k < 0 or nxt.attacked(k, foe):
                continue
            any_legal = True
            s = -self.negamax(nxt, depth - 1, -beta, -alpha, ply + 1)
            if s > best:
                best = s
            if s > alpha:
                alpha = s
            if alpha >= beta:
                break
        if not any_legal:
            return -MATE + ply if pos.in_check() else 0
        if pos.half >= 100:
            return 0
        return best

    def root(self, pos, moves, depth):
        """[(score, move)] for every root move at this depth, best first."""
        scored = []
        alpha = -MATE * 2
        for m in moves:
            s = -self.negamax(pos.play(m), depth - 1, -MATE * 2, -alpha + 1, 1)
            scored.append((s, m))
            alpha = max(alpha, s - 200)       # keep a window wide enough to rank near-equal moves for the noise
        scored.sort(key=lambda t: -t[0])
        return scored


def best_move(pos, skill="normal", rng=None, history=None, polite=False):
    """A move for the side to move, or None if there is none. history: repetition keys (to dodge draws when ahead).
    polite: running in a background thread next to a game (see Search)."""
    rng = rng or random.Random()
    cfg = SKILLS.get(skill, SKILLS["normal"])
    try:
        moves = pos.legal()
        if not moves:
            return None
        if len(moves) == 1:
            return moves[0]
        if cfg["blunder"] and rng.random() < cfg["blunder"]:
            return rng.choice(moves)
        search = Search(time.perf_counter() + cfg["time"], cfg["quiesce"], polite)
        ranked = [(0, m) for m in _order(pos, moves)]
        for depth in range(1, cfg["depth"] + 1):
            try:
                ranked = search.root(pos, [m for _s, m in ranked], depth)
            except Timeout:
                break
            if ranked and ranked[0][0] >= MATE - 100:      # found a mate: no need to look further
                break
        if history and ranked and ranked[0][0] > 150:       # winning: don't walk into a threefold draw
            fresh = [(s, m) for s, m in ranked if history.count(pos.play(m).key()) < 2]
            ranked = fresh or ranked
        top = ranked[0][0]
        pool = [m for s, m in ranked if s >= top - cfg["noise"]] if cfg["noise"] else [ranked[0][1]]
        return rng.choice(pool)
    except Exception:
        try:
            moves = pos.legal()
            return rng.choice(moves) if moves else None
        except Exception:
            return None


def analyse(pos, secs=0.35, depth=4, polite=False):
    """(score, best move) for the side to move, searched for about `secs`. Mates score +-(MATE - plies)."""
    moves = pos.legal()
    if not moves:
        return (-MATE if pos.in_check() else 0), None
    search = Search(time.perf_counter() + secs, True, polite)
    ranked = [(evaluate(pos), m) for m in _order(pos, moves)]
    for d in range(1, depth + 1):
        try:
            got = search.root(pos, [m for _s, m in ranked], d)
        except Timeout:
            break
        ranked = got
        if ranked[0][0] >= MATE - 100:
            break
    return ranked[0][0], ranked[0][1]


class Think:
    """best_move() in a daemon thread, so the room thread never waits for the bot."""

    def __init__(self, pos, skill, history=None, seed=None):
        self.pos = Position(list(pos.b), pos.turn, pos.castle, pos.ep, pos.half, pos.full)
        self.skill, self.history = skill, list(history or [])
        self.rng = random.Random(seed)
        self.move = None
        self.done = False

    def run(self):
        try:
            self.move = best_move(self.pos, self.skill, self.rng, self.history, polite=True)
        finally:
            self.done = True

    def start(self):
        threading.Thread(target=self.run, daemon=True, name="chess-bot").start()
        return self
