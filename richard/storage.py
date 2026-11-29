"""Tiny JSON storage for skills, kept in the data/ folder."""
import json
import os
import threading

from .paths import DATA_DIR as DATA     # your user folder: survives updates
_lock = threading.Lock()


def load(name: str, default):
    path = DATA / f"{name}.json"
    with _lock:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return default


def save(name: str, obj):
    path = DATA / f"{name}.json"
    tmp = path.with_suffix(".tmp")
    with _lock:
        tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
