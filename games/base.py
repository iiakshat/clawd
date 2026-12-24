"""base.py - the contract every LAN game follows.

A game is a module in games/ with three names:

    META   = {"id": "commando", "name": "Clawd Commandos", "tagline": "one line for the lobby",
              "min_players": 1, "max_players": 10,
              "options": [{"key": "mode", "label": "Mode", "default": "ffa",
                           "choices": [["ffa", "Free for all"], ["teams", "Red vs Blue"]]}, ...],
              "actions": [("left", "Move left", ["a", "left"]), ("fire", "Fire", ["mouse1", "f"]), ...],
              "help": ["WASD / arrows: move", ...],          # shown in the lobby
              "viewer": "My chess games"}                    # optional: a home-screen button that opens the
                                                             # Client alone (ctx.offline, ctx.close) to look at
                                                             # things saved on this PC; no room, no Server
    Server = <subclass of GameServer>                       # runs on the host's PC only
    Client = <subclass of GameClient>                       # runs on every player's PC (the host's too)

Messages between them are plain JSON-able dicts. Their "t" MUST start with "g." (e.g. {"t": "g.state", ...});
anything else is lobby traffic. Keep per-tick traffic small: send world snapshots ~20-30 times a second with short
keys and rounded numbers (big messages are zlib-compressed automatically), and send one-off events separately.

The host's own window is an ordinary client over 127.0.0.1, so the Server never draws and the Client never
decides game outcomes (who got hit, who won). Movement may be client-authoritative (each client simulates its own
player and reports position) - this is a friends-on-a-LAN game, smoothness beats cheat-proofing.

Ending: the Server calls room.end(results) once; the hub shows the results and everyone returns to the lobby.
    results = {"title": "Clawd Commandos", "winner": "Red team wins!",
               "columns": ["Kills", "Deaths", "Score"],
               "rows": [{"pid": 3, "name": "Asha", "values": [12, 4, 1200], "points": 3, "winner": True}, ...]}
    rows are listed best first. "points" (0-3ish) and "winner" feed tonight's leaderboard in the lobby.
    Bots may have rows too (pid None or negative, "bot": True).

Players: dicts {"pid": int, "name": str, "outfit": dict} (outfit -> games.avatar for drawing).
"""


class GameServer:
    """Host-side game logic. Called from ONE thread (the room thread) at 60 ticks/s; never blocks."""

    def __init__(self, room, players, opts):
        """room: net.RoomAPI (send / broadcast / end / players / time / log). players: list of player dicts."""
        self.room, self.players, self.opts = room, {p["pid"]: p for p in players}, opts

    def join(self, player):
        """Someone joined mid-game. Return True to bring them in now (they get a Client and should be sent
        the full state), False to keep them in the lobby until the next round."""
        return False

    def leave(self, pid):
        """Someone left mid-game (closed the window or lost Wi-Fi)."""

    def message(self, pid, msg):
        """A "g.*" message from a player's Client."""

    def tick(self, dt):
        """Advance the game by dt (= 1/60 s)."""


class GameClient:
    """Player-side: input, prediction, drawing, sound. Called from the pygame main thread."""

    def __init__(self, ctx):
        """ctx (games.hub.Context):
            ctx.send(msg)        send a "g.*" message to the Server
            ctx.me               my pid
            ctx.players          {pid: player dict} at the start (later joins arrive as game messages)
            ctx.opts             the lobby options
            ctx.audio            games.audio.Audio  (play / loop / stop_loop / listener)
            ctx.controls         games.controls.Controls for this game (down / pressed / released / label)
            ctx.late             True when joining a game already running
            ctx.is_host          True on the host's PC
            ctx.log(msg)
        """
        self.ctx = ctx

    def message(self, msg):
        """A "g.*" message from the Server."""

    def event(self, ev):
        """A pygame event. Return True if the game used it. Escape: return False and the hub opens its menu
        (Resume / Controls / Leave), return True to use Escape yourself (e.g. to close a task window)."""
        return False

    def update(self, dt):
        """Every frame (dt seconds, ~1/60)."""

    def draw(self, surf):
        """Draw the frame on surf (W x H = 1280 x 720 logical pixels; the window scales it)."""

    def close(self):
        """Leaving the game: stop loops, free things."""


class FakeRoom:
    """A stand-in for net.RoomAPI in headless tests: records what the Server sends."""

    def __init__(self, players=()):
        self.sent = []           # (pid or None for broadcast, msg)
        self.results = None
        self.time = 0.0
        self.logs = []
        self._players = {p["pid"]: dict(p) for p in players}

    @property
    def players(self):
        return dict(self._players)

    def send(self, pid, msg):
        self.sent.append((pid, msg))

    def broadcast(self, msg, exclude=None):
        self.sent.append((None, msg))

    def end(self, results):
        self.results = results

    def log(self, msg):
        self.logs.append(msg)

    def take(self, pid=None):
        """Messages a given player would have received since the last take() (broadcasts included)."""
        out = [m for p, m in self.sent if p is None or p == pid]
        self.sent = []
        return out
