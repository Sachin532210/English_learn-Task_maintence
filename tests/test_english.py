"""English learning engine: daily plans, grading, streaks, mistakes, vocabulary, progress."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from app.ai.curriculum import get_lesson
from app.models import Mistake, Plan, PlanItem, User, VocabItem
from app.services import english as en

TZ = "Asia/Kolkata"
D1 = date(2026, 12, 19)
D2 = date(2026, 12, 20)
D3 = date(2026, 12, 21)
TODAY = date(2026, 12, 22)

SPEAK_ANSWER = (
    "Yesterday I went to the market with my sister, and we bought fresh vegetables for the whole week."
)


def right_answer(item: PlanItem) -> str:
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


def wrong_answer(item: PlanItem) -> str:
    p = item.payload or {}
    if item.kind in ("grammar", "vocab"):
        correct = str(p.get("answer", "A")).upper()
        return "B" if correct != "B" else "A"
    if item.kind == "fix":
        return "I don't know"
    if item.kind in ("jumble", "translate"):
        return "This is not the right answer"
    return "ok"


async def walk_plan(
    session,
    user: User,
    day: date,
    *,
    wrong_kinds: tuple[str, ...] = (),
):
    """Start the day's daily lesson, answer every question, and return (plan, final result)."""
    plan = await en.ensure_daily_plan(session, user, day)
    first, msg = await en.start_plan(session, user, plan)
    assert first is not None and msg
    last = None
    pending_wrong = set(wrong_kinds)
    guard = 0
    while plan.awaiting_item_id and guard < 30:
        guard += 1
        item = await en.get_item(session, plan.awaiting_item_id)
        assert item is not None and item.status == "pending"
        answer = right_answer(item)
        if item.kind in pending_wrong:
            answer = wrong_answer(item)
            pending_wrong.discard(item.kind)
        last = await en.submit_answer(session, user, plan, item, answer, llm=None, today=day)
        await session.flush()
        if last.plan_completed:
            break
    assert plan.status == "completed", "lesson did not complete"
    return plan, last


def speak_score() -> float:
    """Heuristic score for SPEAK_ANSWER (16 words → 0.9 in demo mode)."""
    return 0.9


# ── Plan creation ──────────────────────────────────────────────────────


async def test_ensure_daily_plan_is_idempotent(db, user_factory):
    user = await user_factory(level="intermediate")
    plan = await en.ensure_daily_plan(db, user, D1)
    assert plan.status == "ready"
    assert plan.kind == "daily"
    assert plan.plan_date == D1
    assert plan.lesson_index == 0
    assert plan.level == "intermediate"
    assert plan.topic == get_lesson("intermediate", 0)["topic"]

    again = await en.ensure_daily_plan(db, user, D1)
    assert again.id == plan.id

    # An unfinished lesson today means tomorrow offers the same lesson again.
    nxt = await en.ensure_daily_plan(db, user, D1 + timedelta(days=1))
    assert nxt.id != plan.id
    assert (nxt.lesson_index, nxt.topic) == (plan.lesson_index, plan.topic)


async def test_build_plan_items_creates_superfluency_lesson(db, user_factory):
    user = await user_factory(level="intermediate")
    plan = await en.ensure_daily_plan(db, user, D1)
    items = await en.build_plan_items(db, user, plan)
    assert [it.kind for it in items] == [
        "grammar", "grammar", "jumble", "translate", "vocab", "sentence", "speak",
    ]
    assert [it.position for it in items] == [1, 2, 3, 4, 5, 6, 7]
    assert all(it.status == "pending" for it in items)
    # SuperFluency step tags
    assert [it.payload["step"] for it in items] == [
        "rule", "rule", "jumble", "translate", "vocab", "sentence", "speak",
    ]

    lesson = get_lesson("intermediate", 0)
    assert items[0].payload["question"] == lesson["grammar"][0]["prompt"]
    assert items[0].payload["intro"]["topic"] == lesson["topic"]
    # jumble: a scrambled lesson example sentence with the target order stored
    jp = items[2].payload
    assert jp["target"] in lesson["examples"]
    assert sorted(w.lower() for w in jp["words"]) == sorted(w.lower() for w in jp["target"].split())
    assert [w.lower() for w in jp["words"]] != [w.lower() for w in jp["target"].split()]
    # translate: deterministic situation/translation prompt with a target answer
    tp = items[3].payload
    assert tp["native_language"] == "english"
    assert tp["target"] and "question" in tp
    assert items[4].payload["source"] == "lesson"
    assert items[5].payload["target"] == lesson["sentence"]["target"]

    again = await en.build_plan_items(db, user, plan)
    assert [it.id for it in again] == [it.id for it in items]


# ── Walking a full lesson ──────────────────────────────────────────────


async def test_start_plan_delivers_first_question(db, user_factory):
    user = await user_factory(level="intermediate")
    plan = await en.ensure_daily_plan(db, user, D1)
    first, msg = await en.start_plan(db, user, plan)
    assert first is not None and msg
    assert plan.status == "active"
    assert plan.awaiting_item_id == first.id
    assert plan.started_at is not None
    assert first.kind == "grammar"
    assert "1/7" in msg
    assert first.payload["question"] in msg
    assert "A)" in msg and "B)" in msg
    # the first question includes the mini lesson
    assert get_lesson("intermediate", 0)["concept"][:40] in msg


async def test_complete_daily_lesson_updates_score_streak_vocab(db, user_factory):
    user = await user_factory(level="intermediate")
    plan, last = await walk_plan(db, user, D1)

    assert last is not None and last.plan_completed is True
    assert plan.status == "completed"
    assert plan.awaiting_item_id is None
    # six questions score 1.0; the 16-word speaking answer scores 0.9 in demo mode
    assert plan.score == 98.6  # (6 × 1.0 + 0.9) / 7
    assert plan.completed_at is not None

    items = await en.get_plan_items(db, plan.id)
    assert len(items) == 7
    for it in items:
        assert it.status == "done"
        assert it.is_correct is True
        expected_score = speak_score() if it.kind == "speak" else 1.0
        assert it.score == expected_score
        assert it.attempts == 0
        assert it.user_answer
        assert it.completed_at is not None
        assert it.feedback

    reply = last.reply
    assert "Today's lesson is complete" in reply
    assert "Score: *99%* · 7/7 correct" in reply
    assert "Streak: *1 day*" in reply
    assert "Next up:" in reply
    assert plan.topic in reply
    # gems: 7 correct × 2 + 5 lesson bonus + 3 perfect bonus = 22
    assert user.gems == 22
    assert "💎 Gems earned: *+22* · total 22" in reply
    assert "New badge unlocked" in reply and "First step" in reply and "Perfect round" in reply
    assert set(user.badges) == {"first_lesson", "perfect_lesson"}

    # the speaking report is saved on the plan
    assert plan.report is not None
    assert plan.report["score"] == 99
    assert plan.report["words_spoken"] >= 16
    assert plan.report["items_done"] == 7 and plan.report["items_total"] == 7
    assert plan.report["next_steps"] and plan.report["strengths"]

    # streak bookkeeping
    assert (user.streak, user.longest_streak, user.lessons_completed) == (1, 1, 1)
    assert user.last_lesson_date == D1

    # the lesson's three new words were added to the vocabulary bank, due tomorrow
    rows = (await db.execute(en.select(VocabItem).where(VocabItem.user_id == user.id))).scalars().all()
    lesson_words = {w["word"] for w in get_lesson("intermediate", 0)["vocab"]}
    assert {v.word for v in rows} == lesson_words
    assert all(v.due_on == D1 + timedelta(days=1) for v in rows)
    assert all(v.reps == 0 and v.interval_days == 1 for v in rows)


async def test_unclear_answer_gets_one_retry_then_counts_wrong(db, user_factory):
    user = await user_factory(level="intermediate")
    plan = await en.ensure_daily_plan(db, user, D1)
    first, _ = await en.start_plan(db, user, plan)
    assert first is not None

    refetch = await en.get_item(db, plan.awaiting_item_id)
    r1 = await en.submit_answer(db, user, plan, refetch, "banana", llm=None, today=D1)
    assert r1.understood is False
    assert r1.plan_completed is False
    assert "A, B, C or D" in r1.reply
    assert plan.awaiting_item_id == first.id
    assert refetch.status == "pending"
    assert refetch.attempts == 1
    assert refetch.user_answer == "banana"

    r2 = await en.submit_answer(db, user, plan, refetch, "still not a letter", llm=None, today=D1)
    assert r2.understood is True
    assert r2.is_correct is False
    assert r2.score == 0.0
    assert r2.plan_completed is False
    assert r2.next_item is not None and r2.next_item.kind == "grammar"
    assert refetch.status == "done"
    assert "Not quite" in r2.reply
    assert "The answer is" in r2.reply


async def test_wrong_choice_lowers_plan_score(db, user_factory):
    user = await user_factory(level="intermediate")
    plan, last = await walk_plan(db, user, D1, wrong_kinds=("grammar",))

    assert plan.score == 84.3  # (0 + 1 + 1 + 1 + 1 + 1 + 0.9) / 7
    assert user.streak == 1 and user.lessons_completed == 1
    assert "Score: *84%* · 6/7 correct" in last.reply
    assert "🟡 Grammar 1/2" in last.reply
    # 6 correct × 2 + 5 bonus (no perfect bonus) = 17
    assert user.gems == 17
    assert user.badges == ["first_lesson"]

    items = await en.get_plan_items(db, plan.id)
    wrong_item = items[0]
    assert wrong_item.is_correct is False and wrong_item.score == 0.0
    assert "Not quite" in (wrong_item.feedback or "")
    assert "The answer is" in (wrong_item.feedback or "")


async def test_wrong_answer_on_sentence_and_speak(db, user_factory):
    user = await user_factory(level="intermediate")
    plan, last = await walk_plan(db, user, D1, wrong_kinds=("sentence", "speak"))
    # 5 of 7 fully correct + the "ok" non-answer scores 0.2 on both open questions
    items = await en.get_plan_items(db, plan.id)
    by_kind = {it.kind: it for it in items if it.kind in ("sentence", "speak")}
    assert by_kind["sentence"].is_correct is False
    assert by_kind["sentence"].score < 0.7
    assert by_kind["speak"].is_correct is False
    assert by_kind["speak"].score < 0.6
    assert "🔴 Write a sentence 0/1" in last.reply
    assert "🔴 Speak 0/1" in last.reply
    assert "Score: *77%* · 5/7 correct" in last.reply
    assert plan.score == 77.1  # (5 × 1.0 + 0.2 + 0.2) / 7
    # best streak is still one day — a low score doesn't break the streak
    assert user.streak == 1


async def test_skip_current_moves_on_and_is_not_graded(db, user_factory):
    user = await user_factory(level="intermediate")
    plan = await en.ensure_daily_plan(db, user, D1)
    first, _ = await en.start_plan(db, user, plan)
    assert first is not None

    res = await en.skip_current(db, user, plan, llm=None)
    assert res.next_item is not None and res.next_item.kind == "grammar"
    assert res.plan_completed is False
    assert "skipped" in res.reply.lower()
    assert first.status == "skipped"
    assert plan.awaiting_item_id == res.next_item.id

    # answer the remaining 6 questions correctly
    guard = 0
    last = None
    while plan.awaiting_item_id and guard < 10:
        guard += 1
        item = await en.get_item(db, plan.awaiting_item_id)
        last = await en.submit_answer(db, user, plan, item, right_answer(item), llm=None, today=D1)
        await db.flush()
        if last.plan_completed:
            break
    assert last is not None and last.plan_completed
    assert plan.score == 98.3  # (5 + 0.9) / 6 — skipped items are not graded
    assert "Score: *98%* · 6/6 correct · 1 skipped" in last.reply
    assert user.streak == 1
    skipped = [it for it in await en.get_plan_items(db, plan.id) if it.status == "skipped"]
    assert len(skipped) == 1 and skipped[0].score is None and skipped[0].is_correct is None


async def test_skipping_everything_still_completes_the_lesson(db, user_factory):
    user = await user_factory(level="intermediate")
    plan = await en.ensure_daily_plan(db, user, D1)
    await en.start_plan(db, user, plan)
    results = []
    for _ in range(7):
        results.append(await en.skip_current(db, user, plan, llm=None))
    assert results[-1].plan_completed is True
    assert "Today's lesson is complete" in results[-1].reply
    assert plan.status == "completed"
    assert plan.score == 0.0
    assert user.streak == 1
    items = await en.get_plan_items(db, plan.id)
    assert all(it.status == "skipped" for it in items)


# ── Mistakes notebook ──────────────────────────────────────────────────


async def test_record_mistake_dedupes_and_tracks_repeats(db, user_factory):
    user = await user_factory()

    m1 = await en.record_mistake(
        db, user.id, original="She don't like tea.", corrected="She doesn't like tea.",
        explanation="Use doesn't with she.", category="grammar",
    )
    assert m1 is not None
    assert m1.times_seen == 1 and m1.status == "open" and m1.source == "chat"

    # same mistake again (case/whitespace-insensitive) → counter bumped, same row
    m2 = await en.record_mistake(
        db, user.id, original="  she don't like tea. ", corrected="SHE DOESN'T LIKE TEA.",
        explanation="Another explanation", category="grammar", source="voice",
    )
    assert m2 is not None and m2.id == m1.id
    assert m2.times_seen == 2
    assert m2.source == "voice"
    assert m2.explanation == "Use doesn't with she."

    # different fix → separate row
    m3 = await en.record_mistake(db, user.id, original="I am agree.", corrected="I agree.")
    assert m3 is not None and m3.id != m1.id

    # nothing to record for identical / empty strings
    assert await en.record_mistake(db, user.id, original="Hello.", corrected="hello.") is None
    assert await en.record_mistake(db, user.id, original="", corrected="Something.") is None

    # resolve → then a repeat reopens it
    resolved = await en.resolve_mistake(db, user.id, m1.id)
    assert resolved is not None and resolved.status == "resolved" and resolved.resolved_at is not None
    assert await en.resolve_mistake(db, user.id, 99999) is None

    m4 = await en.record_mistake(db, user.id, original="She don't like tea.", corrected="She doesn't like tea.")
    assert m4 is not None and m4.status == "open" and m4.resolved_at is None
    assert m4.times_seen == 3

    open_rows = await en.list_mistakes(db, user.id, status="open")
    assert {m.id for m in open_rows} == {m1.id, m3.id}
    assert await en.list_mistakes(db, user.id, status="resolved") == []

    # once one is resolved, open mistakes are listed before resolved ones
    await en.resolve_mistake(db, user.id, m3.id)
    assert [m.id for m in await en.list_mistakes(db, user.id, status="open")] == [m1.id]
    assert [m.id for m in await en.list_mistakes(db, user.id, status="resolved")] == [m3.id]
    mixed = await en.list_mistakes(db, user.id)
    assert [m.id for m in mixed] == [m1.id, m3.id]
    assert await en.list_mistakes(db, user.id, limit=1) and len(await en.list_mistakes(db, user.id, limit=1)) == 1


async def test_record_corrections_records_each_valid_entry(db, user_factory):
    user = await user_factory()
    created = await en.record_corrections(db, user.id, [
        {"original": "He go to office.", "corrected": "He goes to the office.", "category": "grammar",
         "explanation": "Add -es with he/she/it."},
        {"original": "same", "corrected": "same"},
        {"original": "We discussed about it.", "corrected": "We discussed it.", "category": "preposition"},
    ], source="lesson")
    assert len(created) == 2
    assert {m.source for m in created} == {"lesson"}
    assert {m.category for m in created} == {"grammar", "preposition"}


async def test_format_mistakes_message(db, user_factory):
    user = await user_factory()
    empty = en.format_mistakes_message([])
    assert "empty" in empty.lower()

    m = await en.record_mistake(
        db, user.id, original="She don't like tea.", corrected="She doesn't like tea.",
        explanation="Use doesn't with she.",
    )
    await en.record_mistake(db, user.id, original="She don't like tea.", corrected="She doesn't like tea.")
    text = en.format_mistakes_message([m], resolved_count=2)
    assert "1 open" in text
    assert "She don't like tea." in text and "She doesn't like tea." in text
    assert "(×2)" in text
    assert "Use doesn't with she." in text
    assert "*review*" in text


# ── Lesson with a mistake fix + SRS vocab review ───────────────────────


async def test_plan_includes_fix_for_open_mistake_and_due_vocab(db, user_factory):
    user = await user_factory(level="intermediate")
    mistake = await en.record_mistake(
        db, user.id, original="She don't like tea.", corrected="She doesn't like tea.",
        explanation="Use doesn't with she.",
    )
    due_word = await en.add_vocab_word(
        db, user.id, word="procrastinate", meaning="to delay doing something", example="Don't procrastinate.", due_on=D1
    )
    await en.add_vocab_word(
        db, user.id, word="ubiquitous", meaning="present everywhere", example="Phones are ubiquitous.", due_on=D1 + timedelta(days=5)
    )

    plan = await en.ensure_daily_plan(db, user, D1)
    items = await en.build_plan_items(db, user, plan)
    assert [it.kind for it in items] == [
        "grammar", "grammar", "jumble", "translate", "fix", "vocab", "vocab", "sentence", "speak",
    ]
    fix_item = items[4]
    assert fix_item.payload["mistake_id"] == mistake.id
    assert fix_item.payload["original"] == "She don't like tea."
    assert fix_item.payload["step"] == "fix"
    review_item = items[6]
    assert review_item.payload["source"] == "review"
    assert review_item.payload["step"] == "srs"
    assert review_item.payload["word"] == "procrastinate"
    assert "procrastinate" in review_item.payload["options"]

    # start & walk the whole lesson
    first, _ = await en.start_plan(db, user, plan)
    assert first is not None
    guard = 0
    last = None
    while plan.awaiting_item_id and guard < 30:
        guard += 1
        it = await en.get_item(db, plan.awaiting_item_id)
        if it.kind == "fix":
            # a wrong fix keeps the mistake open and bumps its counter
            last = await en.submit_answer(db, user, plan, it, "She don't likes tea.", llm=None, today=D1)
        else:
            last = await en.submit_answer(db, user, plan, it, right_answer(it), llm=None, today=D1)
        await db.flush()
        if last.plan_completed:
            break

    assert plan.status == "completed" and last is not None and last.plan_completed
    # the wrong fix left the mistake open and counted as seen again
    await db.refresh(mistake)
    assert mistake.status == "open"
    assert mistake.times_seen == 2
    # the SRS word was reviewed correctly: first rung of the ladder (1 day)
    await db.refresh(due_word)
    assert due_word.reps == 1
    assert due_word.interval_days == 1
    assert due_word.due_on == D1 + timedelta(days=1)
    assert due_word.last_reviewed_on == D1
    assert due_word.lapses == 0
    assert due_word.ease == pytest.approx(2.6)
    # not-due word was untouched
    other = await en.get_vocab_item(db, user.id, "ubiquitous")
    assert other is not None and other.reps == 0 and other.due_on == D1 + timedelta(days=5)


async def test_correct_fix_resolves_mistake_during_lesson(db, user_factory):
    user = await user_factory(level="beginner")
    mistake = await en.record_mistake(
        db, user.id, original="She don't like tea.", corrected="She doesn't like tea.", explanation="Use doesn't."
    )
    plan = await en.ensure_daily_plan(db, user, D1)
    items = await en.build_plan_items(db, user, plan)
    fix_item = next(it for it in items if it.kind == "fix")

    # grade the fix directly
    res = await en.submit_answer(db, user, plan, fix_item, "She doesn't like tea.", llm=None, today=D1)
    assert res.is_correct is True
    assert "Correct!" in res.reply
    await db.refresh(mistake)
    assert mistake.status == "resolved" and mistake.resolved_at is not None
    assert mistake.times_seen == 1


# ── Mistake review plan ────────────────────────────────────────────────


async def test_review_plan_without_mistakes_returns_none(db, user_factory):
    user = await user_factory()
    assert await en.ensure_review_plan(db, user, D1) is None


async def test_review_plan_resolves_mistakes_and_keeps_streak_gap_semantics(db, user_factory):
    user = await user_factory()
    m1 = await en.record_mistake(db, user.id, original="He go to office.", corrected="He goes to the office.", explanation="Add -es.")
    m2 = await en.record_mistake(db, user.id, original="I am agree.", corrected="I agree.", explanation="Agree is a verb.")
    m3 = await en.record_mistake(db, user.id, original="We discussed about it.", corrected="We discussed it.", explanation="No about.")
    m4 = await en.record_mistake(db, user.id, original="There is many books.", corrected="There are many books.", explanation="Plural → there are.")
    all_ids = {m.id for m in (m1, m2, m3, m4)}

    plan = await en.ensure_review_plan(db, user, D1)
    assert plan is not None
    assert plan.kind == "review"
    assert plan.topic == "Mistake review"
    items = await en.get_plan_items(db, plan.id)
    assert [it.kind for it in items] == ["fix", "fix", "fix"]  # capped at three
    assert all(it.payload["review"] is True for it in items)
    reviewed_ids = {it.payload["mistake_id"] for it in items}
    assert len(reviewed_ids) == 3 and reviewed_ids < all_ids

    first, msg = await en.start_plan(db, user, plan)
    assert first is not None and "Mistake review" in msg
    assert plan.status == "active"

    last = None
    guard = 0
    while plan.awaiting_item_id and guard < 10:
        guard += 1
        it = await en.get_item(db, plan.awaiting_item_id)
        # fix the first one by typing the full corrected sentence, the rest verbatim
        answer = f"Correct answer is {it.payload['corrected']}" if guard == 1 else it.payload["corrected"]
        last = await en.submit_answer(db, user, plan, it, answer, llm=None, today=D1)
        await db.flush()
        if last.plan_completed:
            break

    assert last is not None and last.plan_completed
    assert "Mistake review complete" in last.reply
    assert "Score: *100%*" in last.reply
    assert plan.status == "completed" and plan.score == 100.0

    open_rows = await en.list_mistakes(db, user.id, status="open")
    resolved_rows = await en.list_mistakes(db, user.id, status="resolved")
    assert len(open_rows) == 1 and open_rows[0].id not in reviewed_ids
    assert open_rows[0].id in all_ids
    assert {m.id for m in resolved_rows} == reviewed_ids
    assert {m.id for m in resolved_rows} | {open_rows[0].id} == all_ids
    for m in resolved_rows:
        assert m.resolved_at is not None

    # a review plan is not a daily lesson: streak & lesson count are untouched
    assert user.streak == 0
    assert user.longest_streak == 0
    assert user.lessons_completed == 0
    assert user.last_lesson_date is None

    # asking again returns the completed plan, not a fresh one
    again = await en.ensure_review_plan(db, user, D1)
    assert again is not None and again.id == plan.id and again.status == "completed"


# ── Vocabulary & SRS ───────────────────────────────────────────────────


async def test_add_vocab_word_is_case_insensitively_unique(db, user_factory):
    user = await user_factory()
    a = await en.add_vocab_word(db, user.id, word="Commute", meaning="travel to work", example="I commute.", due_on=D1)
    b = await en.add_vocab_word(db, user.id, word="commute", meaning="different meaning", example="x", due_on=D2)
    assert a.id == b.id
    assert a.meaning == "travel to work"
    assert await en.get_vocab_item(db, user.id, "COMMUTE") is not None
    assert await en.get_vocab_item(db, user.id, "missing") is None


async def test_due_review_words_filters_and_orders(db, user_factory):
    user = await user_factory()
    await en.add_vocab_word(db, user.id, word="alpha", meaning="m", example="e", due_on=D3)
    await en.add_vocab_word(db, user.id, word="beta", meaning="m", example="e", due_on=D1)
    await en.add_vocab_word(db, user.id, word="gamma", meaning="m", example="e", due_on=D1 - timedelta(days=2))
    await en.add_vocab_word(db, user.id, word="delta", meaning="m", example="e", due_on=D2)

    # default limit is 2, soonest-due first
    assert [v.word for v in await en.due_review_words(db, user.id, D2)] == ["gamma", "beta"]
    due = await en.due_review_words(db, user.id, D2, limit=10)
    assert [v.word for v in due] == ["gamma", "beta", "delta"]

    limited = await en.due_review_words(db, user.id, D2, limit=2)
    assert [v.word for v in limited] == ["gamma", "beta"]

    excluded = await en.due_review_words(db, user.id, D2, exclude={"GAMMA"})
    assert [v.word for v in excluded] == ["beta", "delta"]


async def test_apply_vocab_review_uses_srs_ladder(db, user_factory):
    user = await user_factory()
    v = await en.add_vocab_word(db, user.id, word="commute", meaning="travel to work", example="I commute.", due_on=D1)

    # 1st correct → rung 1 (1 day)
    await en.apply_vocab_review(db, v, True, D1)
    assert (v.reps, v.interval_days, v.lapses) == (1, 1, 0)
    assert v.ease == pytest.approx(2.6)
    assert v.due_on == D1 + timedelta(days=1)
    assert v.last_reviewed_on == D1

    # 2nd correct → rung 2 (2 days)
    await en.apply_vocab_review(db, v, True, D1 + timedelta(days=1))
    assert (v.reps, v.interval_days) == (2, 2)
    assert v.ease == pytest.approx(2.7)
    assert v.due_on == D1 + timedelta(days=1 + 2)

    # 3rd correct → rung 4 (4 days)
    await en.apply_vocab_review(db, v, True, D1 + timedelta(days=3))
    assert (v.reps, v.interval_days) == (3, 4)
    assert v.due_on == D1 + timedelta(days=3 + 4)

    # ladder caps at 120 days
    v.reps = 50
    await en.apply_vocab_review(db, v, True, D2)
    assert v.interval_days == 120
    assert v.due_on == D2 + timedelta(days=120)

    # a lapse resets the rep count but keeps the word in rotation, due tomorrow
    await en.apply_vocab_review(db, v, False, D3)
    assert (v.reps, v.lapses, v.interval_days) == (0, 1, 1)
    assert v.ease == pytest.approx(2.7)
    assert v.due_on == D3 + timedelta(days=1)
    assert v.last_reviewed_on == D3


# ── Streaks ────────────────────────────────────────────────────────────


def test_update_streak_rules():
    u = User(wa_id="x", streak=0, longest_streak=0, lessons_completed=0)
    en._update_streak(u, D1)
    assert (u.streak, u.longest_streak, u.lessons_completed, u.last_lesson_date) == (1, 1, 1, D1)

    # completing again on the same day changes nothing
    en._update_streak(u, D1)
    assert (u.streak, u.longest_streak, u.lessons_completed, u.last_lesson_date) == (1, 1, 1, D1)

    # consecutive day extends the streak
    en._update_streak(u, D1 + timedelta(days=1))
    assert (u.streak, u.longest_streak, u.lessons_completed) == (2, 2, 2)

    # a missed day resets the current streak but keeps the best and the total
    en._update_streak(u, D1 + timedelta(days=4))
    assert (u.streak, u.longest_streak, u.lessons_completed, u.last_lesson_date) == (1, 2, 3, D1 + timedelta(days=4))


def test_live_streak_shows_zero_once_lapsed():
    u = User(wa_id="x", streak=5, longest_streak=9, lessons_completed=12, last_lesson_date=D1)
    assert en.live_streak(u, D1) == 5          # completed today
    assert en.live_streak(u, D1 + timedelta(days=1)) == 5  # yesterday still counts
    assert en.live_streak(u, D1 + timedelta(days=2)) == 0  # lapsed → shows 0
    # the stored counters are untouched by the display helper
    assert (u.streak, u.longest_streak, u.lessons_completed) == (5, 9, 12)

    fresh = User(wa_id="y", streak=0, longest_streak=0, lessons_completed=0)
    assert en.live_streak(fresh, D1) == 0


async def test_consecutive_days_build_streak_and_gap_resets_it(db, user_factory):
    user = await user_factory(level="intermediate")
    await walk_plan(db, user, D1)
    await walk_plan(db, user, D1 + timedelta(days=1))
    assert (user.streak, user.longest_streak, user.lessons_completed) == (2, 2, 2)
    assert user.last_lesson_date == D1 + timedelta(days=1)

    # shown as 2 the next day (yesterday counts) and 0 after a missed day
    assert en.live_streak(user, D1 + timedelta(days=2)) == 2
    assert en.live_streak(user, D1 + timedelta(days=3)) == 0

    # coming back after a gap starts a fresh streak; the best is remembered
    plan3, last = await walk_plan(db, user, D1 + timedelta(days=3))
    assert (user.streak, user.longest_streak, user.lessons_completed) == (1, 2, 3)
    assert "Streak: *1 day*" in last.reply
    assert "best: 2" in last.reply
    assert plan3.lesson_index == 2  # third distinct lesson index


# ── Progress overview ──────────────────────────────────────────────────


async def test_progress_overview_stats_calendar_and_lapsed_streak(db, user_factory):
    joined_local = datetime(2026, 12, 17, 10, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    user = await user_factory(
        level="intermediate",
        created_at=joined_local.astimezone(timezone.utc),
    )
    plan1, _ = await walk_plan(db, user, D1)  # 7/7 correct → 98.6
    plan2, _ = await walk_plan(db, user, D2, wrong_kinds=("grammar",))  # + 3 due words, 1 grammar wrong
    await db.flush()
    assert plan1.score == 98.6
    items2 = await en.get_plan_items(db, plan2.id)
    assert [it.kind for it in items2] == [
        "grammar", "grammar", "jumble", "translate", "vocab", "vocab", "vocab", "sentence", "speak",
    ]
    # 0 + 1 + 1 + 1 + 1 + 1 + 1 + 1 + 0.9 = 7.9 / 9 → 87.8
    assert plan2.score == 87.8

    ov = await en.progress_overview(db, user, TODAY, TZ)

    # last lesson was 2 days ago → the streak shows as 0, best/total remain
    assert ov["streak"] == 0
    assert ov["longest_streak"] == 2
    assert ov["lessons_completed"] == 2
    assert ov["last_lesson_date"] == D2.isoformat()
    assert ov["level"] == "intermediate"
    assert ov["level_label"] == "Intermediate (B1–B2)"
    assert ov["total_lessons_in_bank"] == 10
    assert ov["next_topic"] == get_lesson("intermediate", 2)["topic"]
    assert ov["today_status"] is None
    assert ov["today_plan_id"] is None

    # summary & per-skill accuracy (16 graded items: 7 from D1 + 9 from D2)
    assert ov["summary"]["total"] == 16
    assert ov["summary"]["correct"] == 15
    assert ov["summary"]["accuracy"] == 93.8
    skills = {s["kind"]: s for s in ov["summary"]["skills"]}
    assert [s["kind"] for s in ov["summary"]["skills"]] == [
        "grammar", "jumble", "translate", "vocab", "fix", "sentence", "speak",
    ]
    assert (skills["grammar"]["correct"], skills["grammar"]["total"], skills["grammar"]["accuracy"]) == (3, 4, 75.0)
    assert (skills["jumble"]["correct"], skills["jumble"]["total"], skills["jumble"]["accuracy"]) == (2, 2, 100.0)
    assert (skills["translate"]["correct"], skills["translate"]["total"], skills["translate"]["accuracy"]) == (2, 2, 100.0)
    assert (skills["vocab"]["correct"], skills["vocab"]["total"], skills["vocab"]["accuracy"]) == (4, 4, 100.0)
    assert (skills["fix"]["correct"], skills["fix"]["total"]) == (0, 0)
    assert skills["fix"]["accuracy"] == 0.0
    assert skills["speak"]["label"] == "Speak"
    assert skills["sentence"]["label"] == "Write a sentence"
    assert skills["sentence"]["total"] == 2
    assert skills["jumble"]["label"] == "Word order"
    assert skills["translate"]["label"] == "Translate"

    # gems & badges
    assert ov["gems"] == 22 + (8 * 2 + 5)  # 43
    assert ov["native_language"] == "english" and ov["native_language_label"] == "English"
    badge_map = {b["id"]: b for b in ov["badges"]}
    assert len(ov["badges"]) == 10
    assert badge_map["first_lesson"]["earned"] is True
    assert badge_map["perfect_lesson"]["earned"] is True
    assert badge_map["streak_3"]["earned"] is False
    assert ov["latest_report"]["topic"] == plan2.topic
    assert len(ov["reports"]) == 2

    # trend: completed lessons in order
    assert [(p["date"], p["score"]) for p in ov["trend"]] == [(D1.isoformat(), 98.6), (D2.isoformat(), 87.8)]
    assert ov["trend"][0]["topic"] == get_lesson("intermediate", 0)["topic"]

    # 28-day calendar ending today
    cal = ov["calendar"]
    assert len(cal) == 28
    assert cal[-1]["date"] == TODAY.isoformat()
    assert cal[0]["date"] == (TODAY - timedelta(days=27)).isoformat()
    by_day = {c["date"]: c for c in cal}
    assert by_day[D1.isoformat()]["status"] == "completed"
    assert by_day[D1.isoformat()]["score"] == 98.6
    assert by_day[D2.isoformat()]["status"] == "completed"
    assert by_day[D2.isoformat()]["score"] == 87.8
    # days after joining with no lesson are "missed"; today is "upcoming"
    assert by_day[D3.isoformat()]["status"] == "missed"
    assert by_day["2026-12-18"]["status"] == "missed"
    assert by_day["2026-12-17"]["status"] == "missed"
    # days before the account existed are neutral, not "missed"
    assert by_day["2026-12-16"]["status"] == "upcoming"
    assert by_day["2026-12-05"]["status"] == "upcoming"
    assert by_day[TODAY.isoformat()]["status"] == "upcoming"

    # vocab & mistakes
    assert ov["vocab"]["total"] == 6  # 3 words from each lesson
    assert ov["mistakes"]["open"] == 0 and ov["mistakes"]["resolved"] == 0

    text = await en.format_progress_message(db, user, TODAY, TZ)
    assert "Your English progress" in text
    assert "Streak:* 0 days (best 2)" in text
    assert "Lessons completed: *2*" in text
    assert "Intermediate" in text
    assert "Speak — *100%* (2/2)" in text
    assert "Write a sentence — *100%* (2/2)" in text
    assert "Grammar — *75%* (3/4)" in text
    assert "Word order — *100%* (2/2)" in text
    assert "Translate — *100%* (2/2)" in text
    assert "💎 Gems: *43* · 🏅 Badges: *2/10*" in text
    assert "🌐 Explanations in: English" in text
    assert "start lesson" in text


async def test_progress_overview_shows_active_streak_when_done_yesterday(db, user_factory):
    user = await user_factory(level="beginner")
    await walk_plan(db, user, D1)
    await walk_plan(db, user, D2)
    ov = await en.progress_overview(db, user, D2 + timedelta(days=1), TZ)
    assert ov["streak"] == 2
    assert ov["longest_streak"] == 2
    assert ov["calendar"][-2]["status"] == "completed"  # D2
    assert ov["calendar"][-1]["status"] == "upcoming"   # today (D3)


async def test_progress_overview_mistakes_and_vocab_counts(db, user_factory):
    user = await user_factory()
    m1 = await en.record_mistake(db, user.id, original="She don't like tea.", corrected="She doesn't like tea.")
    m2 = await en.record_mistake(db, user.id, original="I am agree.", corrected="I agree.")
    await en.resolve_mistake(db, user.id, m2.id)
    await en.add_vocab_word(db, user.id, word="commute", meaning="travel to work", example="I commute.", due_on=TODAY)
    await en.add_vocab_word(db, user.id, word="eager", meaning="keen", example="I am eager.", due_on=TODAY + timedelta(days=2))

    ov = await en.progress_overview(db, user, TODAY, TZ)
    assert ov["mistakes"]["open"] == 1
    assert ov["mistakes"]["resolved"] == 1
    items = ov["mistakes"]["items"]
    assert [m["original"] for m in items] == ["She don't like tea.", "I am agree."]  # open first
    assert items[0]["status"] == "open" and items[1]["status"] == "resolved"

    assert ov["vocab"]["total"] == 2
    assert ov["vocab"]["due"] == 1
    vocab_rows = {v["word"]: v for v in ov["vocab"]["items"]}
    assert vocab_rows["commute"]["due"] is True
    assert vocab_rows["eager"]["due"] is False
    assert vocab_rows["commute"]["meaning"] == "travel to work"

    # a plan that exists but isn't finished yet is not reported as completed
    await en.ensure_daily_plan(db, user, TODAY)
    ov2 = await en.progress_overview(db, user, TODAY, TZ)
    assert ov2["today_status"] is None
    assert ov2["today_plan_id"] is None

    # once today's lesson is completed it shows up
    plan_today, _ = await walk_plan(db, user, TODAY)
    # today's plan = 2 grammar + jumble + translate + fix (the open mistake) + vocab
    #   + the due review word + sentence + speak
    assert [it.kind for it in await en.get_plan_items(db, plan_today.id)] == [
        "grammar", "grammar", "jumble", "translate", "fix", "vocab", "vocab", "sentence", "speak",
    ]
    assert plan_today.score == 98.9  # (8 × 1.0 + 0.9) / 9
    ov3 = await en.progress_overview(db, user, TODAY, TZ)
    assert ov3["today_status"] == "completed"
    assert ov3["today_plan_id"] is not None
    assert ov3["streak"] == 1
    assert ov3["calendar"][-1]["status"] == "completed"
    assert ov3["calendar"][-1]["score"] == 98.9
    # the open mistake was fixed during the lesson, so it is now resolved
    assert ov3["mistakes"]["open"] == 0 and ov3["mistakes"]["resolved"] == 2
