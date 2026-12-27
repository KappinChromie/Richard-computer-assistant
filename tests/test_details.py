"""Smaller faults found in the review: leaks, races, odd input, stale instructions."""
import json
import logging
import os
import re
import threading
import types
import urllib.error
import urllib.request

import pytest
from conftest import ROOT, WINDOWS

from richard import keys, storage, tools

linux_only = pytest.mark.skipif(WINDOWS, reason="Linux")


# ------------------------------------------------------------------ Spotify login page
def _free_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_spotify_login_ignores_strangers(monkeypatch):
    """Another page can't end the login, or put its own code into the page it shows."""
    from richard import spotify as sp
    port, seen, done = _free_port(), [], threading.Event()
    monkeypatch.setenv("SPOTIFY_CLIENT_ID", "a" * 32)
    monkeypatch.setattr(sp, "port", lambda: port)
    monkeypatch.setattr(sp.webbrowser, "open", lambda u: None)

    def get(q):
        try:
            return urllib.request.urlopen(f"http://127.0.0.1:{port}/callback?{q}", timeout=5).read().decode()
        except urllib.error.HTTPError as e:
            return e.read().decode()

    def browser(url):
        state = re.search(r"state=([^&]+)", url).group(1)

        def go():
            seen.append(get("error=%3Cscript%3Ealert(1)%3C/script%3E"))
            seen.append(get(f"state={state}&error=%3Cb%3Eaccess_denied%3C/b%3E"))
            done.set()
        threading.Thread(target=go, daemon=True).start()
    with pytest.raises(sp.SpotifyError) as e:
        sp.login(timeout=10, on_url=browser)
    assert "access_denied" in str(e.value) and "alert" not in str(e.value)
    assert done.wait(5) and "<script" not in seen[0] and "<b>" not in seen[1]


def test_messages_point_to_settings_not_developer_files(skills, monkeypatch):
    from richard import spotify as sp
    monkeypatch.delenv("SPOTIFY_CLIENT_ID", raising=False)
    with pytest.raises(sp.SpotifyError) as e:
        sp._client_id()
    told = str(e.value) + skills("spotify").NOT_CONNECTED + (ROOT / "richard/spotify.py").read_text(encoding="utf-8")
    assert not re.search(r"\.env\b", told) and "run.bat" not in told and "Settings" in str(e.value)


# ------------------------------------------------------------------ keys
class _Vault:
    """A keyring that's installed but locked."""
    def __getattr__(self, name):
        def fail(*a):
            raise RuntimeError("locked")
        return fail


def test_locked_linux_keyring_falls_back_to_the_private_file(monkeypatch):
    monkeypatch.setattr(keys, "_keyring", lambda: _Vault())
    monkeypatch.setattr(keys, "FILE_FALLBACK", True)
    keys.put("XKIRO_API_KEY", "abc")
    assert keys.get("XKIRO_API_KEY") == "abc"
    keys.delete("XKIRO_API_KEY")
    assert keys.get("XKIRO_API_KEY") == ""


def test_windows_never_quietly_writes_a_key_to_a_plain_file(monkeypatch):
    monkeypatch.setattr(keys, "_keyring", lambda: _Vault())
    monkeypatch.setattr(keys, "FILE_FALLBACK", False)
    with pytest.raises(keys.KeySaveError):
        keys.put("XKIRO_API_KEY", "abc")
    assert not keys._FILE.exists() or "abc" not in keys._FILE.read_text()


@linux_only
def test_key_file_is_private_from_the_first_moment(monkeypatch):
    monkeypatch.setattr(os, "chmod", lambda *a: None)              # it mustn't depend on a later chmod
    old = os.umask(0o022)
    try:
        keys._FILE.unlink(missing_ok=True)
        keys._file_save({"a": "b"})
        assert keys._FILE.stat().st_mode & 0o077 == 0
    finally:
        os.umask(old), keys._FILE.unlink(missing_ok=True)


# ------------------------------------------------------------------ the window
def test_one_failing_action_does_not_freeze_the_window():
    from richard import gui
    g = gui.GUI.__new__(gui.GUI)
    g.q, again, ran = gui.queue.Queue(), [], []
    g.root = types.SimpleNamespace(after=lambda ms, fn: again.append(fn))
    g.show_window = False
    g.call(lambda: 1 / 0), g.call(lambda: ran.append(1))
    g._poll()
    assert ran == [1] and len(again) == 1


def test_buddy_status_is_safe_while_items_change():
    from richard import gui

    class Pet:
        visible, mode = True, "follow"
        items = {f"item{i}" for i in range(500)}
        n = 0

        @property
        def game(self):                                             # the game ends between two looks
            self.n += 1
            return types.SimpleNamespace(name="tag") if self.n == 1 else None
    g = gui.GUI.__new__(gui.GUI)
    g.pet = Pet()
    assert g.pet_info()["game"] == "tag"


def test_settings_results_come_back_on_the_window_thread():
    from richard import settings_ui
    s = settings_ui.SettingsWindow.__new__(settings_ui.SettingsWindow)
    q, got, here = [], [], threading.Event()
    s.gui = types.SimpleNamespace(call=lambda fn: (q.append(fn), here.set()))
    s.root = types.SimpleNamespace(after=lambda *a: pytest.fail("window touched from another thread"))
    s.win = types.SimpleNamespace(winfo_exists=lambda: True)
    s._bg(lambda: 5, got.append)
    assert here.wait(3)
    q[0]()
    s.win.winfo_exists = lambda: False                              # closed meanwhile: nothing happens
    q[0]()
    assert got == [5]


def test_find_models_reads_the_box_before_going_to_the_background():
    src = (ROOT / "richard/settings_ui.py").read_text(encoding="utf-8")
    assert "list_models(url.get()" not in src


# ------------------------------------------------------------------ odd input
@pytest.mark.parametrize("expr", ["factorial(1000000)", "(9**1000)**1000", "9**999999", "10**5000"])
def test_huge_sums_are_refused_quickly(skills, expr):
    import time
    t = time.time()
    out = tools.call("calculate", {"expression": expr})
    assert ("Error" in out or "too" in out) and time.time() - t < 0.5


def test_normal_sums_still_work(skills):
    assert tools.call("calculate", {"expression": "factorial(10)"}).endswith("= 3628800")
    assert tools.call("calculate", {"expression": "2^64"}).endswith("= 18446744073709551616")
    assert tools.call("calculate", {"expression": "1.05**30"}).endswith("= 4.3219423752")


def test_wikipedia_titles_with_symbols(skills, monkeypatch):
    info, urls = skills("info"), []

    def get(url, **k):
        urls.append(url)
        body = {"query": {"search": [{"title": "AC/DC"}]}} if "api.php" in url else {"extract": "A band."}
        return types.SimpleNamespace(json=lambda: body, status_code=200, raise_for_status=lambda: None)
    monkeypatch.setattr(info.requests, "get", get)
    monkeypatch.setattr(info.gemini, "generate", lambda *a, **k: 1 / 0, raising=False)
    assert "A band" in tools.call("web_answer", {"question": "who are AC/DC"})
    assert urls[-1].endswith("/AC%2FDC")


@pytest.mark.skipif(not WINDOWS, reason="Windows clipboard")
def test_clipboard_failure_is_an_error_not_a_crash(monkeypatch):
    from richard import winutil
    freed = []
    k = types.SimpleNamespace(GlobalAlloc=lambda *a: 0, GlobalLock=lambda h: 0, GlobalUnlock=lambda h: 0,
                              GlobalFree=freed.append)
    u = types.SimpleNamespace(GetClipboardData=lambda f: 5, EmptyClipboard=lambda: 1, CloseClipboard=lambda: 1,
                              SetClipboardData=lambda f, h: 0)
    monkeypatch.setattr(winutil, "kernel32", k), monkeypatch.setattr(winutil, "user32", u)
    monkeypatch.setattr(winutil, "_open_clipboard", lambda: None)
    assert winutil.get_clipboard() == ""
    with pytest.raises(RuntimeError):
        winutil.set_clipboard("x")
    k.GlobalAlloc = lambda *a: 7
    buf = __import__("ctypes").create_string_buffer(64)
    k.GlobalLock = lambda h: __import__("ctypes").addressof(buf)
    with pytest.raises(RuntimeError):
        winutil.set_clipboard("x")
    assert freed == [7], "the memory must be given back when Windows refuses it"


def test_program_names_are_looked_up_again_after_a_while(monkeypatch):
    """Windows and Linux reuse process numbers: an old answer may be another program."""
    import psutil
    mod = __import__("richard.world_win" if WINDOWS else "richard.desktop_linux", fromlist=["x"])
    name = ["one.exe"]
    monkeypatch.setattr(psutil, "Process", lambda pid: types.SimpleNamespace(name=lambda: name[0]))
    clock = [1000.0]
    monkeypatch.setattr(mod, "time", types.SimpleNamespace(monotonic=lambda: clock[0], sleep=lambda s: None))
    mod._exe_cache.clear()
    assert mod._exe(4242) == "one.exe"
    name[0] = "two.exe"
    assert mod._exe(4242) == "one.exe"
    clock[0] += 120
    assert mod._exe(4242) == "two.exe"
    for i in range(3000):
        mod._exe(10_000 + i)
    assert len(mod._exe_cache) <= 600
    mod._exe_cache.clear()


# ------------------------------------------------------------------ Linux
@linux_only
def test_sway_closing_the_connection_is_an_error_not_a_hang(monkeypatch, tmp_path):
    import socket

    from richard import desktop_linux as dl
    path = str(tmp_path / "s")
    srv = socket.socket(socket.AF_UNIX)
    srv.bind(path), srv.listen()

    def serve():
        for reply in (b"", b"i3-ipc" + (50).to_bytes(4, "little") + bytes(4) + b"half"):
            c, _ = srv.accept()
            c.recv(100), c.sendall(reply), c.close()
    threading.Thread(target=serve, daemon=True).start()
    monkeypatch.setenv("SWAYSOCK", path)
    for _ in range(2):
        res = []

        def ask():
            try:
                dl._Sway()._ask(1)
            except ConnectionError:
                res.append("error")
        t = threading.Thread(target=ask, daemon=True)
        t.start(), t.join(3)
        assert res == ["error"]


@linux_only
def test_show_file_with_an_apostrophe(skills, monkeypatch, tmp_path):
    f, ran = skills("files"), []
    monkeypatch.setattr(f.linux, "has", lambda c: True)
    monkeypatch.setattr(f.linux, "run", lambda a, **k: ran.append(a))
    f.open_in_explorer(str(tmp_path / "Bob's resume.pdf"), select=True)
    arg = ran[0][-2]
    assert arg.count("'") == 2 and "%27" in arg


@linux_only
def test_empty_wayland_clipboard(monkeypatch):
    from richard import linux
    monkeypatch.setattr(linux, "wayland", lambda: True), monkeypatch.setattr(linux, "has", lambda c: True)

    def run(a, **k):
        raise RuntimeError("Nothing is copied")
    monkeypatch.setattr(linux, "run", run)
    assert linux.clipboard_get() == ""


@linux_only
@pytest.mark.parametrize("tool", ["wpctl", "pactl"])
def test_no_speakers_is_explained(monkeypatch, tool):
    from richard import linux
    monkeypatch.setattr(linux, "has", lambda c: c == tool)
    monkeypatch.setattr(linux, "run", lambda a, **k: "nothing here")
    with pytest.raises(RuntimeError):
        linux.volume_get()


@linux_only
def test_hyprland_paste_without_its_helper(monkeypatch):
    from richard import desktop_linux, linux
    monkeypatch.setattr(desktop_linux, "desk", lambda: types.SimpleNamespace(helper=None))
    wrote = []
    monkeypatch.setattr(linux, "clipboard_get", lambda: "old"), monkeypatch.setattr(linux, "clipboard_set", wrote.append)
    with pytest.raises(RuntimeError):
        linux._hyprland_paste("hi")
    assert wrote == [], "the clipboard is left alone when pasting can't work"


def _zombies():
    import psutil
    return [p for p in psutil.Process().children() if p.status() == psutil.STATUS_ZOMBIE]


@linux_only
def test_stopping_helper_programs_leaves_nothing_behind():
    import subprocess

    from richard.linux import stop_process
    ps = [subprocess.Popen(["sleep", "30"], stdout=subprocess.PIPE) for _ in range(3)]
    [stop_process(p) for p in ps]
    stop_process(None)
    assert not _zombies() and all(p.stdout.closed for p in ps)
    for f in ("tts", "music"):
        assert not re.search(r"\b(p|proc)\.(kill|terminate)\(\)", (ROOT / f"richard/{f}.py").read_text(encoding="utf-8"))


@linux_only
def test_screenshot_file_is_unique_and_always_removed(skills, monkeypatch):
    pc, paths_ = skills("pc"), []

    def shot(path):
        paths_.append(path)
        open(path, "w").write("not a picture")
        return True
    monkeypatch.setattr(pc.linux, "screenshot", shot)
    for _ in range(2):
        with pytest.raises(Exception):
            pc._grab()
    assert paths_[0] != paths_[1] and not any(os.path.exists(p) for p in paths_)


# ------------------------------------------------------------------ the project itself
def test_log_lines_have_a_date():
    import run
    root = logging.getLogger()
    old, level = root.handlers[:], root.level
    root.handlers = []
    try:
        run.setup_logging(False)
        logging.getLogger("richard.test").warning("hello")
        [h.flush() for h in root.handlers]
        from richard import paths
        assert re.search(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d richard.test: hello", paths.LOG_FILE.read_text(encoding="utf-8"), re.M)
    finally:
        [h.close() for h in root.handlers]
        root.handlers = old
        root.setLevel(level)


def test_builds_use_exact_checked_downloads():
    flows = [(ROOT / f".github/workflows/{f}.yml").read_text(encoding="utf-8") for f in ("ci", "release")]
    appimage = (ROOT / "packaging/build_appimage.sh").read_text(encoding="utf-8")
    assert "continuous" not in appimage and "sha256sum -c" in appimage and "--runtime-file" in appimage
    assert all("tools/get_model.py" in f and "alphacephei" not in f for f in flows)
    assert all("constraints.txt" in line for f in flows for line in f.splitlines() if "pip install" in line)
    assert "pytest" in flows[0] and "pytest" in flows[1]


def test_every_dependency_is_pinned():
    pinned = {re.split(r"==", line)[0].lower().replace("_", "-")
              for line in (ROOT / "constraints.txt").read_text().splitlines() if "==" in line}
    for f in ("requirements.txt", "requirements-dev.txt"):
        for line in (ROOT / f).read_text().splitlines():
            name = re.match(r"[A-Za-z0-9_.-]+", line)
            if name and not line.startswith("-"):
                assert name.group().lower().replace("_", "-") in pinned, line


def test_model_download_is_checked(tmp_path):
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    import get_model
    bad = tmp_path / "x.zip"
    bad.write_bytes(b"not the model")
    with pytest.raises(SystemExit):
        get_model.check(bad)


def test_docs_match_the_program():
    import tomllib
    dev = (ROOT / "docs/DEVELOPMENT.md").read_text(encoding="utf-8")
    cfg = tomllib.loads((ROOT / "config.toml").read_text(encoding="utf-8"))
    first = cfg["llm"]["providers"][0]["name"]
    assert re.search(rf"tools: {first}", dev, re.I) and "~6 s" not in dev and "6 seconds" not in dev
    assert "Put its Client ID in `.env`" not in dev
    bug = (ROOT / ".github/ISSUE_TEMPLATE/bug_report.yml").read_text(encoding="utf-8")
    assert "what you said" in bug


def test_storage_is_plain_json():
    storage.save("facts", ["é"])
    assert json.loads((storage.DATA / "facts.json").read_text(encoding="utf-8")) == ["é"]
