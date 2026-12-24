"""pieces.py - Clawd Chess's own flat piece set, drawn here as SVG (original art, no third-party set), rendered
crisp at any size by pygame-ce (SDL_image), with a pixel-free polygon fallback if SVG loading is unavailable.

    img = piece_img("N", 74)          # a 74x74 transparent surface, piece centred, standing on the bottom
    svg_text("q")                     # the SVG source of one piece (black queen)

Shapes live on a 100x100 canvas: every piece has the same plinth (y 82..92), its body above it. White pieces are
ivory with a dark outline; black pieces are charcoal with a thin light inner line so they read on dark squares.
Pure functions plus a small cache. pygame-ce only; no public function raises (a broken SVG falls back to a disc
with the piece letter).
"""
import io

import pygame

# ---------------------------------------------------------------- colours

WHITE = {"fill": "#f7f4ec", "shade": "#ddd6c6", "line": "#2a2724", "detail": "#2a2724"}
BLACK = {"fill": "#3b3834", "shade": "#2a2825", "line": "#121110", "detail": "#cfc9bc"}
STROKE = 3.2

# ---------------------------------------------------------------- shapes (100x100, y down)

PLINTH = '<path d="M22 92 L78 92 Q81 92 80 89 L78 84 Q77 82 74 82 L26 82 Q23 82 22 84 L20 89 Q19 92 22 92 Z"/>'
COLLAR = '<path d="M30 82 L70 82 L67 75 L33 75 Z"/>'

SHAPES = {
    "p": PLINTH + COLLAR +
         '<path d="M36 75 Q40 66 43 58 L57 58 Q60 66 64 75 Z"/>'
         '<path d="M37 60 Q50 54 63 60 Q63 55 58 53 L42 53 Q37 55 37 60 Z"/>'
         '<circle cx="50" cy="40" r="13"/>',
    "r": PLINTH + COLLAR +
         '<path d="M35 75 L37 41 L63 41 L65 75 Z"/>'
         '<path d="M31 41 L69 41 L69 35 L31 35 Z"/>'
         '<path d="M31 35 L31 16 L40 16 L40 23 L46 23 L46 16 L54 16 L54 23 L60 23 L60 16 L69 16 L69 35 Z"/>'
         '<path class="d" d="M38 64 L62 64 M37 49 L63 49" fill="none"/>',
    "b": PLINTH + COLLAR +
         '<path d="M38 75 Q42 67 44 61 L56 61 Q58 67 62 75 Z"/>'
         '<path d="M36 63 Q50 57 64 63 Q64 58 60 56 L40 56 Q36 58 36 63 Z"/>'
         '<path d="M50 14 C64 25 68 41 59 56 L41 56 C32 41 36 25 50 14 Z"/>'
         '<circle cx="50" cy="12" r="5"/>'
         '<path class="d" d="M56 28 L47 41 M45 49 L55 49" fill="none"/>',
    "q": PLINTH +
         '<path d="M27 82 L73 82 L70 73 L30 73 Z"/>'
         '<path d="M30 73 L23 35 L36 55 L38 26 L46 52 L50 22 L54 52 L62 26 L64 55 L77 35 L70 73 Z"/>'
         '<circle cx="22" cy="32" r="5"/><circle cx="38" cy="22" r="5"/><circle cx="50" cy="18" r="5"/>'
         '<circle cx="62" cy="22" r="5"/><circle cx="78" cy="32" r="5"/>'
         '<path class="d" d="M31 66 Q50 61 69 66" fill="none"/>',
    "k": PLINTH +
         '<path d="M27 82 L73 82 L70 73 L30 73 Z"/>'
         '<path d="M30 73 C21 60 22 45 34 43 C42 42 47 48 50 55 C53 48 58 42 66 43 C78 45 79 60 70 73 Z"/>'
         '<path d="M45 55 C44 48 46 41 50 38 C54 41 56 48 55 55 Z"/>'
         '<path d="M47 10 L53 10 L53 18 L60 18 L60 24 L53 24 L53 36 L47 36 L47 24 L40 24 L40 18 L47 18 Z"/>'
         '<path class="d" d="M31 66 Q50 61 69 66" fill="none"/>',
    "n": PLINTH + COLLAR +
         '<path d="M33 75 C32 66 36 60 44 54 C38 56 31 58 25 57 C19 56 16 51 19 46 C23 40 30 35 36 30 '
         'L38 17 L46 26 C62 25 74 37 76 54 C77 62 74 69 69 75 Z"/>'
         '<circle class="e" cx="35" cy="38" r="2.6"/>'
         '<path class="d" d="M50 29 C61 31 69 41 70 56 M22 49 L25 48" fill="none"/>',
}


def svg_text(p):
    """The SVG document for piece letter p (upper case = White). nanosvg (inside SDL_image) ignores CSS, so every
    element gets its paint inline: plain shapes are filled and outlined, class="d" marks detail lines and
    class="e" small filled details (the knight's eye)."""
    pal = WHITE if p.isupper() else BLACK
    paint = {"": f'fill="{pal["fill"]}" stroke="{pal["line"]}" stroke-width="{STROKE}" stroke-linejoin="round" '
                 f'stroke-linecap="round"',
             "d": f'fill="none" stroke="{pal["detail"]}" stroke-width="2.2" stroke-linecap="round"',
             "e": f'fill="{pal["detail"]}" stroke="none"'}
    out = []
    for chunk in SHAPES[p.lower()].split("<")[1:]:
        tag, rest = chunk.split(" ", 1)
        cls = "d" if 'class="d"' in rest else ("e" if 'class="e"' in rest else "")
        rest = rest.replace(' fill="none"', "").replace('class="d" ', "").replace('class="e" ', "")
        out.append(f"<{tag} {paint[cls]} {rest}")
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" width="100" height="100">'
            + "".join(out) + "</svg>")


_cache = {}


def piece_img(p, size):
    """Piece p as a size x size surface (cached)."""
    size = max(8, int(size))
    key = (p, size)
    img = _cache.get(key)
    if img is None:
        img = _cache[key] = _render(p, size)
    return img


def _render(p, size):
    data = svg_text(p).encode()
    try:
        if hasattr(pygame.image, "load_sized_svg"):
            return pygame.image.load_sized_svg(io.BytesIO(data), (size, size))
        big = pygame.image.load(io.BytesIO(data), "piece.svg")
        return pygame.transform.smoothscale(big, (size, size))
    except Exception:
        return _fallback(p, size)


def _fallback(p, size):
    pal = WHITE if p.isupper() else BLACK
    s = pygame.Surface((size, size), pygame.SRCALPHA)
    fill = pygame.Color(pal["fill"])
    line = pygame.Color(pal["line"])
    r = int(size * 0.36)
    pygame.draw.circle(s, fill, (size // 2, size // 2), r)
    pygame.draw.circle(s, line, (size // 2, size // 2), r, max(1, size // 24))
    f = pygame.font.Font(None, int(size * 0.6))
    t = f.render(p.upper(), True, line if p.isupper() else pygame.Color(pal["detail"]))
    s.blit(t, t.get_rect(center=(size // 2, size // 2)))
    return s
