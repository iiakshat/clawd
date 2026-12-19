"""linkedit.py - Clawd's quick links: the sites (or apps) he opens on a triple-click, from the menu,
by voice ("open <name>") and with Ctrl+Alt+1..9.

A link is {"name": str, "url": str}. url may be a website ("youtube.com" works), any URI
("mailto:", "ms-settings:", "msteams:") or a path to a program / file / folder.
LinksDialog(root, links, tap, hotkeys_on, on_save) edits them; on_save(links, tap, hotkeys_on).
"""
import os
import re
import tkinter as tk
import webbrowser
from urllib.parse import urlparse

MAX_LINKS = 9
DEFAULT_LINKS = [{"name": "Claude", "url": "https://claude.ai"},
                 {"name": "YouTube", "url": "https://www.youtube.com"},
                 {"name": "Google", "url": "https://www.google.com"}]
_SCHEME = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.\-]*):")


def normalize(url):
    """'youtube.com' -> 'https://youtube.com'; URIs and existing paths are left alone."""
    url = url.strip().strip('"')
    if not url:
        return ""
    m = _SCHEME.match(url)
    if m and len(m.group(1)) > 1:                  # a real scheme (a drive letter is 1 char: C:\...)
        return url
    if os.path.exists(os.path.expandvars(url)):
        return url
    return "https://" + url


def default_name(url):
    try:
        host = urlparse(url).netloc or url
    except ValueError:
        host = url
    host = host.split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    if not host:                                   # a path: use the file name
        host = os.path.splitext(os.path.basename(url.rstrip("\\/")))[0] or url
    return host.split(".")[0].capitalize() if "." in host else host


def open_target(url):
    """Open a link. Raises OSError if it can't be opened."""
    url = normalize(url)
    if not url:
        raise OSError("empty link")
    if url.lower().startswith(("http://", "https://")):
        if not webbrowser.open(url):
            os.startfile(url)
        return
    os.startfile(os.path.expandvars(url))


def clean(links):
    """Validate a list of link dicts (from settings or the dialog)."""
    out = []
    for item in links or []:
        if not isinstance(item, dict):
            continue
        url = normalize(str(item.get("url", "")))
        if not url:
            continue
        name = " ".join(str(item.get("name", "")).split())[:40] or default_name(url)
        out.append({"name": name, "url": url})
    return out[:MAX_LINKS]


class LinksDialog:
    """A small window listing the links: name, site, which one a triple-click opens."""

    def __init__(self, root, links, tap, hotkeys_on, on_save):
        self.on_save = on_save
        top = self.top = tk.Toplevel(root)
        top.title("Clawd - quick links")
        top.attributes("-topmost", True)
        top.resizable(False, False)
        top.protocol("WM_DELETE_WINDOW", self.close)
        font, bold, small = ("Segoe UI", 10), ("Segoe UI", 10, "bold"), ("Segoe UI", 9)
        self.font = font
        body = tk.Frame(top, padx=16, pady=12)
        body.pack(fill="both", expand=True)
        tk.Label(body, text="Sites or apps Clawd opens for you", font=("Segoe UI", 12, "bold")).pack(anchor="w")
        tk.Label(body, font=small, fg="#555", justify="left",
                 text="Triple-click Clawd to open the one you pick. Say \"open <name>\" after a double-click.\n"
                      "A link can be a website (youtube.com), or a program / file / folder path.").pack(anchor="w")
        self.grid = tk.Frame(body, pady=8)
        self.grid.pack(fill="x")
        self.rows = []
        self.tap = tk.IntVar(value=tap)
        for item in links:
            self._add(item.get("name", ""), item.get("url", ""))
        if not self.rows:
            self._add("", "")
        bar = tk.Frame(body)
        bar.pack(fill="x")
        self.add_btn = tk.Button(bar, text="+ Add link", font=font, command=lambda: self._add("", "", focus=True))
        self.add_btn.pack(side="left")
        self.hot = tk.BooleanVar(value=hotkeys_on)
        tk.Checkbutton(body, text="Keyboard shortcuts: Ctrl+Alt+1 ... 9 open links 1 ... 9", variable=self.hot,
                       font=font).pack(anchor="w", pady=(10, 0))
        tk.Label(body, font=small, fg="#555", text="(turn this off if Ctrl+Alt / AltGr + a number types something "
                                                   "on your keyboard, like ₹)").pack(anchor="w")
        self.err = tk.Label(body, font=small, fg="#c0392b", text="")
        self.err.pack(anchor="w")
        btns = tk.Frame(body, pady=6)
        btns.pack(fill="x")
        tk.Button(btns, text="Cancel", width=10, font=font, command=self.close).pack(side="right")
        tk.Button(btns, text="Save", width=10, font=bold, command=self.save).pack(side="right", padx=8)
        top.bind("<Return>", lambda e: self.save())
        top.bind("<Escape>", lambda e: self.close())
        self._layout()
        top.update_idletasks()
        sw, sh = top.winfo_screenwidth(), top.winfo_screenheight()
        top.geometry(f"+{(sw - top.winfo_width()) // 2}+{(sh - top.winfo_height()) // 3}")
        top.focus_force()

    def _add(self, name, url, focus=False):
        if len(self.rows) >= MAX_LINKS:
            return
        row = {"name": tk.StringVar(value=name), "url": tk.StringVar(value=url)}
        self.rows.append(row)
        self._layout()
        if focus:
            row["w_name"].focus_set()

    def _remove(self, row):
        i = self.rows.index(row)
        self.rows.remove(row)
        if self.tap.get() == i:
            self.tap.set(0)
        elif self.tap.get() > i:
            self.tap.set(self.tap.get() - 1)
        self._layout()

    def _layout(self):
        for w in self.grid.winfo_children():
            w.destroy()
        f = self.font
        for c, text in enumerate(("", "Name", "Website or app", "Triple-click", "")):
            tk.Label(self.grid, text=text, font=("Segoe UI", 9, "bold"), fg="#444").grid(row=0, column=c, sticky="w",
                                                                                         padx=3)
        for i, row in enumerate(self.rows):
            tk.Label(self.grid, text=f"{i + 1}.", font=f, fg="#888").grid(row=i + 1, column=0, padx=(0, 3))
            row["w_name"] = tk.Entry(self.grid, textvariable=row["name"], width=14, font=f)
            row["w_name"].grid(row=i + 1, column=1, padx=3, pady=2)
            tk.Entry(self.grid, textvariable=row["url"], width=38, font=f).grid(row=i + 1, column=2, padx=3, pady=2)
            tk.Radiobutton(self.grid, variable=self.tap, value=i).grid(row=i + 1, column=3)
            tk.Button(self.grid, text="✕", font=("Segoe UI", 9), relief="flat", fg="#a33",
                      command=lambda r=row: self._remove(r)).grid(row=i + 1, column=4, padx=(3, 0))
        if hasattr(self, "add_btn"):
            self.add_btn.config(state="normal" if len(self.rows) < MAX_LINKS else "disabled")

    def save(self):
        links, tap = [], 0
        for i, row in enumerate(self.rows):
            url = row["url"].get().strip()
            if not url:
                continue
            if i == self.tap.get():
                tap = len(links)
            links.append({"name": row["name"].get(), "url": url})
        links = clean(links)
        if not links:
            self.err.config(text="Add at least one website or app.")
            return
        try:
            self.on_save(links, min(tap, len(links) - 1), bool(self.hot.get()))
        finally:
            self.close()

    def close(self):
        try:
            self.top.destroy()
        except tk.TclError:
            pass
