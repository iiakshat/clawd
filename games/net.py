"""net.py - LAN rooms: find rooms on your Wi-Fi, host one, join one.

Wire format: TCP, each message = 4-byte big-endian length + JSON (top bit of the length set = zlib-compressed).
Discovery: a player looking for rooms broadcasts {"m": MAGIC, "q": 1} on UDP DISCOVERY_PORT; every host answers
(unicast) with its room card. No internet, no server: the host's PC runs the room (RoomServer).

Threads: every connection has a reader and a writer thread; the room logic runs in one RoomServer thread at
60 ticks/s, so game servers never see two messages at once.
"""
import json
import queue
import socket
import struct
import threading
import time
import traceback
import uuid
import zlib

import games
from games.common import PROTO, app_version, log

DISCOVERY_PORT = 47610
GAME_PORT = 47611
MAGIC = "clawd-lan"
TICK = 1 / 60
MAX_MSG = 16 * 1024 * 1024
LOBBY_TYPES = {"hello", "ready", "chat", "pick", "opt", "start", "kick", "outfit", "rename", "stop"}


def encode(msg):
    raw = json.dumps(msg, separators=(",", ":")).encode("utf-8")
    if len(raw) > 1400:
        z = zlib.compress(raw, 1)
        return struct.pack(">I", len(z) | 0x80000000) + z
    return struct.pack(">I", len(raw)) + raw


def local_ips():
    """This PC's LAN IPv4 addresses (best first)."""
    ips = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))          # no packet is sent: just picks the outgoing interface
        ips.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.append(info[4][0])
    except OSError:
        pass
    seen, out = set(), []
    for ip in ips:
        if ip not in seen and not ip.startswith(("127.", "169.254.", "0.")):
            seen.add(ip)
            out.append(ip)
    return out


def broadcast_targets():
    out = ["255.255.255.255", "127.0.0.1"]
    for ip in local_ips():
        a, b, c, _ = ip.split(".")
        out.append(f"{a}.{b}.{c}.255")
    return out


class Conn:
    """One TCP connection. Incoming messages go to inbox as (tag, msg); (tag, None) means it closed."""

    def __init__(self, sock, inbox, tag):
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        sock.settimeout(None)
        self.sock, self.inbox, self.tag = sock, inbox, tag
        self.out = queue.Queue()
        self.alive = True
        self.addr = None
        try:
            self.addr = sock.getpeername()[0]
        except OSError:
            pass
        threading.Thread(target=self._reader, daemon=True, name=f"net-r-{tag}").start()
        threading.Thread(target=self._writer, daemon=True, name=f"net-w-{tag}").start()

    def send(self, msg):
        if self.alive:
            self.out.put(msg if isinstance(msg, (bytes, bytearray)) else encode(msg))

    def _recv(self, n):
        buf = bytearray()
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("closed")
            buf += chunk
        return bytes(buf)

    def _reader(self):
        try:
            while self.alive:
                (n,) = struct.unpack(">I", self._recv(4))
                packed, n = bool(n & 0x80000000), n & 0x7FFFFFFF
                if n > MAX_MSG:
                    raise ValueError("message too big")
                data = self._recv(n)
                if packed:
                    data = zlib.decompress(data)
                self.inbox.put((self.tag, json.loads(data)))
        except Exception:
            pass
        self.close()

    def _writer(self):
        try:
            while self.alive:
                data = self.out.get()
                if data is None:
                    break
                self.sock.sendall(data)
        except Exception:
            pass
        self.close()

    def close(self):
        if not self.alive:
            return
        self.alive = False
        self.out.put(None)
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass
        self.inbox.put((self.tag, None))


# ---------------------------------------------------------------- finding rooms

class Browser:
    """Looks for rooms on the LAN. Call poll() every frame; rooms() is the current list."""

    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self.sock.bind(("", 0))
        self.sock.setblocking(False)
        self.found = {}            # room id -> (card, seen at)
        self.next_query = 0.0
        self.targets = broadcast_targets()

    def poll(self):
        now = time.monotonic()
        if now >= self.next_query:
            self.next_query = now + 1.2
            q = json.dumps({"m": MAGIC, "q": 1}).encode()
            for t in self.targets:
                try:
                    self.sock.sendto(q, (t, DISCOVERY_PORT))
                except OSError:
                    pass
        while True:
            try:
                data, addr = self.sock.recvfrom(4096)
            except (BlockingIOError, OSError):
                break
            try:
                card = json.loads(data)
            except ValueError:
                continue
            if isinstance(card, dict) and card.get("m") == MAGIC and "id" in card and "port" in card:
                card["ip"] = card.get("ip") or addr[0]
                if addr[0] != "127.0.0.1" or card["id"] not in self.found:
                    self.found[card["id"]] = (card, now)
        for rid in [r for r, (_c, t) in self.found.items() if now - t > 4.0]:
            del self.found[rid]

    def rooms(self):
        return sorted((c for c, _t in self.found.values()), key=lambda c: (c.get("name", ""), c["id"]))

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


# ---------------------------------------------------------------- joining

class Client:
    """A connection to a room. poll() returns the messages that arrived since last time."""

    def __init__(self, ip, port, name, outfit, token=None, timeout=4.0):
        sock = socket.create_connection((ip, port), timeout=timeout)
        self.inbox = queue.Queue()
        self.conn = Conn(sock, self.inbox, "srv")
        self.ip, self.port = ip, port
        self.pid = None
        self.closed = False
        self.send({"t": "hello", "name": name, "outfit": outfit, "proto": PROTO, "app": app_version(),
                   "token": token})

    def send(self, msg):
        self.conn.send(msg)

    def poll(self):
        out = []
        while True:
            try:
                _tag, msg = self.inbox.get_nowait()
            except queue.Empty:
                break
            if msg is None:
                self.closed = True
                out.append({"t": "disconnected"})
                continue
            if msg.get("t") == "welcome":
                self.pid = msg.get("pid")
            out.append(msg)
        return out

    def close(self):
        self.conn.close()


# ---------------------------------------------------------------- hosting

class RoomAPI:
    """What a game Server may use (see games/base.py)."""

    def __init__(self, room):
        self._room = room

    @property
    def players(self):
        """{pid: {"pid", "name", "outfit"}} of the people in the room right now."""
        return {pid: dict(pid=pid, name=p["name"], outfit=p["outfit"]) for pid, p in self._room.players.items()}

    @property
    def time(self):
        return self._room.clock

    def send(self, pid, msg):
        self._room.send(pid, msg)

    def broadcast(self, msg, exclude=None):
        self._room.broadcast(msg, exclude)

    def end(self, results):
        self._room.game_over = results

    def log(self, msg):
        log(f"[{self._room.game_id}] {msg}")


class Host:
    """Hosts a room on this PC: TCP for players, UDP for being found, and the room logic thread."""

    def __init__(self, room_name, host_name, game_id="commando"):
        self.token = uuid.uuid4().hex
        self.id = uuid.uuid4().hex[:10]
        self.tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            self.tcp.bind(("", GAME_PORT))
        except OSError:
            self.tcp.bind(("", 0))                  # another room on this PC: any free port
        self.port = self.tcp.getsockname()[1]
        self.tcp.listen(16)
        self.udp = None
        try:
            self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.udp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.udp.bind(("", DISCOVERY_PORT))
            self.udp.settimeout(0.5)
        except OSError as e:
            log(f"discovery off: {e!r}")
            self.udp = None
        self.room = RoomServer(self, room_name, host_name, game_id)
        self.running = True
        threading.Thread(target=self._accept, daemon=True, name="net-accept").start()
        if self.udp:
            threading.Thread(target=self._discovery, daemon=True, name="net-discovery").start()
        threading.Thread(target=self.room.run, daemon=True, name="room").start()

    def card(self):
        r = self.room
        return {"m": MAGIC, "id": self.id, "name": r.name, "host": r.host_name, "game": r.game_id,
                "players": len(r.players), "max": r.max_players(), "port": self.port, "playing": bool(r.game),
                "proto": PROTO, "app": app_version()}

    def _accept(self):
        while self.running:
            try:
                sock, _addr = self.tcp.accept()
            except OSError:
                break
            self.room.inbox.put(("new", sock))

    def _discovery(self):
        while self.running:
            try:
                data, addr = self.udp.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                if not self.running:
                    break
                continue
            try:
                q = json.loads(data)
            except ValueError:
                continue
            if isinstance(q, dict) and q.get("m") == MAGIC and q.get("q"):
                try:
                    self.udp.sendto(json.dumps(self.card()).encode(), addr)
                except OSError:
                    pass

    def close(self):
        self.running = False
        self.room.running = False
        for s in (self.tcp, self.udp):
            try:
                if s:
                    s.close()
            except OSError:
                pass


class RoomServer:
    """The lobby + whichever game is running. Lives in its own thread on the host's PC."""

    def __init__(self, host, name, host_name, game_id):
        self.net = host
        self.name, self.host_name = name, host_name
        self.inbox = queue.Queue()
        self.players = {}          # pid -> {"pid", "name", "outfit", "ready", "conn", "host"}
        self.pending = {}          # conn tag -> Conn (connected, no hello yet)
        self.next_pid = 1
        self.host_pid = None
        self.game_id = game_id
        self.opts = games.default_opts(game_id)
        self.game = None           # running game Server
        self.game_over = None      # results handed over by game.end()
        self.chat = []
        self.session = {}          # pid -> {"name", "points", "wins", "games"}: tonight's leaderboard
        self.clock = 0.0
        self.running = True
        self.api = RoomAPI(self)

    def max_players(self):
        return games.meta(self.game_id).get("max_players", 10)

    # ---- sending
    def send(self, pid, msg):
        p = self.players.get(pid)
        if p:
            p["conn"].send(msg)

    def broadcast(self, msg, exclude=None):
        data = encode(msg)
        for pid, p in list(self.players.items()):
            if pid != exclude:
                p["conn"].send(data)

    def state(self):
        return {"t": "room", "name": self.name, "host": self.host_pid, "game": self.game_id, "opts": self.opts,
                "playing": bool(self.game), "ip": (local_ips() or ["?"])[0], "port": self.net.port,
                "players": [{"pid": p["pid"], "name": p["name"], "outfit": p["outfit"], "ready": p["ready"],
                             "ingame": p.get("ingame", False)} for p in self.players.values()],
                "chat": self.chat[-40:],
                "session": sorted(({"pid": pid, **v} for pid, v in self.session.items()),
                                  key=lambda r: (-r["points"], -r["wins"], r["name"]))}

    def push_state(self):
        self.broadcast(self.state())

    def say(self, text, who=""):
        self.chat.append({"from": who, "text": text[:200], "pid": 0})

    # ---- loop
    def run(self):
        nxt = time.perf_counter()
        while self.running:
            try:
                self.drain()
                if self.game:
                    self.clock += TICK
                    try:
                        self.game.tick(TICK)
                    except Exception:
                        log("game tick: " + traceback.format_exc())
                        self.game_over = {"title": "Game crashed", "rows": [], "columns": [],
                                          "winner": "Something went wrong. Back to the lobby."}
                    if self.game_over is not None:
                        self.finish(self.game_over)
            except Exception:
                log("room: " + traceback.format_exc())
            nxt += TICK
            delay = nxt - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            elif delay < -0.25:                 # fell far behind (debugger, sleep): don't spin to catch up
                nxt = time.perf_counter()
        for p in list(self.players.values()):
            p["conn"].send({"t": "closed", "why": "The host closed the room."})
        time.sleep(0.2)
        for p in list(self.players.values()):
            p["conn"].close()

    def drain(self):
        while True:
            try:
                tag, msg = self.inbox.get_nowait()
            except queue.Empty:
                return
            if tag == "new":
                key = f"c{uuid.uuid4().hex[:8]}"
                self.pending[key] = Conn(msg, self.inbox, key)
                continue
            if tag in self.pending:
                conn = self.pending.pop(tag)
                if msg is None:
                    continue
                self.hello(conn, msg)
                continue
            pid = tag
            if pid not in self.players:
                continue
            if msg is None:
                self.leave(pid)
                continue
            try:
                self.handle(pid, msg)
            except Exception:
                log("room msg: " + traceback.format_exc())

    def hello(self, conn, msg):
        if msg.get("t") != "hello":
            conn.close()
            return
        if msg.get("proto") != PROTO:
            conn.send({"t": "refused", "why": f"Different Clawd version (yours {msg.get('app')}, "
                                              f"host {app_version()}). Update both to the same one."})
            time.sleep(0.05)
            conn.close()
            return
        if len(self.players) >= self.max_players():
            conn.send({"t": "refused", "why": "The room is full."})
            time.sleep(0.05)
            conn.close()
            return
        pid = self.next_pid
        self.next_pid += 1
        conn.tag = pid                             # its reader now reports as this pid
        import outfit as _outfit
        names = {p["name"] for p in self.players.values()}
        name = (str(msg.get("name") or "Crab").strip()[:16]) or "Crab"
        base, n = name, 2
        while name in names:
            name, n = f"{base} {n}", n + 1
        p = {"pid": pid, "name": name, "outfit": _outfit.clean(msg.get("outfit")), "ready": False, "conn": conn}
        if self.host_pid is None and msg.get("token") == self.net.token:
            self.host_pid = pid
        self.players[pid] = p
        self.session.setdefault(pid, {"name": name, "points": 0, "wins": 0, "games": 0})
        conn.send({"t": "welcome", "pid": pid, "host": pid == self.host_pid})
        self.say(f"{name} joined")
        if self.game:
            ok = False
            try:
                ok = self.game.join(self.api.players[pid])
            except Exception:
                log("game join: " + traceback.format_exc())
            if ok:
                p["ingame"] = True
                conn.send({"t": "start", "game": self.game_id, "opts": self.opts, "players": self.roster(),
                           "late": True})
        self.push_state()

    def roster(self):
        return [{"pid": p["pid"], "name": p["name"], "outfit": p["outfit"]} for p in self.players.values()]

    def leave(self, pid):
        p = self.players.pop(pid, None)
        if not p:
            return
        p["conn"].close()
        self.say(f"{p['name']} left")
        if self.game and p.get("ingame"):
            try:
                self.game.leave(pid)
            except Exception:
                log("game leave: " + traceback.format_exc())
        if pid == self.host_pid:                   # the host's own window closed: the room goes with it
            self.running = False
            return
        self.push_state()

    def handle(self, pid, msg):
        t = msg.get("t", "")
        is_host = pid == self.host_pid
        p = self.players[pid]
        if t.startswith("g.") and self.game and p.get("ingame"):
            self.game.message(pid, msg)
            return
        if t == "ready":
            p["ready"] = bool(msg.get("on"))
        elif t == "chat":
            text = str(msg.get("text", "")).strip()[:200]
            if text:
                self.chat.append({"from": p["name"], "text": text, "pid": pid})
        elif t == "outfit":
            import outfit as _outfit
            p["outfit"] = _outfit.clean(msg.get("outfit"))
        elif t == "rename":
            name = str(msg.get("name", "")).strip()[:16]
            if name and name not in {q["name"] for q in self.players.values() if q is not p}:
                p["name"] = name
                self.session.setdefault(pid, {"name": name, "points": 0, "wins": 0, "games": 0})["name"] = name
        elif t == "pick" and is_host and not self.game and msg.get("game") in games.GAMES:
            self.game_id = msg["game"]
            self.opts = games.default_opts(self.game_id)
        elif t == "opt" and is_host and not self.game:
            spec = {o["key"]: o for o in games.meta(self.game_id).get("options", [])}.get(msg.get("key"))
            if spec and msg.get("value") in [c[0] for c in spec["choices"]]:
                self.opts[spec["key"]] = msg["value"]
        elif t == "kick" and is_host and msg.get("pid") in self.players and msg.get("pid") != pid:
            victim = self.players[msg["pid"]]
            victim["conn"].send({"t": "closed", "why": "The host removed you from the room."})
            self.leave(msg["pid"])
        elif t == "start" and is_host and not self.game:
            self.start()
        elif t == "stop" and is_host and self.game:
            self.finish({"title": games.meta(self.game_id)["name"], "winner": "The host ended the game.",
                         "columns": [], "rows": []})
        else:
            return
        self.push_state()

    def start(self):
        meta = games.meta(self.game_id)
        need = meta.get("min_players", 1)
        if len(self.players) < need:
            self.say(f"{meta['name']} needs at least {need} players.")
            return
        try:
            mod = games.load(self.game_id)
            roster = self.roster()
            self.game_over = None
            self.clock = 0.0
            self.game = mod.Server(self.api, [dict(r) for r in roster], dict(self.opts))
        except Exception:
            log("game start: " + traceback.format_exc())
            self.game = None
            self.say("Couldn't start that game (see games.log).")
            return
        for p in self.players.values():
            p["ingame"] = True
            p["ready"] = False
        self.broadcast({"t": "start", "game": self.game_id, "opts": self.opts, "players": roster})

    def finish(self, results):
        self.game = None
        self.game_over = None
        for row in results.get("rows", []):
            pid = row.get("pid")
            if pid in self.session:
                s = self.session[pid]
                s["games"] += 1
                s["points"] += int(row.get("points", 0))
                s["wins"] += 1 if row.get("winner") else 0
        for p in self.players.values():
            p["ingame"] = False
        self.broadcast({"t": "end", "results": results})
        self.push_state()
