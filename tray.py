"""tray.py - a Windows notification-area ("system tray") icon with a right-click menu. ctypes only.

    tray = Tray("Clawd", "clawd.ico", menu_fn)
    ...  key = tray.poll()      # in your own (Tk) loop: a menu item's key, "click" for a left click, or None

menu_fn() runs on the tray's own thread every time the menu opens, so it must not touch Tk. It returns a
list of items:  ("Label", "key")  |  ("Label", "key", {"checked": bool, "disabled": bool})
                ("Label", [sub items])  |  "-"  (separator)
notify(title, text) shows a balloon / toast. stop() removes the icon. Never raises.
"""
import ctypes
import queue
import threading
from ctypes import wintypes as W

_u32 = ctypes.WinDLL("user32", use_last_error=True)
_s32 = ctypes.WinDLL("shell32")
_k32 = ctypes.WinDLL("kernel32")

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)

WM_DESTROY, WM_CLOSE, WM_NULL, WM_COMMAND = 0x0002, 0x0010, 0x0000, 0x0111
WM_LBUTTONUP, WM_RBUTTONUP, WM_APP = 0x0202, 0x0205, 0x8000
WM_TRAY, WM_NOTIFY_REQ = WM_APP + 1, WM_APP + 2
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 0x1, 0x2, 0x4, 0x10
MF_STRING, MF_GRAYED, MF_CHECKED, MF_POPUP, MF_SEPARATOR = 0x0, 0x1, 0x8, 0x10, 0x800
TPM_RIGHTBUTTON, TPM_RETURNCMD, TPM_NONOTIFY = 0x2, 0x100, 0x80
IMAGE_ICON, LR_LOADFROMFILE = 1, 0x10


class GUID(ctypes.Structure):
    _fields_ = [("Data1", W.DWORD), ("Data2", W.WORD), ("Data3", W.WORD), ("Data4", W.BYTE * 8)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("hWnd", W.HWND), ("uID", W.UINT), ("uFlags", W.UINT),
                ("uCallbackMessage", W.UINT), ("hIcon", W.HICON), ("szTip", W.WCHAR * 128),
                ("dwState", W.DWORD), ("dwStateMask", W.DWORD), ("szInfo", W.WCHAR * 256),
                ("uVersion", W.UINT), ("szInfoTitle", W.WCHAR * 64), ("dwInfoFlags", W.DWORD),
                ("guidItem", GUID), ("hBalloonIcon", W.HICON)]


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", W.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", W.HINSTANCE), ("hIcon", W.HICON),
                ("hCursor", W.HICON), ("hbrBackground", W.HBRUSH), ("lpszMenuName", W.LPCWSTR),
                ("lpszClassName", W.LPCWSTR)]


def _sig(fn, res, *args):
    fn.restype, fn.argtypes = res, args
    return fn


_DefWindowProc = _sig(_u32.DefWindowProcW, LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
_RegisterClass = _sig(_u32.RegisterClassW, W.ATOM, ctypes.POINTER(WNDCLASSW))
_CreateWindowEx = _sig(_u32.CreateWindowExW, W.HWND, W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int,
                       ctypes.c_int, ctypes.c_int, ctypes.c_int, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID)
_DestroyWindow = _sig(_u32.DestroyWindow, W.BOOL, W.HWND)
_GetMessage = _sig(_u32.GetMessageW, ctypes.c_int, ctypes.POINTER(W.MSG), W.HWND, W.UINT, W.UINT)
_TranslateMessage = _sig(_u32.TranslateMessage, W.BOOL, ctypes.POINTER(W.MSG))
_DispatchMessage = _sig(_u32.DispatchMessageW, LRESULT, ctypes.POINTER(W.MSG))
_PostMessage = _sig(_u32.PostMessageW, W.BOOL, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
_PostQuitMessage = _sig(_u32.PostQuitMessage, None, ctypes.c_int)
_RegisterWindowMessage = _sig(_u32.RegisterWindowMessageW, W.UINT, W.LPCWSTR)
_CreatePopupMenu = _sig(_u32.CreatePopupMenu, W.HMENU)
_AppendMenu = _sig(_u32.AppendMenuW, W.BOOL, W.HMENU, W.UINT, ctypes.c_size_t, W.LPCWSTR)
_DestroyMenu = _sig(_u32.DestroyMenu, W.BOOL, W.HMENU)
_TrackPopupMenu = _sig(_u32.TrackPopupMenu, W.BOOL, W.HMENU, W.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                       W.HWND, W.LPVOID)
_SetForegroundWindow = _sig(_u32.SetForegroundWindow, W.BOOL, W.HWND)
_GetCursorPos = _sig(_u32.GetCursorPos, W.BOOL, ctypes.POINTER(W.POINT))
_LoadImage = _sig(_u32.LoadImageW, W.HANDLE, W.HINSTANCE, W.LPCWSTR, W.UINT, ctypes.c_int, ctypes.c_int, W.UINT)
_LoadIcon = _sig(_u32.LoadIconW, W.HICON, W.HINSTANCE, W.LPVOID)
_GetSystemMetrics = _sig(_u32.GetSystemMetrics, ctypes.c_int, ctypes.c_int)
_Shell_NotifyIcon = _sig(_s32.Shell_NotifyIconW, W.BOOL, W.DWORD, ctypes.POINTER(NOTIFYICONDATAW))
_GetModuleHandle = _sig(_k32.GetModuleHandleW, W.HMODULE, W.LPCWSTR)


class Tray:
    def __init__(self, tooltip, icon_path, menu_fn):
        self.tooltip, self.icon_path, self.menu_fn = tooltip[:127], icon_path, menu_fn
        self.events = queue.Queue()
        self.hwnd = None
        self.ok = False
        self._note = None
        self._ready = threading.Event()
        self._proc = WNDPROC(self._wndproc)        # keep a reference: ctypes callbacks must outlive the window
        threading.Thread(target=self._run, daemon=True).start()
        self._ready.wait(3.0)

    # ---------------------------------------------------------- public (any thread)
    def poll(self):
        try:
            return self.events.get_nowait()
        except queue.Empty:
            return None

    def notify(self, title, text):
        if self.hwnd:
            self._note = (title[:63], text[:255])
            _PostMessage(self.hwnd, WM_NOTIFY_REQ, 0, 0)

    def stop(self):
        if self.hwnd:
            _PostMessage(self.hwnd, WM_CLOSE, 0, 0)

    # ---------------------------------------------------------- tray thread
    def _run(self):
        try:
            hinst = _GetModuleHandle(None)
            cls = "ClawdTrayWindow"
            wc = WNDCLASSW()
            wc.lpfnWndProc = self._proc
            wc.hInstance = hinst
            wc.lpszClassName = cls
            _RegisterClass(ctypes.byref(wc))           # fails harmlessly if already registered
            self.hwnd = _CreateWindowEx(0, cls, "Clawd tray", 0, 0, 0, 0, 0, None, None, hinst, None)
            if not self.hwnd:
                return
            self._taskbar_created = _RegisterWindowMessage("TaskbarCreated")
            size = _GetSystemMetrics(49) or 16                 # SM_CXSMICON
            self.hicon = None
            if self.icon_path:
                self.hicon = _LoadImage(None, self.icon_path, IMAGE_ICON, size, size, LR_LOADFROMFILE)
            if not self.hicon:
                self.hicon = _LoadIcon(None, ctypes.c_void_p(32512))   # IDI_APPLICATION
            self.ok = self._add()
        except Exception:
            self.hwnd = None
        finally:
            self._ready.set()
        if not self.hwnd:
            return
        msg = W.MSG()
        while _GetMessage(ctypes.byref(msg), None, 0, 0) > 0:
            _TranslateMessage(ctypes.byref(msg))
            _DispatchMessage(ctypes.byref(msg))

    def _nid(self, flags):
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd, nid.uID, nid.uFlags = self.hwnd, 1, flags
        nid.uCallbackMessage = WM_TRAY
        nid.hIcon = self.hicon
        nid.szTip = self.tooltip
        return nid

    def _add(self):
        return bool(_Shell_NotifyIcon(NIM_ADD, ctypes.byref(self._nid(NIF_MESSAGE | NIF_ICON | NIF_TIP))))

    def _wndproc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_TRAY:
                event = lparam & 0xFFFF
                if event == WM_RBUTTONUP:
                    self._show_menu()
                elif event == WM_LBUTTONUP:
                    self.events.put("click")
                return 0
            if msg == WM_NOTIFY_REQ and self._note:
                nid = self._nid(NIF_INFO)
                nid.szInfoTitle, nid.szInfo = self._note
                nid.dwInfoFlags = 0x4 | 0x20              # NIIF_USER | NIIF_LARGE_ICON: our own icon
                nid.hBalloonIcon = self.hicon
                _Shell_NotifyIcon(NIM_MODIFY, ctypes.byref(nid))
                self._note = None
                return 0
            if msg == getattr(self, "_taskbar_created", -1):  # Explorer restarted: put the icon back
                self._add()
                return 0
            if msg == WM_CLOSE:
                _Shell_NotifyIcon(NIM_DELETE, ctypes.byref(self._nid(0)))
                _DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                self.hwnd = None
                _PostQuitMessage(0)
                return 0
        except Exception:
            pass
        return _DefWindowProc(hwnd, msg, wparam, lparam)

    def _build(self, items, keys):
        menu = _CreatePopupMenu()
        for item in items:
            if item == "-":
                _AppendMenu(menu, MF_SEPARATOR, 0, None)
                continue
            label, what = item[0], item[1]
            opts = item[2] if len(item) > 2 else {}
            flags = (MF_CHECKED if opts.get("checked") else 0) | (MF_GRAYED if opts.get("disabled") else 0)
            if isinstance(what, list):
                sub = self._build(what, keys)
                _AppendMenu(menu, MF_POPUP | flags, sub, label)
            else:
                keys.append(what)
                _AppendMenu(menu, MF_STRING | flags, len(keys), label)
        return menu

    def _show_menu(self):
        try:
            items = self.menu_fn()
        except Exception:
            items = [("Quit", "quit")]
        keys = []
        menu = self._build(items, keys)
        pt = W.POINT()
        _GetCursorPos(ctypes.byref(pt))
        _SetForegroundWindow(self.hwnd)                # or the menu won't close when you click elsewhere
        cmd = _TrackPopupMenu(menu, TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY, pt.x, pt.y, 0, self.hwnd, None)
        _PostMessage(self.hwnd, WM_NULL, 0, 0)
        _DestroyMenu(menu)                             # also destroys the submenus
        if cmd and 0 < cmd <= len(keys) and keys[cmd - 1]:
            self.events.put(keys[cmd - 1])
