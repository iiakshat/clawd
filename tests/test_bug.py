"""tests/test_bug.py - Who's the Bug?: server rules (headless, base.FakeRoom) + a client smoke run.

    python tests/test_bug.py            (from the project root)

Prints PASS/FAIL per check and "SUMMARY passed / total" at the end; exit code 1 when anything failed.
"""
import math
import os
import random
import sys
import time
import traceback

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from games.base import FakeRoom  # noqa: E402
from games.bug import server as S  # noqa: E402
from games.bug import world  # noqa: E402

RESULTS = []
DT = 1 / 60


def check(name, cond, info=""):
    RESULTS.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   [{info}]"))
    return cond


# ---------------------------------------------------------------- harness
def players(n):
    import outfit
    rng = random.Random(n)
    return [{"pid": i + 1, "name": f"P{i + 1}", "outfit": outfit.random_outfit(rng)} for i in range(n)]


def make(n=6, seed=1, **opts):
    o = {"seed": seed}
    o.update(opts)
    ps = players(n)
    room = FakeRoom(ps)
    srv = S.Server(room, ps, o)
    run(srv, 0.05)
    return srv, room


def run(srv, secs):
    for _ in range(max(1, int(round(secs / DT)))):
        srv.tick(DT)
        if srv.room.results is not None:
            break


def to_play(srv):
    run(srv, S.REVEAL_TIME + 0.1)
    assert srv.phase == "play", srv.phase


def inbox(room, pid):
    return [m for p, m in room.sent if p is None or p == pid]


def place(srv, pid, x, y):
    """Move a player (as its client would: several small steps so the server's clamp accepts it)."""
    s = srv.seats[pid]
    for _ in range(400):
        d = math.hypot(x - s.x, y - s.y)
        if d < 1:
            break
        step = min(d, 60.0)
        nx, ny = s.x + (x - s.x) / d * step, s.y + (y - s.y) / d * step
        srv.message(pid, {"t": "g.p", "x": nx, "y": ny, "f": 1, "m": 1, "s": s.seq})
        srv.tick(DT)
        srv.tick(DT)
        srv.tick(DT)
    srv.seats[pid].x, srv.seats[pid].y = float(x), float(y)


def bugs(srv):
    return [s.pid for s in srv.seats.values() if s.bug]


def team(srv):
    return [s.pid for s in srv.seats.values() if not s.bug]


def open_spot(srv, dx=0, dy=0):
    """An open floor point in the cafeteria (far from the meeting table)."""
    o = srv.office
    x0, y0, x1, y1 = o.rooms["cafe"]["rect"]
    x, y = x0 + 7 * 48 + dx, y0 + 10 * 48 + dy
    return x, y


def kill(srv, k, v):
    srv.seats[k].kill_cd = 0
    vs = srv.seats[v]
    place(srv, k, vs.x + 40, vs.y)
    srv.message(k, {"t": "g.kill", "v": v})
    return not srv.seats[v].alive


def meeting_to(srv, mph):
    for _ in range(60 * 200):
        if srv.phase != "meeting" or srv.mphase == mph:
            return
        srv.tick(DT)


# ---------------------------------------------------------------- tests
def test_layout():
    o = world.Office()
    from collections import deque
    G = 12
    W, H = world.WW // G, world.WH // G
    seen = bytearray(W * H)
    sx, sy = int(o.seats[0][0] // G), int(o.seats[0][1] // G)
    q = deque([(sx, sy)])
    seen[sy * W + sx] = 1
    while q:
        x, y = q.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < W and 0 <= ny < H and not seen[ny * W + nx] and not o.blocked(nx * G + 6, ny * G + 6):
                seen[ny * W + nx] = 1
                q.append((nx, ny))

    def reach(x, y, r):
        return any(seen[yy * W + xx] for yy in range(int((y - r) // G), int((y + r) // G) + 1)
                   for xx in range(int((x - r) // G), int((x + r) // G) + 1) if 0 <= xx < W and 0 <= yy < H)
    check("layout: 12+ rooms, 12 task types, vents in linked groups",
          len(world.ROOMS) >= 12 and len({t["type"] for t in o.tasks}) == 12 and
          all(len(v) >= 1 for v in o.vent_links.values()))
    check("layout: every task spot is reachable", all(not o.blocked(t["x"], t["y"]) and reach(t["x"], t["y"], 18)
                                                     for t in o.tasks))
    check("layout: every vent, panel and seat is reachable",
          all(reach(v["x"], v["y"], 30) for v in o.vents) and
          all(reach(p[0], p[1] + 40, 30) for p in o.panels.values()) and all(not o.blocked(*s) for s in o.seats))
    check("layout: map is huge (~5000 x 3400)", world.WW >= 4800 and world.WH >= 3300)
    # line of sight: across a wall is blocked, in the open it's clear
    a = o.rooms["office"]["rect"]
    b = o.rooms["meeting"]["rect"]
    p1 = (a[0] + 200, a[1] + 300)
    p2 = (b[0] + 100, a[1] + 300)
    open1, open2 = open_spot(type("x", (), {"office": o})()), open_spot(type("x", (), {"office": o})(), 150, 0)
    check("line of sight: walls block, open floor doesn't",
          not o.can_see(p1[0], p1[1], p2[0], p2[1], 2000) and o.can_see(*open1, *open2, 400))


def test_roles():
    ok_counts = True
    for n in range(4, 11):
        for nb in (1, 2, 3):
            srv, room = make(n, seed=n * 10 + nb, bugs=nb)
            cap = 1 if n <= 5 else (2 if n <= 7 else 3)
            if len(bugs(srv)) != min(nb, cap):
                ok_counts = False
    check("roles: bug count = option clamped by player count", ok_counts)
    srv, room = make(8, seed=3, bugs=2)
    bs = set(bugs(srv))
    ok = True
    for pid in team(srv):
        for m in inbox(room, pid):
            if m.get("t") == "g.init" and ("bugs" in m or m.get("role") != "team"):
                ok = False
    for pid in bs:
        inits = [m for m in inbox(room, pid) if m.get("t") == "g.init"]
        if not inits or set(inits[0].get("bugs", [])) != bs or inits[0]["role"] != "bug":
            ok = False
    check("roles: Team init has no Bug list, Bugs know each other", ok)
    inits = [m for m in inbox(room, team(srv)[0]) if m.get("t") == "g.init"]
    check("roles: each player gets N tasks", inits and len(inits[0]["tasks"]) == 6 and
          all(len(s.tasks) == 6 for s in srv.seats.values()))
    srv, room = make(6, tasks=8)
    check("tasks: 8 per player, distinct types", all(len({srv.office.tasks[i]["type"] for i in s.tasks}) == 8
                                                     for s in srv.seats.values()))


def test_kill_rules():
    srv, room = make(6, seed=5, bugs=1, kill_cd=20)
    to_play(srv)
    k = bugs(srv)[0]
    v1, v2 = team(srv)[:2]
    x, y = open_spot(srv)
    place(srv, k, x, y)
    place(srv, v1, x + 400, y)
    srv.seats[k].kill_cd = 0
    srv.message(k, {"t": "g.kill", "v": v1})
    check("kill: out of range is refused", srv.seats[v1].alive)
    place(srv, v1, x + 60, y)
    srv.seats[k].kill_cd = 5
    srv.message(k, {"t": "g.kill", "v": v1})
    check("kill: refused while on cooldown", srv.seats[v1].alive)
    srv.seats[k].kill_cd = 0
    room.sent.clear()
    srv.message(k, {"t": "g.kill", "v": v1})
    check("kill: in range and ready works", not srv.seats[v1].alive and v1 in srv.bodies)
    check("kill: cooldown restarts", abs(srv.seats[k].kill_cd - 20) < 0.01)
    km = [m for m in inbox(room, k) if m.get("t") == "g.tp"]
    check("kill: killer lunges onto the body (teleport)", km and math.hypot(km[-1]["x"] - x - 60, km[-1]["y"] - y) < 60)
    vm = [m for m in inbox(room, v1) if m.get("t") == "g.kill"]
    check("kill: victim learns who did it", vm and vm[0].get("k") == k)
    place(srv, v2, x + 90, y + 10)
    srv.message(k, {"t": "g.kill", "v": v2})
    check("kill: a second kill right away is refused", srv.seats[v2].alive)
    other = [p for p in team(srv) if p not in (v1, v2)][0]
    srv.message(other, {"t": "g.kill", "v": v2})
    check("kill: Team members can't kill", srv.seats[v2].alive)
    srv.message(k, {"t": "g.kill", "v": k})
    check("kill: can't kill yourself / a Bug", srv.seats[k].alive)


def test_witness_secrecy():
    srv, room = make(6, seed=8, bugs=1)
    to_play(srv)
    k = bugs(srv)[0]
    v, near, far = team(srv)[:3]
    x, y = open_spot(srv)
    place(srv, k, x, y)
    place(srv, v, x + 50, y)
    place(srv, near, x + 250, y + 60)
    o = srv.office
    mx0, my0, mx1, my1 = o.rooms["meeting"]["rect"]
    place(srv, far, mx0 + 300, my0 + 500)
    room.sent.clear()
    kill(srv, k, v)
    near_k = [m for m in inbox(room, near) if m.get("t") == "g.kill"]
    far_k = [m for m in inbox(room, far) if m.get("t") == "g.kill"]
    check("secrecy: a witness in sight learns the killer", near_k and near_k[0].get("k") == k)
    check("secrecy: someone behind walls only learns of a body", far_k and "k" not in far_k[0])


def test_report_and_meeting():
    srv, room = make(6, seed=9, bugs=1)
    to_play(srv)
    k = bugs(srv)[0]
    v, r = team(srv)[:2]
    x, y = open_spot(srv)
    place(srv, v, x, y)
    kill(srv, k, v)
    place(srv, r, x + 600, y)
    srv.message(r, {"t": "g.report", "b": v})
    check("report: out of range refused", srv.phase == "play")
    srv.message(v, {"t": "g.report", "b": v})
    check("report: the dead can't report", srv.phase == "play")
    place(srv, r, x + 90, y)
    room.sent.clear()
    srv.message(r, {"t": "g.report", "b": v})
    check("report: in range starts a meeting", srv.phase == "meeting" and srv.meeting["why"] == "body")
    meet = [m for m in inbox(room, r) if m.get("t") == "g.meet"]
    check("meeting: everyone alive is seated around the table",
          meet and len(meet[0]["seats"]) == len(srv.living()) and
          all(math.hypot(s.x - srv.office.button[0], s.y - srv.office.button[1]) < 400 for s in srv.living()))
    meeting_to(srv, "vote")
    for s in srv.living():
        srv.message(s.pid, {"t": "g.vote", "v": -1})
    meeting_to(srv, "done")
    run(srv, 0.1)
    check("meeting: all skip -> nobody ejected, back to play, bodies cleared",
          srv.phase == "play" and not srv.bodies and len(srv.living()) == 5)
    check("meeting: kill cooldown resets after", srv.seats[k].kill_cd > srv.o["kill_cd"] - 1)


def test_emergency():
    srv, room = make(5, seed=4, bugs=1, meetings=1)
    to_play(srv)
    p = team(srv)[0]
    bx, by = srv.office.button
    seat = srv.office.seats[1]
    place(srv, p, *seat)
    srv.message(p, {"t": "g.emergency"})
    check("emergency: refused during the start cooldown", srv.phase == "play")
    run(srv, S.BUTTON_CD + 0.5)
    x, y = open_spot(srv)
    place(srv, p, x, y)
    srv.message(p, {"t": "g.emergency"})
    check("emergency: refused far from the button", srv.phase == "play")
    place(srv, p, *seat)
    srv.message(p, {"t": "g.emergency"})
    check("emergency: works at the button", srv.phase == "meeting" and srv.meeting["why"] == "button")
    meeting_to(srv, "vote")
    for s in srv.living():
        srv.message(s.pid, {"t": "g.vote", "v": -1})
    meeting_to(srv, "done")
    run(srv, S.BUTTON_CD + 0.5)
    srv.message(p, {"t": "g.emergency"})
    check("emergency: limited uses per player", srv.phase == "play" and srv.seats[p].emergencies == 0)
    q = team(srv)[1]
    place(srv, q, *srv.office.seats[2])
    srv.message(bugs(srv)[0], {"t": "g.sab", "k": "melt"})
    srv.sab_cd = 0
    srv.message(bugs(srv)[0], {"t": "g.sab", "k": "melt"})
    srv.message(q, {"t": "g.emergency"})
    check("emergency: refused during a meltdown", srv.phase == "play" and srv.melt is not None)


def vote_game(n=7, seed=11, **opts):
    srv, room = make(n, seed=seed, bugs=1, **opts)
    to_play(srv)
    caller = team(srv)[0]
    place(srv, caller, *srv.office.seats[1])
    run(srv, S.BUTTON_CD + 0.2)
    srv.message(caller, {"t": "g.emergency"})
    assert srv.phase == "meeting"
    meeting_to(srv, "vote")
    return srv, room


def test_votes():
    srv, room = vote_game(confirm="on")
    b = bugs(srv)[0]
    for s in srv.living():
        srv.message(s.pid, {"t": "g.vote", "v": b})
    room.sent.clear()
    meeting_to(srv, "result")
    res = [m for p, m in room.sent if m.get("t") == "g.res"]
    check("vote: majority ejects", res and res[0]["ej"] == b and not srv.seats[b].alive)
    check("vote: confirm on -> 'was a Bug' + bugs left", res and res[0]["bug"] is True and res[0]["left"] == 0)
    check("vote: open votes list the voters", res and "by" in res[0] and len(res[0]["by"][str(b)]) == 7)
    meeting_to(srv, "done")
    run(srv, 0.2)
    check("win: last Bug voted out -> Team wins after the cinematic", srv.phase == "over" and srv.over["win"] == "team")
    run(srv, S.OVER_TIME + 0.5)
    r = room.results
    check("results: room.end called with rows, winners first",
          r and r["columns"] == ["Role", "Kills", "Tasks", "Survived"] and len(r["rows"]) == 7 and
          r["rows"][0]["winner"] and not r["rows"][-1]["winner"] and r["rows"][-1]["values"][0] == "Bug")
    check("results: winners get 2 points, MVP +1", all(row["points"] in (2, 3) for row in r["rows"] if row["winner"])
          and all(row["points"] == 0 for row in r["rows"] if not row["winner"]))

    srv, room = vote_game(confirm="off")
    t1 = team(srv)[1]
    for s in srv.living():
        srv.message(s.pid, {"t": "g.vote", "v": t1})
    room.sent.clear()
    meeting_to(srv, "result")
    res = [m for p, m in room.sent if m.get("t") == "g.res"]
    check("vote: confirm off -> no role, no count", res and res[0]["ej"] == t1 and res[0]["bug"] is None and
          res[0]["left"] is None)

    srv, room = vote_game(anon="on")
    live = [s.pid for s in srv.living()]
    a, b2 = team(srv)[1], team(srv)[2]
    for i, pid in enumerate(live):
        srv.message(pid, {"t": "g.vote", "v": a if i < 3 else (b2 if i < 6 else -1)})
    room.sent.clear()
    meeting_to(srv, "result")
    res = [m for p, m in room.sent if m.get("t") == "g.res"]
    check("vote: tie -> nobody ejected", res and res[0]["ej"] is None and res[0]["tie"])
    check("vote: anonymous -> counts only", res and "counts" in res[0] and "by" not in res[0])

    srv, room = vote_game()
    live = [s.pid for s in srv.living()]
    for i, pid in enumerate(live):
        srv.message(pid, {"t": "g.vote", "v": -1 if i < 4 else team(srv)[1]})
    meeting_to(srv, "result")
    check("vote: skip majority -> nobody ejected", srv.meeting.get("ej") is None and len(srv.living()) == 7)

    srv, room = vote_game()
    srv.message(team(srv)[1], {"t": "g.vote", "v": 9999})
    check("vote: invalid target ignored", team(srv)[1] not in srv.meeting["votes"])
    srv.message(team(srv)[1], {"t": "g.vote", "v": team(srv)[2]})
    srv.message(team(srv)[1], {"t": "g.vote", "v": team(srv)[3]})
    check("vote: one vote each", srv.meeting["votes"][team(srv)[1]] == team(srv)[2])


def test_ghosts():
    srv, room = make(7, seed=12, bugs=1)
    to_play(srv)
    k = bugs(srv)[0]
    v = team(srv)[0]
    x, y = open_spot(srv)
    place(srv, v, x, y)
    kill(srv, k, v)
    run(srv, 0.1)
    snaps_live = [m for m in inbox(room, team(srv)[1]) if m.get("t") == "g.s"]
    snaps_ghost = [m for m in inbox(room, v) if m.get("t") == "g.s"]
    check("ghosts: hidden from the living, visible to ghosts",
          snaps_live and all(e[0] != v for e in snaps_live[-1]["p"]) and
          snaps_ghost and any(e[0] == v and e[5] & 1 for e in snaps_ghost[-1]["p"]))
    gx, gy = srv.office.rooms["meeting"]["rect"][:2]
    srv.message(v, {"t": "g.p", "x": srv.seats[v].x + 30, "y": srv.seats[v].y, "f": 1, "m": 1,
                    "s": srv.seats[v].seq})
    check("ghosts: can still move", abs(srv.seats[v].x - (x + 30)) < 2)
    t = srv.seats[v].tasks[0]
    ts = srv.office.tasks[t]
    srv.seats[v].x, srv.seats[v].y = ts["x"], ts["y"]
    srv.message(v, {"t": "g.task", "i": t})
    check("ghosts: Team ghosts can still do tasks", t in srv.seats[v].done)
    room.sent.clear()
    srv.message(v, {"t": "g.chat", "x": "boo"})
    got_live = [m for m in inbox(room, team(srv)[1]) if m.get("t") == "g.chat"]
    got_ghost = [m for p, m in room.sent if m.get("t") == "g.chat" and p == v]
    check("ghosts: chat only reaches ghosts", not got_live and got_ghost)
    caller = team(srv)[1]
    place(srv, caller, x + 60, y)
    srv.message(caller, {"t": "g.report", "b": v})
    meeting_to(srv, "vote")
    srv.message(v, {"t": "g.vote", "v": k})
    check("ghosts: can't vote", v not in srv.meeting["votes"])
    srv.message(v, {"t": "g.report", "b": v})
    room.sent.clear()
    srv.message(caller, {"t": "g.chat", "x": "it was red"})
    check("meeting chat: living players reach everyone", any(m.get("t") == "g.chat" for p, m in room.sent if p is None))


def test_tasks_win():
    srv, room = make(5, seed=13, bugs=1, tasks=4)
    to_play(srv)
    b = bugs(srv)[0]
    srv.message(b, {"t": "g.task", "i": srv.seats[b].tasks[0]})
    check("tasks: Bugs' fake tasks don't count", srv.progress()[0] == 0)
    p = team(srv)[0]
    i = srv.seats[p].tasks[0]
    srv.seats[p].x, srv.seats[p].y = 10, 10
    srv.message(p, {"t": "g.task", "i": i})
    check("tasks: must be at the task spot", i not in srv.seats[p].done)
    for s in srv.seats.values():
        if s.bug:
            continue
        for i in s.tasks:
            t = srv.office.tasks[i]
            s.x, s.y = t["x"], t["y"]
            srv.message(s.pid, {"t": "g.task", "i": i})
    d, n = srv.progress()
    check("tasks: progress counts all Team tasks", d == n == 16)
    check("win: all tasks done -> Team wins", srv.phase == "over" and srv.over["win"] == "team" and
          srv.over["why"] == "tasks")


def test_parity():
    srv, room = make(6, seed=14, bugs=2)
    to_play(srv)
    k1, k2 = bugs(srv)
    tm = team(srv)
    x, y = open_spot(srv)
    place(srv, tm[0], x, y)
    kill(srv, k1, tm[0])
    place(srv, tm[1], x + 200, y + 100)
    check("parity: 2 Bugs vs 3 Team keeps playing", srv.phase == "play")
    kill(srv, k2, tm[1])
    check("parity: 2 Bugs vs 2 Team -> Bugs win", srv.phase == "over" and srv.over["win"] == "bugs")


def test_meltdown():
    srv, room = make(6, seed=15, bugs=1)
    to_play(srv)
    b = bugs(srv)[0]
    srv.message(b, {"t": "g.sab", "k": "melt"})
    check("sabotage: refused during the start cooldown", srv.melt is None)
    srv.sab_cd = 0
    srv.message(team(srv)[0], {"t": "g.sab", "k": "melt"})
    check("sabotage: Team can't sabotage", srv.melt is None)
    srv.message(b, {"t": "g.sab", "k": "melt"})
    check("meltdown: starts with a 40 s countdown", srv.melt is not None and srv.melt > 39)
    run(srv, S.MELT_TIME + 1)
    check("meltdown: running out -> Bugs win", srv.phase == "over" and srv.over["win"] == "bugs" and
          srv.over["why"] == "meltdown")

    srv, room = make(6, seed=16, bugs=1)
    to_play(srv)
    b = bugs(srv)[0]
    srv.sab_cd = 0
    srv.message(b, {"t": "g.sab", "k": "melt"})
    t1, t2 = team(srv)[:2]
    A, B = srv.office.panels["meltA"], srv.office.panels["meltB"]
    place(srv, t1, A[0], A[1] + 40)
    place(srv, t2, B[0], B[1] + 40)
    srv.message(t1, {"t": "g.hold", "p": "meltA", "on": 1})
    run(srv, 2.0)
    check("meltdown: one holder isn't enough", srv.melt is not None)
    srv.message(t1, {"t": "g.hold", "p": "meltB", "on": 1})
    check("meltdown: can't hold a panel from far away", srv.melt_hold.get("meltB") != t1)
    srv.message(t2, {"t": "g.hold", "p": "meltB", "on": 1})
    run(srv, 1.0)
    check("meltdown: two holders at once fix it", srv.melt is None and srv.phase == "play")


def test_lights_doors():
    srv, room = make(6, seed=17, bugs=1)
    to_play(srv)
    b = bugs(srv)[0]
    srv.sab_cd = 0
    srv.message(b, {"t": "g.sab", "k": "lights"})
    check("lights: sabotage turns them off", srv.lights_out)
    srv.message(b, {"t": "g.sab", "k": "melt"})
    check("lights: no second critical sabotage at once", srv.melt is None)
    t = team(srv)[0]
    x, y = open_spot(srv)
    place(srv, t, x, y)
    srv.message(t, {"t": "g.fix", "k": "lights"})
    check("lights: fixing from far away fails", srv.lights_out)
    L = srv.office.panels["lights"]
    place(srv, t, L[0], L[1] + 40)
    srv.message(t, {"t": "g.fix", "k": "lights"})
    check("lights: fixed at the electrical panel", not srv.lights_out)
    srv.door_cd = 0
    srv.message(b, {"t": "g.sab", "k": "doors", "r": "cafe"})
    doors = srv.office.room_doors["cafe"]
    check("doors: locking a room closes all its doors", doors and all(srv.closed.get(d, 0) > 9 for d in doors))
    srv.message(b, {"t": "g.sab", "k": "doors", "r": "kitchen"})
    check("doors: door cooldown", not any(srv.closed.get(d, 0) > 0 for d in srv.office.room_doors["kitchen"]
                                          if d not in doors))
    run(srv, S.DOOR_TIME + 0.2)
    check("doors: open again after ~10 s", not srv.closed)
    o = srv.office
    d = o.doors[doors[0]]
    x0, y0, x1, y1 = d["rect"]
    check("doors: a closed door blocks movement", o.blocked((x0 + x1) / 2, (y0 + y1) / 2 + 10, [doors[0]]) and
          not o.blocked((x0 + x1) / 2, (y0 + y1) / 2 + 10, []))


def test_vents():
    srv, room = make(6, seed=18, bugs=1)
    to_play(srv)
    b = bugs(srv)[0]
    o = srv.office
    v0 = o.vents[0]
    place(srv, b, v0["x"] + 200, v0["y"])
    srv.message(b, {"t": "g.vent", "a": "in"})
    check("vents: too far is refused", srv.seats[b].vent is None)
    place(srv, b, v0["x"] + 30, v0["y"])
    srv.message(b, {"t": "g.vent", "a": "in"})
    check("vents: Bug enters a vent", srv.seats[b].vent == 0)
    run(srv, 0.1)
    snaps = [m for m in inbox(room, team(srv)[0]) if m.get("t") == "g.s"]
    bsnaps = [m for m in inbox(room, b) if m.get("t") == "g.s"]
    check("vents: hidden from the Team while inside", snaps and all(e[0] != b for e in snaps[-1]["p"]) and
          any(e[0] == b and e[5] & 2 for e in bsnaps[-1]["p"]))
    srv.seats[b].kill_cd = 0
    t = team(srv)[0]
    place(srv, t, v0["x"] + 30, v0["y"])
    srv.message(b, {"t": "g.kill", "v": t})
    check("vents: can't kill from inside", srv.seats[t].alive)
    run(srv, 0.5)
    link = o.vent_links[0][0]
    srv.message(b, {"t": "g.vent", "a": "go", "v": 7 if 7 not in o.vent_links[0] else 99})
    check("vents: can't hop to an unlinked vent", srv.seats[b].vent == 0)
    srv.message(b, {"t": "g.vent", "a": "go", "v": link})
    check("vents: hop to a linked vent", srv.seats[b].vent == link and
          (srv.seats[b].x, srv.seats[b].y) == (o.vents[link]["x"], o.vents[link]["y"]))
    run(srv, 0.5)
    srv.message(b, {"t": "g.vent", "a": "out"})
    check("vents: exit", srv.seats[b].vent is None)
    srv.message(t, {"t": "g.vent", "a": "in"})
    check("vents: Team can't vent", srv.seats[t].vent is None)


def test_leaving():
    srv, room = make(6, seed=19, bugs=1)
    to_play(srv)
    tm = team(srv)
    srv.leave(tm[0])
    check("leave: mid-game is fine, tasks shrink", srv.phase == "play" and srv.progress()[1] == 4 * 6)
    caller = tm[1]
    place(srv, caller, *srv.office.seats[1])
    run(srv, S.BUTTON_CD)
    srv.message(caller, {"t": "g.emergency"})
    meeting_to(srv, "vote")
    srv.message(tm[2], {"t": "g.vote", "v": tm[3]})
    srv.leave(tm[2])
    srv.leave(tm[3])
    check("leave: mid-meeting, the game goes on", srv.phase == "meeting")
    for s in srv.living():
        srv.message(s.pid, {"t": "g.vote", "v": -1})
    meeting_to(srv, "done")
    run(srv, 0.2)
    check("leave: meeting finishes normally", srv.phase in ("play", "over"))
    srv2, room2 = make(5, seed=20, bugs=1)
    to_play(srv2)
    srv2.leave(bugs(srv2)[0])
    check("leave: the only Bug leaving -> Team wins", srv2.phase == "over" and srv2.over["win"] == "team")
    check("join: late joiners wait for the next round", srv2.join({"pid": 99, "name": "Late", "outfit": {}}) is False)


def test_fuzz():
    ok = True
    worst = 0.0
    ticks = []
    for seed in range(12):
        n = 4 + seed % 7
        try:
            srv, room = make(n, seed=seed, bugs=1 + seed % 3, kill_cd=20, discuss=15, vote=30)
            rng = random.Random(seed)
            o = srv.office
            for step in range(60 * 240):
                if rng.random() < 0.25:
                    pid = rng.choice(list(srv.seats))
                    s = srv.seats[pid]
                    kind = rng.random()
                    if kind < 0.55:
                        a = rng.uniform(0, 6.28)
                        srv.message(pid, {"t": "g.p", "x": s.x + math.cos(a) * 9, "y": s.y + math.sin(a) * 9,
                                          "f": 1, "m": 1, "s": s.seq})
                    elif kind < 0.6:
                        srv.message(pid, {"t": "g.kill", "v": rng.choice(list(srv.seats))})
                    elif kind < 0.63:
                        srv.message(pid, {"t": "g.report", "b": rng.choice(list(srv.seats))})
                    elif kind < 0.66:
                        srv.message(pid, {"t": "g.emergency"})
                    elif kind < 0.72:
                        srv.message(pid, {"t": "g.task", "i": rng.randrange(len(o.tasks))})
                    elif kind < 0.75:
                        srv.message(pid, {"t": "g.sab", "k": rng.choice(["lights", "melt", "doors", "x"]),
                                          "r": rng.choice(world.LOCKABLE)})
                    elif kind < 0.78:
                        srv.message(pid, {"t": "g.vent", "a": rng.choice(["in", "out", "go"]), "v": rng.randrange(12)})
                    elif kind < 0.84:
                        srv.message(pid, {"t": "g.vote", "v": rng.choice(list(srv.seats) + [-1])})
                    elif kind < 0.86:
                        srv.message(pid, {"t": "g.chat", "x": "hello " * rng.randrange(1, 40)})
                    elif kind < 0.87:
                        srv.message(pid, {"t": "g.hold", "p": rng.choice(["meltA", "meltB"]), "on": rng.random() < .5})
                    elif kind < 0.875:
                        srv.message(pid, {"t": "g.p", "x": "nan", "y": None})
                    elif kind < 0.876:
                        srv.message(pid, {"t": "g.bogus"})
                    elif kind < 0.8765 and len(srv.seats) > 2:
                        srv.leave(pid)
                    elif kind < 0.90:
                        if srv.phase == "play" and s.bug and s.alive:   # hunt: walk to someone and try
                            vics = [q for q in srv.living("team")]
                            if vics:
                                vv = rng.choice(vics)
                                s.x, s.y = vv.x + 20, vv.y
                                s.kill_cd = 0
                                srv.message(pid, {"t": "g.kill", "v": vv.pid})
                t0 = time.perf_counter()
                srv.tick(DT)
                dt_ = time.perf_counter() - t0
                ticks.append(dt_)
                worst = max(worst, dt_)
                if room.results is not None:
                    break
                if len(room.sent) > 5000:
                    room.sent.clear()
        except Exception:
            traceback.print_exc()
            ok = False
    check("fuzz: 12 random games, no exceptions", ok)
    ticks.sort()
    p999 = ticks[int(len(ticks) * 0.999)] if ticks else 0.0
    print(f"      fuzz server ticks: {len(ticks)}, p99.9 {p999 * 1000:.3f} ms, worst {worst * 1000:.2f} ms")
    check("fuzz: 99.9% of server ticks under 2 ms", p999 < 0.002)


def test_tick_time():
    srv, room = make(10, seed=21, bugs=3)
    to_play(srv)
    rng = random.Random(1)
    times = []
    for i in range(600):
        for s in srv.seats.values():
            if i % 2 == 0:
                srv.message(s.pid, {"t": "g.p", "x": s.x + rng.uniform(-4, 4), "y": s.y + rng.uniform(-4, 4),
                                    "f": 1, "m": 1, "s": s.seq})
        t0 = time.perf_counter()
        srv.tick(DT)
        times.append(time.perf_counter() - t0)
        room.sent.clear()
    times.sort()
    avg = sum(times) / len(times) * 1000
    p99 = times[int(len(times) * 0.99)] * 1000
    print(f"      server tick with 10 players: avg {avg:.3f} ms, p99 {p99:.3f} ms")
    check("perf: server tick < 2 ms", p99 < 2.0, f"p99 {p99:.2f}")


def test_client_smoke():
    """Run the real Client against the real Server for a few hundred frames, headless."""
    try:
        sys.path.insert(0, os.path.join(ROOT, "tests"))
        from games.bug import sim
    except Exception:
        traceback.print_exc()
        check("client: smoke run", False, "games.bug.sim missing")
        return
    try:
        stats = sim.smoke(n=8, frames=420)
        check("client: smoke run (reveal, play, kill, meeting) without errors", stats["ok"], stats.get("err", ""))
        print(f"      client frame avg {stats['avg']:.2f} ms, p95 {stats['p95']:.2f} ms (dummy video driver)")
        check("perf: client frame < 10 ms (p95)", stats["p95"] < 10.0, f"p95 {stats['p95']:.2f}")
    except Exception:
        traceback.print_exc()
        check("client: smoke run", False, "exception")


TESTS = [test_layout, test_roles, test_kill_rules, test_witness_secrecy, test_report_and_meeting, test_emergency,
         test_votes, test_ghosts, test_tasks_win, test_parity, test_meltdown, test_lights_doors, test_vents,
         test_leaving, test_fuzz, test_tick_time, test_client_smoke]


def main():
    only = sys.argv[1:]
    for t in TESTS:
        if only and not any(o in t.__name__ for o in only):
            continue
        try:
            t()
        except Exception:
            traceback.print_exc()
            check(t.__name__ + " (crashed)", False)
    passed = sum(RESULTS)
    print(f"SUMMARY {passed} / {len(RESULTS)}")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
