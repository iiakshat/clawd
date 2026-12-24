"""openings.py - Clawd's opening knowledge: ~3,900 named openings (ECO codes) and the big ideas behind the main ones.

    book = Book()                              # loads openings.tsv lazily (well under a second)
    book.name_at(positions)  -> (ply, eco, name) of the deepest named position reached, or None
    book.in_book(pos)        -> True when this position is a known opening line
    idea(name)               -> one or two sentences on what the opening is about (or "")

Positions match by board + side to move + castling + en passant, so transpositions are recognised too.
The data is lichess-org/chess-openings (CC0). The ideas are short summaries written for Clawd.
"""
import os

from games.common import log, resource

from .rules import Position, from_uci

# what each family is about, matched against the start of the opening's name (longest prefix wins)
IDEAS = {
    "Sicilian Defense": "Black answers 1.e4 with ...c5, fighting for d4 from the side. Unbalanced and sharp: "
                        "Black usually gets the queenside, White attacks the king.",
    "Sicilian Defense: Najdorf": "The Najdorf's ...a6 keeps every option open: ...e5 or ...e6, a queenside push "
                                 "with ...b5. One of the richest lines in chess.",
    "Sicilian Defense: Dragon": "The Dragon fianchettoes the bishop on g7 to breathe fire down the long diagonal. "
                                "Expect opposite-side castling and races.",
    "French Defense": "...e6 then ...d5: a solid pawn chain. Black's light-squared bishop is the problem piece; "
                      "Black strikes back with ...c5 and ...f6.",
    "Caro-Kann Defense": "...c6 then ...d5: like the French, but the light-squared bishop gets out first. "
                         "Rock solid, great endgames for Black.",
    "Ruy Lopez": "Bb5 pressures the knight that defends e5. A slow, strategic battle for the centre that has "
                 "been tested at the top for centuries.",
    "Italian Game": "Bc4 aims at f7, Black's weakest square. Quick development, then a fight over d4 and the "
                    "centre; c3 and d4 is the classic plan.",
    "Scotch Game": "White opens the centre at once with d4. Free piece play and open lines instead of slow "
                   "manoeuvring.",
    "Russian Game": "Black copies White with ...Nf6. Very solid and symmetrical; famous for being hard to beat.",
    "King's Gambit": "White gives the f-pawn to rip open the f-file and attack. Romantic, risky and a lot of fun.",
    "Vienna Game": "Nc3 before Nf3 keeps f4 ideas alive: a King's Gambit with better preparation.",
    "Scandinavian Defense": "...d5 hits e4 at once. Black's queen comes out early, so watch the tempo it loses.",
    "Pirc Defense": "Black lets White build a big centre, then attacks it with pieces and ...e5 or ...c5.",
    "Alekhine Defense": "...Nf6 invites White's pawns forward, so they become targets later.",
    "Queen's Gambit": "c4 offers a pawn to pull Black's d-pawn away from the centre. One of the oldest openings.",
    "Queen's Gambit Declined": "Black keeps a pawn on d5: solid, classical, and a fight over the c- and e-files.",
    "Queen's Gambit Accepted": "Black takes on c4 and gives back the centre for free piece play.",
    "Slav Defense": "...c6 supports d5 while keeping the light-squared bishop free. A very sturdy reply to c4.",
    "Semi-Slav Defense": "...c6 and ...e6 together: a solid shell that can explode into very sharp lines.",
    "King's Indian Defense": "Black fianchettoes, castles, and lets White take the centre, then hits back with "
                             "...e5 or ...c5. Often ends in a race of attacks on opposite wings.",
    "Nimzo-Indian Defense": "...Bb4 pins the c3 knight to stop e4. Black is happy to give the bishop pair for a "
                            "damaged white pawn structure.",
    "Queen's Indian Defense": "...b6 and ...Bb7 control e4 from afar. Calm and positional.",
    "Grünfeld Defense": "Black lets White build a huge centre, then attacks it with ...c5 and the g7 bishop.",
    "Tarrasch Defense": "...c5 against the Queen's Gambit: Black accepts an isolated d-pawn for active pieces.",
    "Benko Gambit": "...b5 gives a pawn for long-lasting pressure down the a- and b-files.",
    "Bishop's Opening": "Bc4 straight away: aim at f7 and keep the f-pawn free to advance.",
    "King's Indian Attack": "White plays the King's Indian set-up with an extra move: Nf3, g3, Bg2, O-O, then e4.",
    "Zukertort Opening": "Nf3 first: flexible, it can turn into almost any queen's-pawn or English position.",
    "Nimzowitsch Defense": "...Nc6 against e4: hypermodern and rare, it dares White to over-extend.",
    "Blackmar-Diemer Gambit": "White sacrifices a pawn for fast development and an open f-file. All-in attacking.",
    "Latvian Gambit": "...f5 on move two: a wild counter-gambit that is objectively risky for Black.",
    "Ponziani Opening": "c3 prepares d4 to build a big centre; an old line with sharp surprises.",
    "Center Game": "White takes on d4 with the queen early: open play, but the queen can be chased.",
    "Dutch Defense": "...f5 grabs e4 and prepares a kingside attack, at the cost of a slightly airy king.",
    "Benoni Defense": "...c5 creates an imbalance: Black gets the queenside majority and the long diagonal.",
    "Catalan Opening": "d4, c4 and a fianchettoed g2 bishop that leans on the long diagonal for the whole game.",
    "English Opening": "c4 controls d5 from the flank: flexible, often a reversed Sicilian.",
    "Réti Opening": "Nf3 and c4: control the centre with pieces from a distance before committing pawns.",
    "London System": "d4, Bf4, e3, c3: a sturdy set-up you can play against almost anything.",
    "Bird Opening": "f4 claims e5 and prepares a kingside attack, like a Dutch with an extra move.",
    "Two Knights Defense": "...Nf6 counter-attacks e4. Sharp: the Fried Liver lies in wait if Black is careless.",
    "Four Knights Game": "Both sides bring out their knights first: solid, sensible development.",
    "Philidor Defense": "...d6 defends e5 with a pawn. Solid but a little passive.",
    "Modern Defense": "...g6 and ...Bg7 before anything else: hypermodern, flexible and provocative.",
    "Englund Gambit": "...e5 against 1.d4: a cheeky gambit full of traps.",
    "Budapest Gambit": "...e5 against d4/c4: a gambit that aims for quick piece play.",
    "Trompowsky Attack": "Bg5 early pins the knight and avoids a lot of theory.",
    "Indian Defense": "...Nf6 against d4: control e4 with a piece and keep the pawn choice open.",
    "Queen's Pawn Game": "d4: the centre with a pawn that is already protected by the queen.",
    "King's Pawn Game": "e4: open lines for the queen and bishop and a pawn in the centre.",
}

_book = None


def idea(name):
    """The idea of the most specific family named in `name` (later in the name = more specific)."""
    hits = [k for k in IDEAS if k in name]
    hits = [k for k in hits if not any(k != o and k in o for o in hits)]   # "Indian Defense" < "King's Indian.."
    if not hits:
        return ""
    return IDEAS[max(hits, key=lambda k: (name.find(k), len(k)))]


def family(name):
    return name.split(":")[0].strip()


class Book:
    def __init__(self):
        self.by_key = {}           # position key -> (eco, name, plies)
        self.theory = set()        # keys of every position along any known line (named or not)
        self.loaded = False

    def load(self):
        if self.loaded:
            return self
        self.loaded = True
        path = resource("chess", "openings.tsv")
        if not os.path.exists(path):
            path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "openings.tsv")
        try:
            with open(path, encoding="utf-8") as f:
                lines = f.read().splitlines()
        except OSError as e:
            log(f"chess openings: {e!r}")
            return self
        start = Position.start()
        for line in lines:
            if not line or line.startswith("#"):
                continue
            try:
                eco, name, moves = line.split("\t")
            except ValueError:
                continue
            pos = start
            ucis = moves.split()
            for u in ucis:
                m = from_uci(u)
                if m is None:
                    break
                pos = pos.play(m)
                self.theory.add(pos.key())
            key = pos.key()
            old = self.by_key.get(key)
            if old is None or len(ucis) < old[2]:          # the shortest line names a position (main line)
                self.by_key[key] = (eco, name, len(ucis))
        return self

    def lookup(self, pos):
        return self.load().by_key.get(pos.key())

    def in_book(self, pos):
        return pos.key() in self.load().theory

    def name_at(self, positions):
        """(ply, eco, name) of the last named position in the game, or None. positions[0] = the start."""
        found = None
        for ply, pos in enumerate(positions[1:], 1):
            hit = self.lookup(pos)
            if hit:
                found = (ply, hit[0], hit[1])
        return found

    def book_plies(self, positions):
        """How many moves (plies) from the start stayed in known theory."""
        self.load()
        n = 0
        for ply, pos in enumerate(positions[1:], 1):
            if pos.key() not in self.theory:
                break
            n = ply
        return n


def book():
    global _book
    if _book is None:
        _book = Book()
    return _book
