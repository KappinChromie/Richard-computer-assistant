"""Seeing and using app windows on Windows, the way screen readers do.

UI Automation (built into Windows) lists a window's buttons, text boxes, menus, links...
with their names and positions. Richard reads that list and the AI picks what to press.
Input is real mouse clicks and keystrokes (SendInput), exactly like a person using the PC.
Nothing here sends anything anywhere; richard/appcontrol.py decides what to do with it.
"""
from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes as wt
from dataclasses import dataclass

u32 = ctypes.windll.user32
_local = threading.local()

# UI Automation ids (UIAutomationClient.h)
P_BOUNDS, P_TYPE, P_NAME, P_FOCUSED, P_FOCUSABLE, P_ENABLED, P_AUTOID = 30001, 30003, 30005, 30008, 30009, 30010, 30011
P_OFFSCREEN, P_PASSWORD, P_VALUE, P_TOGGLE = 30022, 30019, 30045, 30086
P_HAS_INVOKE, P_HAS_VALUE, P_HAS_TOGGLE, P_HAS_SELECT, P_HAS_EXPAND = 30031, 30043, 30041, 30036, 30028
TYPES = {50000: "button", 50001: "calendar", 50002: "checkbox", 50003: "combobox", 50004: "textbox",
         50005: "link", 50006: "image", 50007: "list item", 50008: "list", 50009: "menu", 50010: "menu bar",
         50011: "menu item", 50012: "progress bar", 50013: "radio button", 50014: "scroll bar", 50015: "slider",
         50016: "spinner", 50017: "status bar", 50018: "tab list", 50019: "tab", 50020: "text", 50021: "toolbar",
         50023: "tree", 50024: "tree item", 50025: "custom", 50026: "group", 50028: "grid", 50029: "grid item",
         50030: "document", 50031: "split button", 50032: "window", 50033: "pane", 50034: "header",
         50035: "column header", 50036: "table", 50037: "title bar", 50038: "separator"}
INTERACTIVE = {"button", "checkbox", "combobox", "textbox", "link", "list item", "menu item", "radio button",
               "slider", "spinner", "tab", "tree item", "split button", "grid item", "document", "column header"}
MAX_ITEMS, MAX_TEXTS = 140, 45


@dataclass
class Element:
    id: int
    kind: str
    name: str
    rect: tuple[int, int, int, int]
    enabled: bool
    focused: bool
    password: bool
    value: str
    toggled: int | None
    actionable: bool
    raw: object = None

    @property
    def center(self) -> tuple[int, int]:
        l, t, r, b = self.rect
        return (l + r) // 2, (t + b) // 2

    def describe(self) -> str:
        bits = [f"[{self.id}] {self.kind}"]
        if self.name:
            bits.append(f'"{self.name[:70]}"')
        if self.password:
            bits.append("(password box)")
        elif self.value and self.value != self.name and self.kind in ("textbox", "combobox", "document", "slider",
                                                                     "spinner"):
            v = self.value.replace("\n", " ")
            bits.append(f"= {v[:80]!r}{'...' if len(v) > 80 else ''}")
        if self.toggled is not None:
            bits.append("(on)" if self.toggled == 1 else "(off)")
        if self.focused:
            bits.append("(focused)")
        if not self.enabled:
            bits.append("(disabled)")
        return " ".join(bits)


# ======================================================================= UI Automation
def _auto():
    """The IUIAutomation object for this thread (COM needs per-thread setup)."""
    if getattr(_local, "auto", None) is None:
        import comtypes
        import comtypes.client
        comtypes.CoInitialize()
        mod = comtypes.client.GetModule("UIAutomationCore.dll")
        _local.mod = mod
        _local.auto = comtypes.client.CreateObject(mod.CUIAutomation, interface=mod.IUIAutomation)
    return _local.auto, _local.mod


def _prop(el, pid, default=None):
    try:
        return el.GetCachedPropertyValue(pid)
    except Exception:  # noqa: BLE001
        return default


def snapshot(hwnd: int) -> list[Element]:
    """Everything useful in a window: interactive things first, then some text for context."""
    auto, mod = _auto()
    root = auto.ElementFromHandle(hwnd)
    req = auto.CreateCacheRequest()
    for pid in (P_BOUNDS, P_TYPE, P_NAME, P_FOCUSED, P_FOCUSABLE, P_ENABLED, P_OFFSCREEN, P_PASSWORD, P_VALUE,
                P_TOGGLE, P_HAS_INVOKE, P_HAS_VALUE, P_HAS_TOGGLE, P_HAS_SELECT, P_HAS_EXPAND):
        req.AddProperty(pid)
    cond = auto.CreatePropertyCondition(P_OFFSCREEN, False)
    found = root.FindAllBuildCache(4, cond, req)           # 4 = all descendants
    wl, wt_, wr, wb = window_rect(hwnd)
    items, texts, seen = [], [], set()
    for i in range(min(found.Length, 4000)):
        el = found.GetElement(i)
        b = _prop(el, P_BOUNDS)
        try:
            l, t, r, bt = int(b[0]), int(b[1]), int(b[0] + b[2]), int(b[1] + b[3])
        except (TypeError, IndexError):
            continue
        if r - l < 3 or bt - t < 3 or r <= wl or l >= wr or bt <= wt_ or t >= wb:
            continue                                     # invisible or outside the window
        kind = TYPES.get(_prop(el, P_TYPE, 0), "other")
        name = str(_prop(el, P_NAME, "") or "").strip()
        actionable = bool(_prop(el, P_HAS_INVOKE) or _prop(el, P_HAS_TOGGLE) or _prop(el, P_HAS_SELECT)
                          or _prop(el, P_HAS_EXPAND) or (_prop(el, P_HAS_VALUE) and kind != "text"))
        interactive = kind in INTERACTIVE or (actionable and kind not in ("text", "pane", "window", "group"))
        if not interactive and not (kind == "text" and name):
            continue
        key = (kind, name, l // 4, t // 4)
        if key in seen:
            continue
        seen.add(key)
        try:
            toggled = int(_prop(el, P_TOGGLE)) if _prop(el, P_HAS_TOGGLE) else None
        except (TypeError, ValueError):
            toggled = None
        e = Element(0, kind, name, (l, t, r, bt), bool(_prop(el, P_ENABLED, True)), bool(_prop(el, P_FOCUSED)),
                    bool(_prop(el, P_PASSWORD)), str(_prop(el, P_VALUE, "") or ""), toggled, actionable, el)
        (items if interactive else texts).append(e)
    # keep the most useful ones, then list them in reading order (top-to-bottom, left-to-right),
    # so text like a calculator's display or a chat's last message sits where it is on screen
    order = lambda e: (e.rect[1] // 12, e.rect[0])  # noqa: E731
    items.sort(key=order)
    texts.sort(key=order)
    out = sorted(items[:MAX_ITEMS] + texts[:MAX_TEXTS], key=order)
    for n, e in enumerate(out, 1):
        e.id = n
    return out


def focus_element(el: Element) -> bool:
    try:
        el.raw.SetFocus()
        return True
    except Exception:  # noqa: BLE001
        return False


def focused_kind() -> str:
    """Control type of whatever has keyboard focus right now ("textbox", "document", ...)."""
    try:
        auto, _ = _auto()
        return TYPES.get(auto.GetFocusedElement().CurrentControlType, "other")
    except Exception:  # noqa: BLE001
        return ""


def focused_password() -> bool:
    """Is the cursor in a password box right now?"""
    try:
        auto, _ = _auto()
        return bool(auto.GetFocusedElement().CurrentIsPassword)
    except Exception:  # noqa: BLE001 - nothing focused
        return False


# ======================================================================= windows
class _RECT(ctypes.Structure):
    _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long), ("r", ctypes.c_long), ("b", ctypes.c_long)]


def foreground() -> int:
    return u32.GetForegroundWindow() or 0


def window_rect(hwnd: int) -> tuple[int, int, int, int]:
    rc = _RECT()
    u32.GetWindowRect(hwnd, ctypes.byref(rc))
    return rc.l, rc.t, rc.r, rc.b


def window_title(hwnd: int) -> str:
    n = u32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    u32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def window_exe(hwnd: int) -> str:
    pid = wt.DWORD()
    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    try:
        import psutil
        return psutil.Process(pid.value).name().lower()
    except Exception:  # noqa: BLE001
        return ""


def bring_to_front(hwnd: int):
    from .winutil import focus_window
    focus_window(hwnd)
    time.sleep(0.25)


# ======================================================================= mouse & keyboard (SendInput)
class _KI(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class _MI(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _U(ctypes.Union):
    _fields_ = [("ki", _KI), ("mi", _MI), ("pad", ctypes.c_byte * 32)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _U)]


def _send(*inputs):
    arr = (_INPUT * len(inputs))(*inputs)
    u32.SendInput(len(inputs), arr, ctypes.sizeof(_INPUT))


def _mouse(flags, data=0):
    i = _INPUT(type=0)
    i.u.mi = _MI(0, 0, data, flags, 0, 0)
    return i


def _key(vk=0, scan=0, flags=0):
    i = _INPUT(type=1)
    i.u.ki = _KI(vk, scan, flags, 0, 0)
    return i


def cursor() -> tuple[int, int]:
    p = wt.POINT()
    u32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def move(x: int, y: int):
    u32.SetCursorPos(int(x), int(y))


def click(x: int, y: int, button: str = "left", double: bool = False):
    move(x, y)
    time.sleep(0.05)
    down, up = (0x0002, 0x0004) if button == "left" else (0x0008, 0x0010)
    for _ in range(2 if double else 1):
        _send(_mouse(down), _mouse(up))
        time.sleep(0.06)


def scroll(x: int, y: int, clicks: int):
    """clicks > 0 scrolls up, < 0 down."""
    move(x, y)
    time.sleep(0.03)
    _send(_mouse(0x0800, ctypes.c_uint32(120 * clicks).value))


def type_text(text: str):
    """Type any text (Unicode). New lines become Shift+Enter, which never sends a chat message."""
    for ch in text:
        if ch == "\n":
            press("shift+enter")
            continue
        code = ord(ch)
        units = [code] if code < 0x10000 else [0xD800 + ((code - 0x10000) >> 10), 0xDC00 + ((code - 0x10000) & 0x3FF)]
        for u in units:
            _send(_key(scan=u, flags=0x0004), _key(scan=u, flags=0x0004 | 0x0002))
        time.sleep(0.004)


VK = {"enter": 0x0D, "return": 0x0D, "tab": 0x09, "escape": 0x1B, "esc": 0x1B, "backspace": 0x08, "delete": 0x2E,
      "del": 0x2E, "space": 0x20, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "home": 0x24,
      "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "insert": 0x2D, "ctrl": 0x11, "control": 0x11,
      "shift": 0x10, "alt": 0x12, "win": 0x5B, "windows": 0x5B, "menu": 0x5D,
      **{f"f{n}": 0x6F + n for n in range(1, 13)}}
EXTENDED = {0x26, 0x28, 0x25, 0x27, 0x24, 0x23, 0x21, 0x22, 0x2D, 0x2E, 0x5B, 0x5D}


def _vk(name: str) -> int:
    name = name.strip().lower()
    if name in VK:
        return VK[name]
    if len(name) == 1:
        r = u32.VkKeyScanW(ord(name))
        if r != -1:
            return r & 0xFF
    raise ValueError(f"unknown key {name!r}")


def press(combo: str):
    """'enter', 'ctrl+l', 'ctrl+shift+t', 'alt+f4' ..."""
    keys = [_vk(k) for k in combo.replace(" ", "").split("+") if k]
    downs = [_key(vk=k, flags=0x0001 if k in EXTENDED else 0) for k in keys]
    ups = [_key(vk=k, flags=(0x0001 if k in EXTENDED else 0) | 0x0002) for k in reversed(keys)]
    _send(*downs, *ups)
    time.sleep(0.05)


# ======================================================================= screenshots (for the vision backup)
def screenshot(hwnd: int):
    from PIL import ImageGrab
    return ImageGrab.grab(bbox=window_rect(hwnd), all_screens=True)
