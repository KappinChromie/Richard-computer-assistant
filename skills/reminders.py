"""Reminders and alarms that survive restarts. A background thread checks every 10 seconds."""
import threading
import time
import uuid
from datetime import datetime, timedelta
from typing import Annotated, Literal

from richard import storage
from richard.tools import chime, say, tool

_lock = threading.Lock()
Repeat = Literal["none", "daily", "weekdays", "weekends", "weekly"]


def _load() -> list[dict]:
    return storage.load("reminders", [])


def _parse(when: str) -> datetime:
    return datetime.fromisoformat(when.strip().replace(" ", "T")[:16])


def _spoken_time(dt: datetime) -> str:
    day = "today" if dt.date() == datetime.now().date() else (
        "tomorrow" if dt.date() == datetime.now().date() + timedelta(days=1) else dt.strftime("%A %B %d"))
    return f"{dt.strftime('%I:%M %p').lstrip('0')} {day}"


def _next(dt: datetime, repeat: str) -> datetime | None:
    if repeat == "none":
        return None
    step = timedelta(days=7 if repeat == "weekly" else 1)
    nxt = dt + step
    while (repeat == "weekdays" and nxt.weekday() >= 5) or (repeat == "weekends" and nxt.weekday() < 5):
        nxt += step
    return nxt


def _add(kind: str, text: str, when: str, repeat: str) -> str:
    dt = _parse(when)
    if dt < datetime.now() - timedelta(minutes=1):
        return f"{_spoken_time(dt)} is in the past - check the date and try again."
    with _lock:
        items = _load()
        items.append({"id": uuid.uuid4().hex[:6], "kind": kind, "text": text, "when": dt.isoformat(), "repeat": repeat})
        storage.save("reminders", items)
    rep = "" if repeat == "none" else f", repeating {repeat}"
    return f"{kind.title()} set for {_spoken_time(dt)}{rep}."


@tool
def set_reminder(text: Annotated[str, "What to remind the user about"],
                 when: Annotated[str, "Local date and time, format YYYY-MM-DDTHH:MM"],
                 repeat: Repeat = "none") -> str:
    """Remind the user about something at a specific time (kept even if Richard restarts)."""
    return _add("reminder", text, when, repeat)


@tool
def set_alarm(when: Annotated[str, "Local date and time, format YYYY-MM-DDTHH:MM"],
              label: str = "", repeat: Repeat = "none") -> str:
    """Set an alarm that rings (chimes and speaks) at a time. Can repeat daily/weekdays etc."""
    return _add("alarm", label, when, repeat)


@tool
def list_reminders() -> str:
    """List upcoming reminders and alarms."""
    items = sorted(_load(), key=lambda r: r["when"])
    if not items:
        return "No reminders or alarms set."
    return "\n".join(f"{r['kind']} at {_spoken_time(_parse(r['when']))}: {r['text'] or '(no label)'}"
                     f"{'' if r['repeat'] == 'none' else ' (' + r['repeat'] + ')'}" for r in items)


@tool
def cancel_reminder(match: Annotated[str, "Words from the reminder/alarm label, or 'all'"]) -> str:
    """Cancel reminders or alarms matching some words (or 'all')."""
    with _lock:
        items = _load()
        q = match.lower().strip()
        keep = [r for r in items if not (q == "all" or q in r["text"].lower() or q in r["kind"]
                                         or q in _spoken_time(_parse(r["when"])).lower())]
        storage.save("reminders", keep)
    n = len(items) - len(keep)
    return f"Cancelled {n} item{'s' if n != 1 else ''}." if n else f"Nothing matched {match}."


def _fire(r: dict, late: bool):
    dt = _parse(r["when"])
    if r["kind"] == "alarm":
        for _ in range(4):
            chime(); chime()
            if not say(f"Alarm{': ' + r['text'] if r['text'] else ''}. It's {dt.strftime('%I:%M %p').lstrip('0')}."):
                break                                   # user said "stop"
            time.sleep(1.5)
    else:
        chime()
        prefix = f"While I was off, you had a reminder at {_spoken_time(dt)}: " if late else "Reminder: "
        say(prefix + r["text"])


def _loop():
    time.sleep(5)                                       # let Richard finish starting
    while True:
        now = datetime.now()
        due = []
        with _lock:
            items = _load()
            keep = []
            for r in items:
                dt = _parse(r["when"])
                if dt <= now:
                    late = now - dt > timedelta(minutes=3)
                    if not (late and r["kind"] == "alarm"):     # stale alarms are skipped
                        due.append((r, late))
                    nxt = _next(dt, r["repeat"])
                    while nxt and nxt <= now:
                        nxt = _next(nxt, r["repeat"])
                    if nxt:
                        keep.append({**r, "when": nxt.isoformat()})
                else:
                    keep.append(r)
            if len(keep) != len(items) or due:
                storage.save("reminders", keep)
        for r, late in due:
            _fire(r, late)
        time.sleep(10)


threading.Thread(target=_loop, daemon=True, name="reminders").start()
