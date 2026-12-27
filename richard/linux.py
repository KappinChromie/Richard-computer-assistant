"""Linux helpers. Each one uses whatever the system has (and says so if nothing is available).

Works across Ubuntu/Debian/Mint/Arch, X11 and Wayland, GNOME/KDE/Cinnamon/XFCE/wlroots.
"""
import configparser
import fcntl
import glob
import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

from . import paths


def has(cmd: str) -> bool:
    return shutil.which(cmd) is not None


def run(args: list[str], input_text: str | None = None, timeout: float = 8) -> str:
    r = subprocess.run(args, input=input_text, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout or f"{args[0]} failed").strip()[:200])
    return r.stdout


def wayland() -> bool:
    return bool(os.environ.get("WAYLAND_DISPLAY")) or os.environ.get("XDG_SESSION_TYPE") == "wayland"


def desktop() -> str:
    """gnome | kde | cinnamon | xfce | mate | hyprland | sway | other"""
    d = (os.environ.get("XDG_CURRENT_DESKTOP", "") + ":" + os.environ.get("DESKTOP_SESSION", "")).lower()
    for name in ("cinnamon", "gnome", "kde", "xfce", "mate", "hyprland", "sway", "budgie", "lxqt"):
        if name in d:
            return name
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        return "hyprland"
    if os.environ.get("SWAYSOCK"):
        return "sway"
    return "other"


# ------------------------------------------------------------------ single instance
_lock_fh = None


def single_instance() -> bool:
    global _lock_fh
    lock = Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp") / f"richard-{os.getuid()}.lock"
    _lock_fh = open(lock, "w")
    try:
        fcntl.flock(_lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def stop_process(p):
    """Stop a helper program we started, and clean up after it (no zombie left behind)."""
    if p is None:
        return
    try:
        p.terminate()
        try:
            p.wait(timeout=1)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait(timeout=2)
    except (OSError, subprocess.SubprocessError):
        pass
    for f in (p.stdout, p.stderr, p.stdin):
        if f:
            f.close()


# ------------------------------------------------------------------ clipboard + typing
def clipboard_get() -> str:
    if wayland() and has("wl-paste"):
        try:
            return run(["wl-paste", "--no-newline"])
        except RuntimeError as e:
            if "nothing is copied" in str(e).lower() or "no suitable type" in str(e).lower():
                return ""                                  # empty, or a picture: no text
            raise
    if has("xclip"):
        return run(["xclip", "-selection", "clipboard", "-o"])
    if has("xsel"):
        return run(["xsel", "--clipboard", "--output"])
    raise RuntimeError("install wl-clipboard (Wayland) or xclip (X11) for clipboard support")


def clipboard_set(text: str):
    if wayland() and has("wl-copy"):
        subprocess.run(["wl-copy"], input=text, text=True, timeout=5)
    elif has("xclip"):
        subprocess.run(["xclip", "-selection", "clipboard"], input=text, text=True, timeout=5)
    elif has("xsel"):
        subprocess.run(["xsel", "--clipboard", "--input"], input=text, text=True, timeout=5)
    else:
        raise RuntimeError("install wl-clipboard (Wayland) or xclip (X11) for clipboard support")


def clipboard_available() -> bool:
    return (wayland() and has("wl-paste")) or has("xclip") or has("xsel")


def _ydotool_ready() -> bool:
    return has("ydotool") and any(os.path.exists(p) for p in (
        os.environ.get("YDOTOOL_SOCKET", ""), "/tmp/.ydotool_socket",
        f"/run/user/{os.getuid()}/.ydotool_socket"))


def typing_tool() -> list[str] | None:
    """The command that types into the focused window (None = none available)."""
    if not wayland():
        return ["xdotool", "type", "--delay", "8", "--"] if has("xdotool") else None
    # Wayland: xdotool would only reach X11 apps, so try the Wayland ways first
    if desktop() != "gnome" and has("wtype"):                   # Hyprland, Sway, KDE, ... (not GNOME)
        return ["wtype", "--"]
    if _ydotool_ready():
        return ["ydotool", "type", "--"]
    return None


def can_type() -> bool:
    return typing_tool() is not None or (desktop() == "hyprland" and (has("wl-copy") or has("xclip"))) or \
        (has("xdotool") and bool(os.environ.get("DISPLAY")))


def type_text(text: str):
    tool = typing_tool()
    if tool:
        try:
            run(tool + [text], timeout=30)
            return
        except Exception:  # noqa: BLE001 - e.g. wtype on a desktop without a virtual keyboard
            if not wayland():
                raise
    if desktop() == "hyprland" and (has("wl-copy") or has("xclip")):
        return _hyprland_paste(text)
    if has("xdotool") and os.environ.get("DISPLAY"):           # last resort: reaches X11 apps only
        run(["xdotool", "type", "--delay", "8", "--", text], timeout=30)
        return
    raise RuntimeError("no way to type here: install wtype (Hyprland/Sway/KDE), ydotool, or xdotool (X11)")


def _hyprland_paste(text: str):
    """Hyprland without wtype: put the text on the clipboard and have Hyprland press Ctrl+V in the
    focused window (terminals get Ctrl+Shift+V). The old clipboard comes back afterwards."""
    import time

    from . import desktop_linux
    h = desktop_linux.desk().helper
    if not hasattr(h, "_ask"):
        raise RuntimeError("can't reach Hyprland to paste (install wtype for typing)")
    try:
        old = clipboard_get()
    except Exception:  # noqa: BLE001
        old = None
    clipboard_set(text)
    time.sleep(0.15)
    active = {}
    try:
        active = json.loads(h._ask("j/activewindow") or "{}")
    except Exception:  # noqa: BLE001
        pass
    terminal = any(t in str(active.get("class", "")).lower() for t in
                   ("kitty", "alacritty", "foot", "wezterm", "konsole", "terminal", "ghostty", "xterm"))
    h._ask("dispatch sendshortcut " + ("CTRL SHIFT, V," if terminal else "CTRL, V,") + " activewindow")
    if old is not None:
        time.sleep(0.4)
        clipboard_set(old)


# ------------------------------------------------------------------ apps (.desktop files)
APP_DIRS = ["/usr/share/applications", "/usr/local/share/applications", "~/.local/share/applications",
            "/var/lib/flatpak/exports/share/applications", "~/.local/share/flatpak/exports/share/applications",
            "/var/lib/snapd/desktop/applications"]


def list_apps() -> dict[str, tuple[str, str]]:
    """{lowercase name: (desktop-file id, Exec line)} for apps shown in menus."""
    apps = {}
    for d in APP_DIRS:
        base = os.path.expanduser(d)
        # sub-folders too: Wine, Bottles, Lutris and Steam put Windows programs and games in there
        for f in glob.glob(os.path.join(base, "**", "*.desktop"), recursive=True):
            cp = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                cp.read(f, encoding="utf-8")
                e = cp["Desktop Entry"]
            except (configparser.Error, KeyError, UnicodeDecodeError):
                continue
            if e.get("NoDisplay", "false").lower() == "true" or e.get("Type", "Application") != "Application":
                continue
            name = e.get("Name", "").strip()
            if name:
                # the desktop-file ID: path inside the folder, with "/" -> "-" (what gtk-launch wants)
                desktop_id = os.path.relpath(f, base).replace(os.sep, "-")
                apps.setdefault(name.lower(), (desktop_id, e.get("Exec", "")))
    return apps


def launch_app(desktop_id: str, exec_line: str):
    if has("gtk-launch"):
        p = subprocess.run(["gtk-launch", desktop_id[:-8]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=10)
        if p.returncode == 0:
            return
    cmd = re.sub(r"%[fFuUdDnNickvm]", "", exec_line).strip()
    subprocess.Popen(shlex.split(cmd), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


# ------------------------------------------------------------------ Windows programs (Wine)
def wine_prefixes() -> list[str]:
    """Wine "bottles" on this PC: the default one, Bottles, Lutris and PlayOnLinux style folders."""
    home = os.path.expanduser("~")
    cands = [f"{home}/.wine"] + glob.glob(f"{home}/.local/share/wineprefixes/*") + \
        glob.glob(f"{home}/.local/share/bottles/bottles/*") + \
        glob.glob(f"{home}/.var/app/com.usebottles.bottles/data/bottles/bottles/*") + \
        glob.glob(f"{home}/Games/*") + glob.glob(f"{home}/.PlayOnLinux/wineprefix/*")
    return [p for p in cands if os.path.isdir(os.path.join(p, "drive_c"))]


def find_windows_program(name: str) -> tuple[str, str] | None:
    """(wine prefix, .exe path) for a Windows program installed under Wine, matched by name."""
    import difflib
    q = re.sub(r"[^a-z0-9]", "", name.lower())
    if len(q) < 2:
        return None
    best, best_score = None, 0.0
    skip = re.compile(r"unins|setup|install|update|crash|helper|redist|vcredist|dxsetup", re.I)
    for prefix in wine_prefixes():
        for sub in ("Program Files", "Program Files (x86)", "users/*/AppData/Local"):
            for exe in glob.glob(os.path.join(prefix, "drive_c", sub, "*", "**", "*.exe"), recursive=True)[:3000]:
                stem = os.path.basename(exe)[:-4]
                if skip.search(stem):
                    continue
                folder = os.path.basename(os.path.dirname(exe))
                for label in (stem, folder):
                    s = re.sub(r"[^a-z0-9]", "", label.lower())
                    score = 1.0 if s == q else 0.9 if q in s or s in q else \
                        difflib.SequenceMatcher(None, q, s).ratio()
                    if score > best_score:
                        best, best_score = (prefix, exe), score
    return best if best_score >= 0.75 else None


def run_windows_program(prefix: str, exe: str):
    if not has("wine"):
        raise RuntimeError("Wine isn't installed (needed for Windows programs)")
    env = dict(os.environ, WINEPREFIX=prefix)
    subprocess.Popen(["wine", exe], env=env, cwd=os.path.dirname(exe), stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


# (windows: see richard/desktop_linux.py)


# ------------------------------------------------------------------ volume (PipeWire / PulseAudio)
def volume_get() -> tuple[int, bool]:
    if has("wpctl"):
        s = run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
        m = re.search(r"([\d.]+)", s)
        if not m:
            raise RuntimeError("no speakers or headphones found")
        return round(float(m.group(1)) * 100), "MUTED" in s
    s = run(["pactl", "get-sink-volume", "@DEFAULT_SINK@"])
    m = re.search(r"(\d+)%", s)
    if not m:
        raise RuntimeError("no speakers or headphones found")
    vol = int(m.group(1))
    mute = "yes" in run(["pactl", "get-sink-mute", "@DEFAULT_SINK@"]).lower()
    return vol, mute


def volume_set(percent: int):
    percent = max(0, min(100, percent))
    if has("wpctl"):
        run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0"])
        run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{percent / 100:.2f}"])
    else:
        run(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "0"])
        run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{percent}%"])


def volume_available() -> bool:
    return has("wpctl") or has("pactl")


def mute_toggle():
    if has("wpctl"):
        run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"])
    else:
        run(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle"])


# ------------------------------------------------------------------ per-app volume (PulseAudio / PipeWire)
def app_streams() -> list[dict]:
    """Apps playing sound right now: [{index, name, binary, volume, muted}] (like pavucontrol's list)."""
    import json
    out = []
    try:
        data = json.loads(run(["pactl", "-f", "json", "list", "sink-inputs"]) or "[]")
    except ValueError:
        data = []
    for s in data:
        props = s.get("properties") or {}
        vols = [int(str(c.get("value_percent", "0")).rstrip("%") or 0) for c in (s.get("volume") or {}).values()]
        out.append({"index": int(s["index"]), "name": props.get("application.name", ""),
                    "binary": props.get("application.process.binary", ""),
                    "volume": round(sum(vols) / len(vols)) if vols else 100, "muted": bool(s.get("mute"))})
    return out


def app_volume_set(index: int, percent: int):
    run(["pactl", "set-sink-input-volume", str(index), f"{max(0, min(100, percent))}%"])


def app_mute(index: int, mute: bool):
    run(["pactl", "set-sink-input-mute", str(index), "1" if mute else "0"])


# ------------------------------------------------------------------ media players (MPRIS)
def media(action: str):
    """play_pause | next | previous | stop"""
    if action == "mute_toggle":
        return mute_toggle()
    if has("playerctl"):
        run(["playerctl", {"play_pause": "play-pause", "next": "next", "previous": "previous", "stop": "stop"}[action]])
        return
    if has("gdbus"):
        names = run(["gdbus", "call", "--session", "--dest", "org.freedesktop.DBus", "--object-path",
                     "/org/freedesktop/DBus", "--method", "org.freedesktop.DBus.ListNames"])
        players = re.findall(r"'(org\.mpris\.MediaPlayer2\.[^']+)'", names)
        if not players:
            raise RuntimeError("no media player is running")
        method = {"play_pause": "PlayPause", "next": "Next", "previous": "Previous", "stop": "Stop"}[action]
        run(["gdbus", "call", "--session", "--dest", players[0], "--object-path", "/org/mpris/MediaPlayer2",
             "--method", f"org.mpris.MediaPlayer2.Player.{method}"])
        return
    raise RuntimeError("install playerctl for media controls")


def media_available() -> bool:
    return has("playerctl") or has("gdbus")


# ------------------------------------------------------------------ folders, trash, screenshots
def user_dir(kind: str) -> Path | None:
    """kind: DESKTOP DOWNLOAD DOCUMENTS PICTURES MUSIC VIDEOS"""
    if has("xdg-user-dir"):
        try:
            p = Path(run(["xdg-user-dir", kind]).strip())
            if p.is_dir() and p != Path.home():
                return p
        except Exception:  # noqa: BLE001
            pass
    guess = Path.home() / {"DOWNLOAD": "Downloads"}.get(kind, kind.title())
    return guess if guess.is_dir() else None


def trash_count() -> tuple[int, int]:
    d = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "Trash" / "files"
    items = list(d.iterdir()) if d.is_dir() else []
    size = 0
    for p in items:
        try:
            size += sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.is_dir() else p.stat().st_size
        except OSError:
            pass
    return len(items), size


def trash_empty():
    if has("gio"):
        run(["gio", "trash", "--empty"], timeout=60)
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "Trash"
        for sub in ("files", "info"):
            shutil.rmtree(base / sub, ignore_errors=True)
            (base / sub).mkdir(parents=True, exist_ok=True)


def screenshot(path: str) -> bool:
    """Save a screenshot. X11: Pillow. Wayland: the desktop's own tool, or the desktop portal
    (the standard screenshot service every modern Wayland desktop has: GNOME, KDE, Hyprland...)."""
    if not wayland():
        from PIL import ImageGrab
        ImageGrab.grab(xdisplay=None).save(path)
        return True
    for cmd in (["grim", path], ["gnome-screenshot", "-f", path], ["spectacle", "-b", "-n", "-f", "-o", path],
                ["xfce4-screenshooter", "-f", "-s", path]):
        if has(cmd[0]):
            try:
                run(cmd, timeout=15)
                if os.path.exists(path):
                    return True
            except Exception:  # noqa: BLE001
                continue
    return portal_screenshot(path)


_PORTAL = "org.freedesktop.portal.Desktop"


def portal_available() -> bool:
    """Is the desktop portal there (running, or startable on demand)?"""
    try:
        from jeepney import DBusAddress, new_method_call
        from jeepney.io.blocking import open_dbus_connection
        bus = DBusAddress("/org/freedesktop/DBus", bus_name="org.freedesktop.DBus", interface="org.freedesktop.DBus")
        with open_dbus_connection(bus="SESSION") as conn:
            if conn.send_and_get_reply(new_method_call(bus, "NameHasOwner", "s", (_PORTAL,)), timeout=2).body[0]:
                return True
            names = conn.send_and_get_reply(new_method_call(bus, "ListActivatableNames"), timeout=2).body[0]
            return _PORTAL in names
    except Exception:  # noqa: BLE001
        return False


def portal_screenshot(path: str, timeout: float = 30) -> bool:
    """Screenshot through the desktop portal, non-interactively. (GNOME may ask once for permission.)"""
    import secrets
    import shutil
    import urllib.parse
    try:
        from jeepney import DBusAddress, MatchRule, message_bus, new_method_call
        from jeepney.io.blocking import open_dbus_connection
        with open_dbus_connection(bus="SESSION") as conn:
            token = "richard" + secrets.token_hex(6)
            sender = conn.unique_name[1:].replace(".", "_")
            handle = f"/org/freedesktop/portal/desktop/request/{sender}/{token}"
            rule = MatchRule(type="signal", interface="org.freedesktop.portal.Request", member="Response", path=handle)
            conn.send_and_get_reply(message_bus.AddMatch(rule), timeout=5)
            with conn.filter(rule) as queue:
                portal = DBusAddress("/org/freedesktop/portal/desktop", bus_name=_PORTAL,
                                     interface="org.freedesktop.portal.Screenshot")
                conn.send_and_get_reply(new_method_call(portal, "Screenshot", "sa{sv}", (
                    "", {"handle_token": ("s", token), "interactive": ("b", False)})), timeout=10)
                resp = conn.recv_until_filtered(queue, timeout=timeout)
        code, results = resp.body
        if code != 0 or "uri" not in results:
            return False
        src = urllib.parse.unquote(urllib.parse.urlparse(results["uri"][1]).path)
        shutil.copyfile(src, path)
        if "/Pictures/" in src or "/Screenshots/" in src:       # don't leave copies in your Pictures
            try:
                os.remove(src)
            except OSError:
                pass
        return True
    except Exception:  # noqa: BLE001
        return False


# ------------------------------------------------------------------ appearance + settings
def dark_mode(on: bool | None) -> str:
    """Set dark mode (on=None: just report). Returns 'on'/'off'."""
    de = desktop()
    if de in ("gnome", "budgie", "other") and has("gsettings"):
        key = ("org.gnome.desktop.interface", "color-scheme")
        if on is not None:
            run(["gsettings", "set", *key, "prefer-dark" if on else "default"])
            return "on" if on else "off"
        return "on" if "dark" in run(["gsettings", "get", *key]) else "off"
    if de == "cinnamon" and has("gsettings"):
        key = ("org.cinnamon.desktop.interface", "gtk-theme")
        cur = run(["gsettings", "get", *key]).strip().strip("'")
        if on is not None:
            base = re.sub(r"-[Dd]ark.*$", "", cur)
            run(["gsettings", "set", *key, base + "-Dark" if on else base])
            run(["gsettings", "set", "org.x.apps.portal", "color-scheme", "prefer-dark" if on else "default"])
            return "on" if on else "off"
        return "on" if "dark" in cur.lower() else "off"
    if de == "kde" and has("plasma-apply-colorscheme"):
        if on is not None:
            run(["plasma-apply-colorscheme", "BreezeDark" if on else "BreezeLight"])
            return "on" if on else "off"
        return "unknown"
    raise RuntimeError(f"dark mode switching isn't supported on this desktop ({de}) yet")


SETTINGS_APPS = {
    "gnome": ("gnome-control-center", {"night light": "display", "display": "display", "sound": "sound",
                                       "bluetooth": "bluetooth", "wifi": "wifi", "network": "network",
                                       "notifications": "notifications", "power": "power", "battery": "power",
                                       "mouse": "mouse", "keyboard": "keyboard", "background": "background",
                                       "privacy": "privacy", "about": "system", "date and time": "system",
                                       "printers": "printers", "apps": "applications", "settings": ""}),
    "kde": ("systemsettings", {"display": "kcm_kscreen", "night light": "kcm_nightlight", "sound": "kcm_pulseaudio",
                               "bluetooth": "kcm_bluetooth", "wifi": "kcm_networkmanagement",
                               "network": "kcm_networkmanagement", "notifications": "kcm_notifications",
                               "power": "kcm_powerdevilprofilesconfig", "mouse": "kcm_mouse",
                               "keyboard": "kcm_keyboard", "background": "kcm_wallpaper", "about": "kcm_about-distro",
                               "settings": ""}),
    "cinnamon": ("cinnamon-settings", {"display": "display", "night light": "nightlight", "sound": "sound",
                                       "bluetooth": "blueman", "network": "network", "wifi": "network",
                                       "notifications": "notifications", "power": "power", "mouse": "mouse",
                                       "keyboard": "keyboard", "background": "backgrounds", "about": "info",
                                       "settings": ""}),
}


def open_settings_page(page: str) -> str:
    de = desktop()
    if de not in SETTINGS_APPS or not has(SETTINGS_APPS[de][0]):
        raise RuntimeError("opening settings pages isn't supported on this desktop yet")
    app, pages = SETTINGS_APPS[de]
    import difflib
    key = page.lower().strip()
    if key not in pages:
        m = difflib.get_close_matches(key, list(pages), n=1, cutoff=0.5)
        if not m:
            raise RuntimeError(f"no settings page called {page}. Options: {', '.join(pages)}")
        key = m[0]
    subprocess.Popen([app] + ([pages[key]] if pages[key] else []), stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)
    return key


# ------------------------------------------------------------------ autostart + app menu entry
AUTOSTART = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / "richard.desktop"
MENU_ENTRY = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "applications" / "richard.desktop"


def _desktop_entry(extra_args: str = "") -> str:
    from .icon import ensure_png
    from .platform_util import launch_command
    cmd = " ".join(shlex.quote(a) for a in launch_command()) + (" " + extra_args if extra_args else "")
    return ("[Desktop Entry]\nType=Application\nName=Richard\nComment=Voice assistant with a desktop buddy\n"
            f"Exec={cmd}\nIcon={ensure_png()}\nTerminal=false\nCategories=Utility;\nStartupWMClass=Richard\n")


def autostart_enabled() -> bool:
    return AUTOSTART.exists()


def set_autostart(on: bool):
    if on:
        AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
        AUTOSTART.write_text(_desktop_entry("--minimized"), encoding="utf-8")
    else:
        AUTOSTART.unlink(missing_ok=True)


def install_menu_entry():
    """Put Richard in the app menu (so the AppImage shows up like a normal app)."""
    MENU_ENTRY.parent.mkdir(parents=True, exist_ok=True)
    MENU_ENTRY.write_text(_desktop_entry(), encoding="utf-8")
    if AUTOSTART.exists():                                      # keep autostart pointing at this copy
        set_autostart(True)
