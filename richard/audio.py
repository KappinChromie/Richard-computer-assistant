"""Microphone input with a cheap loudness gate. No numpy needed."""
import io
import math
import queue
import time
import wave
from array import array
from collections import deque

def _use_bundled_portaudio():
    """Linux AppImage: PortAudio ships inside the app, but sounddevice only searches system
    locations. Point it at the bundled copy."""
    import sys
    if not (getattr(sys, "frozen", False) and sys.platform.startswith("linux")):
        return
    import ctypes.util
    import glob
    import os
    libs = glob.glob(os.path.join(sys._MEIPASS, "**", "libportaudio.so*"), recursive=True)
    if libs:
        real = ctypes.util.find_library
        ctypes.util.find_library = lambda name: libs[0] if "portaudio" in name else real(name)


_use_bundled_portaudio()
import sounddevice as sd  # noqa: E402

from . import busy, speaking

RATE = 16000
CHUNK = 1600                      # 0.1 s of 16-bit mono audio
CHUNK_SEC = CHUNK / RATE
LOST_AFTER = 4.0                  # no audio at all for this long = the mic went away


class MicLost(RuntimeError):
    """The microphone stopped sending audio (unplugged, Bluetooth dropped, PC slept...)."""


def rms(chunk: bytes) -> float:
    a = array("h", chunk)
    if not a:
        return 0.0
    return math.sqrt(sum(x * x for x in a) / len(a))


def to_wav(pcm: bytes) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)
    return buf.getvalue()


class Mic:
    def __init__(self, cfg):
        self.cfg = cfg
        self.q: queue.Queue[bytes] = queue.Queue(maxsize=300)
        # While Richard talks, audio goes here instead (only used to hear "stop").
        self.barge_q: queue.Queue[bytes] = queue.Queue(maxsize=50)
        self.floor = 100.0
        self._setup()
        self._open()
        self._calibrate()

    def _setup(self):
        self.paused = False
        self._cancel = False
        self.last_audio = time.monotonic()
        self.recent: deque[float] = deque(maxlen=100)        # loudness of the last 10 seconds
        self._n = 0

    def _open(self):
        self.stream = sd.RawInputStream(
            samplerate=RATE, blocksize=CHUNK, dtype="int16", channels=1,
            device=self.cfg.get("input_device") or None, callback=self._callback,
        )
        self.stream.start()
        self.last_audio = time.monotonic()

    def reopen(self):
        """Connect again after MicLost. PortAudio only sees newly plugged-in devices after a restart."""
        try:
            self.stream.close()
        except Exception:  # noqa: BLE001 - it's already gone
            pass
        sd._terminate()
        sd._initialize()
        self.flush()
        self._open()

    def _callback(self, indata, frames, t, status):
        self.last_audio = time.monotonic()
        q = self.barge_q if speaking.is_set() or busy.is_set() else self.q   # "stop" listener
        try:
            q.put_nowait(bytes(indata))
        except queue.Full:
            pass

    def _calibrate(self):
        levels = sorted(rms(self.read()) for _ in range(10))
        self.floor = max(levels[len(levels) // 2], 30.0)

    def cancel(self):
        """Stop recording a command right now (it returns None)."""
        self._cancel = True

    def pause(self):
        self.paused = True
        try:
            self.stream.stop()
        except Exception:  # noqa: BLE001 - unplugged: read() reports it after resume
            pass

    def resume(self):
        self.flush()
        self.last_audio = time.monotonic()
        self.paused = False
        try:
            self.stream.start()
        except Exception:  # noqa: BLE001 - unplugged while paused: read() reports it
            pass

    @property
    def threshold(self) -> float:
        return max(self.floor * self.cfg.get("gate_ratio", 2.5), self.cfg.get("min_level", 250))

    def read(self, command: bool = False) -> bytes | None:
        """The next 0.1 s of audio. Raises MicLost if the mic has gone quiet at the driver level
        (even a silent room sends audio). While Richard talks, audio goes to barge_q: that's not lost."""
        while True:
            if command and self._cancel:
                return None
            try:
                return self.q.get(timeout=min(0.5, LOST_AFTER))
            except queue.Empty:
                now = time.monotonic()
                if self.paused:
                    self.last_audio = now
                    if command:
                        return None
                elif now - self.last_audio > LOST_AFTER:
                    raise MicLost("no sound from the microphone") from None

    def level(self, chunk: bytes) -> float:
        """RMS of the chunk; also slowly tracks background noise when quiet."""
        lvl = rms(chunk)
        self.recent.append(lvl)
        self._n += 1
        if lvl < self.threshold:
            self.floor = 0.97 * self.floor + 0.03 * lvl
        elif self._n % 10 == 0 and len(self.recent) == self.recent.maxlen:
            # louder than "background" for 10 s without the little gaps speech has: it IS the
            # background now (a fan, air conditioning...), so learn it
            quietest = sorted(self.recent)[len(self.recent) // 5]
            if quietest > self.threshold:
                self.floor = quietest
        return lvl

    def flush(self):
        for q in (self.q, self.barge_q):
            while not q.empty():
                try:
                    q.get_nowait()
                except queue.Empty:
                    break

    def record_command(self, wait_seconds: float | None = None) -> bytes | None:
        """Wait for speech, record until a pause. Returns raw PCM or None."""
        cfg = self.cfg
        pre: deque[bytes] = deque(maxlen=3)
        wait = cfg.get("no_speech_timeout", 5) if wait_seconds is None else wait_seconds
        deadline = time.monotonic() + wait
        buf, self._cancel = None, False
        while time.monotonic() < deadline:
            chunk = self.read(command=True)
            if chunk is None:
                return None
            if self.level(chunk) > self.threshold:
                buf = bytearray(b"".join(pre) + chunk)
                break
            pre.append(chunk)
        if buf is None:
            return None

        max_bytes = int(cfg.get("max_record_seconds", 15) * RATE * 2)
        silence_needed = cfg.get("silence_seconds", 1.0)
        silence = 0.0
        while len(buf) < max_bytes:
            chunk = self.read(command=True)
            if chunk is None:                                  # you pressed Pause or Stop: forget it
                return None
            buf += chunk
            if self.level(chunk) < self.threshold:
                silence += CHUNK_SEC
                if silence >= silence_needed:
                    break
            else:
                silence = 0.0
        return bytes(buf)
