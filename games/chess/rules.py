"""rules.py - the rules of chess, shared by the Server (referee), the Client (legal-move hints, review) and the bot.

    pos = Position.from_fen(START)            # or Position.start()
    for m in pos.legal(): ...                 # m = (from_sq, to_sq, promo)   promo: "" or one of "qrbn"
    pos2 = pos.play(m)                        # a new Position (positions are never changed in place)
    san(pos, m)  -> "Nxe5+"                   to_uci(m) -> "g1f3"     from_uci("e7e8q") -> (52, 60, "q")
    status(pos, keys) -> None or (result, why)    result "1-0" / "0-1" / "1/2-1/2"

Squares are 0..63: index = rank * 8 + file, a1 = 0, h1 = 7, a8 = 56. Pieces are FEN letters (white upper case,
black lower case), "." is an empty square. Sides are "w" and "b". Pure Python, no imports from the game.

Chess960 (Fischer Random):
    fen = start_960(n)                        # start position n = 0..959 (Scharnagl numbering, 518 -> START)
    fen = random_960(random.Random())         # a random one
    is_castle(pos, m) -> bool                 castle_squares(pos, m) -> (king_from, king_to, rook_from, rook_to)
    match_move(pos, m) -> the legal move m means (also maps the other castle spelling), or None
Castling rights (`pos.castle`) are "KQkq" letters for standard positions (king on e, rooks on a / h: today's
FENs and keys are unchanged) and Shredder-FEN rook files ("HFhf": white h- and f-rook, black h- and f-rook) for
everything else, i.e. 960. from_fen also reads X-FEN (KQkq meaning the outermost rook). A position is "960" when
its castle field holds file letters (`pos.is960()`). Castling moves are encoded:
    standard: the king's two-square move            e1g1 = (4, 6, "")       san "O-O"
    960:      the king "takes" its own rook          king b1, rook h1: b1h1 = (1, 7, "")   san "O-O" (lichess UCI)
After castling the king / rook stand on g / f (O-O) or c / d (O-O-O). A 960 position whose last rights become
standard-looking (king e, rook a / h) switches to the standard spelling: always use is_castle / castle_squares.
"""

FILES = "abcdefgh"
START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
EMPTY = "."
PROMOS = "qrbn"
ORTHO = ((1, 0), (-1, 0), (0, 1), (0, -1))
DIAG = ((1, 1), (1, -1), (-1, 1), (-1, -1))
KNIGHT_D = ((1, 2), (2, 1), (2, -1), (1, -2), (-1, -2), (-2, -1), (-2, 1), (-1, 2))


def _build():
    rays, knight, king = [], [], []
    for sq in range(64):
        f, r = sq % 8, sq // 8
        rs = {}
        for d in ORTHO + DIAG:
            line, ff, rr = [], f + d[0], r + d[1]
            while 0 <= ff < 8 and 0 <= rr < 8:
                line.append(rr * 8 + ff)
                ff, rr = ff + d[0], rr + d[1]
            rs[d] = tuple(line)
        rays.append(rs)
        knight.append(tuple((r + dr) * 8 + f + df for df, dr in KNIGHT_D if 0 <= f + df < 8 and 0 <= r + dr < 8))
        king.append(tuple((r + dr) * 8 + f + df for df, dr in ORTHO + DIAG if 0 <= f + df < 8 and 0 <= r + dr < 8))
    return rays, knight, king


RAYS, KNIGHT, KING = _build()


def sq_name(sq):
    return FILES[sq % 8] + str(sq // 8 + 1)


def sq_of(name):
    return (int(name[1]) - 1) * 8 + FILES.index(name[0])


def to_uci(m):
    return sq_name(m[0]) + sq_name(m[1]) + (m[2] or "")


def from_uci(s):
    """(from, to, promo) or None when it isn't move-shaped (legality is checked elsewhere)."""
    try:
        s = str(s).strip().lower()
        if len(s) not in (4, 5) or s[0] not in FILES or s[2] not in FILES or s[1] not in "12345678" \
                or s[3] not in "12345678" or (len(s) == 5 and s[4] not in PROMOS):
            return None
        return (sq_of(s[0:2]), sq_of(s[2:4]), s[4:5])
    except (ValueError, IndexError):
        return None


def side_of(piece):
    return "" if piece == EMPTY else ("w" if piece.isupper() else "b")


def other(side):
    return "b" if side == "w" else "w"


def light_square(sq):
    return (sq % 8 + sq // 8) % 2 == 1


STD_RIGHT = {"K": (4, "K", 7, "R"), "Q": (4, "K", 0, "R"), "k": (60, "k", 63, "r"), "q": (60, "k", 56, "r")}


def _canon_castle(b, c):
    """The canonical castling field for board b: "KQkq"-style when every right is standard (king on e, rook in its
    corner), else Shredder-FEN rook files ("HFhf"). Reads KQkq (X-FEN: the outermost rook) and file letters;
    rights with no king / rook to back them are dropped, except that (as always) a K / Q right of a king on e with
    no rook at all on that wing is kept. Standard fields pass as they are (same string, same order)."""
    if not c or (all(ch in "KQkq" for ch in c) and all(b[STD_RIGHT[ch][0]] == STD_RIGHT[ch][1] and
                                                         b[STD_RIGHT[ch][2]] == STD_RIGHT[ch][3] for ch in c)):
        return c
    rights = {}                                       # (side 0/1, wing 0 = king side / 1) -> (rook file, king file)
    for ch in c:
        white = ch.isupper()
        base, king, rook = (0, "K", "R") if white else (56, "k", "r")
        row = b[base:base + 8]
        if king not in row:
            continue
        kf, u = row.index(king), ch.upper()
        if u == "K":
            fs = [f for f in range(7, kf, -1) if row[f] == rook][:1] or ([-7] if kf == 4 else [])
        elif u == "Q":
            fs = [f for f in range(kf) if row[f] == rook][:1] or ([-8] if kf == 4 else [])
        else:
            f = FILES.find(ch.lower())
            fs = [f] if f >= 0 and f != kf and row[f] == rook else []
        for f in fs:
            rights.setdefault((0 if white else 1, 0 if f > kf or f == -7 else 1), (abs(f) % 8 if f < 0 else f, kf))
    std = all(kf == 4 and f == (7 if w == 0 else 0) for (_s, w), (f, kf) in rights.items())
    out = ""
    for (s, w) in sorted(rights):
        if not std and b[s * 56 + rights[(s, w)][0]] != ("R" if s == 0 else "r"):
            continue                                  # a rook-less standard right has no 960 spelling
        ch = ("K", "Q")[w] if std else FILES[rights[(s, w)][0]].upper()
        out += ch if s == 0 else ch.lower()
    return out


class Position:
    __slots__ = ("b", "turn", "castle", "ep", "half", "full")

    def __init__(self, b, turn="w", castle="KQkq", ep=-1, half=0, full=1):
        self.b, self.turn, self.castle, self.ep, self.half, self.full = b, turn, castle, ep, half, full

    @classmethod
    def start(cls):
        return cls.from_fen(START)

    @classmethod
    def from_fen(cls, fen):
        parts = fen.split()
        rows = parts[0].split("/")
        if len(rows) != 8:
            raise ValueError("bad FEN")
        b = [EMPTY] * 64
        for i, row in enumerate(rows):
            r, f = 7 - i, 0
            for ch in row:
                if ch.isdigit():
                    f += int(ch)
                else:
                    if ch.lower() not in "pnbrqk" or f > 7:
                        raise ValueError("bad FEN")
                    b[r * 8 + f] = ch
                    f += 1
        turn = parts[1] if len(parts) > 1 else "w"
        castle = _canon_castle(b, parts[2] if len(parts) > 2 and parts[2] != "-" else "")
        ep = sq_of(parts[3]) if len(parts) > 3 and parts[3] != "-" else -1
        half = int(parts[4]) if len(parts) > 4 else 0
        full = int(parts[5]) if len(parts) > 5 else 1
        return cls(b, turn, castle, ep, half, full)

    def fen(self):
        rows = []
        for r in range(7, -1, -1):
            row, gap = "", 0
            for f in range(8):
                p = self.b[r * 8 + f]
                if p == EMPTY:
                    gap += 1
                else:
                    row += (str(gap) if gap else "") + p
                    gap = 0
            rows.append(row + (str(gap) if gap else ""))
        ep = sq_name(self.ep) if self.ep >= 0 else "-"
        return f"{'/'.join(rows)} {self.turn} {self.castle or '-'} {ep} {self.half} {self.full}"

    def is960(self):
        """Castling rights are written as rook files (a Chess960 position that isn't standard-looking)."""
        return bool(self.castle) and self.castle[0] not in "KQkq"

    def key(self):
        """What makes two positions 'the same' for threefold repetition."""
        return "".join(self.b) + self.turn + self.castle + (str(self.ep) if self.ep >= 0 and self._ep_live() else "")

    def _ep_live(self):
        pawn = "P" if self.turn == "w" else "p"
        return any(self.b[s] == pawn for s in self._pawn_sources(self.ep, self.turn))

    @staticmethod
    def _pawn_sources(sq, side):
        """Squares a pawn of `side` would capture onto `sq` from."""
        f, r = sq % 8, sq // 8
        r0 = r - 1 if side == "w" else r + 1
        if not 0 <= r0 < 8:
            return ()
        return tuple(r0 * 8 + ff for ff in (f - 1, f + 1) if 0 <= ff < 8)

    def king(self, side):
        k = "K" if side == "w" else "k"
        try:
            return self.b.index(k)
        except ValueError:
            return -1

    def attacked(self, sq, by):
        """Is `sq` attacked by side `by`?"""
        b = self.b
        if by == "w":
            pawn, knight, king, rq, bq = "P", "N", "K", "RQ", "BQ"
        else:
            pawn, knight, king, rq, bq = "p", "n", "k", "rq", "bq"
        for s in self._pawn_sources(sq, by):
            if b[s] == pawn:
                return True
        for s in KNIGHT[sq]:
            if b[s] == knight:
                return True
        for s in KING[sq]:
            if b[s] == king:
                return True
        rays = RAYS[sq]
        for d in ORTHO:
            for s in rays[d]:
                p = b[s]
                if p != EMPTY:
                    if p in rq:
                        return True
                    break
        for d in DIAG:
            for s in rays[d]:
                p = b[s]
                if p != EMPTY:
                    if p in bq:
                        return True
                    break
        return False

    def in_check(self, side=None):
        side = side or self.turn
        k = self.king(side)
        return k >= 0 and self.attacked(k, other(side))

    def pseudo(self):
        """Moves that follow the piece rules, ignoring whether they leave the own king in check
        (castling is fully checked here: empty path, not out of / through check)."""
        b, side, out = self.b, self.turn, []
        own = str.isupper if side == "w" else str.islower
        foe = "b" if side == "w" else "w"
        for sq in range(64):
            p = b[sq]
            if p == EMPTY or not own(p):
                continue
            k = p.lower()
            if k == "p":
                self._pawn_moves(sq, side, out)
            elif k == "n":
                for s in KNIGHT[sq]:
                    q = b[s]
                    if q == EMPTY or not own(q):
                        out.append((sq, s, ""))
            elif k == "k":
                for s in KING[sq]:
                    q = b[s]
                    if q == EMPTY or not own(q):
                        out.append((sq, s, ""))
                self._castles(sq, side, foe, out)
            else:
                dirs = ORTHO if k == "r" else DIAG if k == "b" else ORTHO + DIAG
                rays = RAYS[sq]
                for d in dirs:
                    for s in rays[d]:
                        q = b[s]
                        if q == EMPTY:
                            out.append((sq, s, ""))
                        else:
                            if not own(q):
                                out.append((sq, s, ""))
                            break
        return out

    def _pawn_moves(self, sq, side, out):
        b = self.b
        f, r = sq % 8, sq // 8
        step, home, last = (8, 1, 7) if side == "w" else (-8, 6, 0)
        one = sq + step
        if 0 <= one < 64 and b[one] == EMPTY:
            self._add_pawn(sq, one, last, out)
            two = one + step
            if r == home and b[two] == EMPTY:
                out.append((sq, two, ""))
        for df in (-1, 1):
            ff = f + df
            if not 0 <= ff < 8:
                continue
            t = one + df
            if not 0 <= t < 64:
                continue
            q = b[t]
            if (q != EMPTY and side_of(q) != side) or t == self.ep:
                self._add_pawn(sq, t, last, out)

    @staticmethod
    def _add_pawn(fr, to, last, out):
        if to // 8 == last:
            for pr in PROMOS:
                out.append((fr, to, pr))
        else:
            out.append((fr, to, ""))

    def _castles(self, sq, side, foe, out):
        b, c = self.b, self.castle
        if not c:
            return
        if c[0] not in "KQkq":
            return self._castles960(sq, side, foe, out)
        home = 4 if side == "w" else 60
        if sq != home:
            return
        ks, qs, rook = ("K", "Q", "R") if side == "w" else ("k", "q", "r")
        if ks in c and b[home + 3] == rook and b[home + 1] == EMPTY and b[home + 2] == EMPTY:
            if not (self.attacked(home, foe) or self.attacked(home + 1, foe) or self.attacked(home + 2, foe)):
                out.append((home, home + 2, ""))
        if qs in c and b[home - 4] == rook and b[home - 1] == EMPTY and b[home - 2] == EMPTY \
                and b[home - 3] == EMPTY:
            if not (self.attacked(home, foe) or self.attacked(home - 1, foe) or self.attacked(home - 2, foe)):
                out.append((home, home - 2, ""))

    def _castles960(self, sq, side, foe, out):
        """960 castling, encoded as the king moving onto its own rook: every square the king and rook cross or land
        on is empty (but for those two), and the king doesn't start, pass or land on an attacked square."""
        b, white = self.b, side == "w"
        base, rook = (0, "R") if white else (56, "r")
        if sq // 8 != base // 8:
            return
        for ch in self.castle:
            if ch.isupper() != white:
                continue
            rf = base + FILES.index(ch.lower())
            if b[rf] != rook:
                continue
            kt, rt = (base + 6, base + 5) if rf > sq else (base + 2, base + 3)
            if any(b[s] != EMPTY and s != sq and s != rf
                   for s in list(range(min(sq, kt), max(sq, kt) + 1)) + list(range(min(rf, rt), max(rf, rt) + 1))):
                continue
            if any(self.attacked(s, foe) for s in range(min(sq, kt), max(sq, kt) + 1)):
                continue
            out.append((sq, rf, ""))

    def legal(self):
        side, foe, out = self.turn, other(self.turn), []
        for m in self.pseudo():
            nxt = self.play(m)
            k = nxt.king(side)
            if k >= 0 and not nxt.attacked(k, foe):
                out.append(m)
        return out

    def is_legal(self, m):
        return m in self.legal()

    def is_capture(self, m):
        p, q = self.b[m[0]], self.b[m[1]]
        if q != EMPTY:
            return q.isupper() != p.isupper()              # a 960 castle "takes" its own rook: not a capture
        return p in "Pp" and m[1] == self.ep

    def play(self, m):
        """The position after move m (assumed legal or at least pseudo-legal)."""
        fr, to, pr = m
        b = list(self.b)
        p = b[fr]
        side = self.turn
        captured = b[to]
        k = p.lower()
        ep = -1
        if k == "k" and captured == ("R" if side == "w" else "r"):    # 960 castling: the king "takes" its rook
            base = fr - fr % 8
            b[fr] = b[to] = EMPTY
            if to > fr:
                b[base + 6], b[base + 5] = p, captured
            else:
                b[base + 2], b[base + 3] = p, captured
            captured = EMPTY
            k = "castled"                                     # skip the standard castling below
        else:
            b[to], b[fr] = p, EMPTY
        if k == "p":
            if to == self.ep and captured == EMPTY:           # en passant: the pawn taken sits behind
                b[to - 8 if side == "w" else to + 8] = EMPTY
                captured = "p"
            if abs(to - fr) == 16:
                ep = (fr + to) // 2
            if pr:
                b[to] = pr.upper() if side == "w" else pr
        elif k == "k" and abs(to - fr) == 2:                 # castling: the rook jumps over
            if to > fr:
                b[fr + 1], b[fr + 3] = b[fr + 3], EMPTY
            else:
                b[fr - 1], b[fr - 4] = b[fr - 4], EMPTY
        c = self.castle
        if c and c[0] not in "KQkq":                          # 960 rights: drop the moved king's / touched rooks'
            out = "".join(ch for ch in c if not ((p == ("K" if ch.isupper() else "k"))
                                                 or (ch.isupper() and FILES.index(ch.lower()) in (fr, to))
                                                 or (ch.islower() and 56 + FILES.index(ch) in (fr, to))))
            c = c if out == c else _canon_castle(b, out)
        elif c:
            for sq, lose in ((4, "KQ"), (60, "kq"), (0, "Q"), (7, "K"), (56, "q"), (63, "k")):
                if fr == sq or to == sq:
                    for ch in lose:
                        c = c.replace(ch, "")
        half = 0 if (k == "p" or captured != EMPTY) else self.half + 1
        full = self.full + (1 if side == "b" else 0)
        return Position(b, other(side), c, ep, half, full)


# ---------------------------------------------------------------- notation & game end

LETTER = {"n": "N", "b": "B", "r": "R", "q": "Q", "k": "K"}


def san(pos, m, legal=None):
    """Standard algebraic notation of a legal move, with + / #."""
    fr, to, pr = m
    p = pos.b[fr].lower()
    if p == "k" and is_castle(pos, m):
        s = "O-O" if to > fr else "O-O-O"
    else:
        cap = pos.is_capture(m)
        if p == "p":
            s = (FILES[fr % 8] + "x" if cap else "") + sq_name(to) + ("=" + pr.upper() if pr else "")
        else:
            legal = legal if legal is not None else pos.legal()
            rivals = [o for o in legal if o[1] == to and o[0] != fr and pos.b[o[0]] == pos.b[fr]]
            dis = ""
            if rivals:
                if all(o[0] % 8 != fr % 8 for o in rivals):
                    dis = FILES[fr % 8]
                elif all(o[0] // 8 != fr // 8 for o in rivals):
                    dis = str(fr // 8 + 1)
                else:
                    dis = sq_name(fr)
            s = LETTER[p] + dis + ("x" if cap else "") + sq_name(to)
    nxt = pos.play(m)
    if nxt.in_check():
        s += "#" if not nxt.legal() else "+"
    return s


def parse_san(pos, text, legal=None):
    """The legal move written as SAN ("Nf3", "exd5", "O-O", "e8=Q+"), or None."""
    want = text.strip().rstrip("+#!?").replace("0-0-0", "O-O-O").replace("0-0", "O-O")
    legal = legal if legal is not None else pos.legal()
    for m in legal:
        if san(pos, m, legal).rstrip("+#") == want:
            return m
    return None


def is_castle(pos, m):
    """Is m a castling move (the king's two-square move in standard positions, king onto own rook in 960)?"""
    fr, to = m[0], m[1]
    p, q = pos.b[fr], pos.b[to]
    if p != "K" and p != "k":
        return False
    if q != EMPTY:
        return q == ("R" if p == "K" else "r")
    return abs(to - fr) == 2 and fr // 8 == to // 8 and not pos.is960()


def castle_squares(pos, m):
    """(king_from, king_to, rook_from, rook_to) of a castling move, or None when m isn't one."""
    if not is_castle(pos, m):
        return None
    fr, to = m[0], m[1]
    base, ks = fr - fr % 8, to > fr
    rook = to if pos.b[to] != EMPTY else (fr + 3 if ks else fr - 4)
    return (fr, base + (6 if ks else 2), rook, base + (5 if ks else 3))


def match_move(pos, m, legal=None):
    """The legal move m means, or None. Besides m itself, a king move onto a castling destination (g1 / c1) or
    onto its castling rook means that castle, in either encoding (a normal king move to that square wins)."""
    legal = legal if legal is not None else pos.legal()
    if m is None:
        return None
    m = (m[0], m[1], m[2] or "")
    if m in legal:
        return m
    if pos.b[m[0]] in "Kk":
        for o in legal:
            sq = castle_squares(pos, o) if o[0] == m[0] else None
            if sq and m[1] in (sq[1], sq[2]):
                return o
    return None


def start_960(n):
    """FEN of Chess960 start position n (0..959, Scharnagl numbering; 518 is the normal START)."""
    n, row = int(n) % 960, [""] * 8
    row[n % 4 * 2 + 1] = "B"                          # light-squared bishop: b, d, f, h
    n //= 4
    row[n % 4 * 2] = "B"                              # dark-squared bishop: a, c, e, g
    n //= 4
    free = [f for f in range(8) if not row[f]]
    row[free[n % 6]] = "Q"
    n //= 6
    free = [f for f in range(8) if not row[f]]
    for i in KNIGHTS_960[n]:
        row[free[i]] = "N"
    for f, p in zip([f for f in range(8) if not row[f]], "RKR"):
        row[f] = p
    w = "".join(row)
    b = [EMPTY] * 64
    b[0:8], b[56:64] = list(w), list(w.lower())
    return f"{w.lower()}/pppppppp/8/8/8/8/PPPPPPPP/{w} w {_canon_castle(b, 'KQkq')} - 0 1"


KNIGHTS_960 = ((0, 1), (0, 2), (0, 3), (0, 4), (1, 2), (1, 3), (1, 4), (2, 3), (2, 4), (3, 4))


def random_960(rng):
    """FEN of a random Chess960 start position (rng: a random.Random)."""
    return start_960(rng.randrange(960))


def material(pos):
    """{piece letter: count} of what's on the board."""
    out = {}
    for p in pos.b:
        if p != EMPTY:
            out[p] = out.get(p, 0) + 1
    return out


def can_mate(pos, side):
    """False when `side` has too little left to ever checkmate (a lone king, or king + one knight / bishop)."""
    pieces = [p.lower() for p in pos.b if p != EMPTY and side_of(p) == side and p.lower() != "k"]
    if not pieces:
        return False
    return not (len(pieces) == 1 and pieces[0] in "nb")


def insufficient(pos):
    """Neither side can checkmate: K v K, K+minor v K, or only bishops all on one square colour."""
    rest = [(sq, p.lower()) for sq, p in enumerate(pos.b) if p != EMPTY and p.lower() != "k"]
    if not rest:
        return True
    if len(rest) == 1 and rest[0][1] in "nb":
        return True
    if all(k == "b" for _sq, k in rest):
        return len({light_square(sq) for sq, _k in rest}) == 1
    return False


def status(pos, keys=None, legal=None):
    """None while the game goes on, else (result, why). keys: repetition keys of every position so far."""
    legal = legal if legal is not None else pos.legal()
    if not legal:
        if pos.in_check():
            return ("0-1" if pos.turn == "w" else "1-0", "checkmate")
        return ("1/2-1/2", "stalemate")
    if insufficient(pos):
        return ("1/2-1/2", "insufficient material")
    if pos.half >= 100:
        return ("1/2-1/2", "fifty-move rule")
    if keys and keys.count(pos.key()) >= 3:
        return ("1/2-1/2", "threefold repetition")
    return None


def replay(ucis, fen=START):
    """Positions after each move of a game: [start, after 1st, ...]. Stops at the first illegal move.
    Castles may be spelled either way (e1g1 or e1h1; 960: king onto rook or onto its g / c destination)."""
    pos = Position.from_fen(fen)
    out = [pos]
    for u in ucis:
        m = match_move(pos, from_uci(u))
        if m is None:
            break
        pos = pos.play(m)
        out.append(pos)
    return out
