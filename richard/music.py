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

    def _run_linux(self):
        proc, idx, looked = None, None, 0.0
        while True:
            if not self.active.is_set():
                self.playing = False
                if proc:
                    proc.kill()
                    proc = None
                self.active.wait()
            now = time.monotonic()
            if proc is None:
                if now - looked < 3:
                    time.sleep(0.5)
                    continue
                looked, idx = now, self._spotify_stream()
                if idx is None:
                    self._feed(0.0, now)
                    continue
                try:
                    proc = subprocess.Popen(
                        ["parec", f"--monitor-stream={idx}", "--raw", "--format=u8", "--channels=1",
                         f"--rate={RATE}", "--latency-msec=40"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                except OSError:                            # no parec: nothing to dance to
                    looked = now + 3600
                    continue
            import select
            if not select.select([proc.stdout], [], [], 0.5)[0]:   # paused: the stream goes quiet
                self._feed(0.0, time.monotonic())
                continue
            data = proc.stdout.read1(CHUNK)
            if not data:                                   # Spotify's stream ended (closed)
                proc.kill()
                proc = None
                self._feed(0.0, time.monotonic())
                continue
            self._feed(max(abs(b - 128) for b in data) / 128, time.monotonic())
