"""API keys: kept in the operating system's encrypted password store.

Windows: Credential Manager.  Linux: GNOME Keyring / KWallet (Secret Service).
If no password store is available (some minimal Linux setups), keys go in a file in your
user folder that only your account can read.
For development, a .env file in the project folder still works (it only fills in keys you
haven't saved in Settings).
"""
import json
import logging
import os

from . import paths

log = logging.getLogger("richard.keys")
SERVICE = "Richard"

# Every key Richard knows about, in the order the Settings window shows them.
PROVIDERS = [
    # (id, label, env vars, what it's for, required for)
    ("groq", "Groq", ["GROQ_API_KEY"], "Fast AI brain + speech-to-text", "recommended"),
    ("nvidia", "NVIDIA", ["NVIDIA_API_KEY"], "AI brain (backup, no rate limits)", "recommended"),
    ("google", "Google Gemini", ["GOOGLE_API_KEY"], "AI backup, speech backup, \"look at my screen\"", "optional"),
    ("tavily", "Tavily", ["TAVILY_API_KEY"], "Live web answers (news, sports, facts)", "recommended"),
    ("cloudflare", "Cloudflare", ["CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN"], "AI + speech backup", "optional"),
    ("openrouter", "OpenRouter", ["OPENROUTER_API_KEY"], "AI backup", "optional"),
    ("spotify", "Spotify", ["SPOTIFY_CLIENT_ID"], "Control Spotify (needs Premium)", "optional"),
    ("xkiro", "xKiro", ["XKIRO_API_KEY"], "Extra AI backup from a smaller, less-established provider. "
     "NOT required - skip this unless you already use xKiro.", "not required"),
]
ALL_VARS = [v for p in PROVIDERS for v in p[2]] + ["CUSTOM_LLM_API_KEY"]   # + your own AI server (optional)
_FILE = paths.CONFIG_DIR / "keys.json"


def _keyring():
    try:
        import keyring
        from keyring.backends import fail
        kr = keyring.get_keyring()
        if isinstance(kr, fail.Keyring):
            return None
        return keyring
    except Exception:  # noqa: BLE001
        return None


def _file_load() -> dict:
    try:
        return json.loads(_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# Linux without a working keyring keeps keys in a file only you can read. Windows always has its
# Credential Manager, so there a failure is reported instead of quietly writing keys to a file.
FILE_FALLBACK = not paths.IS_WINDOWS


class KeySaveError(Exception):
    pass


def _file_save(d: dict):
    tmp = _FILE.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)          # private from the first moment
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1)
    os.replace(tmp, _FILE)


def get(var: str) -> str:
    kr = _keyring()
    if kr:
        try:
            if v := kr.get_password(SERVICE, var):
                return v
        except Exception as e:  # noqa: BLE001
            log.warning("keyring read failed: %s", e)
    return _file_load().get(var, "")


def put(var: str, value: str):
    value = value.strip()
    kr = _keyring()
    try:
        if kr:
            kr.set_password(SERVICE, var, value)
    except Exception as e:  # noqa: BLE001 - locked, no desktop session...
        if not FILE_FALLBACK:
            raise KeySaveError(f"Windows Credential Manager wouldn't save the key ({type(e).__name__})") from None
        log.warning("the keyring wouldn't save (%s): using the private key file", type(e).__name__)
        kr = None
    d = _file_load()
    if not kr:
        _file_save({**d, var: value})
    elif d.pop(var, None) is not None:                 # it's in the keyring now
        _file_save(d)
    os.environ[var] = value                        # takes effect immediately


def delete(var: str):
    kr = _keyring()
    if kr:
        try:
            kr.delete_password(SERVICE, var)
        except Exception:  # noqa: BLE001
            pass
    d = _file_load()
    if d.pop(var, None) is not None:
        _file_save(d)
    os.environ.pop(var, None)


def is_saved(var: str) -> bool:
    return bool(get(var))


def load_into_env():
    """Saved keys win over anything already in the environment from .env."""
    for var in ALL_VARS:
        v = get(var)
        if v:
            os.environ[var] = v


def import_env_file(path) -> int:
    """One time, for developers: copy keys from a .env file into the secure store (the file is left alone)."""
    marker = paths.CONFIG_DIR / ".keys_imported"
    if marker.exists() or not path.exists():
        return 0
    n = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        k, _, v = line.strip().partition("=")
        v = v.strip().strip("\"'")
        if k.strip() in ALL_VARS and v and not get(k.strip()):
            try:
                put(k.strip(), v)
            except KeySaveError as e:
                log.warning("%s", e)
                return n                               # try again next start
            n += 1
    marker.write_text(f"imported {n} keys", encoding="utf-8")
    return n


def storage_name() -> str:
    kr = _keyring()
    if not kr:
        return "a private file in your user folder"
    name = type(kr.get_keyring()).__name__
    return {"WinVaultKeyring": "Windows Credential Manager"}.get(name, "your system keyring")
