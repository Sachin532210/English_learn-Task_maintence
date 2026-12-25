"""Thin async client for any OpenAI-compatible API (chat, JSON mode, STT, TTS).

When no API key is configured the client reports ``enabled = False`` and every
call returns ``None``; callers fall back to the built-in rule-based engine.
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

import httpx

from app.config import Settings

log = logging.getLogger("saish.llm")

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

    async def synthesize(self, text: str) -> bytes | None:
        if not self.tts_available or not text.strip():
            return None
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
