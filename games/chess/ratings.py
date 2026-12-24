"""ratings.py - chess ratings like the big chess sites: Glicko-2, one rating per time control, kept on each PC.

    cat = category(clock_min, inc_s)          # "bullet" / "blitz" / "rapid", or None (no clock: casual, unrated)
    me = Store()                              # %APPDATA%\\Clawd\\chess.json: my id, my ratings, everyone I've met
    me.mine()                                 -> {"uid", "ratings": {cat: rating dict}}   (sent to the host in g.hi)
    new = update(r_me, r_opp, score)          # score 1 win, 0.5 draw, 0 loss -> my new rating dict
    me.save_result(cat, new, opponent_name, result)

A rating dict: {"r": 1200.0, "rd": 350.0, "vol": 0.06, "n": games, "w", "l", "d", "best", "t": last game (epoch s)}.
New players start at 1200 with a big uncertainty (RD 350): the first games move them a lot and the rating shows
as provisional ("1200?") until RD drops below PROVISIONAL. RD grows again with time away, as in Glicko.
The host computes every update (both players' ratings arrive in g.hi) and each PC stores its own.
Bot and team-vote games are not rated. Standard library only; load/save never raise.
"""
import json
import math
import os
import time
import uuid

from games.common import APP_DIR, log

PATH = os.path.join(APP_DIR, "chess.json")
START, START_RD, START_VOL = 1200.0, 350.0, 0.06
TAU = 0.5
SCALE = 173.7178
PROVISIONAL = 110.0
RD_PER_DAY = 3.0                 # uncertainty creeping back while you don't play (capped at START_RD)
CATS = ("bullet", "blitz", "rapid")
CAT_NAMES = {"bullet": "Bullet", "blitz": "Blitz", "rapid": "Rapid"}


def category(clock_min, inc_s):
    """Time control by estimated game length (base + 40 moves of increment), like the big sites."""
    if not clock_min:
        return None
    est = clock_min * 60 + 40 * inc_s
    return "bullet" if est < 180 else ("blitz" if est < 600 else "rapid")


def fresh():
    return {"r": START, "rd": START_RD, "vol": START_VOL, "n": 0, "w": 0, "l": 0, "d": 0, "best": START, "t": 0}


def clean(r):
    """A well-formed rating dict from whatever arrived (old file, the network)."""
    out = fresh()
    if isinstance(r, dict):
        for k in out:
            v = r.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
                out[k] = v
    out["r"] = min(3500.0, max(100.0, float(out["r"])))
    out["rd"] = min(START_RD, max(30.0, float(out["rd"])))
    out["vol"] = min(0.2, max(0.01, float(out["vol"])))
    return out


def aged(r, now=None):
    """The rating with RD grown for the days since its last game."""
    r = clean(r)
    if r["t"]:
        days = max(0.0, ((now or time.time()) - r["t"]) / 86400)
        r["rd"] = min(START_RD, math.sqrt(r["rd"] ** 2 + (RD_PER_DAY ** 2) * days * 10))
    return r


def provisional(r):
    return clean(r)["rd"] > PROVISIONAL


def show(r):
    """'1342' or '1200?' for a provisional rating."""
    r = clean(r)
    return f"{round(r['r'])}{'?' if r['rd'] > PROVISIONAL else ''}"


def expected(r_me, r_opp):
    """Chance of winning (draws count half) by the Glicko model."""
    a, b = clean(r_me), clean(r_opp)
    g = 1 / math.sqrt(1 + 3 * (b["rd"] / SCALE) ** 2 / math.pi ** 2)
    return 1 / (1 + math.exp(-g * (a["r"] - b["r"]) / SCALE))


def update(r_me, r_opp, score, now=None):
    """Glicko-2 after one game (one rating period with a single result)."""
    me, op = aged(r_me, now), aged(r_opp, now)
    mu, phi, sigma = (me["r"] - 1500) / SCALE, me["rd"] / SCALE, me["vol"]
    mu_j, phi_j = (op["r"] - 1500) / SCALE, op["rd"] / SCALE
    g = 1 / math.sqrt(1 + 3 * phi_j ** 2 / math.pi ** 2)
    e = 1 / (1 + math.exp(-g * (mu - mu_j)))
    v = 1 / (g ** 2 * e * (1 - e))
    delta = v * g * (score - e)
    # new volatility (Illinois algorithm, Glickman's step 5)
    a = math.log(sigma ** 2)

    def f(x):
        ex = math.exp(x)
        return ex * (delta ** 2 - phi ** 2 - v - ex) / (2 * (phi ** 2 + v + ex) ** 2) - (x - a) / TAU ** 2
    A = a
    if delta ** 2 > phi ** 2 + v:
        B = math.log(delta ** 2 - phi ** 2 - v)
    else:
        k = 1
        while f(a - k * TAU) < 0 and k < 100:
            k += 1
        B = a - k * TAU
    fa, fb = f(A), f(B)
    for _ in range(100):
        if abs(B - A) <= 1e-6:
            break
        C = A + (A - B) * fa / (fb - fa)
        fc = f(C)
        if fc * fb <= 0:
            A, fa = B, fb
        else:
            fa /= 2
        B, fb = C, fc
    sigma2 = math.exp(A / 2)
    phi_star = math.sqrt(phi ** 2 + sigma2 ** 2)
    phi2 = 1 / math.sqrt(1 / phi_star ** 2 + 1 / v)
    mu2 = mu + phi2 ** 2 * g * (score - e)
    out = dict(me)
    out["r"] = min(3500.0, max(100.0, 1500 + SCALE * mu2))
    out["rd"] = min(START_RD, max(30.0, SCALE * phi2))
    out["vol"] = min(0.2, max(0.01, sigma2))
    out["n"] = me["n"] + 1
    out["w" if score == 1 else ("l" if score == 0 else "d")] += 1
    out["best"] = max(me["best"], out["r"]) if out["rd"] <= PROVISIONAL else me["best"]
    out["t"] = int(now or time.time())
    return out


class Store:
    """My chess file: {"uid", "ratings": {cat: rating}, "seen": {uid: {"name", "ratings", "t"}}, "history": [...]}"""

    def __init__(self, path=PATH):
        self.path = path
        self.data = self._load()

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            if not isinstance(d, dict):
                d = {}
        except Exception:
            d = {}
        if not isinstance(d.get("uid"), str) or len(d["uid"]) > 40:
            d["uid"] = uuid.uuid4().hex[:16]
        d["ratings"] = {c: clean(r) for c, r in (d.get("ratings") or {}).items() if c in CATS}
        d["seen"] = d.get("seen") if isinstance(d.get("seen"), dict) else {}
        d["history"] = d.get("history") if isinstance(d.get("history"), list) else []
        return d

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=1)
            os.replace(tmp, self.path)
        except Exception as e:
            log(f"chess ratings save: {e!r}")

    @property
    def uid(self):
        return self.data["uid"]

    def rating(self, cat):
        return clean(self.data["ratings"].get(cat))

    def mine(self):
        return {"uid": self.uid, "ratings": {c: r for c, r in self.data["ratings"].items()}}

    def save_result(self, cat, new, opp_name, result, old=None):
        self.data["ratings"][cat] = clean(new)
        self.data["history"] = (self.data["history"] + [{
            "t": int(time.time()), "cat": cat, "opp": str(opp_name)[:24], "res": result,
            "old": round(clean(old)["r"]) if old else None, "new": round(clean(new)["r"])}])[-200:]
        self.save()

    def remember(self, rows):
        """Keep the latest ratings of everyone on a dashboard (so I can see them when they're not here)."""
        changed = False
        for row in rows or []:
            uid = row.get("uid")
            if not isinstance(uid, str) or uid == self.uid or len(uid) > 40:
                continue
            self.data["seen"][uid] = {"name": str(row.get("name", "?"))[:24],
                                      "ratings": {c: clean(r) for c, r in (row.get("ratings") or {}).items()
                                                  if c in CATS},
                                      "t": int(time.time())}
            changed = True
        if len(self.data["seen"]) > 300:
            keep = sorted(self.data["seen"].items(), key=lambda kv: -kv[1].get("t", 0))[:300]
            self.data["seen"] = dict(keep)
        if changed:
            self.save()

    def known(self):
        """[(uid, name, ratings, last seen)] of everyone I've met, most recent first."""
        out = [(uid, v.get("name", "?"), v.get("ratings", {}), v.get("t", 0)) for uid, v in self.data["seen"].items()]
        return sorted(out, key=lambda t: -t[3])
