"""Routines: your own voice commands. "Remember when I say 'wake up' to open Discord and Spotify."

A routine is a trigger phrase plus what to do, in plain words. When something you say matches a
trigger, Richard's AI gets the routine's instructions instead and carries them out with its normal
skills - so a routine can do anything Richard can (open apps, play music, set timers, use apps...).
Stored in your data folder (routines.json), shown in Settings > Memory vault.
"""
from __future__ import annotations

import difflib
import re
from datetime import datetime

from . import storage

KEY = "routines"
FILLER = r"^(?:hey |ok |okay )?(?:{name}[, ]+)?(?:please |can you |could you |would you )?|(?: please| now)?[.!?]*$"


def _norm(text: str, name: str = "richard") -> str:
    t = re.sub(r"[^a-z0-9' ]+", " ", text.lower())
    t = " ".join(t.split())
    for _ in range(2):                                  # "richard, please wake up now" -> "wake up"
        t = re.sub(FILLER.format(name=re.escape(name.lower())), "", t).strip()
    return t


def all_routines() -> list[dict]:
    return storage.load(KEY, [])


def save(trigger: str, actions: str) -> tuple[bool, dict]:
    """Add or replace a routine. Returns (replaced_an_old_one, routine)."""
    trigger, actions = " ".join(trigger.strip().strip("\"'").split()), actions.strip()
    key = _norm(trigger)
    routine = {"trigger": trigger, "actions": actions, "added": datetime.now().isoformat(timespec="minutes")}
    replaced = any(_norm(r["trigger"]) == key for r in all_routines())
    storage.update(KEY, [], lambda items: [r for r in items if _norm(r["trigger"]) != key] + [routine])
    return replaced, routine


def delete(trigger: str) -> dict | None:
    """Delete the routine with this phrase. Only a real match: never a "closest" one."""
    hit = find(re.sub(r"\b(my|the|routine|shortcut|command)\b", " ", trigger, flags=re.I)) or find(trigger)
    if hit is None:
        return None
    storage.update(KEY, [], lambda items: [r for r in items if r["trigger"] != hit["trigger"]])
    return hit


def _same_word(a: str, b: str) -> bool:
    """The same word, give or take a speech-recognition slip. Never opposites or numbers:
    "on"/"off", "1"/"2", "lock"/"unlock", "connect"/"disconnect" are different words."""
    if a == b:
        return True
    if len(a) < 4 or len(b) < 4 or any(c.isdigit() for c in a + b):
        return False
    long, short = (a, b) if len(a) > len(b) else (b, a)
    if long.endswith(short) and long[: len(long) - len(short)] in ("un", "dis", "de", "re", "in", "im", "non"):
        return False
    return difflib.SequenceMatcher(None, a, b).ratio() > 0.85


def _same_phrase(said: str, trig: str) -> bool:
    if said.replace(" ", "") == trig.replace(" ", ""):                   # "wakeup" = "wake up"
        return True
    a, b = said.split(), trig.split()
    return len(a) == len(b) and all(_same_word(x, y) for x, y in zip(a, b))


def find(text: str, name: str = "richard") -> dict | None:
    """The routine whose trigger this is (exactly, or very nearly - speech recognition isn't perfect)."""
    said = _norm(text, name)
    if not said:
        return None
    items = [(_norm(r["trigger"], name), r) for r in all_routines()]
    return next((r for t, r in items if t == said), None) or \
        next((r for t, r in items if _same_phrase(said, t)), None)


def expand(text: str, name: str = "richard") -> str | None:
    """If text triggers a routine, the request to give the AI instead (else None)."""
    r = find(text, name)
    if r is None:
        return None
    return (f'The user said "{text.strip()}", which is their saved routine "{r["trigger"]}". '
            f"Do all of this now, using your tools: {r['actions']}\n"
            "Then confirm briefly in one sentence.")
