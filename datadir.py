"""datadir.py - where Clawd keeps his files (settings, logs, saved games, caches, event files).

    from datadir import APP_DIR

The first that applies:
    1. the CLAWD_HOME environment variable (a folder path)
    2. a folder named ClawdData next to Clawd.exe (or next to clawd.py when run from source): "portable mode",
       so nothing is written to the C: drive when the app lives on another drive
    3. %APPDATA%\\Clawd (the default)
Standard library only. Never raises.
"""
import os
import sys

PORTABLE = "ClawdData"


def _find():
    try:
        env = os.environ.get("CLAWD_HOME", "").strip()
        if env:
            return os.path.abspath(env)
        here = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
        if os.path.isdir(os.path.join(here, PORTABLE)):
            return os.path.join(here, PORTABLE)
    except Exception:
        pass
    return os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "Clawd")


APP_DIR = _find()
