"""audio.py - sound effects for the games (pygame mixer, many sounds at once, positional).

    audio.play("pistol")                         # UI / my own sounds
    audio.play("explosion", pos=(x, y))          # in the world: quieter and panned by distance from the listener
    audio.listener = (cam_x, cam_y)              # set every frame to the camera centre
    audio.loop("jetpack:3", "jetpack", pos=...)  # start or keep a looping sound (call every frame while it plays)
    audio.stop_loop("jetpack:3")
Sounds and their levels come from games/sfx/manifest.json ({"name": {"files": [...], "gain": 0.8, "loop": bool}}).
A game may add its own sounds with audio.add(name, [pygame Sound], gain). A missing sound is silent, never an error.
"""
import json
import math
import os
import random

import pygame

from games.common import log, resource


class Audio:
    def __init__(self, volume=0.8):
        self.ok = False
        self.volume = volume
        self.sounds = {}            # name -> ([Sound], gain)
        self.loops = {}             # key -> (channel, name, last touched frame)
        self.frame = 0
        self.listener = (0.0, 0.0)
        self.hear = 1500.0          # px: beyond this a positional sound is silent
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.pre_init(44100, -16, 2, 512)
                pygame.mixer.init()
            pygame.mixer.set_num_channels(48)
            pygame.mixer.set_reserved(0)
            self.ok = True
        except Exception as e:
            log(f"audio off: {e!r}")
            return
        self.load()

    def load(self):
        folder = resource("sfx")
        try:
            with open(os.path.join(folder, "manifest.json"), encoding="utf-8") as f:
                manifest = json.load(f)
        except Exception as e:
            log(f"sfx manifest: {e!r}")
            manifest = {}
        for name, spec in manifest.items():
            files = spec.get("files", []) if isinstance(spec, dict) else []
            snds = []
            for fn in files:
                try:
                    snds.append(pygame.mixer.Sound(os.path.join(folder, fn)))
                except Exception as e:
                    log(f"sfx {fn}: {e!r}")
            if snds:
                self.sounds[name] = (snds, float(spec.get("gain", 1.0)))

    def has(self, name):
        return name in self.sounds

    def add(self, name, snds, gain=1.0):
        """Register sounds a game makes itself (e.g. synthesized at start-up) under a name for play()."""
        if snds:
            self.sounds[name] = (list(snds), float(gain))

    def _mix(self, pos, volume, gain):
        v = self.volume * volume * gain
        if pos is None:
            return v, v
        dx = pos[0] - self.listener[0]
        dy = pos[1] - self.listener[1]
        d = math.hypot(dx, dy)
        if d >= self.hear:
            return 0.0, 0.0
        v *= (1.0 - d / self.hear) ** 1.6
        pan = max(-1.0, min(1.0, dx / 900.0))
        return v * min(1.0, 1.0 - pan * 0.7), v * min(1.0, 1.0 + pan * 0.7)

    def play(self, name, pos=None, volume=1.0, pitch_var=True):
        """Play a one-shot. Returns the channel (or None)."""
        if not self.ok or name not in self.sounds:
            return None
        snds, gain = self.sounds[name]
        left, right = self._mix(pos, volume, gain)
        if left <= 0.003 and right <= 0.003:
            return None
        ch = pygame.mixer.find_channel(True)
        if not ch:
            return None
        ch.play(random.choice(snds))
        ch.set_volume(left, right)
        return ch

    def loop(self, key, name, pos=None, volume=1.0):
        """Keep a looping sound going (call each frame); stops by itself a frame after you stop calling."""
        if not self.ok or name not in self.sounds:
            return
        snds, gain = self.sounds[name]
        left, right = self._mix(pos, volume, gain)
        ch = self.loops.get(key, (None,))[0]
        if ch is None or not ch.get_busy():
            ch = pygame.mixer.find_channel(True)
            if not ch:
                return
            ch.play(snds[0], loops=-1, fade_ms=40)
        ch.set_volume(left, right)
        self.loops[key] = (ch, name, self.frame)

    def stop_loop(self, key, fade_ms=120):
        hit = self.loops.pop(key, None)
        if hit and hit[0]:
            hit[0].fadeout(fade_ms)

    def tick(self):
        """Once per frame (the hub does this): stops loops nobody kept alive."""
        self.frame += 1
        for key, (ch, _name, last) in list(self.loops.items()):
            if self.frame - last > 2:
                self.stop_loop(key)

    def stop_all(self):
        for key in list(self.loops):
            self.stop_loop(key, 60)
        if self.ok:
            pygame.mixer.stop()
