"""Clawd Commandos - a side-view jetpack arena shooter for the LAN party (see games/base.py for the contract).

    server.py   host logic (damage, deaths, pickups, projectiles, explosions, barrels, bots, score)
    bots.py     computer crabs          physics.py  shared crab movement     level.py  the map "Neon Harbor"
    client.py   input, prediction, interpolation, camera, sound   render.py / fx.py / hud.py  the look
"""
META = {
    "id": "commando",
    "name": "Clawd Commandos",
    "tagline": "Jetpack crab deathmatch over a neon harbour city",
    "min_players": 1,
    "max_players": 10,
    "options": [
        {"key": "mode", "label": "Mode", "default": "ffa",
         "choices": [["ffa", "Free for all"], ["teams", "Red vs Blue"]]},
        {"key": "kills", "label": "Kill limit", "default": 20,
         "choices": [[10, "10 kills"], [20, "20 kills"], [30, "30 kills"]]},
        {"key": "time", "label": "Time limit", "default": 8,
         "choices": [[5, "5 minutes"], [8, "8 minutes"], [12, "12 minutes"]]},
        {"key": "bots", "label": "Bots", "default": 2,
         "choices": [[0, "No bots"], [2, "2 bots"], [4, "4 bots"], [6, "6 bots"], [8, "8 bots"]]},
        {"key": "skill", "label": "Bot skill", "default": "normal",
         "choices": [["easy", "Easy"], ["normal", "Normal"], ["hard", "Hard"]]},
    ],
    "actions": [
        ("left", "Move left", ["a", "left"]),
        ("right", "Move right", ["d", "right"]),
        ("jet", "Jetpack", ["w", "up"]),
        ("down", "Crouch / drop down", ["s", "down"]),
        ("jump", "Jump", ["space"]),
        ("fire", "Fire", ["mouse1", "j"]),
        ("zoom", "Zoom / scope", ["mouse3", "l"]),
        ("reload", "Reload", ["r"]),
        ("switch", "Switch weapon", ["q", "wheeldown"]),
        ("pickup", "Pick up / swap weapon", ["e"]),
        ("melee", "Melee (knife)", ["v", "f"]),
        ("grenade", "Grenade (hold, release)", ["g"]),
        ("scores", "Scoreboard (hold)", ["tab"]),
        ("aim_up", "Aim up (keyboard aim)", ["i"]),
        ("aim_down", "Aim down (keyboard aim)", ["k"]),
    ],
    "help": [
        "A/D move, W jetpack, Space jump, S crouch (S+Space drops through girders)",
        "Mouse aims, left click fires, right click zooms (sniper scope). No mouse? I/K aim, J fires",
        "Q or wheel swaps your 2 weapons, E picks up the one on the floor, R reloads",
        "V knife (a stab from behind kills), hold G to aim a grenade, release to throw",
        "Shoot the red barrels! Hold Tab for the scoreboard. Teams: kill limit x2",
    ],
}


def __getattr__(name):
    # Server / Client load lazily so the lobby can read META without pygame-heavy imports
    if name == "Server":
        from .server import Server
        return Server
    if name == "Client":
        from .client import Client
        return Client
    raise AttributeError(name)
