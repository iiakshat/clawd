"""library.py - every finished Clawd Chess game, kept on this PC as a standard PGN file, so you can look at it
again later ("My games") or open it on chess.com / lichess.

    path = save({"white": "Asha", "black": "Codex", "res": "1-0", "why": "checkmate", "ucis": ["e2e4", ...],
                 "clock": "300+3", "rated": "blitz", "side": "w", "eco": "C50", "opening": "Italian Game"})
    for g in games(): g["white"], g["black"], g["res"], g["why"], g["date"], g["moves"], g["side"], g["path"]
    g = load(path)                       # with the moves: g["ucis"] (None if the file can't be read)
    to_pgn(game) / parse_pgn(text)       # the text format itself

Files: %APPDATA%\\Clawd\\chess_games\\2026-12-23_153210_Asha-vs-Codex.pgn, newest kept up to MAX_GAMES.
Besides the standard tags each file has [ClawdSide "w"] (the colour this PC played, "" when watching) so the list
can say who won from my side. Moves are stored as SAN and read back with rules.parse_san. A game that didn't start
from the usual position (Chess960: g["fen"]) also gets [Variant "Chess960"] [SetUp "1"] [FEN "..."], which is how
chess.com and lichess read them; parse_pgn gives back "fen" and "variant" ("chess960" or "").
Standard library + rules.py only. No public function raises: they log and return None / [].
"""
import os
import re
import time

from games.common import APP_DIR, log

from . import rules

DIR = os.path.join(APP_DIR, "chess_games")
MAX_GAMES = 500
TAGS = ["Event", "Site", "Date", "Time", "White", "Black", "Result", "Variant", "SetUp", "FEN", "TimeControl",
        "Termination", "ECO", "Opening", "ClawdSide", "ClawdRated"]


# ---------------------------------------------------------------- text

def _tag(v):
    return str(v or "").replace("\\", "/").replace('"', "'").replace("\n", " ")[:80]


def to_pgn(g):
    """A game dict -> PGN text (moves the rules reject are dropped from the end)."""
    t = time.localtime(g.get("t") or time.time())
    res = g.get("res") if g.get("res") in ("1-0", "0-1", "1/2-1/2") else "*"
    tags = {"Event": "Clawd Chess", "Site": "LAN party", "Date": time.strftime("%Y.%m.%d", t),
            "Time": time.strftime("%H:%M:%S", t), "White": g.get("white") or "White", "Black": g.get("black") or "Black",
            "Result": res, "TimeControl": g.get("clock") or "-", "Termination": g.get("why") or "",
            "ECO": g.get("eco") or "", "Opening": g.get("opening") or "", "ClawdSide": g.get("side") or "",
            "ClawdRated": g.get("rated") or ""}
    fen = g.get("fen") or rules.START
    pos = rules.Position.from_fen(fen)
    if fen != rules.START:
        tags.update({"Variant": "Chess960" if pos.is960() or pos.castle == "KQkq" else "From Position",
                     "SetUp": "1", "FEN": fen})
    else:
        tags.update({"Variant": "", "SetUp": "", "FEN": ""})
    head = "".join(f'[{k} "{_tag(tags[k]) if k != "FEN" else tags[k]}"]\n' for k in TAGS
                   if tags[k] != "" or k in TAGS[:7])
    words, num = [], pos.full
    for i, u in enumerate(g.get("ucis") or []):
        m = rules.from_uci(u)
        m = rules.match_move(pos, m) if m else None
        if m is None:
            break
        if pos.turn == "w":
            words.append(f"{num}.")
        elif i == 0:
            words.append(f"{num}...")
        words.append(rules.san(pos, m))
        pos = pos.play(m)
        num += pos.turn == "w"
    words.append(res)
    lines, cur = [], ""
    for w in words:                                          # PGN lines stay under 80 characters
        if cur and len(cur) + 1 + len(w) > 79:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    lines.append(cur)
    return head + "\n" + "\n".join(lines) + "\n"


def parse_pgn(text, moves=True):
    """PGN text (the first game in it) -> {"white", "black", "res", "why", "date", "time", "clock", "eco", "opening",
    "side", "rated", "fen", "variant", "ucis", "moves"}. Comments, variations and annotations are skipped. moves=False reads only
    the tags (fast, for the list): "ucis" is then None and "moves" is the last move number written."""
    tags = dict(re.findall(r'^\[(\w+)\s+"([^"]*)"\]', text, re.M))
    body = re.sub(r"^\[.*\]\s*$", "", text, flags=re.M)
    body = re.sub(r"\{[^}]*\}|;[^\n]*", " ", body)
    while "(" in body:                                       # variations can nest: strip the innermost first
        nxt = re.sub(r"\([^()]*\)", " ", body)
        if nxt == body:
            break
        body = nxt
    fen = tags.get("FEN") if tags.get("SetUp") == "1" and tags.get("FEN") else rules.START
    try:
        pos = rules.Position.from_fen(fen)
    except Exception:
        fen, pos = rules.START, rules.Position.from_fen(rules.START)
    ucis = []
    toks = body.split() if moves else []
    for tok in toks:
        tok = re.sub(r"^\d+\.+", "", tok)
        if not tok or tok.startswith("$") or tok in ("1-0", "0-1", "1/2-1/2", "*"):
            continue
        m = rules.parse_san(pos, tok)
        if m is None:
            break
        ucis.append(rules.to_uci(m))
        pos = pos.play(m)
    return {"white": tags.get("White", "White"), "black": tags.get("Black", "Black"), "res": tags.get("Result", "*"),
            "why": tags.get("Termination", ""), "date": tags.get("Date", ""), "time": tags.get("Time", ""),
            "clock": tags.get("TimeControl", "-"), "eco": tags.get("ECO", ""), "opening": tags.get("Opening", ""),
            "side": tags.get("ClawdSide", ""), "rated": tags.get("ClawdRated", ""), "fen": fen,
            "variant": "chess960" if tags.get("Variant", "").lower().replace(" ", "") in ("chess960", "fischerandom",
                                                                                         "fischerrandom") else "",
            "ucis": ucis if moves else None,
            "moves": (len(ucis) + 1) // 2 if moves else max([int(n) for n in re.findall(r"(\d+)\.", body)] or [0])}


# ---------------------------------------------------------------- files

def _safe(name):
    return re.sub(r"[^A-Za-z0-9_-]+", "", str(name).replace(" ", "_"))[:20] or "player"


def save(g):
    """Write a finished game as a new .pgn file; returns its path (None if it has no moves or can't be written)."""
    try:
        if not g.get("ucis"):
            return None
        os.makedirs(DIR, exist_ok=True)
        t = g.setdefault("t", time.time())
        base = time.strftime("%Y-%m-%d_%H%M%S", time.localtime(t)) + f"_{_safe(g.get('white'))}-vs-" \
            f"{_safe(g.get('black'))}"
        path, n = os.path.join(DIR, base + ".pgn"), 1
        while os.path.exists(path):
            n += 1
            path = os.path.join(DIR, f"{base}_{n}.pgn")
        with open(path, "w", encoding="utf-8") as f:
            f.write(to_pgn(g))
        _trim()
        return path
    except Exception as e:
        log(f"chess library save: {e!r}")
        return None


def _files():
    try:
        return sorted((os.path.join(DIR, n) for n in os.listdir(DIR) if n.lower().endswith(".pgn")), reverse=True)
    except OSError:
        return []


def _trim():
    for path in _files()[MAX_GAMES:]:
        try:
            os.remove(path)
        except OSError:
            pass


def load(path, moves=True):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            g = parse_pgn(f.read(), moves)
        g["path"] = path
        return g
    except Exception as e:
        log(f"chess library load {path}: {e!r}")
        return None


def games(limit=200):
    """Saved games, newest first, tags only (file names start with the date, so name order is time order)."""
    out = []
    for path in _files()[:limit]:
        g = load(path, moves=False)
        if g:
            out.append(g)
    return out


def my_score(g):
    """1 / 0.5 / 0 for this PC's side in a saved game, or None (watched, or no result)."""
    if g.get("side") not in ("w", "b") or g.get("res") not in ("1-0", "0-1", "1/2-1/2"):
        return None
    if g["res"] == "1/2-1/2":
        return 0.5
    return 1 if (g["res"] == "1-0") == (g["side"] == "w") else 0
