"""Media keys and system volume.

Windows: media keys + Windows' volume mixer.  Linux: MPRIS (playerctl/gdbus) + PipeWire/PulseAudio.
"""
import ctypes
import threading
from typing import Annotated, Literal

from richard.paths import IS_WINDOWS
from richard.tools import tool

if not IS_WINDOWS:
    from richard import linux

_KEYS = {"play_pause": 0xB3, "next": 0xB0, "previous": 0xB1, "stop": 0xB2, "mute_toggle": 0xAD}


def _press(vk: int):
    user32 = ctypes.windll.user32
    user32.keybd_event(vk, 0, 1, 0)        # key down (extended)
    user32.keybd_event(vk, 0, 3, 0)        # key up


_com = threading.local()


def _com_ready():
    """Windows audio (COM) has to be set up once on each thread that uses it."""
    if not getattr(_com, "ok", False):
        import comtypes
        comtypes.CoInitialize()
        _com.ok = True


def _endpoint():
    _com_ready()
    from pycaw.pycaw import AudioUtilities
    dev = AudioUtilities.GetSpeakers()
    if hasattr(dev, "EndpointVolume"):     # newer pycaw
        return dev.EndpointVolume
    from ctypes import POINTER, cast
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import IAudioEndpointVolume
    iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return cast(iface, POINTER(IAudioEndpointVolume))


def _vol() -> tuple[int, bool]:
    if IS_WINDOWS:
        v = _endpoint()
        return round(v.GetMasterVolumeLevelScalar() * 100), bool(v.GetMute())
    return linux.volume_get()


_HAS_MEDIA = IS_WINDOWS or linux.media_available()
_HAS_VOLUME = IS_WINDOWS or linux.volume_available()


@tool(when=_HAS_MEDIA)
def media_control(action: Literal["play_pause", "next", "previous", "stop", "mute_toggle"]) -> str:
    """Control whatever music or video is playing (Spotify, YouTube, etc.) using media keys."""
    if IS_WINDOWS:
        _press(_KEYS[action])
    else:
        linux.media(action)
    return f"Done: {action.replace('_', ' ')}."


@tool(when=_HAS_VOLUME)
def set_volume(percent: Annotated[int, "Volume level from 0 to 100"]) -> str:
    """Set the whole PC's master volume to an exact percentage (for Spotify's own volume use spotify_volume)."""
    percent = max(0, min(100, percent))
    if IS_WINDOWS:
        vol = _endpoint()
        vol.SetMute(0, None)
        vol.SetMasterVolumeLevelScalar(percent / 100, None)
    else:
        linux.volume_set(percent)
    return f"Volume set to {percent} percent."


@tool(when=_HAS_VOLUME)
def change_volume(amount: Annotated[int, "Percentage points to change by; negative to turn down"]) -> str:
    """Turn the whole PC's volume up or down (for Spotify's own volume use spotify_volume)."""
    return set_volume(_vol()[0] + amount)


@tool(when=_HAS_VOLUME)
def get_volume() -> str:
    """Get the current master volume and whether it's muted."""
    level, muted = _vol()
    return f"Volume is {level} percent{' and muted' if muted else ''}."


# ------------------------------------------------------------------ per-app volume (the volume mixer)
class _Stream:
    """One app's slider in the volume mixer (an app can have several: they move together)."""

    def __init__(self, app: str, level: float, muted: bool, set_level, set_mute, alt: str = ""):
        self.app, self.level, self.muted, self.alt = app, level, muted, alt   # alt: Linux's display name
        self.set_level, self.set_mute = set_level, set_mute


def _streams() -> list[_Stream]:
    out = []
    if IS_WINDOWS:
        _com_ready()
        from pycaw.pycaw import AudioUtilities
        for s in AudioUtilities.GetAllSessions():
            try:
                if not s.Process:                      # "System sounds"
                    continue
                v = s.SimpleAudioVolume
                out.append(_Stream(s.Process.name().lower().removesuffix(".exe"), v.GetMasterVolume(),
                                   bool(v.GetMute()),
                                   lambda x, v=v: v.SetMasterVolume(x, None),
                                   lambda m, v=v: v.SetMute(int(m), None)))
            except Exception:  # noqa: BLE001 - an app closed while we looked
                continue
    else:
        for s in linux.app_streams():
            name = (s["name"] or s["binary"]).lower()
            out.append(_Stream(name, s["volume"] / 100, s["muted"],
                               lambda x, i=s["index"]: linux.app_volume_set(i, round(x * 100)),
                               lambda m, i=s["index"]: linux.app_mute(i, m), alt=s["binary"].lower()))
    return out


def _match(app: str, streams: list[_Stream]) -> list[_Stream]:
    import difflib
    q = app.lower().strip().removesuffix(".exe").replace(" ", "")
    names = lambda s: [n.replace(" ", "") for n in (s.app, s.alt) if n]  # noqa: E731
    hits = [s for s in streams if q in names(s)]
    hits = hits or [s for s in streams if any(q in n or n in q for n in names(s))]
    if not hits:
        close = difflib.get_close_matches(q, [s.app for s in streams], n=1, cutoff=0.7)
        hits = [s for s in streams if close and s.app == close[0]]
    return hits


_HAS_MIXER = IS_WINDOWS or linux.has("pactl")


@tool(when=_HAS_MIXER)
def app_volume(app: Annotated[str, "The app, e.g. 'discord', 'chrome', 'firefox'. Empty = list every app playing sound"] = "",
               percent: Annotated[int, "Set the app's volume to this (0-100); -1 to leave it"] = -1,
               change: Annotated[int, "Change the app's volume by this many points, e.g. -20 or 15"] = 0,
               mute: Literal["", "mute", "unmute"] = "") -> str:
    """Turn ONE app up/down or mute it, without touching other apps (its slider in the volume mixer).
    Use for 'turn Discord down', 'mute Chrome', 'set Firefox to 30%', 'what's playing sound?'.
    For the whole PC use set_volume/change_volume; for Spotify's own in-app slider use spotify_volume."""
    streams = _streams()
    if not app.strip():
        if not streams:
            return "No apps are playing sound right now."
        seen = {}
        for s in streams:
            seen.setdefault(s.app, s)
        return "Apps with sound: " + ", ".join(
            f"{s.app} {round(s.level * 100)}%{' (muted)' if s.muted else ''}" for s in seen.values())
    hits = _match(app, streams)
    if not hits:
        playing = ", ".join(sorted({s.app for s in streams})) or "none"
        return (f"{app} isn't in the volume mixer: an app only shows up there while it's playing sound. "
                f"Apps with sound right now: {playing}.")
    name = hits[0].app
    if mute:
        for s in hits:
            s.set_mute(mute == "mute")
        return f"{'Muted' if mute == 'mute' else 'Unmuted'} {name}."
    if percent < 0 and not change:
        lvl = round(hits[0].level * 100)
        return f"{name} is at {lvl} percent{' and muted' if hits[0].muted else ''}."
    target = percent if percent >= 0 else round(hits[0].level * 100) + change
    target = max(0, min(100, target))
    for s in hits:
        s.set_level(target / 100)
        if s.muted and target > 0:
            s.set_mute(False)
    return f"{name} volume set to {target} percent."
