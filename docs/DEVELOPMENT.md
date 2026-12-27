# Richard - developer notes

How Richard works inside, how to run it from source, add skills, build and release.
(The user guide is the main [README](../README.md).)

> **License note:** these are the maintainer's notes. Richard's [license](../LICENSE) (PolyForm Strict 1.0.0)
> allows personal, non-commercial use as provided, but not changed versions, new works based on Richard, or
> sharing copies. For any other use, including commercial use, email kappinchromie@gmail.com.
> (A commercial customer also needs a different voice: the default one uses Microsoft Edge's read-aloud service,
> which isn't licensed for that. The offline voice is fine.)

## Running from source

```
py -3.13 -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt -c constraints.txt
.venv\Scripts\python tools\get_model.py
```
Then `run.bat`. (`get_model.py` downloads the offline speech model into `models/` and checks it.)
Keys: use Settings, or a `.env` file in the project folder (`KEY=value` lines; imported into the
key vault once, and still used to fill any key that isn't saved in Settings).

## Where things live

| What | Where |
|---|---|
| Default settings (shipped) | `config.toml` in the project / app bundle |
| Your changed settings | `%APPDATA%\Richard\settings.toml` (Linux: `~/.config/richard/settings.toml`) |
| API keys | Windows Credential Manager / Linux keyring (`richard/keys.py`) |
| Memory, notes, lists, reminders, logs | `%APPDATA%\Richard\data` (Linux: `~/.local/share/richard`) |
| Override all of the above | set `RICHARD_HOME` to a folder |

## Tests

```
.venv\Scripts\python -m pytest tests
```
They use a throwaway home folder, no real keys, no network, and open nothing. GitHub runs them on Windows
and Linux for every push, and a release isn't built unless they pass. Fixing a bug? Write the failing test first.

`constraints.txt` holds the exact library versions used for tests and releases; the speech model and
appimagetool are checked against a fixed SHA-256.

## Building and releasing

1. Bump `__version__` in `richard/__init__.py`.
2. Add a section to `CHANGELOG.md` (`## [1.2.0] - YYYY-MM-DD`): written for users.
3. Commit, then `git tag v1.2.0` and `git push origin main --tags`.
4. GitHub Actions (`.github/workflows/release.yml`) builds `Richard.exe` with PyInstaller (`richard.spec`),
   self-tests it, builds the installer with Inno Setup (`installer/richard.iss`), and publishes the release
   with the changelog section as patch notes. Installed copies offer the update by themselves.

Local test build: `.venv\Scripts\pyinstaller richard.spec --noconfirm`, then `dist\Richard\Richard.exe --selftest`.

## How it works

```
mic ──► loudness gate ──► Vosk (offline, only listens for "Richard")
                                   │ heard his name
                                   ▼
          second offline listen: was it really "Richard"? (if not: ignored, nothing is sent)
                                   ▼
                     record until you pause
                                   ▼
   speech-to-text: Groq Whisper → Cloudflare Whisper → Gemini → offline Vosk
                                   ▼
  AI brain with tools: Groq → NVIDIA → Google → xKiro → OpenRouter → Cloudflare
                       (falls through on rate limits, timeouts or outages)
                                   ▼
        reply spoken by Edge neural voice (offline Windows voice as fallback)
        ...then listens ~2.5 s for a follow-up, no "Richard" needed
```

Only the wake word runs locally. The speech model is loaded once and shared (`richard/speech_model.py`).
The speech library reserves anywhere from 400 MB to over 1 GB of address space, different on every start; that isn't RAM in use
(about 170-190 MB).

## Starting and stopping

- **Desktop shortcut** or **Start Menu → Richard**. You can pin either one (or the running window) to the taskbar.
- He **starts with Windows**, minimized. To turn that off: `run.bat --remove-startup`.
- **Close him** by right-clicking him on the taskbar and choosing Close window, by using the window's X, or from the tray icon's Quit Richard.
- **Pause listening** with the button in his window or the tray icon. Use it during calls.

| Command | What it does |
|---|---|
| `run.bat` | Voice mode: window, tray icon, wake word |
| `run.bat --text` | Type instead of talking. Handy for testing skills |
| `run.bat --check` | Test API keys and model names |
| `run.bat --devices` / `--voices` | List microphones and voices |
| `run.bat --install-shortcuts` / `--remove-shortcuts` | Desktop and Start Menu shortcuts |
| `run.bat --install-startup` / `--remove-startup` | Start with Windows |

**Spotify setup (done once):** create an app at developer.spotify.com/dashboard with the redirect URI `http://127.0.0.1:8888/callback` and the Web API enabled. Put its Client ID in **Settings → API keys → Spotify**, then press **Connect Spotify** and approve. It needs Premium for playback control. If Spotify ever says the login expired, press Connect Spotify again.

For where settings, memory files and the log live, see [Where things live](#where-things-live). Each data file keeps its previous version next to it (`.json.bak`), and a damaged file is set aside as `.damaged-…` instead of being overwritten.

## Talking to him

- Say "Richard", wait for the beep, and talk. Or say it all at once: "Richard, open Spotify".
- After he answers, just keep talking within about 2.5 seconds to follow up.
- Say **"stop"** (or "Richard, stop") to cut him off mid-sentence, or do it silently: `Ctrl+Alt+Backspace` (Windows), the Stop button, the tray icon, or a click on the buddy (`richard/hush.py`).
- He remembers your last 8 exchanges, even across restarts, plus any facts you tell him to remember.

**"In the background":** add it (or "minimized", or "don't show it") to anything that opens something, and it opens without covering your screen. That covers apps, websites, searches, folders, files, and Spotify when it has to start up. For example: "Richard, play lofi on Spotify in the background". Richard minimizes the window the moment it appears and hands focus straight back to whatever you were in, like your game. One quirk: for about 10 seconds afterwards, if that same app grabs focus again, it gets minimized again.

## What he can do

| Area | Examples |
|---|---|
| **Apps** | "open Discord", "close Chrome", "switch to Spotify" |
| **Folders and files** | "open my downloads folder", "open the minecraft mods folder", "find my resume", "remember that 'school' means D:\School" |
| **Web** | "who won the game last night?", "search YouTube for lofi", "open reddit.com" |
| **Weather and news** | "do I need a jacket tomorrow?", "what's the news?", "any NASA news?" |
| **Maths and conversions** | "18 percent of 64.50", "10 miles in km", "50 dollars in pounds" |
| **Media and volume** | "pause", "next song", "volume to 30", "turn it down a bit" (whole PC) |
| **Spotify** | "play Mr Brightside", "play some Daft Punk", "play my liked songs", "play my gym playlist", "skip", "shuffle on", "turn Spotify down to 30", "what song is this?", "like this song", "queue Bohemian Rhapsody", "add this to my chill playlist" |
| **Timers, reminders, alarms** | "10 minute pasta timer", "remind me to call mom at 6", "alarm at 7 on weekdays" |
| **Lists and notes** | "add milk to my shopping list", "take a note: …", "read my notes" |
| **Memory** | "remember I live in Chicago", "forget my coffee order" |
| **Writing** | "type: see you at 5", "summarize what I copied", "translate my clipboard to Spanish", "draft an email to my boss saying I'm sick" (copied for you to paste) |
| **Your PC** | "what's using my CPU?", "how much disk space?", "take a screenshot", "what's on my screen?", "dark mode on", "open bluetooth settings", "empty the recycle bin" (he asks first) |
| **Himself** | "show yourself" / "hide" (a pixel-art desktop buddy who follows your mouse), "talk faster", "change your voice to something American" |

**The desktop buddy** waves when he appears and walks after your mouse. While Richard talks he shows a speech bubble and gestures. When he's standing still, every 5 to 14 seconds he does a random idle: bow, look around, check his pocket watch, tap his foot, stretch, fix his bow tie, yawn or whistle. If the mouse doesn't move for 45 seconds he sits down and dozes off, and moving the mouse wakes him.

- **Tricks:** "Richard, do a flip", or jump, spin, dance, wave, or bow.
- **Hover** over him: he stays put, looks up at your cursor, blushes, and floats little hearts.
- **Click and hold** to pick him up (he dangles and flails). **Drag** him around (his legs swing behind him). **Let go** and he lands and dusts himself off.
- **Click anywhere** and he notices ("!"). **Double-click** something, like opening a file, and he leans in curiously ("?").
- Only his visible pixels catch the mouse. Clicks on the empty space around him go through to whatever is underneath.

**Modes** (he remembers the last one you picked):

| Say | Mode |
|---|---|
| "Richard, follow me" | Walks after your mouse (the original behaviour) |
| "Richard, parkour" | Runs, jumps, wall-kicks, grabs ledges and drops between window edges, uncovered desktop icons, the taskbar, and lines and boxes **inside** apps. A fullscreen app becomes a course. He rides windows that move, and falls if the one he's on closes. Occasionally he flips on big jumps. |
| "Richard, chill out" | Drops onto whatever is below him and hangs out. After about a minute he finds a spot with room for a bed (never overlapping desktop icons), a bed poofs in, and he naps. Hover over him, pick him up, or have Richard talk to wake him. |

**Items:** "equip …" to put one on, "take off …" or "unequip everything" to remove. He wears one item per slot, and equipping a second item for the same slot swaps it.

| Slot | Item | Effect |
|---|---|---|
| Feet | rocket boots | Jumps more than twice as high and much longer, with flames |
| Feet | roller skates | More than twice as fast, skids with sparks when he turns, glides along edges |
| Feet | spring shoes | Higher jumps, and every landing bounces him up a bit higher than the last |
| Feet | pogo stick | Always bouncing (higher each hop), even standing still |
| Hands | spike claws | Climbs up and down walls |
| Hands | grappling hook | Swings on a rope to ledges far away |
| Hands | umbrella | Floats down slowly from big drops and glides farther (carried like a cane otherwise) |
| Back | jetpack | Flies in bursts with a fuel gauge, landing to refuel between flights |

**Dancing:** while Spotify is playing, whenever he's standing around (following you, resting between parkour runs, or chilling), he dances with a new move on every beat. Windows' volume meter tells him what Spotify is doing, so there are no Spotify API calls and nothing leaves your PC. Anything that comes out of Spotify counts, including podcasts. Turn it off with `dance_to_music = false`.

**Games** (Richard keeps answering questions and controlling your PC during them):
- **"Richard, parkour challenge":** three flags and a Ready button appear. Drag the flags anywhere (each drops onto the surface below it), press Ready, and Richard parkours to collect them against the clock.
- **"Richard, hide and seek":** he vanishes into one of your desktop files. Open it (double-click) to find him, and he pops out with "You found me!" and your time. Meanwhile he sometimes peeks or waves from behind *other* icons as decoys, but only when your desktop is visible.
- **"Richard, let's play tag":** after a 3-second countdown he chases your cursor, getting faster and faster. See how long you last.
- **"Richard, let's play catch":** goodies fall for 60 seconds (apple and pear 1 point, coin 3, star 5). Drag him with his basket to catch them.
- **"Richard, obstacle course":** the screen dims, and you drag to draw platforms (sideways lines) and walls (up-down lines). There's an Undo button. Press Ready and he runs your platforms in the order you drew them, against the clock.
- **"Richard, whack-a-Richard":** he pops up from behind windows, icons and the taskbar. Click him before he ducks. Every 5 pops he gets faster, and the game lasts 40 seconds.
- **"Richard, treasure hunt":** a coin is hidden somewhere on screen, and he says warmer, colder, hot or burning hot as you move the mouse. Click to dig. While you hunt, your clicks are caught so you don't click your apps by accident.
- **"Richard, I'm done playing":** stops the game (in hide and seek, he shows where he was) and goes back to the mode you had before.

Seeing inside apps works by analysing a shrunken screenshot in memory; nothing is saved or sent. You can turn it off with `see_inside_apps = false` under `[pet]` in `config.toml`. The buddy can't appear over games in *exclusive* fullscreen (a Windows limit); borderless fullscreen works. His art is drawn in `richard/sprites.py`, and his behaviour lives in `richard/pet.py`. To make him bigger, set `scale` under `[pet]` in `config.toml`.

## Adding a skill

Drop a `.py` file in `skills/` (or add to an existing one) and restart Richard:

```python
from typing import Annotated
from richard.tools import tool, say, app

@tool
def roll_dice(sides: Annotated[int, "Number of sides on the die"] = 6) -> str:
    """Roll a die and return the result."""
    import random
    return f"Rolled a {random.randint(1, sides)}."
```

- The **docstring** tells the AI when to use the tool, so keep it clear and short.
- `Annotated[type, "description"]` describes each argument. `Literal[...]` gives a fixed set of choices.
- Return a short string saying what happened. The AI turns it into a spoken reply.
- `say("...")` speaks immediately. `app.tts`, `app.cfg` and `app.pet` give access to Richard's parts.
- `@context` adds text to the AI's instructions on every request. See `skills/memory.py`.
- For anything destructive, add a `confirmed: bool = False` argument and return "NEEDS CONFIRMATION…" until it's true. See `empty_recycle_bin`.
- A broken skill file is logged and skipped. It won't crash Richard.

Richard only sends the AI the skill groups a request needs. The core group (apps, websites, time, web answers, weather and maths) always goes. Other groups are picked by keywords in what you said, or kept because they were used earlier in the conversation. If something is missed, the AI can load a group itself with `use_more_skills`. A new skill file is always sent until you give it a group and keywords in `richard/router.py`. This keeps requests around 1,500–3,000 tokens instead of 5,000+, so Groq (the fastest provider, with a free limit of 8,000 tokens a minute) can be first in line, and NVIDIA takes over whenever Groq is rate-limited.
