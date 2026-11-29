"""See-through, always-on-top little windows (the buddy, flags, ropes, game pieces) and the
mouse/screen facts the buddy needs - the same calls on Windows and Linux.

  Windows  a colour key (#ff00fe) is made see-through by Windows itself; extended window
           styles make windows click-through / never steal focus.
  Linux    X11 has no colour key, so each window is cut to the shape of its visible pixels
           with the X SHAPE extension. That works with or without a compositor, on X11 and
           through XWayland on Wayland. Click-through = an empty input shape.
"""
from __future__ import annotations

import re
import tkinter as tk

from .paths import IS_WINDOWS

KEY_HEX, KEY_RGB = "#ff00fe", (255, 0, 254)

_windows: dict[str, dict] = {}            # our overlay windows (Linux: shapes, for hit tests)
_RUN = re.compile(rb"\xff+")

if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes as wt
    _u32 = ctypes.windll.user32


# ======================================================================= creating windows
def make(root, *, click_through: bool = False) -> tk.Toplevel:
    """A borderless, always-on-top window whose KEY_HEX pixels are see-through.
    It starts hidden: draw into it, set its shape (Linux), then show(win)."""
    win = tk.Toplevel(root)
    win.withdraw()
    win.overrideredirect(True)
    win.configure(bg=KEY_HEX)
    win.attributes("-topmost", True)
    info = {"win": win, "click_through": click_through, "rects": [], "styled": False, "key": None}
    _windows[str(win)] = info
    win.bind("<Destroy>", lambda e, w=win: _windows.pop(str(w), None) if e.widget is w else None, add="+")
    if IS_WINDOWS:
        win.attributes("-transparentcolor", KEY_HEX)
    else:
        # X11 only creates the real (outer) window when it's first shown: show it far off-screen,
        # cut it to nothing, then hide it again - so it never flashes up as a pink box.
        win.geometry("1x1+-32000+-32000")
        win.deiconify()
        win.update_idletasks()
        _x_shape(win, [], click_through)
        win.withdraw()
        win.geometry("")                  # back to sizing itself to its contents (stays off-screen)
        win.geometry("+-32000+-32000")
    return win


def show(win: tk.Toplevel):
    info = _windows.get(str(win))
    if win.state() == "withdrawn":
        win.deiconify()
    if info and not info["styled"]:
        win.update_idletasks()
        if IS_WINDOWS:
            # layered | toolwindow (no taskbar button) | noactivate (never steals focus) [+ transparent]
            h = _u32.GetParent(win.winfo_id())
            style = 0x80000 | 0x80 | 0x08000000 | (0x20 if info["click_through"] else 0)
            _u32.SetWindowLongW(h, -20, _u32.GetWindowLongW(h, -20) | style)
        info["styled"] = True


def keep_on_top(win: tk.Toplevel):
    """Windows keeps 'topmost' windows on top; X11 window managers may stack a newly
    focused app above unmanaged windows, so on Linux we raise ours now and then."""
    if not IS_WINDOWS:
        try:
            win.lift()
        except tk.TclError:
            pass


# ======================================================================= shapes (Linux)
def _xwins(win):
    """Tk's own window and every X window above it up to the real top-level (Tk wraps
    toplevels in a frame window; the shape has to be on the one X actually shows)."""
    from . import desktop_linux
    x = desktop_linux.desk().x
    info = _windows.get(str(win))
    if info and info.get("xwins"):
        return x, info["xwins"]
    out = []
    with x.lock:
        w = x.window(win.winfo_id())
        root_id = x.root.id
        for _ in range(4):
            out.append(w)
            parent = w.query_tree().parent
            if not parent or parent.id == root_id:
                break
            w = parent
    if info is not None:
        info["xwins"] = out
    return x, out


def _x_shape(win, rects, click_through):
    from Xlib.ext import shape
    try:
        x, ws = _xwins(win)
        with x.lock:
            for w in ws:
                w.shape_rectangles(shape.SO.Set, shape.SK.Bounding, 0, 0, 0, rects)
                w.shape_rectangles(shape.SO.Set, shape.SK.Input, 0, 0, 0, [] if click_through else rects)
            x.d.flush()
    except Exception:  # noqa: BLE001 - never let a cosmetic detail break the buddy
        pass


def set_click_through(win: tk.Toplevel, on: bool):
    """Let clicks pass through the window (e.g. while the buddy reaches for a button) or not."""
    info = _windows.get(str(win))
    if info is None or info["click_through"] == on:
        return
    info["click_through"] = on
    if IS_WINDOWS:
        try:
            h = _u32.GetParent(win.winfo_id())
            style = _u32.GetWindowLongW(h, -20)
            _u32.SetWindowLongW(h, -20, (style | 0x20) if on else (style & ~0x20))
        except (tk.TclError, OSError):
            pass
    else:
        _x_shape(win, info["rects"], on)


def image_rects(img, key=KEY_RGB) -> list[tuple[int, int, int, int]]:
    """Rectangles (x, y, w, h) covering every pixel of img that isn't the key colour.
    Identical rows are merged, so scaled-up pixel art becomes a handful of rectangles."""
    from PIL import Image, ImageChops
    rgb = img.convert("RGB")
    mask = ImageChops.difference(rgb, Image.new("RGB", rgb.size, key)).convert("L").point(lambda v: 255 if v else 0)
    w, h = mask.size
    data = mask.tobytes()
    out, prev, start = [], None, 0
    for y in range(h + 1):
        runs = tuple((m.start(), m.end()) for m in _RUN.finditer(data[y * w:(y + 1) * w])) if y < h else None
        if runs != prev:
            if prev:
                out += [(a, start, b - a, y - start) for a, b in prev]
            prev, start = runs, y
    return out


def shape_image(win: tk.Toplevel, img, key=None, ox: int = 0, oy: int = 0):
    """Cut the window to img's visible (non-KEY) pixels. `key` caches the work for repeat images.
    No-op on Windows (the colour key already does it)."""
    info = _windows.get(str(win))
    if IS_WINDOWS or info is None:
        return
    if key is not None and info["key"] == (key, ox, oy):
        return                                           # already showing this shape
    cache = info.setdefault("cache", {})
    if key is not None and key in cache:
        rects = cache[key]
    else:
        rects = image_rects(img)
        if key is not None:
            if len(cache) > 400:
                cache.clear()
            cache[key] = rects
    rects = [(x + ox, y + oy, w, h) for x, y, w, h in rects] if ox or oy else rects
    info["key"] = (key, ox, oy) if key is not None else None
    info["rects"] = rects
    _x_shape(win, rects, info["click_through"])


def shape_canvas(win: tk.Toplevel, canvas: tk.Canvas):
    """Cut the window to what's drawn on the canvas (rectangles, ovals, text, lines).
    No-op on Windows."""
    info = _windows.get(str(win))
    if IS_WINDOWS or info is None:
        return
    rects = []
    for item in canvas.find_all():
        if canvas.itemcget(item, "state") == "hidden":
            continue
        kind = canvas.type(item)
        if kind == "line":
            pts = canvas.coords(item)
            wd = max(2, int(float(canvas.itemcget(item, "width") or 1)) + 2)
            for i in range(0, len(pts) - 2, 2):
                x0, y0, x1, y1 = pts[i:i + 4]
                n = max(1, int(max(abs(x1 - x0), abs(y1 - y0)) / max(1, wd - 1)))
                for s in range(n + 1):
                    cx, cy = x0 + (x1 - x0) * s / n, y0 + (y1 - y0) * s / n
                    rects.append((int(cx - wd / 2), int(cy - wd / 2), wd, wd))
        else:
            bb = canvas.bbox(item)
            if bb:
                rects.append((bb[0], bb[1], bb[2] - bb[0], bb[3] - bb[1]))
    info["key"] = None
    info["rects"] = rects
    _x_shape(win, rects, info["click_through"])


def hit(win: tk.Toplevel, x: int, y: int) -> bool:
    """Is screen point (x, y) on one of the window's visible pixels?"""
    if IS_WINDOWS:
        try:
            h = _u32.GetAncestor(_u32.WindowFromPoint(wt.POINT(x, y)), 2)
            return h == _u32.GetParent(win.winfo_id())
        except (AttributeError, OSError, tk.TclError):
            return False
    info = _windows.get(str(win))
    if not info or win.state() == "withdrawn":
        return False
    try:
        lx, ly = x - win.winfo_rootx(), y - win.winfo_rooty()
    except tk.TclError:
        return False
    return any(rx <= lx < rx + rw and ry <= ly < ry + rh for rx, ry, rw, rh in info["rects"])


def own_rects() -> list[tuple[int, int, int, int]]:
    """Screen rectangles of our visible overlay windows (Linux; Windows asks the OS)."""
    out = []
    for info in list(_windows.values()):
        w = info["win"]
        try:
            if w.state() != "withdrawn":
                x, y = w.winfo_rootx(), w.winfo_rooty()
                out.append((x, y, x + w.winfo_width(), y + w.winfo_height()))
        except tk.TclError:
            pass
    return out


# ======================================================================= mouse & screen facts
def pointer(root) -> tuple[int, int]:
    if IS_WINDOWS:
        return root.winfo_pointerxy()
    from . import desktop_linux
    x, y, _ = desktop_linux.pointer()
    return x, y


def left_down() -> bool:
    """Is the left mouse button held down anywhere on screen? (False if we can't tell.)"""
    if IS_WINDOWS:
        return bool(_u32.GetAsyncKeyState(0x01) & 0x8000)
    from . import desktop_linux
    return bool(desktop_linux.pointer()[2])


def can_see_clicks() -> bool:
    if IS_WINDOWS:
        return True
    from . import desktop_linux
    return desktop_linux.capabilities()["click_reactions"]


def double_click_ms() -> int:
    if IS_WINDOWS:
        return _u32.GetDoubleClickTime()
    return 400


def scale_at(x, y) -> float:
    """The monitor's scaling at a point (1.0 = 100%)."""
    if IS_WINDOWS:
        try:
            mon = _u32.MonitorFromPoint(wt.POINT(int(x), int(y)), 2)               # nearest monitor
            dpi_x, dpi_y = ctypes.c_uint(), ctypes.c_uint()
            ctypes.windll.shcore.GetDpiForMonitor(mon, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y))
            return dpi_x.value / 96
        except (AttributeError, OSError):
            return 1.0
    from . import desktop_linux
    return desktop_linux.scale_at(x, y)


def set_active(on: bool):
    """The buddy is (not) on screen: Linux helpers report the mouse quickly only while he is."""
    if not IS_WINDOWS:
        from . import desktop_linux
        desktop_linux.set_fast(on)


def has_compositor() -> bool:
    """Can windows be partly transparent (-alpha)? Always on Windows and Wayland."""
    if IS_WINDOWS:
        return True
    from . import desktop_linux
    return desktop_linux.compositing()
