"""Richard should stay light: on memory, and on the free AI limits."""
import json
import os
import subprocess
import sys

import pytest
from conftest import ROOT, WINDOWS

from richard import storage, tools

NEEDS = [                                                  # what you say -> skill groups it can't do without
    ("open my downloads folder", {"files"}), ("find my resume", {"files"}), ("open discord", set()),
    ("turn it up", {"media"}), ("turn the volume down a bit", {"media"}), ("mute chrome", {"media"}),
    ("set firefox to 30 percent", {"media"}), ("pause", {"media", "spotify"}), ("skip this song", {"spotify"}),
    ("play mr brightside on spotify", {"spotify"}), ("what song is this", {"spotify"}),
    ("add milk to my shopping list", {"memory"}), ("take a note: buy milk", {"memory"}), ("remember i live in chicago", {"memory"}),
    ("wake me up at 7", {"reminders"}), ("remind me to call mom at 6", {"reminders"}), ("set a 10 minute timer", {"timers"}),
    ("what's on my screen", {"pc"}), ("what's using my cpu", {"pc"}), ("turn on dark mode", {"pc"}),
    ("type see you at five", {"writing"}), ("summarize what i copied", {"writing"}), ("translate my clipboard", {"writing"}),
    ("open discord and send hi to sam", {"app_control"}), ("click sign in", {"app_control"}),
    ("follow me", {"richard_self"}), ("chill out", {"richard_self"}), ("take off the boots", {"richard_self"}),
    ("let's play tag", {"richard_self"}), ("show yourself", {"richard_self"}), ("talk faster", {"richard_self"}),
    ("i'm done playing", {"richard_self"}), ("unequip everything", {"richard_self"}),
    ("remember when i say wake up to open spotify", {"routines"}), ("what are my routines", {"routines"})]


def _pick(text):
    from richard import router
    return router.pick(text, [], tools.all_groups(), tools.group_of)


@pytest.mark.parametrize("text,need", NEEDS)
def test_needed_skills_are_sent(skills, text, need):
    assert need & tools.all_groups() <= _pick(text)


@pytest.mark.parametrize("text", ["what time is it", "what's the weather tomorrow", "how much is it in euros",
                                  "who won the game last night in my city", "tell me a joke", "open discord",
                                  "what's the capital of France", "is it going to rain on me"])
def test_simple_questions_stay_small(skills, text):
    from richard import router
    extra = _pick(text) - router.CORE
    assert len(extra) <= 1, f"{text!r} also sent {extra}"


def test_no_request_comes_close_to_the_free_limit(skills):
    """Groq's free limit is 8,000 tokens a minute, and most requests take two rounds."""
    from richard.agent import HEARD_NOTE, SYSTEM
    big = max((len(json.dumps(tools.schemas(_pick(t)))) + len(SYSTEM) + len(HEARD_NOTE)) // 4 for t, _ in NEEDS)
    assert big < 4000, f"~{big} tokens"


def test_memories_cannot_flood_every_request(skills):
    storage.save("facts", [{"fact": f"fact number {i} " + "x" * 500, "kind": "clarification" if i % 2 else ""}
                           for i in range(300)])
    text = skills("memory")._facts_for_prompt()
    assert len(text) < 9000 and "fact number 299 " in text and "fact number 298 " in text


def test_buddy_pictures_have_a_limit():
    from richard import pet
    p = pet.Pet.__new__(pet.Pet)
    p.cache, p.px = pet.OrderedDict(), 3
    p._draw_frame = lambda pose, left: (pose, left)
    for i in range(3000):
        p._frame(i, False)
    assert len(p.cache) <= pet.MAX_FRAMES
    p._frame(2999, False), p._frame(1, True)
    assert (2999, False, 3) in p.cache


@pytest.mark.skipif(not (WINDOWS and (ROOT / "models/vosk-model-small-en-us-0.15").exists()), reason="needs the model")
def test_speech_model_is_loaded_once(tmp_path):
    """Checking a wake word in Settings used to load a second copy (+120 MB)."""
    code = ("import psutil, richard\n"
            "from richard import speech_model, settings_ui\n"
            "cfg = {'wake': {'model_path': 'models/vosk-model-small-en-us-0.15'}}\n"
            "a = speech_model.load(cfg); mb = lambda: psutil.Process().memory_info().private // 2**20; one = mb()\n"
            "ok = settings_ui._in_vocabulary('jarvis', cfg), settings_ui._in_vocabulary('zxqwv', cfg)\n"
            "print(mb() - one, *ok, speech_model.load(cfg) is a)")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60,
                         env={**os.environ, "RICHARD_HOME": str(tmp_path)})
    more, known, unknown, same = out.stdout.split()
    assert int(more) < 60 and (known, unknown, same) == ("True", "False", "True"), out.stdout
