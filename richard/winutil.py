"""Windows helpers (ctypes only): windows, clipboard, typing, known folders."""
import ctypes
import threading
import os
import time
import uuid
from ctypes import wintypes as wt
from pathlib import Path

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
ole32 = ctypes.WinDLL("ole32")

# ---------------------------------------------------------------- known folders
_FOLDER_IDS = {
    "desktop": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641",
    "downloads": "374DE290-123F-4565-9164-39C4925E467B",
    "documents": "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
    "pictures": "33E28130-4E1E-4676-835A-98395C3BC3BB",
    "music": "4BD8D571-6D19-48D3-BE97-422220080E43",
    "videos": "18989B1D-99B5-455B-841C-AB7C74E4DDFC",
}


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD), ("Data4", ctypes.c_ubyte * 8)]


def known_folder(name: str) -> Path | None:
    gid = _FOLDER_IDS.get(name)
    if not gid:
        return None
    u = uuid.UUID(gid)
    g = _GUID(u.fields[0], u.fields[1], u.fields[2], (ctypes.c_ubyte * 8).from_buffer_copy(u.bytes[8:]))
    p = ctypes.c_wchar_p()
    if shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(p)) != 0:
        return None
    try:
        return Path(p.value)
    finally:
        ole32.CoTaskMemFree(p)


# ---------------------------------------------------------------- windows
user32.GetWindowTextLengthW.argtypes = [wt.HWND]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.GetWindow.argtypes = [wt.HWND, ctypes.c_uint]
user32.GetWindow.restype = wt.HWND
user32.PostMessageW.argtypes = [wt.HWND, ctypes.c_uint, wt.WPARAM, wt.LPARAM]
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.IsIconic.argtypes = [wt.HWND]
user32.SetForegroundWindow.argtypes = [wt.HWND]
_EnumProc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


_com = threading.local()


def com_ready():
    """Windows' COM system (audio, search, voices) has to be set up once on every thread that uses it."""
    if not getattr(_com, "ok", False):
        import comtypes
        try:
            comtypes.CoInitialize()
        except OSError:                                  # already set up in another mode: usable
            pass
        _com.ok = True


def app_windows() -> list[dict]:
    """Visible, titled, top-level windows: [{hwnd, title, pid, exe}]."""
    import psutil
    out = []

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd) and not user32.GetWindow(hwnd, 4):   # GW_OWNER
            n = user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                pid = wt.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                try:
                    exe = psutil.Process(pid.value).name()
                except Exception:  # noqa: BLE001
                    exe = ""
                if buf.value != "Program Manager":
                    out.append({"hwnd": hwnd, "title": buf.value, "pid": pid.value, "exe": exe})
        return True

    user32.EnumWindows(_EnumProc(cb), 0)
    return out


def close_window(hwnd):
    user32.PostMessageW(hwnd, 0x0010, 0, 0)          # WM_CLOSE: app can still ask to save


def focus_window(hwnd):
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)                    # SW_RESTORE
    # Windows only lets the foreground app steal focus; a fake Alt press unlocks it.
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, 2, 0)
    user32.SetForegroundWindow(hwnd)


# ---------------------------------------------------------------- clipboard
kernel32.GlobalAlloc.argtypes = [wt.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = wt.HGLOBAL
kernel32.GlobalLock.argtypes = [wt.HGLOBAL]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [wt.HGLOBAL]
user32.OpenClipboard.argtypes = [wt.HWND]
user32.GetClipboardData.argtypes = [wt.UINT]
user32.GetClipboardData.restype = wt.HANDLE
user32.SetClipboardData.argtypes = [wt.UINT, wt.HANDLE]
user32.SetClipboardData.restype = wt.HANDLE
CF_UNICODETEXT = 13


def _open_clipboard():
    for _ in range(10):
        if user32.OpenClipboard(None):
            return
        time.sleep(0.05)
    raise RuntimeError("clipboard is busy")


kernel32.GlobalFree.argtypes = [ctypes.c_void_p]


def get_clipboard() -> str:
    _open_clipboard()
    try:
        h = user32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return ""
        p = kernel32.GlobalLock(h)
        if not p:
            return ""
        try:
            return ctypes.wstring_at(p)
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


def set_clipboard(text: str):
    data = ctypes.create_unicode_buffer(text)
    size = ctypes.sizeof(data)
    _open_clipboard()
    try:
        h = kernel32.GlobalAlloc(0x0002, size)        # GMEM_MOVEABLE
        p = kernel32.GlobalLock(h) if h else None
        if not p:
            raise RuntimeError("Windows couldn't make room on the clipboard")
        ctypes.memmove(p, data, size)
        kernel32.GlobalUnlock(h)
        user32.EmptyClipboard()
        if not user32.SetClipboardData(CF_UNICODETEXT, h):    # (otherwise the clipboard owns it now)
            kernel32.GlobalFree(h)
            raise RuntimeError("the clipboard wouldn't take the text")
    finally:
        user32.CloseClipboard()


# ---------------------------------------------------------------- typing
class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT)]
    _anonymous_ = ("u",)
    _fields_ = [("type", wt.DWORD), ("u", _U)]


def type_unicode(text: str):
    """Type text into whatever window has focus."""
    events = []
    for ch in text.replace("\r\n", "\n"):
        if ch == "\n":
            for flags in (0, 2):
                events.append(_INPUT(type=1, ki=_KEYBDINPUT(0x0D, 0, flags, 0, 0)))
            continue
        units = ch.encode("utf-16-le")
        for i in range(0, len(units), 2):
            code = int.from_bytes(units[i:i + 2], "little")
            for flags in (0x0004, 0x0004 | 0x0002):     # KEYEVENTF_UNICODE (+ KEYUP)
                events.append(_INPUT(type=1, ki=_KEYBDINPUT(0, code, flags, 0, 0)))
    for i in range(0, len(events), 200):
        chunk = events[i:i + 200]
        arr = (_INPUT * len(chunk))(*chunk)
        user32.SendInput(len(chunk), arr, ctypes.sizeof(_INPUT))
        time.sleep(0.01)


# ---------------------------------------------------------------- background launching
user32.GetForegroundWindow.restype = wt.HWND
_bg_lock = __import__("threading").Lock()


def default_browser_exe() -> str:
    """e.g. 'chrome.exe' - the program that opens http links."""
    import re
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice") as k:
            prog = winreg.QueryValueEx(k, "ProgId")[0]
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"{prog}\shell\open\command") as k:
            cmd = winreg.QueryValueEx(k, "")[0]
        m = re.search(r'([^\\/"]+\.exe)', cmd, re.I)
        return m.group(1).lower() if m else ""
    except OSError:
        return ""


def refocus(hwnd):
    """Give focus back to a window without sending keys (games may react to a fake Alt press).
    Borrows the foreground thread's input state just long enough to hand focus over."""
    fg = user32.GetForegroundWindow()
    fg_thread = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    me = kernel32.GetCurrentThreadId()
    attached = bool(fg_thread and fg_thread != me and user32.AttachThreadInput(me, fg_thread, True))
    try:
        user32.SetForegroundWindow(hwnd)
        user32.BringWindowToTop(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(me, fg_thread, False)
    if user32.GetForegroundWindow() != hwnd:
        focus_window(hwnd)                                # fallback: the Alt-key trick


def run_in_background(launch, hints: set[str] | None = None, seconds: float = 10.0):
    """Launch something without it taking over the screen.

    Runs `launch()`, then for a few seconds minimizes any window it pops up - new windows,
    or existing windows of the `hints` programs (e.g. {"spotify.exe"}) that grab focus - and
    hands focus back to whatever the user was in (their game, say).
    """
    import threading
    prev = user32.GetForegroundWindow()
    before = {w["hwnd"] for w in app_windows()}
    me = os.getpid()
    hints = {h.lower() for h in (hints or set()) if h}
    launch()

    def tame():
        with _bg_lock:
            end = time.monotonic() + seconds
            handled_pids, last = set(), None
            while time.monotonic() < end:
                fg = user32.GetForegroundWindow()
                acted = False
                for w in app_windows():
                    h, pid, exe = w["hwnd"], w["pid"], w["exe"].lower()
                    if pid == me or h == prev or user32.IsIconic(h):
                        continue
                    ours = h not in before or exe in hints or pid in handled_pids
                    if not ours:
                        continue
                    if h == fg or h not in before:
                        # 6 = SW_MINIMIZE (it already took focus), 7 = SW_SHOWMINNOACTIVE (minimize quietly)
                        user32.ShowWindow(h, 6 if h == fg else 7)
                        handled_pids.add(pid)
                        acted = True
                if acted:
                    last = time.monotonic()
                    if prev and user32.IsWindow(prev) and user32.GetForegroundWindow() != prev:
                        refocus(prev)
                if last and time.monotonic() - last > 2.5:    # quiet for a bit: done
                    break
                time.sleep(0.12)

    threading.Thread(target=tame, daemon=True, name="background-launch").start()


def open_in_explorer(path: str | os.PathLike, select=False):
    import subprocess
    if select:
        subprocess.Popen(["explorer.exe", "/select,", str(path)])
    else:
        os.startfile(str(path))
