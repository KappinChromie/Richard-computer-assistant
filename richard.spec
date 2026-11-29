# PyInstaller recipe for Richard (Windows and Linux).  Build:  pyinstaller richard.spec --noconfirm
# Output: dist/Richard/ (Richard.exe or Richard). Windows: packed by installer/richard.iss.
# Linux: packed into an AppImage by packaging/build_appimage.sh.
import glob
import os
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

WIN = sys.platform == "win32"
# every richard module, listed explicitly (skills import some that nothing else imports, e.g. richard.gemini)
hidden = ["richard." + os.path.splitext(os.path.basename(p))[0] for p in glob.glob("richard/*.py")
          if not p.endswith("__init__.py")]
if not WIN:                                   # Windows-only modules would fail to import on Linux
    hidden = [h for h in hidden if h.split(".")[1] not in ("winutil", "world_win", "shortcuts")]
else:
    hidden = [h for h in hidden if h.split(".")[1] not in ("linux", "desktop_linux")]
hidden += (collect_submodules("edge_tts") + collect_submodules("keyring") + collect_submodules("pystray")
           + collect_submodules("vosk"))
# Skills are loaded from .py files at runtime, so anything they import must be bundled explicitly.
hidden += ["xml.etree.ElementTree", "ast", "difflib", "html", "uuid", "string", "operator", "math",
           "concurrent.futures", "urllib.parse", "webbrowser", "asyncio", "tomli_w", "PIL.ImageGrab",
           "PIL.ImageTk", "PIL._tkinter_finder", "PIL.ImageDraw", "PIL.ImageOps", "psutil", "sounddevice",
           "requests"]
if WIN:
    hidden += collect_submodules("pycaw") + collect_submodules("comtypes") + ["winreg", "winsound"]
else:
    hidden += ["miniaudio", "configparser", "fcntl", "shlex", "select"] + collect_submodules("secretstorage") \
        + collect_submodules("jeepney") + collect_submodules("Xlib")

datas = [("config.toml", "."), ("skills", "skills"), ("assets", "assets"),
         ("models/vosk-model-small-en-us-0.15", "models/vosk-model-small-en-us-0.15")]
datas += collect_data_files("vosk") + collect_data_files("_sounddevice_data")
binaries = collect_dynamic_libs("vosk")
if not WIN:                                    # bundle PortAudio so microphones work on any distro
    for pattern in ("/usr/lib/x86_64-linux-gnu/libportaudio.so.2*", "/usr/lib/libportaudio.so.2*"):
        binaries += [(p, ".") for p in glob.glob(pattern)]

a = Analysis(["run.py"], pathex=["."], binaries=binaries, datas=datas, hiddenimports=hidden,
             excludes=["tkinter.test", "unittest", "pydoc_data", "test"], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Richard", console=False,
          icon="assets/richard.ico" if WIN else None, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="Richard", upx=False)
