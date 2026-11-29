"""Typing for you, and the clipboard (read, summarize, translate, drafts)."""
import time
from typing import Annotated

from richard.paths import IS_WINDOWS
from richard.tools import tool

if IS_WINDOWS:
    from richard.winutil import get_clipboard, set_clipboard, type_unicode
    _CLIP = _TYPE = True
else:
    from richard import linux
    get_clipboard, set_clipboard, type_unicode = linux.clipboard_get, linux.clipboard_set, linux.type_text
    _CLIP, _TYPE = linux.clipboard_available(), linux.typing_tool() is not None

MAX_CLIP = 6000


@tool(when=_TYPE)
def type_text(text: Annotated[str, "Exact text to type, with punctuation the user would want"]) -> str:
    """Type text into whatever box or document currently has the cursor (dictation)."""
    time.sleep(0.3)
    type_unicode(text)
    return f"Typed {len(text)} characters."


@tool(when=_CLIP)
def read_clipboard() -> str:
    """Get the text the user has copied, to read out, summarize, translate or explain."""
    text = get_clipboard()
    if not text.strip():
        return "The clipboard has no text in it."
    if len(text) > MAX_CLIP:
        return text[:MAX_CLIP] + f"\n[...cut off, {len(text) - MAX_CLIP} more characters]"
    return text


@tool(when=_CLIP)
def copy_to_clipboard(text: Annotated[str, "Text to put on the clipboard, e.g. a drafted message"]) -> str:
    """Put text on the clipboard so the user can paste it (use for drafts of messages or emails)."""
    set_clipboard(text)
    return "Copied to the clipboard - the user can paste it with Ctrl+V."
