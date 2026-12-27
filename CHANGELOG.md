# Changelog

All notable changes to Richard. The newest version is at the top.

## [1.7.0] - 2026-12-26

A big round of fixes after checking the whole of Richard.

### Fixed: waking up when you weren't talking to him
- Richard now listens a second time (on your computer) to check he really heard his name before he reacts.
- If what he hears doesn't sound meant for him, he usually stays quiet instead of answering.
- **Stop him silently:** Ctrl+Alt+Backspace (Windows), a click on the buddy while he talks, the new **Stop** button, or **Stop talking** in the tray menu.

### Fixed: safety
- When using apps for you, Richard himself now asks before every button that sends, posts or deletes, naming the button and the window. One "yes" can't be used for anything else.
- He never presses buy or pay buttons, never types into password boxes, and never types into terminals, the Run box, Start menu search or the registry editor.
- He only opens normal web addresses, and shows downloaded programs and scripts in their folder instead of running them.
- Updates are only installed when their checksum matches.
- What you dictate, copy or note down is no longer written to the log. Log lines now have a date.
- The Spotify login page ignores requests that aren't part of your login.

### Fixed: things that stopped working silently
- **Microphone:** if it's unplugged or stops sending sound, Richard reconnects by himself.
- **An unexpected error** no longer stops Richard from listening, freezes the buddy, or freezes the window.
- **Reminders** are kept until they've really been spoken. **Alarms** ring for up to 5 minutes, until you say "stop".
- **Saved data:** a damaged file is recovered from its previous version instead of being wiped.

### Fixed: doing the wrong thing
- **Routines** only run on their own phrase ("gaming mode off" no longer runs "gaming mode on"), and deleting one never removes another.
- **"Forget..."** removes one matching memory, or asks which one you mean.
- **"Pause"** no longer opens Spotify when it's closed.
- Finding files by name is fast again on Windows (it silently used the slow way).
- When your free AI services are busy, Richard says so instead of "no AI keys yet". A failed request no longer confuses the next one.
- He no longer mistakes questions like "how is necessary spelled" for corrections to remember.
- An update you skipped stays skipped. "10 minute timer" is no longer called "10 minute timer timer".
- **Linux:** hide and seek starts, the mouse wheel works in Settings, an empty clipboard isn't an error, and helper programs are cleaned up.

### Changed
- **Lighter:** changing the wake word no longer loads a second speech model, and the buddy keeps fewer pictures in memory.
- **Faster, and kinder to free AI limits:** each request sends only the skills it needs.

## [1.6.1] - 2026-12-03

### Fixed
- **Long replies in Richard's window:** the text no longer gets cut off and the buttons no longer disappear. The conversation area now scrolls (with a scrollbar that only shows when needed), and the window stays the same size.

## [1.6.0] - 2026-11-29

### Added
- **Routines (your own voice commands):** "Remember when I say 'wake up' to open Discord and Spotify" - from then on, saying the phrase does it all. Routines can use anything Richard can do, and work even if speech recognition gets the phrase slightly off.
- **Memory vault:** a new Settings tab to see, add and delete your routines, and the facts Richard remembers about you.
- **Richard learns from you:** when you correct him or explain what you mean ("you misunderstood me", "that's not right, it's X", "when I say my playlist I mean...", spellings), he does it and saves it to your Memory vault, so he gets it right next time.
- **Steam games:** "Play Stardew Valley" starts any installed Steam game, on Windows and Linux (Proton handles Windows games on Linux). "Open ..." also finds Steam games.
- **Linux: Windows programs** installed with Wine (and menu entries from Wine, Bottles, Lutris) can be opened by name.
- **Voice volume:** Settings → General → Voice has a new slider for how loud Richard talks (and his chime), without changing the rest of your PC's sound. Press **Test** to hear it.

### Fixed
- **Parkour challenge:** a flag only counts when Richard actually reaches it (checked on screen). If he can't reach one after three tries, he says so instead of collecting it anyway.
- **Hyprland:** the buddy's windows get Hyprland window rules (no blur, shadow, border or rounding: no more box around him) and are kept above the apps you open.
- **Linux, Wayland: typing** now uses wtype/ydotool before xdotool (which can only type into X11 apps); on Hyprland it can also paste the text if neither is installed.
- **Linux, Wayland: "what's on my screen?"** and the buddy's parkour inside apps now also work through the desktop's screenshot portal when grim isn't installed.
- **Linux: dancing to Spotify** also works with PipeWire's own tools, and falls back to a steady beat (using Spotify's "now playing" status) when no audio tool is available.
- **Linux:** app search now looks in sub-folders of the app menus, and his instructions no longer say he's on Windows.
- Linux log now records what the buddy can see on your desktop (helper, windows, screen reading) to make problems easier to fix.

## [1.5.3] - 2026-11-28

### Fixed
- **Linux (Wayland, e.g. Hyprland): the buddy still showed in a black box.** With the new transparent drawing, Richard was also still cutting the window to the buddy's outline, and XWayland paints everything outside that cut black. Transparent windows now only limit where they take mouse clicks. Richard also asks the display server itself whether it's XWayland (in case Wayland's environment variables are missing), and the log says which drawing method the buddy uses.
- README: clearer Linux requirements (FUSE, and XWayland on Wayland desktops).

## [1.5.2] - 2026-11-28

### Added
- **Spotify login port:** under Spotify in Settings > API keys you can now change the port Spotify sends you back to (normally 8888), in case another program already uses it. Richard shows the exact Redirect URI to add to your Spotify app.

### Fixed
- Linux: **updating failed with "Invalid cross-device link"** when /tmp is on a different drive (common on Arch). Updates now download next to the AppImage they replace.
- Spotify: if the login port is busy, Richard now says so and what to do, instead of nothing happening. While connecting, Settings also offers the login link (Open / Copy link) in case no browser opens.
- Linux: programs Richard opens (your browser, apps, folders) could fail to start because they picked up Richard's own bundled libraries. They now use your system's.

## [1.5.1] - 2026-11-28

### Fixed
- **Linux (Hyprland, Sway and other Wayland desktops): the desktop buddy showed inside a black box**, with leftover bits of earlier frames. Those desktops ignore the way Richard cut his window to shape, so on Wayland the buddy (and the flags, falling goodies, grappling rope and obstacle courses) now use real per-pixel transparency instead.
- The API key guide now says Google Gemini keys start with `AQ.`.

## [1.5.0] - 2026-11-28

Same features as 1.4.1 (including the fix for Richard closing on Arch Linux), under a new license.

### Changed
- **New license:** Richard is free for personal and other non-commercial use under the PolyForm Strict License 1.0.0. Commercial use needs a paid license (email kappinchromie@gmail.com), and sharing copies or making changed versions isn't allowed. Older versions are no longer available to download.

## [1.4.1] - 2026-11-28

### Fixed
- **Linux (Arch and other newer distros): Richard closed straight away when opening the microphone.** The AppImage carried its own older copies of the system's sound, X11 and font libraries, which clashed with newer audio plugins (e.g. PipeWire's). It now uses your system's own copies.
- If the microphone can't be opened, Richard now stays open and tells you why, instead of closing.
- Crashes now leave a report (`crash.log` next to `richard.log`), so problems are easier to fix.

## [1.4.0] - 2026-11-28

### Added
- **Richard can use your apps for you (Windows).** Ask for things that happen inside an app, even several steps in a row: "Open Discord and send 'running late' to Sam", "Open a Google Doc and write a packing list", "Turn on dark theme in Discord's settings". He reads the window's buttons and boxes and clicks and types like a person, checking the screen after each step.
  - He always asks you out loud before anything that sends, posts, deletes or can't be undone, and does it only if you say yes.
  - He never types passwords, card numbers or codes, and never buys or pays for anything.
  - Say "stop", or move your mouse, to stop him straight away.
  - If an app doesn't describe its buttons, he can look at one screenshot of that window with Google Gemini (Settings → General lets you turn that off).
- **The desktop buddy helps:** if he's on screen, he floats over to each button and presses it (clicks still go to the app, not to him).

## [1.3.0] - 2026-11-28

### Added
- **Per-app volume:** turn one app up or down, or mute it, without touching anything else. "Turn Discord down", "Mute Chrome", "Set Firefox to 30 percent", or "What's playing sound?" for a list. It's the same slider as Windows' volume mixer (on Linux, PulseAudio/PipeWire's). Apps only show up there while they're playing sound.

### Fixed
- Volume commands could fail with an error on some requests on Windows. Fixed.
- New app icon: his hair is one piece now (no floating bits, no streak), with smoother edges.

## [1.2.0] - 2026-11-28

🤵 **The desktop buddy comes to Linux**, and you can now connect your own AI.

### Added
- **The desktop buddy on Linux:** follow, parkour, chill, all 8 items, all 7 games, tricks, dancing to Spotify, picking him up. Works across all your monitors, including ones with different scaling.
  - Everything works on X11 desktops (Linux Mint Cinnamon, Xfce, MATE...).
  - **GNOME on Wayland:** with Richard's small GNOME extension (he asks first). **KDE Plasma on Wayland:** with a KWin helper that's only loaded while Richard runs (he asks first). **Hyprland** and **Sway:** no setup needed.
  - Settings → Buddy shows what works on your desktop.
  - Hide and seek on Linux: he hides behind one of your windows; move it to find him.
- **"Close / switch to ..." by voice on Wayland** (GNOME, KDE, Hyprland, Sway), including minimized windows. On X11 it no longer needs `wmctrl`.
- **Your own AI server:** connect a model running on your own PC (Ollama, LM Studio, llama.cpp...) or any OpenAI-compatible service. Settings → API keys → **Your own AI server**: type the address, press **Find models**, pick one from the list, and save. Use it first, or only as a backup.

### Fixed
- Linux: screens with several monitors are detected correctly (each monitor's own size and panel).

## [1.1.0] - 2026-11-28

🐧 **Richard comes to Linux.**

### Added
- **Linux AppImage** for Ubuntu, Mint, Debian, Arch and more, on X11 and Wayland. Download one file, make it executable, double-click.
- Richard adds himself to your Linux app menu, and **Start Richard when I log in** works on Linux too.
- On Linux, keys are stored in your system keyring.
- Linux versions of the PC skills: apps, folders, files, volume, media keys, clipboard, typing, screenshots, dark mode and Settings pages. Each one switches on when its helper package is installed (see the README).
- The in-app updater works for the AppImage too.

### Fixed
- **Far fewer accidental wake-ups.** Everyday speech that sounds a bit like "Richard" (orchard, Rick, picture, record...) no longer wakes him, and neither does mentioning his name in the middle of a sentence. In testing, accidental wake-ups dropped from about 1 in 6 sentences to about 1 in 180, with no missed real wake-ups.
- Asking him to pause Spotify no longer ends with him saying it failed. He sometimes pressed pause twice, and Spotify refused the second one. Now he never repeats the same action back to back (no more double skips either), and pausing something already paused just says so.
- The "How do I get these keys?" button text no longer gets cut off in Settings.
- Spotify setup is clearer in the guide: where to paste the Client ID, why you need Premium, and what common messages mean.

### Not yet on Linux
- The desktop buddy. It's planned for a future update.

## [1.0.0] - 2026-11-28

🎉 **The first public release of Richard.**

### 🗣️ Voice assistant
- Wake him by saying **"Richard"**. Detection happens entirely on your computer, at about 0.03% CPU.
- **Pick your own wake word** in Settings → General. Most common words and names work, like Jarvis, Friday or Computer.
- Follow-up listening (no need to repeat his name), and say **"stop"** to interrupt him.
- Natural online voice, with an offline voice you can switch to in Settings.
- Remembers your last few conversations, plus facts you ask him to remember.

### 🧠 Skills
- **Web answers** for news, sports and facts (Tavily, with Gemini and Wikipedia as backups), plus weather, news headlines, maths, unit and currency conversion.
- **Your PC:** open, close and switch apps, open folders by name, find files, screenshots, "what's on my screen?", CPU/RAM/disk status, dark mode, Settings pages, recycle bin (asks first).
- **Media:** volume, play/pause/skip, and full **Spotify** control (Premium): play anything, your playlists and liked songs, queue, like, Spotify's own volume.
- **Organisation:** timers, reminders, alarms (with repeats), lists, notes.
- **Writing:** dictation typing, and summarizing or translating your clipboard.
- Add **"in the background"** to open things minimized, without leaving your game.

### 🤵 Desktop buddy
- A pixel-art butler with follow, **parkour** and **chill** (naps in a bed) modes.
- Parkours across window edges, desktop icons, the taskbar, and lines and boxes inside your apps.
- 8 items: rocket boots, roller skates, spring shoes, pogo stick, spike claws, grappling hook, umbrella, jetpack.
- 7 games: parkour challenge, hide and seek, tag, catch, obstacle course, whack-a-Richard, treasure hunt.
- Tricks (flip, spin, dance and more), dancing to Spotify on the beat, a talking animation, hover hearts, and pick-up-and-drag.

### ⚙️ App
- Windows installer (no admin needed), Start menu shortcuts and an optional desktop shortcut, plus "start when I log in".
- **Settings window** (⚙): lock in API keys (tested, then stored in Windows Credential Manager), microphone, wake word, sensitivity, voice, units, buddy options.
- **Automatic updates:** Richard checks GitHub and offers new versions. You can also use Settings → Updates → Check for updates.
- Your settings and memory are kept in `%APPDATA%\Richard` and survive updates.
