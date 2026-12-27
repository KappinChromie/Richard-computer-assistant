"""Spotify control through the official Web API (needs Premium + one-time login).

Setup: Settings > API keys > Spotify (Client ID, then Connect Spotify).
"""
import difflib
import random
from typing import Annotated, Literal

from richard import spotify as sp
from richard.tools import tool

BG = Annotated[bool, "True if the user said 'in the background' / 'minimized' / 'don't show it' - "
                     "if Spotify has to be opened, it opens minimized without covering their screen"]

NOT_CONNECTED = ("Spotify isn't connected yet. Tell the user to open Settings, API keys, Spotify: "
                 "add their Client ID if they haven't, then press Connect Spotify. It needs Spotify Premium.")


def _run(fn):
    """Run a Spotify action, turning errors into something Richard can say."""
    try:
        return fn()
    except sp.SpotifyError as e:
        msg = str(e)
        if msg == "NOT_CONNECTED" or "SPOTIFY_CLIENT_ID" in msg:
            return NOT_CONNECTED
        if msg == "NO_DEVICE":
            return "Spotify isn't playing on any device right now - open Spotify and try again."
        return f"Spotify error: {msg}"


def _artists(item) -> str:
    return ", ".join(a["name"] for a in item.get("artists", [])[:2])


def _my_playlists() -> list[dict]:
    out, url = [], "/me/playlists?limit=50"
    for _ in range(4):                           # up to 200 playlists
        page = sp.api("GET", url) or {}
        out += [p for p in page.get("items", []) if p]
        nxt = page.get("next")
        if not nxt:
            break
        url = nxt.replace(sp.API, "")
    return out


def _find_playlist(name: str) -> dict | None:
    pls = _my_playlists()
    names = [p["name"].lower() for p in pls]
    q = name.lower().strip()
    for i, n in enumerate(names):
        if n == q:
            return pls[i]
    for i, n in enumerate(names):
        if q in n:
            return pls[i]
    m = difflib.get_close_matches(q, names, n=1, cutoff=0.5)
    return pls[names.index(m[0])] if m else None


@tool
def spotify_play(what: Annotated[str, "Song, artist, album or playlist name (empty = just resume)"] = "",
                 kind: Literal["song", "artist", "album", "playlist", "my_playlist", "my_liked_songs"] = "song",
                 background: BG = False) -> str:
    """Play music on Spotify: a song, artist, album, public playlist, one of the user's own
    playlists (my_playlist), or their Liked Songs (my_liked_songs)."""
    def go():
        dev = sp.device_id(background=background)
        if kind == "my_liked_songs":
            items = (sp.api("GET", "/me/tracks?limit=50") or {}).get("items", [])
            uris = [i["track"]["uri"] for i in items if i.get("track")]
            if not uris:
                return "Your Liked Songs is empty."
            random.shuffle(uris)
            sp.api("PUT", f"/me/player/play?device_id={dev}", json={"uris": uris})
            return "Playing your Liked Songs, shuffled."
        if not what.strip():
            sp.api("PUT", f"/me/player/play?device_id={dev}")
            return "Resumed."
        name = what.strip()
        if kind in ("my_playlist", "playlist"):
            name = name.removesuffix(" playlist").removeprefix("my ").strip() or name
            pl = _find_playlist(name)                # the user's own playlists win over public ones
            if pl:
                sp.api("PUT", f"/me/player/play?device_id={dev}", json={"context_uri": pl["uri"]})
                return f"Playing your playlist {pl['name']}."
            if kind == "my_playlist":
                return f"Couldn't find a playlist of yours called {name}."
        stype = {"song": "track", "artist": "artist", "album": "album", "playlist": "playlist"}[kind]
        res = sp.api("GET", "/search", params={"q": name, "type": stype, "limit": 5}) or {}
        items = [i for i in res.get(f"{stype}s", {}).get("items", []) if i]
        if not items:
            return f"Couldn't find {what} on Spotify."
        top = items[0]
        if stype == "track":
            sp.api("PUT", f"/me/player/play?device_id={dev}", json={"uris": [top["uri"]]})
            return f"Playing {top['name']} by {_artists(top)}."
        sp.api("PUT", f"/me/player/play?device_id={dev}", json={"context_uri": top["uri"]})
        by = f" by {_artists(top)}" if stype == "album" else ""
        return f"Playing {top['name']}{by}."
    return _run(go)


@tool
def spotify_control(action: Literal["pause", "resume", "next", "previous", "restart_song",
                                    "shuffle_on", "shuffle_off", "repeat_song", "repeat_playlist", "repeat_off"],
                    background: BG = False) -> str:
    """Control Spotify playback: pause, resume, skip, go back, shuffle, repeat."""
    def go():
        if action == "resume":
            dev = sp.device_id(background=background)          # may open Spotify: you want music
        else:                                                   # never open Spotify just to pause or skip
            dev = ((sp.current() or {}).get("device") or {}).get("id")
            if not dev:
                return "Spotify isn't playing anything right now."
        q = f"?device_id={dev}"
        if action in ("pause", "resume"):
            try:
                sp.api("PUT", ("/me/player/pause" if action == "pause" else "/me/player/play") + q)
            except sp.SpotifyError as e:
                # Spotify refuses to pause what's already paused (403 "Restriction violated")
                if "(403)" not in str(e):
                    raise
                playing = bool((sp.current() or {}).get("is_playing"))
                if action == "pause" and not playing:
                    return "Spotify is already paused."
                if action == "resume" and playing:
                    return "Spotify is already playing."
                raise
        elif action == "next":
            sp.api("POST", "/me/player/next" + q)
        elif action == "previous":
            sp.api("POST", "/me/player/previous" + q)
        elif action == "restart_song":
            sp.api("PUT", f"/me/player/seek?position_ms=0&device_id={dev}")
        elif action.startswith("shuffle"):
            sp.api("PUT", f"/me/player/shuffle?state={'true' if action == 'shuffle_on' else 'false'}&device_id={dev}")
        else:
            state = {"repeat_song": "track", "repeat_playlist": "context", "repeat_off": "off"}[action]
            sp.api("PUT", f"/me/player/repeat?state={state}&device_id={dev}")
        return f"Done: {action.replace('_', ' ')}."
    return _run(go)


@tool
def spotify_volume(percent: Annotated[int, "Set Spotify's own volume to this (0-100); -1 to only change it"] = -1,
                   change: Annotated[int, "Change Spotify's volume by this many points, e.g. -20 or 15"] = 0) -> str:
    """Set Spotify's own volume (its in-app volume slider), not the whole PC's."""
    def go():
        cur = sp.current() or {}
        dev = cur.get("device") or {}
        if not dev:
            sp.device_id()
            cur = sp.current() or {}
            dev = cur.get("device") or {}
        if dev and dev.get("supports_volume") is False:
            return f"Spotify can't change the volume on {dev.get('name', 'that device')}."
        now = 50 if dev.get("volume_percent") is None else dev["volume_percent"]
        target = percent if percent >= 0 else now + change
        target = max(0, min(100, int(target)))
        sp.api("PUT", f"/me/player/volume?volume_percent={target}")
        return f"Spotify volume set to {target} percent."
    return _run(go)


@tool
def spotify_now_playing() -> str:
    """What song is playing on Spotify right now (title, artist, album, progress)."""
    def go():
        cur = sp.api("GET", "/me/player/currently-playing")
        if not cur or not cur.get("item"):
            return "Nothing is playing on Spotify."
        it = cur["item"]
        pos, dur = cur.get("progress_ms", 0) // 1000, it.get("duration_ms", 0) // 1000
        state = "Playing" if cur.get("is_playing") else "Paused on"
        album = it.get("album", {}).get("name") or it.get("show", {}).get("name", "")
        return (f"{state} {it['name']} by {_artists(it) or 'unknown'}"
                f"{', from ' + album if album else ''} ({pos // 60}:{pos % 60:02d} of {dur // 60}:{dur % 60:02d}).")
    return _run(go)


@tool
def spotify_like(action: Literal["like", "unlike", "check"] = "like") -> str:
    """Like (save to Liked Songs) or unlike the song playing on Spotify, or check if it's liked."""
    def go():
        cur = sp.api("GET", "/me/player/currently-playing") or {}
        it = cur.get("item")
        if not it or it.get("type") != "track":
            return "No song is playing to like."
        tid, name = it["id"], it["name"]
        if action == "check":
            liked = (sp.api("GET", f"/me/tracks/contains?ids={tid}") or [False])[0]
            return f"{name} is {'already' if liked else 'not'} in your Liked Songs."
        sp.api("PUT" if action == "like" else "DELETE", f"/me/tracks?ids={tid}")
        return f"{'Added' if action == 'like' else 'Removed'} {name} {'to' if action == 'like' else 'from'} your Liked Songs."
    return _run(go)


@tool
def spotify_queue(what: Annotated[str, "Song to add to the queue, e.g. 'Mr Brightside'"],
                  background: BG = False) -> str:
    """Add a song to the Spotify queue (plays after the current one)."""
    def go():
        dev = sp.device_id(background=background)
        res = sp.api("GET", "/search", params={"q": what, "type": "track", "limit": 1}) or {}
        items = [i for i in res.get("tracks", {}).get("items", []) if i]
        if not items:
            return f"Couldn't find {what} on Spotify."
        sp.api("POST", f"/me/player/queue?uri={items[0]['uri']}&device_id={dev}")
        return f"Queued {items[0]['name']} by {_artists(items[0])}."
    return _run(go)


@tool
def spotify_add_to_playlist(playlist: Annotated[str, "Name of one of the user's playlists"]) -> str:
    """Add the song that's playing right now to one of the user's playlists ("add this to my X playlist").
    Finds the current song itself - no need to call spotify_now_playing first."""
    def go():
        cur = sp.api("GET", "/me/player/currently-playing") or {}
        it = cur.get("item")
        if not it or it.get("type") != "track":
            return "No song is playing to add."
        pl = _find_playlist(playlist)
        if not pl:
            return f"Couldn't find a playlist of yours called {playlist}."
        sp.api("POST", f"/playlists/{pl['id']}/tracks", json={"uris": [it["uri"]]})
        return f"Added {it['name']} to {pl['name']}."
    return _run(go)
