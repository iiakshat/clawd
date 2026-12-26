"""Festival test: the calendar picks the right festival, festival outfits are valid wardrobe items layered on the
saved outfit, and the backdrop draws every festival (ground, sky, decorations, props, rockets) without errors.
usage: python tests/test_festival.py [shots DIR]   (shots: saves a picture of each festival's backdrop; needs Pillow)
"""
import datetime
import os
import sys
import time
import tkinter as tk

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import festival  # noqa: E402
import outfit  # noqa: E402
import sprite  # noqa: E402

SHOTS = sys.argv[2] if len(sys.argv) > 2 and sys.argv[1] == "shots" else None
D = datetime.date
ok = fail = 0


def check(name, cond, info=""):
    global ok, fail
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""))
    ok += bool(cond)
    fail += not cond


def fid(day):
    ev = festival.today(day)
    return ev and ev["id"]


# ---------------------------------------------------------------- calendar
check("christmas is dec 25 only", [fid(D(2026, 12, d)) for d in (24, 25, 26)] == [None, "christmas", None])
check("new year is jan 1 only", [fid(D(2026, 12, 31)), fid(D(2027, 1, 1)), fid(D(2027, 1, 2))] == [None, "newyear", None])
stray = []                                          # every festival, every day of 2026-2028: shown only on its dates
for n in range((D(2029, 1, 1) - D(2026, 1, 1)).days):
    day = D(2026, 1, 1) + datetime.timedelta(days=n)
    ev = festival.today(day)
    if ev:
        w = ev["when"].get(day.year) if isinstance(ev["when"], dict) else ev["when"]
        if not 0 <= (day - D(day.year, *w[:2])).days < (w[2] if len(w) > 2 else 1):
            stray.append((ev["id"], str(day)))
check("no festival shows before or after its own day(s)", not stray, str(stray[:4]))
check("holi 2027", fid(D(2027, 3, 22)) == "holi")
check("diwali 2027 is oct 29 only", [fid(D(2027, 10, d)) for d in (28, 29, 30)] == [None, "diwali", None])
check("bhai dooj after diwali", fid(D(2027, 10, 31)) == "bhaidooj")
check("independence day", fid(D(2027, 8, 15)) == "independence")
check("navratri runs 9 days", fid(D(2027, 10, 4)) == "navratri" and fid(D(2027, 10, 8)) == "navratri")
check("dussehra after navratri", fid(D(2027, 10, 9)) == "dussehra")
check("an ordinary day has none", fid(D(2027, 6, 2)) is None)
check("unknown year skips moon festivals", fid(D(2031, 3, 22)) is None)
check("pick off / preview", festival.pick("off") is None and festival.pick("holi", D(2027, 6, 2))["id"] == "holi")
check("pick auto uses the date", festival.pick("auto", D(2027, 1, 26))["id"] == "republic")
check("pick unknown id -> None", festival.pick("nope") is None)
up = festival.upcoming(D(2026, 12, 24))
check("upcoming is sorted and starts with christmas", up[0][1]["id"] == "christmas" and
      [d for d, _ in up] == sorted(d for d, _ in up), str([e["id"] for _, e in up[:4]]))
check("every festival comes up within a year", len(up) == len(festival.EVENTS), f"{len(up)}/{len(festival.EVENTS)}")
check("ids are unique", len({e["id"] for e in festival.EVENTS}) == len(festival.EVENTS))

# ---------------------------------------------------------------- outfits
items = {slot: {i for i, _ in v[2]} for slot, v in outfit.SLOTS.items()}
bad = []
for ev in festival.EVENTS:
    for kind in ("clawd", "clawdia", "codex"):
        fest = ev["outfits"].get(kind)
        if not fest:
            bad.append((ev["id"], kind, "missing"))
            continue
        for slot, item in fest.items():
            if not slot.endswith("_color") and (slot not in items or item not in items[slot]):
                bad.append((ev["id"], kind, slot, item))
        worn = outfit.clean(festival.dress(ev, kind, {"body": "#5a8de0", "hair": "spiky", "hat": "cap"}))
        if any(worn.get(s) != v for s, v in fest.items()):
            bad.append((ev["id"], kind, "not worn"))
        if worn.get("body") != "#5a8de0" or worn.get("hair") != "spiky":
            bad.append((ev["id"], kind, "lost the saved look"))
        pal = sprite.palette(kind, worn)
        cells = sprite.build_sprite(sprite.pose(kind=kind, outfit=worn, pal=pal, color=pal["body"]))[1]
        if any(c[2].lower() == sprite.KEY for c in cells):
            bad.append((ev["id"], kind, "key colour"))
check("every festival outfit is valid, worn over the saved look", not bad, str(bad[:4]))
check("no festival -> saved outfit unchanged", festival.dress(None, "clawd", {"hat": "cap"}) == {"hat": "cap"})
check("every festival has greetings, ground and a scene",
      all(e["hello"] and e["ground"] in festival.GROUNDS and e["scene"] in ("snowman", "fireworks", "celebrate")
          for e in festival.EVENTS))
check("christmas builds a snowman, new year watches fireworks",
      festival.find("christmas")["scene"] == "snowman" and festival.find("newyear")["scene"] == "fireworks")
check("art never uses the key colour", all(c.lower() != festival.KEY for c in festival.COLORS.values()))

# ---------------------------------------------------------------- backdrop
import sensors  # noqa: E402
sensors.enable_dpi_awareness()                      # physical pixels, like the pet (and the screenshots)
root = tk.Tk()
root.withdraw()
festival.fullscreen_app = lambda: False             # the test machine may have anything in front
AREA = (0, 0, 1280, 720)
bd = festival.Backdrop(root, 5, AREA)
errors, times = [], []
for ev in festival.EVENTS:
    bd.set(ev, AREA)
    try:
        for i in range(70):
            if i == 10:
                sid = bd.prop("snowman", 600, stage=4)
                bd.prop("bench", 300)
                bd.rocket((100, 700), (600, 650), None, 0.3)
                bd.rocket((100, 700), (600, 650), None, 0.3, color="#ffffff")
                bd.firework(640)
            if i == 30:
                bd.smash(sid)
            t0 = time.perf_counter()
            bd.acc = 1.0                            # draw every frame
            bd._update(1 / 30)
            if i > 5:
                times.append(time.perf_counter() - t0)
        root.update()
    except Exception as e:
        errors.append((ev["id"], repr(e)))
    if SHOTS and not errors:
        try:
            from PIL import ImageGrab
            os.makedirs(SHOTS, exist_ok=True)
            bd.win.update()
            x, y = bd.win.winfo_rootx(), bd.win.winfo_rooty()
            l, t, r, b = bd.area
            ImageGrab.grab((x, y, x + r - l, y + b - t), all_screens=True).save(
                os.path.join(SHOTS, f"fest_{ev['id']}.png"))
        except Exception as e:
            print("shot failed", ev["id"], e)
check("every festival's backdrop draws", not errors, str(errors[:2]))
check("the window covers only the bottom band", bd.area[1] == 720 - max(festival.BAND_MIN, int(720 * festival.BAND)),
      str(bd.area))
times.sort()
p95 = times[int(len(times) * 0.95)]
check("drawing a frame is quick", p95 < 0.015, f"p95 {p95 * 1000:.1f} ms")

hit = []
bd.set(festival.find("newyear"), AREA)
bd.rocket((100, 700), (500, 600), lambda: hit.append(1), 0.2)
for _ in range(20):
    bd._update(1 / 30)
check("a rocket calls on_hit once when it lands", hit == [1])
sid = bd.prop("snowman", 400, stage=1)
bd.set_prop(sid, stage=3)
check("props keep their state", bd.props[sid]["stage"] == 3)
n = len(bd.bits)
bd.smash(sid)
check("smashing a prop removes it and throws chunks", sid not in bd.props and len(bd.bits) > n)
bd.set(None)
check("set(None) hides it", not bd.shown)
bd.set(festival.find("diwali"), AREA)
festival.fullscreen_app = lambda: True
bd.next_full = 0
bd._update(1 / 30)
check("hides behind a full-screen app", not bd.shown)
festival.fullscreen_app = lambda: False
bd.next_full = 0
bd.enabled = False
bd.update(1 / 30)
check("disabled -> stays hidden", not bd.shown)
festival.fullscreen_app = lambda: False

# ---------------------------------------------------------------- the stories
check("halloween after 6 pm, bhai dooj by day (both on oct 31 2027)",
      festival.today(D(2027, 10, 31), 10)["id"] == "bhaidooj" and festival.today(D(2027, 10, 31), 20)["id"] == "halloween")
check("2028 dates are in", [fid(D(2028, 3, 11)), fid(D(2028, 10, 17)), fid(D(2028, 8, 5))] == ["holi", "diwali", "rakhi"])
check("navratri 2028 lasts 8 days", fid(D(2028, 9, 26)) == "navratri" and fid(D(2028, 9, 27)) == "dussehra")
check("asked-for festivals are all there", all(festival.find(i) for i in (
    "rakhi", "eid", "janmashtami", "independence", "republic", "sankranti", "halloween", "holi", "diwali")))
check("next_date", festival.next_date(festival.find("holi"), D(2027, 4, 1)) == D(2028, 3, 11))
bad = []
for ev in festival.EVENTS:
    st = festival.STORIES.get(ev["id"])
    if not st:
        bad.append((ev["id"], "no story"))
        continue
    if len(st.get("tour", [])) != 3 or not all(st["tour"]):
        bad.append((ev["id"], "tour"))
    so, du, co = st["solo"], st["duo"], st["codex"]
    if not all(x.get("text") for x in (so, du, co)):
        bad.append((ev["id"], "text"))
    if so.get("effect") not in festival.SOLO_FX or not so.get("say") or not so.get("end"):
        bad.append((ev["id"], "solo"))
    if not du.get("script") and (du.get("kind") not in festival.DUO_KINDS or not du.get("say")
                                 or any(w not in ("a", "b") for w, _ in du["say"])):
        bad.append((ev["id"], "duo"))
    if not co.get("script") and (co.get("hit") not in festival.CODEX_HITS or not co.get("say")
                                 or not co.get("back") or not co.get("end")):
        bad.append((ev["id"], "codex"))
    for thing in (so.get("prop"), du.get("prop"), co.get("prop"), co.get("ammo"), co.get("payback")):
        if thing and not thing.startswith("#") and thing not in festival.ART and thing != "rangoli":
            bad.append((ev["id"], "no art for " + thing))
check("every festival has a full 3-act story (Clawd, Clawdia, Codex) with art for its props", not bad, str(bad[:4]))

# the stories, played start to finish with stand-in pets (simple physics) on the real backdrop
os.environ.setdefault("CLAWD_HOME", os.path.join(ROOT, "build", "test_festival_home"))
import clawd  # noqa: E402
import sensors as _sensors  # noqa: E402
L, _T, R, FY = _sensors.work_area(600, 600)
logged = []
clawd.log = lambda msg: logged.append(msg)


class FakeWin:
    def state(self):
        return "normal"


class FakePet:
    def __init__(self, kind, x, y, mode="ground"):
        self.kind, self.name, self.S, self.x, self.y, self.mode = kind, kind.title(), 5, float(x), float(y), mode
        self.surface = self.press = self.scene = self.hp = self.carrier = None
        self.face, self.vx, self.vy, self.dead, self.act, self.thrown = 1, 0.0, 0.0, False, "idle", False
        self.win, self.said = FakeWin(), []

    def start(self, name, dur=None, **_kw):
        self.act = name

    def say(self, text, dur=None):
        self.said.append(text)

    def snd(self, _name):
        pass

    def hearts(self):
        pass

    def touch(self):
        pass

    def face_cursor(self, away=False):
        pass

    def walk_legs(self):
        return "walkA"

    def head(self):
        return (self.x, self.y - 45)

    def bounds(self):
        return (L + 40, R - 40)

    def knock(self, vx, vy, offscreen=False):
        self.mode, self.vx, self.vy, self.surface = "air", vx, vy, None

    def fall(self):
        self.mode, self.surface, self.vy = "air", None, 0.0

    def step(self, dt):
        if self.mode == "ground":
            self.x = min(max(self.x + self.vx * dt, L + 40), R - 40)
        elif self.mode == "air":
            self.vy += 2200 * dt
            self.x = min(max(self.x + self.vx * dt, L + 40), R - 40)
            self.y += self.vy * dt
            if self.y >= FY:
                self.y, self.mode, self.vx, self.vy = float(FY), "ground", 0.0, 0.0


class FakeWorld:
    def __init__(self, bd):
        self.bd, self.pets = bd, []

    def pet(self, kind):
        return next((p for p in self.pets if p.kind == kind and not p.dead), None)

    def add_pet(self, kind):
        p = FakePet(kind, 800, FY - 600, "air")
        self.pets.append(p)
        return p

    def fest_backdrop(self):
        return self.bd


bd.destroy()
bd = festival.Backdrop(root, 5, (L, _T, R, FY))


def play(ev, acts=clawd.FestScene.ACTS, tour=False, limit=150.0):
    bd.set(ev, (L, _T, R, FY))
    w = FakeWorld(bd)
    a = FakePet("clawd", (L + R) / 2 - 200, FY)
    w.pets.append(a)
    sc = clawd.FestScene(w, ev, a, acts, tour)
    t, dt, n = 0.0, 1 / 30, len(logged)
    while t < limit and sc.update(dt):
        for p in w.pets:
            p.step(dt)
            if p.scene is sc:
                sc.pose_for(p, dt)
        bd._update(dt)
        t += dt
    kinds = sorted(p.kind for p in sc.cast)
    return sc, t, logged[n:], kinds, w


slow, broken, missing = [], [], []
for ev in festival.EVENTS:
    sc, t, errs, kinds, w = play(ev)
    if errs or not sc.done:
        broken.append((ev["id"], errs[-1][-300:] if errs else "unfinished"))
    if kinds != ["clawd", "clawdia", "codex"]:
        missing.append((ev["id"], kinds))
    if t > 120:
        slow.append((ev["id"], round(t)))
    if not bd.props == {}:
        missing.append((ev["id"], "props left behind"))
check("every story plays start to finish without an error", not broken, str(broken[:2]))
check("Clawdia and Codex both join every story", not missing, str(missing[:3]))
check("stories last under 2 minutes", not slow, str(slow))
sc, t, errs, kinds, w = play(festival.find("holi"), tour=True)
a = w.pet("clawd")
check("preview tour: Clawd narrates each act and the date", not errs and sc.done and
      sum(line in a.said for line in festival.STORIES["holi"]["tour"]) == 3 and "Holi!" in " ".join(a.said),
      str(errs[-1:] or a.said[:4]))
check("guests go home after", all(sc.nexts.get(p, ("",))[0] == "bye" for p in w.pets if p.kind != "clawd"))
for eid, acts in (("christmas", ("codex",)), ("newyear", ("codex",)), ("diwali", ("duo",)), ("rakhi", ("solo",)),
                  ("halloween", ("codex",))):
    sc, t, errs, kinds, w = play(festival.find(eid), acts)
    check(f"{eid}: just {acts[0]} plays on its own", not errs and sc.done and
          (kinds == ["clawd"] if acts == ("solo",) else "clawdia" in kinds), str(errs[-1:] or kinds))
bd.destroy()
root.destroy()

print(f"SUMMARY {ok} / {ok + fail}")
sys.exit(1 if fail else 0)
