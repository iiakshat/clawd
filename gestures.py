"""gestures.py - webcam hand control for Clawd (optional: pip install mediapipe opencv-python).

HandTracker  runs the webcam + MediaPipe hand landmarker in a background thread; state() returns the
             latest Hand (normalized, mirrored like a selfie) or None.
HandCursor   a small click-through, always-on-top window that draws a pixel hand where your hand is.

Clawd.py decides what the hand *does* (grab / throw / slap / flick); this file only sees hands.
"""
import ctypes
import math
import os
import threading
import time
import tkinter as tk

MODEL_NAME = "hand_landmarker.task"

# MediaPipe landmark ids
WRIST, THUMB_TIP, INDEX_MCP, INDEX_PIP, INDEX_TIP = 0, 4, 5, 6, 8
MIDDLE_MCP = 9
FINGERS = ((8, 6), (12, 10), (16, 14), (20, 18))     # (tip, pip) for index..pinky

PINCH_ON, PINCH_OFF = 0.30, 0.48     # thumb-index gap / palm size (hysteresis so it doesn't flicker)


def model_path(work_dir):
    return os.path.join(work_dir, "models", MODEL_NAME)


class Hand:
    __slots__ = ("t", "x", "y", "pinch", "gap", "open", "aim")

    def __init__(self, t, x, y, pinch, gap, open_, aim):
        self.t, self.x, self.y = t, x, y          # x, y: 0..1 point between thumb and index tips
        self.pinch, self.gap, self.open = pinch, gap, open_
        self.aim = aim                            # unit vector the index finger points along


class HandTracker:
    def __init__(self, work_dir, camera=0):
        import cv2           # noqa: F401  fail fast if not installed
        import mediapipe     # noqa: F401
        self.path = model_path(work_dir)
        if not os.path.exists(self.path):
            raise FileNotFoundError(self.path)
        self.camera = camera
        self.err = None
        self.started = False       # camera opened and first frame read
        self.fps = 0.0
        self._hand = None
        self._run_flag = True
        self._pinch = False
        threading.Thread(target=self._run, daemon=True).start()

    def state(self):
        return self._hand

    def stop(self):
        self._run_flag = False

    def _run(self):
        import cv2
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision
        cap = None
        try:
            opts = vision.HandLandmarkerOptions(
                base_options=BaseOptions(model_asset_path=self.path), running_mode=vision.RunningMode.VIDEO,
                num_hands=1, min_hand_detection_confidence=0.5, min_hand_presence_confidence=0.5,
                min_tracking_confidence=0.5)
            lm = vision.HandLandmarker.create_from_options(opts)
            cap = cv2.VideoCapture(self.camera, cv2.CAP_DSHOW)
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            cap.set(cv2.CAP_PROP_FPS, 30)
            if not cap.isOpened():
                raise RuntimeError("couldn't open the webcam (in use by another app?)")
            t_start = time.perf_counter()
            last_ts, frames, t_fps = -1, 0, t_start
            while self._run_flag:
                ok, frame = cap.read()
                if not ok:
                    raise RuntimeError("webcam stopped sending frames")
                self.started = True
                now = time.perf_counter()
                ts = int((now - t_start) * 1000)
                if ts <= last_ts:
                    ts = last_ts + 1
                last_ts = ts
                frame = cv2.flip(frame, 1)                     # mirror: move right -> cursor goes right
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                res = lm.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ts)
                self._hand = self._read(res, now) if res.hand_landmarks else None
                frames += 1
                if now - t_fps >= 1.0:
                    self.fps, frames, t_fps = frames / (now - t_fps), 0, now
            lm.close()
        except Exception as e:
            self.err = str(e) or e.__class__.__name__
        finally:
            self._hand = None
            if cap is not None:
                cap.release()

    def _read(self, res, now):
        p = res.hand_landmarks[0]

        def d(a, b):
            return math.hypot(p[a].x - p[b].x, p[a].y - p[b].y)

        palm = max(d(WRIST, MIDDLE_MCP), 1e-4)
        gap = d(THUMB_TIP, INDEX_TIP) / palm
        if self._pinch and gap > PINCH_OFF:
            self._pinch = False
        elif not self._pinch and gap < PINCH_ON:
            self._pinch = True
        extended = sum(1 for tip, pip in FINGERS if d(WRIST, tip) > d(WRIST, pip) * 1.12)
        ax, ay = p[INDEX_TIP].x - p[INDEX_MCP].x, p[INDEX_TIP].y - p[INDEX_MCP].y
        n = math.hypot(ax, ay) or 1.0
        x = (p[THUMB_TIP].x + p[INDEX_TIP].x) / 2
        y = (p[THUMB_TIP].y + p[INDEX_TIP].y) / 2
        return Hand(now, x, y, self._pinch, gap, extended >= 3 and not self._pinch, (ax / n, ay / n))


# ---------------------------------------------------------------- on-screen hand

KEY = "#ff00fe"
INK = "#2b2420"

ART = {
    "open": ["...#.#.#..",
             "...#.#.#.#",
             "...#.#.#.#",
             "#..#######",
             "##.#######",
             ".#########",
             "..########",
             "...######.",
             "...######."],
    "pinch": ["...##.....",
              "..#..#....",
              "..#..#.##.",
              "...##.###.",
              "..#######.",
              ".########.",
              "..#######.",
              "...#####..",
              "...#####.."],
    "point": ["....#.....",
              "....#.....",
              "....#.....",
              "....####..",
              "..#######.",
              ".########.",
              "..#######.",
              "...#####..",
              "...#####.."],
}
FILLS = {"open": "#fffaf3", "pinch": "#ffd9a8", "grab": "#d97757", "flick": "#8ec5ff", "slap": "#ffe27a"}

_u32 = ctypes.windll.user32


class HandCursor:
    """Click-through pixel hand that follows your real hand."""

    SIZE = 180

    def __init__(self, root, scale):
        self.cell = max(3, scale - 1)
        w = self.win = tk.Toplevel(root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.configure(bg=KEY)
        w.attributes("-transparentcolor", KEY)
        self.c = tk.Canvas(w, width=self.SIZE, height=self.SIZE, bg=KEY, highlightthickness=0, bd=0)
        self.c.pack()
        w.update_idletasks()
        self.hwnd = _u32.GetAncestor(self.c.winfo_id(), 2) or self.c.winfo_id()
        GWL_EXSTYLE = -20
        ex = _u32.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
        # layered + transparent (clicks go through) + tool window + no-activate
        _u32.SetWindowLongW(self.hwnd, GWL_EXSTYLE, ex | 0x80000 | 0x20 | 0x80 | 0x08000000)
        self.shown = True
        self.last = None
        self.hide()

    def show(self, x, y, pose="open", fill="open", arrow=None, power=0.0, label=None):
        key = (int(x), int(y), pose, fill, arrow and (round(arrow[0], 2), round(arrow[1], 2)), round(power, 2), label)
        if not self.shown:
            self.win.deiconify()
            self.shown = True
        if key == self.last:
            return
        self.last = key
        h = self.SIZE // 2
        self.win.geometry(f"+{int(x) - h}+{int(y) - h}")
        c, s = self.c, self.cell
        c.delete("all")
        if arrow:   # carrom flick: aim line + power ring
            ax, ay = arrow
            ln = 30 + 50 * power
            c.create_line(h, h, h + ax * ln, h + ay * ln, fill="#2f6fd6", width=4, arrow="last",
                          arrowshape=(12, 14, 5), dash=(6, 3))
            r = 22 + 10 * power
            c.create_oval(h - r, h - r, h + r, h + r, outline="#2f6fd6", width=3)
        art = ART[pose]
        rows, cols = len(art), len(art[0])
        ox, oy = h - cols * s // 2, h - rows * s // 2
        cells = [(cx, cy) for cy, row in enumerate(art) for cx, ch in enumerate(row) if ch == "#"]
        o = max(2, s // 2)
        for cx, cy in cells:   # outline pass
            c.create_rectangle(ox + cx * s - o, oy + cy * s - o, ox + (cx + 1) * s + o, oy + (cy + 1) * s + o,
                               fill=INK, outline="")
        col = FILLS.get(fill, FILLS["open"])
        for cx, cy in cells:
            c.create_rectangle(ox + cx * s, oy + cy * s, ox + (cx + 1) * s, oy + (cy + 1) * s, fill=col, outline="")
        if label:
            c.create_text(h, oy + rows * s + 14, text=label, fill=INK, font=("Segoe UI", 9, "bold"))
        _u32.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)

    def hide(self):
        if self.shown:
            self.win.withdraw()
            self.shown = False
            self.last = None

    def destroy(self):
        try:
            self.win.destroy()
        except tk.TclError:
            pass
