"""Long-term memory: facts about you, lists and notes. Stored in data/."""
import difflib
from datetime import datetime
from typing import Annotated, Literal

from richard import storage
from richard.storage import DATA
from richard.tools import context, tool

NOTES = DATA / "notes.md"


# ------------------------------------------------------------------ facts
@context
def _facts_for_prompt() -> str:
    facts = storage.load("facts", [])
    if not facts:
        return ""
    learned = [f for f in facts if f.get("kind") in ("clarification", "correction", "spelling", "preference")]
    plain = [f for f in facts if f not in learned]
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
    facts = storage.load("facts", [])
    facts.append({"fact": fact.strip(), "added": datetime.now().isoformat(timespec="minutes")})
    storage.save("facts", facts)
    return "Got it, I'll remember that."


@tool
def forget(about: Annotated[str, "What to forget, e.g. 'my coffee order'"]) -> str:
    """Forget a remembered fact."""
    facts = storage.load("facts", [])
    if not facts:
        return "I don't have anything remembered."
    texts = [f["fact"].lower() for f in facts]
    q = about.lower()
    hits = [i for i, t in enumerate(texts) if any(w in t for w in q.split() if len(w) > 3)]
    if not hits:
        hits = [texts.index(m) for m in difflib.get_close_matches(q, texts, n=1, cutoff=0.3)]
    if not hits:
        return f"I don't remember anything about {about}."
    gone = [facts[i]["fact"] for i in hits]
    storage.save("facts", [f for i, f in enumerate(facts) if i not in hits])
    return "Forgot: " + "; ".join(gone)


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
    storage.save("lists", lists)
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
