"""OpenAI-compatible chat client that falls back across free providers."""
import logging
import os
import re
import time

import requests

log = logging.getLogger("richard.llm")


class AllProvidersFailed(RuntimeError):
    pass


def base_url(p: dict) -> str | None:
    """Fill {ENV_VAR} placeholders (e.g. Cloudflare's account id). None if one is missing."""
    missing = [m for m in re.findall(r"\{(\w+)\}", p["base_url"]) if not os.environ.get(m)]
    if missing:
        return None
    return re.sub(r"\{(\w+)\}", lambda m: os.environ[m.group(1)], p["base_url"]).rstrip("/")


CUSTOM_KEY = "CUSTOM_LLM_API_KEY"
_custom_cache: tuple[tuple, dict] = ((), {})


def custom_settings() -> dict:
    """The [custom_llm] settings (your own / local AI server), re-read when the file changes."""
    global _custom_cache
    from . import config, paths
    try:
        st = paths.USER_SETTINGS.stat()
        stamp = (st.st_mtime_ns, st.st_size)
    except OSError:
        stamp = (0, 0)
    if stamp != _custom_cache[0]:
        _custom_cache = (stamp, config.user_settings().get("custom_llm", {}))
    return _custom_cache[1]


def custom_provider() -> dict | None:
    """Your own OpenAI-compatible server (Ollama, LM Studio, llama.cpp, vLLM, ...) as a provider."""
    c = custom_settings()
    if not c.get("enabled", True) or not c.get("base_url") or not c.get("model"):
        return None
    return {"name": c.get("name") or "custom", "base_url": c["base_url"].rstrip("/"), "model": c["model"],
            "key_env": CUSTOM_KEY, "key_optional": True, "first": c.get("first", True),
            "timeout": c.get("timeout", 60)}          # local models can be slow to answer


def list_models(url: str, key: str = "") -> tuple[str, list[str]]:
    """Ask a server which models it has. Returns (the base URL that worked, model ids).
    Accepts 'http://localhost:11434' as well as '.../v1'."""
    url = url.strip().rstrip("/")
    if not url.startswith(("http://", "https://")):
        url = "http://" + url
    # "localhost" tries IPv6 first, and local AI servers usually only listen on IPv4: on Windows
    # that costs ~2 s per request, so talk to 127.0.0.1 directly
    url = re.sub(r"^(https?://)localhost(?=[:/]|$)", r"\g<1>127.0.0.1", url)
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    tries = [url] if url.endswith("/v1") else [url, url + "/v1"]
    last = ""
    for base in tries:
        try:
            r = requests.get(base + "/models", headers=headers, timeout=10)
        except requests.RequestException as e:
            last = f"couldn't reach {base} ({e.__class__.__name__})"
            continue
        if r.status_code in (401, 403):
            raise RuntimeError("The server says the API key is missing or wrong.")
        if r.status_code >= 400:
            last = f"{base}/models answered HTTP {r.status_code}"
            continue
        try:
            data = r.json()
        except ValueError:
            last = f"{base}/models didn't return a model list"
            continue
        items = data.get("data") or data.get("models") or (data if isinstance(data, list) else [])
        ids = sorted({str(i.get("id") or i.get("name") or i.get("model")) for i in items if isinstance(i, dict)} - {"None"})
        if ids:
            return base, ids
        last = f"{base} has no models loaded"
    raise RuntimeError(last or "no models found")


class LLM:
    def __init__(self, cfg):
        self.temperature = cfg.get("temperature", 0.3)
        self.timeout = cfg.get("timeout", 15)
        self.all_providers = cfg.get("providers", [])
        self.cooldown: dict[str, float] = {}      # provider -> time it may be retried
        if not self.providers:
            log.error("No AI providers have keys yet. Add one in Settings > API keys.")

    @property
    def providers(self) -> list[dict]:
        """Providers that have a key right now (keys and custom servers added in Settings work
        immediately). Your own server goes first or last, as you chose."""
        out = [p for p in self.all_providers if os.environ.get(p["key_env"]) and base_url(p)]
        c = custom_provider()
        if c:
            out = [c] + out if c["first"] else out + [c]
        return out

    def chat(self, messages: list[dict], tools: list[dict]) -> dict:
        errors = []
        for p in self.providers:
            if self.cooldown.get(p["name"], 0) > time.monotonic():
                continue
            body = {"model": p["model"], "messages": messages, "temperature": self.temperature}
            if tools:
                body["tools"] = tools
                body["tool_choice"] = "auto"
            key = os.environ.get(p["key_env"], "")
            try:
                r = requests.post(
                    base_url(p) + "/chat/completions", json=body, timeout=p.get("timeout", self.timeout),
                    headers={"Authorization": f"Bearer {key}"} if key else {},
                )
            except requests.RequestException as e:
                errors.append(f"{p['name']}: {e}")
                self.cooldown[p["name"]] = time.monotonic() + 30
                continue
            if r.status_code == 429 or r.status_code >= 500:
                errors.append(f"{p['name']}: HTTP {r.status_code}")
                wait = 60.0
                if r.status_code == 429:                      # rate limited: wait as long as they say
                    try:
                        wait = min(60.0, max(1.0, float(r.headers.get("retry-after", 20))))
                    except ValueError:
                        wait = 20.0
                self.cooldown[p["name"]] = time.monotonic() + wait
                continue
            if r.status_code >= 400:
                errors.append(f"{p['name']}: HTTP {r.status_code} {r.text[:200]}")
                continue
            try:
                msg = r.json()["choices"][0]["message"]
            except (ValueError, KeyError, IndexError):
                errors.append(f"{p['name']}: bad response {r.text[:200]}")
                continue
            log.debug("answered by %s", p["name"])
            return msg
        for e in errors:
            log.warning(e)
        if not self.providers:
            raise AllProvidersFailed("no AI keys yet - add one in Settings > API keys")
        raise AllProvidersFailed("; ".join(errors) or "all AI services are busy (rate limits)")

    @staticmethod
    def check(cfg):
        """Print which providers work and whether their configured model exists."""
        for p in cfg.get("providers", []):
            key, url = os.environ.get(p["key_env"]), base_url(p)
            if not (key and url):
                print(f"  {p['name']:<12} not set up (missing {p['key_env']} or account id in .env)")
                continue
            try:
                auth = {"Authorization": f"Bearer {key}"}
                r = requests.get(url + "/models", timeout=15, headers=auth)
                if r.status_code in (404, 405):     # no model list (e.g. Cloudflare): send a tiny chat
                    r = requests.post(url + "/chat/completions", timeout=15, headers=auth, json={
                        "model": p["model"], "max_tokens": 5,
                        "messages": [{"role": "user", "content": "hi"}]})
                    ok = r.status_code == 200
                    print(f"  {p['name']:<12} {'OK' if ok else 'FAILED'}. Configured '{p['model']}': "
                          f"{'works' if ok else r.text[:150]}")
                    continue
                r.raise_for_status()
                ids = [m.get("id", "") for m in r.json().get("data", [])]
                found = any(i == p["model"] or i.endswith("/" + p["model"]) for i in ids)
                print(f"  {p['name']:<12} OK, {len(ids)} models. Configured '{p['model']}': "
                      f"{'found' if found else 'NOT FOUND'}")
                if not found:
                    hint = [i for i in ids if any(k in i.lower() for k in ("flash", "llama", "free", "qwen"))]
                    print("               some options:", ", ".join(hint[:12]) or ", ".join(ids[:12]))
            except Exception as e:  # noqa: BLE001
                print(f"  {p['name']:<12} FAILED: {e}")
