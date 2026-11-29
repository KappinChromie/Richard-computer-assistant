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
        device = cfg.get("input_device") or None
        self.stream = sd.RawInputStream(
            samplerate=RATE, blocksize=CHUNK, dtype="int16", channels=1,
            device=device, callback=self._callback,
        )
        self.floor = 100.0
        self.stream.start()
        self._calibrate()

    def _callback(self, indata, frames, t, status):
        q = self.barge_q if speaking.is_set() or busy.is_set() else self.q   # "stop" listener
        try:
            q.put_nowait(bytes(indata))
        except queue.Full:
            pass

    def _calibrate(self):
        levels = sorted(rms(self.read()) for _ in range(10))
        self.floor = max(levels[len(levels) // 2], 30.0)

    def pause(self):
        self.stream.stop()

    def resume(self):
        self.flush()
        self.stream.start()

    @property
    def threshold(self) -> float:
        return max(self.floor * self.cfg.get("gate_ratio", 2.5), self.cfg.get("min_level", 250))

    def read(self) -> bytes:
        return self.q.get()

    def level(self, chunk: bytes) -> float:
        """RMS of the chunk; also slowly tracks background noise when quiet."""
        lvl = rms(chunk)
        if lvl < self.threshold:
            self.floor = 0.97 * self.floor + 0.03 * lvl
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
        buf = None
        while time.monotonic() < deadline:
            try:
                chunk = self.q.get(timeout=0.5)
            except queue.Empty:
                continue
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
            chunk = self.read()
            buf += chunk
            if self.level(chunk) < self.threshold:
                silence += CHUNK_SEC
                if silence >= silence_needed:
                    break
            else:
                silence = 0.0
        return bytes(buf)
