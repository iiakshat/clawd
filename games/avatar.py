"""avatar.py - a player's Clawd (with their wardrobe outfit) as pygame surfaces.

    surf, (ax, ay) = avatar.frame(outfit, "walk0", S=3, flip=False)
    screen.blit(surf, (x - ax, y - ay))          # (x, y) = where the feet touch the floor, body centred on x

Poses: idle, blink, walk0, walk1, air0, air1, jet (arms up, legs dangling), hurt, dead, wave0, wave1, happy, sad,
scared, sit. Add arms=False to leave the arms off (draw your own arms / gun). Cached, so call it every frame.
"""
import pygame

import outfit as _outfit
import sprite

COL0, ROW0 = sprite.CX - 12, sprite.FOOT - 22      # the surface covers cols CX-12..CX+12, rows FOOT-22..FOOT
NCOL, NROW = 24, 23

POSES = {
    "idle": {}, "blink": {"eyes": "closed"},
    "walk0": {"legs": "walkA"}, "walk1": {"legs": "walkB"},
    "air0": {"legs": "air0", "la": 2, "ra": 2}, "air1": {"legs": "air1", "la": 3, "ra": 3},
    "jet": {"legs": "dangle0", "la": 5, "ra": 5, "eyes": "wide"},
    "hurt": {"eyes": "closed", "mouth": "o", "squash": 1},
    "dead": {"eyes": "dizzy", "mouth": "open", "la": "out", "ra": "out", "legs": "air1"},
    "wave0": {"ra": 4, "eyes": "happy"}, "wave1": {"ra": 5, "eyes": "happy"},
    "happy": {"eyes": "happy", "mouth": "smile", "la": 4, "ra": 4},
    "sad": {"eyes": "worried", "mouth": "flat", "la": -2, "ra": -2},
    "scared": {"eyes": "wide", "mouth": "o", "la": 5, "ra": 5},
    "angry": {"eyes": "angry", "mouth": "flat"},
    "sit": {"legs": "cross", "la": -2, "ra": -2},
}

_cache = {}


def _key(o):
    return tuple(sorted((o or {}).items()))


def frame(o, pose="idle", S=3, flip=False, arms=True, kind="clawd", look=None, tint=None):
    """-> (surface, (anchor_x, anchor_y)). pose: a POSES name or a dict of sprite.pose() fields.
    tint: '#rrggbb' to flash the whole sprite (e.g. white when hit)."""
    pkey = pose if isinstance(pose, str) else tuple(sorted(pose.items()))
    key = (_key(o), pkey, S, flip, arms, kind, look, tint)
    hit = _cache.get(key)
    if hit:
        return hit
    o = _outfit.clean(o)
    pal = sprite.palette(kind, o)
    kw = dict(POSES.get(pose, {})) if isinstance(pose, str) else dict(pose)
    if not arms:
        kw["la"] = kw["ra"] = None
    if look is not None:
        kw["look"] = look
    p = sprite.pose(kind=kind, outfit=o or None, pal=pal, color=pal["body"], **kw)
    (L, top, R, bottom), cells = sprite.build_sprite(p)
    surf = pygame.Surface((NCOL * S, NROW * S), pygame.SRCALPHA)
    body = [(c, r, p["color"]) for r in range(top, bottom + 1) for c in range(L, R + 1)]
    for c, r, col in body + cells:
        x, y = (c - COL0) * S, (r - ROW0) * S
        if 0 <= x < NCOL * S and 0 <= y < NROW * S:
            surf.fill(tint or col, (x, y, S, S))
    if flip:
        surf = pygame.transform.flip(surf, True, False)
    ax, ay = (sprite.CX - COL0) * S, (sprite.FOOT - ROW0) * S
    if flip:
        ax = NCOL * S - ax
    res = (surf, (ax, ay))
    if len(_cache) > 4000:
        _cache.clear()
    _cache[key] = res
    return res


def body_box(S=3):
    """(left, top, width, height) of the standing body relative to the feet anchor - for hitboxes/name tags."""
    return (-6 * S, -10 * S, 12 * S, 10 * S)


def head_y(S=3):
    """Pixels above the feet where a name tag can go (clears most hats)."""
    return 19 * S


def color(o):
    """The player's body colour (for UI dots, team tints, blood-free cartoon effects...)."""
    return sprite.palette("clawd", _outfit.clean(o))["body"]
