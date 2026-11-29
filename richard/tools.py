"""Skill registry.

Any .py file in the `skills/` folder is loaded at startup. Inside it, decorate a
function with @tool and it becomes something Richard can do. The function's
docstring tells the AI what it does, and Annotated[...] describes each argument:

    from typing import Annotated
    from richard.tools import tool

    @tool
    def flip_coin() -> str:
        "Flip a coin and return heads or tails."
        import random
        return random.choice(["heads", "tails"])

Return a short string describing what happened - the AI reads it and replies.
Use `say("...")` from this module to speak later (e.g. when a timer finishes).
`app` gives access to Richard's parts at runtime (app.tts, app.cfg, ...).
`@context` registers a function whose text is added to the AI's instructions
on every request (e.g. facts Richard remembers about you).
"""
import importlib.util
import inspect
import json
import logging
import sys
import types
import typing
from pathlib import Path
from typing import Annotated, Any, Callable, Literal, get_args, get_origin

log = logging.getLogger("richard.tools")

_tools: dict[str, tuple[Callable, dict]] = {}
_contexts: list[Callable[[], str]] = []

# Filled in by run.py: tts, cfg, mic, stt, llm, pet, paused (threading.Event) ...
app = types.SimpleNamespace(tts=None, cfg={}, mic=None, stt=None, llm=None, pet=None)


# ---- public helpers for skills -------------------------------------------

def say(text: str) -> bool:
    """Speak out loud (usable from background threads). False if the user said "stop"."""
    if app.tts is None:
        print(f"Richard: {text}")
        return True
    return app.tts.say(text)


YES = {"yes", "yeah", "yep", "yup", "sure", "ok", "okay", "do it", "go ahead", "please", "correct", "send it",
       "affirmative", "absolutely", "of course"}
NO = {"no", "nope", "don't", "do not", "stop", "cancel", "wait", "never", "nah"}


def ask_yes_no(question: str, timeout: float = 7) -> bool:
    """Ask out loud and listen for yes/no (usable inside a tool). Anything unclear counts as no."""
    import re
    if app.tts is None or app.mic is None or app.stt is None:          # typed mode
        try:
            answer = input(f"Richard: {question} (yes/no) ")
        except EOFError:
            return False
    else:
        from . import busy
        was_busy = busy.is_set()
        busy.clear()                                                   # the mic records the answer normally
        try:
            if not say(question):
                return False                                           # you said "stop"
            app.mic.flush()
            audio = app.mic.record_command(wait_seconds=timeout)
            answer = app.stt.transcribe(audio, strip_wake=True) if audio else ""
        finally:
            if was_busy:
                busy.set()
    words = re.sub(r"[^a-z' ]", " ", (answer or "").lower())
    padded = f" {' '.join(words.split())} "
    if any(f" {w} " in padded for w in NO):
        return False
    return any(f" {w} " in padded for w in YES)


def chime():
    if app.tts is not None:
        app.tts.chime()


def context(fn: Callable[[], str]) -> Callable[[], str]:
    _contexts.append(fn)
    return fn


def context_text() -> str:
    parts = []
    for fn in _contexts:
        try:
            if t := fn():
                parts.append(t)
        except Exception as e:  # noqa: BLE001
            log.warning("context %s failed: %s", fn.__name__, e)
    return "\n".join(parts)


_groups: dict[str, str] = {}          # tool name -> group (= the skill file it lives in)


def tool(fn: Callable | None = None, *, name: str | None = None, description: str | None = None,
         when: bool = True):
    """Register a skill. when=False skips it (e.g. not supported on this operating system),
    so the AI never offers something Richard can't do here."""
    def register(f: Callable) -> Callable:
        if not when:
            return f
        spec = _build_spec(f, name or f.__name__, description)
        _tools[spec["function"]["name"]] = (f, spec)
        _groups[spec["function"]["name"]] = (f.__module__ or "").rsplit(".", 1)[-1]
        return f
    return register(fn) if fn else register


# ---- schema generation ---------------------------------------------------

_JSON = {str: "string", int: "integer", float: "number", bool: "boolean"}


def _json_type(tp) -> dict:
    origin = get_origin(tp)
    if origin is Literal:
        vals = list(get_args(tp))
        return {"type": _JSON.get(type(vals[0]), "string"), "enum": vals}
    if origin in (typing.Union, types.UnionType):
        inner = [a for a in get_args(tp) if a is not type(None)]
        return _json_type(inner[0]) if inner else {"type": "string"}
    if origin in (list, tuple):
        args = get_args(tp)
        return {"type": "array", "items": _json_type(args[0]) if args else {}}
    return {"type": _JSON.get(tp, "string")}


def _build_spec(f: Callable, name: str, description: str | None) -> dict:
    hints = typing.get_type_hints(f, include_extras=True)
    props, required = {}, []
    for pname, param in inspect.signature(f).parameters.items():
        tp, desc = hints.get(pname, str), None
        if get_origin(tp) is Annotated:
            tp, *meta = get_args(tp)
            desc = next((m for m in meta if isinstance(m, str)), None)
        schema = _json_type(tp)
        if desc:
            schema["description"] = desc
        props[pname] = schema
        if param.default is inspect.Parameter.empty:
            required.append(pname)
    doc = description or inspect.cleandoc(f.__doc__ or name).split("\n\n")[0].replace("\n", " ")
    return {"type": "function", "function": {
        "name": name, "description": doc,
        "parameters": {"type": "object", "properties": props, "required": required}}}


# ---- loading and calling -------------------------------------------------

def load_skills(folder: Path):
    for path in sorted(folder.glob("*.py")):
        if path.name.startswith("_"):
            continue
        mod_name = f"skills.{path.stem}"
        try:
            spec = importlib.util.spec_from_file_location(mod_name, path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[mod_name] = module
            spec.loader.exec_module(module)
        except Exception as e:  # noqa: BLE001 - one broken skill shouldn't kill Richard
            log.error("Skill file %s failed to load: %s", path.name, e)
    log.info("Loaded %d tools: %s", len(_tools), ", ".join(_tools))


def schemas(groups: set[str] | None = None) -> list[dict]:
    """All tool schemas, or only those in the given groups."""
    return [spec for n, (_, spec) in _tools.items() if groups is None or _groups.get(n) in groups]


def names(groups: set[str] | None = None) -> list[str]:
    return [n for n in _tools if groups is None or _groups.get(n) in groups]


def all_groups() -> set[str]:
    return set(_groups.values())


def group_of(name: str) -> str | None:
    return _groups.get(name)


def call(name: str, arguments: str | dict) -> str:
    if name not in _tools:
        return f"Error: no tool named {name}"
    fn, _ = _tools[name]
    try:
        args: dict[str, Any] = json.loads(arguments) if isinstance(arguments, str) else arguments
        params = inspect.signature(fn).parameters
        if not any(p.kind == p.VAR_KEYWORD for p in params.values()):
            args = {k: v for k, v in (args or {}).items() if k in params}   # ignore junk arguments
        result = fn(**(args or {}))
    except Exception as e:  # noqa: BLE001
        log.exception("tool %s crashed", name)
        return f"Error running {name}: {e}"
    return "Done." if result is None else str(result)
