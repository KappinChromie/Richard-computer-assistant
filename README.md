<div align="center">

<img src="assets/richard-icon.png" width="128" alt="Richard">

# Richard

**A free, voice-controlled assistant for your computer, with a little desktop buddy.**

Say *"Richard"*, then ask a question or tell him what to do. He opens apps, plays Spotify,
looks things up, sets reminders, controls your volume, and does parkour across your windows.

[![Latest release](https://img.shields.io/github/v/release/KappinChromie/Richard-computer-assistant?label=download)](https://github.com/KappinChromie/Richard-computer-assistant/releases/latest)
[![Tests](https://github.com/KappinChromie/Richard-computer-assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/KappinChromie/Richard-computer-assistant/actions/workflows/ci.yml)
![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078d4)
![Linux](https://img.shields.io/badge/Linux-AppImage-f0b400)
[![License: free for non-commercial use](https://img.shields.io/badge/license-free%20for%20non--commercial%20use-green)](LICENSE)

</div>

---

## ✨ What he can do

| | |
|---|---|
| 🗣️ **Talk naturally** | "Richard, what's the weather tomorrow?" No button needed: he listens for his name. |
| 🌐 **Live answers** | News, sports scores, facts, prices, all looked up on the web. |
| 🖥️ **Control your PC** | Open and close apps, open folders, find files, take screenshots, toggle dark mode, and turn any single app up, down or mute. |
| 🖱️ **Uses your apps for you** | "Open Discord and send 'on my way' to Sam", "write a packing list in a Google Doc": he reads the window and presses the right buttons, one step at a time. Always asks before sending anything. (Windows) |
| 🎵 **Spotify** | Play any song, artist or playlist, skip, like, queue, and change Spotify's own volume. |
| ⏰ **Reminders and timers** | "Remind me to call mom at 6", alarms, timers, shopping lists, notes. |
| ✍️ **Writing help** | Types what you dictate, and summarizes or translates what you copied. |
| 🤵 **Desktop buddy** | A pixel-art butler who follows your mouse, does parkour across your windows, naps in a little bed, dances to your music, and plays games with you. |
| 🔒 **Light and free** | Uses about 0.03% of your CPU while waiting, runs on free AI services, and sends no telemetry. |

---

## 📥 Install (Windows)

1. Go to the [**latest release**](https://github.com/KappinChromie/Richard-computer-assistant/releases/latest).
2. Download **`Richard-x.x.x-Setup.exe`**.
3. Open it. Windows may say **"Windows protected your PC"**, because Richard is a free project and isn't code-signed. Click **More info**, then **Run anyway**.
4. Click through the installer. You don't need to be an administrator.
5. Richard starts and opens **Settings**. Add your free API keys there (see below).

## 🐧 Install (Linux)

Works on Ubuntu, Linux Mint, Debian, Arch and most other modern distros, on both X11 and Wayland.

1. Go to the [**latest release**](https://github.com/KappinChromie/Richard-computer-assistant/releases/latest) and download **`Richard-x.x.x-x86_64.AppImage`**.
2. Right-click it → **Properties** → **Permissions** → tick **Allow executing file as program**.
   (Or in a terminal: `chmod +x Richard-*.AppImage`)
3. Double-click it. Richard adds himself to your app menu and opens **Settings**, where you add your free API keys (see below).

If it won't open:
- **FUSE**, which AppImages use: `sudo apt install fuse3` (Arch: `sudo pacman -S fuse3`). Or skip it by starting Richard with `./Richard-*.AppImage --appimage-extract-and-run`.
- **On Wayland desktops** (GNOME, KDE, Hyprland, Sway...), Richard's windows and the buddy run through **XWayland**, which most desktops already include. If it's missing: Ubuntu/Debian `sudo apt install xwayland`, Arch `sudo pacman -S xorg-xwayland`. Hyprland and Sway also need it switched on in their config (it is by default).

**Optional extras.** Richard works without these, but each one switches on more skills:

| Install | Switches on |
|---|---|
| `wl-clipboard` (Wayland) or `xclip` (X11) | Reading and copying your clipboard, summarize/translate what you copied |
| `xdotool` (X11), `wtype` (Hyprland, Sway, KDE) or `ydotool` (any desktop) | Typing what you dictate (on Hyprland, Richard can also paste without these) |
| `playerctl` | Play/pause/skip for any music or video player |
| `espeak-ng` | The offline voice |
| `grim` (Hyprland, Sway) | Screenshots, "what's on my screen?" and the buddy's parkour on things inside apps. Without it, Richard uses your desktop's screenshot portal if it has one |
| `pipewire` tools or `libpulse` (`pactl`, `parec`) | The buddy dancing on the beat of Spotify (without them he still dances, to a steady beat) |
| `wine` | Opening Windows programs you've installed with Wine |

Ubuntu, Mint and Debian: `sudo apt install wl-clipboard xclip xdotool wtype playerctl espeak-ng grim pulseaudio-utils`
Arch: `sudo pacman -S wl-clipboard xclip xdotool wtype playerctl espeak-ng grim libpulse`

### 🤵 The desktop buddy on Linux

The buddy works on Linux too, on every monitor. How much he can see depends on your desktop, because Wayland doesn't let apps see other windows or the mouse unless the desktop helps:

| Your desktop | What you need | Follows your mouse | Parkour on windows | Click reactions | "Close / switch to" by voice |
|---|---|---|---|---|---|
| **Any desktop on X11** (Mint Cinnamon, Xfce, MATE, KDE/GNOME "on Xorg"...) | Nothing | ✅ | ✅ | ✅ | ✅ |
| **GNOME on Wayland** (Ubuntu, Fedora...) | Richard's small GNOME extension | ✅ | ✅ | ✅ | ✅ |
| **KDE Plasma on Wayland** | Richard's KWin helper | ✅ | ✅ | ❌ | ✅ |
| **Hyprland** | Nothing | ✅ | ✅ | ❌ | ✅ |
| **Sway** | Nothing | Only over his own windows | ✅ | ❌ | ✅ |
| **Other Wayland desktops** | — | Only over his own windows | Walks along the bottom | ❌ | ❌ |

- **GNOME / KDE:** the first time you show him, Richard explains the helper and asks before setting it up (or use **Settings → Buddy**). The GNOME extension needs one log out and back in. The KWin helper is only loaded while Richard runs, so nothing gets installed. Both only tell Richard where windows and the mouse are; nothing is read from inside your apps, and nothing leaves your PC.
- **Parkour inside apps** (lines and boxes) works on X11, Hyprland and Sway (Sway/Hyprland need `grim`). GNOME and KDE on Wayland ask permission for every screenshot, so it's off there.
- **Dancing to Spotify** works everywhere (it listens to Spotify's level through PulseAudio/PipeWire).
- **Hide and seek:** Linux desktops don't share where their icons are, so on Linux he hides behind one of your windows. Move it out of the way to find him!

## 🔑 Set up your free API keys

Richard's brain runs on free AI services. Each one gives you a free **API key**, which is basically a password that lets Richard use it.

**👉 [Step-by-step guide to getting every key](docs/API_KEYS.md)** (about 5 minutes for the recommended ones)

Short version: get a **Groq** key, which is enough to start talking to Richard. Add **NVIDIA** and **Tavily** for the best experience. Everything else is optional.

**Want to run your own AI?** Richard can also use a model running on your own PC (Ollama, LM Studio, llama.cpp...) or any other OpenAI-compatible server: **Settings → API keys → Your own AI server**. Type the address, press **Find models**, pick one, and press **Save**. [More about this](docs/API_KEYS.md#your-own-ai-server-optional)

To add a key: open **Settings** (the ⚙ in Richard's window), go to **API keys**, paste the key into the box, and press **Lock in**. Richard checks the key works and stores it securely in Windows Credential Manager (Linux: your system keyring).

### 🎵 Spotify (Premium only)

Richard can play anything on Spotify, skip, like songs, add to your queue, and change Spotify's own volume.

- ⚠️ **You need Spotify Premium.** Spotify only lets apps control playback on Premium accounts. With Spotify Free, the Spotify skills won't work, though the rest of Richard does.
- You need the **Spotify app** installed on this computer and signed in.
- Setup takes about 5 minutes. You make a free "Spotify app" (it's just a form), paste its **Client ID** into Settings, then click **Connect Spotify**. **👉 [Step-by-step Spotify setup](docs/API_KEYS.md#7-spotify-premium-only)**

---

## 🎙️ How to talk to him

- Say **"Richard"** and wait for the beep, then speak. Or say it all at once: *"Richard, open Spotify."*
- After he answers, he listens for a couple of seconds, so you can follow up without saying his name.
- Say **"stop"** to interrupt him.
- **Stop him without saying anything:** press **Ctrl+Alt+Backspace** (Windows), click the buddy while he's talking, press **Stop** in his window, or pick **Stop talking** from the tray icon.
- **Talking to someone else?** Before he reacts, Richard listens to the recording a second time (on your computer) to check you really said his name. And if what he hears doesn't sound meant for him, he usually stays quiet. (If he starts missing you, put `double_check = false` under `[wake]` in your `settings.toml`.)
- Want a different name? Change it in **Settings → General → Wake word**. Most common words and names work, like *Jarvis*, *Friday*, *Computer* or *Luna*.
- Add **"in the background"** to anything that opens something (*"play lofi on Spotify in the background"*) and it opens minimized, without stealing your screen while you're gaming.

### Things to try

| Ask | What happens |
|---|---|
| "What time is it?" / "What's the weather tomorrow?" | Time, weather and forecast |
| "Who won the game last night?" | Live web answer |
| "Open Discord" / "Close Chrome" / "Switch to Spotify" | App control |
| "Open my downloads folder" / "Find my resume" | Folders and files |
| "Turn the volume down a bit" / "Mute" / "Next song" | Volume and media |
| "Open Discord and send 'running late' to Sam" / "Open a Google Doc and write a packing list for camping" / "Turn on dark theme in Discord's settings" | Using apps for you (Windows) |
| "Play Stardew Valley" / "Launch Assetto Corsa" | Your Steam games (Windows and Linux) |
| "When I say my playlist I mean Late Night Drive" / "That's not right, it's spelled K-A-Y-L-E-E" | Richard learns how you talk and saves it |
| "Turn Discord down" / "Mute Chrome" / "Set Firefox to 30 percent" / "What's playing sound?" | One app's volume (like the volume mixer) |
| "Play Mr Brightside" / "Play my liked songs" / "What song is this?" / "Like this song" | Spotify (Premium) |
| "Set a 10 minute timer" / "Remind me to call mom at 6pm" / "Wake me up at 7 on weekdays" | Timers, reminders, alarms |
| "Add milk to my shopping list" / "Take a note: ..." / "Remember I live in Chicago" | Lists, notes, memory |
| "Type: see you at 5" / "Summarize what I copied" / "Translate my clipboard to Spanish" | Writing |
| "What's using my CPU?" / "Take a screenshot" / "What's on my screen?" / "Dark mode on" | Your PC |
| "Talk faster" / "Change your voice to something American" | His voice |
| "Remember when I say 'wake up' to open Discord and Spotify" / "What are my routines?" | Your own voice commands (routines) |

### 🗝️ Your own voice commands (routines)

Teach Richard a phrase and what to do: *"Richard, remember when I say 'wake up' to open Discord and Spotify, then tell me the weather."* From then on, saying *"Richard, wake up"* does all of it. A routine can use anything Richard can do.

**He learns from you, too.** When you correct him or explain what you mean (*"you misunderstood me"*, *"that's not right, it's X"*, *"when I say my playlist I mean Late Night Drive on Spotify"*, how a name is spelled), he does what you meant and saves it, so he gets it right next time.

See, add and delete your routines and everything he remembers or has learned about you in **Settings → Memory vault**, or just ask *"What are my routines?"* / *"Delete my wake up routine."*

### 🖱️ Using apps for you (Windows)

Ask for something that happens *inside* an app, even several steps in a row, and Richard does it like a person would: he reads the window's buttons and boxes (the same information screen readers use), then clicks and types. If the desktop buddy is on screen, he floats over and presses each button.

- **He always asks first** before anything that sends, posts, deletes or can't be undone: *"Send 'running late' to Sam on Discord?"* Answer yes or no.
- **He never** types passwords, card numbers or codes, and never buys or pays for anything.
- **He won't** type into terminals, the Run box, the Start menu's search or the registry editor.
- **To stop him:** say **"stop"**, press **Ctrl+Alt+Backspace**, or just move your mouse.
- It's best at normal apps and websites (Discord, Chrome, File Explorer, Settings, Office, Google Docs...). For apps that don't describe their buttons, he can look at one screenshot of that window using Google Gemini (switch that off in **Settings → General**).

---

## 🤵 The desktop buddy

Say **"Richard, show yourself"** (or press **Show buddy**). Say **"hide"** to put him away.

**Modes**
- **"Follow me":** he walks after your mouse.
- **"Parkour":** he runs, jumps and wall-kicks across your windows, desktop icons, the taskbar, and even the lines and boxes inside your apps.
- **"Chill out":** he hangs out, then finds a free spot, makes a little bed and naps.

**Tricks:** "do a flip", "jump", "spin", "dance", "wave", "bow". He also dances on the beat whenever Spotify is playing.

**Touch him:** hover over him for hearts, click and drag to pick him up (he flails), and let go to watch him land.

**Items** (one per slot): say **"equip ..."** or **"take off ..."**.

| Slot | Item | What it does |
|---|---|---|
| Feet | Rocket boots | Huge jumps with flames |
| Feet | Roller skates | Super fast, skids around corners |
| Feet | Spring shoes | Bouncier with every landing |
| Feet | Pogo stick | Never stops bouncing |
| Hands | Spike claws | Climbs walls |
| Hands | Grappling hook | Swings on a rope to far-away ledges |
| Hands | Umbrella | Floats down slowly |
| Back | Jetpack | Flies in bursts, then lands to refuel |

**Games** (Richard keeps working as normal while you play)

| Say | Game |
|---|---|
| "Parkour challenge" | Drag 3 flags anywhere, press Ready, and time how fast he collects them |
| "Hide and seek" | He hides inside one of your desktop files. Open the right one to find him. |
| "Let's play tag" | He chases your mouse and gets faster. How long can you last? |
| "Let's play catch" | Drag him with his basket to catch falling fruit and coins |
| "Obstacle course" | Draw your own platforms, and he runs your course against the clock |
| "Whack-a-Richard" | Click him before he ducks back down |
| "Treasure hunt" | Follow his "warmer / colder" hints to a hidden coin |
| "I'm done playing" | Stops any game |

---

## ⚙️ Settings and updates

Click the **⚙** in Richard's window:

| Tab | What's there |
|---|---|
| **API keys** | Add, lock in or reset your keys, or connect your own AI server |
| **General** | Microphone, wake word, sensitivity, voice and speed, °F/°C, home city, start when you log in |
| **Memory vault** | Your routines (own voice commands) and the facts Richard remembers about you |
| **Buddy** | Size, parkour inside apps, dancing, bedtime (Linux: what works on your desktop, and the GNOME/KDE helper) |
| **Updates** | Richard checks for new versions automatically and asks before updating. You can also press **Check for updates**. |

Your settings, memory and notes are kept in `%APPDATA%\Richard` (Linux: `~/.config/richard` and `~/.local/share/richard`) and survive updates.

## 🔒 Privacy

- **Nothing is sent until you say his name.** The wake word is detected entirely on your computer.
- **After that, what you say is sent** to the speech-to-text service you've set up (Groq, Cloudflare or Google), and the text goes to the AI service.
- **Using apps for you:** the names of the buttons and text in that one window go to your AI service, so it can choose what to press. Only if an app doesn't list its buttons does one screenshot of that window go to Google Gemini (you can turn that off).
- **Screenshots stay on your PC.** "What's on my screen?" sends one screenshot to Google Gemini. The buddy's "parkour inside apps" analyzes the screen locally and never sends or saves it.
- **The voice** uses Microsoft Edge's online text-to-speech by default. You can switch to the offline Windows voice in Settings.
- **No telemetry, no accounts, no ads.** Your keys stay in Windows Credential Manager or your Linux keyring.

## ❓ Troubleshooting

- **"Windows protected your PC":** click **More info**, then **Run anyway**. This happens because the app isn't code-signed.
- **He doesn't hear me:** check **Settings → General → Microphone**, and move the **Wake sensitivity** slider to the left.
- **He wakes up by accident:** move **Wake sensitivity** to the right. (He already double-checks for his name; to stop him quietly, press Ctrl+Alt+Backspace.)
- **"I can't reach any of my AI services":** check your internet connection, and your keys in **Settings → API keys**.
- **"My free AI services are all busy":** you've hit their free limits. Wait a minute, or add another free key.
- **Something else:** [report a bug](https://github.com/KappinChromie/Richard-computer-assistant/issues/new/choose). Your log is in `%APPDATA%\Richard\data\richard.log` (Linux: `~/.local/share/richard/richard.log`). It contains what you said to Richard, so read it through before sharing it.

## 🛠️ For developers

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for how Richard works inside and how it's built and released. Richard's license doesn't allow changed versions; for anything beyond personal use as provided, email kappinchromie@gmail.com.

## 📄 License

Richard is **free for personal and other non-commercial use**: download it from the [releases](https://github.com/KappinChromie/Richard-computer-assistant/releases) and use it as it comes, updates included. It's licensed under the [PolyForm Strict License 1.0.0](LICENSE), which doesn't allow commercial use, sharing copies, or making changed versions.

**Want to use Richard commercially** (in or for a business, or in something that makes money)? That needs a paid commercial license. Email **kappinchromie@gmail.com**.

See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for the open-source libraries Richard uses, which keep their own licenses.
Richard isn't affiliated with Microsoft, Google, Spotify, Groq, NVIDIA, Cloudflare, Tavily, OpenRouter or xKiro.
