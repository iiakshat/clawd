"""Who's the Bug? - a LAN social-deduction game for Clawd.

A big tech office at night. Most players are the Team (developers finishing their tasks); 1-3 are secretly Bugs
who sabotage the office and take the Team out one by one. Find the Bugs and vote them out before it's too late.

    world.py   the office map + shared geometry (collision, vision segments, line of sight)
    server.py  the host-side referee (roles, kills, tasks, sabotage, meetings, votes, win)
    client.py  everything a player sees and does (with art.py, light.py, tasks.py, screens.py)
"""
import os

META = {
    "id": "bug",
    "name": "Who's the Bug?",
    "tagline": "Finish your tasks... but one of your colleagues is a Bug with a knife.",
    "min_players": 2 if os.environ.get("CLAWD_DEV") == "1" else 4,
    "max_players": 10,
    "options": [
        {"key": "bugs", "label": "Bugs", "default": 2, "choices": [[1, "1"], [2, "2"], [3, "3"]]},
        {"key": "kill_cd", "label": "Kill cooldown", "default": 30, "choices": [[20, "20 s"], [30, "30 s"], [45, "45 s"]]},
        {"key": "discuss", "label": "Discussion", "default": 30, "choices": [[15, "15 s"], [30, "30 s"], [60, "60 s"]]},
        {"key": "vote", "label": "Voting", "default": 60, "choices": [[30, "30 s"], [60, "60 s"], [90, "90 s"]]},
        {"key": "tasks", "label": "Tasks per player", "default": 6, "choices": [[4, "4"], [6, "6"], [8, "8"]]},
        {"key": "confirm", "label": "Confirm ejects", "default": "on", "choices": [["on", "On"], ["off", "Off"]]},
        {"key": "anon", "label": "Anonymous votes", "default": "off", "choices": [["off", "Off"], ["on", "On"]]},
        {"key": "speed", "label": "Player speed", "default": "normal",
         "choices": [["normal", "Normal"], ["fast", "Fast"]]},
        {"key": "meetings", "label": "Emergency meetings each", "default": 1, "choices": [[1, "1"], [2, "2"], [3, "3"]]},
    ],
    "actions": [
        ("up", "Move up", ["w", "up"]),
        ("down", "Move down", ["s", "down"]),
        ("left", "Move left", ["a", "left"]),
        ("right", "Move right", ["d", "right"]),
        ("use", "Use / interact", ["e", "space"]),
        ("report", "Report body", ["r"]),
        ("kill", "Kill (Bugs)", ["q"]),
        ("vent", "Vent (Bugs)", ["v"]),
        ("sabotage", "Sabotage menu (Bugs)", ["tab"]),
        ("map", "Map", ["m"]),
        ("chat", "Chat (meetings, ghosts)", ["return"]),
    ],
    "help": [
        "Team: do your tasks (yellow markers, E to use). Find the Bugs and vote them out.",
        "Bugs: Q to take someone out, V to hide in vents, Tab to sabotage. Blend in!",
        "R reports a body, the red button in the Meeting Room calls a meeting. M shows the map.",
        "Meetings: Enter to chat, click a player to vote. Ghosts chat only with ghosts.",
    ],
}

from .server import Server  # noqa: E402
from .client import Client  # noqa: E402
