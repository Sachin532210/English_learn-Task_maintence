"""English learning engine: daily plans, grading, SRS vocabulary, mistakes, streaks."""

from __future__ import annotations

import random
import re
import zlib
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import native as native_ai
from app.ai.curriculum import LETTERS, get_lesson, lesson_count, next_topic, all_vocab, word_forms
from app.ai.grammar_rules import check_grammar
from app.ai.llm import LLMClient
from app.ai.tutor import (
    format_corrections_block,
    grade_choice,
    grade_sentence,
    grade_speaking,
)
from app.models import LEVEL_LABELS, LEVELS, Mistake, Plan, PlanItem, User, VocabItem
from app.timeutil import ensure_utc, local_now, local_today, to_local, utcnow

KIND_LABEL = {
    "grammar": "Grammar",
    "jumble": "Word order",
    "translate": "Translate",
    "vocab": "Vocabulary",
    "fix": "Fix the mistake",
    "sentence": "Write a sentence",
    "speak": "Speak",
}
KIND_ICON = {
    "grammar": "📘",
    "jumble": "🧩",
    "translate": "🌐",
    "vocab": "📚",
    "fix": "✏️",
    "sentence": "✍️",
    "speak": "🎙️",
}
SKILL_ORDER = ("grammar", "jumble", "translate", "vocab", "fix", "sentence", "speak")

# SuperFluency step tags carried in PlanItem.payload["step"].
KIND_STEP = {
    "grammar": "rule",
    "jumble": "jumble",
    "translate": "translate",
    "vocab": "vocab",
    "fix": "fix",
    "sentence": "sentence",
    "speak": "speak",
}
STEP_LABELS = {
    "rule": "Learn the rule",
    "jumble": "Jumble & listen",
    "translate": "Translate it",
    "vocab": "New words",
    "srs": "Spaced review",
    "fix": "Fix the mistake",
    "sentence": "Build a sentence",
    "speak": "Free speaking",
}

# Spaced-repetition ladder (days between reviews after each correct recall).
SRS_LADDER: tuple[int, ...] = (1, 2, 4, 7, 14, 30, 60, 120)

# Gems & badges.
GEM_PER_CORRECT = 2
GEM_LESSON_BONUS = 5
GEM_PERFECT_BONUS = 3
GEM_REVIEW_BONUS = 3
GEM_ROLEPLAY_TURN = 3
GEM_ROLEPLAY_BONUS = 5

BADGES: tuple[dict[str, str], ...] = (
    {"id": "first_lesson", "label": "First step", "icon": "🌱", "description": "Complete your first daily lesson"},
    {"id": "lesson_10", "label": "Ten lessons strong", "icon": "🎓", "description": "Complete 10 daily lessons"},
    {"id": "streak_3", "label": "3-day streak", "icon": "🔥", "description": "Practise 3 days in a row"},
    {"id": "streak_7", "label": "7-day streak", "icon": "🔥", "description": "Practise 7 days in a row"},
    {"id": "streak_30", "label": "30-day streak", "icon": "🏆", "description": "Practise 30 days in a row"},
    {"id": "words_10", "label": "Word collector", "icon": "📚", "description": "Collect 10 words in your vocabulary bank"},
    {"id": "words_50", "label": "Vocabulary builder", "icon": "📖", "description": "Collect 50 words in your vocabulary bank"},
    {"id": "perfect_lesson", "label": "Perfect round", "icon": "⭐", "description": "Get every question right in a daily lesson"},
    {"id": "roleplay_5", "label": "Conversation pro", "icon": "🎭", "description": "Finish 5 roleplay conversations"},
    {"id": "mistake_fixer", "label": "Mistake fixer", "icon": "🛠️", "description": "Resolve 5 mistakes from your notebook"},
)
_BADGE_BY_ID: dict[str, dict[str, str]] = {b["id"]: b for b in BADGES}


# ── Mistakes ───────────────────────────────────────────────────────────


async def record_mistake(
    session: AsyncSession,
    user_id: int,
    *,
    original: str,
    corrected: str,
    explanation: str = "",
    category: str = "grammar",
    source: str = "chat",
) -> Mistake | None:
    original = (original or "").strip()[:500]
    corrected = (corrected or "").strip()[:500]
    if not original or not corrected or original.lower() == corrected.lower():
        return None
    now = utcnow()
    res = await session.execute(
        select(Mistake).where(
            Mistake.user_id == user_id,
            func.lower(Mistake.original) == original.lower(),
            func.lower(Mistake.corrected) == corrected.lower(),
        )
    )
    existing = res.scalars().first()
    if existing is not None:
        existing.times_seen = (existing.times_seen or 1) + 1
        existing.last_seen_at = now
        existing.source = source
        if existing.status == "resolved":
            existing.status = "open"
            existing.resolved_at = None
        if explanation and not existing.explanation:
            existing.explanation = explanation[:600]
        await session.flush()
        return existing
    mistake = Mistake(
        user_id=user_id,
        category=(category or "grammar")[:24],
        original=original,
        corrected=corrected,
        explanation=(explanation or "")[:600],
        source=source,
        status="open",
        times_seen=1,
        created_at=now,
        last_seen_at=now,
    )
    session.add(mistake)
    await session.flush()
    return mistake


async def record_corrections(
    session: AsyncSession, user_id: int, corrections: list[dict], source: str = "chat"
) -> list[Mistake]:
    out: list[Mistake] = []
    for c in corrections or []:
        m = await record_mistake(
            session, user_id,
            original=c.get("original", ""), corrected=c.get("corrected", ""),
            explanation=c.get("explanation", ""), category=c.get("category", "grammar"), source=source,
        )
        if m is not None:
            out.append(m)
    return out


async def list_mistakes(
    session: AsyncSession, user_id: int, *, status: str | None = None, limit: int | None = None
) -> list[Mistake]:
    stmt = select(Mistake).where(Mistake.user_id == user_id)
    if status:
        stmt = stmt.where(Mistake.status == status)
    stmt = stmt.order_by(
        # open first, then most recently seen
        (Mistake.status != "open"), Mistake.last_seen_at.desc(), Mistake.id.desc()
    )
    if limit:
        stmt = stmt.limit(limit)
    res = await session.execute(stmt)
    return list(res.scalars().all())


async def resolve_mistake(session: AsyncSession, user_id: int, mistake_id: int) -> Mistake | None:
    res = await session.execute(select(Mistake).where(Mistake.id == mistake_id, Mistake.user_id == user_id))
    m = res.scalar_one_or_none()
    if m is None:
        return None
    m.status = "resolved"
    m.resolved_at = utcnow()
    await session.flush()
    return m


def format_mistakes_message(open_mistakes: list[Mistake], resolved_count: int = 0) -> str:
    if not open_mistakes:
        extra = f" You've resolved {resolved_count} so far." if resolved_count else ""
        return "📕 *Your mistakes notebook* is empty — no open mistakes!" + extra + "\n\nKeep chatting in English and I'll flag anything that sounds off."
    lines = [f"📕 *Your mistakes notebook* · {len(open_mistakes)} open", ""]
    for i, m in enumerate(open_mistakes[:10], start=1):
        times = f" (×{m.times_seen})" if m.times_seen and m.times_seen > 1 else ""
        lines.append(f"*{i}.* _{m.original}_ → *{m.corrected}*{times}")
        if m.explanation:
            lines.append(f"    {m.explanation}")
    if len(open_mistakes) > 10:
        lines.append(f"…and {len(open_mistakes) - 10} more in the app.")
    lines.append("")
    lines.append("Say *review* for a quick 3-question drill on them.")
    return "\n".join(lines)


# ── Vocabulary bank & SRS ──────────────────────────────────────────────


async def add_vocab_word(
    session: AsyncSession, user_id: int, *, word: str, meaning: str, example: str, due_on: date
) -> VocabItem:
    word = word.strip()
    res = await session.execute(
        select(VocabItem).where(VocabItem.user_id == user_id, func.lower(VocabItem.word) == word.lower())
    )
    existing = res.scalar_one_or_none()
    if existing is not None:
        return existing
    item = VocabItem(
        user_id=user_id, word=word, meaning=meaning[:240], example=example[:300],
        ease=2.5, interval_days=1, reps=0, lapses=0, due_on=due_on, created_at=utcnow(),
    )
    session.add(item)
    await session.flush()
    return item


async def due_review_words(
    session: AsyncSession, user_id: int, today: date, *, limit: int = 2, exclude: set[str] | None = None
) -> list[VocabItem]:
    exclude_low = {w.lower() for w in (exclude or set())}
    stmt = (
        select(VocabItem)
        .where(VocabItem.user_id == user_id, VocabItem.due_on <= today)
        .order_by(VocabItem.due_on.asc(), VocabItem.id.asc())
    )
    res = await session.execute(stmt)
    out: list[VocabItem] = []
    for item in res.scalars().all():
        if item.word.lower() in exclude_low:
            continue
        out.append(item)
        if len(out) >= limit:
            break
    return out


async def get_vocab_item(session: AsyncSession, user_id: int, word: str) -> VocabItem | None:
    res = await session.execute(
        select(VocabItem).where(VocabItem.user_id == user_id, func.lower(VocabItem.word) == word.lower())
    )
    return res.scalar_one_or_none()


async def apply_vocab_review(session: AsyncSession, item: VocabItem, is_correct: bool, today: date) -> None:
    """Spaced-repetition update on the SuperFluency ladder.

    Correct → climb one rung (1, 2, 4, 7, 14, 30, 60, 120 days).
    Wrong → back to the start of the ladder (reps reset, due tomorrow).
    """
    if is_correct:
        item.ease = min(3.0, round((item.ease or 2.5) + 0.1, 2))
        item.reps = (item.reps or 0) + 1
        item.interval_days = SRS_LADDER[min(item.reps - 1, len(SRS_LADDER) - 1)]
    else:
        item.reps = 0
        item.lapses = (item.lapses or 0) + 1
        item.ease = max(1.3, round((item.ease or 2.5) - 0.2, 2))
        item.interval_days = SRS_LADDER[0]
    item.due_on = today + timedelta(days=item.interval_days)
    item.last_reviewed_on = today
    await session.flush()


def _review_vocab_payload(vocab: VocabItem, today: date) -> dict[str, Any]:
    word = vocab.word
    pool = [w["word"] for w in all_vocab() if w["word"].lower() != word.lower()]
    rng = random.Random(f"review:{word.lower()}:{today.isoformat()}")
    distractors = rng.sample(pool, min(3, len(pool)))
    options = [word] + distractors
    rng.shuffle(options)
    letter = LETTERS[options.index(word)]
    return {
        "source": "review",
        "word": word,
        "question": f"Which word means: “{vocab.meaning}”?",
        "options": options,
        "answer": letter,
        "explanation": f"*{word}* means {vocab.meaning}. Example: _{vocab.example}_",
    }


# ── Plan lifecycle ─────────────────────────────────────────────────────


async def get_plan_for_day(session: AsyncSession, user_id: int, day: date, kind: str = "daily") -> Plan | None:
    res = await session.execute(
        select(Plan).where(Plan.user_id == user_id, Plan.plan_date == day, Plan.kind == kind)
    )
    return res.scalar_one_or_none()


async def get_active_plan(session: AsyncSession, user_id: int) -> Plan | None:
    res = await session.execute(
        select(Plan).where(Plan.user_id == user_id, Plan.status == "active").order_by(Plan.id.desc()).limit(1)
    )
    return res.scalar_one_or_none()


async def get_plan_items(session: AsyncSession, plan_id: int) -> list[PlanItem]:
    res = await session.execute(
        select(PlanItem).where(PlanItem.plan_id == plan_id).order_by(PlanItem.position.asc(), PlanItem.id.asc())
    )
    return list(res.scalars().all())


async def get_item(session: AsyncSession, item_id: int | None) -> PlanItem | None:
    if not item_id:
        return None
    res = await session.execute(select(PlanItem).where(PlanItem.id == item_id))
    return res.scalar_one_or_none()


async def ensure_daily_plan(session: AsyncSession, user: User, day: date) -> Plan:
    """Get (or create in 'ready' state) the user's daily lesson plan for `day`."""
    existing = await get_plan_for_day(session, user.id, day, "daily")
    if existing is not None:
        return existing
    # Number of completed daily lessons decides which lesson in the bank comes next,
    # so an unfinished lesson is offered again the next day.
    res = await session.execute(
        select(func.count(Plan.id)).where(
            Plan.user_id == user.id, Plan.kind == "daily", Plan.status == "completed", Plan.plan_date < day
        )
    )
    prior = int(res.scalar() or 0)
    index = prior % lesson_count(user.level)
    lesson = get_lesson(user.level, index)
    plan = Plan(
        user_id=user.id, plan_date=day, kind="daily", status="ready", lesson_index=index,
        topic=lesson["topic"], level=user.level, created_at=utcnow(),
    )
    session.add(plan)
    await session.flush()
    return plan


async def ensure_review_plan(session: AsyncSession, user: User, day: date) -> Plan | None:
    existing = await get_plan_for_day(session, user.id, day, "review")
    if existing is not None:
        if existing.status == "ready":
            # top up items in case new mistakes were added since it was created
            await _fill_review_items(session, user, existing)
        return existing
    plan = Plan(
        user_id=user.id, plan_date=day, kind="review", status="ready", lesson_index=0,
        topic="Mistake review", level=user.level, created_at=utcnow(),
    )
    session.add(plan)
    await session.flush()
    await _fill_review_items(session, user, plan)
    items = await get_plan_items(session, plan.id)
    if not items:
        await session.delete(plan)
        await session.flush()
        return None
    return plan


async def _fill_review_items(session: AsyncSession, user: User, plan: Plan) -> None:
    items = await get_plan_items(session, plan.id)
    existing_ids = {it.payload.get("mistake_id") for it in items if it.kind == "fix"}
    position = len(items)
    open_mistakes = await list_mistakes(session, user.id, status="open")
    for m in open_mistakes:
        if len(items) >= 3:
            break
        if m.id in existing_ids:
            continue
        position += 1
        items.append(_make_fix_item(user.id, plan.id, position, m, review=True))
    session.add_all([it for it in items if it.id is None])
    await session.flush()


def _make_fix_item(user_id: int, plan_id: int, position: int, m: Mistake, review: bool) -> PlanItem:
    return PlanItem(
        user_id=user_id, plan_id=plan_id, position=position, kind="fix",
        prompt=f"Correct the mistake: {m.original}",
        payload={
            "mistake_id": m.id, "original": m.original, "corrected": m.corrected,
            "explanation": m.explanation, "category": m.category, "review": review, "step": "fix",
        },
        status="pending", attempts=0,
    )


# ── SuperFluency step builders ────────────────────────────────────────


def estimated_minutes(n_items: int) -> int:
    """Rough time estimate shown before a lesson starts."""
    return max(3, int(round(max(1, n_items) * 0.7)))


def build_jumble_payload(lesson: dict[str, Any], seed: str = "") -> dict[str, Any]:
    """Scramble one of the lesson's example sentences for a word-order task."""
    examples = [str(e).strip() for e in (lesson.get("examples") or []) if str(e).strip()]
    if not examples:
        target = f"I always {lesson['sentence']['target']} whenever I get the chance."
        examples = [target]
    key = f"{seed}:{lesson.get('topic', '')}".encode("utf-8")
    target = examples[zlib.crc32(key) % len(examples)]
    words = target.split()
    rng = random.Random(f"jumble:{target.lower()}:{seed}")
    scrambled = list(words)
    for _ in range(10):
        rng.shuffle(scrambled)
        if [w.lower() for w in scrambled] != [w.lower() for w in words]:
            break
    else:
        scrambled = list(reversed(words))
    question = "Rearrange the words into a correct sentence:\n" + " / ".join(scrambled)
    return {
        "step": "jumble",
        "target": target,
        "words": scrambled,
        "question": question,
        "hint": f"The sentence has {len(words)} words and starts with *{words[0]}*.",
        "explanation": f"The correct sentence is: {target}",
    }


async def build_plan_items(session: AsyncSession, user: User, plan: Plan) -> list[PlanItem]:
    """Create the items of a 'ready' plan (idempotent: returns existing items if present)."""
    existing = await get_plan_items(session, plan.id)
    if existing:
        return existing

    items: list[PlanItem] = []
    position = 0

    def add(kind: str, prompt: str, payload: dict[str, Any]) -> None:
        nonlocal position
        position += 1
        items.append(PlanItem(
            user_id=user.id, plan_id=plan.id, position=position, kind=kind, prompt=prompt[:1000],
            payload=payload, status="pending", attempts=0,
        ))

    if plan.kind == "review":
        open_mistakes = await list_mistakes(session, user.id, status="open")
        for m in open_mistakes[:3]:
            payload = {
                "mistake_id": m.id, "original": m.original, "corrected": m.corrected,
                "explanation": m.explanation, "category": m.category, "review": True, "step": "fix",
            }
            add("fix", f"Correct the mistake: {m.original}", payload)
    else:
        # SuperFluency daily lesson:
        #   rule (2 grammar) → jumble → translate → optional fix → vocab (new words)
        #   → spaced review (≤2 due words) → sentence → speak
        lesson = get_lesson(plan.level or user.level, plan.lesson_index)
        g1, g2 = lesson["grammar"][0], lesson["grammar"][1]
        add("grammar", g1["prompt"], {
            "question": g1["prompt"], "options": g1["options"], "answer": g1["answer"],
            "explanation": g1["explanation"], "step": "rule",
            "intro": {"topic": lesson["topic"], "concept": lesson["concept"], "examples": lesson["examples"]},
        })
        add("grammar", g2["prompt"], {
            "question": g2["prompt"], "options": g2["options"], "answer": g2["answer"],
            "explanation": g2["explanation"], "step": "rule",
        })

        # Word order (jumble & listen): scramble a model sentence from the lesson
        jp = build_jumble_payload(lesson, plan.plan_date.isoformat())
        add("jumble", jp["question"], jp)

        # Translate a sentence from the learner's native language into English
        tp = native_ai.translation_item(user.native_language, plan.plan_date.isoformat())
        tp["step"] = "translate"
        add("translate", tp["question"], tp)

        # One open mistake (if any) for a quick daily fix
        open_mistakes = await list_mistakes(session, user.id, status="open", limit=1)
        if open_mistakes:
            m = open_mistakes[0]
            add("fix", f"Correct the mistake: {m.original}", {
                "mistake_id": m.id, "original": m.original, "corrected": m.corrected,
                "explanation": m.explanation, "category": m.category, "review": False, "step": "fix",
            })

        # New words (3) + usage quiz
        words = lesson["vocab"]
        quiz = lesson["vocab_quiz"]
        add("vocab", quiz["prompt"], {
            "source": "lesson", "words": words, "question": quiz["prompt"],
            "options": quiz["options"], "answer": quiz["answer"], "explanation": quiz["explanation"],
            "step": "vocab",
        })

        # Due SRS review words (up to 2), excluding today's new words
        new_words = {w["word"].lower() for w in words}
        due = await due_review_words(session, user.id, plan.plan_date, limit=2, exclude=new_words)
        for vocab in due:
            payload = _review_vocab_payload(vocab, plan.plan_date)
            payload["step"] = "srs"
            add("vocab", payload["question"], payload)

        s = lesson["sentence"]
        add("sentence", s["prompt"], {
            "target": s["target"], "forms": s.get("forms"), "hint": s.get("hint", ""), "step": "sentence",
        })
        sp = lesson["speaking"]
        add("speak", sp["prompt"], {"tip": sp.get("tip", ""), "step": "speak"})

    session.add_all(items)
    await session.flush()
    return items


async def _close_other_active_plans(session: AsyncSession, user_id: int, keep_id: int) -> None:
    res = await session.execute(
        select(Plan).where(Plan.user_id == user_id, Plan.status == "active", Plan.id != keep_id)
    )
    for p in res.scalars().all():
        p.status = "expired"
    await session.flush()


async def start_plan(session: AsyncSession, user: User, plan: Plan) -> tuple[PlanItem | None, str | None]:
    """Activate a plan and deliver the first question. Returns (item, message)."""
    items = await build_plan_items(session, user, plan)
    if not items:
        return None, None
    first = next((it for it in items if it.status == "pending"), None)
    if first is None:
        # Every question was already answered/skipped (e.g. a stale active plan).
        summary = await complete_plan(session, user, plan, items)
        await session.flush()
        return None, summary
    await _close_other_active_plans(session, user.id, plan.id)
    now = utcnow()
    plan.status = "active"
    plan.started_at = plan.started_at or now
    plan.awaiting_item_id = first.id
    await _on_item_delivered(session, user, plan, first)
    await session.flush()
    return first, format_item_message(plan, items, first)


async def _on_item_delivered(session: AsyncSession, user: User, plan: Plan, item: PlanItem) -> None:
    """Side effects that happen when a question is put in front of the learner."""
    if item.kind == "vocab" and item.payload.get("source") == "lesson":
        for w in item.payload.get("words", []):
            await add_vocab_word(
                session, user.id, word=w["word"], meaning=w["meaning"], example=w["example"],
                due_on=plan.plan_date + timedelta(days=1),
            )


# ── Message formatting ─────────────────────────────────────────────────


def _header(plan: Plan, index: int, total: int, kind: str) -> str:
    label = "Mistake review" if plan.kind == "review" else "English practice"
    icon = KIND_ICON.get(kind, "📘")
    return f"{icon} *{label} · {index}/{total} · {KIND_LABEL.get(kind, kind.title())}*"


def _options_block(options: list[str]) -> str:
    return "\n".join(f"{LETTERS[i]}) {opt}" for i, opt in enumerate(options))


def format_item_message(plan: Plan, items: list[PlanItem], item: PlanItem) -> str:
    total = len(items)
    idx = item.position or (items.index(item) + 1)
    p = item.payload or {}
    lines: list[str] = [_header(plan, idx, total, item.kind), ""]

    if item.kind == "grammar":
        intro = p.get("intro")
        if intro:
            lines.append(f"*{intro.get('topic', plan.topic)}*")
            lines.append(intro.get("concept", ""))
            examples = intro.get("examples") or []
            if examples:
                lines.append("")
                lines.append("_Examples:_")
                for ex in examples:
                    lines.append(f"• {ex}")
            lines.append("")
            lines.append("— — —")
            lines.append("")
        lines.append(f"✏️ {p.get('question', item.prompt)}")
        lines.append("")
        lines.append(_options_block(p.get("options", [])))
        lines.append("")
        lines.append("Reply with *A, B, C or D*.")
        return "\n".join(lines).strip()

    if item.kind == "vocab":
        if p.get("source") == "review":
            lines.append("🔁 *Quick review* — let's keep this word in memory.")
            lines.append("")
            lines.append(p.get("question", item.prompt))
            lines.append("")
            lines.append(_options_block(p.get("options", [])))
            lines.append("")
            lines.append("Reply with *A, B, C or D*.")
            return "\n".join(lines).strip()
        lines.append("*New words*")
        for w in p.get("words", []):
            lines.append(f"• *{w['word']}* — {w['meaning']}")
            lines.append(f"    _{w['example']}_")
        lines.append("")
        lines.append("— — —")
        lines.append("")
        lines.append(f"👉 {p.get('question', item.prompt)}")
        lines.append("")
        lines.append(_options_block(p.get("options", [])))
        lines.append("")
        lines.append("Reply with *A, B, C or D*.")
        return "\n".join(lines).strip()

    if item.kind == "jumble":
        lines.append("🧩 *Rearrange the words to make a correct sentence:*")
        lines.append("")
        lines.append("  ".join(p.get("words", [])))
        lines.append("")
        lines.append("_Type the full sentence in the correct order._")
        return "\n".join(lines).strip()

    if item.kind == "translate":
        lines.append(str(p.get("question", item.prompt)))
        hint = p.get("hint")
        if hint:
            lines.append("")
            lines.append(f"_Hint: {hint}_")
        lines.append("")
        lines.append("_Type your English translation in the chat._")
        return "\n".join(lines).strip()

    if item.kind == "fix":
        lines.append(f"You wrote: _{p.get('original', '')}_")
        lines.append("")
        if p.get("review"):
            lines.append("Write the corrected version.")
        else:
            lines.append("Write the correct form to fix this mistake.")
        lines.append("")
        lines.append("_Type your answer (no options this time)._")
        return "\n".join(lines).strip()

    if item.kind == "sentence":
        lines.append(item.prompt)
        hint = p.get("hint")
        if hint:
            lines.append("")
            lines.append(f"_Hint: {hint}_")
        lines.append("")
        lines.append("Type your sentence in the chat.")
        return "\n".join(lines).strip()

    if item.kind == "speak":
        lines.append(item.prompt)
        tip = p.get("tip")
        if tip:
            lines.append("")
            lines.append(f"_Tip: {tip}_")
        lines.append("")
        lines.append("Send a *voice note* with your answer, or type it if you prefer.")
        return "\n".join(lines).strip()

    lines.append(item.prompt)
    return "\n".join(lines).strip()


def format_hint(item: PlanItem) -> str:
    p = item.payload or {}
    if item.kind in ("grammar", "vocab") and p.get("options"):
        options = p["options"]
        answer = p.get("answer", "A")
        wrong_letters = [l for l in LETTERS[: len(options)] if l != answer]
        drop = wrong_letters[(item.attempts or 0) % len(wrong_letters)] if wrong_letters else None
        if drop:
            idx = LETTERS.index(drop)
            return f"💡 *Hint:* it's not {drop}) {options[idx]}. You've got {len(options) - 1} options left — pick one!"
        return "💡 *Hint:* think about the grammar rule from the mini lesson."
    if item.kind == "jumble":
        hint = p.get("hint") or "Start with the subject, then the verb, then the rest."
        return f"💡 *Hint:* {hint}"
    if item.kind == "translate":
        hint = p.get("hint") or "Keep it simple: subject + verb + object."
        return f"💡 *Hint:* {hint}"
    if item.kind == "fix":
        corrected = str(p.get("corrected", ""))
        explanation = p.get("explanation") or ""
        if corrected:
            first = corrected[0]
            return f"💡 *Hint:* the answer starts with *{first}* and has {len(corrected)} characters. {explanation}".strip()
    if item.kind == "sentence":
        target = p.get("target", "the word")
        hint = p.get("hint") or f"Keep it simple: subject + verb + object, and include '{target}'."
        return f"💡 *Hint:* {hint}"
    if item.kind == "speak":
        tip = p.get("tip") or "Speak in full sentences — 3 or 4 is plenty."
        return f"💡 *Hint:* {tip}"
    return "💡 *Hint:* take it one step at a time — you've got this."


# ── Grading ────────────────────────────────────────────────────────────


def _normalize_text(s: str) -> str:
    s = (s or "").strip().lower()
    s = s.replace("’", "'").replace("“", '"').replace("”", '"')
    s = re.sub(r"\s+", " ", s)
    return s.strip(" .!?\"'")


def _normalize_answer(s: str) -> str:
    """Lenient normaliser for jumble/translate answers (case, punctuation, contractions)."""
    s = (s or "").strip().lower().replace("’", "'")
    for a, b in (
        ("i'm", "i am"), ("i'd", "i would"), ("i'll", "i will"), ("i've", "i have"),
        ("it's", "it is"), ("that's", "that is"), ("can't", "cannot"), ("don't", "do not"),
        ("doesn't", "does not"), ("didn't", "did not"), ("isn't", "is not"), ("aren't", "are not"),
        ("won't", "will not"), ("let's", "let us"), ("couldn't", "could not"), ("shouldn't", "should not"),
    ):
        s = re.sub(rf"(?<![\w]){re.escape(a)}(?![\w])", b, s)
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _translate_variants(payload: dict[str, Any]) -> list[str]:
    raw = [str(payload.get("target", ""))] + [str(a) for a in payload.get("alternatives", [])]
    return [_normalize_answer(v) for v in raw if v]


def answer_matches(item: PlanItem, answer: str) -> bool:
    """True when `answer` is a real attempt at a jumble/translate item (not a question)."""
    p = item.payload or {}
    if item.kind == "jumble":
        return _normalize_answer(answer) == _normalize_answer(str(p.get("target", "")))
    if item.kind == "translate":
        return _normalize_answer(answer) in _translate_variants(p)
    return False


def grade_jumble(payload: dict[str, Any], answer: str) -> tuple[bool, str]:
    target = str(payload.get("target", ""))
    explanation = payload.get("explanation") or ""
    if not _normalize_answer(answer):
        return False, "I didn't catch an answer — type the full sentence."
    if _normalize_answer(answer) == _normalize_answer(target):
        msg = "Correct! That's the right word order."
        if explanation:
            msg += f"\n_{explanation}_"
        return True, msg
    msg = f"Not quite — the correct order is: *{target}*"
    if explanation:
        msg += f"\n_{explanation}_"
    return False, msg


def grade_translate(payload: dict[str, Any], answer: str) -> tuple[bool, str]:
    target = str(payload.get("target", ""))
    explanation = payload.get("explanation") or ""
    given = _normalize_answer(answer)
    if not given:
        return False, "I didn't catch an answer — type your English translation."
    if given in _translate_variants(payload):
        msg = "Correct! That's a natural English translation."
        if explanation:
            msg += f"\n_{explanation}_"
        return True, msg
    msg = f"Not quite — a natural translation is: *{target}*"
    if explanation:
        msg += f"\n_{explanation}_"
    return False, msg


def grade_fix(payload: dict[str, Any], answer: str) -> tuple[bool, str]:
    target = _normalize_text(payload.get("corrected", ""))
    wrong = _normalize_text(payload.get("original", ""))
    given = _normalize_text(answer)
    explanation = payload.get("explanation") or ""
    if not given:
        return False, "I didn't catch an answer — write the corrected form."
    if target and (given == target or re.fullmatch(rf"(?:the\s+)?(?:correct\s+)?(?:answer\s+is\s+)?{re.escape(target)}", given)):
        msg = "Correct! That's exactly right."
        if explanation:
            msg += f"\n_{explanation}_"
        return True, msg
    # a full sentence that contains the fix and no longer contains the mistake
    if target and re.search(rf"(?<![\w]){re.escape(target)}(?![\w])", given):
        if not wrong or not re.search(rf"(?<![\w]){re.escape(wrong)}(?![\w])", given):
            msg = f"Correct! *{payload.get('corrected', '')}* is the right form."
            if explanation:
                msg += f"\n_{explanation}_"
            return True, msg
    msg = f"Not quite — the correct form is *{payload.get('corrected', '')}*."
    if explanation:
        msg += f"\n_{explanation}_"
    return False, msg


def _merge_corrections(primary: list[dict], secondary: list[dict]) -> list[dict]:
    seen: set[tuple[str, str]] = set()
    out: list[dict] = []
    for c in list(primary or []) + list(secondary or []):
        original = str(c.get("original", "")).strip()
        corrected = str(c.get("corrected", "")).strip()
        if not original or not corrected or original.lower() == corrected.lower():
            continue
        key = (original.lower(), corrected.lower())
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "original": original, "corrected": corrected,
            "category": c.get("category", "grammar"), "explanation": c.get("explanation", ""),
        })
    return out


@dataclass
class SubmissionResult:
    reply: str
    understood: bool = True
    is_correct: bool | None = None
    plan_completed: bool = False
    next_item: PlanItem | None = None
    next_message: str | None = None
    # data for API / tests
    item_id: int | None = None
    score: float | None = None


def _choice_feedback(payload: dict[str, Any], is_correct: bool, explanation: str) -> str:
    options = payload.get("options", [])
    answer = str(payload.get("answer", "A")).upper()
    idx = LETTERS.index(answer) if answer in LETTERS else -1
    right = options[idx] if 0 <= idx < len(options) else ""
    if is_correct:
        return f"✅ *Correct!* {explanation}".strip()
    return f"❌ *Not quite.* The answer is *{answer}) {right}*.\n_{explanation}_"


async def submit_answer(
    session: AsyncSession,
    user: User,
    plan: Plan,
    item: PlanItem,
    answer: str,
    *,
    llm: LLMClient | None = None,
    source: str = "text",
    today: date | None = None,
) -> SubmissionResult:
    """Grade `answer` for `item`, advance the plan, and build the reply text(s)."""
    answer = (answer or "").strip()
    items = await get_plan_items(session, plan.id)
    today = today or local_today(user.timezone)
    now = utcnow()
    p = item.payload or {}

    is_correct: bool | None = None
    score: float | None = None
    raw_feedback = ""
    corrections: list[dict] = []

    if item.kind in ("grammar", "vocab"):
        options = p.get("options", [])
        correct_letter = str(p.get("answer", "A")).upper()
        ok, understood, _ = grade_choice(answer, correct_letter, options, p.get("explanation", ""))
        if not understood:
            item.attempts = (item.attempts or 0) + 1
            if item.attempts < 2:
                item.user_answer = answer[:1000]
                await session.flush()
                return SubmissionResult(
                    reply="🤔 I didn't quite catch that. Reply with just the letter — *A, B, C or D* — or type the full option.",
                    understood=False, next_item=item, item_id=item.id,
                )
            # second unclear attempt: reveal the answer and count it as wrong
            ok = False
        is_correct = ok
        score = 1.0 if ok else 0.0
        raw_feedback = _choice_feedback(p, ok, p.get("explanation", ""))
        if item.kind == "vocab" and p.get("source") == "review" and p.get("word"):
            vocab = await get_vocab_item(session, user.id, p["word"])
            if vocab is not None:
                await apply_vocab_review(session, vocab, bool(ok), today)
    elif item.kind == "jumble":
        ok, fb = grade_jumble(p, answer)
        is_correct = ok
        score = 1.0 if ok else 0.0
        raw_feedback = ("✅ " if ok else "❌ ") + fb
    elif item.kind == "translate":
        ok, fb = grade_translate(p, answer)
        is_correct = ok
        score = 1.0 if ok else 0.0
        raw_feedback = ("✅ " if ok else "❌ ") + fb
    elif item.kind == "fix":
        ok, fb = grade_fix(p, answer)
        is_correct = ok
        score = 1.0 if ok else 0.0
        raw_feedback = ("✅ " if ok else "❌ ") + fb
        mistake = None
        if p.get("mistake_id"):
            mistake = await _get_mistake(session, user.id, int(p["mistake_id"]))
        if mistake is not None:
            mistake.last_seen_at = now
            if ok:
                mistake.status = "resolved"
                mistake.resolved_at = now
            else:
                mistake.times_seen = (mistake.times_seen or 1) + 1
                if mistake.status == "resolved":
                    mistake.status = "open"
                    mistake.resolved_at = None
    elif item.kind == "sentence":
        target = p.get("target", "")
        graded = await grade_sentence(llm, item.prompt, answer, target, p.get("forms"))
        _, rule_raw = check_grammar(answer)
        rule_corr = [
            {"original": c.original, "corrected": c.corrected, "category": c.category, "explanation": c.explanation}
            for c in rule_raw
        ]
        corrections = _merge_corrections(graded.corrections, rule_corr)
        is_correct = graded.is_correct
        score = round(graded.score, 2)
        raw_feedback = ("✅ " if is_correct else "❌ ") + graded.feedback
        block = format_corrections_block(corrections)
        if block:
            raw_feedback += "\n\n" + block
        if corrections:
            item.payload = {**p, "corrections": corrections[:8]}
    elif item.kind == "speak":
        graded = await grade_speaking(llm, item.prompt, answer, p.get("tip", ""))
        _, rule_raw = check_grammar(answer)
        rule_corr = [
            {"original": c.original, "corrected": c.corrected, "category": c.category, "explanation": c.explanation}
            for c in rule_raw
        ]
        corrections = _merge_corrections(graded.corrections, rule_corr)
        is_correct = graded.is_correct
        score = round(graded.score, 2)
        raw_feedback = ("✅ " if is_correct else "❌ ") + graded.feedback
        block = format_corrections_block(corrections)
        if block:
            raw_feedback += "\n\n" + block
        if corrections:
            item.payload = {**p, "corrections": corrections[:8]}
    else:
        raw_feedback = "I'm not sure how to grade that one — let's move on."
        is_correct = False
        score = 0.0

    # Persist the graded item
    item.user_answer = answer[:4000]
    item.is_correct = bool(is_correct)
    item.score = float(score if score is not None else 0.0)
    item.feedback = raw_feedback
    item.status = "done"
    item.completed_at = now
    if is_correct:
        user.gems = (user.gems or 0) + GEM_PER_CORRECT
    if corrections:
        await record_corrections(session, user.id, corrections, source="voice" if source == "voice" else "lesson")
    await session.flush()

    # What's next?
    remaining = [it for it in items if it.status == "pending"]
    if not remaining:
        summary = await complete_plan(session, user, plan, items)
        plan.awaiting_item_id = None
        await session.flush()
        return SubmissionResult(
            reply=raw_feedback + "\n\n" + summary, understood=True, is_correct=is_correct,
            plan_completed=True, next_item=None, next_message=None, item_id=item.id, score=item.score,
        )

    nxt = remaining[0]
    plan.awaiting_item_id = nxt.id
    await _on_item_delivered(session, user, plan, nxt)
    await session.flush()
    return SubmissionResult(
        reply=raw_feedback, understood=True, is_correct=is_correct, plan_completed=False,
        next_item=nxt, next_message=format_item_message(plan, items, nxt), item_id=item.id, score=item.score,
    )


async def _get_mistake(session: AsyncSession, user_id: int, mistake_id: int) -> Mistake | None:
    res = await session.execute(select(Mistake).where(Mistake.id == mistake_id, Mistake.user_id == user_id))
    return res.scalar_one_or_none()


async def skip_current(session: AsyncSession, user: User, plan: Plan, llm: LLMClient | None = None) -> SubmissionResult:
    """Skip the question currently awaiting an answer."""
    items = await get_plan_items(session, plan.id)
    current = next((it for it in items if it.id == plan.awaiting_item_id), None)
    if current is None:
        current = next((it for it in items if it.status == "pending"), None)
    if current is None:
        summary = await complete_plan(session, user, plan, items)
        return SubmissionResult(reply=summary, plan_completed=True)
    now = utcnow()
    current.status = "skipped"
    current.completed_at = now
    current.feedback = "Skipped."
    await session.flush()
    remaining = [it for it in items if it.status == "pending"]
    if not remaining:
        summary = await complete_plan(session, user, plan, items)
        plan.awaiting_item_id = None
        await session.flush()
        return SubmissionResult(reply="⏭️ Skipped.\n\n" + summary, plan_completed=True)
    nxt = remaining[0]
    plan.awaiting_item_id = nxt.id
    await _on_item_delivered(session, user, plan, nxt)
    await session.flush()
    return SubmissionResult(
        reply="⏭️ No problem — skipped.", next_item=nxt, next_message=format_item_message(plan, items, nxt),
    )


# ── Completion, streaks, summaries ─────────────────────────────────────


def live_streak(user: User, today: date) -> int:
    """The streak as it should be *shown* on `today`.

    `user.streak` only changes when a lesson is completed, so a run that ended
    more than a day ago must read as 0 even though the counter still remembers
    it (it is reset on the next completion via `_update_streak`).
    """
    streak = user.streak or 0
    last = user.last_lesson_date
    if streak and last is not None and (today - last).days > 1:
        return 0
    return streak


def _update_streak(user: User, day: date) -> None:
    last = user.last_lesson_date
    if last == day:
        return
    if last is not None and (day - last).days == 1:
        user.streak = (user.streak or 0) + 1
    else:
        user.streak = 1
    user.longest_streak = max(user.longest_streak or 0, user.streak)
    user.last_lesson_date = day
    user.lessons_completed = (user.lessons_completed or 0) + 1


def _skill_tip(stats: dict[str, tuple[int, int]]) -> str:
    tips = {
        "grammar": "Re-read the mini lesson before each grammar question — the rule is always right there. Try *review* for extra practice.",
        "jumble": "Find the subject and the verb first, then add the time or place. English word order is subject → verb → object.",
        "translate": "Translate the meaning, not the words. Think of the simplest English sentence that says the same thing.",
        "vocab": "Use each new word in one sentence of your own today. Words stick when you use them, not just when you read them.",
        "fix": "Before sending, read your sentence once and check the verb — tense and subject-verb agreement cause most slips.",
        "sentence": "Keep sentences short and clear: subject + verb + object. Then add one detail if you want.",
        "speak": "Record a 20-second voice note about your day. Fluency comes from speaking daily, not from being perfect.",
    }
    worst_kind, worst_ratio = None, 2.0
    for kind, (correct, total) in stats.items():
        if total <= 0:
            continue
        ratio = correct / total
        if ratio < worst_ratio:
            worst_kind, worst_ratio = kind, ratio
    if worst_kind is None:
        return "Great start — come back tomorrow to keep your streak alive!"
    if worst_ratio >= 1.0:
        return "Perfect round! If you want a challenge, say *level advanced* — or say *review* to lock in your mistakes."
    return tips.get(worst_kind, tips["grammar"])


# ── Gems & badges ─────────────────────────────────────────────────────


def _badge_public(b: dict[str, str]) -> dict[str, str]:
    return {"id": b["id"], "label": b["label"], "icon": b["icon"], "description": b["description"]}


async def award_badges(session: AsyncSession, user: User) -> list[dict[str, str]]:
    """Append any newly earned badge ids to ``user.badges`` and return them."""
    owned = [str(b) for b in (user.badges or [])]
    earned = set(owned)
    new: list[dict[str, str]] = []

    def grant(badge_id: str) -> None:
        if badge_id in earned:
            return
        b = _BADGE_BY_ID.get(badge_id)
        if b is None:
            return
        earned.add(badge_id)
        owned.append(badge_id)
        new.append(_badge_public(b))

    lessons_done = user.lessons_completed or 0
    best_streak = max(user.longest_streak or 0, user.streak or 0)
    ctx = user.context or {}
    roleplay_done = int(ctx.get("roleplay_completed") or 0)

    if lessons_done >= 1:
        grant("first_lesson")
    if lessons_done >= 10:
        grant("lesson_10")
    if best_streak >= 3:
        grant("streak_3")
    if best_streak >= 7:
        grant("streak_7")
    if best_streak >= 30:
        grant("streak_30")
    if roleplay_done >= 5:
        grant("roleplay_5")

    if not {"words_10", "words_50"} <= earned:
        vocab_total = int((await session.execute(
            select(func.count(VocabItem.id)).where(VocabItem.user_id == user.id)
        )).scalar() or 0)
        if vocab_total >= 10:
            grant("words_10")
        if vocab_total >= 50:
            grant("words_50")
    if "perfect_lesson" not in earned:
        # A daily lesson where every graded item was correct and nothing was skipped.
        done_count = func.sum(case((PlanItem.status == "done", 1), else_=0))
        res = await session.execute(
            select(Plan.id)
            .join(PlanItem, PlanItem.plan_id == Plan.id)
            .where(Plan.user_id == user.id, Plan.kind == "daily", Plan.status == "completed")
            .group_by(Plan.id)
            .having(func.sum(case((PlanItem.status != "done", 1), else_=0)) == 0)
            .having(done_count > 0)
            .having(func.sum(case((PlanItem.is_correct.is_(True), 1), else_=0)) == done_count)
            .limit(1)
        )
        if res.scalar_one_or_none() is not None:
            grant("perfect_lesson")
    if "mistake_fixer" not in earned:
        resolved = int((await session.execute(
            select(func.count(Mistake.id)).where(Mistake.user_id == user.id, Mistake.status == "resolved")
        )).scalar() or 0)
        if resolved >= 5:
            grant("mistake_fixer")

    if new:
        user.badges = owned
        await session.flush()
    return new


# ── Speaking report ───────────────────────────────────────────────────


def _pct_for(graded: list[PlanItem], kinds: tuple[str, ...]) -> int | None:
    subset = [it for it in graded if it.kind in kinds]
    if not subset:
        return None
    return int(round(100.0 * sum(float(it.score or 0.0) for it in subset) / len(subset)))


def build_speaking_report(
    user: User,
    plan: Plan,
    items: list[PlanItem],
    skill_stats: dict[str, tuple[int, int]],
    graded: list[PlanItem],
    correct_total: int,
) -> dict[str, Any]:
    """Build the per-plan report stored in ``Plan.report``."""
    score = int(round(plan.score or 0.0))
    spoken = [it for it in graded if it.kind in ("sentence", "speak")]
    words_spoken = sum(len((it.user_answer or "").split()) for it in spoken)
    fluency = _pct_for(graded, ("speak", "sentence"))
    grammar = _pct_for(graded, ("grammar", "jumble", "fix"))
    vocabulary = _pct_for(graded, ("vocab", "translate"))
    if fluency is None:
        fluency = score
    if grammar is None:
        grammar = score
    if vocabulary is None:
        vocabulary = score

    skipped = sum(1 for it in items if it.status == "skipped")
    perfect = bool(graded) and correct_total == len(graded) and skipped == 0

    strengths: list[str] = []
    for kind in SKILL_ORDER:
        c, t = skill_stats.get(kind, (0, 0))
        if t and c / t >= 0.8:
            strengths.append(f"{KIND_LABEL.get(kind, kind.title())}: {c}/{t} correct")
    if perfect:
        strengths.append("Perfect accuracy — every answer right!")
    if words_spoken >= 15:
        strengths.append(f"You used {words_spoken} English words in your own answers")
    if not strengths:
        strengths.append("You finished the whole lesson — consistency is the real win")

    worst: tuple[str, int, int] | None = None
    for kind, (c, t) in skill_stats.items():
        if t and (worst is None or c / t < worst[1] / worst[2]):
            worst = (kind, c, t)
    focus: list[str] = []
    if worst is not None and worst[1] < worst[2]:
        focus.append(f"{KIND_LABEL.get(worst[0], worst[0])}: {worst[1]}/{worst[2]} — practise this a little more.")
        focus.append(_skill_tip({worst[0]: (worst[1], worst[2])}))
    else:
        focus.append("Keep this accuracy going — try a roleplay or a harder level to stretch yourself.")

    corrections: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for it in items:
        for c in (it.payload or {}).get("corrections", []) or []:
            orig = str(c.get("original", "")).strip()
            corr = str(c.get("corrected", "")).strip()
            if not orig or not corr or orig.lower() == corr.lower():
                continue
            key = (orig.lower(), corr.lower())
            if key in seen:
                continue
            seen.add(key)
            corrections.append({
                "original": orig, "corrected": corr,
                "explanation": str(c.get("explanation", "") or ""),
            })

    if plan.kind == "review":
        nxt = next_topic(user.level, user.lessons_completed or 0)
        next_steps = [
            f"Next daily lesson: *{nxt}* — say *start lesson*.",
            "Try *roleplay* to practise a real-life conversation.",
        ]
    else:
        nxt = next_topic(plan.level or user.level, plan.lesson_index + 1)
        next_steps = [
            f"Tomorrow: *{nxt}* — say *start lesson* when you're ready.",
            "Try *roleplay* to practise a real-life conversation.",
        ]
        if corrections:
            next_steps.append("Say *mistakes* to review your notebook.")
        else:
            next_steps.append("Say *review* to drill any open mistakes.")

    return {
        "plan_id": plan.id,
        "date": plan.plan_date.isoformat(),
        "topic": plan.topic,
        "kind": plan.kind,
        "level": plan.level,
        "score": score,
        "items_done": len(graded),
        "items_total": len(items),
        "words_spoken": words_spoken,
        "fluency": fluency,
        "grammar": grammar,
        "vocabulary": vocabulary,
        "strengths": strengths,
        "focus": focus,
        "corrections": corrections[:8],
        "next_steps": next_steps,
        "created_at": utcnow().isoformat(),
    }


def format_speaking_report(report: dict[str, Any]) -> str:
    lines = [f"🗣️ *Speaking report · {report.get('topic', 'Today')}*", ""]
    lines.append(f"*Score:* {report.get('score', 0)}% · *Words used:* {report.get('words_spoken', 0)}")
    lines.append(
        f"*Fluency:* {report.get('fluency', 0)}% · *Grammar:* {report.get('grammar', 0)}% · "
        f"*Vocabulary:* {report.get('vocabulary', 0)}%"
    )
    if report.get("strengths"):
        lines.append("")
        lines.append("✅ *What went well*")
        for s in report["strengths"]:
            lines.append(f"• {s}")
    if report.get("focus"):
        lines.append("")
        lines.append("🎯 *Focus next*")
        for s in report["focus"]:
            lines.append(f"• {s}")
    corr = report.get("corrections") or []
    if corr:
        lines.append("")
        lines.append("✏️ *Corrections*")
        for c in corr[:6]:
            lines.append(f"• _{c.get('original', '')}_ → *{c.get('corrected', '')}*")
            if c.get("explanation"):
                lines.append(f"    {c['explanation']}")
    if report.get("next_steps"):
        lines.append("")
        lines.append("👉 *Next steps*")
        for s in report["next_steps"]:
            lines.append(f"• {s}")
    return "\n".join(lines)


async def latest_report_plan(session: AsyncSession, user_id: int) -> Plan | None:
    res = await session.execute(
        select(Plan)
        .where(Plan.user_id == user_id, Plan.status == "completed", Plan.report.is_not(None))
        .order_by(Plan.completed_at.desc(), Plan.id.desc())
        .limit(1)
    )
    return res.scalars().first()


async def format_latest_report_message(session: AsyncSession, user: User) -> str:
    plan = await latest_report_plan(session, user.id)
    if plan is None or not plan.report:
        return (
            "🗣️ *No speaking report yet.*\n\n"
            "Finish today's lesson and I'll score your fluency, grammar and vocabulary — "
            "then say *report* anytime to see your latest speaking report."
        )
    return format_speaking_report(plan.report)


async def complete_plan(session: AsyncSession, user: User, plan: Plan, items: list[PlanItem] | None = None) -> str:
    """Finalise a plan, update streak/score, save the speaking report, award gems/badges."""
    items = items if items is not None else await get_plan_items(session, plan.id)
    now = utcnow()
    already_completed = plan.status == "completed"
    graded = [it for it in items if it.status == "done" and it.score is not None]
    correct_total = sum(1 for it in graded if it.is_correct)
    plan.score = round(100.0 * sum(it.score or 0.0 for it in graded) / len(graded), 1) if graded else 0.0
    plan.status = "completed"
    plan.completed_at = plan.completed_at or now
    plan.awaiting_item_id = None

    skill_stats: dict[str, tuple[int, int]] = {}
    for it in graded:
        c, t = skill_stats.get(it.kind, (0, 0))
        skill_stats[it.kind] = (c + (1 if it.is_correct else 0), t + 1)

    if plan.kind == "daily":
        _update_streak(user, plan.plan_date)
    await session.flush()

    # Gems: per-correct gems were added as each item was graded; add the bonus now.
    bonus = 0
    if graded and not already_completed:
        if plan.kind == "daily":
            bonus = GEM_LESSON_BONUS
            skipped_check = sum(1 for it in items if it.status == "skipped")
            if correct_total == len(graded) and skipped_check == 0:
                bonus += GEM_PERFECT_BONUS
        else:
            bonus = GEM_REVIEW_BONUS
    if not already_completed:
        user.gems = (user.gems or 0) + bonus
    earned_this_plan = correct_total * GEM_PER_CORRECT + bonus

    # Save the speaking report for this plan.
    if not already_completed or plan.report is None:
        plan.report = build_speaking_report(user, plan, items, skill_stats, graded, correct_total)
        await session.flush()
    new_badges = await award_badges(session, user) if not already_completed else []

    is_review = plan.kind == "review"
    lines = [
        "🎉 *Mistake review complete!*" if is_review else "🎉 *Today's lesson is complete!*",
        "",
    ]
    if not is_review:
        lines.append(f"*{plan.topic}*")
    skipped_n = sum(1 for it in items if it.status == "skipped")
    score_line = f"Score: *{int(round(plan.score or 0))}%* · {correct_total}/{len(graded)} correct"
    if skipped_n:
        score_line += f" · {skipped_n} skipped"
    lines.append(score_line)
    if skill_stats:
        lines.append("")
        for kind in SKILL_ORDER:
            if kind not in skill_stats:
                continue
            c, t = skill_stats[kind]
            icon = "✅" if c == t else ("🟡" if c > 0 else "🔴")
            lines.append(f"{icon} {KIND_LABEL[kind]} {c}/{t}")
    lines.append("")
    if plan.kind == "daily":
        streak_txt = f"🔥 Streak: *{user.streak} day{'s' if user.streak != 1 else ''}*"
        if (user.longest_streak or 0) > (user.streak or 0):
            streak_txt += f" · best: {user.longest_streak}"
        lines.append(streak_txt)
    lines.append(f"💎 Gems earned: *+{earned_this_plan}* · total {user.gems}")
    lines.append(f"💡 {_skill_tip(skill_stats)}")
    for b in new_badges:
        lines.append(f"🏅 *New badge unlocked:* {b['icon']} {b['label']} — {b['description']}")
    if not is_review:
        nxt = next_topic(plan.level or user.level, plan.lesson_index + 1)
        lines.append("")
        lines.append("🗣️ Say *report* to see your speaking report.")
        lines.append(f"Next up: *{nxt}*")
    return "\n".join(lines)


async def format_progress_message(session: AsyncSession, user: User, today: date, tz_name: str) -> str:
    stats = await progress_overview(session, user, today, tz_name)
    s = stats["summary"]
    lines = ["📈 *Your English progress*", ""]
    lines.append(f"*Level:* {LEVEL_LABELS.get(user.level, user.level)}")
    lines.append(f"🔥 *Streak:* {stats['streak']} day{'s' if stats['streak'] != 1 else ''} (best {stats['longest_streak']})")
    lines.append(f"🎓 Lessons completed: *{stats['lessons_completed']}*")
    owned = [b for b in stats["badges"] if b["earned"]]
    lines.append(f"💎 Gems: *{stats['gems']}* · 🏅 Badges: *{len(owned)}/{len(stats['badges'])}*")
    if owned:
        lines.append("🏅 " + " ".join(f"{b['icon']} {b['label']}" for b in owned))
    lines.append(f"🌐 Explanations in: {stats['native_language_label']}")
    lines.append("")
    if stats["trend"]:
        lines.append("*Recent lessons*")
        for pt in stats["trend"][-5:]:
            label = pt["label"]
            lines.append(f"• {label} — *{int(round(pt['score']))}%*" + (f" · {pt['topic']}" if pt.get("topic") else ""))
        lines.append("")
    if s["total"]:
        lines.append("*Skill accuracy*")
        for skill in sorted(s["skills"], key=lambda k: SKILL_ORDER.index(k["kind"]) if k["kind"] in SKILL_ORDER else 99):
            if not skill["total"]:
                continue
            lines.append(f"• {KIND_LABEL.get(skill['kind'], skill['kind'])} — *{int(round(skill['accuracy']))}%* ({skill['correct']}/{skill['total']})")
        lines.append("")
    lines.append(f"📕 Open mistakes: *{stats['mistakes']['open']}* · resolved: {stats['mistakes']['resolved']}")
    lines.append(
        f"🗂️ Words in your bank: *{stats['vocab']['total']}*"
        + (f" · {stats['vocab']['due']} due for review" if stats["vocab"]["due"] else "")
    )
    lines.append("")
    lines.append(
        "Say *start lesson* for today's practice"
        + (" or *review* to drill your mistakes." if stats["mistakes"]["open"] else ".")
    )
    lines.append("Say *report* for your speaking report" + (" or *roleplay* to practise a conversation." if not stats["mistakes"]["open"] else " · *roleplay* to practise a conversation."))
    return "\n".join(lines)


async def progress_overview(session: AsyncSession, user: User, today: date, tz_name: str) -> dict[str, Any]:
    """Everything the Progress view and the WhatsApp 'progress' command need."""
    # Completed plans (daily + review)
    res = await session.execute(
        select(Plan).where(Plan.user_id == user.id, Plan.status == "completed").order_by(Plan.plan_date.asc(), Plan.id.asc())
    )
    plans = list(res.scalars().all())
    daily_plans = [p for p in plans if p.kind == "daily"]
    by_date = {p.plan_date: p for p in daily_plans}

    # Per-item skill stats across completed & active plans
    res = await session.execute(
        select(PlanItem).where(PlanItem.user_id == user.id, PlanItem.status == "done")
    )
    done_items = list(res.scalars().all())
    skill_acc: dict[str, dict[str, Any]] = {}
    for it in done_items:
        bucket = skill_acc.setdefault(it.kind, {"kind": it.kind, "correct": 0, "total": 0, "score_sum": 0.0})
        bucket["total"] += 1
        if it.is_correct:
            bucket["correct"] += 1
        bucket["score_sum"] += float(it.score or 0.0)
    skills = []
    for kind in list(SKILL_ORDER) + [k for k in skill_acc if k not in SKILL_ORDER]:
        b = skill_acc.get(kind, {"kind": kind, "correct": 0, "total": 0, "score_sum": 0.0})
        skills.append({
            "kind": kind,
            "label": KIND_LABEL.get(kind, kind.title()),
            "correct": b["correct"],
            "total": b["total"],
            "accuracy": round(100.0 * b["correct"] / b["total"], 1) if b["total"] else 0.0,
        })

    total_items = sum(s["total"] for s in skills)
    total_correct = sum(s["correct"] for s in skills)

    # Trend: last 10 completed daily lessons
    trend = [
        {"date": p.plan_date.isoformat(), "label": p.plan_date.strftime("%d %b"),
         "score": float(p.score or 0.0), "topic": p.topic}
        for p in daily_plans[-10:]
    ]

    # Calendar for the last 28 days (streak view)
    calendar: list[dict[str, Any]] = []
    # Days before the account existed are not "missed" — leave them neutral.
    joined_on = to_local(ensure_utc(user.created_at), tz_name).date() if user.created_at else None
    for i in range(27, -1, -1):
        d = today - timedelta(days=i)
        p = by_date.get(d)
        if p and p.score is not None:
            status = "completed"
        elif d < today and (joined_on is None or d >= joined_on):
            status = "missed"
        else:
            status = "upcoming"
        calendar.append({
            "date": d.isoformat(),
            "weekday": d.weekday(),
            "label": d.strftime("%d %b"),
            "status": status,
            "score": float(p.score) if p and p.score is not None else None,
        })

    # Mistakes
    open_count = (await session.execute(
        select(func.count(Mistake.id)).where(Mistake.user_id == user.id, Mistake.status == "open")
    )).scalar() or 0
    resolved_count = (await session.execute(
        select(func.count(Mistake.id)).where(Mistake.user_id == user.id, Mistake.status == "resolved")
    )).scalar() or 0
    mistakes = await list_mistakes(session, user.id, limit=100)

    # Vocab
    res = await session.execute(select(VocabItem).where(VocabItem.user_id == user.id).order_by(VocabItem.due_on.asc()))
    vocab = list(res.scalars().all())
    vocab_rows = [
        {
            "id": v.id, "word": v.word, "meaning": v.meaning, "example": v.example,
            "due_on": v.due_on.isoformat(), "due": v.due_on <= today, "interval_days": v.interval_days,
            "reps": v.reps, "lapses": v.lapses, "ease": v.ease,
            "last_reviewed_on": v.last_reviewed_on.isoformat() if v.last_reviewed_on else None,
        }
        for v in vocab
    ]

    today_plan = by_date.get(today)
    streak = live_streak(user, today)

    # Speaking reports (newest first, max 10) and badges
    reports: list[dict[str, Any]] = []
    for p in reversed(plans):
        if not p.report:
            continue
        r = dict(p.report)
        r.setdefault("topic", p.topic)
        r.setdefault("date", p.plan_date.isoformat())
        r.setdefault("kind", p.kind)
        reports.append(r)
        if len(reports) >= 10:
            break
    owned = {str(b) for b in (user.badges or [])}
    badges = [
        {**_badge_public(b), "earned": b["id"] in owned}
        for b in BADGES
    ]

    return {
        "level": user.level,
        "level_label": LEVEL_LABELS.get(user.level, user.level),
        "native_language": user.native_language or "english",
        "native_language_label": native_ai.label_for(user.native_language),
        "gems": user.gems or 0,
        "badges": badges,
        "latest_report": reports[0] if reports else None,
        "reports": reports,
        "streak": streak,
        "longest_streak": max(user.longest_streak or 0, streak),
        "lessons_completed": user.lessons_completed or 0,
        "last_lesson_date": user.last_lesson_date.isoformat() if user.last_lesson_date else None,
        "total_lessons_in_bank": lesson_count(user.level),
        "next_topic": next_topic(user.level, len(daily_plans)),
        "today_status": today_plan.status if today_plan else None,
        "today_plan_id": today_plan.id if today_plan else None,
        "summary": {
            "total": total_items,
            "correct": total_correct,
            "accuracy": round(100.0 * total_correct / total_items, 1) if total_items else 0.0,
            "skills": skills,
        },
        "trend": trend,
        "calendar": calendar,
        "mistakes": {
            "open": int(open_count),
            "resolved": int(resolved_count),
            "items": [
                {
                    "id": m.id, "category": m.category, "original": m.original, "corrected": m.corrected,
                    "explanation": m.explanation, "source": m.source, "status": m.status,
                    "times_seen": m.times_seen,
                    "last_seen_at": m.last_seen_at.isoformat() if m.last_seen_at else None,
                }
                for m in mistakes
            ],
        },
        "vocab": {
            "total": len(vocab),
            "due": sum(1 for v in vocab if v.due_on <= today),
            "items": vocab_rows,
        },
    }
