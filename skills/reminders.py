"""Reminders and alarms that survive restarts. A background thread checks every 10 seconds."""
import logging
import threading
import time
import uuid
from datetime import datetime, timedelta
from typing import Annotated, Literal

from richard import busy, stop_task, storage
from richard.tools import chime, say, tool

log = logging.getLogger("richard.reminders")

_lock = threading.Lock()
Repeat = Literal["none", "daily", "weekdays", "weekends", "weekly"]


def _load() -> list[dict]:
    return storage.load("reminders", [])


def _parse(when: str) -> datetime:
    return datetime.fromisoformat(when.strip().replace(" ", "T")[:16])


def _readable(r: dict) -> bool:
    try:
        return bool(_parse(r["when"]))
    except (KeyError, ValueError, TypeError):
        return False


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
    items = sorted((r for r in _load() if _readable(r)), key=lambda r: r["when"])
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
                                         or (_readable(r) and q in _spoken_time(_parse(r["when"])).lower()))]
        storage.save("reminders", keep)
    n = len(items) - len(keep)
    return f"Cancelled {n} item{'s' if n != 1 else ''}." if n else f"Nothing matched {match}."


RING_SECONDS = 300                 # an alarm keeps ringing this long unless you stop it
MAX_TRIES = 30                     # a reminder that can't be spoken is retried (every 10 s) this often


def _fire(r: dict, late: bool):
    dt = _parse(r["when"])
    if r["kind"] != "alarm":
        chime()
        prefix = f"While I was off, you had a reminder at {_spoken_time(dt)}: " if late else "Reminder: "
        say(prefix + r["text"])
        return
    was_busy = busy.is_set()
    if not was_busy:
        stop_task.clear()
    busy.set()                                          # keeps the "stop" listener on between rings
    try:
        end = time.monotonic() + RING_SECONDS
        while time.monotonic() < end:
            chime(); chime()
            if not say(f"Alarm{': ' + r['text'] if r['text'] else ''}. It's {datetime.now():%I:%M %p}.".replace(" 0", " ")):
                return                                  # user said "stop"
            for _ in range(8):
                if stop_task.is_set():
                    return
                time.sleep(0.5)
    finally:
        if not was_busy:
            busy.clear()


def _finish(r: dict, spoken: bool):
    """After announcing (or failing to): remove it, move it to its next time, or keep it to try again."""
    with _lock:
        items = _load()
        for i, x in enumerate(items):
            if x.get("id") != r["id"] or x["when"] != r["when"]:
                continue
            tries = x.get("tries", 0) + 1
            if not spoken and tries < MAX_TRIES:
                items[i] = {**x, "tries": tries}
            else:
                nxt, now = _next(_parse(x["when"]), x["repeat"]), datetime.now()
                while nxt and nxt <= now:
                    nxt = _next(nxt, x["repeat"])
                if nxt:
                    items[i] = {**{k: v for k, v in x.items() if k != "tries"}, "when": nxt.isoformat()}
                else:
                    items.pop(i)
            break
        storage.save("reminders", items)


def check_due():
    """Announce whatever is due. Nothing is removed until it has really been spoken."""
    now = datetime.now()
    for r in _load():
        try:
            dt = _parse(r["when"])
        except (KeyError, ValueError, TypeError):
            log.warning("ignoring a reminder with an unreadable time")
            continue
        if dt > now:
            continue
        late = now - dt > timedelta(minutes=3)
        spoken = True
        if not (late and r["kind"] == "alarm" and not r.get("tries")):      # stale alarms are skipped
            try:
                _fire(r, late)
            except Exception:  # noqa: BLE001
                log.exception("couldn't announce a reminder - trying again soon")
                spoken = False
        _finish(r, spoken)


def _loop():
    time.sleep(5)                                       # let Richard finish starting
    while True:
        try:
            check_due()
        except Exception:  # noqa: BLE001 - reminders must never stop working silently
            log.exception("reminder check failed")
        time.sleep(10)


threading.Thread(target=_loop, daemon=True, name="reminders").start()
