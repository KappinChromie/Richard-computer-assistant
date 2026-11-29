"""Small helper for Google's native Gemini API (search grounding, images)."""
import os

import requests


def generate(parts: list, *, model="gemini-3.5-flash", tools=None, timeout=20) -> str:
    key = os.environ.get("GOOGLE_API_KEY")
    if not key:
        raise RuntimeError("GOOGLE_API_KEY is not set")
    body = {"contents": [{"parts": parts}]}
    if tools:
        body["tools"] = tools
    r = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        json=body, headers={"x-goog-api-key": key}, timeout=timeout)
    r.raise_for_status()
    cands = r.json().get("candidates") or [{}]
    return "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", [])).strip()
