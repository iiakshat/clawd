# CLAUDE.md

Clawd: a pixel-art desktop pet for Windows (Tkinter + Win32 via ctypes) plus LAN party games (pygame-ce).
Python, Windows only. Ships as a single `Clawd.exe` (PyInstaller) that updates itself from GitHub Releases.

## Run / test / build

```
pip install pillow pygame-ce
pythonw clawd.py                                   # the pet (python clawd.py to see errors; CLAWD_DEBUG=1 re-raises)
python clawd.py --games                            # the LAN games hub
python -m games.dev <game> [--opt k=v] [--dummies N] [--join IP]
python -m games.dev <game> --headless --frames 600 --shot 300:a.png   # no window/sound, saves screenshots
python tests/test_commando.py | test_bug.py | test_chess.py | test_lan.py | test_outfit.py | test_festival.py
python tests/test_chess.py shots DIR               # + screenshots of every chess screen
python build_exe.py                                # dist\Clawd.exe
```

Tests are plain scripts, not pytest: each prints `PASS name` / `FAIL name [info]`, ends with
`SUMMARY passed / total` and exits 1 on any failure. Run every test file a change could touch before calling it done.
Settings and logs live in `APP_DIR` (`datadir.py`): `%APPDATA%\Clawd`, or a `ClawdData` folder next to `clawd.py` /
`Clawd.exe` when one exists (portable, keeps everything off C:), or `CLAWD_HOME`. Files: `settings.json`, `clawd.log`,
`games.json`, `games.log`. Tests point `CLAWD_HOME` at a scratch folder under `build/`.

## Architecture

One exe, three modes, chosen in `clawd.py:main()`:
- no args: the desktop pet (one instance, guarded by the `Local\ClawdDesktopPet` mutex)
- `--games`: the LAN games window, its own process (`games/hub.py`)
- `--cc-hook`: Claude Code hook, appends a JSON line to `cc_events.jsonl` and exits (`cc_hook.py`)

Cross-process news reaches the pet through append-only JSONL files in `APP_DIR` that `World` tails
(`tail_jsonl`): `cc_events.jsonl` (Claude Code hook) and `game_events.jsonl` (games window, e.g. a chess win).

Never mix Tk and pygame in one process.

**Desktop pet**
- `clawd.py`: `World` (hidden Tk root, settings, sounds, tray, updater, all pets, 30 ms `loop()`), `Clawd` (one pet),
  `Scene` (two-pet scripts: romance / fight / flirt), `Glitch`, `Hoop`.
- Acts are dispatched by name: `start(name, dur, **data)` calls `exit_<old>()` then `enter_<new>()`; every frame
  `act_<name>(dt)` returns a pose; when `dur` runs out `finish_act()` -> `choose_next()`. Physics by `self.mode`
  (`ground`, `air`, `drag`, `sling`, `hide`, `carried`, `perch`). A new behaviour = `enter_x` / `act_x` (+ `ENTER_SFX`).
- `sprite.py` + `outfit.py`: pure Python, no UI imports. `pose(**kw)` is a dict, `build_sprite(pose)` gives cells.
  Shared by the Tk pet and the pygame games so outfits look the same everywhere. Keep them UI-free.
- One module per subsystem, each with a small API polled from the Tk loop: `toys`, `arena`, `angry`, `tray`,
  `hotkeys`, `voice`, `tts`, `sounds`, `gestures`, `sensors`, `updater`, `popmenu`, `wardrobe`, `linkedit`,
  `festival` (dated festivals + their 3-act STORIES: outfits layered over the wardrobe, a click-through ground/sky
  overlay; acted out by `FestScene` in clawd.py), `festbook` (the Festivals window: previews and stories).
  Only the main thread touches Tk; worker threads hand results over through queues / `poll()`.

**LAN games** (`games/`)
- Contract: `games/base.py`. A game is a package `games/<id>/` whose `__init__.py` defines `META` and lazily exposes
  `Server` / `Client` via module `__getattr__` (the lobby reads META without importing pygame-heavy code).
- Register it in `games/__init__.py:GAMES` (order = lobby order). `build_exe.py` already collects `games` submodules.
- `Server` (host only): one room thread, 60 ticks/s, never blocks, decides outcomes, ends with `room.end(results)` once.
- `Client` (every PC, host too over 127.0.0.1): input, prediction, drawing on a 1280x720 logical surface, sound.
  Movement may be client-authoritative (friends on a LAN: smoothness beats cheat-proofing).
- Messages: JSON dicts, `"t"` must start with `"g."`. Snapshots ~20-30/s with short keys and rounded numbers;
  one-off events sent separately. `net.py` frames TCP as length + JSON, zlib above 1400 bytes; UDP discovery.
- Shared helpers: `hub.py` (scenes Home > Lobby > Play > Results, `Context`), `controls.py` (remappable actions from
  META), `audio.py` (sounds from `games/sfx/manifest.json`, positional), `avatar.py` (draw a player's outfit),
  `ui.py`, `common.py` (paths, `log`, `W, H`, `PROTO`). A game can register its own synthesized sounds with
  `audio.add(name, [Sound], gain)` (chess does). Bundled data files need an `--add-data` line in `build_exe.py`;
  load them with `games.common.resource(...)`. META `"viewer": "label"` adds a home-screen button that opens the
  game's `Client` alone (`hub.Viewer`, `ctx.offline=True`, `ctx.close()`), e.g. "My chess games".
- Bigger games split by concern: e.g. commando `server / client / physics / level / bots / render / fx / hud / consts`,
  bug `world / server / client / art / light / tasks / screens / sim`, chess `rules / engine / openings / review /
  ratings / library / server / client (state, input) / paint (drawing) / hud / coach / art / pieces (SVG set) /
  storm (Blunder Storm mode) / buddy (Clawd standing in his corner) / fx (particles, easing)`. Shared simulation code (physics, world geometry)
  lives in its own module used by both server and client.
- Test games headlessly: drive the `Server` with `base.FakeRoom` and a fixed `DT = 1/60`, run the `Client` with
  `SDL_VIDEODRIVER=dummy` / `SDL_AUDIODRIVER=dummy`. `CLAWD_DEV=1` lets a game accept fewer players.

## Coding practices

- **Every module starts with a docstring that is its documentation**: `"""name.py - what it is.` then usage
  examples, message/protocol formats, coordinate units, threading notes, and promises such as
  "Standard library only." / "No public method raises." Keep it accurate when you change the module.
- **Never crash the pet.** Public methods of subsystems don't raise: wrap in `try/except Exception`, `log(...)` the
  traceback, return a documented fallback. Optional deps are imported in `try` and become `None`
  (`sounds`, Pillow, Vosk, mediapipe). Re-raise only under `DEBUG`.
- **Dependencies**: the pet is standard library + ctypes (Pillow optional). Games may use pygame-ce. Don't add new
  third-party packages; if one is unavoidable, keep it optional and exclude heavy ones from the exe.
- **Plain data**: dicts and lists for poses, outfits, players, messages, settings. No dataclasses, no type hints
  (except where already present), small classes only where there is state + behaviour.
- **Compact style**: lines up to ~120 chars; tuple assignment (`self.x = self.y = 0.0`, `a, b = b, a`); early
  `return self.start(...)`; short inline end-of-line comments that explain *why* or give units (`# px/s`, `# s`).
- **Constants UPPER_CASE at module top**, grouped with `# ---------------------------------------------------------------- section`
  headers (same style for sections inside classes). Dialogue lines are lists of short, lowercase, playful strings.
- **Pixel art as string grids** (`"..#.."`), colours as `"#rrggbb"`. Never use the colour key `#ff00fe` in art.
- **Win32 via ctypes** with explicit `restype` / `argtypes`. Coordinates are physical pixels; call
  `sensors.enable_dpi_awareness()` before creating Tk / pygame windows.
- **Timing**: `time.perf_counter()`, `dt` clamped (`min(dt, 0.05)`); game servers step a fixed `1/60`.
- Persist through `load_settings()` / `save_settings()` (pet) and `games.common.load_cfg()` / `save_cfg()` (games).
  The games only *read* the pet's `settings.json`.
- Names: short and plain (`snd`, `say`, `cfg`, `pal`, `pid`); `enter_` / `act_` / `exit_` prefixes are meaningful.
- User-facing text (README, menus, bubbles) is short, friendly and plain; README tables list features.

## Releases

Bump `VERSION` in `version.py`, update README / README_friends.txt for user-visible features, commit as
`vX.Y.Z: short list of what changed`, then `python publish_release.py "what changed"` (repo owner only).
