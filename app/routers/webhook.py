"""WhatsApp Cloud API webhook: verification (GET) and inbound messages (POST)."""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections import OrderedDict

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import select

from app.brain import BrainResult
from app.models import Message
from app.services.users import get_or_create_user
from app.whatsapp import InboundEvent, parse_webhook, verify_signature

log = logging.getLogger("saish.webhook")
router = APIRouter()

# Fast in-memory guard against Meta's webhook retries delivering the same message twice.
_SEEN_IDS: "OrderedDict[str, None]" = OrderedDict()
_SEEN_LIMIT = 4000

_MIME_SUFFIX = {
    "audio/ogg": ".ogg", "audio/opus": ".ogg", "audio/mpeg": ".mp3", "audio/mp3": ".mp3",
    "audio/mp4": ".m4a", "audio/aac": ".aac", "audio/wav": ".wav", "audio/x-wav": ".wav",
    "audio/webm": ".webm", "audio/amr": ".amr",
}


def _suffix_for(mime: str | None) -> str:
    base = (mime or "audio/ogg").split(";")[0].strip().lower()
    return _MIME_SUFFIX.get(base, ".ogg")


def _remember(msg_id: str) -> bool:
    """Return False when this WhatsApp message id was already accepted recently."""
    if not msg_id:
        return True
    if msg_id in _SEEN_IDS:
        return False
    _SEEN_IDS[msg_id] = None
    while len(_SEEN_IDS) > _SEEN_LIMIT:
        _SEEN_IDS.popitem(last=False)
    return True


@router.get("/webhook")
async def verify_webhook(request: Request):
    """Meta calls this once when you configure the webhook URL."""
    settings = request.app.state.settings
    params = request.query_params
    mode = params.get("hub.mode")
    token = params.get("hub.verify_token")
    challenge = params.get("hub.challenge") or ""
    if mode == "subscribe" and token and token == settings.whatsapp_verify_token:
        return PlainTextResponse(challenge, status_code=200)
    raise HTTPException(status_code=403, detail="Verification failed")


@router.post("/webhook")
async def receive_webhook(request: Request, background_tasks: BackgroundTasks):
    settings = request.app.state.settings
    raw = await request.body()
    signature = request.headers.get("X-Hub-Signature-256")
    if not verify_signature(settings.whatsapp_app_secret, raw, signature):
        log.warning("Rejected webhook with invalid signature")
        raise HTTPException(status_code=403, detail="Invalid signature")
    try:
        payload = json.loads(raw.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="Invalid JSON")

    events = parse_webhook(payload)
    for ev in events:
        background_tasks.add_task(process_event, request.app, ev)
    return {"status": "ok", "received": len(events)}


async def process_event(app, ev: InboundEvent) -> None:
    """Handle one inbound WhatsApp message end-to-end (runs in a background task)."""
    if not _remember(ev.wa_message_id):
        log.info("Ignoring duplicate WhatsApp message %s", ev.wa_message_id)
        return
    try:
        await _process_event(app, ev)
    except Exception:  # noqa: BLE001
        _SEEN_IDS.pop(ev.wa_message_id, None)
        log.exception("Failed to process WhatsApp message %s", ev.wa_message_id)


async def _process_event(app, ev: InboundEvent) -> None:
    state = app.state
    settings = state.settings
    async with state.session_factory() as session:
        existing = (
            await session.execute(select(Message.id).where(Message.wa_message_id == ev.wa_message_id))
        ).first()
        if existing is not None:
            log.info("Message %s already in the database; skipping", ev.wa_message_id)
            return

        user, _created = await get_or_create_user(
            session, ev.wa_id, tz_name=settings.default_tz, name=ev.profile_name
        )
        started = time.perf_counter()
        result: BrainResult

        if ev.kind == "text":
            await state.notifier.log_message(
                session, user.id, "in", ev.text, kind="text", wa_message_id=ev.wa_message_id
            )
            result = await state.brain.handle_text(session, user, ev.text, is_voice=False)

        elif ev.kind == "voice":
            data = None
            if ev.media_id and state.whatsapp.enabled:
                data = await state.whatsapp.download_media(ev.media_id)
            if data is None:
                await state.notifier.log_message(
                    session, user.id, "in", "", kind="voice", mime=ev.mime, wa_message_id=ev.wa_message_id
                )
                result = BrainResult(
                    ["🎙️ I couldn't download that voice note. Could you send it once more, or type your message?"],
                    "voice_error", False,
                )
            else:
                audio, mime = data
                suffix = _suffix_for(mime or ev.mime)
                settings.ensure_dirs()
                filename = f"{uuid.uuid4().hex}{suffix}"
                (settings.audio_dir / "in" / filename).write_bytes(audio)
                transcript = ""
                try:
                    transcript = (await state.brain.transcribe_audio(audio, mime=mime or "audio/ogg", filename=f"voice{suffix}")) or ""
                except Exception:  # noqa: BLE001
                    log.exception("Transcription failed")
                transcript = transcript.strip()
                await state.notifier.log_message(
                    session, user.id, "in", transcript, kind="voice", media_path=f"in/{filename}",
                    mime=mime or ev.mime, wa_message_id=ev.wa_message_id,
                )
                if transcript:
                    result = await state.brain.handle_text(session, user, transcript, is_voice=True)
                elif not state.speech.stt_available:
                    if getattr(state.speech, "stt_degraded", False):
                        result = BrainResult(
                            ["🎙️ Voice transcription is temporarily unavailable right now — please type your "
                             "message and I'll help you as usual."],
                            "voice_error", False,
                        )
                    else:
                        result = BrainResult(
                            ["🎙️ Got your voice note! Voice transcription isn't switched on yet (add an `LLM_API_KEY`), "
                             "so please type your message for now."],
                            "voice_error", False,
                        )
                else:
                    result = BrainResult(
                        ["🎙️ Sorry, I couldn't make out the words in that voice note. Could you try once more a little "
                         "closer to the mic — or type it?"],
                        "voice_error", False,
                    )

        else:
            await state.notifier.log_message(
                session, user.id, "in", "", kind="text", wa_message_id=ev.wa_message_id
            )
            result = BrainResult(
                ["🙏 I can read text and listen to voice notes. Type your message or send a voice note and I'll help!"],
                "unsupported", False,
            )

        latency_ms = int((time.perf_counter() - started) * 1000)
        await state.notifier.send_replies(
            session, user, result.replies, intent=result.intent, voice=result.voice, latency_ms=latency_ms
        )
        await session.commit()
