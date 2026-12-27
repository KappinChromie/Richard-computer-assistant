"""He shouldn't butt into conversations, and it must be possible to stop him without saying a word."""
import re
import json
import queue
import threading
import time
import types

import pytest

from richard import storage, tools


# ------------------------------------------------------------------ second listen before waking
class Rec:
    """A stand-in for the offline recognizer: always "hears" the given words."""
    def __init__(self, text):
        self.text = text

    def Reset(self): pass
    def AcceptWaveform(self, b): return False
    def FinalResult(self): return json.dumps({"text": self.text})


@pytest.mark.parametrize("heard,ok", [
    ("richard what time is it", True), ("hey richard", True), ("what's the weather richard", True),
    ("rich hard what time is it", True),
    ("okay so where do we go", False), ("that is so odd", False), ("which hard drive should i get", False),
    ("he's a rich guy", False), ("i was at the orchard", False), ("", False)])
def test_second_listen(heard, ok):
    from richard.wakeword import WakeHit, WakeListener
    w = WakeListener.__new__(WakeListener)
    w.word, w.double_check, w.free = "richard", True, Rec(heard)
    assert w.confirm(WakeHit(None, b"\0\0" * 16000, True)) is ok


def test_second_listen_can_be_switched_off():
    from richard.wakeword import WakeHit, WakeListener
    w = WakeListener.__new__(WakeListener)
    w.word, w.double_check, w.free = "richard", False, Rec("nothing like it")
    assert w.confirm(WakeHit(None, b"", True))


# ------------------------------------------------------------------ the conversation loop
@pytest.fixture
def loop(monkeypatch):
    import run
    from richard import audio, bargein, stt, wakeword
    out = types.SimpleNamespace(said=[], asked=[], chimes=0, gui=types.SimpleNamespace(status="", you="", him=""))
    mic = types.SimpleNamespace(floor=30, flush=lambda: None, record_command=lambda wait_seconds=None: None,
                                cancel=lambda: None)
    monkeypatch.setattr(run, "load_vosk", lambda cfg: None)
    monkeypatch.setattr(run, "RETRY_SECONDS", 0.01)
    monkeypatch.setattr(audio, "Mic", lambda cfg: mic)
    monkeypatch.setattr(bargein, "BargeIn", lambda *a, **k: types.SimpleNamespace(start=lambda: None))
    monkeypatch.setattr(stt, "STT", lambda *a: types.SimpleNamespace(heard_name=False, transcribe=lambda pcm, strip_wake=False: pcm))

    def go(wakes, ask, confirm=True):
        it = iter(wakes)

        def wait():
            w = next(it, None)
            if w is None:
                raise SystemExit
            return types.SimpleNamespace(inline_audio=w, audio=w)
        monkeypatch.setattr(wakeword, "WakeListener", lambda *a: types.SimpleNamespace(
            word="richard", wait=wait, confirm=lambda hit: confirm))
        agent = types.SimpleNamespace(ask=lambda t: (out.asked.append(t), ask(t))[1])

        def chime():
            out.chimes += 1
        tts = types.SimpleNamespace(say=lambda t: (out.said.append(t), True)[1], chime=chime, stop=lambda: None)
        with pytest.raises(SystemExit):
            run.voice_loop({"audio": {}, "wake": {}, "stt": {}, "conversation": {"followup_seconds": 0}}, agent, tts,
                           out.gui, types.SimpleNamespace(paused=threading.Event(), mic=None))
        return out
    return go


def test_unconfirmed_wake_does_nothing_at_all(loop):
    out = loop(["dude just take the earlier train"], lambda t: "I heard you", confirm=False)
    assert out.asked == [] and out.said == [] and out.chimes == 0


def test_overheard_talk_gets_no_answer(loop):
    out = loop(["that boss fight was ridiculous", "what time is it"], lambda t: "" if "boss" in t else "It's noon.")
    assert out.said == ["It's noon."]


def test_stopping_him_while_he_thinks_means_he_never_speaks(loop):
    from richard import hush

    def ask(t):
        hush.hush()
        return "a very long answer"
    assert loop(["tell me a story"], ask).said == []


# ------------------------------------------------------------------ the AI recognising overheard talk
def _agent(reply, calls=()):
    from richard import agent
    todo = list(calls)

    class LLM:
        def chat(self, m, t):
            return todo.pop(0) if todo else {"content": reply}
    return agent.Agent({}, LLM())


@pytest.mark.parametrize("reply", ["[ignore]", " [ignore]. ", "[IGNORE] They're talking to someone else."])
def test_overheard_talk_is_forgotten(reply):
    a = _agent(reply)
    a.history = []
    assert a.ask("The neighbour borrowed our ladder again.") == ""
    assert a.history == [] and storage.load("conversation", []) == []


def test_normal_answers_are_untouched():
    assert _agent("It's noon.").ask("what time is it") == "It's noon."


# ------------------------------------------------------------------ silent stop
def test_hush_stops_speech_recording_and_tasks(monkeypatch):
    from richard import hush, stop_task
    done = []
    monkeypatch.setattr(tools.app, "tts", types.SimpleNamespace(stop=lambda: done.append("voice")))
    monkeypatch.setattr(tools.app, "mic", types.SimpleNamespace(cancel=lambda: done.append("mic")))
    hush.hush()
    assert done == ["voice", "mic"] and stop_task.is_set() and hush.hushed.is_set()


def test_pause_also_shuts_him_up(monkeypatch):
    import run
    from richard import hush
    hush.hushed.clear()
    monkeypatch.setattr(tools.app, "tts", None)
    monkeypatch.setattr(tools.app, "mic", None)
    run.Controls().pause()
    assert hush.hushed.is_set()


def test_cancelling_ends_a_recording_at_once():
    from richard.audio import Mic
    m = Mic.__new__(Mic)
    m.q, m.barge_q, m.cfg, m.floor = queue.Queue(), queue.Queue(), {}, 60.0
    m._setup()
    threading.Timer(0.2, m.cancel).start()
    t = time.monotonic()
    assert m.record_command(wait_seconds=5) is None and time.monotonic() - t < 1.5


@pytest.mark.parametrize("combo,want", [("ctrl+alt+space", (0x0003, 0x20)), ("ctrl+alt+backspace", (0x0003, 0x08)), ("ctrl+shift+f9", (0x0006, 0x78)),
                                        ("", None), ("nonsense", None)])
def test_hotkey_parsing(combo, want):
    from richard import hush
    assert hush.parse_hotkey(combo) == want


@pytest.mark.parametrize("transcript,name", [("Richard, open Spotify", True), ("Hey Richard what time is it", True),
                                             ("Dude, just take the earlier train instead.", False),
                                             ("The neighbour borrowed our ladder again.", False)])
def test_only_a_transcript_with_his_name_counts_as_certain(monkeypatch, transcript, name):
    from richard import stt
    s = stt.STT.__new__(stt.STT)
    s.order, s.wake_re, s.heard_name = ["x"], re.compile(r"^\W*(?:(?:hey|ok|okay|yo)\W+)?richard\b\W*", re.I), None
    s._x = lambda pcm: transcript
    assert s.transcribe(b"", strip_wake=True) and s.heard_name is name


def test_loop_uses_the_transcript_to_decide():
    from conftest import ROOT
    assert "sure = bool(text) and stt.heard_name" in (ROOT / "run.py").read_text(encoding="utf-8")
