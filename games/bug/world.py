"""world.py - the office at night: tile grid, rooms, doors, furniture, task spots, vents, panels, seats and the
geometry the Server and the Client share (collision, wall segments for vision, line of sight).

Pure Python and deterministic: every PC builds exactly the same office. World units are screen pixels at the
1280x720 view; one tile = 48 px = 16 art pixels of 3 px.
"""
import math

TILE = 48
ART = 3                                  # screen px per art pixel
GW, GH = 104, 71                         # grid size in tiles
WW, WH = GW * TILE, GH * TILE            # 4992 x 3408 px

FACE = 30                                # px of a south-facing wall's front face that vision reveals
EDGE = 6                                 # px other wall edges reveal

# player collision box around the feet point (x, y)
PBX, PBT, PBB = 13, 14, 2                # half width, top, bottom

# ---------------------------------------------------------------- layout (tiles)
# id, name, x, y, w, h (interior floor), floor style
ROOMS = [
    ("server", "Server Room", 2, 2, 17, 15, "server"),
    ("it", "IT Helpdesk", 20, 2, 15, 15, "it"),
    ("ceo", "CEO's Cabin", 36, 2, 20, 15, "ceo"),
    ("library", "Quiet Library", 57, 2, 21, 15, "library"),
    ("gym", "Gym", 79, 2, 23, 15, "gym"),
    ("mail", "Mail & Storage", 6, 22, 13, 20, "mail"),
    ("office", "Open Office", 20, 22, 30, 20, "office"),
    ("meeting", "Meeting Room", 51, 22, 22, 20, "meeting"),
    ("game", "Game Room", 74, 22, 24, 20, "game"),
    ("restroom", "Restrooms", 2, 47, 14, 22, "restroom"),
    ("reception", "Reception", 17, 47, 30, 22, "reception"),
    ("cafe", "Cafeteria", 48, 47, 30, 22, "cafe"),
    ("kitchen", "Coffee Bar", 79, 47, 23, 22, "kitchen"),
]
HALLS = [
    ("hall_n", "North Hall", 2, 18, 100, 3, "hall"),
    ("hall_s", "South Hall", 2, 43, 100, 3, "hall"),
    ("hall_w", "West Hall", 2, 21, 3, 22, "hall"),
    ("hall_e", "East Hall", 99, 21, 3, 22, "hall"),
]
# doorways: x, y, w, h (tiles carved through a wall) and the rooms whose doors they are
DOORS = [
    (9, 17, 3, 1, ("server",)), (19, 8, 1, 3, ("server", "it")), (26, 17, 3, 1, ("it",)),
    (44, 17, 3, 1, ("ceo",)), (60, 17, 3, 1, ("library",)), (72, 17, 3, 1, ("library",)),
    (88, 17, 3, 1, ("gym",)),
    (11, 21, 3, 1, ("mail",)), (24, 21, 3, 1, ("office",)), (42, 21, 3, 1, ("office",)),
    (60, 21, 3, 1, ("meeting",)), (84, 21, 3, 1, ("game",)),
    (5, 30, 1, 3, ("mail",)), (19, 34, 1, 3, ("mail", "office")), (50, 30, 1, 3, ("office", "meeting")),
    (98, 30, 1, 3, ("game",)),
    (11, 42, 3, 1, ("mail",)), (30, 42, 3, 1, ("office",)), (60, 42, 3, 1, ("meeting",)),
    (86, 42, 3, 1, ("game",)),
    (8, 46, 3, 1, ("restroom",)), (22, 46, 3, 1, ("reception",)), (40, 46, 3, 1, ("reception",)),
    (54, 46, 3, 1, ("cafe",)), (70, 46, 3, 1, ("cafe",)), (90, 46, 3, 1, ("kitchen",)),
    (78, 56, 1, 3, ("cafe", "kitchen")),
]

ROOM_NAMES = {r[0]: r[1] for r in ROOMS + HALLS}
LOCKABLE = [r[0] for r in ROOMS]

TASK_TYPES = {
    "printer": "Clear the printer jam", "coffee": "Refill the coffee machine", "swipe": "Swipe your ID card",
    "cables": "Reconnect network cables", "plants": "Water the plants", "shredder": "Empty the shredder",
    "laptop": "Update the laptop", "mail": "Sort the mail", "test": "Fix the failing test",
    "whiteboard": "Wipe the whiteboard", "reboot": "Reboot the server", "thermostat": "Calibrate the thermostat",
}


def px(t):
    """tiles -> px, snapped to the 3 px art grid."""
    return int(round(t * 16)) * ART


class Office:
    """Everything about the map. Build once (fast, < 50 ms)."""

    def __init__(self):
        self.grid = [bytearray([1]) * GW for _ in range(GH)]      # 1 = wall
        self.area = [[None] * GW for _ in range(GH)]              # room / hall id per floor tile ("door" in doorways)
        self.rooms = {}
        for rid, name, x, y, w, h, floor in ROOMS + HALLS:
            self.rooms[rid] = {"id": rid, "name": name, "x": x, "y": y, "w": w, "h": h, "floor": floor,
                               "rect": (x * TILE, y * TILE, (x + w) * TILE, (y + h) * TILE),
                               "hall": rid.startswith("hall")}
            for ty in range(y, y + h):
                for tx in range(x, x + w):
                    self.grid[ty][tx] = 0
                    if self.area[ty][tx] is None or not rid.startswith("hall"):
                        self.area[ty][tx] = rid
        self.doors = []
        for i, (x, y, w, h, rooms) in enumerate(DOORS):
            for ty in range(y, y + h):
                for tx in range(x, x + w):
                    self.grid[ty][tx] = 0
                    self.area[ty][tx] = "door"
            horiz = w > h
            self.doors.append({"i": i, "rooms": rooms, "horiz": horiz, "tiles": (x, y, w, h),
                               "rect": (x * TILE, y * TILE, (x + w) * TILE, (y + h) * TILE)})
        self.room_doors = {rid: [d["i"] for d in self.doors if rid in d["rooms"]] for rid in self.rooms}
        self.furniture = []
        self.tasks = []
        self.vents = []
        self.panels = {}
        self.decor = []          # wall-mounted / floor decor drawn by the art module
        self.lights = []         # (x, y, colour, radius): lamps that glow
        self._build_furniture()
        self._index_furniture()
        self._build_segments()
        self.vent_links = {}
        groups = {}
        for v in self.vents:
            groups.setdefault(v["g"], []).append(v["i"])
        for v in self.vents:
            self.vent_links[v["i"]] = [j for j in groups[v["g"]] if j != v["i"]]

    # ------------------------------------------------------------ furniture
    def _room_furniture(self, rid):
        R = self.rooms[rid]
        ox, oy = R["x"], R["y"]
        F = self.furniture

        def f(kind, x, y, w, h, solid=True, **kw):
            item = {"k": kind, "x": px(ox + x), "y": px(oy + y), "w": px(w), "h": px(h), "solid": solid,
                    "room": rid}
            item.update(kw)
            F.append(item)
            return item

        def wall(kind, x, w, **kw):
            """Something hung on the room's north wall face (not solid)."""
            item = {"k": kind, "x": px(ox + x), "y": oy * TILE - 30, "w": px(w), "h": 30, "solid": False,
                    "wall": True, "room": rid}
            item.update(kw)
            F.append(item)
            return item

        def task(typ, x, y, sx=None, sy=None):
            """A task spot: (x, y) where you stand (room tiles); sx, sy the station to highlight."""
            self.tasks.append({"i": len(self.tasks), "type": typ, "room": rid, "x": px(ox + x), "y": px(oy + y),
                               "sx": px(ox + (x if sx is None else sx)), "sy": px(oy + (y if sy is None else sy)),
                               "name": TASK_TYPES[typ]})

        def vent(x, y, g):
            self.vents.append({"i": len(self.vents), "x": px(ox + x), "y": px(oy + y), "g": g, "room": rid})

        return f, wall, task, vent

    def _build_furniture(self):
        # ---- Server Room (17 x 15)
        f, wall, task, vent = self._room_furniture("server")
        for row, ry in enumerate((1.4, 5.6, 9.8)):
            for i in range(5):
                f("rack", 0.8 + i * 1.3, ry, 1.25, 2.4, seed=row * 7 + i)
        f("crac", 13.6, 0.3, 3.0, 1.6)
        wall("meltpanel", 9.3, 1.6, panel="meltA")
        self.panels["meltA"] = (px(2 + 10.1), 2 * TILE - 24)    # on the wall face
        f("console", 11.5, 6.0, 2.4, 1.2)
        task("reboot", 12.7, 7.9, 12.7, 6.6)
        f("patchrack", 15.2, 5.6, 1.4, 2.6)
        task("cables", 14.4, 9.0, 15.9, 6.9)
        f("cable_run", 0.8, 8.3, 6.4, 0.5, solid=False)
        f("cable_run", 8.6, 3.2, 0.5, 8.5, solid=False)
        vent(12.6, 12.6, "N")
        f("extinguisher", 16.2, 13.6, 0.5, 0.9)
        f("plant", 0.4, 13.4, 1.0, 1.0)

        # ---- IT Helpdesk (15 x 15)
        f, wall, task, vent = self._room_furniture("it")
        f("shelf_parts", 0.4, 0.2, 4.6, 1.1)
        wall("patchpanel", 6.0, 2.0)
        wall("meltpanel", 10.6, 1.6, panel="meltB")
        self.panels["meltB"] = (px(20 + 11.4), 2 * TILE - 24)
        wall("poster", 2.0, 1.4, color="#3fb8a6")
        f("helpdesk", 3.0, 6.2, 8.4, 1.4)
        f("chair", 4.4, 5.2, 0.8, 0.8, solid=False)
        f("chair", 8.6, 5.2, 0.8, 0.8, solid=False)
        task("test", 6.4, 8.6, 6.4, 6.8)
        f("workbench", 8.6, 11.6, 4.6, 1.4)
        task("laptop", 10.9, 13.9, 10.9, 12.2)
        f("devdesk", 0.6, 11.4, 2.6, 1.3)
        f("chair", 1.5, 12.8, 0.8, 0.8, solid=False)
        f("boxes", 13.4, 2.2, 1.2, 1.2)
        f("plant", 13.6, 0.2, 1.0, 1.0)
        f("cooler", 0.4, 8.6, 0.8, 1.0)

        # ---- CEO's Cabin (20 x 15)
        f, wall, task, vent = self._room_furniture("ceo")
        f("rug", 3.2, 2.4, 11.0, 7.4, solid=False, color="#7a2e3a")
        f("bookshelf", 0.4, 0.2, 4.6, 1.2, seed=11)
        wall("painting", 6.5, 2.2, color="#d9a441")
        wall("window", 11.0, 2.6)
        f("aquarium", 14.6, 0.2, 4.4, 1.3)
        f("ceodesk", 6.2, 3.8, 5.8, 1.8)
        f("execchair", 8.4, 2.6, 1.3, 1.1, solid=False)
        f("globe", 16.8, 3.6, 1.1, 1.1)
        f("shredder", 13.4, 4.0, 1.0, 1.0)
        task("shredder", 13.9, 6.0, 13.9, 4.5)
        f("trophy", 18.4, 6.2, 1.2, 2.6)
        f("couch", 0.8, 11.6, 4.2, 1.4, color="#3b4a6b")
        f("coffeetable", 1.4, 9.6, 3.0, 1.2)
        f("armchair", 5.8, 9.4, 1.4, 1.4, color="#3b4a6b")
        f("bigplant", 0.4, 6.8, 1.2, 1.2)
        task("plants", 2.2, 7.6, 1.0, 7.4)
        f("plant", 18.6, 13.4, 1.0, 1.0)
        f("plant", 18.6, 1.6, 1.0, 1.0)
        vent(15.4, 11.2, "N")

        # ---- Quiet Library (21 x 15)
        f, wall, task, vent = self._room_furniture("library")
        for i, x in enumerate((0.4, 6.6, 12.8)):
            f("bookshelf", x, 0.2, 5.4, 1.2, seed=20 + i)
        for i, x in enumerate((0.6, 7.8, 15.0)):
            f("bookshelf", x, 4.2, 4.8, 1.2, seed=30 + i)
        f("readtable", 1.6, 8.2, 4.2, 1.6)
        f("readtable", 9.0, 8.2, 4.2, 1.6)
        f("lamp", 2.0, 7.4, 0.6, 0.6, solid=False)
        f("lamp", 12.2, 7.4, 0.6, 0.6, solid=False)
        f("armchair", 16.0, 8.4, 1.4, 1.4, color="#6b3b3b")
        f("armchair", 18.2, 8.4, 1.4, 1.4, color="#6b3b3b")
        wall("thermostat", 19.4, 0.9)
        task("thermostat", 19.8, 1.9, 19.8, -0.3)
        f("bigplant", 18.6, 11.4, 1.2, 1.2)
        task("plants", 17.4, 13.4, 19.2, 12.0)
        f("plant", 6.0, 12.8, 1.0, 1.0)
        vent(2.0, 12.6, "C")

        # ---- Gym (23 x 15)
        f, wall, task, vent = self._room_furniture("gym")
        wall("mirror", 1.0, 9.0)
        for i in range(4):
            f("treadmill", 1.0 + i * 2.2, 1.0, 1.5, 2.8)
        f("weights", 12.4, 0.3, 5.0, 1.1)
        f("bench", 13.0, 3.6, 1.0, 2.6)
        f("bench", 16.0, 3.6, 1.0, 2.6)
        for i in range(4):
            f("yogamat", 1.2 + i * 2.0, 7.6, 1.4, 3.0, solid=False, color=("#4f8be8", "#9b6ee0", "#3fb8a6",
                                                                           "#f28fb8")[i])
        f("punchbag", 20.0, 2.0, 1.1, 1.1)
        f("cooler", 21.6, 6.4, 0.8, 1.0)
        f("cardreader", 13.0, 12.2, 0.6, 0.8)
        task("swipe", 13.3, 13.9, 13.3, 12.6)
        f("plant", 21.6, 13.4, 1.0, 1.0)
        vent(18.6, 11.6, "N")

        # ---- Mail & Storage (13 x 20)
        f, wall, task, vent = self._room_furniture("mail")
        f("pigeonholes", 0.3, 0.2, 4.6, 1.3)
        task("mail", 2.6, 2.6, 2.6, 0.9)
        wall("elecpanel", 8.4, 1.8)
        self.panels["lights"] = (px(6 + 9.3), 22 * TILE - 24)
        f("printer", 0.4, 5.0, 1.6, 1.2)
        task("printer", 2.9, 5.7, 1.2, 5.6)
        for i in range(3):
            f("storeshelf", 8.6, 4.0 + i * 2.6, 4.0, 1.1, seed=40 + i)
        f("shredder", 0.4, 14.6, 1.0, 1.0)
        task("shredder", 2.3, 15.2, 0.9, 15.1)
        f("boxes", 9.2, 16.6, 1.2, 1.2)
        f("boxes", 10.6, 17.2, 1.4, 1.4)
        f("boxes", 11.6, 15.6, 1.0, 1.0)
        f("handtruck", 7.0, 17.8, 0.8, 1.2)
        vent(3.2, 18.2, "W")

        # ---- Open Office (30 x 20)
        f, wall, task, vent = self._room_furniture("office")
        seed = 50
        for ry in (3.0, 8.8, 14.6):
            for rx in (1.6, 8.2, 14.8, 21.4):
                for dx in (0.0, 2.2):
                    f("desk", rx + dx, ry, 2.2, 1.2, seed=seed, face=1)
                    f("desk", rx + dx, ry + 1.2, 2.2, 1.2, seed=seed + 1, face=-1, bug=(rx, ry, dx) == (14.8, 14.6, 2.2))
                    f("chair", rx + dx + 0.7, ry - 0.9, 0.8, 0.8, solid=False)
                    f("chair", rx + dx + 0.7, ry + 2.5, 0.8, 0.8, solid=False)
                    seed += 2
        wall("whiteboard", 11.4, 4.0)
        task("whiteboard", 13.4, 1.0, 13.4, -0.4)
        task("test", 17.9, 17.6, 18.1, 16.3)
        f("printer", 27.4, 0.4, 1.6, 1.2)
        task("printer", 28.2, 2.6, 28.2, 1.0)
        wall("kanban", 3.2, 3.4)
        wall("clock", 18.4, 0.8)
        f("cooler", 28.8, 17.6, 0.8, 1.0)
        f("bigplant", 0.2, 0.2, 1.2, 1.2)
        f("plant", 0.3, 18.6, 1.0, 1.0)
        f("plant", 28.6, 12.6, 1.0, 1.0)
        vent(26.6, 18.4, "W")

        # ---- Meeting Room (22 x 20)
        f, wall, task, vent = self._room_furniture("meeting")
        f("rug", 3.2, 3.8, 15.6, 9.6, solid=False, color="#2e4a5e")
        f("mtable", 6.5, 6.4, 9.0, 4.0)
        self.button = (px(51 + 11.0), px(22 + 8.4))
        wall("whiteboard", 2.0, 4.0)
        task("whiteboard", 4.0, 1.0, 4.0, -0.4)
        wall("screen", 13.4, 5.2)
        f("sidetable", 18.6, 1.0, 2.8, 1.2)
        task("laptop", 20.0, 3.1, 20.0, 1.5)
        f("bigplant", 0.2, 17.6, 1.2, 1.2)
        f("bigplant", 20.6, 17.6, 1.2, 1.2)
        f("cooler", 0.4, 7.0, 0.8, 1.0)
        vent(18.8, 15.6, "C")
        # seats around the table (feet positions)
        tx0, ty0, tx1, ty1 = px(51 + 6.5), px(22 + 6.4), px(51 + 15.5), px(22 + 10.4)
        seats = []
        for i in range(4):
            sx = tx0 + 48 + i * (tx1 - tx0 - 96) / 3
            seats.append((sx, ty0 - 6))
            seats.append((sx, ty1 + 22))
        seats.append((tx0 - 30, (ty0 + ty1) / 2 + 20))
        seats.append((tx1 + 30, (ty0 + ty1) / 2 + 20))
        order = [0, 2, 4, 6, 9, 7, 5, 3, 1, 8]
        self.seats = [(int(seats[i][0]), int(seats[i][1])) for i in order]
        for i in range(4):
            sx = tx0 + 48 + i * (tx1 - tx0 - 96) / 3
            f("mchair", (sx - 18) / TILE - 51, (ty0 - 40) / TILE - 22, 0.8, 0.8, solid=False)
            f("mchair", (sx - 18) / TILE - 51, (ty1 + 2) / TILE - 22, 0.8, 0.8, solid=False, down=True)

        # ---- Game Room (24 x 20)
        f, wall, task, vent = self._room_furniture("game")
        f("pingpong", 3.0, 4.0, 4.8, 2.6)
        f("foosball", 3.4, 11.6, 3.0, 1.5)
        for i in range(3):
            f("arcade", 14.4 + i * 1.6, 0.2, 1.3, 1.3, color=("#9b6ee0", "#e0413a", "#3fb8a6")[i])
        wall("dartboard", 9.6, 1.0)
        wall("thermostat", 21.6, 0.9)
        task("thermostat", 22.0, 1.9, 22.0, -0.3)
        f("vending", 21.8, 4.2, 1.6, 1.3, color="#e0413a")
        f("tvstand", 14.8, 12.2, 5.4, 0.9)
        f("couch", 14.8, 15.6, 5.4, 1.4, color="#6b4fa0")
        f("beanbag", 11.8, 13.6, 1.3, 1.3, color="#f2c14e")
        f("beanbag", 21.0, 14.0, 1.3, 1.3, color="#3fb8a6")
        f("beanbag", 10.6, 6.4, 1.3, 1.3, color="#e0413a")
        f("beanbag", 12.2, 7.6, 1.3, 1.3, color="#4f8be8")
        f("rug", 13.4, 11.6, 8.6, 6.6, solid=False, color="#3a2d5c")
        f("plant", 0.2, 18.6, 1.0, 1.0)
        f("plant", 0.2, 0.2, 1.0, 1.0)
        vent(22.0, 18.0, "E")

        # ---- Restrooms (14 x 22)
        f, wall, task, vent = self._room_furniture("restroom")
        wall("mirror", 0.6, 5.0)
        f("sinks", 0.4, 0.2, 5.2, 1.1)
        wall("dryer", 9.6, 0.9)
        for i in range(5):
            f("partition", 0.6 + i * 3.1, 15.0, 0.25, 6.8)
        for i in range(4):
            f("toilet", 1.6 + i * 3.1, 20.4, 1.0, 1.2)
            f("stalldoor", 0.85 + i * 3.1, 15.0, 2.85, 0.25, solid=False)
        f("plant", 12.6, 0.2, 1.0, 1.0)
        f("bin", 6.2, 0.3, 0.7, 0.7)
        vent(11.0, 9.6, "W")

        # ---- Reception (30 x 22)
        f, wall, task, vent = self._room_furniture("reception")
        f("rug", 9.0, 9.4, 12.0, 7.0, solid=False, color="#d97757", logo=True)
        f("recdesk", 10.6, 4.4, 8.8, 2.0)
        f("chair", 14.6, 3.4, 0.8, 0.8, solid=False)
        f("cardreader", 22.0, 2.4, 0.6, 0.8)
        task("swipe", 22.3, 4.1, 22.3, 2.8)
        f("planter", 1.0, 1.0, 3.6, 1.1)
        task("plants", 2.8, 3.0, 2.8, 1.5)
        f("couch", 1.2, 18.2, 4.4, 1.4, color="#4a5a6b")
        f("coffeetable", 1.8, 16.2, 3.2, 1.2)
        f("couch", 24.4, 18.2, 4.4, 1.4, color="#4a5a6b")
        f("coffeetable", 25.0, 16.2, 3.2, 1.2)
        f("bigplant", 0.2, 20.6, 1.2, 1.2)
        f("bigplant", 28.6, 20.6, 1.2, 1.2)
        f("bigplant", 28.6, 0.2, 1.2, 1.2)
        f("cooler", 26.2, 1.0, 0.8, 1.0)
        f("doormat", 12.0, 20.6, 6.0, 1.2, solid=False)
        wall("logo", 13.0, 4.0)
        vent(2.0, 8.6, "C")

        # ---- Cafeteria (30 x 22)
        f, wall, task, vent = self._room_furniture("cafe")
        f("vending", 0.4, 0.2, 1.6, 1.3, color="#4f8be8")
        f("vending", 2.2, 0.2, 1.6, 1.3, color="#5cbf5a")
        f("servcounter", 10.0, 0.2, 9.6, 1.5)
        f("coffeestation", 21.4, 0.2, 2.4, 1.3)
        task("coffee", 22.6, 2.4, 22.6, 0.9)
        wall("thermostat", 26.6, 0.9)
        task("thermostat", 27.0, 1.9, 27.0, -0.3)
        for ry in (6.0, 13.0):
            for rx in (2.0, 11.0, 20.0):
                f("bench", rx, ry - 0.9, 6.4, 0.6, solid=False, long=True)
                f("longtable", rx, ry, 6.4, 1.6)
                f("bench", rx, ry + 1.9, 6.4, 0.6, solid=False, long=True)
        f("bins", 26.4, 19.6, 3.0, 1.1)
        f("bigplant", 0.2, 20.6, 1.2, 1.2)
        f("plant", 28.8, 4.6, 1.0, 1.0)
        vent(17.0, 19.8, "E")

        # ---- Coffee Bar / Kitchen (23 x 22)
        f, wall, task, vent = self._room_furniture("kitchen")
        f("counter", 0.3, 0.2, 9.4, 1.3, sink=True)
        f("fridge", 14.4, 0.1, 1.7, 1.5)
        f("espresso", 16.6, 0.2, 3.0, 1.3)
        task("coffee", 18.1, 2.4, 18.1, 0.9)
        f("counter", 19.9, 0.2, 2.8, 1.3)
        wall("menuboard", 2.0, 4.0)
        f("island", 5.6, 7.4, 8.0, 2.2)
        for i in range(4):
            f("stool", 6.2 + i * 2.0, 10.0, 0.7, 0.7, solid=False)
        for i, x in enumerate((2.4, 9.6, 16.8)):
            f("cafetable", x, 15.0, 1.6, 1.6)
            f("stool", x - 0.8, 15.5, 0.7, 0.7, solid=False)
            f("stool", x + 1.7, 15.5, 0.7, 0.7, solid=False)
        f("cooler", 21.6, 9.4, 0.8, 1.0)
        f("bigplant", 21.4, 20.4, 1.2, 1.2)
        f("plant", 0.2, 20.6, 1.0, 1.0)
        vent(20.2, 18.0, "E")

        # ---- halls: a little life
        f, wall, task, vent = self._room_furniture("hall_n")
        for x in (6.0, 31.0, 52.0, 77.0, 95.0):
            f("plant", x, 0.1, 0.9, 0.9)
        for x in (15.0, 37.5, 65.5, 82.0):
            wall("painting", x, 1.8, color=("#4f8be8", "#d9a441", "#5cbf5a", "#9b6ee0")[int(x) % 4])
        f("cooler", 49.4, 0.1, 0.8, 1.0)
        f, wall, task, vent = self._room_furniture("hall_s")
        for x in (3.0, 17.0, 45.0, 64.0, 82.0, 97.0):
            f("plant", x, 0.1, 0.9, 0.9)
        for x in (21.5, 34.5, 75.0, 93.0):
            wall("painting", x, 1.8, color=("#e0413a", "#3fb8a6", "#d9a441", "#4f8be8")[int(x) % 4])
        f("bench", 48.5, 0.2, 3.0, 0.7, long=True)
        f("extinguisher", 87.0, 0.1, 0.5, 0.9)

        # lamps / glows (x, y, colour, radius) for the light layer and art
        for it in self.furniture:
            k = it["k"]
            cx, cy = it["x"] + it["w"] // 2, it["y"] + it["h"] // 2
            if k in ("lamp",):
                self.lights.append((cx, cy, (255, 214, 140), 120))
            elif k in ("vending", "arcade"):
                self.lights.append((cx, cy + 20, (120, 180, 255), 90))
            elif k == "aquarium":
                self.lights.append((cx, cy, (90, 170, 255), 110))

    def _index_furniture(self):
        self.solids = [(it["x"], it["y"] + (8 if it["h"] > 40 else 0), it["x"] + it["w"], it["y"] + it["h"])
                       for it in self.furniture if it["solid"]]
        self.fhash = {}
        for i, (x0, y0, x1, y1) in enumerate(self.solids):
            for cy in range(int(y0) // 96, int(y1) // 96 + 1):
                for cx in range(int(x0) // 96, int(x1) // 96 + 1):
                    self.fhash.setdefault((cx, cy), []).append(i)

    # ------------------------------------------------------------ queries
    def wall_at(self, tx, ty):
        if 0 <= tx < GW and 0 <= ty < GH:
            return self.grid[ty][tx]
        return 1

    def area_at(self, x, y):
        tx, ty = int(x // TILE), int(y // TILE)
        if 0 <= tx < GW and 0 <= ty < GH:
            return self.area[ty][tx]
        return None

    def room_at(self, x, y):
        """The room or hall id at a world point (doorways count as the nearest room)."""
        a = self.area_at(x, y)
        if a != "door":
            return a
        for dx, dy in ((0, -TILE), (0, TILE), (-TILE, 0), (TILE, 0)):
            b = self.area_at(x + dx, y + dy)
            if b and b != "door":
                return b
        return None

    def blocked(self, x, y, closed=()):
        """Does the player box at feet (x, y) hit a wall, furniture or a closed door?"""
        x0, x1, y0, y1 = x - PBX, x + PBX, y - PBT, y + PBB
        if x0 < 0 or y0 < 0 or x1 >= WW or y1 >= WH:
            return True
        grid = self.grid
        for ty in range(int(y0) // TILE, int(y1) // TILE + 1):
            row = grid[ty]
            for tx in range(int(x0) // TILE, int(x1) // TILE + 1):
                if row[tx]:
                    return True
        solids = self.solids
        seen = None
        for cy in range(int(y0) // 96, int(y1) // 96 + 1):
            for cx in range(int(x0) // 96, int(x1) // 96 + 1):
                for i in self.fhash.get((cx, cy), ()):
                    a, b, c, d = solids[i]
                    if x0 < c and x1 > a and y0 < d and y1 > b:
                        return True
        for di in closed:
            a, b, c, d = self.doors[di]["rect"]
            if x0 < c and x1 > a and y0 < d and y1 > b:
                return True
        return False

    def move(self, x, y, dx, dy, closed=()):
        """Slide the player box by (dx, dy) against walls / furniture / closed doors."""
        n = max(1, int(max(abs(dx), abs(dy)) // 8) + 1)
        sx, sy = dx / n, dy / n
        for _ in range(n):
            if sx:
                if not self.blocked(x + sx, y, closed):
                    x += sx
                elif not sy:          # corner help: slip around a corner we only just clip
                    for nudge in (3, -3, 6, -6):
                        if not self.blocked(x + sx, y + nudge, closed) and not self.blocked(x, y + nudge, closed):
                            y += nudge * 0.5
                            break
            if sy:
                if not self.blocked(x, y + sy, closed):
                    y += sy
                elif not sx:
                    for nudge in (3, -3, 6, -6):
                        if not self.blocked(x + nudge, y + sy, closed) and not self.blocked(x + nudge, y, closed):
                            x += nudge * 0.5
                            break
        return x, y

    def free_spot(self, x, y, closed=()):
        """Nearest unblocked point to (x, y) (for pushing someone out of a closing door)."""
        if not self.blocked(x, y, closed):
            return x, y
        for r in range(6, 200, 6):
            for k in range(16):
                a = k * math.pi / 8
                nx, ny = x + math.cos(a) * r, y + math.sin(a) * r
                if not self.blocked(nx, ny, closed):
                    return nx, ny
        return x, y

    # ------------------------------------------------------------ vision
    def _build_segments(self):
        """Wall boundaries (merged), each shifted a little into the wall so wall faces show in the light.
        seg = (x0, y0, x1, y1, side) with side the floor side: 'S' floor below, 'N' above, 'E' right, 'W' left;
        x0..x1 / y0..y1 already shifted and corner-fixed."""
        W_ = self.wall_at
        segs = []
        # horizontal boundaries at y = ty * TILE
        for ty in range(1, GH):
            run = None
            for tx in range(GW + 1):
                kind = None
                if tx < GW:
                    a, b = W_(tx, ty - 1), W_(tx, ty)
                    if a and not b:
                        kind = "S"
                    elif b and not a:
                        kind = "N"
                if run and (kind != run[0]):
                    segs.append(("h", run[0], run[1], tx, ty))
                    run = None
                if kind and not run:
                    run = (kind, tx)
        for tx in range(1, GW):
            run = None
            for ty in range(GH + 1):
                kind = None
                if ty < GH:
                    a, b = W_(tx - 1, ty), W_(tx, ty)
                    if a and not b:
                        kind = "E"
                    elif b and not a:
                        kind = "W"
                if run and (kind != run[0]):
                    segs.append(("v", run[0], run[1], ty, tx))
                    run = None
                if kind and not run:
                    run = (kind, ty)
        out = []
        for orient, side, a0, a1, c in segs:
            if orient == "h":
                y = c * TILE
                x0, x1 = a0 * TILE, a1 * TILE
                wall_row = c - 1 if side == "S" else c
                floor_row = c if side == "S" else c - 1
                # concave corner = the floor-side tile beyond the end is wall
                if W_(a0 - 1, floor_row):
                    x0 -= EDGE
                if W_(a1, floor_row):
                    x1 += EDGE
                y += -FACE if side == "S" else EDGE
                out.append((x0, y, x1, y, side))
            else:
                x = c * TILE
                y0, y1 = a0 * TILE, a1 * TILE
                floor_col = c if side == "E" else c - 1
                if W_(floor_col, a0 - 1):
                    y0 -= FACE
                if W_(floor_col, a1):
                    y1 += EDGE
                x += -EDGE if side == "E" else EDGE
                out.append((x, y0, x, y1, side))
        self.segs = out
        # the unshifted boundary coordinate of each segment, for the facing test
        self.seg_line = []
        for (x0, y0, x1, y1, side) in out:
            if side == "S":
                self.seg_line.append(y0 + FACE)
            elif side == "N":
                self.seg_line.append(y0 - EDGE)
            elif side == "E":
                self.seg_line.append(x0 + EDGE)
            else:
                self.seg_line.append(x0 - EDGE)
        self.shash = {}
        B = 192
        for i, (x0, y0, x1, y1, _s) in enumerate(out):
            for by in range(int(min(y0, y1)) // B, int(max(y0, y1)) // B + 1):
                for bx in range(int(min(x0, x1)) // B, int(max(x0, x1)) // B + 1):
                    self.shash.setdefault((bx, by), []).append(i)
        # closed-door segments (per door): both faces
        self.door_segs = []
        for d in self.doors:
            x0, y0, x1, y1 = d["rect"]
            if d["horiz"]:
                self.door_segs.append([(x0, y1 - FACE, x1, y1 - FACE, "S", y1), (x0, y0 + EDGE, x1, y0 + EDGE, "N", y0)])
            else:
                self.door_segs.append([(x1 - EDGE, y0, x1 - EDGE, y1, "E", x1), (x0 + EDGE, y0, x0 + EDGE, y1, "W", x0)])

    def facing_segments(self, vx, vy, radius, closed=()):
        """Segments (x0, y0, x1, y1) within radius of the viewer that face it (only those cast shadows)."""
        B = 192
        seen = set()
        out = []
        segs, line = self.segs, self.seg_line
        r2 = radius
        for by in range(int(vy - r2) // B, int(vy + r2) // B + 1):
            for bx in range(int(vx - r2) // B, int(vx + r2) // B + 1):
                for i in self.shash.get((bx, by), ()):
                    if i in seen:
                        continue
                    seen.add(i)
                    x0, y0, x1, y1, side = segs[i]
                    c = line[i]
                    if side == "S":
                        if vy <= c or y0 < vy - r2:
                            continue
                        if x1 < vx - r2 or x0 > vx + r2:
                            continue
                    elif side == "N":
                        if vy >= c or y0 > vy + r2:
                            continue
                        if x1 < vx - r2 or x0 > vx + r2:
                            continue
                    elif side == "E":
                        if vx <= c or x0 < vx - r2:
                            continue
                        if y1 < vy - r2 or y0 > vy + r2:
                            continue
                    else:
                        if vx >= c or x0 > vx + r2:
                            continue
                        if y1 < vy - r2 or y0 > vy + r2:
                            continue
                    out.append((x0, y0, x1, y1))
        for di in closed:
            for (x0, y0, x1, y1, side, c) in self.door_segs[di]:
                if abs(x0 - vx) > r2 + 200 or abs(y0 - vy) > r2 + 200:
                    continue
                if (side == "S" and vy > c) or (side == "N" and vy < c) or (side == "E" and vx > c) or \
                        (side == "W" and vx < c):
                    out.append((x0, y0, x1, y1))
        return out

    @staticmethod
    def clear_line(segs, ax, ay, bx, by):
        """True when the line a->b crosses none of the (axis-aligned) segments."""
        dx, dy = bx - ax, by - ay
        for (x0, y0, x1, y1) in segs:
            if y0 == y1:            # horizontal
                if dy == 0:
                    continue
                t = (y0 - ay) / dy
                if 0.0 < t < 1.0:
                    x = ax + dx * t
                    if x0 <= x <= x1:
                        return False
            else:
                if dx == 0:
                    continue
                t = (x0 - ax) / dx
                if 0.0 < t < 1.0:
                    y = ay + dy * t
                    if y0 <= y <= y1:
                        return False
        return True

    def can_see(self, ax, ay, bx, by, radius, closed=()):
        """Line of sight from a viewer's feet (ax, ay) to a point near someone's feet (bx, by) within radius."""
        if (bx - ax) ** 2 + (by - ay) ** 2 > radius * radius:
            return False
        ey = ay - 6
        segs = self.facing_segments(ax, ey, radius, closed)
        return self.clear_line(segs, ax, ey, bx, by - 12)


_office = None


def office():
    """The shared Office (built on first use)."""
    global _office
    if _office is None:
        _office = Office()
    return _office
