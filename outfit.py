"""outfit.py - Clawd's wardrobe: hair, hats, face, jewellery, clothes and colours, drawn as sprite cells.

An outfit is a plain dict saved in settings.json, e.g.
    {"body": "#4f8be8", "hat": "cap", "hat_color": "#e0413a", "face": "handlebar", ...}
Every slot has an item id ("none" = nothing) and a "<slot>_color". sprite.build_sprite() asks a Dresser for
the cells of each layer, so items sit behind / on / in front of the right body parts in every pose.
Pure Python (no UI), shared by the desktop pet and the games.
"""
import random
import re

KEY = "#ff00fe"           # the pet window's transparent colour: never output it

INK, WHITE, GOLD, SILVER = "#1e1915", "#f7f4ef", "#f2c14e", "#d0d5dc"
FIXED = {"k": INK, "w": WHITE, "g": GOLD, "s": SILVER, "r": "#e0413a", "b": "#4a7fe0", "p": "#ff9ec0",
         "y": "#ffd84a", "e": "#4fb06a", "c": "#3fc7e0"}

BODY_COLORS = [("Classic", "#d97757"), ("Coral", "#f0806a"), ("Red", "#d9483b"), ("Pink", "#f28fb8"),
               ("Purple", "#9b6ee0"), ("Blue", "#4f8be8"), ("Sky", "#6cc4f0"), ("Teal", "#3fb8a6"),
               ("Green", "#5cbf5a"), ("Lime", "#b5d94a"), ("Yellow", "#f2c84b"), ("Gold", "#e0a43a"),
               ("Brown", "#a06a46"), ("White", "#f1ede6"), ("Grey", "#9aa0a8"), ("Charcoal", "#4a4d55")]
SWATCHES = ["#1e1915", "#3b2a20", "#6b4226", "#a06a46", "#d9692a", "#f0cf6a", "#f2c14e", "#d0d5dc", "#f7f4ef",
            "#e0413a", "#f28fb8", "#9b6ee0", "#2a3f73", "#3f6fb5", "#4f8be8", "#3fc7e0", "#3fb8a6", "#4fb06a",
            "#b5d94a", "#ff8a3d", "#7a2e3a", "#4a4d55"]

# slot -> (label, default colour, [(item id, label)])
SLOTS = {
    "hair": ("Hair", "#3b2a20", [
        ("none", "None"), ("buzz", "Buzz cut"), ("spiky", "Spiky"), ("mohawk", "Mohawk"), ("quiff", "Quiff"),
        ("fringe", "Fringe"), ("bob", "Bob"), ("long", "Long"), ("ponytail", "Ponytail"), ("bun", "Bun"),
        ("pigtails", "Pigtails"), ("afro", "Curly afro")]),
    "hat": ("Hat", "#e0413a", [
        ("none", "None"), ("cap", "Cap"), ("backcap", "Cap (backwards)"), ("beanie", "Beanie"),
        ("tophat", "Top hat"), ("cowboy", "Cowboy hat"), ("crown", "Crown"), ("party", "Party hat"),
        ("chef", "Chef hat"), ("hardhat", "Hard hat"), ("beret", "Beret"), ("headphones", "Headphones"),
        ("catears", "Cat ears"), ("bunny", "Bunny ears"), ("halo", "Halo"), ("horns", "Devil horns"),
        ("santa", "Santa hat"), ("turban", "Turban"), ("topi", "Gandhi cap")]),
    "face": ("Moustache & beard", "#3b2a20", [
        ("none", "None"), ("classic", "Classic"), ("handlebar", "Handlebar"), ("pencil", "Pencil"),
        ("walrus", "Walrus"), ("chevron", "Chevron"), ("goatee", "Goatee"), ("beard", "Full beard")]),
    "glasses": ("Glasses", "#1e1915", [
        ("none", "None"), ("round", "Round"), ("square", "Square"), ("shades", "Shades"),
        ("hearts", "Heart shades"), ("visor", "Visor"), ("monocle", "Monocle")]),
    "earrings": ("Earrings", "#f2c14e", [
        ("none", "None"), ("studs", "Studs"), ("hoops", "Hoops"), ("dangles", "Dangles"), ("pearls", "Pearls"),
        ("crosses", "Crosses")]),
    "bracelets": ("Bracelets", "#f2c14e", [
        ("none", "None"), ("bangles", "Bangles"), ("beads", "Beads"), ("watch", "Watch"), ("cuffs", "Cuffs"),
        ("gloves", "Gloves")]),
    "chain": ("Necklace", "#e0413a", [
        ("none", "None"), ("chain", "Gold chain"), ("pendant", "Pendant"), ("pearls", "Pearls"),
        ("medal", "Medal")]),
    "top": ("Top", "#4f8be8", [
        ("none", "None"), ("tee", "T-shirt"), ("striped", "Striped tee"), ("hoodie", "Hoodie"), ("suit", "Suit"),
        ("overalls", "Overalls"), ("dress", "Dress"), ("kurta", "Kurta"), ("hawaiian", "Hawaiian shirt"),
        ("labcoat", "Lab coat"), ("sweater", "Sweater")]),
    "neck": ("Neckwear", "#e0413a", [
        ("none", "None"), ("bowtie", "Bow tie"), ("tie", "Tie"), ("scarf", "Scarf"), ("lei", "Flower lei")]),
    "shoes": ("Shoes", "#f7f4ef", [
        ("none", "None"), ("sneakers", "Sneakers"), ("boots", "Boots"), ("socks", "Socks"),
        ("slippers", "Fluffy slippers")]),
    "back": ("Back", "#e0413a", [
        ("none", "None"), ("cape", "Cape"), ("wings", "Angel wings"), ("batwings", "Bat wings"),
        ("fairy", "Fairy wings")]),
}
# better first colours for some items (used when you pick the item and haven't chosen a colour)
ITEM_COLORS = {"tophat": "#2b2b30", "cowboy": "#8a5a32", "crown": "#f2c14e", "chef": "#f7f4ef",
               "hardhat": "#f2c84b", "beret": "#2a3f73", "headphones": "#4a4d55", "catears": "#3b2a20",
               "bunny": "#f7f4ef", "halo": "#f2c14e", "santa": "#d9483b", "turban": "#ff8a3d", "topi": "#f7f4ef",
               "horns": "#d9483b", "party": "#9b6ee0",
               "shades": "#1e1915", "hearts": "#ff6fa5", "visor": "#3fc7e0", "monocle": "#f2c14e",
               "pearls": "#f7f4ef", "gloves": "#f7f4ef", "watch": "#d0d5dc", "suit": "#3a3d46",
               "overalls": "#3f6fb5", "dress": "#f28fb8", "kurta": "#f2c84b", "hawaiian": "#3fb8a6",
               "labcoat": "#f7f4ef", "sweater": "#7a2e3a", "boots": "#6b4226", "slippers": "#ff9ec0",
               "wings": "#f7f4ef", "batwings": "#4a2f5e", "fairy": "#9fe3f0", "lei": "#ff9ec0",
               "socks": "#e0413a", "medal": "#f2c14e", "chain": "#f2c14e"}
# (tab label, slots on that tab). "body" is the colour tab.
TABS = [("Colour", ["body"]), ("Hair", ["hair"]), ("Hats", ["hat"]), ("Face", ["face", "glasses"]),
        ("Jewellery", ["earrings", "bracelets", "chain"]), ("Clothes", ["top", "neck", "shoes", "back"])]
COVERING_HATS = {"cap", "backcap", "beanie", "tophat", "cowboy", "crown", "party", "chef", "hardhat", "beret", "santa",
                 "turban", "topi"}
SLEEVES = {"tee", "striped", "hoodie", "suit", "kurta", "hawaiian", "labcoat", "sweater"}


# ---------------------------------------------------------------- colours

def _rgb(c):
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _hex(r, g, b):
    out = "#%02x%02x%02x" % tuple(max(0, min(255, int(round(v)))) for v in (r, g, b))
    return "#fe01fe" if out == KEY else out


def mix(a, b, t):
    ra, ga, ba = _rgb(a)
    rb, gb, bb = _rgb(b)
    return _hex(ra + (rb - ra) * t, ga + (gb - ga) * t, ba + (bb - ba) * t)


def darker(c, t=0.25):
    return mix(c, "#000000", t)


def lighter(c, t=0.3):
    return mix(c, "#ffffff", t)


def luma(c):
    r, g, b = _rgb(c)
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255


def valid_color(c):
    return isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c) is not None


def body_palette(body):
    """Colours that follow the body colour: the angry/rage tints, shading, blush and eyes."""
    return {"body": body, "angry": mix(body, "#e4513a", 0.55), "rage": mix(body, "#c9351f", 0.75),
            "shade": darker(body, 0.22), "blush": mix(body, "#ff5f8a", 0.45),
            "eye": "#f5f1e8" if luma(body) < 0.28 else INK}


# ---------------------------------------------------------------- outfits

def default_color(slot, item=None):
    return ITEM_COLORS.get(item, SLOTS[slot][1]) if item else SLOTS[slot][1]


def clean(o):
    """A safe copy of a saved outfit: unknown slots, items and bad colours dropped."""
    o = o if isinstance(o, dict) else {}
    out = {}
    if valid_color(o.get("body")):
        out["body"] = _hex(*_rgb(o["body"]))
    for slot, (_label, _col, items) in SLOTS.items():
        ids = {i for i, _ in items}
        item = o.get(slot, "none")
        if item in ids and item != "none":
            out[slot] = item
            col = o.get(slot + "_color")
            out[slot + "_color"] = _hex(*_rgb(col)) if valid_color(col) else default_color(slot, item)
    return out


def is_empty(o):
    return not clean(o)


def random_outfit(rng=random):
    """A fun, mostly-coordinated random outfit."""
    o = {"body": rng.choice(BODY_COLORS)[1]}
    accent = rng.choice(SWATCHES)
    chance = {"hair": 0.6, "hat": 0.55, "face": 0.3, "glasses": 0.35, "earrings": 0.3, "bracelets": 0.3,
              "chain": 0.25, "top": 0.7, "neck": 0.25, "shoes": 0.5, "back": 0.15}
    for slot, p in chance.items():
        if rng.random() < p:
            item = rng.choice([i for i, _ in SLOTS[slot][2] if i != "none"])
            o[slot] = item
            o[slot + "_color"] = rng.choice([accent, default_color(slot, item), rng.choice(SWATCHES)])
    return clean(o)


# ---------------------------------------------------------------- drawing

def _pat(rows, x0, y0):
    """ASCII art -> [(col, row, char)]; '.' and ' ' are empty."""
    out = []
    for j, line in enumerate(rows):
        for i, ch in enumerate(line):
            if ch not in ". ":
                out.append((x0 + i, y0 + j, ch))
    return out


class Dresser:
    """Cells for one outfit on one frame. Body rect L..R x top..bottom (centre between CX-1 and CX)."""

    def __init__(self, o, L, top, R, bottom, body, p=None):
        self.o = clean(o)
        self.L, self.top, self.R, self.bottom = L, top, R, bottom
        self.CX = (L + R + 1) // 2
        self.C0 = self.CX - 6          # left edge of a 12-wide pattern centred on the body
        self.body_col = body
        self._hair_back = None

    def item(self, slot):
        return self.o.get(slot, "none")

    def has_hat(self):
        return self.item("hat") != "none"

    def _paint(self, slot, cells):
        c = self.o.get(slot + "_color", default_color(slot))
        pal = {"#": c, "d": darker(c, 0.28), "D": darker(c, 0.5), "l": lighter(c, 0.35), "a": c,
               "B": self.body_col}
        pal.update(FIXED)
        return [(x, y, pal[ch]) for x, y, ch in cells if ch in pal]

    def _mirror(self, cells):
        return cells + [(self.L + self.R - x, y, ch) for x, y, ch in cells]

    # ---- layers, in draw order

    def back(self):
        out = []
        b, L, R, top, bot = self.item("back"), self.L, self.R, self.top, self.bottom
        if b == "cape":
            cells = [(L - 1, r, "#") for r in range(top + 3, bot + 3)] + [(R + 1, r, "#") for r in range(top + 3, bot + 3)]
            cells += [(c, r, "d" if (c + r) % 2 else "#") for r in (bot + 1, bot + 2) for c in range(L, R + 1)]
            out += self._paint("back", cells)
        elif b in ("wings", "batwings", "fairy"):
            art = {"wings": ["..##", ".###", "####", "#dd#", ".##."],
                   "batwings": ["#...", "##.#", "####", "#d##", "..#."],
                   "fairy": [".##.", "#l##", "####", ".##.", "..#."]}[b]
            out += self._paint("back", self._mirror(_pat(art, L - 4, top)))
        if self.item("top") == "hoodie":        # hood up, framing the head
            cells = [(c, top - 1, "d") for c in range(L, R + 1)]
            cells += [(L - 1, r, "d") for r in range(top, bot - 2)] + [(R + 1, r, "d") for r in range(top, bot - 2)]
            out += self._paint("top", cells)
        out += self._hair()[0]
        return out

    def shoes(self, leg_cells):
        s = self.item("shoes")
        if s == "none" or not leg_cells:
            return []
        low = {}
        for c, r in leg_cells:
            low[c] = max(low.get(c, r), r)
        cells = []
        for c, r in low.items():
            if s in ("sneakers", "slippers"):
                cells.append((c, r, "#"))
            elif s == "boots":
                cells += [(c, r, "d"), (c, r - 1, "#")]
            elif s == "socks":
                cells += [(c, r, "w"), (c, r - 1, "#")]
        return self._paint("shoes", [(c, r, ch) for c, r, ch in cells if (c, r) in set(leg_cells)])

    def body(self):
        out = []
        t, C0, L, R, bot = self.item("top"), self.C0, self.L, self.R, self.bottom
        y = bot - 2
        arts = {
            "tee": ["############", "############", "############"],
            "striped": ["############", "wwwwwwwwwwww", "############"],
            "hoodie": ["##w######w##", "############", "###dddddd###"],
            "suit": ["####wwww####", "###dwrrwd###", "####drrd####"],
            "overalls": ["..g######g..", "############", "#####dd#####"],
            "dress": ["############", "dddddddddddd", "############"],
            "kurta": ["#####dd#####", "#####g######", "#####g######"],
            "hawaiian": ["#y##w###y#w#", "##w###y##w##", "#y###w##y###"],
            "labcoat": ["##dw####wd##", "###w####w###", "###w#dd#w###"],
            "sweater": ["############", "#l#l#l#l#l#l", "############"],
        }
        if t in arts:
            cells = _pat(arts[t], C0, y)
            if t == "overalls":
                cells += [(C0 + 2, bot - 3, "#"), (C0 + 9, bot - 3, "#")]
            elif t == "dress":
                cells += _pat(["#d#d#d#d#d#d#d"], C0 - 1, bot + 1)
            elif t == "kurta":
                cells += _pat(["############"], C0, bot + 1)
            elif t == "labcoat":
                cells += _pat(["##........##"], C0, bot + 1)
            out += self._paint("top", cells)
        n = self.item("neck")
        CX = self.CX
        if n == "bowtie":
            out += self._paint("neck", _pat(["#..#", "#dd#"], CX - 2, bot - 1))
        elif n == "tie":
            out += self._paint("neck", _pat(["dd", "##", "##"], CX - 1, bot - 1))
        elif n == "scarf":
            cells = [(c, bot - 1, "#" if (c - L) % 2 else "l") for c in range(L, R + 1)]
            cells += _pat(["##", "#l", "##"], R - 3, bot)
            out += self._paint("neck", cells)
        elif n == "lei":
            flowers = "pywpywpywpyw"
            out += self._paint("neck", [(L + i, bot - 1, ch if ch != "w" else "#") for i, ch in enumerate(flowers)])
        ch = self.item("chain")
        if ch == "chain":
            out += self._paint("chain", [(c, bot, "#" if c % 2 else "d") for c in range(L + 2, R - 1)])
        elif ch == "pendant":
            out += self._paint("chain", [(c, bot, "g") for c in range(L + 3, R - 2) if c % 2] +
                               _pat(["l#"], CX - 1, bot + 1))
        elif ch == "pearls":
            out += self._paint("chain", [(c, bot, "#" if c % 2 else "l") for c in range(L + 2, R - 1)])
        elif ch == "medal":
            out += self._paint("chain", _pat(["rb", "rb"], CX - 1, bot - 1) + _pat(["##"], CX - 1, bot + 1))
        return out

    def arms(self, arm_cells):
        out = []
        sleeves = self.item("top") in SLEEVES
        bracelet = self.item("bracelets")
        for c, r, side, outer, lower in arm_cells:
            if sleeves and not outer:
                out.append((c, r, "#", "top"))
            if bracelet == "none" or not outer:
                if bracelet == "watch" and side < 0 and not outer and lower:
                    out.append((c, r, "k", "bracelets"))
                continue
            if bracelet in ("cuffs", "gloves"):
                out.append((c, r, "#", "bracelets"))
            elif lower and bracelet == "bangles":
                out.append((c, r, "#", "bracelets"))
            elif lower and bracelet == "beads":
                out.append((c, r, "l" if side > 0 else "#", "bracelets"))
            elif lower and bracelet == "watch" and side < 0:
                out.append((c, r, "#", "bracelets"))
        res = []
        for slot in ("top", "bracelets"):
            res += self._paint(slot, [(c, r, ch) for c, r, ch, s in out if s == slot])
        return res

    def face(self):
        out = []
        f, CX, L, R, top, bot = self.item("face"), self.CX, self.L, self.R, self.top, self.bottom
        arts = {"classic": (["######"], CX - 3, bot - 3), "pencil": (["dddd"], CX - 2, bot - 3),
                "handlebar": (["#......#", ".######."], CX - 4, bot - 4),
                "walrus": (["########", "#.#..#.#"], CX - 4, bot - 3),
                "chevron": ([".####.", "######"], CX - 3, bot - 4),
                "goatee": (["####", ".##."], CX - 2, bot),
                "beard": (["##........##", "##........##", "###......###", "############", "....####...."],
                          CX - 6, bot - 3)}
        if f in arts:
            rows, x0, y0 = arts[f]
            out += self._paint("face", _pat(rows, x0, y0))
        g = self.item("glasses")
        el, er, ey = L + 2, R - 2, top + 2
        if g in ("round", "square"):
            corner = "#" if g == "square" else "."
            frame = [corner + "###" + corner, "#...#", "#...#", corner + "###" + corner]
            cells = _pat(frame, el - 2, ey - 1) + _pat(frame, er - 2, ey - 1)
            cells += [(c, ey, "#") for c in range(el + 3, er - 2)]
            out += self._paint("glasses", cells)
        elif g == "shades":
            cells = _pat(["l##", "###"], el - 1, ey) + _pat(["l##", "###"], er - 1, ey)
            cells += [(c, ey, "#") for c in range(el + 2, er - 1)]
            out += self._paint("glasses", cells)
        elif g == "hearts":
            heart = ["##.##", "#####", ".###.", "..#.."]
            cells = _pat(heart, el - 2, ey - 1) + _pat(heart, er - 2, ey - 1)
            cells += [(c, ey, "#") for c in range(el + 3, er - 2)]
            out += self._paint("glasses", cells)
        elif g == "visor":
            cells = [(c, r, "l" if (c - L) in (1, 2) and r == ey else "#") for r in (ey, ey + 1) for c in range(L, R + 1)]
            out += self._paint("glasses", cells)
        elif g == "monocle":
            cells = _pat([".#.", "#.#", "#.#", ".#."], er - 1, ey - 1)
            cells += [(er + 2, ey + 2, "g"), (er + 3, ey + 3, "g")]
            out += self._paint("glasses", cells)
        return out

    def _hair(self):
        """(back cells, front cells): hair outside the head goes behind the arms."""
        if self._hair_back is not None:
            return self._hair_back
        h, C0, L, R, top = self.item("hair"), self.C0, self.L, self.R, self.top
        arts = {
            "buzz": ([".dddddddddd."], C0, top - 1),
            "spiky": (["#.#.#..#.#.#", "############", "##........##"], C0, top - 2),
            "mohawk": ([".....##.....", ".....##.....", "....####....", "....####...."], C0, top - 4),
            "quiff": (["......####..", "...#######..", ".##########.", "#d.........#"], C0, top - 3),
            "fringe": ([".##########.", "############", "###.#..#.###"], C0, top - 1),
            "bob": ([".##########.", "############", "##........##", "##........##", "#..........#"], C0, top - 1),
            "long": ([".############.", "##############", "##..........##"] +
                     ["#............#"] * (self.bottom - top - 2), C0 - 1, top - 1),
            "ponytail": (["..########......", ".###########a...", "##........###...", "#..........#.#..",
                          ".............#..", "............##.."], C0, top - 2),
            "bun": (["....####....", "...######...", "....####....", ".##########.", "#..........#"], C0, top - 4),
            "pigtails": (["...##########...", "##a#........#a##", "##............##", ".#............#."],
                         C0 - 2, top - 1),
            "afro": (["....########....", "..############..", ".##############.", "################",
                      "###..........###", "##............##"], C0 - 2, top - 4),
        }
        back, front = [], []
        if h in arts:
            rows, x0, y0 = arts[h]
            cells = _pat(rows, x0, y0)
            if h == "afro":
                cells = [(x, y, "d" if ch == "#" and (x * 2 + y) % 5 == 0 else ch) for x, y, ch in cells]
            if self.item("hat") in COVERING_HATS:      # a hat squashes everything above the forehead
                cells = [(x, y, ch) for x, y, ch in cells if y >= top]
            for x, y, ch in cells:
                (back if (x < L or x > R) and y >= top else front).append((x, y, ch))
        self._hair_back = (self._paint("hair", back), self._paint("hair", front))
        return self._hair_back

    def head(self, arm_set=frozenset()):
        out = list(self._hair()[1])
        C0, L, R, top = self.C0, self.L, self.R, self.top
        hats = {
            "cap": (["..###l####..", ".##########.", "############ddd"], C0, top - 2),
            "beanie": ([".....ww.....", "..########..", ".##########.", "dddddddddddd"], C0, top - 3),
            "tophat": (["....######....", "....######....", "....######....", "....rrrrrr....", "....######....",
                        "##############"], C0 - 1, top - 6),
            "cowboy": ([".....####.....", "....######....", "#...dddddd...#", "##############"], C0 - 1, top - 4),
            "crown": (["#..#..#..#", "##.####.##", "##r#bb#r##"], C0 + 1, top - 3),
            "party": ([".....ww.....", ".....##.....", "....#ww#....", "...######...", "..wwwwwwww.."], C0, top - 5),
            "chef": (["..##.##.##..", ".##########.", ".##########.", "..########..", "..dddddddd.."], C0, top - 5),
            "hardhat": ([".....####.....", "....#l####....", "...########...", "dddddddddddddd"], C0 - 1, top - 3),
            "beret": (["..........#.", "..#########.", ".############"], C0, top - 3),
            "headphones": (["....######....", "..##......##..", ".dd........dd.", "ddd........ddd",
                            ".dd........dd."], C0 - 1, top - 2),
            "catears": ([".#........#.", ".##......##.", ".#p#....#p#."], C0, top - 3),
            "bunny": (["..##....##..", "..#p....p#..", "..#p....p#..", "..#p....p#..", "..##....##..",
                       "...#....#..."], C0, top - 6),
            "halo": (["...######...", "..#......#..", "...######..."], C0, top - 5),
            "horns": ([".#........#.", ".##......##.", "..##....##.."], C0, top - 3),
            "santa": ([".........ww.", "......###w..", "....#####...", "..########..", "wwwwwwwwwwww"], C0, top - 4),
            "turban": (["....####....", "..##d#####..", ".####d#####.", "############", "dddddddddddd"], C0, top - 4),
            "topi": (["..########..", ".##########.", "dddddddddddd"], C0, top - 2),
        }
        h = self.item("hat")
        if h in hats or h == "backcap":
            rows, x0, y0 = hats["cap" if h == "backcap" else h]
            cells = _pat(rows, x0, y0)
            if h == "backcap":                 # the cap, brim to the other side
                cells = [(L + R - x, y, ch) for x, y, ch in cells]
            out += self._paint("hat", cells)
        e = self.item("earrings")
        arts = {"studs": [(L - 1, top + 2, "#")],
                "hoops": [(L - 2, top + 1, "#"), (L - 3, top + 2, "#"), (L - 1, top + 2, "#"), (L - 2, top + 3, "#")],
                "dangles": [(L - 1, top + 1, "g"), (L - 1, top + 2, "g"), (L - 1, top + 3, "#")],
                "pearls": [(L - 1, top + 2, "#")],
                "crosses": [(L - 1, top + 1, "#"), (L - 1, top + 2, "#"), (L - 2, top + 2, "#"), (L - 1, top + 3, "#")]}
        if e in arts:
            cells = [cell for cell in self._mirror(arts[e]) if (cell[0], cell[1]) not in arm_set]
            out += self._paint("earrings", cells)
        return out


def preview_cells(o, kind="clawd", body=None):
    """Cells of a plain standing pose wearing o (for thumbnails). Needs sprite (imported late: no cycle)."""
    import sprite
    pal = sprite.palette(kind, o)
    p = sprite.pose(kind=kind, outfit=o, pal=pal, color=pal["body"] if body is None else body)
    (L, top, R, bottom), cells = sprite.build_sprite(p)
    return [(c, r, p["color"]) for r in range(top, bottom + 1) for c in range(L, R + 1)] + cells
