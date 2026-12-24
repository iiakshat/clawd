"""LAN framework test with a stub game: discovery, host/join, lobby, start, game messages, end, results, screens.
usage: python tests/test_lan.py [screenshot dir]   (no window, no sound; ~15 s)"""
import os, sys, tempfile, time, types
os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_build = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "build")
os.makedirs(_build, exist_ok=True)
out = sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="clawd_lan_", dir=_build)
import pygame
import games
from games import base, net, hub, ui, avatar

ok = fail = 0
def check(name, cond, info=""):
    global ok, fail
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""))
    ok += bool(cond); fail += not cond

# ---- stub game
stub = types.ModuleType("games.stub")
stub.META = {"id": "stub", "name": "Stub Game", "tagline": "a test", "min_players": 1, "max_players": 10,
             "options": [{"key": "rounds", "label": "Rounds", "default": 1, "choices": [[1, "One"], [3, "Three"]]}],
             "actions": [("fire", "Fire", ["mouse1", "f"]), ("left", "Left", ["a", "left"])], "help": ["F: fire"]}
log_msgs = []
class Server(base.GameServer):
    def __init__(self, room, players, opts):
        super().__init__(room, players, opts)
        self.t = 0.0; self.pings = {}
        room.broadcast({"t": "g.hello", "n": len(players), "rounds": opts.get("rounds")})
    def message(self, pid, msg):
        self.pings[pid] = self.pings.get(pid, 0) + 1
        self.room.send(pid, {"t": "g.pong", "n": self.pings[pid]})
    def tick(self, dt):
        self.t += dt
        if self.t > 1.5:
            rows = [{"pid": pid, "name": p["name"], "values": [self.pings.get(pid, 0)], "points": 3 if i == 0 else 1,
                     "winner": i == 0} for i, (pid, p) in enumerate(self.players.items())]
            self.room.end({"title": "Stub Game", "winner": "Everyone wins", "columns": ["Pings"], "rows": rows})
class Client(base.GameClient):
    def __init__(self, ctx):
        super().__init__(ctx); self.got = []; self.sent = 0
        log_msgs.append(("start", ctx.me, sorted(ctx.players), ctx.opts))
    def message(self, msg):
        self.got.append(msg); log_msgs.append(("msg", msg))
    def update(self, dt):
        if self.sent < 5:
            self.ctx.send({"t": "g.ping"}); self.sent += 1
    def draw(self, surf):
        surf.fill((30, 40, 60))
        for i, p in enumerate(self.ctx.players.values()):
            img, (ax, ay) = avatar.frame(p["outfit"], "walk0" if i % 2 else "jet", S=5)
            surf.blit(img, (200 + i * 200 - ax, 400 - ay))
        ui.text(surf, f"stub game: {len(self.got)} msgs", (40, 40), 30)
stub.Server, stub.Client = Server, Client
sys.modules["games.stub"] = stub
games.GAMES["stub"] = "games.stub"

# ---- 1. discovery + join with a real Host (no window)
h = net.Host("Test room", "Tester", "stub")
br = net.Browser()
t0 = time.time(); found = []
while time.time() - t0 < 4 and not found:
    br.poll(); found = [r for r in br.rooms() if r["id"] == h.id]; time.sleep(0.05)
check("browser finds the room", bool(found), str(found[:1]))
c = net.Client("127.0.0.1", h.port, "Alice", {"body": "#4f8be8"}, token=h.token)
c2 = net.Client("127.0.0.1", h.port, "Alice", {"hat": "cap"})
msgs = []; t0 = time.time()
while time.time() - t0 < 2:
    msgs += c.poll(); time.sleep(0.02)
    if any(m.get("t") == "room" and len(m["players"]) == 2 for m in msgs): break
room = [m for m in msgs if m.get("t") == "room"][-1]
check("host flag via token", room["host"] == c.pid and c.pid == 1, f"host={room['host']} pid={c.pid}")
check("duplicate names get a number", sorted(p["name"] for p in room["players"]) == ["Alice", "Alice 2"])
c2.send({"t": "pick", "game": "commando"})          # not host: ignored
c.send({"t": "opt", "key": "rounds", "value": 3})
c.send({"t": "chat", "text": "hi all"})
time.sleep(0.3); msgs = c.poll()
room = [m for m in msgs if m.get("t") == "room"][-1]
check("non-host can't pick; host sets option", room["game"] == "stub" and room["opts"]["rounds"] == 3, str(room["opts"]))
check("chat arrives", any(x["text"] == "hi all" for x in room["chat"]))
c.send({"t": "start"}); time.sleep(0.3)
msgs = c.poll() + []
check("start broadcast", any(m.get("t") == "start" for m in msgs))
check("game hello", any(m.get("t") == "g.hello" and m["n"] == 2 and m["rounds"] == 3 for m in msgs))
c2.send({"t": "g.ping"}); time.sleep(0.2)
check("game messages routed", any(m.get("t") == "g.pong" for m in c2.poll()))
c2.close(); time.sleep(0.2)
c3 = net.Client("127.0.0.1", h.port, "Late", {})
time.sleep(2.0)
msgs = c.poll()
end = [m for m in msgs if m.get("t") == "end"]
check("game ends with results", bool(end) and end[0]["results"]["rows"][0]["winner"])
room = [m for m in msgs if m.get("t") == "room"][-1]
check("leaderboard updated", any(r["points"] == 3 for r in room["session"]), str(room["session"]))
check("late joiner waited in lobby", any(p["name"] == "Late" and not p["ingame"] for p in room["players"]))
c3.close(); c.close(); time.sleep(0.3); h.close(); br.close()

# ---- 2. the real hub, headless: host + 3 dummies + stub game, screenshots
frames_t = []
dev = {"game": "stub", "dummies": 3, "opts": {"rounds": "3"}, "headless": True, "frames": 260,
       "shots": {20: os.path.join(out, "hub_lobby.png"), 80: os.path.join(out, "hub_game.png"),
                 250: os.path.join(out, "hub_results.png")}}
app = hub.App(dev)
real_step = app.step
scenes = []
def step(dt):
    t = time.perf_counter(); real_step(dt); frames_t.append(time.perf_counter() - t)
    scenes.append(type(app.scene).__name__)
    time.sleep(0.008)
app.step = step
app.run()
check("hub went lobby -> game -> results", "Lobby" in scenes and "Play" in scenes and "Results" in scenes,
      " > ".join(dict.fromkeys(scenes)))
starts = [m for m in log_msgs if m[0] == "start"]
check("client got 4 players and opts", starts and len(starts[-1][2]) == 4 and starts[-1][3].get("rounds") == 3, str(starts[-1:]))
check("frames fast", max(frames_t[30:]) < 0.05, f"max {max(frames_t[30:])*1000:.1f} ms")

# ---- 3. home screen and controls screen
app = hub.App({"headless": True, "frames": 12, "shots": {11: os.path.join(out, "hub_home.png")}})
app.run()
app = hub.App({"headless": True, "frames": 6})
app.push(hub.ControlsScene(app, "stub"))
app.dev["shots"] = {5: os.path.join(out, "hub_controls.png")}
app.run()
print(f"SUMMARY {ok} / {ok + fail}   (screens in {out})")
sys.exit(1 if fail else 0)
