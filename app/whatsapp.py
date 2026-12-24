"""WhatsApp Cloud API client + webhook parsing/verification.

Docs: https://developers.facebook.com/docs/whatsapp/cloud-api
Only the small subset SAISH needs is implemented: receive text/voice messages,
send text, send voice notes (audio), send an optional template for reminders
outside the 24-hour customer service window, and download media.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.config import Settings

log = logging.getLogger("saish.whatsapp")

GRAPH_BASE = "https://graph.facebook.com"


# ── Webhook payload parsing ────────────────────────────────────────────


@dataclass
class InboundEvent:
    wa_id: str
    wa_message_id: str
    kind: str = "text"  # text | voice | unsupported
    text: str = ""
    media_id: str | None = None
    mime: str | None = None
    timestamp: str | None = None
    profile_name: str | None = None


def parse_webhook(payload: dict[str, Any]) -> list[InboundEvent]:
    """Extract user messages from a WhatsApp webhook payload (statuses are ignored)."""
    events: list[InboundEvent] = []
    if not isinstance(payload, dict):
        return events
    for entry in payload.get("entry") or []:
        for change in (entry or {}).get("changes") or []:
            value = (change or {}).get("value") or {}
            if (change or {}).get("field") not in (None, "messages"):
                continue
            contacts = {c.get("wa_id"): (c.get("profile") or {}).get("name") for c in value.get("contacts") or []}
            for msg in value.get("messages") or []:
                if not isinstance(msg, dict):
                    continue
                wa_id = str(msg.get("from") or "")
                msg_id = str(msg.get("id") or "")
                if not wa_id or not msg_id:
                    continue
                mtype = msg.get("type") or ""
                profile_name = contacts.get(wa_id) or contacts.get(msg.get("from")) or None
                ev = InboundEvent(
                    wa_id=wa_id,
                    wa_message_id=msg_id,
                    timestamp=msg.get("timestamp"),
                    profile_name=profile_name,
                )
                if mtype == "text":
                    ev.kind = "text"
                    ev.text = ((msg.get("text") or {}).get("body") or "").strip()
                elif mtype in ("audio", "voice"):
                    audio = msg.get("audio") or msg.get("voice") or {}
                    ev.kind = "voice"
                    ev.media_id = audio.get("id")
                    ev.mime = audio.get("mime_type") or "audio/ogg"
                elif mtype == "interactive":
                    inter = msg.get("interactive") or {}
                    reply = inter.get("button_reply") or inter.get("list_reply") or {}
                    ev.kind = "text"
                    ev.text = str(reply.get("title") or reply.get("id") or "").strip()
                elif mtype == "button":
                    ev.kind = "text"
                    ev.text = str((msg.get("button") or {}).get("text") or "").strip()
                elif mtype == "image":
                    # Images aren't supported; surface it so the user gets a helpful reply.
                    ev.kind = "unsupported"
                    ev.text = ""
                else:
                    ev.kind = "unsupported"
                    ev.text = ""
                if ev.kind == "text" and not ev.text and mtype in ("text",):
                    continue
                events.append(ev)
    return events


def verify_signature(app_secret: str, raw_body: bytes, signature_header: str | None) -> bool:
    """Validate Meta's X-Hub-Signature-256 header (sha256=<hex>)."""
    if not app_secret:
        return True
    if not signature_header:
        return False
    scheme, sep, provided = signature_header.strip().partition("=")
    if not sep or scheme.lower() != "sha256":
        return False
    expected = hmac.new(app_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, provided.strip().lower())


# ── API client ─────────────────────────────────────────────────────────


class WhatsAppClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @property
    def enabled(self) -> bool:
        return self.settings.whatsapp_live

    def _base(self) -> str:
        return f"{GRAPH_BASE}/{self.settings.whatsapp_api_version}/{self.settings.whatsapp_phone_number_id}"

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.settings.whatsapp_token}"}

    async def _post_message(self, payload: dict[str, Any]) -> str | None:
        if not self.enabled:
            return None
        try:
            async with httpx.AsyncClient(timeout=25.0) as client:
                resp = await client.post(f"{self._base()}/messages", headers=self._headers(), json=payload)
                if resp.status_code >= 400:
                    log.warning("WhatsApp send failed (%s): %s", resp.status_code, resp.text[:400])
                    return None
                data = resp.json()
                msgs = data.get("messages") or []
                return str(msgs[0].get("id")) if msgs else None
        except Exception as exc:  # noqa: BLE001
            log.warning("WhatsApp send error: %s", exc)
            return None

    async def send_text(self, to: str, body: str) -> str | None:
        return await self._post_message({
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "text",
            "text": {"preview_url": False, "body": body[:4096]},
        })

    async def send_audio(self, to: str, audio: bytes, mime: str = "audio/ogg; codecs=opus") -> str | None:
        """Upload an OGG/Opus clip as media and send it as a voice note."""
        if not self.enabled:
            return None
        try:
            async with httpx.AsyncClient(timeout=40.0) as client:
                resp = await client.post(
                    f"{self._base()}/media",
                    headers=self._headers(),
                    data={"messaging_product": "whatsapp", "type": mime},
                    files={"file": ("voice.ogg", audio, mime)},
                )
                if resp.status_code >= 400:
                    log.warning("WhatsApp media upload failed (%s): %s", resp.status_code, resp.text[:400])
                    return None
                media_id = resp.json().get("id")
                if not media_id:
                    return None
            return await self._post_message({
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": to,
                "type": "audio",
                "audio": {"id": media_id},
            })
        except Exception as exc:  # noqa: BLE001
            log.warning("WhatsApp audio send error: %s", exc)
            return None

    async def send_template(self, to: str, body_text: str) -> str | None:
        """Send the configured reminder template with a single body parameter ({{1}})."""
        name = self.settings.whatsapp_reminder_template
        if not name:
            return await self.send_text(to, body_text)
        return await self._post_message({
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "template",
            "template": {
                "name": name,
                "language": {"code": self.settings.whatsapp_template_lang},
                "components": [{
                    "type": "body",
                    "parameters": [{"type": "text", "text": body_text[:1000]}],
                }],
            },
        })

    async def download_media(self, media_id: str) -> tuple[bytes, str] | None:
        """Return (bytes, mime) for a media id from an inbound message."""
        if not self.enabled:
            return None
        try:
            async with httpx.AsyncClient(timeout=40.0, follow_redirects=True) as client:
                meta = await client.get(f"{GRAPH_BASE}/{self.settings.whatsapp_api_version}/{media_id}", headers=self._headers())
                meta.raise_for_status()
                info = meta.json()
                url = info.get("url")
                mime = info.get("mime_type") or "audio/ogg"
                if not url:
                    return None
                resp = await client.get(url, headers=self._headers())
                resp.raise_for_status()
                return resp.content, mime
        except Exception as exc:  # noqa: BLE001
            log.warning("WhatsApp media download error: %s", exc)
            return None
