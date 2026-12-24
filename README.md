# Clawd 🦀 a tiny pixel pet for your Windows desktop

Clawd walks around your screen, sits on top of your windows, plays fetch and reacts to what you do.

## ⬇️ Download

**[Download Clawd.exe](https://github.com/iiakshat/clawd/releases/latest/download/Clawd.exe)** (Windows 10/11, about 30 MB). There's nothing to install: double-click it.

> Windows may say **"Windows protected your PC"**. It shows that for any new app that isn't from a big company. Click **More info**, then **Run anyway**.

**Updates are automatic** (from v1.1.0 on). Every few hours Clawd checks this repo's latest release. When there's a new one he downloads it, checks its SHA-256, and switches over the next time you're away from the keyboard. You can also use tray icon > **Check for updates**. Keep `Clawd.exe` in a folder you can write to (Desktop, Downloads...), not in Program Files.

## What he does

**Tray icon** (by the clock): right-click it for settings (size, sounds, speech bubbles, start with Windows), hide/show Clawd, bring him to your cursor, and quit. On Windows 11 it may sit behind the **^** arrow.

| Do this | He does |
|---|---|
| Right-click | menu: toys, games, sites, friends |
| Click | says hi |
| Double-click | listens for a voice command ("dance", "joke", "open youtube", "play fetch") |
| Triple-click | opens your favourite site (pick it in **Open > Edit links...**) |
| Drag and throw | he flies (throw him 3 times and he takes revenge) |
| Lift him up high and let go | he floats down slowly under a parachute or a bunch of balloons |
| Rub the cursor over him | petting |
| Ctrl+Alt+1 … 9 | opens quick link 1 … 9 from anywhere |

**Toys & treats:** throw the ball, rubber duck or frisbee and he fetches it back to you. He eats cookies, donuts and pizza. Coffee gives him the zoomies (then he crashes). He jumps to pop the balloon before it floats away. Right-click a toy to put it away.

**Games:** hide and seek, basketball (throw him through the hoop), Angry Clawd (a slingshot vs bug towers), and a 25-minute focus timer.

**His moments:** now and then he panics about an imaginary fire and runs for his life, or slumps under a tiny raincloud ("Claudey lag gaye!!").

**Friends:** invite Clawdia and Codex. They hang out, go on dates and fight.

**Wardrobe:** right-click > **Dress me up...** Hair, caps and hats, moustaches and beards, glasses, earrings, bracelets, necklaces, clothes, shoes, capes and wings, each in any colour, plus his body colour. Clawdia and Codex get their own outfits. He wears it on the desktop and in the LAN games.

**Festivals:** 23 days a year (the Indian calendar plus Christmas, New Year and Halloween), Clawd and his friends dress up by themselves and the bottom of the screen turns festive: snow, fireworks, diyas and sky lanterns, kites, Holi colours, bats and pumpkins... and every festival has a three-part story: something silly with Clawd, something sweet with Clawdia, and Codex pranking them (and getting it back). Snowman at Christmas, a fireworks bench at New Year, a soot-faced anaar at Diwali, a rakhi panic at Raksha Bandhan. The story plays only when you ask: right-click > **Festivals** > **Every festival** > pick one > **Play the story**, or **Preview** to have Clawd tell you what's coming. **Add a festival to today** celebrates any festival all day, even on a normal day. Outfits and background can each be switched off there too.

**LAN party:** right-click > **Games > Play with friends** (or the tray icon). Everyone on the same Wi-Fi opens it. One person clicks **Host a room**, the rest see the room and click **Join** (or **Join by IP** if the office network hides it). Up to 10 players, with chat and a leaderboard for the night. Online rooms across different networks: coming soon.

| Game | What it is |
|---|---|
| **Clawd Commandos** | A side-scrolling jetpack shooter on a map four screens wide. Guns all over the map, grenades, rockets, exploding barrels and blood. Free-for-all or Red vs Blue, plus optional bots. Every control can be remapped. |
| **Who's the Bug?** | A hidden-traitor game in a huge office at night. The Team does tasks. The Bugs knife people, sneak through vents and sabotage the lights and servers. Report bodies, call meetings, chat and vote someone out of the window. |
| **Clawd Chess** | Clean flat board in seven themes (Clawd orange, neon, green, wood, blue, grey, lilac), dark or light mode with an orange or neon accent, with crisp flat pieces or classic 3D ones. Standard chess or **Chess960**. Right-drag to draw arrows and circles. After a 1 v 1 game, **Rematch** swaps colours and the results show the match score. **Blunder Storm**: everyone races for 3 minutes to punish blunders (your own reviewed blunders join the puzzles). **1 v 1 tables**: everyone is paired up (the odd one out plays Codex, the bot; alone you just play Codex). **Team vote**: the whole room in two teams, everyone drags the move they want and the most-voted move is played. Player cards top and bottom with clocks, draw offers, a pop-out chat with emoji, and **Clawd-face reactions** (keys 1-6). A compact move list writes down every move (click a move to see that position) with a note under it (book move, grade, Clawd's comment), every finished game is saved on your PC, and **My chess games** (home screen, or after a match) opens any old game for Clawd to review. The saved files are standard PGN, so chess.com and lichess can open them too. Rated games use Glicko-2 like the big chess sites (Bullet, Blitz, Rapid) and the **Ratings** dashboard shows everyone's. After the game, Clawd's **Game review** grades every move (brilliant, great, best... miss, mistake, blunder), lets you **retry** your key mistakes, shows the best move as a hologram, gives each player's accuracy and names the opening ("Sicilian Defense: Najdorf Variation, B90"). Clawd stands in the corner by the board and reacts: he covers his eyes when you're in check, dozes off if you think too long, cheers good moves and facepalms at blunders in the review. Click him for a tip. Codex the bot chats back. Your desktop Clawd sits down to watch while you play. Wood-sound pieces, Clawd's babble voice and quiet animations (moves slide, knights hop, the mated king tips over), with volume per group in 🎨 and a mute button (or M). |

Game sound effects come from CC0 and CC-BY packs; the authors are credited in [games/sfx/CREDITS.txt](games/sfx/CREDITS.txt).

Chess opening names come from [lichess-org/chess-openings](https://github.com/lichess-org/chess-openings) (CC0). If [Stockfish](https://stockfishchess.org) is installed (on PATH, or `stockfish*.exe` in Clawd's data folder), the game review uses it; otherwise Clawd's own engine does the analysis.

**Quick links:** right-click > **Open > Edit links...** and add any website or app. Each one gets a voice command ("open <name>") and a Ctrl+Alt shortcut.

## Run from source

```
pip install pillow pygame-ce
pythonw clawd.py
```

Optional extras for the source version: `pip install vosk sounddevice` plus a Vosk model in `%APPDATA%\Clawd\models` (better offline voice), and `pip install mediapipe opencv-python` (webcam hand control: pinch to grab him).

Build the exe yourself: `pip install pyinstaller pillow pygame-ce` then `python build_exe.py` (output: `dist\Clawd.exe`).

Release a new version (for the repo owner): bump `VERSION` in `version.py`, then run `python publish_release.py "what changed"`. It builds the exe, pushes, creates the GitHub release `v<VERSION>` and uploads `Clawd.exe`. Everyone's copy picks it up within a few hours.

Try a game alone: `python -m games.dev commando --opt bots=4` or `python -m games.dev chess` (see `games/dev.py`). Settings and logs live in `%APPDATA%\Clawd`, or in a `ClawdData` folder next to `clawd.py` / `Clawd.exe` if you create one (portable: nothing written to C:).
