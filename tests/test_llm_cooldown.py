"""LLM endpoint cooldowns: quota/auth errors pause an endpoint instead of retrying forever."""

from __future__ import annotations

import httpx

from app.ai.llm import LLMClient
from app.ai.speech import SpeechService
from app.config import Settings


def _settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None,
        data_dir=str(tmp_path),
        enable_llm=True,
        llm_api_key="sk-test",
        llm_base_url="https://api.example.test/v1",
        tts_enabled=True,
        whatsapp_token="",
        whatsapp_phone_number_id="",
        dashboard_token="",
    )


def _resp(code: int, **headers: str) -> httpx.Response:
    return httpx.Response(code, headers=headers, request=httpx.Request("POST", "https://api.example.test/v1/x"))


async def test_429_pauses_only_that_endpoint_then_expires(tmp_path):
    client = LLMClient(_settings(tmp_path))
    assert client.chat_available and client.stt_available and client.tts_available

    client._note_response("stt", _resp(429, **{"Retry-After": "120"}))
    assert client.stt_available is False
    assert client.chat_available is True and client.tts_available is True

    speech = SpeechService(client.settings, client)
    assert speech.stt_available is False
    assert speech.stt_configured is True
    assert speech.stt_degraded is True
    assert speech.tts_available is True

    # Once the cooldown deadline passes the endpoint is usable again.
    client._cooldown_until["stt"] = 0.0
    assert client.stt_available is True
    assert speech.stt_available is True and speech.stt_degraded is False


async def test_chat_skips_network_while_cooling(tmp_path, monkeypatch):
    client = LLMClient(_settings(tmp_path))
    client._note_response("chat", _resp(429))

    class ExplodingClient:
        def __init__(self, *args, **kwargs):
            raise AssertionError("provider must not be called while cooling down")

    monkeypatch.setattr("app.ai.llm.httpx.AsyncClient", ExplodingClient)
    assert await client._chat([{"role": "user", "content": "hi"}]) is None
    assert await client.chat_json([{"role": "user", "content": "hi"}]) is None
    assert client.stt_available is True  # only the chat endpoint is paused
