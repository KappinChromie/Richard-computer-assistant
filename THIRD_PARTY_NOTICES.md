# Third-party notices

Richard itself is free for non-commercial use under the PolyForm Strict License 1.0.0 (see [LICENSE](LICENSE)). It's built on these open-source projects, which keep their own licenses: Richard's license doesn't change or limit your rights under them. Thank you to all of them.

## Bundled in the Windows app

| Project | License | Used for |
|---|---|---|
| [Python](https://www.python.org/) and Tcl/Tk | PSF / BSD-style | The language and window toolkit |
| [Vosk](https://github.com/alphacep/vosk-api) | Apache-2.0 | Offline wake-word and speech recognition |
| [vosk-model-small-en-us-0.15](https://alphacephei.com/vosk/models) | Apache-2.0 | English speech model |
| [edge-tts](https://github.com/rany2/edge-tts) | LGPL-3.0 (one file MIT) | Natural online voice |
| [sounddevice](https://github.com/spatialaudio/python-sounddevice) + [PortAudio](http://www.portaudio.com/) | MIT | Microphone input |
| [requests](https://github.com/psf/requests) | Apache-2.0 | Talking to online services |
| [Pillow](https://github.com/python-pillow/Pillow) | MIT-CMU | Pixel art, icons, screenshots |
| [pystray](https://github.com/moses-palmer/pystray) | LGPL-3.0 | Tray icon |
| [psutil](https://github.com/giampaolo/psutil) | BSD-3-Clause | System status |
| [keyring](https://github.com/jaraco/keyring) | MIT | Storing API keys securely |
| [tomli-w](https://github.com/hukkin/tomli-w) | MIT | Saving settings |
| [comtypes](https://github.com/enthought/comtypes) | MIT | Windows integration |
| [pycaw](https://github.com/AndreMiras/pycaw) | MIT | Windows volume control |
| [python-xlib](https://github.com/python-xlib/python-xlib) | LGPL-2.1 | Linux desktop buddy (windows, monitors, mouse) |
| [miniaudio](https://github.com/irmen/pyminiaudio) | MIT | Linux voice playback |
| [jeepney](https://gitlab.com/takluyver/jeepney), [SecretStorage](https://github.com/mitya57/secretstorage) | MIT / BSD-3-Clause | Linux keyring and desktop helpers (D-Bus) |
| aiohttp, aiosignal, frozenlist, multidict, yarl, propcache | Apache-2.0 | Used by edge-tts |
| urllib3, charset-normalizer, six, srt, tabulate, attrs, cffi, jaraco.*, more-itertools | MIT / MIT-0 | Dependencies |
| idna, websockets, pycparser, pywin32-ctypes | BSD-3-Clause | Dependencies |
| certifi, tqdm | MPL-2.0 (tqdm: MPL-2.0 and MIT) | Dependencies |
| aiohappyeyeballs | PSF-2.0 | Dependency |

**LGPL components (edge-tts, pystray, python-xlib):** these are used unmodified. Their source is available at the links above, and you can replace them by building Richard from source (see [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)).

## Used to build the app (not part of Richard's license)

- [PyInstaller](https://pyinstaller.org/): GPL-2.0 with a bootloader exception that allows distributing the apps it builds under any license.
- [Inno Setup](https://jrsoftware.org/isinfo.php): builds the Windows installer.

## Online services

Richard can connect to services you choose by entering your own keys: Groq, NVIDIA, Google Gemini, Tavily, Cloudflare Workers AI, OpenRouter, xKiro and Spotify. It also uses Microsoft Edge's online text-to-speech by default (you can switch to the offline voice in Settings). Your use of these services is covered by their own terms. Richard isn't affiliated with any of them, and the online voice isn't for commercial use.
