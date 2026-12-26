"""Supernova / SuperFluency parity features.

Covers the word-order (jumble) and translation steps, the SRS review ladder,
speaking reports and the ``report`` command, guided roleplay conversations
(including Thanglish turns), and native-language onboarding / translation
banks / dashboard settings.
"""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import func, select

from app.ai import native as native_ai
from app.ai import scenarios as scenario_bank
from app.ai.curriculum import get_lesson
from app.models import Expense, Mistake, Plan, PlanItem, VocabItem
from app.services import english as en
from app.services import roleplay as rp
from app.services.users import get_or_create_user
from app.timeutil import local_today
from helpers import SPEAK_ANSWER, right_answer, walk_plan

TZ = "Asia/Kolkata"
D1 = date(2026, 12, 19)
TODAY = date(2026, 12, 22)

# 18 words, grammatically clean, and not mistakable for an expense / task command.
SAFE_SPEAK = "Every morning I wake up early and go for a long walk in the park near my house."


async def say(db, brain, user, text: str, **kwargs):
    res = await brain.handle_text(db, user, text, **kwargs)
    await db.flush()
    return res


# ── Jumble / translate helpers ─────────────────────────────────────────


def test_jumble_payload_is_scrambled_and_deterministic():
    lesson = get_lesson("intermediate", 0)
    p = en.build_jumble_payload(lesson, "2026-12-22")
    same = en.build_jumble_payload(lesson, "2026-12-22")

    assert p == same
    assert p["step"] == "jumble"
    assert p["target"] in lesson["examples"]
    assert sorted(p["words"]) == sorted(p["target"].split())
    assert p["words"] != p["target"].split()  # never the answer as-is
    assert p["question"].startswith("Rearrange the words into a correct sentence:\n")
    assert p["hint"].startswith(f"The sentence has {len(p['words'])} words and starts with *{p['target'].split()[0]}*.")
    assert p["explanation"] == f"The correct sentence is: {p['target']}"


def test_jumble_and_translate_graders():
    payload = {
        "target": "I saw that movie last week.",
        "explanation": "The correct sentence is: I saw that movie last week.",
    }
    ok, msg = en.grade_jumble(payload, "i saw that movie last week")
    assert ok is True
    assert msg == "Correct! That's the right word order.\n_The correct sentence is: I saw that movie last week._"
    ok, msg = en.grade_jumble(payload, "Last week I saw that movie.")
    assert ok is False and msg == (
        "Not quite — the correct order is: *I saw that movie last week.*\n"
        "_The correct sentence is: I saw that movie last week._"
    )
    ok, msg = en.grade_jumble(payload, "   ")
    assert ok is False and msg == "I didn't catch an answer — type the full sentence."

    # Translation accepts the target and listed alternatives, leniently
    # (case, punctuation, contractions).
    tp = {
        "target": "I am hungry.",
        "alternatives": ["I'm hungry.", "I would like a cup of tea, please."],
        "explanation": "Say “I am hungry”, not “I have hunger”.",
    }
    for answer in ("I am hungry", "i'm hungry!", "  I AM HUNGRY. "):
        ok, msg = en.grade_translate(tp, answer)
        assert ok is True, answer
        assert msg == "Correct! That's a natural English translation.\n_Say “I am hungry”, not “I have hunger”._"
    ok, msg = en.grade_translate(tp, "I'd like a cup of tea please")
    assert ok is True  # "I'd" normalises to "I would" and alternatives are matched
    ok, msg = en.grade_translate(tp, "I have hunger.")
    assert ok is False and msg == (
        "Not quite — a natural translation is: *I am hungry.*\n"
        "_Say “I am hungry”, not “I have hunger”._"
    )
    ok, msg = en.grade_translate(tp, "")
    assert ok is False and msg == "I didn't catch an answer — type your English translation."

    # answer_matches only ever applies to jumble/translate items.
    jumble = PlanItem(kind="jumble", payload={"target": "I saw that movie last week."}, status="pending", user_id=1, plan_id=1)
    translate = PlanItem(kind="translate", payload=tp, status="pending", user_id=1, plan_id=1)
    grammar = PlanItem(kind="grammar", payload={"answer": "A"}, status="pending", user_id=1, plan_id=1)
    assert en.answer_matches(jumble, "I saw that movie last week") is True
    assert en.answer_matches(jumble, "I saw a movie yesterday") is False
    assert en.answer_matches(translate, "I'm hungry.") is True
    assert en.answer_matches(translate, "I am fine.") is False
    assert en.answer_matches(grammar, "I saw that movie last week") is False


def _permission_translate_payload() -> dict:
    return {
        "target": "Can I go home early today?",
        "alternatives": [
            "May I go home early today?",
            "Could I go home early today?",
            "Can I leave early today?",
            "Could I leave early today, please?",
        ],
        "explanation": "Use “Can I…?” to ask for permission.",
        "question": "Say it in English (English): You want to go home early. Ask your manager politely.",
    }


def test_translate_grader_accepts_polite_paraphrases_and_flags_real_mistakes():
    tp = _permission_translate_payload()

    # A natural, polite indirect request is accepted without any correction.
    ok, msg = en.grade_translate(tp, "Could you allow me to leave early, sir?")
    assert ok is True
    assert msg == "Correct! That's a natural English translation.\n_Use “Can I…?” to ask for permission._"
    assert en.grade_translate(tp, "Can I go home early today?")[0] is True

    # A right-meaning attempt with real mistakes is still accepted, but the
    # mistake is surfaced with the fixed sentence.
    ok, msg = en.grade_translate(tp, "Could you please give the permission to go home early, sir?")
    assert ok is True
    assert "Could you please give me permission to go home early, sir?" in msg

    ok, msg = en.grade_translate(tp, "Can l go to home early")
    assert ok is True
    assert "Can I go home early" in msg

    # Different meaning is still wrong, with the target shown.
    for bad in ("Could you go home early?", "I have hunger.", "Which one"):
        ok, msg = en.grade_translate(tp, bad)
        assert ok is False, bad
        assert "Not quite" in msg and "Can I go home early today?" in msg

    # Attempt detection used by the brain router.
    item = PlanItem(kind="translate", payload=tp, status="pending", user_id=1, plan_id=1)
    assert en.looks_like_translate_attempt(item, "Which one") is False
    assert en.looks_like_translate_attempt(item, "What does this mean") is False
    assert en.looks_like_translate_attempt(item, "Could you allow me to leave early, sir?") is True
    assert en.looks_like_translate_attempt(item, "Could you please give the permission to go home early, sir?") is True
    assert en.looks_like_translate_attempt(item, "Can l go to home early") is True
    # Permission-task matching only applies to permission targets.
    assert en._polite_permission_equivalent({"target": "I am hungry.", "alternatives": []}, "Could I eat, please?") is False


class _FakeGradeLLM:
    enabled = True

    def __init__(self, data):
        self.data = data
        self.calls: list[list[dict]] = []

    async def chat_json(self, messages, **kwargs):
        self.calls.append(messages)
        return self.data


async def test_grade_translation_llm_accepts_paraphrase_and_surfaces_corrections():
    from app.ai import tutor as T

    tp = _permission_translate_payload()
    llm = _FakeGradeLLM({
        "score": 90,
        "correct": True,
        "feedback": "Good translation! Use “give me permission”.",
        "corrections": [{
            "original": "give the permission", "corrected": "give me permission",
            "category": "grammar", "explanation": "Say 'give me permission'.",
        }],
    })
    res = await T.grade_translation(
        llm, tp["question"], tp["target"], tp["alternatives"], tp["explanation"],
        "Could you please give the permission to go home early, sir?",
    )
    assert res is not None and res.is_correct is True
    assert res.corrections and res.corrections[0]["corrected"] == "give me permission"
    system = llm.calls[0][0]["content"]
    assert "TRANSLATION task" in system and "different wording" in system
    assert "give the permission" in system and "go to home" in system

    # No LLM configured (or LLM failure) → None, so the offline grader is used.
    assert await T.grade_translation(None, tp["question"], tp["target"], tp["alternatives"], tp["explanation"], "x") is None


async def test_translate_submission_combines_llm_and_rule_corrections(db, user_factory):
    from app.ai import tutor as T

    user = await user_factory(level="intermediate", native_language="english")
    plan = await en.ensure_daily_plan(db, user, TODAY)
    await en.start_plan(db, user, plan)
    items = await en.get_plan_items(db, plan.id)
    item = next(it for it in items if it.kind == "translate")
    item.payload = _permission_translate_payload()
    plan.awaiting_item_id = item.id
    await db.flush()

    # LLM finds the paraphrase and adds its own correction; deterministic rules
    # add the remaining mistakes too.
    llm = _FakeGradeLLM({
        "score": 85,
        "correct": True,
        "feedback": "Good translation — almost perfect!",
        "corrections": [{
            "original": "give the permission", "corrected": "give me permission",
            "category": "grammar", "explanation": "Say 'give me permission'.",
        }],
    })
    res = await en.submit_answer(
        db, user, plan, item, "Can l go to home early without the permission?",
        llm=llm, today=TODAY,
    )
    # LLM judged the grammar right; offline permission matching still keeps it correct.
    assert res.is_correct is True
    assert "Quick fix" in res.reply
    assert "_go to home_ → *go home*" in res.reply
    assert "_l_ → *I*" in res.reply
    mistakes = (await db.execute(select(Mistake).where(Mistake.user_id == user.id))).scalars().all()
    pairs = {(m.original.lower(), m.corrected.lower()) for m in mistakes}
    assert ("give the permission", "give me permission") in pairs
    assert ("go to home", "go home") in pairs
    assert ("l", "i") in pairs
    stored = (item.payload or {}).get("corrections") or []
    assert stored and any(c["original"] == "go to home" for c in stored)


async def test_translate_submission_offline_match_survives_strict_llm(db, user_factory):
    user = await user_factory(level="intermediate", native_language="english")
    plan = await en.ensure_daily_plan(db, user, TODAY)
    await en.start_plan(db, user, plan)
    items = await en.get_plan_items(db, plan.id)
    item = next(it for it in items if it.kind == "translate")
    item.payload = _permission_translate_payload()
    plan.awaiting_item_id = item.id
    await db.flush()

    llm = _FakeGradeLLM({"score": 40, "correct": False, "feedback": "Not quite.", "corrections": []})
    res = await en.submit_answer(
        db, user, plan, item, "Could you please give the permission to go home early, sir?",
        llm=llm, today=TODAY,
    )
    assert res.is_correct is True
    assert res.reply.startswith("✅")
    assert "give me permission" in res.reply


def test_format_hint_for_jumble_and_translate():
    jumble = PlanItem(
        kind="jumble", status="pending", user_id=1, plan_id=1,
        payload={"hint": "The sentence has 6 words and starts with *I*.", "words": ["a", "b"]},
    )
    assert en.format_hint(jumble) == "💡 *Hint:* The sentence has 6 words and starts with *I*."
    translate = PlanItem(
        kind="translate", status="pending", user_id=1, plan_id=1,
        payload={"hint": "Present simple for a daily habit. Start with “I drink…”."},
    )
    assert en.format_hint(translate) == "💡 *Hint:* Present simple for a daily habit. Start with “I drink…”."
    # Fallback hints when the payloads have none.
    assert en.format_hint(PlanItem(kind="jumble", status="pending", user_id=1, plan_id=1, payload={})) == (
        "💡 *Hint:* Start with the subject, then the verb, then the rest."
    )
    assert en.format_hint(PlanItem(kind="translate", status="pending", user_id=1, plan_id=1, payload={})) == (
        "💡 *Hint:* Keep it simple: subject + verb + object."
    )


def test_native_language_bank_and_helpers():
    langs = native_ai.language_list()
    assert len(langs) == 12
    assert [x["key"] for x in langs][:4] == ["english", "hindi", "tamil", "telugu"]
    assert {"key": "hindi", "label": "Hindi", "native": "हिंदी"} in langs
    assert {"key": "tamil", "label": "Tamil", "native": "தமிழ்"} in langs

    assert native_ai.label_for("tamil") == "Tamil" and native_ai.label_for(None) == "English"
    assert native_ai.parse_language("2") == "hindi"
    assert native_ai.parse_language("3") == "tamil"
    assert native_ai.parse_language("தமிழ்") == "tamil"
    assert native_ai.parse_language("explain in hindi please") == "hindi"
    assert native_ai.parse_language("klingon") is None
    assert native_ai.parse_language_choice("tamil") == "tamil"
    assert native_ai.parse_language_choice("in hindi") == "hindi"
    assert native_ai.parse_language_choice("5") == "kannada"
    assert native_ai.parse_language_choice("native language tamil") is None
    assert native_ai.is_skip_reply("skip") and native_ai.is_skip_reply("English")
    assert not native_ai.is_skip_reply("spanish")

    hindi = native_ai.translation_item("hindi", "2026-12-24")
    assert hindi["fallback"] is False and hindi["native_language"] == "hindi"
    assert hindi["lang_label"] == "Hindi"
    assert hindi["question"].startswith("Translate into English (Hindi):\n“")
    assert any(ord(c) > 0x900 for c in hindi["source"])  # Devanagari source sentence
    assert native_ai.translation_item("hindi", "2026-12-24") == hindi  # deterministic

    tamil = native_ai.translation_item("tamil", "2026-12-24")
    assert tamil["fallback"] is False and tamil["lang_label"] == "Tamil"
    assert tamil["question"].startswith("Translate into English (Tamil):\n“")

    english = native_ai.translation_item("english", "2026-12-24")
    assert english["fallback"] is True
    assert english["question"].startswith("Say it in English (English): ")
    assert english["target"] and english["hint"] and english["alternatives"]


# ── SRS ladder ─────────────────────────────────────────────────────────


async def test_srs_ladder_climbs_all_rungs_and_resets(db, user_factory):
    user = await user_factory(name="Meera")
    item = await en.add_vocab_word(db, user.id, word="commute", meaning="travel to work", example="I commute by bus.", due_on=D1)
    day = D1

    # Each correct recall climbs one rung: 1, 2, 4, 7, 14, 30, 60, 120 days.
    for rung in en.SRS_LADDER:
        await en.apply_vocab_review(db, item, True, day)
        assert item.interval_days == rung
        assert item.due_on == day + timedelta(days=rung)
        assert item.last_reviewed_on == day
        day = item.due_on
    expected_reps = len(en.SRS_LADDER)
    assert item.reps == expected_reps
    # Ease rises by 0.1 per correct review and caps at 3.0.
    assert item.ease == 3.0

    # Staying on the top rung never grows past 120 days.
    await en.apply_vocab_review(db, item, True, day)
    assert item.reps == expected_reps + 1 and item.interval_days == 120

    # A lapse resets reps, drops ease and brings the word back tomorrow.
    await en.apply_vocab_review(db, item, False, day)
    assert item.reps == 0 and item.lapses == 1
    assert item.ease == 2.8
    assert item.interval_days == 1 and item.due_on == day + timedelta(days=1)


# ── Lesson flow: jumble, translate, report ────────────────────────────


async def test_superfluency_lesson_flow_jumble_translate_report(db, brain, user_factory):
    user = await user_factory(name="Tester")
    today = local_today(TZ)
    topic = en.next_topic("intermediate", 0)

    res = await say(db, brain, user, "start lesson")
    assert res.intent == "start_lesson"
    assert res.replies[0].startswith(f"📖 *Today's lesson: {topic}* · 7 quick questions, about 5 minutes.")
    assert res.replies[1].startswith("📘 *English practice · 1/7 · Grammar*")

    plan = await en.get_plan_for_day(db, user.id, today)
    first = await en.get_item(db, plan.awaiting_item_id)

    res = await say(db, brain, user, right_answer(first))
    assert res.replies[1].startswith("📘 *English practice · 2/7 · Grammar*")
    second = await en.get_item(db, plan.awaiting_item_id)

    res = await say(db, brain, user, right_answer(second))
    assert res.intent == "lesson"
    jumble = await en.get_item(db, plan.awaiting_item_id)
    assert jumble.kind == "jumble" and jumble.position == 3
    jp = jumble.payload
    assert res.replies[1].startswith("🧩 *English practice · 3/7 · Word order*")
    assert "🧩 *Rearrange the words to make a correct sentence:*" in res.replies[1]
    assert "  ".join(jp["words"]) in res.replies[1]
    assert "_Type the full sentence in the correct order._" in res.replies[1]

    # Hint on a jumble shows its hint and keeps the question waiting.
    res = await say(db, brain, user, "hint")
    assert res.intent == "hint" and res.replies == [f"💡 *Hint:* {jp['hint']}"]
    assert plan.awaiting_item_id == jumble.id

    # Wrong order → reveals the target sentence and moves on to the translate step.
    res = await say(db, brain, user, "movie that last saw I week")
    assert res.intent == "lesson"
    assert res.replies[0] == f"❌ Not quite — the correct order is: *{jp['target']}*\n_{jp['explanation']}_"
    assert res.replies[1].startswith("🌐 *English practice · 4/7 · Translate*")
    await db.refresh(jumble)
    assert jumble.status == "done" and jumble.is_correct is False and jumble.score == 0.0
    await say(db, brain, user, "skip")  # skip the translate question
    res = await say(db, brain, user, "pause")

    # A fresh user also completes the perfect path.
    user2 = await user_factory(wa_id="919000000222", name="Perfect")
    res = await say(db, brain, user2, "start lesson")
    assert res.intent == "start_lesson"
    plan = await en.get_plan_for_day(db, user2.id, today)
    first = await en.get_item(db, plan.awaiting_item_id)
    await say(db, brain, user2, right_answer(first))
    second = await en.get_item(db, plan.awaiting_item_id)
    res = await say(db, brain, user2, right_answer(second))
    jumble = await en.get_item(db, plan.awaiting_item_id)
    assert jumble.kind == "jumble"

    res = await say(db, brain, user2, right_answer(jumble))
    assert res.replies[0] == (
        f"✅ Correct! That's the right word order.\n_{jumble.payload['explanation']}_"
    )
    translate = await en.get_item(db, plan.awaiting_item_id)
    assert translate.kind == "translate" and translate.position == 4
    tp = translate.payload
    assert res.replies[1].startswith("🌐 *English practice · 4/7 · Translate*")
    assert tp["question"] in res.replies[1]
    assert f"_Hint: {tp['hint']}_" in res.replies[1]
    assert "_Type your English translation in the chat._" in res.replies[1]

    res = await say(db, brain, user2, "hint")
    assert res.intent == "hint" and res.replies == [f"💡 *Hint:* {tp['hint']}"]

    # A translation that looks like an expense question must still be graded
    # as the lesson answer (not routed to the expense parser).
    translate.payload = {**tp, "target": "How much is this shirt?"}
    await db.flush()
    res = await say(db, brain, user2, "How much is this shirt?")
    assert res.intent == "lesson"
    assert res.replies[0].startswith("✅ Correct! That's a natural English translation.")
    assert res.replies[1].startswith("📚 *English practice · 5/7 · Vocabulary*")
    assert (await db.execute(select(func.count(Expense.id)).where(Expense.user_id == user2.id))).scalar() == 0

    # Vocab → sentence → speaking → completion, all correct.
    guard = 0
    last = None
    while plan.awaiting_item_id and guard < 10:
        guard += 1
        item = await en.get_item(db, plan.awaiting_item_id)
        answer = SAFE_SPEAK if item.kind == "speak" else right_answer(item)
        last = await say(db, brain, user2, answer)
    assert last is not None and last.intent == "lesson_complete"
    final = last.replies[-1]
    assert final.startswith("✅ Nice work — 18 words, clearly expressed.")
    assert "🎉 *Today's lesson is complete!*" in final
    assert f"*{topic}*" in final
    assert "Score: *99%* · 7/7 correct" in final
    assert "✅ Grammar 2/2" in final
    assert "✅ Word order 1/1" in final
    assert "✅ Translate 1/1" in final
    assert "✅ Vocabulary 1/1" in final
    assert "✅ Write a sentence 1/1" in final
    assert "✅ Speak 1/1" in final
    assert "🔥 Streak: *1 day*" in final
    assert "💎" not in final and "badge" not in final.lower()
    assert "🗣️ Say *report* to see your speaking report." in final
    assert f"Next up: *{en.next_topic('intermediate', 1)}*" in final

    await db.refresh(user2)
    assert not hasattr(user2, "gems") and not hasattr(user2, "badges")

    await db.refresh(plan)
    report = plan.report
    assert report["score"] == 99 and report["topic"] == topic
    assert report["items_done"] == 7 and report["items_total"] == 7
    assert report["fluency"] == 95 and report["grammar"] == 100 and report["vocabulary"] == 100
    assert report["words_spoken"] >= len(SPEAK_ANSWER.split())
    assert "Perfect accuracy — every answer right!" in report["strengths"]
    assert report["focus"] == ["Keep this accuracy going — try a roleplay or a harder level to stretch yourself."]
    assert report["next_steps"][0] == (
        f"Tomorrow: *{en.next_topic('intermediate', 1)}* — say *start lesson* when you're ready."
    )


async def test_skipped_and_wrong_lessons_still_save_report_without_rewards(db, user_factory):
    # Wrong grammar answer: score 84.3, no gamification rewards attached.
    wrong_user = await user_factory(wa_id="919000000301", name="Wrong")
    plan, last = await walk_plan(db, wrong_user, D1, wrong_kinds=("grammar",))
    assert plan.score == 84.3
    assert "💎" not in last.reply and "badge" not in last.reply.lower()

    # Skip the first question: 6/6 correct, report still reflects the skipped item.
    skip_user = await user_factory(wa_id="919000000302", name="Skipper")
    plan = await en.ensure_daily_plan(db, skip_user, D1)
    first, _ = await en.start_plan(db, skip_user, plan)
    await en.skip_current(db, skip_user, plan)
    guard = 0
    last = None
    while plan.awaiting_item_id and guard < 12:
        guard += 1
        item = await en.get_item(db, plan.awaiting_item_id)
        last = await en.submit_answer(db, skip_user, plan, item, right_answer(item), llm=None, today=D1)
        if last.plan_completed:
            break
    assert plan.status == "completed" and plan.score == 98.3
    assert last is not None and "💎" not in last.reply and "badge" not in last.reply.lower()
    assert plan.report["items_done"] == 6 and plan.report["items_total"] == 7


# ── Roleplay ───────────────────────────────────────────────────────────


CAFE_TURNS = [
    "I would like a cappuccino, please.",
    "Yes, I would like a chocolate muffin, please.",
    "A large one, please. I will have it here.",
    "I will pay by UPI. Thank you!",
]


async def test_roleplay_complete_flow_and_next_pick(db, brain, user_factory):
    user = await user_factory(name="Chatter")
    user.context = {"roleplay_completed": 4}
    await db.flush()

    res = await say(db, brain, user, "roleplay list")
    assert res.intent == "roleplay"
    assert res.replies[0].startswith("🎭 *Roleplay scenarios*")
    assert "*1)* ☕ Ordering at a café — Order a drink and a snack, choose a size, and pay." in res.replies[0]
    assert "*10)* ✈️ Airport check-in" in res.replies[0]
    assert "Say *roleplay* for the next one" in res.replies[0]

    res = await say(db, brain, user, "roleplay cafe")
    assert res.intent == "roleplay"
    start = res.replies[0]
    assert start.startswith("🎭 *Roleplay: ☕ Ordering at a café*")
    assert "_You're at a busy café in the morning._" in start
    assert "*Your goal:* Order a drink and a snack, choose a size, and pay." in start
    assert "*Barista:* Hi there! Welcome to Sunny Café. What can I get for you today?" in start
    assert "Reply in English as yourself. Say *hint* for help, *end roleplay* to stop, or *roleplay list* for other scenarios." in start

    state = rp.current_state(user)
    assert state["id"] == "cafe" and state["turn"] == 0
    overview = rp.overview(user)
    assert overview == {
        "active": True, "id": "cafe", "title": "Ordering at a café", "icon": "☕",
        "partner": "Barista", "turn": 1, "total_turns": 4, "completed": 4, "scenarios": 10,
    }

    replies = []
    for i, line in enumerate(CAFE_TURNS):
        res = await say(db, brain, user, line)
        assert res.intent == "roleplay"
        replies.append(res.replies[0])
        assert res.replies[0].startswith("✅ *Nice!*")
        assert "💎" not in res.replies[0]

    # Each turn advances the scripted partner reply.
    assert "*Barista:* Great choice! Would you like anything to eat with that?" in replies[0]
    assert "*Barista:* Sure! What size would you like, and is it for here or takeaway?" in replies[1]
    assert "*Barista:* Perfect — that's ₹250 altogether. How would you like to pay?" in replies[2]

    final = replies[3]
    assert "🎭 *Roleplay complete — Ordering at a café*" in final
    assert "*Score:* 100% · 4/4 turns · 4 on-topic replies" in final
    assert "Your order is ready at the counter. Enjoy!" in final
    assert "🌟 Excellent — that sounded natural!" in final
    assert "Say *roleplay* for another scenario, or *report* for your lesson speaking report." in final
    assert "💎" not in final and "badge" not in final.lower()

    assert rp.current_state(user) is None
    assert user.context["roleplay_completed"] == 5
    assert rp.overview(user) == {"active": False, "completed": 5, "scenarios": 10}
    assert (await db.execute(select(func.count(Mistake.id)).where(Mistake.user_id == user.id))).scalar() == 0

    # The progress command shows no gems/badges, just the report/roleplay hint.
    res = await say(db, brain, user, "progress")
    assert res.intent == "progress"
    assert "💎" not in res.replies[0] and "Badges:" not in res.replies[0]
    assert "Say *report* for your speaking report or *roleplay* to practise a conversation." in res.replies[0]

    # The next bare *roleplay* moves on to the scenario after the completed count.
    res = await say(db, brain, user, "roleplay")
    assert res.intent == "roleplay"
    assert res.replies[0].startswith("🎭 *Roleplay: 🏨 Hotel check-in*")
    assert "_You arrive at your hotel after a long journey._" in res.replies[0]


async def test_roleplay_hint_short_offtopic_grammar_slip_and_end(db, brain, user_factory):
    user = await user_factory(name="Learner")

    # Nothing running yet.
    res = await say(db, brain, user, "end roleplay")
    assert res.intent == "roleplay"
    assert res.replies[0] == (
        "There's no roleplay running right now. Say *roleplay* to start a real-life conversation — café, interview, doctor, hotel and more."
    )

    res = await say(db, brain, user, "roleplay weather")
    assert res.intent == "roleplay"
    assert res.replies[0].startswith("I couldn't find a scenario called “weather” 🤔")
    assert "🎭 *Roleplay scenarios*" in res.replies[0]

    res = await say(db, brain, user, "start roleplay about interview")
    assert res.intent == "roleplay"
    assert res.replies[0].startswith("🎭 *Roleplay: 💼 Job interview*")
    assert "*Interviewer:* Good morning! Thanks for coming in." in res.replies[0]
    await say(db, brain, user, "end roleplay")

    res = await say(db, brain, user, "roleplay cafe")
    assert res.replies[0].startswith("🎭 *Roleplay: ☕ Ordering at a café*")

    res = await say(db, brain, user, "hint")
    assert res.intent == "hint"
    assert res.replies[0].startswith("💡 *Hint:* Say what you'd like to drink")
    assert "_For example:_ I'd like a cappuccino, please." in res.replies[0]

    # One-word reply → asked for a full sentence, turn does not advance.
    res = await say(db, brain, user, "yes")
    assert res.intent == "roleplay"
    assert res.replies[0].startswith("🤔 Give me a full sentence — even three or four words is enough.\n💡 *Hint:*")
    assert rp.current_state(user)["turn"] == 0

    # Off-topic reply → gentle nudge with the hint, still advances.
    res = await say(db, brain, user, "The weather is really nice today.")
    assert res.intent == "roleplay"
    assert res.replies[0].startswith("🤔 *Keep going!*\n_Try working in:_")
    assert "*Barista:* Great choice! Would you like anything to eat with that?" in res.replies[0]
    assert "💎" not in res.replies[0]
    assert rp.current_state(user)["turn"] == 1

    # On-topic reply with a grammar slip → corrected and recorded to the notebook.
    # (Turn 2 is the snack question: "cake" keeps the turn on topic.)
    res = await say(db, brain, user, "She have a cake and I want it now.")
    assert res.intent == "roleplay"
    assert res.replies[0].startswith(
        "👍 *Good reply!*\n\n✏️ *Quick fix*\n• _She have_ → *She has*\n"
    )
    assert "*Barista:* Sure! What size would you like, and is it for here or takeaway?" in res.replies[0]
    assert "💎" not in res.replies[0]
    slipped = (await db.execute(select(Mistake).where(Mistake.user_id == user.id))).scalars().all()
    assert len(slipped) == 1
    assert (slipped[0].original, slipped[0].corrected, slipped[0].source) == ("She have", "She has", "roleplay")

    # End early: scored on what was completed, no completion state change.
    res = await say(db, brain, user, "end roleplay")
    assert res.intent == "roleplay"
    end = res.replies[0]
    assert end.startswith("🎭 *Roleplay ended — Ordering at a café*")
    # Off-topic turn scored 0.5, the corrected turn 0.7 → 60% average.
    assert "*Score:* 60% · 2/4 turns · 1 on-topic reply" in end
    assert "💎" not in end
    assert "Your order is ready at the counter. Enjoy!" in end
    assert "👍 Good job — a little more detail next time and you'll shine." in end
    assert "Roleplay complete" not in end
    assert rp.current_state(user) is None
    assert user.context.get("roleplay_completed", 0) == 0


async def test_roleplay_thanglish_turn_is_matched_but_not_graded(db, brain, user_factory):
    user = await user_factory(name="Karthik")
    res = await say(db, brain, user, "roleplay cafe")
    assert res.replies[0].startswith("🎭 *Roleplay: ☕ Ordering at a café*")

    # Thanglish is understood through its English gloss (coffee → on-topic) but
    # is never grammar-graded as an English answer.
    res = await say(db, brain, user, "naan oru coffee venum")
    assert res.intent == "roleplay"
    assert res.replies[0].startswith("✅ *Nice!*")
    assert "*Barista:* Great choice! Would you like anything to eat with that?" in res.replies[0]
    assert "💎" not in res.replies[0]
    assert (await db.execute(select(func.count(Mistake.id)).where(Mistake.user_id == user.id))).scalar() == 0
    state = rp.current_state(user)
    assert state["turn"] == 1 and state["matched"] == 1
    # 4 Thanglish words → no "fuller answer" bonus, clean (*not graded*) 0.3.
    assert state["scores"] == [0.8]

    res = await say(db, brain, user, "end roleplay")
    assert "💎" not in res.replies[0]
    assert rp.current_state(user) is None


# ── Speaking report command & progress text ───────────────────────────


async def test_report_command_and_progress_with_report(db, brain, user_factory):
    user = await user_factory(name="Speaker")
    today = local_today(TZ)
    topic = en.next_topic("intermediate", 0)

    res = await say(db, brain, user, "report")
    assert res.intent == "report"
    assert res.replies[0] == (
        "🗣️ *No speaking report yet.*\n\n"
        "Finish today's lesson and I'll score your fluency, grammar and vocabulary — "
        "then say *report* anytime to see your latest speaking report."
    )
    res = await say(db, brain, user, "speaking report")
    assert res.intent == "report" and res.replies[0].startswith("🗣️ *No speaking report yet.*")

    plan, _ = await walk_plan(db, user, today)
    assert plan.status == "completed" and plan.report is not None

    for phrase in ("report", "my report", "show my speaking report", "latest report"):
        res = await say(db, brain, user, phrase)
        assert res.intent == "report", phrase
        text = res.replies[0]
        assert text.startswith(f"🗣️ *Speaking report · {topic}*")
        assert "*Score:* 99% · *Words used:*" in text
        assert "*Fluency:* 95% · *Grammar:* 100% · *Vocabulary:* 100%" in text
        assert "✅ *What went well*" in text
        assert "Grammar: 2/2 correct" in text
        assert "Perfect accuracy — every answer right!" in text
        assert "🎯 *Focus next*" in text
        assert "Keep this accuracy going — try a roleplay or a harder level to stretch yourself." in text
        assert "👉 *Next steps*" in text
        assert f"Tomorrow: *{en.next_topic('intermediate', 1)}* — say *start lesson* when you're ready." in text
        assert "Try *roleplay* to practise a real-life conversation." in text
        assert "Say *review* to drill any open mistakes." in text
        assert "✏️ *Corrections*" not in text

    # "daily report" is still the day summary, not the speaking report.
    res = await say(db, brain, user, "daily report")
    assert res.intent == "summary"
    assert res.replies[0].startswith("🌙 *Your day, wrapped* · ")

    # Progress text uses the saved report and native language, with no gems/badges.
    res = await say(db, brain, user, "progress")
    assert res.intent == "progress"
    text = res.replies[0]
    assert "💎" not in text and "Badges:" not in text
    assert "🌐 Explanations in: English" in text
    assert "*Recent lessons*" in text and "*Skill accuracy*" in text
    assert "• Word order — *100%* (1/1)" in text and "• Translate — *100%* (1/1)" in text
    assert "Say *report* for your speaking report or *roleplay* to practise a conversation." in text

    # Explanations follow the learner's native language.
    user.native_language = "hindi"
    await db.flush()
    res = await say(db, brain, user, "progress")
    assert "🌐 Explanations in: Hindi" in res.replies[0]


# ── Native-language onboarding & lesson translate step ─────────────────


async def test_native_language_onboarding_numbered_picker(db, brain):
    user, created = await get_or_create_user(db, "919000000401", tz_name=TZ, name="Aarav")
    assert created and user.onboarding_step == "level"

    res = await say(db, brain, user, "hello")
    assert res.intent == "onboarding"
    assert "which level describes your English today?" in res.replies[0]

    res = await say(db, brain, user, "2")
    assert res.intent == "onboarding"
    assert user.onboarding_step == "native" and user.level == "intermediate"
    picker = res.replies[1]
    assert picker.startswith("Hi Aarav! 👋 One quick thing before we start.\n\n*Which language do you think in?*")
    assert "English stays the main focus." in picker
    assert "*1)* English\n" in picker
    assert "*2)* Hindi — हिंदी" in picker
    assert "*3)* Tamil — தமிழ்" in picker
    assert "*12)* Urdu — اردو" in picker
    assert "Reply with a number or the language name (e.g. _tamil_). You can change it anytime in Settings." in picker

    # A greeting at the native step re-prompts with the picker instead of skipping.
    res = await say(db, brain, user, "vanakkam")
    assert res.intent == "onboarding"
    assert "One quick thing before we start." in res.replies[0]
    assert user.onboarding_step == "native"

    res = await say(db, brain, user, "3")
    assert res.intent == "onboarding"
    assert res.replies[0] == (
        "Got it — I'll use *Tamil* for quick explanations and translation practice. "
        "You can change it anytime in Settings or with _native language tamil_."
    )
    assert res.replies[1].startswith("Here's what I can do:")
    assert user.onboarding_step == "done" and user.native_language == "tamil"

    # "explain in hindi" at the native step picks Hindi.
    user2, _ = await get_or_create_user(db, "919000000402", tz_name=TZ, name="Meera")
    res = await say(db, brain, user2, "beginner")
    assert user2.onboarding_step == "native" and user2.level == "beginner"
    res = await say(db, brain, user2, "explain in hindi")
    assert res.intent == "onboarding"
    assert res.replies[0].startswith("Got it — I'll use *Hindi*")
    assert user2.onboarding_step == "done" and user2.native_language == "hindi"


async def test_native_language_decides_the_translate_step(db, user_factory):
    hindi_user = await user_factory(wa_id="919000000411", name="H", native_language="hindi")
    tamil_user = await user_factory(wa_id="919000000412", name="T", native_language="tamil")
    eng_user = await user_factory(wa_id="919000000413", name="E")

    for learner, lang, label in ((hindi_user, "hindi", "Hindi"), (tamil_user, "tamil", "Tamil"), (eng_user, "english", "English")):
        plan = await en.ensure_daily_plan(db, learner, D1)
        await en.start_plan(db, learner, plan)
        items = await en.get_plan_items(db, plan.id)
        translate = next(it for it in items if it.kind == "translate")
        tp = translate.payload
        assert tp["native_language"] == lang and tp["lang_label"] == label
        assert tp["step"] == "translate"
        if lang == "english":
            assert tp["fallback"] is True
            assert tp["question"].startswith("Say it in English (English): ")
        else:
            assert tp["fallback"] is False
            assert tp["question"].startswith(f"Translate into English ({label}):\n“")
            assert en.grade_translate(tp, tp["target"])[0] is True
            if tp["alternatives"]:
                assert en.grade_translate(tp, tp["alternatives"][0])[0] is True
        assert en.grade_translate(tp, "completely wrong answer")[0] is False

    assert len(scenario_bank.SCENARIOS) == 10


# ── Dashboard API parity ───────────────────────────────────────────────


async def test_api_native_language_and_roleplay_overview(client):
    st = (await client.get("/api/state")).json()
    assert st["profile"]["native_language"] == "english"
    assert st["profile"]["native_language_label"] == "English"
    assert len(st["native_languages"]) == 12

    r = await client.patch("/api/profile", json={"native_language": "hindi"})
    assert r.status_code == 200
    p = r.json()["profile"]
    assert p["native_language"] == "hindi" and p["native_language_label"] == "Hindi"
    st = (await client.get("/api/state")).json()
    assert st["profile"]["native_language"] == "hindi"
    assert (await client.patch("/api/profile", json={"native_language": "klingon"})).status_code == 422

    ov = (await client.get("/api/overview")).json()
    assert ov["profile"]["native_language"] == "hindi"
    assert ov["roleplay"] == {"active": False, "completed": 0, "scenarios": 10}

    r = await client.post("/api/chat/send", json={"text": "roleplay cafe"})
    assert r.status_code == 200
    sent = r.json()
    assert sent["intent"] == "roleplay"
    assert sent["replies"][0].startswith("🎭 *Roleplay: ☕ Ordering at a café*")

    ov = (await client.get("/api/overview")).json()
    assert ov["roleplay"] == {
        "active": True, "id": "cafe", "title": "Ordering at a café", "icon": "☕",
        "partner": "Barista", "turn": 1, "total_turns": 4, "completed": 0, "scenarios": 10,
    }

    r = await client.post("/api/chat/send", json={"text": "I would like a cappuccino, please."})
    assert r.status_code == 200 and r.json()["intent"] == "roleplay"
    assert "💎" not in r.json()["replies"][0]
    ov = (await client.get("/api/overview")).json()
    assert ov["roleplay"]["turn"] == 2 and "gems" not in ov["profile"]

    r = await client.post("/api/chat/send", json={"text": "end roleplay"})
    assert r.status_code == 200 and r.json()["intent"] == "roleplay"
    assert r.json()["replies"][0].startswith("🎭 *Roleplay ended — Ordering at a café*")
    ov = (await client.get("/api/overview")).json()
    assert ov["roleplay"] == {"active": False, "completed": 0, "scenarios": 10}
    assert "gems" not in ov["profile"] and "badges" not in ov["profile"]
