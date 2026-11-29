"""Your installed Steam games, on Windows and Linux (native, Flatpak or Snap Steam).

Games are found from Steam's own library files (libraryfolders.vdf + appmanifest_*.acf) and started
through Steam (steam://rungameid/<id>), so Steam handles updates, Proton on Linux, and so on.
"""
from __future__ import annotations

import difflib
import glob
import os
import re
import subprocess

from .paths import IS_WINDOWS

SKIP = re.compile(r"proton|steam linux runtime|steamworks common|redistributable|steamvr|soundtrack|"
                  r"dedicated server|sdk\b", re.I)


def _roots() -> list[str]:
    roots = []
    if IS_WINDOWS:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                roots.append(winreg.QueryValueEx(k, "SteamPath")[0])
        except OSError:
            pass
        roots += [r"C:\Program Files (x86)\Steam", r"C:\Program Files\Steam"]
    else:
        home = os.path.expanduser("~")
        roots += [f"{home}/.steam/steam", f"{home}/.local/share/Steam",
                  f"{home}/.var/app/com.valvesoftware.Steam/.local/share/Steam",
                  f"{home}/snap/steam/common/.local/share/Steam"]
    out = []
    for r in roots:
        r = os.path.realpath(os.path.normpath(r))
        if os.path.isdir(os.path.join(r, "steamapps")) and r not in out:
            out.append(r)
    return out


def _libraries() -> list[str]:
    libs = []
    for root in _roots():
        libs.append(os.path.join(root, "steamapps"))
        try:
            with open(os.path.join(root, "steamapps", "libraryfolders.vdf"), encoding="utf-8", errors="replace") as f:
                for path in re.findall(r'"path"\s+"([^"]+)"', f.read()):
                    libs.append(os.path.join(path.replace("\\\\", "\\"), "steamapps"))
        except OSError:
            pass
    seen, out = set(), []
    for lib in libs:
        key = os.path.normcase(os.path.realpath(lib))
        if key not in seen and os.path.isdir(lib):
            seen.add(key)
            out.append(lib)
    return out


def games() -> dict[str, str]:
    """{game name: appid} for every installed game."""
    out = {}
    for lib in _libraries():
        for acf in glob.glob(os.path.join(lib, "appmanifest_*.acf")):
            try:
                with open(acf, encoding="utf-8", errors="replace") as f:
                    text = f.read()
            except OSError:
                continue
            appid = re.search(r'"appid"\s+"(\d+)"', text)
            name = re.search(r'"name"\s+"([^"]+)"', text)
            if appid and name and not SKIP.search(name.group(1)):
                out[name.group(1)] = appid.group(1)
    return out


def find(name: str) -> tuple[str, str] | None:
    """(game name, appid) best matching what you said."""
    gs = games()
    if not gs:
        return None
    q = re.sub(r"[^a-z0-9 ]", "", name.lower()).strip()
    simple = {re.sub(r"[^a-z0-9 ]", "", g.lower()): g for g in gs}
    if q in simple:
        g = simple[q]
        return g, gs[g]
    hits = [g for s, g in simple.items() if q and (q in s or s in q)]
    if not hits:
        close = difflib.get_close_matches(q, list(simple), n=1, cutoff=0.6)
        hits = [simple[c] for c in close]
    if not hits:
        return None
    g = min(hits, key=len)
    return g, gs[g]


def launch(appid: str):
    url = f"steam://rungameid/{appid}"
    if IS_WINDOWS:
        os.startfile(url)
        return
    import shutil
    if shutil.which("steam"):
        cmd = ["steam", url]
    elif shutil.which("flatpak") and os.path.isdir(os.path.expanduser("~/.var/app/com.valvesoftware.Steam")):
        cmd = ["flatpak", "run", "com.valvesoftware.Steam", url]
    else:
        cmd = ["xdg-open", url]
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
