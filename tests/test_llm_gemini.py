"""Gemini provider: OpenAI-compatible chat/JSON, native audio input STT and TTS."""

from __future__ import annotations

import base64

import httpx

from app.ai.llm import LLMClient
from app.config import Settings

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/openai"


def _settings(tmp_path, **overrides) -> Settings:
    values = dict(
        _env_file=None,
        data_dir=str(tmp_path),
        enable_llm=True,
        llm_api_key="gemini-test-key",
        llm_base_url=GEMINI_BASE,
        llm_model="gemini-2.5-flash",
        stt_model="whisper-1",
        tts_model="gpt-4o-mini-tts",
        tts_voice="nova",
        tts_enabled=True,
        dashboard_token="",
        whatsapp_token="",
        whatsapp_phone_number_id="",
    )
    values.update(overrides)
    return Settings(**values)


def _fake_client(calls: list, response: httpx.Response):
    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def post(self, url, **kwargs):
            calls.append((url, kwargs))
            return response

    return FakeAsyncClient


def test_gemini_model_and_voice_defaults(tmp_path):
    client = LLMClient(_settings(tmp_path))
    assert client.is_gemini
    assert client._gemini_api_base() == "https://generativelanguage.googleapis.com/v1beta"
    assert client._gemini_stt_model() == "gemini-2.5-flash"
    assert client._gemini_tts_model() == "gemini-3.8-flash-lite-tts"
    assert client._gemini_voice() == "Kore"

    explicit = LLMClient(_settings(
        tmp_path,
        stt_model="gemini-2.5-flash-lite",
        tts_model="gemini-3.8-flash-tts",
        tts_voice="puck",
    ))
    assert explicit._gemini_stt_model() == "gemini-2.5-flash-lite"
    assert explicit._gemini_tts_model() == "gemini-3.8-flash-tts"
    assert explicit._gemini_voice() == "Puck"


async def test_gemini_transcribe_converts_wav_and_reads_chat_audio(tmp_path, monkeypatch):
    client = LLMClient(_settings(tmp_path))
    response = httpx.Response(
        200,
        json={"choices": [{"message": {"content": "  I paid 200 rupees today  "}}]},
        request=httpx.Request("POST", f"{GEMINI_BASE}/chat/completions"),
    )
    calls: list = []
    monkeypatch.setattr("app.ai.llm.httpx.AsyncClient", _fake_client(calls, response))

    async def fake_wav(audio, suffix=".ogg", **kwargs):
        assert audio == b"OggS-voice" and suffix == ".ogg"
        return b"RIFF-fake-wav"

    monkeypatch.setattr("app.ai.speech.convert_to_wav", fake_wav)

    out = await client.transcribe(b"OggS-voice", "voice.ogg", "audio/ogg; codecs=opus")
    assert out == "I paid 200 rupees today"
    assert len(calls) == 1
    url, kwargs = calls[0]
    assert url == f"{GEMINI_BASE}/chat/completions"
    assert kwargs["headers"] == {"Authorization": "Bearer gemini-test-key"}
    body = kwargs["json"]
    assert body["model"] == "gemini-2.5-flash"
    parts = body["messages"][0]["content"]
    audio = next(p for p in parts if p["type"] == "input_audio")
    assert audio["input_audio"]["format"] == "wav"
    assert base64.b64decode(audio["input_audio"]["data"]) == b"RIFF-fake-wav"


async def test_gemini_tts_calls_native_audio_and_returns_mp3(tmp_path, monkeypatch):
    client = LLMClient(_settings(tmp_path))
    wav = b"RIFF-fake-tts-wav"
    response = httpx.Response(
        200,
        json={"candidates": [{"content": {"parts": [{
            "inlineData": {"mimeType": "audio/wav", "data": base64.b64encode(wav).decode()},
        }]}}]},
        request=httpx.Request("POST", "https://generativelanguage.googleapis.com/v1beta/x"),
    )
    calls: list = []
    monkeypatch.setattr("app.ai.llm.httpx.AsyncClient", _fake_client(calls, response))

    async def fake_mp3(source, mime="audio/wav"):
        assert source == wav and mime == "audio/wav"
        return b"ID3-mp3-bytes"

    monkeypatch.setattr("app.ai.speech.convert_to_mp3", fake_mp3)

    out = await client.synthesize("Hello from SAISH")
    assert out == b"ID3-mp3-bytes"
    assert len(calls) == 1
    url, kwargs = calls[0]
    assert url == (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        "gemini-3.8-flash-lite-tts:generateContent"
    )
    assert kwargs["headers"]["x-goog-api-key"] == "gemini-test-key"
    assert "Authorization" not in kwargs["headers"]
    body = kwargs["json"]
    assert body["contents"][0]["parts"][0]["text"] == "Hello from SAISH"
    config = body["generationConfig"]
    assert config["responseModalities"] == ["AUDIO"]
    assert config["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"] == "Kore"


async def test_gemini_tts_reads_raw_pcm_inline_data(tmp_path, monkeypatch):
    client = LLMClient(_settings(tmp_path, tts_model="gemini-2.5-flash-preview-tts", tts_voice="Kore"))
    response = httpx.Response(
        200,
        json={"candidates": [{"content": {"parts": [{
            "inline_data": {"mime_type": "audio/L16;codec=pcm;rate=24000", "data": base64.b64encode(b"\x00\x01").decode()},
        }]}}]},
        request=httpx.Request("POST", "https://generativelanguage.googleapis.com/v1beta/x"),
    )
    monkeypatch.setattr("app.ai.llm.httpx.AsyncClient", _fake_client([], response))
    seen: dict = {}

    async def fake_mp3(source, mime="audio/wav"):
        seen["source"] = source
        seen["mime"] = mime
        return b"mp3"

    monkeypatch.setattr("app.ai.speech.convert_to_mp3", fake_mp3)
    assert await client.synthesize("Hi") == b"mp3"
    assert seen == {"source": b"\x00\x01", "mime": "audio/L16;codec=pcm;rate=24000"}
