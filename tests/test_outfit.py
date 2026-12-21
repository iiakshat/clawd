"""Wardrobe drawing test: every item in every pose draws cells, never the window's transparent colour, and
cleaning keeps good outfits and drops junk. usage: python tests/test_outfit.py"""
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import outfit  # noqa: E402
import sprite  # noqa: E402

ok = fail = 0


def check(name, cond, info=""):
    global ok, fail
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""))
    ok += bool(cond)
    fail += not cond


POSES = [{}, {"legs": "walkA"}, {"legs": "air0", "la": 5, "ra": 5}, {"la": "out", "ra": "out"},
         {"legs": "cross", "la": "cross"}, {"squash": 1}, {"legs": "dangle1", "bob": 1}, {"eyes": "dizzy", "mouth": "open"}]


def cells(o, kind="clawd", **kw):
    pal = sprite.palette(kind, o)
    p = sprite.pose(kind=kind, outfit=o, pal=pal, color=pal["body"], **kw)
    return sprite.build_sprite(p)[1]


base = len(cells({}))
bad, empty, keyed = [], [], []
for slot, (_label, _col, items) in outfit.SLOTS.items():
    for iid, _ in items[1:]:
        o = {slot: iid, slot + "_color": outfit.default_color(slot, iid)}
        for kind in ("clawd", "clawdia", "codex"):
            for kw in POSES:
                try:
                    cs = cells(o, kind, **kw)
                except Exception as e:
                    bad.append((slot, iid, kind, kw, repr(e)))
                    continue
                if any(c[2].lower() == sprite.KEY for c in cs):
                    keyed.append((slot, iid, kind))
        if len(cells(o)) <= base and slot not in ("bracelets", "shoes"):
            empty.append((slot, iid))
check("every item draws in every pose and character", not bad, str(bad[:3]))
check("no item draws nothing", not empty, str(empty))
check("never outputs the transparent key colour", not keyed, str(keyed[:3]))
check("bracelets show when arms are down", len(cells({"bracelets": "gloves"})) > base)
check("shoes show on standing legs", any(c[2] == "#f7f4ef" for c in cells({"shoes": "sneakers"})))

rng = random.Random(3)
outs = [outfit.random_outfit(rng) for _ in range(300)]
check("random outfits are clean", all(outfit.clean(o) == o for o in outs))
check("random outfits draw", all(cells(o) for o in outs[:60]))
junk = {"hat": "sombrero", "hair": "spiky", "hair_color": "red", "body": "#ff00fe", "top": 5, "zzz": 1}
c = outfit.clean(junk)
check("clean drops junk, fixes colours", c == {"hair": "spiky", "hair_color": outfit.default_color("hair", "spiky"),
                                               "body": "#fe01fe"}, str(c))
check("dark bodies get light eyes", outfit.body_palette("#202020")["eye"] != outfit.INK)
print(f"SUMMARY {ok} / {ok + fail}")
sys.exit(1 if fail else 0)
