"""Richard learns how you talk: clarifications and corrections, kept in your Memory vault.

"When I say my playlist I mean Late Night Drive on Spotify", "Kaylee is spelled K-A-Y-L-E-E",
"no, I said Discord, not Disney" ... Saved with the facts he remembers (data/facts.json) and
sent with every request, so he gets it right next time. Always available (see router.CORE).
"""
from datetime import datetime
from typing import Annotated, Literal

from richard import storage
from richard.tools import tool


@tool
def learn_about_user(note: Annotated[str, "What to remember, as a clear rule, e.g. \"When the user says 'my "
                                          "playlist' they mean the Spotify playlist 'Late Night Drive'\""],
                     kind: Literal["clarification", "correction", "preference", "spelling"] = "clarification") -> str:
    """Save something you learned about how the user talks or what they mean, so you get it right next time:
    clarifications ('when I say X I mean Y'), corrections ('that's not right, it's X'), spellings, preferences.
    Call this whenever the user corrects you or explains what they meant - and still do what they asked."""
    note = note.strip()
    if not note:
        return "Nothing to save."
    new = {"fact": note, "kind": kind, "added": datetime.now().isoformat(timespec="minutes")}
    storage.update("facts", [], lambda facts: [f for f in facts                      # no duplicates
                                               if f.get("fact", "").lower() != note.lower()] + [new])
    return "Saved to your memory vault, I'll get it right from now on."
