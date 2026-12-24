"""review.py - Clawd's game review: every move graded (book / brilliant / great / best / excellent / good /
inaccuracy / miss / mistake / blunder), accuracy per player, the opening's name and idea, and a coach's tip on the moves that mattered.

    rv = Review(ucis, fen=START).start()  # analyses in a daemon thread; rv.done, rv.progress (0..1)
    rv.moves[i]                         # filled in as the analysis goes: {"san", "cls", "best", "tip", ...}
    rv.summary()                        # accuracy, counts, opening, key moments (once rv.done)

Engine: Stockfish when one is installed (on PATH, or stockfish*.exe in %APPDATA%\\Clawd), else Codex (engine.py).
Grades use the drop in winning chances, the way the big sites do. On top of that: brilliant = a best move that
leaves a piece en prise (a sacrifice) and doesn't lose; great = the best move right after the opponent's mistake
(punishing it); miss = an inaccuracy or mistake right after the opponent's mistake (the chance was there). Standard library only. Never raises.
"""
import glob
import math
import os
import re
import shutil
import subprocess
import threading
import time

from games.common import APP_DIR, log

from . import engine, openings
from .rules import EMPTY, START, Position, other, replay, san, sq_name, to_uci, from_uci

GRADES = ("book", "brilliant", "great", "best", "excellent", "good", "inaccuracy", "miss", "mistake", "blunder")
SYMBOL = {"book": "", "brilliant": "!!", "great": "!", "best": "⭐", "excellent": "", "good": "", "inaccuracy": "?!",
          "miss": "✕", "mistake": "?", "blunder": "??"}
GRADE_COLOR = {"book": (180, 150, 110), "brilliant": (38, 194, 196), "great": (92, 140, 220), "best": (129, 196, 96),
               "excellent": (96, 186, 160), "good": (165, 190, 150), "inaccuracy": (240, 200, 80),
               "miss": (238, 120, 110), "mistake": (240, 140, 60), "blunder": (232, 72, 64)}
GRADE_NAME = {"book": "Book", "brilliant": "Brilliant", "great": "Great", "best": "Best", "excellent": "Excellent",
              "good": "Good", "inaccuracy": "Inaccuracy", "miss": "Miss", "mistake": "Mistake", "blunder": "Blunder"}
NAMES = {"p": "pawn", "n": "knight", "b": "bishop", "r": "rook", "q": "queen", "k": "king"}
VALUE = {"p": 1, "n": 3, "b": 3, "r": 5, "q": 9, "k": 0}
CP_CAP = 1500


def win_pct(cp):
    """Winning chances (0..100) for a centipawn score, the lichess curve."""
    cp = max(-CP_CAP, min(CP_CAP, cp))
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * cp)) - 1)


def move_accuracy(before, after):
    """0..100 from the drop in winning chances (the mover's point of view)."""
    return max(0.0, min(100.0, 103.1668 * math.exp(-0.04354 * max(0.0, before - after)) - 3.1669))


def grade(drop, best_played):
    if best_played:
        return "best"
    if drop < 2:
        return "excellent"
    if drop < 5:
        return "good"
    if drop < 10:
        return "inaccuracy"
    if drop < 20:
        return "mistake"
    return "blunder"


# ---------------------------------------------------------------- engines

class Stockfish:
    """A tiny UCI driver. find() returns one or None."""

    def __init__(self, path):
        flags = 0x08000000 if os.name == "nt" else 0              # CREATE_NO_WINDOW
        self.p = subprocess.Popen([path], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  text=True, bufsize=1, creationflags=flags)
        self.cmd("uci")
        self.wait("uciok")
        self.cmd("isready")
        self.wait("readyok")

    @staticmethod
    def find():
        cands = [shutil.which("stockfish")] + glob.glob(os.path.join(APP_DIR, "stockfish*.exe")) + \
            glob.glob(os.path.join(APP_DIR, "stockfish", "*.exe"))
        for c in cands:
            if c and os.path.isfile(c):
                try:
                    return Stockfish(c)
                except Exception as e:
                    log(f"stockfish {c}: {e!r}")
        return None

    def cmd(self, s):
        self.p.stdin.write(s + "\n")
        self.p.stdin.flush()

    def wait(self, word, timeout=8.0):
        end = time.time() + timeout
        lines = []
        while time.time() < end:
            line = self.p.stdout.readline()
            if not line:
                break
            lines.append(line.strip())
            if line.startswith(word):
                return lines
        raise TimeoutError(word)

    def analyse(self, pos, ms=150):
        """(score for the side to move in centipawns, best move) like engine.analyse."""
        self.cmd("position fen " + pos.fen())
        self.cmd(f"go movetime {ms}")
        score, best = 0, None
        for line in self.wait("bestmove", ms / 1000 + 5):
            m = re.search(r"score (cp|mate) (-?\d+)", line)
            if m:
                v = int(m.group(2))
                score = v if m.group(1) == "cp" else (engine.MATE - abs(v)) * (1 if v > 0 else -1)
            if line.startswith("bestmove"):
                best = from_uci(line.split()[1]) if len(line.split()) > 1 else None
        return score, best

    def close(self):
        try:
            self.cmd("quit")
            self.p.wait(1)
        except Exception:
            try:
                self.p.kill()
            except Exception:
                pass


def _cp(score):
    """Engine score -> centipawns we can grade with (mates become huge, then capped)."""
    if abs(score) >= engine.MATE - 500:
        return CP_CAP * (1 if score > 0 else -1)
    return score


# ---------------------------------------------------------------- coach tips

def hanging_after(pos_after, sq):
    """True when the piece on sq can be taken for free (attacked, undefended) in pos_after."""
    p = pos_after.b[sq]
    if p == EMPTY or p.lower() == "k":
        return False
    own = "w" if p.isupper() else "b"
    foe = other(own)
    if not pos_after.attacked(sq, foe):
        return False
    # defended? flip the piece's colour and ask whether its own side attacks the square
    flipped = list(pos_after.b)
    flipped[sq] = p.swapcase()
    return not Position(flipped, own, "", -1, 0, 1).attacked(sq, own)


def tip_for(pos, m, best, cls, ply):
    """One short coach line in Clawd's voice for an interesting move, or ""."""
    try:
        mover = pos.turn
        p = pos.b[m[0]].lower()
        after = pos.play(m)
        if best and best != m:
            bafter = pos.play(best)
            if bafter.in_check() and not bafter.legal():
                return f"There was mate in one: {san(pos, best)}! Always check every check."
            tgt = pos.b[best[1]]
            got = pos.b[m[1]]
            if tgt != EMPTY and VALUE[tgt.lower()] >= 3 and (got == EMPTY or VALUE[got.lower()] < VALUE[tgt.lower()]) \
                    and cls in ("mistake", "blunder"):
                return f"You could have taken the {NAMES[tgt.lower()]} on {sq_name(best[1])} with {san(pos, best)}."
        if cls in ("mistake", "blunder"):
            for reply in after.legal():
                nxt = after.play(reply)
                if nxt.in_check() and not nxt.legal():
                    return f"This allows mate in one: {san(after, reply)}." + \
                        (f" {san(pos, best)} kept you safe." if best and best != m else "")
            if hanging_after(after, m[1]) and p != "p":
                return f"That {NAMES[p]} on {sq_name(m[1])} was left hanging - nothing protected it."
            for sq in range(64):
                q = after.b[sq]
                if q != EMPTY and (q.isupper() == (mover == "w")) and q.lower() in "qr" and hanging_after(after, sq):
                    return f"Careful: this left your {NAMES[q.lower()]} on {sq_name(sq)} undefended."
            if best:
                return f"Better was {san(pos, best)}."
        if ply < 16:
            if p == "q" and ply < 10 and cls not in ("best", "book", "excellent"):
                return "Bringing the queen out early lets the other side gain time by chasing it."
            if p == "n" and m[1] % 8 in (0, 7) and cls not in ("best", "book"):
                return "A knight on the rim is dim: from the edge it controls half as many squares."
        if 18 <= ply <= 26 and p != "k":
            k = pos.king(mover)
            home = 4 if mover == "w" else 60
            rights = ("K", "Q") if mover == "w" else ("k", "q")
            if k == home and any(r in pos.castle for r in rights):
                return "Your king is still in the centre. Castling early tucks it away and connects the rooks."
        if cls == "best" and not pos.is_capture(m) and after.in_check():
            return "Nice! A check that was also the best move."
    except Exception:
        pass
    return ""


# ---------------------------------------------------------------- the review

class Review:
    def __init__(self, ucis, secs=0.35, fen=START):
        self.positions = replay(ucis, fen)
        self.fen = fen
        self.ucis = [to_uci(self._move(i)) for i in range(len(self.positions) - 1)]
        self.secs = secs
        self.moves = []                  # filled while analysing
        self.evals = []                  # white's point of view, one per position
        self.progress = 0.0
        self.done = False
        self.engine_name = "Codex"
        self.cancelled = False
        self.book = openings.book()
        self.opening = None
        self.left_book = 0

    def _move(self, i):
        a, b = self.positions[i], self.positions[i + 1]
        for m in a.legal():
            if a.play(m).b == b.b:
                return m
        return None

    def start(self):
        threading.Thread(target=self.run, daemon=True, name="chess-review").start()
        return self

    def cancel(self):
        self.cancelled = True

    def run(self):
        sf = None
        try:
            if self.fen == START:                    # no opening book for Chess960
                self.opening = self.book.name_at(self.positions)
                self.left_book = self.book.book_plies(self.positions)
            sf = Stockfish.find()
            if sf:
                self.engine_name = "Stockfish"
            n = len(self.positions)
            best_moves = []
            for i, pos in enumerate(self.positions):
                if self.cancelled:
                    return
                if sf:
                    score, best = sf.analyse(pos, 150)
                else:
                    score, best = engine.analyse(pos, self.secs, polite=True)
                white = score if pos.turn == "w" else -score
                self.evals.append(_cp(white))
                best_moves.append(best)
                if i > 0:
                    self._grade(i - 1, best_moves[i - 1])
                self.progress = (i + 1) / n
        except Exception:
            import traceback
            log("chess review: " + traceback.format_exc())
        finally:
            if sf:
                sf.close()
            self.done = True

    def _grade(self, i, best):
        pos, m = self.positions[i], self._move(i)
        mover = pos.turn
        sign = 1 if mover == "w" else -1
        before, after = win_pct(sign * self.evals[i]), win_pct(sign * self.evals[i + 1])
        drop = max(0.0, before - after)
        book = i < self.left_book
        cls = "book" if book else grade(drop, best == m)
        prev = self.moves[i - 1]["cls"] if i > 0 and len(self.moves) >= i else ""
        if cls in ("best", "excellent") and after >= 40 and self._sacrifice(pos, m):
            cls = "brilliant"
        elif cls == "best" and prev in ("mistake", "blunder"):
            cls = "great"
        elif cls in ("inaccuracy", "mistake") and prev in ("mistake", "blunder"):
            cls = "miss"
        acc = 100.0 if book else move_accuracy(before, after)
        entry = {"ply": i, "side": mover, "san": san(pos, m), "uci": to_uci(m), "cls": cls, "drop": round(drop, 1),
                 "acc": acc, "best": san(pos, best) if best and best != m else "",
                 "best_uci": to_uci(best) if best and best != m else "",
                 "eval": self.evals[i + 1], "tip": ""}
        if not book:
            entry["tip"] = tip_for(pos, m, best, cls, i)
        self.moves.append(entry)

    def _sacrifice(self, pos, m):
        """The move leaves a knight or bigger hanging (on its new square, or one it uncovered) for less back."""
        after = pos.play(m)
        got = VALUE.get(pos.b[m[1]].lower(), 0) if pos.is_capture(m) and pos.b[m[1]] != EMPTY else 0
        for sq in range(64):
            p = after.b[sq]
            if p != EMPTY and (p.isupper() == (pos.turn == "w")) and VALUE[p.lower()] >= 3 \
                    and VALUE[p.lower()] > got and hanging_after(after, sq) \
                    and not (pos.b[sq] == p and hanging_after(pos, sq)):      # it hung already: not a choice
                return True
        return False

    def summary(self):
        acc = {}
        counts = {"w": {g: 0 for g in GRADES}, "b": {g: 0 for g in GRADES}}
        for side in "wb":
            ms = [e for e in self.moves if e["side"] == side]
            for e in ms:
                counts[side][e["cls"]] += 1
            acc[side] = round(sum(e["acc"] for e in ms) / len(ms), 1) if ms else None
        swings = sorted((e for e in self.moves if e["cls"] in ("mistake", "blunder", "miss")), key=lambda e: -e["drop"])[:3]
        name = self.opening[2] if self.opening else ""
        return {"accuracy": acc, "counts": counts, "opening": self.opening, "idea": openings.idea(name) if name else "",
                "left_book": self.left_book, "key": [e["ply"] for e in swings], "engine": self.engine_name}

    def lines(self, ply):
        """What Clawd says about move `ply` (a list of short lines), for the review panel."""
        if ply >= len(self.moves):
            return ["Thinking about this one..."]
        e = self.moves[ply]
        num = f"{ply // 2 + 1}{'.' if e['side'] == 'w' else '...'}{e['san']}"
        out = []
        if e["cls"] == "book":
            hit = self.book.lookup(self.positions[ply + 1])
            if hit:
                out.append(f"{num} is a book move: {hit[1]} ({hit[0]}).")
            else:
                out.append(f"{num} is still known opening theory.")
        else:
            label = {"best": "the best move", "excellent": "excellent", "good": "a good move",
                     "inaccuracy": "an inaccuracy", "mistake": "a mistake", "blunder": "a blunder",
                     "brilliant": "brilliant!! A real sacrifice", "great": "a great move, punishing the slip",
                     "miss": "a missed chance: the last move was a slip you could punish"}[e["cls"]]
            say_best = e["best"] and e["cls"] not in ("best", "excellent", "good", "brilliant", "great") \
                and e["best"] not in e["tip"]
            out.append(f"{num} is {label}." + (f" Best was {e['best']}." if say_best else ""))
        if ply + 1 == self.left_book and self.opening:
            out.append(f"That's the end of known theory for the {openings.family(self.opening[2])}.")
        if e["tip"]:
            out.append(e["tip"])
        return out
