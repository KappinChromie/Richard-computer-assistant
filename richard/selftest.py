"""`Richard --selftest`: quick offline checks that a build is healthy (used by the build server).

No microphone, no API keys, no network needed. Exit code 0 = all good.
"""
import json
import traceback


def run(cfg) -> int:
    results = []

    def check(name, fn):
        try:
            detail = fn()
            results.append((True, name, detail or ""))
        except Exception as e:  # noqa: BLE001
            results.append((False, name, f"{e}\n{traceback.format_exc(limit=3)}"))

    from . import paths, tools

    def skills():
        tools.load_skills(paths.SKILLS_DIR)
        n = len(tools.names())
        assert n >= (50 if paths.IS_WINDOWS else 30), f"only {n} skills loaded"
        json.dumps(tools.schemas())
        return f"{n} skills"

    def router():
        from . import router as r
        g = r.pick("play mr brightside on spotify", [], tools.all_groups(), tools.group_of)
        assert "spotify" in g and "basics" in g, g
        return ", ".join(sorted(g))

    def model():
        p = paths.model_dir(cfg["wake"]["model_path"])
        assert p.exists(), f"missing {p}"
        from vosk import Model, SetLogLevel
        SetLogLevel(-1)
        Model(str(p))
        return str(p)

    def sprites():
        from .sprites import Pose, draw
        for pose in (Pose(), Pose(bed="asleep", zzz=1), Pose(boots="rocket", flame=0, jetpack=True, fuel=3),
                     Pose(rot=180, legs="crouch", air=True), Pose(clip=14), Pose(basket=True, arm="stretch")):
            draw(pose)
        return "frames draw"

    def icon():
        from .icon import ensure_ico
        return ensure_ico()

    def window_images():
        """Pillow -> Tk image bridge (the window icon and settings need it)."""
        import tkinter  # noqa: F401
        from PIL import ImageTk  # noqa: F401
        import PIL._tkinter_finder  # noqa: F401
        return "ok"

    def app_reader():
        """Windows' UI Automation loads (used to read windows for 'use apps for me')."""
        if not paths.IS_WINDOWS:
            return "not used on Linux yet"
        from . import uia
        uia._auto()
        return "ok"

    def settings():
        from .config import load_config
        c = load_config()
        assert "llm" in c and "wake" in c
        return f"user settings at {paths.USER_SETTINGS}"

    def imports():
        import edge_tts, keyring, PIL, psutil, requests, sounddevice  # noqa: F401
        from . import agent, gui, settings_ui, stt, tts, updater  # noqa: F401
        from . import chill, games, music, overlay, parkour, pet, vision, world  # noqa: F401  (the buddy)
        if paths.IS_WINDOWS:
            from . import appcontrol, uia, world_win  # noqa: F401
        else:
            from . import desktop_linux, linux  # noqa: F401
            import miniaudio  # noqa: F401
            import Xlib.ext.randr, Xlib.ext.shape, Xlib.ext.xinerama  # noqa: F401,E401
        return "ok"

    for name, fn in (("imports", imports), ("settings", settings), ("skills", skills), ("router", router),
                     ("speech model", model), ("sprites", sprites), ("icon", icon), ("window images", window_images),
                     ("app reader", app_reader)):
        check(name, fn)
    failed = [r for r in results if not r[0]]
    lines = [f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}" for ok, name, detail in results]
    lines.append(f"{len(results) - len(failed)}/{len(results)} checks passed")
    text = "\n".join(lines)
    (paths.DATA_DIR / "selftest.txt").write_text(text, encoding="utf-8")   # the windowed .exe has no console
    import sys
    if sys.stdout is not None:
        print(text)
    return 1 if failed else 0
