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
    items = all_routines()
    key = _norm(trigger)
    replaced = any(_norm(r["trigger"]) == key for r in items)
    items = [r for r in items if _norm(r["trigger"]) != key]
    routine = {"trigger": trigger, "actions": actions, "added": datetime.now().isoformat(timespec="minutes")}
    items.append(routine)
    storage.save(KEY, items)
    return replaced, routine


def delete(trigger: str) -> dict | None:
    items = all_routines()
    hit = find(trigger, cutoff=0.6)
    if hit is None:
        return None
    storage.save(KEY, [r for r in items if r["trigger"] != hit["trigger"]])
    return hit


def find(text: str, name: str = "richard", cutoff: float = 0.88) -> dict | None:
    """The routine whose trigger this is (exactly, or very nearly - speech recognition isn't perfect)."""
    said = _norm(text, name)
    if not said:
        return None
    best, score = None, 0.0
    for r in all_routines():
        trig = _norm(r["trigger"], name)
        s = 1.0 if said == trig else difflib.SequenceMatcher(None, said, trig).ratio()
        if s > score:
            best, score = r, s
    return best if score >= cutoff else None


def expand(text: str, name: str = "richard") -> str | None:
    """If text triggers a routine, the request to give the AI instead (else None)."""
    r = find(text, name)
    if r is None:
        return None
    return (f'The user said "{text.strip()}", which is their saved routine "{r["trigger"]}". '
            f"Do all of this now, using your tools: {r['actions']}\n"
            "Then confirm briefly in one sentence.")
