"""Core PC skills: opening apps and websites, searching, the time."""
import difflib
import json
import os
import re
import subprocess
import webbrowser
from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import quote_plus

from richard.paths import IS_WINDOWS
from richard.platform_util import launch
from richard.tools import tool

_NO_WINDOW = 0x08000000
_apps: dict | None = None     # app name (lowercase) -> AppID (Windows) / (desktop id, Exec) (Linux)


def _load_apps() -> dict:
    """Every app in the menu: Windows via Get-StartApps (incl. Store apps), Linux via .desktop files."""
    if not IS_WINDOWS:
        from richard import linux
        return linux.list_apps()
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"],
        capture_output=True, text=True, creationflags=_NO_WINDOW, timeout=20,
    ).stdout
    data = json.loads(out or "[]")
    if isinstance(data, dict):
        data = [data]
    return {a["Name"].lower(): a["AppID"] for a in data if a.get("Name")}


def _find_app(name: str) -> tuple[str, str] | None:
    global _apps
    for attempt in range(2):
        if _apps is None or attempt == 1:
            _apps = _load_apps()
        q = name.lower().strip()
        keys = list(_apps)
        match = (q if q in _apps else
                 next((k for k in keys if k.startswith(q)), None) or
                 next((k for k in keys if q in k), None) or
                 next(iter(difflib.get_close_matches(q, keys, n=1, cutoff=0.6)), None))
        if match:
            return match, _apps[match]
    return None


BG = Annotated[bool, "True if the user said 'in the background' / 'minimized' / 'don't show it' - "
                     "it opens without covering their screen"]


def _exe_hints(*names: str) -> set[str]:
    """Best guesses at the .exe a launch will show up as (used to catch its window)."""
    out = set()
    for n in names:
        n = (n or "").lower()
        if n.endswith(".exe"):
            out.add(os.path.basename(n))
        elif n:
            out.add(n.split()[0].split("!")[-1].split(".")[-1] + ".exe")
    return out


@tool
def open_app(name: Annotated[str, "Name of the application, e.g. 'spotify', 'discord', 'notepad'"],
             background: BG = False) -> str:
    """Open (launch) an application installed on this PC."""
    where = " in the background" if background else ""
    found = _find_app(name)
    if found and not IS_WINDOWS:
        from richard import linux
        app_name, (desktop_id, exec_line) = found
        linux.launch_app(desktop_id, exec_line)
        return f"Opened {app_name}."
    if found and IS_WINDOWS:
        app_name, app_id = found
        launch(lambda: subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app_id}"]), background,
               _exe_hints(app_id, app_name, name))
        return f"Opened {app_name}{where}."
    if re.search(r"[\\/:]", name) or name.strip().startswith("."):
        # only app names: a path or link here could run anything (and may come from text on a web page)
        return f"Couldn't find an app called {name}. (I open apps by name, not by file path or link.)"
    # not an installed app: maybe a Steam game, or (Linux) a Windows program under Wine
    from richard import steam
    game = steam.find(name)
    if game:
        steam.launch(game[1])
        return f"Starting {game[0]} through Steam."
    if not IS_WINDOWS:
        import shutil

        from richard import linux
        if shutil.which(name.lower()):
            subprocess.Popen([name.lower()], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return f"Opened {name}."
        prog = linux.find_windows_program(name)
        if prog:
            try:
                linux.run_windows_program(*prog)
                return f"Opened {os.path.basename(prog[1])[:-4]} (a Windows program, with Wine)."
            except RuntimeError as e:
                return f"Found {name} as a Windows program, but {e}."
        return (f"Couldn't find an app called {name}. (Windows programs need to be installed with Wine, "
                "Bottles, Lutris or Steam first.)")
    try:
        launch(lambda: os.startfile(name), background, _exe_hints(name))   # things like "notepad", "cmd"
        return f"Opened {name}{where}."
    except OSError:
        return f"Couldn't find an app called {name}."


@tool
def play_steam_game(name: Annotated[str, "The game, e.g. 'Hollow Knight', 'cs2', 'Stardew Valley'"]) -> str:
    """Start an installed Steam game (on Linux, Steam runs Windows games with Proton)."""
    from richard import steam
    game = steam.find(name)
    if not game:
        installed = sorted(steam.games())
        if not installed:
            return "I can't find any installed Steam games on this PC."
        return f"I can't find {name} in your Steam library. Installed: {', '.join(installed[:25])}."
    steam.launch(game[1])
    return f"Starting {game[0]} through Steam."


def _window_control() -> bool:
    if IS_WINDOWS:
        return True
    if not os.environ.get("DISPLAY"):
        return False
    from richard import desktop_linux               # X11 directly; Wayland via the desktop's helper
    return desktop_linux.session() != "wayland"


def _linux_windows() -> list[dict]:
    from richard import desktop_linux
    return [{"hwnd": w.hwnd, "exe": w.exe, "title": w.title}
            for w in desktop_linux.windows(include_hidden=True)]


def _helper_hint() -> str:
    """On Wayland without the desktop helper running, say how to turn it on."""
    from richard import desktop_linux
    caps = desktop_linux.capabilities()
    if caps["session"] in ("gnome", "kde") and not caps["helper_ready"]:
        return " (On this desktop I need my helper to see other windows: Settings, Buddy tab.)"
    return ""


def _match_windows(name: str) -> list[dict]:
    if IS_WINDOWS:
        from richard.winutil import app_windows
    else:
        app_windows = _linux_windows
    q = name.lower().strip().removesuffix(".exe")
    wins = app_windows()
    hits = [w for w in wins if w["exe"].lower().removesuffix(".exe") == q]
    hits = hits or [w for w in wins if q in w["exe"].lower() or q in w["title"].lower()]
    if not hits:
        labels = {f"{w['exe'].lower().removesuffix('.exe')} {w['title'].lower()}": w for w in wins}
        close = difflib.get_close_matches(q, [w["exe"].lower().removesuffix(".exe") for w in wins], n=1, cutoff=0.7)
        hits = [w for w in labels.values() if close and w["exe"].lower().removesuffix(".exe") == close[0]]
    return hits


@tool(when=_window_control())
def close_app(name: Annotated[str, "App to close, e.g. 'chrome', 'discord', 'notepad'"]) -> str:
    """Close an open app (politely - it can still ask to save unsaved work)."""
    hits = _match_windows(name)
    if not hits:
        return f"No open window matches {name}." + ("" if IS_WINDOWS else _helper_hint())
    for w in hits:
        if IS_WINDOWS:
            from richard.winutil import close_window
            close_window(w["hwnd"])
        else:
            from richard import desktop_linux
            desktop_linux.close(w["hwnd"])
    return f"Asked {len(hits)} {hits[0]['exe'] or name} window{'s' if len(hits) > 1 else ''} to close."


@tool(when=_window_control())
def switch_to_app(name: Annotated[str, "App or window to bring to the front"]) -> str:
    """Bring an open app's window to the front (opens the app if it isn't running)."""
    hits = _match_windows(name)
    if not hits:
        return open_app(name)
    if IS_WINDOWS:
        from richard.winutil import focus_window
        focus_window(hits[0]["hwnd"])
    else:
        from richard import desktop_linux
        desktop_linux.activate(hits[0]["hwnd"])
    return f"Switched to {hits[0]['title']}."


def _open_url(url: str, background: bool):
    hints = set()
    if IS_WINDOWS:
        from richard.winutil import default_browser_exe
        hints = {default_browser_exe()}
    launch(lambda: webbrowser.open(url), background, hints)


@tool
def open_website(url: Annotated[str, "Website address, e.g. 'youtube.com'"], background: BG = False) -> str:
    """Open a website in the default browser."""
    url = url.strip()
    if "://" not in url and not re.match(r"[a-zA-Z][\w+.-]*:(?!\d)", url):       # "youtube.com", "localhost:8080"
        url = "https://" + url
    if not re.match(r"https?://[^/\s]", url, re.I):
        return f"I only open web pages (http or https), so I didn't open {url}."
    _open_url(url, background)
    return f"Opened {url}{' in the background' if background else ''}."


@tool
def web_search(query: Annotated[str, "What to search for"],
               site: Literal["google", "youtube"] = "google", background: BG = False) -> str:
    """Search Google or YouTube in the browser for the user to look at."""
    base = {"google": "https://www.google.com/search?q=",
            "youtube": "https://www.youtube.com/results?search_query="}[site]
    _open_url(base + quote_plus(query), background)
    return f"Searched {site} for {query}{' in the background' if background else ''}."


@tool
def get_datetime() -> str:
    """Get the current local date and time."""
    return datetime.now().strftime("%A %d %B %Y, %I:%M %p")
