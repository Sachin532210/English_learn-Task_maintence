"""Test helpers shared by conftest and the test modules.

``tests/`` has no ``__init__.py``; pytest puts this directory on ``sys.path``
when it collects the test modules, so ``from helpers import ...`` works.
"""

from __future__ import annotations

from datetime import date

from app.services import english as english_svc

# Sample answers for walking a lesson in demo mode.
SPEAK_ANSWER = (
    "Yesterday I went to the market with my sister, and we bought fresh vegetables for the whole week."
)


def right_answer(item) -> str:
    p = item.payload or {}
    if item.kind in ("grammar", "vocab"):
        return str(p["answer"])
    if item.kind == "fix":
        return str(p["corrected"])
    if item.kind in ("jumble", "translate"):
        return str(p["target"])
    if item.kind == "sentence":
        return f"I always {p['target']} whenever I get the chance."
    return SPEAK_ANSWER


def wrong_answer(item) -> str:
    p = item.payload or {}
    if item.kind in ("grammar", "vocab"):
        correct = str(p.get("answer", "A")).upper()
        return "B" if correct != "B" else "A"
    if item.kind == "fix":
        return "I don't know"
    if item.kind in ("jumble", "translate"):
        return "This is not the right answer"
    return "ok"


async def walk_plan(session, user, day: date, *, wrong_kinds: tuple[str, ...] = ()):
    """Start the day's lesson, answer every question, return (plan, final result)."""
    plan = await english_svc.ensure_daily_plan(session, user, day)
    first, msg = await english_svc.start_plan(session, user, plan)
    assert first is not None and msg
    last = None
    pending_wrong = set(wrong_kinds)
    guard = 0
    while plan.awaiting_item_id and guard < 40:
        guard += 1
        item = await english_svc.get_item(session, plan.awaiting_item_id)
        assert item is not None and item.status == "pending"
        answer = right_answer(item)
        if item.kind in pending_wrong:
            answer = wrong_answer(item)
            pending_wrong.discard(item.kind)
        last = await english_svc.submit_answer(session, user, plan, item, answer, llm=None, today=day)
        await session.flush()
        if last.plan_completed:
            break
    assert plan.status == "completed", "lesson did not complete"
    return plan, last


class FakeNotifier:
    """Captures outbound sends instead of touching WhatsApp / the database."""

    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send_replies(
        self,
        session,
        user,
        replies,
        *,
        intent=None,
        voice=False,
        template=False,
        latency_ms=None,
        wa_id_override=None,
    ) -> dict:
        self.sent.append({
            "user_id": user.id,
            "wa_id": wa_id_override or user.wa_id,
            "replies": list(replies),
            "intent": intent,
            "voice": voice,
            "template": template,
        })
        return {"messages": [], "audio_path": None}

    @property
    def intents(self) -> list[str | None]:
        return [s["intent"] for s in self.sent]
