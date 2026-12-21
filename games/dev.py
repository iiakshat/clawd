"""dev.py - run one game straight away on this PC, for development and tests.

    python -m games.dev commando                         host a room, start Clawd Commandos, play in a window
    python -m games.dev bug --dummies 4                  + 4 idle extra players (real network clients, no window)
    python -m games.dev commando --opt bots=4 --opt mode=teams
    python -m games.dev bug --join 127.0.0.1             join a room hosted by another process (2nd real window)
    python -m games.dev bug --dummies 2 --wait 4         host waits until 4 players are in the room before starting
    python -m games.dev commando --headless --frames 600 --shot 300:a.png --shot 600:b.png
                                                         no window/sound; run N frames as fast as possible and save
                                                         the 1280x720 screen at those frame numbers, then exit
Set CLAWD_DEV=1 to let games allow fewer players than usual (they read it themselves).
Runs the real hub: lobby, networking over 127.0.0.1, the game's Server in the room thread and its Client.
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("game", nargs="?", default="commando")
    ap.add_argument("--dummies", type=int, default=0)
    ap.add_argument("--opt", action="append", default=[], help="key=value lobby option")
    ap.add_argument("--join", default=None)
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--frames", type=int, default=0)
    ap.add_argument("--shot", action="append", default=[], help="FRAME:path.png")
    ap.add_argument("--name", default=None)
    ap.add_argument("--wait", type=int, default=0, help="start only once this many players have joined")
    a = ap.parse_args(argv)
    if a.headless:
        os.environ["SDL_VIDEODRIVER"] = "dummy"
        os.environ["SDL_AUDIODRIVER"] = "dummy"
    os.environ.setdefault("CLAWD_DEV", "1")
    opts = dict(o.split("=", 1) for o in a.opt if "=" in o)
    shots = {}
    for s in a.shot:
        n, _, path = s.partition(":")
        if n.isdigit() and path:
            shots[int(n)] = path
    dev = {"game": None if a.join else a.game, "dummies": a.dummies, "opts": opts, "join": a.join,
           "headless": a.headless, "wait": a.wait, "frames": a.frames or (max(shots) if shots else 0), "shots": shots}
    from games import hub
    app = hub.App(dev)
    if a.name:
        app.name = a.name
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
