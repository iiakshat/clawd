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

**LAN party:** right-click > **Games > Play with friends** (or the tray icon). Everyone on the same Wi-Fi opens it. One person clicks **Host a room**, the rest see the room and click **Join** (or **Join by IP** if the office network hides it). Up to 10 players, with chat and a leaderboard for the night. Online rooms across different networks: coming soon.

| Game | What it is |
|---|---|
| **Clawd Commandos** | A side-scrolling jetpack shooter on a map four screens wide. Guns all over the map, grenades, rockets, exploding barrels and blood. Free-for-all or Red vs Blue, plus optional bots. Every control can be remapped. |
| **Who's the Bug?** | A hidden-traitor game in a huge office at night. The Team does tasks. The Bugs knife people, sneak through vents and sabotage the lights and servers. Report bodies, call meetings, chat and vote someone out of the window. |

Game sound effects come from CC0 and CC-BY packs; the authors are credited in [games/sfx/CREDITS.txt](games/sfx/CREDITS.txt).

**Quick links:** right-click > **Open > Edit links...** and add any website or app. Each one gets a voice command ("open <name>") and a Ctrl+Alt shortcut.

## Run from source

```
pip install pillow pygame-ce
pythonw clawd.py
```

Optional extras for the source version: `pip install vosk sounddevice` plus a Vosk model in `%APPDATA%\Clawd\models` (better offline voice), and `pip install mediapipe opencv-python` (webcam hand control: pinch to grab him).

Build the exe yourself: `pip install pyinstaller pillow pygame-ce` then `python build_exe.py` (output: `dist\Clawd.exe`).

Release a new version (for the repo owner): bump `VERSION` in `version.py`, then run `python publish_release.py "what changed"`. It builds the exe, pushes, creates the GitHub release `v<VERSION>` and uploads `Clawd.exe`. Everyone's copy picks it up within a few hours.

Try a game alone: `python -m games.dev commando --opt bots=4` (see `games/dev.py`). Settings and logs live in `%APPDATA%\Clawd`.
