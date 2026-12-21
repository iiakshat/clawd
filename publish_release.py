"""publish_release.py - build Clawd.exe and publish it as a GitHub release. Everyone's Clawd updates from it.

    1. bump VERSION in version.py and commit your changes
    2. python publish_release.py "what's new in this version"

It builds dist\\Clawd.exe, pushes the current branch, creates the release v<VERSION> on GitHub and uploads
the exe. It signs in with the GitHub login git already uses (Git Credential Manager), so there's no token to
paste and nothing runs on GitHub's side. Standard library only (plus PyInstaller for the build).
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from updater import ASSET, REPO  # noqa: E402

API = f"https://api.github.com/repos/{REPO}"


def git(*args):
    return subprocess.run(["git", *args], cwd=HERE, capture_output=True, text=True, check=True).stdout.strip()


def token():
    """The github.com password/token git already has stored. Never printed."""
    out = subprocess.run(["git", "credential", "fill"], cwd=HERE, input="protocol=https\nhost=github.com\n\n",
                         capture_output=True, text=True, check=True).stdout
    for line in out.splitlines():
        if line.startswith("password="):
            return line[len("password="):]
    sys.exit("No GitHub login found for git. Push once with git (it will ask you to sign in), then retry.")


def call(method, url, tok, data=None, content_type="application/json"):
    body = json.dumps(data).encode() if isinstance(data, dict) else data
    req = urllib.request.Request(url, data=body, method=method, headers={
        "Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "clawd-publish", "Content-Type": content_type})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except ValueError:
            return e.code, {}


def main():
    notes = " ".join(sys.argv[1:]).strip()
    src = open(os.path.join(HERE, "version.py"), encoding="utf-8").read()
    m = re.search(r'^VERSION = "(\d+\.\d+\.\d+)"', src, re.M)
    if not m:
        sys.exit('version.py has no VERSION = "x.y.z" line')
    tag = "v" + m.group(1)

    dirty = git("status", "--porcelain")
    if dirty:
        sys.exit("Commit your changes first (the release should match the code on GitHub):\n" + dirty)
    tok = token()
    status, _ = call("GET", f"{API}/releases/tags/{tag}", tok)
    if status == 200:
        sys.exit(f"{tag} is already released. Bump VERSION in version.py first.")
    status, latest = call("GET", f"{API}/releases/latest", tok)
    if status == 200 and latest.get("tag_name"):
        from updater import parse
        if parse(tag) <= parse(latest["tag_name"]):
            sys.exit(f"{tag} isn't newer than the latest release {latest['tag_name']}: nobody would update.")

    print(f"== building {tag}")
    subprocess.check_call([sys.executable, os.path.join(HERE, "build_exe.py")], cwd=HERE)
    exe = os.path.join(HERE, "dist", ASSET)
    data = open(exe, "rb").read()
    sha = hashlib.sha256(data).hexdigest()

    branch = git("branch", "--show-current")
    print(f"== pushing {branch}")
    subprocess.check_call(["git", "push", "origin", branch], cwd=HERE)
    commit = git("rev-parse", "HEAD")

    print(f"== creating release {tag}")
    body = (notes + "\n\n" if notes else "") + \
        f"**[Download Clawd.exe](https://github.com/{REPO}/releases/latest/download/{ASSET})**: double-click it, " \
        "nothing to install.\n\nAlready have Clawd v1.1.0 or newer? It updates itself within a few hours " \
        "(or tray icon > Check for updates)."
    status, rel = call("POST", f"{API}/releases", tok, {
        "tag_name": tag, "target_commitish": commit, "name": f"Clawd {tag}", "body": body,
        "draft": False, "prerelease": False, "make_latest": "true"})
    if status != 201:
        sys.exit(f"creating the release failed ({status}): {rel.get('message')}")

    print(f"== uploading {ASSET} ({len(data) / 1e6:.1f} MB)")
    upload = rel["upload_url"].split("{")[0] + f"?name={ASSET}"
    status, asset = call("POST", upload, tok, data, "application/octet-stream")
    if status != 201:
        sys.exit(f"upload failed ({status}): {asset.get('message')}. The release {tag} exists without the exe: "
                 f"delete it on GitHub and retry.")
    if asset.get("digest") and asset["digest"] != "sha256:" + sha:
        sys.exit("GitHub's copy doesn't match the local exe (checksum differs). Delete the release and retry.")

    print(f"\ndone: {rel['html_url']}")
    print(f"download: https://github.com/{REPO}/releases/latest/download/{ASSET}")
    print(f"sha256: {sha}")


if __name__ == "__main__":
    main()
