"""Spotify Web API client with PKCE login (no client secret needed).

One-time setup: Settings > API keys > Spotify (Client ID, then Connect Spotify).
The refresh token is saved in data/spotify_token.json and renewed automatically.
"""
import base64
import hashlib
import html
import http.server
import os
import secrets
import threading
import time
import urllib.parse
import webbrowser

import requests

from . import storage

DEFAULT_PORT = 8888


def port() -> int:
    """The local port Spotify sends you back to after you press Agree (Settings > API keys > Spotify)."""
    from .config import user_settings
    try:
        p = int(user_settings().get("spotify", {}).get("login_port", DEFAULT_PORT))
    except (TypeError, ValueError):
        p = DEFAULT_PORT
    return p if 1024 <= p <= 65535 else DEFAULT_PORT


def redirect_uri(p: int | None = None) -> str:
    """Must match a Redirect URI in your Spotify app's settings, exactly."""
    return f"http://127.0.0.1:{p or port()}/callback"
SCOPES = ("user-read-playback-state user-modify-playback-state user-read-currently-playing "
          "user-library-read user-library-modify playlist-read-private playlist-read-collaborative "
          "playlist-modify-private playlist-modify-public")
API = "https://api.spotify.com/v1"
_lock = threading.Lock()


class SpotifyError(Exception):
    pass


def _client_id() -> str:
    cid = os.environ.get("SPOTIFY_CLIENT_ID", "").strip()
    if not cid:
        raise SpotifyError("your Spotify Client ID isn't set yet - add it in Settings > API keys > Spotify")
    return cid


def connected() -> bool:
    return bool(storage.load("spotify_token", {}).get("refresh_token"))


# ------------------------------------------------------------------ login
def login(timeout=300, on_url=None) -> str:
    """Sign in to Spotify in the browser. on_url(url) is called with the sign-in link first (so the
    Settings window can offer it too, in case no browser opens)."""
    cid = _client_id()
    p = port()
    redirect = redirect_uri(p)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    state = secrets.token_urlsafe(16)
    got: dict = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if urllib.parse.urlparse(self.path).path != "/callback":
                self.send_response(404); self.end_headers(); return
            if not secrets.compare_digest(q.get("state", [""])[0].encode(), state.encode()):
                self.send_response(400); self.end_headers(); return          # not the login we started
            got.update({k: v[0] for k, v in q.items()})
            ok = "code" in got
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            msg = ("Richard is connected to Spotify. You can close this tab." if ok
                   else f"Spotify login failed: {html.escape(got.get('error', 'unknown error'))}. You can close this tab.")
            self.wfile.write(f"<html><body style='font-family:Segoe UI;padding:40px'><h2>{msg}</h2></body></html>".encode())

        def log_message(self, *a):
            pass

    try:
        server = http.server.HTTPServer(("127.0.0.1", p), Handler)
    except OSError:
        raise SpotifyError(
            f"port {p} is already being used by another program on this PC. In Settings > API keys > Spotify, "
            f"change the login port (for example to {p + 1 if p < 65535 else 8889}), add the address it shows "
            "to your Spotify app's Redirect URIs, then press Connect Spotify again.") from None
    server.timeout = 1
    url = "https://accounts.spotify.com/authorize?" + urllib.parse.urlencode({
        "client_id": cid, "response_type": "code", "redirect_uri": redirect, "scope": SCOPES,
        "code_challenge_method": "S256", "code_challenge": challenge, "state": state})
    if on_url:
        on_url(url)
    webbrowser.open(url)
    print("A Spotify login page opened in your browser. Approve it there...")
    end = time.time() + timeout
    while "code" not in got and "error" not in got and time.time() < end:
        server.handle_request()
    server.server_close()
    if got.get("state") != state or "code" not in got:
        raise SpotifyError(f"login didn't complete ({got.get('error', 'timed out')})")

    r = requests.post("https://accounts.spotify.com/api/token", timeout=15, data={
        "grant_type": "authorization_code", "code": got["code"], "redirect_uri": redirect,
        "client_id": cid, "code_verifier": verifier})
    if r.status_code != 200:
        raise SpotifyError(f"token exchange failed: {r.text[:200]}")
    _save(r.json())
    me = api("GET", "/me")
    return f"Connected to Spotify as {me.get('display_name') or me.get('id')} ({me.get('product', '?')} account)."


def _save(tok: dict):
    old = storage.load("spotify_token", {})
    storage.save("spotify_token", {
        "access_token": tok["access_token"],
        "refresh_token": tok.get("refresh_token") or old.get("refresh_token"),
        "expires_at": time.time() + tok.get("expires_in", 3600) - 60,
    })


def _token(force_refresh=False) -> str:
    with _lock:
        tok = storage.load("spotify_token", {})
        if not tok.get("refresh_token"):
            raise SpotifyError("NOT_CONNECTED")
        if force_refresh or time.time() >= tok.get("expires_at", 0):
            r = requests.post("https://accounts.spotify.com/api/token", timeout=15, data={
                "grant_type": "refresh_token", "refresh_token": tok["refresh_token"], "client_id": _client_id()})
            if r.status_code != 200:
                raise SpotifyError(f"the Spotify login expired ({r.status_code}) - press Connect Spotify in "
                                   "Settings > API keys to sign in again")
            _save(r.json())
            tok = storage.load("spotify_token", {})
        return tok["access_token"]


# ------------------------------------------------------------------ API
def api(method: str, path: str, **kw):
    for attempt in range(2):
        r = requests.request(method, API + path, timeout=10,
                             headers={"Authorization": f"Bearer {_token(force_refresh=attempt == 1)}"}, **kw)
        if r.status_code == 401 and attempt == 0:
            continue
        break
    if r.status_code in (200, 201) and r.content:
        try:
            return r.json()
        except ValueError:
            return None
    if r.status_code < 300:
        return None
    try:
        err = r.json().get("error", {})
        reason, msg = err.get("reason", ""), err.get("message", r.text[:150])
    except ValueError:
        reason, msg = "", r.text[:150]
    if reason == "PREMIUM_REQUIRED":
        raise SpotifyError("Spotify Premium is required for that")
    if reason == "NO_ACTIVE_DEVICE" or r.status_code == 404 and "device" in msg.lower():
        raise SpotifyError("NO_DEVICE")
    raise SpotifyError(f"Spotify said: {msg} ({r.status_code})")


def device_id(start_app=True, background=False) -> str:
    """An active Spotify device; wakes this PC's Spotify (or opens it) if nothing is active.
    background=True opens the app minimized and keeps focus where the user is (e.g. a game)."""
    devs = (api("GET", "/me/player/devices") or {}).get("devices", [])
    for d in devs:
        if d.get("is_active"):
            return d["id"]
    pick = next((d for d in devs if d.get("type") == "Computer"), devs[0] if devs else None)
    if pick is None and start_app:
        from .platform_util import launch
        from . import paths

        def open_spotify():
            if paths.IS_WINDOWS:
                os.startfile("spotify:")
            else:
                import shutil
                import subprocess
                cmd = (["spotify"] if shutil.which("spotify") else
                       ["flatpak", "run", "com.spotify.Client"] if shutil.which("flatpak") else ["xdg-open", "spotify:"])
                subprocess.Popen(cmd, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        launch(open_spotify, background, {"spotify.exe"})                         # open the Spotify app
        for _ in range(20):
            time.sleep(0.75)
            devs = (api("GET", "/me/player/devices") or {}).get("devices", [])
            if devs:
                pick = next((d for d in devs if d.get("type") == "Computer"), devs[0])
                break
    if pick is None:
        raise SpotifyError("Spotify isn't open on any device")
    api("PUT", "/me/player", json={"device_ids": [pick["id"]], "play": False})
    time.sleep(0.4)
    return pick["id"]


def current() -> dict | None:
    return api("GET", "/me/player")
