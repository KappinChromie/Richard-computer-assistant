"""Windows shortcuts (Desktop, Start Menu, Startup) that share Richard's taskbar identity.

The AppUserModelID ties the running window to the shortcut, so the taskbar groups
them and "Pin to taskbar" relaunches Richard properly.
"""
import ctypes
import os
from ctypes import POINTER, Structure, c_ushort, c_void_p, c_wchar_p
from ctypes import wintypes as wt
from pathlib import Path

from . import paths
from .icon import ensure_ico

APP_ID = "Richard.VoiceAssistant"


def set_process_app_id():
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except OSError:
        pass


def _folder(name: str) -> Path:
    if name == "desktop":
        from .winutil import known_folder
        return known_folder("desktop") or Path.home() / "Desktop"
    base = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    return base / "Startup" if name == "startup" else base


def _make(lnk: Path, args: str, description: str):
    import comtypes
    import comtypes.client
    from comtypes import COMMETHOD, GUID, HRESULT, IUnknown
    from comtypes.persist import IPersistFile
    from comtypes.shelllink import IShellLinkW, ShellLink

    class PROPERTYKEY(Structure):
        _fields_ = [("fmtid", GUID), ("pid", wt.DWORD)]

    class PROPVARIANT(Structure):
        _fields_ = [("vt", c_ushort), ("r1", c_ushort), ("r2", c_ushort), ("r3", c_ushort),
                    ("pwszVal", c_wchar_p), ("pad", c_void_p)]

    class IPropertyStore(IUnknown):
        _iid_ = GUID("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(wt.DWORD), "c")),
            COMMETHOD([], HRESULT, "GetAt", (["in"], wt.DWORD, "i"), (["out"], POINTER(PROPERTYKEY), "k")),
            COMMETHOD([], HRESULT, "GetValue", (["in"], POINTER(PROPERTYKEY), "k"), (["out"], POINTER(PROPVARIANT), "v")),
            COMMETHOD([], HRESULT, "SetValue", (["in"], POINTER(PROPERTYKEY), "k"), (["in"], POINTER(PROPVARIANT), "v")),
            COMMETHOD([], HRESULT, "Commit"),
        ]

    comtypes.CoInitialize()
    link = comtypes.client.CreateObject(ShellLink, interface=IShellLinkW)
    from .platform_util import launch_command
    cmd = launch_command()
    link.SetPath(cmd[0])
    link.SetArguments(" ".join(f'"{a}"' for a in cmd[1:]) + (" " + args if args else ""))
    link.SetWorkingDirectory(str(paths.RESOURCES))
    link.SetDescription(description)
    link.SetIconLocation(ensure_ico(), 0)
    store = link.QueryInterface(IPropertyStore)
    key = PROPERTYKEY(GUID("{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"), 5)     # System.AppUserModel.ID
    store.SetValue(ctypes.byref(key), ctypes.byref(PROPVARIANT(vt=31, pwszVal=APP_ID)))  # VT_LPWSTR
    store.Commit()
    link.QueryInterface(IPersistFile).Save(str(lnk), True)


def install(which: list[str]) -> list[str]:
    made = []
    for name in which:
        lnk = _folder(name) / "Richard.lnk"
        lnk.parent.mkdir(parents=True, exist_ok=True)
        _make(lnk, "--minimized" if name == "startup" else "", "Richard voice assistant")
        made.append(str(lnk))
    return made


def startup_enabled() -> bool:
    return (_folder("startup") / "Richard.lnk").exists()


def remove(which: list[str]) -> list[str]:
    gone = []
    for name in which:
        lnk = _folder(name) / "Richard.lnk"
        if lnk.exists():
            lnk.unlink()
            gone.append(str(lnk))
    return gone
