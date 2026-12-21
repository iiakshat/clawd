"""tests/test_commando.py - Clawd Commandos: server rules (headless, base.FakeRoom) + a headless client run.

    python tests/test_commando.py            (from the project root)

Prints PASS/FAIL per check and "SUMMARY passed / total" at the end; exit code 1 when anything failed.
"""
import json
import math
import os
import random
import sys
import time
import traceback
import types

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from games.base import FakeRoom  # noqa: E402
from games.commando import level as L  # noqa: E402
from games.commando import server as S  # noqa: E402
from games.commando.consts import (BARREL, COUNTDOWN, DROP_TTL, END_SHOW, F_PROT, ITEM_RESPAWN, NADE,  # noqa: E402
                                   PROTECT, RESPAWN)

RESULTS = []
DT = 1 / 60
EVENT_KINDS = {"sh", "pr", "bo", "px", "ex", "h", "k", "sp", "it", "dr", "dx", "br", "an", "ml", "j", "l", "ph"}


def check(name, cond, info=""):
    RESULTS.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   [{info}]"))
    return cond


# ---------------------------------------------------------------- harness
def players(n, start=1):
    import outfit
    rng = random.Random(n + start)
    return [{"pid": start + i, "name": f"P{start + i}", "outfit": outfit.random_outfit(rng)} for i in range(n)]


def make(n=2, bots=0, **opts):
    o = {"mode": "ffa", "kills": 20, "time": 8, "bots": bots, "skill": "normal"}
    o.update(opts)
    ps = players(n)
    room = FakeRoom(ps)
    srv = S.Server(room, ps, o)
    room.srv = srv
    return srv, room


def run(srv, secs):
    for _ in range(max(1, int(round(secs / DT)))):
        srv.tick(DT)
        if srv.room.results is not None:
            break


def to_play(srv):
    run(srv, COUNTDOWN + 0.05)
    assert srv.phase == "play", srv.phase


def events(room, kind=None):
    """Events broadcast so far plus the ones the server has batched for its next flush."""
    out = []
    for _pid, m in room.sent:
        if m.get("t") == "g.ev":
            out += [e for e in m["e"] if kind is None or e[0] == kind]
    srv = getattr(room, "srv", None)
    if srv is not None:
        out += [e for e in srv.events if kind is None or e[0] == kind]
    return out


def clear(room):
    room.sent.clear()
    srv = getattr(room, "srv", None)
    if srv is not None:
        srv.events.clear()


def msgs(room, t, pid="any"):
    return [m for p, m in room.sent if m.get("t") == t and (pid == "any" or p == pid or p is None)]


def place(f, x, y, face=1):
    f.x, f.y, f.vx, f.vy = float(x), float(y), 0.0, 0.0
    f.face, f.crouch = face, False
    f.hist.clear()
    f.protect = 0.0
    f.alive = True
    f.hp = 100
    f.armor = 0
    f.burn = 0.0


def flat_spot(lv, dist):
    """A spot on the ground with a clear, flat, open line `dist` px to the right of it."""
    for (x, y) in lv.spawns + [(x, y) for _k, x, y in lv.items]:
        x2 = x + dist
        g = lv.ground_below(x2, y - 30, 200)
        if g is None or abs(g - y) > 1:
            continue
        if all(lv.los(x - 20, y - h, x2 + 40, y - h) for h in (4, 10, 16, 24, 30, 40)) \
                and lv.box_free(x - 20, y - 60, x2 + 40, y - 2):
            return x, y
    raise AssertionError("no flat spot")


def fire(srv, f, wid, tx, ty, rt=None, cid=1):
    if wid not in f.slots:
        srv.touch(f, "w:" + wid, auto=False)
    f.last_fire.clear()
    gx, gy = f.gun()
    a = math.degrees(math.atan2(ty - gy, tx - gx))
    msg = {"t": "g.fire", "w": wid, "x": gx, "y": gy, "a": [round(a * 10)], "c": cid}
    if rt is not None:
        msg["rt"] = rt
    srv.message(f.pid, msg)


def duel(dist=220, **opts):
    """Two players face to face on flat ground, countdown over, protection off."""
    srv, room = make(2, **opts)
    to_play(srv)
    x, y = flat_spot(srv.lv, dist)
    a, b = srv.f[1], srv.f[2]
    place(a, x, y, 1)
    place(b, x + dist, y, -1)
    clear(room)
    srv.events.clear()
    return srv, room, a, b


# ---------------------------------------------------------------- tests
def t_meta():
    import games.commando as gc
    m = gc.META
    check("meta: id and names", m["id"] == "commando" and m["name"] and m["tagline"])
    keys = {o["key"]: [c[0] for c in o["choices"]] for o in m["options"]}
    check("meta: options", keys.get("mode") == ["ffa", "teams"] and keys.get("kills") == [10, 20, 30]
          and keys.get("time") == [5, 8, 12] and keys.get("bots") == [0, 2, 4, 6, 8]
          and keys.get("skill") == ["easy", "normal", "hard"], keys)
    acts = {a[0] for a in m["actions"]}
    need = {"left", "right", "jet", "jump", "down", "fire", "zoom", "reload", "switch", "pickup", "melee", "grenade",
            "scores", "aim_up", "aim_down"}
    check("meta: remappable actions", need <= acts, need - acts)
    check("meta: help lines", 1 <= len(m["help"]) <= 8)
    check("contract: Server / Client classes", gc.Server is S.Server and hasattr(gc.Client, "draw"))


def t_level():
    lv = L.get()
    check("level: size", lv.w * 24 >= 5000 and lv.h * 24 >= 1400, (lv.w, lv.h))
    ok = all(lv.box_free(x - 13, y - 32, x + 13, y - 1) and lv.ground_below(x, y - 4, 30) is not None
             for x, y in lv.spawns)
    check("level: every spawn is open and on the ground", ok)
    check("level: many spawns, items, barrels", len(lv.spawns) >= 16 and len(lv.items) >= 20 and len(lv.barrels) >= 8)
    nav = lv.nav()
    x0, y0 = lv.spawns[0]
    reach = sum(1 for (x, y) in lv.spawns[1:] if nav.path(x0, y0, x, y, 20000))
    check("level: spawns reachable by bots", reach >= len(lv.spawns) - 2, f"{reach}/{len(lv.spawns) - 1}")


def t_start():
    srv, room = make(2, bots=4)
    check("start: players + bots", len(srv.f) == 6 and sum(1 for f in srv.f.values() if f.bot) == 4)
    check("start: bots have negative pids", all(f.pid < 0 for f in srv.f.values() if f.bot))
    check("start: countdown phase", srv.phase == "count")
    srv.message(1, {"t": "g.fire", "w": "pi", "x": 0, "y": 0, "a": [0]})
    check("start: no firing in the countdown", not events(room, "sh"))
    srv.message(1, {"t": "g.hi"})
    init = [m for p, m in room.sent if p == 1 and m["t"] == "g.init"]
    check("start: g.hi -> g.init to that player", init and init[0]["me"] == 1 and len(init[0]["f"]) == 6)
    check("start: g.hi -> loadout", any(p == 1 and m["t"] == "g.you" and m.get("reset") for p, m in room.sent))
    run(srv, COUNTDOWN + 0.1)
    check("start: countdown -> play", srv.phase == "play")
    run(srv, 0.2)
    snaps = msgs(room, "g.s")
    check("start: snapshots stream at 30 Hz", 95 <= len(snaps) <= 105, len(snaps))
    check("start: all messages are g.*", all(m.get("t", "").startswith("g.") for _p, m in room.sent))
    size = max(len(json.dumps(m)) for m in snaps)
    check("start: snapshot is small", size < 1500, size)


def t_damage():
    srv, room, a, b = duel()
    fire(srv, a, "pi", b.x, b.y - 6)
    hits = events(room, "h")
    check("damage: pistol body shot", hits and hits[0][1] == 2 and abs(b.hp - (100 - 22)) < 0.01, (hits, b.hp))
    check("damage: body shot is no headshot", hits and hits[0][8] == 0)
    check("damage: hit counted for accuracy", a.hits == 1 and a.shots == 1)
    clear(room)
    b.hp = 100
    fire(srv, a, "pi", b.x, b.y - 27)
    hits = events(room, "h")
    check("headshot: x1.6 on the pistol", hits and hits[0][8] == 1 and abs(b.hp - (100 - 22 * 1.6)) < 0.01,
          (hits, b.hp))
    clear(room)
    b.hp = 100
    fire(srv, a, "sn", b.x, b.y - 27)
    ks = events(room, "k")
    check("headshot: sniper one-shot kill", not b.alive and ks and ks[0][4] == 1, ks)
    check("headshot: score 125 and hs counted", a.kills == 1 and a.score == 125 and a.hs == 1, (a.score, a.hs))
    check("death: victim counted", b.deaths == 1 and b.streak == 0)


def t_armor_self_protect():
    srv, room, a, b = duel()
    b.armor = 100
    srv.damage(b, 50, a.pid, "ar")
    check("armor: soaks 60%", abs(b.hp - 80) < 0.01 and abs(b.armor - 70) < 0.01, (b.hp, b.armor))
    b.hp, b.armor = 100, 0
    srv.damage(b, 40, b.pid, "rl")
    check("self damage: halved", abs(b.hp - 80) < 0.01, b.hp)
    b.hp, b.protect = 100, 1.5
    got = srv.damage(b, 60, a.pid, "pi")
    check("spawn protection: no damage", got == 0 and b.hp == 100)
    b.protect = 0.0
    fire(srv, b, "pi", a.x, a.y - 6)
    check("spawn protection: ends when you shoot", b.protect == 0.0)


def t_lag_comp():
    srv, room, a, b = duel(300)
    t0, y0 = srv.t, b.y
    b.hist.append((t0 - 0.1, b.x, y0, False))
    b.hist.append((t0, b.x, y0 - 100, False))        # jetted 100 px up since the shooter saw it
    b.y = y0 - 100
    fire(srv, a, "ar", b.x, y0 - 8)
    check("lag comp: no rewind -> miss", not events(room, "h"))
    clear(room)
    fire(srv, a, "ar", b.x, y0 - 8, rt=t0 - 0.1)
    check("lag comp: rewind to the shooter's view -> hit", events(room, "h"))
    srv, room, a, b = duel(300)
    t0, y0 = srv.t, b.y
    b.hist.extend([(t0 - 1.0, b.x, y0, False), (t0 - 0.5, b.x, y0, False), (t0, b.x, y0 - 100, False)])
    b.y = y0 - 100
    fire(srv, a, "ar", b.x, y0 - 8, rt=t0 - 1.0)
    check("lag comp: rewind capped at 0.35 s", not events(room, "h"))


def t_rate_and_bad_msgs():
    srv, room, a, b = duel()
    srv.touch(a, "w:sn", auto=False)
    gx, gy = a.gun()
    for _ in range(4):
        srv.message(1, {"t": "g.fire", "w": "sn", "x": gx, "y": gy, "a": [0]})
    check("fire rate: server limits spam", len(events(room, "sh")) == 1, len(events(room, "sh")))
    srv.message(1, {"t": "g.fire", "w": "rl", "x": gx, "y": gy, "a": [0]})
    check("fire: weapons you don't hold are ignored", len(events(room, "sh")) + len(events(room, "pr")) == 1)
    bad = [{}, {"t": "g.st"}, {"t": "g.st", "s": "x"}, {"t": "g.st", "s": [1, 2, "a", 4, 5, 6, 7]},
           {"t": "g.st", "s": [1e9, -1e9, 0, 0, 0, 0, "zz"]}, {"t": "g.fire", "w": "zz"},
           {"t": "g.fire", "w": "pi", "a": "nope"}, {"t": "g.fire", "w": "pi", "a": [None, "x"], "x": "q"},
           {"t": "g.pick", "i": "a"}, {"t": "g.pick", "i": 99999}, {"t": "g.slot", "s": 5},
           {"t": "g.nade", "x": "a", "vx": None}, {"t": "g.melee", "a": "b"}, {"t": "g.what"}, {"t": None}]
    err = None
    try:
        for m in bad:
            srv.message(1, m)
            srv.message(777, m)
        run(srv, 0.5)
    except Exception:
        err = traceback.format_exc()
    check("messages: garbage never crashes the server", err is None, err)
    check("messages: state is clamped to the world", 0 <= a.x <= S.WORLD_W and -200 <= a.y <= S.WORLD_H + 200)


def t_state():
    srv, room, a, b = duel()
    srv.message(1, {"t": "g.st", "s": [a.x + 5, a.y, 30, 0, 180, S.F_LEFT | S.F_CROUCH, "pi"]})
    check("g.st: moves my fighter", abs(a.x - (b.x - 220 + 5)) < 0.01 and a.face == -1 and a.crouch)
    srv.touch(a, "w:sg", auto=False)
    srv.message(1, {"t": "g.st", "s": [a.x, a.y, 0, 0, 0, 0, "sg"]})
    check("g.st: weapon switch", a.wid == "sg" and a.sel == 1)
    srv.message(1, {"t": "g.slot", "s": 0})
    check("g.slot: switch back", a.wid == "pi")


def t_explosions():
    srv, room, a, b = duel(400)
    c = srv.f[2]
    out = []
    for d in (20, 90, 200):
        place(c, a.x + 400, a.y)
        clear(room)
        srv.explode(c.x - d, c.y - 16, a.pid, "rl", 120, 140, "rk")
        out.append(100 - c.hp if c.alive else 999)
    check("explosion: falloff with distance", out[0] > out[1] > 0 and out[2] == 0, out)
    place(c, a.x + 400, a.y)
    clear(room)
    srv.explode(c.x - 60, c.y - 16, a.pid, "rl", 120, 140, "rk")
    kb = [m for p, m in room.sent if p == 2 and m["t"] == "g.kb"]
    check("explosion: knockback sent to the victim", kb and kb[0]["vx"] > 0, kb)
    check("explosion: ex event", events(room, "ex"))
    place(c, a.x + 400, a.y)
    clear(room)
    srv.explode(c.x - 10, c.y - 16, a.pid, "rl", 120, 140, "rk")
    ks = events(room, "k")
    check("explosion: point blank kill marks gibs", ks and ks[0][5] == 1, ks)


def t_rocket_nade_flame_laser_melee():
    srv, room, a, b = duel(300)
    fire(srv, a, "rl", b.x, b.y - 16)
    check("rocket: projectile spawned", events(room, "pr") and srv.proj)
    run(srv, 0.6)
    check("rocket: direct hit kills", not b.alive and any(e[3] == "rl" for e in events(room, "k")))
    srv, room, a, b = duel(160)
    srv.message(1, {"t": "g.nade", "x": a.x, "y": a.y - 20, "vx": 300, "vy": -200, "c": 4})
    check("grenade: thrown", a.nades == 1 and any(p["kind"] == "fr" for p in srv.proj.values()))
    run(srv, NADE["fuse"] + 0.2)
    check("grenade: fuse -> explosion", any(e[4] == "fr" for e in events(room, "ex")) and not srv.proj)
    a.nades = 0
    srv.message(1, {"t": "g.nade", "x": a.x, "y": a.y - 20, "vx": 300, "vy": -200})
    check("grenade: none left -> nothing", not srv.proj)
    srv, room, a, b = duel(100)
    for _ in range(12):
        fire(srv, a, "ft", b.x, b.y - 14)
        run(srv, 0.05)
    check("flamethrower: sets on fire", b.burn > 0 and b.hp < 100, (b.burn, b.hp))
    hp = b.hp
    run(srv, 1.0)
    check("flamethrower: burning hurts over time", b.hp < hp or not b.alive, (hp, b.hp))
    srv2, room2 = make(3)
    to_play(srv2)
    x, y = flat_spot(srv2.lv, 300)
    p1, p2, p3 = srv2.f[1], srv2.f[2], srv2.f[3]
    place(p1, x, y)
    place(p2, x + 150, y)
    place(p3, x + 300, y)
    clear(room2)
    fire(srv2, p1, "lz", x + 300, y - 8)
    hit = {e[1] for e in events(room2, "h")}
    check("laser: pierces through two", hit == {2, 3}, hit)
    srv, room, a, b = duel(30)
    b.face = 1
    b.x = a.x + 30
    srv.melee(a, 0.0)
    check("melee: backstab is an instant kill", not b.alive, b.hp)
    srv, room, a, b = duel(30)
    srv.melee(a, 0.0)
    check("melee: from the front just hurts", b.alive and b.hp < 100, b.hp)


def t_barrels():
    srv, room = make(2)
    to_play(srv)
    lv = srv.lv
    pair = None
    for i, bi in enumerate(srv.barrels):
        for j, bj in enumerate(srv.barrels):
            if i != j and 0 < math.hypot(bi["x"] - bj["x"], bi["y"] - bj["y"]) < 60:
                pair = (i, j)
                break
        if pair:
            break
    check("barrels: a chain pair exists", pair is not None)
    if not pair:
        return
    i, j = pair
    a, b = srv.f[1], srv.f[2]
    place(a, *lv.spawns[-1])
    bj = srv.barrels[j]
    place(b, bj["x"] + (40 if bj["x"] > srv.barrels[i]["x"] else -40), bj["y"])
    clear(room)
    srv.hurt_barrel(srv.barrels[i], 999, a.pid)
    run(srv, 0.05)
    check("barrels: shot barrel explodes", not srv.barrels[i]["alive"])
    run(srv, 0.4)
    check("barrels: chain reaction", not srv.barrels[j]["alive"], srv.barrels[j])
    br = [e for e in events(room, "ex") if e[4] == "br"]
    check("barrels: two blasts", len(br) >= 2, len(br))
    hurt = [e for e in events(room, "h") if e[1] == 2]
    check("barrels: damage credited to the shooter", hurt and all(e[2] == 1 for e in hurt), hurt)
    if not b.alive:
        check("barrels: kill credited to the shooter", a.kills == 1)
    place(b, *lv.spawns[0])
    run(srv, BARREL["respawn"] + 0.5)
    check("barrels: respawn", srv.barrels[i]["alive"] and srv.barrels[j]["alive"])
    srv2, room2, p1, p2 = duel(300)
    b0 = srv2.barrels[0]
    b0_hp = b0["hp"]
    place(p1, b0["x"] - 150, b0["y"])
    if srv2.lv.los(p1.gun()[0], p1.gun()[1], b0["x"], b0["y"] - 10):
        clear(room2)
        fire(srv2, p1, "pi", b0["x"], b0["y"] - 10)
        check("barrels: bullets hurt them", b0["hp"] < b0_hp or b0["boom"] >= 0, b0)


def t_pickups():
    srv, room, a, b = duel()
    b.x, b.y = srv.lv.spawns[-1]        # out of the way (the duel spot may be on an item)
    hp_i = next(i for i, it in enumerate(srv.items) if it["kind"] == "hp")
    it = srv.items[hp_i]
    place(a, it["x"], it["y"])
    a.hp = 100
    run(srv, 0.1)
    check("pickup: health ignored at full hp", it["up"])
    a.hp = 40
    run(srv, 0.1)
    check("pickup: health +50", a.hp == 90 and not it["up"], (a.hp, it["up"]))
    place(a, *srv.lv.spawns[0])
    run(srv, ITEM_RESPAWN["hp"] + 0.2)
    check("pickup: item respawns", it["up"])
    clear(room)
    w_i = next(i for i, it in enumerate(srv.items) if it["kind"] == "w:sg")
    w = srv.items[w_i]
    place(a, w["x"], w["y"])
    run(srv, 0.1)
    check("pickup: weapon goes into the free slot", a.slots == ["pi", "sg"] and not w["up"], a.slots)
    you = [m for p, m in room.sent if p == 1 and m["t"] == "g.you" and "set" in m]
    check("pickup: client told (g.you set)", you and you[0]["set"][1] == "sg", you)
    s_i = next(i for i, it in enumerate(srv.items) if it["kind"] == "w:sm")
    s = srv.items[s_i]
    place(a, s["x"], s["y"])
    run(srv, 0.1)
    check("pickup: full slots -> walking over does not swap", a.slots == ["pi", "sg"] and s["up"])
    clear(room)
    srv.message(1, {"t": "g.pick", "i": s_i})
    check("pickup: E swaps the held weapon", a.slots == ["pi", "sm"] and not s["up"], a.slots)
    drops = [d for d in srv.drops.values() if d["wid"] == "sg"]
    check("pickup: the old weapon is dropped", drops and events(room, "dr"))
    run(srv, DROP_TTL + 0.5)
    check("pickup: drops expire", not srv.drops and events(room, "dx"))
    srv.message(1, {"t": "g.pick", "i": s_i})
    check("pickup: E far away does nothing", a.slots == ["pi", "sm"])
    g_i = next(i for i, it in enumerate(srv.items) if it["kind"] == "gr")
    g = srv.items[g_i]
    place(a, g["x"], g["y"])
    a.nades = 0
    run(srv, 0.1)
    check("pickup: grenades", a.nades == 2)
    ar_i = next(i for i, it in enumerate(srv.items) if it["kind"] == "ar")
    place(a, srv.items[ar_i]["x"], srv.items[ar_i]["y"])
    run(srv, 0.1)
    check("pickup: armor", a.armor == 60)


def t_respawn():
    srv, room, a, b = duel()
    srv.touch(b, "w:rl", auto=False)
    srv.damage(b, 999, a.pid, "pi")
    check("respawn: dead", not b.alive and b.deaths == 1)
    check("respawn: best weapon dropped", any(d["wid"] == "rl" for d in srv.drops.values()))
    clear(room)
    run(srv, RESPAWN - 0.2)
    check("respawn: waits 3 s", not b.alive)
    run(srv, 0.4)
    check("respawn: back after 3 s with a fresh pistol", b.alive and b.hp == 100 and b.slots[0] == "pi", b.slots)
    check("respawn: at a spawn point", (round(b.x), round(b.y)) in {(round(x), round(y)) for x, y in srv.lv.spawns})
    check("respawn: protected", 0 < b.protect <= PROTECT)
    check("respawn: loadout reset sent", any(p == 2 and m["t"] == "g.you" and m.get("reset") for p, m in room.sent))
    check("respawn: sp event", any(e[1] == 2 for e in events(room, "sp")))
    srv.snapshot()
    snap = msgs(room, "g.s")[-1]
    row = next(r for r in snap["p"] if r[0] == 2)
    check("respawn: protection flag in snapshots", row[6] & F_PROT)
    check("respawn: protection wears off", (run(srv, PROTECT + 0.1) or True) and b.protect <= 0)
    a.x, a.y = b.x + 1000, b.y
    sp = [srv.pick_spawn(b) for _ in range(20)]
    check("respawn: spawns away from enemies", sum(math.hypot(x - a.x, y - a.y) > 500 for x, y in sp) >= 16)


def t_kill_limit():
    srv, room, a, b = duel(kills=10)
    check("kill limit: option read", srv.kill_limit == 10)
    phases = []
    for i in range(10):
        place(b, b.x, b.y)
        srv.damage(b, 999, a.pid, "pi")
        phases.append(srv.phase)
    check("kill limit: plays until 10", phases[:9] == ["play"] * 9, phases)
    check("kill limit: 10th kill ends it", srv.phase == "over" and a.kills == 10)
    over = msgs(room, "g.over")
    check("kill limit: g.over moment", over and over[0]["why"] == "kills" and over[0]["mvp"] == 1
          and "P1" in over[0]["win"], over)
    anns = [e[2] for e in events(room, "an")]
    check("streaks: announced", "First blood!" in anns and any("kill" in s.lower() or "!" in s for s in anns[1:]),
          anns)
    srv.damage(b, 999, a.pid, "pi")
    check("kill limit: no damage after the end", a.kills == 10)
    run(srv, END_SHOW - 0.3)
    check("kill limit: slow-mo moment before results", room.results is None)
    run(srv, 0.5)
    check("kill limit: room.end(results)", room.results is not None and srv.ended)
    n = len(room.sent)
    run(srv, 1.0)
    check("kill limit: server quiet after the end", len(room.sent) == n)
    srv2, _r = make(2, kills=30)
    check("kill limit: 30 option", srv2.kill_limit == 30)


def t_time_limit():
    srv, room = make(2, time=5)
    check("time limit: option read", srv.time_limit == 300)
    t0 = time.perf_counter()
    run(srv, COUNTDOWN + 300 + 0.2)
    check("time limit: ends at 5:00", srv.phase == "over" and msgs(room, "g.over")[0]["why"] == "time",
          srv.phase)
    run(srv, END_SHOW + 0.2)
    check("time limit: results", room.results is not None)
    check("time limit: a 5 min match simulates fast", time.perf_counter() - t0 < 20)


def t_results_ffa():
    srv, room = make(2, bots=3)
    to_play(srv)
    a, b = srv.f[1], srv.f[2]
    bots = [f for f in srv.f.values() if f.bot]
    bots[0].kills = 3
    a.kills, b.kills = 5, 1
    a.shots, a.hits = 10, 4
    srv.finish("time")
    run(srv, END_SHOW + 0.2)
    r = room.results
    check("results: delivered", r is not None)
    if not r:
        return
    check("results: keys", {"title", "winner", "columns", "rows"} <= set(r) and r["title"] == "Clawd Commandos")
    check("results: values match columns", all(len(row["values"]) == len(r["columns"]) for row in r["rows"]))
    check("results: one row per fighter", len(r["rows"]) == 5)
    kills = [row["values"][0] for row in r["rows"]]
    check("results: best first", kills == sorted(kills, reverse=True), kills)
    check("results: points 3/2/1", [row["points"] for row in r["rows"]] == [3, 2, 1, 0, 0])
    check("results: one winner", [row["winner"] for row in r["rows"]] == [True, False, False, False, False])
    check("results: winner text", "P1" in r["winner"], r["winner"])
    brow = [row for row in r["rows"] if row["pid"] < 0]
    check("results: bot rows flagged", len(brow) == 3 and all(row.get("bot") is True for row in brow))
    check("results: human rows not bots", all("bot" not in row for row in r["rows"] if row["pid"] > 0))
    check("results: accuracy column", r["rows"][0]["values"][3] == "40%")
    json.dumps(r)
    check("results: JSON-able", True)


def t_teams():
    srv, room = make(4, bots=4, mode="teams", kills=10)
    to_play(srv)
    teams = [f.team for f in srv.f.values()]
    check("teams: balanced", teams.count(1) == 4 and teams.count(2) == 4, teams)
    check("teams: kill limit doubled", srv.kill_limit == 20)
    for f in srv.f.values():
        if f.bot:
            f.brain = None
            f.alive = False
            f.respawn_t = 1e9
    h = [f for f in srv.f.values() if not f.bot]
    mate = next(f for f in h[1:] if f.team == h[0].team) if any(f.team == h[0].team for f in h[1:]) else None
    foe = next(f for f in h if f.team != h[0].team)
    a = h[0]
    x, y = flat_spot(srv.lv, 200)
    place(a, x, y)
    if mate is None:
        mate = next(f for f in srv.f.values() if f.team == a.team and f is not a)
    place(mate, x + 120, y)
    clear(room)
    fire(srv, a, "ar", mate.x, mate.y - 8)
    check("teams: no friendly fire (bullets)", mate.hp == 100 and not [e for e in events(room, "h") if e[1] == mate.pid])
    srv.explode(mate.x, mate.y - 16, a.pid, "rl", 120, 140, "rk")
    check("teams: no friendly fire (explosions)", mate.hp == 100)
    kb = [m for p, m in room.sent if p == mate.pid and m["t"] == "g.kb"]
    check("teams: no knockback on mates", not kb)
    check("teams: no friendly melee", (srv.melee(a, 0.0) or True) and mate.hp == 100)
    place(foe, x + 200, y)
    mate.x = x - 300
    fire(srv, a, "ar", foe.x, foe.y - 8)
    check("teams: enemies take damage", foe.hp < 100)
    for _ in range(20):
        place(foe, x + 200, y)
        srv.damage(foe, 999, a.pid, "pi")
    check("teams: team kills counted", srv.team_kills[a.team] == 20)
    check("teams: team limit ends it", srv.phase == "over")
    run(srv, END_SHOW + 0.2)
    r = room.results
    check("teams: results", r is not None)
    if r:
        win = [row for row in r["rows"] if row["winner"]]
        lose = [row for row in r["rows"] if not row["winner"]]
        check("teams: winners get 2 points", len(win) == 4 and all(row["points"] == 2 for row in win))
        check("teams: losers get 0", len(lose) == 4 and all(row["points"] == 0 for row in lose))
        check("teams: winners listed first", all(row["winner"] for row in r["rows"][:4]))
        check("teams: team names in rows", all(row.get("team") in ("Red", "Blue") for row in r["rows"]))
        check("teams: winner text", "team wins 20 to 0" in r["winner"], r["winner"])
    srv, room = make(2, mode="teams")
    to_play(srv)
    srv.finish("time")
    r = srv.results
    check("teams: draw -> 1 point each, no winner",
          all(row["points"] == 1 and not row["winner"] for row in r["rows"]) and "draw" in r["winner"], r)


def t_leave_join():
    srv, room = make(3, bots=2)
    to_play(srv)
    run(srv, 2.0)
    b = srv.f[2]
    b.kills = 3
    clear(room)
    srv.leave(2)
    check("leave: fighter removed", 2 not in srv.f and 2 in srv.gone)
    check("leave: others told", any(e[1] == 2 for e in events(room, "l")))
    err = None
    try:
        srv.message(2, {"t": "g.fire", "w": "pi", "a": [0]})
        srv.message(2, {"t": "g.st", "s": [1, 2, 3, 4, 5, 6, "pi"]})
        run(srv, 3.0)
    except Exception:
        err = traceback.format_exc()
    check("leave: game goes on", err is None, err)
    sc = msgs(room, "g.sc")
    check("leave: shown as left on the scoreboard", sc and any(r[0] == 2 and r[9] == 1 for r in sc[-1]["r"]))
    clear(room)
    ok = srv.join({"pid": 9, "name": "Late", "outfit": {}})
    check("late join: join() returns True", ok is True)
    check("late join: others told", any(e[1] == 9 for e in events(room, "j")))
    check("late join: no init before g.hi", not [m for p, m in room.sent if p == 9 and m["t"] == "g.init"])
    srv.message(9, {"t": "g.hi"})
    init = [m for p, m in room.sent if p == 9 and m["t"] == "g.init"]
    check("late join: g.init after g.hi", init and init[0]["me"] == 9 and init[0]["phase"] == "play")
    check("late join: roster has everyone", init and {r[0] for r in init[0]["f"]} == set(srv.f))
    check("late join: left players' names kept", init and "2" in init[0]["names"])
    run(srv, 1.2)
    check("late join: spawns in", srv.f[9].alive)
    srv.leave(1)
    srv.leave(3)
    srv.leave(9)
    err = None
    try:
        run(srv, 3.0)
        srv.finish("time")
        run(srv, END_SHOW + 0.2)
    except Exception:
        err = traceback.format_exc()
    check("leave: everyone gone, still ends cleanly", err is None and room.results is not None, err)
    check("leave: left players in the results", room.results and {1, 2, 3, 9} <= {r["pid"] for r in room.results["rows"]})
    check("late join: refused once the match is over", srv.join({"pid": 10, "name": "X", "outfit": {}}) is False)


def t_long(mode, bots, secs, skill):
    srv, room = make(2, bots=bots, mode=mode, kills=30, time=12, skill=skill)
    srv.room.time = 0.0
    tick_ms, err, kinds, nades, weps = [], None, set(), 0, set()
    try:
        for i in range(int(secs / DT)):
            t0 = time.perf_counter()
            srv.tick(DT)
            tick_ms.append((time.perf_counter() - t0) * 1000)
            for _p, m in room.sent:
                if m["t"] == "g.ev":
                    for e in m["e"]:
                        kinds.add(e[0])
                        if e[0] == "pr" and e[2] == "fr" and e[7] < 0:
                            nades += 1
            room.sent.clear()
            for f in srv.f.values():
                if f.bot:
                    weps.update(w for w in f.slots if w)
            if i % 600 == 0:     # the idle humans wander a little (client-authoritative state)
                for pid in (1, 2):
                    f = srv.f[pid]
                    if f.alive:
                        srv.message(pid, {"t": "g.st", "s": [f.x, f.y, 0, 0, 0, 8, "pi"]})
            if room.results is not None:
                break
    except Exception:
        err = traceback.format_exc()
    tag = f"long run {mode} {bots} bots {skill}"
    check(f"{tag}: no exceptions ({len(tick_ms)} ticks)", err is None, err)
    kills = sum(f.kills for f in list(srv.f.values()) + list(srv.gone.values()))
    check(f"{tag}: bots fight ({kills} kills)", kills >= 10, kills)
    check(f"{tag}: bots pick up weapons", len(weps - {"pi"}) >= 2, weps)
    check(f"{tag}: bots throw grenades ({nades})", nades >= 1)
    check(f"{tag}: only known events", kinds <= EVENT_KINDS, kinds - EVENT_KINDS)
    tick_ms.sort()
    avg = sum(tick_ms) / len(tick_ms)
    p99 = tick_ms[int(len(tick_ms) * 0.99)]
    print(f"     server tick avg {avg:.3f} ms, p99 {p99:.3f} ms, max {tick_ms[-1]:.2f} ms")
    check(f"{tag}: tick under 2 ms (avg {avg:.3f})", avg < 2.0 and p99 < 4.0, (avg, p99))
    stuck = sum(1 for f in srv.f.values() if f.bot and f.alive and f.y > S.WORLD_H)
    check(f"{tag}: bots stay in the world", stuck == 0)


def t_bot_match_ends():
    srv, room = make(1, bots=8, kills=10, time=5, skill="hard")
    run(srv, COUNTDOWN + 300 + END_SHOW + 1)
    r = room.results
    check("bots only: a match plays to the end", r is not None and srv.ended)
    if r:
        check("bots only: results have everyone", len(r["rows"]) == 9)


# ---------------------------------------------------------------- client
class RecAudio:
    def __init__(self):
        import games.audio as A
        with open(os.path.join(os.path.dirname(A.__file__), "sfx", "manifest.json"), encoding="utf-8") as fh:
            self.known = set(json.load(fh))
        self.played = {}
        self.unknown = set()
        self.listener = (0.0, 0.0)
        self.listener_set = 0
        self.loops = {}

    def __setattr__(self, k, v):
        if k == "listener":
            object.__setattr__(self, "listener_set", getattr(self, "listener_set", 0) + 1)
        object.__setattr__(self, k, v)

    def _note(self, name):
        self.played[name] = self.played.get(name, 0) + 1
        if name not in self.known:
            self.unknown.add(name)

    def play(self, name, pos=None, volume=1.0, pitch_var=True):
        self._note(name)

    def loop(self, key, name, pos=None, volume=1.0):
        self._note(name)
        self.loops[key] = name

    def stop_loop(self, key, fade_ms=120):
        self.loops.pop(key, None)

    def stop_all(self):
        self.loops.clear()

    def tick(self):
        pass

    def has(self, name):
        return name in self.known


class Lockstep:
    """A real Server and Client wired together like the hub does (minus the network)."""

    def __init__(self, opts, n=1, me=1, late=False):
        import pygame
        from games.controls import Controls
        import games.commando as gc
        self.pg = pygame
        self.ps = players(n)
        self.room = FakeRoom(self.ps)
        self.srv = gc.Server(self.room, self.ps, opts)
        self.t = 0.0
        self.clients = {}
        self.queues = {}
        self.audio = RecAudio()
        self.controls = Controls("commando", gc.META["actions"])
        self.held = set()
        self.controls.down = lambda a: a in self.held
        self.frame_ms = []
        self.tick_ms = []
        self.opts = opts
        self.add_client(me, late)

    def add_client(self, pid, late):
        import games.commando as gc
        q = []
        ctx = types.SimpleNamespace(send=q.append, me=pid, players={p["pid"]: p for p in self.ps}, opts=self.opts,
                                    audio=self.audio, controls=self.controls, late=late, is_host=pid == 1,
                                    log=lambda *a: None)
        cl = gc.Client(ctx)
        cl.clock = lambda: self.t
        self.clients[pid], self.queues[pid] = cl, q
        return cl

    def press(self, action, release=False):
        """A synthetic key / mouse event for the action's first binding (what the hub would pass to event())."""
        pg = self.pg
        b = self.controls.binds[action][0]
        if b.startswith("mouse"):
            ev = pg.event.Event(pg.MOUSEBUTTONUP if release else pg.MOUSEBUTTONDOWN, button=int(b[5:]), pos=(900, 300))
        elif b.startswith("wheel"):
            ev = pg.event.Event(pg.MOUSEWHEEL, x=0, y=-1 if b == "wheeldown" else 1, flipped=False)
        else:
            ev = pg.event.Event(pg.KEYUP if release else pg.KEYDOWN, key=pg.key.key_code(b), mod=0, unicode="",
                                scancode=0)
        (self.held.discard if release else self.held.add)(action)
        for cl in self.clients.values():
            cl.event(ev)

    def step(self, surf, dt=DT, draw=True):
        self.t += dt
        self.room.time = self.t
        for pid, q in self.queues.items():
            batch, q[:] = list(q), []
            for m in batch:
                self.srv.message(pid, m)
        t0 = time.perf_counter()
        self.srv.tick(dt)
        self.tick_ms.append((time.perf_counter() - t0) * 1000)
        sent, self.room.sent = self.room.sent, []
        for pid, m in sent:
            for cpid, cl in self.clients.items():
                if pid is None or pid == cpid:
                    cl.message(json.loads(json.dumps(m)))
        for cpid, cl in self.clients.items():
            t0 = time.perf_counter()
            cl.update(dt)
            if draw:
                cl.draw(surf)
            if cpid == 1:
                self.frame_ms.append((time.perf_counter() - t0) * 1000)
            self.audio.tick()


def t_client():
    import pygame
    pygame.init()
    surf = pygame.display.set_mode((1280, 720))
    err = None
    sim = None
    try:
        sim = Lockstep({"mode": "ffa", "kills": 30, "time": 8, "bots": 6, "skill": "hard"})
        cl = sim.clients[1]
        for i in range(60 * 14):
            if i == 300:
                sim.held.add("right")
            if i == 330:
                sim.held.add("jet")
            if i == 380:
                sim.held.discard("jet")
                sim.held.discard("right")
            if 420 <= i < 520 and i % 10 == 0:
                cl.event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(900, 300)))
                sim.held.add("fire")
            if i % 10 == 5:
                sim.held.discard("fire")
                cl.event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=(900, 300)))
            if i == 600:
                sim.held.add("scores")
            if i == 640:
                sim.held.discard("scores")
            sim.step(surf)
    except Exception:
        err = traceback.format_exc()
    check("client: 14 s with 6 bots, no exceptions", err is None, err)
    if sim is None or err:
        return
    cl = sim.clients[1]
    check("client: got the init", getattr(cl, "ready", True) and len(cl.fighters) == 7, len(cl.fighters))
    me = sim.srv.f[1]
    check("client: server follows my crab", me.alive is False or abs(me.x - cl.body.x) < 40, (me.x, cl.body.x))
    check("client: audio listener set every frame", sim.audio.listener_set >= 60 * 14 - 2, sim.audio.listener_set)
    check("client: sounds are all in the manifest", not sim.audio.unknown, sim.audio.unknown)
    check("client: hears the fight", sim.audio.played.get("pistol", 0) + sim.audio.played.get("smg", 0) > 0,
          sim.audio.played)
    fm = sorted(sim.frame_ms[60:])
    avg = sum(fm) / len(fm)
    p95 = fm[int(len(fm) * 0.95)]
    tm = sorted(sim.tick_ms)
    tavg = sum(tm) / len(tm)
    print(f"     client frame avg {avg:.2f} ms, p95 {p95:.2f} ms, max {fm[-1]:.2f} ms | "
          f"server tick avg {tavg:.3f} ms, p99 {tm[int(len(tm) * 0.99)]:.3f} ms")
    check(f"client: frame under 8 ms (avg {avg:.2f}, p95 {p95:.2f})", avg < 8.0 and p95 < 12.0)
    check(f"client: server tick under 2 ms (avg {tavg:.3f})", tavg < 2.0)
    err = None
    try:
        for m in ({"t": "g.you", "set": [1, "sg", 6, 24]}, {"t": "g.you", "ammo": [1, 12]}, {"t": "g.you", "g": 3},
                  {"t": "g.kb", "vx": 300, "vy": -200}, {"t": "g.you", "set": [1, "rl", 1, 5]},
                  {"t": "g.unknown"}, {"t": "g.ev", "e": [["zz", 1]]}):
            cl.message(m)
            sim.step(surf)
        for a in ("switch", "reload", "melee", "zoom", "pickup", "aim_up", "aim_down", "grenade", "jump", "down",
                  "fire", "switch"):
            sim.press(a)
            for _ in range(20):
                sim.step(surf)
            sim.press(a, release=True)
            sim.step(surf)
    except Exception:
        err = traceback.format_exc()
    check("client: loadout messages, knockback and every action", err is None, err)
    esc = cl.event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0, unicode="", scancode=0))
    check("client: Escape goes to the hub menu", esc is False)
    late = sim.add_client(2, late=True)
    sim.ps.append({"pid": 2, "name": "Late", "outfit": {}})
    ok = sim.srv.join({"pid": 2, "name": "Late", "outfit": {}})
    err = None
    try:
        for _ in range(150):
            sim.step(surf)
    except Exception:
        err = traceback.format_exc()
    check("client: late joiner gets in and draws", ok and err is None and 2 in late.fighters, err)
    sim.srv.finish("kills")
    err = None
    try:
        for _ in range(int(60 * (END_SHOW + 0.5))):
            sim.step(surf)
    except Exception:
        err = traceback.format_exc()
    check("client: end-of-match moment draws", err is None, err)
    check("client: results delivered after the moment", sim.srv.ended)
    try:
        for c in sim.clients.values():
            c.close()
        err = None
    except Exception:
        err = traceback.format_exc()
    check("client: close() is clean", err is None and not sim.audio.loops, err)


def main():
    tests = [t_meta, t_level, t_start, t_damage, t_armor_self_protect, t_lag_comp, t_rate_and_bad_msgs, t_state,
             t_explosions, t_rocket_nade_flame_laser_melee, t_barrels, t_pickups, t_respawn, t_kill_limit,
             t_time_limit, t_results_ffa, t_teams, t_leave_join,
             lambda: t_long("ffa", 8, 240, "hard"), lambda: t_long("teams", 8, 180, "normal"),
             lambda: t_long("ffa", 4, 120, "easy"), t_bot_match_ends, t_client]
    for t in tests:
        try:
            t()
        except Exception:
            check(getattr(t, "__name__", "test") + " raised", False, traceback.format_exc())
    ok = sum(RESULTS)
    print(f"SUMMARY {ok} / {len(RESULTS)}")
    return 0 if ok == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
