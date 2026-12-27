"""Start Richard.

    run.bat                     voice mode: window on the taskbar + tray icon (wake word "Richard")
    run.bat --minimized         same, but start minimized (used when starting with Windows)
    run.bat --text              type to Richard instead of talking (good for testing skills)
    run.bat --text --speak      ...and have him speak the replies
    run.bat --check             test API keys / model names
    run.bat --devices           list microphones
    run.bat --voices            list English TTS voices
    run.bat --install-shortcuts / --remove-shortcuts   Desktop + Start Menu shortcuts
    run.bat --install-startup   / --remove-startup     start Richard when you log in
"""
import argparse
import ctypes
import logging
import logging.handlers
import os
import sys
import threading
import time
import types

from richard import __version__, paths, tools
from richard.agent import Agent
from richard.config import load_config
from richard.llm import LLM
from richard.tts import TTS

log = logging.getLogger("richard")


def setup_logging(debug: bool):
    handlers = [logging.handlers.RotatingFileHandler(paths.LOG_FILE, maxBytes=1_000_000,
                                                     backupCount=1, encoding="utf-8")]
    if sys.stdout is not None:                       # pythonw has no console
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(level=logging.DEBUG if debug else logging.INFO, handlers=handlers,
                        format="%(asctime)s %(name)s: %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    for noisy in ("urllib3", "asyncio", "comtypes", "PIL"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    # Crashes leave a trace: Python errors go to the log, and crashes inside native libraries
    # (audio drivers, ...) write a stack trace to crash.log instead of vanishing silently.
    import faulthandler
    import threading
    global _crash_file
    try:
        _crash_file = open(paths.LOG_FILE.with_name("crash.log"), "a", encoding="utf-8")
        faulthandler.enable(_crash_file, all_threads=True)
    except OSError:
        pass
    sys.excepthook = lambda t, v, tb: logging.getLogger("richard").critical("crashed", exc_info=(t, v, tb))
    threading.excepthook = lambda a: logging.getLogger("richard").critical(
        "thread %s crashed", a.thread.name if a.thread else "?", exc_info=(a.exc_type, a.exc_value, a.exc_traceback))


_crash_file = None


def enable_dpi_awareness():
    """Tell Windows we handle display scaling ourselves (per monitor).

    Without this, Windows rescales and repositions our windows when they cross between
    monitors with different scaling (e.g. 100% and 150%) - the desktop buddy would jump
    ~900 px into the middle of the next screen. Must run before any window exists.
    """
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))   # per-monitor v2
    except (AttributeError, OSError):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            pass


def single_instance() -> bool:
    if not paths.IS_WINDOWS:
        from richard import linux
        return linux.single_instance()
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW(None, False, "Local\\RichardVoiceAssistant")
    return kernel32.GetLastError() != 183            # ERROR_ALREADY_EXISTS


def wait_for_exit(pid: int, timeout: float = 15):
    """After a restart/update: wait for the previous Richard to close first."""
    import time
    import psutil
    end = time.time() + timeout
    while time.time() < end and psutil.pid_exists(pid):
        time.sleep(0.2)


def load_vosk(cfg):
    from richard import speech_model
    return speech_model.load(cfg)


class Controls:
    """Pause / resume / quit, shared by the window and the tray icon."""
    def __init__(self):
        self.paused = threading.Event()
        self.mic = None
        self.tray = None

    def pause(self):
        from richard.hush import hush
        self.paused.set()
        hush()                                          # Pause means quiet now, not after this sentence
        if self.mic:
            self.mic.pause()
        if self.tray:
            self.tray.refresh()
        log.info("Listening paused.")

    def resume(self):
        self.paused.clear()
        if self.mic:
            self.mic.resume()
        if self.tray:
            self.tray.refresh()
        log.info("Listening resumed.")

    def quit(self):
        log.info("Bye.")
        if self.tray:
            try:
                self.tray.stop()
            except Exception:  # noqa: BLE001
                pass
        os._exit(0)


RETRY_SECONDS = 3.0           # between tries to (re)connect the microphone


def voice_loop(cfg, agent: Agent, tts: TTS, gui, controls: Controls):
    from richard import hush
    from richard.audio import Mic, MicLost
    from richard.bargein import BargeIn
    from richard.stt import STT
    from richard.wakeword import WakeListener

    log.info("Loading the speech model...")
    model = load_vosk(cfg)
    log.info("Opening the microphone...")
    mic, told = None, False
    while mic is None:                                   # no mic yet: stay open, say so, keep trying
        try:
            mic = Mic(cfg["audio"])
        except Exception as e:  # noqa: BLE001
            if not told:
                log.exception("couldn't open the microphone")
                told = True
            if gui:
                gui.status = "Can't use the microphone - check Settings > General"
                gui.him = f"I couldn't open your microphone ({e}). Plug one in and I'll pick it up, or choose " \
                          "another in Settings > General > Microphone."
            time.sleep(RETRY_SECONDS)
    if told and gui:
        gui.him = ""
    tools.app.mic = controls.mic = mic
    wake = WakeListener(model, cfg["wake"], cfg["audio"], mic)
    stt = STT(cfg["stt"], model, cfg["wake"].get("word", "richard"))
    tools.app.stt = stt                                  # for yes/no questions in the middle of a task
    conv = cfg.get("conversation", {})
    followup = conv.get("followup_seconds", 6)
    if conv.get("stop_to_interrupt", True):
        BargeIn(model, mic, tts, word=wake.word).start()
    hush.start_hotkey(conv.get("stop_hotkey", ""))

    def status(s):
        if gui:
            gui.status = s

    listening = f'Listening for "{wake.word.title()}"'
    log.info("Listening for '%s' (noise floor %.0f).", wake.word, mic.floor)

    def turn():
        status(listening)
        hit = wake.wait()
        if not wake.confirm(hit):
            log.info("thought I heard my name, but a second listen says no")
            return
        hush.hushed.clear()
        text = ""
        if hit.inline_audio:                      # "Richard, open spotify" in one go
            status("Thinking...")
            text = stt.transcribe(hit.inline_audio, strip_wake=True)
        sure = bool(text) and stt.heard_name
        if not text:
            if cfg["wake"].get("chime", True):
                tts.chime()
            mic.flush()
            status("Listening to you...")
            audio = mic.record_command()
            if not audio:
                log.info("(heard nothing)")
                return
            status("Thinking...")
            text = stt.transcribe(audio, strip_wake=True)

        # conversation: keep listening a few seconds after each answer (follow-up mode)
        while text:
            log.info("You: %s", text)
            status("Thinking...")
            if gui:
                gui.you, gui.him = text, ""
            agent.by_voice = not sure                  # name + request in one breath: certainly for him
            reply, sure = agent.ask(text), False
            if hush.hushed.is_set():                  # you stopped him while he was thinking
                return
            if not reply:                             # overheard talk that wasn't for him
                if gui:
                    gui.you = ""
                return
            if gui:
                gui.him = reply
            status("Speaking")
            finished = tts.say(reply)
            text = ""
            if finished and followup > 0 and not controls.paused.is_set():
                mic.flush()
                status("Listening for a follow-up...")
                audio = mic.record_command(wait_seconds=followup)
                if audio:
                    status("Thinking...")
                    text = stt.transcribe(audio, strip_wake=True)

    def reconnect():
        log.warning("the microphone stopped sending sound - reconnecting")
        status("Microphone stopped - reconnecting...")
        while True:
            time.sleep(RETRY_SECONDS)
            try:
                mic.reopen()
                log.info("microphone is back")
                return
            except Exception:  # noqa: BLE001 - still unplugged
                continue

    while True:
        try:
            turn()
        except MicLost:
            reconnect()
        except Exception:  # noqa: BLE001 - one bad moment must never stop him listening
            log.exception("something went wrong - carrying on")
            tts.say("Sorry, something went wrong there. Try that again.")
            time.sleep(min(1.0, RETRY_SECONDS))


def text_loop(agent: Agent, tts: TTS | None):
    print("Type to Richard (empty line to quit).")
    agent.by_voice = False
    while True:
        try:
            text = input("You: ").strip()
        except EOFError:
            break
        if not text:
            break
        reply = agent.ask(text)
        if tts:
            tts.say(reply)
        else:
            print(f"Richard: {reply}")


def fix_child_environment():
    """Packaged Linux app: the programs Richard opens (your browser, apps, folders) must get the
    computer's own library path, not the app bundle's - otherwise e.g. Firefox loads Richard's older
    bundled libraries and fails to start. Richard itself isn't affected: Linux only reads the library
    path when a program starts."""
    if paths.FROZEN and not paths.IS_WINDOWS:
        orig = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
        if orig:
            os.environ["LD_LIBRARY_PATH"] = orig
        else:
            os.environ.pop("LD_LIBRARY_PATH", None)


def main():
    fix_child_environment()
    ap = argparse.ArgumentParser()
    for flag in ("text", "speak", "check", "devices", "voices", "debug", "no_tray", "minimized",
                 "install_startup", "remove_startup", "install_shortcuts", "remove_shortcuts", "spotify_login",
                 "selftest", "version"):
        ap.add_argument("--" + flag.replace("_", "-"), action="store_true", dest=flag)
    ap.add_argument("--after", type=int, default=0, help=argparse.SUPPRESS)   # restart/update: wait for old PID
    a = ap.parse_args()
    if a.version:
        return print(f"Richard {__version__}")
    if a.after:
        wait_for_exit(a.after)
    paths.migrate_old_data()

    if paths.IS_WINDOWS:
        enable_dpi_awareness()
        from richard import shortcuts
        shortcuts.set_process_app_id()
        if a.install_shortcuts or a.install_startup:
            made = shortcuts.install(["desktop", "startmenu"] if a.install_shortcuts else ["startup"])
            return print("Created:\n  " + "\n  ".join(made))
        if a.remove_shortcuts or a.remove_startup:
            gone = shortcuts.remove(["desktop", "startmenu"] if a.remove_shortcuts else ["startup"])
            return print("Removed:\n  " + "\n  ".join(gone or ["(nothing to remove)"]))
    else:
        from richard import linux
        if a.install_shortcuts or a.remove_shortcuts:
            if a.install_shortcuts:
                linux.install_menu_entry()
            else:
                linux.MENU_ENTRY.unlink(missing_ok=True)
            return print(("Added to" if a.install_shortcuts else "Removed from") + " your app menu.")
        if a.install_startup or a.remove_startup:
            linux.set_autostart(a.install_startup)
            return print("Start at login: " + ("on" if a.install_startup else "off"))
        if os.environ.get("APPIMAGE"):                  # AppImage: show up in the app menu like a normal app
            try:
                linux.install_menu_entry()
            except OSError:
                pass

    setup_logging(a.debug)
    cfg = load_config()
    log.info("Richard %s (%s)", __version__, "installed" if paths.FROZEN else "from source")
    if a.selftest:
        from richard.selftest import run as selftest
        sys.exit(selftest(cfg))

    if a.check:
        print("LLM providers:")
        LLM.check(cfg["llm"])
        return
    if a.spotify_login:
        from richard import spotify
        try:
            print(spotify.login())
        except spotify.SpotifyError as e:
            print(f"Spotify login failed: {e}")
        return
    if a.devices:
        import sounddevice as sd
        print(sd.query_devices())
        return
    if a.voices:
        import asyncio
        import edge_tts
        for v in asyncio.run(edge_tts.list_voices()):
            if v["Locale"].startswith("en-"):
                print(f"{v['ShortName']:<32} {v['Gender']}")
        return

    if not a.text and not single_instance():
        log.info("Richard is already running.")
        if paths.IS_WINDOWS:
            ctypes.windll.user32.MessageBoxW(None, "Richard is already running - check your taskbar.", "Richard", 0x40)
        else:
            try:
                import tkinter as tk
                from tkinter import messagebox
                r = tk.Tk(); r.withdraw()
                messagebox.showinfo("Richard", "Richard is already running - check your taskbar.")
            except Exception:  # noqa: BLE001
                print("Richard is already running.")
        return

    from richard.gui import GUI
    controls = Controls()
    gui = GUI(controls, show_window=not a.text, minimized=a.minimized,
              pet_scale=cfg.get("pet", {}).get("scale", 1.0), pet_cfg=cfg.get("pet", {}), cfg=cfg)
    gui.start()
    gui.ready.wait(10)

    tts = TTS(cfg["tts"])
    tools.app.tts, tools.app.cfg = tts, cfg
    tools.app.pet = types.SimpleNamespace(show=gui.show_pet, hide=gui.hide_pet, trick=gui.pet_trick,
                                          do=gui.pet_do, info=gui.pet_info)
    tools.load_skills(paths.SKILLS_DIR)
    llm = LLM(cfg["llm"])
    tools.app.llm = llm                                  # app control runs its own steps with it
    agent = Agent(cfg["llm"], llm, name=cfg["wake"].get("word", "richard").title())

    try:
        if a.text:
            text_loop(agent, tts if a.speak else None)
        else:
            if not a.no_tray:
                from richard.tray import Tray
                controls.tray = Tray(controls, open_settings=gui.open_settings)
                controls.tray.start()
            from richard import updater
            updater.start_background_checks(gui, cfg)
            voice_loop(cfg, agent, tts, gui, controls)
    except KeyboardInterrupt:
        controls.quit()


if __name__ == "__main__":
    main()
