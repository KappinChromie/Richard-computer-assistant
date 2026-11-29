"""Where Richard's files live.

  resources  read-only files shipped with Richard (default settings, skills, icon, speech model).
             From source: the project folder. Installed (.exe/AppImage): inside the app bundle.
  user dir   your settings, memory, notes, logs. Survives updates and reinstalls.
             Windows: %APPDATA%\\Richard     Linux: ~/.config/richard (+ ~/.local/share/richard)

Set RICHARD_HOME to put everything of yours in one custom folder instead.
"""
import os
import shutil
import sys
from pathlib import Path

APP = "Richard"
FROZEN = bool(getattr(sys, "frozen", False))          # running as the packaged .exe / AppImage
SOURCE_ROOT = Path(__file__).resolve().parent.parent
RESOURCES = Path(getattr(sys, "_MEIPASS", SOURCE_ROOT)) if FROZEN else SOURCE_ROOT
IS_WINDOWS = sys.platform == "win32"
IS_LINUX = sys.platform.startswith("linux")


def _user_dirs() -> tuple[Path, Path]:
    custom = os.environ.get("RICHARD_HOME")
    if custom:
        base = Path(custom).expanduser()
        return base, base / "data"
    if IS_WINDOWS:
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / APP
        return base, base / "data"
    cfg = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / APP.lower()
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / APP.lower()
    return cfg, data


CONFIG_DIR, DATA_DIR = _user_dirs()
CONFIG_DIR.mkdir(parents=True, exist_ok=True)
DATA_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_CONFIG = RESOURCES / "config.toml"     # shipped defaults
USER_SETTINGS = CONFIG_DIR / "settings.toml"   # only what you changed in Settings
LOG_FILE = DATA_DIR / "richard.log"
SKILLS_DIR = RESOURCES / "skills"
ASSETS_DIR = RESOURCES / "assets"


def model_dir(rel: str) -> Path:
    """The speech model: shipped with the app, or in the project folder when running from source."""
    for base in (RESOURCES, SOURCE_ROOT, DATA_DIR):
        p = base / rel
        if p.exists():
            return p
    return RESOURCES / rel


def migrate_old_data():
    """Move data from the old in-project data/ folder (before v1.0) to the user folder, once."""
    old = SOURCE_ROOT / "data"
    marker = DATA_DIR / ".migrated"
    if FROZEN or marker.exists() or not old.is_dir() or old.resolve() == DATA_DIR.resolve():
        return
    for item in old.iterdir():
        dest = DATA_DIR / item.name
        if not dest.exists():
            if item.is_dir():
                shutil.copytree(item, dest)
            else:
                shutil.copy2(item, dest)
    marker.write_text("copied from " + str(old), encoding="utf-8")
