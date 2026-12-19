"""updater.py - Clawd.exe updates itself from the project's GitHub Releases.

check() asks GitHub for the latest release (in a background thread). If its tag is newer than the running
version and it has a Clawd.exe asset, the new exe is downloaded next to the running one (Clawd.exe.new) and
checked: size, the SHA-256 GitHub publishes, and that it's an exe. Then it's swapped in. Windows won't let a
running exe be overwritten, but it can be renamed: Clawd.exe -> Clawd.exe.old, Clawd.exe.new -> Clawd.exe.
From then on, starting Clawd.exe starts the new version; restart() does that right away.

Results arrive on .events (poll from the UI thread):
    ("ready", tag)            the new exe is in place; restart() to use it now
    ("available", tag, url)   newer version out, but it can't install itself here: url = download page
    ("latest", version)       already up to date        (manual checks only)
    ("error", message)        couldn't check / download  (manual checks only)

Testing knobs (environment): CLAWD_UPDATE_URL = release JSON to read instead of GitHub's.
Standard library only. Never raises.
"""
import hashlib
import json
import os
import queue
import re
import subprocess
import threading
import urllib.error
import urllib.request

REPO = "iiakshat/clawd"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
PAGE = f"https://github.com/{REPO}/releases/latest"
ASSET = "Clawd.exe"
HEADERS = {"User-Agent": "Clawd-updater", "Accept": "application/vnd.github+json"}


def parse(version):
    """'v1.10.2' -> (1, 10, 2). Anything unreadable is (0,)."""
    nums = re.findall(r"\d+", str(version or ""))
    return tuple(int(n) for n in nums[:3]) or (0,)


class Updater:
    def __init__(self, version, exe=None, log=lambda msg: None):
        """exe: path of the running Clawd.exe, or None (running from source: tell, never install)."""
        self.version, self.exe, self.log = version, exe, log
        self.url = os.environ.get("CLAWD_UPDATE_URL") or API
        self.events = queue.Queue()
        self.busy = False
        self.asked = False             # someone asked while a background check was already running
        self.ready = None              # tag of an installed update that's waiting for a restart
        self.available = None          # (tag, url) when it can't install itself

    def poll(self):
        try:
            return self.events.get_nowait()
        except queue.Empty:
            return None

    def cleanup(self):
        """Delete the previous version left behind by the last update (once it has fully exited)."""
        if not self.exe:
            return
        for path in (self.exe + ".old", self.exe + ".new"):
            try:
                if os.path.exists(path):
                    os.remove(path)
            except OSError:
                pass                   # still in use for a moment: try again later

    def check(self, manual=False):
        if self.ready:
            if manual:
                self.events.put(("ready", self.ready))
            return
        if self.busy:
            self.asked = self.asked or manual
            return
        self.busy = True
        threading.Thread(target=self._check, args=(manual,), daemon=True).start()

    def _check(self, manual):
        report = lambda: manual or self.asked       # noqa: E731  (answer manual checks, stay quiet otherwise)
        try:
            req = urllib.request.Request(self.url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=20) as r:
                rel = json.load(r)
            tag = str(rel.get("tag_name", ""))
            asset = next((a for a in rel.get("assets", []) if a.get("name") == ASSET), None)
            if rel.get("draft") or rel.get("prerelease") or not asset or parse(tag) <= parse(self.version):
                if report():
                    self.events.put(("latest", self.version))
                return
            page = rel.get("html_url") or PAGE
            if not self.exe or not self._writable():
                self.available = (tag, page)
                self.events.put(("available", tag, page))
                return
            self.log(f"update: downloading {tag}")
            self._download(asset)
            self._swap()
            self.ready = tag
            self.log(f"update: {tag} installed, waiting for a restart")
            self.events.put(("ready", tag))
        except Exception as e:
            self.log(f"update: {e!r}")
            if report():
                if isinstance(e, urllib.error.HTTPError):
                    msg = f"GitHub said {e.code}"
                elif isinstance(e, (urllib.error.URLError, TimeoutError, ConnectionError)):
                    msg = "can't reach GitHub. offline?"
                else:
                    msg = str(e)[:80]
                self.events.put(("error", msg))
        finally:
            self.asked = False
            self.busy = False

    def _writable(self):
        probe = os.path.join(os.path.dirname(self.exe), ".clawd_update_probe")
        try:
            open(probe, "wb").close()
            os.remove(probe)
            return True
        except OSError:
            return False

    def _download(self, asset):
        new = self.exe + ".new"
        size = int(asset.get("size") or 0)
        digest = str(asset.get("digest") or "").lower()
        sha, got = hashlib.sha256(), 0
        req = urllib.request.Request(asset["browser_download_url"],
                                     headers=dict(HEADERS, Accept="application/octet-stream"))
        try:
            with urllib.request.urlopen(req, timeout=60) as r, open(new, "wb") as f:
                while True:
                    chunk = r.read(256 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
                    sha.update(chunk)
                    got += len(chunk)
            if size and got != size:
                raise IOError(f"download incomplete ({got} of {size} bytes)")
            if digest.startswith("sha256:") and sha.hexdigest() != digest[7:]:
                raise IOError("download damaged (checksum mismatch)")
            with open(new, "rb") as f:
                if f.read(2) != b"MZ":
                    raise IOError("download isn't a program")
        except Exception:
            try:
                os.remove(new)
            except OSError:
                pass
            raise

    def _swap(self):
        exe, old, new = self.exe, self.exe + ".old", self.exe + ".new"
        if os.path.exists(old):
            try:
                os.remove(old)
            except OSError:                       # an older leftover is still locked: park it elsewhere
                old = f"{exe}.{os.getpid()}.old"
        os.rename(exe, old)                       # allowed while it's running
        try:
            os.rename(new, exe)
        except OSError:
            os.rename(old, exe)                   # put the current version back
            raise

    def restart(self):
        """Start the (new) Clawd.exe, which waits for this one to quit. True if it started."""
        if not self.exe:
            return False
        try:
            # a fresh, independent copy of the app, not a child of this one's unpacked files
            env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("_PYI", "_MEI"))}
            env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
            subprocess.Popen([self.exe, "--after-update"], env=env, cwd=os.path.dirname(self.exe), close_fds=True,
                             creationflags=0x00000008 | 0x00000200)   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
            return True
        except Exception as e:
            self.log(f"update: restart failed: {e!r}")
            return False
