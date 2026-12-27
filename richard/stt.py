"""Speech-to-text: free cloud first (Gemini), offline Vosk as fallback."""
import base64
import json
import logging
import os
import re

import requests
from vosk import KaldiRecognizer

from .audio import RATE, to_wav

log = logging.getLogger("richard.stt")

# Things speech models like to "hear" in silence or noise.
JUNK = {"", "thank you", "thanks for watching", "you", "bye", "[unk]", "[silence]", "[inaudible]"}


class STT:
    def __init__(self, cfg, vosk_model, wake_word="richard"):
        self.order = cfg.get("order", ["gemini", "local"])
        self.gemini_model = cfg.get("gemini_model", "gemini-3.5-flash")
        self.gemini_timeout = cfg.get("gemini_timeout", 4)
        self.cf_model = cfg.get("cloudflare_model", "@cf/openai/whisper-large-v3-turbo")
        self.cf_timeout = cfg.get("cloudflare_timeout", 4)
        self.groq_model = cfg.get("groq_model", "whisper-large-v3-turbo")
        self.groq_timeout = cfg.get("groq_timeout", 4)
        self.model = vosk_model
        self.wake_re = re.compile(
            rf"^\W*(?:(?:hey|ok|okay|yo)\W+)?{re.escape(wake_word)}\b\W*", re.I)
        self.heard_name = False                 # did the last transcript start with his name?

    def transcribe(self, pcm: bytes, strip_wake=False) -> str:
        for engine in self.order:
            try:
                text = getattr(self, f"_{engine}")(pcm)
            except requests.Timeout:
                log.info("%s was slow, trying next speech engine", engine)
                continue
            except Exception as e:  # noqa: BLE001 - any failure -> try next engine
                log.warning("STT %s failed: %s", engine, e)
                continue
            if text is None:
                continue
            text = text.strip()
            self.heard_name = bool(self.wake_re.match(text))
            if strip_wake:
                text = self.wake_re.sub("", text).strip()
            return "" if text.lower().strip(" .!?") in JUNK else text
        return ""

    def _gemini(self, pcm: bytes) -> str | None:
        key = os.environ.get("GOOGLE_API_KEY")
        if not key:
            return None
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.gemini_model}:generateContent"
        body = {
            "contents": [{"parts": [
                {"text": "Transcribe this speech exactly as spoken. Output only the transcript, "
                         "nothing else. If there is no speech, output nothing."},
                {"inline_data": {"mime_type": "audio/wav",
                                 "data": base64.b64encode(to_wav(pcm)).decode()}},
            ]}],
            "generationConfig": {"temperature": 0},
        }
        r = requests.post(url, json=body, headers={"x-goog-api-key": key},
                          timeout=(3, self.gemini_timeout))
        r.raise_for_status()
        parts = r.json()["candidates"][0].get("content", {}).get("parts", [])
        return "".join(p.get("text", "") for p in parts)

    def _groq(self, pcm: bytes) -> str | None:
        key = os.environ.get("GROQ_API_KEY")
        if not key:
            return None
        r = requests.post("https://api.groq.com/openai/v1/audio/transcriptions",
                          headers={"Authorization": f"Bearer {key}"},
                          files={"file": ("audio.wav", to_wav(pcm), "audio/wav")},
                          data={"model": self.groq_model, "language": "en", "response_format": "json"},
                          timeout=(3, self.groq_timeout))
        r.raise_for_status()
        return r.json().get("text", "")

    def _cloudflare(self, pcm: bytes) -> str | None:
        acct, token = os.environ.get("CLOUDFLARE_ACCOUNT_ID"), os.environ.get("CLOUDFLARE_API_TOKEN")
        if not (acct and token):
            return None
        url = f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{self.cf_model}"
        r = requests.post(url, headers={"Authorization": f"Bearer {token}"},
                          json={"audio": base64.b64encode(to_wav(pcm)).decode(), "language": "en"},
                          timeout=(3, self.cf_timeout))
        r.raise_for_status()
        return r.json()["result"].get("text", "")

    def _local(self, pcm: bytes) -> str:
        rec = KaldiRecognizer(self.model, RATE)
        rec.AcceptWaveform(pcm)
        return json.loads(rec.FinalResult()).get("text", "")
