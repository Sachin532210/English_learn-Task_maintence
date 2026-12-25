"""Outbound messaging: persist every message, send on WhatsApp when live, add voice notes."""

from __future__ import annotations

import logging
import re
import uuid
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.speech import SpeechService, convert_to_ogg_opus
from app.config import Settings
from app.models import Message, User
from app.timeutil import ensure_utc, utcnow
from app.whatsapp import WhatsAppClient

log = logging.getLogger("saish.notifier")

_EMOJI_RE = re.compile(
    "[" "\U0001F300-\U0001FAFF" "\U00002600-\U000027BF" "\U0001F000-\U0001F2FF" "\U00002190-\U000021FF" "\uFE0F\u200d" "]",
    flags=re.UNICODE,
)


def plain_for_speech(text: str) -> str:
    """Turn WhatsApp-formatted reply text into something that sounds natural read aloud."""
    s = text or ""
    s = re.sub(r"https?://\S+", "", s)
    s = _EMOJI_RE.sub("", s)
    s = s.replace("*", "").replace("_", "").replace("~", "").replace("`", "")
    s = re.sub(r"^\s*[•\-–]\s*", "", s, flags=re.M)
    s = re.sub(r"^\s*—\s*—\s*—\s*$", "", s, flags=re.M)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


# Explicit "give voice" / "reply in voice" requests (English and Thanglish), e.g.
# "give voice", "send me a voice note", "reply in voice", "voice la reply pannu".
_VOICE_REQUEST_RE = re.compile(
    r"(?:"
    r"\b(?:give|send|share|reply|respond|answer|say|read|record|talk|use|want|need|prefer|speak)\b"
    r"[^.?!\n]{0,40}\b(?:voice|audio)\b"
    r"|\bvoice\s*(?:la|il|-la|-il)\b"
    r"|\b(?:voice|audio)\b[^.?!\n]{0,30}\b(?:venum|vendum|anum|kudunga|kudu|kaattu|kaatu|sollu|sollunga|pesu|pesunga|pannu|pannunga)\b"
    r"|\b(?:speak|say|read)\s+(?:it|this|that|the\s+reply|your\s+reply)\b(?:\s+(?:aloud|out\s+loud))?"
    r")",
    re.I,
)
_BARE_VOICE_RE = re.compile(
    r"^(?:please\s+)?(?:(?:give|send)(?:\s+me)?(?:\s+a)?\s+)?"
    r"(?:voice|audio)(?:\s+(?:note|msg|message|reply|response|answer))?"
    r"(?:\s+please)?[\s,.!?]*$",
    re.I,
)


def is_bare_voice_request(text: str) -> bool:
    """True for a standalone "give voice" / "voice note please" request."""
    return bool(_BARE_VOICE_RE.match((text or "").strip()))


def wants_voice_reply(text: str) -> bool:
    """True only when this message explicitly asks for a voice/spoken reply."""
    raw = (text or "").strip()
    if not raw:
        return False
    if is_bare_voice_request(raw):
        return True
    return bool(_VOICE_REQUEST_RE.search(raw))


class Notifier:
    def __init__(self, settings: Settings, whatsapp: WhatsAppClient, speech: SpeechService) -> None:
        self.settings = settings
        self.whatsapp = whatsapp
        self.speech = speech

    # ── Persistence ────────────────────────────────────────────────────

    async def log_message(
        self,
        session: AsyncSession,
        user_id: int,
        direction: str,
        body: str,
        *,
        kind: str = "text",
        media_path: str | None = None,
        mime: str | None = None,
        intent: str | None = None,
        wa_message_id: str | None = None,
        latency_ms: int | None = None,
        created_at: datetime | None = None,
    ) -> Message:
        msg = Message(
            user_id=user_id,
            direction=direction,
            kind=kind,
            body=body or "",
            media_path=media_path,
            mime=mime,
            intent=intent,
            wa_message_id=wa_message_id,
            latency_ms=latency_ms,
            created_at=ensure_utc(created_at) if created_at else utcnow(),
        )
        session.add(msg)
        try:
            await session.flush()
        except Exception as exc:  # noqa: BLE001 - e.g. duplicate wa_message_id from a webhook retry
            log.warning("Could not persist message: %s", exc)
            await session.rollback()
            raise
        return msg

    # ── Text + voice delivery ──────────────────────────────────────────

    async def send_replies(
        self,
        session: AsyncSession,
        user: User,
        replies: list[str],
        *,
        intent: str | None = None,
        voice: bool = False,
        template: bool = False,
        latency_ms: int | None = None,
        wa_id_override: str | None = None,
        deliver: bool = True,
    ) -> dict:
        """Persist `replies` as outbound messages and deliver them.

        Returns {"messages": [Message, ...], "audio_path": relative path or None}.
        In demo mode nothing is sent over the network; messages are only stored.
        Pass ``deliver=False`` (e.g. for replies sent from the in-app dashboard)
        to store the messages without pushing them to WhatsApp.
        """
        wa_to = wa_id_override or user.wa_id
        live = deliver and self.whatsapp.enabled
        out_messages: list[Message] = []
        audio_rel: str | None = None

        for i, text in enumerate(replies):
            text = (text or "").strip()
            if not text:
                continue
            msg = await self.log_message(
                session, user.id, "out", text, kind="text", intent=intent,
                latency_ms=latency_ms if i == 0 else None,
            )
            out_messages.append(msg)
            wa_id: str | None = None
            if live:
                if template:
                    wa_id = await self.whatsapp.send_template(wa_to, text)
                else:
                    wa_id = await self.whatsapp.send_text(wa_to, text)
                if wa_id:
                    msg.wa_message_id = wa_id

        if voice and self.speech.tts_available:
            combined = "\n\n".join(r for r in replies if r and r.strip())
            spoken = plain_for_speech(combined)
            audio_rel = await self._voice_note(session, user, spoken, wa_to, live, intent)

        await session.flush()
        return {"messages": out_messages, "audio_path": audio_rel}

    async def _voice_note(
        self,
        session: AsyncSession,
        user: User,
        spoken: str,
        wa_to: str,
        live: bool,
        intent: str | None,
    ) -> str | None:
        if not spoken:
            return None
        mp3 = await self.speech.synthesize(spoken[:2500])
        if not mp3:
            return None
        self.settings.ensure_dirs()
        name = f"{uuid.uuid4().hex}.mp3"
        try:
            (self.settings.audio_dir / "out" / name).write_bytes(mp3)
        except Exception as exc:  # noqa: BLE001
            log.warning("Could not store TTS audio: %s", exc)
            return None
        rel = f"out/{name}"
        await self.log_message(
            session, user.id, "out", spoken[:2000], kind="voice", media_path=rel,
            mime="audio/mpeg", intent=intent,
        )
        if live:
            ogg = await convert_to_ogg_opus(mp3, ".mp3")
            if ogg:
                wa_id = await self.whatsapp.send_audio(wa_to, ogg)
                if wa_id:
                    log.info("Sent voice note %s to %s", wa_id, wa_to)
                else:
                    log.warning("Voice note delivery failed; text reply was still sent")
        return rel

    # ── Dashboard helper ───────────────────────────────────────────────

    async def synthesize_mp3(self, spoken: str) -> str | None:
        """For the browser 'call' mode: return the relative path of an MP3 of `spoken`."""
        if not self.speech.tts_available or not spoken.strip():
            return None
        mp3 = await self.speech.synthesize(spoken[:2500])
        if not mp3:
            return None
        self.settings.ensure_dirs()
        name = f"{uuid.uuid4().hex}.mp3"
        (self.settings.audio_dir / "out" / name).write_bytes(mp3)
        return f"out/{name}"
