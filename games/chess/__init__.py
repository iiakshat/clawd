"""Clawd Chess - chess for the LAN party (see games/base.py for the contract).

Two ways to play:
    tables   everyone is paired up 1 v 1 on their own board (the odd one out plays Codex, the bot);
             finished players watch the other tables. One player alone just plays Codex.
    teams    White crabs v Black crabs on one board: on your team's turn everyone drags the move they want,
             the most-voted move is played when everyone has voted or the vote timer runs out.

    storm    Blunder Storm (storm.py): everyone races through the same puzzles for 3 minutes, find the move that
             punishes each blunder; players' own blunders from reviewed games join the run.

Variant: standard chess or Chess960 (the back rows shuffled, same for both sides). After a 1 v 1 game both
players can ask for a rematch (colours swap); the results then show the match score.

    rules.py   the rules (moves, check, mate, draws, notation, Chess960)    engine.py  Codex, the bot
    server.py  the referee: pairing, clocks, votes, draws, resigning, rematches, results
    client.py  state, messages & input           paint.py  the game screen (layout and drawing)
    art.py     board themes, pieces & sounds     pieces.py the flat SVG piece set
    hud.py     buttons, clocks, chat, Clawd faces    coach.py  Clawd the coach (his words, Codex's banter)
    buddy.py   Clawd standing in his corner      fx.py     particles, floating text, easing
    review.py  game review (grades, accuracy)    library.py  finished games saved as PGN files ("My games")
    openings.py / ratings.py   opening names (ECO), Glicko-2 ratings
"""
META = {
    "id": "chess",
    "name": "Clawd Chess",
    "tagline": "1 v 1 tables or the whole room in two voting teams",
    "min_players": 1,
    "max_players": 10,
    "viewer": "My chess games",
    "options": [
        {"key": "mode", "label": "Mode", "default": "tables",
         "choices": [["tables", "1 v 1 tables"], ["teams", "Team vote"], ["storm", "Blunder Storm"]]},
        {"key": "variant", "label": "Variant", "default": "standard",
         "choices": [["standard", "Standard"], ["chess960", "Chess960"]]},
        {"key": "clock", "label": "Clock", "default": 5,
         "choices": [[3, "3 min + 2 s"], [5, "5 min + 3 s"], [10, "10 min + 5 s"], [0, "No clock"]]},
        {"key": "vote", "label": "Team vote time", "default": 20,
         "choices": [[10, "10 s"], [20, "20 s"], [40, "40 s"]]},
        {"key": "skill", "label": "Codex (bot)", "default": "normal",
         "choices": [["easy", "Easy"], ["normal", "Normal"], ["hard", "Hard"]]},
    ],
    "actions": [
        ("flip", "Flip the board", ["f"]),
        ("mute", "Mute sounds", ["m"]),
        ("tables", "All tables (hold)", ["tab"]),
        ("back", "Previous move (review)", ["left"]),
        ("fwd", "Next move (review)", ["right"]),
        ("chat", "Chat", ["return", "t"]),
        ("emote1", "React: nice", ["1"]),
        ("emote2", "React: haha", ["2"]),
        ("emote3", "React: wow", ["3"]),
        ("emote4", "React: oops", ["4"]),
        ("emote5", "React: grr", ["5"]),
        ("emote6", "React: dizzy", ["6"]),
    ],
    "help": [
        "Drag or click to move. Right-drag draws arrows (Shift red, Ctrl blue)",
        "Arrows replay moves, F flips, M mutes, Tab shows every table",
        "Enter chats, 1-6 react with Clawd's face",
        "Team vote: the most-voted move is played",
        "Blunder Storm: punish each blunder. 3 minutes, a miss costs 10 s",
    ],
}


def _storm(opts):
    return (opts or {}).get("mode") == "storm"


def _server(room, players, opts):
    if _storm(opts):
        from .storm import StormServer
        return StormServer(room, players, opts)
    from .server import Server
    return Server(room, players, opts)


def _client(ctx):
    if _storm(getattr(ctx, "opts", None)) and not getattr(ctx, "offline", False):
        from .storm import StormClient
        return StormClient(ctx)
    from .client import Client
    return Client(ctx)


def __getattr__(name):
    # Server / Client load lazily so the lobby can read META without pygame-heavy imports; they are factories
    # that pick the Blunder Storm classes for mode "storm"
    if name == "Server":
        return _server
    if name == "Client":
        return _client
    raise AttributeError(name)
