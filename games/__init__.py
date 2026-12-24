"""Clawd's LAN games. Each game is a module with META, Server and Client (see games/base.py).

    python clawd.py --games          the games window (hub: host / join a room on your Wi-Fi)
    python -m games.dev commando     run one game straight away on this PC (for development)
"""
import importlib

# id -> module (in the order the hub lists them)
GAMES = {
    "commando": "games.commando",
    "bug": "games.bug",
    "chess": "games.chess",
}


def load(game_id):
    """The game's module (META, Server, Client)."""
    return importlib.import_module(GAMES[game_id])


def meta(game_id):
    try:
        return load(game_id).META
    except Exception:
        return {"id": game_id, "name": game_id, "min_players": 1, "max_players": 10, "options": [], "actions": []}


def default_opts(game_id):
    return {o["key"]: o["default"] for o in meta(game_id).get("options", [])}
