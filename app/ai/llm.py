"""Thin async client for any OpenAI-compatible API (chat, JSON mode, STT, TTS).

When no API key is configured the client reports ``enabled = False`` and every
call returns ``None``; callers fall back to the built-in rule-based engine.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

import httpx

from app.config import Settings

log = logging.getLogger("saish.llm")


class LLMClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.base_url = settings.llm_base_url.rstrip("/")
        self.api_key = settings.llm_api_key
        self.model = settings.llm_model
        self.timeout = settings.llm_timeout

    @property
    def enabled(self) -> bool:
        return bool(self.settings.llm_enabled)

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
        if not self.enabled:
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
                if resp.status_code == 400 and json_mode:
                    # Some OpenAI-compatible servers don't support response_format.
                    payload.pop("response_format", None)
                    resp = await client.post(
                        f"{self.base_url}/chat/completions",
                        headers=self._headers(),
                        json=payload,
                    )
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
        if content is None and self.enabled:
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
        if not self.enabled:
            return None
        try:
            async with httpx.AsyncClient(timeout=max(self.timeout, 45.0)) as client:
                resp = await client.post(
                    f"{self.base_url}/audio/transcriptions",
                    headers=self._headers(),
                    files={"file": (filename, audio, mime or "audio/ogg")},
                    data={"model": self.settings.stt_model, "response_format": "json"},
                )
                resp.raise_for_status()
                data = resp.json()
                text = (data.get("text") or "").strip()
                return text or None
        except Exception as exc:  # noqa: BLE001
            log.warning("STT failed: %s", exc)
            return None

    async def synthesize(self, text: str) -> bytes | None:
        if not self.enabled or not self.settings.tts_enabled or not text.strip():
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
