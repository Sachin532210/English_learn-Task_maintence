"""WhatsApp Cloud API webhook: verification, HMAC signatures, dedupe, text + voice events.

The FastAPI app in ``client`` runs in demo mode (no WhatsApp credentials), so
nothing is sent to Meta: replies are persisted and can be checked in the test
database. ``httpx.ASGITransport`` waits for Starlette background tasks before
returning, so the message has been processed by the time ``post`` resolves.

The voice-note transcription branches need a "live" WhatsApp client and a
speech service, which the demo app does not have; those tests call
``_process_event`` directly with small in-memory fakes for both.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from types import SimpleNamespace

from sqlalchemy import func, select

from app.brain import Brain
from app.models import Expense, Message, Plan, User
from app.notifier import Notifier
from app.routers import webhook as wh
from app.whatsapp import InboundEvent, verify_signature

SECRET = "test-app-secret"
VERIFY_TOKEN = "test-verify-token"


# ── Payload builders / helpers ─────────────────────────────────────────


def sign(raw: bytes, secret: str = SECRET) -> str:
    return "sha256=" + hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()


def message_payload(wa_id: str, msg_id: str, message: dict, name: str = "Ravi") -> dict:
    return {
        "object": "whatsapp_business_account",
        "entry": [{
            "id": "1",
            "changes": [{
                "field": "messages",
                "value": {
                    "messaging_product": "whatsapp",
                    "metadata": {"phone_number_id": "123"},
                    "contacts": [{"profile": {"name": name}, "wa_id": wa_id}],
                    "messages": [{"from": wa_id, "id": msg_id, "timestamp": "1700000000", **message}],
                },
            }],
        }],
    }


def text_payload(wa_id: str, msg_id: str, body: str, name: str = "Ravi") -> dict:
    return message_payload(wa_id, msg_id, {"type": "text", "text": {"body": body}}, name=name)


async def post_webhook(client, payload, *, raw: bytes | None = None, secret: str | None = SECRET, signature: str | None = None):
    body = raw if raw is not None else json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if signature is not None:
        headers["X-Hub-Signature-256"] = signature
    elif secret is not None:
        headers["X-Hub-Signature-256"] = sign(body, secret)
    return await client.post("/webhook", content=body, headers=headers)


async def messages_for(db, user_id: int) -> list[Message]:
    await db.rollback()  # see webhook commits made after our previous read
    res = await db.execute(select(Message).where(Message.user_id == user_id).order_by(Message.id.asc()))
    return list(res.scalars().all())


async def user_by_wa(db, wa_id: str) -> User | None:
    await db.rollback()  # pick up rows committed by webhook/background sessions
    res = await db.execute(select(User).where(User.wa_id == wa_id))
    return res.scalar_one_or_none()


# ── Verification handshake ─────────────────────────────────────────────


async def test_webhook_verification_handshake(client):
    r = await client.get(f"/webhook?hub.mode=subscribe&hub.verify_token={VERIFY_TOKEN}&hub.challenge=abc123")
    assert r.status_code == 200
    assert r.text == "abc123"
    assert r.headers["content-type"].startswith("text/plain")

    # An empty challenge still answers 200 with an empty body.
    r = await client.get(f"/webhook?hub.mode=subscribe&hub.verify_token={VERIFY_TOKEN}&hub.challenge=")
    assert r.status_code == 200 and r.text == ""

    for query in [
        f"hub.mode=subscribe&hub.verify_token=wrong&hub.challenge=abc123",
        f"hub.mode=subscribe&hub.challenge=abc123",
        f"hub.mode=unsubscribe&hub.verify_token={VERIFY_TOKEN}&hub.challenge=abc123",
        f"hub.challenge=abc123",
    ]:
        r = await client.get(f"/webhook?{query}")
        assert r.status_code == 403, query
        assert r.json()["detail"] == "Verification failed"


def test_verify_signature_helper():
    raw = b'{"hello": "world"}'
    good = sign(raw)
    assert verify_signature(SECRET, raw, good) is True
    assert verify_signature(SECRET, raw, good.upper().replace("SHA256=", "sha256=")) is True
    assert verify_signature(SECRET, raw, sign(b"tampered")) is False
    assert verify_signature(SECRET, raw, None) is False
    assert verify_signature(SECRET, raw, "") is False
    assert verify_signature(SECRET, raw, good.split("=", 1)[1]) is False  # missing sha256= prefix
    assert verify_signature(SECRET, raw, "sha1=" + "0" * 40) is False
    assert verify_signature("other-secret", raw, good) is False
    # No app secret configured: signature checks are skipped (local dev).
    assert verify_signature("", raw, None) is True


# ── Text messages end-to-end ───────────────────────────────────────────


async def test_webhook_text_message_creates_user_and_replies(client, db):
    wa = "918888888801"
    r = await post_webhook(client, text_payload(wa, "wamid.TEXT-1", "hello", name="Ravi"))
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "received": 1}

    user = await user_by_wa(db, wa)
    assert user is not None
    assert user.name == "Ravi" and user.display_name == "Ravi"
    # A brand-new WhatsApp user starts at the "which level?" onboarding step.
    assert user.onboarding_step == "level" and user.level == "intermediate"
    assert user.timezone == "Asia/Kolkata"

    msgs = await messages_for(db, user.id)
    assert len(msgs) == 2
    in_msg, out_msg = msgs
    assert (in_msg.direction, in_msg.kind, in_msg.body, in_msg.intent) == ("in", "text", "hello", None)
    assert in_msg.wa_message_id == "wamid.TEXT-1"
    assert in_msg.media_path is None
    assert out_msg.direction == "out" and out_msg.kind == "text"
    assert out_msg.intent == "onboarding"
    assert out_msg.body.startswith("Hi Ravi! 👋 I'm *SAISH* — your English tutor and everyday life assistant on WhatsApp.")
    assert "which level describes your English today?" in out_msg.body
    assert isinstance(out_msg.latency_ms, int) and out_msg.latency_ms >= 0
    # Demo mode: nothing was sent over the network, so no WhatsApp message id.
    assert out_msg.wa_message_id is None


async def test_webhook_onboarding_then_real_conversation(client, db):
    wa = "918888888802"

    # 1. First contact → level question.
    r = await post_webhook(client, text_payload(wa, "wamid.ONB-1", "hello", name="Priya"))
    assert r.status_code == 200
    user = await user_by_wa(db, wa)
    uid = user.id
    assert user.onboarding_step == "level"

    # 2. "2" picks Intermediate → confirmation + native-language picker.
    r = await post_webhook(client, text_payload(wa, "wamid.ONB-2", "2", name="Priya"))
    assert r.status_code == 200
    await db.rollback()
    user = await user_by_wa(db, wa)
    assert user.onboarding_step == "native" and user.level == "intermediate"

    # 2b. Pick English → confirmation + menu, onboarding done.
    r = await post_webhook(client, text_payload(wa, "wamid.ONB-2B", "english", name="Priya"))
    assert r.status_code == 200
    await db.rollback()
    user = await user_by_wa(db, wa)
    assert user.onboarding_step == "done" and user.native_language == "english"

    # 3. A normal message is routed to the brain and persisted.
    r = await post_webhook(client, text_payload(wa, "wamid.ONB-3", "I spent ₹200 on food today", name="Priya"))
    assert r.status_code == 200

    msgs = await messages_for(db, uid)
    assert [(m.direction, m.kind, m.intent) for m in msgs] == [
        ("in", "text", None),
        ("out", "text", "onboarding"),
        ("in", "text", None),
        ("out", "text", "onboarding"),
        ("out", "text", "onboarding"),
        ("in", "text", None),
        ("out", "text", "onboarding"),
        ("out", "text", "onboarding"),
        ("in", "text", None),
        ("out", "text", "log_expense"),
    ]
    assert msgs[0].body == "hello" and msgs[0].intent is None
    assert msgs[1].body.startswith("Hi Priya! 👋 I'm *SAISH* — your English tutor and everyday life assistant on WhatsApp.")
    assert msgs[1].intent == "onboarding"
    assert msgs[3].body == (
        "Perfect — you're set to *Intermediate (B1–B2)*. "
        "You can change it anytime with _level beginner_, _level intermediate_ or _level advanced_."
    )
    assert msgs[4].body.startswith("Hi Priya! 👋 One quick thing before we start.")
    assert "*Which language do you think in?*" in msgs[4].body
    assert msgs[5].body == "english"
    assert msgs[6].body.startswith("Got it — I'll use *English*")
    assert msgs[7].body.startswith("Here's what I can do:") and "*English*" in msgs[7].body
    assert msgs[8].body == "I spent ₹200 on food today"
    assert msgs[8].wa_message_id == "wamid.ONB-3"
    assert msgs[9].body.startswith("✅ *Expense saved*\n*₹200* · Food")

    expenses = (await db.execute(select(Expense).where(Expense.user_id == uid))).scalars().all()
    assert len(expenses) == 1 and expenses[0].amount_paise == 20000 and expenses[0].category == "Food"
    # Later messages in the same burst carry the latency only on the first outbound.
    assert msgs[4].latency_ms is None and isinstance(msgs[3].latency_ms, int)


# ── Signatures / malformed bodies ──────────────────────────────────────


async def test_webhook_rejects_bad_signatures_and_bad_json(client, db):
    payload = text_payload("918888888803", "wamid.SIG-1", "hello")

    # Wrong secret, missing header, garbage digest, wrong prefix, signature for other bytes.
    for signature, secret in [
        (sign(json.dumps(payload).encode("utf-8"), "wrong-secret"), None),
        (sign(b'{"different": true}'), None),
        (None, None),
        ("sha256=deadbeef", None),
        ("sha1=" + "a" * 40, None),
        ("", None),
    ]:
        r = await post_webhook(client, payload, signature=signature, secret=secret)
        assert r.status_code == 403, signature
        assert r.json()["detail"] == "Invalid signature"

    # Nothing was created by the rejected deliveries.
    assert (await db.execute(select(func.count(User.id)))).scalar() == 0
    assert (await db.execute(select(func.count(Message.id)))).scalar() == 0
    assert "wamid.SIG-1" not in wh._SEEN_IDS

    # Valid signature over a body that is not JSON → 400 (still counts as an accepted webhook).
    r = await post_webhook(client, None, raw=b"not-json-at-all")
    assert r.status_code == 400 and r.json()["detail"] == "Invalid JSON"
    assert (await db.execute(select(func.count(User.id)))).scalar() == 0

    # Valid signature, valid JSON, but nothing actionable in it.
    for body in [
        {"object": "whatsapp_business_account", "entry": []},
        {"entry": [{"changes": [{"field": "messages", "value": {
            "metadata": {"phone_number_id": "123"},
            "statuses": [{"id": "wamid.OUT-1", "status": "delivered", "recipient_id": "918888888803"}],
        }}]}]},
        {"entry": [{"changes": [{"field": "message_template_status_update", "value": {"event": "APPROVED"}}]}]},
    ]:
        r = await post_webhook(client, body)
        assert r.status_code == 200 and r.json() == {"status": "ok", "received": 0}
    assert (await db.execute(select(func.count(User.id)))).scalar() == 0
    assert (await db.execute(select(func.count(Message.id)))).scalar() == 0


async def test_webhook_ignores_duplicate_deliveries(client, db):
    wa = "918888888804"
    payload = text_payload(wa, "wamid.DUP-1", "hello", name="Ravi")

    r = await post_webhook(client, payload)
    assert r.status_code == 200 and r.json() == {"status": "ok", "received": 1}
    user = await user_by_wa(db, wa)
    uid = user.id
    assert len(await messages_for(db, uid)) == 2

    # Meta retries the same webhook: accepted with 200, but the message is not processed twice.
    r = await post_webhook(client, payload)
    assert r.status_code == 200 and r.json() == {"status": "ok", "received": 1}
    assert "wamid.DUP-1" in wh._SEEN_IDS
    assert len(await messages_for(db, uid)) == 2

    # Even if the in-memory guard is lost (process restart), the stored wa_message_id stops it.
    wh._SEEN_IDS.pop("wamid.DUP-1", None)
    r = await post_webhook(client, payload)
    assert r.status_code == 200 and r.json() == {"status": "ok", "received": 1}
    msgs = await messages_for(db, uid)
    assert len(msgs) == 2
    assert [m.direction for m in msgs] == ["in", "out"]
    assert msgs[0].wa_message_id == "wamid.DUP-1"

    # A new message id from the same user is processed normally.
    r = await post_webhook(client, text_payload(wa, "wamid.DUP-2", "2", name="Ravi"))
    assert r.status_code == 200 and r.json() == {"status": "ok", "received": 1}
    await db.rollback()
    msgs = await messages_for(db, uid)
    assert len(msgs) == 5  # + 1 in, + 2 out (confirmation + menu)


def test_remember_is_bounded_and_ordered():
    wh._SEEN_IDS.clear()
    try:
        assert wh._remember("") is True  # no id → never blocked
        assert wh._remember("wamid.UNIT-1") is True
        assert wh._remember("wamid.UNIT-1") is False
        assert wh._remember("wamid.UNIT-2") is True
        assert list(wh._SEEN_IDS) == ["wamid.UNIT-1", "wamid.UNIT-2"]
    finally:
        wh._SEEN_IDS.clear()


# ── Non-text message types ─────────────────────────────────────────────


async def test_webhook_several_messages_in_one_batch(client, db):
    wa = "918888888805"
    payload = message_payload(wa, "wamid.BATCH-1", {"type": "text", "text": {"body": "hello"}}, name="Batch")
    second = {"from": wa, "id": "wamid.BATCH-2", "timestamp": "1700000001", "type": "text", "text": {"body": "2"}}
    payload["entry"][0]["changes"][0]["value"]["messages"].append(second)

    r = await post_webhook(client, payload)
    assert r.status_code == 200 and r.json() == {"status": "ok", "received": 2}
    user = await user_by_wa(db, wa)
    assert user.onboarding_step == "native" and user.level == "intermediate"
    msgs = await messages_for(db, user.id)
    assert [m.direction for m in msgs] == ["in", "out", "in", "out", "out"]
    assert [m.wa_message_id for m in msgs if m.direction == "in"] == ["wamid.BATCH-1", "wamid.BATCH-2"]


async def test_webhook_voice_note_without_live_whatsapp(client, db):
    wa = "918888888806"
    r = await post_webhook(
        client,
        message_payload(wa, "wamid.VOICE-DEMO-1", {
            "type": "audio", "audio": {"id": "media-123", "mime_type": "audio/ogg; codecs=opus"},
        }, name="Ravi"),
    )
    assert r.status_code == 200 and r.json() == {"status": "ok", "received": 1}

    user = await user_by_wa(db, wa)
    msgs = await messages_for(db, user.id)
    assert len(msgs) == 2
    in_msg, out_msg = msgs
    assert (in_msg.direction, in_msg.kind, in_msg.body, in_msg.intent) == ("in", "voice", "", None)
    assert in_msg.mime == "audio/ogg; codecs=opus" and in_msg.media_path is None
    assert in_msg.wa_message_id == "wamid.VOICE-DEMO-1"
    assert (out_msg.direction, out_msg.intent) == ("out", "voice_error")
    assert out_msg.body == "🎙️ I couldn't download that voice note. Could you send it once more, or type your message?"


async def test_webhook_unsupported_message_types_get_a_helpful_reply(client, db):
    wa = "918888888807"
    r = await post_webhook(
        client,
        message_payload(wa, "wamid.IMG-1", {"type": "image", "image": {"id": "img-1", "mime_type": "image/jpeg"}}, name="Ravi"),
    )
    assert r.status_code == 200 and r.json() == {"status": "ok", "received": 1}
    user = await user_by_wa(db, wa)
    uid = user.id
    msgs = await messages_for(db, uid)
    assert [(m.direction, m.kind, m.intent) for m in msgs] == [("in", "text", None), ("out", "text", "unsupported")]
    reply = "🙏 I can read text and listen to voice notes. Type your message or send a voice note and I'll help!"
    assert msgs[1].body == reply

    # Onboarding is still pending for this user; a location behaves the same way.
    r = await post_webhook(
        client, message_payload(wa, "wamid.LOC-1", {"type": "location", "location": {"latitude": 1.0, "longitude": 2.0}})
    )
    assert r.status_code == 200 and r.json()["received"] == 1
    msgs = await messages_for(db, uid)
    assert len(msgs) == 4 and msgs[3].intent == "unsupported" and msgs[3].body == reply


async def test_webhook_interactive_and_button_replies(client, db, user_factory):
    wa = "917777777707"
    user = await user_factory(wa_id=wa, name="Meera")
    uid = user.id
    await db.commit()

    # Quick-reply button → treated as the text "start lesson".
    start = message_payload(wa, "wamid.INT-1", {
        "type": "interactive",
        "interactive": {"type": "button_reply", "button_reply": {"id": "start lesson", "title": "start lesson"}},
    }, name="Meera")
    r = await post_webhook(client, start)
    assert r.status_code == 200 and r.json() == {"status": "ok", "received": 1}

    msgs = await messages_for(db, uid)
    assert [(m.direction, m.kind, m.intent) for m in msgs] == [
        ("in", "text", None), ("out", "text", "start_lesson"), ("out", "text", "start_lesson"),
    ]
    assert msgs[0].body == "start lesson" and msgs[0].wa_message_id == "wamid.INT-1"
    assert msgs[1].body.startswith("📖 *Today's lesson: ")
    assert msgs[2].body.startswith("📘 *English practice · 1/7 · Grammar*")
    plan = (await db.execute(select(Plan).where(Plan.user_id == uid, Plan.kind == "daily"))).scalars().one()
    assert plan.status == "active"

    # Template quick-reply button → "pause" pauses the active lesson.
    pause = message_payload(wa, "wamid.BTN-1", {"type": "button", "button": {"text": "pause"}}, name="Meera")
    r = await post_webhook(client, pause)
    assert r.status_code == 200 and r.json() == {"status": "ok", "received": 1}
    msgs = await messages_for(db, uid)
    assert len(msgs) == 5
    assert (msgs[3].direction, msgs[3].body) == ("in", "pause")
    assert (msgs[4].direction, msgs[4].intent) == ("out", "pause")
    assert msgs[4].body == "⏸️ Lesson paused — 0/7 done. Say *start lesson* whenever you're ready to pick it up."


# ── Voice notes with a stubbed download + speech service ───────────────


class FakeWhatsApp:
    """Stands in for a live WhatsAppClient: 'downloads' fixed bytes and records sends."""

    enabled = True
    _instances = 0

    def __init__(self, data: bytes | None = b"OggS-fake-voice", mime: str = "audio/ogg; codecs=opus"):
        type(self)._instances += 1
        self.tag = f"FAKE{type(self)._instances}"
        self.data = data
        self.mime = mime
        self.sent: list[tuple] = []
        self.downloads: list[str] = []

    @property
    def sent_ids(self) -> list[str]:
        return [f"wamid.{self.tag}-{i}" for i in range(1, len(self.sent) + 1)]

    async def download_media(self, media_id: str):
        self.downloads.append(media_id)
        if self.data is None:
            return None
        return self.data, self.mime

    async def _fake_send(self, kind: str, to: str, payload):
        self.sent.append((kind, to, payload))
        return f"wamid.{self.tag}-{len(self.sent)}"

    async def send_text(self, to: str, body: str):
        return await self._fake_send("text", to, body)

    async def send_audio(self, to: str, audio: bytes, mime: str = "audio/ogg; codecs=opus"):
        return await self._fake_send("audio", to, len(audio))

    async def send_template(self, to: str, body_text: str):
        return await self._fake_send("template", to, body_text)


class FakeSpeech:
    """Stands in for SpeechService with configurable STT availability/output."""

    tts_available = False

    def __init__(self, transcript: str = "", *, stt: bool = True, fails: bool = False):
        self.stt_available = stt
        self.transcript = transcript
        self.fails = fails
        self.calls: list[tuple[int, str, str]] = []

    async def transcribe(self, audio: bytes, filename: str = "voice.ogg", mime: str = "audio/ogg") -> str:
        self.calls.append((len(audio), mime, filename))
        if self.fails:
            raise RuntimeError("stt exploded")
        return self.transcript


def _fake_app(settings, session_factory, whatsapp: FakeWhatsApp, speech: FakeSpeech):
    notifier = Notifier(settings, whatsapp, speech)
    brain = Brain(settings, None, speech)
    state = SimpleNamespace(
        settings=settings, session_factory=session_factory,
        whatsapp=whatsapp, speech=speech, notifier=notifier, brain=brain,
    )
    return SimpleNamespace(state=state)


def _voice_event(wa_id: str, msg_id: str, *, media_id: str = "media-1", name: str = "Kabir") -> InboundEvent:
    return InboundEvent(
        wa_id=wa_id, wa_message_id=msg_id, kind="voice", media_id=media_id,
        mime="audio/ogg; codecs=opus", profile_name=name,
    )


async def test_voice_note_is_downloaded_transcribed_and_answered(db, settings, session_factory):
    wa = "919666666601"
    wa_client = FakeWhatsApp(data=b"OggS-real-enough-bytes")
    speech = FakeSpeech("I spent ₹200 on food today")
    app = _fake_app(settings, session_factory, wa_client, speech)

    await wh._process_event(app, _voice_event(wa, "wamid.STT-1", media_id="media-42"))
    assert wa_client.downloads == ["media-42"]
    assert speech.calls == [(len(b"OggS-real-enough-bytes"), "audio/ogg; codecs=opus", "voice.ogg")]

    user = await user_by_wa(db, wa)
    assert user is not None and user.name == "Kabir"
    uid = user.id
    msgs = await messages_for(db, user.id)
    # A first-time sender who jumps straight into a request is onboarded with the default level,
    # then the request itself is handled in the same turn.
    # The whole turn carries the final intent (log_expense), including the onboarding line sent with it.
    assert [(m.direction, m.kind, m.intent) for m in msgs] == [
        ("in", "voice", None), ("out", "text", "log_expense"), ("out", "text", "log_expense"),
    ]

    in_msg, first_out, second_out = msgs
    assert in_msg.body == "I spent ₹200 on food today"  # the transcript is stored as the inbound text
    assert in_msg.mime == "audio/ogg; codecs=opus"
    assert in_msg.wa_message_id == "wamid.STT-1"
    assert in_msg.media_path is not None and in_msg.media_path.startswith("in/") and in_msg.media_path.endswith(".ogg")
    saved = settings.audio_dir / in_msg.media_path
    assert saved.is_file() and saved.read_bytes() == b"OggS-real-enough-bytes"

    assert first_out.body == (
        "No worries — I've set your level to *Intermediate (B1–B2)* for now. "
        "Say _level beginner_ or _level advanced_ anytime to change it."
    )
    assert second_out.body.startswith("✅ *Expense saved*\n*₹200* · Food")
    # A voice note asks for a spoken reply, but TTS is off here so only text goes out — via the live client.
    assert [first_out.wa_message_id, second_out.wa_message_id] == wa_client.sent_ids
    assert [(kind, to) for kind, to, _ in wa_client.sent] == [("text", wa), ("text", wa)]
    exp = (await db.execute(select(Expense).where(Expense.user_id == uid))).scalars().one()
    assert (exp.amount_paise, exp.category) == (20000, "Food")


async def test_voice_note_live_mode_transcript_routes_and_sets_voice(db, settings, session_factory, user_factory):
    wa = "919666666602"
    user = await user_factory(wa_id=wa, name="Meera")
    uid = user.id
    await db.commit()

    wa_client = FakeWhatsApp(data=b"OggS-second")
    speech = FakeSpeech("She don't like tea.")
    app = _fake_app(settings, session_factory, wa_client, speech)

    await wh._process_event(app, _voice_event(wa, "wamid.STT-2", name="Meera"))
    msgs = await messages_for(db, uid)
    assert [(m.direction, m.kind, m.intent) for m in msgs] == [("in", "voice", None), ("out", "text", "tutor")]
    assert msgs[0].body == "She don't like tea." and msgs[0].media_path.endswith(".ogg")
    assert msgs[1].body.startswith("Good try! Here is the corrected sentence:\n*She doesn't like tea.*")
    assert msgs[1].wa_message_id == wa_client.sent_ids[0]

    # The slip was filed with source "voice".
    from app.models import Mistake
    mistake = (await db.execute(select(Mistake).where(Mistake.user_id == uid))).scalars().one()
    assert (mistake.source, mistake.original, mistake.corrected) == ("voice", "She don't", "She doesn't")


async def test_voice_note_detects_temporarily_unavailable_transcription(db, settings, session_factory):
    wa = "919666666607"
    wa_client = FakeWhatsApp(data=b"OggS-quota")
    speech = FakeSpeech(stt=False)
    speech.stt_degraded = True  # configured, but paused after a 429/quota error
    app = _fake_app(settings, session_factory, wa_client, speech)

    await wh._process_event(app, _voice_event(wa, "wamid.STT-6", name="Quota"))
    user = await user_by_wa(db, wa)
    msgs = await messages_for(db, user.id)
    assert [(m.direction, m.kind, m.intent) for m in msgs] == [("in", "voice", None), ("out", "text", "voice_error")]
    assert msgs[1].body == (
        "🎙️ Voice transcription is temporarily unavailable right now — please type your "
        "message and I'll help you as usual."
    )


async def test_voice_note_demo_stt_branch_says_transcription_is_off(db, settings, session_factory):
    wa = "919666666603"
    wa_client = FakeWhatsApp(data=b"OggS-demo")
    speech = FakeSpeech(stt=False)  # transcription not switched on
    app = _fake_app(settings, session_factory, wa_client, speech)

    await wh._process_event(app, _voice_event(wa, "wamid.STT-3"))
    assert wa_client.downloads == ["media-1"]
    assert speech.calls == []  # never attempted

    user = await user_by_wa(db, wa)
    msgs = await messages_for(db, user.id)
    assert [(m.direction, m.kind, m.intent) for m in msgs] == [("in", "voice", None), ("out", "text", "voice_error")]
    in_msg, out_msg = msgs
    assert in_msg.body == "" and in_msg.mime == "audio/ogg; codecs=opus"
    assert in_msg.media_path.startswith("in/") and in_msg.media_path.endswith(".ogg")
    assert (settings.audio_dir / in_msg.media_path).read_bytes() == b"OggS-demo"
    assert out_msg.body == (
        "🎙️ Got your voice note! Voice transcription isn't switched on yet (add an `LLM_API_KEY`), "
        "so please type your message for now."
    )
    # The voice note was still answered as a voice request → the reply went out as text (no TTS) with an id.
    assert out_msg.wa_message_id == wa_client.sent_ids[0]


async def test_voice_note_empty_or_failed_transcription_asks_to_retry(db, settings, session_factory):
    # 1. STT available but returns only whitespace.
    wa1 = "919666666604"
    wa_client = FakeWhatsApp(data=b"OggS-mumble")
    speech = FakeSpeech("   ")
    app = _fake_app(settings, session_factory, wa_client, speech)
    await wh._process_event(app, _voice_event(wa1, "wamid.STT-4A", name="Mumble"))
    user = await user_by_wa(db, wa1)
    msgs = await messages_for(db, user.id)
    assert [(m.direction, m.kind) for m in msgs] == [("in", "voice"), ("out", "text")]
    expected = (
        "🎙️ Sorry, I couldn't make out the words in that voice note. "
        "Could you try once more a little closer to the mic — or type it?"
    )
    assert msgs[0].body == "" and msgs[1].body == expected and msgs[1].intent == "voice_error"
    assert msgs[0].media_path.startswith("in/") and msgs[0].media_path.endswith(".ogg")

    # 2. STT raises → the failure is swallowed and the user gets the same retry prompt.
    wa2 = "919666666605"
    wa_client = FakeWhatsApp(data=b"OggS-boom")
    speech = FakeSpeech(fails=True)
    app = _fake_app(settings, session_factory, wa_client, speech)
    await wh._process_event(app, _voice_event(wa2, "wamid.STT-4B", name="Boom"))
    assert len(speech.calls) == 1
    user = await user_by_wa(db, wa2)
    msgs = await messages_for(db, user.id)
    assert [(m.direction, m.kind) for m in msgs] == [("in", "voice"), ("out", "text")]
    assert msgs[0].body == "" and msgs[1].body == expected and msgs[1].intent == "voice_error"

    # 3. Download failed even though WhatsApp is live.
    wa3 = "919666666606"
    wa_client = FakeWhatsApp(data=None)
    speech = FakeSpeech("never reached")
    app = _fake_app(settings, session_factory, wa_client, speech)
    await wh._process_event(app, _voice_event(wa3, "wamid.STT-5", name="Offline"))
    assert speech.calls == []
    user = await user_by_wa(db, wa3)
    msgs = await messages_for(db, user.id)
    assert [(m.direction, m.kind) for m in msgs] == [("in", "voice"), ("out", "text")]
    assert msgs[0].body == "" and msgs[0].media_path is None and msgs[0].mime == "audio/ogg; codecs=opus"
    assert msgs[1].body == "🎙️ I couldn't download that voice note. Could you send it once more, or type your message?"
    assert msgs[1].intent == "voice_error"
