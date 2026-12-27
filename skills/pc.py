"""PC status, screenshots, seeing the screen, dark mode, settings pages."""
import base64
import ctypes
import io
import os
import tempfile
import time
from datetime import datetime
from typing import Annotated, Literal

from richard import gemini
from richard.paths import IS_WINDOWS
from richard.tools import tool

if IS_WINDOWS:
    import winreg

    from richard.winutil import known_folder
else:
    from richard import linux

    def known_folder(name):
        return linux.user_dir("PICTURES") if name == "pictures" else None


@tool
def system_status(detail: Literal["summary", "top_processes"] = "summary") -> str:
    """CPU, memory, disk and battery usage; 'top_processes' also lists what's using the most."""
    import psutil
    cpu = psutil.cpu_percent(interval=0.5)
    mem = psutil.virtual_memory()
    out = [f"CPU {cpu:.0f}%", f"RAM {mem.percent:.0f}% used ({mem.used / 2**30:.1f} of {mem.total / 2**30:.0f} GB)"]
    bat = psutil.sensors_battery()
    if bat:
        out.append(f"battery {bat.percent:.0f}%{' charging' if bat.power_plugged else ''}")
    for part in psutil.disk_partitions():
        real = "fixed" in part.opts if IS_WINDOWS else (
            part.device.startswith("/dev/") and not part.device.startswith("/dev/loop")
            and part.mountpoint in ("/", "/home") or part.mountpoint.startswith(("/media/", "/mnt/", "/run/media/")))
        if real:
            try:
                u = psutil.disk_usage(part.mountpoint)
                label = f"{part.mountpoint[0]} drive" if IS_WINDOWS else f"{part.mountpoint} disk"
                out.append(f"{label} {u.free / 2**30:.0f} GB free of {u.total / 2**30:.0f}")
            except OSError:
                pass
    if detail == "top_processes":
        procs = {}
        for p in psutil.process_iter(["name"]):
            try:
                p.cpu_percent(None)
                procs[p.pid] = p
            except psutil.Error:
                pass
        time.sleep(1)
        usage: dict[str, list[float]] = {}
        for p in procs.values():
            try:
                n = p.info["name"] or "?"
                u = usage.setdefault(n, [0.0, 0.0])
                u[0] += p.cpu_percent(None) / psutil.cpu_count()
                u[1] += p.memory_info().rss / 2**20
            except psutil.Error:
                pass
        top_cpu = sorted(usage.items(), key=lambda kv: -kv[1][0])[:5]
        top_mem = sorted(usage.items(), key=lambda kv: -kv[1][1])[:5]
        out.append("top CPU: " + ", ".join(f"{n} {v[0]:.0f}%" for n, v in top_cpu))
        out.append("top memory: " + ", ".join(f"{n} {v[1]:.0f} MB" for n, v in top_mem))
    return "; ".join(out)


def _grab(all_screens=True):
    from PIL import Image, ImageGrab
    if IS_WINDOWS:
        return ImageGrab.grab(all_screens=all_screens)
    with tempfile.TemporaryDirectory(prefix="richard-") as folder:        # private, removed whatever happens
        path = os.path.join(folder, "shot.png")
        if not linux.screenshot(path):
            raise RuntimeError("couldn't take a screenshot (on Wayland: install grim, or xdg-desktop-portal for your desktop)")
        with Image.open(path) as img:
            img.load()
            return img.copy()


_CAN_SHOOT = IS_WINDOWS or not linux.wayland() or any(
    linux.has(c) for c in ("grim", "gnome-screenshot", "spectacle", "xfce4-screenshooter")) or linux.portal_available()


@tool(when=_CAN_SHOOT)
def take_screenshot() -> str:
    """Save a screenshot of all screens to Pictures/Screenshots."""
    folder = (known_folder("pictures") or os.path.expanduser("~/Pictures"))
    folder = os.path.join(folder, "Screenshots")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"Richard {datetime.now():%Y-%m-%d %H-%M-%S}.png")
    _grab().save(path)
    return f"Saved screenshot to {path}."


@tool(when=_CAN_SHOOT)
def look_at_screen(question: Annotated[str, "What the user wants to know about their screen"] = "Describe what's on screen") -> str:
    """Look at the user's screen and answer a question about it (uses Google Gemini vision)."""
    img = _grab(all_screens=False)
    img.thumbnail((1600, 1600))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=80)
    return gemini.generate([
        {"text": f"This is a screenshot of the user's PC. {question}. Answer briefly, as spoken English."},
        {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}},
    ], timeout=30)


_THEME_KEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"


@tool
def dark_mode(mode: Literal["on", "off", "toggle", "status"] = "toggle") -> str:
    """Turn dark mode on or off."""
    if not IS_WINDOWS:
        cur = linux.dark_mode(None)
        if mode == "status":
            return f"Dark mode is {cur}."
        on = {"on": True, "off": False, "toggle": cur != "on"}[mode]
        return f"Dark mode {linux.dark_mode(on)}."
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _THEME_KEY, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
        light = winreg.QueryValueEx(k, "AppsUseLightTheme")[0]
        if mode == "status":
            return f"Dark mode is {'off' if light else 'on'}."
        dark = {"on": True, "off": False, "toggle": bool(light)}[mode]
        for name in ("AppsUseLightTheme", "SystemUsesLightTheme"):
            winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, 0 if dark else 1)
    res = ctypes.c_size_t()
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "ImmersiveColorSet", 2, 200, ctypes.byref(res))
    return f"Dark mode {'on' if dark else 'off'}."


_PAGES = {
    "night light": "nightlight", "display": "display", "sound": "sound", "bluetooth": "bluetooth",
    "wifi": "network-wifi", "network": "network", "do not disturb": "quiethours", "focus assist": "quiethours",
    "notifications": "notifications", "apps": "appsfeatures", "default apps": "defaultapps",
    "startup apps": "startupapps", "storage": "storage", "windows update": "windowsupdate",
    "power": "powersleep", "battery": "batterysaver", "mouse": "mousetouchpad", "keyboard": "typing",
    "background": "personalization-background", "colors": "colors", "themes": "themes",
    "privacy": "privacy", "microphone": "privacy-microphone", "camera": "privacy-webcam",
    "about": "about", "date and time": "dateandtime", "language": "regionlanguage",
    "printers": "printers", "gaming": "gaming-gamebar", "accounts": "yourinfo", "settings": "",
}


@tool
def open_settings(page: Annotated[str, "e.g. 'night light', 'bluetooth', 'sound', 'do not disturb', 'display'"]) -> str:
    """Open a system Settings page (night light, bluetooth, sound, do not disturb, display, etc.)."""
    if not IS_WINDOWS:
        return f"Opened {linux.open_settings_page(page)} settings."
    import difflib
    key = page.lower().strip()
    if key not in _PAGES:
        m = difflib.get_close_matches(key, list(_PAGES), n=1, cutoff=0.5)
        if not m:
            return f"No settings page called {page}. Options: {', '.join(_PAGES)}."
        key = m[0]
    os.startfile(f"ms-settings:{_PAGES[key]}")
    return f"Opened {key} settings."
