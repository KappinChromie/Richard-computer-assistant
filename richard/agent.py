"""The brain: keeps short conversation memory and runs the tool-calling loop."""
import difflib
import json
import logging
import re
import time
from datetime import datetime

from . import router, storage, tools
from .llm import LLM, AllProvidersFailed

log = logging.getLogger("richard.agent")

SYSTEM = """You are {name}, a helpful voice assistant running on the user's {os} PC.
Everything you say is read aloud by a text-to-speech voice, so:
- Keep replies short: usually one or two sentences.
- Plain spoken English only. No markdown, lists, emoji, code or URLs.
- When an action is done, confirm it briefly ("Done, Spotify is open.").
Use your tools whenever they help. For facts that may have changed (news, sports, prices,
release dates, anything recent) use web_answer instead of guessing. Never pretend you did
something a tool didn't do. If no tool can do what's asked, say so honestly and briefly.
If a tool says it needs the user's confirmation, ask them and only call it again with
confirmed=true after they clearly say yes.
Never use remember to store passwords, PINs, card numbers or other secrets.
When the user corrects you or explains what they meant ("you misunderstood", "that's not right, it's X",
"when I say X I mean Y", how something is spelled), do what they meant AND save it with learn_about_user,
so you get it right next time.
Your desktop character is you: "follow me", "parkour", "chill out", "equip ...", tricks and games
are about it. Its games never stop you from doing anything else the user asks.
If the user says to do something "in the background" (or minimized, quietly, without showing it,
"don't open it on my screen"), pass background=true to every tool you call that opens something.
The current local date and time is {now}."""


# tools whose arguments or results are the user's own text (clipboard, dictation, notes)
PRIVATE = {"read_clipboard", "copy_to_clipboard", "type_text", "take_note", "read_notes", "control_app"}

CORRECTION = re.compile(
    r"^(?!\s*(how|what|who|where|why|which|is|are|do|does|did|can|could|tell|ask|text|message)\b)"     # not a question or errand
    r".*(\b(you misunderstood|you misheard|you got it wrong|you heard (me )?wrong|that'?s not (right|correct|what i "
    r"(said|meant|asked))|that'?s (wrong|incorrect)|not what i (meant|said|asked)|wrong (one|song|playlist|app|"
    r"person|thing|game)|when i say|(it'?s|is) spelled|you keep getting)\b|^\W*((no|nope|nah)\W+)?i (said|meant)\b)",
    re.I | re.S)


# Added to what was heard (not stored): the microphone also catches the user talking to other people.
HEARD_NOTE = """

[Heard through an open microphone. First decide who it was said to. If it's a remark to another person, part of
someone else's conversation, or a fragment that isn't a request, use no tools, save nothing and reply only: [ignore]
Not for you, for example: "dude, just restart the router", "he was stuck there all day", "no, the other one",
"wait what did he say", "it's really loud in here". Don't ask what they mean.
For you: questions, commands (even short or misheard ones), greetings, small talk with you, and answers or
corrections to what you just said.]"""


def _more_skills_schema(missing: dict[str, str]) -> dict:
    return {"type": "function", "function": {
        "name": "use_more_skills",
        "description": "Only if none of your current tools can do what the user asked: load another group "
                       "of skills. Groups: " + "; ".join(f"{g} = {d}" for g, d in missing.items()),
        "parameters": {"type": "object", "properties": {"group": {"type": "string", "enum": list(missing)}},
                       "required": ["group"]}}}


def _norm(args: str) -> str:
    """Tool arguments in a stable form, so {"a":1, "b":2} and {"b": 2, "a": 1} compare equal."""
    try:
        return json.dumps(json.loads(args or "{}"), sort_keys=True)
    except ValueError:
        return args or ""


def _dedupe(text: str) -> str:
    """Some models occasionally say the same sentence twice; drop near-repeats."""
    sentences = re.split(r"(?<=[.!?])\s*(?=[A-Z])", text.strip())
    kept: list[str] = []
    for s in sentences:
        norm = s.lower().strip(" .!?")
        if any(difflib.SequenceMatcher(None, norm, k.lower().strip(" .!?")).ratio() > 0.8 for k in kept):
            continue
        kept.append(s.strip())
    return " ".join(kept)


class Agent:
    def __init__(self, cfg, llm: LLM, name: str = "Richard"):
        self.llm = llm
        self.name = name
        self.by_voice = True                    # typed requests are always meant for him
        self.max_rounds = cfg.get("max_tool_rounds", 5)
        self.idle_reset = cfg.get("history_minutes", 5) * 60
        self.keep = cfg.get("remember_exchanges", 8)
        # Short-term memory survives restarts: last few things you said and he said.
        self.history: list[dict] = storage.load("conversation", [])
        self.last = 0.0

    def _compact(self):
        """Drop tool chatter, keep the last N user/assistant text exchanges."""
        plain = [{"role": m["role"], "content": m["content"]} for m in self.history
                 if m["role"] in ("user", "assistant") and m.get("content") and not m.get("tool_calls")]
        users = [i for i, m in enumerate(plain) if m["role"] == "user"]
        self.history = plain[users[-self.keep]:] if len(users) > self.keep else plain

    def _save(self):
        backup = self.history
        self._compact()
        storage.save("conversation", self.history)
        self.history = backup

    def _system(self) -> str:
        now = datetime.now()
        from .paths import IS_WINDOWS
        text = SYSTEM.format(name=self.name, os="Windows" if IS_WINDOWS else "Linux", now=f"{now:%A %d %B %Y, %I:%M %p} (ISO {now:%Y-%m-%dT%H:%M})")
        extra = tools.context_text()
        return f"{text}\n\n{extra}" if extra else text

    def ask(self, text: str) -> str:
        if time.monotonic() - self.last > self.idle_reset:
            self._compact()                 # new conversation, but remember recent exchanges
        self.last = time.monotonic()
        from . import routines
        routine = routines.expand(text, self.name)        # one of the user's own voice commands?
        if routine:
            log.info("routine triggered by %r", text)
            text = routine
        elif CORRECTION.search(text):                       # "you misunderstood me", "no, I meant..."
            text += ("\n\n(The user is correcting you or clarifying what they mean: do what they meant, and "
                     "save the clarification with learn_about_user so you get it right next time.)")
        prev_user = next((m["content"] for m in reversed(self.history) if m["role"] == "user"), "")
        self._trim()
        start = len(self.history)
        self.history.append({"role": "user", "content": text})

        # Only send the skills this request needs (fewer tokens = faster replies).
        known = tools.all_groups()
        recent = [tc.get("function", {}).get("name", "") for m in self.history[-14:]
                  for tc in (m.get("tool_calls") or [])]
        groups = router.pick(f"{text} {prev_user}", recent, known, tools.group_of)
        log.debug("skill groups: %s", sorted(groups))

        prev_call = None                    # (tool, args, result) of the previous tool call in this request
        for _ in range(self.max_rounds + 1):
            missing = router.describe_missing(groups, known)
            schemas = tools.schemas(groups) + ([_more_skills_schema(missing)] if missing else [])
            try:
                history = list(self.history)
                if self.by_voice and not routine:
                    history[start] = {**history[start], "content": history[start]["content"] + HEARD_NOTE}
                msg = self.llm.chat([{"role": "system", "content": self._system()}] + history, schemas)
            except AllProvidersFailed as e:
                log.error("LLM failed: %s", e)
                del self.history[start:]                    # half a conversation confuses the next request
                if "no AI keys" in str(e):
                    return "I need an AI key before I can answer. Open Settings and add one under API keys."
                if "busy" in str(e) or "429" in str(e):
                    return "My free AI services are all busy. Try again in about a minute."
                return "Sorry, I can't reach any of my AI services right now. Check your internet connection."

            calls = msg.get("tool_calls") or []
            clean = {"role": "assistant", "content": msg.get("content") or ""}
            if calls:
                clean["tool_calls"] = calls
            if not calls and re.match(r"\W*ignore\W", clean["content"] + " ", re.I) and "[" in clean["content"]:
                log.info("that wasn't meant for me - staying quiet")
                del self.history[start:]                         # overheard talk isn't kept
                return ""
            if not calls:
                clean["content"] = _dedupe(clean["content"]) or "Done."
                self.history.append(clean)
                self._save()
                return clean["content"]
            self.history.append(clean)

            for call in calls:
                fn = call.get("function", {})
                name, args = fn.get("name", ""), fn.get("arguments") or "{}"
                if name == "use_more_skills":                    # the router missed a group: load it
                    try:
                        g = json.loads(args).get("group", "")
                    except ValueError:
                        g = ""
                    if g in known:
                        groups.add(g)
                        result = f"Loaded the {g} skills ({', '.join(tools.names({g}))}). Use them now."
                    else:
                        result = f"No skill group called {g}."
                    log.info("loaded extra skill group: %s", g)
                elif prev_call and prev_call[:2] == (name, _norm(args)):   # the AI repeated itself: don't pause/skip/type twice
                    result = (f"Already done just now (result: {prev_call[2]}). Don't call it again; just answer.")
                else:
                    result = tools.call(name, args)
                    prev_call = (name, _norm(args), result[:200])
                if name in PRIVATE:                          # people paste this log into bug reports
                    log.info("tool %s (contents not logged: private)", name)
                else:
                    log.info("tool %s(%s) -> %s", name, args, result[:200])
                self.history.append({"role": "tool", "tool_call_id": call.get("id", ""),
                                     "name": name, "content": result})
        # Out of tool rounds: make it answer with what it has.
        try:
            self.history.append({"role": "user", "content": "(Answer now in one or two sentences using what you found. No more tools.)"})
            msg = self.llm.chat([{"role": "system", "content": self._system()}] + self.history, [])
            self.history.pop()
            reply = _dedupe(msg.get("content") or "") or "Sorry, I couldn't work that out."
        except AllProvidersFailed:
            self.history.pop()
            reply = "Sorry, I got a bit tangled up doing that."
        self.history.append({"role": "assistant", "content": reply})
        self._save()
        return reply

    def _trim(self, keep=24):
        """Keep it small: older turns lose their tool details, the latest 2 stay complete."""
        if len(self.history) <= keep:
            return
        users = [i for i, m in enumerate(self.history) if m["role"] == "user"]
        split = users[-2] if len(users) >= 2 else 0
        recent, self.history = self.history[split:], self.history[:split]
        self._compact()
        self.history += recent
