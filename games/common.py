"""Shared bits for the LAN games: paths, settings (games.json), logging, the logical screen size."""
import json
import os
import sys
import time

from datadir import APP_DIR    # %APPDATA%\Clawd, or ClawdData next to the app (portable mode)
PET_SETTINGS = os.path.join(APP_DIR, "settings.json")    # the desktop pet's settings (outfits): read only here
GAMES_CFG = os.path.join(APP_DIR, "games.json")          # name, controls, volume, last IP
LOG = os.path.join(APP_DIR, "games.log")

W, H = 1280, 720            # logical screen; the window scales it (pygame.SCALED)
FPS = 60
PROTO = 1                   # LAN protocol version: rooms with another number are shown but can't be joined

HERE = os.path.dirname(os.path.abspath(__file__))


def resource(*parts):
    """Path of a bundled file under games/ (works from source and from the PyInstaller exe)."""
    base = getattr(sys, "_MEIPASS", None)
    root = os.path.join(base, "games") if base else HERE
    return os.path.join(root, *parts)


def log(msg):
    try:
        os.makedirs(APP_DIR, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + str(msg) + "\n")
    except Exception:
        pass


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def load_cfg():
    return _load(GAMES_CFG)


def save_cfg(cfg):
    try:
        os.makedirs(APP_DIR, exist_ok=True)
        tmp = GAMES_CFG + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=1)
        os.replace(tmp, GAMES_CFG)
    except Exception as e:
        log(f"save_cfg: {e!r}")


def my_outfit():
    """The outfit Clawd wears on the desktop (from the wardrobe)."""
    import outfit
    return outfit.clean(_load(PET_SETTINGS).get("outfits", {}).get("clawd"))


def default_name():
    try:
        name = os.getlogin()
    except Exception:
        name = os.environ.get("USERNAME", "")
    name = "".join(ch for ch in name if ch.isalnum() or ch in " _-.")[:14].strip()
    return name.capitalize() if name else "Crab"


def app_version():
    try:
        from version import VERSION
        return VERSION
    except Exception:
        return "?"
