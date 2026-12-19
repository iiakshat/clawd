"""sensors.py - Windows desktop sensors for the desktop pet (stdlib / ctypes only).

All coordinates are physical pixels. Call enable_dpi_awareness() before creating Tk.
No public function raises: each returns its documented fallback on any failure.
"""
import ctypes
import os
import threading
import time
import uuid
from collections import deque
from ctypes import wintypes as W

# Private WinDLL instances so our argtypes never clash with other ctypes users.
def _dll(name):
    try:
        return ctypes.WinDLL(name)
    except OSError:
        return None

_u32, _k32, _dwm, _ole, _shc = (_dll(n) for n in ("user32", "kernel32", "dwmapi", "ole32", "shcore"))


def _fn(dll, name, res, *args):
    """Bind a function with prototypes; None if dll/function is missing."""
    try:
        f = getattr(dll, name)
        f.restype, f.argtypes = res, args
        return f
    except Exception:
        return None


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("rcMonitor", W.RECT), ("rcWork", W.RECT), ("dwFlags", W.DWORD)]


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", W.UINT), ("dwTime", W.DWORD)]


class _POWER_STATUS(ctypes.Structure):
    _fields_ = [("ACLineStatus", W.BYTE), ("BatteryFlag", W.BYTE), ("BatteryLifePercent", W.BYTE),
                ("SystemStatusFlag", W.BYTE), ("BatteryLifeTime", W.DWORD), ("BatteryFullLifeTime", W.DWORD)]


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", W.DWORD), ("Data2", W.WORD), ("Data3", W.WORD), ("Data4", ctypes.c_ubyte * 8)]


def _guid(s):
    g = _GUID()
    ctypes.memmove(ctypes.byref(g), uuid.UUID(s).bytes_le, 16)
    return g


_WNDENUMPROC = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
_PR = ctypes.POINTER

# --- user32 ---
_SetDpiCtx = _fn(_u32, "SetProcessDpiAwarenessContext", W.BOOL, ctypes.c_void_p)
_SetDPIAware = _fn(_u32, "SetProcessDPIAware", W.BOOL)
_GetCursorPos = _fn(_u32, "GetCursorPos", W.BOOL, _PR(W.POINT))
_MonitorFromPoint = _fn(_u32, "MonitorFromPoint", W.HMONITOR, W.POINT, W.DWORD)
_MonitorFromRect = _fn(_u32, "MonitorFromRect", W.HMONITOR, _PR(W.RECT), W.DWORD)
_GetMonitorInfo = _fn(_u32, "GetMonitorInfoW", W.BOOL, W.HMONITOR, _PR(_MONITORINFO))
_SPI = _fn(_u32, "SystemParametersInfoW", W.BOOL, W.UINT, W.UINT, ctypes.c_void_p, W.UINT)
_GetSystemMetrics = _fn(_u32, "GetSystemMetrics", ctypes.c_int, ctypes.c_int)
_EnumWindows = _fn(_u32, "EnumWindows", W.BOOL, _WNDENUMPROC, W.LPARAM)
_IsWindow = _fn(_u32, "IsWindow", W.BOOL, W.HWND)
_IsVisible = _fn(_u32, "IsWindowVisible", W.BOOL, W.HWND)
_IsIconic = _fn(_u32, "IsIconic", W.BOOL, W.HWND)
_IsZoomed = _fn(_u32, "IsZoomed", W.BOOL, W.HWND)
_GetTextLen = _fn(_u32, "GetWindowTextLengthW", ctypes.c_int, W.HWND)
_GetClassName = _fn(_u32, "GetClassNameW", ctypes.c_int, W.HWND, W.LPWSTR, ctypes.c_int)
_GetWindowLong = _fn(_u32, "GetWindowLongW", W.LONG, W.HWND, ctypes.c_int)
_GetWindowRect = _fn(_u32, "GetWindowRect", W.BOOL, W.HWND, _PR(W.RECT))
_GetForeground = _fn(_u32, "GetForegroundWindow", W.HWND)
_GetWindowPid = _fn(_u32, "GetWindowThreadProcessId", W.DWORD, W.HWND, _PR(W.DWORD))
_GetLastInputInfo = _fn(_u32, "GetLastInputInfo", W.BOOL, _PR(_LASTINPUTINFO))
# --- kernel32 ---
_OpenProcess = _fn(_k32, "OpenProcess", W.HANDLE, W.DWORD, W.BOOL, W.DWORD)
_QueryImageName = _fn(_k32, "QueryFullProcessImageNameW", W.BOOL, W.HANDLE, W.DWORD, W.LPWSTR, _PR(W.DWORD))
_CloseHandle = _fn(_k32, "CloseHandle", W.BOOL, W.HANDLE)
_GetTickCount = _fn(_k32, "GetTickCount", W.DWORD)
_GetPowerStatus = _fn(_k32, "GetSystemPowerStatus", W.BOOL, _PR(_POWER_STATUS))
# --- dwmapi / shcore / ole32 ---
_DwmGetAttr = _fn(_dwm, "DwmGetWindowAttribute", ctypes.c_long, W.HWND, W.DWORD, ctypes.c_void_p, W.DWORD)
_SetDpiAwareness = _fn(_shc, "SetProcessDpiAwareness", ctypes.c_long, ctypes.c_int)
_CoInitializeEx = _fn(_ole, "CoInitializeEx", ctypes.c_long, ctypes.c_void_p, W.DWORD)
_CoUninitialize = _fn(_ole, "CoUninitialize", None)
_CoCreateInstance = _fn(_ole, "CoCreateInstance", ctypes.c_long, _PR(_GUID), ctypes.c_void_p, W.DWORD,
                        _PR(_GUID), _PR(ctypes.c_void_p))

_MONITOR_DEFAULTTONEAREST = 2
_SPI_GETWORKAREA = 0x30
_GWL_EXSTYLE = -20
_WS_EX_TOOLWINDOW = 0x80
_WS_EX_TRANSPARENT = 0x20
_DWMWA_EXTENDED_FRAME_BOUNDS = 9
_DWMWA_CLOAKED = 14
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}


# ---------------------------------------------------------------- basics

def enable_dpi_awareness() -> None:
    """Per-monitor v2 DPI awareness, with older fallbacks."""
    try:
        if _SetDpiCtx and _SetDpiCtx(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        # 0 = S_OK; E_ACCESSDENIED means awareness was already set -> done either way
        if _SetDpiAwareness and _SetDpiAwareness(2) in (0, -2147024891):
            return
    except Exception:
        pass
    try:
        if _SetDPIAware:
            _SetDPIAware()
    except Exception:
        pass


def cursor_pos():
    """(x, y) of the mouse cursor; (0, 0) on failure."""
    try:
        p = W.POINT()
        if _GetCursorPos(ctypes.byref(p)):
            return (p.x, p.y)
    except Exception:
        pass
    return (0, 0)


def _monitor_info(hmon):
    mi = _MONITORINFO()
    mi.cbSize = ctypes.sizeof(mi)
    if hmon and _GetMonitorInfo(hmon, ctypes.byref(mi)):
        return mi
    return None


def _primary_work_area():
    try:
        r = W.RECT()
        if _SPI(_SPI_GETWORKAREA, 0, ctypes.byref(r), 0):
            return (r.left, r.top, r.right, r.bottom)
    except Exception:
        pass
    try:
        return (0, 0, _GetSystemMetrics(0), _GetSystemMetrics(1))
    except Exception:
        return (0, 0, 1920, 1080)


def work_area(x, y):
    """(left, top, right, bottom) work area of the monitor nearest (x, y)."""
    try:
        mi = _monitor_info(_MonitorFromPoint(W.POINT(int(x), int(y)), _MONITOR_DEFAULTTONEAREST))
        if mi:
            w = mi.rcWork
            return (w.left, w.top, w.right, w.bottom)
    except Exception:
        pass
    return _primary_work_area()


def virtual_screen():
    """(left, top, right, bottom) bounding box of all monitors."""
    try:
        l, t = _GetSystemMetrics(76), _GetSystemMetrics(77)  # SM_X/YVIRTUALSCREEN
        w, h = _GetSystemMetrics(78), _GetSystemMetrics(79)  # SM_CX/CYVIRTUALSCREEN
        if w > 0 and h > 0:
            return (l, t, l + w, t + h)
    except Exception:
        pass
    return _primary_work_area()


# ---------------------------------------------------------------- windows

def _enum_windows():
    """Top-level hwnds in z-order (topmost first)."""
    out = []
    cb = _WNDENUMPROC(lambda h, _: out.append(h) or True)
    _EnumWindows(cb, 0)
    return [h for h in out if h]


def _cloaked(h):
    if not _DwmGetAttr:
        return False
    v = W.DWORD(0)
    if _DwmGetAttr(h, _DWMWA_CLOAKED, ctypes.byref(v), ctypes.sizeof(v)) == 0:
        return v.value != 0
    return False


def _frame(h):
    """Visible frame rect (no invisible resize borders) or None."""
    r = W.RECT()
    if not (_DwmGetAttr and _DwmGetAttr(h, _DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r), ctypes.sizeof(r)) == 0):
        if not _GetWindowRect(h, ctypes.byref(r)):
            return None
    return (r.left, r.top, r.right, r.bottom)


def _class_name(h):
    buf = ctypes.create_unicode_buffer(64)
    _GetClassName(h, buf, 64)
    return buf.value


def _subtract(segs, a, b):
    """Remove [a, b) from a list of (x1, x2) segments."""
    out = []
    for x1, x2 in segs:
        if b <= x1 or a >= x2:
            out.append((x1, x2))
            continue
        if x1 < a:
            out.append((x1, a))
        if b < x2:
            out.append((b, x2))
    return out


def window_platforms(exclude_hwnds=()):
    """[(hwnd, y, x1, x2)] visible stretches of app-window top edges, topmost first."""
    try:
        excl = {int(h) for h in exclude_hwnds if h}
        vl, _, vr, _ = virtual_screen()
        above = []      # frames of windows higher in z-order (occluders)
        wa_cache = {}   # hmonitor -> work rect
        out = []
        for h in _enum_windows():
            if h in excl or not _IsVisible(h) or _IsIconic(h) or _GetTextLen(h) <= 0:
                continue
            ex = _GetWindowLong(h, _GWL_EXSTYLE)
            if ex & _WS_EX_TRANSPARENT or _cloaked(h) or _class_name(h) in _SHELL_CLASSES:
                continue  # click-through overlays neither occlude nor support
            fr = _frame(h)
            if not fr or fr[2] <= fr[0] or fr[3] <= fr[1]:
                continue
            l, t, r, b = fr
            if not (ex & _WS_EX_TOOLWINDOW) and r - l >= 120 and b - t >= 60 and not _IsZoomed(h):
                hm = _MonitorFromRect(ctypes.byref(W.RECT(*fr)), _MONITOR_DEFAULTTONEAREST)
                key = hm or 0
                if key not in wa_cache:
                    mi = _monitor_info(hm)
                    wa_cache[key] = (mi.rcWork.top, mi.rcWork.bottom) if mi else _primary_work_area()[1::2]
                wtop, wbot = wa_cache[key]
                if wtop + 20 <= t < wbot - 20:
                    segs = [(max(l, vl), min(r, vr))]
                    for al, at, ar, ab in above:
                        if at <= t <= ab:  # edge lies under (or exactly on) a higher window
                            segs = _subtract(segs, al, ar)
                            if not segs:
                                break
                    out.extend((h, t, x1, x2) for x1, x2 in segs if x2 - x1 >= 40)
            above.append(fr)
        return out
    except Exception:
        return []


def window_rect(hwnd):
    """(l, t, r, b) visible frame of hwnd, or None if gone/hidden/minimized/cloaked."""
    try:
        if not hwnd or not _IsWindow(hwnd) or not _IsVisible(hwnd) or _IsIconic(hwnd) or _cloaked(hwnd):
            return None
        return _frame(hwnd)
    except Exception:
        return None


# ---------------------------------------------------------------- processes

_pid_names = {}
_pid_names_time = 0.0


def _process_name(pid):
    """Lowercase exe basename for pid, '' on failure."""
    if not pid:
        return ""
    hp = _OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not hp:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = W.DWORD(1024)
        if _QueryImageName(hp, 0, buf, ctypes.byref(n)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        _CloseHandle(hp)


def _window_pid(h):
    pid = W.DWORD(0)
    _GetWindowPid(h, ctypes.byref(pid))
    return pid.value


def foreground_process() -> str:
    """Lowercase exe basename of the foreground window's process ('code.exe'), '' on failure."""
    try:
        h = _GetForeground()
        return _process_name(_window_pid(h)) if h else ""
    except Exception:
        return ""


_GetWindowText = _fn(_u32, "GetWindowTextW", ctypes.c_int, W.HWND, W.LPWSTR, ctypes.c_int)


def foreground_title() -> str:
    """Title of the foreground window (e.g. 'Funny cats - YouTube - Google Chrome'), '' on failure."""
    try:
        h = _GetForeground()
        if not h:
            return ""
        buf = ctypes.create_unicode_buffer(512)
        _GetWindowText(h, buf, 512)
        return buf.value
    except Exception:
        return ""


def window_processes() -> set:
    """Lowercase exe basenames owning visible, non-cloaked, titled top-level windows."""
    global _pid_names_time
    try:
        now = time.monotonic()
        if now - _pid_names_time > 60:  # pids get reused: refresh the cache occasionally
            _pid_names.clear()
            _pid_names_time = now
        names = set()
        for h in _enum_windows():
            if not _IsVisible(h) or _GetTextLen(h) <= 0 or _cloaked(h):
                continue
            pid = _window_pid(h)
            if pid not in _pid_names:
                _pid_names[pid] = _process_name(pid)
            if _pid_names[pid]:
                names.add(_pid_names[pid])
        return names
    except Exception:
        return set()


# ---------------------------------------------------------------- system state

def idle_seconds() -> float:
    """Seconds since the last user input (any app)."""
    try:
        li = _LASTINPUTINFO()
        li.cbSize = ctypes.sizeof(li)
        if _GetLastInputInfo(ctypes.byref(li)):
            return ((_GetTickCount() - li.dwTime) & 0xFFFFFFFF) / 1000.0  # wrap-safe
    except Exception:
        pass
    return 0.0


def battery():
    """(percent, plugged_in) or None if there is no battery."""
    try:
        s = _POWER_STATUS()
        if not _GetPowerStatus(ctypes.byref(s)):
            return None
        flag, pct = s.BatteryFlag & 0xFF, s.BatteryLifePercent & 0xFF
        if flag & 128 or pct == 255:
            return None
        return (pct, s.ACLineStatus == 1)
    except Exception:
        return None


# ---------------------------------------------------------------- audio (raw COM)

_CLSID_MMDeviceEnumerator = _guid("BCDE0395-E52F-467C-8E3D-C4579291692E")
_IID_IMMDeviceEnumerator = _guid("A95664D2-9614-4F35-A746-DE8DB63617E6")
_IID_IAudioMeterInformation = _guid("C02216F6-8C67-4B5B-9D00-D008E73E0064")
_CLSCTX_ALL = 0x17
_PROTOS = {}


def _vcall(obj, index, argtypes, *args):
    """Call vtable slot `index` of COM pointer `obj`; returns HRESULT/ULONG as int."""
    key = (index, argtypes)
    proto = _PROTOS.get(key)
    if proto is None:
        proto = _PROTOS[key] = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)
    vtbl = ctypes.cast(obj, _PR(_PR(ctypes.c_void_p)))[0]
    return proto(vtbl[index])(obj, *args)


def _release(obj):
    if obj:
        try:
            _vcall(obj, 2, ())  # IUnknown::Release
        except Exception:
            pass


_IID_IAudioEndpointVolume = _guid("5CDF2C82-841E-4546-9722-0CF74078229A")


def _with_endpoint_volume(fn):
    """Run fn(IAudioEndpointVolume*) on a fresh COM thread; returns fn's result or None."""
    result = [None]

    def work():
        inited = False
        enum = dev = vol = None
        try:
            inited = _CoInitializeEx(None, 0) >= 0
            p = ctypes.c_void_p()
            if _CoCreateInstance(ctypes.byref(_CLSID_MMDeviceEnumerator), None, _CLSCTX_ALL,
                                 ctypes.byref(_IID_IMMDeviceEnumerator), ctypes.byref(p)) < 0:
                return
            enum, p = p.value, ctypes.c_void_p()
            if _vcall(enum, 4, (ctypes.c_int, ctypes.c_int, _PR(ctypes.c_void_p)), 0, 1, ctypes.byref(p)) < 0:
                return
            dev, p = p.value, ctypes.c_void_p()
            if _vcall(dev, 3, (_PR(_GUID), W.DWORD, ctypes.c_void_p, _PR(ctypes.c_void_p)),
                      ctypes.byref(_IID_IAudioEndpointVolume), _CLSCTX_ALL, None, ctypes.byref(p)) < 0:
                return
            vol = p.value
            result[0] = fn(vol)
        except Exception:
            pass
        finally:
            for obj in (vol, dev, enum):
                _release(obj)
            if inited:
                try:
                    _CoUninitialize()
                except Exception:
                    pass

    try:
        t = threading.Thread(target=work, daemon=True)
        t.start()
        t.join(2.0)
    except Exception:
        pass
    return result[0]


def set_mute(on) -> bool:
    """Mute/unmute the default speakers. True on success."""
    # IAudioEndpointVolume::SetMute is vtable slot 14
    return bool(_with_endpoint_volume(
        lambda v: _vcall(v, 14, (W.BOOL, ctypes.c_void_p), bool(on), None) >= 0))


def get_mute():
    """True/False, or None if unknown."""
    def fn(v):
        m = W.BOOL()
        return bool(m.value) if _vcall(v, 15, (_PR(W.BOOL),), ctypes.byref(m)) >= 0 else None
    return _with_endpoint_volume(fn)


def get_volume():
    """Master volume 0..1, or None."""
    def fn(v):
        f = ctypes.c_float()
        return float(f.value) if _vcall(v, 9, (_PR(ctypes.c_float),), ctypes.byref(f)) >= 0 else None
    return _with_endpoint_volume(fn)


def change_volume(delta):
    """Nudge master volume by delta (unmutes when raising). Returns the new level or None."""
    def fn(v):
        f = ctypes.c_float()
        if _vcall(v, 9, (_PR(ctypes.c_float),), ctypes.byref(f)) < 0:
            return None
        new = min(1.0, max(0.0, f.value + delta))
        if _vcall(v, 7, (ctypes.c_float, ctypes.c_void_p), new, None) < 0:
            return None
        if delta > 0:
            _vcall(v, 14, (W.BOOL, ctypes.c_void_p), False, None)
        return new
    return _with_endpoint_volume(fn)


class AudioMeter:
    """Polls the default render endpoint's peak meter in a daemon thread."""

    POLL = 0.05

    def __init__(self, flow=0):
        self.flow = flow       # 0 = speakers (eRender), 1 = microphone (eCapture)
        self.level = 0.0       # smoothed peak 0..1
        self.playing = False   # sustained sound
        self.beat = False      # onset flag; consume with pop_beat()
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        try:
            if self._thread and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="AudioMeter", daemon=True)
            self._thread.start()
        except Exception:
            pass

    def stop(self):
        try:
            self._stop.set()
            if self._thread and self._thread is not threading.current_thread():
                self._thread.join(1.0)
        except Exception:
            pass

    def pop_beat(self) -> bool:
        b, self.beat = self.beat, False
        return b

    # -- worker thread --
    def _acquire(self, enum):
        """Default endpoint -> IAudioMeterInformation pointer (or None)."""
        dev, meter = ctypes.c_void_p(), ctypes.c_void_p()
        # IMMDeviceEnumerator::GetDefaultAudioEndpoint (slot 4)(flow, eMultimedia, &dev)
        if _vcall(enum, 4, (ctypes.c_int, ctypes.c_int, _PR(ctypes.c_void_p)), self.flow, 1, ctypes.byref(dev)) < 0:
            return None
        try:
            # IMMDevice::Activate (slot 3)(iid, clsctx, NULL params, &meter)
            hr = _vcall(dev, 3, (_PR(_GUID), W.DWORD, ctypes.c_void_p, _PR(ctypes.c_void_p)),
                        ctypes.byref(_IID_IAudioMeterInformation), _CLSCTX_ALL, None, ctypes.byref(meter))
            return meter.value if hr >= 0 and meter.value else None
        finally:
            _release(dev.value)

    def _run(self):
        inited = False
        enum, meter, acquired = None, None, 0.0
        recent = deque(maxlen=int(1.5 / self.POLL))  # loud/quiet history for ~1.5 s
        avg, last_sound, last_beat = 0.0, 0.0, 0.0
        peak = ctypes.c_float()
        try:
            inited = _CoInitializeEx(None, 0) >= 0  # COINIT_MULTITHREADED
            while not self._stop.is_set():
                now = time.monotonic()
                try:
                    if enum is None:
                        e = ctypes.c_void_p()
                        if _CoCreateInstance(ctypes.byref(_CLSID_MMDeviceEnumerator), None, _CLSCTX_ALL,
                                             ctypes.byref(_IID_IMMDeviceEnumerator), ctypes.byref(e)) < 0:
                            raise OSError("no enumerator")
                        enum = e.value
                    if meter is None or now - acquired > 5.0:  # default device may change
                        _release(meter)
                        meter, acquired = self._acquire(enum), now
                    if meter is None:
                        self.level = 0.0
                        recent.append(False)
                        if now - last_sound > 3.0:
                            self.playing = False
                        self._stop.wait(1.0)
                        continue
                    # IAudioMeterInformation::GetPeakValue (slot 3)
                    if _vcall(meter, 3, (_PR(ctypes.c_float),), ctypes.byref(peak)) < 0:
                        raise OSError("GetPeakValue failed")
                    p = min(max(float(peak.value), 0.0), 1.0)
                except Exception:
                    _release(meter)
                    meter = None
                    self.level = 0.0
                    self._stop.wait(1.0)
                    continue

                # smoothing: fast attack, gentle decay
                self.level = p if p > self.level else self.level * 0.6 + p * 0.4
                loud = p > 0.02
                recent.append(loud)
                if loud:
                    last_sound = now
                if not self.playing and len(recent) == recent.maxlen and sum(recent) >= 0.6 * len(recent):
                    self.playing = True
                elif self.playing and now - last_sound > 3.0:
                    self.playing = False
                # onset: jump above running average
                if p > 0.05 and p > avg * 1.4 and now - last_beat >= 0.25:
                    self.beat, last_beat = True, now
                avg = avg * 0.9 + p * 0.1
                self._stop.wait(self.POLL)
        except Exception:
            pass
        finally:
            _release(meter)
            _release(enum)
            if inited:
                try:
                    _CoUninitialize()
                except Exception:
                    pass
            self.level, self.playing = 0.0, False
