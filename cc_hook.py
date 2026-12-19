"""cc_hook.py - Claude Code hook -> Clawd.

Claude Code runs this on UserPromptSubmit / PreToolUse / Stop / Notification / SessionStart / SessionEnd
with the hook JSON on stdin. It appends one small JSON line to %APPDATA%\\Clawd\\cc_events.jsonl, which
Clawd polls. It prints nothing (UserPromptSubmit stdout would be added to Claude's context) and never fails.

Hook command:  python cc_hook.py      or, with the app build:  Clawd.exe --cc-hook
"""
import ctypes
import json
import os
import sys
import time


def _read_stdin():
    """All of stdin. A windowed exe has no sys.stdin, but the hook's pipe is still our std input handle."""
    try:
        if sys.stdin is not None:
            return sys.stdin.buffer.read()
    except Exception:
        pass
    try:
        from ctypes import wintypes as W
        k32 = ctypes.WinDLL("kernel32")
        k32.GetStdHandle.restype = W.HANDLE
        h = k32.GetStdHandle(-10)                      # STD_INPUT_HANDLE
        if not h or h == W.HANDLE(-1).value:
            return b""
        out, buf, n = [], ctypes.create_string_buffer(65536), W.DWORD()
        while k32.ReadFile(W.HANDLE(h), buf, len(buf), ctypes.byref(n), None) and n.value:
            out.append(buf.raw[:n.value])
        return b"".join(out)
    except Exception:
        return b""


def main():
    try:
        data = json.loads(_read_stdin().decode("utf-8-sig", "replace") or "{}")   # tolerate a BOM
        event = {
            "t": time.time(),
            "event": data.get("hook_event_name", ""),
            "tool": data.get("tool_name", ""),
            "kind": data.get("notification_type", ""),
            "msg": str(data.get("message", ""))[:200],
            "session": str(data.get("session_id", ""))[:12],
            "project": os.path.basename(str(data.get("cwd", "")).rstrip("\\/")),
        }
        folder = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "Clawd")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "cc_events.jsonl")
        if os.path.exists(path) and os.path.getsize(path) > 256_000:   # keep it tiny; Clawd only needs new lines
            open(path, "w").close()
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(event) + "\n")
    except Exception:
        pass


if __name__ == "__main__":
    main()
