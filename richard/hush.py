"""Stop Richard without saying a word (say "stop" in company and people think you mean them).

hush() ends whatever he's doing: talking, thinking, listening to you, or working an app.
It's behind the Stop button in his window, the tray menu, clicking the desktop buddy, Pause, and
on Windows a global hotkey (config.toml: [conversation] stop_hotkey).
"""
import logging
import threading

from . import paths, stop_task, tools

log = logging.getLogger("richard.hush")
hushed = threading.Event()              # set by hush(); the voice loop clears it when a new request starts


def hush():
    hushed.set()
    stop_task.set()                     # an app-control task or a ringing alarm
    for part, method in ((tools.app.tts, "stop"), (tools.app.mic, "cancel")):
        try:
            if part is not None:
                getattr(part, method)()
        except Exception:  # noqa: BLE001
            log.exception("couldn't stop %s", method)


_MODS = {"alt": 1, "ctrl": 2, "control": 2, "shift": 4, "win": 8}
_KEYS = {"backspace": 0x08, "space": 0x20, "escape": 0x1B, "esc": 0x1B, "pause": 0x13, "end": 0x23, "home": 0x24, "insert": 0x2D,
         "delete": 0x2E, **{f"f{n}": 0x6F + n for n in range(1, 13)}}


def parse_hotkey(combo: str) -> tuple[int, int] | None:
    """'ctrl+alt+space' -> (modifiers, key) for RegisterHotKey, or None if it isn't usable."""
    parts = [p.strip().lower() for p in (combo or "").split("+") if p.strip()]
    if len(parts) < 2 or any(p not in _MODS for p in parts[:-1]):
        return None
    key = parts[-1]
    vk = _KEYS.get(key) or (ord(key.upper()) if len(key) == 1 and key.isalnum() else None)
    return (sum({_MODS[p] for p in parts[:-1]}), vk) if vk else None


def start_hotkey(combo: str):
    """Windows only: listen for the hotkey anywhere (no polling, no key logging: Windows calls us)."""
    hk = parse_hotkey(combo) if paths.IS_WINDOWS else None
    if not hk:
        return

    def listen():
        import ctypes
        from ctypes import wintypes as wt
        user32 = ctypes.windll.user32
        if not user32.RegisterHotKey(None, 1, hk[0] | 0x4000, hk[1]):          # 0x4000 = no auto-repeat
            log.warning("the stop hotkey %s is already used by another program, so it won't stop Richard. "
                        "Choose another in settings.toml: [conversation] stop_hotkey", combo)
            return
        log.info("press %s to stop Richard silently", combo)
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x0312:                                         # WM_HOTKEY
                hush()

    threading.Thread(target=listen, daemon=True, name="stop-hotkey").start()
