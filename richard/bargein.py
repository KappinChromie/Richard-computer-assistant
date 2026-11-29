"""Listens only while Richard is talking (or working an app for you), for "stop"."""
import json
import logging
import queue
import threading
import time

from vosk import KaldiRecognizer

from .audio import RATE

log = logging.getLogger("richard.bargein")
STOP_WORDS = {"stop", "quiet"}
PHRASES = {"stop", "richard stop", "stop richard", "okay stop", "be quiet"}


class BargeIn(threading.Thread):
    def __init__(self, model, mic, tts, min_conf=0.8, word="richard"):
        super().__init__(daemon=True, name="barge-in")
        global PHRASES
        PHRASES = {"stop", f"{word} stop", f"stop {word}", "okay stop", "be quiet"}
        grammar = sorted(PHRASES) + ["[unk]"]
        self.rec = KaldiRecognizer(model, RATE, json.dumps(grammar))
        self.rec.SetWords(True)
        self.mic, self.tts, self.min_conf = mic, tts, min_conf

    def _heard_stop(self, result: dict) -> bool:
        words = result.get("result", [])
        # a short utterance ("stop", "Richard stop", "be quiet") - not a long sentence that contains it
        return len(words) <= 4 and any(w.get("word") in STOP_WORDS and w.get("conf", 0) >= self.min_conf
                                       for w in words)

    def run(self):
        last, prev, steady = 0.0, "", 0
        while True:
            chunk = self.mic.barge_q.get()
            now = time.monotonic()
            if now - last > 0.5:            # a new stretch of Richard talking
                self.rec.Reset()
                prev, steady = "", 0
            last = now
            if self.rec.AcceptWaveform(chunk):
                heard = self._heard_stop(json.loads(self.rec.Result()))
                prev, steady = "", 0
            else:
                # Partial guesses flicker past "stop" in normal speech, so only trust one that is
                # exactly a stop phrase and stays the same for 5 chunks (0.5 s; 4-6 all passed tests).
                # Needed because Richard's own voice from the speakers can stop a final result arriving.
                p = json.loads(self.rec.PartialResult()).get("partial", "")
                steady = steady + 1 if p == prev else 1
                prev = p
                heard = p in PHRASES and steady >= 5
            if heard:
                log.info("heard 'stop' - interrupting")
                from . import stop_task
                stop_task.set()                     # also ends an app-control task
                self.tts.stop()
                self.rec.Reset()
                prev, steady = "", 0
                try:
                    while True:
                        self.mic.barge_q.get_nowait()
                except queue.Empty:
                    pass
