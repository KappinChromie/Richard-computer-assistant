"""Text-to-speech. Edge neural voice (free, online) with an offline fallback.

Windows: plays through the built-in MCI player (no extra libraries); offline voice = SAPI.
Linux:   plays through miniaudio; offline voice = espeak-ng (if installed).
Speech can be interrupted from another thread with stop() (the "stop" voice command).
"""
import asyncio
import ctypes
import io
import logging
import math
import os
import re
import struct
import tempfile
import threading
import time
import shutil
import subprocess
import wave

from . import paths, speaking, storage

log = logging.getLogger("richard.tts")
if paths.IS_WINDOWS:
    import winsound
    _mci = ctypes.windll.winmm.mciSendStringW
    _mci.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_void_p]


def _clean(text: str) -> str:
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"[*_#`>|]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _make_chime(volume: int = 100) -> bytes:
    rate, buf = 22050, io.BytesIO()
    frames = bytearray()
    for freq, dur in ((880, 0.07), (1320, 0.09)):
        n = int(rate * dur)
        for i in range(n):
            env = min(1.0, i / 200, (n - i) / 400)
            frames += struct.pack("<h", int(9000 * volume / 100 * env * math.sin(2 * math.pi * freq * i / rate)))
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(frames)
    return buf.getvalue()


class TTS:
    def __init__(self, cfg):
        saved = storage.load("voice", {})
        self.engine = cfg.get("engine", "edge")
        self.voice = saved.get("voice", cfg.get("voice", "en-GB-RyanNeural"))
        self.rate = int(saved.get("rate", 0))          # percent faster/slower
        self.volume = max(5, min(100, int(saved.get("volume", 100))))   # how loud he talks (% of full)
        self.lock = threading.Lock()
        self._stop = threading.Event()
        self._chime_for = None
        self._chime_wav = b""

    @property
    def _chime(self) -> bytes:
        if self._chime_for != self.volume:              # the chime follows his voice volume
            self._chime_wav, self._chime_for = _make_chime(self.volume), self.volume
        return self._chime_wav

    def save_settings(self):
        storage.save("voice", {"voice": self.voice, "rate": self.rate, "volume": self.volume})

    def stop(self):
        if speaking.is_set():
            self._stop.set()

    def chime(self):
        with self.lock:                                 # never in the middle of a sentence
            speaking.set()
            try:
                self._play_chime()
            except Exception as e:  # noqa: BLE001 - a missing beep mustn't stop anything
                log.warning("couldn't play the chime: %s", e)
            finally:
                time.sleep(0.05)
                speaking.clear()

    def _play_chime(self):
        if paths.IS_WINDOWS:
            winsound.PlaySound(self._chime, winsound.SND_MEMORY)
        else:
            self._play_pcm_file(self._chime)

    def say(self, text: str) -> bool:
        """Speak text. Returns False if interrupted."""
        text = _clean(text)
        if not text:
            return True
        log.info("Richard: %s", text)
        with self.lock:
            self._stop.clear()
            speaking.set()
            try:
                if self.engine == "edge":
                    try:
                        self._edge(text)
                        return not self._stop.is_set()
                    except Exception as e:  # noqa: BLE001
                        log.warning("Edge TTS failed (%s), using offline voice", e)
                try:
                    self._offline(text)
                except Exception:  # noqa: BLE001 - the reply is still shown in the window
                    log.exception("the offline voice failed too")
                return not self._stop.is_set()
            finally:
                time.sleep(0.25)        # let the room echo die down
                speaking.clear()

    def _edge(self, text: str):
        import edge_tts

        async def fetch() -> bytes:
            data = bytearray()
            comm = edge_tts.Communicate(text, self.voice, rate=f"{self.rate:+d}%")
            async for c in comm.stream():
                if c["type"] == "audio":
                    data += c["data"]
            return bytes(data)

        mp3 = asyncio.run(fetch())
        if self._stop.is_set():
            return
        if not paths.IS_WINDOWS:
            self._play_pcm_file(mp3)
            return
        fd, path = tempfile.mkstemp(suffix=".mp3", prefix="richard_")
        with os.fdopen(fd, "wb") as f:
            f.write(mp3)
        alias = f"r{threading.get_ident()}"
        status = ctypes.create_unicode_buffer(64)
        try:
            if _mci(f'open "{path}" type mpegvideo alias {alias}', None, 0, None) != 0:
                raise RuntimeError("could not open audio")
            _mci(f"setaudio {alias} volume to {self.volume * 10}", None, 0, None)    # 0-1000
            _mci(f"play {alias}", None, 0, None)
            while not self._stop.is_set():
                _mci(f"status {alias} mode", status, 64, None)
                if status.value != "playing":
                    break
                time.sleep(0.05)
            _mci(f"stop {alias}", None, 0, None)
        finally:
            _mci(f"close {alias}", None, 0, None)
            try:
                os.remove(path)
            except OSError:
                pass

    def _play_pcm_file(self, data: bytes):
        """Linux: decode MP3/WAV bytes and play them with miniaudio; stops early on stop()."""
        import miniaudio
        dec = miniaudio.decode(data, output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1, sample_rate=24000)
        samples = dec.samples
        if self.volume < 100:                                  # quieter: scale the samples
            import array
            f = self.volume / 100
            samples = array.array("h", (int(s * f) for s in samples))
        stop = self._stop

        def stream():
            frames = yield b""
            pos = 0
            while pos < len(samples) and not stop.is_set():
                chunk = samples[pos:pos + frames]
                pos += frames
                frames = yield chunk

        gen = stream()
        next(gen)
        with miniaudio.PlaybackDevice(output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1,
                                      sample_rate=24000) as dev:
            dev.start(gen)
            end = time.monotonic() + len(samples) / 24000 + 0.15
            while time.monotonic() < end and not stop.is_set():
                time.sleep(0.03)

    def _offline(self, text: str):
        if paths.IS_WINDOWS:
            return self._sapi(text)
        tool = shutil.which("espeak-ng") or shutil.which("espeak") or shutil.which("spd-say")
        if not tool:
            log.warning("no offline voice on this system (install espeak-ng)")
            return
        if "espeak" in tool:
            args = [tool, "-s", str(int(175 * (1 + self.rate / 100))), "-a", str(self.volume), text]
        else:                                           # spd-say: volume -100..100, 0 = normal
            args = [tool, "-w", "-i", str(self.volume - 100), text]
        p = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        while p.poll() is None:
            if self._stop.is_set():
                from .linux import stop_process
                stop_process(p)
                break
            time.sleep(0.05)

    def _sapi(self, text: str):
        import comtypes
        import comtypes.client
        try:
            comtypes.CoInitialize()
        except OSError:
            pass
        v = comtypes.client.CreateObject("SAPI.SpVoice")
        v.Rate = max(-10, min(10, self.rate // 10))
        v.Volume = self.volume                          # 0-100
        v.Speak(text, 1)                                # async
        while not v.WaitUntilDone(50):
            if self._stop.is_set():
                v.Speak("", 3)                          # purge
                break
