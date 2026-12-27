"""Tiny JSON storage for skills, kept in the data/ folder.

Each save keeps the previous version as name.json.bak. A damaged file is set aside (never
overwritten) and the backup is used instead.
"""
import copy
import json
import logging
import os
import threading
import time

from .paths import DATA_DIR as DATA     # your user folder: survives updates

log = logging.getLogger("richard.storage")
_lock = threading.RLock()


def load(name: str, default):
    path = DATA / f"{name}.json"
    with _lock:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            pass
        except ValueError:
            kept = path.with_name(f"{name}.damaged-{time.strftime('%Y%m%d-%H%M%S')}.json")
            log.error("%s was damaged: kept as %s, using the backup", path.name, kept.name)
            os.replace(path, kept)
        try:
            return json.loads(path.with_suffix(".json.bak").read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return default


def save(name: str, obj):
    path = DATA / f"{name}.json"
    tmp = path.with_suffix(".tmp")
    with _lock:
        with open(tmp, "w", encoding="utf-8", opener=lambda p, fl: os.open(p, fl, 0o600)) as f:   # only for you
            f.write(json.dumps(obj, indent=2, ensure_ascii=False))
            f.flush()
            os.fsync(f.fileno())                      # really on disk before the old one goes
        if path.exists():
            os.replace(path, path.with_suffix(".json.bak"))
        os.replace(tmp, path)


def update(name: str, default, change):
    """Load, change and save in one go, so two things happening at once can't undo each other.
    change(value) returns the new value; returning None leaves the file alone. Gives the final value."""
    with _lock:
        value = load(name, copy.deepcopy(default))
        new = change(value)
        if new is None:
            return value
        save(name, new)
        return new
