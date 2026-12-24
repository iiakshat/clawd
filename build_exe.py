"""build_exe.py - build dist\\Clawd.exe, a single file you can share.

    python build_exe.py

Needs: pip install pyinstaller pillow
The exe leaves out the heavy optional extras: webcam hand control (mediapipe/opencv) and the Vosk voice
engine (voice commands still work through Windows' built-in speech recognizer).
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def make_icon(path):
    """Clawd himself, from the same sprite code the app draws with."""
    from PIL import Image

    import clawd
    (L, top, R, bottom), cells = clawd.build_sprite(clawd.pose(eyes="happy", mouth="smile", blush=True))
    px = {(c, r): col for c, r, col in [(c, r, clawd.ORANGE) for r in range(top, bottom + 1)
                                       for c in range(L, R + 1)] + cells}
    c0, c1 = min(c for c, _ in px), max(c for c, _ in px)
    r0, r1 = min(r for _, r in px), max(r for _, r in px)
    side = max(c1 - c0, r1 - r0) + 3
    img = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    ox, oy = (side - (c1 - c0 + 1)) // 2, (side - (r1 - r0 + 1)) // 2
    for (c, r), col in px.items():
        img.putpixel((c - c0 + ox, r - r0 + oy), tuple(int(col[i:i + 2], 16) for i in (1, 3, 5)) + (255,))
    big = img.resize((256, 256), Image.NEAREST)
    big.save(path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])


def main():
    os.chdir(HERE)
    ico = os.path.join(HERE, "clawd.ico")
    make_icon(ico)
    excludes = ["mediapipe", "cv2", "numpy", "vosk", "sounddevice", "_sounddevice_data", "cffi", "onnxruntime",
                "matplotlib", "scipy", "pandas", "jax", "jaxlib", "torch", "tensorflow", "IPython", "pytest",
                "requests", "urllib3", "PIL.ImageQt", "PyQt5", "PyQt6", "PySide2", "PySide6"]
    hidden = ["toys", "angry", "arena", "tts", "gestures", "hotkeys", "linkedit", "cc_hook", "sounds", "voice", "tray",
              "updater", "version", "sprite", "outfit", "wardrobe", "popmenu", "pygame",
              "PIL.ImageGrab", "PIL.ImageTk", "PIL.ImageChops", "PIL.ImageEnhance", "PIL.ImageDraw", "PIL.ImageFont"]
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--windowed",
           "--name", "Clawd", "--icon", ico, "--add-data", f"{ico}{os.pathsep}.",
           "--distpath", os.path.join(HERE, "dist"), "--workpath", os.path.join(HERE, "build"),
           "--specpath", os.path.join(HERE, "build")]
    for m in excludes:
        cmd += ["--exclude-module", m]
    for m in hidden:
        cmd += ["--hidden-import", m]
    cmd += ["--collect-submodules", "games"]           # the LAN games are imported by name at runtime
    sfx = os.path.join(HERE, "games", "sfx")
    if os.path.isdir(sfx):
        cmd += ["--add-data", f"{sfx}{os.pathsep}games/sfx"]
    for name in ("openings.tsv", "puzzles.json"):                # opening names (review), Blunder Storm puzzles
        data = os.path.join(HERE, "games", "chess", name)
        if os.path.exists(data):
            cmd += ["--add-data", f"{data}{os.pathsep}games/chess"]
    cmd.append(os.path.join(HERE, "clawd.py"))
    print(" ".join(cmd))
    subprocess.check_call(cmd)
    readme = os.path.join(HERE, "dist", "README.txt")
    shutil.copyfile(os.path.join(HERE, "README_friends.txt"), readme)
    print("\nbuilt:", os.path.join(HERE, "dist", "Clawd.exe"))


if __name__ == "__main__":
    main()
