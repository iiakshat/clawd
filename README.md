# Clawd 🦀 a tiny pixel pet for your Windows desktop

Clawd walks around your screen, sits on top of your windows, plays fetch and reacts to what you do.

## ⬇️ Download

**[Download Clawd.exe](https://github.com/iiakshat/clawd/releases/latest/download/Clawd.exe)** (Windows 10/11, about 20 MB). There's nothing to install: double-click it.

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

**Quick links:** right-click > **Open > Edit links...** and add any website or app. Each one gets a voice command ("open <name>") and a Ctrl+Alt shortcut.

## Run from source

```
pip install pillow
pythonw clawd.py
```

Optional extras for the source version: `pip install vosk sounddevice` plus a Vosk model in `%APPDATA%\Clawd\models` (better offline voice), and `pip install mediapipe opencv-python` (webcam hand control: pinch to grab him).

Build the exe yourself: `pip install pyinstaller pillow` then `python build_exe.py` (output: `dist\Clawd.exe`).

Release a new version (for the repo owner): bump `VERSION` in `clawd.py`, then run `python publish_release.py "what changed"`. It builds the exe, pushes, creates the GitHub release `v<VERSION>` and uploads `Clawd.exe`. Everyone's copy picks it up within a few hours.

Settings and logs live in `%APPDATA%\Clawd`.
