"""Linux implementation of richard/world.py, plus the mouse and window actions the buddy uses.

The buddy is an X11 window (tkinter), so everything here is in X11 root-window coordinates.

  X11        everything comes straight from the X server (EWMH window list, RandR monitors,
             panel struts, the pointer).
  Wayland    the buddy runs through XWayland, which can't see native Wayland windows or the
             mouse when it's over them, so a per-desktop helper fills that in:
               GNOME     a small Shell extension we ship (D-Bus)       -> windows, mouse, buttons
               KDE       a KWin script we load at runtime (it calls us) -> windows, mouse
               Hyprland  Hyprland's own socket (what hyprctl uses)      -> windows, mouse
               Sway      Sway's IPC socket (what swaymsg uses)          -> windows (no mouse API)
             The helper's coordinates are mapped onto the XWayland monitors one monitor at a
             time, so mixed scaling (e.g. a 4K laptop at 200% next to a 1080p screen) lines up.
Nothing here sends anything anywhere: it's all local IPC on your own desktop session.
"""
from __future__ import annotations

import json
import logging
import os
import socket
import struct
import threading
import time

from .world import Icon, Monitor, Win

log = logging.getLogger(__name__)

BUS_NAME = "io.github.kappinchromie.RichardBuddy"
BUS_PATH = "/io/github/kappinchromie/RichardBuddy"
GNOME_UUID = "richard-buddy@kappinchromie.github.io"


# ======================================================================= which desktop?
def session() -> str:
    """x11 | gnome | kde | hyprland | sway | wayland (some other Wayland desktop)."""
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        return "hyprland"
    if os.environ.get("SWAYSOCK"):
        return "sway"
    wayland = bool(os.environ.get("WAYLAND_DISPLAY")) or os.environ.get("XDG_SESSION_TYPE") == "wayland"
    if not wayland:
        from .overlay import _xwayland               # launched without the usual variables? ask the X server
        if not _xwayland():
            return "x11"
    desk = (os.environ.get("XDG_CURRENT_DESKTOP", "") + ":" + os.environ.get("DESKTOP_SESSION", "")).lower()
    if "gnome" in desk or "ubuntu" in desk or "pop" in desk:
        return "gnome"
    if "kde" in desk or "plasma" in desk:
        return "kde"
    return "wayland"


def _contains(a, b) -> bool:
    """Rect a fully contains rect b (and is bigger)."""
    return a[0] <= b[0] and a[1] <= b[1] and a[2] >= b[2] and a[3] >= b[3] and a != b


def _clean_monitors(rects: list) -> list:
    """Drop duplicates and 'monitors' that just span other monitors (e.g. an automatic
    whole-screen entry next to the real ones)."""
    rects = list(dict.fromkeys(rects))
    return [r for r in rects if not any(_contains(r[:4], o[:4]) for o in rects if o is not r)] or rects


# ======================================================================= the X server
class _X:
    """One shared Xlib connection (calls are serialised: tkinter, the parkour planner and
    the music thread may all ask at once)."""

    SKIP_TYPES = {"_NET_WM_WINDOW_TYPE_DOCK", "_NET_WM_WINDOW_TYPE_DESKTOP", "_NET_WM_WINDOW_TYPE_TOOLBAR",
                  "_NET_WM_WINDOW_TYPE_MENU", "_NET_WM_WINDOW_TYPE_SPLASH", "_NET_WM_WINDOW_TYPE_NOTIFICATION",
                  "_NET_WM_WINDOW_TYPE_DROPDOWN_MENU", "_NET_WM_WINDOW_TYPE_POPUP_MENU",
                  "_NET_WM_WINDOW_TYPE_TOOLTIP", "_NET_WM_WINDOW_TYPE_COMBO", "_NET_WM_WINDOW_TYPE_DND"}

    def __init__(self):
        from Xlib import X, display
        self.X = X
        self.d = display.Display()
        self.root = self.d.screen().root
        self.lock = threading.RLock()
        self._atoms: dict[str, int] = {}
        self._names: dict[int, str] = {}

    def atom(self, name: str) -> int:
        if name not in self._atoms:
            self._atoms[name] = self.d.intern_atom(name)
        return self._atoms[name]

    def atom_name(self, a: int) -> str:
        if a not in self._names:
            try:
                self._names[a] = self.d.get_atom_name(a)
            except Exception:  # noqa: BLE001
                self._names[a] = ""
        return self._names[a]

    def prop(self, win, name: str):
        try:
            r = win.get_full_property(self.atom(name), self.X.AnyPropertyType)
        except Exception:  # noqa: BLE001 - the window went away
            return None
        return None if r is None else r.value

    def window(self, wid):
        return self.d.create_resource_object("window", int(wid))

    # ---------------------------------------------------------------- monitors
    def monitor_rects(self) -> list[tuple[int, int, int, int, str]]:
        """(l, t, r, b, name) per monitor: RandR 1.5 monitors, else Xinerama, else the root."""
        with self.lock:
            # (python-xlib misreads RandR's monitor list when monitors have outputs attached,
            # so ask libXrandr itself, then fall back to RandR 1.2 CRTCs)
            out = _xrandr_monitors()
            if not out:
                try:
                    from Xlib.ext import randr
                    res = randr.get_screen_resources(self.root)
                    for crtc in res.crtcs:
                        c = randr.get_crtc_info(self.d, crtc, res.config_timestamp)
                        if c.mode and c.width and c.height:
                            name = ""
                            if c.outputs:
                                name = randr.get_output_info(self.d, c.outputs[0], res.config_timestamp).name
                            out.append((c.x, c.y, c.x + c.width, c.y + c.height, name))
                except Exception:  # noqa: BLE001
                    out = []
            if not out:
                try:
                    for s in self.d.xinerama_query_screens().screens:
                        out.append((s.x, s.y, s.x + s.width, s.y + s.height, ""))
                except Exception:  # noqa: BLE001
                    out = []
            if not out:
                g = self.root.get_geometry()
                out = [(0, 0, g.width, g.height, "")]
            return _clean_monitors(out)

    def panel_tops(self) -> list[tuple[int, int, int]]:
        """(x1, x2, y) for every panel docked at the bottom (from their EWMH struts)."""
        with self.lock:
            out = []
            root_h = self.root.get_geometry().height
            for wid in self.prop(self.root, "_NET_CLIENT_LIST") or []:
                w = self.window(wid)
                sp = self.prop(w, "_NET_WM_STRUT_PARTIAL")
                if sp is not None and len(sp) >= 12 and sp[3] > 0:
                    out.append((sp[10], sp[11] + 1, root_h - sp[3]))
                    continue
                s = self.prop(w, "_NET_WM_STRUT")
                if s is not None and len(s) >= 4 and s[3] > 0:
                    out.append((-10 ** 6, 10 ** 6, root_h - s[3]))
            return out

    # ---------------------------------------------------------------- windows
    def root_pos(self, w) -> tuple[int, int]:
        c = self.root.translate_coords(w, 0, 0)        # the window's (0,0) on the root window
        return c.x, c.y

    def rect(self, wid) -> tuple[int, int, int, int] | None:
        with self.lock:
            try:
                w = self.window(wid)
                g = w.get_geometry()
                x, y = self.root_pos(w)
                l, t, r, b = x, y, x + g.width, y + g.height
                fe = self.prop(w, "_NET_FRAME_EXTENTS")
                if fe is not None and len(fe) >= 4:
                    l, r, t, b = l - fe[0], r + fe[1], t - fe[2], b + fe[3]
                ge = self.prop(w, "_GTK_FRAME_EXTENTS")
                if ge is not None and len(ge) >= 4:
                    l, r, t, b = l + ge[0], r - ge[1], t + ge[2], b - ge[3]
                return l, t, r, b
            except Exception:  # noqa: BLE001
                return None

    def hidden(self, wid) -> bool:
        with self.lock:
            try:
                w = self.window(wid)
                if w.get_attributes().map_state != self.X.IsViewable:
                    return True
                state = self.prop(w, "_NET_WM_STATE") or []
                return self.atom("_NET_WM_STATE_HIDDEN") in state
            except Exception:  # noqa: BLE001
                return True

    def windows(self, exclude_pid: int, include_hidden: bool = False) -> list[Win]:
        with self.lock:
            ids = self.prop(self.root, "_NET_CLIENT_LIST_STACKING")
            if ids is None:
                ids = self.prop(self.root, "_NET_CLIENT_LIST") or []
            cur = self.prop(self.root, "_NET_CURRENT_DESKTOP")
            cur = cur[0] if cur is not None and len(cur) else None
            hidden_atom = self.atom("_NET_WM_STATE_HIDDEN")
            out = []
            for wid in reversed(list(ids)):                     # stacking list is bottom-to-top
                try:
                    w = self.window(wid)
                    types = self.prop(w, "_NET_WM_WINDOW_TYPE") or []
                    if any(self.atom_name(a) in self.SKIP_TYPES for a in types):
                        continue
                    if not include_hidden:
                        if hidden_atom in (self.prop(w, "_NET_WM_STATE") or []):
                            continue
                        desk = self.prop(w, "_NET_WM_DESKTOP")
                        if cur is not None and desk is not None and len(desk) and desk[0] not in (cur, 0xFFFFFFFF):
                            continue
                        if w.get_attributes().map_state != self.X.IsViewable:
                            continue
                    pid = self.prop(w, "_NET_WM_PID")
                    pid = int(pid[0]) if pid is not None and len(pid) else 0
                    if pid and pid == exclude_pid:
                        continue
                    rc = self.rect(wid) or (0, 0, 0, 0)
                    if not include_hidden and (rc[2] - rc[0] < 60 or rc[3] - rc[1] < 40):
                        continue
                    title = self.prop(w, "_NET_WM_NAME")
                    if title is None:
                        title = self.prop(w, "WM_NAME")
                    if isinstance(title, bytes):
                        title = title.decode("utf-8", "replace")
                    out.append(Win(int(wid), *rc, _exe(pid), str(title or "")))
                except Exception:  # noqa: BLE001 - windows come and go while we look
                    continue
            return out

    # ---------------------------------------------------------------- pointer, actions
    def pointer(self) -> tuple[int, int, bool]:
        with self.lock:
            p = self.root.query_pointer()
            return p.root_x, p.root_y, bool(p.mask & self.X.Button1Mask)

    def _client_message(self, wid, name: str, data: list[int]):
        from Xlib import protocol
        ev = protocol.event.ClientMessage(window=self.window(wid), client_type=self.atom(name),
                                          data=(32, (data + [0] * 5)[:5]))
        self.root.send_event(ev, event_mask=self.X.SubstructureRedirectMask | self.X.SubstructureNotifyMask)
        self.d.flush()

    def activate(self, wid):
        with self.lock:
            self._client_message(wid, "_NET_ACTIVE_WINDOW", [2, self.X.CurrentTime, 0])

    def close(self, wid):
        with self.lock:
            self._client_message(wid, "_NET_CLOSE_WINDOW", [self.X.CurrentTime, 2])

    _dpi: tuple[float, float] = (0.0, 1.0)

    def dpi_scale(self) -> float:
        """Xft.dpi / 96 (what X11 desktops use for 'scaling'), else 1. Re-read every few seconds."""
        if time.monotonic() - self._dpi[0] < 5:
            return self._dpi[1]
        self._dpi = (time.monotonic(), self._read_dpi())
        return self._dpi[1]

    def _read_dpi(self) -> float:
        with self.lock:
            try:
                res = self.prop(self.root, "RESOURCE_MANAGER")
                text = res.decode() if isinstance(res, bytes) else str(res or "")
                for line in text.splitlines():
                    if line.startswith("Xft.dpi:"):
                        return max(1.0, float(line.split(":", 1)[1]) / 96)
            except Exception:  # noqa: BLE001
                pass
            return 1.0

    def compositing(self) -> bool:
        """Is a compositor running? (needed for see-through overlays and window fading)"""
        with self.lock:
            try:
                owner = self.d.get_selection_owner(self.atom(f"_NET_WM_CM_S{self.d.get_default_screen()}"))
                return bool(owner) and owner != self.X.NONE
            except Exception:  # noqa: BLE001
                return False


def _xrandr_monitors() -> list[tuple[int, int, int, int, str]]:
    """RandR 1.5 monitors through libXrandr (what xrandr --listmonitors shows)."""
    import ctypes
    import ctypes.util

    class _Mon(ctypes.Structure):
        _fields_ = [("name", ctypes.c_ulong), ("primary", ctypes.c_int), ("automatic", ctypes.c_int),
                    ("noutput", ctypes.c_int), ("x", ctypes.c_int), ("y", ctypes.c_int),
                    ("width", ctypes.c_int), ("height", ctypes.c_int), ("mwidth", ctypes.c_int),
                    ("mheight", ctypes.c_int), ("outputs", ctypes.c_void_p)]
    try:
        xlib = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
        xr = ctypes.CDLL(ctypes.util.find_library("Xrandr") or "libXrandr.so.2")
    except OSError:
        return []
    xlib.XOpenDisplay.restype = ctypes.c_void_p
    xlib.XOpenDisplay.argtypes = [ctypes.c_char_p]
    xlib.XDefaultRootWindow.restype = ctypes.c_ulong
    xlib.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
    xlib.XGetAtomName.restype = ctypes.c_void_p
    xlib.XGetAtomName.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    xlib.XFree.argtypes = [ctypes.c_void_p]
    xlib.XCloseDisplay.argtypes = [ctypes.c_void_p]
    xr.XRRGetMonitors.restype = ctypes.POINTER(_Mon)
    xr.XRRGetMonitors.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
    xr.XRRFreeMonitors.argtypes = [ctypes.POINTER(_Mon)]
    d = xlib.XOpenDisplay(None)
    if not d:
        return []
    out = []
    try:
        n = ctypes.c_int(0)
        mons = xr.XRRGetMonitors(d, xlib.XDefaultRootWindow(d), 1, ctypes.byref(n))
        if mons:
            for i in range(n.value):
                m = mons[i]
                p = xlib.XGetAtomName(d, m.name) if m.name else None
                name = ctypes.string_at(p).decode("utf-8", "replace") if p else ""
                if p:
                    xlib.XFree(p)
                out.append((m.x, m.y, m.x + m.width, m.y + m.height, name))
            xr.XRRFreeMonitors(mons)
    except Exception:  # noqa: BLE001
        out = []
    finally:
        xlib.XCloseDisplay(d)
    return out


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


# ======================================================================= Wayland helpers
class _Helper:
    """A Wayland desktop helper. Coordinates are the compositor's (logical) layout."""
    name = ""
    has_pointer = False
    has_buttons = False

    def ready(self) -> bool:
        return True

    def state(self) -> dict:
        """{"monitors": [{l,t,r,b,work_b,name}], "windows": [{id,l,t,r,b,pid,title,app}] (topmost first)}"""
        raise NotImplementedError

    def pointer(self):
        return None

    def activate(self, wid):
        pass

    def close(self, wid):
        pass


# ---------------------------------------------------------------- GNOME (our Shell extension)
class _Gnome(_Helper):
    name = "GNOME extension"
    has_pointer = has_buttons = True

    def __init__(self):
        self.conn = None
        self.lock = threading.Lock()
        self._ok_at = 0.0

    def _call(self, method, sig=None, body=()):
        from jeepney import DBusAddress, MessageType, new_method_call
        from jeepney.io.blocking import open_dbus_connection
        with self.lock:
            if self.conn is None:
                self.conn = open_dbus_connection(bus="SESSION")
            addr = DBusAddress(BUS_PATH, bus_name=BUS_NAME, interface=BUS_NAME)
            try:
                reply = self.conn.send_and_get_reply(new_method_call(addr, method, sig, body), timeout=0.5)
            except Exception:
                self.disconnect()
                raise
            if reply.header.message_type == MessageType.error:
                raise RuntimeError(f"{method}: {reply.body}")
            return reply.body

    def disconnect(self):
        conn, self.conn = self.conn, None
        try:
            conn.close()
        except Exception:  # noqa: BLE001 - it was already gone
            pass

    def ready(self) -> bool:
        if time.monotonic() - self._ok_at < 5:
            return True
        try:
            self._call("GetPointer")
            self._ok_at = time.monotonic()
            return True
        except Exception:  # noqa: BLE001
            return False

    def state(self) -> dict:
        return json.loads(self._call("GetState")[0])

    def pointer(self):
        x, y, mods = self._call("GetPointer")
        return x, y, bool(mods & (1 << 8))               # Clutter BUTTON1_MASK

    def activate(self, wid):
        self._call("Activate", "t", (int(wid),))

    def close(self, wid):
        self._call("Close", "t", (int(wid),))


def gnome_extension_state() -> str:
    """'running' | 'installed' (needs a log out/in, or enabling) | 'missing'."""
    probe = _Gnome()
    try:
        if probe.ready():
            return "running"
    finally:
        probe.disconnect()
    base = os.path.expanduser(f"~/.local/share/gnome-shell/extensions/{GNOME_UUID}")
    return "installed" if os.path.isdir(base) else "missing"


def install_gnome_extension() -> str:
    """Copy our Shell extension into place and enable it. Returns what to tell the user."""
    import shutil
    import subprocess

    from .paths import ASSETS_DIR
    try:
        out = subprocess.run(["gnome-shell", "--version"], capture_output=True, text=True, timeout=5).stdout
        major = int("".join(ch for ch in out.split()[-1].split(".")[0] if ch.isdigit()))
    except Exception:  # noqa: BLE001
        major = 45
    src = ASSETS_DIR / "linux" / ("gnome-extension" if major >= 45 else "gnome-extension-legacy")
    dest = os.path.expanduser(f"~/.local/share/gnome-shell/extensions/{GNOME_UUID}")
    if os.path.isdir(dest):
        shutil.rmtree(dest)
    shutil.copytree(src, dest)
    subprocess.run(["gnome-extensions", "enable", GNOME_UUID], capture_output=True, timeout=10)
    # GNOME only notices new extensions at log-in (on Wayland), so also mark it enabled for next time
    try:
        cur = subprocess.run(["gsettings", "get", "org.gnome.shell", "enabled-extensions"],
                             capture_output=True, text=True, timeout=5).stdout.strip()
        items = [] if cur in ("@as []", "") else [s.strip().strip("'") for s in cur.strip("[]").split(",") if s.strip()]
        if GNOME_UUID not in items:
            items.append(GNOME_UUID)
            subprocess.run(["gsettings", "set", "org.gnome.shell", "enabled-extensions",
                            "[" + ", ".join(f"'{i}'" for i in items) + "]"], timeout=5)
    except Exception:  # noqa: BLE001
        pass
    return ("Installed. Log out and back in once, and Richard will be able to see your windows "
            "and follow your mouse everywhere.")


# ---------------------------------------------------------------- KDE Plasma (a KWin script that calls us)
class _KWin(_Helper):
    """KWin scripts can't be asked things, but they can call D-Bus. Our script calls Poll(state)
    in a loop; we answer (with any commands, like 'close window X') after a short delay, which
    also sets the pace: fast while the buddy is on screen, slow otherwise."""
    name = "KWin script"
    has_pointer = True

    def __init__(self):
        self.latest: dict | None = None
        self.at = 0.0
        self.commands: list[dict] = []
        self.cmd_lock = threading.Lock()
        self.fast = False
        self.started = False

    def start(self):
        if self.started:
            return
        self.started = True
        threading.Thread(target=self._serve, daemon=True, name="kwin-helper").start()
        threading.Thread(target=self._load_script, daemon=True, name="kwin-load").start()

    def _serve(self):
        from jeepney import HeaderFields, MessageType, new_error, new_method_return
        from jeepney.bus_messages import message_bus
        from jeepney.io.blocking import open_dbus_connection
        try:
            conn = open_dbus_connection(bus="SESSION")
            conn.send_and_get_reply(message_bus.RequestName(BUS_NAME))
        except Exception as e:  # noqa: BLE001
            log.warning("KWin helper: couldn't start the D-Bus service: %s", e)
            return
        while True:
            try:
                msg = conn.receive()
            except Exception:  # noqa: BLE001
                time.sleep(1)
                continue
            if msg.header.message_type != MessageType.method_call:
                continue
            member = msg.header.fields.get(HeaderFields.member)
            if member != "Poll":
                conn.send(new_error(msg, "org.freedesktop.DBus.Error.UnknownMethod"))
                continue
            t0 = time.monotonic()
            try:
                self.latest = json.loads(msg.body[0])
                self.at = t0
            except Exception:  # noqa: BLE001
                pass
            time.sleep(1 / 30 if self.fast else 0.5)           # this sets how often KWin reports
            with self.cmd_lock:
                cmds, self.commands = self.commands, []
            conn.send(new_method_return(msg, "s", (json.dumps(cmds),)))

    def _load_script(self):
        from jeepney import DBusAddress, MessageType, new_method_call
        from jeepney.io.blocking import open_dbus_connection

        from .paths import ASSETS_DIR
        time.sleep(0.5)                                        # let our service claim its name first
        try:
            conn = open_dbus_connection(bus="SESSION")
            scripting = DBusAddress("/Scripting", bus_name="org.kde.KWin", interface="org.kde.kwin.Scripting")
            conn.send_and_get_reply(new_method_call(scripting, "unloadScript", "s", ("richard-buddy",)))
            path = str(ASSETS_DIR / "linux" / "kwin" / "richard-buddy.js")
            r = conn.send_and_get_reply(new_method_call(scripting, "loadScript", "ss", (path, "richard-buddy")))
            sid = r.body[0] if r.body else -1
            ran = False
            for p in (f"/Scripting/Script{sid}", f"/{sid}"):     # Plasma 6 / Plasma 5 object paths
                rr = conn.send_and_get_reply(new_method_call(
                    DBusAddress(p, bus_name="org.kde.KWin", interface="org.kde.kwin.Script"), "run"))
                if rr.header.message_type != MessageType.error:
                    ran = True
                    break
            if not ran:
                conn.send_and_get_reply(new_method_call(scripting, "start"))
            conn.close()                                           # KWin keeps the script running
            log.info("KWin helper script loaded")
        except Exception as e:  # noqa: BLE001
            log.warning("KWin helper: couldn't load the script: %s", e)

    def ready(self) -> bool:
        return self.latest is not None and time.monotonic() - self.at < 3

    def state(self) -> dict:
        return self.latest or {"monitors": [], "windows": []}

    def pointer(self):
        st = self.latest or {}
        c = st.get("cursor")
        return (c[0], c[1], False) if c else None

    def _send(self, cmd):
        with self.cmd_lock:
            self.commands.append(cmd)

    def activate(self, wid):
        self._send({"activate": wid})

    def close(self, wid):
        self._send({"close": wid})


# ---------------------------------------------------------------- Hyprland
class _Hypr(_Helper):
    name = "Hyprland"
    has_pointer = True

    def _sock(self) -> str:
        sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", "")
        rt = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
        for p in (f"{rt}/hypr/{sig}/.socket.sock", f"/tmp/hypr/{sig}/.socket.sock"):
            if os.path.exists(p):
                return p
        raise FileNotFoundError("Hyprland socket")

    def _ask(self, cmd: str):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(1)
            s.connect(self._sock())
            s.sendall(cmd.encode())
            data = b""
            while chunk := s.recv(65536):
                data += chunk
        return data.decode("utf-8", "replace")

    def ready(self) -> bool:
        try:
            self._sock()
            return True
        except Exception:  # noqa: BLE001
            return False

    def state(self) -> dict:
        mons, active = [], set()
        for m in json.loads(self._ask("j/monitors")):
            if m.get("disabled"):
                continue
            w, h = m["width"] / m.get("scale", 1), m["height"] / m.get("scale", 1)
            if m.get("transform", 0) % 2:
                w, h = h, w
            res = m.get("reserved") or [0, 0, 0, 0]
            mons.append({"l": m["x"], "t": m["y"], "r": m["x"] + w, "b": m["y"] + h,
                         "work_b": m["y"] + h - res[3], "name": m.get("name", "")})
            active.add((m.get("activeWorkspace") or {}).get("id"))
            active.add((m.get("specialWorkspace") or {}).get("id"))
        wins = []
        for c in json.loads(self._ask("j/clients")):
            if not c.get("mapped", True):
                continue
            hidden = bool(c.get("hidden")) or (c.get("workspace") or {}).get("id") not in active
            (x, y), (w, h) = c["at"], c["size"]
            wins.append({"id": int(c["address"], 16), "l": x, "t": y, "r": x + w, "b": y + h, "hidden": hidden,
                         "pid": c.get("pid", 0),
                         "title": c.get("title", ""), "app": c.get("class", ""),
                         "_z": (0 if c.get("floating") or c.get("fullscreen") else 1, c.get("focusHistoryID", 99))})
        wins.sort(key=lambda w: w.pop("_z"))                   # floating above tiled, recent first
        return {"monitors": mons, "windows": wins}

    def pointer(self):
        p = json.loads(self._ask("j/cursorpos"))
        return p["x"], p["y"], False

    def activate(self, wid):
        self._ask(f"dispatch focuswindow address:0x{int(wid):x}")

    def close(self, wid):
        self._ask(f"dispatch closewindow address:0x{int(wid):x}")

    # ---- the buddy's own windows: no blur/shadow/border box around him, and kept on top
    RULES_V2 = ["noblur", "noshadow", "noborder", "norounding", "nodim", "noanim", "nofocus", "noinitialfocus"]
    RULES_NEW = ["no_blur on", "no_shadow on", "border_size 0", "rounding 0", "no_dim on", "no_anim on",
                 "no_focus on", "no_initial_focus on"]

    def setup_overlays(self, cls: str):
        """Window rules for our see-through windows (blur/shadow/border/rounding would draw a box)."""
        done = []
        for rule, new in zip(self.RULES_V2, self.RULES_NEW):
            for cmd in (f"keyword windowrulev2 {rule},class:^({cls})$",          # Hyprland up to 0.52
                        f"keyword windowrule {rule},class:^({cls})$",
                        f"keyword windowrule match:class ^({cls})$, {new}"):    # Hyprland 0.53+
                try:
                    if self._ask(cmd).strip().lower() == "ok":
                        done.append(rule)
                        break
                except Exception:  # noqa: BLE001
                    break
        log.info("Hyprland window rules for the buddy: %s", ", ".join(done) or "none accepted")
        self._ztop = True

    def raise_overlays(self, cls: str):
        """Keep our windows above the apps you open."""
        if not getattr(self, "_ztop", True):
            return
        try:
            if self._ask(f"dispatch alterzorder top,class:^({cls})$").strip().lower() != "ok":
                self._ztop = False
        except Exception:  # noqa: BLE001
            self._ztop = False


# ---------------------------------------------------------------- Sway (i3 IPC)
class _Sway(_Helper):
    name = "Sway"

    @staticmethod
    def _read(s, n: int) -> bytes:
        data = b""
        while len(data) < n:
            chunk = s.recv(n - len(data))
            if not chunk:
                raise ConnectionError("Sway closed the connection")
            data += chunk
        return data

    def _ask(self, kind: int, payload: str = ""):
        body = payload.encode()
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(1)
            s.connect(os.environ["SWAYSOCK"])
            s.sendall(b"i3-ipc" + struct.pack("=II", len(body), kind) + body)
            head = self._read(s, 14)
            n, _ = struct.unpack("=II", head[6:14])
            data = self._read(s, n)
        return json.loads(data)

    def ready(self) -> bool:
        return os.path.exists(os.environ.get("SWAYSOCK", "/nonexistent"))

    def state(self) -> dict:
        work = {w["output"]: w["rect"] for w in self._ask(1) if w.get("visible")}    # GET_WORKSPACES
        mons = []
        for o in self._ask(3):                                                        # GET_OUTPUTS
            if not o.get("active"):
                continue
            r = o["rect"]
            wr = work.get(o["name"], r)
            mons.append({"l": r["x"], "t": r["y"], "r": r["x"] + r["width"], "b": r["y"] + r["height"],
                         "work_b": wr["y"] + wr["height"], "name": o["name"]})
        floating, tiled = [], []

        def walk(node, is_float=False):
            kids = node.get("nodes", []) + node.get("floating_nodes", [])
            if node.get("pid"):
                r = node["rect"]
                (floating if is_float else tiled).append(
                    {"id": node["id"], "l": r["x"], "t": r["y"], "r": r["x"] + r["width"], "b": r["y"] + r["height"],
                     "hidden": not node.get("visible"),
                     "pid": node.get("pid", 0), "title": node.get("name") or "",
                     "app": node.get("app_id") or (node.get("window_properties") or {}).get("class", "")})
            for k in node.get("nodes", []):
                walk(k, is_float)
            for k in node.get("floating_nodes", []):
                walk(k, True)
            return kids

        walk(self._ask(4))                                                            # GET_TREE
        return {"monitors": mons, "windows": floating[::-1] + tiled}                  # last floating = on top

    def activate(self, wid):
        self._ask(0, f"[con_id={int(wid)}] focus")

    def close(self, wid):
        self._ask(0, f"[con_id={int(wid)}] kill")


# ======================================================================= helper -> X coordinates
class _Mapper:
    """Maps compositor (logical) coordinates onto XWayland's coordinates, monitor by monitor."""

    def __init__(self, comp: list[dict], xmons: list[tuple]):
        self.pairs = []
        if not comp or not xmons:
            return
        by_name = {m[4]: m for m in xmons if m[4]}
        if all(c.get("name") in by_name for c in comp):
            self.pairs = [(c, by_name[c["name"]]) for c in comp]
        else:
            cs = sorted(comp, key=lambda c: (c["l"], c["t"]))
            xs = sorted(xmons, key=lambda m: (m[0], m[1]))
            self.pairs = list(zip(cs, xs))

    def _pair(self, x, y):
        best, bd = None, 1e18
        for c, xm in self.pairs:
            d = max(c["l"] - x, 0, x - c["r"]) + max(c["t"] - y, 0, y - c["b"])
            if d < bd:
                best, bd = (c, xm), d
        return best

    def scale(self, x, y) -> float:
        p = self._pair(x, y)
        if not p:
            return 1.0
        c, xm = p
        return (xm[2] - xm[0]) / max(1.0, c["r"] - c["l"])

    def point(self, x, y) -> tuple[float, float]:
        p = self._pair(x, y)
        if not p:
            return x, y
        c, xm = p
        sx = (xm[2] - xm[0]) / max(1.0, c["r"] - c["l"])
        sy = (xm[3] - xm[1]) / max(1.0, c["b"] - c["t"])
        return xm[0] + (x - c["l"]) * sx, xm[1] + (y - c["t"]) * sy

    def rect(self, l, t, r, b) -> tuple[int, int, int, int]:
        # map both corners through the monitor the window's centre is on (windows can span two)
        p = self._pair((l + r) / 2, (t + b) / 2)
        if not p:
            return int(l), int(t), int(r), int(b)
        c, xm = p
        sx = (xm[2] - xm[0]) / max(1.0, c["r"] - c["l"])
        sy = (xm[3] - xm[1]) / max(1.0, c["b"] - c["t"])
        f = lambda v, o, xo, s: int(round(xo + (v - o) * s))  # noqa: E731
        return f(l, c["l"], xm[0], sx), f(t, c["t"], xm[1], sy), f(r, c["l"], xm[0], sx), f(b, c["t"], xm[1], sy)

    def unpoint(self, x, y) -> tuple[float, float]:
        """X -> compositor (for screenshots with grim)."""
        for c, xm in self.pairs:
            if xm[0] <= x <= xm[2] and xm[1] <= y <= xm[3]:
                sx = (c["r"] - c["l"]) / max(1, xm[2] - xm[0])
                sy = (c["b"] - c["t"]) / max(1, xm[3] - xm[1])
                return c["l"] + (x - xm[0]) * sx, c["t"] + (y - xm[1]) * sy
        return x, y


# ======================================================================= the backend in use
class _Desktop:
    def __init__(self):
        self.kind = session()
        self.x = _X()
        self.helper: _Helper | None = {"gnome": _Gnome, "kde": _KWin, "hyprland": _Hypr,
                                       "sway": _Sway}.get(self.kind, lambda: None)()
        self.lock = threading.Lock()
        self._state: tuple[float, dict | None, _Mapper | None] = (0.0, None, None)
        self._xmons: tuple[float, list] = (0.0, [])
        self.fast = False

    # -- helper state, cached briefly
    def xmons(self) -> list:
        if time.monotonic() - self._xmons[0] > 2.0:
            self._xmons = (time.monotonic(), self.x.monitor_rects())
        return self._xmons[1]

    def helper_state(self, max_age=0.25):
        """(state, mapper) from the Wayland helper, or (None, None) when there isn't one."""
        h = self.helper
        if h is None:
            return None, None
        t, st, mp = self._state
        if time.monotonic() - t < max_age:
            return st, mp
        with self.lock:
            try:
                if isinstance(h, _KWin):
                    if _kwin_allowed:
                        h.start()
                    h.fast = self.fast
                if not h.ready():
                    st = mp = None
                else:
                    st = h.state()
                    mp = _Mapper(st.get("monitors", []), self.xmons())
            except Exception as e:  # noqa: BLE001
                now = time.monotonic()
                if now - getattr(self, "_warned", 0) > 60:             # say so (once a minute, not every frame)
                    self._warned = now
                    log.warning("%s helper isn't answering: %s", h.name, e)
                st = mp = None
            self._state = (time.monotonic(), st, mp)
            return st, mp


_desk: _Desktop | None = None
_desk_lock = threading.Lock()
_kwin_allowed = False            # the KWin script is only loaded once you've said yes (Settings > Buddy)


def allow_kwin(on: bool):
    global _kwin_allowed
    _kwin_allowed = bool(on)


def desk() -> _Desktop:
    global _desk
    with _desk_lock:
        if _desk is None:
            _desk = _Desktop()
        return _desk


# ======================================================================= world.py interface
def monitors() -> list[Monitor]:
    d = desk()
    xm = d.xmons()
    st, mp = d.helper_state(1.0)
    out = []
    if st and mp and st.get("monitors"):
        for c, x in mp.pairs:                       # work areas from the helper (panels, bars)
            _, wb = mp.point(c["l"], c.get("work_b", c["b"]))
            out.append(Monitor(x[0], x[1], x[2], x[3], int(min(x[3], max(x[1] + 50, wb)))))
        if out:
            return out
    panels = d.x.panel_tops()
    for l, t, r, b, _ in xm:
        work_b = b
        for x1, x2, y in panels:
            if x1 < r and l < x2 and t + 50 < y <= b:
                work_b = min(work_b, y)
        out.append(Monitor(l, t, r, b, work_b))
    return out


def windows(exclude_pid: int | None = None, include_hidden: bool = False) -> list[Win]:
    """Visible app windows on the current desktop, topmost first. include_hidden adds
    minimized windows and ones on other desktops/workspaces (for "switch to ...")."""
    exclude_pid = os.getpid() if exclude_pid is None else exclude_pid
    d = desk()
    st, mp = d.helper_state()
    if st is not None and mp is not None:
        out = []
        for w in st.get("windows", []):
            if w.get("pid") == exclude_pid or (w.get("hidden") and not include_hidden):
                continue
            l, t, r, b = mp.rect(w["l"], w["t"], w["r"], w["b"])
            if include_hidden or (r - l >= 60 and b - t >= 40):
                out.append(Win(w["id"], l, t, r, b, (w.get("app") or _exe(w.get("pid"))).lower(), w.get("title", "")))
        return out
    return d.x.windows(exclude_pid, include_hidden)


def desktop_icons(max_age: float = 1.0) -> list[Icon]:
    return []                       # Linux desktops don't share icon positions with other apps


def own_rects() -> list[tuple[int, int, int, int]]:
    from . import overlay
    return overlay.own_rects()


def rect_of(wid) -> tuple[int, int, int, int] | None:
    d = desk()
    st, mp = d.helper_state(0.2)
    if st is not None and mp is not None:
        for w in st.get("windows", []):
            if w["id"] == wid and not w.get("hidden"):
                return mp.rect(w["l"], w["t"], w["r"], w["b"])
        return None
    return d.x.rect(wid)


def alive_rect(wid) -> tuple[int, int, int, int] | None:
    d = desk()
    if d.helper is not None and d.helper_state(0.2)[0] is not None:
        return rect_of(wid)            # the helper only lists visible windows
    if d.x.hidden(wid):
        return None
    return d.x.rect(wid)


# ======================================================================= mouse, scaling, actions
def pointer() -> tuple[int, int, bool | None]:
    """(x, y, left button down?) in X coordinates. On Wayland desktops without a mouse helper
    this is only accurate while the mouse is over one of Richard's windows (or other X apps)."""
    d = desk()
    h = d.helper
    if h is not None and h.has_pointer:
        try:
            st, mp = d.helper_state(2.0)
            if mp is not None:
                p = h.pointer()
                if p is not None:
                    x, y = mp.point(p[0], p[1])
                    return int(x), int(y), (p[2] if h.has_buttons else None)
        except Exception:  # noqa: BLE001
            pass
    x, y, btn = d.x.pointer()
    return x, y, (btn if d.kind == "x11" else None)


def set_fast(on: bool):
    """The buddy is on screen: let helpers report the mouse at animation speed."""
    desk().fast = on


def scale_at(x, y) -> float:
    """How much bigger than 'normal' things should be drawn here (monitor scaling)."""
    d = desk()
    if d.kind == "x11":
        return d.x.dpi_scale()
    st, mp = d.helper_state(2.0)
    return mp.scale(x, y) if mp is not None else 1.0


def compositing() -> bool:
    d = desk()
    return True if d.kind != "x11" else d.x.compositing()


def activate(wid) -> bool:
    d = desk()
    try:
        if d.helper is not None and d.helper_state()[0] is not None:
            d.helper.activate(wid)
        else:
            d.x.activate(wid)
        return True
    except Exception:  # noqa: BLE001
        return False


def close(wid) -> bool:
    d = desk()
    try:
        if d.helper is not None and d.helper_state()[0] is not None:
            d.helper.close(wid)
        else:
            d.x.close(wid)
        return True
    except Exception:  # noqa: BLE001
        return False


OVERLAY_CLASS = "RichardOverlay"           # window class of the buddy, flags, rope... (see overlay.py)
_overlays_set_up = False


def setup_overlays():
    """Once: desktop-specific settings for our see-through windows (Hyprland window rules)."""
    global _overlays_set_up
    if _overlays_set_up:
        return
    _overlays_set_up = True
    h = desk().helper
    if isinstance(h, _Hypr) and h.ready():
        threading.Thread(target=h.setup_overlays, args=(OVERLAY_CLASS,), daemon=True).start()


def raise_overlays():
    h = desk().helper
    if isinstance(h, _Hypr):
        h.raise_overlays(OVERLAY_CLASS)


def to_compositor(x, y) -> tuple[float, float]:
    st, mp = desk().helper_state(2.0)
    return mp.unpoint(x, y) if mp is not None else (x, y)


def diagnostics() -> str:
    """One log line about what the buddy can see here (for bug reports)."""
    try:
        d = desk()
        caps = capabilities()
        mons = monitors()
        wins = windows()
        from . import vision
        return (f"desktop: {caps['session']}, helper: {caps['helper'] or 'none'} "
                f"({'ok' if caps['helper_ready'] else 'not answering'}), monitors: "
                f"{', '.join(f'{m.r - m.l}x{m.b - m.t}@{m.l},{m.t}' for m in mons)}, windows seen: {len(wins)}, "
                f"screen reading: {'yes' if vision.available() else 'no'}, X server: "
                f"{'XWayland' if d.kind != 'x11' else 'X11'}")
    except Exception as e:  # noqa: BLE001
        return f"desktop diagnostics failed: {e}"


def capabilities() -> dict:
    """What the buddy can do on this desktop right now (shown in Settings > Buddy)."""
    d = desk()
    kind = d.kind
    helper_ok = d.helper is not None and d.helper_state(0)[0] is not None
    x11 = kind == "x11"
    return {
        "session": kind,
        "helper": d.helper.name if d.helper else "",
        "helper_ready": helper_ok,
        "windows": x11 or helper_ok,
        "mouse_everywhere": x11 or (helper_ok and d.helper.has_pointer),
        "click_reactions": x11 or (helper_ok and d.helper.has_buttons),
        "close_switch": x11 or helper_ok,
        "inside_apps": x11 or kind in ("sway", "hyprland"),
    }
