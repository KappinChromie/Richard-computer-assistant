"""Routines: your own voice commands (the logic is in richard/routines.py)."""
from typing import Annotated

from richard import routines
from richard.tools import context, tool


@context
def _routines_for_prompt() -> str:
    items = routines.all_routines()
    if not items:
        return ""
    lines = "\n".join(f'- "{r["trigger"]}" -> {r["actions"]}' for r in items[:40])
    return ("The user's routines (if they say one of these phrases, do its actions with your tools; "
            "never for a different or opposite phrase):\n" + lines)


@tool
def save_routine(trigger: Annotated[str, "The exact phrase the user will say, e.g. 'wake up' (without 'Richard')"],
                 actions: Annotated[str, "What to do, in plain words, with every detail, e.g. "
                                         "'open Discord, then open Spotify'"]) -> str:
    """Save a custom voice command (a routine): when the user says TRIGGER, do ACTIONS. Use for
    'remember when I say X to do Y', 'when I say X, do Y', 'make a shortcut/command called X that...'."""
    if not trigger.strip() or not actions.strip():
        return "I need both the phrase and what to do."
    replaced, r = routines.save(trigger, actions)
    return (f'{"Updated" if replaced else "Saved"} your routine. When you say "{r["trigger"]}", I\'ll '
            f'{r["actions"]}.')


@tool
def list_routines() -> str:
    """List the user's saved routines (custom voice commands)."""
    items = routines.all_routines()
    if not items:
        return "You don't have any routines yet."
    return "Your routines: " + "; ".join(f'"{r["trigger"]}": {r["actions"]}' for r in items)


@tool
def delete_routine(trigger: Annotated[str, "The routine's phrase, e.g. 'wake up'"]) -> str:
    """Delete one of the user's routines (custom voice commands)."""
    r = routines.delete(trigger)
    if r:
        return f'Deleted your "{r["trigger"]}" routine.'
    have = ", ".join(f'"{x["trigger"]}"' for x in routines.all_routines())
    return f'I don\'t have a routine called "{trigger}".' + (f" You have: {have}. Ask which one they mean." if have else "")
