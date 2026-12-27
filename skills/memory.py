"""Long-term memory: facts about you, lists and notes. Stored in data/."""
import re
from datetime import datetime
from typing import Annotated, Literal

from richard import storage
from richard.storage import DATA
from richard.tools import context, tool

NOTES = DATA / "notes.md"


# ------------------------------------------------------------------ facts
MAX_SENT = 20          # of each kind


@context
def _facts_for_prompt() -> str:
    facts = storage.load("facts", [])
    if not facts:
        return ""
    learned = [f for f in facts if f.get("kind") in ("clarification", "correction", "spelling", "preference")]
    plain = [f for f in facts if f not in learned]
    # sent with every request, so only the newest, and long ones shortened (all stay in the vault)
    learned, plain = ([{"fact": f["fact"][:200]} for f in group[-MAX_SENT:]] for group in (learned, plain))
    out = []
    if learned:
        out.append("What the user means and how they like things (always follow these):\n"
                   + "\n".join(f"- {f['fact']}" for f in learned))
    if plain:
        out.append("Things you remember about the user:\n" + "\n".join(f"- {f['fact']}" for f in plain))
    return "\n".join(out)


@tool
def remember(fact: Annotated[str, "The fact, as a short sentence, e.g. 'The user's home city is Dallas'"]) -> str:
    """Remember a fact about the user permanently (preferences, names, home city...). Never secrets.
    Not for 'when I say X, do Y' - that's a routine (save_routine)."""
    new = {"fact": fact.strip(), "added": datetime.now().isoformat(timespec="minutes")}
    storage.update("facts", [], lambda facts: facts + [new])
    return "Got it, I'll remember that."


@tool
def forget(about: Annotated[str, "What to forget, e.g. 'my coffee order'"]) -> str:
    """Forget a remembered fact."""
    facts = storage.load("facts", [])
    if not facts:
        return "I don't have anything remembered."
    q = _key_words(about)
    scores = [len(q & _key_words(f["fact"])) for f in facts]
    best = max(scores, default=0)
    if not best:
        return f"I don't remember anything about {about}."
    hits = [f for f, s in zip(facts, scores) if s == best]
    if len(hits) > 1:                                    # never guess which memory to throw away
        return "Several things match - ask which one to forget: " + "; ".join(f["fact"] for f in hits[:5])
    storage.update("facts", [], lambda items: [f for f in items if f != hits[0]])
    return "Forgot: " + hits[0]["fact"]


_COMMON = set("the a an and or of to in on is are was were be my me i you your user user's users they their them that "
              "this it what when who how said say says saying mean means meant about called something thing things "
              "never not with for from remember forget fact note like want wants".split())


def _key_words(text: str) -> set[str]:
    """The words that say what a fact is about ("starting" and "start" count as the same)."""
    words = re.findall(r"[a-z0-9']+", text.lower())
    return {re.sub(r"(ing|ed|es|s|'s)$", "", w) if len(w) > 4 else w for w in words if w not in _COMMON}


# ------------------------------------------------------------------ lists
@tool
def manage_list(action: Literal["add", "remove", "read", "clear", "all_lists"],
                list_name: Annotated[str, "e.g. 'shopping', 'todo'"] = "",
                items: Annotated[list[str], "Items to add or remove"] = None) -> str:
    """Shopping lists, to-do lists and any other named lists."""
    lists: dict[str, list[str]] = storage.load("lists", {})
    name = list_name.lower().strip().removesuffix(" list") or "todo"
    if action == "all_lists":
        return ", ".join(f"{k} ({len(v)})" for k, v in lists.items()) or "No lists yet."
    cur = lists.get(name, [])
    if action == "add":
        seen, new = {c.lower() for c in cur}, []
        for i in items or []:
            if i.strip() and i.strip().lower() not in seen:
                seen.add(i.strip().lower())
                new.append(i.strip())
        lists[name] = cur + new
        msg = f"Added {', '.join(new) or 'nothing new'} to the {name} list."
    elif action == "remove":
        low = [i.lower() for i in items or []]
        keep = [c for c in cur if not any(x in c.lower() for x in low)]
        lists[name] = keep
        msg = f"Removed {len(cur) - len(keep)} item(s) from the {name} list."
    elif action == "clear":
        lists.pop(name, None)
        msg = f"Cleared the {name} list."
    else:
        return f"{name} list: " + (", ".join(cur) if cur else "empty")
    storage.update("lists", {}, lambda all_: {**{k: v for k, v in all_.items() if k != name},
                                              **({name: lists[name]} if name in lists else {})})
    return msg


# ------------------------------------------------------------------ notes
@tool
def take_note(text: Annotated[str, "The note"]) -> str:
    """Write down a quick note (saved in Richard's notes file)."""
    with open(NOTES, "a", encoding="utf-8") as f:
        f.write(f"- **{datetime.now():%Y-%m-%d %H:%M}** {text.strip()}\n")
    return "Noted."


@tool
def read_notes(search: Annotated[str, "Optional word to search for"] = "", count: int = 5) -> str:
    """Read back recent notes, or notes containing a word."""
    if not NOTES.exists():
        return "No notes yet."
    lines = [l for l in NOTES.read_text(encoding="utf-8").splitlines() if l.strip()]
    if search:
        lines = [l for l in lines if search.lower() in l.lower()]
    return "\n".join(l.replace("**", "") for l in lines[-count:]) or f"No notes mention {search}."
