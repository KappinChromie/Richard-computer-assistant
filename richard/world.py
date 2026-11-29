"""What's on the screen, as geometry: windows (in z-order), desktop icons, monitors.

One interface, two implementations: richard/world_win.py (Windows) and
richard/desktop_linux.py (X11, plus GNOME/KDE/Hyprland/Sway helpers on Wayland).
All coordinates are the buddy's own screen coordinates (physical pixels on Windows,
X11 root-window pixels on Linux).
"""
from dataclasses import dataclass

from .paths import IS_WINDOWS


@dataclass
class Win:
    hwnd: int            # window id (HWND on Windows, the desktop's own id on Linux)
    l: int
    t: int
    r: int
    b: int
    exe: str
    title: str


@dataclass
class Icon:
    name: str
    l: int
    t: int
    r: int
    b: int


@dataclass
class Monitor:
    l: int
    t: int
    r: int
    b: int
    work_b: int          # top of the taskbar/panel at the bottom (or the screen bottom)


if IS_WINDOWS:
    from . import world_win as _impl
else:
    from . import desktop_linux as _impl


def windows(exclude_pid: int | None = None) -> list[Win]:
    """Visible, non-minimized app windows on the current desktop, topmost first."""
    return _impl.windows(exclude_pid)


def monitors() -> list[Monitor]:
    return _impl.monitors()


def desktop_icons(max_age: float = 1.0) -> list[Icon]:
    """Desktop icons and where they are (Windows only; Linux desktops don't share this)."""
    return _impl.desktop_icons(max_age)


def own_rects() -> list[tuple[int, int, int, int]]:
    """Rectangles of Richard's own visible windows (so screen analysis ignores them)."""
    return _impl.own_rects()


def rect_of(hwnd) -> tuple[int, int, int, int] | None:
    return _impl.rect_of(hwnd)


def alive_rect(hwnd) -> tuple[int, int, int, int] | None:
    """The window's rectangle, or None if it closed, was minimized or hidden."""
    return _impl.alive_rect(hwnd)


def monitor_at(x: float, y: float) -> Monitor:
    """The monitor containing the point (or the nearest one)."""
    mons = monitors()
    for m in mons:
        if m.l <= x < m.r and m.t <= y < m.b:
            return m
    return min(mons, key=lambda m: max(m.l - x, 0, x - m.r + 1) + max(m.t - y, 0, y - m.b + 1))


def uncovered(icons: list[Icon], wins: list[Win]) -> list[Icon]:
    """Icons you can actually see (no window on top of them)."""
    return [i for i in icons
            if not any(w.l < i.r and i.l < w.r and w.t < i.b and i.t < w.b for w in wins)]
