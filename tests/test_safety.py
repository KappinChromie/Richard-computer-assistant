"""Promises Richard makes about what he won't do. If one of these fails, don't release."""
import hashlib
import json
import logging
import types

import pytest
from conftest import WINDOWS

from richard import tools

win = pytest.mark.skipif(not WINDOWS, reason="app control is Windows-only")


@pytest.fixture
def task(monkeypatch):
    from richard import appcontrol, uia
    monkeypatch.setattr(uia, "type_text", lambda s: t.typed.append(s))
    monkeypatch.setattr(uia, "press", lambda s: t.pressed.append(s))
    monkeypatch.setattr(uia, "window_exe", lambda h: "app.exe")
    monkeypatch.setattr(uia, "window_title", lambda h: "Some App")
    monkeypatch.setattr(uia, "focused_kind", lambda: "textbox")
    monkeypatch.setattr(uia, "focused_password", lambda: False, raising=False)
    t = appcontrol.Task("send hi to Sam", None, {})
    t.typed, t.clicked, t.pressed, t.asked = [], [], [], []
    monkeypatch.setattr(t, "_check_stop", lambda: None)
    monkeypatch.setattr(t, "_settle", lambda s=0: "")
    monkeypatch.setattr(t, "_click_at", lambda *a, **k: t.clicked.append(a))
    t.say = lambda yes: monkeypatch.setattr(tools, "ask_yes_no", lambda q, timeout=7: (t.asked.append(q), yes)[1])
    t.button = lambda name, id=1: t.elements.append(uia.Element(id, "button", name, (0, 0, 10, 10), True, False,
                                                                False, "", None, True))
    return t


@win
def test_yes_covers_only_the_action_asked_about(task):
    task.button("Send", 1), task.button("Delete account", 2)
    task.say(True)
    task._do("click", {"target": 1, "effect": "send_or_post"})
    assert len(task.clicked) == 1 and "Send" in task.asked[0]
    task.say(False)
    task._do("click", {"target": 2, "effect": "navigate"})
    assert len(task.clicked) == 1, "a yes for Send must not allow Delete account"


@win
def test_a_vague_question_does_not_unlock_anything(task):
    task.button("Delete account")
    task.say(True)
    task._do("ask_user", {"question": "Shall I continue?"})
    task.say(False)
    task._do("click", {"target": 1, "effect": "navigate"})
    assert task.clicked == []


@win
@pytest.mark.parametrize("label", ["Buy now", "Place order", "Pay $20", "Complete purchase", "Checkout", "Donate"])
def test_never_buys_even_after_a_yes(task, label):
    task.button(label)
    task.say(True)
    task.approved = True
    out = task._do("click", {"target": 1, "effect": "navigate"})
    assert task.clicked == [] and "buy or pay" in out


@win
def test_never_types_into_a_focused_password_box(task, monkeypatch):
    from richard import uia
    monkeypatch.setattr(uia, "focused_password", lambda: True, raising=False)
    out = task._do("type_text", {"text": "hunter2"})
    assert task.typed == [] and "password" in out


@win
@pytest.mark.parametrize("exe,title", [("windowsterminal.exe", "PowerShell"), ("cmd.exe", "Command Prompt"),
                                       ("powershell.exe", "x"), ("explorer.exe", "Run"), ("regedit.exe", "Registry")])
def test_never_types_or_presses_keys_in_a_terminal(task, monkeypatch, exe, title):
    from richard import uia
    monkeypatch.setattr(uia, "window_exe", lambda h: exe)
    monkeypatch.setattr(uia, "window_title", lambda h: title)
    task.say(True)
    task._do("type_text", {"text": "echo hi"})
    task._do("press_keys", {"keys": "enter", "effect": "navigate"})
    assert task.typed == [] and task.pressed == []


@win
@pytest.mark.parametrize("keys", ["win+r", "Win + R", "win+x"])
def test_never_opens_the_run_box(task, keys):
    task.say(True)
    task._do("press_keys", {"keys": keys, "effect": "navigate"})
    assert task.pressed == []


@win
def test_spot_found_on_a_screenshot_is_checked_by_its_description(task):
    task.found = {"label": "the blue Send button", "x": 50, "y": 60}
    task.say(False)
    task._do("click_spot", {"x": 50, "y": 60, "effect": "navigate"})
    assert task.clicked == [] and task.asked
    task._do("click_spot", {"x": 500, "y": 600, "effect": "navigate"})
    assert task.clicked == [], "coordinates nobody looked up need a yes"


@win
def test_ordinary_clicks_do_not_nag(task):
    task.button("Settings")
    task.say(False)
    task._do("click", {"target": 1, "effect": "navigate"})
    assert len(task.clicked) == 1 and task.asked == []


@pytest.mark.parametrize("name", [r"C:\Windows\System32\calc.exe", r"\\server\share\x.exe", "file:///C:/x.exe",
                                  "ms-settings:privacy", "../x.exe", "/usr/bin/sh"])
def test_open_app_refuses_paths_and_links(skills, monkeypatch, name):
    from richard import steam
    b, ran = skills("basics"), []
    monkeypatch.setattr(steam, "find", lambda n: None)
    monkeypatch.setattr(b, "_find_app", lambda n: None)
    monkeypatch.setattr(b, "launch", lambda *a, **k: ran.append(a))
    monkeypatch.setattr(b.subprocess, "Popen", lambda *a, **k: ran.append(a))
    out = tools.call("open_app", {"name": name})
    assert ran == [] and "Opened" not in out


@pytest.mark.parametrize("url", ["file:///C:/Windows/System32/calc.exe", "javascript:alert(1)", "ms-msdt:/id",
                                 "smb://server/x", "search-ms:query=x"])
def test_open_website_only_opens_web_pages(skills, monkeypatch, url):
    opened = []
    monkeypatch.setattr(skills("basics"), "_open_url", lambda u, bg: opened.append(u))
    out = tools.call("open_website", {"url": url})
    assert opened == [] and "Opened" not in out


@pytest.mark.parametrize("url,want", [("youtube.com", "https://youtube.com"), ("https://docs.new", "https://docs.new"),
                                      ("localhost:8080", "https://localhost:8080"),
                                      ("http://192.168.1.5:3000/x", "http://192.168.1.5:3000/x")])
def test_open_website_still_opens_normal_addresses(skills, monkeypatch, url, want):
    opened = []
    monkeypatch.setattr(skills("basics"), "_open_url", lambda u, bg: opened.append(u))
    tools.call("open_website", {"url": url})
    assert opened == [want]


@pytest.mark.parametrize("ext", ["exe", "bat", "ps1", "lnk", "sh", "vbs", "msi"])
def test_find_file_shows_programs_instead_of_running_them(skills, monkeypatch, ext):
    f, ran, shown, hit = skills("files"), [], [], "/home/me/invoice." + ext
    monkeypatch.setattr(f, "_index_search", lambda *a, **k: [hit])
    monkeypatch.setattr(f, "_locate", lambda *a, **k: [hit])
    monkeypatch.setattr(f, "launch", lambda fn, *a, **k: ran.append(hit))
    monkeypatch.setattr(f, "_open", lambda *a, **k: shown.append(hit))
    tools.call("find_file", {"name": "invoice", "action": "open"})
    assert ran == [] and shown == [hit]


def test_private_text_stays_out_of_the_log(skills, monkeypatch, caplog):
    from richard import agent
    secret = "correct-horse-battery"
    monkeypatch.setitem(tools._tools, "read_clipboard", (lambda: secret, {}))
    monkeypatch.setitem(tools._tools, "type_text", (lambda text: "Typed.", {}))
    monkeypatch.setitem(tools._tools, "copy_to_clipboard", (lambda text: "Copied.", {}))
    monkeypatch.setattr(tools, "schemas", lambda g=None: [])
    steps = [("read_clipboard", {}), ("type_text", {"text": secret}), ("copy_to_clipboard", {"text": secret})]

    class LLM:
        def chat(self, m, t):
            if not steps:
                return {"content": "done"}
            name, args = steps.pop(0)
            return {"content": "", "tool_calls": [{"id": name, "function": {"name": name,
                                                                             "arguments": json.dumps(args)}}]}
    with caplog.at_level(logging.DEBUG):
        agent.Agent({}, LLM()).ask("go")
    assert "read_clipboard" in caplog.text and secret not in caplog.text


@pytest.fixture
def update(monkeypatch, tmp_path):
    from richard import paths, updater
    ran = []
    monkeypatch.setattr(updater.subprocess, "Popen", lambda *a, **k: ran.append("run"))
    monkeypatch.setattr(updater.os, "_exit", lambda c: None)
    monkeypatch.setattr(updater.os, "execv", lambda *a: ran.append("run"))

    def fake_download(url, dest):
        with open(dest, "wb") as f:
            f.write(b"new version")
    monkeypatch.setattr(updater, "_download", fake_download)
    img = tmp_path / "Richard.AppImage"
    img.write_bytes(b"old")
    monkeypatch.setenv("APPIMAGE", str(img))
    name = "Richard-9.0.0-Setup.exe" if paths.IS_WINDOWS else "Richard-9.0.0-x86_64.AppImage"

    def go(sums, status=200):
        monkeypatch.setattr(updater, "last_result", {
            "newer": True, "version": "9.0.0", "asset": {"name": name, "browser_download_url": "u"},
            "sums": None if sums is None else {"browser_download_url": "s"}})

        def raise_for_status():
            if status >= 400:
                raise RuntimeError(f"HTTP {status}")
        monkeypatch.setattr(updater.requests, "get", lambda *a, **k: types.SimpleNamespace(
            text=(sums or "").replace("NAME", name), status_code=status, raise_for_status=raise_for_status))
        try:
            updater.download_and_install()
        except RuntimeError:
            pass
        return "run" in ran
    return go


def test_update_runs_only_with_a_matching_checksum(update):
    assert update(hashlib.sha256(b"new version").hexdigest() + "  NAME") is True


@pytest.mark.parametrize("sums,status", [(None, 200), ("", 200), ("abc123  other-file.exe", 200),
                                         ("0" * 64 + "  NAME", 200), ("server error", 500)])
def test_update_refused_without_a_matching_checksum(update, sums, status):
    assert update(sums, status) is False
