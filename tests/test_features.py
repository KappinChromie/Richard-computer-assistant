"""Everyday features that used to do the wrong thing."""
import threading
import types

import pytest
from conftest import WINDOWS

from richard import storage, tools


# ------------------------------------------------------------------ routines
@pytest.mark.parametrize("saved,said", [
    ("gaming mode on", "gaming mode off"), ("work mode 1", "work mode 2"), ("turn the lights on", "turn the lights off"),
    ("wake up", "make up"), ("unlock the door", "lock the door"), ("connect headphones", "disconnect headphones"),
    ("wake up", "wake me up at 7"), ("movie time", "it is movie time tomorrow"), ("mute discord", "unmute discord")])
def test_routine_never_fires_on_a_different_phrase(saved, said):
    from richard import routines
    routines.save(saved, "x")
    assert routines.find(said) is None


@pytest.mark.parametrize("saved,said", [
    ("wake up", "Richard, wake up!"), ("wake up", "wakeup"), ("wake up", "hey richard please wake up now"),
    ("movie time", "movie times"), ("gaming mode", "Gaming mode."), ("good night", "goodnight"),
    ("start streaming", "start streamin")])
def test_routine_fires_despite_small_slips(saved, said):
    from richard import routines
    routines.save(saved, "x")
    assert routines.find(said)["trigger"] == saved


def test_deleting_a_routine_never_removes_another_one(skills):
    from richard import routines
    routines.save("movie night", "x")
    assert "movie night" in tools.call("delete_routine", {"trigger": "movie time"})      # tells you what exists
    assert len(routines.all_routines()) == 1
    tools.call("delete_routine", {"trigger": "movie night routine"})
    assert routines.all_routines() == []


# ------------------------------------------------------------------ saved data
def test_damaged_file_is_recovered_from_the_backup():
    storage.save("facts", ["one"])
    storage.save("facts", ["one", "two"])
    (storage.DATA / "facts.json").write_text('["one", "tw', encoding="utf-8")
    assert storage.load("facts", []) == ["one"], "the previous version should come back"


def test_damaged_file_is_never_silently_overwritten():
    (storage.DATA / "facts.json").write_text('["precious", "tw', encoding="utf-8")
    storage.save("facts", storage.load("facts", []) + ["new"])
    kept = [f.read_text(encoding="utf-8") for f in storage.DATA.glob("facts.damaged*")]
    assert kept == ['["precious", "tw']
    for f in storage.DATA.glob("*.damaged*"):
        f.unlink()


def test_changes_from_two_places_at_once_are_all_kept():
    def add(n):
        for i in range(20):
            storage.update("facts", [], lambda items: items + [f"{n}-{i}"])
    ts = [threading.Thread(target=add, args=(n,)) for n in range(4)]
    [t.start() for t in ts], [t.join() for t in ts]
    assert len(storage.load("facts", [])) == 80


def test_damaged_settings_file_is_kept():
    from richard import config, paths
    paths.USER_SETTINGS.write_text("[tts\nbroken", encoding="utf-8")
    config.save_user_settings({"tts": {"engine": "sapi"}})
    kept = list(paths.USER_SETTINGS.parent.glob("settings.damaged*"))
    assert config.user_settings()["tts"]["engine"] == "sapi" and len(kept) == 1
    kept[0].unlink(), paths.USER_SETTINGS.unlink()


# ------------------------------------------------------------------ files
def test_blank_file_search_asks_for_a_name(skills):
    assert "Error" not in tools.call("find_file", {"name": "  "})


@pytest.mark.skipif(not WINDOWS, reason="Windows search index")
def test_fast_search_works_from_any_thread(skills, monkeypatch):
    """It silently found nothing unless Windows' COM system was set up on that thread."""
    import comtypes.client
    f, ok = skills("files"), []
    real = comtypes.client.CreateObject

    def create(name):
        ok.append(real("Scripting.Dictionary") is not None)            # fails without COM on this thread
        raise RuntimeError("enough for the test")
    monkeypatch.setattr(comtypes.client, "CreateObject", create)
    t = threading.Thread(target=lambda: f._index_search("x"))
    t.start(), t.join()
    assert ok == [True]


# ------------------------------------------------------------------ the AI connection
def _llm(cooldown=True):
    import os
    import time

    from richard import llm
    os.environ["TEST_K"] = "x"
    x = llm.LLM({"providers": [{"name": "p", "base_url": "http://127.0.0.1:9", "model": "m", "key_env": "TEST_K"}]})
    x.cooldown = {"p": time.monotonic() + 60} if cooldown else {}
    return x


def test_rate_limit_is_not_reported_as_missing_keys():
    from richard import llm
    with pytest.raises(llm.AllProvidersFailed) as e:
        _llm().chat([], [])
    assert "keys" not in str(e.value) and "busy" in str(e.value)
    with pytest.raises(llm.AllProvidersFailed) as e:
        llm.LLM({"providers": []}).chat([], [])
    assert "keys" in str(e.value)


def test_user_hears_why_it_failed():
    from richard import agent, llm
    assert "minute" in agent.Agent({}, _llm()).ask("hi")
    assert "key" in agent.Agent({}, llm.LLM({"providers": []})).ask("hi")


def test_failed_request_leaves_nothing_behind():
    from richard import agent, llm

    class LLM:
        n = 0

        def chat(self, m, t):
            self.n += 1
            if self.n == 1:
                return {"content": "", "tool_calls": [{"id": "1", "function": {"name": "get_datetime", "arguments": "{}"}}]}
            raise llm.AllProvidersFailed("x")
    a = agent.Agent({}, LLM())
    a.history = [{"role": "user", "content": "before"}, {"role": "assistant", "content": "ok"}]
    a.ask("what time is it")
    assert [m["content"] for m in a.history] == ["before", "ok"]


@pytest.mark.parametrize("text,want", [
    ("how is necessary spelled", False), ("what did he mean when I said that", False), ("tell Sam I meant to call him", False),
    ("open spotify", False), ("how do you know what I said", False),
    ("you misunderstood me", True), ("no, that's not right, it's Discord", True), ("no I said Discord", True),
    ("I meant the web version", True), ("when I say open chess, I mean the web version", True),
    ("Kaylee is spelled K A Y L E E", True), ("that's wrong", True)])
def test_correction_detector(text, want):
    from richard.agent import CORRECTION
    assert bool(CORRECTION.search(text)) is want


# ------------------------------------------------------------------ Spotify
@pytest.fixture
def spotify(monkeypatch, skills):
    from richard import spotify as sp
    s = types.SimpleNamespace(opened=[], calls=[], now=None)
    monkeypatch.setattr(sp, "current", lambda: s.now)
    monkeypatch.setattr(sp, "device_id", lambda *a, **k: (s.opened.append(1), "dev")[1])
    monkeypatch.setattr(sp, "api", lambda m, p, **k: s.calls.append(p))
    return s


@pytest.mark.parametrize("action", ["pause", "next", "previous", "shuffle_on"])
def test_controls_never_open_spotify(spotify, action):
    out = tools.call("spotify_control", {"action": action})
    assert spotify.opened == [] and spotify.calls == [] and "isn't" in out


def test_pause_works_when_playing(spotify):
    spotify.now = {"is_playing": True, "device": {"id": "pc"}}
    tools.call("spotify_control", {"action": "pause"})
    assert spotify.calls == ["/me/player/pause?device_id=pc"] and spotify.opened == []


def test_resume_may_still_open_spotify(spotify):
    tools.call("spotify_control", {"action": "resume"})
    assert spotify.opened == [1]


# ------------------------------------------------------------------ small things
@pytest.mark.parametrize("label,want", [("10 minute timer", "Started the 10 minute timer for 10 minutes."),
                                        ("pizza", "Started the pizza timer for 10 minutes."),
                                        ("", "Started the timer for 10 minutes.")])
def test_timer_names(skills, label, want):
    assert tools.call("set_timer", {"seconds": 600, "label": label}) == want
    tools.call("cancel_timer", {})


def test_hide_and_seek_can_start_without_desktop_icons_on_linux(skills, monkeypatch):
    from richard import world
    rs, started = skills("richard_self"), []
    monkeypatch.setattr(rs, "IS_WINDOWS", False)
    monkeypatch.setattr(world, "desktop_icons", lambda *a: [])
    monkeypatch.setattr(tools.app, "pet", types.SimpleNamespace(
        do=lambda *a: started.append(a), info=lambda: {"visible": True, "mode": "follow", "items": [], "game": None},
        show=lambda: None))
    out = rs.start_buddy_game("hide_and_seek")
    assert ("start_game", "hide_and_seek") in started, out


def test_skipped_update_is_not_offered_again(monkeypatch):
    from richard import config, paths, updater
    offered, naps = [], []

    def sleep(s):
        naps.append(s)
        if len(naps) == 2:
            config.save_user_settings({"updates": {"skipped": "9.9.9"}})      # you press "skip this version"
        if len(naps) > 3:
            raise SystemExit
    monkeypatch.setattr(updater, "time", types.SimpleNamespace(sleep=sleep))
    monkeypatch.setattr(updater, "check", lambda: {"newer": True, "version": "9.9.9"})
    monkeypatch.setattr(updater.threading, "Thread", lambda target, **k: types.SimpleNamespace(start=target))
    with pytest.raises(SystemExit):
        updater.start_background_checks(types.SimpleNamespace(call=lambda fn: offered.append(1)), {})
    paths.USER_SETTINGS.unlink()
    assert len(offered) == 1


@pytest.fixture
def tk():
    import tkinter
    try:
        root = tkinter.Tk()
    except tkinter.TclError:
        pytest.skip("no display")
    root.withdraw()
    yield root
    root.destroy()


def test_settings_wheel_works_everywhere_and_cleans_up(tk, monkeypatch):
    from richard import settings_ui
    monkeypatch.setattr(settings_ui.SettingsWindow, "_bg", lambda self, work, done: None)
    count = lambda ev: (tk.bind_all(ev) or "").count("if {")                                     # noqa: E731
    before = count("<MouseWheel>")
    s = settings_ui.SettingsWindow(tk, None)
    s.win.withdraw()
    assert all(s.win.bind(ev) for ev in ("<MouseWheel>", "<Button-4>", "<Button-5>"))
    s.win.destroy()
    assert count("<MouseWheel>") == before



def test_forgetting_one_thing_keeps_the_rest(skills):
    facts = ["The user's home city is Chicago", "The user's dog is called Biscuit",
             "When the user says 'start Roblox' they mean Roblox Player", "The user's coffee order is a flat white"]
    storage.save("facts", [{"fact": f} for f in facts])
    out = tools.call("forget", {"about": "what the user said about starting roblox"})
    assert [f["fact"] for f in storage.load("facts", [])] == [facts[0], facts[1], facts[3]], out
    tools.call("forget", {"about": "something the user never said"})
    assert len(storage.load("facts", [])) == 3
    tools.call("forget", {"about": "my coffee order"})
    assert len(storage.load("facts", [])) == 2
