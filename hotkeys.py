"""hotkeys.py - global keyboard shortcuts for Clawd (Win32 RegisterHotKey on a private thread).

Hotkeys(keys) where keys = [(id, modifiers, virtual_key), ...]. set(keys) swaps the whole set,
poll() returns the id of a pressed shortcut or None, failed lists ids another app already owns,
stop() unregisters everything. Standard library only; never raises.
"""
import ctypes
import queue
import threading
from ctypes import wintypes as W

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x4000
WM_QUIT, WM_HOTKEY, WM_APP = 0x0012, 0x0312, 0x8000

_u32 = ctypes.WinDLL("user32")
_k32 = ctypes.WinDLL("kernel32")
_RegisterHotKey = _u32.RegisterHotKey
_RegisterHotKey.restype, _RegisterHotKey.argtypes = W.BOOL, (W.HWND, ctypes.c_int, W.UINT, W.UINT)
_UnregisterHotKey = _u32.UnregisterHotKey
_UnregisterHotKey.restype, _UnregisterHotKey.argtypes = W.BOOL, (W.HWND, ctypes.c_int)
_GetMessage = _u32.GetMessageW
_GetMessage.restype, _GetMessage.argtypes = ctypes.c_int, (ctypes.POINTER(W.MSG), W.HWND, W.UINT, W.UINT)
_PeekMessage = _u32.PeekMessageW
_PeekMessage.restype = W.BOOL
_PeekMessage.argtypes = (ctypes.POINTER(W.MSG), W.HWND, W.UINT, W.UINT, W.UINT)
_PostThreadMessage = _u32.PostThreadMessageW
_PostThreadMessage.restype = W.BOOL
_PostThreadMessage.argtypes = (W.DWORD, W.UINT, W.WPARAM, W.LPARAM)
_GetCurrentThreadId = _k32.GetCurrentThreadId
_GetCurrentThreadId.restype = W.DWORD


def ctrl_alt_digits(n):
    """Ctrl+Alt+1 .. Ctrl+Alt+n (n <= 9) as hotkey specs; the id is the digit's index (0-based)."""
    return [(i, MOD_CONTROL | MOD_ALT, 0x31 + i) for i in range(min(n, 9))]


class Hotkeys:
    def __init__(self, keys=()):
        self.events = queue.Queue()
        self.failed = []
        self._want = list(keys)
        self._lock = threading.Lock()
        self._tid = 0
        self._ready = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()
        self._ready.wait(2.0)

    def set(self, keys):
        with self._lock:
            self._want = list(keys)
        if self._tid:
            _PostThreadMessage(self._tid, WM_APP, 0, 0)

    def poll(self):
        try:
            return self.events.get_nowait()
        except queue.Empty:
            return None

    def stop(self):
        if self._tid:
            _PostThreadMessage(self._tid, WM_QUIT, 0, 0)

    def _run(self):
        registered = []
        try:
            msg = W.MSG()
            self._tid = _GetCurrentThreadId()
            _PeekMessage(ctypes.byref(msg), None, 0, 0, 0)     # make sure this thread has a message queue
            self._ready.set()

            def apply():
                for hid in registered:
                    _UnregisterHotKey(None, hid)
                registered.clear()
                with self._lock:
                    want = list(self._want)
                failed = []
                for hid, mods, vk in want:
                    if _RegisterHotKey(None, hid, mods | MOD_NOREPEAT, vk):
                        registered.append(hid)
                    else:
                        failed.append(hid)                       # taken by another app
                self.failed = failed

            apply()
            while _GetMessage(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY:
                    self.events.put(int(msg.wParam))
                elif msg.message == WM_APP:
                    apply()
        except Exception:
            pass
        finally:
            self._ready.set()
            for hid in registered:
                _UnregisterHotKey(None, hid)
