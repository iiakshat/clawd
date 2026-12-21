"""sprite.py - how Clawd (and friends) are drawn: a grid of coloured cells.

build_sprite(pose) -> (body rect, cells). Shared by the desktop pet (Tk canvas) and the games (pygame), so an
outfit from the wardrobe looks the same everywhere. Pure Python, no UI imports.
"""
import time

import outfit as _outfit

COLS, ROWS = 48, 34        # window size in sprite cells
FOOT = ROWS - 3            # row of the line Clawd stands on (rows below are for dangling legs)
CX = COLS // 2             # body spans CX-6 .. CX+5

KEY = "#ff00fe"            # transparent colour key - never use it in art
ORANGE, ANGRY_ORANGE = "#d97757", "#e4513a"
DARK, SHADE, BLUSH = "#1e1915", "#b45d3e", "#f5a28c"
STAND_LEGS = ("stand", "walkA", "walkB", "stompL", "stompR")

# characters: Clawd (you), Clawdia (another Claude, his date), Codex (the rival)
PALETTES = {
    "clawd": {"name": "Clawd", "body": ORANGE, "angry": ANGRY_ORANGE, "rage": "#c9351f", "eye": DARK,
              "shade": SHADE, "blush": BLUSH, "hello": ["wheee!", "here I come!"]},
    "clawdia": {"name": "Clawdia", "body": "#e8896c", "angry": "#e4513a", "rage": "#c9351f", "eye": DARK,
                "shade": "#c26a50", "blush": "#ff9eb5", "hello": ["hi cutie!", "did someone say Claude?"]},
    # Codex: a white puffy cloud with a >_ prompt for a face, dark outline
    "codex": {"name": "Codex", "body": "#f3f4f7", "angry": "#ffd0cc", "rage": "#ff9d94", "eye": "#1d1f24",
              "shade": "#c9ccd4", "blush": "#ff8fa3", "outline": "#1d1f24",
              "hello": ["> booting codex...", "did someone say code?"]},
}


def palette(kind, outfit=None):
    """The character's colours, with the wardrobe's body colour (if any) and its derived shades."""
    pal = dict(PALETTES[kind])
    body = (outfit or {}).get("body")
    if body:
        pal.update(_outfit.body_palette(body))
    return pal


def pose(**kw):
    """A frame description. la/ra arms: int height (0 down .. 5 overhead, -2 resting), 'out', 'cross', None."""
    p = {"legs": "stand", "la": 0, "ra": 0, "eyes": "open", "look": None, "mouth": None,
         "blush": False, "color": ORANGE, "bob": 0, "squash": 0, "shake": 0,
         "laptop": None, "typing": 0,   # laptop: None or rows still below its final spot
         "kind": "clawd", "dissolve": 0.0,   # dissolve: 0..1 share of pixels already gone
         "outfit": None, "pal": None}        # wardrobe outfit; pal: palette override (see palette())
    p.update(kw)
    return p


def build_sprite(p):
    """-> (body rect (L, top, R, bottom), [(col, row, colour)] overlay cells)."""
    sq = p["squash"]
    bw, bh = 12 + 2 * sq, 8 - sq
    legs = p["legs"]
    if legs in ("dangle0", "dangle1", "tuck"):
        bottom = FOOT - 1
    elif legs == "cross":
        bottom = FOOT - 2
    else:
        bottom = FOOT - 3
    bottom += p["bob"]
    if legs in STAND_LEGS:
        bottom = min(bottom, FOOT - 2)
    top = bottom - bh + 1
    L = CX - bw // 2
    R = L + bw - 1
    color = p["color"]
    pal = p.get("pal") or PALETTES[p["kind"]]
    dark, shade, blush = pal["eye"], pal["shade"], pal["blush"]
    dress = _outfit.Dresser(p["outfit"], L, top, R, bottom, color, p) if p.get("outfit") else None
    out = []

    def put(c, r, col=color):
        out.append((c, r, col))

    if dress:
        out += dress.back()

    # legs
    lc = (L + 1, L + 3, R - 3, R - 1)
    leg_cells = []
    if legs in STAND_LEGS:
        lifted = {"walkA": (0, 2), "walkB": (1, 3), "stompL": (0, 1), "stompR": (2, 3)}.get(legs, ())
        for i, c in enumerate(lc):
            for r in range(bottom + 1, FOOT - (1 if i in lifted else 0)):
                put(c, r)
                leg_cells.append((c, r))
    elif legs.startswith("air") or legs.startswith("dangle"):
        alt = legs.endswith("1")
        for i, c in enumerate(lc):
            long_leg = (i in (0, 3)) != alt
            for r in range(bottom + 1, bottom + (3 if long_leg else 2)):
                put(c, r)
                leg_cells.append((c, r))
    elif legs == "cross":
        for c in range(L, R + 1):
            put(c, bottom + 1, shade)
    if dress:
        out += dress.shoes(leg_cells)
        out += dress.body()

    # arms
    arm_cells = []           # (col, row, side, outer?)
    for side, spec in ((-1, p["la"]), (1, p["ra"])):
        if spec is None:
            continue
        if spec == "cross":
            if side < 0:
                for c in range(L + 2, R - 1):
                    put(c, bottom - 2, shade)
                    put(c, bottom - 1, shade)
            continue
        if spec == "out":
            cols = (L - 3, L - 2, L - 1) if side < 0 else (R + 1, R + 2, R + 3)
            for c in cols:
                put(c, bottom - 4)
                arm_cells.append((c, bottom - 4, side, c == (cols[0] if side < 0 else cols[-1]), True))
            continue
        r0 = bottom - 3 - int(spec)
        for c in ((L - 2, L - 1) if side < 0 else (R + 1, R + 2)):
            outer = c in (L - 2, R + 2)
            put(c, r0)
            put(c, r0 + 1)
            arm_cells.append((c, r0, side, outer, False))
            arm_cells.append((c, r0 + 1, side, outer, True))
    if dress:
        out += dress.arms(arm_cells)

    # eyes
    dx, dy = p["look"] or (0, 0)
    kind = p["eyes"]
    for side, ec in ((-1, L + 2), (1, R - 2)):
        c, r = ec + dx, top + 2 + dy
        if p["kind"] == "codex" and kind == "open":   # Codex's resting face is a prompt: >_ (cursor blinks)
            if side < 0:
                for a, b in ((-1, -1), (0, 0), (-1, 1)):
                    put(c + a, r + b, dark)
            elif int(time.perf_counter() * 2.5) % 2:
                for a in (-1, 0, 1):
                    put(c + a, r + 1, dark)
            continue
        if p["kind"] == "clawdia" and kind in ("open", "wide", "happy"):   # lashes
            put(c + side, r - 1, dark)
        if kind == "closed":
            put(c, r + 1, dark)
            put(c + side, r + 1, dark)
        elif kind == "happy":
            put(c - 1, r + 1, dark)
            put(c, r, dark)
            put(c + 1, r + 1, dark)
        elif kind == "wide":
            for rr in (r - 1, r, r + 1):
                put(c, rr, dark)
        elif kind == "dizzy":
            for a, b in ((-1, -1), (1, -1), (0, 0), (-1, 1), (1, 1)):
                put(c + a, r + b, dark)
        else:
            put(c, r, dark)
            put(c, r + 1, dark)
            if kind == "angry":      # brows slope down toward the middle
                put(c + side, r - 2, dark)
                put(c, r - 1, dark)
            elif kind == "worried":  # brows slope up toward the middle
                put(c - side, r - 2, dark)
                put(c, r - 1, dark)

    # mouth & cheeks
    m, mr = p["mouth"], bottom - 2
    if m == "o":
        for c in (CX - 1, CX):
            put(c, mr - 1, dark)
            put(c, mr, dark)
    elif m == "open":
        for c in (CX - 1, CX):
            for r in (mr - 1, mr, mr + 1):
                put(c, r, dark)
    elif m == "smile":
        for c, r in ((CX - 2, mr - 1), (CX - 1, mr), (CX, mr), (CX + 1, mr - 1)):
            put(c, r, dark)
    elif m == "flat":
        for c in range(CX - 2, CX + 2):
            put(c, mr, dark)
    if p["blush"]:
        put(L + 1, bottom - 3, blush)
        put(R - 1, bottom - 3, blush)
    if dress:
        out += dress.face()
        out += dress.head({(c, r) for c, r, *_ in arm_cells})

    # pocket laptop: we see the lid's back, hands hammering the keyboard
    o = p["laptop"]
    if o is not None:
        for r in range(bottom - 3 + o, bottom + o):
            for c in range(CX - 4, CX + 4):
                put(c, r, "#9aa1ab")
        put(CX - 1, bottom - 2 + o, ORANGE)
        put(CX, bottom - 2 + o, ORANGE)
        for c in range(CX - 5, CX + 5):
            put(c, bottom + o, "#3d4148")
        t = p["typing"]
        put(CX - 6, bottom - 1 + o - t, shade)
        put(CX + 5, bottom - 2 + o + t, shade)

    # character extras
    if p["kind"] == "clawdia" and not (dress and dress.has_hat()):   # a pink bow on her head
        for row, pattern in enumerate(("##.##", "#####", "##.##")):
            for i, ch in enumerate(pattern):
                if ch == "#":
                    put(R - 5 + i, top - 3 + row, "#ff6fa5" if i != 2 else "#d94d86")
        put(R - 3, top - 2, "#d94d86")
    elif p["kind"] == "codex":       # cloud puffs on top, rounded corners (outline drawn over them), dark outline
        if not (dress and dress.has_hat()):
            for c in range(L + 1, L + 5):
                put(c, top - 1)
            for c in range(L + 5, R - 1):
                put(c, top - 1)
                if L + 6 <= c <= R - 3:
                    put(c, top - 2)
        for c, r in ((L, top), (R, top), (L, bottom), (R, bottom)):
            put(c, r, KEY)            # the colour key is transparent: knocks the corners off
        filled = {(c, r) for r in range(top, bottom + 1) for c in range(L, R + 1)}
        filled |= {(c, r) for c, r, col in out}
        filled -= {(c, r) for c, r, col in out if col == KEY}
        ring = set()
        for c, r in filled:
            for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (c + dc, r + dr)
                if n not in filled:
                    ring.add(n)
        edge = pal["outline"]
        out = [(c, r, edge) for c, r in ring] + [cell for cell in out if cell[2] != KEY]
    return (L, top, R, bottom), out
