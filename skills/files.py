"""Folders and files: open a folder by name, find files, recycle bin."""
import ctypes
import os
import string
import time
from ctypes import wintypes as wt
from pathlib import Path
from typing import Annotated, Literal

from richard import storage
from richard.paths import IS_WINDOWS
from richard.platform_util import launch, open_path
from richard.tools import tool

if IS_WINDOWS:
    from richard.winutil import known_folder, open_in_explorer
else:
    import subprocess

    from richard import linux

    _KINDS = {"desktop": "DESKTOP", "downloads": "DOWNLOAD", "documents": "DOCUMENTS", "pictures": "PICTURES",
              "music": "MUSIC", "videos": "VIDEOS"}

    def known_folder(name):
        k = _KINDS.get(name)
        return linux.user_dir(k) if k else None

    def open_in_explorer(path, select=False):
        """Open a folder in the file manager; select=True highlights a file (Nautilus/Nemo/Dolphin...)."""
        if select and linux.has("gdbus"):
            try:
                linux.run(["gdbus", "call", "--session", "--dest", "org.freedesktop.FileManager1",
                           "--object-path", "/org/freedesktop/FileManager1",
                           "--method", "org.freedesktop.FileManager1.ShowItems",
                           f"['{Path(path).as_uri()}']", ""])
                return
            except Exception:  # noqa: BLE001
                pass
        open_path(Path(path).parent if select else path)

BG = Annotated[bool, "True if the user said 'in the background' / 'minimized' / 'don't show it'"]


def _open(path, background: bool, select=False):
    launch(lambda: open_in_explorer(path, select), background)

if IS_WINDOWS:
    _SHELL = {  # spoken name -> shell: location
        "this pc": "shell:MyComputerFolder", "my computer": "shell:MyComputerFolder",
        "computer": "shell:MyComputerFolder", "recycle bin": "shell:RecycleBinFolder",
        "trash": "shell:RecycleBinFolder", "startup": "shell:Startup", "fonts": "shell:Fonts",
        "temp": os.environ.get("TEMP", ""), "appdata": os.environ.get("APPDATA", ""), "home": str(Path.home()),
        "user": str(Path.home()),
        "screenshots": str((known_folder("pictures") or Path.home() / "Pictures") / "Screenshots"),
    }
else:
    _SHELL = {"home": str(Path.home()), "user": str(Path.home()), "computer": "/", "root": "/",
              "trash": "trash:///", "recycle bin": "trash:///", "temp": "/tmp",
              "config": str(Path.home() / ".config"),
              "screenshots": str((known_folder("pictures") or Path.home() / "Pictures") / "Screenshots")}
_SKIP = {"windows", "$recycle.bin", "system volume information", "program files", "program files (x86)",
         "programdata", "node_modules", ".git", "__pycache__", "appdata", ".venv", "venv", "site-packages"}


def _drives() -> list[str]:
    if not IS_WINDOWS:                       # mounted disks: /media/<user>/*, /run/media/<user>/*, /mnt/*
        user = os.environ.get("USER", "")
        return [str(p) for base in (f"/media/{user}", f"/run/media/{user}", "/mnt") if os.path.isdir(base)
                for p in Path(base).iterdir() if p.is_dir()]
    out = []
    for d in string.ascii_uppercase:
        root = f"{d}:\\"
        if ctypes.windll.kernel32.GetDriveTypeW(root) == 3:         # fixed disks only
            out.append(root)
    return out


def _locate(words: list[str], want_dir: bool, top=40) -> list[str]:
    """Linux: the locate/plocate database (fast), if installed."""
    tool = next((t for t in ("plocate", "locate") if linux.has(t)), None)
    if not tool or not words:
        return []
    try:
        out = linux.run([tool, "-i", "-b", "-l", "400", words[0]], timeout=6).splitlines()
    except Exception:  # noqa: BLE001
        return []
    hits = [h for h in out if all(w.lower() in Path(h).name.lower() for w in words)
            and os.path.isdir(h) == want_dir and h.startswith(str(Path.home()))]
    return hits[:top]


def _index_search(where: str, top=15) -> list[str]:
    """Query the Windows Search index (fast). Empty list if unavailable."""
    if not IS_WINDOWS:
        return []
    try:
        import comtypes.client

        from richard.winutil import com_ready
        com_ready()
        conn = comtypes.client.CreateObject("ADODB.Connection")
        conn.Open("Provider=Search.CollatorDSO;Extended Properties='Application=Windows';")
        rs = comtypes.client.CreateObject("ADODB.Recordset")
        rs.Open(f"SELECT TOP {top} System.ItemPathDisplay FROM SYSTEMINDEX WHERE {where} "
                "ORDER BY System.DateModified DESC", conn)
        out = []
        while not rs.EOF:
            out.append(rs.Fields.Item("System.ItemPathDisplay").Value)
            rs.MoveNext()
        conn.Close()
        return out
    except Exception:  # noqa: BLE001
        return []


def _walk_search(name: str, want_dir: bool, seconds=4.0, depth=4) -> list[str]:
    """Slow fallback: walk home folders and drive roots for a limited time."""
    q, found, deadline = name.lower(), [], time.monotonic() + seconds
    roots = [Path.home()] + [Path(d) for d in _drives()]
    seen = set()
    for root in roots:
        stack = [(root, 0)]
        while stack and time.monotonic() < deadline:
            path, lvl = stack.pop()
            try:
                with os.scandir(path) as it:
                    for e in it:
                        low = e.name.lower()
                        is_dir = e.is_dir(follow_symlinks=False)
                        if is_dir and (low in _SKIP or low.startswith(".")):
                            continue
                        if q in low and is_dir == want_dir and e.path not in seen:
                            seen.add(e.path)
                            found.append(e.path)
                        if is_dir and lvl < depth:
                            stack.append((e.path, lvl + 1))
            except OSError:
                continue
    return found


def _junk(p: str) -> bool:
    """Hidden/dev/system folders people never mean when they ask for a file."""
    parts = [x.lower() for x in Path(p).parts[1:-1]]
    return any(x.startswith((".", "$")) or x in _SKIP for x in parts)


def _rank(paths: list[str], name: str) -> list[str]:
    q = name.lower()
    return sorted({p for p in paths if not _junk(p)},
                  key=lambda p: (Path(p).name.lower() != q, not Path(p).name.lower().startswith(q),
                                 p.count(os.sep), len(p)))


def _esc(s: str) -> str:
    return s.replace("'", "''").replace("%", "").replace("[", "")


@tool
def open_folder(name: Annotated[str, "Folder name (e.g. 'downloads', 'school', 'minecraft mods') or a full path"],
                background: BG = False) -> str:
    """Open a folder in File Explorer, finding it by name if needed."""
    raw = name.strip().strip('"')
    q = raw.lower().removesuffix(" folder").strip()
    saved = storage.load("folders", {})
    if q in saved and os.path.isdir(saved[q]):
        _open(saved[q], background); return f"Opened {saved[q]}."
    if os.path.isdir(raw):
        _open(raw, background); return f"Opened {raw}."
    kf = {"download": "downloads", "document": "documents", "my documents": "documents", "picture": "pictures",
          "photos": "pictures", "video": "videos", "my music": "music"}.get(q.removeprefix("my ").rstrip("s"), q)
    if (p := known_folder(kf) or known_folder(q.removeprefix("my "))):
        _open(p, background); return f"Opened your {q} folder."
    if q in _SHELL and _SHELL[q]:
        _open(_SHELL[q], background); return f"Opened {q}."
    hits = (_index_search(f"System.ItemType = 'Directory' AND System.FileName LIKE '%{_esc(q)}%'") if IS_WINDOWS
            else _locate(q.split(), want_dir=True))
    hits = _rank(hits or _walk_search(q, want_dir=True), q)
    if not hits:
        return f"Couldn't find a folder called {raw}."
    exact = [h for h in hits if Path(h).name.lower() == q]
    if len(exact) > 1 or (not exact and len(hits) > 1 and Path(hits[0]).name.lower() != Path(hits[1]).name.lower()
                          and len(hits) > 3):
        return "Several matches - ask which one:\n" + "\n".join(hits[:5])
    _open(hits[0], background)
    return f"Opened {hits[0]}."


@tool
def save_folder_shortcut(name: Annotated[str, "Short name to use, e.g. 'school'"],
                         path: Annotated[str, "Full folder path"]) -> str:
    """Remember a name for a folder so 'open <name> folder' always opens it."""
    if not os.path.isdir(path):
        return f"{path} isn't a folder."
    storage.update("folders", {}, lambda saved: {**saved, name.lower().strip(): path})
    return f"Saved: '{name}' opens {path}."


# opening these runs them, so they're only ever shown in their folder
_RUNNABLE = {".exe", ".bat", ".cmd", ".com", ".scr", ".msi", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".hta",
             ".reg", ".lnk", ".url", ".pif", ".jar", ".py", ".pyw", ".sh", ".run", ".appimage", ".desktop"}


@tool
def find_file(name: Annotated[str, "Part of the file name, e.g. 'resume' or 'tax 2025'"],
              action: Literal["show", "open", "list"] = "show", background: BG = False) -> str:
    """Find a file by name. 'show' highlights it in its folder, 'open' opens it, 'list' just lists matches."""
    words = name.split()
    if not words:
        return "Which file? I need at least part of its name."
    where = " AND ".join(f"System.FileName LIKE '%{_esc(w)}%'" for w in words)
    found = (_index_search(f"System.ItemType <> 'Directory' AND {where}", top=40) if IS_WINDOWS
             else _locate(words, want_dir=False))
    hits = [h for h in found if not _junk(h)]
    if not hits:
        hits = [h for h in _walk_search(words[0], want_dir=False)
                if all(w.lower() in Path(h).name.lower() for w in words) and not _junk(h)]
    if not hits:
        return f"Couldn't find a file matching {name}."
    if action == "list" or len(hits) > 1 and action != "show":
        return "Matches (newest first):\n" + "\n".join(hits[:8])
    if action == "open" and Path(hits[0]).suffix.lower() in _RUNNABLE:
        _open(hits[0], background, select=True)
        return f"{hits[0]} is a program or script, so I'm showing it in its folder instead of running it."
    if action == "open":
        launch(lambda: open_path(hits[0]), background); return f"Opened {hits[0]}."
    _open(hits[0], background, select=True)
    more = f" ({len(hits) - 1} other matches)" if len(hits) > 1 else ""
    return f"Showing {hits[0]}{more}."


class _RBInfo(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("i64Size", ctypes.c_longlong), ("i64NumItems", ctypes.c_longlong)]


def _recycle_bin() -> tuple[int, int]:
    if not IS_WINDOWS:
        return linux.trash_count()
    info = _RBInfo(cbSize=ctypes.sizeof(_RBInfo))
    if ctypes.windll.shell32.SHQueryRecycleBinW(None, ctypes.byref(info)) != 0:
        raise OSError("couldn't read the recycle bin")
    return info.i64NumItems, info.i64Size


@tool
def empty_recycle_bin(confirmed: Annotated[bool, "Only true after the user said yes"] = False) -> str:
    """Permanently empty the Recycle Bin / Trash. Always ask the user to confirm first."""
    items, size = _recycle_bin()
    if items == 0:
        return "The recycle bin is already empty."
    if not confirmed:
        return (f"NEEDS CONFIRMATION: the recycle bin has {items} items ({size / 1e6:.0f} MB). "
                "Emptying it is permanent. Ask the user to confirm.")
    if IS_WINDOWS:
        ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 0x7)   # no confirm/progress/sound
    else:
        linux.trash_empty()
    return f"Emptied the recycle bin ({items} items, {size / 1e6:.0f} MB freed)."
