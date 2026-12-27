"""Settings = shipped defaults (config.toml) + whatever you changed (user settings.toml).

Updates can add new defaults without touching your choices, because your file only holds
the values you changed in the Settings window.
"""
import copy
import logging
import os
import threading
import time
import tomllib

from . import keys, paths

_lock = threading.RLock()


def load_env(path=paths.SOURCE_ROOT / ".env"):
    """Developer .env (KEY=value lines). Only fills in keys that aren't already set."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip().strip('"').strip("'")
        if value and not os.environ.get(key.strip()):
            os.environ[key.strip()] = value


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def user_settings() -> dict:
    try:
        with open(paths.USER_SETTINGS, "rb") as f:
            return tomllib.load(f)
    except OSError:
        return {}
    except tomllib.TOMLDecodeError as e:
        with _lock:                                     # keep it: the next save would overwrite it
            kept = paths.USER_SETTINGS.with_name(f"settings.damaged-{time.strftime('%Y%m%d-%H%M%S')}.toml")
            try:
                os.replace(paths.USER_SETTINGS, kept)
            except OSError:
                pass
        logging.getLogger("richard.config").error("settings.toml was damaged (%s): kept as %s", e, kept.name)
        return {}


def save_user_settings(changes: dict):
    """Merge `changes` ({section: {key: value}}) into the user's settings file."""
    import tomli_w
    with _lock:                                         # the window and Richard may both save
        data = _merge(user_settings(), changes)
        tmp = paths.USER_SETTINGS.with_suffix(".tmp")
        tmp.write_bytes(tomli_w.dumps(data).encode("utf-8"))
        os.replace(tmp, paths.USER_SETTINGS)


def load_config() -> dict:
    if not paths.FROZEN:
        keys.import_env_file(paths.SOURCE_ROOT / ".env")     # developers: .env keys -> secure store, once
    keys.load_into_env()                 # keys saved in Settings
    load_env()                           # developer .env fills any gaps
    with open(paths.DEFAULT_CONFIG, "rb") as f:
        defaults = tomllib.load(f)
    return _merge(defaults, user_settings())
