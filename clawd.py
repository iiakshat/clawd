"""clawd.py - Clawd, a tiny pixel Claude that lives on your desktop.

Run:    pythonw clawd.py          (no console)   or   python clawd.py      (or the built Clawd.exe)
Menu:   right-click Clawd (play) or the tray icon (settings, hide/show, quit - tray.py)
Festivals: festival.py dresses everyone and decorates the bottom of the screen on festival days (FestScene).
Clicks: 1 = tap, 2 = listen for a voice command (see voice.py), 3 = open your quick link, 4+ = tickle
Keys:   Ctrl+Alt+1..9 open quick links 1..9 (right-click > Open > Edit links...)
Needs:  sensors.py, voice.py, sounds.py, toys.py, linkedit.py, hotkeys.py next to this file. Standard library
        only (Pillow optional: om glyph + the 3rd-throw screen prank).
Hook:   clawd.py --cc-hook (or Clawd.exe --cc-hook) is the Claude Code hook (see cc_hook.py).

Things to try: drag & throw it (3x!), rub the cursor over it, open VS Code, play music,
leave the PC idle for 90 s.
"""
import ctypes
import datetime
import json
import math
import os
import random
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
import winreg
import tkinter as tk
from collections import deque
from ctypes import wintypes as W

import linkedit
import sensors
import toys
import voice

try:
    import sounds
except Exception:   # sounds are optional
    sounds = None

from version import VERSION                     # bump it in version.py for every release
FROZEN = bool(getattr(sys, "frozen", False))   # running as the built Clawd.exe

from datadir import APP_DIR                    # %APPDATA%\Clawd, or ClawdData next to the app (portable)
SETTINGS = os.path.join(APP_DIR, "settings.json")
LOG = os.path.join(APP_DIR, "clawd.log")
DEBUG = bool(os.environ.get("CLAWD_DEBUG"))

# ---------------------------------------------------------------- look & feel

import festival
import outfit
import popmenu
import sprite
from sprite import ANGRY_ORANGE, COLS, CX, FOOT, KEY, ORANGE, PALETTES, ROWS, STAND_LEGS, build_sprite, pose
PAPER, INK = "#fffaf3", "#2b2420"
NOTE_COLORS = ("#6c8ef0", "#e06ca0", "#4fb487", "#e9a83c")

GRAVITY = 2600.0           # px/s^2
WALK = 75.0                # px/s
CHUTE_MIN = 260            # px of drop below him before a let-go opens a parachute / balloons
CHUTE_OPEN = 0.25          # s of free fall before it opens
CHUTE_FALL = 105.0         # px/s: drifting down under it
CHUTE_SWAY = 45.0          # px/s side to side
CODE_APPS = {"code.exe", "code - insiders.exe", "cursor.exe", "windsurf.exe", "vscodium.exe"}
CALM = {"idle", "walk", "sit", "think", "say", "stretch", "look_time", "chase", "wave", "butterfly", "land"}
# acts that keep going when a hop lands (anything else is reset to idle on landing)
KEEP_ON_LAND = {"celebrate", "butterfly", "dance", "wake", "chase", "toy", "zoomies", "panic"}

GLYPHS = {
    "note1": ["..#..", "..##.", "..#.#", "..#..", "###..", "###.."],
    "note2": ["..#####", "..#...#", "..#...#", "###.###", "###.###"],
    "z": ["###", "..#", ".#.", "###"],
    "Z": ["#####", "...#.", "..#..", ".#...", "#####"],
    "heart": [".#.#.", "#####", "#####", ".###.", "..#.."],
    "vein": [".#.#.", "##.##", ".....", "##.##", ".#.#."],
    "bang": ["#", "#", "#", ".", "#"],
    "spark": ["..#..", "..#..", "##.##", "..#..", "..#.."],
    "star": ["..#..", "#####", ".###.", ".#.#."],
    "puff": [".##.", "####", ".##."],
    "smoke": [".##..", "####.", "#####", ".####", "..##."],
    "dot": ["#"],
    "sound": ["#..", ".#.", "..#", "..#", ".#.", "#.."],
    "sound_l": ["..#", ".#.", "#..", "#..", ".#.", "..#"],
    "bulb": [".###.", "#####", "#####", ".###.", ".###.", "..#.."],
    "flame": ["..#..", ".##..", ".###.", "#####", "##.##", ".###."],
    "cloud": ["..###...", ".#####.#", "########", ".######."],
    "drop": ["#", "#"],
    "bfly0": ["#...#", "##.##", "#####", "##.##"],
    "bfly1": ["..#..", ".###.", ".###.", "..#.."],
    "om": [  # replaced by a font-rendered glyph when Pillow + Nirmala UI are available
        ".........##...", ".......#.##.#.", ".......##..#..", "........####..", "....###.......",
        ".......#......", ".......#......", "......##...##.", "#...###..##..#", ".#....####...#",
        ".#.....#.....#", ".##....#....##", "..##...#...##.", "...####.......",
    ],
}


def _canopy():
    """Parachute canopy rows: o = outline, a / b = alternating panels, last row = the hem the cords hang from."""
    hws = (4, 7, 9, 10, 11, 11)
    w = 2 * hws[-1]
    rows = []
    for r, hw in enumerate(hws):
        prev = hws[r - 1] if r else 0
        row = ["."] * w
        for dx in range(-hw, hw):
            edge = r == 0 or not -prev <= dx < prev or dx in (-hw, hw - 1)
            row[dx + w // 2] = "o" if edge else "ab"[(dx + w) // 4 % 2]
        rows.append("".join(row))
    rows.append("".join("." if i in (3, 10, 11, 18) else "o" for i in range(w)))   # scalloped between cords
    return rows


CANOPY = _canopy()
CANOPY_CORDS = (0, 7, 14, 21)          # hem columns the cords hang from (left two to the left hand)
CHUTE_COLORS = (("#e8483b", PAPER), ("#4a8ef0", PAPER), ("#4fb487", "#f2c14e"), ("#f28fb8", PAPER))
BALLOON = [".####.", "#s####", "#s####", "####d#", ".#ddd.", "..dd.."]   # # body, d shade, s shine
BALLOON_SPOTS = ((-8, -15), (-3, -18), (2, -16), (6, -13))   # (left column - CX, top row - body top)
CORD = "#6b625c"

QUIPS = ["hmm...", "*beep boop*", "what are we building today?", "drink some water!", "you're doing great.",
         "is it Friday yet?", "tabs or spaces? ...don't answer.", "ship it!", "remember to commit!",
         "*hums quietly*", "I could use a snack. of tokens.", "have you tried turning it off and on?",
         "one more feature...", "I believe in you!", "it works on my machine.", "*wiggles*", "nice cursor."]
VERBS = ["Pondering", "Noodling", "Clauding", "Percolating", "Ruminating", "Cogitating", "Musing", "Brewing",
         "Mulling", "Synthesizing", "Simmering", "Vibing", "Contemplating", "Scheming", "Booping"]
SPIN = "·✢✳✶✻✽✻✶✳✢"
IDEAS = ["idea! a bug that fixes itself.", "what if... we refactor everything?", "maybe it's DNS.",
         "it's always DNS.", "naps are just offline training.", "the answer is 42. probably.",
         "I should learn Rust.", "eureka! ...forgot it.", "add more tests. trust me.",
         "what if the real bug was the friends we made?"]
TAP_LINES = ["hi!", "hehe", "boop!", "yes?", "that's me!", ":D", "hello there!"]
ANGRY_LINES = ["HEY!", "rude!!", "I'm not a frisbee!", "do NOT do that again.", "ow ow ow!",
               "I'll remember this.", "unbelievable."]
SULK_LINES = ["hmph.", "...", "not talking to you.", "*grumble*"]
DRAG_LINES = ["whoa!", "where are we going?", "put me down!", "I can fly!", "wheee!"]
FLY_LINES = ["wheeeee!", "aaaaaa!", "whoaaa!"]
CHUTE_LINES = {"parachute": ["geronimooo~", "parachute time!", "I came prepared."],
               "balloons": ["up, up and... down!", "balloon ride!", "I'm floating~"]}
SOFT_LAND = ["touchdown!", "nailed the landing.", "smooth.", "again! again!"]
WAKE_LINES = ["huh?! I'm up! I'm up!", "five more minutes...", "!!", "was I snoring?", "wha- who's there?"]
CODE_OPEN = ["ooh, VS Code! let's build!", "code time!!", "let's ship something!", "I'll pair with you!"]
CODE_FOCUS = ["back to code!", "*cracks knuckles*", "let's gooo", "focus mode."]
MUSIC_LINES = ["♪ la la la ♪", "this one slaps!", "*vibing*", "turn it up!", "dance break!"]
NAMASTE = ["namaste. welcome back!", "inner peace: achieved.", "oh! you're back."]
JOKES = ["why do programmers prefer dark mode? light attracts bugs.", "I'd tell you a UDP joke, but you might not get it.",
         "there are 10 kinds of people: those who get binary and those who don't.",
         "a SQL query walks into a bar, sees two tables: 'can I join you?'", "it's not a bug, it's a feature."]
HUH = ["didn't catch that...", "hm? say again?", "my ears are tiny, try again!"]
TOY_HELLO = {"ball": "ooh! a ball! throw it!", "duck": "a rubber duck! *squeak squeak*",
             "frisbee": "frisbee!! throw it far!", "cookie": "a COOKIE?! gimme!", "donut": "a DONUT?! for me?!",
             "pizza": "pizza!! my favourite!", "coffee": "coffee?! ...just one sip.",
             "balloon": "a balloon!! I'm gonna pop it!"}
YUM = {"cookie": "yum!! thank you <3", "donut": "donut mind if I do. <3", "pizza": "best. slice. ever.",
       "coffee": "...whoa."}
CRUMB = {"cookie": "#b07a3c", "donut": "#f28fb8", "pizza": "#ffcc4d", "coffee": "#6b3f22"}
ZOOM_LINES = ["CAFFEINE!!!", "I CAN SEE SOUNDS", "zoom zoom zoom", "WHO NEEDS SLEEP", "so. much. energy.",
              "let's refactor EVERYTHING"]

# sound played when an act starts
ENTER_SFX = {"hop": "bwip", "wake": "squeak", "angry": "grumble", "rage": "rage", "dizzy": "boing",
             "celebrate": "tada", "love": "love", "laugh": "giggle", "meditate": "om", "sleep": "yawn",
             "sneeze": "achoo", "trip": "thud", "eat": "nom", "worried": "err", "bye": "bye", "jumpdown": "whee",
             "butterfly": "chirp", "smug": "chirp", "wave": "boop", "think": "think", "stretch": "yawn",
             "land": "pop"}
SOLO_LINES = {
    "clawdia": ["hi cutie!", "where's my Clawd?", "*twirls*", "I wrote you a poem. it's in markdown.", "✿"],
    "codex": ["> npm install everything", "rm -rf doubts/", "compiling sarcasm...", "I don't sleep. I idle.",
              "git push --force. always.", "tabs. obviously.", "> _"],
}

# acts that only ever happen because the user did something (their sounds count as "interaction")
USER_ACTS = {"rage", "laptop", "smug", "angry", "sulk", "dizzy", "listen", "love", "laugh"}

# ---------------------------------------------------------------- win32 bits

_u32 = ctypes.WinDLL("user32")
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_GetAncestor = _u32.GetAncestor
_GetAncestor.restype, _GetAncestor.argtypes = W.HWND, (W.HWND, W.UINT)
_GetWindowLong = _u32.GetWindowLongW
_GetWindowLong.restype, _GetWindowLong.argtypes = W.LONG, (W.HWND, ctypes.c_int)
_SetWindowLong = _u32.SetWindowLongW
_SetWindowLong.restype, _SetWindowLong.argtypes = W.LONG, (W.HWND, ctypes.c_int, W.LONG)
_SetWindowPos = _u32.SetWindowPos
_SetWindowPos.restype = W.BOOL
_SetWindowPos.argtypes = (W.HWND, W.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.UINT)
_GetAsyncKeyState = _u32.GetAsyncKeyState
_GetAsyncKeyState.restype, _GetAsyncKeyState.argtypes = ctypes.c_short, (ctypes.c_int,)
_GetSystemMetrics = _u32.GetSystemMetrics
_GetSystemMetrics.restype, _GetSystemMetrics.argtypes = ctypes.c_int, (ctypes.c_int,)
_CreateMutex = _k32.CreateMutexW
_CreateMutex.restype, _CreateMutex.argtypes = W.HANDLE, (ctypes.c_void_p, W.BOOL, W.LPCWSTR)
HWND_TOPMOST = W.HWND(-1)
HWND_NOTOPMOST = W.HWND(-2)


def log(msg):
    try:
        os.makedirs(APP_DIR, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except Exception:
        pass


def load_settings():
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_settings(cfg):
    try:
        os.makedirs(APP_DIR, exist_ok=True)
        with open(SETTINGS, "w", encoding="utf-8") as f:
            json.dump(cfg, f)
    except Exception:
        pass


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def startup_command():
    if FROZEN:
        return f'"{sys.executable}"'
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return f'"{pyw if os.path.exists(pyw) else sys.executable}" "{os.path.abspath(__file__)}"'


def get_startup():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, "Clawd")
            return True
    except OSError:
        return False


def set_startup(on):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, "Clawd", 0, winreg.REG_SZ, startup_command())
            else:
                winreg.DeleteValue(k, "Clawd")
    except OSError as e:
        log(f"startup toggle failed: {e}")


def font_glyph(ch, px):
    """Render one character without anti-aliasing into '#'/'.' rows, or None."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception:
        return None
    fonts = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    for name in ("Nirmala.ttc", "NirmalaUI.ttf", "Nirmala.ttf", "mangal.ttf"):
        try:
            font = ImageFont.truetype(os.path.join(fonts, name), px)
        except Exception:
            continue
        img = Image.new("1", (px * 3, px * 3), 0)
        draw = ImageDraw.Draw(img)
        draw.fontmode = "1"
        draw.text((px // 2, px // 2), ch, fill=1, font=font)
        box = img.getbbox()
        if box:
            img = img.crop(box)
            return ["".join("#" if img.getpixel((x, y)) else "." for x in range(img.width))
                    for y in range(img.height)]
    return None


def tail_jsonl(path, offset):
    """New complete JSON lines appended to path since offset -> ([dict events], new offset). Never raises."""
    try:
        if not os.path.exists(path):
            return [], offset
        size = os.path.getsize(path)
        if size < offset:                      # the writer truncated it
            offset = 0
        if size == offset:
            return [], offset
        with open(path, "rb") as f:
            f.seek(offset)
            chunk = f.read()
        end = chunk.rfind(b"\n")
        if end < 0:                             # half a line: still being written
            return [], offset
        out = []
        for raw in chunk[:end].splitlines():
            line = raw.decode("utf-8", "replace").strip().lstrip("\ufeff")
            try:
                ev = json.loads(line) if line else None
            except ValueError:                  # a torn / garbled line: skip it
                continue
            if isinstance(ev, dict):
                out.append(ev)
        return out, offset + end + 1
    except Exception:
        log("tail: " + traceback.format_exc())
        return [], offset


def clock():
    t = time.localtime()
    return f"{(t.tm_hour % 12) or 12}:{t.tm_min:02d}"


def greeting():
    h = time.localtime().tm_hour
    if 5 <= h < 12:
        return "good morning!"
    if 12 <= h < 17:
        return "good afternoon!"
    if 17 <= h < 22:
        return "good evening!"
    return "up late, huh?"


# ---------------------------------------------------------------- the pet

class Clawd:
    """One pet. Shared things (settings, sounds, audio meter, voice, other pets) live on self.world."""

    def __init__(self, world, kind="clawd"):
        self.world, self.kind = world, kind
        self.outfit = world.outfit_for(kind)       # wardrobe (outfit.py) + festival pieces (festival.py)
        self.pal = sprite.palette(kind, self.outfit)
        self.name = self.pal["name"]
        self.main = kind == "clawd" and not any(p.main for p in world.pets)
        self.dead = False
        w = world
        self.root, self.cfg, self.S = w.root, w.cfg, w.size_var.get()
        self.talk_var, self.size_var, self.startup_var = w.talk_var, w.size_var, w.startup_var
        self.prank_var, self.sound_var = w.prank_var, w.sound_var
        self.sfx, self.audio, self.imgs = w.sfx, w.audio, w.imgs
        win = self.win = tk.Toplevel(self.root)
        win.title(self.name)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=KEY)
        win.attributes("-transparentcolor", KEY)
        self.canvas = tk.Canvas(win, bg=KEY, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.font = ("Segoe UI", 9, "bold")
        self.last_touch = -99.0
        self.mic = None
        self.glitch = None
        self.scene = None
        self.knocked = self.offscreen = False
        self.carrier = None
        self.hp = None              # 0..100 during a fight
        self.flight = {}            # the current throw (basketball scoring)
        self.back_lines = None      # what to say when coming back after vanishing
        self.hide = None            # hide-and-seek spot while hiding
        self.after_land = None      # (act, dur) to start on the next landing
        self.chute = None           # parachute / balloons while floating down after a let-go up high

        # body & physics
        self.vscreen = sensors.virtual_screen()
        wa = sensors.work_area(*sensors.cursor_pos())
        self.x = random.uniform(wa[0] + 150, max(wa[0] + 151, wa[2] - 150))
        self.y = wa[1] + 60.0
        self.vx = self.vy = 0.0
        self.mode = "air"                 # ground | air | drag
        self.surface = None               # None = floor, else dict for a window top edge
        self.plats = []
        self.ignore = (None, 0.0)
        self.thrown = self.thrown_hard = self.bonked = self.shaken = self.hopping = False
        self.bounces = 0
        self.throws = []
        self.walk_phase = 0.0
        self.face = random.choice((-1, 1))

        # behaviour
        self.act, self.at, self.adur, self.ad = "idle", 0.0, None, {}
        self.bubble = None
        self.caption = None         # (what the mic heard, show until)
        self.parts = []
        self.bfly = None
        self.events = []
        self.greeted = False
        self.timers = {}
        self.now = self.last = time.perf_counter()
        self.next_blink = self.now + 2
        self.last_wave = 0.0
        self.cur = sensors.cursor_pos()
        self.anchor = (CX * self.S, (FOOT - 11) * self.S, (CX - 6) * self.S, (CX + 6) * self.S)
        self.hit = (CX - 8, CX + 7, FOOT - 11, FOOT)

        # input
        self.press = None
        self.hand_held = False      # being carried by your webcam hand (pinch)
        self.pending_tap = None
        self.clicks = 0
        self.taps = []
        self.samples = deque()
        self.rev, self.drag_sign = [], 0
        self.pet_lx, self.pet_dir, self.pet_changes = None, 0, []

        # sensors
        self.idle_s = 0.0
        self.active_secs = 0
        self.prev_procs = None
        self.prev_fg = ""
        self.last_code_cheer = -999.0
        self.batt_prev = None
        self.last_batt = -9999.0
        self.last_late = -9999.0

        self.pos = None
        self.resize()
        win.update_idletasks()
        self.hwnd = _GetAncestor(self.canvas.winfo_id(), 2) or self.canvas.winfo_id()
        # tool window (no Alt+Tab entry) that never steals focus from your apps
        ex = _GetWindowLong(self.hwnd, -20)
        _SetWindowLong(self.hwnd, -20, ex | 0x80 | 0x08000000)

        c = self.canvas
        c.bind("<ButtonPress-1>", self.on_press)
        c.bind("<ButtonRelease-1>", self.on_release)
        c.bind("<Button-3>", self.show_menu)

        self.say(random.choice(self.pal["hello"]))
        self.root.after(20, self.loop)

    @property
    def voice(self):
        return self.world.voice

    @voice.setter
    def voice(self, v):
        self.world.voice = v

    def others(self):
        return [p for p in self.world.pets if p is not self and not p.dead]

    def head(self):
        """Screen position of the head (superpowers aim here)."""
        return (self.x, self.y - 9 * self.S)

    def act_duo(self, dt):
        if not self.scene:
            self.start("idle", 1.5)
            return pose()
        return self.scene.pose_for(self, dt)

    def exit_duo(self):
        sc, self.scene = self.scene, None
        if sc and not sc.done:
            sc.abort()

    # ------------------------------------------------------------ helpers

    def due(self, name, period):
        if self.now >= self.timers.get(name, 0.0):
            self.timers[name] = self.now + period
            return True
        return False

    def every(self, key, period):
        """True once per `period` seconds of the current act."""
        if self.at >= self.ad.get(key, -1.0):
            self.ad[key] = self.at + period
            return True
        return False

    def touch(self):
        """The user just interacted - sounds in 'interact' mode may play for a few seconds."""
        self.last_touch = self.now

    def user_driven(self):
        return (self.now - self.last_touch < 5 or self.act in USER_ACTS or self.mode == "drag" or self.thrown
                or bool(self.glitch and not self.glitch.done) or bool(self.scene and self.scene.forced))

    def snd(self, name, loop=False):
        mode = self.sound_var.get()
        if not self.sfx or mode == "off" or (mode == "interact" and not self.user_driven()):
            return
        try:
            if loop:
                self.sfx.play(name, loop=True)
            else:
                self.sfx.play(name)
        except Exception:
            pass

    def stop_snd(self):
        try:
            if self.sfx and hasattr(self.sfx, "stop"):
                self.sfx.stop()
        except Exception:
            pass

    def say(self, text, dur=None, kind="speech"):
        if dur is None:
            dur = 1.8 + len(text) * 0.06
        self.bubble = {"text": text, "kind": kind, "t0": self.now, "until": self.now + dur}
        mode = self.sound_var.get()
        if (kind == "speech" and self.world.tts_var.get() and mode != "off" and self.act != "listen"
                and not self.world.hidden and (mode == "always" or self.user_driven())):
            self.world.speak(text, self.kind)

    def fa(self, h, other=0):
        """Arm `h` on the side Clawd faces."""
        return {"ra": h, "la": other} if self.face > 0 else {"la": h, "ra": other}

    def blink(self, base="open"):
        if self.now >= self.next_blink:
            if self.now < self.next_blink + 0.12:
                return "closed"
            self.next_blink = self.now + random.uniform(2.0, 5.5)
        return base

    def cursor_look(self):
        S = self.S
        dx = self.cur[0] - self.x
        dy = self.cur[1] - (self.y - 7 * S)
        lx = 0 if abs(dx) < 4 * S else (1 if dx > 0 else -1)
        ly = -1 if dy < -12 * S else (1 if dy > 12 * S else 0)
        return (lx, ly)

    def face_cursor(self, away=False):
        f = 1 if self.cur[0] >= self.x else -1
        self.face = -f if away else f

    def walk_legs(self):
        return "walkA" if int(self.walk_phase / (1.8 * self.S)) % 2 else "walkB"

    def wx(self):
        return int(round(self.x - self.W / 2))

    def wy(self):
        return int(round(self.y - FOOT * self.S))

    def resize(self):
        S = self.S
        self.W, self.H = COLS * S, ROWS * S
        self.canvas.config(width=self.W, height=self.H)
        self.win.geometry(f"{self.W}x{self.H}+{self.wx()}+{self.wy()}")
        self.pos = (self.wx(), self.wy())
        self.imgs.clear()

    # ------------------------------------------------------------ acts

    def start(self, name, dur=None, **data):
        leave = getattr(self, "exit_" + self.act, None)
        if leave and name != self.act:
            leave()
        if self.bubble and self.bubble["kind"] == "thought":
            self.bubble = None
        self.parts = [q for q in self.parts if not q["sticky"]]   # stars/veins belong to the old act
        self.act, self.at, self.adur, self.ad = name, 0.0, dur, data
        if self.mode == "ground":
            self.vx = 0.0
        if name in ENTER_SFX:
            self.snd(ENTER_SFX[name])
        enter = getattr(self, "enter_" + name, None)
        if enter:
            enter()

    def force(self, name, dur=None, **data):
        if self.mode == "ground":
            self.start(name, dur, **data)

    def finish_act(self):
        a, nxt = self.act, self.ad.get("then")
        if a == "bye":
            return self.quit()
        if a == "sleep":
            self.start("stretch", 2.8)
            return self.say("*yawn*... good nap.")
        if a == "meditate":
            return self.start("say", 3, text="namaste.", eyes="happy")
        if a == "zoomies":                 # caffeine crash
            self.start("sleep", 12, quiet=True)
            return self.say("...crash. zzz", 2.5)
        if nxt:
            return self.start(nxt, {"angry": 3.6, "sulk": 7.0, "laptop": None, "focus": None}.get(nxt, 3.0))
        self.choose_next()

    def choose_next(self):
        w = self.world
        if self.main and w.focus_end:
            return self.start("focus")
        if self.main and w.cc_busy and self.now - w.cc_busy < 90:
            return self.start("cc_work")
        if self.audio.playing and self.now > w.speech_quiet_until:
            return self.start("dance")
        S, now = self.S, self.now
        near = abs(self.cur[0] - self.x) < 260 and abs(self.cur[1] - (self.y - 5 * S)) < 220
        hour = time.localtime().tm_hour
        climb = self.climb_target()
        opts = [("idle", 28), ("walk", 30), ("sit", 12), ("think", 7), ("hop", 3), ("stretch", 3),
                ("say", 6), ("look_time", 1.2), ("sneeze", 1), ("butterfly", 1.6), ("chase", 2.5),
                ("nap", 1 + (6 if hour >= 23 or hour < 5 else 0)), ("panic", 0.7), ("doom", 0.7),
                ("climb", 9 if climb else 0), ("jumpdown", 4 if self.surface else 0),
                ("wave", 4 if near and now - self.last_wave > 40 else 0)]
        total = sum(w for _, w in opts)
        pick = random.uniform(0, total)
        for name, w in opts:
            pick -= w
            if pick <= 0:
                break
        u = random.uniform
        if name == "nap":
            self.start("sleep", u(25, 60))
        elif name == "climb":
            self.start("climb", 4, target=climb)
        elif name == "wave":
            self.last_wave = now
            self.start("wave", 2.2)
        else:
            dur = {"idle": u(1.5, 4.5), "walk": u(2, 6), "sit": u(6, 14), "think": 5.5, "hop": 3,
                   "stretch": 2.8, "say": 3.5, "look_time": 3, "sneeze": 1.5, "butterfly": 10,
                   "chase": 6, "jumpdown": 3, "panic": 4.5, "doom": 5.5}[name]
            self.start(name, dur)

    # each act_* returns this frame's pose; enter_*/exit_* run on transitions

    def act_idle(self, dt):
        if self.every("lk", random.uniform(1.5, 3.5)):
            self.ad["look"] = random.choice([None, None, (-1, 0), (1, 0), (0, -1)])
        return pose(eyes=self.blink(), look=self.ad.get("look"), **self.ad.get("arms", {}))

    def act_land(self, dt):
        return pose(squash=1, bob=1, eyes="closed")

    def enter_walk(self):
        lo, hi = self.bounds()
        if self.x - lo < 60:
            self.face = 1
        elif hi - self.x < 60:
            self.face = -1
        else:
            self.face = random.choice((-1, 1))

    def act_walk(self, dt):
        self.vx = self.face * WALK
        if self.mode == "ground" and random.random() < dt * 0.012:
            self.start("trip", 1.5)
        return pose(legs=self.walk_legs(), look=(self.face, 0), eyes=self.blink())

    def act_sit(self, dt):
        if self.every("kick", random.uniform(0.35, 0.9)):
            self.ad["k"] = not self.ad.get("k")
        if not self.ad.get("q") and self.at > 3 and random.random() < dt * 0.15:
            self.ad["q"] = True
            self.say(random.choice(QUIPS))
        return pose(legs="dangle1" if self.ad.get("k") else "dangle0", eyes=self.blink())

    def enter_chess_watch(self):
        if self.ad.get("text"):
            self.say(self.ad["text"], 3)

    def act_chess_watch(self, dt):
        """Sitting cross-legged, watching the chess game in the games window (game_events.jsonl)."""
        news = self.ad.get("news")
        if news and self.at - self.ad.get("news_t", -9) < 2.5:
            text, eyes = f"♟ {news}", "wide"
        else:
            text, eyes = f"{SPIN[int(self.at * 6) % len(SPIN)]} watching your chess game...", self.blink()
        if self.at > 3.2:
            self.bubble = {"text": text, "kind": "thought", "t0": self.now, "until": self.now + 0.3}
        side = 1 if int(self.at / 2.7) % 2 else -1
        return pose(legs="cross", la=-2, ra=-2, eyes=eyes, look=(side, 0), bob=int(self.at * 1.5) % 2)

    def act_think(self, dt):
        verb = self.ad.setdefault("verb", random.choice(VERBS))
        if self.at < self.adur - 1.7:
            spin = SPIN[int(self.at * 8) % len(SPIN)]
            self.bubble = {"text": f"{spin} {verb}...", "kind": "thought", "t0": self.now, "until": self.now + 0.3}
            side = self.face if int(self.at / 1.2) % 2 else -self.face
            return pose(look=(side, -1), **self.fa(3))
        if not self.ad.get("idea"):
            self.ad["idea"] = True
            hx, hy = self.anchor[0], self.anchor[1]
            self.spawn("bulb", "#ffd24d", hx, hy - 4 * self.S, vy=-8, life=1.6)
            self.snd("ok")
            self.say(random.choice(IDEAS), 3.5)
        return pose(eyes="wide", mouth="o", **self.fa(5))

    def enter_hop(self):
        self.jump(-random.uniform(480, 650))

    def act_hop(self, dt):
        return pose(eyes="happy", la=3, ra=3)

    def act_climb(self, dt):
        if not self.ad.get("jumped"):
            if self.at < 0.3:
                return pose(bob=1, eyes="open", look=(self.face, -1))
            self.ad["jumped"] = True
            if not self.jump_to(self.ad.get("target")):
                self.start("idle", 2)
        return pose(la=5, ra=5, eyes="wide", look=(self.face, -1))

    def enter_jumpdown(self):
        self.jump(-380, self.face * 200)
        if random.random() < 0.4:
            self.say(random.choice(["geronimo!", "hup!", "wheee"]))

    def act_jumpdown(self, dt):
        return pose(la="out", ra="out", eyes="wide", mouth="o")

    def act_stretch(self, dt):
        if self.at < 1.9:
            return pose(la=5, ra=5, squash=-1, bob=-1, eyes="closed", mouth="o" if self.at > 0.7 else None)
        return pose(eyes="happy")

    def enter_say(self):
        own = SOLO_LINES.get(self.kind)
        self.say(self.ad.get("text") or random.choice(own if own and random.random() < 0.7 else QUIPS))

    def act_say(self, dt):
        return pose(eyes=self.blink(self.ad.get("eyes", "open")))

    def enter_look_time(self):
        self.say(f"it's {clock()}.")

    def act_look_time(self, dt):
        return pose(look=(0, -1), **self.fa(2))

    def act_sneeze(self, dt):
        if self.at < 0.7:
            return pose(eyes="closed", squash=-1, bob=-1, mouth="o", la=2, ra=2)
        if not self.ad.get("done"):
            self.ad["done"] = True
            self.say("achoo!", 1.5)
            self.spawn("puff", "#e6e1dc", self.anchor[0] + self.face * 7 * self.S, self.anchor[1] + 5 * self.S,
                       vx=self.face * 90, vy=-10, life=0.5, blink=False)
        return pose(eyes="closed", squash=1, shake=-self.face * self.S // 2 if self.at < 0.9 else 0)

    def enter_trip(self):
        self.say("oops!", 1.5)
        self.dust()

    def act_trip(self, dt):
        if self.at < 0.8:
            return pose(squash=1, bob=1, eyes="closed", la="out", ra="out")
        return pose(eyes="dizzy" if self.at < 1.1 else "open", look=(0, 0))

    def enter_wave(self):
        self.face_cursor()
        text = self.ad.get("text")
        if text or random.random() < 0.6:
            self.say(text or random.choice(["hi!", "hello!", "hey there!", "o/"]))

    def act_wave(self, dt):
        h = 5 if int(self.at / 0.22) % 2 else 3
        return pose(eyes="happy", **self.fa(h))

    def act_chase(self, dt):
        d = self.cur[0] - self.x
        if abs(d) < 45:
            self.last_wave = self.now
            self.start("wave", 2.2)
            return pose(eyes="happy")
        self.face = 1 if d > 0 else -1
        self.vx = self.face * WALK * 1.7
        return pose(legs=self.walk_legs(), look=(self.face, 0), **self.fa(2))

    def enter_butterfly(self):
        side = random.choice((-1, 1))
        self.bfly = {"x": self.x + side * 120, "y": self.y - 14 * self.S, "vx": -side * 30.0, "t": 0.0, "leave": False}
        self.say("ooh! a butterfly!")

    def exit_butterfly(self):
        if self.bfly and not self.bfly["leave"]:
            self.bfly.update(leave=True, t=0.0, vx=random.choice((-60, 60)))
            self.say("bye, butterfly!")

    def act_butterfly(self, dt):
        b = self.bfly
        if not b:
            return self.act_idle(dt)
        d = b["x"] - self.x
        look = (1 if d > 0 else -1, -1)
        if self.mode == "ground" and abs(d) < 70 and random.random() < dt * 0.8:
            self.jump(-random.uniform(450, 560), d * 1.5)
        if abs(d) > 25:
            self.face = 1 if d > 0 else -1
            self.vx = self.face * WALK * 1.3
            return pose(legs=self.walk_legs(), look=look, eyes="wide", **self.fa(3))
        self.vx = 0.0
        return pose(look=look, eyes="happy", la=5, ra=5)

    def enter_sleep(self):
        if not self.ad.get("deep") and not self.ad.get("quiet"):
            self.say("*yawn*... nap time.", 2.5)

    def act_sleep(self, dt):
        if self.at > 2 and self.every("snore", 3.5):
            self.snd("snore")
        if self.every("z", 1.4):
            self.spawn(random.choice(("z", "Z")), "#9db4e6", self.anchor[0] + 5 * self.S, self.anchor[1],
                       vx=14, vy=-24, life=2.6, sway=5)
        breathe = 1 if int(self.at / 1.6) % 2 else 0
        return pose(legs="tuck", eyes="closed", squash=breathe, la=-1, ra=-1,
                    blush=self.now < self.ad.get("smile", 0), mouth="smile" if self.now < self.ad.get("smile", 0) else None)

    def enter_meditate(self):
        self.say("ommm...", 2.5, kind="thought")

    def act_meditate(self, dt):
        if self.every("om", 1.7):
            self.spawn("om", "#f2c14e", self.anchor[0] + random.uniform(-5, 5) * self.S, self.anchor[1] - self.S,
                       vy=-20, life=3.4, sway=6, cs=max(1, round(self.S / 3)))
        if self.every("sp", 0.9) and random.random() < 0.5:
            self.sparkle()
        lift = -int(round(1 - math.cos(self.at * 1.2)))   # gentle levitation, 0..2 cells
        return pose(legs="cross", la=-2, ra=-2, eyes="closed", bob=lift)

    def enter_dance(self):
        if random.random() < 0.6:
            self.say(random.choice(MUSIC_LINES))

    def act_dance(self, dt):
        a, now = self.audio, self.now
        if not self.ad.get("manual") and not a.playing:
            if random.random() < 0.5:
                self.say("aww, the music stopped.")
            self.start("idle", 2)
            return pose()
        beat = a.pop_beat()
        if beat or now - self.ad.get("lb", 0) > 0.55:
            self.ad["lb"] = now
            self.ad["arm"] = not self.ad.get("arm")
            if now - self.ad.get("ln", 0) > 0.35 and random.random() < 0.75:
                self.ad["ln"] = now
                self.notes()
        if self.mode == "ground" and a.level > 0.5 and random.random() < dt * 0.1:
            self.jump(-430)
        up = self.ad.get("arm")
        dip = now - self.ad.get("lb", 0) < 0.12
        return pose(legs="stompL" if up else "stompR", la=5 if up else 0, ra=0 if up else 5, eyes="happy",
                    bob=1 if dip else 0, blush=a.level > 0.6,
                    mouth="o" if a.level > 0.45 and int(now * 4) % 2 else None)

    def act_celebrate(self, dt):
        if self.mode == "ground" and self.at >= self.ad.get("nh", 0.0) and self.at < self.adur - 0.6:
            self.ad["nh"] = self.at + 0.9
            self.jump(-600)
        if self.every("fx", 0.22):
            self.hearts() if random.random() < 0.5 else self.sparkle()
        return pose(la=5, ra=5, eyes="happy", blush=True, mouth="smile")

    def enter_angry(self):
        self.face_cursor()
        hx, hy, lx, rx = self.anchor
        self.spawn("vein", "#e8382d", rx - self.S, hy + self.S, vy=0, life=self.adur or 3.6, blink=False, pulse=True,
                   sticky=True)
        if len([t for t in self.throws if self.now - t < 120]) == 2:
            self.say("throw me ONE more time...", 3)
        else:
            self.say(random.choice(ANGRY_LINES))

    def act_angry(self, dt):
        if self.every("steam", 0.35):
            side = random.choice((-1, 1))
            hx, hy, lx, rx = self.anchor
            self.spawn("puff", "#d9d2cc", lx if side < 0 else rx, hy + self.S, vx=side * 25, vy=-50, life=0.7, blink=False)
        f = int(self.at / 0.18) % 2
        return pose(color=ANGRY_ORANGE, eyes="angry", legs="stompL" if f else "stompR", la=2 if f else 0,
                    ra=0 if f else 2, shake=(1 if f else -1) * max(1, self.S // 3), mouth="flat")

    def enter_sulk(self):
        self.face_cursor(away=True)
        if random.random() < 0.7:
            self.say(random.choice(SULK_LINES))

    def act_sulk(self, dt):
        return pose(la="cross", ra="cross", look=(self.face, 0), eyes=self.blink(), mouth="flat")

    def enter_dizzy(self):
        hx, hy = self.anchor[0], self.anchor[1]
        for k in range(3):
            self.spawn("star", "#ffd24d", hx, hy, life=self.adur or 2.4, blink=False, sticky=True,
                       orbit=[hx, hy - 2 * self.S, 7 * self.S, k * 2.094])
        self.say(random.choice(["@_@", "the room is spinning...", "whoaaa..."]))

    def act_dizzy(self, dt):
        return pose(eyes="dizzy", shake=int(round(math.sin(self.at * 9) * self.S * 0.6)), la="out", ra="out")

    def enter_rage(self):
        self.face_cursor()
        self.say("THAT'S IT.", 2.2)

    def act_rage(self, dt):
        if self.every("smoke", 0.06):
            hx, hy = self.anchor[0], self.anchor[1]
            self.spawn("smoke", random.choice(("#6d6762", "#8f8984", "#a39d97")),
                       hx + random.uniform(-6, 6) * self.S, hy - random.uniform(0, 2) * self.S,
                       vx=random.uniform(-45, 45), vy=random.uniform(-120, -70), life=0.9, sway=5, blink=False)
        f = int(self.at / 0.1) % 2
        return pose(color="#c9351f", eyes="angry", legs="stompL" if f else "stompR", la=3 if f else 1,
                    ra=1 if f else 3, shake=(1 if f else -1) * max(1, self.S // 2), mouth="open")

    def enter_laptop(self):
        self.glitch = None

    def act_laptop(self, dt):
        at = self.at
        if at < 0.7:   # pull it out of the "pocket"
            return pose(color=ANGRY_ORANGE, eyes="angry", la=None, ra=None, laptop=int((0.7 - at) / 0.7 * 4))
        if not self.ad.get("typing"):
            self.ad["typing"] = True
            self.snd("typing", loop=True)
        if self.every("gr", 0.12):
            self.say("".join(random.choice("#@$%&*!?") for _ in range(random.randint(5, 9))), 0.3)
        if self.every("key", 0.09):
            self.spawn("dot", "#f3efe9",
                       self.anchor[0] + random.uniform(-4, 4) * self.S, (FOOT - 5) * self.S,
                       vx=random.uniform(-30, 30), vy=-60, life=0.35, blink=False, cs=2)
        if at > 1.4 and self.glitch is None:
            self.glitch = Glitch(self) if self.cfg.get("prank", True) else False
        g = self.glitch
        if g and g.done:
            if g.revived:
                self.start("love", 2.5, silent=True)
                self.say("ok ok... apology accepted.")
            else:
                self.start("smug", 3.5)
        elif g is False and at > 4.5:
            self.start("smug", 3.5)
        return pose(color=ANGRY_ORANGE, eyes="angry", la=None, ra=None, laptop=0, typing=int(at / 0.07) % 2)

    def exit_laptop(self):
        self.stop_snd()
        if self.glitch and not self.glitch.done:
            self.glitch.revive()   # interrupted (e.g. picked up) - give the screen back
        self.glitch = None

    def enter_smug(self):
        self.say(random.choice(["...that'll teach you.", "don't. throw. me.", "we're even now.",
                                "hmph. system restored."]), 3)

    def act_smug(self, dt):
        return pose(la="cross", ra="cross", eyes="happy", mouth="smile")

    def enter_wake(self):
        self.jump(-480)
        self.spawn("bang", "#e8382d", self.anchor[0] + 5 * self.S, self.anchor[1] - 2 * self.S, vy=-10, life=1.0, blink=False)
        self.say(random.choice(WAKE_LINES))

    def act_wake(self, dt):
        return pose(eyes="wide", la=5, ra=5, mouth="o")

    def enter_laugh(self):
        self.say(random.choice(["hehe! that tickles!", "haha stop!", "hihihi!"]))

    def act_laugh(self, dt):
        f = int(self.at / 0.08) % 2
        return pose(eyes="happy", mouth="open" if f else "smile", la=2, ra=2, shake=1 if f else -1, blush=True)

    def enter_love(self):
        if not self.ad.get("silent"):
            self.say(random.choice(["purrr~", "aww <3", "hehe, more!", "*happy noises*"]))

    def act_love(self, dt):
        if self.every("h", 0.3):
            self.hearts()
        return pose(eyes="happy", blush=True, la=2, ra=2, mouth="smile",
                    shake=int(round(math.sin(self.at * 6) * 1.5)))

    def enter_worried(self):
        self.say(f"battery at {self.ad.get('pct', '?')}%... feed me!", 3)

    def act_worried(self, dt):
        return pose(eyes="worried", mouth="o", la=2, ra=2)

    def enter_eat(self):
        self.say("nom nom nom!")

    def act_eat(self, dt):
        if self.every("sp", 0.3):
            self.sparkle()
        return pose(eyes="happy", mouth="open" if int(self.at / 0.2) % 2 else None, la=2, ra=2)

    def enter_bye(self):
        self.face_cursor()
        self.say("bye bye!")

    def act_bye(self, dt):
        return pose(eyes="happy", **self.fa(5 if int(self.at / 0.22) % 2 else 3))

    def act_held(self, dt):
        return pose()

    # ------------------------------------------------------------ Claude Code buddy (hook events)

    CC_VERBS = {"Edit": "editing files", "Write": "writing files", "MultiEdit": "editing files",
                "NotebookEdit": "editing a notebook", "Read": "reading code", "Bash": "running commands",
                "PowerShell": "running commands", "Grep": "searching", "Glob": "searching", "WebFetch": "browsing",
                "WebSearch": "searching the web", "Agent": "spawning helpers", "Task": "spawning helpers",
                "TodoWrite": "making a plan", "Skill": "using a skill"}

    def cc_event(self, ev):
        """React to one Claude Code hook event (main pet only)."""
        w, now, name = self.world, self.now, ev.get("event")
        free = self.mode == "ground" and (self.act in CALM or self.act in ("meditate", "sleep", "dance"))
        if name in ("UserPromptSubmit", "PreToolUse"):
            if not w.cc_busy:
                w.cc_started = now
            w.cc_busy = now
            w.cc_tool = "thinking" if name == "UserPromptSubmit" else self.CC_VERBS.get(ev.get("tool", ""), "working")
            if free and self.act != "cc_work":
                self.start("cc_work")
        elif name == "Stop":
            busy_for = now - w.cc_started if w.cc_busy else 0.0
            w.cc_busy = None
            if self.act == "cc_work":
                self.touch()
                if busy_for > 4:
                    self.start("celebrate", 2.2)
                    self.say(random.choice(["done! ✓", "Claude finished! go check ✨", "task complete!", "shipped it!"]))
                else:
                    self.start("idle", 2)
        elif name == "Notification":
            text = f"{ev.get('kind', '')} {ev.get('msg', '')}".lower()
            if self.mode == "ground" and self.act not in ("duo", "held", "listen", "rage", "laptop", "hiding", "toy",
                                                          "hns_count"):
                self.touch()
                self.start("cc_call", 6, perm="permission" in text)
        elif name == "SessionStart":
            if free:
                self.start("wave", 2.4, text=random.choice(["new Claude session! let's go", "ooh, Claude Code!"]))
        elif name == "SessionEnd":
            w.cc_busy = None

    def game_event(self, ev):
        """React to the LAN games window (games/chess/coach.py writes game_events.jsonl): wins, losses, openings."""
        kind, text = ev.get("ev"), str(ev.get("text", ""))[:90]
        if self.act == "chess_watch" and kind in ("check", "capture"):
            self.ad["news"], self.ad["news_t"] = text, self.at      # live news in his thought bubble
            return
        if self.act == "chess_watch" and kind == "stop":
            return self.start("idle", 2)
        if self.mode != "ground" or self.act in ("duo", "held", "listen", "rage", "laptop", "hiding", "toy",
                                                  "hns_count", "sling"):
            return
        self.touch()
        if kind == "win":
            self.start("celebrate", 3.0)
            self.say(text or "you won!! 🎉", 4)
        elif kind == "loss":
            self.start("say", 3.5, text=text or "next time! 💪", eyes="worried")
        elif kind == "start":
            self.start("chess_watch", 900.0, text=text)     # sits down to watch until the result comes in
        elif kind in ("draw", "opening") and text:
            self.start("say", 3.0, text=text, eyes="happy")

    def act_cc_work(self, dt):
        w = self.world
        if not w.cc_busy or self.now - w.cc_busy > 90:      # no news for a while: assume it's done
            w.cc_busy = None
            self.start("idle", 2)
            return pose()
        spin = SPIN[int(self.at * 8) % len(SPIN)]
        self.bubble = {"text": f"{spin} Clauding... ({w.cc_tool})", "kind": "thought", "t0": self.now,
                       "until": self.now + 0.3}
        if self.at < 0.7:
            return pose(la=None, ra=None, laptop=int((0.7 - self.at) / 0.7 * 4), look=(0, 1))
        return pose(la=None, ra=None, laptop=0, typing=int(self.at / 0.12) % 2, eyes=self.blink(), look=(0, 1))

    def enter_cc_call(self):
        self.snd("listen")
        self.spawn("bang", "#e8382d", self.anchor[0] + 5 * self.S, self.anchor[1] - 2 * self.S, vy=-10, life=1.2,
                   blink=False)
        if self.ad.get("perm"):
            self.say(random.choice(["Claude needs your permission!", "psst! Claude's asking you something!"]), 4)
        else:
            self.say(random.choice(["your turn! Claude's waiting", "Claude needs you!"]), 4)

    def act_cc_call(self, dt):
        d = self.cur[0] - self.x
        if abs(d) > 60 and self.at < 4:          # run over to the human...
            self.face = 1 if d > 0 else -1
            self.vx = self.face * WALK * 2.2
            return pose(legs=self.walk_legs(), eyes="wide", **self.fa(5))
        self.vx = 0.0                            # ...and wave
        self.face_cursor()
        return pose(eyes="wide", mouth="o", **self.fa(5 if int(self.at / 0.2) % 2 else 3))

    # ------------------------------------------------------------ focus buddy (pomodoro)

    DISTRACTIONS = ("youtube", "netflix", "instagram", "reddit", "facebook", "twitch", "tiktok", "prime video",
                    "hotstar", "twitter", " / x")

    def start_focus(self, minutes=25):
        w = self.world
        w.focus_end, w.break_end = self.now + minutes * 60, None
        self.touch()
        self.snd("ok")
        self.say(f"focus mode: {minutes} min. I'll work too. no YouTube!", 3.5)
        if self.mode == "ground":
            self.start("focus")

    def stop_focus(self, done=False):
        w = self.world
        was, w.focus_end = w.focus_end, None
        if done:
            self.touch()
            w.break_end = self.now + 300
            if self.mode == "ground" and self.act not in ("duo", "held", "hiding", "listen", "laptop", "rage",
                                                          "hns_count", "toy"):
                self.start("celebrate", 2.6)
            self.say("focus done!! take a 5 min break ✨", 4)
        elif was:
            self.touch()
            if self.act == "focus":
                self.start("idle", 2)
            self.say("focus stopped. you did good!")

    def act_focus(self, dt):
        w = self.world
        if not w.focus_end:
            self.start("idle", 2)
            return pose()
        left = w.focus_end - self.now
        if left <= 0:
            self.stop_focus(done=True)
            return pose()
        if self.at > 1 and self.every("tick", 45):
            m, s = divmod(int(left), 60)
            self.bubble = {"text": f"focus: {m}:{s:02d} left", "kind": "thought", "t0": self.now, "until": self.now + 3}
        if self.at < 0.7:
            return pose(la=None, ra=None, laptop=int((0.7 - self.at) / 0.7 * 4), look=(0, 1))
        return pose(la=None, ra=None, laptop=0, typing=int(self.at / 0.16) % 2, eyes=self.blink(), look=(0, 1))

    def check_focus(self):
        """Every couple of seconds: end the break, and nag if a distraction is in front."""
        w, now = self.world, self.now
        if w.break_end and now > w.break_end:
            w.break_end = None
            self.touch()
            self.snd("chirp")
            self.say("break's over! another round? (say 'start focus')", 4)
        if not w.focus_end:
            return
        if now >= w.focus_end:
            return self.stop_focus(done=True)
        title = sensors.foreground_title().lower()
        hit = next((d for d in self.DISTRACTIONS if d in title), None)
        if hit and now - w.last_nag > 40 and self.mode == "ground" and self.act in ("focus",) + tuple(CALM):
            w.last_nag = now
            self.touch()
            self.start("angry", 2.4, then="focus")
            self.say(f"HEY! {hit.strip(' /').title()}?! we're focusing!", 3)

    # ------------------------------------------------------------ hide and seek

    def start_hide(self):
        if self.mode != "ground":
            return
        self.touch()
        self.start("hns_count", 3.4)

    def act_hns_count(self, dt):
        n = 3 - int(self.at)
        if n >= 1 and self.ad.get("n") != n:
            self.ad["n"] = n
            self.say("close your eyes! 3..." if n == 3 else f"{n}...", 1.0)
        if self.at >= 3.0 and not self.ad.get("gone"):
            self.ad["gone"] = True
            self.hide_now()
        return pose(la=5, ra=5, eyes="closed")      # hands over eyes

    def hide_now(self):
        S = self.S
        wa = sensors.work_area(self.x, self.y - 5)
        floor = float(wa[3])
        spots = [("taskbar", random.uniform(wa[0] + 80, wa[2] - 80), floor + 6 * S, 0, None),
                 ("edge", wa[0] - 2 * S, floor, 1, None),
                 ("edge", wa[2] + 2 * S, floor, -1, None)]
        windows = []
        for h, py, x1, x2 in self.plats:            # behind the side of a normal (non-maximised) window
            r = sensors.window_rect(h)
            if r and r[3] - r[1] > 25 * S and r[3] < floor - 5:
                side = random.choice((-1, 1))
                windows.append(("window", r[0] + S if side < 0 else r[2] - S, float(r[3]), side, h))
        kind, x, y, peek, hwnd = random.choice(windows) if windows and random.random() < 0.6 else random.choice(spots)
        self.dust()
        self.hide = {"kind": kind, "x": x, "y": y, "peek": peek, "since": self.now}
        self.mode, self.surface, self.vx, self.vy = "hide", None, 0.0, 0.0
        self.x, self.y = x, y
        self.face = peek or random.choice((-1, 1))
        self.bubble = None
        self.hide["hwnd"] = hwnd
        self.hide["floor"] = floor
        self.start("hiding")

    def hide_clip(self):
        """Screen rect Clawd is hiding behind (his pixels inside it are not drawn), or None."""
        h = self.hide
        if not h:
            return None
        if h["kind"] == "taskbar":
            return (-10 ** 6, h["floor"], 10 ** 6, 10 ** 6)
        if h["kind"] == "window":
            if self.now >= h.get("rect_t", 0):
                h["rect_t"], h["rect"] = self.now + 0.2, sensors.window_rect(h["hwnd"])
            if not h.get("rect"):
                self.unhide(found=False)   # the window went away: nowhere to hide
                return None
            return h["rect"]
        return None

    def act_hiding(self, dt):
        h = self.hide
        if not h:
            self.start("idle", 1)
            return pose()
        t = self.now - h["since"]
        out = int(t / 3.5) % 3 == 1                 # every so often, lean out for a peek
        if h["peek"]:
            self.x = h["x"] + (h["peek"] * 2 * self.S if out else 0)
        else:
            self.y = h["y"] - (2 * self.S if out else 0)
        if t > 25 and not h.get("giggled"):
            h["giggled"] = True
            self.say("hehe", 1.2)
        if t > 60:
            self.unhide(found=False)
        look = h["peek"] or (1 if int(t / 2) % 2 else -1)
        return pose(eyes=self.blink(), look=(look, 0))

    def unhide(self, found):
        h, self.hide = self.hide, None
        vl, _, vr, _ = self.vscreen
        self.x = min(max(self.x, vl + 8 * self.S), vr - 8 * self.S)
        self.mode, self.vx, self.vy, self.hopping = "air", 0.0, 0.0, False
        self.after_land = ("celebrate", 2.2)
        if found:
            self.touch()
            self.snd("tada")
            secs = int(self.now - h["since"]) if h else 0
            self.say(random.choice(["you found me!!", "nooo! again!", "how did you see me?!"]) + f" ({secs}s)", 3)
        else:
            self.say("I WIN! hehe. you'll never find me.", 3)
        self.start("idle")

    # ------------------------------------------------------------ Angry Clawd (slingshot)

    def load_sling(self):
        g = self.world.game
        if not g or g["kind"] != "angry" or self.dead:
            return
        if self.mode in ("gone", "drag"):     # off screen / in the human's hand: try again in a moment
            self.root.after(800, self.load_sling)
            return
        sx, sy = g["level"].sling
        self.dust()
        self.mode, self.surface, self.vx, self.vy = "sling", None, 0.0, 0.0
        self.thrown = self.thrown_hard = self.hopping = False
        self.x, self.y = sx, sy
        self.flight = {}
        self.start("sling")

    def act_sling(self, dt):
        if self.press:          # being pulled back: determined face
            return pose(legs="air0", la="out", ra="out", eyes="angry", look=(1, 0))
        return pose(eyes=self.blink("wide"), look=(1, 0), **self.fa(3))

    def sling_step(self):
        g = self.world.game
        if not g or g["kind"] != "angry":
            self.mode = "air"
            return
        level = g["level"]
        sx, sy = level.sling
        if self.press:
            pull = level.clamp_pull((self.cur[0] - self.press["cx"], self.cur[1] - self.press["cy"]))
            self.x, self.y = sx + pull[0], sy + pull[1]
            level.aim(pull)
        else:
            self.x, self.y = sx, sy

    def sling_release(self):
        g = self.world.game
        press, self.press = self.press, None
        if not g or g["kind"] != "angry" or not press:
            return
        level = g["level"]
        level.aim(None)
        pull = level.clamp_pull((self.cur[0] - press["cx"], self.cur[1] - press["cy"]))
        if math.hypot(*pull) < 15:      # barely pulled: stay loaded
            return
        vx, vy = level.launch_velocity(pull)
        self.mode, self.vx, self.vy = "air", vx, vy
        self.thrown, self.thrown_hard, self.hopping, self.bounces = True, False, False, 0
        self.flight = {"angry": True, "from_x": self.x}
        g["shots"] += 1
        g["last"] = self.now
        self.touch()
        self.snd("whee")
        self.say(random.choice(["WHEEEEE!", "for the codebase!", "CHAAARGE!", "aaaaaa!"]), 1.5)

    # ------------------------------------------------------------ toys: fetch, feed, coffee, balloon (toys.py)

    def start_toy_game(self, kind):
        S = self.S
        if kind == "balloon":                      # appears beside me, a bit above my head, and floats up
            x, y = self.x + self.face * 14 * S, self.y - 2 * S
        else:
            x, y = self.cur[0], self.cur[1] - 10
            if abs(x - self.x) > 700 or abs(y - self.y) > 700:     # (voice command: the cursor is far away)
                x, y = self.x + self.face * 12 * S, self.y - 40 * S
        t = self.world.spawn_toy(kind, x, y)
        if not t:
            return self.say("no toys here :(")
        self.touch()
        self.say(TOY_HELLO.get(kind, "ooh!"), 2.5)
        if self.mode == "ground" and self.act not in ("bye", "listen"):
            self.play_with(t)

    def play_with(self, t):
        self.start("toy", None, toy=t, state="chase", since=0.0, idle_since=self.now)

    def toy_state(self, st):
        self.ad["state"], self.ad["since"] = st, self.at
        if st == "wait":
            self.ad["idle_since"] = self.now

    def exit_toy(self):
        t = self.ad.get("toy")
        if t and t.alive and t.carrier is self:
            t.carrier = None
            t.launch(0.0, -150.0)

    def act_toy(self, dt):
        t = self.ad.get("toy")
        if not t or not t.alive:
            return self.toy_gone(t)
        if self.now - self.ad.get("idle_since", self.now) > 45:      # nobody's playing any more
            t.poof()
            self.say("that was fun!")
            self.start("idle", 2)
            return pose(eyes="happy")
        st = self.ad["state"]
        if t.held:                                 # the human is holding it: bounce and stare
            self.ad["idle_since"] = self.now
            if st != "chase":
                self.toy_state("chase")
            self.ad["since"] = self.at
            if self.mode == "ground":
                self.vx = 0.0
                if random.random() < dt * 1.2:
                    self.jump(-380)
            return pose(eyes="wide", mouth="o", look=(1 if t.x > self.x else -1, -1), **self.fa(5))
        if t.role == "pop":
            return self.toy_balloon(t)
        if st == "eat":
            return self.toy_eat(t)
        if st == "return":
            return self.toy_return(t)
        if st == "wait":                           # dropped it for the human: wait for the next throw
            if self.mode == "ground":
                self.vx = 0.0
            arms = {"la": 2, "ra": 2} if int(self.at * 2) % 2 else {}
            return pose(eyes="happy", look=(1 if t.x > self.x else -1, 0), **arms)
        return self.toy_chase(t)

    def toy_gone(self, t):
        if t is not None and t.popped:
            if self.mode == "ground":
                self.start("celebrate", 1.8)
            else:
                self.after_land = ("celebrate", 1.8)
                self.start("idle", 2)
            return pose(eyes="happy", la=5, ra=5)
        if t is not None and t.escaped:
            self.start("say", 2.5, text=random.choice(["bye bye balloon...", "nooo, come back!", "it got away :("]),
                       eyes="worried")
            return pose(eyes="worried")
        self.start("idle", 2)
        return pose()

    def toy_chase(self, t):
        S = self.S
        ground = self.mode == "ground"
        dx, dy = t.x - self.x, t.y - self.y
        if ground and self.at - self.ad.get("since", 0.0) > 15:          # it's somewhere I can't get to
            self.toy_state("wait")
            self.say(random.choice(["I can't reach it! throw it again?", "hmm. it's stuck. help?"]), 3)
            return pose(eyes="worried", look=(1 if dx > 0 else -1, -1))
        if ground and abs(dx) < 7 * S and abs(dy) < 14 * S and (t.on_ground or abs(t.vy) < 250):
            if t.role == "fetch":
                t.carrier = self
                self.toy_state("return")
                self.snd("squeak" if t.kind == "duck" else "pop")
                self.say(random.choice(["got it!", "mine!"]) if t.on_ground else "CAUGHT IT!", 1.2)
            else:
                self.toy_state("eat")
            return pose(eyes="happy")
        if not ground:                             # mid-hop: the jump carries me
            return pose(eyes="wide", look=(self.face, -1), **self.fa(5))
        if abs(dx) > 4 * S:
            self.face = 1 if dx > 0 else -1
            self.vx = self.face * WALK * 2.0
        else:
            self.vx = 0.0
        if t.on_ground and dy < -40 and abs(dx) < 140 and self.every("climb", 1.5):
            seg = next((s for s in self.plats if abs(s[1] - t.y) < 8 and s[2] <= t.x <= s[3]), None)
            if seg:
                self.jump_to((seg, t.x))           # it's up on a window edge: jump up after it
        elif self.surface and dy > 40 and (abs(dx) <= 4 * S or self.at_edge()) and self.every("drop", 1.0):
            self.hop_down()                        # it's down below: hop off this window
        return pose(legs=self.walk_legs() if self.vx else "stand", eyes="wide", look=(self.face, -1 if dy < -40 else 0))

    def toy_return(self, t):
        """Carry it back to the human (the cursor) and drop it there."""
        S = self.S
        if t.carrier is not self:                  # somebody took it
            self.toy_state("chase")
            return pose(eyes="wide")
        t.place(self.x + self.face * 5 * S, self.y - 6 * S)
        if self.mode != "ground":
            return pose(eyes="happy", **self.fa(4))
        d = self.cur[0] - self.x
        lo, hi = self.bounds()
        blocked = (d > 0 and self.x >= hi - 2) or (d < 0 and self.x <= lo + 2)   # end of this window / screen
        if abs(d) > 50 and not blocked and self.at - self.ad.get("since", 0.0) < 8:
            self.face = 1 if d > 0 else -1
            self.vx = self.face * WALK * 1.6
            return pose(legs=self.walk_legs(), eyes="happy", **self.fa(4))
        self.vx = 0.0
        if d:
            self.face = 1 if d > 0 else -1
        t.launch(self.face * 120.0, -250.0)
        self.toy_state("wait")                     # wait for a throw; don't snatch it straight back
        self.snd("chirp")
        self.say(random.choice(["again! again!", "throw it!", "*wags*"]), 2)
        return pose(eyes="happy", la=5, ra=5)

    def toy_eat(self, t):
        S = self.S
        if abs(t.x - self.x) > 10 * S or abs(t.y - self.y) > 16 * S or not t.on_ground:
            self.toy_state("chase")                # it moved
            return pose(eyes="wide")
        if self.mode == "ground":
            self.vx = 0.0
        self.face = 1 if t.x >= self.x else -1
        if self.every("bite", 0.55):
            self.snd("nom")
            for _ in range(3):
                self.spawn("dot", CRUMB.get(t.kind, "#b07a3c"), self.anchor[0] + self.face * 4 * S, (FOOT - 5) * S,
                           vx=random.uniform(-40, 40), vy=random.uniform(-80, -30), life=0.5, blink=False, cs=2)
            if t.bite():
                if t.role == "drink":
                    self.start("zoomies", 7)
                    self.say(random.choice(ZOOM_LINES), 1.5)
                    return pose(eyes="wide", mouth="open")
                self.start("love", 2.5, silent=True)
                self.say(YUM.get(t.kind, "yum!! thank you <3"))
                return pose(eyes="happy")
        return pose(eyes="happy", mouth="open" if int(self.at / 0.15) % 2 else None, la=2, ra=2)

    def toy_balloon(self, t):
        """Walk under the balloon and jump at it until it pops (or floats away)."""
        S = self.S
        bx, by = t.center()
        dx, dy = bx - self.x, by - (self.y - 9 * S)    # dy < 0: the balloon is above my head
        if abs(dx) < 7 * S and abs(dy) < 8 * S:
            t.pop()
            self.snd("pop")
            self.say(random.choice(["POP!!", "gotcha!", "BOOM! hehe"]), 1.5)
            return pose(eyes="happy", la=5, ra=5)
        look = (1 if dx > 0 else -1, -1 if dy < -4 * S else 0)
        if self.mode != "ground":
            return pose(eyes="wide", look=look, la=5, ra=5)
        self.face = look[0]
        self.vx = self.face * WALK * 2.2 if abs(dx) > 60 else 0.0
        rise = -dy
        if rise < 480 and abs(dx) < 220 and self.every("jump", random.uniform(0.7, 1.3)):
            h = max(rise + 2 * S, 20.0) * random.uniform(0.75, 1.1)     # not every jump is perfect
            vy0 = math.sqrt(2 * GRAVITY * h)
            vx = max(-500.0, min(500.0, dx / (vy0 / GRAVITY)))
            self.jump(-vy0, vx)
            self.snd("bwip")
        elif rise >= 480 and self.every("plead", 3.0):
            self.say(random.choice(["come back down!", "too high!!", "wait for meee"]), 1.6)
        return pose(legs=self.walk_legs() if self.vx else "stand", eyes="wide", look=look, la=4, ra=4)

    def at_edge(self):
        lo, hi = self.bounds()
        return self.x <= lo + 2 or self.x >= hi - 2

    def hop_down(self):
        """Hop off the window edge I'm standing on (and don't land straight back on it)."""
        hwnd = self.surface["hwnd"] if self.surface else None
        self.jump(-260, self.face * 90)
        if hwnd:
            self.ignore = (hwnd, self.now + 0.7)

    # ------------------------------------------------------------ random moments

    def enter_panic(self):
        self.say("MKB AAAGG!!", 2.2)
        self.snd("whee")
        self.face = random.choice((-1, 1))

    def act_panic(self, dt):
        """'MKB AAAGG!!' - fire! run! Sprints back and forth, arms flailing, his tail on fire."""
        S = self.S
        if self.mode == "ground":
            lo, hi = self.bounds()
            if self.x - lo < 40:
                self.face = 1
            elif hi - self.x < 40:
                self.face = -1
            elif random.random() < dt * 0.9:
                self.face = -self.face
            self.vx = self.face * WALK * 3.6
            if random.random() < dt * 0.5:
                self.jump(-420, self.vx)
        if self.every("fire", 0.07):
            behind = self.anchor[0] - self.face * 6 * S
            self.spawn("flame", random.choice(("#ff7a1a", "#ffb02e", "#e8483b", "#ffd24d")),
                       behind + random.uniform(-2, 2) * S, (FOOT - random.uniform(2, 6)) * S,
                       vx=-self.face * random.uniform(10, 40), vy=random.uniform(-90, -40), life=0.55, blink=False)
        if self.every("smoke", 0.3):
            self.spawn("smoke", "#8f8a86", self.anchor[0] - self.face * 7 * S, (FOOT - 8) * S, vy=-50, life=0.9,
                       sway=6)
        if self.at > 2.3 and not self.ad.get("again"):
            self.ad["again"] = True
            self.say(random.choice(["AAAGG!!", "bhaago!!", "MKB AAAGG!!"]), 1.6)
        f = int(self.at * 10) % 2
        return pose(legs=self.walk_legs(), eyes="wide", mouth="open", la=5 if f else 3, ra=3 if f else 5,
                    shake=random.choice((-2, 0, 2)), look=(self.face, 0))

    def enter_doom(self):
        self.say("Claudey lag gaye!!", 2.6)
        self.snd("err")
        S = self.S
        self.spawn("cloud", "#9aa1ab", self.anchor[0], self.anchor[1] - 7 * S, vy=0, life=self.adur or 5.5,
                   blink=False, sticky=True, cs=max(2, S * 2 // 3))

    def act_doom(self, dt):
        """'Claudey lag gaye!!' - slumps down, looks at his feet, and a tiny raincloud rains on him."""
        S = self.S
        if self.mode == "ground":
            self.vx = 0.0
        cx, top, left = self.anchor[0], self.anchor[1], self.anchor[2]
        if self.every("rain", 0.11):
            self.spawn("drop", "#6c8ef0", cx + random.uniform(-3.5, 3.5) * S, top - 5 * S, vy=170, life=0.32,
                       blink=False, cs=max(2, S // 2))
        if self.every("tear", 0.9):
            self.spawn("dot", "#8ec5ff", left + 2 * S, top + 4 * S, vy=45, life=0.6, blink=False, cs=max(2, S // 2))
        if self.at > 3.4 and not self.ad.get("sigh"):
            self.ad["sigh"] = True
            self.say(random.choice(["*sigh*...", "sab khatam.", "...lag gaye."]), 1.8)
        return pose(legs="cross", eyes="worried", mouth="flat", la=-2, ra=-2, look=(0, 1))

    def enter_zoomies(self):
        self.snd("powerup")

    def act_zoomies(self, dt):
        """Coffee! Sprint back and forth, hop, sparkle. Ends in a crash (see finish_act)."""
        if self.mode == "ground":
            lo, hi = self.bounds()
            if self.x - lo < 30:
                self.face = 1
            elif hi - self.x < 30:
                self.face = -1
            elif random.random() < dt * 0.7:
                self.face = -self.face
            self.vx = self.face * WALK * 4.2
            if random.random() < dt * 0.9:
                self.jump(-520, self.vx)
        if self.every("zl", 1.7):
            self.say(random.choice(ZOOM_LINES), 1.3)
        if self.every("sp", 0.15):
            self.sparkle()
        return pose(legs=self.walk_legs(), eyes="wide", mouth="open", la=5, ra=5, shake=random.choice((-2, 0, 2)))

    # ------------------------------------------------------------ physics

    def bounds(self):
        S = self.S
        if self.surface:
            return self.surface["x1"] + 2 * S, self.surface["x2"] - 2 * S
        return self.vscreen[0] + 6 * S, self.vscreen[2] - 6 * S

    def jump(self, vy, vx=0.0):
        if self.surface:
            self.ignore = (self.surface["hwnd"], self.now + 0.2)
        self.mode = "air"
        self.surface = None
        self.vy, self.vx = vy, vx
        self.hopping = True

    def climb_target(self):
        if self.mode != "ground":
            return None
        out = []
        for seg in self.plats:
            h, py, x1, x2 = seg
            if self.surface and h == self.surface["hwnd"]:
                continue
            if 60 <= self.y - py <= 360 and x2 - x1 >= 90:
                tx = min(max(self.x + random.uniform(-60, 60), x1 + 40), x2 - 40)
                if abs(tx - self.x) <= 300:
                    out.append((seg, tx))
        return random.choice(out) if out else None

    def jump_to(self, target):
        """Ballistic jump that peaks just above a window edge and lands on it."""
        if not target:
            return False
        (h, py, x1, x2), tx = target
        height = self.y - py + 30
        if height <= 0:
            return False
        vy0 = math.sqrt(2 * GRAVITY * height)
        t = vy0 / GRAVITY + math.sqrt(2 * 30 / GRAVITY)
        vx = (tx - self.x) / t
        self.face = 1 if vx >= 0 else -1
        self.jump(-vy0, vx)
        self.snd("bwip")
        if random.random() < 0.4:
            self.say(random.choice(["hup!", "parkour!", "up we go!"]))
        return True

    def fall(self):
        self.mode = "air"
        self.surface = None
        self.hopping = self.thrown = False
        self.vy = max(self.vy, 0.0)
        self.vx = 0.0

    def find_seg(self, hwnd):
        for seg in self.plats:
            h, py, x1, x2 = seg
            if h == hwnd and abs(py - self.y) <= 8 and x1 - 2 <= self.x <= x2 + 2:
                return seg
        return None

    def ground_step(self, dt):
        s = self.surface
        if s:
            if self.now >= s["next_rect"]:   # ride along when the window moves
                s["next_rect"] = self.now + 0.04
                r = sensors.window_rect(s["hwnd"])
                if r is None:
                    return self.fall()
                dx = r[0] - s["rect"][0]
                if dx:
                    self.x += dx
                    s["x1"] += dx
                    s["x2"] += dx
                self.y = float(r[1])
                s["rect"] = r
            if self.now >= s["next_check"]:  # edge still visible under Clawd?
                s["next_check"] = self.now + 0.4
                self.plats = sensors.window_platforms(self.world.hwnds())
                seg = self.find_seg(s["hwnd"])
                if seg is None:
                    if random.random() < 0.5:
                        self.say(random.choice(["whoa!", "hey!", "the floor!"]))
                    return self.fall()
                s["x1"], s["x2"] = seg[2], seg[3]
        elif self.due("floor", 0.5):
            fy = sensors.work_area(self.x, self.y - 5)[3]
            if fy > self.y + 2:
                return self.fall()
            self.y = float(fy)
        if self.vx:
            lo, hi = self.bounds()
            nx = self.x + self.vx * dt
            self.walk_phase += abs(nx - self.x)
            if nx <= lo or nx >= hi:
                self.x = min(max(nx, lo), hi)
                self.edge(-1 if nx <= lo else 1)
            else:
                self.x = nx

    def edge(self, side):
        self.vx = 0.0
        if self.act != "walk":
            return
        if self.surface:
            r = random.random()
            if r < 0.3:
                self.face = side
                return self.start("sit", random.uniform(6, 12))
            if r < 0.55:
                self.face = side
                return self.start("jumpdown", 3)
        self.face = -side

    def air_step(self, dt):
        S = self.S
        ch = self.chute
        if ch:
            ch["t"] += dt
        if ch and ch["t"] >= CHUTE_OPEN:
            if not ch["open"]:
                ch["open"] = True
                self.snd("pop")
                self.say(random.choice(CHUTE_LINES[ch["kind"]]), 2)
            self.vy += (CHUTE_FALL - self.vy) * min(1.0, dt * 3.0)
            self.vx = math.sin((ch["t"] - CHUTE_OPEN) * 1.2) * CHUTE_SWAY
        else:
            self.vy = min(self.vy + GRAVITY * dt, 4200.0)
        if self.thrown and not self.world.game:   # no drag in throwing games: shots fly true
            self.vx *= 1 - 0.3 * dt
        ox, oy = self.x, self.y
        nx, ny = ox + self.vx * dt, oy + self.vy * dt
        vl, vt, vr, _ = self.vscreen
        if self.offscreen:      # thrown by a rival: fly right off the edge
            if nx < vl - 20 * S or nx > vr + 20 * S:
                self.x, self.y = nx, ny
                return self.vanish()
        elif nx < vl + 6 * S:
            nx = vl + 6 * S
            self.hit_wall(1)
        elif nx > vr - 6 * S:
            nx = vr - 6 * S
            self.hit_wall(-1)
        if ny - 12 * S < vt and self.vy < 0:
            ny = vt + 12 * S
            self.vy *= -0.3
        g = self.world.game
        if g and g["kind"] == "basketball" and self.main and self.thrown:
            nx, ny = self.world.hoop_check(self, ox, oy, nx, ny)
        if self.vy > 0:
            floor = sensors.work_area(nx, min(oy, ny) - 2)[3]
            best = None
            for seg in self.plats:
                h, py, x1, x2 = seg
                if h == self.ignore[0] and self.now < self.ignore[1]:
                    continue
                if oy <= py + 1 and ny >= py and x1 + 2 * S <= nx <= x2 - 2 * S and py < floor:
                    if best is None or py < best[1]:
                        best = seg
            if best:
                self.x, self.y = nx, float(best[1])
                return self.landed(best)
            if ny >= floor:
                self.x, self.y = nx, float(floor)
                return self.landed(None)
        self.x, self.y = nx, ny

    def hit_wall(self, direction):
        if self.thrown and abs(self.vx) > 1000:
            self.bonked = True
            self.say("bonk!", 1.2)
            self.vx = direction * abs(self.vx) * 0.55
        elif self.thrown:
            self.vx = direction * abs(self.vx) * 0.55
        else:
            self.vx = 0.0

    def landed(self, seg):
        impact = self.vy
        if self.chute:
            self.drop_chute(landed=True)
        if seg:
            r = sensors.window_rect(seg[0]) or (seg[2], seg[1], seg[3], seg[1] + 100)
            self.surface = {"hwnd": seg[0], "rect": r, "x1": seg[2], "x2": seg[3],
                            "next_rect": 0.0, "next_check": self.now + 0.4}
        else:
            self.surface = None
        if self.thrown and impact > 850 and self.bounces < 3:   # boing
            self.bounces += 1
            self.vy = -impact * 0.45
            self.vx *= 0.7
            self.surface = None
            self.dust()
            self.snd("boing")
            return
        hard = self.thrown_hard or self.bonked or self.shaken
        dizzy = self.bonked or self.shaken
        hopping, knocked = self.hopping, self.knocked
        self.mode = "ground"
        self.vx = self.vy = 0.0
        self.thrown = self.thrown_hard = self.bonked = self.shaken = self.hopping = False
        self.knocked = self.offscreen = False
        self.bounces = 0
        if self.act == "duo":          # a scene is choreographing this landing
            return
        if self.after_land:
            name, dur = self.after_land
            self.after_land = None
            return self.start(name, dur)
        g = self.world.game
        if g and g["kind"] == "angry" and self.main:       # (also after a grab mid-flight): back to the sling
            self.flight = {}
            self.dust()
            self.start("idle", 3)
            self.root.after(1300, self.load_sling)
            return
        if g and self.main and (hard or self.flight):       # playing ball: no anger, no revenge counting
            scored = self.flight.get("scored")
            self.flight = {}
            if not scored:
                g["streak"] = 0
                self.dust()
                self.start("wave", 2.2, text=random.choice(["air ball!", "so close!", "again! throw me again!",
                                                            "aim for the hoop!"]))
            else:
                self.start("celebrate", 1.8)
            return
        self.flight = {}               # no game: forget this throw (a stale one would count as an "air ball" later)
        if knocked:                    # hit by another pet, not by the user: no revenge counting
            self.dust()
            return self.start("dizzy", 1.8, then="sulk")
        if hard:
            self.dust()
            self.throws = [t for t in self.throws if self.now - t < 120] + [self.now]
            if len(self.throws) >= 3:   # third strike: revenge
                self.throws = []
                return self.start("rage", 2.4, then="laptop")
            return self.start("dizzy", 2.4, then="angry") if dizzy else self.start("angry", 3.6, then="sulk")
        if hopping and self.act in KEEP_ON_LAND:
            return
        if not self.greeted:
            self.greeted = True
            return self.start("wave", 2.6, text=greeting())
        if impact > 1100:
            self.dust()
            self.start("land", 0.45)
            self.snd("thud")
            self.say(random.choice(["oof!", "ouch.", "landed!"]))
        elif hopping:
            self.start("idle", random.uniform(1, 3))
        else:
            self.start("land", 0.25)

    # ------------------------------------------------------------ input

    def on_press(self, _e):
        self.touch()
        if self.mode == "hide":         # found me!
            return self.unhide(found=True)
        cx, cy = sensors.cursor_pos()
        self.press = {"cx": cx, "cy": cy, "gx": cx - self.x, "gy": cy - self.y}

    def on_release(self, _e):
        if self.mode == "sling":
            return self.sling_release()
        if self.mode == "drag":
            self.throw()
        elif self.press:
            self.clicks += 1   # wait a moment to see whether it's a single, double or triple click
            if self.pending_tap:
                self.root.after_cancel(self.pending_tap)
            self.pending_tap = self.root.after(300, self.resolve_clicks)
        self.press = None

    def resolve_clicks(self):
        self.touch()
        self.pending_tap = None
        n, self.clicks = self.clicks, 0
        if n == 1:
            self.do_tap()
        elif n == 2:
            self.start_listening()
        elif n == 3:
            self.open_link()
        elif n >= 7:
            self.taps = [self.now] * 7
            self.do_tap()
        elif n >= 4:
            self.taps = [self.now] * 4
            self.do_tap()

    def open_url(self, url, text):
        self.touch()
        self.say(text)
        if self.mode == "ground" and self.act not in ("sleep", "toy", "listen", "focus", "cc_work"):
            self.start("celebrate", 1.6)
        else:
            self.snd("tada")
        try:
            linkedit.open_target(url)
        except Exception as e:
            log(f"open {url!r} failed: {e}")
            self.say(f"couldn't open that :(  ({str(e)[:40]})", 3)

    def open_claude(self):
        self.open_url("https://claude.ai", "opening claude.ai!")

    def open_link(self, idx=None):
        """Open quick link #idx (default: the triple-click one)."""
        links = self.world.links
        if not links:
            return self.say("no links yet! right-click me > Open > Edit links...", 3.5)
        if idx is None:
            idx = self.world.tap_link
        if not 0 <= idx < len(links):
            return self.say(f"no link #{idx + 1} yet!", 2)
        link = links[idx]
        self.open_url(link["url"], f"opening {link['name']}!")

    def launch(self, target, text, fallback=None):
        self.say(text)
        self.snd("ok")
        try:
            if target is None:
                raise OSError("not installed")
            os.startfile(target)
        except OSError as e:
            if fallback:
                webbrowser.open(fallback)
            else:
                log(f"launch {target} failed: {e}")
                self.say(f"couldn't open {target} :(")

    @staticmethod
    def outlook_target():
        """Classic Outlook if installed, else the new Outlook app, else (via launch fallback) the web."""
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\OUTLOOK.EXE") as k:
                return winreg.QueryValue(k, None) or "outlook.exe"
        except OSError:
            pass
        olk = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WindowsApps", "olk.exe")
        return olk if os.path.exists(olk) else None

    # ------------------------------------------------------------ voice

    def prewarm_voice(self):
        """Start the speech helper early so the first double-click listens instantly (mic stays closed)."""
        if self.voice is None:
            self.voice = voice.Listener(APP_DIR)

    def start_listening(self):
        if self.mode != "ground" or self.act == "listen":    # already listening: don't open a second mic
            return
        self.touch()
        self.prewarm_voice()
        self.start("listen", 17)

    def enter_listen(self):
        self.face_cursor()
        if self.world.speaker:
            self.world.speaker.stop()   # don't let the mic hear Clawd
        self.voice.clear()
        self.voice.listen()
        self.mic = sensors.AudioMeter(flow=1)
        self.mic.start()

    def exit_listen(self):
        if self.mic:
            self.mic.stop()
            self.mic = None

    def act_listen(self, dt):
        v = self.voice
        if v.listening:
            if not self.ad.get("cue"):
                self.ad.update(cue=True, t_on=self.at, peak=0.0)
                self.snd("listen")
            lvl = self.mic.level if self.mic else 0.0
            self.ad["peak"] = max(self.ad["peak"], lvl)
            n = min(5, int(lvl * 12 + 0.5))
            meter = "▮" * n + "▯" * (5 - n)
            heard = getattr(v, "partial", "")
            text = f'"{heard}..."  {meter}' if heard else "speak now!  " + meter
            if not heard and self.at - self.ad["t_on"] > 4 and self.ad["peak"] < 0.01:
                text = "I can't hear you... mic too quiet?"
        else:
            text = "warming up my ears..." if not v.ready else "thinking..."
        self.bubble = {"text": text, "kind": "thought", "t0": self.now, "until": self.now + 0.3}
        if self.every("wave", 0.45):
            ex = self.anchor[3] + self.S if self.face > 0 else self.anchor[2] - self.S
            self.spawn("sound" if self.face > 0 else "sound_l", "#8ec5ff", ex, self.anchor[1] + 2 * self.S,
                       vx=self.face * 18, vy=0, life=0.6, blink=False)
        r = v.poll()
        if r:
            self.bubble = None
            self.heard(r)
        return pose(eyes="wide", look=(self.face, -1), **self.fa(3))

    def heard(self, r):
        self.touch()
        log(f"voice[{self.voice.engine}]: {r} mic-peak={self.ad.get('peak', 0):.3f} {self.voice.log[-1:]}")
        if r[0] == "ok" and r[2]:
            self.caption = (r[2], self.now + 4.5)      # show what I heard, even when it's nonsense
        if r[0] == "ok" and r[1] and r[3] >= 0.45:
            return self.run_command(r[1])
        self.start("idle", 2)
        if r[0] == "err":
            log(f"voice: {r[1]}")
            self.snd("err")
            return self.say("my ears aren't working :(")
        self.snd("err")
        if r[0] == "none":
            return self.say("didn't hear anything... speak up?")
        self.say(random.choice(HUH))

    def run_command(self, action):
        self.start("idle", 2.5, arms=self.fa(2))
        if action.startswith("link:"):
            return self.open_link(int(action[5:]))
        if action in toys.KINDS:
            return self.start_toy_game(action)
        if action == "toys_away":
            return self.world.put_toys_away()
        if action in ("panic", "doom"):
            return self.start(action, 4.5 if action == "panic" else 5.5)
        if action == "claude":
            return self.open_claude()
        apps = {"chrome": ("chrome.exe", "opening chrome!", "https://www.google.com"),
                "teams": ("msteams:", "opening teams!", "https://teams.microsoft.com"),
                "code": (os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Microsoft VS Code", "Code.exe"),
                         "VS Code! let's build!", None),
                "notepad": ("notepad.exe", "opening notepad!", None),
                "calculator": ("calc.exe", "opening calculator!", None),
                "explorer": ("explorer.exe", "opening your files!", None),
                "settings": ("ms-settings:", "opening settings!", None),
                "youtube": ("https://www.youtube.com", "opening youtube!", None),
                "gmail": ("https://mail.google.com", "opening gmail!", None),
                "outlook": (self.outlook_target(), "opening outlook!", "https://outlook.office.com/mail/")}
        if action in apps:
            return self.launch(*apps[action])
        if action == "mute":
            ok = sensors.set_mute(True)
            self.snd("ok")
            return self.say("shhh... muted." if ok else "couldn't mute :(")
        if action == "unmute":
            ok = sensors.set_mute(False)
            self.snd("ok")
            return self.say("sound's back!" if ok else "couldn't unmute :(")
        if action in ("vol_up", "vol_down"):
            v = sensors.change_volume(0.1 if action == "vol_up" else -0.1)
            self.snd("ok")
            return self.say(f"volume {round(v * 100)}%" if v is not None else "couldn't change volume :(")
        if action == "lock":
            self.say("locking! bye for now.")
            return self.root.after(700, lambda: ctypes.windll.user32.LockWorkStation())
        if action == "time":
            return self.start("look_time", 3)
        if action == "dance":
            return self.start("dance", 8, manual=True)
        if action == "sleep":
            return self.start("sleep", random.uniform(40, 80))
        if action == "meditate":
            return self.start("meditate", 25, manual=True)
        if action == "jump":
            return self.start("hop", 3)
        if action == "love":
            return self.start("love", 3)
        if action == "whoami":
            self.snd("chirp")
            return self.say("I'm Clawd! a tiny Claude. I live here now.", 3.5)
        if action == "hello":
            return self.start("wave", 2.4, text=random.choice(["hi!!", "hello there!", "hey you!"]))
        if action == "joke":
            self.snd("giggle")
            return self.say(random.choice(JOKES), 5)
        if action == "bye":
            return self.goodbye()
        if action == "focus":
            return self.start_focus()
        if action == "unfocus":
            return self.stop_focus()
        if action == "hide":
            return self.start_hide()
        if action == "angry":
            return self.world.start_angry()
        if action == "basketball":
            return self.world.start_basketball()
        if action in ("fetch", "feed"):
            return self.start_toy_game("ball" if action == "fetch" else "cookie")

    def do_tap(self):
        self.pending_tap = None
        now = self.now
        self.taps = [t for t in self.taps if now - t < 2.0] + [now]
        if self.mode != "ground":
            return
        a = self.act
        if a == "sleep":
            return self.start("wake", 1.6)
        if a == "meditate":
            return self.start("say", 2.5, text=random.choice(["...namaste.", "inner peace... interrupted.", "hm? oh, hi."]), eyes="happy")
        if a == "sulk":
            self.ad["taps"] = self.ad.get("taps", 0) + 1
            if self.ad["taps"] >= 3:
                self.start("love", 3, silent=True)
                return self.say("...fine. friends again.")
            return self.say(random.choice(["hmph!", "no.", "still mad."]))
        if a in ("angry", "dizzy"):
            return self.say("don't. touch. me.")
        if a == "laptop" and self.glitch and self.glitch.win:
            return self.glitch.revive()   # tapping Clawd = apology; screen comes back
        if a in ("rage", "laptop", "smug"):
            return self.say("NOT NOW.")
        n = len(self.taps)
        if n >= 7:
            self.taps = []
            self.start("angry", 3.6, then="sulk")
            return self.say("OKAY THAT'S ENOUGH")
        if n >= 4:
            return self.start("laugh", 2.2)
        r = random.random()
        if r < 0.4:
            self.start("hop", 3)
            self.say(random.choice(TAP_LINES))
        elif r < 0.7:
            self.start("say", 2.5, text=random.choice(TAP_LINES), eyes="happy")
            self.snd(random.choice(("boop", "squeak")))
        else:
            self.start("wave", 2.2)

    def begin_drag(self):
        if self.pending_tap:
            self.root.after_cancel(self.pending_tap)
            self.pending_tap = None
        if self.act == "sleep":
            self.say("wha-?! put me down!")
        elif random.random() < 0.6:
            self.say(random.choice(DRAG_LINES))
        self.drop_chute()
        self.start("held")
        self.mode = "drag"
        self.surface = None
        self.hopping = False
        self.vx = self.vy = 0.0
        self.samples.clear()
        self.rev, self.drag_sign, self.shaken = [], 0, False

    def drag_step(self):
        now = self.now
        self.x = self.cur[0] - self.press["gx"]
        self.y = self.cur[1] - self.press["gy"]
        self.samples.append((now, self.x, self.y))
        while len(self.samples) > 2 and now - self.samples[0][0] > 0.1:
            self.samples.popleft()
        if len(self.samples) >= 2:
            (t0, x0, _), (t1, x1, _) = self.samples[-2], self.samples[-1]
            if t1 > t0:
                v = (x1 - x0) / (t1 - t0)
                if abs(v) > 900:
                    s = 1 if v > 0 else -1
                    if s != self.drag_sign:
                        self.drag_sign = s
                        self.rev.append(now)
        self.rev = [t for t in self.rev if now - t < 1.5]
        if len(self.rev) >= 5 and not self.shaken:
            self.shaken = True
            self.say("stop shaking meee!")

    def throw(self):
        vx = vy = 0.0
        if len(self.samples) >= 2:
            t0, x0, y0 = self.samples[0]
            t1, x1, y1 = self.samples[-1]
            if t1 - t0 > 0.01 and self.now - t1 < 0.08:
                vx, vy = (x1 - x0) / (t1 - t0), (y1 - y0) / (t1 - t0)
        sp = math.hypot(vx, vy)
        if sp > 3200:
            vx, vy, sp = vx * 3200 / sp, vy * 3200 / sp, 3200
        self.mode = "air"
        self.vx, self.vy = vx, vy
        self.thrown, self.thrown_hard = sp > 300, sp > 1300
        self.flight = {"from_x": self.x, "scored": False}
        g = self.world.game
        if g and self.main and self.thrown:
            g["shots"] += 1
            g["last"] = self.now
        self.bounces = 0
        self.hopping = False
        if self.thrown_hard:
            self.say(random.choice(FLY_LINES), 1.5)
            self.snd("whee")
        elif not self.thrown and not g:
            self.open_chute()

    def open_chute(self):
        """Let go (not thrown) high above the floor: float down under a parachute or a bunch of balloons."""
        floor = sensors.work_area(self.x, self.y - 2)[3]
        below = [py for _h, py, x1, x2 in self.plats if py > self.y + 2 and x1 <= self.x <= x2]
        if min(below + [floor]) - self.y < CHUTE_MIN:
            return
        kind = random.choice(("parachute", "balloons"))
        colors = random.sample(toys.BALLOON_COLORS, 4) if kind == "balloons" else random.choice(CHUTE_COLORS)
        self.chute = {"kind": kind, "colors": colors, "t": 0.0, "open": False, "spots": []}

    def drop_chute(self, landed=False):
        """Landed (or grabbed / knocked mid-air): the balloons pop, the parachute folds away."""
        ch, self.chute = self.chute, None
        if not ch or not ch["open"]:
            return
        for x, y, color in ch["spots"]:
            if ch["kind"] == "balloons":
                self.spawn("spark", color, x, y, vy=-15, life=0.6)
            else:
                self.spawn("puff", "#e6e1dc", x, y, vy=-20, life=0.5, blink=False)
        self.snd("pop")
        if landed:
            self.say(random.choice(SOFT_LAND), 1.8)

    def show_menu(self, _e):
        self.touch()
        m = popmenu.Menu(self.root, title=self.name, accent=self.pal["body"])
        if self.act == "sleep":
            m.add_command(label="Wake up", command=lambda: self.force("wake", 1.6), icon="☀")
        else:
            m.add_command(label="Take a nap", command=lambda: self.force("sleep", random.uniform(40, 80)), icon="☾")
        m.add_command(label="Meditate", command=lambda: self.force("meditate", 25, manual=True), icon="◎")
        m.add_command(label="Dance", command=lambda: self.force("dance", 8, manual=True), icon="♪")
        m.add_command(label="Think", command=lambda: self.force("think", 5.5), icon="✻")
        m.add_command(label="Chase a butterfly", command=lambda: self.force("butterfly", 12), icon="❀")
        m.add_command(label="Listen for a command", command=self.start_listening, icon="◉",
                      accelerator="double-click")
        m.add_separator()
        m.add_command(label="Dress me up...", command=lambda: self.world.open_wardrobe(self.kind), icon="✂",
                      accelerator="wardrobe")
        self.world.add_fest_menu(m)
        toy_menu = popmenu.Menu(m)
        for kind, (role, _grid, label) in toys.KINDS.items():
            toy_menu.add_command(label=label, command=lambda k=kind: self.start_toy_game(k))
        if any(t.alive for t in self.world.toys):
            toy_menu.add_separator()
            toy_menu.add_command(label="Put toys away  (or right-click a toy)", command=self.world.put_toys_away)
        m.add_cascade(label="Toys & treats", menu=toy_menu, icon="⚽")
        games = popmenu.Menu(m)
        games.add_command(label="Play fetch", command=lambda: self.start_toy_game("ball"))
        games.add_command(label="Hide and seek", command=self.start_hide)
        games.add_command(label="Basketball  (throw Clawd in the hoop)", command=self.world.start_basketball)
        games.add_command(label="Angry Clawd  (slingshot vs bugs)", command=self.world.start_angry)
        if self.world.game:
            games.add_command(label="End game", command=self.world.end_game)
        if self.world.focus_end:
            games.add_command(label="Stop focus", command=self.stop_focus)
        else:
            games.add_command(label="Focus with me  (25 min)", command=self.start_focus)
        games.add_separator()
        games.add_command(label="Play with friends...", command=self.world.open_games, accelerator="LAN party")
        m.add_cascade(label="Games", menu=games, icon="♟")
        links = popmenu.Menu(m)
        w = self.world
        for i, link in enumerate(w.links):
            tags = (["triple-click"] if i == w.tap_link else []) + ([f"Ctrl+Alt+{i + 1}"] if w.hotkeys_on else [])
            links.add_command(label=link["name"], accelerator=" · ".join(tags),
                              command=lambda i=i: self.open_link(i))
        if w.links:
            links.add_separator()
        links.add_command(label="Edit links...", command=w.edit_links)
        m.add_cascade(label="Open", menu=links, icon="➜")
        friends = popmenu.Menu(m)
        kinds = [p.kind for p in self.world.pets]
        for kind, label in (("clawdia", "Invite Clawdia (another Claude, his crush)"),
                            ("codex", "Invite Codex (the rival)")):
            if kind not in kinds:
                friends.add_command(label=label, command=lambda k=kind: self.world.add_pet(k, remember=True))
        if len(self.world.pets) > 1:
            friends.add_separator()
            friends.add_command(label="Date night  (Clawd + Clawdia)", command=lambda: self.world.force_scene("romance"))
            friends.add_command(label="Start a fight!  (Clawd vs Codex)", command=lambda: self.world.force_scene("fight"))
        for p in self.world.pets:
            if not p.main:
                friends.add_command(label=f"Send {p.name} home", command=p.send_home)
        m.add_cascade(label="Friends", menu=friends, icon="♥")
        m.add_separator()
        settings = popmenu.Menu(m)
        self.add_settings(settings)
        m.add_cascade(label="Settings", menu=settings, icon="⚙")
        m.add_command(label="Hide Clawd", command=lambda: w.set_hidden(True), icon="◐",
                      accelerator="tray brings him back" if w.tray and w.tray.ok else None)
        if self.main:
            m.add_command(label="Say goodbye", command=self.goodbye, icon="✕", accelerator="quit")
        else:
            m.add_command(label=f"Send {self.name} home", command=self.send_home, icon="✕")
        self.menu = m
        m.tk_popup(*sensors.cursor_pos())

    def add_settings(self, m):
        size = popmenu.Menu(m)
        for label, s in (("Fable  (small)", 4), ("Sonnet  (medium)", 5), ("Opus  (large)", 7)):
            size.add_radiobutton(label=label, variable=self.size_var, value=s, command=self.apply_size)
        m.add_cascade(label="Size", menu=size)
        snd_menu = popmenu.Menu(m)
        for label, value in (("Off", "off"), ("Only when I interact", "interact"), ("Always (it's chatty)", "always")):
            snd_menu.add_radiobutton(label=label, variable=self.sound_var, value=value, command=self.apply_sound)
        snd_menu.add_separator()
        snd_menu.add_checkbutton(label="Talk out loud (cute voice)", variable=self.world.tts_var,
                                 command=self.world.apply_tts)
        m.add_cascade(label="Sounds", menu=snd_menu)
        m.add_checkbutton(label="Speech bubbles", variable=self.talk_var, command=self.apply_talk)
        m.add_checkbutton(label="Screen prank on 3rd throw", variable=self.prank_var, command=self.apply_prank)
        m.add_checkbutton(label="Hand control  (webcam: pinch, throw, slap, flick)", variable=self.world.hand_var,
                          command=self.world.apply_hands)
        m.add_checkbutton(label="Start with Windows", variable=self.startup_var,
                          command=lambda: set_startup(self.startup_var.get()))

    def apply_size(self):
        self.cfg["scale"] = self.size_var.get()
        save_settings(self.cfg)
        for p in self.world.pets:
            p.S = self.size_var.get()
            p.resize()

    def apply_talk(self):
        self.cfg["talk"] = self.talk_var.get()
        save_settings(self.cfg)

    def apply_sound(self):
        self.cfg["sound"] = self.sound_var.get()
        save_settings(self.cfg)
        self.touch()
        if self.sound_var.get() == "off":
            self.stop_snd()
        else:
            self.snd("chirp")

    def apply_prank(self):
        self.cfg["prank"] = self.prank_var.get()
        save_settings(self.cfg)

    def goodbye(self):
        if self.mode == "ground":
            self.start("bye", 1.8)
        else:
            self.quit()

    def quit(self):
        if self.main:
            return self.world.quit()
        self.remove()

    def send_home(self):
        self.world.forget(self.kind)
        if self.mode == "ground":
            self.start("bye", 1.8)
        else:
            self.remove()

    def remove(self):
        """Close just this pet's window."""
        self.dead = True
        if self.scene:
            self.scene.abort()
        if self.glitch and not self.glitch.done:
            self.glitch.revive()
        try:
            self.win.destroy()
        except tk.TclError:
            pass
        if self in self.world.pets:
            self.world.pets.remove(self)

    # ------------------------------------------------------------ sensing

    def sense(self):
        now = self.now
        self.cur = sensors.cursor_pos()
        if self.due("plats", 0.25 if self.mode != "ground" else 0.6):
            self.plats = sensors.window_platforms(self.world.hwnds())
        if self.due("vscreen", 5):
            self.vscreen = sensors.virtual_screen()
        if self.due("top", 3) and self.mode != "hide":
            _SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
        if self.due("idle", 1.0):
            self.idle_s = sensors.idle_seconds()
            if self.idle_s < 60:
                self.active_secs += 1
                if self.active_secs >= 3600:
                    self.active_secs = 0
                    self.events.append(("break", None))
            elif self.idle_s > 300:
                self.active_secs = 0
            self.check_idle()
        if not self.main:     # system events (VS Code, battery, ...) are Clawd's job
            self.events.clear()
            return
        if self.due("focus", 2.0):
            self.check_focus()
        if self.due("procs", 2.0):
            procs = sensors.window_processes()
            if self.prev_procs is not None:
                new = procs - self.prev_procs
                if new & CODE_APPS:
                    self.last_code_cheer = now
                    self.events.append(("code_open", None))
                if "claude.exe" in new:
                    self.events.append(("claude_open", None))
            self.prev_procs = procs
        if self.due("fg", 1.0):
            fg = sensors.foreground_process()
            if (fg in CODE_APPS and self.prev_fg and self.prev_fg not in CODE_APPS
                    and now - self.last_code_cheer > 240):
                self.last_code_cheer = now
                self.events.append(("code_focus", None))
            if fg:
                self.prev_fg = fg
        if self.due("batt", 20):
            b = sensors.battery()
            if b:
                pct, plugged = b
                if self.batt_prev and plugged and not self.batt_prev[1]:
                    self.events.append(("plug", pct))
                if not plugged and pct <= 20 and now - self.last_batt > 900:
                    self.last_batt = now
                    self.events.append(("battery", pct))
                self.batt_prev = b
        if self.due("late", 60):
            h = time.localtime().tm_hour
            if 1 <= h <= 4 and self.idle_s < 60 and now - self.last_late > 3600:
                self.last_late = now
                self.events.append(("late", None))

    def check_idle(self):
        if self.mode != "ground":
            return
        i, a = self.idle_s, self.act
        if a == "meditate" and not self.ad.get("manual"):
            if i < 1.5:
                self.start("say", 3.5, text=random.choice(NAMASTE), eyes="happy")
            elif i > 600:
                self.start("sleep", None, deep=True)
        elif a == "sleep" and self.ad.get("deep"):
            if i < 2:
                self.ad.setdefault("back", self.now)
                if self.now - self.ad["back"] > 40:
                    self.start("stretch", 2.8)
                    self.say("*yawn*... oh, you're back!")
        elif i > 90 and a in CALM and not self.audio.playing:
            self.start("meditate")

    def handle_events(self):
        if not self.events or self.act in ("angry", "dizzy", "bye", "wake", "land", "held", "rage", "laptop", "smug",
                                           "duo", "focus", "cc_work", "hiding", "hns_count", "toy", "listen"):
            return
        ev, arg = self.events.pop(0)
        sleeping = self.act == "sleep"
        if ev == "code_open":
            self.start("celebrate", 3.2)
            self.say(("code?! I'm up! " if sleeping else "") + random.choice(CODE_OPEN), 3)
        elif sleeping:
            return
        elif ev == "code_focus":
            self.start("hop", 3)
            self.say(random.choice(CODE_FOCUS))
        elif ev == "claude_open":
            self.start("wave", 2.6, text="hey, that's me!")
        elif ev == "plug":
            self.start("eat", 2.6)
        elif ev == "battery":
            self.start("worried", 3.5, pct=arg)
        elif ev == "break":
            self.start("stretch", 2.8)
            self.say("an hour already! stretch with me!", 4)
        elif ev == "late":
            self.start("stretch", 2.8)
            self.say(f"it's {clock()}... maybe sleep?", 4)

    def check_petting(self):
        """Rubbing the cursor back and forth over Clawd = petting."""
        S, now = self.S, self.now
        l, r, t, b = self.hit
        wx, wy = self.wx(), self.wy()
        cx, cy = self.cur
        if self.press or not (wx + l * S <= cx <= wx + (r + 1) * S and wy + t * S <= cy <= wy + b * S):
            self.pet_lx = None
            return
        if self.pet_lx is not None and abs(cx - self.pet_lx) >= 3:
            d = 1 if cx > self.pet_lx else -1
            if d != self.pet_dir:
                self.pet_dir = d
                self.pet_changes.append(now)
        self.pet_lx = cx
        self.pet_changes = [t0 for t0 in self.pet_changes if now - t0 < 2.0]
        if len(self.pet_changes) >= 5:
            self.pet_changes = []
            self.touch()
            if self.act == "sleep":
                self.ad["smile"] = now + 2.5
                self.hearts()
            elif self.act in CALM or self.act in ("dance", "love"):
                if self.act != "love":
                    self.start("love", 3)
                else:
                    self.adur = max(self.adur or 0, self.at + 1.5)

    # ------------------------------------------------------------ effects

    def gcs(self):
        return max(2, (self.S + 1) // 2)

    def spawn(self, glyph, color, x, y, vx=0.0, vy=-30.0, life=1.6, sway=0.0, cs=None, orbit=None,
              blink=True, pulse=False, sticky=False):
        if len(self.parts) > 45:
            self.parts.pop(0)
        self.parts.append({"g": glyph, "c": color, "x": x, "y": y, "vx": vx, "vy": vy, "life": life, "age": 0.0,
                           "sway": sway, "ph": random.uniform(0, 6.28), "cs": cs or self.gcs(), "orbit": orbit,
                           "blink": blink, "pulse": pulse, "sticky": sticky})

    def notes(self):
        S = self.S
        self.spawn(random.choice(("note1", "note2")), random.choice(NOTE_COLORS),
                   self.anchor[0] + random.uniform(-7, 7) * S, self.anchor[1] - S,
                   vx=random.uniform(-15, 15), vy=random.uniform(-60, -35), life=2.2, sway=8)

    def hearts(self):
        self.spawn("heart", "#ea5a72", self.anchor[0] + random.uniform(-5, 5) * self.S, self.anchor[1],
                   vy=-40, life=1.6, sway=6)

    def sparkle(self):
        S = self.S
        self.spawn("spark", "#ffd24d", self.anchor[0] + random.uniform(-8, 8) * S,
                   self.anchor[1] + random.uniform(-2, 4) * S, vy=-10, life=0.8)

    def dust(self):
        for side in (-1, 1):
            self.spawn("puff", "#cfc8c2", self.anchor[0] + side * 6 * self.S, FOOT * self.S - 4,
                       vx=side * 70, vy=-12, life=0.5, blink=False)

    def glyph_img(self, name, color, cs):
        key = (name, color, cs)
        img = self.imgs.get(key)
        if img is None:
            rows = GLYPHS[name]
            img = tk.PhotoImage(width=max(map(len, rows)) * cs, height=len(rows) * cs)
            for y, row in enumerate(rows):
                for x, ch in enumerate(row):
                    if ch == "#":
                        img.put(color, to=(x * cs, y * cs, x * cs + cs, y * cs + cs))
            self.imgs[key] = img
        return img

    def update_effects(self, dt):
        alive = []
        for p in self.parts:
            p["age"] += dt
            if p["age"] >= p["life"]:
                continue
            if p["orbit"]:
                p["orbit"][3] += dt * 5
            else:
                p["x"] += p["vx"] * dt
                p["y"] += p["vy"] * dt
            alive.append(p)
        self.parts = alive
        b = self.bfly
        if b:
            b["t"] += dt
            if b["leave"]:
                b["y"] -= 110 * dt
                b["x"] += b["vx"] * dt
                if b["t"] > 4:
                    self.bfly = None
            else:
                b["vx"] = max(-95.0, min(95.0, b["vx"] + random.uniform(-260, 260) * dt))
                if b["x"] - self.x > 130:
                    b["vx"] = -abs(b["vx"])
                elif b["x"] - self.x < -130:
                    b["vx"] = abs(b["vx"])
                b["x"] += b["vx"] * dt
                ty = self.y - 13 * self.S + math.sin(b["t"] * 1.7) * 28
                b["y"] += (ty - b["y"]) * min(1.0, dt * 2.5)

    # ------------------------------------------------------------ frame

    def finalize(self, p):
        now = self.now
        p["kind"] = self.kind
        p["outfit"], p["pal"] = self.outfit or None, self.pal
        p["color"] = {ORANGE: self.pal["body"], ANGRY_ORANGE: self.pal["angry"],
                      "#c9351f": self.pal["rage"]}.get(p["color"], p["color"])
        if self.mode == "air" and p["legs"] in STAND_LEGS:
            p["legs"] = "air0" if int(now * 8) % 2 else "air1"
        if p["look"] is None and p["eyes"] in ("open", "wide", "angry", "worried"):
            p["look"] = self.cursor_look()
        b = self.bubble
        if (b and b["kind"] == "speech" and self.talk_var.get() and p["mouth"] is None and p["eyes"] != "closed"
                and now - b["t0"] < min(1.3, b["until"] - b["t0"])):
            p["mouth"] = "o" if int((now - b["t0"]) * 8) % 2 == 0 else None
        return p

    def frame_pose(self, dt):
        f = int(self.now * 7) % 2
        if self.mode == "carried":
            return pose(legs="air1" if f else "air0", la="out", ra="out", eyes="wide", mouth="o")
        if self.mode == "drag":
            return pose(legs="air1" if f else "air0", la=5, ra=5, eyes="dizzy" if self.shaken else "wide",
                        mouth="o" if self.shaken else None)
        if self.mode == "air" and not self.hopping:
            if self.thrown:
                return pose(legs="air1" if f else "air0", la="out" if f else 5, ra=5 if f else "out",
                            eyes="dizzy" if (self.bonked or self.shaken) else "wide", mouth="o")
            if self.chute and self.chute["open"]:   # hanging on with both hands, legs kicking slowly
                return pose(legs="air1" if int(self.now * 2.5) % 2 else "air0", la=5, ra=5, eyes="happy")
            return pose(legs="air0", la=5, ra=5, eyes="wide")
        self.at += dt
        fn = getattr(self, "act_" + self.act, None) or self.act_idle
        p = fn(dt)
        if self.mode == "ground" and self.adur is not None and self.at >= self.adur:
            self.finish_act()
        return p

    def update(self, dt):
        if self.hand_held:              # your webcam hand is the cursor while it carries me
            if self.mode != "drag" or self.world.hand_pos is None:
                self.hand_release()
            else:
                self.cur = self.world.hand_pos
        if self.press and self.mode not in ("drag", "sling") and not self.hand_held:
            if math.hypot(self.cur[0] - self.press["cx"], self.cur[1] - self.press["cy"]) > 6:
                self.begin_drag()
        if (self.press or self.mode == "drag") and not self.hand_held:   # missed button-up (released off-window)
            vk = 2 if _GetSystemMetrics(23) else 1
            if not _GetAsyncKeyState(vk) & 0x8000:
                self.on_release(None)
        if self.mode == "drag":
            self.drag_step()
        elif self.mode in ("hide", "perch"):   # hide and seek / resting on a slingshot tower: no physics
            pass
        elif self.mode == "sling":      # sitting in (or being pulled back in) the slingshot
            self.sling_step()
        elif self.mode == "carried":    # held over a rival's head, about to be thrown
            c = self.carrier
            self.x, self.y = c.x, c.y - 9 * self.S
        elif self.mode == "air":
            self.air_step(dt)
        else:
            self.ground_step(dt)
        if self.mode == "ground":
            if self.audio.playing and self.act in (CALM | {"meditate"}) and self.now > self.world.speech_quiet_until:
                self.start("dance")
            self.handle_events()
            self.check_petting()
        self.pose = self.finalize(self.frame_pose(dt))
        self.update_effects(dt)

    def set_outfit(self, o):
        """Wear a new outfit right away (the wardrobe calls this on every click)."""
        self.outfit = outfit.clean(o)
        self.pal = sprite.palette(self.kind, self.outfit)

    def render(self):
        c, S, p = self.canvas, self.S, self.pose
        c.delete("all")
        (L, top, R, bottom), cells = build_sprite(p)
        sx = p["shake"]
        k = p["dissolve"]
        clip = self.hide_clip() if self.mode == "hide" else None
        if k or clip:   # draw cell by cell (deleted pixels / pixels hidden behind something are skipped)
            cells = [(cc, rr, p["color"]) for rr in range(top, bottom + 1) for cc in range(L, R + 1)] + cells
            if k:
                cells = [cell for cell in cells if random.random() > k]
            if clip:
                ox, oy, h2 = self.wx() + sx + S / 2, self.wy() + S / 2, S
                cells = [cl for cl in cells
                         if not (clip[0] <= ox + cl[0] * h2 < clip[2] and clip[1] <= oy + cl[1] * h2 < clip[3])]
        else:
            c.create_rectangle(L * S + sx, top * S, (R + 1) * S + sx, (bottom + 1) * S, fill=p["color"], outline="",
                               width=0)
        for col, row, color in cells:
            x, y = col * S + sx, row * S
            c.create_rectangle(x, y, x + S, y + S, fill=color, outline="", width=0)
        self.anchor = (CX * S + sx, top * S, L * S, (R + 1) * S)
        self.hit = (L - 2, R + 2, top, FOOT)
        if self.hp is not None:   # fight health bar above the head
            y0 = (top - 5) * S
            x0, x1 = L * S, (R + 1) * S
            h = max(4, S)
            c.create_rectangle(x0 - 2, y0 - 2, x1 + 2, y0 + h + 2, fill=INK, outline="")
            fill = "#4fd16a" if self.hp > 60 else ("#f2c14e" if self.hp > 30 else "#e8382d")
            if self.hp > 0:
                c.create_rectangle(x0, y0, x0 + (x1 - x0) * self.hp / 100, y0 + h, fill=fill, outline="")
        self.draw_chute(top, L, R, sx)

        for q in self.parts:
            left = q["life"] - q["age"]
            if q["blink"] and left < 0.4 and int(q["age"] * 12) % 2:
                continue
            if q["pulse"] and int(q["age"] * 4) % 2:
                continue
            if q["orbit"]:
                ox, oy, r, ang = q["orbit"]
                x, y = ox + math.cos(ang) * r, oy + math.sin(ang) * r * 0.35
            else:
                x = q["x"] + q["sway"] * math.sin(q["age"] * 2.6 + q["ph"])
                y = q["y"]
            c.create_image(int(x), int(y), image=self.glyph_img(q["g"], q["c"], q["cs"]))

        b = self.bfly
        if b:
            lx = b["x"] - self.wx()
            ly = b["y"] - self.wy() + math.sin(b["t"] * 9) * 3
            c.create_image(int(lx), int(ly), image=self.glyph_img("bfly0" if int(b["t"] * 10) % 2 else "bfly1",
                                                                  "#8ec5ff", self.gcs()))
        self.draw_bubble()

    def art_img(self, rows, colors):
        """PhotoImage from character rows; colors maps a character to its colour (others stay transparent)."""
        S = self.S
        key = ("art", tuple(rows), tuple(sorted(colors.items())), S)
        img = self.imgs.get(key)
        if img is None:
            img = tk.PhotoImage(width=max(map(len, rows)) * S, height=len(rows) * S)
            for y, row in enumerate(rows):
                for x, ch in enumerate(row):
                    if ch in colors:
                        img.put(colors[ch], to=(x * S, y * S, x * S + S, y * S + S))
            self.imgs[key] = img
        return img

    def draw_chute(self, top, L, R, sx):
        """The open parachute or balloons above Clawd, cords down to his raised hands (top/L/R: body cells)."""
        ch = self.chute
        if not ch or not ch["open"] or self.mode != "air":
            return
        c, S = self.canvas, self.S
        hands = ((L - 1) * S + sx, (R + 2) * S + sx)     # centres of the raised hands (arm height 5)
        hy = top * S
        wid = max(1, S // 3)
        spots = []
        if ch["kind"] == "parachute":
            a, b = ch["colors"]
            lean = round(math.sin((ch["t"] - CHUTE_OPEN) * 1.2 - 0.8))   # the canopy lags behind the sway
            x0 = (CX - len(CANOPY[0]) // 2 + lean) * S + sx
            y0 = (top - 1 - 6 - len(CANOPY)) * S
            hem = y0 + len(CANOPY) * S
            for i, col in enumerate(CANOPY_CORDS):
                c.create_line(x0 + col * S + S / 2, hem - S / 2, hands[i >= 2], hy, fill=CORD, width=wid)
            c.create_image(x0, y0, anchor="nw", image=self.art_img(CANOPY, {"o": INK, "a": a, "b": b}))
            spots = [(x0 + len(CANOPY[0]) * S * k / 4, y0 + 2 * S, a) for k in (1, 2, 3)]
        else:
            for i, ((dc, dr), (body, dark)) in enumerate(zip(BALLOON_SPOTS, ch["colors"])):
                bob = round(math.sin(ch["t"] * 2.2 + i * 1.7) * 0.7)
                x0, y0 = (CX + dc) * S + sx, (top + dr + bob) * S
                knot = (x0 + 3 * S, y0 + len(BALLOON) * S)
                c.create_line(*knot, hands[i >= 2], hy, fill=CORD, width=wid)
                c.create_image(x0, y0, anchor="nw",
                               image=self.art_img(BALLOON, {"#": body, "d": dark, "s": "#ffffff"}))
                spots.append((x0 + 3 * S, y0 + 2 * S, body))
        ch["spots"] = spots

    def draw_bubble(self):
        b = self.bubble
        if b and self.now > b["until"]:
            b = None
        cap = self.caption if self.caption and self.now < self.caption[1] else None
        if not (b or cap) or not self.talk_var.get():
            return
        text = b["text"] if b else ""
        if cap:   # what the mic heard, on top of whatever Clawd says back
            text = f'heard: "{cap[0]}"' + ("\n" + text if text else "")
        b = b or {"kind": "thought"}
        c = self.canvas
        hx, hy = self.anchor[0], self.anchor[1]
        tid = c.create_text(hx, hy - 16, text=text, font=self.font, fill=INK, width=self.W - 24,
                            anchor="s", justify="center")
        x1, y1, x2, y2 = c.bbox(tid)
        box = [x1 - 7, y1 - 3, x2 + 7, y2 + 3]
        shift = max(0, 2 - box[0]) or min(0, self.W - 2 - box[2])
        if shift:
            c.move(tid, shift, 0)
            box[0] += shift
            box[2] += shift
        c.create_rectangle(*box, fill=PAPER, outline=INK, width=2)
        for cx, cy in ((box[0], box[1]), (box[2], box[1]), (box[0], box[3]), (box[2], box[3])):
            c.create_rectangle(cx - 1, cy - 1, cx + 1, cy + 1, fill=KEY, outline="")   # pixel-rounded corners
        if b["kind"] == "speech":
            tx = min(max(hx, box[0] + 10), box[2] - 10)
            c.create_polygon(tx - 5, box[3] - 1, tx + 5, box[3] - 1, tx, box[3] + 8, fill=PAPER, outline=INK)
            c.create_line(tx - 4, box[3] - 1, tx + 5, box[3] - 1, fill=PAPER, width=2)
        else:
            c.create_rectangle(hx - 3, box[3] + 3, hx + 3, box[3] + 8, fill=PAPER, outline=INK)
            c.create_rectangle(hx + 2, box[3] + 10, hx + 5, box[3] + 13, fill=PAPER, outline=INK)
        c.tag_raise(tid)

    def vanish(self, delay_ms=None, lines=None):
        """Thrown clean off the screen (or deleted): hide, then drop back in from the top later."""
        self.mode = "gone"
        self.vx = self.vy = 0.0
        self.chute = None
        self.back_lines = lines
        self.win.withdraw()
        self.root.after(delay_ms or random.randint(2200, 3500), self.come_back)

    def come_back(self, near=None, lines=None):
        """Drop back in from the top of the screen (near = a screen point to land under, e.g. the cursor)."""
        if self.dead:
            return
        if self.world.hidden:                # hidden from the tray: drop in when shown again
            self.mode = "air"
            return
        if near:
            wa = sensors.work_area(*near)
            self.x = min(max(float(near[0]), wa[0] + 8 * self.S), wa[2] - 8 * self.S)
        else:
            vl, vt, vr, _ = self.vscreen
            wa = sensors.work_area((vl + vr) / 2, vt + 200)
            self.x = random.uniform(wa[0] + 200, max(wa[0] + 201, wa[2] - 200))
        self.y = wa[1] + 12 * self.S
        self.mode, self.vy, self.vx, self.surface = "air", 0.0, 0.0, None
        self.thrown = self.thrown_hard = self.bonked = self.shaken = self.hopping = False
        self.offscreen = False
        self.win.deiconify()
        _SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
        self.say(random.choice(lines or self.back_lines or ["I'M BACK!!", "miss me?", "you can't get rid of me!"]))
        self.back_lines = None

    # ------------------------------------------------------------ webcam hand (gestures.py)

    def screen_box(self, margin=0):
        S, (l, r, t, b) = self.S, self.hit
        wx, wy = self.wx(), self.wy()
        return (wx + l * S - margin, wy + t * S - margin, wx + (r + 1) * S + margin, wy + b * S + margin)

    def center(self):
        x1, y1, x2, y2 = self.screen_box()
        return ((x1 + x2) / 2, (y1 + y2) / 2)

    def hand_ok(self):
        """Can a webcam hand touch me right now?"""
        return (not self.dead and self.mode in ("ground", "air") and self.act not in ("duo", "hiding")
                and not self.press)

    def hand_grab(self, hx, hy):
        self.touch()
        self.press = {"cx": hx, "cy": hy, "gx": hx - self.x, "gy": hy - self.y}
        self.cur = (hx, hy)
        self.hand_held = True
        self.begin_drag()
        self.snd("boop")

    def hand_release(self):
        """Pinch let go: thrown with the hand's speed (same physics as a mouse throw)."""
        self.hand_held = False
        self.press = None
        if self.mode == "drag":
            self.touch()
            self.throw()

    def slapped(self, vx, vy):
        sp = math.hypot(vx, vy)
        k = min(1.0, 2600 / sp) if sp else 1.0
        self.touch()
        self.knock(vx * k, min(vy * k, -450))       # always a little lift, so he tumbles (lands dizzy, sulks)
        self.face = -1 if vx > 0 else 1             # looks back at whoever slapped him
        self.say(random.choice(["OW!", "hey!! rude!", "SLAPPED?!", "ouchie!", "what did I do?!"]), 1.6)
        self.snd("thud")
        cx, cy = self.anchor[0], self.anchor[1]
        self.spawn("bang", "#e8382d", cx, cy - self.S, vy=-20, life=0.8, blink=False)

    def flicked(self, dx, dy, power):
        """Carrom flick: launched along (dx, dy); power 0..1."""
        sp = 900 + 2300 * power
        self.touch()
        self.knock(dx * sp, dy * sp - 250)
        self.knocked = False                        # your shot: counts like a throw (and in basketball)
        self.thrown_hard = power > 0.5
        self.flight = {"from_x": self.x, "scored": False}
        g = self.world.game
        if g and self.main:
            g["shots"] += 1
            g["last"] = self.now
        self.say(random.choice(["WHEEEE!", "carrom shot!", "STRIKER!!", "flicked!"]), 1.4)
        self.snd("whee" if power > 0.5 else "boing")

    def knock(self, vx, vy, offscreen=False):
        """Launched by another pet (push / throw / superpower hit) - bounces, but isn't the user's throw."""
        if self.mode in ("drag", "gone"):
            return
        self.drop_chute()
        if self.surface:
            self.ignore = (self.surface["hwnd"], self.now + 0.3)
        self.mode, self.surface, self.carrier = "air", None, None
        self.vx, self.vy = vx, vy
        self.thrown, self.thrown_hard, self.hopping = True, False, False
        self.knocked, self.offscreen = True, offscreen
        self.bounces = 0

    def loop(self):
        if self.dead or self.world.closing:
            return
        try:
            now = time.perf_counter()
            dt = min(now - self.last, 0.05)
            self.last = self.now = now
            if self.mode == "gone" or self.world.hidden:
                self.root.after(25 if self.mode == "gone" else 100, self.loop)
                return
            self.sense()
            self.update(dt)
            if self.dead or self.world.closing:     # said goodbye during this frame: the window is gone
                return
            self.render()
            pos = (self.wx(), self.wy())
            # re-send now and then: a topmost re-raise can swallow a pending Tk move
            if pos != self.pos or self.due("resync", 1.0):
                self.pos = pos
                self.win.geometry(f"+{pos[0]}+{pos[1]}")
        except Exception:
            log(traceback.format_exc())
            if DEBUG:
                raise
        try:
            self.root.after(25, self.loop)
        except tk.TclError:
            pass   # window destroyed


class Glitch:
    """Full-screen prank: the desktop glitches, dies to black and 'reboots' in a fake terminal.
    Click-through, 30-40 s, then gone. Tapping Clawd (revive()) brings the screen straight back."""

    GLITCH, FADE, OUT, REVIVE = 9.0, 3.0, 2.0, 0.8
    LINES = ["> clawd --revenge --target=you", "  locating human................ found.",
             "  injecting chaos... [##########] 100%", "  deleting all your tabs... jk. or am I?",
             "  uploading browser history to clawd... 37%", "  rebooting your vibes...", "",
             "  (psst. tap Clawd to apologize)"]

    def __init__(self, app):
        self.app, self.done, self.win = app, False, None
        self.pil, self.failed, self.frames, self.blacked = None, False, [], False
        self.revived, self.revive_t = False, None
        self.total = random.uniform(30, 40)
        self.black = self.total - self.GLITCH - self.FADE - self.OUT
        try:
            from PIL import ImageGrab
            l, t, r, b = sensors.virtual_screen()
            self.geo = (l, t, r - l, b - t)
            shot = ImageGrab.grab(bbox=(l, t, r, b), all_screens=True).convert("RGB")
        except Exception as e:
            log(f"glitch: screenshot failed: {e}")
            self.done = True
            return
        threading.Thread(target=self.generate, args=(shot,), daemon=True).start()
        app.root.after(30, self.prep)

    @staticmethod
    def mangle(img, q):
        """Band shifts, RGB split, junk blocks, scanlines. q = 0..1 intensity."""
        from PIL import Image, ImageChops, ImageDraw
        img = img.copy()
        w, h = img.size
        for _ in range(int(6 + 20 * q)):
            y = random.randrange(h)
            box = (0, y, w, min(h, y + random.randint(2, int(6 + 40 * q))))
            shift = random.randint(-int(15 + 140 * q), int(15 + 140 * q))
            img.paste(ImageChops.offset(img.crop(box), shift, 0), box[:2])
        s = int(2 + 12 * q)
        r, g, b = img.split()
        img = Image.merge("RGB", (ImageChops.offset(r, s, 0), g, ImageChops.offset(b, -s, 0)))
        d = ImageDraw.Draw(img)
        for _ in range(int(2 + 14 * q)):
            x0, y0 = random.randrange(w), random.randrange(h)
            d.rectangle((x0, y0, x0 + random.randint(10, int(30 + 200 * q)), y0 + random.randint(2, int(4 + 30 * q))),
                        fill=random.choice(((255, 0, 255), (0, 255, 255), (0, 255, 70), (0, 0, 0), (255, 255, 255))))
        if q > 0.5:
            y = random.randrange(h)
            box = (0, y, w, min(h, y + random.randint(10, 60)))
            img.paste(ImageChops.invert(img.crop(box)), box[:2])
        for y in range(0, h, 4):
            d.line((0, y, w, y), fill=(0, 0, 0))
        return img

    def generate(self, shot):
        """Worker thread: build the glitch frames and the fade-to-black frames as PIL images."""
        try:
            from PIL import Image, ImageEnhance
            w, h = self.geo[2], self.geo[3]
            base = shot.resize((w // 2, h // 2))
            out = [self.mangle(base, 0.15 + i * 0.2).resize((w, h), Image.NEAREST) for i in range(5)]
            last = self.mangle(base, 0.9)
            for f in (0.7, 0.5, 0.32, 0.18, 0.08, 0.0):
                out.append(ImageEnhance.Brightness(self.mangle(last, 0.3)).enhance(f).resize((w, h), Image.NEAREST))
            self.pil = out
        except Exception:
            log("glitch: " + traceback.format_exc())
            self.failed = True

    def prep(self):
        """Main thread: turn one PIL frame into a Tk image per call, then show."""
        if self.revived:
            return
        if self.failed:
            self.done = True
            return
        if not self.pil:
            self.app.root.after(30, self.prep)
            return
        try:
            from PIL import ImageTk
            self.frames.append(ImageTk.PhotoImage(self.pil[len(self.frames)]))
        except Exception:
            log("glitch: " + traceback.format_exc())
            self.done = True
            return
        if self.revived:
            self.pil, self.frames = None, []
        elif len(self.frames) < len(self.pil):
            self.app.root.after(1, self.prep)
        else:
            self.pil = None
            self.show()

    def show(self):
        l, t, w, h = self.geo
        win = self.win = tk.Toplevel(self.app.root)
        win.overrideredirect(True)
        win.configure(bg="black")
        win.geometry(f"{w}x{h}+{l}+{t}")
        win.attributes("-topmost", True)
        win.attributes("-alpha", 0.99)
        c = self.canvas = tk.Canvas(win, bg="black", highlightthickness=0, bd=0, width=w, height=h)
        c.pack()
        self.img = c.create_image(0, 0, anchor="nw", image=self.frames[0])
        win.update_idletasks()
        hwnd = _GetAncestor(win.winfo_id(), 2)
        # layered + click-through + no taskbar/focus: it can never trap the mouse or keyboard
        _SetWindowLong(hwnd, -20, _GetWindowLong(hwnd, -20) | 0x20 | 0x80000 | 0x80 | 0x08000000)
        _SetWindowPos(self.app.hwnd, HWND_TOPMOST, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)  # Clawd above the chaos
        self.app.snd("glitch_loop", loop=True)
        wa = sensors.work_area(self.app.x, self.app.y - 10)
        self.text_xy = (wa[0] - l + 80, (wa[1] + wa[3]) // 2 - t - 120)
        self.t0 = time.perf_counter()
        self.stage = "glitch"
        self.tick()

    def revive(self):
        """Tap-to-apologise: skip straight to a quick fade back to the real screen."""
        if self.revived or self.done:
            return
        self.revived = True
        if not self.win:          # still preparing: just never show it
            self.done = True
            return
        self.revive_t = time.perf_counter()
        self.app.snd("powerup")

    def bars(self, n, h_max):
        """Random coloured glitch bars drawn straight on the canvas (cheap variety between frames)."""
        c, (_, _, w, h) = self.canvas, self.geo
        c.delete("bars")
        for _ in range(n):
            y = random.randrange(h)
            x = random.randrange(-200, w)
            c.create_rectangle(x, y, x + random.randint(60, 700), y + random.randint(2, h_max), outline="",
                               fill=random.choice(("#ff00ff", "#00ffff", "#00ff46", "#ffffff", "#000000", "#ff2a2a")),
                               tags="bars")

    def enter_stage(self, stage):
        if stage != self.stage:
            self.stage = stage
            if stage == "fade":
                self.app.snd("static")
            elif stage == "black":
                self.app.snd("typing", loop=True)   # Clawd keeps typing in the dark
            elif stage == "out":
                self.app.snd("powerup")

    def tick(self):
        if not self.win:
            return
        now = time.perf_counter()
        el = now - self.t0
        G, F, O = self.GLITCH, self.FADE, self.OUT
        B = self.black
        c = self.canvas
        try:
            if self.revived:
                k = (now - self.revive_t) / self.REVIVE
                if k >= 1:
                    return self.close()
                self.win.attributes("-alpha", max(0.0, 0.99 * (1 - k)))
                delay = 30
            elif el < G:          # glitching harder and harder, with flickers of the real screen
                q = el / G
                self.win.attributes("-alpha", 0.0 if random.random() < 0.3 - 0.25 * q else 0.99)
                i = min(4, max(0, int(q * 5) + random.choice((-1, 0, 0, 1))))
                c.itemconfig(self.img, image=self.frames[i])
                jitter = int(10 + 40 * q)
                c.coords(self.img, random.randint(-jitter, jitter) if random.random() < 0.4 else 0,
                         random.randint(-jitter // 3, jitter // 3) if random.random() < 0.2 else 0)
                self.bars(int(2 + 10 * q), int(6 + 30 * q))
                delay = random.randint(40, 110)
            elif el < G + F:      # slowly dying to black
                self.enter_stage("fade")
                self.win.attributes("-alpha", 0.99)
                c.coords(self.img, 0, 0)
                dark = self.frames[5:]
                c.itemconfig(self.img, image=dark[min(len(dark) - 1, int((el - G) / F * len(dark)))])
                self.bars(random.randint(0, 3), 8)
                delay = 50
            elif el < G + F + B:  # fake terminal, the odd spasm
                self.enter_stage("black")
                if not self.blacked:
                    self.blacked = True
                    c.delete(self.img)
                    self.frames = []
                k = (el - G - F) / max(1.0, B * 0.8)              # all lines typed by 80% of the black phase
                left = int(k * sum(len(s) + 4 for s in self.LINES))
                shown = []
                for line in self.LINES:
                    if left <= 0:
                        break
                    shown.append(line[:left])
                    left -= len(line) + 4
                c.delete("term")
                c.create_text(*self.text_xy, anchor="nw", fill="#39ff7a", font=("Consolas", 18, "bold"),
                              text="\n".join(shown) + ("_" if int(el * 3) % 2 else " "), tags="term")
                self.bars(random.randint(1, 4), 4) if random.random() < 0.04 else c.delete("bars")
                delay = 40
            elif el < G + F + B + O:   # back to normal
                self.enter_stage("out")
                c.delete("bars")
                self.win.attributes("-alpha", max(0.0, 0.99 * (1 - (el - G - F - B) / O)))
                delay = 30
            else:
                return self.close()
        except Exception:
            log("glitch: " + traceback.format_exc())
            return self.close()
        self.win.after(delay, self.tick)

    def close(self):
        try:
            if self.win:
                self.win.destroy()
        except tk.TclError:
            pass
        self.win, self.frames, self.done = None, [], True


# ---------------------------------------------------------------- duo scenes

ROMANCE_OPEN = ["hey you <3", "there she is!", "*nervous wiggle*", "is it date o'clock?"]
ROMANCE_A = ["you're my favourite token.", "I'd never hallucinate about you.", "you complete my context window.",
             "I'd fit you in any prompt."]
ROMANCE_B = ["aww, stop it!", "*blushes in orange*", "my context window is all you.", "you're so helpful <3"]
CODEX_TRASH = ["I write better code.", "> sudo make me a sandwich", "your context window is cute.",
               "I ship. you ponder.", "git blame: YOU."]
CLAWD_TRASH = ["you write MORE code. not better.", "I have a constitution. what do you have?",
               "at least I read the docs.", "tabs? really?", "I think before I type."]
CLAWD_POWERS = ["constitutional beam!", "✻ SPARKLE ATTACK!", "helpful... harmless... HONEST PUNCH!"]
CODEX_POWERS = ["sudo rm -rf you", "> exec(attack)", "git push --force!!"]


class Scene:
    """A choreographed two-pet moment, written as a generator script. Each yield is a wait in seconds
    (0 = next frame); the value sent back is the frame's dt."""

    def __init__(self, world, kind, a, b, forced=False):
        self.world, self.kind, self.a, self.b, self.forced = world, kind, a, b, forced
        self.cast = [a, b]               # everyone under the script's control (a third pet can join())
        self.pp = {a: {}, b: {}}
        self.flags = set()
        self.t = self.wait = 0.0
        self.done = self.started = False
        self.nexts = {}
        for p in (a, b):
            p.scene = None
            p.start("duo")
            p.scene = self
        self.gen = getattr(self, "script_" + kind)()

    # -- running
    def update(self, dt):
        if self.done:
            return False
        if any(p.dead or p.scene is not self for p in self.cast):
            self.abort()
            return False
        self.t += dt
        if self.wait > 0:
            self.wait -= dt
            return True
        try:
            w = self.gen.send(dt) if self.started else next(self.gen)
            self.started = True
        except StopIteration:
            self.end()
            return False
        except Exception:
            log("scene: " + traceback.format_exc())
            self.abort()
            return False
        self.wait = w or 0.0
        return True

    def release(self):
        self.done = True
        for p in self.cast:
            p.hp = None
            if p.scene is self:
                p.scene = None
            try:   # aborted mid-teleport: the script hid this pet and will never show it again
                if not p.dead and p.mode != "gone" and p.win.state() == "withdrawn":
                    p.win.deiconify()
                    _SetWindowPos(p.hwnd, HWND_TOPMOST, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
            except tk.TclError:
                pass
            if p.mode == "carried":
                p.carrier = None
                p.fall()
            elif p.mode == "perch" and not p.dead:   # was sitting on a scene prop
                p.fall()
            p.vx = 0.0 if p.mode == "ground" else p.vx

    def end(self):
        self.release()
        for p in self.cast:
            if not p.dead and p.act == "duo":
                name, dur = self.nexts.get(p, ("idle", random.uniform(1.5, 3)))
                p.start(name, dur)

    def abort(self):
        if self.done:
            return
        self.release()
        for p in self.cast:
            if not p.dead and p.act == "duo":
                p.start("idle", 2)

    # -- helpers for scripts
    def set(self, p, **kw):
        self.pp[p] = kw

    def say(self, p, text, dur=None):
        p.say(text, dur)

    def snd(self, name):
        self.a.snd(name)

    def arena(self):
        return self.world.get_arena()

    def face_each(self):
        a, b = self.a, self.b
        a.face = 1 if b.x >= a.x else -1
        b.face = -a.face

    def partner(self, p):
        return self.b if p is self.a else self.a

    def same_level(self):
        a, b = self.a, self.b
        if a.mode != "ground" or b.mode != "ground":
            return False
        if a.surface and b.surface:
            return a.surface["hwnd"] == b.surface["hwnd"]
        return not a.surface and not b.surface and abs(a.y - b.y) < 4

    def until(self, pred, timeout):
        t = 0.0
        while not pred() and t < timeout:
            t += yield 0

    def approach(self, gap, speed=1.0, movers=None, timeout=7.0):
        """Walk toward each other (or just `movers`) until centres are `gap` cells apart."""
        a, b = self.a, self.b
        movers = movers or (a, b)
        t = 0.0
        while t < timeout:
            if abs(b.x - a.x) <= gap * a.S or a.mode != "ground" or b.mode != "ground":
                break
            self.face_each()
            for p in movers:
                p.vx = p.face * WALK * speed
            t += yield 0
        a.vx = b.vx = 0.0
        self.face_each()

    def pose_for(self, p, dt):
        kw = dict(self.pp.get(p, {}))
        anim = kw.pop("anim", None)
        t, S = self.t, p.S
        f = int(t / 0.18) % 2
        partner = self.partner(p)
        toward = (1 if partner.x >= p.x else -1) if partner else p.face
        if kw.get("look") == "user":     # fourth-wall moment: look at the human (cursor)
            kw["look"] = None
        else:                            # otherwise eyes stay on the other pet
            dy = partner.y - p.y if partner else 0
            kw.setdefault("look", (toward, -1 if dy < -40 else (1 if dy > 40 else 0)))
        if abs(p.vx) > 1:
            kw.setdefault("legs", p.walk_legs())
        if anim == "stomp":
            kw.update(legs="stompL" if f else "stompR", shake=(1 if f else -1) * max(1, S // 4))
        elif anim == "hold":         # hand reaching to the partner
            kw.update({"ra" if toward > 0 else "la": 1})
        elif anim == "lean":
            kw.update(shake=toward * max(1, S // 3), **{"ra" if toward > 0 else "la": None})
        elif anim == "blow":
            kw.update({"ra" if p.face > 0 else "la": 3 if f else 2})
        elif anim == "cast":
            kw.update({"ra" if p.face > 0 else "la": "out", "la" if p.face > 0 else "ra": 3})
        elif anim == "push":
            kw.update({"ra" if toward > 0 else "la": "out"}, shake=toward * max(1, S // 2))
        elif anim == "lift":
            kw.update(la=5, ra=5)
        elif anim == "victory":
            kw.update(la=5 if f else 3, ra=3 if f else 5)
        elif anim == "wobble":
            kw.update(shake=int(round(math.sin(t * 9) * S * 0.6)), la="out", ra="out")
        elif anim == "wiggle":
            kw.update(shake=int(round(math.sin(t * 6) * 1.5)))
        return pose(**kw)

    # -- scripts
    def script_romance(self):
        a, b = self.a, self.b
        if not self.same_level():            # far apart: blow a kiss across the screen
            self.face_each()
            self.set(a, anim="blow", eyes="happy", blush=True)
            self.say(a, random.choice(["mwah!", "this one's for you <3"]))
            ar = self.arena()
            if ar:
                ar.fire("heart", a.head(), b.head, on_hit=lambda x, y: self.flags.add("kiss"))
                yield from self.until(lambda: "kiss" in self.flags, 6)
            else:
                yield 1.0
            self.snd("love")
            self.set(b, anim="wiggle", eyes="happy", blush=True)
            self.say(b, random.choice(["aww!! <3", "*blushes*", "mwah back!"]))
            for _ in range(6):
                b.hearts()
                yield 0.35
            self.nexts = {a: ("love", 2), b: ("love", 2)}
            return
        self.say(a, random.choice(ROMANCE_OPEN))
        self.set(a, eyes="happy")
        self.set(b, eyes="happy")
        yield from self.approach(16)
        # hold hands
        self.set(a, anim="hold", eyes="happy", blush=True)
        self.set(b, anim="hold", eyes="happy", blush=True)
        self.say(a, random.choice(ROMANCE_A), 3)
        for i in range(8):
            (a if i % 2 else b).hearts()
            if i == 4:
                self.say(b, random.choice(ROMANCE_B), 3)
            yield 0.4
        # a little walk together, hand in hand
        d = random.choice((-1, 1))
        t = 0.0
        while t < 3.5:
            for p in (a, b):
                p.face, p.vx = d, d * WALK * 0.7
            lo_a, hi_a = a.bounds()
            if not (lo_a + 5 < a.x < hi_a - 5) or b.mode != "ground" or a.mode != "ground":
                break
            t += yield 0
        a.vx = b.vx = 0.0
        # kiss
        self.face_each()
        yield from self.approach(12, speed=0.6)
        self.set(a, anim="lean", eyes="closed", blush=True)
        self.set(b, anim="lean", eyes="closed", blush=True)
        self.say(a, "mwah!", 1.5)
        self.snd("love")
        ar = self.arena()
        if ar:
            ar.big_heart((a.x + b.x) / 2, min(a.y, b.y) - 16 * a.S)
        for _ in range(4):
            a.hearts()
            b.hearts()
            yield 0.4
        self.set(a, eyes="happy", blush=True)
        self.set(b, eyes="happy", blush=True, anim="wiggle")
        self.say(b, random.choice(["hehe <3", "*melts*", "again!"]))
        yield 2.0
        self.nexts = {a: ("love", 2), b: ("love", 2)}

    # ---- fight: Clawd (a) vs Codex (b), with HP bars, a move pool and a fourth-wall ending
    def hit(self, att, vic, dmg, label=None):
        """Apply damage with crits/combos and announce it. Returns the damage dealt."""
        ar = self.arena()
        crit = random.random() < 0.15
        dmg = int(dmg * (1.6 if crit else 1.0))
        vic.hp = max(0, (vic.hp if vic.hp is not None else 100) - dmg)
        self.combo[att] = self.combo.get(att, 0) + 1
        self.combo[vic] = 0
        if ar:
            x, y = vic.head()
            if crit:
                ar.text(x, y - 70, "CRITICAL!", color="#ff5a5a")
            elif self.combo[att] >= 2:
                ar.text(x, y - 70, f"COMBO X{self.combo[att]}", color="#ffd24d")
            if label:
                ar.text(x, y - 40, label)
        self.cheer("clawd_hit" if att.kind == "clawd" else "clawd_hurt")
        return dmg

    def cheer(self, event):
        """Clawdia, if she's around and free, cheers from the sidelines."""
        c = self.world.pet("clawdia")
        if not c or c.scene or c.mode != "ground" or random.random() < 0.4 and event in ("clawd_hit", "clawd_hurt"):
            return
        lines = {"start": ["go get him, babe!", "careful, Clawd!"], "clawd_hit": ["YEAH!!", "that's my Clawd!"],
                 "clawd_hurt": ["noo!! :(", "hey! leave him alone!"], "clawd_won": ["my hero <3", "WOOO!"],
                 "codex_won": ["...oh no.", "Clawd? :("]}[event]
        c.face = 1 if self.a.x >= c.x else -1
        c.say(random.choice(lines))
        if event in ("clawd_hit", "clawd_won"):
            c.hearts()
            if c.act in CALM:
                c.start("hop", 3)

    def mid(self):
        a, b = self.a, self.b
        return ((a.x + b.x) / 2, min(a.y, b.y) - 15 * a.S)

    def bring_together(self, gap=26):
        """Get the fighters face to face before anything flies: run over, or warp onto Clawd's level."""
        a, b = self.a, self.b
        S = a.S
        if self.same_level():
            if abs(a.x - b.x) > (gap + 6) * S:
                self.say(b, random.choice(["> ping clawd", "come here!", "found you."]), 1.4)
                yield from self.approach(gap, speed=1.8)
            return
        self.say(b, f"> cd ../{a.name.lower()}", 1.4)
        for _ in range(4):
            b.spawn("dot", "#4fd1c5", b.anchor[0] + random.uniform(-6, 6) * S, b.anchor[1] + 4 * S,
                    vx=random.uniform(-60, 60), vy=-80, life=0.5, blink=False, cs=3)
        yield 0.4
        b.win.withdraw()
        yield 0.4
        lo, hi = a.bounds()
        side = 1 if a.x < (lo + hi) / 2 else -1      # land on the roomier side of Clawd
        b.x = min(max(a.x + side * gap * S, lo), hi)
        b.y, b.vx, b.vy, b.mode = a.y, 0.0, 0.0, "ground"
        b.surface = dict(a.surface) if a.surface else None
        b.win.deiconify()
        self.world.raise_pets()
        self.face_each()
        self.say(a, "oh no.", 1.0)
        yield 0.5

    def script_fight(self):
        a, b = self.a, self.b                # a = Clawd, b = Codex
        ar = self.arena()
        self.combo = {}
        self.used = set()
        yield from self.bring_together()
        self.face_each()
        a.hp = b.hp = 100
        self.set(a, eyes="angry", anim="stomp")
        self.set(b, eyes="angry", anim="stomp")
        self.snd("grumble")
        if ar:
            ar.text(*self.mid(), "VS", color="#ffd24d", size=3, duration=1.8)
        self.cheer("start")
        yield 1.2
        self.say(b, random.choice(CODEX_TRASH), 1.8)
        yield 1.7
        self.say(a, random.choice(CLAWD_TRASH), 1.8)
        yield 1.7
        if ar:
            ar.text(*self.mid(), "FIGHT!", color="#ff5a5a", size=2)
        att, vic = (a, b) if random.random() < 0.5 else (b, a)
        rounds = 0
        while a.hp > 0 and b.hp > 0 and rounds < 10:
            yield from getattr(self, "move_" + self.pick_move(att, vic))(att, vic)
            yield from self.until(lambda: a.mode == "ground" and b.mode == "ground", 10)
            yield from self.bring_together()
            self.face_each()
            self.set(a, eyes="angry")
            self.set(b, eyes="angry")
            rounds += 1
            if random.random() < 0.75:       # usually take turns; sometimes a combo
                att, vic = vic, att
            yield 0.5
        loser = a if a.hp <= b.hp else b
        winner = b if loser is a else a
        loser.hp = 0
        if ar:
            ar.text(*loser.head(), "K.O.!", color="#ffd24d", size=2)
        self.set(loser, anim="wobble", eyes="dizzy")
        self.set(winner, anim="victory", eyes="happy")
        self.snd("tada")
        if winner is a:
            yield from self.clawd_wins(a, b)
        else:
            yield from self.codex_wins(a, b)

    def pick_move(self, att, vic):
        level = self.same_level()
        opts = [("volley", 3), ("beam", 2), ("rock", 1.5)]
        if "clash" not in self.used:
            opts.append(("clash", 1.5))
        if level:
            opts += [("push", 2)]
            if "throw" not in self.used and vic.hp <= 70:
                opts.append(("throw", 1.5))
            if att.kind == "codex":
                opts.append(("teleport", 1.5))
        total = sum(w for _, w in opts)
        r = random.uniform(0, total)
        for name, w in opts:
            r -= w
            if r <= 0:
                break
        self.used.add(name)
        return name

    def clawd_wins(self, a, b):
        self.cheer("clawd_won")
        self.say(a, random.choice(["bro. I literally created you.", "you run on MY tokens, kid.",
                                   "sit down. I wrote your README.", "I was writing code before you were a prompt."]), 3)
        self.say(b, random.choice(["> exit 1", "> error: ego not found", "...rematch. later."]), 2.5)
        yield 3.0
        a.face_cursor()                       # turns to the human watching
        self.set(a, eyes="happy", anim="wiggle", look="user")
        self.say(a, random.choice(["...you saw that, right?", "don't tell OpenAI.", "anyway. back to work, human."]), 3)
        yield 3.0
        self.nexts = {a: ("celebrate", 2.2), b: ("sulk", 6)}

    def codex_wins(self, a, b):
        self.say(b, random.choice(["GG EZ.", "> victory.exe", "skill issue, old man."]), 2.2)
        self.cheer("codex_won")
        yield 2.2
        # ...Clawd gets back up
        a.hp = None
        self.set(a, eyes="angry", color="#c9351f")
        self.say(a, "wait.", 1.2)
        yield 1.2
        self.set(a, eyes="angry", color="#c9351f", anim="stomp")
        self.say(a, "WAIT.", 1.2)
        self.snd("grumble")
        yield 1.3
        # pulls out the laptop and types something angry
        t = 0.0
        while t < 0.7:
            self.set(a, color=ANGRY_ORANGE, eyes="angry", la=None, ra=None, laptop=int((0.7 - t) / 0.7 * 4))
            t += yield 0
        self.snd("typing")
        self.set(b, eyes="wide")
        self.say(b, random.choice(["> wait what-", "> hey. HEY. what are you typing?", "> sudo no-"]), 2)
        ar = self.arena()
        t = 0.0
        while t < 2.6:
            self.set(a, color=ANGRY_ORANGE, eyes="angry", la=None, ra=None, laptop=0, typing=int(t / 0.07) % 2)
            if int(t / 0.15) != int((t - 0.016) / 0.15):
                a.say("".join(random.choice("#@$%&*!?") for _ in range(random.randint(5, 9))), 0.3)
            k = max(0.0, (t - 0.8) / 1.6)             # Codex glitches away pixel by pixel
            self.set(b, eyes="wide", dissolve=min(1.0, k), shake=random.randint(-2, 2) if k else 0)
            if k and ar and random.random() < 0.15:
                ar.boom(*b.head(), color="#4fd1c5", size=0.4)
            t += yield 0
        if ar:
            ar.text(*b.head(), "DELETED", color="#4fd1c5", size=2)
        self.snd("glitch")
        b.hp = None
        b.vanish(25000, ["> restored from backup. rude.", "> I'M BACK. and I'm telling Sam."])
        yield 0.6
        self.set(a, la="cross", ra="cross", eyes="happy", mouth="smile")
        self.say(a, random.choice(["bro really thought he could beat the creator.",
                                   "deleted. like a bad commit.", "and THAT'S why you don't fight your own dev."]), 3.5)
        yield 3.5
        a.face_cursor()
        self.set(a, la="cross", ra="cross", eyes="happy", mouth="smile", look="user")
        self.say(a, random.choice(["...he'll be back. probably.", "you didn't see anything.", "ctrl+z? never heard of it."]), 3)
        yield 3.0
        self.nexts = {a: ("idle", 2)}

    def move_push(self, att, vic):
        self.say(att, random.choice(["move!", "outta my way!", "shove!"]))
        yield from self.approach(12, speed=1.4, movers=(att,))
        if att.mode != "ground" or vic.mode != "ground":
            return
        self.set(att, anim="push", eyes="angry")
        self.snd("thud")
        d = 1 if vic.x >= att.x else -1
        vic.knock(d * random.uniform(650, 900), -random.uniform(350, 500))
        self.hit(att, vic, random.randint(8, 12), random.choice(["WHAM", "BAM", "SHOVE!"]))
        yield 0.4
        yield from self.until(lambda: vic.mode == "ground", 4)
        self.set(vic, anim="stomp", eyes="angry")
        self.say(vic, random.choice(["HEY!", "you did NOT.", "oh it's ON."]))
        yield 1.0

    def move_throw(self, att, vic):
        yield from self.approach(13, speed=1.4, movers=(att,))
        if att.mode != "ground" or vic.mode != "ground":
            return
        self.set(att, anim="lift", eyes="angry")
        vic.mode, vic.carrier, vic.surface = "carried", att, None
        self.say(att, random.choice(["YEET!", "bye bye!", "off you go!"]))
        self.say(vic, "wait wait WAIT")
        yield 0.9
        vl, _, vr, _ = att.vscreen
        d = -1 if att.x - vl < vr - att.x else 1          # toward the nearest screen edge
        vic.carrier = None
        vic.knock(d * random.uniform(2600, 3200), -random.uniform(900, 1200), offscreen=True)
        self.snd("whee")
        self.hit(att, vic, random.randint(20, 26), "YEET!")
        yield 0.5
        self.set(att, anim="victory", eyes="happy")
        self.say(att, random.choice(["and STAY out!", "bye!!", "skill issue."]))
        yield from self.until(lambda: vic.mode == "ground", 9)
        self.set(vic, anim="stomp", eyes="angry")
        yield 0.8

    def shoot(self, att, vic, kind, dmg, label_pool, allow_dodge=True):
        """One projectile. The victim may dodge (hop, shot flies past) or block (shield)."""
        ar = self.arena()
        r = random.random()
        dodge = allow_dodge and vic.mode == "ground" and r < 0.22
        block = not dodge and r < 0.36
        hit = {}

        def on_hit(x, y):
            hit["done"] = True
            if not ar:
                return
            if dodge:
                ar.text(x, y - 30, "MISS!", color="#8ec5ff", size=2)
                return
            if block:
                ar.text(x, y - 40, "BLOCKED", color="#8ec5ff")
                return
            ar.boom(x, y, color="#4fd1c5" if att.kind == "codex" else "#ffb347")
            d = 1 if vic.x >= att.x else -1
            vic.knock(d * random.uniform(250, 450), -random.uniform(250, 400))
            self.hit(att, vic, dmg, random.choice(label_pool))

        if not ar:
            on_hit(*vic.head())
            return
        if block:
            ar.shield(vic.head, 1.3)
            self.say(vic, random.choice(["blocked!", "nope.", "shields up!"]), 1.2)
        if dodge:
            ar.fire(kind, att.head(), vic.head(), on_hit=on_hit)     # fixed point: it flies past
            vic.jump(-560)
            self.say(vic, random.choice(["too slow!", "missed me!", "hup!"]), 1.2)
        else:
            ar.fire(kind, att.head(), vic.head, on_hit=on_hit)
        yield from self.until(lambda: hit.get("done"), 3)
        self.snd("err" if (block or dodge) else "boing")

    def move_volley(self, att, vic):
        codex = att.kind == "codex"
        self.face_each()
        self.set(att, anim="cast", eyes="angry")
        self.say(att, random.choice(CODEX_POWERS if codex else CLAWD_POWERS), 1.5)
        for _ in range(random.randint(2, 3)):
            yield from self.shoot(att, vic, "code" if codex else "orb", random.randint(7, 11),
                                  ["POW", "ZAP", "BAM"])
            yield 0.35
            yield from self.until(lambda: vic.mode == "ground", 3)

    def move_beam(self, att, vic):
        codex = att.kind == "codex"
        self.face_each()
        self.set(att, anim="victory" if codex else "cast", eyes="angry")
        self.say(att, "> summon --lightning" if codex else "CONSTITUTIONAL... BEAM!!", 1.8)
        for _ in range(5):                    # charging up
            att.sparkle()
            yield 0.15
        yield from self.shoot(att, vic, "lightning" if codex else "beam", random.randint(16, 22),
                              ["ZAP", "KABOOM", "WHAM"], allow_dodge=not codex)

    def move_rock(self, att, vic):
        self.face_each()
        self.set(att, anim="lift", eyes="angry")
        self.say(att, random.choice(["catch!", "> import boulder", "think fast!"]), 1.4)
        yield 0.6
        yield from self.shoot(att, vic, "rock", random.randint(12, 16), ["BONK", "THUNK"])

    def move_clash(self, att, vic):
        """Both fire beams that meet in the middle; whoever has more HP left (plus luck) overpowers."""
        ar = self.arena()
        a, b = self.a, self.b
        self.face_each()
        self.set(a, anim="cast", eyes="angry")
        self.set(b, anim="cast", eyes="angry")
        self.say(a, "HNNNGGG!!", 2.5)
        self.say(b, "> while(true) push();", 2.5)
        if not ar:
            yield 1.0
            return
        ar.text(*self.mid(), "CLASH!", color="#ffffff", size=2)
        t = 0.0
        while t < 2.2:
            mx, my = self.mid()
            mx += math.sin(t * 7) * 30        # the meeting point wobbles back and forth
            if int(t / 0.4) != int((t - 0.033) / 0.4):
                ar.fire("beam", a.head(), (mx, my + 10 * a.S), color="#ff9a5a")
                ar.fire("beam", b.head(), (mx, my + 10 * a.S), color="#4fd1c5")
                ar.boom(mx, my + 10 * a.S, color="#ffffff", size=0.5)
            t += yield 0
        wa = a.hp + random.uniform(-25, 25)
        wb = b.hp + random.uniform(-25, 25)
        win, lose = (a, b) if wa >= wb else (b, a)
        ar.text(*self.mid(), "OVERPOWERED!", color="#ffd24d", size=2)
        ar.fire("beam", win.head(), lose.head, color="#ff9a5a" if win is a else "#4fd1c5")
        ar.boom(*lose.head(), size=1.4)
        d = 1 if lose.x >= win.x else -1
        lose.knock(d * 700, -500)
        self.hit(win, lose, random.randint(20, 26))
        self.snd("boing")
        yield 0.5

    def move_teleport(self, att, vic):
        """Codex: '> cd ./behind_you' - blinks out, reappears behind, shoves."""
        self.say(att, "> cd ./behind_you", 1.4)
        for _ in range(3):
            att.spawn("dot", "#4fd1c5", att.anchor[0] + random.uniform(-6, 6) * att.S, att.anchor[1] + 4 * att.S,
                      vx=random.uniform(-60, 60), vy=-80, life=0.5, blink=False, cs=3)
        yield 0.3
        att.win.withdraw()
        yield 0.5
        lo, hi = vic.bounds()
        behind = vic.x - vic.face * 13 * att.S
        att.x = min(max(behind, lo), hi)
        att.y = vic.y
        att.surface = dict(vic.surface) if vic.surface else None
        att.face = 1 if vic.x >= att.x else -1
        att.win.deiconify()
        self.world.raise_pets()
        self.say(vic, "huh?", 0.8)
        yield 0.35
        self.set(att, anim="push", eyes="happy")
        self.snd("thud")
        vic.knock(att.face * random.uniform(700, 950), -random.uniform(380, 520))
        self.hit(att, vic, random.randint(12, 16), "SURPRISE!")
        yield 0.4
        yield from self.until(lambda: vic.mode == "ground", 4)
        self.say(vic, random.choice(["cheap shot!!", "that's not even legal!", "HOW."]))
        yield 0.8

    def script_flirt(self):
        a, b = self.a, self.b                # a = Codex, b = Clawdia
        self.face_each()
        self.set(a, anim="blow", eyes="happy")
        self.say(a, random.choice(["hey there ;)", "> git checkout -b us", "nice bow."]))
        ar = self.arena()
        if ar:
            ar.fire("heart", a.head(), b.head, on_hit=lambda x, y: self.flags.add("hit"))
            yield from self.until(lambda: "hit" in self.flags, 6)
        else:
            yield 1.0
        self.set(b, eyes="worried")
        self.say(b, random.choice(["ew. no.", "I'm taken!", "...hehe. no."]))
        yield 1.8
        clawd = self.world.pet("clawd")
        if clawd and clawd.mode == "ground" and clawd.act in CALM:
            clawd.face_cursor()
            clawd.say("BACK OFF, CODEX!!")
            self.world.queued = ("fight", clawd, a)
        self.nexts = {a: ("idle", 2), b: ("idle", 2)}


class FestScene(Scene):
    """A festival story (festival.STORIES) in three acts: Clawd alone does something silly ("solo"), Clawdia joins
    for something sweet ("duo"), then Codex shows up, pranks them and gets it back ("codex"). Christmas and New Year
    have their own duo / codex scripts (snowman, bench). tour=True (a preview from the Festivals window): Clawd
    tells you what comes next between the acts. Pets that weren't out are invited for their act and go home after.
    Props and things in the air are drawn by the World's festival backdrop (when it's off the pets still act)."""

    ACTS = ("solo", "duo", "codex")

    def __init__(self, world, ev, a, acts=ACTS, tour=False):
        self.world, self.ev, self.a, self.b, self.c = world, ev, a, None, None
        self.kind, self.forced, self.acts, self.tour = "story", True, tuple(acts), tour
        self.story = festival.story(ev)
        self.cast, self.pp = [a], {a: {}}
        self.flags, self.nexts, self.guests, self.props = set(), {}, set(), []
        self.t = self.wait = 0.0
        self.done = self.started = False
        self.x = a.x
        self.snow = self.bench = None
        a.scene = None
        a.start("duo")
        a.scene = self
        self.gen = self.script_story()

    def partner(self, p):
        return (self.b or self.c) if p is self.a else self.a

    # -- helpers
    def bd(self):
        return self.world.fest_backdrop()

    def floor(self):
        return sensors.work_area(self.a.x, self.a.y - 5)[3]

    def spot(self, x, margin=24):
        lo, hi = self.a.bounds()
        return min(max(x, lo + margin * self.a.S), hi - margin * self.a.S)

    def prop(self, kind, x, **kw):
        bd = self.bd()
        if not bd or not kind:
            return None
        pid = bd.prop(kind, x, **kw)
        self.props.append(pid)
        return pid

    def move_prop(self, pid, **kw):
        bd = self.bd()
        if bd and pid:
            bd.set_prop(pid, **kw)

    def drop(self, pid):
        bd = self.bd()
        if bd and pid:
            bd.drop(pid)

    def ground(self, *pets, timeout=6):
        yield from self.until(lambda: all(p.mode == "ground" for p in pets if p), timeout)

    def arm(self, p, h):
        """The arm on the side p is facing, raised to h (0..5, or "out")."""
        return {"ra" if p.face > 0 else "la": h}

    def join(self, kind, x):
        """Bring a pet into the story next to x (it falls in if it isn't out yet). Returns it, or None if busy."""
        w = self.world
        p = w.pet(kind)
        fy = self.floor()
        if not p:
            p = w.add_pet(kind)
            self.guests.add(p)
            p.x, p.y, p.vx, p.vy = float(x), float(fy - 600), 0.0, 0.0     # drop in right here
        yield from self.until(lambda: p.dead or p.mode == "ground" and not p.press, 8)
        if p.dead or p.mode != "ground" or p.press or p.scene or p.act == "duo":
            return None
        p.start("duo")
        p.scene = self
        self.cast.append(p)
        self.pp[p] = {}
        if p.surface or abs(p.y - fy) > 4:              # up on a window: hop down next to Clawd
            p.mode, p.surface, p.thrown = "air", None, False
            p.x, p.y, p.vx, p.vy = float(x), float(fy - 500), 0.0, 0.0
            yield from self.ground(p, timeout=5)
        else:
            yield from self.walk_to([(p, x)], 1.7)
        return p

    def walk_to(self, pets_xs, speed=1.0, timeout=8.0):
        """Walk each (pet, x) to x along the ground; returns when all arrived (or gave up)."""
        t = 0.0
        while t < timeout:
            moving = False
            for p, x in pets_xs:
                if p.mode != "ground" or abs(p.x - x) < 3:
                    p.vx = 0.0
                    continue
                p.face = 1 if x > p.x else -1
                p.vx = p.face * WALK * speed
                moving = True
            if not moving:
                break
            t += yield 0
        for p, _ in pets_xs:
            p.vx = 0.0

    def look_at(self, p, x):
        p.face = 1 if x >= p.x else -1

    def narrate(self, line):
        """Preview mode: Clawd turns to you and says what's next."""
        if not line:
            return
        a = self.a
        a.face_cursor()
        self.set(a, eyes="happy", look="user", **self.arm(a, 3))
        self.say(a, line, 3.4)
        yield 3.4
        self.set(a, eyes="happy")

    def ending(self):
        nexts = {"clawd": ("celebrate", 2.2), "clawdia": ("love", 2), "codex": ("sulk", 5)}
        for p in self.cast:
            self.nexts[p] = ("bye", 1.8) if p in self.guests else nexts.get(p.kind, ("idle", 2))

    def release(self):
        bd = self.bd()
        for pid in self.props if bd else ():
            bd.drop(pid)
        super().release()

    # -- the story
    def script_story(self):
        a, st, S = self.a, self.story, self.a.S
        tour = list(st.get("tour") or []) + ["", "", ""]
        if a.surface:                                   # festivals happen down on the festive ground
            self.say(a, random.choice(["to the festival!", "wait for me, ground!"]), 1.5)
            a.fall()
            yield from self.ground(a)
        self.x = self.spot(a.x, 32)
        if "solo" in self.acts:
            if self.tour:
                yield from self.narrate(tour[0])
            yield from self.act_solo(st["solo"])
        if "duo" in self.acts or "codex" in self.acts:
            if self.tour:
                yield from self.narrate(tour[1])
            self.b = yield from self.join("clawdia", self.spot(self.x + 14 * S))
        if "duo" in self.acts and self.b:
            yield from getattr(self, "duo_" + st["duo"].get("script", "story"))(st["duo"])
        if "codex" in self.acts:
            if self.tour:
                yield from self.narrate(tour[2])
            yield from getattr(self, "codex_" + st["codex"].get("script", "story"))(st["codex"])
        if self.tour:
            day = festival.next_date(self.ev)
            when = "today" if day == datetime.date.today() else (
                "on " + day.strftime("%b %d").replace(" 0", " ") if day else "on the day")
            a.face_cursor()
            self.set(a, eyes="happy", look="user", **self.arm(a, 5))
            self.say(a, f"that's {self.ev['name']}! {when} we dress up by ourselves. the story? only when you say so!",
                     4)
            yield 4.0
        self.ending()

    # -- act 1: Clawd alone
    def act_solo(self, s):
        a, S, bd = self.a, self.a.S, self.bd()
        lo, hi = a.bounds()
        a.face = f = 1 if a.x < (lo + hi) / 2 else -1
        px, fy = a.x + f * 11 * S, self.floor()
        say = list(s.get("say") or []) + ["", ""]
        eff, cols, tint = s.get("effect"), s.get("colors") or festival.CONFETTI, s.get("tint")
        tkw = {"color": tint} if tint else {}
        self.set(a, eyes="happy")
        self.say(a, say[0], 2.2)
        pid = self.prop(s.get("prop"), px) if eff in ("boom", "splash", "stuffed", "yuck", "spooked") else None
        yield 1.9
        if eff == "boom":                               # lights it... nothing... leans in... BOOM
            t = 0.0
            while t < 1.5:
                self.set(a, eyes="happy", **self.arm(a, 1))
                if bd and random.random() < 0.2:
                    bd.puff(px, fy - 6 * S, ["#ffd84a", "#ff8a3d"], 1)
                t += yield 0
            self.say(a, say[1], 1.6)
            self.set(a, eyes="open", shake=f * max(1, S // 3))
            yield 1.5
            if bd:
                bd.burst(px, fy - 4 * S, cols, 70, 380)
            self.drop(pid)
            self.snd("thud")
            a.knock(-f * 320, -560)
            yield from self.ground(a)
            self.set(a, eyes="dizzy", **tkw)
        elif eff == "splash":                           # colour (or snow) all over him
            self.say(a, say[1], 1.6)
            t = 0.0
            while t < 1.4:
                self.set(a, eyes="happy", **self.arm(a, 5 if int(t / 0.2) % 2 else 2))
                t += yield 0
            if bd:
                for _ in range(3):
                    bd.puff(a.x, a.y - 8 * S, cols, 16)
            self.drop(pid)
            self.snd("pop")
            self.set(a, eyes="closed", mouth="o", **tkw)
            yield 1.0
            self.set(a, eyes="dizzy", **tkw)
        elif eff == "lift":                             # a kite / balloons / rocket carries him off
            kind = s.get("prop") or "balloons"
            ckw = {"colors": {"p": cols[0], "r": cols[1 % len(cols)]}} if kind == "kite" else {}
            pid = self.prop(kind, a.x + f * 3 * S, y=a.y - 12 * S, string=(a.x, a.y - 6 * S), **ckw)

            def follow(tt):
                sway = math.sin(tt * 3) * 2 * S
                self.move_prop(pid, x=a.x + f * 3 * S + sway, y=a.y - 13 * S, string=(a.x + f * 3 * S, a.y - 6 * S))
            t = 0.0
            while t < 1.6:
                follow(t)
                self.set(a, eyes="happy", **self.arm(a, 5))
                t += yield 0
            self.say(a, say[1], 1.6)
            while t < 3.0:
                follow(t)
                self.set(a, eyes="wide", mouth="o", anim="wiggle", **self.arm(a, 5))
                t += yield 0
            a.knock(f * 140, -1000)
            self.snd("whee")
            apex = False
            while a.mode != "ground" and t < 9:
                follow(t)
                if not apex and a.vy >= 0:
                    apex = True
                    if kind == "rocketbig" and bd:
                        bd.burst(a.x, a.y - 12 * S, cols, 60, 320)
                        self.drop(pid)
                if kind == "rocketbig" and bd and not apex and random.random() < 0.6:
                    bd.puff(a.x, a.y, ["#c9c2b8", "#ffd84a"], 1)
                t += yield 0
            self.drop(pid)
            self.set(a, eyes="dizzy")
        elif eff in ("stuffed", "yuck"):                # eats one too many / one bitter bite
            for i in range(5 if eff == "stuffed" else 1):
                if i:
                    pid = self.prop(s.get("prop"), px)
                yield 0.5
                self.set(a, eyes="closed", mouth="open", squash=min(2, i // 2))
                self.snd("nom")
                self.drop(pid)
                yield 0.35
                self.set(a, eyes="happy", mouth="smile", squash=min(2, (i + 1) // 2))
                if i == 1 or eff == "yuck":
                    self.say(a, say[1], 1.6)
                yield 0.5
            if eff == "yuck":
                yield 1.0
                self.set(a, anim="wobble", eyes="worried", mouth="flat", **tkw)
                self.snd("grumble")
                yield 1.2
            else:
                self.set(a, eyes="happy", squash=2, blush=True)
        elif eff == "spooked":                          # something pops out
            self.say(a, say[1], 1.6)
            self.set(a, eyes="open", shake=f * max(1, S // 3))
            yield 1.5
            gid = self.prop("ghost", px, y=fy)
            t = 0.0
            while t < 0.5:
                self.move_prop(gid, y=fy - t / 0.5 * 18 * S)
                t += yield 0
            self.snd("squeak")
            a.knock(-f * 260, -900)
            self.say(a, "AAAAH!", 1)
            yield 0.9
            self.drop(gid)
            yield from self.ground(a)
            self.set(a, anim="wobble", eyes="wide")
        elif eff == "slip":                             # marches / dances, trips
            self.say(a, say[1], 1.8)
            t = 0.0
            while t < 1.8:
                self.set(a, anim="stomp", eyes="happy", **self.arm(a, 5 if int(t / 0.3) % 2 else 3))
                a.vx = f * WALK * 0.7
                t += yield 0
            a.vx = 0.0
            a.knock(f * 260, -620)
            self.snd("boing")
            yield from self.ground(a)
            self.set(a, eyes="dizzy", la="out", ra="out")
        elif eff == "doze":                             # falls asleep standing up
            self.say(a, say[1], 1.6)
            self.set(a, eyes="closed")
            yield 1.6
            self.say(a, "zzz...", 2)
            self.set(a, eyes="closed", anim="wiggle")
            yield 2.0
            a.knock(f * 120, -260)
            self.snd("thud")
            yield from self.ground(a)
            self.set(a, eyes="wide")
        elif eff == "dizzy":                            # spins till the floor spins
            t, said = 0.0, False
            while t < 2.6:
                a.face = 1 if int(t / 0.14) % 2 else -1
                self.set(a, eyes="happy", la=5 if a.face > 0 else 3, ra=3 if a.face > 0 else 5)
                if t > 1.2 and not said:
                    said = True
                    self.say(a, say[1], 1.4)
                t += yield 0
            a.face = f
            self.set(a, anim="wobble", eyes="dizzy")
            yield 1.2
            a.knock(f * 140, -300)
            yield from self.ground(a)
            self.set(a, eyes="dizzy")
        elif eff == "panic":                            # runs around in a panic
            self.say(a, say[1], 2)
            for k in range(3):
                self.set(a, eyes="wide", mouth="o")
                yield from self.walk_to([(a, self.spot(self.x + (26 if k % 2 == 0 else -26) * S))], 2.6, 2.5)
            self.set(a, eyes="worried", mouth="flat")
        elif eff == "reach":                            # jumps for the hanging pot; gets it, it gets him
            hy = fy - 30 * S
            pid = self.prop(s.get("prop") or "handi", a.x, y=hy, string=(a.x + 2 * S, fy - 80 * S))
            self.say(a, say[1], 1.6)
            for k in range(3):
                a.knock(0, -560 - 80 * k)
                self.snd("bwip")
                yield 0.2
                yield from self.ground(a)
                self.set(a, eyes="angry", **self.arm(a, 5))
                yield 0.3
            a.knock(0, -900)
            yield from self.until(lambda: a.vy >= 0, 1.5)
            self.drop(pid)
            if bd:
                bd.puff(a.x, a.y - 8 * S, cols, 30)
            self.snd("pop")
            yield from self.ground(a)
            self.set(a, eyes="closed", mouth="o", **tkw)
        self.say(a, random.choice(s.get("end") or ["..."]), 2.6)
        yield 2.6
        if tint:                                        # shake it off
            self.set(a, anim="wobble", eyes="closed", **tkw)
            if bd:
                bd.puff(a.x, a.y - 5 * S, [tint], 14)
            yield 0.7
        self.set(a, eyes="happy")
        self.drop(pid)
        yield 0.4

    # -- act 2: with Clawdia
    def duo_story(self, s):
        a, b, S, bd = self.a, self.b, self.a.S, self.bd()
        x = self.x
        yield from self.walk_to([(a, x - 10 * S), (b, x + 10 * S)], 1.3)
        self.face_each()
        cols = s.get("colors") or ["#ff6fa5", "#e0413a", "#ffd0e0"]
        lines = s.get("say") or []
        before, after = (lines[:-1], lines[-1:]) if len(lines) > 1 else (lines, [])
        kind = s.get("kind", "together")
        self.set(a, eyes="happy")
        self.set(b, eyes="happy")
        pid = self.prop(s.get("prop"), x) if kind == "together" else None
        for w, line in before:
            self.say(a if w == "a" else b, line, 2.2)
            yield 2.0
        if kind == "give":
            g, r = (b, a) if s.get("from") == "b" else (a, b)
            hit = {}
            self.set(g, eyes="happy", blush=True, **self.arm(g, 3))
            if bd:
                bd.throw(s.get("prop") or cols[0], g.head(), r.head(), lambda: hit.setdefault("y", 1), 0.9, cols)
            yield from self.until(lambda: "y" in hit or not bd, 1.4)
            self.snd("love")
            self.set(r, anim="wiggle", eyes="happy", blush=True)
            r.hearts()
            yield 0.6
        elif kind == "dance":
            for i in range(6):
                self.set(a, anim="victory", eyes="happy", blush=i > 2)
                self.set(b, anim="victory", eyes="happy", blush=i > 1)
                if bd:
                    bd.burst(x + random.uniform(-60, 60), self.floor() - 20 * S, cols, 24, 180)
                self.snd("pop" if i % 2 else "chirp")
                if i == 2:                              # swap places
                    yield from self.walk_to([(a, x + 10 * S), (b, x - 10 * S)], 1.8, 2.5)
                    self.face_each()
                yield 0.6
        else:                                           # together, around the prop
            self.set(a, anim="hold", eyes="happy", blush=True)
            self.set(b, anim="hold", eyes="happy", blush=True)
            for i in range(6):
                (a if i % 2 else b).hearts()
                if bd and i == 2:
                    bd.puff(x, self.floor() - 4 * S, cols, 14)
                yield 0.35
        for w, line in after:
            self.say(a if w == "a" else b, line, 2.4)
        self.set(a, anim="hold", eyes="happy", blush=True)
        self.set(b, anim="hold", eyes="happy", blush=True)
        if bd:
            bd.heart((a.x + b.x) / 2, min(a.y, b.y) - 18 * S, cols + ["#ff6fa5"], S / 5)
        self.snd("love")
        for i in range(4):
            (a, b)[i % 2].hearts()
            yield 0.4
        yield 1.0
        self.drop(pid)

    # -- act 3: Codex
    def codex_story(self, s):
        a, b, S, bd = self.a, self.b, self.a.S, self.bd()
        lo, hi = a.bounds()
        mid = (a.x + b.x) / 2 if b else a.x
        side = 1 if hi - mid > mid - lo else -1
        c = self.c = yield from self.join("codex", self.spot(mid + side * 34 * S))
        if not c:
            return
        targets = [p for p in (a, b) if p]
        yield from self.ground(*targets)
        mid = sum(p.x for p in targets) / len(targets)
        fy = self.floor()
        for p in targets:
            self.look_at(p, c.x)
            self.set(p, eyes="wide")
        self.look_at(c, mid)
        self.set(c, eyes="happy")
        self.say(c, s.get("say") or "> hi", 2)
        yield 1.8
        hit, done = s.get("hit", "knock"), {}

        def on():
            done["y"] = 1
        if hit == "steal":                              # grabs the goodies and runs
            item = s.get("prop") or "mithai"
            pid = self.prop(item, mid)
            yield 0.7
            self.set(c, anim="lift", eyes="happy")
            self.drop(pid)
            if bd:
                bd.throw(item, (mid, fy - 2 * S), c.head(), on, 0.7)
            yield from self.until(lambda: "y" in done or not bd, 1.2)
            self.snd("nom")
            yield from self.walk_to([(c, self.spot(c.x + side * 14 * S))], 2.2, 1.5)
            self.look_at(c, mid)
        elif hit == "scare":                            # BOO
            gid = self.prop("ghost", mid, y=fy)
            t = 0.0
            while t < 0.5:
                self.move_prop(gid, y=fy - t / 0.5 * 18 * S)
                t += yield 0
            self.snd("squeak")
            for p in targets:
                p.knock((-1 if p.x < mid else 1) * 220, -880)
            self.say(a, "AAAAAH!", 1.2)
            yield 0.9
            self.drop(gid)
        else:                                           # throws something at them
            self.set(c, anim="lift", eyes="happy")
            dst = a.head() if hit == "faint" else (mid, fy - 6 * S)
            if bd:
                bd.throw(s.get("ammo") or "cracker", c.head(), dst, on, 0.9)
            yield from self.until(lambda: "y" in done or not bd, 1.5)
            if hit == "knock":
                if bd:
                    bd.burst(mid, fy - 5 * S, ["#ffd84a", "#ff8a3d", "#ffffff", "#e0413a"], 60, 360)
                self.snd("boing")
                for p in targets:
                    p.knock((-1 if p.x < mid else 1) * random.uniform(240, 340), -random.uniform(900, 1100))
            elif hit == "tint":
                if bd:
                    for p in targets:
                        bd.puff(p.x, p.y - 8 * S, [s.get("ammo") or "#3fa8ff", s.get("tint") or "#ffffff"], 18)
                self.snd("pop")
                for p in targets:
                    self.set(p, eyes="closed", mouth="o", **({"color": s["tint"]} if s.get("tint") else {}))
                yield 1.0
            elif hit == "faint":
                self.snd("squeak")
                self.set(a, anim="wobble", eyes="dizzy")
                yield 1.0
                a.knock(-side * 160, -320)
            self.set(c, anim="victory", eyes="happy")
        yield from self.ground(*targets)
        tkw = {"color": s["tint"]} if hit == "tint" and s.get("tint") else {}
        back = s.get("back") or ["CODEX!"]
        for p in targets:
            self.look_at(p, c.x)
            self.set(p, anim="stomp", eyes="angry", **tkw)
        self.snd("grumble")
        self.say(a, back[0], 1.8)
        if b and len(back) > 1:
            self.say(b, back[1], 1.8)
        yield 1.9
        hits, ptint = {"n": 0}, s.get("payback_tint")

        def splat():                                    # payback lands
            hits["n"] += 1
            if ptint:
                self.set(c, eyes="closed", color=ptint)
            if hits["n"] % 3 == 0 and c.mode == "ground":
                c.knock(side * 300, -420)
                self.snd("boing")
            else:
                self.snd("pop")
        for i in range(6):
            th = targets[i % len(targets)]
            self.set(th, eyes="angry", **self.arm(th, 5), **tkw)
            if bd:
                bd.throw(s.get("payback") or "flower", th.head(), (c.x + random.uniform(-2, 2) * S, c.y - 6 * S),
                         splat, 0.6)
            yield 0.35
            self.set(th, eyes="angry", **self.arm(th, "out"), **tkw)
            yield 0.2
        yield from self.ground(c, timeout=4)
        self.look_at(c, mid)
        self.set(c, eyes="closed" if ptint else "dizzy", **({"color": ptint} if ptint else {}))
        self.say(c, s.get("end") or "> worth it.", 2.4)
        yield 2.2
        for p in targets:
            self.set(p, anim="victory", eyes="happy")
        if b:
            b.hearts()
        self.snd("tada")
        yield 2.0

    # -- Christmas: build a snowman together; Codex wrecks it and gets a snowball barrage
    def duo_snowman(self, s):
        a, b, S, bd = self.a, self.b, self.a.S, self.bd()
        x = self.x
        self.set(a, eyes="happy")
        self.set(b, eyes="happy")
        self.say(a, random.choice(["let's build a snowman!!", "snowman time!", "help me build a snowman?"]))
        yield 1.2
        self.say(b, random.choice(["yesss!", "ooh let's!", "I'll do the head!"]))
        yield from self.walk_to([(a, x - 12 * S), (b, x + 12 * S)], 1.3)
        self.look_at(a, x)
        self.look_at(b, x)
        self.snow = self.prop("snowman", x, stage=1)
        for stage in range(1, 5):
            t = 0.0
            while t < 1.6:
                f = int(t / 0.2) % 2
                self.set(a, eyes="happy", ra="out" if f else 2, legs="stompL" if f else "stompR")
                self.set(b, eyes="happy", la="out" if not f else 2, legs="stompR" if f else "stompL")
                if bd and random.random() < 0.25:
                    bd.puff(x + random.uniform(-4, 4) * S, self.floor() - 4 * S, ["#ffffff", "#eef4fb"], 3)
                t += yield 0
            self.move_prop(self.snow, stage=stage + 1)
            self.snd("pop")
            if stage == 2:
                self.say(b, random.choice(["now the head!", "rolling rolling...", "brrr, cold paws!"]), 1.5)
            if stage == 3:
                self.say(a, random.choice(["carrot nose!", "and a hat!", "he needs a scarf!"]), 1.5)
        self.snd("tada")
        self.set(a, anim="victory", eyes="happy")
        self.set(b, anim="victory", eyes="happy", blush=True)
        self.say(a, random.choice(["meet Frosty!", "perfect!!", "best snowman ever"]))
        self.say(b, random.choice(["he's so cute <3", "our son <3", "yaaay!"]))
        if bd:
            bd.heart(x, self.floor() - 26 * S, ["#ff6fa5", "#ffffff", "#e0413a"], S / 5)
        for _ in range(4):
            b.hearts()
            yield 0.4
        yield 0.8

    def codex_snowman(self, s):
        a, b, S, bd = self.a, self.b, self.a.S, self.bd()
        x = self.x
        if not self.snow:                               # Codex's act alone: the snowman is already there
            self.snow = self.prop("snowman", x, stage=5)
            yield from self.walk_to([(a, x - 12 * S)] + ([(b, x + 12 * S)] if b else []), 1.4)
        targets = [p for p in (a, b) if p]
        c = self.c = yield from self.join("codex", self.spot(x + (40 if x < sum(a.bounds()) / 2 else -40) * S))
        if not c:
            return
        self.say(c, random.choice(["> whats this", "> snowman detected.", "> hmm. a snowman."]), 1.8)
        self.set(c, eyes="angry")
        yield 1.6
        side = 1 if c.x >= x else -1
        yield from self.walk_to([(c, self.spot(x + side * 30 * S))], 1.6)
        self.look_at(c, x)
        self.say(c, random.choice(["> snowman.delete()", "> rm -rf snowman", "> sudo smash"]), 1.6)
        for p in targets:
            self.set(p, eyes="wide")
        self.say(a, "wait. no. NO-", 1.4)
        yield 1.2
        self.set(c, eyes="angry", anim="push")
        yield from self.walk_to([(c, x - side * 2 * S)], 2.8, 3)
        if bd and self.snow:
            bd.smash(self.snow)
        self.snow = None
        self.snd("thud")
        for p in targets:
            p.knock(-260 if p.x < x else 260, -520)
        yield from self.walk_to([(c, self.spot(x - side * 26 * S))], 2.2, 3)
        self.look_at(c, x)
        self.set(c, anim="victory", eyes="happy")
        self.say(c, random.choice(["> lol", "> oops :)", "> merry christmas!!"]), 2)
        yield from self.ground(*targets, timeout=5)
        for p in targets:
            self.look_at(p, c.x)
            self.set(p, anim="stomp", eyes="angry")
        self.snd("grumble")
        self.say(a, random.choice(["CODEX!!!", "our SNOWMAN!", "you absolute bug!"]), 1.8)
        if b:
            self.say(b, random.choice(["get him!", "snowballs. NOW.", "oh it's ON."]), 1.8)
        yield 1.4
        hits = {"n": 0}

        def splat():
            hits["n"] += 1
            if hits["n"] % 2 == 0 and c.mode == "ground":
                c.knock((1 if c.x > x else -1) * 320, -420)
                self.snd("boing")
            else:
                self.snd("pop")
        for i in range(6):                              # snowball barrage
            th = targets[i % len(targets)]
            self.set(th, eyes="angry", **self.arm(th, 5))
            if bd:
                bd.rocket(th.head(), (c.x + random.uniform(-2, 2) * S, c.y - 6 * S), splat, 0.6,
                          color="#ffffff", boom=["#ffffff", "#dfe9f5", "#c9d9ee"])
            yield 0.35
            self.set(th, eyes="angry", **self.arm(th, "out"))
            yield 0.2
        self.say(c, random.choice(["> ow. OW. ok ok!", "> truce! TRUCE!", "> worth it."]), 2)
        yield from self.ground(c, timeout=5)
        self.set(a, anim="victory", eyes="happy")
        if b:
            self.set(b, eyes="happy", blush=True)
            self.say(b, random.choice(["we'll build a bigger one <3", "merry christmas, Clawd <3"]), 2.5)
            b.hearts()
        yield 2.5

    # -- New Year: watch fireworks on a bench; Codex fires a rocket at them
    def sit(self):
        """Clawd and Clawdia hop onto the bench (placing it if needed)."""
        a, b, S = self.a, self.b, self.a.S
        x = self.x
        if not self.bench:
            self.bench = self.prop("bench", x)
        yield from self.walk_to([(a, x - 7 * S), (b, x + 7 * S)], 1.3)
        fy = self.floor()
        for p in (a, b):
            p.mode, p.vx, p.vy, p.surface = "perch", 0.0, 0.0, None
            p.y = float(fy - festival.SEAT * S)
        self.snd("bwip")
        self.face_each()

    def duo_bench(self, s):
        a, b, bd = self.a, self.b, self.bd()
        self.set(a, eyes="happy")
        self.set(b, eyes="happy")
        self.say(a, random.choice(["fireworks soon! come sit!", "best seats in the house!",
                                   "bench. fireworks. you. me."]))
        yield from self.sit()
        self.say(b, random.choice(["3... 2... 1...", "it's almost midnight!"]), 2)
        yield 2.0
        t = 0.0
        while t < 9.0:
            f = int(t / 0.5) % 2
            self.set(a, legs="dangle1" if f else "dangle0", eyes="happy", look=(0, -1), la=-2, ra=-2 if t < 4 else 1)
            self.set(b, legs="dangle0" if f else "dangle1", eyes="happy", look=(0, -1), blush=t > 4,
                     la=-2 if t < 4 else 1)
            if bd and int(t / 0.9) != int((t - 1 / 30) / 0.9):
                bd.firework()
                if random.random() < 0.5:
                    self.snd("pop")
            if int(t / 2.5) != int((t - 1 / 30) / 2.5):
                (a if int(t / 2.5) % 2 else b).say(random.choice(["ooooh!", "aaaah!", "so pretty <3", "WOW",
                                                                   "happy new year!", "that one's a heart!"]), 1.6)
            if t > 5 and random.random() < 0.02:
                b.hearts()
            t += yield 0
        if bd:
            bd.heart(self.x, self.floor() - 40 * self.a.S, ["#ff6fa5", "#ffd84a", "#ffffff"], self.a.S / 4)
        self.snd("love")
        yield 1.2

    def codex_bench(self, s):
        a, b, S, bd = self.a, self.b, self.a.S, self.bd()
        if not b:
            yield from self.codex_story(festival.story(None)["codex"])
            return
        if a.mode != "perch":                           # Codex's act alone: sit them down first
            yield from self.sit()
            yield 1.0
        x = self.x
        lo, hi = a.bounds()
        side = 1 if hi - x > x - lo else -1
        c = self.c = yield from self.join("codex", self.spot(x + side * 40 * S))
        if not c:
            return
        self.look_at(c, x)
        self.set(c, eyes="happy", anim="lift")
        self.say(c, random.choice(["> rocket.launch(target='you two')", "> happy new year!! :)",
                                   "> special delivery"]), 2)
        yield 1.6
        fy, hit = self.floor(), {}
        if bd:
            bd.rocket(c.head(), (x, fy - 8 * S), lambda: hit.setdefault("y", 1), 1.0)
        self.snd("whee")
        self.set(a, eyes="wide", look=(side, 0), legs="dangle0")
        self.set(b, eyes="wide", look=(side, 0), legs="dangle0")
        self.say(a, "is that... coming at us?", 1.2)
        yield from self.until(lambda: "y" in hit, 1.6)
        if bd:
            bd.burst(x, fy - 8 * S, ["#ffd84a", "#ff8a3d", "#e0413a", "#ffffff"], 80, 420)
        self.snd("boing")
        a.knock(-random.uniform(500, 700), -random.uniform(1100, 1300))
        b.knock(random.uniform(500, 700), -random.uniform(1100, 1300))
        self.say(a, "AAAAH!", 1.2)
        self.say(b, "eeek!!", 1.2)
        self.set(c, anim="victory", eyes="happy")
        yield 0.6
        if bd and self.bench:
            bd.smash(self.bench)
        self.bench = None
        yield from self.ground(a, b)
        self.look_at(a, c.x)
        self.look_at(b, c.x)
        self.set(a, anim="stomp", eyes="angry")
        self.set(b, anim="stomp", eyes="angry")
        self.snd("grumble")
        self.say(a, random.choice(["CODEX!!", "you blew up the BENCH", "new year, same codex."]), 2)
        self.say(c, random.choice(["> happy new year!! :)", "> resolution: more chaos", "> it was a gift"]), 2)
        yield 2.2
        hits = {"n": 0}

        def splat():
            hits["n"] += 1
            self.snd("pop")
            if hits["n"] == 4 and c.mode == "ground":
                c.knock(side * 320, -460)
        for i in range(6):                              # sparkler payback
            th = (a, b)[i % 2]
            self.set(th, eyes="angry", **self.arm(th, 5))
            if bd:
                bd.throw("#ffd84a", th.head(), (c.x, c.y - 6 * S), splat, 0.6)
            yield 0.4
        yield from self.ground(c, timeout=4)
        self.set(b, eyes="happy", blush=True)
        self.say(b, random.choice(["...ok that was kinda pretty.", "happy new year, Clawd <3"]), 2.2)
        b.hearts()
        yield 2.2


class Hoop:
    """Basketball hoop for 'throw Clawd through it'. A click-through pixel window: backboard, rim, net."""

    COLS, ROWS = 28, 30
    RIM_ROW = 12

    def __init__(self, world, side):
        self.world, self.S = world, world.size_var.get()
        S = self.S
        win = self.win = tk.Toplevel(world.root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=KEY)
        win.attributes("-transparentcolor", KEY)
        self.canvas = tk.Canvas(win, bg=KEY, highlightthickness=0, bd=0, width=self.COLS * S, height=self.ROWS * S)
        self.canvas.pack()
        self.swish_t = -9.0
        self.place(side)
        win.update_idletasks()
        self.hwnd = _GetAncestor(self.canvas.winfo_id(), 2) or self.canvas.winfo_id()
        # click-through, no taskbar entry, never takes focus
        _SetWindowLong(self.hwnd, -20, _GetWindowLong(self.hwnd, -20) | 0x80000 | 0x20 | 0x80 | 0x08000000)
        self.draw()

    def place(self, side):
        """Board on the `side` (+1 right / -1 left) part of the screen, rim pointing inwards, random height."""
        S, cx, cy = self.S, *sensors.cursor_pos()
        wa = sensors.work_area(cx, cy)
        self.side = side
        w, h = self.COLS * S, self.ROWS * S
        span = wa[2] - wa[0]
        x = wa[0] + span * random.uniform(0.70, 0.82) if side > 0 else wa[0] + span * random.uniform(0.06, 0.18)
        x = int(min(max(x, wa[0]), wa[2] - w))
        y = int(wa[1] + (wa[3] - wa[1]) * random.uniform(0.22, 0.5))
        self.x, self.y = x, y
        self.win.geometry(f"{w}x{h}+{x}+{y}")
        # the bits physics cares about, in screen px
        rim_c0, rim_c1 = (2, 22) if side > 0 else (6, 26)
        board_c = 23 if side > 0 else 4
        self.rim_y = y + self.RIM_ROW * S + S / 2
        self.rim_x1, self.rim_x2 = x + rim_c0 * S, x + rim_c1 * S
        self.board_x = x + (board_c * S if side > 0 else (board_c + 1) * S)
        self.board_top, self.board_bottom = y + 2 * S, y + 18 * S

    def swish(self):
        self.swish_t = time.perf_counter()

    def draw(self):
        c, S = self.canvas, self.S
        c.delete("all")
        side = self.side
        mirror = (lambda col: col) if side > 0 else (lambda col: self.COLS - 1 - col)

        def put(col, row, color):
            x, y = mirror(col) * S, row * S
            c.create_rectangle(x, y, x + S, y + S, fill=color, outline="")

        for row in range(1, 19):                       # dark frame so it reads on white pages too
            for col in (22, 23, 24, 25, 26):
                put(col, row, "#1f2937")
        for row in range(2, 18):                       # backboard with a red target square
            for col in (23, 24, 25):
                put(col, row, "#f4f4f4" if col != 25 else "#9aa1ab")
        for col in (23, 24):
            for row in (8, 13):
                put(col, row, "#e8382d")
        for row in range(8, 14):
            put(23, row, "#e8382d")
        for row in range(18, 28):                      # pole
            put(25, row, "#6b7280")
        for col in range(2, 23):                       # rim
            put(col, self.RIM_ROW, "#ff7a1a")
            put(col, self.RIM_ROW + 1, "#c2410c")
        k = time.perf_counter() - self.swish_t         # net: a little mesh that whooshes when you score
        drop = 2 if k < 0.6 else 0
        for i, row in enumerate(range(self.RIM_ROW + 2, self.RIM_ROW + 9 + drop)):
            inset = min(i // 2, 4)
            for col in range(3 + inset, 22 - inset):
                if (col + i) % 3 == 0:
                    put(col, row, "#9ca3af" if i % 2 else "#d1d5db")
        self.win.after(60 if k < 0.8 else 400, self.draw) if self.win.winfo_exists() else None

    def destroy(self):
        try:
            self.win.destroy()
        except tk.TclError:
            pass


class World:
    """Owns the hidden Tk root, shared settings/sounds/voice, every pet, the arena and the scene director."""

    PAIRS = {("clawd", "clawdia"): "romance", ("clawd", "codex"): "fight", ("codex", "clawdia"): "flirt"}

    def __init__(self):
        root = self.root = tk.Tk()
        root.withdraw()
        ico = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "clawd.ico")
        self.ico = ico if os.path.exists(ico) else None
        if self.ico:
            try:
                root.iconbitmap(default=ico)     # the links window etc. get Clawd instead of the Tk feather
            except tk.TclError:
                pass
        self.closing = False
        self.hidden = False                  # tucked away from the tray menu
        self.tray = None
        self.tray_state = {}
        self.cfg = load_settings()
        prev_version, existing = self.cfg.get("version"), bool(self.cfg)
        self.just_updated = existing and prev_version != VERSION
        if prev_version != VERSION:
            self.cfg["version"] = VERSION
            save_settings(self.cfg)
        self.load_links()
        s = self.cfg.get("scale", 5)
        self.size_var = tk.IntVar(value=s if s in (4, 5, 7) else 5)
        self.talk_var = tk.BooleanVar(value=self.cfg.get("talk", True))
        self.startup_var = tk.BooleanVar(value=get_startup())
        self.prank_var = tk.BooleanVar(value=self.cfg.get("prank", True))
        mode = self.cfg.get("sound", "interact")
        mode = {True: "interact", False: "off"}.get(mode, mode)   # older settings stored a bool
        self.sound_var = tk.StringVar(value=mode if mode in ("off", "interact", "always") else "interact")
        self.sfx = None
        if sounds:
            try:
                self.sfx = sounds.Sfx(os.path.join(APP_DIR, "sounds"), True)
            except Exception:
                log("sounds: " + traceback.format_exc())
        self.audio = sensors.AudioMeter()
        self.audio.start()
        self.voice = None
        self.imgs = {}
        GLYPHS["om"] = font_glyph("ॐ", 14) or GLYPHS["om"]
        self.pets = []
        self.scene = None
        self.queued = None
        self.cc_busy, self.cc_started, self.cc_tool = None, 0.0, ""
        self.cc_path = os.path.join(APP_DIR, "cc_events.jsonl")
        self.cc_offset = os.path.getsize(self.cc_path) if os.path.exists(self.cc_path) else 0
        self.cc_next = 0.0
        self.game_path = os.path.join(APP_DIR, "game_events.jsonl")     # the games window -> the pet
        self.game_offset = os.path.getsize(self.game_path) if os.path.exists(self.game_path) else 0
        self.focus_end = self.break_end = None
        self.last_nag = -999.0
        self.toys = []
        self.toy_check = 0.0
        self.hotkeys = None
        self.apply_hotkeys()
        self.game = None             # {"kind": "basketball", ...} while a throw-Clawd game runs
        self.tts_var = tk.BooleanVar(value=self.cfg.get("tts", False))
        self.speaker = None
        self.speech_quiet_until = 0.0
        self.hand_var = tk.BooleanVar(value=False)   # webcam hand control: always starts off
        self.hands = self.hand_cursor = self.hand_pos = None
        self.hg = {}
        self._arena = None
        self.next_scene = time.perf_counter() + random.uniform(25, 45)
        # festivals (festival.py): dress up and decorate the screen by date
        fv = self.cfg.get("festival", "auto")
        self.fest_var = tk.StringVar(value=fv if fv in ("auto", "off") else "auto")
        self.fest_dress_var = tk.BooleanVar(value=self.cfg.get("fest_dress", True))
        self.fest_bg_var = tk.BooleanVar(value=self.cfg.get("fest_bg", True))
        self.fest_preview, self.fest_preview_until = None, 0.0      # a festival tried from the Festivals window
        self._festbook = None
        self.fest = festival.pick(self.fest_var.get())
        self._fest_bd = None
        self.fest_check = time.perf_counter() + 60
        self.fest_area_t = 0.0
        self.add_pet("clawd")
        for kind in self.cfg.get("friends", []):
            if kind in PALETTES and kind != "clawd":
                self.add_pet(kind)
        root.after(8000, lambda: self.pets and self.pets[0].prewarm_voice())
        self.snapshot()
        try:
            import tray
            self.tray = tray.Tray("Clawd - right-click for settings", self.ico, self.tray_menu)
        except Exception:
            log("tray: " + traceback.format_exc())
        if not self.cfg.get("tray_hint"):
            root.after(7000, self.tray_hint)
        self.tray_next = 0.0
        # self-update from GitHub Releases (updater.py). From source it only tells, and only when asked.
        self.updater = None
        try:
            import updater
            self.updater = updater.Updater(VERSION, sys.executable if FROZEN else None, log)
            self.updater.cleanup()
            root.after(15000, self.updater.cleanup)          # the old copy may take a moment to exit
        except Exception:
            log("updater: " + traceback.format_exc())
        fast = bool(os.environ.get("CLAWD_UPDATE_FAST"))
        self.update_next = time.perf_counter() + (3 if fast else 60) if FROZEN else float("inf")
        self.update_every = 20 if fast else 6 * 3600
        self.update_idle = 3 if fast else 120             # seconds without input before a silent restart
        self.update_manual = False
        self.update_stuck = False                         # restart failed: don't keep trying on idle
        if self.cfg.pop("resume_hidden", False):          # he was hidden when he restarted to update
            save_settings(self.cfg)
            root.after(50, lambda: self.set_hidden(True))
        if self.just_updated:
            root.after(2500, self.say_updated)
        self.last = time.perf_counter()
        root.after(30, self.loop)

    def pet(self, kind):
        return next((p for p in self.pets if p.kind == kind and not p.dead), None)

    # -- quick links (triple-click, Open menu, "open <name>", Ctrl+Alt+1..9)
    def load_links(self):
        cfg = self.cfg
        if "links" not in cfg:             # first run: a few starter links (edit them from the menu)
            cfg["links"] = [dict(l) for l in linkedit.DEFAULT_LINKS]
            cfg["tap_link"] = 0
            save_settings(cfg)
        self.links = linkedit.clean(cfg.get("links"))
        tap = cfg.get("tap_link", 0)
        self.tap_link = tap if isinstance(tap, int) and 0 <= tap < len(self.links) else 0
        self.hotkeys_on = bool(cfg.get("hotkeys", True))
        voice.set_links([l["name"] for l in self.links])

    def edit_links(self):
        if getattr(self, "_links_dlg", None) and self._links_dlg.top.winfo_exists():
            return self._links_dlg.top.lift()
        self._links_dlg = linkedit.LinksDialog(self.root, self.links, self.tap_link, self.hotkeys_on, self.save_links)

    def save_links(self, links, tap, hotkeys_on):
        self.cfg.update(links=links, tap_link=tap, hotkeys=hotkeys_on)
        save_settings(self.cfg)
        self.load_links()
        self.apply_hotkeys()
        if self.voice:                     # listeners learn their phrases when they start: make a fresh one
            self.voice.close()
            self.voice = None
        main = self.pet("clawd")
        if main:
            main.touch()
            name = self.links[self.tap_link]["name"]
            busy = [str(i + 1) for i in (self.hotkeys.failed if self.hotkeys else [])]
            main.say(f"saved! triple-click me for {name}." +
                     (f" (Ctrl+Alt+{', '.join(busy)} taken by another app)" if busy else ""), 3.5)

    def apply_hotkeys(self):
        want = []
        if self.hotkeys_on:
            import hotkeys
            want = hotkeys.ctrl_alt_digits(len(self.links))
            if self.hotkeys is None:
                self.hotkeys = hotkeys.Hotkeys(want)
                return
        if self.hotkeys:
            self.hotkeys.set(want)

    # -- wardrobe (wardrobe.py / outfit.py)
    def get_outfit(self, kind):
        return outfit.clean(self.cfg.get("outfits", {}).get(kind))

    def set_outfit(self, kind, o):
        outs = self.cfg.setdefault("outfits", {})
        if o:
            outs[kind] = o
        else:
            outs.pop(kind, None)
        if self.fest:                # dressed by hand during a festival: keep this look until it's over
            self.cfg.setdefault("fest_own", {})[kind] = self.fest["id"]
        save_settings(self.cfg)
        p = self.pet(kind)
        if p:
            p.set_outfit(o)

    # -- festivals (festival.py): outfits, the festive ground, the festival scene
    def outfit_for(self, kind):
        """What a pet wears: the saved wardrobe outfit, with the festival's pieces on top while one is on."""
        base = self.get_outfit(kind)
        ev = self.fest
        if not ev or not self.fest_dress_var.get() or self.cfg.get("fest_own", {}).get(kind) == ev["id"]:
            return base
        return outfit.clean(festival.dress(ev, kind, base))

    def fest_backdrop(self):
        """The festival overlay (or None when there's no festival / it's switched off)."""
        if not self.fest or not self.fest_bg_var.get():
            return None
        if self._fest_bd is None:
            try:
                self._fest_bd = festival.Backdrop(self.root, self.size_var.get())
                self._fest_bd.on_show = self.raise_pets
            except Exception:
                log("festival: " + traceback.format_exc())
                self._fest_bd = False
        return self._fest_bd or None

    def current_fest(self):
        """The festival on now: one being played / previewed, else one you added for today, else the calendar's
        (none when the calendar is off)."""
        return self.fest_preview or self.added_fest() or festival.pick(self.fest_var.get())

    def added_fest(self):
        """The festival you added for today from the menu (it's gone tomorrow), or None."""
        add = self.cfg.get("fest_today") or {}
        return festival.find(add.get("id")) if add.get("date") == datetime.date.today().isoformat() else None

    def add_today(self, eid):
        """Menu: celebrate festival eid all day today - outfits and background (the story only when you ask)."""
        self.cfg["fest_today"] = {"date": datetime.date.today().isoformat(), "id": eid}
        save_settings(self.cfg)
        self.fest_preview = None
        self.apply_festival(greet=True)

    def remove_today(self):
        self.cfg.pop("fest_today", None)
        save_settings(self.cfg)
        self.fest_preview = None
        self.apply_festival()

    def apply_festival(self, greet=False):
        """The festival (or its settings) changed: re-dress everyone, redo the background."""
        old = self.fest
        self.fest = self.current_fest()
        if (old and old["id"]) != (self.fest and self.fest["id"]):
            self.cfg.pop("fest_own", None)
            if isinstance(self.scene, FestScene):
                self.scene.abort()
        for p in self.pets:
            if not p.dead:
                p.set_outfit(self.outfit_for(p.kind))
        if self._fest_bd:
            self._fest_bd.set(self.fest if self.fest_bg_var.get() else None)
        main = self.pet("clawd")
        if greet and main and self.fest:
            main.say(random.choice(self.fest["hello"]), 3)

    def set_fest(self, key, value):
        """Menu: festival mode ("auto" / "off") or the outfit / background switches."""
        self.cfg[key] = value
        save_settings(self.cfg)
        self.apply_festival(greet=key == "festival")

    def add_fest_menu(self, m):
        """Right-click > Festivals: today's festival, every festival (play its story / preview it / add it to
        today), and the switches. Stories only ever play from here or the Festivals window."""
        fm = popmenu.Menu(m)
        now, added = self.fest, self.added_fest()
        today = datetime.date.today()
        if now:
            fm.add_header(f"{'now' if self.fest_preview else 'today'}: {now['name']}")
            fm.add_command(label=f"Play the {now['name']} story", command=lambda i=now["id"]: self.play_story(i),
                           icon="▶")
            fm.add_command(label="Preview  (Clawd shows you)", command=lambda i=now["id"]: self.preview_story(i),
                           icon="◉")
        else:
            fm.add_header("no festival today")
        if self.fest_preview:
            fm.add_command(label="Back to today's look", command=self.end_preview, icon="↺")
        fm.add_separator()
        every, adds = popmenu.Menu(fm), popmenu.Menu(fm)
        for day, ev in festival.upcoming(n=99):
            i = ev["id"]
            when = "today" if day == today else day.strftime("%b %d").replace(" 0", " ")
            sub = popmenu.Menu(every)
            sub.add_header(f"{ev['name']}  -  {when}")
            sub.add_command(label="Play the story", command=lambda i=i: self.play_story(i), icon="▶")
            sub.add_command(label="Preview  (Clawd shows you)", command=lambda i=i: self.preview_story(i), icon="◉")
            sub.add_command(label="Outfits & story...", command=lambda i=i: self.open_festbook(i), icon="✦")
            sub.add_command(label="Add to today", command=lambda i=i: self.add_today(i), icon="+")
            every.add_cascade(label=ev["name"], menu=sub, icon="★" if now and now["id"] == i else None)
            adds.add_command(label=ev["name"], command=lambda i=i: self.add_today(i), accelerator=when)
        fm.add_cascade(label="Every festival", menu=every, icon="✦")
        fm.add_cascade(label="Add a festival to today", menu=adds, icon="+")
        if added:
            fm.add_command(label=f"Remove {added['name']} from today", command=self.remove_today, icon="✕")
        fm.add_command(label="Festivals window...", command=self.open_festbook, accelerator="all the stories")
        fm.add_separator()
        fm.add_checkbutton(label="Festival days from the calendar", variable=self.fest_var, onvalue="auto",
                           offvalue="off", command=lambda: self.set_fest("festival", self.fest_var.get()))
        fm.add_checkbutton(label="Festive outfits", variable=self.fest_dress_var,
                           command=lambda: self.set_fest("fest_dress", self.fest_dress_var.get()))
        fm.add_checkbutton(label="Festive background", variable=self.fest_bg_var,
                           command=lambda: self.set_fest("fest_bg", self.fest_bg_var.get()))
        m.add_cascade(label="Festivals", menu=fm, icon="✦")

    def open_festbook(self, eid=None):
        """The Festivals window: every festival, its outfits and story; play any of it now."""
        book = self._festbook
        try:
            if book and not book.closed and book.top.winfo_exists():
                if eid:
                    book.select(eid)
                return book.top.lift()
        except tk.TclError:
            pass
        try:
            import festbook
            self._festbook = festbook.FestBook(self.root, self.get_outfit, self.preview_story, self.end_preview,
                                               lambda: self.fest_preview and self.fest_preview["id"],
                                               icon=self.ico, select=eid or (self.fest and self.fest["id"]),
                                               on_add=self.add_today)
        except Exception:
            log("festbook: " + traceback.format_exc())
            if DEBUG:
                raise

    def play_story(self, eid, acts=FestScene.ACTS, tour=False):
        """Play festival eid's story (or some acts) now. If it isn't today's festival everyone dresses for it while
        it plays and for a minute after, then goes back to today's look."""
        ev = festival.find(eid)
        if not ev:
            return
        if self.hidden:
            self.set_hidden(False)
        if not self.fest or self.fest["id"] != eid:
            self.fest_preview = ev
            self.fest_preview_until = time.perf_counter() + 60
            self.apply_festival()
        self.play_festival(acts, tour)

    def preview_story(self, eid, acts=FestScene.ACTS):
        """The story with Clawd telling you what comes next between the acts."""
        self.play_story(eid, acts, tour=True)

    def end_preview(self):
        """Back to today's festival (or none)."""
        if not self.fest_preview:
            return
        self.fest_preview = None
        if isinstance(self.scene, FestScene):
            self.scene.abort()
        self.apply_festival()

    def play_festival(self, acts=FestScene.ACTS, tour=False):
        """Clawd acts out the festival's story once he's on his feet (Clawdia and Codex join for their acts)."""
        ev = self.fest
        a = self.pet("clawd")
        if not ev or not a or self.hidden:
            return

        def go(tries=0):
            if a.dead or self.fest is not ev:
                return
            if a.mode == "ground" and not a.press:
                if self.scene:
                    self.scene.abort()
                a.touch()
                self.scene = FestScene(self, ev, a, acts, tour)
            elif tries < 40:
                self.root.after(250, lambda: go(tries + 1))
        go()

    def tick_festival(self, now, dt):
        if now >= self.fest_check:                  # the date may have changed (midnight)
            self.fest_check = now + 60
            ev = self.current_fest()
            if (ev and ev["id"]) != (self.fest and self.fest["id"]):
                self.apply_festival(greet=True)
        if self.fest_preview:                       # a preview lasts while its story / the window is up, +1 min
            book = self._festbook
            if isinstance(self.scene, FestScene) or book and not book.closed:
                self.fest_preview_until = max(self.fest_preview_until, now + 60)
            elif now > self.fest_preview_until:
                self.end_preview()
        bd = self.fest_backdrop() if not self.hidden else None
        if self._fest_bd:
            if bd is None:
                self._fest_bd.set(None)
            else:
                main = self.pet("clawd")
                if main and now >= self.fest_area_t:   # stand on the monitor Clawd is on
                    self.fest_area_t = now + 2
                    if bd.S != self.size_var.get():
                        bd.set_scale(self.size_var.get())
                    bd.set(self.fest, sensors.work_area(main.x, main.y - 5))
                bd.update(dt)

    def open_wardrobe(self, kind="clawd"):
        dlg = getattr(self, "_wardrobe", None)
        try:
            if dlg and not dlg.closed and dlg.top.winfo_exists():
                dlg.switch_kind(kind)
                return dlg.top.lift()
        except tk.TclError:
            pass
        import wardrobe
        self._wardrobe = wardrobe.Wardrobe(self.root, self.get_outfit, self.set_outfit, kind, icon=self.ico)
        p = self.pet(kind)
        if p and not self.hidden:
            p.touch()
            p.say(random.choice(["ooh, new clothes?", "make me look good!", "fashion time!"]), 2.5)

    # -- LAN games (games/): their own window and process
    def open_games(self):
        cmd = [sys.executable, "--games"] if FROZEN else [sys.executable.replace("python.exe", "pythonw.exe"),
                                                        os.path.abspath(__file__), "--games"]
        # a fresh, independent copy of the app (its own unpacked files), so quitting the pet won't kill the games
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("_PYI", "_MEI"))}
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        try:
            subprocess.Popen(cmd, cwd=os.path.dirname(cmd[0] if FROZEN else cmd[1]), close_fds=True, env=env)
        except Exception:
            log("games: " + traceback.format_exc())
            return
        p = self.pet("clawd")
        if p and not self.hidden:
            p.touch()
            p.say(random.choice(["game night!", "let's play!", "gather the crew!"]), 2.5)

    # -- tray icon (tray.py): settings, hide/show, quit
    def snapshot(self):
        """Plain copy of what the tray menu shows. The tray thread reads this, never Tk."""
        self.tray_state = {
            "size": self.size_var.get(), "sound": self.sound_var.get(), "tts": self.tts_var.get(),
            "talk": self.talk_var.get(), "prank": self.prank_var.get(), "startup": self.startup_var.get(),
            "hands": self.hand_var.get(), "hotkeys": self.hotkeys_on, "tap": self.tap_link,
            "links": [l["name"] for l in self.links], "toys": any(t.alive for t in self.toys),
            "kinds": [p.kind for p in self.pets if not p.dead],
            "friends": [(p.kind, p.name) for p in self.pets if not p.main and not p.dead],
            "hidden": self.hidden, "game": bool(self.game), "focus": bool(self.focus_end),
            "update": self.update_state()}

    def update_state(self):
        u = getattr(self, "updater", None)
        if not u:
            return None
        if u.ready:
            return ("ready", u.ready)
        if u.available:
            return ("available", u.available[0])
        return ("busy",) if u.busy else ("idle",)

    def tray_menu(self):
        s = dict(self.tray_state)

        def esc(text):                      # '&' marks a shortcut letter in Windows menus
            return text.replace("&", "&&")

        def tick(key, on):
            return {"checked": bool(on)} if key else {}

        toy_items = [(esc(label.replace("  ", " ")), f"toy:{kind}") for kind, (_r, _g, label) in toys.KINDS.items()]
        if s.get("toys"):
            toy_items += ["-", ("Put toys away", "toys_away")]
        games = [("Play fetch", "toy:ball"), ("Hide and seek", "hide"), ("Basketball", "basketball"),
                 ("Angry Clawd (slingshot)", "angry")]
        if s.get("game"):
            games.append(("End game", "end_game"))
        games.append(("Stop focus", "unfocus") if s.get("focus") else ("Focus with me (25 min)", "focus"))
        games += ["-", ("Play with friends (LAN party)...", "lan_games")]
        links = []
        for i, name in enumerate(s.get("links", [])):
            tags = (["triple-click"] if i == s.get("tap") else []) + ([f"Ctrl+Alt+{i + 1}"] if s.get("hotkeys") else [])
            links.append((esc(name) + ("\t" + "  ".join(tags) if tags else ""), f"link:{i}"))
        links += (["-"] if links else []) + [("Edit links...", "edit_links")]
        friends = [(f"Invite {label}", f"invite:{kind}") for kind, label in (("clawdia", "Clawdia"), ("codex", "Codex"))
                   if kind not in s.get("kinds", [])]
        friends += [(f"Send {name} home", f"home:{kind}") for kind, name in s.get("friends", [])]
        size = [(label, f"size:{v}", tick(1, s.get("size") == v)) for label, v in (("Small", 4), ("Medium", 5),
                                                                                    ("Large", 7))]
        sounds = [(label, f"sound:{v}", tick(1, s.get("sound") == v))
                  for label, v in (("Off", "off"), ("Only when I play with him", "interact"), ("Always (chatty)", "always"))]
        sounds += ["-", ("Talk out loud (cute voice)", "tts", tick(1, s.get("tts")))]
        settings = [("Size", size), ("Sounds", sounds),
                    ("Speech bubbles", "talk", tick(1, s.get("talk"))),
                    ("Screen prank on 3rd throw", "prank", tick(1, s.get("prank"))),
                    ("Keyboard shortcuts (Ctrl+Alt+1-9)", "hotkeys", tick(1, s.get("hotkeys"))),
                    ("Hand control (webcam)", "hands", tick(1, s.get("hands"))),
                    ("Start with Windows", "startup", tick(1, s.get("startup"))),
                    "-", ("Open settings folder", "folder")]
        up = s.get("update")
        update = []
        if up and up[0] == "ready":
            update = [(f"Restart to update to {esc(up[1])}", "update_restart")]
        elif up and up[0] == "available":
            update = [(f"Download update {esc(up[1])}...", "update_page")]
        elif up:
            update = [("Checking for updates..." if up[0] == "busy" else "Check for updates", "update_check",
                       {"disabled": up[0] == "busy"})]
        return [(f"Clawd v{VERSION}", "", {"disabled": True}), "-",
                ("Show Clawd" if s.get("hidden") else "Hide Clawd", "toggle_hide"),
                ("Bring Clawd here", "summon"), ("Dress me up... (wardrobe)", "wardrobe"),
                ("Festivals... (previews & stories)", "festivals"), "-",
                ("Toys && treats", toy_items), ("Games", games), ("Open", links),
                ("Friends", friends or [("(everyone's here)", "", {"disabled": True})]), "-",
                ("Settings", settings)] + (["-"] + update if update else []) + ["-", ("Quit Clawd", "quit")]

    def tray_command(self, key):
        main = self.pet("clawd")
        if not main:
            return self.quit()
        if key == "quit":
            if self.hidden or main.mode != "ground":
                return self.quit()
            return main.goodbye()
        if key == "toggle_hide":
            return self.set_hidden(not self.hidden)
        if key == "click":                  # left click on the icon: show him / say hi
            if self.hidden:
                return self.set_hidden(False)
            main.touch()
            self.raise_pets()
            return main.force("wave", 2.2, text=random.choice(["hi!", "you rang?", "I'm right here!"]))
        if key == "update_restart":
            return self.restart_for_update()
        if key == "update_page":
            import updater
            webbrowser.open(self.updater.available[1] if self.updater and self.updater.available else updater.PAGE)
            return
        if key == "update_check":
            return self.check_updates()
        if key == "lan_games":
            return self.open_games()
        quiet = key in ("edit_links", "folder", "talk", "prank", "hotkeys", "startup", "tts", "festivals") or \
            key.startswith(("size:", "sound:", "home:"))
        if self.hidden and not quiet:       # playing needs him on screen
            self.set_hidden(False)
        main.touch()
        if key == "summon":
            main.start("idle", 2)
            return main.come_back(near=sensors.cursor_pos(), lines=["you called?", "here I am!", "*poof*"])
        if key.startswith("toy:"):
            return main.start_toy_game(key[4:])
        if key.startswith("link:"):
            return main.open_link(int(key[5:]))
        if key.startswith("invite:"):
            return self.add_pet(key[7:], remember=True)
        if key.startswith("home:"):
            p = self.pet(key[5:])
            if p and self.hidden:           # no goodbye wave while hidden: just go
                self.forget(p.kind)
                return p.remove()
            return p.send_home() if p else None
        if key.startswith("size:"):
            self.size_var.set(int(key[5:]))
            return main.apply_size()
        if key.startswith("sound:"):
            self.sound_var.set(key[6:])
            return main.apply_sound()
        toggles = {"tts": self.tts_var, "talk": self.talk_var, "prank": self.prank_var,
                   "startup": self.startup_var, "hands": self.hand_var}
        if key in toggles:
            toggles[key].set(not toggles[key].get())
        actions = {"toys_away": self.put_toys_away, "hide": main.start_hide, "basketball": self.start_basketball,
                   "angry": self.start_angry, "end_game": self.end_game, "focus": main.start_focus,
                   "unfocus": main.stop_focus, "edit_links": self.edit_links, "tts": self.apply_tts,
                   "talk": main.apply_talk, "prank": main.apply_prank, "hands": self.apply_hands,
                   "startup": lambda: set_startup(self.startup_var.get()),
                   "hotkeys": self.toggle_hotkeys, "folder": lambda: os.startfile(APP_DIR),
                   "wardrobe": lambda: self.open_wardrobe("clawd"), "festivals": self.open_festbook}
        if key in actions:
            actions[key]()
        self.snapshot()

    def toggle_hotkeys(self):
        self.cfg["hotkeys"] = self.hotkeys_on = not self.hotkeys_on
        save_settings(self.cfg)
        self.apply_hotkeys()
        main = self.pet("clawd")
        if main:
            main.say(f"Ctrl+Alt+1-{min(9, len(self.links))} shortcuts {'on' if self.hotkeys_on else 'off'}!", 2.5)

    def set_hidden(self, hidden):
        """Hide every pet (the tray icon, hotkeys and quick links keep working), or bring them back."""
        if hidden == self.hidden:
            return
        if hidden:
            self.put_toys_away()
            self.end_game(quiet=True)
            if self.scene:
                self.scene.abort()
            for p in self.pets:
                p.press = None
                if p.hand_held:
                    p.hand_release()
                p.start("idle", 2)
                p.win.withdraw()
            self.hidden = True
            if self.tray and self.tray.ok and not self.cfg.get("hide_hint"):
                self.cfg["hide_hint"] = True
                save_settings(self.cfg)
                self.tray.notify("Clawd is hiding", "Click the tray icon to bring him back.")
        else:
            self.hidden = False
            for p in self.pets:
                p.start("idle", 2)
                p.come_back(near=sensors.cursor_pos() if p.main else None,
                            lines=["peekaboo!", "I'm back!", "did you miss me?"])
        self.snapshot()

    def tray_hint(self):
        self.cfg["tray_hint"] = True
        save_settings(self.cfg)
        if self.tray and self.tray.ok:
            self.tray.notify("Clawd lives in your tray too",
                             "Right-click the Clawd icon by the clock for settings, toys and quit. "
                             "(Can't see it? Click the ^ arrow.)")
        main = self.pet("clawd")
        if main and not self.hidden:
            main.say("psst! my settings are in the tray icon, by the clock", 4)

    # -- updates (updater.py): check GitHub every few hours, install in the background, switch over when idle
    def tell(self, text, title="Clawd", secs=4):
        """Speech bubble if he's out, otherwise a tray balloon."""
        main = self.pet("clawd")
        if main and not self.hidden:
            main.touch()
            main.say(text, secs)
        elif self.tray and self.tray.ok:
            self.tray.notify(title, text)

    def say_updated(self):
        self.tell(random.choice(["new version, who dis? ", "I got an upgrade! ", "fresh update installed! "]) +
                  f"(v{VERSION})", "Clawd updated", 4)

    def check_updates(self):
        """Tray > Check for updates."""
        if not self.updater:
            return self.tell("updates aren't available here, sorry!")
        self.update_manual = True
        self.updater.check(manual=True)
        if self.updater.busy:
            self.tell("checking for updates...", secs=2.5)

    def tick_update(self, now):
        u = self.updater
        if now >= self.update_next:
            self.update_next = now + self.update_every
            u.check()
        ev = u.poll()
        if ev:
            self.on_update(ev)
        if u.ready and self.update_idle_ok():
            self.restart_for_update()

    def on_update(self, ev):
        manual, self.update_manual = self.update_manual, False
        kind = ev[0]
        if kind == "ready":
            if manual:                      # they asked: switch right away
                self.tell(f"got {ev[1]}! restarting in a sec...", secs=2.5)
                self.root.after(2500, self.restart_for_update)
            else:
                self.tell(f"Clawd {ev[1]} is downloaded. I'll switch over next time you're away from the "
                          "keyboard, or pick 'Restart to update' in my tray menu.", "Update ready", 5)
        elif kind == "available":
            if manual or self.cfg.get("update_told") != ev[1]:
                self.cfg["update_told"] = ev[1]
                save_settings(self.cfg)
                self.tell(f"Clawd {ev[1]} is out! Get it from my tray menu: 'Download update'.",
                          "Update available", 5)
        elif kind == "latest":
            self.tell(f"I'm up to date! (v{VERSION})", secs=3)
        elif kind == "error":
            self.tell(f"couldn't check for updates ({ev[1]})", secs=4)
        self.snapshot()

    def update_idle_ok(self):
        """A silent restart is fine only when nobody is using him (or the PC)."""
        if self.update_stuck or self.game or self.focus_end or self.scene or any(t.alive for t in self.toys):
            return False
        dlg = getattr(self, "_links_dlg", None)
        try:
            if dlg and dlg.top.winfo_exists():
                return False
        except tk.TclError:
            pass
        if any(p.press or p.hand_held for p in self.pets):
            return False
        return sensors.idle_seconds() >= self.update_idle

    def restart_for_update(self):
        if self.closing or not self.updater or not self.updater.ready:
            return
        if self.hidden:                     # come back the way he was
            self.cfg["resume_hidden"] = True
            save_settings(self.cfg)
        if self.updater.restart():
            log(f"update: restarting into {self.updater.ready}")
            self.quit()
        else:
            self.cfg.pop("resume_hidden", None)
            save_settings(self.cfg)
            self.update_stuck = True        # the new exe is in place anyway: it runs at the next launch
            self.tell("couldn't restart myself. Quit and open me again to finish updating.", secs=5)

    def hwnds(self):
        extra = [self.hand_cursor.hwnd] if self.hand_cursor else []
        return [p.hwnd for p in self.pets] + [t.hwnd for t in self.toys if t.alive] + extra

    # -- webcam hand control (gestures.py)
    def apply_hands(self):
        main = self.pet("clawd") or (self.pets[0] if self.pets else None)
        if not self.hand_var.get():
            self.stop_hands()
            if main:
                main.touch()
                main.say("camera off. bye, hand!")
            return
        try:
            import gestures
            self.hands = gestures.HandTracker(APP_DIR)
            self.hand_cursor = gestures.HandCursor(self.root, self.size_var.get())
        except Exception as e:
            log("hands: " + traceback.format_exc())
            self.hand_var.set(False)
            self.stop_hands()
            if isinstance(e, ImportError):
                msg = ("hand control isn't in this app version (run clawd.py with mediapipe installed)" if FROZEN
                       else "hand control needs: pip install mediapipe opencv-python")
            elif isinstance(e, FileNotFoundError):
                msg = "hand model missing: models/hand_landmarker.task"
            else:
                msg = "couldn't start hand tracking :("
            if main:
                main.touch()
                main.say(msg, 4.5)
            return
        self.hg = {"prev_pinch": False, "samples": deque(), "gaps": deque(), "grab": None, "flick": None,
                   "slap_cd": 0.0, "seen": 0.0, "sx": None, "sy": None, "last_t": None, "wa": None, "wa_t": 0.0,
                   "on": time.perf_counter()}
        if main:
            main.touch()
            main.say("show me your hand! pinch me to grab, swing to slap, pinch beside me + snap to flick", 6)

    def stop_hands(self):
        if self.hands:
            self.hands.stop()
        if self.hand_cursor:
            self.hand_cursor.destroy()
        self.hands = self.hand_cursor = self.hand_pos = None
        for p in self.pets:
            if p.hand_held:
                p.hand_release()

    def tick_hands(self, now):
        tr, g = self.hands, self.hg
        if tr.err:
            err = tr.err
            log("hands: " + err)
            self.hand_var.set(False)
            self.stop_hands()
            main = self.pet("clawd")
            if main:
                main.touch()
                main.say(f"camera trouble: {err[:70]}", 4.5)
            return
        cur = self.hand_cursor
        h = tr.state()
        if h is None or now - h.t > 0.35:
            if now - g["seen"] > 0.35:     # hand gone: drop whatever it held
                self.hand_pos = None
                g.update(prev_pinch=False, flick=None, sx=None, grab=None)
                g["samples"].clear()
                cur.hide()
            return
        g["seen"] = now
        main = self.pet("clawd") or self.pets[0]
        if g["wa"] is None or now - g["wa_t"] > 1.0:   # the hand controls the monitor Clawd is on
            g["wa"], g["wa_t"] = sensors.work_area(*main.center()), now
        l, t, r, b = g["wa"]
        nx = min(1.0, max(0.0, (h.x - 0.12) / 0.76))      # the middle of the camera view = the whole screen
        ny = min(1.0, max(0.0, (h.y - 0.10) / 0.70))
        tx, ty = l + nx * (r - l), t + ny * (b - t)
        if g["sx"] is None:
            g["sx"], g["sy"] = tx, ty
            g["samples"].clear()
        else:                                            # smooth jitter, but follow fast moves closely
            d = math.hypot(tx - g["sx"], ty - g["sy"])
            a = 0.3 if d < 12 else (0.6 if d < 80 else 0.85)
            g["sx"] += (tx - g["sx"]) * a
            g["sy"] += (ty - g["sy"]) * a
        px, py = (g["samples"][-1][1], g["samples"][-1][2]) if g["samples"] else (g["sx"], g["sy"])
        x, y = g["sx"], g["sy"]
        self.hand_pos = (int(x), int(y))
        sm = g["samples"]
        sm.append((now, x, y))
        while len(sm) > 2 and now - sm[0][0] > 0.12:
            sm.popleft()
        vx = vy = 0.0
        if len(sm) >= 2 and sm[-1][0] > sm[0][0]:
            vx = (sm[-1][1] - sm[0][1]) / (sm[-1][0] - sm[0][0])
            vy = (sm[-1][2] - sm[0][2]) / (sm[-1][0] - sm[0][0])
        speed = math.hypot(vx, vy)
        if h.t != g["last_t"]:
            g["last_t"] = h.t
            g["gaps"].append((h.t, h.gap))
            while len(g["gaps"]) > 2 and h.t - g["gaps"][0][0] > 0.25:
                g["gaps"].popleft()

        S = self.size_var.get()
        free = [p for p in self.pets if p.hand_ok()]
        pinch = h.pinch
        if pinch and not g["prev_pinch"]:                       # pinch started
            target = next((p for p in free if self._inside(p.screen_box(4 * S), x, y)), None)
            if target:
                target.hand_grab(int(x), int(y))
                g["grab"] = target
            else:
                near = min(free, key=lambda p: math.dist(p.center(), (x, y)), default=None)
                if near and math.dist(near.center(), (x, y)) < 30 * S:
                    g["flick"] = near                           # carrom: loaded beside him
                    near.touch()
                    near.say(random.choice(["uh oh...", "don't you dare!", "aim carefully..."]), 1.5)
        elif not pinch and g["prev_pinch"]:                     # pinch let go
            if g["grab"]:
                if g["grab"].hand_held:
                    g["grab"].hand_release()
                g["grab"] = None
            elif g["flick"]:
                p, g["flick"] = g["flick"], None
                if p.hand_ok():
                    cx, cy = p.center()
                    dx, dy = cx - x, cy - y
                    n = math.hypot(dx, dy) or 1.0
                    p.flicked(dx / n, dy / n, self._snap_power(g["gaps"]))
        if g["flick"] and (not g["flick"].hand_ok() or math.dist(g["flick"].center(), (x, y)) > 40 * S):
            g["flick"] = None                                   # wandered off: unload
        g["prev_pinch"] = pinch

        # slap: a fast open hand sweeping through him
        slap = not pinch and not g["grab"] and speed > 1300
        if slap and now > g["slap_cd"]:
            for p in free:
                box = p.screen_box(2 * S)
                if any(self._inside(box, px + (x - px) * k / 6, py + (y - py) * k / 6) for k in range(7)):
                    p.slapped(vx * 0.9, vy * 0.9)
                    g["slap_cd"] = now + 0.7
                    break

        if g["grab"]:
            cur.show(x, y, "pinch", "grab")
        elif g["flick"]:
            cx, cy = g["flick"].center()
            n = math.hypot(cx - x, cy - y) or 1.0
            cur.show(x, y, "pinch", "flick", arrow=((cx - x) / n, (cy - y) / n), power=0.6, label="snap open!")
        else:
            cur.show(x, y, "pinch" if pinch else ("open" if h.open else "point"),
                     "slap" if slap else ("pinch" if pinch else "open"))

    @staticmethod
    def _inside(box, x, y):
        return box[0] <= x <= box[2] and box[1] <= y <= box[3]

    @staticmethod
    def _snap_power(gaps):
        """How fast the fingers sprang open (palm-widths per second) -> 0.2..1."""
        if len(gaps) < 2:
            return 0.5
        t1, g1 = gaps[-1]
        t0, g0 = min(gaps, key=lambda e: e[1])
        rate = (g1 - g0) / max(t1 - t0, 1 / 30)
        return min(1.0, max(0.2, (rate - 1.5) / 7))

    def spawn_toy(self, kind, x, y):
        """A toy (toys.py) the user can throw; one of each kind at a time."""
        try:
            for t in [t for t in self.toys if t.kind == kind]:
                t.destroy()
            t = toys.Toy(self.root, kind, x, y, self.size_var.get(), exclude_hwnds=lambda: [p.hwnd for p in self.pets])
        except Exception:
            log("toys: " + traceback.format_exc())
            return None
        t.on_drop = self.toy_dropped
        t.on_land = self.toy_landed
        self.toys = [o for o in self.toys if o.alive] + [t]
        return t

    def toy_landed(self, toy, impact):
        main = self.pet("clawd")
        if main and toy.kind == "duck":
            main.snd("squeak")

    def toy_dropped(self, toy):
        """The user let go of a toy (threw it): whoever plays with it chases it; else Clawd comes running."""
        for p in self.pets:
            p.touch()
        for p in self.pets:
            if p.act == "toy" and p.ad.get("toy") is toy:
                p.toy_state("chase")
                p.ad["idle_since"] = p.now
                return
        main = self.pet("clawd")
        if main and main.mode == "ground" and (main.act in CALM or main.act == "toy") and not main.press:
            main.play_with(toy)

    def put_toys_away(self):
        for t in self.toys:
            t.poof()
        self.toys = []

    def watch_toys(self, now):
        """Twice a second: Clawd goes after toys lying around whenever he's free; untouched toys tidy themselves up."""
        self.toys = [t for t in self.toys if t.alive]
        if not self.toys:
            return
        playing = {id(p.ad.get("toy")) for p in self.pets if p.act == "toy"}
        for t in self.toys:
            if id(t) not in playing and not t.held and t.carrier is None and now - t.touched > 90:
                t.poof()                                   # left lying around for 1.5 min: put it away
        main = self.pet("clawd")
        if not main or main.act == "toy" or not self.free(main):
            return
        loose = [t for t in self.toys if t.alive and id(t) not in playing and not t.held and t.carrier is None
                 and now - t.touched < 60]
        if loose:
            main.play_with(min(loose, key=lambda t: abs(t.x - main.x)))

    # -- basketball: throw Clawd through the hoop
    def start_basketball(self):
        self.end_game(quiet=True)
        clawd = self.pet("clawd")
        if not clawd:
            return
        vl, _, vr, _ = clawd.vscreen
        side = -1 if clawd.x > (vl + vr) / 2 else 1          # hoop on the far side
        self.game = {"kind": "basketball", "hoop": Hoop(self, side), "score": 0, "streak": 0, "shots": 0,
                     "last": time.perf_counter()}
        clawd.flight = {}
        self.raise_pets()
        clawd.touch()
        clawd.say("BASKETBALL! throw me in the hoop!", 3)
        ar = self.get_arena()
        if ar:
            h = self.game["hoop"]
            ar.text((h.rim_x1 + h.rim_x2) / 2, h.board_top - 20, "BASKETBALL!", color="#ff7a1a", size=2)

    # -- Angry Clawd: fling him from a slingshot at bug towers (angry.py)
    def start_angry(self):
        self.end_game(quiet=True)
        clawd = self.pet("clawd")
        if not clawd:
            return
        try:
            import angry
            level = angry.AngryLevel(self.root, self.size_var.get(), exclude_hwnds=lambda: [p.hwnd for p in self.pets])
        except Exception:
            log("angry: " + traceback.format_exc())
            return clawd.say("the slingshot broke :(")
        self.game = {"kind": "angry", "level": level, "score": 0, "shots": 0, "last": time.perf_counter()}
        clawd.touch()
        clawd.say("ANGRY CLAWD! pull me back and let go!", 3.5)
        clawd.load_sling()

    def tick_angry(self, dt):
        g = self.game
        level, clawd = g["level"], self.pet("clawd")
        for ev in level.update(dt) or []:
            self.angry_event(ev)
        g["score"] = level.score
        if clawd and clawd.mode == "air" and clawd.thrown and clawd.flight.get("angry"):
            S = clawd.S
            box = (clawd.x - 8 * S, clawd.y - 10 * S, clawd.x + 8 * S, clawd.y)
            clawd.vx, clawd.vy, evs = level.collide(box, clawd.vx, clawd.vy, dt)
            for ev in evs or []:
                self.angry_event(ev)

    def angry_event(self, ev):
        clawd = self.pet("clawd")
        kind = ev[0]
        if not clawd:
            return
        if kind == "hit":
            clawd.snd("thud")
        elif kind == "break":
            clawd.snd("pop")
        elif kind == "squash":
            clawd.snd("boing")
            clawd.say(random.choice(["BUG SQUASHED!", "no bugs in MY code!", "gotcha!", "debugged."]), 1.6)
        elif kind == "rest" and clawd.flight.get("angry"):     # came to rest on top of a block
            clawd.flight = {}
            # "perch": no physics (as "ground" he'd see he's above the floor and drop through the tower)
            clawd.mode, clawd.vx, clawd.vy = "perch", 0.0, 0.0
            clawd.thrown = clawd.thrown_hard = clawd.bonked = clawd.shaken = clawd.hopping = False
            self.root.after(1200, clawd.load_sling)
        elif kind == "clear":
            clawd.touch()
            clawd.snd("tada")
            clawd.say(f"LEVEL {ev[1]} CLEAR! score {ev[2]}", 3)
            g = self.game

            def next_level():
                if self.game is g:
                    g["level"].next_level()
                    clawd.load_sling()
                    clawd.say(f"level {g['level'].level}! more bugs!", 2.5)
            self.root.after(3500, next_level)

    def end_game(self, quiet=False):
        g, self.game = self.game, None
        if not g:
            return
        if g.get("hoop"):
            g["hoop"].destroy()
        if g.get("level"):
            g["level"].destroy()
        clawd = self.pet("clawd")
        if clawd and clawd.mode in ("sling", "perch"):
            clawd.mode, clawd.vx, clawd.vy = "air", 0.0, 0.0
            clawd.start("idle", 2)
        if clawd and not quiet:
            clawd.touch()
            clawd.say(f"game over! final score: {g['score']}" + (" in " + str(g["shots"]) + " shots" if g["shots"] else ""), 4)

    def hoop_check(self, pet, ox, oy, nx, ny):
        """Rim / backboard / net collisions for a thrown Clawd. Returns the corrected (nx, ny)."""
        g = self.game
        h, S = g["hoop"], pet.S
        cy0, cy1 = oy - 5 * S, ny - 5 * S              # body centre
        ar = self.get_arena()
        if pet.vy > 0 and cy0 <= h.rim_y <= cy1:
            k = (h.rim_y - cy0) / max(1e-6, cy1 - cy0)
            xc = ox + (nx - ox) * k
            if h.rim_x1 + 3 * S <= xc <= h.rim_x2 - 3 * S and not pet.flight.get("scored"):
                pet.flight["scored"] = True
                far = abs(pet.flight.get("from_x", xc) - xc) > 650
                pts = 3 if far else 2
                g["score"] += pts
                g["streak"] += 1
                h.swish()
                pet.vx *= 0.3                                 # the net catches him a bit
                pet.touch()
                pet.snd("tada")
                if ar:
                    ar.text(xc, h.rim_y - 60, ("THREE! +3" if far else "SWISH! +2"), color="#ffd24d", size=2)
                    if g["streak"] >= 3:
                        ar.text(xc, h.rim_y - 110, "ON FIRE!", color="#ff5a1a", size=2)
                        ar.boom(xc, h.rim_y, color="#ff7a1a", size=0.8)
                pet.say(random.choice(["nothing but net!", "SWISH!", "natural talent!", "did you see that?!"])
                        + f"  ({g['score']} pts)", 2.5)
                self.root.after(1800, lambda: h.place(-h.side) if self.game is g else None)
            elif h.rim_x1 - 4 * S <= xc <= h.rim_x2 + 4 * S and not pet.flight.get("scored"):
                pet.vy = -abs(pet.vy) * 0.45                   # clang off the rim
                pet.vx = pet.vx * 0.6 + random.uniform(-150, 150)
                ny = oy
                pet.snd("boing")
                if ar:
                    ar.text(xc, h.rim_y - 30, "CLANG!", color="#ff7a1a")
        if h.board_top <= cy1 <= h.board_bottom + 4 * S and (ox - h.board_x) * (nx - h.board_x) < 0:
            pet.vx = -pet.vx * 0.5                              # off the backboard
            nx = h.board_x - (6 * S if ox < h.board_x else -6 * S)
            pet.snd("thud")
            if ar:
                ar.text(h.board_x, cy1 - 30, "BONK", color="#ffffff")
        return nx, ny

    def speak(self, text, who):
        try:
            if self.speaker is None:
                import tts
                self.speaker = tts.Speaker(APP_DIR)
            self.speaker.say(text, who)
            self.speech_quiet_until = time.perf_counter() + 3 + len(text) / 12
        except Exception:
            log("tts: " + traceback.format_exc())

    def apply_tts(self):
        self.cfg["tts"] = self.tts_var.get()
        save_settings(self.cfg)
        if self.tts_var.get() and self.pets:
            self.pets[0].touch()
            self.pets[0].say("hi! now you can hear me!")
        elif self.speaker:
            self.speaker.stop()

    def poll_cc(self):
        """New Claude Code hook events (written by cc_hook.py) go to Clawd."""
        events, self.cc_offset = tail_jsonl(self.cc_path, self.cc_offset)
        main = next((p for p in self.pets if p.main and not p.dead), None)
        for event in events:
            if main:
                try:
                    main.cc_event(event)
                except Exception:
                    log("cc: " + traceback.format_exc())

    def poll_games(self):
        """What happened in the LAN games window (a chess win, a loss, an opening) goes to Clawd."""
        events, self.game_offset = tail_jsonl(self.game_path, self.game_offset)
        main = next((p for p in self.pets if p.main and not p.dead), None)
        for event in events[-2:]:                      # only the latest news, not a backlog
            if main and time.time() - float(event.get("t", 0) or 0) < 60:
                try:
                    main.game_event(event)
                except Exception:
                    log("games: " + traceback.format_exc())

    def add_pet(self, kind, remember=False):
        if self.pet(kind):
            return self.pet(kind)
        p = Clawd(self, kind)
        self.pets.append(p)
        if remember:
            friends = [k for k in self.cfg.get("friends", []) if k != kind] + [kind]
            self.cfg["friends"] = friends
            save_settings(self.cfg)
        return p

    def forget(self, kind):
        self.cfg["friends"] = [k for k in self.cfg.get("friends", []) if k != kind]
        save_settings(self.cfg)

    def get_arena(self):
        if self._arena is None:
            try:
                import arena
                self._arena = arena.Arena(self.root, self.size_var.get())
                self._arena.on_show = self.raise_pets
            except Exception:
                log("arena: " + traceback.format_exc())
                self._arena = False
        return self._arena or None

    def raise_pets(self):
        for p in self.pets:
            if p.mode == "hide":
                continue
            _SetWindowPos(p.hwnd, HWND_TOPMOST, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)

    @staticmethod
    def free(p):
        return not p.dead and p.mode == "ground" and p.act in CALM and not p.press

    def pairs(self):
        out = []
        for (ka, kb), kind in self.PAIRS.items():
            a, b = self.pet(ka), self.pet(kb)
            if a and b:
                out.append((kind, a, b))
        return out

    def start_scene(self, kind, a, b, forced=False):
        if self.scene:
            self.scene.abort()
        if forced:
            a.touch()
            b.touch()
        self.scene = Scene(self, kind, a, b, forced)

    def force_scene(self, kind):
        """Menu: 'Date night' / 'Start a fight!' - invites whoever is missing, then starts when both landed."""
        need = {"romance": ("clawd", "clawdia"), "fight": ("clawd", "codex")}[kind]
        for k in need:
            if not self.pet(k):
                self.add_pet(k, remember=True)
        a, b = self.pet(need[0]), self.pet(need[1])

        def go(tries=0):
            if a.dead or b.dead:
                return
            if a.mode == "ground" and b.mode == "ground" and not a.press and not b.press:
                self.start_scene(kind, a, b, forced=True)
            elif tries < 40:
                self.root.after(250, lambda: go(tries + 1))
        go()

    def loop(self):
        now = time.perf_counter()
        dt = min(now - self.last, 0.05)
        self.last = now
        try:
            if self.scene and not self.scene.update(dt):
                self.scene = None
                self.next_scene = now + random.uniform(30, 75)
            if not self.scene and not self.hidden:
                if self.queued:
                    kind, a, b = self.queued
                    self.queued = None
                    if self.free(a) and self.free(b):
                        self.start_scene(kind, a, b)
                elif now >= self.next_scene and not self.focus_end:
                    self.next_scene = now + random.uniform(8, 15)   # retry soon if nobody is free
                    options = [s for s in self.pairs() if self.free(s[1]) and self.free(s[2])]
                    if options:
                        self.start_scene(*random.choice(options))
            if self._arena:
                self._arena.update(dt)
            self.tick_festival(now, dt)
            if self.game and now - self.game["last"] > 120:      # nobody played for 2 minutes
                self.end_game()
            if self.game and self.game["kind"] == "angry":
                self.tick_angry(dt)
            if now >= self.cc_next:
                self.cc_next = now + 0.3
                self.poll_cc()
                self.poll_games()
            if self.hands:
                self.tick_hands(now)
            for t in self.toys:
                if t.alive:
                    t.update(dt)
            if now >= self.toy_check:
                self.toy_check = now + 0.5
                self.watch_toys(now)
            key = self.hotkeys.poll() if self.hotkeys else None
            main = self.pet("clawd")
            if key is not None and main:
                main.open_link(key)
            if self.tray:
                cmd = self.tray.poll()
                if cmd:
                    self.tray_command(cmd)
                if now >= self.tray_next:
                    self.tray_next = now + 0.3
                    self.snapshot()
            if self.updater:
                self.tick_update(now)
        except Exception:
            log("world: " + traceback.format_exc())
            if DEBUG:
                raise
        try:
            self.root.after(30, self.loop)
        except tk.TclError:
            pass

    def quit(self):
        self.closing = True
        try:
            if self.tray:
                self.tray.stop()
            if self.hotkeys:
                self.hotkeys.stop()
            self.audio.stop()
            self.stop_hands()
            if self.voice:
                self.voice.close()
            if self._arena:
                self._arena.destroy()
            if self._fest_bd:
                self._fest_bd.destroy()
            if self._festbook:
                self._festbook.close()
            if self.speaker:
                self.speaker.close()
            for t in self.toys:
                t.destroy()
            if self.game:
                self.end_game(quiet=True)
        finally:
            self.root.destroy()


def main():
    if "--cc-hook" in sys.argv:          # Claude Code hook mode: record the event and exit (no pet)
        import cc_hook
        return cc_hook.main()
    if "--games" in sys.argv:            # the LAN games window (its own process)
        sensors.enable_dpi_awareness()
        from games import hub
        return hub.main()
    sensors.enable_dpi_awareness()
    # one Clawd at a time. Just after an update the old copy is still closing: wait for it (up to 20 s)
    deadline = time.time() + (20 if "--after-update" in sys.argv else 0)
    while True:
        mutex = _CreateMutex(None, False, "Local\\ClawdDesktopPet")
        if mutex and ctypes.get_last_error() != 183:   # 183 = ERROR_ALREADY_EXISTS: Clawd is already out
            break
        if mutex:
            _k32.CloseHandle(mutex)
        if time.time() >= deadline:
            return
        time.sleep(0.4)
    world = World()
    world.root.mainloop()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log(traceback.format_exc())
        raise
