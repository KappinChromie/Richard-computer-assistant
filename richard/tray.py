"""System-tray icon: pause/resume listening, settings, folders, quit."""
import threading

from . import paths
from .icon import draw


def _open(p):
    from .platform_util import open_path
    open_path(p)


class Tray:
    def __init__(self, controls, open_settings=None):
        import pystray
        self.controls = controls
        items = [pystray.MenuItem("Listening", self._toggle, checked=lambda _: not controls.paused.is_set(), default=True)]
        from .hush import hush
        items.append(pystray.MenuItem("Stop talking", lambda: hush()))
        if open_settings:
            items.append(pystray.MenuItem("Settings", lambda: open_settings()))
        items += [
            pystray.MenuItem("Open my Richard folder", lambda: _open(paths.CONFIG_DIR)),
            pystray.MenuItem("Open log", lambda: _open(paths.LOG_FILE)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit Richard", lambda: controls.quit()),
        ]
        self.icon = pystray.Icon("Richard", draw(64), "Richard - listening", pystray.Menu(*items))

    def start(self):
        threading.Thread(target=self.icon.run, daemon=True, name="tray").start()

    def refresh(self):
        paused = self.controls.paused.is_set()
        self.icon.icon = draw(64, paused=paused)
        self.icon.title = "Richard - paused" if paused else "Richard - listening"

    def _toggle(self):
        (self.controls.resume if self.controls.paused.is_set() else self.controls.pause)()

    def stop(self):
        self.icon.stop()
