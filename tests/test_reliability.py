"""Things that used to fail without anyone noticing."""
import array
import queue
import threading
import time
import types
from datetime import datetime, timedelta

import pytest

from richard import storage


# ------------------------------------------------------------------ the listening loop
@pytest.fixture
def loop(monkeypatch):
    """run.voice_loop with stand-ins for the mic, wake word, speech and AI."""
    import run
    from richard import audio, bargein, stt, wakeword
    said, asked = [], []
    mic = types.SimpleNamespace(floor=30, flush=lambda: None, record_command=lambda wait_seconds=None: None,
                                reopen=lambda: said.append("reopened"))
    monkeypatch.setattr(run, "load_vosk", lambda cfg: None)
    monkeypatch.setattr(run, "RETRY_SECONDS", 0.01, raising=False)
    monkeypatch.setattr(audio, "Mic", lambda cfg: mic)
    monkeypatch.setattr(bargein, "BargeIn", lambda *a, **k: types.SimpleNamespace(start=lambda: None))
    monkeypatch.setattr(stt, "STT", lambda *a: types.SimpleNamespace(heard_name=False, transcribe=lambda pcm, strip_wake=False: pcm))

    def go(wakes, ask):
        it = iter(wakes)

        def wait():
            w = next(it, None)
            if w is None:
                raise SystemExit                                     # end of the test
            if isinstance(w, Exception):
                raise w
            return types.SimpleNamespace(inline_audio=w, audio=w)
        monkeypatch.setattr(wakeword, "WakeListener", lambda *a: types.SimpleNamespace(
            word="richard", wait=wait, confirm=lambda hit: True))
        gui = types.SimpleNamespace(status="", you="", him="")
        agent = types.SimpleNamespace(ask=lambda t: (asked.append(t), ask(t))[1])
        tts = types.SimpleNamespace(say=lambda t: (said.append(t), True)[1], chime=lambda: None)
        with pytest.raises(SystemExit):
            run.voice_loop({"audio": {}, "wake": {}, "stt": {}, "conversation": {"followup_seconds": 0}}, agent, tts,
                           gui, types.SimpleNamespace(paused=threading.Event(), mic=None))
        return said, asked
    return go


def test_one_error_does_not_stop_him_listening(loop):
    def ask(t):
        if t == "first":
            raise RuntimeError("something unexpected")
        return "fine"
    said, asked = loop(["first", "second"], ask)
    assert asked == ["first", "second"] and said[-1] == "fine"


def test_lost_microphone_is_reopened(loop):
    from richard import audio
    said, asked = loop([audio.MicLost("no sound"), "hello"], lambda t: "hi")
    assert "reopened" in said and asked == ["hello"]


# ------------------------------------------------------------------ the microphone
@pytest.fixture
def mic():
    from richard.audio import Mic
    m = Mic.__new__(Mic)
    m.q, m.barge_q, m.cfg, m.floor = queue.Queue(), queue.Queue(), {}, 60.0
    m._setup()
    return m


def _noise(level, n=1600):
    return array.array("h", [level, -level] * (n // 2)).tobytes()


def test_silent_microphone_is_noticed(mic, monkeypatch):
    from richard import audio
    monkeypatch.setattr(audio, "LOST_AFTER", 0.2)
    t = time.monotonic()
    with pytest.raises(audio.MicLost):
        mic.read()
    assert time.monotonic() - t < 3


def test_mic_is_not_lost_while_he_talks_or_is_paused(mic, monkeypatch):
    """While Richard talks, audio goes to the "stop" listener instead: that isn't a lost mic."""
    from richard import audio, speaking
    monkeypatch.setattr(audio, "LOST_AFTER", 0.3)
    speaking.set()
    end = time.monotonic() + 0.9

    def feed():
        while time.monotonic() < end:
            mic._callback(_noise(1), 1600, None, None)
            time.sleep(0.05)
        speaking.clear()
        mic._callback(b"after", 1600, None, None)
    threading.Thread(target=feed, daemon=True).start()
    assert mic.read() == b"after"
    mic.paused = True
    threading.Timer(0.8, lambda: (setattr(mic, "paused", False), mic._callback(b"resumed", 1, None, None))).start()
    assert mic.read() == b"resumed"


def test_steady_noise_is_learned(mic):
    for _ in range(300):                                              # 30 s of a fan that just came on
        mic.level(_noise(400))
    assert mic.threshold > 400, "a steady fan must not count as speech"
    for _ in range(200):
        mic.level(_noise(40))
    assert mic.threshold <= 300, "and he must become sensitive again when it stops"


def test_talking_is_not_mistaken_for_background_noise(mic):
    for i in range(300):                                              # speech: loud with normal little gaps
        mic.level(_noise(3000 if i % 10 < 6 else 80))
    assert mic.threshold < 1000


# ------------------------------------------------------------------ reminders and alarms
def _add(r, minutes_ago=0, **kw):
    when = (datetime.now() - timedelta(minutes=minutes_ago)).isoformat()
    storage.save("reminders", storage.load("reminders", []) + [
        {"id": kw.get("id", "a"), "kind": "reminder", "text": "call mom", "when": when, "repeat": "none", **kw}])


def test_reminder_is_kept_and_retried_when_it_cannot_be_spoken(skills, monkeypatch):
    r, tries = skills("reminders"), []

    def fire(item, late):
        tries.append(item["text"])
        if len(tries) < 3:
            raise RuntimeError("audio device busy")
    monkeypatch.setattr(r, "_fire", fire)
    _add(r)
    for _ in range(5):
        r.check_due()
    assert tries == ["call mom"] * 3 and storage.load("reminders", None) == []


def test_one_bad_entry_does_not_block_the_others(skills, monkeypatch):
    r, fired = skills("reminders"), []
    monkeypatch.setattr(r, "_fire", lambda item, late: fired.append(item["text"]))
    _add(r, when="not a date", id="bad", text="broken")
    _add(r, id="good")
    r.check_due()
    assert fired == ["call mom"]


def test_repeating_alarm_moves_to_its_next_time(skills, monkeypatch):
    r = skills("reminders")
    monkeypatch.setattr(r, "_fire", lambda *a: None)
    _add(r, kind="alarm", repeat="daily")
    r.check_due()
    left = storage.load("reminders", [])
    assert len(left) == 1 and datetime.fromisoformat(left[0]["when"]) > datetime.now()


def test_alarm_rings_until_you_stop_it(skills, monkeypatch):
    from richard import busy, stop_task
    r, rings = skills("reminders"), []
    monkeypatch.setattr(r, "time", types.SimpleNamespace(sleep=lambda s: None, monotonic=time.monotonic))
    monkeypatch.setattr(r, "chime", lambda: None)

    def say(text):
        rings.append(busy.is_set())                                   # the "stop" listener must be on
        if len(rings) == 12:
            stop_task.set()
        return True
    monkeypatch.setattr(r, "say", say)
    r._fire({"kind": "alarm", "text": "", "when": datetime.now().isoformat()}, False)
    assert len(rings) == 12 and all(rings) and not busy.is_set()


# ------------------------------------------------------------------ the buddy
def test_newest_route_request_wins():
    from richard.parkour import Planner
    p, gate = Planner(), threading.Event()
    p.request(lambda: (gate.wait(), "old fall")[1], "fall")
    p.request(lambda: "new route", "route")
    time.sleep(0.1)
    gate.set()
    time.sleep(0.1)
    assert p.take("fall") is None and p.take("bed") is None
    assert p.take("route") == "new route"


def test_buddy_keeps_going_after_an_error(monkeypatch):
    from richard import pet
    p, scheduled = pet.Pet.__new__(pet.Pet), []
    p.visible = True
    p.root = types.SimpleNamespace(after=lambda ms, fn: scheduled.append(fn))
    p.runner = types.SimpleNamespace(stop=lambda: None, fall_from_here=lambda: None)
    p.parkour_active = lambda: False
    monkeypatch.setattr(p, "_frame_step", lambda: 1 / 0, raising=False)
    p._tick()
    assert len(scheduled) == 1


# ------------------------------------------------------------------ voice
def test_chime_waits_until_he_has_finished_talking(monkeypatch):
    from richard import speaking, tts
    t = tts.TTS({})
    played = []
    monkeypatch.setattr(t, "_play_chime", lambda: played.append(speaking.is_set()), raising=False)
    t.lock.acquire()
    speaking.set()
    th = threading.Thread(target=t.chime, daemon=True)
    th.start()
    time.sleep(0.2)
    assert played == [] and speaking.is_set(), "a chime must not cut in and reopen the mic"
    t.lock.release()
    th.join(2)
    assert played == [True] and not speaking.is_set()


def test_say_survives_when_no_voice_works(monkeypatch):
    from richard import speaking, tts
    t = tts.TTS({})
    monkeypatch.setattr(t, "_edge", lambda text: 1 / 0)
    monkeypatch.setattr(t, "_offline", lambda text: 1 / 0)
    t.say("hello")
    assert not speaking.is_set() and not t.lock.locked()


