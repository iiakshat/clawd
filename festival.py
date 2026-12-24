"""festival.py - Clawd's festivals. On special days (Indian calendar plus Christmas and New Year) Clawd and his
friends dress for the occasion by themselves, and the bottom of the screen turns into a scene for it: snowy
ground and falling snow at Christmas, confetti and fireworks at New Year, diyas and sky lanterns at Diwali...

    ev = today()                      # the festival on now, or None (today(date(2027, 3, 22)) -> Holi)
    ev = pick("auto" | "off" | "holi")    # what the settings ask for ("holi" = preview that one any day)
    find("diwali"); EVENTS                 # every festival: id, name, when, outfits, ground, sky, decorations
    o = dress(ev, "clawd", saved_outfit)   # the saved wardrobe outfit with the festival pieces on top
    bd = Backdrop(root, scale)             # a click-through overlay along the bottom of the work area
    bd.set(ev, work_area); bd.update(dt)   # call update ~30 times a second from the pet's loop
    sid = bd.prop("snowman", x, stage=1); bd.set_prop(sid, stage=4); bd.smash(sid); bd.drop(sid)
    bd.firework(x); bd.burst(x, y); bd.puff(x, y, colours); bd.floor()
    bd.rocket((x0, y0), (x1, y1), on_hit, color="#ffffff")   # a firework rocket (or a snowball) thrown at someone

An event: {"id", "name", "when": (month, day) every year or {year: (month, day)}, "days": length, "before" /
"after": days shown around it, "hello": greetings, "outfits": {kind: outfit dict}, "ground", "sky": [kinds],
"deco": [kinds], "scene": the Scene script that acts it out (clawd.py), "verified": False for a guessed date}.
Moon-calendar dates are listed per year (2026-2027, checked against published Indian calendars); a year that
isn't listed simply skips that festival. Add the next year's dates to DATES.

Drawing: pixel art as character rows -> cached PhotoImages (one canvas item each), coordinates in physical screen
px, KEY is the transparent colour (never drawn). The window covers only the bottom BAND of the screen (so nothing
falls over your work) and never takes clicks. Hidden while a full-screen app is in front. Standard library
only (tkinter + ctypes). No public method raises.
"""
import ctypes
import datetime
import math
import random
import tkinter as tk
from ctypes import wintypes as W

KEY = "#ff00fe"
FPS = 20                       # the overlay redraws this often (the pets run at ~33)
BAND = 0.4                     # it covers this share of the screen height, along the bottom (min BAND_MIN px)
BAND_MIN = 300

# ---------------------------------------------------------------- the calendar
# moon-calendar festivals: year -> (month, day) or (month, day, days it lasts). Checked against published Indian
# calendars (2026-12): 2027 and 2028. Add the next year here (a year that isn't listed skips that festival).
DATES = {
    "lohri": {2027: (1, 14), 2028: (1, 14)}, "sankranti": {2027: (1, 15), 2028: (1, 15)},
    "vasant": {2027: (2, 11), 2028: (2, 1)}, "shivratri": {2027: (3, 6), 2028: (2, 23)},
    "eid": {2027: (3, 10), 2028: (2, 27)}, "holi": {2027: (3, 22), 2028: (3, 11)},
    "ugadi": {2027: (4, 7), 2028: (3, 27)}, "rakhi": {2027: (8, 17), 2028: (8, 5)},
    "janmashtami": {2027: (8, 25), 2028: (8, 13)}, "ganesh": {2027: (9, 4), 2028: (8, 23)},
    "onam": {2027: (9, 12), 2028: (9, 1)}, "navratri": {2027: (9, 30, 9), 2028: (9, 19, 8)},
    "dussehra": {2027: (10, 9), 2028: (9, 27)}, "diwali": {2027: (10, 29), 2028: (10, 17)},
    "bhaidooj": {2027: (10, 31), 2028: (10, 19)}, "gurpurab": {2027: (11, 14), 2028: (11, 2)},
}

RED, GREEN, GOLD, WHITE, SAFFRON = "#d9483b", "#3f9a4a", "#f2c14e", "#f7f4ef", "#ff8a3d"


def mix_hex(a, b, k=0.5):
    a, b = a.lstrip("#"), b.lstrip("#")
    return "#" + "".join("%02x" % int(int(a[i:i + 2], 16) * (1 - k) + int(b[i:i + 2], 16) * k) for i in (0, 2, 4))


def _o(**kw):
    """Outfit shorthand: _o(hat=("santa", RED), top=("sweater", GREEN)) -> {"hat": "santa", "hat_color": ...}."""
    out = {}
    for slot, v in kw.items():
        item, col = v if isinstance(v, tuple) else (v, None)
        out[slot] = item
        if col:
            out[slot + "_color"] = col
    return out


EVENTS = [
    {"id": "christmas", "name": "Christmas", "when": (12, 25), "before": 4, "after": 1, "scene": "snowman",
     "hello": ["merry christmas!!", "ho ho ho!", "it's snowing!"],
     "outfits": {"clawd": _o(hat=("santa", RED), neck=("scarf", GREEN), shoes=("boots", "#6b4226")),
                 "clawdia": _o(hat=("santa", RED), top=("dress", RED), neck=("scarf", WHITE), earrings=("studs", GOLD)),
                 "codex": _o(hat=("beanie", GREEN), top=("sweater", GREEN))},
     "ground": "snow", "sky": ["snow"], "deco": ["tree", "gifts"]},
    {"id": "newyear", "name": "New Year", "when": (1, 1), "before": 1, "after": 1, "scene": "fireworks",
     "hello": ["happy new year!!", "new year, new bugs to fix!", "3... 2... 1... yay!"],
     "outfits": {"clawd": _o(hat=("party", "#9b6ee0"), glasses=("shades", "#1e1915"), neck=("bowtie", GOLD)),
                 "clawdia": _o(hat=("party", "#f28fb8"), top=("dress", GOLD), earrings=("hoops", GOLD)),
                 "codex": _o(hat=("tophat", "#2b2b30"), glasses=("shades", "#1e1915"), neck=("bowtie", RED))},
     "ground": "night", "sky": ["confetti", "fireworks"], "deco": ["bench_lights"]},
    {"id": "lohri", "name": "Lohri", "when": DATES["lohri"], "before": 1, "scene": "celebrate",
     "hello": ["happy lohri!", "bonfire time!", "pass the popcorn and rewri!"],
     "outfits": {"clawd": _o(hat=("turban", SAFFRON), top=("kurta", WHITE)),
                 "clawdia": _o(top=("dress", "#e0413a"), neck=("scarf", GOLD), earrings=("dangles", GOLD)),
                 "codex": _o(hat=("beanie", "#2a3f73"), top=("hoodie", "#4a4d55"))},
     "ground": "earth", "sky": ["embers"], "deco": ["bonfire"]},
    {"id": "sankranti", "name": "Makar Sankranti & Pongal", "when": DATES["sankranti"], "before": 0, "after": 1,
     "scene": "celebrate", "hello": ["happy sankranti!", "kites up!", "happy pongal!"],
     "outfits": {"clawd": _o(hat=("backcap", "#f2c84b"), top=("kurta", "#f2c84b")),
                 "clawdia": _o(top=("dress", SAFFRON), earrings=("dangles", GOLD)),
                 "codex": _o(hat=("cap", "#3f6fb5"))},
     "ground": "grass", "sky": ["kites"], "deco": ["pot"]},
    {"id": "republic", "name": "Republic Day", "when": (1, 26), "scene": "celebrate",
     "hello": ["happy republic day!", "jai hind!"],
     "outfits": {"clawd": _o(hat=("topi", WHITE), top=("kurta", WHITE), chain=("medal", GOLD)),
                 "clawdia": _o(top=("dress", GREEN), neck=("scarf", SAFFRON)),
                 "codex": _o(top=("kurta", SAFFRON))},
     "ground": "grass", "sky": ["petals"], "deco": ["flag"]},
    {"id": "vasant", "name": "Vasant Panchami", "when": DATES["vasant"], "scene": "celebrate",
     "hello": ["happy vasant panchami!", "spring is here!"],
     "outfits": {"clawd": _o(top=("kurta", "#f2c84b"), neck=("lei", "#f2c84b")),
                 "clawdia": _o(top=("dress", "#f2c84b"), earrings=("dangles", GOLD)),
                 "codex": _o(top=("tee", "#f2c84b"))},
     "ground": "mustard", "sky": ["petals", "kites"], "deco": []},
    {"id": "shivratri", "name": "Maha Shivratri", "when": DATES["shivratri"], "scene": "celebrate",
     "hello": ["happy maha shivratri!", "om namah shivaya"],
     "outfits": {"clawd": _o(top=("kurta", WHITE), bracelets=("beads", "#6b4226")),
                 "clawdia": _o(top=("dress", WHITE), bracelets=("beads", "#6b4226")),
                 "codex": _o(top=("kurta", "#9aa0a8"))},
     "ground": "night", "sky": ["stars"], "deco": ["diyas", "moon_full"]},
    {"id": "eid", "name": "Eid al-Fitr", "when": DATES["eid"], "after": 1, "scene": "celebrate",
     "verified": False,
     "hello": ["eid mubarak!", "time for sheer khurma!"],
     "outfits": {"clawd": _o(hat=("topi", WHITE), top=("kurta", WHITE)),
                 "clawdia": _o(top=("dress", "#3fb8a6"), earrings=("dangles", GOLD), bracelets=("bangles", GOLD)),
                 "codex": _o(top=("kurta", "#9aa0a8"))},
     "ground": "night", "sky": ["stars", "lanterns"], "deco": ["moon"]},
    {"id": "holi", "name": "Holi", "when": DATES["holi"], "before": 1, "scene": "celebrate",
     "hello": ["happy holi!!", "bura na mano, holi hai!", "colours everywhere!"],
     "outfits": {"clawd": _o(top=("kurta", WHITE), glasses=("shades", "#1e1915")),
                 "clawdia": _o(top=("dress", WHITE), earrings=("studs", GOLD)),
                 "codex": _o(top=("tee", WHITE), hat=("backcap", "#3f6fb5"))},
     "ground": "holi", "sky": ["colour"], "deco": []},
    {"id": "ugadi", "name": "Ugadi & Gudi Padwa", "when": DATES["ugadi"], "scene": "celebrate",
     "hello": ["happy ugadi!", "happy gudi padwa!", "happy new year (again)!"],
     "outfits": {"clawd": _o(top=("kurta", GOLD), hat=("topi", WHITE)),
                 "clawdia": _o(top=("dress", "#3fb8a6"), earrings=("dangles", GOLD)),
                 "codex": _o(top=("kurta", "#9aa0a8"))},
     "ground": "earth", "sky": ["petals"], "deco": ["gudi", "rangoli"]},
    {"id": "baisakhi", "name": "Baisakhi", "when": (4, 14), "scene": "celebrate",
     "hello": ["happy baisakhi!", "balle balle!", "the wheat is ready!"],
     "outfits": {"clawd": _o(hat=("turban", "#f2c84b"), top=("kurta", WHITE)),
                 "clawdia": _o(top=("dress", SAFFRON), neck=("scarf", "#e0413a")),
                 "codex": _o(hat=("turban", "#3f6fb5"), top=("kurta", "#4a4d55"))},
     "ground": "wheat", "sky": ["petals"], "deco": ["dhol"]},
    {"id": "independence", "name": "Independence Day", "when": (8, 15), "scene": "celebrate",
     "hello": ["happy independence day!", "jai hind!", "kites up!"],
     "outfits": {"clawd": _o(hat=("topi", WHITE), top=("kurta", WHITE), neck=("scarf", SAFFRON)),
                 "clawdia": _o(top=("dress", GREEN), neck=("scarf", SAFFRON)),
                 "codex": _o(top=("kurta", SAFFRON))},
     "ground": "grass", "sky": ["kites"], "deco": ["flag"]},
    {"id": "rakhi", "name": "Raksha Bandhan", "when": DATES["rakhi"], "scene": "celebrate",
     "hello": ["happy raksha bandhan!", "look at my rakhi!"],
     "outfits": {"clawd": _o(top=("kurta", "#3f6fb5"), bracelets=("beads", RED)),
                 "clawdia": _o(top=("dress", "#f28fb8"), earrings=("dangles", GOLD), bracelets=("bangles", GOLD)),
                 "codex": _o(top=("kurta", "#4a4d55"), bracelets=("beads", GOLD))},
     "ground": "earth", "sky": ["petals"], "deco": ["rangoli"]},
    {"id": "janmashtami", "name": "Janmashtami", "when": DATES["janmashtami"], "scene": "celebrate",
     "hello": ["happy janmashtami!", "govinda aala re!", "who stole the butter?"],
     "outfits": {"clawd": _o(hat=("crown", GOLD), top=("kurta", "#f2c84b")),
                 "clawdia": _o(top=("dress", "#4f8be8"), earrings=("dangles", GOLD)),
                 "codex": _o(top=("tee", SAFFRON))},
     "ground": "earth", "sky": ["petals"], "deco": ["handi"]},
    {"id": "ganesh", "name": "Ganesh Chaturthi", "when": DATES["ganesh"], "after": 1, "scene": "celebrate",
     "hello": ["ganpati bappa morya!", "modak for everyone!"],
     "outfits": {"clawd": _o(top=("kurta", SAFFRON), neck=("lei", "#f2c84b")),
                 "clawdia": _o(top=("dress", "#e0413a"), earrings=("dangles", GOLD)),
                 "codex": _o(top=("kurta", "#f2c84b"))},
     "ground": "earth", "sky": ["petals"], "deco": ["dhol", "modak", "rangoli"]},
    {"id": "onam", "name": "Onam", "when": DATES["onam"], "scene": "celebrate",
     "hello": ["happy onam!", "sadhya time!", "look at the pookalam!"],
     "outfits": {"clawd": _o(top=("kurta", WHITE), neck=("lei", "#f2c84b")),
                 "clawdia": _o(top=("dress", WHITE), chain=("chain", GOLD), earrings=("dangles", GOLD)),
                 "codex": _o(top=("kurta", WHITE))},
     "ground": "grass", "sky": ["petals"], "deco": ["pookalam"]},
    {"id": "navratri", "name": "Navratri", "when": DATES["navratri"], "scene": "celebrate",
     "hello": ["happy navratri!", "garba night!", "dandiya time!"],
     "outfits": {"clawd": _o(top=("kurta", "#e0413a"), bracelets=("bangles", GOLD)),
                 "clawdia": _o(top=("dress", "#9b6ee0"), earrings=("dangles", GOLD), bracelets=("bangles", GOLD)),
                 "codex": _o(top=("kurta", "#3fb8a6"))},
     "ground": "earth", "sky": ["petals"], "deco": ["diyas", "rangoli"]},
    {"id": "dussehra", "name": "Dussehra", "when": DATES["dussehra"], "scene": "celebrate",
     "hello": ["happy dussehra!", "good wins over evil!"],
     "outfits": {"clawd": _o(hat=("crown", GOLD), top=("kurta", SAFFRON)),
                 "clawdia": _o(top=("dress", "#e0413a"), earrings=("dangles", GOLD)),
                 "codex": _o(hat=("horns", RED), top=("kurta", "#4a4d55"))},
     "ground": "earth", "sky": ["fireworks"], "deco": ["effigy"]},
    {"id": "diwali", "name": "Diwali", "when": DATES["diwali"], "before": 2, "scene": "celebrate",
     "hello": ["happy diwali!!", "shubh deepavali!", "light all the diyas!"],
     "outfits": {"clawd": _o(top=("kurta", "#7a2e3a"), neck=("lei", "#f2c84b")),
                 "clawdia": _o(top=("dress", "#d94a9a"), earrings=("dangles", GOLD), bracelets=("bangles", GOLD),
                               chain=("pendant", GOLD)),
                 "codex": _o(top=("kurta", "#2b2b30"), glasses=("shades", "#1e1915"))},
     "ground": "night", "sky": ["lanterns", "fireworks"], "deco": ["diyas", "rangoli"]},
    {"id": "bhaidooj", "name": "Bhai Dooj", "when": DATES["bhaidooj"], "scene": "celebrate",
     "hello": ["happy bhai dooj!"],
     "outfits": {"clawd": _o(top=("kurta", GOLD)),
                 "clawdia": _o(top=("dress", "#f28fb8"), earrings=("dangles", GOLD)),
                 "codex": _o(top=("kurta", "#4a4d55"))},
     "ground": "night", "sky": ["lanterns"], "deco": ["diyas"]},
    {"id": "childrens", "name": "Children's Day", "when": (11, 14), "scene": "celebrate",
     "hello": ["happy children's day!", "balloons!!"],
     "outfits": {"clawd": _o(hat=("backcap", "#e0413a"), top=("striped", "#4f8be8")),
                 "clawdia": _o(hat=("party", "#f28fb8"), top=("overalls", "#f28fb8")),
                 "codex": _o(hat=("party", "#3fc7e0"))},
     "ground": "grass", "sky": ["balloons"], "deco": []},
    {"id": "halloween", "name": "Halloween", "when": (10, 31), "night": True, "scene": "celebrate",
     "hello": ["happy halloween!", "trick or treat!", "boo!"],
     "outfits": {"clawd": _o(hat=("horns", RED), back=("cape", "#2b2b30")),
                 "clawdia": _o(hat=("catears", "#2b2b30"), top=("dress", "#9b6ee0")),
                 "codex": _o(hat=("halo", GOLD), back=("wings", WHITE))},
     "ground": "spooky", "sky": ["bats", "stars"], "deco": ["pumpkins", "moon_full"]},
    {"id": "gurpurab", "name": "Guru Nanak Jayanti", "when": DATES["gurpurab"], "scene": "celebrate",
     "verified": False, "hello": ["happy gurpurab!", "waheguru!"],
     "outfits": {"clawd": _o(hat=("turban", SAFFRON), top=("kurta", WHITE)),
                 "clawdia": _o(top=("dress", WHITE), neck=("scarf", SAFFRON)),
                 "codex": _o(hat=("turban", "#2a3f73"), top=("kurta", WHITE))},
     "ground": "night", "sky": ["stars"], "deco": ["diyas"]},
]


# ---------------------------------------------------------------- the stories
# Every festival plays in three acts (clawd.py FestScene): "solo" - something silly with Clawd alone, "duo" -
# something sweet with Clawdia, "codex" - Codex pranks them and gets it back. "tour" is what Clawd tells you between
# the acts when you watch a preview. Speech: lists of lines; duo "say" is [(who, line)] with who "a" (Clawd) or "b".
#   solo effect: boom (prop blows up in his face), splash (colour all over him), lift (a kite / balloons / rocket
#     carries him up), stuffed (eats one too many), yuck (one bitter bite), spooked (something pops out), slip
#     (falls over), doze (falls asleep standing), dizzy (spins till he drops), panic (runs around), reach (jumps
#     for the hanging pot, it lands on him)
#   duo kind: together (around a prop), give (one hands the other a prop: "from": "a" | "b"), dance
#   codex hit: knock (blasts them away), tint (colours them), steal (takes the prop), scare, faint (Clawd only)
#   ammo / payback: an ART name thrown, or "#rrggbb" for a blob of colour
SOOT = "#4a3f3a"
SOLO_FX = ("boom", "splash", "lift", "stuffed", "yuck", "spooked", "slip", "doze", "dizzy", "panic", "reach")
DUO_KINDS = ("together", "give", "dance")
CODEX_HITS = ("knock", "tint", "steal", "scare", "faint")
ACT_NAMES = {"solo": "Clawd's bit", "duo": "With Clawdia", "codex": "Codex shows up"}

STORIES = {
    "christmas": {
        "tour": ["it's christmas!! first: I catch snowflakes on my tongue. watch!",
                 "now the best part. let me bring Clawdia - we're building a snowman!",
                 "...why do I hear Codex typing?"],
        "solo": {"text": "Clawd catches snowflakes on his tongue... until the whole tree drops its snow on him.",
                 "effect": "splash", "colors": ["#ffffff", "#eef4fb", "#dfe9f5"], "tint": "#e6eef8",
                 "say": ["snowflakes taste like... clouds!", "aaah... one more..."],
                 "end": ["...brrr. I'm the snowman now.", "it went in my ears."]},
        "duo": {"text": "Clawd and Clawdia roll a snowman together. Clawdia calls him 'our son'.", "script": "snowman"},
        "codex": {"text": "Codex types 'rm -rf snowman' and smashes it. Snowball war - Codex loses.",
                  "script": "snowman"}},
    "newyear": {
        "tour": ["new year! I've got ONE big rocket. what could go wrong?",
                 "let me get Clawdia - we've got the best bench for the fireworks!",
                 "is that Codex... with a rocket?"],
        "solo": {"text": "Clawd lights one big rocket. It takes him with it. He sees the moon.",
                 "effect": "lift", "prop": "rocketbig", "colors": ["#ffd84a", "#ff8a3d", "#e0413a"],
                 "say": ["new year, new me! one rocket...", "3... 2... 1..."],
                 "end": ["I SAW THE MOON", "...happy new year from up there!"]},
        "duo": {"text": "They watch the fireworks from a bench, swinging their feet. 'happy new year <3'",
                "script": "bench"},
        "codex": {"text": "Codex fires a rocket at the bench. Both fly. Clawdia admits it was kinda pretty.",
                  "script": "bench"}},
    "lohri": {
        "tour": ["lohri! bonfire, popcorn, rewri... watch me feed the fire!",
                 "let me get Clawdia - bhangra round the bonfire!", "uh oh. Codex smells the gajak."],
        "solo": {"text": "Clawd throws ALL the popcorn into the bonfire at once. Popcorn storm.",
                 "effect": "boom", "prop": "popcorn", "colors": ["#fff3c4", "#ffffff", "#ffd84a"], "tint": None,
                 "say": ["a little popcorn for the fire...", "ok ALL the popcorn"],
                 "end": ["it's raining popcorn!", "*crunch* ...happy lohri"]},
        "duo": {"text": "They dance bhangra round the bonfire.", "kind": "dance",
                "colors": ["#ffd84a", "#ff8a3d", "#e0413a"],
                "say": [("a", "balle balle! dance with me?"), ("b", "only if you don't step on my feet <3")]},
        "codex": {"text": "Codex steals all the gajak. They pelt him with popcorn.", "hit": "steal", "prop": "mithai",
                  "say": "> gajak.steal()", "back": ["CODEX! that's for the fire!", "give it BACK"],
                  "payback": "popcorn", "end": "> worth it. crunchy."}},
    "sankranti": {
        "tour": ["sankranti! kite day! watch my kite go SO high...",
                 "pongal is ready - let me call Clawdia!", "...is that a kite-cutter? CODEX."],
        "solo": {"text": "Clawd flies his kite. The wind takes the kite... and Clawd.", "effect": "lift",
                 "prop": "kite", "colors": ["#ff6fa5", "#ffd84a"],
                 "say": ["watch my kite go SO high", "the wind is getting... strong..."],
                 "end": ["I'm the kite now!!", "...who's flying who?"]},
        "duo": {"text": "They share sweet pongal from the clay pot.", "kind": "together", "prop": "pot",
                "colors": ["#ffd84a", "#ff8a3d", "#e0413a"],
                "say": [("a", "pongalo pongal! it's boiling over!"), ("b", "that means good luck <3"),
                        ("a", "first bite is yours")]},
        "codex": {"text": "Codex yells 'kai po che!' and cuts their kite. They throw til laddoos at him.",
                  "hit": "knock", "ammo": "kite", "say": "> kai po che!!",
                  "back": ["MY KITE!", "it was a NICE kite"], "payback": "laddoo",
                  "end": "> ow. til laddoos are HARD."}},
    "republic": {
        "tour": ["republic day! I've been practising my parade march. watch!",
                 "let me get Clawdia, I made her something!", "...why is Codex holding a cannon?"],
        "solo": {"text": "Clawd practises his parade march and trips over his own feet.", "effect": "slip",
                 "say": ["left, right, left, right...", "and a big salute!"],
                 "end": ["...the parade will forgive me.", "I meant to do that."]},
        "duo": {"text": "Clawd gives Clawdia a tiny paper flag.", "kind": "give", "prop": "miniflag",
                "colors": ["#ff9933", "#ffffff", "#138808"],
                "say": [("a", "a flag for you, ma'am!"), ("b", "aww, jai hind <3")]},
        "codex": {"text": "Codex fires a confetti cannon right at them. They answer with laddoos.", "hit": "knock",
                  "ammo": "#ff9933", "say": "> confetti_cannon.fire()",
                  "back": ["CODEX!", "that's not how parades work!"], "payback": "laddoo",
                  "end": "> ok ok. jai hind."}},
    "vasant": {
        "tour": ["vasant panchami - everything is yellow! even the sweets. watch...",
                 "let me find Clawdia, I picked her a flower!", "...Codex is eyeing the laddoos."],
        "solo": {"text": "Clawd eats one yellow laddoo. Then six more. He becomes a laddoo.", "effect": "stuffed",
                 "prop": "laddoo", "say": ["yellow sweets for vasant!", "one more... one more..."],
                 "end": ["*burp* ...happy spring.", "I am a laddoo now."]},
        "duo": {"text": "Clawd gives Clawdia a yellow flower.", "kind": "give", "prop": "flower",
                "colors": ["#ffd84a", "#f2d23a", "#ffffff"],
                "say": [("a", "a yellow flower, like spring"), ("b", "Clawd!! <3")]},
        "codex": {"text": "Codex steals the laddoos. They throw flowers at him. He's confused.", "hit": "steal",
                  "prop": "laddoo", "say": "> laddoo.exe acquired", "back": ["hey!", "those were for us!"],
                  "payback": "flower", "end": "> you're throwing... flowers? cute."}},
    "shivratri": {
        "tour": ["maha shivratri - I'm staying awake ALL night. watch me!",
                 "let me get Clawdia, we'll light diyas together.", "...something's moving in the dark."],
        "solo": {"text": "Clawd swears he'll stay awake all night. He falls asleep standing up.", "effect": "doze",
                 "say": ["staying up ALL night. easy.", "*yawn* totally... awake..."],
                 "end": ["I'M AWAKE. I was meditating.", "om namah... zzz"]},
        "duo": {"text": "They light diyas together under the full moon.", "kind": "together", "prop": "diya0",
                "colors": ["#ffd84a", "#ff8a3d", "#ffe9a8"],
                "say": [("a", "let's light a diya together"), ("b", "they look like stars <3")]},
        "codex": {"text": "Codex jumps out of the dark: BOO. They make him sit for the night prayer instead.",
                  "hit": "scare", "say": "> BOO.", "back": ["CODEX!! not tonight!", "my heart!"],
                  "payback": "flower", "end": "> sorry. om namah shivaya."}},
    "eid": {
        "tour": ["eid mubarak! there's sheer khurma. just ONE bowl, I promise.",
                 "let me find Clawdia - I've got her eidi!", "...here comes Codex asking for eidi."],
        "solo": {"text": "Clawd promises himself one bowl of sheer khurma. He has five.", "effect": "stuffed",
                 "prop": "bowl", "say": ["sheer khurma! just one bowl...", "ok two... three..."],
                 "end": ["*burp* eid mubarak!", "I can't move. worth it."]},
        "duo": {"text": "Clawd gives Clawdia her eidi.", "kind": "give", "prop": "gift",
                "colors": ["#3fb8a6", "#ffd84a", "#ffffff"],
                "say": [("a", "eid mubarak! here's your eidi"), ("b", "eid mubarak, Clawd <3")]},
        "codex": {"text": "Codex demands eidi and runs off with the sweets. Payback: more sweets, at speed.",
                  "hit": "steal", "prop": "mithai", "say": "> where is MY eidi?",
                  "back": ["you have to ASK, Codex!", "manners!"], "payback": "mithai",
                  "end": "> ok fine. eid mubarak, nerds."}},
    "holi": {
        "tour": ["holi! festival of colours! watch what I do with this balloon...",
                 "ooh let me bring Clawdia! I'm SO excited", "uh oh... I think Codex heard us."],
        "solo": {"text": "Clawd fills a water balloon with colour. It pops in his face. He's pink now.",
                 "effect": "splash", "prop": "wballoon", "colors": ["#ff4fa3", "#ff8ac2", "#b66bff"],
                 "tint": "#ff7ab8", "say": ["one balloon, full of colour...", "just a bit more water..."],
                 "end": ["...I'm pink now.", "worth it."]},
        "duo": {"text": "Clawd gently puts gulal on Clawdia's cheek. She blushes pinker than him.", "kind": "give",
                "colors": ["#ff4fa3", "#ffd84a", "#4fd16a"],
                "say": [("a", "can I put a little colour on you?"), ("b", "only if it's pink <3")]},
        "codex": {"text": "Codex dumps a whole bucket of blue on them. They chase him till he's a rainbow.",
                  "hit": "tint", "ammo": "#3fa8ff", "tint": "#6fb4ff", "say": "> bucket.pour()",
                  "back": ["CODEX!!", "oh you're getting it now"], "payback": "#b66bff",
                  "payback_tint": "#c58cff", "end": "> bura na mano... holi hai?"}},
    "ugadi": {
        "tour": ["happy ugadi! time for ugadi pachadi - six tastes! watch my face...",
                 "let me call Clawdia, we'll make a rangoli!", "...is Codex walking toward our rangoli?"],
        "solo": {"text": "Clawd tastes ugadi pachadi: sweet, sour, salty... BITTER. He turns green.",
                 "effect": "yuck", "prop": "bowl", "tint": "#8fbf5a",
                 "say": ["ugadi pachadi! sweet, sour, salty...", "mmm... wait..."],
                 "end": ["BITTER!! who put neem in it?!", "that's... life, I guess."]},
        "duo": {"text": "They make a rangoli together. His is crooked. She loves it.", "kind": "together",
                "prop": "rangoli", "colors": ["#ff6fa5", "#ffd84a", "#3fa8ff"],
                "say": [("a", "let's make a rangoli!"), ("b", "yours is crooked. I love it <3")]},
        "codex": {"text": "Codex throws colour on the rangoli. They throw flowers back.", "hit": "knock",
                  "ammo": "#ff6fa5", "say": "> rangoli.exe has stopped", "back": ["OUR RANGOLI", "CODEX!"],
                  "payback": "flower", "end": "> ok it was pretty. sorry."}},
    "baisakhi": {
        "tour": ["baisakhi! harvest time! watch my bhangra!",
                 "let me get Clawdia - she dances better than me.", "...Codex is near the lassi."],
        "solo": {"text": "Clawd does bhangra way too hard and falls over.", "effect": "slip",
                 "say": ["balle balle! watch my bhangra!", "shoulders! SHOULDERS!"],
                 "end": ["...my back.", "nailed it. mostly."]},
        "duo": {"text": "They dance bhangra together to the dhol.", "kind": "dance",
                "colors": ["#f2c84b", "#ff8a3d", "#4fb06a"],
                "say": [("a", "dance with me?"), ("b", "balle balle <3")]},
        "codex": {"text": "Codex steals the lassi. They pelt him with laddoos.", "hit": "steal", "prop": "bowl",
                  "say": "> lassi.steal()", "back": ["the LASSI", "Codex, NO"], "payback": "laddoo",
                  "end": "> sweet lassi. sweet revenge."}},
    "rakhi": {
        "tour": ["raksha bandhan... wait. what if Clawdia ties me a rakhi?!",
                 "ok. let me face her. I'm brave. I'm brave...", "...why is Codex holding a rakhi?"],
        "solo": {"text": "Clawd panics: what if Clawdia ties him a rakhi? He has a crush on her!",
                 "effect": "panic", "say": ["wait. raksha bandhan?", "what if Clawdia ties me a rakhi?!"],
                 "end": ["NOT bhai-zoned. not today!", "I'll hide. forever."]},
        "duo": {"text": "Clawdia laughs and gives him chocolate instead. 'relax, you're not my brother.'",
                "kind": "give", "from": "b", "prop": "chocolate", "colors": ["#ff6fa5", "#ffd84a", "#e0413a"],
                "say": [("a", "c-clawdia! no rakhi please!"), ("b", "relax. you're not my brother <3")]},
        "codex": {"text": "Codex ties a rakhi on Clawd: '> I'm your brother now'. Clawd faints.", "hit": "faint",
                  "ammo": "rakhi", "say": "> I'm your brother now :)", "back": ["NOOO", "hehe. cute brothers"],
                  "payback": "chocolate", "end": "> love you too, bro."}},
    "independence": {
        "tour": ["independence day! my tiranga kite will fly the highest. watch!",
                 "let me get Clawdia - our tiny flag needs hoisting!", "...that's a kite-cutter. CODEX."],
        "solo": {"text": "Clawd's tiranga kite flies so high it takes him along.", "effect": "lift",
                 "prop": "kite", "colors": ["#ff9933", "#138808"],
                 "say": ["my tiranga kite will fly the highest!", "higher... HIGHER..."],
                 "end": ["I can see Delhi from here!", "jai hind from the sky!"]},
        "duo": {"text": "They hoist a tiny flag together and salute.", "kind": "together", "prop": "miniflag",
                "colors": ["#ff9933", "#ffffff", "#138808"],
                "say": [("a", "let's hoist our tiny flag"), ("b", "jai hind! <3")]},
        "codex": {"text": "Codex cuts their kite. They pelt him with jalebis.", "hit": "knock", "ammo": "kite",
                  "say": "> kai po che!!", "back": ["MY KITE", "jalebi time."], "payback": "jalebi",
                  "end": "> ok. sweet revenge. literally."}},
    "janmashtami": {
        "tour": ["janmashtami! the butter pot is hanging up there. I WILL reach it.",
                 "let me find Clawdia, I saved her some makhan!", "...a wild makhan chor appears. Codex."],
        "solo": {"text": "Clawd jumps and jumps for the dahi handi. He gets it. It gets him.", "effect": "reach",
                 "prop": "handi", "colors": ["#fff3c4", "#ffffff", "#ffd84a"], "tint": "#fff0c8",
                 "say": ["the butter pot! I must reach it!", "jump... JUMP..."],
                 "end": ["got it! ...it got me.", "makhan chor? more like makhan covered."]},
        "duo": {"text": "Clawd brings Clawdia a bowl of makhan. 'such a little krishna'.", "kind": "give",
                "prop": "bowl", "colors": ["#4f8be8", "#ffd84a", "#ffffff"],
                "say": [("a", "for you - a little makhan"), ("b", "such a little krishna <3")]},
        "codex": {"text": "Codex steals the butter. They throw curd at him.", "hit": "steal", "prop": "handi",
                  "say": "> makhan.steal()", "back": ["THE BUTTER", "get him!"], "payback": "#fff3c4",
                  "payback_tint": "#fff0c8", "end": "> worth it. so buttery."}},
    "ganesh": {
        "tour": ["ganpati bappa morya! bappa loves modaks. so do I. watch.",
                 "let me get Clawdia, the dhol is playing!", "...Codex is looking at the modaks."],
        "solo": {"text": "Clawd eats bappa's modaks. All 21 of them.", "effect": "stuffed", "prop": "modak",
                 "say": ["modak! bappa's favourite!", "bappa won't mind if I have... 21"],
                 "end": ["*burp* ganpati bappa morya!", "my tummy is a modak now."]},
        "duo": {"text": "They dance to the dhol together.", "kind": "dance",
                "colors": ["#ff8a3d", "#e0413a", "#ffd84a"],
                "say": [("a", "dance with me to the dhol!"), ("b", "bappa morya! <3")]},
        "codex": {"text": "Codex steals the modaks. They shower him with flowers.", "hit": "steal", "prop": "modak",
                  "say": "> modak.exe acquired", "back": ["those were for BAPPA", "Codex!!"],
                  "payback": "flower", "end": "> modak acquired. morya!"}},
    "onam": {
        "tour": ["happy onam! look at our pookalam! let me get a closer look...",
                 "sadhya time! let me call Clawdia.", "...Codex is holding banana chips. aggressively."],
        "solo": {"text": "Clawd admires the pookalam, leans in too far and falls into it.", "effect": "slip",
                 "say": ["look at our pookalam!", "let me get a closer look..."],
                 "end": ["...I'm a pookalam now.", "flowers in my mouth."]},
        "duo": {"text": "They share a sadhya - 26 dishes for two.", "kind": "together", "prop": "leaf",
                "colors": ["#4fb06a", "#ffd84a", "#ffffff"],
                "say": [("a", "sadhya for two?"), ("b", "26 dishes. let's go <3")]},
        "codex": {"text": "Codex throws banana chips at them. They answer with flowers.", "hit": "knock",
                  "ammo": "chips", "say": "> banana_chips.throw()", "back": ["CODEX!", "on ONAM?!"],
                  "payback": "flower", "end": "> happy onam. ow."}},
    "navratri": {
        "tour": ["navratri! garba time! watch me spin!",
                 "let me get Clawdia - dandiya needs two!", "...Codex has dandiya sticks. why does he have sticks."],
        "solo": {"text": "Clawd spins and spins at garba until the floor spins too.", "effect": "dizzy",
                 "say": ["garba time! spin, spin, spin...", "faster! FASTER!"],
                 "end": ["the floor is spinning...", "nine nights of this?!"]},
        "duo": {"text": "They play dandiya together.", "kind": "dance", "colors": ["#9b6ee0", "#e0413a", "#ffd84a"],
                "say": [("a", "dandiya with me?"), ("b", "try to keep up <3")]},
        "codex": {"text": "Codex joins in, swinging his dandiya at their heads. They chase him with flowers.",
                  "hit": "knock", "ammo": "dandiya", "say": "> dandiya.swing()", "back": ["OW!", "that's not garba!"],
                  "payback": "flower", "end": "> that's how dandiya works, right?"}},
    "dussehra": {
        "tour": ["dussehra! good beats evil. I'll light ravan with one flaming arrow!",
                 "let me get Clawdia, she'll love the fireworks.", "...Codex says he's ravan now. great."],
        "solo": {"text": "Clawd fires one flaming arrow at ravan... it fizzles, he checks, KABOOM.", "effect": "boom",
                 "prop": "arrow", "colors": ["#ffd84a", "#ff8a3d", "#e0413a"], "tint": SOOT,
                 "say": ["time to burn ravan! one arrow...", "why is nothing happen-"],
                 "end": ["...good wins. barely.", "my eyebrows. I had eyebrows."]},
        "duo": {"text": "They watch the effigy fireworks together.", "kind": "together",
                "colors": ["#ffd84a", "#ff8a3d", "#e0413a"],
                "say": [("a", "good always wins. like us."), ("b", "so cheesy. I love it <3")]},
        "codex": {"text": "Codex shows up 'as ravan' and throws crackers. They fire arrows back.", "hit": "knock",
                  "ammo": "cracker", "say": "> I'm ravan now. muhaha", "back": ["NOT FUNNY", "arrows, now!"],
                  "payback": "arrow", "end": "> ok ok, good wins. this time."}},
    "diwali": {
        "tour": ["happy diwali! I've got one anaar. lighting it now...",
                 "let me bring Clawdia, we'll light diyas together!", "...I smell a sutli bomb. CODEX."],
        "solo": {"text": "Clawd lights an anaar. Nothing. He leans in to check. KABOOM. Soot face.",
                 "effect": "boom", "prop": "anaar", "colors": ["#ffd84a", "#ff8a3d", "#ffffff"], "tint": SOOT,
                 "say": ["one anaar... lighting it...", "...is it broken? let me check"],
                 "end": ["...happy diwali. *cough*", "my face is a diya now."]},
        "duo": {"text": "They light diyas together. 'you're my favourite light'.", "kind": "together",
                "prop": "diya0", "colors": ["#ffd84a", "#ff8a3d", "#d94a9a"],
                "say": [("a", "let's light a diya together"), ("b", "you're my favourite light <3")]},
        "codex": {"text": "Codex throws a sutli bomb under them. They chase him with sparklers.", "hit": "knock",
                  "ammo": "cracker", "say": "> sutli_bomb.throw()", "back": ["CODEX!!", "ok. sparklers. NOW."],
                  "payback": "#ffd84a", "end": "> happy diwali!! ...ow."}},
    "bhaidooj": {
        "tour": ["bhai dooj - so many sweets for the puja. just tasting one...",
                 "let me find Clawdia. she won't put a tilak on ME, right? right?", "...Codex has a tilak plate."],
        "solo": {"text": "Clawd 'tastes' the puja sweets. All of them.", "effect": "stuffed", "prop": "mithai",
                 "say": ["just tasting one sweet...", "for quality control..."],
                 "end": ["*burp* the sweets are good. were good.", "oops."]},
        "duo": {"text": "Clawdia gives him a sweet: 'relax, you're not my brother'.", "kind": "give", "from": "b",
                "prop": "mithai", "colors": ["#f28fb8", "#ffd84a", "#ffffff"],
                "say": [("a", "bhai dooj... you're not gonna-"), ("b", "relax. you're not my brother <3")]},
        "codex": {"text": "Codex puts a tilak on Clawd: 'love you bro'. Clawd faints.", "hit": "faint",
                  "ammo": "#e0413a", "say": "> tilak for my bro!", "back": ["NOT AGAIN", "hehe"],
                  "payback": "mithai", "end": "> love you bro."}},
    "childrens": {
        "tour": ["children's day! balloons! I'll hold ALL of them.",
                 "let me get Clawdia, I bought her a lollipop!", "...Codex has a water gun."],
        "solo": {"text": "Clawd holds all the balloons. They lift him off the ground.", "effect": "lift",
                 "prop": "balloons", "colors": ["#e0413a", "#4a7fe0", "#ffd84a"],
                 "say": ["balloons! I'll hold them all!", "they're... pulling..."],
                 "end": ["I'm FLYING!", "best children's day ever"]},
        "duo": {"text": "Clawd gives Clawdia a lollipop. 'you big kid'.", "kind": "give", "prop": "lolly",
                "colors": ["#ff6fa5", "#ffd84a", "#3fc7e0"],
                "say": [("a", "a lollipop for you!"), ("b", "you big kid <3")]},
        "codex": {"text": "Codex soaks them with a water gun. They soak him back.", "hit": "tint", "ammo": "#3fa8ff",
                  "tint": "#8fc8ff", "say": "> water_gun.fire()", "back": ["COLD!", "water fight!!"],
                  "payback": "#3fa8ff", "payback_tint": "#8fc8ff", "end": "> ok I deserved that."}},
    "gurpurab": {
        "tour": ["happy gurpurab! langar time - everyone eats together.",
                 "let me get Clawdia, we'll light diyas.", "...Codex wants extra kada prasad."],
        "solo": {"text": "At langar they keep serving Clawd. He can't say no.", "effect": "stuffed", "prop": "bowl",
                 "say": ["langar! everyone eats together", "oh, more? I can't say no..."],
                 "end": ["*happy burp* waheguru", "so full. so happy."]},
        "duo": {"text": "They light diyas together.", "kind": "together", "prop": "diya0",
                "colors": ["#ffd84a", "#ff8a3d", "#ffffff"],
                "say": [("a", "let's light diyas for gurpurab"), ("b", "so peaceful <3")]},
        "codex": {"text": "Codex grabs all the prasad. They gently throw flowers until he shares.", "hit": "steal",
                  "prop": "mithai", "say": "> extra prasad pls", "back": ["Codex, you SHARE it!", "sharing!!"],
                  "payback": "flower", "end": "> sharing is caring. sorry."}},
    "halloween": {
        "tour": ["happy halloween! I'm carving a pumpkin. what could possibly-",
                 "let me get Clawdia, she's scared of ghosts. I'll protect her!",
                 "...why is there a ghost with a halo?"],
        "solo": {"text": "Clawd carves a pumpkin. A ghost pops out. He is NOT scared. (he is.)", "effect": "spooked",
                 "prop": "pumpkin", "say": ["a pumpkin! let me carve a face...", "hmm. it's... humming?"],
                 "end": ["I WAS NOT SCARED", "...that was a test. I passed."]},
        "duo": {"text": "Clawd brings Clawdia candy and promises to protect her from ghosts.", "kind": "give",
                "prop": "candy", "colors": ["#ff8a3d", "#9b6ee0", "#ffd84a"],
                "say": [("b", "I'm scared of ghosts..."), ("a", "I'll protect you! (please no ghosts)")]},
        "codex": {"text": "Codex in a sheet: BOO. Clawd screams highest. They pelt him with pumpkins.",
                  "hit": "scare", "say": "> BOOOO.", "back": ["AAAAH", "...Codex? CODEX!"],
                  "payback": "pumpkin", "end": "> trick AND treat."}},
}


def story(ev):
    """The three-act story of a festival (a gentle generic one if it has none)."""
    st = STORIES.get(ev["id"]) if ev else None
    if st:
        return st
    hello = (ev or {}).get("hello") or ["yay!"]
    return {"tour": [hello[0], "let me get Clawdia!", "...uh oh. Codex."],
            "solo": {"text": "Clawd dances.", "effect": "dizzy", "say": hello[:2], "end": ["wheee"]},
            "duo": {"text": "They celebrate together.", "kind": "dance", "colors": CONFETTI,
                    "say": [("a", hello[0]), ("b", "<3")]},
            "codex": {"text": "Codex pranks them.", "hit": "knock", "ammo": "cracker", "say": "> surprise",
                      "back": ["CODEX!"], "payback": "flower", "end": "> worth it."}}


def find(eid):
    return next((e for e in EVENTS if e["id"] == eid), None)


def span(ev, year):
    """(first day, last day) the festival shows in that year (its date's year), or None if it has no date."""
    w = ev["when"]
    md = w.get(year) if isinstance(w, dict) else w
    if not md:
        return None
    try:
        day = datetime.date(year, md[0], md[1])
    except ValueError:
        return None
    days = md[2] if len(md) > 2 else ev.get("days", 1)
    return (day - datetime.timedelta(days=ev.get("before", 0)),
            day + datetime.timedelta(days=days - 1 + ev.get("after", 0)))


def today(day=None, hour=None):
    """The festival on that date (default: now), or None. The one with the nearest main day wins; on a real tie a
    "night" festival (Halloween) wins after 6 pm and gives way before it."""
    try:
        if day is None:
            now = datetime.datetime.now()
            day, hour = now.date(), now.hour if hour is None else hour
        hour = 12 if hour is None else hour
        best = None
        for ev in EVENTS:
            for y in (day.year - 1, day.year, day.year + 1):
                s = span(ev, y)
                if s and s[0] <= day <= s[1]:
                    main = s[0] + datetime.timedelta(days=ev.get("before", 0))
                    d = abs((day - main).days) + (0.0 if bool(ev.get("night")) == (hour >= 18) else 0.5)
                    if best is None or d < best[0]:
                        best = (d, ev)
        return best[1] if best else None
    except Exception:
        return None


def pick(setting, day=None):
    """The festival to show for the settings value: "auto" (by date), "off", or an id (preview it)."""
    if setting == "off":
        return None
    if setting and setting != "auto":
        return find(setting)
    return today(day)


def dress(ev, kind, base):
    """base outfit (the saved wardrobe) with the festival's pieces for that kind on top (body colour kept)."""
    out = dict(base or {})
    if not ev:
        return out
    fest = ev["outfits"].get(kind) or ev["outfits"].get("clawd") or {}
    for slot, item in fest.items():
        if not slot.endswith("_color"):
            out[slot] = item
            out[slot + "_color"] = fest.get(slot + "_color") or out.get(slot + "_color")
            if out[slot + "_color"] is None:
                out.pop(slot + "_color")
    return out


def next_date(ev, day=None):
    """The festival's next main day on or after day (default today), or None if no date is known yet."""
    day = day or datetime.date.today()
    for y in (day.year - 1, day.year, day.year + 1, day.year + 2):
        s = span(ev, y)
        if s and s[1] >= day:
            return s[0] + datetime.timedelta(days=ev.get("before", 0))
    return None


def upcoming(day=None, n=30):
    """[(first day, event)] of the next n festivals from that date, soonest first (for the menu)."""
    day = day or datetime.date.today()
    out = []
    for ev in EVENTS:
        for y in (day.year, day.year + 1):
            s = span(ev, y)
            if s and s[1] >= day:
                out.append((s[0] + datetime.timedelta(days=ev.get("before", 0)), ev))
                break
    return sorted(out, key=lambda t: t[0])[:n]


# ---------------------------------------------------------------- pixel art (rows; "." = clear)

ART = {
    "tree": ["......y......", ".....yyy.....", "......g......", ".....ggg.....", "....gg1gg....", "...ggggggg...",
             ".....ggg.....", "....g2ggg....", "...ggggg3g...", "..ggggggggg..", ".....ggg.....", "...g1ggggg...",
             "..gggggg2gg..", ".gg3ggggggg1.", "ggggggggggggg", ".....ttt.....", ".....ttt....."],
    "gift": ["..r.r..", "...r...", "bbbrbbb", "bbbrbbb", "bbbrbbb"],
    "gift2": [".y.y.", "..y..", "ryyyr", "rryrr", "rryrr"],
    "snow0": ["..wwww..", ".wwwwww.", "wwwwwwww", "wwwwwwww", ".wwwwww."],
    "bench": ["DDDDDDDDDDDDDDDDDDDDDDDDDDDDDD", "D............................D", "DDDDDDDDDDDDDDDDDDDDDDDDDDDDDD",
              "D............................D", "dddddddddddddddddddddddddddddd", "DDDDDDDDDDDDDDDDDDDDDDDDDDDDDD",
              ".D..........................D.", ".D..........................D.", ".D..........................D."],
    "diya0": [".y.", ".o.", "ddd", ".d."], "diya1": ["..y", ".o.", "ddd", ".d."],
    "flag0": ["kooooooooo", "kooooooooo", "kwwwwbwwww", "kwwwbbbwww", "kwwwwbwwww", "kgggggggggg",
              "kgggggggggg", "k", "k", "k", "k", "k", "k", "k", "k", "k", "k", "k", "k", "k", "kk"],
    "flag1": ["k.oooooooo", "kooooooooo", "kwwwwbwwww", "kwwwbbbwww", "kwwwwwbwww", "kgggggggggg",
              "k.gggggggg", "k", "k", "k", "k", "k", "k", "k", "k", "k", "k", "k", "k", "k", "kk"],
    "logs": ["..d.....d..", ".ddd...ddd.", "...ddddd...", "ddddddddddd"],
    "fire0": ["....y....", "...yoy...", "..yooor..", ".yoorroy.", ".orrrrro."],
    "fire1": [".....y...", "..yyoy...", "..yoooy..", ".yorrroy.", "oorrrrroo"],
    "moon": ["..wwww.", ".www...", "www....", "www....", "www....", ".www...", "..wwww."],
    "moon_full": [".wwww.", "wwwwww", "wwwwww", "wwwwww", "wwwwww", ".wwww."],
    "kite": ["..k..", ".kpk.", "kpppk", ".kpk.", "..k..", "..r..", ".r...", "..r.."],
    "lantern": [".yy.", "yooy", "yooy", "yooy", ".rr."],
    "balloon": [".bbb.", "bbbbb", "bbbbb", ".bbb.", "..k..", "..k..", ".k...", "..k.."],
    "pot": ["..ddd..", ".ddddd.", "ddyydyd", ".ddddd.", "..ddd.."],
    "handi": ["..r..", "..r..", "..r..", ".ddd.", "ddydd", "dyddd", "ddddd", ".ddd."],
    "dhol": [".rrrrr.", "wkkkkkw", "wkykykw", "wkkkkkw", ".rrrrr."],
    "modak": ["...w...", "..www..", ".wwwww.", "wwwwwww", "ddddddd"],
    "gudi": ["...r...", "..ooo..", "..ooo..", "...k...", ".yyyyy.", "..yyy..", "...k...", "...k...", "...k...",
             "...k...", "...k...", "...k...", "...k...", "..ddd.."],
    "effigy": ["..y.y.y.y..", ".yyyyyyyyy.", "..wwwwwww..", "..wkwwwkw..", "..wwwrwww..", "..wkkkkkw..",
               "...wwwww...", ".rrrrrrrrr.", "rrryrrryrrr", "rr.rrrrr.rr", "rr.ryyyr.rr", "w..rrrrr..w",
               "...rrrrr...", "...rr.rr...", "...rr.rr...", "...rr.rr...", "...kk.kk...", "...kk.kk..."],
    # story props
    "rocketbig": ["..r..", ".rrr.", ".ryr.", ".rrr.", ".rwr.", ".rrr.", "..k..", "..k..", "..k..", "..k.."],
    "popcorn": ["wyw.w", ".wwyw", "rwrwr", "rwrwr", ".rwr."],
    "mithai": ["rrrrrrr", "rlolylr", "rrrrrrr"],
    "laddoo": [".ll.", "llll", "llll", ".ll."],
    "miniflag": ["kSSS", "kwNw", "kJJJ", "k...", "k...", "k..."],
    "flower": [".y.y.", "yyoyy", ".yyy.", "..G..", ".GG..", "..G.."],
    "bowl": ["..w.w..", ".w.w...", "yyyyyyy", ".nnnnn.", "..nnn.."],
    "leaf": ["GGGGGGGGG", "GwyoGrwlG", "GGGGGGGGG"],
    "wballoon": [".mm.", "mmmm", "mmmm", ".mm.", "..k."],
    "chocolate": ["rrnnn", "rrnDn", "rrnnn", "rrnDn"],
    "rakhi": ["..ooo..", "rroyorr", "..ooo.."],
    "jalebi": [".ooo.", "o.o.o", "o.ooo", "ooo.."],
    "chips": ["y.y.", ".yy.", "yy.y"],
    "dandiya": ["r....", ".y...", "..r..", "...y.", "....r"],
    "arrow": ["r....o.", "kkkkkoo", "r....o."],
    "anaar": ["..y..", "..k..", ".ror.", ".rrr.", "rrorr", "rrrrr"],
    "cracker": ["...y", "..k.", ".nn.", "nnnn", "nnnn", ".nn."],
    "balloons": ["rr.bb", "rr.bb", ".yy..", ".yy..", "..k..", ".k.k.", "..k.."],
    "lolly": [".mwm.", "mwmwm", ".mwm.", "..w..", "..w..", "..w.."],
    "candy": ["v.ooo.v", ".vooov.", "v.ooo.v"],
    "pumpkin": ["...G...", ".ooooo.", "ooBoBoo", "ooooooo", "oBBBBBo", ".ooooo."],
    "ghost": [".www.", "wwwww", "wBwBw", "wwwww", "wwBww", "wwwww", "w.w.w"],
    "bat0": ["B...B", "BB.BB", ".BBB."], "bat1": ["..B..", "BBBBB", "B...B"],
}
COLORS = {"y": "#ffd84a", "g": "#2f8a3e", "t": "#6b4226", "1": "#e0413a", "2": "#4a7fe0", "3": "#ffd84a",
          "r": "#e0413a", "b": "#4a7fe0", "w": "#f7f4ef", "o": "#ff8a3d", "d": "#a0522d", "D": "#6b3a1e",
          "k": "#3a2a22", "p": "#ff6fa5", "l": "#f2a53a", "n": "#8a5a32", "v": "#9b6ee0", "G": "#4fb06a",
          "m": "#ff9ec0", "B": "#2b2433", "S": "#ff9933", "J": "#138808", "N": "#1f2a8a"}
SEAT = 5                       # bench seat height, cells above the floor
LIGHTS = ["#e0413a", "#ffd84a", "#4a7fe0", "#ff6fa5"]
CONFETTI = ["#e0413a", "#ffd84a", "#4a7fe0", "#4fb06a", "#ff6fa5", "#9b6ee0", "#f7f4ef"]
GULAL = ["#ff4fa3", "#ffd84a", "#4fd16a", "#3fa8ff", "#ff8a3d", "#b66bff"]
PETALS = ["#ff8a3d", "#ffd84a", "#ff6fa5", "#e0413a"]
GROUNDS = {                # (top colour, body colours, speckle colours)
    "snow": ("#ffffff", ["#eef4fb", "#dfe9f5"], ["#c9d9ee", "#ffffff"]),
    "grass": ("#6fc15a", ["#4fa645", "#3f8f3a"], ["#ffd84a", "#ff6fa5", "#ffffff"]),
    "earth": ("#c98a4b", ["#b0703a", "#985f30"], ["#ffd84a", "#e0413a"]),
    "wheat": ("#f2c84b", ["#d9a83a", "#b98a2c"], ["#f7e08a", "#8a6a20"]),
    "mustard": ("#f2d23a", ["#5fae45", "#4f9a3a"], ["#ffe14a", "#ffd84a"]),
    "holi": ("#f0e0c8", ["#e6d2b4", "#d9c3a2"], GULAL),
    "night": ("#4a4f7a", ["#3a3f66", "#2f3355"], ["#ffd84a", "#8a90c0"]),
    "spooky": ("#5a3f7a", ["#46305f", "#3a2850"], ["#ff8a3d", "#8a6fb0"]),
}

# ---------------------------------------------------------------- win32 (click-through, full-screen check)
try:
    _u32 = ctypes.WinDLL("user32")
    _GetWindowLong = _u32.GetWindowLongW
    _GetWindowLong.restype, _GetWindowLong.argtypes = W.LONG, (W.HWND, ctypes.c_int)
    _SetWindowLong = _u32.SetWindowLongW
    _SetWindowLong.restype, _SetWindowLong.argtypes = W.LONG, (W.HWND, ctypes.c_int, W.LONG)
    _SetWindowPos = _u32.SetWindowPos
    _SetWindowPos.restype = W.BOOL
    _SetWindowPos.argtypes = (W.HWND, W.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.UINT)
    _ShowWindow = _u32.ShowWindow
    _ShowWindow.restype, _ShowWindow.argtypes = W.BOOL, (W.HWND, ctypes.c_int)
    _GetAncestor = _u32.GetAncestor
    _GetAncestor.restype, _GetAncestor.argtypes = W.HWND, (W.HWND, W.UINT)
    _GetForegroundWindow = _u32.GetForegroundWindow
    _GetForegroundWindow.restype, _GetForegroundWindow.argtypes = W.HWND, ()
    _GetWindowRect = _u32.GetWindowRect
    _GetWindowRect.restype, _GetWindowRect.argtypes = W.BOOL, (W.HWND, ctypes.POINTER(W.RECT))
    _MonitorFromWindow = _u32.MonitorFromWindow
    _MonitorFromWindow.restype, _MonitorFromWindow.argtypes = W.HMONITOR, (W.HWND, W.DWORD)
    _GetClassName = _u32.GetClassNameW
    _GetClassName.restype, _GetClassName.argtypes = ctypes.c_int, (W.HWND, W.LPWSTR, ctypes.c_int)

    class _MI(ctypes.Structure):
        _fields_ = [("cbSize", W.DWORD), ("rcMonitor", W.RECT), ("rcWork", W.RECT), ("dwFlags", W.DWORD)]
    _GetMonitorInfo = _u32.GetMonitorInfoW
    _GetMonitorInfo.restype, _GetMonitorInfo.argtypes = W.BOOL, (W.HMONITOR, ctypes.POINTER(_MI))
except Exception:  # pragma: no cover - non-Windows
    _u32 = None

EX_CLICK_THROUGH = 0x80000 | 0x20 | 0x80 | 0x08000000   # LAYERED | TRANSPARENT | TOOLWINDOW | NOACTIVATE


def fullscreen_app():
    """True when the window in front covers its whole monitor (a video, a game, a slideshow)."""
    try:
        h = _GetForegroundWindow()
        if not h:
            return False
        buf = ctypes.create_unicode_buffer(64)
        _GetClassName(h, buf, 64)
        if buf.value in ("Progman", "WorkerW", "Shell_TrayWnd"):
            return False
        r = W.RECT()
        _GetWindowRect(h, ctypes.byref(r))
        mi = _MI()
        mi.cbSize = ctypes.sizeof(mi)
        if not _GetMonitorInfo(_MonitorFromWindow(h, 2), ctypes.byref(mi)):
            return False
        m = mi.rcMonitor
        return r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom
    except Exception:
        return False


# ---------------------------------------------------------------- the overlay

class Backdrop:
    """The festival scenery on a click-through overlay covering one monitor's work area: ground along the bottom
    (where the pets walk), things in the sky, decorations, and props the scenes use."""

    def __init__(self, root, scale=5, area=None):
        self.root, self.S = root, max(2, int(scale))
        self.area = self.band(area or (0, 0, 1920, 1040))
        self.ev = None
        self.win = self.cv = self.hwnd = None
        self.shown = False
        self.on_show = None              # called after showing (raise the pets above it)
        self.t = self.acc = 0.0
        self.parts = []                  # sky things
        self.bits = []                   # bursts, debris, smoke: {"x", "y", "vx", "vy", "c", "life", "age", "g", "s"}
        self.rockets = []
        self.props = {}
        self.next_id = 1
        self.imgs = {}
        self.ground_img = None
        self.next_fw = 3.0
        self.next_full = 0.0
        self.full = False
        self.enabled = True

    # ------------------------------------------------ public
    def set(self, ev, area=None):
        """Show the scenery of ev (None hides it). area: the work area (left, top, right, bottom) it stands on."""
        try:
            if area and self.band(area) != self.area:
                self.area = self.band(area)
                self.ground_img = None
                if self.win:
                    self._geometry()
            if ev is not self.ev:
                self.ev, self.parts, self.bits, self.rockets, self.props = ev, [], [], [], {}
                self.ground_img = None
            if not ev or not self.enabled:
                self._hide()
        except Exception:
            pass

    @staticmethod
    def band(wa):
        l, t, r, b = (int(v) for v in wa)
        return (l, max(t, b - max(BAND_MIN, int((b - t) * BAND))), r, b)

    def set_scale(self, s):
        self.S = max(2, int(s))
        self.imgs, self.ground_img = {}, None

    def floor(self):
        return self.area[3]

    def prop(self, kind, x, **kw):
        pid = self.next_id
        self.next_id += 1
        self.props[pid] = dict(kw, kind=kind, x=float(x), t=self.t)
        return pid

    def set_prop(self, pid, **kw):
        if pid in self.props:
            self.props[pid].update(kw)

    def drop(self, pid):
        self.props.pop(pid, None)

    def smash(self, pid):
        """Break a prop into flying chunks (Codex's speciality)."""
        p = self.props.pop(pid, None)
        if not p:
            return
        S, fy = self.S, self.floor()
        col = "#f7f4ef" if p["kind"] == "snowman" else "#a0522d"
        for _ in range(26):
            self._bit(p["x"] + random.uniform(-6, 6) * S, fy - random.uniform(2, 18) * S, random.uniform(-260, 260),
                      random.uniform(-520, -160), random.choice([col, col, "#dfe9f5", "#ff8a3d", "#3a2a22"]),
                      random.uniform(0.8, 1.6), 900, random.choice((1, 2)))

    def burst(self, x, y, colors=None, n=46, speed=260):
        colors = colors or random.sample(CONFETTI, 2)
        for i in range(n):
            a = i / n * math.tau + random.uniform(-0.1, 0.1)
            v = speed * random.uniform(0.6, 1.0)
            self._bit(x, y, math.cos(a) * v, math.sin(a) * v, random.choice(colors), random.uniform(0.9, 1.4), 120, 1)

    def puff(self, x, y, colors, n=14):
        for _ in range(n):
            self._bit(x, y, random.uniform(-90, 90), random.uniform(-160, -40), random.choice(colors),
                      random.uniform(0.6, 1.2), 60, random.choice((1, 2)))

    def firework(self, x=None, top=None, colors=None):
        """A rocket whooshes up from the ground and bursts."""
        l, t, r, b = self.area
        x = x if x is not None else random.uniform(l + 80, r - 80)
        y1 = top if top is not None else random.uniform(t + (b - t) * 0.12, t + (b - t) * 0.4)
        self.rockets.append({"x0": x, "y0": b, "x1": x + random.uniform(-30, 30), "y1": y1, "t": 0.0,
                             "dur": random.uniform(0.9, 1.3), "hit": None,
                             "boom": colors or random.sample(CONFETTI, 2)})

    def rocket(self, src, dst, on_hit=None, dur=1.1, color=None, boom=None, img=None):
        """A firework rocket (with color: a snowball / a fistful of colour; with img: an ART thing, e.g. a laddoo)
        from src to dst, in an arc; on_hit() when it arrives."""
        self.rockets.append({"x0": src[0], "y0": src[1], "x1": dst[0], "y1": dst[1], "t": 0.0, "dur": dur,
                             "hit": on_hit, "boom": boom or ["#ffd84a", "#ff8a3d", "#e0413a"], "arc": True,
                             "color": color or (None if img not in ART else "img"), "img": img if img in ART else None})

    def throw(self, what, src, dst, on_hit=None, dur=0.7, boom=None):
        """Throw an ART thing ("laddoo") or a blob of colour ("#rrggbb") from src to dst."""
        if isinstance(what, str) and what.startswith("#"):
            return self.rocket(src, dst, on_hit, dur, color=what, boom=boom or [what, mix_hex(what, "#ffffff")])
        return self.rocket(src, dst, on_hit, dur, boom=boom or ["#ffd84a", "#ffffff"], img=what)

    def heart(self, x, y, colors=None, size=1.0):
        """A burst of sparks in the shape of a heart (the romantic moments)."""
        colors = colors or ["#ff6fa5", "#e0413a", "#ffd0e0"]
        for i in range(40):
            a = i / 40 * math.tau
            hx = 16 * math.sin(a) ** 3
            hy = -(13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a))
            self._bit(x, y, hx * 9 * size, hy * 9 * size, random.choice(colors), 1.3, 0, 1)

    def update(self, dt):
        try:
            self._update(dt)
        except Exception:
            pass

    def destroy(self):
        try:
            if self.win:
                self.win.destroy()
        except Exception:
            pass
        self.win = None

    # ------------------------------------------------ simulation
    def _bit(self, x, y, vx, vy, c, life, g=300, s=1):
        if len(self.bits) < 500:
            self.bits.append({"x": x, "y": y, "vx": vx, "vy": vy, "c": c, "life": life, "age": 0.0, "g": g, "s": s})

    def _update(self, dt):
        if not self.ev or not self.enabled:
            return self._hide()
        self.t += dt
        if self.t >= self.next_full:
            self.next_full = self.t + 1.0
            self.full = fullscreen_app()
        if self.full:
            return self._hide()
        self._sky(dt)
        for b in self.bits:
            b["age"] += dt
            b["vy"] += b["g"] * dt
            b["x"] += b["vx"] * dt
            b["y"] += b["vy"] * dt
            b["vx"] *= 1 - 0.8 * dt
        self.bits = [b for b in self.bits if b["age"] < b["life"]]
        for r in self.rockets:
            r["t"] += dt
            if r["t"] >= r["dur"] and not r.get("done"):
                r["done"] = True
                if r.get("img"):
                    self.puff(r["x1"], r["y1"], r["boom"], 8)
                elif r.get("color"):
                    self.puff(r["x1"], r["y1"], r["boom"], 18)
                else:
                    self.burst(r["x1"], r["y1"], r["boom"], 34 if r.get("hit") else 50)
                if r.get("hit"):
                    try:
                        r["hit"]()
                    except Exception:
                        pass
            elif not r.get("done") and not r.get("color") and random.random() < 0.7:
                x, y = self._rocket_pos(r)
                self._bit(x, y, random.uniform(-20, 20), random.uniform(10, 40), "#c9c2b8", 0.5, 0, 1)
        self.rockets = [r for r in self.rockets if not r.get("done")]
        self.acc += dt
        if self.acc < 1 / FPS:
            return
        self.acc = 0.0
        self._show()
        self._draw()

    def _rocket_pos(self, r):
        k = min(1.0, r["t"] / r["dur"])
        x = r["x0"] + (r["x1"] - r["x0"]) * k
        y = r["y0"] + (r["y1"] - r["y0"]) * k
        if r.get("arc"):
            y -= math.sin(math.pi * k) * 120
        return x, y

    def _sky(self, dt):
        l, t, r, b = self.area
        w, S = r - l, self.S
        sky = self.ev.get("sky", [])
        want = {"bats": 6, "snow": 60, "confetti": 40, "petals": 26, "stars": 18, "kites": 5, "lanterns": 9,
                "balloons": 8, "colour": 0, "embers": 0, "fireworks": 0}
        for kind in sky:
            n = sum(1 for p in self.parts if p["k"] == kind)
            for _ in range(max(0, want.get(kind, 0) - n)):
                self.parts.append(self._new_part(kind, fresh=n == 0))
        if "fireworks" in sky and self.t >= self.next_fw:
            self.next_fw = self.t + random.uniform(2.5, 6.0)
            self.firework()
        if "colour" in sky and random.random() < dt * 0.9:       # a puff of gulal somewhere on the ground
            self.puff(random.uniform(l + 40, r - 40), b - 3 * S, random.sample(GULAL, 2), 22)
        if "embers" in sky and "bonfire" in self.ev.get("deco", []) and random.random() < dt * 8:
            x = l + w * 0.18
            self._bit(x + random.uniform(-3, 3) * S, b - 6 * S, random.uniform(-20, 20), random.uniform(-90, -50),
                      random.choice(["#ffd84a", "#ff8a3d"]), random.uniform(1.0, 2.0), -10, 1)
        for p in self.parts:
            p["age"] += dt
            k = p["k"]
            if k in ("snow", "confetti", "petals"):
                p["y"] += p["vy"] * dt
                p["x"] += math.sin(p["age"] * p["f"] + p["ph"]) * p["sway"] * dt
                if p["y"] > b:
                    p.update(self._new_part(k))
            elif k == "bats":
                p["x"] += p["vx"] * dt
                p["y"] += math.sin(p["age"] * 3 + p["ph"]) * 30 * dt
                if not l - 60 < p["x"] < r + 60:
                    p.update(self._new_part(k, fresh=False))
            elif k in ("lanterns", "balloons"):
                p["y"] -= p["vy"] * dt
                p["x"] += math.sin(p["age"] * 0.8 + p["ph"]) * 12 * dt
                if p["y"] < t - 10 * S:
                    p.update(self._new_part(k))

    def _new_part(self, kind, fresh=True):
        l, t, r, b = self.area
        S = self.S
        x = random.uniform(l, r)
        y = random.uniform(t, b) if fresh else t - random.uniform(0, 60)
        p = {"k": kind, "x": x, "y": y, "age": random.uniform(0, 5), "ph": random.uniform(0, 6.3),
             "f": random.uniform(0.8, 2.0)}
        if kind == "bats":
            side = random.choice((-1, 1))
            p.update(y=random.uniform(t, t + (b - t) * 0.5), vx=-side * random.uniform(60, 130),
                     x=x if fresh else (l - 40 if side < 0 else r + 40))
        elif kind == "snow":
            p.update(vy=random.uniform(30, 70) * S / 5, sway=random.uniform(10, 30), s=random.choice((1, 1, 2)),
                     c=random.choice(["#ffffff", "#eef4fb", "#dfe9f5"]))
        elif kind == "confetti":
            p.update(vy=random.uniform(40, 80) * S / 5, sway=random.uniform(20, 50), s=1, c=random.choice(CONFETTI))
        elif kind == "petals":
            p.update(vy=random.uniform(25, 50) * S / 5, sway=random.uniform(20, 45), s=1, c=random.choice(PETALS))
        elif kind == "stars":
            p.update(y=random.uniform(t, t + (b - t) * 0.45), s=1, c="#ffe9a8")
        elif kind == "kites":
            p.update(y=random.uniform(t + (b - t) * 0.08, t + (b - t) * 0.35), c=random.choice(CONFETTI))
        elif kind == "lanterns":
            p.update(y=b - random.uniform(0, 1) * (b - t) if fresh else b + random.uniform(0, 80),
                     vy=random.uniform(18, 34) * S / 5)
        elif kind == "balloons":
            p.update(y=b - random.uniform(0, 1) * (b - t) if fresh else b + random.uniform(0, 80),
                     vy=random.uniform(30, 55) * S / 5, c=random.choice(CONFETTI[:6]))
        return p

    # ------------------------------------------------ window
    def _build(self):
        win = tk.Toplevel(self.root)
        win.withdraw()
        win.overrideredirect(True)
        win.configure(bg=KEY)
        win.attributes("-topmost", True)
        win.attributes("-transparentcolor", KEY)
        self.win = win
        self.cv = tk.Canvas(win, bg=KEY, highlightthickness=0, bd=0, takefocus=0)
        self.cv.pack(fill="both", expand=True)
        self._geometry()
        win.deiconify()
        win.update_idletasks()
        try:
            self.hwnd = _GetAncestor(win.winfo_id(), 2) or win.winfo_id()
            ex = _GetWindowLong(self.hwnd, -20)
            _SetWindowLong(self.hwnd, -20, ex | EX_CLICK_THROUGH)
            _ShowWindow(self.hwnd, 0)
        except Exception:
            win.withdraw()
        self.shown = False

    def _geometry(self):
        l, t, r, b = self.area
        self.win.geometry("%dx%d%+d%+d" % (r - l, b - t, l, t))
        self.cv.configure(width=r - l, height=b - t)

    def _show(self):
        if self.shown:
            return
        if self.win is None:
            self._build()
        try:
            if self.hwnd and _u32:
                _SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010 | 0x0040)
            else:
                self.win.deiconify()
        except Exception:
            pass
        self.shown = True
        if self.on_show:
            try:
                self.on_show()
            except Exception:
                pass

    def _hide(self):
        if not self.shown:
            return
        self.shown = False
        try:
            self.cv.delete("all")
            self.ground_img = None
            if self.hwnd and _u32:
                _ShowWindow(self.hwnd, 0)
            else:
                self.win.withdraw()
        except Exception:
            pass

    # ------------------------------------------------ drawing
    def img(self, name, colors=None, rows=None):
        """PhotoImage of an ART entry (or rows), one canvas pixel block per cell; cached."""
        rows = rows or ART[name]
        colors = colors or COLORS
        key = (tuple(rows), tuple(sorted(colors.items())), self.S)
        im = self.imgs.get(key)
        if im is None:
            S = self.S
            im = tk.PhotoImage(master=self.root, width=max(map(len, rows)) * S, height=len(rows) * S)
            for y, row in enumerate(rows):
                for x, ch in enumerate(row):
                    c = colors.get(ch)
                    if c:
                        im.put(c, to=(x * S, y * S, x * S + S, y * S + S))
            if len(self.imgs) > 300:
                self.imgs.clear()
            self.imgs[key] = im
        return im

    def _ground(self):
        """The ground strip along the bottom, built once per festival / screen size."""
        l, t, r, b = self.area
        S, kind = self.S, self.ev.get("ground", "grass")
        top_c, body, speck = GROUNDS.get(kind, GROUNDS["grass"])
        snow = kind == "snow"
        cols, rows = (r - l) // S + 1, 6 if snow else 4
        im = tk.PhotoImage(master=self.root, width=cols * S, height=rows * S)
        rng = random.Random(kind)
        for c in range(cols):
            bump = math.sin(c * 0.21) + math.sin(c * 0.07)
            hgt = (3 + int(bump + 1.2) if snow else 3 + (bump > 0.9))     # snow piles up in drifts
            for k in range(hgt):
                y = rows - 1 - k
                col = top_c if k == hgt - 1 else body[(c // 3 + k) % len(body)]
                if k < hgt - 1 and rng.random() < 0.08:
                    col = rng.choice(speck)
                im.put(col, to=(c * S, y * S, c * S + S, y * S + S))
            if kind in ("grass", "mustard", "wheat") and rng.random() < 0.12:   # a blade or a flower above it
                col = rng.choice(speck) if kind != "wheat" else "#e0b040"
                im.put(col, to=(c * S, (rows - hgt - 1) * S, c * S + S, (rows - hgt) * S)) if rows - hgt - 1 >= 0 \
                    else None
        self.ground_img = im

    def _draw(self):
        cv, S = self.cv, self.S
        l, t, r, b = self.area
        cv.delete("all")
        if self.ground_img is None:
            self._ground()
        ev, tt = self.ev, self.t
        deco = ev.get("deco", [])
        w = r - l
        fy = b - t                                       # the floor, in canvas px
        # the sky first (behind the decorations)
        for p in self.parts:
            x, y = p["x"] - l, p["y"] - t
            k = p["k"]
            if k == "stars":
                if int(tt * 2 + p["ph"]) % 3:
                    cv.create_rectangle(x, y, x + S, y + S, fill=p["c"], width=0)
            elif k == "kites":
                bob = math.sin(tt * 1.3 + p["ph"]) * 12
                kx, ky = x + math.sin(tt * 0.4 + p["ph"]) * 30, y + bob
                cv.create_line(kx + 2 * S, ky + 5 * S, kx - 60, fy - 3 * S, fill="#7a6a60")
                cv.create_image(kx, ky, image=self.img("kite", dict(COLORS, p=p["c"])), anchor="nw")
            elif k == "lanterns":
                cv.create_image(x, y, image=self.img("lantern"), anchor="nw")
            elif k == "bats":
                cv.create_image(x, y, image=self.img("bat%d" % (int(tt * 6 + p["ph"]) % 2)), anchor="nw")
            elif k == "balloons":
                cv.create_image(x, y, image=self.img("balloon", dict(COLORS, b=p["c"])), anchor="nw")
            else:
                s = p.get("s", 1) * S * (0.6 if k == "snow" else 1)
                cv.create_rectangle(x, y, x + s, y + s, fill=p["c"], width=0)
        if "moon" in deco or "moon_full" in deco:
            name = "moon" if "moon" in deco else "moon_full"
            cv.create_image(w - 160, 60, image=self.img(name, dict(COLORS, w="#fff3c4")), anchor="nw")
        if "handi" in deco:                              # a pot of butter hanging high above the middle
            hx = w * 0.5
            cv.create_line(hx + 2.5 * S, 0, hx + 2.5 * S, (b - t) * 0.45, fill="#7a6a60", width=max(1, S // 3))
            cv.create_image(hx, (b - t) * 0.45, image=self.img("handi"), anchor="nw")
        cv.create_image(0, fy, image=self.ground_img, anchor="sw")
        # decorations standing on the ground
        g = fy - 2 * S                                   # their base sinks a little into the ground
        if "tree" in deco:
            lit = {str(i + 1): LIGHTS[(i + int(tt * 2)) % len(LIGHTS)] for i in range(3)}
            star = "#ffd84a" if int(tt * 1.5) % 2 else "#fff3a0"
            cv.create_image(w * 0.08, g, image=self.img("tree", dict(COLORS, y=star, **lit)), anchor="s")
        if "gifts" in deco:
            cv.create_image(w * 0.08 + 9 * S, g, image=self.img("gift"), anchor="s")
            cv.create_image(w * 0.08 - 8 * S, g, image=self.img("gift2"), anchor="s")
        if "diyas" in deco:
            n = max(6, int(w / (S * 30)))
            for i in range(n):
                x = (i + 0.5) * w / n
                cv.create_image(x, g, image=self.img("diya%d" % (int(tt * 5 + i) % 2)), anchor="s")
        if "flag" in deco:
            cv.create_image(w * 0.9, g, image=self.img("flag%d" % (int(tt * 3) % 2), dict(COLORS, o="#ff9933",
                                                                                           g="#138808", b="#000080")),
                            anchor="sw")
        if "bonfire" in deco:
            x = w * 0.18
            cv.create_image(x, g, image=self.img("logs"), anchor="s")
            cv.create_image(x, g - 3 * S, image=self.img("fire%d" % (int(tt * 6) % 2)), anchor="s")
        if "pumpkins" in deco:
            for fx in (0.06, 0.13, 0.84, 0.93):
                cv.create_image(w * fx, g, image=self.img("pumpkin"), anchor="s")
        if "pot" in deco:
            cv.create_image(w * 0.12, g, image=self.img("pot"), anchor="s")
        if "dhol" in deco:
            cv.create_image(w * 0.1, g, image=self.img("dhol"), anchor="s")
        if "modak" in deco:
            cv.create_image(w * 0.1 + 10 * S, g, image=self.img("modak"), anchor="s")
        if "gudi" in deco:
            cv.create_image(w * 0.08, g, image=self.img("gudi"), anchor="s")
        if "effigy" in deco:
            cv.create_image(w * 0.88, g, image=self.img("effigy"), anchor="s")
        if "rangoli" in deco or "pookalam" in deco:
            for fx in (0.3, 0.7):
                self._rangoli(cv, w * fx, fy - S, "pookalam" in deco)
        # props from the scenes
        for p in self.props.values():
            self._draw_prop(cv, p, p["x"] - l, g)
        for rk in self.rockets:
            x, y = self._rocket_pos(rk)
            x, y = x - l, y - t
            if rk.get("img"):
                cv.create_image(x, y, image=self.img(rk["img"]))
            elif rk.get("color"):
                cv.create_oval(x - S, y - S, x + S, y + S, fill=rk["color"], outline="#c9d9ee")
            else:
                cv.create_rectangle(x - S / 2, y - S, x + S / 2, y + S, fill="#e0413a", width=0)
                cv.create_rectangle(x - S / 2, y + S, x + S / 2, y + 2 * S, fill="#ffd84a", width=0)
        for bt in self.bits:
            if bt["life"] - bt["age"] < 0.3 and int(bt["age"] * 14) % 2:
                continue
            s = bt["s"] * S * 0.8
            x, y = bt["x"] - l, bt["y"] - t
            cv.create_rectangle(x, y, x + s, y + s, fill=bt["c"], width=0)

    def _rangoli(self, cv, x, y, flowers):
        S = self.S
        rings = (["#e0413a", "#ffd84a", "#4fb06a", "#ff8a3d"] if flowers
                 else ["#ff6fa5", "#ffd84a", "#3fa8ff", "#f7f4ef"])
        for i, c in enumerate(rings):
            rw, rh = (8 - i * 2) * S, (2.4 - i * 0.55) * S
            cv.create_oval(x - rw, y - rh, x + rw, y + rh, fill=c, width=0)

    def _draw_prop(self, cv, p, x, g):
        S, k = self.S, p["kind"]
        if k == "snowman":
            st = p.get("stage", 1)
            balls = [(7, 0), (5, 6), (4, 11)][:min(3, st)]
            for wcells, lift in balls:
                r = wcells * S / 2
                cy = g - lift * S - r
                cv.create_oval(x - r, cy - r, x + r, cy + r, fill="#f7f4ef", outline="#dfe9f5", width=max(1, S // 3))
            if st >= 3:                                  # face
                hy = g - 11 * S - 2 * S
                cv.create_rectangle(x - 1.5 * S, hy - S, x - 0.5 * S, hy, fill="#1e1915", width=0)
                cv.create_rectangle(x + 0.5 * S, hy - S, x + 1.5 * S, hy, fill="#1e1915", width=0)
                cv.create_rectangle(x, hy, x + 2 * S, hy + S, fill="#ff8a3d", width=0)
                cv.create_rectangle(x - 0.5 * S, g - 5 * S, x + 0.5 * S, g - 4 * S, fill="#1e1915", width=0)
                cv.create_rectangle(x - 0.5 * S, g - 8 * S, x + 0.5 * S, g - 7 * S, fill="#1e1915", width=0)
            if st >= 4:                                  # hat, scarf, stick arms
                hy = g - 15 * S
                cv.create_rectangle(x - 2.5 * S, hy, x + 2.5 * S, hy + S, fill="#2b2b30", width=0)
                cv.create_rectangle(x - 1.5 * S, hy - 3 * S, x + 1.5 * S, hy, fill="#2b2b30", width=0)
                cv.create_rectangle(x - 2.5 * S, g - 11 * S, x + 2.5 * S, g - 10 * S, fill="#e0413a", width=0)
                cv.create_rectangle(x + 1 * S, g - 10 * S, x + 2 * S, g - 8 * S, fill="#e0413a", width=0)
                cv.create_line(x - 2.5 * S, g - 8 * S, x - 6 * S, g - 10.5 * S, fill="#6b4226", width=max(2, S // 2))
                cv.create_line(x + 2.5 * S, g - 8 * S, x + 6 * S, g - 10.5 * S, fill="#6b4226", width=max(2, S // 2))
        elif k == "bench":                               # seat top at SEAT cells above the floor
            cv.create_image(x, g + 2 * S, image=self.img("bench"), anchor="s")
            if "bench_lights" in self.ev.get("deco", []):
                for i in range(7):
                    c = LIGHTS[(i + int(self.t * 3)) % len(LIGHTS)]
                    bx = x - 14 * S + i * 4.5 * S
                    cv.create_rectangle(bx, g + 2 * S - 9 * S, bx + S, g + 2 * S - 8 * S, fill=c, width=0)
        elif k == "rangoli":
            self._rangoli(cv, x, g + S, False)
        elif k in ART:                                   # with y: hanging in the air (screen px), maybe on a string
            y = p["y"] - self.area[1] if p.get("y") is not None else g
            if p.get("string"):
                sx, sy = p["string"]
                cv.create_line(x, y, sx - self.area[0], sy - self.area[1], fill="#7a6a60", width=max(1, S // 3))
            cv.create_image(x, y, image=self.img(k, dict(COLORS, **p["colors"]) if p.get("colors") else None),
                            anchor="s")
