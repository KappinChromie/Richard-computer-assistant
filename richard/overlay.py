"""See-through, always-on-top little windows (the buddy, flags, ropes, game pieces) and the
mouse/screen facts the buddy needs - the same calls on Windows and Linux.

  Windows  a colour key (#ff00fe) is made see-through by Windows itself; extended window
           styles make windows click-through / never steal focus.
  Linux    X11 has no colour key, so each window is cut to the shape of its visible pixels
           with the X SHAPE extension (works with or without a compositor). Click-through =
           an empty input shape.
           On Wayland, some compositors (Hyprland, Sway...) ignore window shapes, which showed
           a black/pink box. So there, windows use a 32-bit visual with real per-pixel
           transparency: Tk paints nothing, and we put the pixels (alpha included) in ourselves.
"""
from __future__ import annotations

import os
import re
import tkinter as tk

from .paths import IS_WINDOWS

KEY_HEX, KEY_RGB = "#ff00fe", (255, 0, 254)

_windows: dict[str, dict] = {}            # our overlay windows (Linux: shapes, for hit tests)
_RUN = re.compile(rb"\xff+")
_ARGB: bool | None = None


def _argb(root) -> bool:
    """Use per-pixel transparency? (Linux on Wayland, when a 32-bit visual exists.)"""
    global _ARGB
    if _ARGB is None:
        force = os.environ.get("RICHARD_ARGB")
        if IS_WINDOWS:
            _ARGB = False
        elif force in ("0", "1"):
            _ARGB = force == "1"
        else:
            try:
                from . import desktop_linux
                wayland = desktop_linux.session() != "x11" or _xwayland()
                _ARGB = wayland and ("truecolor", 32) in root.winfo_visualsavailable()
            except Exception:  # noqa: BLE001
                _ARGB = False
        import logging
        logging.getLogger("richard.overlay").info(
            "buddy drawing: %s", "per-pixel transparency" if _ARGB else "colour key" if IS_WINDOWS else "window shape")
    return _ARGB


def _xwayland() -> bool:
    """Is our X server XWayland? (It says so itself - doesn't depend on environment variables,
    which apps started by some shells/launchers don't get.)"""
    try:
        lib, dpy, ctypes = _xlib()
        lib.XQueryExtension.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.POINTER(ctypes.c_int),
                                        ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)]
        a, b, c = ctypes.c_int(), ctypes.c_int(), ctypes.c_int()
        return bool(lib.XQueryExtension(dpy, b"XWAYLAND", ctypes.byref(a), ctypes.byref(b), ctypes.byref(c)))
    except Exception:  # noqa: BLE001
        return False

if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes as wt
    _u32 = ctypes.windll.user32


# ======================================================================= creating windows
def make(root, *, click_through: bool = False) -> tk.Toplevel:
    """A borderless, always-on-top window whose KEY_HEX pixels are see-through.
    It starts hidden: draw into it, set its shape (Linux), then show(win)."""
    argb = _argb(root)
    cls = {} if IS_WINDOWS else {"class_": "RichardOverlay"}   # so desktops can tell these windows apart
    if argb:
        # 32-bit window, no background: nothing but the pixels we put in (see _put)
        win = tk.Toplevel(root, visual="truecolor 32", colormap="new", background="", **cls)
    else:
        win = tk.Toplevel(root, **cls)
        win.configure(bg=KEY_HEX)
    if not IS_WINDOWS:
        try:
            from . import desktop_linux
            desktop_linux.setup_overlays()                  # e.g. Hyprland: no blur/shadow/border box
        except Exception:  # noqa: BLE001
            pass
    win.withdraw()
    win.overrideredirect(True)
    win.attributes("-topmost", True)
    info = {"win": win, "click_through": click_through, "rects": [], "styled": False, "key": None, "argb": argb}
    _windows[str(win)] = info
    win.bind("<Destroy>", lambda e, w=win: _free_gc(_windows.pop(str(w), {})) if e.widget is w else None, add="+")
    if argb:
        win.bind("<Expose>", lambda e, w=win: _put(w) if e.widget is w else None, add="+")
        win.bind("<Map>", lambda e, w=win: _put(w) if e.widget is w else None, add="+")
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


def canvas(win: tk.Toplevel, width: int, height: int, **kw) -> tk.Canvas:
    """The window's drawing canvas. In per-pixel-transparency mode it isn't shown (Tk would
    paint it solid); it only holds the drawing, which shape_image/shape_canvas put on screen."""
    c = tk.Canvas(win, width=width, height=height, bg=KEY_HEX, highlightthickness=0, bd=0, **kw)
    info = _windows.get(str(win))
    if info and info["argb"]:
        if "cursor" in kw:
            win.configure(cursor=kw["cursor"])
        win.geometry(f"{int(width)}x{int(height)}")
    else:
        c.pack(fill="both", expand=True)
    return c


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
        try:
            from . import desktop_linux
            desktop_linux.raise_overlays()                  # Hyprland: above the apps you open
        except Exception:  # noqa: BLE001
            pass


# ======================================================================= shapes (Linux)
def _xwins(win) -> list[int]:
    """Tk's own window and every X window above it up to the real top-level (Tk wraps
    toplevels in a frame window; the shape has to be on the one X actually shows)."""
    info = _windows.get(str(win))
    if info and info.get("xwins"):
        return info["xwins"]
    lib, dpy, ctypes = _xlib()
    out, w = [], win.winfo_id()
    for _ in range(4):
        out.append(w)
        root, parent = ctypes.c_ulong(), ctypes.c_ulong()
        kids, n = ctypes.c_void_p(), ctypes.c_uint()
        if not lib.XQueryTree(dpy, w, ctypes.byref(root), ctypes.byref(parent), ctypes.byref(kids), ctypes.byref(n)):
            break
        if kids.value:
            lib.XFree(kids)
        if not parent.value or parent.value == root.value:
            break
        w = parent.value
    if info is not None:
        info["xwins"] = out
    return out


def _x_shape(win, rects, click_through):
    """Set the window's shape: what's visible (only without per-pixel transparency - there,
    XWayland would paint everything outside the shape black) and what takes the mouse."""
    info = _windows.get(str(win))
    try:
        lib, dpy, ctypes = _xlib()
        ext = _xext()
        arr = (_XRect * max(1, len(rects)))(*[_XRect(int(x), int(y), max(0, int(w)), max(0, int(h)))
                                               for x, y, w, h in rects])
        for w in _xwins(win):
            if not (info and info["argb"]):
                ext.XShapeCombineRectangles(dpy, w, 0, 0, 0, arr, len(rects), 0, 0)      # 0 = Bounding, Set
            if click_through:
                ext.XShapeCombineRectangles(dpy, w, 2, 0, 0, arr, 0, 0, 0)               # 2 = Input: nothing
            else:
                ext.XShapeCombineRectangles(dpy, w, 2, 0, 0, arr, len(rects), 0, 0)      # Input: his pixels
        lib.XFlush(dpy)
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
    if info["argb"]:
        _paint(win, img, key, ox, oy)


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
    if info["argb"]:
        _paint(win, _render_canvas(win, canvas))


# ======================================================================= per-pixel transparency (Linux, Wayland)
def _render_canvas(win, canvas):
    """Draw the canvas's lines/rectangles/ovals into a transparent image (Tk can't show it)."""
    from PIL import Image, ImageDraw
    w, h = int(float(canvas.cget("width"))), int(float(canvas.cget("height")))
    img = Image.new("RGBA", (max(1, w), max(1, h)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    def rgba(color):
        if not color:
            return None
        r, g, b = win.winfo_rgb(color)
        return r >> 8, g >> 8, b >> 8, 255
    for item in canvas.find_all():
        if canvas.itemcget(item, "state") == "hidden":
            continue
        kind, xy = canvas.type(item), [float(v) for v in canvas.coords(item)]
        width = max(1, int(float(canvas.itemcget(item, "width") or 1)))
        if kind == "line" and len(xy) >= 4:
            d.line(xy, fill=rgba(canvas.itemcget(item, "fill")), width=width)
        elif kind in ("rectangle", "oval") and len(xy) == 4:
            box = [min(xy[0], xy[2]), min(xy[1], xy[3]), max(xy[0], xy[2]), max(xy[1], xy[3])]
            fn = d.rectangle if kind == "rectangle" else d.ellipse
            fn(box, fill=rgba(canvas.itemcget(item, "fill")), outline=rgba(canvas.itemcget(item, "outline")),
               width=width)
    return img


_x11 = None


def _xlib():
    """libX11 through ctypes (the same library and connection type Tk uses)."""
    global _x11
    if _x11 is None:
        import ctypes
        import ctypes.util
        lib = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
        lib.XOpenDisplay.restype = ctypes.c_void_p
        lib.XOpenDisplay.argtypes = [ctypes.c_char_p]
        lib.XCreateGC.restype = ctypes.c_void_p
        lib.XCreateGC.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_void_p]
        lib.XGetWindowAttributes.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p]
        lib.XCreateImage.restype = ctypes.c_void_p
        lib.XCreateImage.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_int,
                                     ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_int, ctypes.c_int]
        lib.XPutImage.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint]
        lib.XFree.argtypes = [ctypes.c_void_p]
        lib.XFlush.argtypes = [ctypes.c_void_p]
        lib.XQueryTree.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong),
                                   ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_void_p),
                                   ctypes.POINTER(ctypes.c_uint)]
        lib.XFreeGC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        dpy = lib.XOpenDisplay(None)
        if not dpy:
            raise RuntimeError("can't connect to the display")
        _x11 = (lib, dpy, ctypes)
    return _x11


try:
    import ctypes as _ct

    class _XRect(_ct.Structure):
        _fields_ = [("x", _ct.c_short), ("y", _ct.c_short), ("width", _ct.c_ushort), ("height", _ct.c_ushort)]
except Exception:  # noqa: BLE001
    _XRect = None

_xext_lib = None


def _xext():
    """libXext (the SHAPE extension), on the same kind of connection Tk uses."""
    global _xext_lib
    if _xext_lib is None:
        import ctypes
        import ctypes.util
        lib = ctypes.CDLL(ctypes.util.find_library("Xext") or "libXext.so.6")
        lib.XShapeCombineRectangles.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int,
                                                ctypes.c_int, ctypes.POINTER(_XRect), ctypes.c_int, ctypes.c_int,
                                                ctypes.c_int]
        _xext_lib = lib
    return _xext_lib


def _paint(win, img, key=None, ox=0, oy=0):
    """Show img (RGBA, or RGB with KEY_RGB as see-through) in the window, with real transparency."""
    from PIL import Image
    info = _windows.get(str(win))
    if info is None:
        return
    cache = info.setdefault("px", {})
    data = cache.get(key) if key is not None else None
    if data is None:
        if img.mode == "RGBA":
            rgba = img
        else:                                                       # key colour -> fully transparent
            from PIL import ImageChops
            rgb = img.convert("RGB")
            alpha = ImageChops.difference(rgb, Image.new("RGB", rgb.size, KEY_RGB)).convert("L")
            rgba = rgb.convert("RGBA")
            rgba.putalpha(alpha.point(lambda v: 255 if v else 0))
        r, g, b, a = rgba.split()
        # premultiplied BGRA (pixels are fully opaque or fully clear, so just clear the colour too)
        zero = Image.new("L", rgba.size, 0)
        r, g, b = (Image.composite(c, zero, a) for c in (r, g, b))
        data = (Image.merge("RGBA", (b, g, r, a)).tobytes(), rgba.size)
        if key is not None:
            if len(cache) > 400:
                cache.clear()
            cache[key] = data
    w, h = data[1]
    size = (w + ox, h + oy)
    if info.get("size") != size:
        info["size"] = size
        win.geometry(f"{size[0]}x{size[1]}")
    info["last"] = (data[0], w, h, ox, oy)
    _put(win)


def _free_gc(info):
    """Give a window's drawing context back to the display server."""
    gc = info.pop("gc", None)
    if gc and _x11:
        _x11[0].XFreeGC(_x11[1], gc)


def _put(win):
    info = _windows.get(str(win))
    if not info or not info.get("last"):
        return
    try:
        lib, dpy, ctypes = _xlib()
        wid = win.winfo_id()
        if info.get("gc_for") != wid:
            attrs = (ctypes.c_byte * 256)()
            if not lib.XGetWindowAttributes(dpy, wid, attrs):
                return
            _free_gc(info)
            info["visual"] = ctypes.c_void_p.from_buffer(attrs, 24).value     # XWindowAttributes.visual
            info["gc"] = lib.XCreateGC(dpy, wid, 0, None)
            info["gc_for"] = wid
        buf, w, h, ox, oy = info["last"]
        cbuf = ctypes.create_string_buffer(buf, len(buf))
        ximg = lib.XCreateImage(dpy, info["visual"], 32, 2, 0, cbuf, w, h, 32, 0)    # 2 = ZPixmap
        if not ximg:
            return
        lib.XPutImage(dpy, wid, info["gc"], ximg, 0, 0, ox, oy, w, h)
        ctypes.c_void_p.from_address(ximg + 16).value = None       # the pixels are ours: free only the header
        lib.XFree(ximg)
        lib.XFlush(dpy)
    except Exception:  # noqa: BLE001 - never let a cosmetic detail break the buddy
        pass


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
