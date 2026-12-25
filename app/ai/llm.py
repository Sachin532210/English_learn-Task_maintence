"""Thin async client for any OpenAI-compatible API (chat, JSON mode, STT, TTS).

Google Gemini works through its OpenAI-compatible chat endpoint, and uses
Gemini's native audio input / TTS endpoints for voice notes and spoken replies.
When no API key is configured the client reports ``enabled = False`` and every
call returns ``None``; callers fall back to the built-in rule-based engine.
"""

from __future__ import annotations

import base64
import json
import logging
import re
import time
from typing import Any

import httpx

from app.config import Settings

log = logging.getLogger("saish.llm")

_GEMINI_HOST = "generativelanguage.googleapis.com"
_GEMINI_TTS_MODEL = "gemini-3.8-flash-lite-tts"
_GEMINI_TTS_VOICE = "Kore"
_GEMINI_VOICES = {
    "zephyr": "Zephyr", "puck": "Puck", "charon": "Charon", "kore": "Kore",
    "fenrir": "Fenrir", "leda": "Leda", "orus": "Orus", "aoede": "Aoede",
    "callirrhoe": "Callirrhoe", "autonoe": "Autonoe", "enceladus": "Enceladus",
    "iapetus": "Iapetus", "umbriel": "Umbriel", "algieba": "Algieba",
    "despina": "Despina", "erinome": "Erinome", "algenib": "Algenib",
    "rasalgethi": "Rasalgethi", "laomedeia": "Laomedeia", "achernar": "Achernar",
    "alnilam": "Alnilam", "schedar": "Schedar", "gacrux": "Gacrux",
    "pulcherrima": "Pulcherrima", "achird": "Achird",
    "zubenelgenubi": "Zubenelgenubi", "vindemiatrix": "Vindemiatrix",
    "sadachbia": "Sadachbia", "sadaltager": "Sadaltager", "sulafat": "Sulafat",
}

# Status codes that mean "stop calling this endpoint for a while": the AI
# provider is out of quota, the key is rejected, or the service is struggling.
_COOLDOWN_DEFAULT: dict[int, float] = {401: 1800.0, 402: 900.0, 403: 1800.0, 429: 600.0}
_COOLDOWN_MIN = 30.0
_COOLDOWN_MAX = 21600.0  # 6 hours


class LLMClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.base_url = settings.llm_base_url.rstrip("/")
        self.api_key = settings.llm_api_key
        self.model = settings.llm_model
        self.timeout = settings.llm_timeout
        # endpoint ("chat" | "stt" | "tts") -> monotonic deadline until which calls are skipped.
        self._cooldown_until: dict[str, float] = {}

    @property
    def enabled(self) -> bool:
        return bool(self.settings.llm_enabled)

    @property
    def is_gemini(self) -> bool:
        return _GEMINI_HOST in self.base_url.lower()

    def _gemini_api_base(self) -> str:
        """Native Gemini API root, e.g. https://generativelanguage.googleapis.com/v1beta."""
        base = self.base_url.rstrip("/")
        if base.endswith("/openai"):
            base = base[: -len("/openai")]
        return base

    def _gemini_stt_model(self) -> str:
        configured = (self.settings.stt_model or "").strip()
        # OpenAI's whisper model names don't exist on Gemini; transcribe with the chat model.
        if not configured or "whisper" in configured.lower() or configured.lower().endswith("transcribe"):
            return self.model
        return configured

    def _gemini_tts_model(self) -> str:
        configured = (self.settings.tts_model or "").strip()
        low = configured.lower()
        if not configured or low in {"tts-1", "tts-1-hd", "gpt-4o-mini-tts"} or low.startswith("gpt-"):
            return _GEMINI_TTS_MODEL
        return configured

    def _gemini_voice(self) -> str:
        configured = (self.settings.tts_voice or "").strip()
        return _GEMINI_VOICES.get(configured.lower(), _GEMINI_TTS_VOICE)

    def _cooling(self, endpoint: str) -> bool:
        return self._cooldown_until.get(endpoint, 0.0) > time.monotonic()

    def _note_response(self, endpoint: str, resp: httpx.Response) -> None:
        """Put an endpoint on cooldown after quota/auth/rate-limit responses."""
        code = resp.status_code
        if code not in _COOLDOWN_DEFAULT:
            return
        ttl = _COOLDOWN_DEFAULT[code]
        retry_after = resp.headers.get("retry-after") or resp.headers.get("x-ratelimit-reset-requests")
        try:
            if retry_after:
                ttl = float(retry_after)
        except (TypeError, ValueError):
            pass
        ttl = min(max(ttl, _COOLDOWN_MIN), _COOLDOWN_MAX)
        self._cooldown_until[endpoint] = time.monotonic() + ttl
        log.warning("LLM %s endpoint returned HTTP %s; pausing it for %.0fs", endpoint, code, ttl)

    @property
    def chat_available(self) -> bool:
        return self.enabled and not self._cooling("chat")

    @property
    def stt_available(self) -> bool:
        return self.enabled and not self._cooling("stt")

    @property
    def tts_available(self) -> bool:
        return self.enabled and bool(self.settings.tts_enabled) and not self._cooling("tts")

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"}

    # ── Chat ──────────────────────────────────────────────────────────

    async def _chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.3,
        max_tokens: int = 600,
        json_mode: bool = False,
    ) -> str | None:
        if not self.chat_available:
            return None
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers=self._headers(),
                    json=payload,
                )
                self._note_response("chat", resp)
                if resp.status_code == 400 and json_mode:
                    # Some OpenAI-compatible servers don't support response_format.
                    payload.pop("response_format", None)
                    resp = await client.post(
                        f"{self.base_url}/chat/completions",
                        headers=self._headers(),
                        json=payload,
                    )
                    self._note_response("chat", resp)
                resp.raise_for_status()
                data = resp.json()
                return data["choices"][0]["message"]["content"]
        except Exception as exc:  # noqa: BLE001 - never let AI failures break the chat
            log.warning("LLM chat failed: %s", exc)
            return None

    async def chat_json(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.3,
        max_tokens: int = 600,
    ) -> dict[str, Any] | None:
        content = await self._chat(messages, temperature=temperature, max_tokens=max_tokens, json_mode=True)
        parsed = _extract_json(content)
        if parsed is not None:
            return parsed
        # One retry without JSON mode in case the server ignored/refused the flag.
        # Skipped while the endpoint is cooling down (e.g. after a 429 quota error).
        if content is None and self.chat_available:
            content = await self._chat(messages, temperature=temperature, max_tokens=max_tokens, json_mode=False)
            return _extract_json(content)
        return None

    async def chat_text(
        self, messages: list[dict[str, str]], *, temperature: float = 0.5, max_tokens: int = 300
    ) -> str | None:
        content = await self._chat(messages, temperature=temperature, max_tokens=max_tokens, json_mode=False)
        return content.strip() if content else None

    # ── Speech ────────────────────────────────────────────────────────

    async def transcribe(self, audio: bytes, filename: str, mime: str) -> str | None:
        if not self.stt_available:
            return None
        if self.is_gemini:
            return await self._gemini_transcribe(audio, filename, mime)
        try:
            async with httpx.AsyncClient(timeout=max(self.timeout, 45.0)) as client:
                resp = await client.post(
                    f"{self.base_url}/audio/transcriptions",
                    headers=self._headers(),
                    files={"file": (filename, audio, mime or "audio/ogg")},
                    data={"model": self.settings.stt_model, "response_format": "json"},
                )
                self._note_response("stt", resp)
                resp.raise_for_status()
                data = resp.json()
                text = (data.get("text") or "").strip()
                return text or None
        except Exception as exc:  # noqa: BLE001
            log.warning("STT failed: %s", exc)
            return None

    async def _gemini_transcribe(self, audio: bytes, filename: str, mime: str) -> str | None:
        """Gemini accepts audio in chat completions; convert WhatsApp OGG to WAV first."""
        from app.ai.speech import convert_to_wav

        suffix = "." + filename.rsplit(".", 1)[-1] if "." in filename else ".ogg"
        wav = await convert_to_wav(audio, suffix=suffix)
        if not wav:
            log.warning("STT failed: could not convert audio to WAV for Gemini")
            return None
        payload: dict[str, Any] = {
            "model": self._gemini_stt_model(),
            "messages": [{
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": "Transcribe this audio message verbatim. Return only the transcript text, "
                                "with no notes, labels or extra commentary.",
                    },
                    {
                        "type": "input_audio",
                        "input_audio": {
                            "data": base64.b64encode(wav).decode("ascii"),
                            "format": "wav",
                        },
                    },
                ],
            }],
            "temperature": 0,
            "max_tokens": 800,
        }
        try:
            async with httpx.AsyncClient(timeout=max(self.timeout, 60.0)) as client:
                resp = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers=self._headers(),
                    json=payload,
                )
                self._note_response("stt", resp)
                resp.raise_for_status()
                data = resp.json()
                text = (((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
                return text or None
        except Exception as exc:  # noqa: BLE001
            log.warning("STT failed: %s", exc)
            return None

    async def synthesize(self, text: str) -> bytes | None:
        if not self.tts_available or not text.strip():
            return None
        if self.is_gemini:
            return await self._gemini_synthesize(text)
        try:
            async with httpx.AsyncClient(timeout=max(self.timeout, 45.0)) as client:
                resp = await client.post(
                    f"{self.base_url}/audio/speech",
                    headers={**self._headers(), "Content-Type": "application/json"},
                    json={
                        "model": self.settings.tts_model,
                        "voice": self.settings.tts_voice,
                        "input": text[:3900],
                        "response_format": "mp3",
                    },
                )
                self._note_response("tts", resp)
                resp.raise_for_status()
                if not resp.content:
                    return None
                return resp.content
        except Exception as exc:  # noqa: BLE001
            log.warning("TTS failed: %s", exc)
            return None

    async def _gemini_synthesize(self, text: str) -> bytes | None:
        """Gemini native TTS; returns MP3 bytes for the dashboard / WhatsApp conversion."""
        from app.ai.speech import convert_to_mp3

        model = self._gemini_tts_model()
        url = f"{self._gemini_api_base()}/models/{model}:generateContent"
        payload: dict[str, Any] = {
            "contents": [{"parts": [{"text": text[:3900]}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {"voiceName": self._gemini_voice()},
                    },
                },
            },
        }
        try:
            async with httpx.AsyncClient(timeout=max(self.timeout, 60.0)) as client:
                resp = await client.post(
                    url,
                    headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
                    json=payload,
                )
                self._note_response("tts", resp)
                resp.raise_for_status()
                data = resp.json()
                candidates = data.get("candidates") or []
                parts = (((candidates[0] if candidates else {}).get("content") or {}).get("parts") or [])
                inline = (parts[0].get("inlineData") or parts[0].get("inline_data")) if parts else None
                if not isinstance(inline, dict):
                    log.warning("TTS failed: Gemini returned no audio")
                    return None
                raw = inline.get("data")
                mime = inline.get("mimeType") or inline.get("mime_type") or "audio/wav"
                if not raw:
                    log.warning("TTS failed: Gemini returned empty audio")
                    return None
                audio = base64.b64decode(raw)
                mp3 = await convert_to_mp3(audio, mime=mime)
                if not mp3:
                    log.warning("TTS failed: could not convert Gemini audio to MP3")
                    return None
                return mp3
        except Exception as exc:  # noqa: BLE001
            log.warning("TTS failed: %s", exc)
            return None


_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)


def _extract_json(content: str | None) -> dict[str, Any] | None:
    if not content:
        return None
    text = _FENCE_RE.sub("", content.strip()).strip()
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        pass
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        try:
            data = json.loads(text[start : end + 1])
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            return None
    return None
