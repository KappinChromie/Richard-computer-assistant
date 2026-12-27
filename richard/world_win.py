"""Windows implementation of richard/world.py (windows in z-order, desktop icons, monitors).

All coordinates are physical screen pixels (Richard runs per-monitor DPI aware).
"""
import ctypes
import os
import time
from ctypes import wintypes as wt

u32 = ctypes.WinDLL("user32", use_last_error=True)
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwm = ctypes.WinDLL("dwmapi")

from .world import Icon, Monitor, Win  # noqa: E402

u32.FindWindowW.restype = wt.HWND
u32.FindWindowExW.restype = wt.HWND
u32.FindWindowExW.argtypes = [wt.HWND, wt.HWND, wt.LPCWSTR, wt.LPCWSTR]
u32.SendMessageW.restype = ctypes.c_ssize_t
u32.SendMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
k32.OpenProcess.restype = wt.HANDLE
k32.VirtualAllocEx.restype = ctypes.c_void_p
k32.VirtualAllocEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD, wt.DWORD]
k32.VirtualFreeEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD]
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p]
k32.WriteProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p]

# overlays / shell surfaces that are "windows" but not things you'd stand on
SKIP_EXE = {"nvidia overlay.exe", "textinputhost.exe", "shellexperiencehost.exe", "searchhost.exe",
            "startmenuexperiencehost.exe", "lockapp.exe", "searchapp.exe", "gamebar.exe"}


def rect_of(hwnd) -> tuple[int, int, int, int] | None:
    """Visible bounds (without the invisible resize border)."""
    r = wt.RECT()
    if dwm.DwmGetWindowAttribute(wt.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:
        if not u32.GetWindowRect(wt.HWND(hwnd), ctypes.byref(r)):
            return None
    return r.left, r.top, r.right, r.bottom


def _cloaked(hwnd) -> bool:
    v = ctypes.c_int(0)
    dwm.DwmGetWindowAttribute(wt.HWND(hwnd), 14, ctypes.byref(v), ctypes.sizeof(v))
    return v.value != 0


_exe_cache: dict[int, tuple[float, str]] = {}      # pid -> (when looked up, program name)


def _exe(pid) -> str:
    if not pid:
        return ""
    now = time.monotonic()
    at, name = _exe_cache.get(pid, (None, ""))
    if at is None or now - at > 60:                  # process numbers get reused: look again now and then
        try:
            import psutil
            name = psutil.Process(pid).name().lower()
        except Exception:  # noqa: BLE001
            name = ""
        if len(_exe_cache) > 500:
            _exe_cache.clear()
        _exe_cache[pid] = (now, name)
    return name


def windows(exclude_pid: int | None = None) -> list[Win]:
    """Visible, non-minimized app windows, topmost first."""
    exclude_pid = os.getpid() if exclude_pid is None else exclude_pid
    out: list[Win] = []
    proc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def cb(h, _):
        if not u32.IsWindowVisible(h) or u32.IsIconic(h) or _cloaked(h):
            return True
        ex = u32.GetWindowLongW(h, -20)
        if ex & 0x20 or ex & 0x80:                       # click-through overlays, tool windows
            return True
        n = u32.GetWindowTextLengthW(h)
        if not n:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        u32.GetWindowTextW(h, buf, n + 1)
        if buf.value in ("Program Manager",):
            return True
        pid = wt.DWORD()
        u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value == exclude_pid:
            return True
        exe = _exe(pid.value)
        if exe in SKIP_EXE:
            return True
        rc = rect_of(h)
        if not rc or rc[2] - rc[0] < 60 or rc[3] - rc[1] < 40:
            return True
        out.append(Win(int(h), *rc, exe, buf.value))
        return True

    u32.EnumWindows(proc(cb), 0)
    return out


def monitors() -> list[Monitor]:
    class MI(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]
    out = []
    proc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HMONITOR, wt.HDC, ctypes.POINTER(wt.RECT), wt.LPARAM)

    def cb(hm, hdc, rc, lp):
        mi = MI(cbSize=ctypes.sizeof(MI))
        u32.GetMonitorInfoW(hm, ctypes.byref(mi))
        m, w = mi.rcMonitor, mi.rcWork
        out.append(Monitor(m.left, m.top, m.right, m.bottom, w.bottom))
        return True

    u32.EnumDisplayMonitors(None, None, proc(cb), 0)
    return out


# ------------------------------------------------------------------ desktop icons
def _desktop_listview() -> int:
    prog = u32.FindWindowW("Progman", None)
    dv = u32.FindWindowExW(prog, None, "SHELLDLL_DefView", None)
    if not dv:                                           # wallpaper slideshow moves it into a WorkerW
        w = None
        while True:
            w = u32.FindWindowExW(None, w, "WorkerW", None)
            if not w:
                break
            dv = u32.FindWindowExW(w, None, "SHELLDLL_DefView", None)
            if dv:
                break
    if not dv:
        return 0
    return u32.FindWindowExW(dv, None, "SysListView32", None) or 0


class _LVITEMW(ctypes.Structure):
    _fields_ = [("mask", wt.UINT), ("iItem", ctypes.c_int), ("iSubItem", ctypes.c_int), ("state", wt.UINT),
                ("stateMask", wt.UINT), ("pszText", ctypes.c_void_p), ("cchTextMax", ctypes.c_int),
                ("iImage", ctypes.c_int), ("lParam", ctypes.c_void_p), ("iIndent", ctypes.c_int),
                ("iGroupId", ctypes.c_int), ("cColumns", wt.UINT), ("puColumns", ctypes.c_void_p),
                ("piColFmt", ctypes.c_void_p), ("iGroup", ctypes.c_int)]


_icons_cache: tuple[float, list[Icon]] = (0.0, [])


def desktop_icons(max_age: float = 1.0) -> list[Icon]:
    """Names and screen rectangles of the icons on the desktop (read from Explorer's list view)."""
    global _icons_cache
    if time.monotonic() - _icons_cache[0] < max_age:
        return _icons_cache[1]
    lv = _desktop_listview()
    if not lv or not u32.IsWindowVisible(lv):
        _icons_cache = (time.monotonic(), [])
        return []
    pid = wt.DWORD()
    u32.GetWindowThreadProcessId(lv, ctypes.byref(pid))
    hp = k32.OpenProcess(0x0008 | 0x0010 | 0x0020, False, pid.value)   # VM operation/read/write
    if not hp:
        return []
    icons = []
    try:
        mem = k32.VirtualAllocEx(hp, None, 4096, 0x3000, 0x04)
        if not mem:
            return []
        try:
            count = u32.SendMessageW(lv, 0x1004, 0, 0)                    # LVM_GETITEMCOUNT
            text_at, rect_at = mem + 512, mem + 2048
            for i in range(min(count, 200)):
                rc = wt.RECT(0, 0, 0, 0)                                  # left = LVIR_BOUNDS
                k32.WriteProcessMemory(hp, rect_at, ctypes.byref(rc), ctypes.sizeof(rc), None)
                if not u32.SendMessageW(lv, 0x100E, i, rect_at):         # LVM_GETITEMRECT
                    continue
                k32.ReadProcessMemory(hp, rect_at, ctypes.byref(rc), ctypes.sizeof(rc), None)
                item = _LVITEMW(mask=1, iItem=i, pszText=text_at, cchTextMax=255)
                k32.WriteProcessMemory(hp, mem, ctypes.byref(item), ctypes.sizeof(item), None)
                n = u32.SendMessageW(lv, 0x1073, i, mem)                  # LVM_GETITEMTEXTW
                buf = ctypes.create_unicode_buffer(256)
                k32.ReadProcessMemory(hp, text_at, buf, 512, None)
                pts = (wt.POINT * 2)(wt.POINT(rc.left, rc.top), wt.POINT(rc.right, rc.bottom))
                u32.MapWindowPoints(lv, None, pts, 2)
                icons.append(Icon(buf.value[:n] if n else buf.value, pts[0].x, pts[0].y, pts[1].x, pts[1].y))
        finally:
            k32.VirtualFreeEx(hp, mem, 0, 0x8000)
    finally:
        k32.CloseHandle(hp)
    _icons_cache = (time.monotonic(), icons)
    return icons


def own_rects() -> list[tuple[int, int, int, int]]:
    """Rectangles of Richard's own visible windows (so screen analysis ignores them)."""
    me, out = os.getpid(), []
    proc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def cb(h, _):
        pid = wt.DWORD()
        u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value == me and u32.IsWindowVisible(h):
            rc = rect_of(h)
            if rc:
                out.append(rc)
        return True

    u32.EnumWindows(proc(cb), 0)
    return out


def alive_rect(hwnd):
    """The window's rectangle, or None if it closed, was minimized or hidden."""
    if not hwnd or u32.IsIconic(hwnd) or not u32.IsWindowVisible(hwnd):
        return None
    return rect_of(hwnd)
