"""Use apps for the user: read the window, press the right buttons, type, chain steps.

The work happens in richard/appcontrol.py (Windows for now)."""
from typing import Annotated

from richard.paths import IS_WINDOWS
from richard.tools import tool


@tool(when=IS_WINDOWS)
def control_app(task: Annotated[str, "The user's whole request, in full, including every step, the exact "
                                     "message/text to write and who it's for"]) -> str:
    """Operate apps on the screen for the user, by reading the window and clicking/typing like a person.
    Use for multi-step requests inside apps: 'open Discord and send hi to Sam', 'open a Google Doc and write
    a packing list', 'turn on shuffle in Spotify', 'in Chrome click Sign in', 'reply to the last email'.
    Not for things another skill does directly (opening an app or website, volume, Spotify playback,
    timers). It asks the user out loud before sending, posting or deleting anything."""
    from richard import appcontrol
    return appcontrol.run(task)
