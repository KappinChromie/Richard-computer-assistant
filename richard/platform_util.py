"""Small cross-platform helpers (opening files/links, restarting Richard)."""
import os
import subprocess
import sys
import webbrowser

from . import paths


def open_path(p):
    p = str(p)
    if paths.IS_WINDOWS:
        os.startfile(p)
    else:
        subprocess.Popen(["xdg-open", p], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def open_url(url: str):
    webbrowser.open(url)


def launch(fn, background: bool = False, hints=frozenset()):
    """Run fn() (which opens something). background=True: keep it from covering the screen
    (Windows: minimized + focus handed back; Linux: opened normally for now)."""
    if background and paths.IS_WINDOWS:
        from .winutil import run_in_background
        run_in_background(fn, set(hints))
    else:
        fn()


def launch_command(extra: list[str] | None = None) -> list[str]:
    """The command that starts Richard the same way he was started now."""
    extra = extra or []
    if os.environ.get("APPIMAGE"):                     # Linux AppImage: relaunch the .AppImage file itself
        return [os.environ["APPIMAGE"]] + extra
    if paths.FROZEN:
        return [sys.executable] + extra
    exe = sys.executable
    if paths.IS_WINDOWS and exe.lower().endswith("python.exe"):
        pyw = exe[:-10] + "pythonw.exe"
        if os.path.exists(pyw):
            exe = pyw
    return [exe, str(paths.SOURCE_ROOT / "run.py")] + extra


def restart(extra: list[str] | None = None):
    """Start a fresh Richard (it waits for this one to exit), then exit this one."""
    args = launch_command(["--after", str(os.getpid())] + (extra or []))
    cwd = str(paths.SOURCE_ROOT if not paths.FROZEN else paths.RESOURCES)
    if paths.IS_WINDOWS:
        subprocess.Popen(args, cwd=cwd, creationflags=0x00000008 | 0x00000200, close_fds=True)
    else:
        subprocess.Popen(args, cwd=cwd, start_new_session=True, close_fds=True)
    os._exit(0)
