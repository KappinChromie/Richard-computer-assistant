"""Checks GitHub Releases for a newer Richard and installs it.

Windows: downloads the new installer, checks its SHA-256 against the release's SHA256SUMS.txt,
         runs it silently (per-user install, no admin prompt) and it restarts Richard.
Linux:   replaces the AppImage file in place and restarts.
Running from source: only tells you an update exists (use git).
"""
import hashlib
import logging
import os
import subprocess
import tempfile
import threading
import time

import requests

from . import REPO, __version__, paths

log = logging.getLogger("richard.updater")
API = f"https://api.github.com/repos/{REPO}/releases/latest"
HEADERS = {"Accept": "application/vnd.github+json", "User-Agent": f"Richard/{__version__}"}
last_result: dict | None = None


def _ver(s: str) -> tuple:
    parts = []
    for p in s.lstrip("vV").split("."):
        num = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(num) if num else 0)
    return tuple(parts + [0] * (3 - len(parts)))


def _asset_for_platform(assets: list[dict]) -> dict | None:
    want = "-Setup.exe" if paths.IS_WINDOWS else ".AppImage"
    return next((a for a in assets if a["name"].endswith(want)), None)


def check() -> dict:
    """{'version', 'newer', 'notes', 'asset', 'sums'}. Raises on network errors."""
    global last_result
    r = requests.get(API, headers=HEADERS, timeout=10)
    if r.status_code == 404:                                  # no releases yet
        last_result = {"version": __version__, "newer": False, "notes": "", "asset": None, "sums": None}
        return last_result
    r.raise_for_status()
    d = r.json()
    version = d.get("tag_name", "").lstrip("vV")
    assets = d.get("assets", [])
    last_result = {
        "version": version,
        "newer": _ver(version) > _ver(__version__),
        "notes": d.get("body") or "",
        "asset": _asset_for_platform(assets),
        "sums": next((a for a in assets if a["name"] == "SHA256SUMS.txt"), None),
        "url": d.get("html_url"),
    }
    return last_result


def can_self_update() -> bool:
    if not paths.FROZEN or not last_result or not last_result.get("asset"):
        return False
    return paths.IS_WINDOWS or bool(os.environ.get("APPIMAGE"))


def _download(url: str, dest: str):
    with requests.get(url, headers={"User-Agent": HEADERS["User-Agent"]}, stream=True, timeout=30) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_content(1 << 16):
                f.write(chunk)


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _verify(path: str, name: str, sums: dict | None):
    """Raise unless the file matches the release's published SHA-256. No checksum = no install."""
    if not sums:
        raise RuntimeError("this release has no checksums, so I can't make sure the download is genuine")
    r = requests.get(sums["browser_download_url"], headers=HEADERS, timeout=15)
    r.raise_for_status()
    expected = next((ln.split()[0].lower() for ln in r.text.splitlines()
                     if len(ln.split()) == 2 and ln.split()[1].lstrip("*") == name), None)
    if not expected:
        raise RuntimeError("the release's checksum list doesn't include this download")
    if expected != _sha256(path):
        raise RuntimeError("the download was corrupted (checksum mismatch) - try again")


def download_and_install():
    res = last_result or check()
    if not res.get("newer") or not res.get("asset"):
        raise RuntimeError("no update available for this system")
    asset = res["asset"]
    if paths.IS_WINDOWS:
        tmp = os.path.join(tempfile.mkdtemp(prefix="richard_update_"), asset["name"])   # a folder nobody can guess
    else:
        # Linux: download right next to the AppImage being replaced. /tmp is often a different
        # drive (e.g. in memory on Arch), and a file can't be moved across drives in one step.
        folder = os.path.dirname(os.environ["APPIMAGE"])
        if not os.access(folder, os.W_OK):
            raise RuntimeError(f"Richard can't write to {folder}, so it can't replace itself there. Download the "
                               "new AppImage from the releases page instead.")
        tmp = os.path.join(folder, f".{asset['name']}.download")
    try:
        _download(asset["browser_download_url"], tmp)
    except BaseException:
        if os.path.exists(tmp):                               # don't leave half a download behind
            os.remove(tmp)
        raise
    try:
        _verify(tmp, asset["name"], res.get("sums"))
    except BaseException:
        os.remove(tmp)
        raise
    log.info("installing update %s", res["version"])
    if paths.IS_WINDOWS:
        subprocess.Popen([tmp, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"],
                         creationflags=0x00000008)           # the installer restarts Richard when done
        os._exit(0)
    else:
        target = os.environ["APPIMAGE"]
        os.chmod(tmp, 0o755)
        os.replace(tmp, target)
        os.execv(target, [target, "--after", str(os.getpid())])


# ------------------------------------------------------------------ automatic checks
def start_background_checks(gui, cfg):
    """Check ~20 s after start, then daily. Tells the window when something new is out."""
    if not cfg.get("updates", {}).get("auto_check", True):
        return

    def loop():
        time.sleep(20)
        while True:
            try:
                res = check()
                from .config import user_settings
                skipped = user_settings().get("updates", {}).get("skipped", "")       # may have changed since start
                if res["newer"] and res["version"] != skipped:
                    gui.call(lambda: gui.update_available(res))
            except Exception as e:  # noqa: BLE001
                log.info("update check failed: %s", e)
            time.sleep(24 * 3600)

    threading.Thread(target=loop, daemon=True, name="update-check").start()
