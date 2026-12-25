"""Speech-to-text / text-to-speech orchestration plus WhatsApp audio conversion."""

from __future__ import annotations

import asyncio
import logging
import shutil
import tempfile
from pathlib import Path

from app.ai.llm import LLMClient
from app.config import Settings

log = logging.getLogger("saish.speech")


class SpeechService:
    def __init__(self, settings: Settings, llm: LLMClient) -> None:
        self.settings = settings
        self.llm = llm

    @property
    def stt_available(self) -> bool:
        """STT is configured and not paused after a provider error."""
        return bool(self.llm.enabled and getattr(self.llm, "stt_available", True))

    @property
    def stt_configured(self) -> bool:
        """An AI key is configured, whether or not STT is currently paused."""
        return bool(self.llm.enabled)

    @property
    def stt_degraded(self) -> bool:
        """STT is configured but temporarily paused (quota / auth / rate limit)."""
        return self.stt_configured and not self.stt_available

    @property
    def tts_available(self) -> bool:
        return bool(
            self.llm.enabled and self.settings.tts_enabled and getattr(self.llm, "tts_available", True)
        )

    async def transcribe(self, audio: bytes, filename: str = "voice.ogg", mime: str = "audio/ogg") -> str | None:
        if not self.stt_available:
            return None
        return await self.llm.transcribe(audio, filename, mime)

    async def synthesize(self, text: str) -> bytes | None:
        """Return MP3 bytes for `text`, or None when TTS is not available."""
        if not self.tts_available:
            return None
        return await self.llm.synthesize(text)


async def convert_to_ogg_opus(source: bytes, suffix: str = ".mp3") -> bytes | None:
    """Convert arbitrary audio to OGG/Opus (the format WhatsApp shows as a voice note)."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        log.warning("ffmpeg not found; cannot convert audio for WhatsApp voice notes")
        return None
    tmp_dir = Path(tempfile.mkdtemp(prefix="saish-audio-"))
    src = tmp_dir / f"input{suffix}"
    dst = tmp_dir / "output.ogg"
    try:
        src.write_bytes(source)
        proc = await asyncio.create_subprocess_exec(
            ffmpeg, "-y", "-loglevel", "error", "-i", str(src),
            "-c:a", "libopus", "-b:a", "32k", "-ar", "48000", "-ac", "1",
            "-application", "voip", "-f", "ogg", str(dst),
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
        )
        _, err = await asyncio.wait_for(proc.communicate(), timeout=60)
        if proc.returncode != 0 or not dst.exists():
            log.warning("ffmpeg conversion failed: %s", (err or b"").decode(errors="ignore")[:300])
            return None
        return dst.read_bytes()
    except Exception as exc:  # noqa: BLE001
        log.warning("Audio conversion error: %s", exc)
        return None
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
