"""Timers. Richard speaks up when one finishes. (Timers are forgotten if Richard restarts.)"""
import itertools
import re
import threading
import time
from typing import Annotated

from richard.tools import say, tool

_timers: dict[int, tuple[str, float, threading.Timer]] = {}
_ids = itertools.count(1)


def _spoken(seconds: int) -> str:
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    parts = [f"{v} {u}{'s' if v != 1 else ''}" for v, u in ((h, "hour"), (m, "minute"), (s, "second")) if v]
    return " and ".join(parts) or "0 seconds"


@tool
def set_timer(seconds: Annotated[int, "Timer length in total seconds"],
              label: Annotated[str, "Optional name, e.g. 'pizza'"] = "") -> str:
    """Start a countdown timer. Richard announces out loud when it's done."""
    tid = next(_ids)
    label = re.sub(r"(\s*\btimer\b)+\s*$", "", label.strip(), flags=re.I)      # "10 minute timer" -> "10 minute"
    name = f"{label} timer" if label else "timer"

    def done():
        _timers.pop(tid, None)
        say(f"Your {name} is done.")

    t = threading.Timer(seconds, done)
    t.daemon = True
    _timers[tid] = (name, time.monotonic() + seconds, t)
    t.start()
    return f"Started the {name} for {_spoken(seconds)}."


@tool
def list_timers() -> str:
    """List running timers and how long is left on each."""
    if not _timers:
        return "No timers running."
    now = time.monotonic()
    return "; ".join(f"{n}: {_spoken(max(0, int(end - now)))} left" for n, end, _ in list(_timers.values()))


@tool
def cancel_timer(label: Annotated[str, "Label of the timer to cancel; empty cancels all"] = "") -> str:
    """Cancel a running timer by label, or all timers."""
    hits = [k for k, (n, _, _) in list(_timers.items()) if not label or label.lower() in n.lower()]
    for k in hits:
        if t := _timers.pop(k, None):                    # it may finish at this very moment
            t[2].cancel()
    return f"Cancelled {len(hits)} timer{'s' if len(hits) != 1 else ''}."
