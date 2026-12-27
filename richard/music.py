"""Is Spotify playing music right now, and where are the beats?

Windows: reads Spotify's live output level from the audio mixer (the same meter the Volume
         Mixer shows) ~25 times a second.
Linux:   records Spotify's own audio stream at a tiny sample rate from PulseAudio/PipeWire
         (`parec --monitor-stream`, the same thing pavucontrol's level meters use).
No Spotify API calls, nothing is saved, nothing leaves the PC.
A beat = the level jumping well above its recent average.
"""
import json
import subprocess
import threading
import time

from .paths import IS_WINDOWS

RATE = 2000                 # Linux: samples per second we ask for (plenty for a level meter)
CHUNK = RATE // 25          # one level reading = 40 ms of audio


class MusicWatcher(threading.Thread):
    def __init__(self, app_exe: str = "spotify.exe"):
        super().__init__(daemon=True, name="music-watcher")
        self.app_exe = app_exe.lower()
        self.active = threading.Event()        # only listen while the buddy is on screen
        self.playing = False
        self.level = 0.0
        self.beats = 0                         # increments on every detected beat
        self.last_beat = 0.0
        self.interval = 0.5                    # recent time between beats (for tempo)
        self._avg = 0.0
        self._loud_since = None
        self._quiet_since = time.monotonic()

    # ---------------------------------------------------------------- shared beat logic
    def _feed(self, lvl: float, now: float):
        self.level = lvl
        # playing = sound for a moment; stopped = quiet for a moment
        if lvl > 0.02:
            self._quiet_since = None
            self._loud_since = self._loud_since or now
            if now - self._loud_since > 0.8:
                self.playing = True
        else:
            self._loud_since = None
            self._quiet_since = self._quiet_since or now
            if now - self._quiet_since > 1.5:
                self.playing = False
        # beats: a jump above the running average, not too close to the last one
        if lvl > max(0.05, self._avg * 1.3) and now - self.last_beat > 0.27:
            if self.last_beat:
                gap = now - self.last_beat
                if gap < 1.2:
                    self.interval = 0.8 * self.interval + 0.2 * gap
            self.last_beat = now
            self.beats += 1
        self._avg = 0.92 * self._avg + 0.08 * lvl

    def run(self):
        (self._run_windows if IS_WINDOWS else self._run_linux)()

    # ---------------------------------------------------------------- Windows
    def _meters(self):
        from pycaw.pycaw import AudioUtilities, IAudioMeterInformation
        out = []
        for s in AudioUtilities.GetAllSessions():
            try:
                if s.Process and s.Process.name().lower() == self.app_exe:
                    out.append(s._ctl.QueryInterface(IAudioMeterInformation))
            except Exception:  # noqa: BLE001
                pass
        return out

    def _run_windows(self):
        import comtypes
        comtypes.CoInitialize()
        meters, found_at = [], 0.0
        while True:
            if not self.active.is_set():
                self.playing = False
                self.active.wait()
            now = time.monotonic()
            if now - found_at > 5 or not meters:               # Spotify may start/stop at any time
                try:
                    meters = self._meters()
                except Exception:  # noqa: BLE001
                    meters = []
                found_at = now
            try:
                lvl = max((m.GetPeakValue() for m in meters), default=0.0)
            except Exception:  # noqa: BLE001
                meters, lvl = [], 0.0
            self._feed(lvl, now)
            time.sleep(0.04 if meters else 1.0)                # barely any work when Spotify isn't open

    # ---------------------------------------------------------------- Linux
    @staticmethod
    def _spotify_stream() -> int | None:
        """PulseAudio/PipeWire index of Spotify's playback stream, if it's playing."""
        try:
            out = subprocess.run(["pactl", "-f", "json", "list", "sink-inputs"], capture_output=True,
                                 text=True, timeout=3).stdout
            for s in json.loads(out or "[]"):
                props = {k.lower(): str(v).lower() for k, v in (s.get("properties") or {}).items()}
                if "spotify" in (props.get("application.process.binary", "") + props.get("application.name", "")):
                    return int(s["index"])
        except (ValueError, OSError, subprocess.SubprocessError, KeyError):
            pass
        try:                                               # older pactl: no JSON, parse the text
            out = subprocess.run(["pactl", "list", "sink-inputs"], capture_output=True, text=True, timeout=3).stdout
            for block in out.split("Sink Input #")[1:]:
                if "spotify" in block.lower():
                    return int(block.split()[0])
        except (ValueError, OSError, subprocess.SubprocessError):
            pass
        return None

    @staticmethod
    def _pipewire_stream() -> str | None:
        """PipeWire (no pactl): Spotify's playback stream, as a target for pw-record."""
        import shutil
        if not shutil.which("pw-dump") or not shutil.which("pw-record"):
            return None
        try:
            for o in json.loads(subprocess.run(["pw-dump"], capture_output=True, text=True, timeout=5).stdout or "[]"):
                props = ((o.get("info") or {}).get("props") or {})
                if props.get("media.class") == "Stream/Output/Audio" and "spotify" in (
                        str(props.get("application.name", "")) + str(props.get("application.process.binary", ""))).lower():
                    return str(props.get("object.serial") or o.get("id"))
        except (ValueError, OSError, subprocess.SubprocessError):
            pass
        return None

    @staticmethod
    def _mpris_playing() -> bool:
        """Is Spotify playing? Asked over D-Bus (MPRIS) - works without any audio tools."""
        try:
            from jeepney import DBusAddress, Properties
            from jeepney.io.blocking import open_dbus_connection
            with open_dbus_connection(bus="SESSION") as conn:
                addr = DBusAddress("/org/mpris/MediaPlayer2", bus_name="org.mpris.MediaPlayer2.spotify",
                                   interface="org.mpris.MediaPlayer2.Player")
                reply = conn.send_and_get_reply(Properties(addr).get("PlaybackStatus"), timeout=1)
                return bool(reply.body) and reply.body[0][1] == "Playing"
        except Exception:  # noqa: BLE001 - Spotify not running, no D-Bus...
            return False

    def _open_meter(self):
        """A process giving Spotify's audio as 8-bit samples, or None (PulseAudio tools, then PipeWire)."""
        import shutil
        if shutil.which("parec"):
            idx = self._spotify_stream()
            if idx is not None:
                return subprocess.Popen(
                    ["parec", f"--monitor-stream={idx}", "--raw", "--format=u8", "--channels=1",
                     f"--rate={RATE}", "--latency-msec=40"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        target = self._pipewire_stream()
        if target is not None:
            return subprocess.Popen(["pw-record", "--target", target, "--format", "u8", "--channels", "1",
                                     "--rate", str(RATE), "--latency", "40ms", "-"],
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        return None

    def _run_linux(self):
        import select

        from .linux import stop_process
        proc, looked, quiet_since = None, 0.0, None
        mpris_beat = False                                  # no level meter: dance to a steady beat instead
        while True:
            if not self.active.is_set():
                self.playing = False
                if proc:
                    stop_process(proc)
                    proc = None
                self.active.wait()
            now = time.monotonic()
            if proc is None:
                if now - looked >= 3:
                    looked = now
                    try:
                        proc = self._open_meter()
                    except OSError:
                        proc = None
                    quiet_since = None
                if proc is None:
                    mpris_beat = self._mpris_playing() if now - looked < 0.1 else mpris_beat
                    self._steady_beat(mpris_beat, now)
                    time.sleep(0.25)
                    continue
            if not select.select([proc.stdout], [], [], 0.5)[0]:   # paused: the stream goes quiet
                self._feed(0.0, time.monotonic())
                quiet_since = quiet_since or now
                if now - quiet_since > 6:                  # stream may have moved: look for it again
                    stop_process(proc)
                    proc = None
                continue
            data = proc.stdout.read1(CHUNK)
            if not data:                                   # Spotify's stream ended (closed)
                stop_process(proc)
                proc = None
                self._feed(0.0, time.monotonic())
                continue
            quiet_since = None
            self._feed(max(abs(b - 128) for b in data) / 128, time.monotonic())

    def _steady_beat(self, playing: bool, now: float):
        """Spotify is playing but we can't hear it: dance at ~120 BPM so he still dances."""
        self.playing = playing
        if playing and now - self.last_beat >= 0.5:
            self.interval, self.last_beat = 0.5, now
            self.beats += 1
