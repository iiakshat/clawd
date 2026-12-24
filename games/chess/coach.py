"""coach.py - Clawd at the chess board: he watches your game, reacts, names the opening, gives tips when you click
him, narrates the review, and tells the desktop pet how it went (so Clawd on your desktop cheers or sulks too).

    coach = Coach(outfit, sfx=play)    # the outfit Clawd wears on your desktop; sfx(name) plays his babble
    coach.say("text", secs, pose)      # pose: an avatar pose ("happy", "scared", "sad", "wave0"...)
    coach.update(dt); coach.text, coach.busy()    # his words: paint.py shows them in the note under the moves
                                       # (Clawd himself stands by the board: buddy.py)
    coach.frame_pose()                 # the pose he should wear now (mouth flapping while he talks)
    codex_line("capture", rng)         # a line of banter for Codex, the bot
    tell_pet("win", "I won at chess!")  # one line in %APPDATA%\\Clawd\\game_events.jsonl for the desktop pet

Pet events: start (the pet sits down to watch), check, capture (live news while it watches), win / loss / draw,
stop (left mid-game: the pet stops watching).

During a game he never suggests moves (that would be cheating): he reacts to what happened and names openings.
The engine's opinion only comes out in the review, after the game.
"""
import json
import os
import random
import time

from games.common import APP_DIR, log

from . import openings

EVENTS = os.path.join(APP_DIR, "game_events.jsonl")

TIPS = [
    "Fight for the centre: pawns on e4/d4 (or e5/d5) give your pieces room.",
    "Knights before bishops is a good habit: you usually know where knights belong first.",
    "Castle early. A king in the middle gets hit when the centre opens.",
    "Don't move the same piece twice in the opening without a good reason.",
    "Rooks love open files. Put them where the pawns are gone.",
    "Before every move ask: what does my opponent's last move want?",
    "Checks, captures, threats: look at those first, for both sides.",
    "A knight on the rim is dim. In the centre it hits eight squares.",
    "Trade pieces when you're ahead, keep them when you're behind.",
    "In the endgame the king is a fighting piece. Walk it to the middle!",
    "Passed pawns must be pushed.",
    "Two bishops on an open board are worth a little more than bishop and knight.",
    "When you see a good move, look for a better one.",
    "Don't grab a pawn if it costs you three moves of development.",
    "Your worst piece is usually the one to improve next.",
]
START_LINES = ["Good luck! I'll be watching 👀", "Let's play! Centre, develop, castle 🦀", "Deep breath. You got this!"]
CHECK_ME = ["Check! Your king needs help!", "Uh oh, check!", "Check! Block, move or take!"]
CHECK_THEM = ["Check! Nice pressure.", "Check! Keep it coming.", "Ooh, check!"]
CAPTURE_BIG = {"q": "The queen is gone!", "r": "A whole rook!", "b": "Bishop down!", "n": "Knight captured!"}
WIN = ["YOU WON!! 🎉 That was beautiful.", "Checkmate! I knew you could do it 🦀", "Victory! Want to review it?"]
LOSS = ["Ouch. We'll get them next time 💪", "Good fight. Let's look at the review together?", "Chess is hard. Rematch?"]
DRAW = ["A draw! Honours even 🤝", "Half a point each. Fair!"]
BABBLE_GAP = 0.075        # s between Clawd's voice blips
CODEX = {
    "start": ["let's dance, little crab 🤖", "booting chess.exe... ready", "i've seen 10 million games. no pressure"],
    "capture": ["yoink.", "thank you for your service", "mine now 🤖", "nom."],
    "lost": ["hey! i needed that", "that was... calculated. probably", "ow. my circuits"],
    "check": ["check! beep boop", "knock knock. it's check", "your king looks nervous"],
    "think": ["take your time. i have all the cycles", "still there? 🤖", "loading your move..."],
    "win": ["gg. back to the server room 🤖", "checkmate. i'll be gentle next time", "good game, human"],
    "loss": ["error 404: win not found", "well played! rebooting my pride", "you beat the machine 👏"],
    "draw": ["a draw. our circuits are even", "peace, crab 🤝"],
}


def codex_line(kind, rng=random):
    return rng.choice(CODEX.get(kind) or [""])


def tell_pet(ev, text="", **extra):
    """Let the desktop pet know (clawd.py polls this file). Never raises."""
    try:
        os.makedirs(APP_DIR, exist_ok=True)
        if os.path.exists(EVENTS) and os.path.getsize(EVENTS) > 64 * 1024:
            open(EVENTS, "w").close()
        line = json.dumps({"t": time.time(), "game": "chess", "ev": ev, "text": text, **extra}, ensure_ascii=False)
        with open(EVENTS, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception as e:
        log(f"chess pet event: {e!r}")


class Coach:
    def __init__(self, outfit=None, seed=None, sfx=None):
        self.outfit = outfit or {}
        self.sfx = sfx
        self.blips = 0
        self.blip_next = 0.0
        self.rng = random.Random(seed)
        self.text = ""
        self.until = 0.0
        self.t0 = 0.0
        self.pose = "idle"
        self.pose_until = 0.0
        self.now = 0.0
        self.hop = 0.0
        self.family = None
        self.named = set()
        self.low_warned = False
        self.tip_i = self.rng.randrange(len(TIPS))
        self.book = openings.book()

    # ------------------------------------------------------------ talking
    def say(self, text, secs=None, pose=None, hop=False):
        self.text = text
        self.t0 = self.now
        self.until = self.now + (secs if secs is not None else 2.6 + len(text) * 0.045)
        self.blips = min(14, max(2, len(text) // 5))
        self.blip_next = self.now
        if pose:
            self.pose, self.pose_until = pose, self.now + min(3.0, self.until - self.now)
        if hop:
            self.hop = 0.35

    def busy(self):
        return self.now < self.until

    def tip(self):
        self.tip_i = (self.tip_i + 1) % len(TIPS)
        self.say("Tip: " + TIPS[self.tip_i], pose="wave1", hop=True)

    # ------------------------------------------------------------ reactions
    def on_start(self, me_side, opp):
        if me_side:
            col = "White" if me_side == "w" else "Black"
            self.say(f"You're {col} vs {opp}. " + self.rng.choice(START_LINES), 4.5, "wave0", True)
            tell_pet("start", f"chess time! go get {opp}!")
        else:
            self.say("We're watching this one. Grab some popcorn 🍿", 4, "wave0")

    def on_move(self, before, after, san, mine, captured):
        """A move was played on the board I'm watching. mine: True / False / None (I'm not playing)."""
        hit = self.book.lookup(after)
        if hit and hit[1] not in self.named:
            self.named.add(hit[1])
            fam = openings.family(hit[1])
            if fam != self.family:
                self.family = fam
                idea = openings.idea(hit[1])
                first = idea.split(". ")[0].rstrip(".") + "." if idea else ""
                self.say(f"Ooh, the {hit[1]} ({hit[0]})! {first}", 6.5, "happy", True)
                if mine is not None:
                    tell_pet("opening", f"ooh, the {fam}!")
                return
        if mine is not None and ("+" in san or captured):
            tell_pet("check" if "+" in san else "capture", "check!" if "+" in san else "ooh, a capture!")
        if "#" in san:
            return
        if "+" in san:
            if mine is False:
                self.say(self.rng.choice(CHECK_ME), 2.4, "scared", True)
            elif mine:
                self.say(self.rng.choice(CHECK_THEM), 2.2, "happy")
            return
        if captured and captured.lower() in CAPTURE_BIG and not self.busy():
            line = CAPTURE_BIG[captured.lower()]
            if mine:
                self.say(line + " Nice grab 😎", 2.4, "happy", True)
            elif mine is False:
                self.say(line + " ...that one hurt.", 2.4, "sad")
            else:
                self.say(line, 2.0, "scared")
            return
        if san.startswith("O-O") and mine and not self.busy():
            self.say("Castled! King tucked in safe 🏰", 2.2, "happy")
            return
        if "=" in san and not self.busy():
            self.say("Promotion! A brand new " + {"Q": "queen 👑", "R": "rook", "B": "bishop", "N": "knight 🐴"}.get(
                san.split("=")[1][:1], "piece") + "!", 2.6, "happy", True)

    def on_low_time(self):
        if not self.low_warned:
            self.low_warned = True
            self.say("Tick tock! Under 10 seconds ⏰ Move!", 2.5, "scared", True)

    def on_end(self, score, why, opp):
        """score: 1 / 0.5 / 0 for me, or None when I was only watching."""
        if score is None:
            self.say(f"Game over: {why}.", 3.5)
            return
        if score == 1:
            self.say(self.rng.choice(WIN), 6, "happy", True)
            tell_pet("win", f"you beat {opp} at chess!! ({why})")
        elif score == 0:
            self.say(self.rng.choice(LOSS), 6, "sad")
            tell_pet("loss", f"{opp} won that one ({why})... rematch?")
        else:
            self.say(self.rng.choice(DRAW), 5, "idle")
            tell_pet("draw", f"a draw with {opp} ({why})")

    def on_rating(self, cat, old, new):
        d = round(new) - round(old)
        if d >= 0:
            self.say(f"{cat} rating {round(new)} (+{d}) 📈", 4, "happy", True)
        else:
            self.say(f"{cat} rating {round(new)} ({d}). It'll come back 💪", 4, "sad")

    # ------------------------------------------------------------ frame
    def update(self, dt):
        self.now += dt
        if self.blips and self.now >= self.blip_next:
            self.blips -= 1
            self.blip_next = self.now + BABBLE_GAP * random.uniform(0.8, 1.4)
            if self.sfx:
                try:
                    self.sfx("chess_babble")
                except Exception:
                    pass
        self.hop = max(0.0, self.hop - dt)
        if self.now > self.pose_until:
            self.pose = "idle"

    def frame_pose(self):
        if self.pose != "idle":
            if self.pose in ("wave0", "wave1"):
                return "wave0" if int(self.now * 5) % 2 else "wave1"
            return self.pose
        if self.busy() and int(self.now * 8) % 2 and self.now - self.t0 < 1.2:
            return {"mouth": "o"}
        return "blink" if (self.now % 4.3) < 0.13 else "idle"
