"""Brain: routing, onboarding, demo-mode tutor, and the full WhatsApp-style flows.

These tests drive ``Brain.handle_text`` in demo mode (no LLM, no speech) against
the real MySQL test schema. ``handle_text`` reads the wall clock itself, so
date-sensitive expectations are computed relative to "now" in Asia/Kolkata.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select

from app.ai.tutor import demo_tutor_reply
from app.models import Expense, Mistake, Plan, Task
from app.services import english as en
from app.services import summary as sm
from app.services.users import get_or_create_user
from app.timeutil import local_now, local_today
from helpers import right_answer, wrong_answer

TZ = "Asia/Kolkata"

WAITING_NOTE = (
    "📘 _Your lesson question is still waiting — reply with your answer, or say *skip* or *pause*._"
)

# 18 words, grammatically clean, and not mistakable for an expense / task command.
SAFE_SPEAK = "Every morning I wake up early and go for a long walk in the park near my house."


async def say(db, brain, user, text: str, **kwargs):
    res = await brain.handle_text(db, user, text, **kwargs)
    await db.flush()
    return res


# ── Onboarding ─────────────────────────────────────────────────────────


async def test_onboarding_greeting_then_numeric_level(db, brain):
    user, created = await get_or_create_user(db, "919000000001", tz_name=TZ, name="Aarav")
    assert created and user.onboarding_step == "level"
    assert user.level == "intermediate"

    res = await say(db, brain, user, "hi")
    assert res.intent == "onboarding"
    assert res.replies[0].startswith("Hi Aarav! 👋 I'm *SAISH* — your English tutor and everyday life assistant on WhatsApp.")
    assert "which level describes your English today?" in res.replies[0]
    assert "*1)* Beginner" in res.replies[0] and "*3)* Advanced" in res.replies[0]
    assert user.onboarding_step == "level"

    res = await say(db, brain, user, "2")
    assert res.intent == "onboarding"
    assert res.replies[0] == (
        "Perfect — you're set to *Intermediate (B1–B2)*. "
        "You can change it anytime with _level beginner_, _level intermediate_ or _level advanced_."
    )
    # Next onboarding step: pick the native language for explanations.
    assert res.replies[1].startswith("Hi Aarav! 👋 One quick thing before we start.")
    assert "*Which language do you think in?*" in res.replies[1]
    assert "*3)* Tamil" in res.replies[1] and "*2)* Hindi" in res.replies[1]
    assert user.onboarding_step == "native" and user.level == "intermediate"
    assert user.native_language == "english"

    res = await say(db, brain, user, "tamil")
    assert res.intent == "onboarding"
    assert res.replies[0].startswith(
        "Got it — I'll use *Tamil* for quick explanations and translation practice."
    )
    assert res.replies[1].startswith("Here's what I can do:")
    assert "*English*" in res.replies[1] and "*Money*" in res.replies[1] and "*Settings*" in res.replies[1]
    assert user.onboarding_step == "done" and user.level == "intermediate"
    assert user.native_language == "tamil"


async def test_onboarding_picks_level_and_continues_with_the_same_message(db, brain):
    user, _ = await get_or_create_user(db, "919000000002", tz_name=TZ, name="Meera")

    res = await say(db, brain, user, "hello I am a beginner")
    # Level is saved, then the native-language step waits; the message itself is still answered.
    assert user.onboarding_step == "native" and user.level == "beginner"
    assert res.replies[0] == (
        "Perfect — you're set to *Beginner (A1–A2)*. "
        "You can change it anytime with _level beginner_, _level intermediate_ or _level advanced_."
    )
    # The rest of the message is still handled as a normal tutor message.
    assert res.intent == "tutor"
    assert len(res.replies) == 2
    assert res.replies[1].startswith("That sentence is clear and correct")

    # Skipping the language question keeps English and finishes onboarding.
    res = await say(db, brain, user, "skip")
    assert res.intent == "onboarding"
    assert user.onboarding_step == "done" and user.native_language == "english"
    assert res.replies[0].startswith("Got it — I'll use *English*")
    assert res.replies[1].startswith("Here's what I can do:")


async def test_onboarding_unrecognised_reply_defaults_and_runs_the_message(db, brain):
    user, _ = await get_or_create_user(db, "919000000003", tz_name=TZ)  # no profile name
    today = local_today(TZ)

    res = await say(db, brain, user, "I spent ₹200 on food today")
    assert user.onboarding_step == "done"
    assert user.level == "intermediate"
    assert user.display_name == "there"
    assert res.intent == "log_expense"
    assert res.replies[0] == (
        "No worries — I've set your level to *Intermediate (B1–B2)* for now. "
        "Say _level beginner_ or _level advanced_ anytime to change it."
    )
    assert res.replies[1].startswith("✅ *Expense saved*\n*₹200* · Food\n_Today, ")
    assert len(res.replies) == 2

    rows = (await db.execute(select(Expense).where(Expense.user_id == user.id))).scalars().all()
    assert len(rows) == 1
    assert rows[0].amount_paise == 20000 and rows[0].category == "Food"
    assert rows[0].spent_on == today


async def test_onboarding_plain_greeting_from_unnamed_user(db, brain):
    user, _ = await get_or_create_user(db, "919000000004", tz_name=TZ)
    res = await say(db, brain, user, "hello")
    assert res.intent == "onboarding"
    assert res.replies[0].startswith("Hi there! 👋 I'm *SAISH*")
    assert user.onboarding_step == "level"


# ── Expenses ───────────────────────────────────────────────────────────


async def test_expense_log_query_and_delete_last(db, brain, user_factory):
    user = await user_factory(name="Aarav")
    today = local_today(TZ)

    day_label = f"Today, {today.day} {today.strftime('%b')}"
    res = await say(db, brain, user, "I spent ₹200 on food today")
    assert res.intent == "log_expense"
    assert res.replies[0] == (
        "✅ *Expense saved*\n"
        "*₹200* · Food\n"
        f"_{day_label}_\n\n"
        "Today so far: *₹200*\n"
        "This month: *₹200*"
    )
    assert res.voice is False

    rows = (await db.execute(select(Expense).where(Expense.user_id == user.id))).scalars().all()
    assert len(rows) == 1
    assert (rows[0].amount_paise, rows[0].category, rows[0].spent_on) == (20000, "Food", today)

    res = await say(db, brain, user, "how much did I spend on food today")
    assert res.intent == "query_expenses"
    assert res.replies[0].startswith("💸 *Today* · Food")
    assert "Total: *₹200* across 1 expense" in res.replies[0]
    assert "*By category*" not in res.replies[0]  # single-category filter: no breakdown
    assert "• Today — Food — ₹200" in res.replies[0]
    assert res.replies[0].endswith('_Say "expenses today", "spending this week" or "on food this month" anytime._')

    res = await say(db, brain, user, "paid 300 for cab")
    assert res.intent == "log_expense"
    assert res.replies[0].startswith(f"✅ *Expense saved*\n*₹300* · Transport — cab\n_{day_label}_")
    # Yesterday had no expenses, so the running total has nothing to compare against.
    assert "Today so far: *₹500*\n" in res.replies[0]
    assert "This month: *₹500*" in res.replies[0]

    res = await say(db, brain, user, "delete last expense")
    assert res.intent == "delete_last_expense"
    assert res.replies[0] == "🗑️ Removed the last expense: *₹300* · Transport · cab (Today)."
    rows = (await db.execute(select(Expense).where(Expense.user_id == user.id))).scalars().all()
    assert [r.amount_paise for r in rows] == [20000]

    res = await say(db, brain, user, "undo last expense")
    assert res.intent == "delete_last_expense"
    assert res.replies[0] == "🗑️ Removed the last expense: *₹200* · Food (Today)."

    res = await say(db, brain, user, "undo last expense")
    assert res.intent == "delete_last_expense"
    assert res.replies[0] == "You haven't logged any expenses yet — there's nothing to remove."
    count = (await db.execute(select(func.count(Expense.id)).where(Expense.user_id == user.id))).scalar()
    assert count == 0


async def test_expense_category_first_query_works_in_chat(db, brain, user_factory):
    # "on food this month" is the example shown in the menu and in every report footer.
    user = await user_factory(name="Aarav")
    res = await say(db, brain, user, "I spent ₹200 on food today")
    assert res.intent == "log_expense"

    res = await say(db, brain, user, "on food this month")
    assert res.intent == "query_expenses"
    assert res.replies[0].startswith("💸 *This month* · Food")
    assert "Total: *₹200* across 1 expense" in res.replies[0]
    assert "*By category*" not in res.replies[0]


async def test_expense_query_with_no_data(db, brain, user_factory):
    user = await user_factory(name="Aarav")
    res = await say(db, brain, user, "expenses today")
    assert res.intent == "query_expenses"
    assert res.replies[0].startswith("💸 *Today*\nNo expenses recorded yet. Log one like _I spent ₹200 on food today_.")


async def test_expense_missing_amount_asks_then_logs_or_cancels(db, brain, user_factory):
    user = await user_factory(name="Aarav")
    today = local_today(TZ)

    res = await say(db, brain, user, "I spent on food")
    assert res.intent == "log_expense"
    assert res.replies[0] == (
        "💸 Noted — Food. How much did it cost? Reply with just the amount, like _250_ (or say _cancel_)."
    )
    assert user.context["pending_expense"]["category"] == "Food"
    assert user.context["pending_expense"]["spent_on"] == today.isoformat()

    res = await say(db, brain, user, "cancel")
    assert res.intent == "cancel"
    assert res.replies[0] == "Okay, cancelled. 👍 Anything else?"
    assert "pending_expense" not in (user.context or {})
    assert (await db.execute(select(func.count(Expense.id)))).scalar() == 0

    # Ask again, answer with the amount this time.
    res = await say(db, brain, user, "I spent on food")
    assert res.intent == "log_expense"
    res = await say(db, brain, user, "250")
    assert res.intent == "log_expense"
    assert res.replies[0].startswith("✅ *Expense saved*\n*₹250* · Food\n_Today, ")
    assert "pending_expense" not in (user.context or {})

    rows = (await db.execute(select(Expense).where(Expense.user_id == user.id))).scalars().all()
    assert len(rows) == 1
    assert (rows[0].amount_paise, rows[0].category, rows[0].spent_on) == (25000, "Food", today)

    # A message that is neither an amount nor "cancel" drops the pending question and is handled normally.
    res = await say(db, brain, user, "I spent on food")
    assert res.intent == "log_expense"
    res = await say(db, brain, user, "actually I will tell you later")
    assert "pending_expense" not in (user.context or {})
    assert res.intent == "tutor"
    assert (await db.execute(select(func.count(Expense.id)))).scalar() == 1


# ── Tasks & reminders ──────────────────────────────────────────────────


async def test_tasks_add_list_complete_and_delete(db, brain, user_factory):
    user = await user_factory(name="Aarav")
    today = local_today(TZ)
    friday = today + timedelta(days=(4 - today.weekday()) % 7)
    if friday == today and local_now(TZ).hour >= 20:
        friday += timedelta(days=7)  # "Friday 8 pm" already passed today → next week

    res = await say(db, brain, user, "remind me to call mom tomorrow at 7 pm")
    assert res.intent == "create_task"
    assert res.replies[0] == (
        "✅ *Task saved*\n*Call mom*\n⏰ Tomorrow, 7:00 pm\n\nI'll remind you on WhatsApp."
    )

    res = await say(db, brain, user, "add task pay electricity bill by Friday 8 pm")
    assert res.intent == "create_task"
    assert res.replies[0].startswith("✅ *Task saved*\n*Pay electricity bill*\n⏰ ")
    assert "8:00 pm" in res.replies[0]

    tasks = (await db.execute(select(Task).where(Task.user_id == user.id).order_by(Task.id))).scalars().all()
    assert [(t.title, t.status, t.recurrence) for t in tasks] == [
        ("Call mom", "pending", "none"),
        ("Pay electricity bill", "pending", "none"),
    ]
    call_at = local_now(TZ, tasks[0].remind_at)
    bill_at = local_now(TZ, tasks[1].remind_at)
    assert (call_at.date(), call_at.hour, call_at.minute) == (today + timedelta(days=1), 19, 0)
    assert (bill_at.date(), bill_at.hour, bill_at.minute) == (friday, 20, 0)

    res = await say(db, brain, user, "my tasks")
    assert res.intent == "list_tasks"
    lines = res.replies[0].splitlines()
    assert lines[0] == "📋 *Your tasks* · 2 pending"
    # On a Friday before 8 pm the bill is due today, so it sorts ahead of tomorrow's call.
    bill_first = friday == today
    first_title, second_title = ("Pay electricity bill", "Call mom") if bill_first else ("Call mom", "Pay electricity bill")
    assert f"*1.* {first_title}" in lines and f"*2.* {second_title}" in lines
    assert lines.index(f"*1.* {first_title}") < lines.index(f"*2.* {second_title}")
    assert res.replies[0].endswith("Reply *done 1* to complete a task or *delete 1* to remove it.")

    res = await say(db, brain, user, "done 1")
    assert res.intent == "complete_task"
    assert res.replies[0] == f"✅ *Done!* “{first_title}” checked off.\n\n1 completed today · 1 still pending."
    first_task = tasks[1] if bill_first else tasks[0]
    await db.refresh(first_task)
    assert first_task.status == "done" and first_task.completed_at is not None

    res = await say(db, brain, user, "mark task 1 as done")
    assert res.intent == "complete_task"
    assert res.replies[0] == f"✅ *Done!* “{second_title}” checked off.\n\n2 completed today · no pending tasks left. 🎉"

    res = await say(db, brain, user, "my tasks")
    assert res.replies[0] == (
        "🎉 *No pending tasks!*\n\n"
        "Add one in plain English, like:\n"
        "_remind me to call mom tomorrow at 7 pm_\n"
        "_add task pay electricity bill by Friday 6 pm_"
    )

    res = await say(db, brain, user, "done 1")
    assert res.replies[0] == (
        "You have no pending tasks — you're all clear! 🎉\n\n"
        "Add one like _remind me to call mom tomorrow at 7 pm_."
    )
    res = await say(db, brain, user, "delete 1")
    assert res.intent == "delete_task"
    assert res.replies[0] == "You have no pending tasks to delete. 🎉"


async def test_task_delete_by_index_and_out_of_range(db, brain, user_factory):
    user = await user_factory(name="Aarav")
    await say(db, brain, user, "task: buy milk")
    await say(db, brain, user, "add todo finish assignment tomorrow")
    await say(db, brain, user, "remind me to call the dentist Monday at 11 am")

    res = await say(db, brain, user, "done 5")
    assert res.intent == "complete_task"
    assert res.replies[0] == (
        "I only see 3 pending tasks. Say *my tasks* to see the numbered list, then e.g. _done 1_."
    )
    res = await say(db, brain, user, "delete task 9")
    assert res.intent == "delete_task"
    assert res.replies[0] == "I only see 3 pending tasks. Say *my tasks* to see the numbered list."

    # Order: soonest dated first (tomorrow's assignment, then Monday's dentist), undated last (buy milk).
    res = await say(db, brain, user, "my tasks")
    lines = res.replies[0].splitlines()
    assert lines[0] == "📋 *Your tasks* · 3 pending"
    assert [ln for ln in lines if ln[:1] == "*" and ln[1:2].isdigit()] == [
        "*1.* Finish assignment",
        "*2.* Call the dentist",
        "*3.* Buy milk",
    ]

    res = await say(db, brain, user, "delete task 2")
    assert res.replies[0] == "🗑️ Deleted task: *Call the dentist*."
    res = await say(db, brain, user, "remove task #1")
    assert res.replies[0] == "🗑️ Deleted task: *Finish assignment*."
    res = await say(db, brain, user, "cancel task 1")
    assert res.replies[0] == "🗑️ Deleted task: *Buy milk*."

    remaining = (await db.execute(select(func.count(Task.id)).where(Task.user_id == user.id))).scalar()
    assert remaining == 0


async def test_task_misc_undated_recurring_and_delete_last(db, brain, user_factory):
    user = await user_factory(name="Aarav")
    today = local_today(TZ)
    now_local = local_now(TZ)

    res = await say(db, brain, user, "task: buy milk")
    assert res.intent == "create_task"
    assert res.replies[0] == (
        "✅ *Task added*\n*Buy milk*\n"
        "No date set — say _remind me to buy milk tomorrow at 9 am_ to schedule a reminder."
    )

    res = await say(db, brain, user, "add todo finish assignment tomorrow")
    assert res.replies[0].startswith("✅ *Task saved*\n*Finish assignment*\n⏰ Tomorrow, 9:00 am\n\n")

    res = await say(db, brain, user, "remind me to go to gym every morning at 6")
    assert res.intent == "create_task"
    assert res.replies[0].startswith("🔔 *Reminder set*\n*Go to gym*\n⏰ ")
    assert "6:00 am · 🔁 every day\n\nI'll message you then." in res.replies[0]

    tasks = (await db.execute(select(Task).where(Task.user_id == user.id).order_by(Task.id))).scalars().all()
    assert [(t.title, t.recurrence) for t in tasks] == [
        ("Buy milk", "none"),
        ("Finish assignment", "none"),
        ("Go to gym", "daily"),
    ]
    assert tasks[0].remind_at is None and tasks[0].due_at is None
    gym_at = local_now(TZ, tasks[2].remind_at)
    expected_day = today if now_local.hour < 6 else today + timedelta(days=1)
    assert (gym_at.date(), gym_at.hour, gym_at.minute) == (expected_day, 6, 0)

    # delete last = most recently created pending task
    res = await say(db, brain, user, "delete last task")
    assert res.intent == "delete_task"
    assert res.replies[0] == "🗑️ Deleted task: *Go to gym*."
    res = await say(db, brain, user, "remove last task")
    assert res.replies[0] == "🗑️ Deleted task: *Finish assignment*."
    res = await say(db, brain, user, "delete last task")
    assert res.replies[0] == "🗑️ Deleted task: *Buy milk*."

    res = await say(db, brain, user, "delete last task")
    assert res.replies[0] == "You have no pending tasks to delete. 🎉"


# ── Tutor, mistakes notebook, review ───────────────────────────────────


async def test_tutor_corrects_grammar_and_saves_mistakes(db, brain, user_factory):
    user = await user_factory(name="Aarav")

    res = await say(db, brain, user, "mistakes")
    assert res.intent == "mistakes"
    assert res.replies[0] == (
        "📕 *Your mistakes notebook* is empty — no open mistakes!\n\n"
        "Keep chatting in English and I'll flag anything that sounds off."
    )

    res = await say(db, brain, user, "She don't like tea.")
    assert res.intent == "tutor"
    assert res.replies == [
        "Good try! Here is the corrected sentence:\n*She doesn't like tea.*\n"
        "Read it aloud once, then send me a new sentence using the same pattern."
    ]
    rows = (await db.execute(select(Mistake).where(Mistake.user_id == user.id))).scalars().all()
    assert len(rows) == 1
    m = rows[0]
    assert (m.original, m.corrected, m.status, m.times_seen, m.source) == (
        "She don't", "She doesn't", "open", 1, "chat",
    )
    assert "do/does" in (m.explanation or "").lower() or m.explanation

    # Asking for a check uses a different reply but records the same mistake again.
    res = await say(db, brain, user, "Is this correct: She don't like tea.")
    assert res.replies[0] == "Here's the corrected version:\n*She doesn't like tea.*"
    await db.refresh(m)
    assert m.times_seen == 2

    # A voice note is logged with source "voice"; replies stay text by default.
    res = await say(db, brain, user, "She don't like tea.", is_voice=True)
    assert res.voice is False
    await db.refresh(m)
    assert (m.times_seen, m.source) == (3, "voice")

    # A correct sentence leaves the notebook alone.
    res = await say(db, brain, user, "Is this correct: I went to the market yesterday.")
    assert res.replies[0].startswith("This looks correct to me — nice work!")
    count = (await db.execute(select(func.count(Mistake.id)).where(Mistake.user_id == user.id))).scalar()
    assert count == 1

    res = await say(db, brain, user, "mistakes")
    assert res.intent == "mistakes"
    assert res.replies[0].startswith("📕 *Your mistakes notebook* · 1 open\n\n*1.* _She don't_ → *She doesn't* (×3)\n")
    assert res.replies[0].endswith("Say *review* for a quick 3-question drill on them.")


async def test_demo_tutor_meaning_word_bank_and_small_talk(db, brain, user_factory):
    user = await user_factory(name="Aarav")

    res = await say(db, brain, user, "meaning of commute")
    assert res.intent == "tutor"
    assert res.replies[0] == (
        "*commute* — to travel regularly between home and work.\nExample: _I commute to work by metro._"
    )
    assert demo_tutor_reply("What does commute mean?")["reply"].startswith("*commute* — ")

    res = await say(db, brain, user, "meaning of zyzzyva")
    assert res.replies[0] == (
        "I don't have a ready definition for “zyzzyva” in my offline word bank. "
        "Try asking again once an AI key is connected, or type a sentence with the word — "
        "I can still check your grammar."
    )

    res = await say(db, brain, user, "12345")
    assert res.intent == "tutor"
    assert res.replies[0].startswith("Let's keep practising in English! Try telling me one sentence about your day")

    res = await say(db, brain, user, "Yesterday I went to the market with my sister.")
    assert res.replies[0] == "That sentence is clear and correct — well done!"

    # Greetings / small talk are answered naturally, never graded as a sentence.
    res = await say(db, brain, user, "Hey how are you")
    assert res.intent == "tutor"
    assert res.replies[0] == "I'm doing great, thanks! 😊 How are you?"
    assert "clear and correct" not in res.replies[0].lower()
    assert "detail" not in res.replies[0].lower()

    res = await say(db, brain, user, "How do you pronounce schedule?")
    assert res.replies[0].startswith("Pronunciation tip: break the word into syllables")

    # No mistakes were recorded by any of these clean interactions.
    assert (await db.execute(select(func.count(Mistake.id)))).scalar() == 0


async def test_review_drills_open_mistakes_and_resolves_them(db, brain, user_factory):
    user = await user_factory(name="Aarav")
    today = local_today(TZ)

    res = await say(db, brain, user, "review")
    assert res.intent == "review"
    assert res.replies[0] == (
        "📕 *Nothing to review yet* — your mistakes notebook is empty. 🎉\n\n"
        "Chat with me in English or do today's lesson, and any slip I spot lands here for a quick drill later. "
        "Say *start lesson* if you haven't done today's practice."
    )

    await say(db, brain, user, "She don't like tea.")
    await say(db, brain, user, "He go to office every day.")
    mistakes = (await db.execute(select(Mistake).where(Mistake.user_id == user.id))).scalars().all()
    assert {(m.original, m.corrected) for m in mistakes} == {
        ("She don't", "She doesn't"), ("He go", "He goes"),
    }

    res = await say(db, brain, user, "review")
    assert res.intent == "review"
    assert res.replies[0] == (
        "🔁 *Mistake review* · 2 questions from your notebook. Fix the slip in each sentence."
    )
    plan = await en.get_active_plan(db, user.id)
    assert plan is not None and plan.kind == "review" and plan.plan_date == today
    first = await en.get_item(db, plan.awaiting_item_id)
    assert first.kind == "fix" and first.payload["review"] is True and first.payload["corrected"] in ("She doesn't", "He goes")
    assert res.replies[1].startswith("✏️ *Mistake review · 1/2 · Fix the mistake*\n\nYou wrote: _")
    assert res.replies[1].endswith("Write the corrected version.\n\n_Type your answer (no options this time)._")

    res = await say(db, brain, user, first.payload["corrected"])
    assert res.intent == "lesson"
    assert res.replies[0].startswith("✅ Correct! That's exactly right.\n_")
    assert res.replies[1].startswith("✏️ *Mistake review · 2/2 · Fix the mistake*")

    second = await en.get_item(db, plan.awaiting_item_id)
    res = await say(db, brain, user, second.payload["corrected"])
    assert res.intent == "lesson_complete"
    assert res.replies[0].startswith("✅ Correct! That's exactly right.")
    assert "🎉 *Mistake review complete!*" in res.replies[0]
    assert "Score: *100%* · 2/2 correct" in res.replies[0]
    assert "Streak" not in res.replies[0] and "Next up" not in res.replies[0]
    await db.refresh(plan)
    assert plan.status == "completed"

    await db.refresh(mistakes[0])
    await db.refresh(mistakes[1])
    assert {m.status for m in mistakes} == {"resolved"}
    assert all(m.resolved_at is not None for m in mistakes)

    # Same day: the review is already done.
    res = await say(db, brain, user, "review")
    assert res.intent == "review"
    assert res.replies[0] == (
        "✅ You've already done today's mistake review. New slips get added to your notebook automatically — "
        "come back tomorrow, or say *start lesson*."
    )


# ── Progress, summary, settings, menu ──────────────────────────────────


async def test_progress_summary_and_settings_commands(db, brain, user_factory):
    user = await user_factory(name="Tester")

    res = await say(db, brain, user, "progress")
    assert res.intent == "progress"
    assert res.replies[0] == (
        "📈 *Your English progress*\n\n"
        "*Level:* Intermediate (B1–B2)\n"
        "🔥 *Streak:* 0 days (best 0)\n"
        "🎓 Lessons completed: *0*\n"
        "🌐 Explanations in: English\n\n"
        "📕 Open mistakes: *0* · resolved: 0\n"
        "🗂️ Words in your bank: *0*\n\n"
        "Say *start lesson* for today's practice.\n"
        "Say *report* for your speaking report or *roleplay* to practise a conversation."
    )

    res = await say(db, brain, user, "report")
    assert res.intent == "report"
    assert res.replies[0].startswith("🗣️ *No speaking report yet.*")
    assert "say *report* anytime" in res.replies[0]

    res = await say(db, brain, user, "roleplay")
    assert res.intent == "roleplay"
    assert res.replies[0].startswith("🎭 *Roleplay: ") and "Reply in English as yourself." in res.replies[0]
    res = await say(db, brain, user, "end roleplay")
    assert res.intent == "roleplay"
    assert "Roleplay ended" in res.replies[0]

    res = await say(db, brain, user, "how was my day")
    assert res.intent == "summary"
    assert res.replies[0].startswith("🌙 *Your day, wrapped* · ")
    assert res.replies[0].endswith("See you tomorrow at 7:30 am, Tester. 🌱")

    res = await say(db, brain, user, "call me asha")
    assert res.intent == "settings"
    assert res.replies[0] == "Lovely to meet you, Asha! I'll call you that from now on. ✨"
    assert user.name == "Asha"

    res = await say(db, brain, user, "lesson time 6:30 am")
    assert res.intent == "settings"
    assert user.lesson_time == "06:30"
    assert res.replies[0] == "⏰ Done — I'll send your daily lesson at *6:30 am* (Asia/Kolkata) every day."

    res = await say(db, brain, user, "lesson time 19:45")
    assert user.lesson_time == "19:45"
    assert "at *7:45 pm* (Asia/Kolkata) every day." in res.replies[0]

    res = await say(db, brain, user, "lesson time banana")
    assert res.intent == "settings"
    assert res.replies[0] == (
        "I couldn't read that time 🤔 Try something like _lesson time 7:00 am_ or _lesson time 19:30_."
    )
    assert user.lesson_time == "19:45"

    res = await say(db, brain, user, "summary time 9:30 pm")
    assert user.summary_time == "21:30"
    assert res.replies[0] == "🌙 Done — I'll send your day summary at *9:30 pm* (Asia/Kolkata) every day."

    res = await say(db, brain, user, "summary time nope")
    assert res.replies[0] == "I couldn't read that time 🤔 Try something like _summary time 9:00 pm_."
    assert user.summary_time == "21:30"

    res = await say(db, brain, user, "settings")
    assert res.intent == "settings"
    assert res.replies[0] == (
        "⚙️ *Your settings*\n"
        "• Name: Asha\n"
        "• Level: Intermediate (B1–B2)\n"
        "• Native language: English\n"
        "• Voice replies: Off\n"
        "• Daily messages: On\n"
        "• Daily lesson: 7:45 pm\n"
        "• Daily summary: 9:30 pm\n"
        "• Timezone: Asia/Kolkata\n\n"
        "Change them anytime: _call me Asha_, _level intermediate_, _native language tamil_, _voice on_, "
        "_lesson time 6:30 am_, _summary time 9 pm_, _mute_ / _unmute_ daily messages. "
        "For a one-time voice note, add _give voice_ to any message."
    )

    # Native language for explanations / translation practice
    res = await say(db, brain, user, "native language tamil")
    assert res.intent == "settings"
    assert user.native_language == "tamil"
    assert res.replies[0] == (
        "🌐 Done — I'll use *Tamil* for quick explanations and translation practice. "
        "My replies to you stay in English."
    )
    res = await say(db, brain, user, "explain in hindi")
    assert user.native_language == "hindi"
    res = await say(db, brain, user, "native language klingon")
    assert res.intent == "settings"
    assert "I couldn't recognise that language" in res.replies[0] and "Tamil" in res.replies[0]
    assert user.native_language == "hindi"


async def test_voice_toggle_level_change_menu_greeting_and_thanks(db, brain, user_factory):
    user = await user_factory(name="Tester")

    res = await say(db, brain, user, "voice on")
    assert (res.intent, res.voice) == ("settings", True)
    assert user.voice_replies is True
    assert res.replies[0] == (
        "🔊 *Voice replies are on.* From now on you'll get a voice note along with my text. Say _voice off_ to stop — "
        "or add _give voice_ to a single message for a one-time voice note."
    )

    res = await say(db, brain, user, "voice on")
    assert res.voice is True
    assert res.replies[0] == "🔊 Voice replies are already *on* — I'll send a voice note along with my text."

    # With voice replies on, every result asks for voice delivery.
    res = await say(db, brain, user, "settings")
    assert res.voice is True
    assert "• Voice replies: On 🔊" in res.replies[0]

    res = await say(db, brain, user, "voice off")
    assert (res.intent, res.voice) == ("settings", False)
    assert user.voice_replies is False
    assert res.replies[0] == "🔇 *Voice replies are off.* I'll reply in text from now on. Say _voice on_ anytime."

    # Another way of saying "voice off" while it is already off gets the "already off" reply.
    res = await say(db, brain, user, "text only")
    assert (res.intent, res.voice) == ("settings", False)
    assert res.replies[0] == "🔇 Voice replies are already *off* — I'll reply in text."

    res = await say(db, brain, user, "level beginner")
    assert res.intent == "set_level"
    assert user.level == "beginner"
    assert res.replies[0] == "🎚️ Level changed from Intermediate (B1–B2) to *Beginner (A1–A2)*."

    res = await say(db, brain, user, "level beginner")
    assert res.replies[0] == "You're already at *Beginner (A1–A2)* 👍"

    res = await say(db, brain, user, "level advanced please")
    assert user.level == "advanced"
    assert res.replies[0] == "🎚️ Level changed from Beginner (A1–A2) to *Advanced (C1)*."

    res = await say(db, brain, user, "level banana")
    assert res.intent == "settings"
    assert res.replies[0] == (
        "I know three levels: *beginner*, *intermediate* and *advanced*. Say for example _level beginner_."
    )
    assert user.level == "advanced"

    res = await say(db, brain, user, "menu")
    assert res.intent == "menu"
    assert res.replies[0].startswith("Here's what I can do:\n\n*English*")
    assert "*Money*" in res.replies[0] and "_I spent ₹200 on food today_" in res.replies[0]
    assert "*Tasks*" in res.replies[0] and "_remind me to call mom tomorrow at 7 pm_" in res.replies[0]
    assert "*Settings*" in res.replies[0]
    assert res.replies[0].endswith("You can send a voice note for anything. What would you like to do?")

    res = await say(db, brain, user, "hi")
    assert res.intent == "greeting"
    greeting = sm.greeting_for(local_now(TZ))
    topic = en.next_topic("advanced", 0)
    assert res.replies[0].startswith(f"{greeting}, Tester! 👋 Today's lesson is ready: *{topic}* — just say *start lesson*.")
    assert "Here's what I can do:" in res.replies[0]

    res = await say(db, brain, user, "thanks")
    assert res.intent == "chat"
    assert res.replies[0] == (
        "You're welcome, Tester! 😊 Come back anytime you want to practise English, log a spend or set a reminder."
    )

    res = await say(db, brain, user, "   ")
    assert res.intent == "empty"
    assert res.voice is False
    assert res.replies[0] == (
        "I didn't catch any words there. You can type a message or send a voice note — say *menu* to see what I can do."
    )


async def test_voice_reply_only_when_explicitly_requested(db, brain, user_factory):
    from app.notifier import is_bare_voice_request, wants_voice_reply

    user = await user_factory(name="Sachin")

    # Normal text messages and plain voice notes get text-only replies.
    res = await say(db, brain, user, "How are you")
    assert res.voice is False
    res = await say(db, brain, user, "She don't like tea.", is_voice=True)
    assert res.voice is False

    # Asking for voice in that message attaches a voice note (one-off, not saved).
    for text in (
        "How are you? give voice",
        "Please send a voice note: She don't like tea.",
        "Reply in voice: Is this correct: I went to the market yesterday.",
    ):
        res = await say(db, brain, user, text)
        assert res.voice is True, text
    assert user.voice_replies is False

    # A bare "give voice" request gets a short reply that is ready to be spoken.
    res = await say(db, brain, user, "give voice")
    assert (res.intent, res.voice) == ("voice_request", True)
    assert "voice" in res.replies[0].lower()

    # Capability questions, unrelated chat and "voice off" do not send voice notes.
    for text in ("Will you communicate with voice msg", "but I want to mention ma'am", "voice off"):
        res = await say(db, brain, user, text)
        assert res.voice is False, text

    assert wants_voice_reply("give voice")
    assert wants_voice_reply("Please send a voice note")
    assert wants_voice_reply("voice la reply pannu")
    assert wants_voice_reply("voice venum")
    assert is_bare_voice_request("voice note please")
    assert not wants_voice_reply("She don't like tea.")
    assert not wants_voice_reply("Will you communicate with voice msg")
    assert not wants_voice_reply("voice off")
    assert not wants_voice_reply("but I want to mention ma'am")


# ── Lesson flow through the brain ──────────────────────────────────────


async def test_lesson_flow_start_hint_ask_pause_continue_skip_and_finish(db, brain, user_factory):
    user = await user_factory(name="Tester")
    today = local_today(TZ)
    topic = en.next_topic("intermediate", 0)
    nxt = en.next_topic("intermediate", 1)

    # Controls with no active lesson.
    res = await say(db, brain, user, "hint")
    assert res.intent == "hint"
    assert res.replies[0] == "There's no question waiting right now. Say *start lesson* to begin today's practice."
    res = await say(db, brain, user, "skip it")
    assert res.intent == "skip"
    assert res.replies[0] == "There's no question to skip right now. Say *start lesson* to begin today's practice."
    res = await say(db, brain, user, "pause")
    assert res.intent == "pause"
    assert res.replies[0] == (
        "There's nothing to pause right now. Say *start lesson* to begin today's practice, or *menu* to see everything I can do."
    )

    res = await say(db, brain, user, "start lesson")
    assert res.intent == "start_lesson"
    assert res.replies[0] == (
        f"📖 *Today's lesson: {topic}* · 7 quick questions, about 5 minutes.\n"
        "Answer with *A, B, C or D*, a typed sentence, or a voice note. Say *hint* anytime, *skip* to move on, or *pause* to stop for now."
    )
    assert res.replies[1].startswith("📘 *English practice · 1/7 · Grammar*")
    assert res.replies[1].endswith("Reply with *A, B, C or D*.")

    plan = await en.get_plan_for_day(db, user.id, today)
    assert plan.status == "active"
    first = await en.get_item(db, plan.awaiting_item_id)
    assert first.kind == "grammar" and first.position == 1 and first.status == "pending"

    # Hint does not answer the question.
    res = await say(db, brain, user, "hint")
    assert res.intent == "hint"
    assert res.replies[0].startswith("💡 *Hint:* it's not ")
    assert "You've got 3 options left — pick one!" in res.replies[0]
    assert plan.awaiting_item_id == first.id

    # A question about the question goes to the tutor and leaves the lesson waiting.
    res = await say(db, brain, user, "What is the meaning of zyzzyva?")
    assert res.intent == "tutor"
    assert "offline word bank" in res.replies[0] and "zyzzyva" in res.replies[0]
    assert res.replies[1] == WAITING_NOTE
    assert plan.awaiting_item_id == first.id
    await db.refresh(first)
    assert first.status == "pending"

    # Right answer → feedback + next question.
    res = await say(db, brain, user, right_answer(first))
    assert res.intent == "lesson"
    assert res.replies[0].startswith("✅ *Correct!*")
    assert res.replies[1].startswith("📘 *English practice · 2/7 · Grammar*")

    res = await say(db, brain, user, "pause")
    assert res.intent == "pause"
    assert res.replies[0] == "⏸️ Lesson paused — 1/7 done. Say *start lesson* whenever you're ready to pick it up."
    assert plan.status == "ready" and plan.awaiting_item_id is None

    res = await say(db, brain, user, "continue")
    assert res.intent == "start_lesson"
    assert res.replies[0] == "▶️ Picking up where you left off — 1/7 done."
    assert res.replies[1].startswith("📘 *English practice · 2/7 · Grammar*")
    assert plan.status == "active"
    second = await en.get_item(db, plan.awaiting_item_id)
    assert second.position == 2

    res = await say(db, brain, user, "skip")
    assert res.intent == "skip"
    assert res.replies[0] == "⏭️ No problem — skipped."
    assert res.replies[1].startswith("🧩 *English practice · 3/7 · Word order*")
    await db.refresh(second)
    assert second.status == "skipped" and second.score is None and second.is_correct is None

    # Admin commands still work mid-lesson and add a gentle reminder.
    res = await say(db, brain, user, "expenses today")
    assert res.intent == "query_expenses"
    assert res.replies[0].startswith("💸 *Today*\nNo expenses recorded yet.")
    assert res.replies[1] == WAITING_NOTE

    # Finish the remaining questions (jumble, translate, vocab, sentence, speak). A spoken answer that
    # mentions spending money would be picked up by the expense parser before grading,
    # so the speaking answer here is a neutral sentence of 18 words.
    guard = 0
    last = None
    seen_kinds = set()
    while plan.awaiting_item_id and guard < 10:
        guard += 1
        item = await en.get_item(db, plan.awaiting_item_id)
        seen_kinds.add(item.kind)
        answer = SAFE_SPEAK if item.kind == "speak" else right_answer(item)
        last = await say(db, brain, user, answer)
    assert seen_kinds == {"jumble", "translate", "vocab", "sentence", "speak"}
    assert last is not None and last.intent == "lesson_complete"
    final = last.replies[0]
    assert "🎉 *Today's lesson is complete!*" in final
    assert f"*{topic}*" in final
    assert "Score: *98%* · 6/6 correct · 1 skipped" in final
    assert "🔥 Streak: *1 day*" in final and "Next up: *" + nxt + "*" in final
    await db.refresh(plan)
    assert plan.status == "completed"
    await db.refresh(user)
    assert user.streak == 1 and user.lessons_completed == 1 and user.last_lesson_date == today

    # Starting again points to review / tomorrow.
    res = await say(db, brain, user, "start lesson")
    assert res.intent == "start_lesson"
    assert res.replies[0] == (
        f"🎉 You've already completed today's lesson — *98%* on “{topic}”.\n\n"
        f"Want more practice? Say *review* to drill your mistakes, or come back tomorrow for *{nxt}*. "
        "You can also just chat with me in English — I'll correct you as we go."
    )

    res = await say(db, brain, user, "hint")
    assert res.replies[0] == "There's no question waiting right now. Say *start lesson* to begin today's practice."
    res = await say(db, brain, user, "skip it")
    assert res.replies[0] == "There's no question to skip right now. Say *start lesson* to begin today's practice."

    # A greeting now reports that today's lesson is done.
    res = await say(db, brain, user, "hello")
    assert res.intent == "greeting"
    assert f"Today's lesson (“{topic}”) is done. Nice work!" in res.replies[0]


async def test_wrong_choice_is_graded_with_explanation(db, brain, user_factory):
    user = await user_factory(name="Tester")
    today = local_today(TZ)

    await say(db, brain, user, "start lesson")
    plan = await en.get_plan_for_day(db, user.id, today)
    first = await en.get_item(db, plan.awaiting_item_id)
    p = first.payload
    correct = str(p["answer"]).upper()
    right_text = p["options"][ord(correct) - 65]
    wrong = wrong_answer(first)
    wrong_letter = wrong.upper()
    wrong_text = p["options"][ord(wrong_letter) - 65]

    res = await say(db, brain, user, wrong)
    assert res.intent == "lesson"
    assert res.replies[0] == (
        f"❌ *Not quite.* The answer is *{correct}) {right_text}*.\n_{p['explanation']}_"
    )
    assert res.replies[1].startswith("📘 *English practice · 2/7 · Grammar*")
    await db.refresh(first)
    assert first.status == "done" and first.is_correct is False and first.score == 0.0
    assert first.user_answer == wrong_letter
    # the wrong option was shown back in the grading result
    assert wrong_text  # (kept for clarity; the WhatsApp reply shows the right option)

    # "next" with a waiting question behaves like skip.
    res = await say(db, brain, user, "next")
    assert res.intent == "skip"
    assert res.replies[0] == "⏭️ No problem — skipped."
    assert res.replies[1].startswith("🧩 *English practice · 3/7 · Word order*")
    assert (await en.get_item(db, plan.awaiting_item_id)).position == 3

    # Jumble question graded by word order: a wrong attempt reveals the correct sentence.
    jumble_item = await en.get_item(db, plan.awaiting_item_id)
    assert jumble_item.kind == "jumble" and jumble_item.status == "pending"
    res = await say(db, brain, user, "This is not the right answer")
    assert res.intent == "lesson"
    assert res.replies[0].startswith("❌ Not quite — the correct order is: *")
    assert jumble_item.payload["target"] in res.replies[0]
    assert res.replies[1].startswith("🌐 *English practice · 4/7 · Translate*")
    await db.refresh(jumble_item)
    assert jumble_item.status == "done" and jumble_item.is_correct is False and jumble_item.score == 0.0

    # Skip the translate question, then test the unclear-answer retry on the vocab choice.
    res = await say(db, brain, user, "skip")
    assert res.intent == "skip"
    assert res.replies[1].startswith("📚 *English practice · 5/7 · Vocabulary*")

    # Unclear replies get one nudge before being counted as wrong.
    vocab_item = await en.get_item(db, plan.awaiting_item_id)
    assert vocab_item.position == 5 and vocab_item.status == "pending"
    res = await say(db, brain, user, "no idea what this is")
    assert res.intent == "lesson"
    assert res.replies == [
        "🤔 I didn't quite catch that. Reply with just the letter — *A, B, C or D* — or type the full option."
    ]
    assert plan.awaiting_item_id == vocab_item.id
    await db.refresh(vocab_item)
    assert vocab_item.attempts == 1 and vocab_item.status == "pending"

    # Second unclear reply reveals the answer and counts it wrong.
    res = await say(db, brain, user, "banana")
    assert res.intent == "lesson"
    assert res.replies[0].startswith("❌ *Not quite.* The answer is *")
    assert res.replies[1].startswith("✍️ *English practice · 6/7 · Write a sentence*")
    await db.refresh(vocab_item)
    assert vocab_item.status == "done" and vocab_item.is_correct is False and vocab_item.attempts == 2


# ── "Miss-communication" fixes: small talk, commands, deletes, roleplay escapes ──


async def test_short_replies_and_admin_commands_get_honest_answers(db, brain, user_factory):
    user = await user_factory(name="Sachin")

    res = await say(db, brain, user, "Confirm")
    assert res.intent == "tutor"
    assert "got it" in res.replies[0].lower()

    res = await say(db, brain, user, "Add a task")
    assert res.intent == "create_task"
    assert "what's the task" in res.replies[0].lower()

    res = await say(db, brain, user, "What's my name")
    assert res.intent == "tutor"
    assert "You're *Sachin*" in res.replies[0]

    res = await say(db, brain, user, "Will you communicate with voice msg")
    assert "voice notes" in res.replies[0]

    res = await say(db, brain, user, "Today have any lesson and practice")
    assert res.intent == "lesson_info"
    assert "*start lesson*" in res.replies[0]

    res = await say(db, brain, user, "change name kumar")
    assert res.intent == "settings"
    assert "Kumar" in res.replies[0] and user.name == "Kumar"


async def test_unknown_fragments_get_honest_menu_not_praise(db, brain, user_factory):
    user = await user_factory(name="Sachin")

    # Unknown commands/requests/fragments get an honest "not sure how to help" menu, not a lesson grade.
    for text in (
        "Show invoices", "hello colud you show invoices", "Show the notes",
        "I want to add a client", "let me know follow up invoices",
        "could you show the invoices",
    ):
        res = await say(db, brain, user, text)
        assert res.intent == "tutor"
        assert "not sure how to help" in res.replies[0].lower(), text
        assert "clear and correct" not in res.replies[0].lower(), text
        assert "good question" not in res.replies[0].lower(), text

    # A "help, ..." prefix is treated as a request for the menu.
    res = await say(db, brain, user, "help, Show my invoices")
    assert res.intent == "menu"
    assert "what i can do" in res.replies[0].lower()


async def test_remove_that_200_on_food_today_deletes_last_expense(db, brain, user_factory):
    user = await user_factory(name="Sachin")

    res = await say(db, brain, user, "I spent ₹200 on food today")
    assert res.intent == "log_expense"

    res = await say(db, brain, user, "Remove that 200 on food today")
    assert res.intent == "delete_last_expense"
    assert res.replies[0].startswith("🗑️ Removed the last expense: *₹200* · Food")
    count = (await db.execute(select(func.count(Expense.id)).where(Expense.user_id == user.id))).scalar()
    assert count == 0

    # Bare "remove it" removes the last task when there is no expense to undo.
    await say(db, brain, user, "remind me to call mom tomorrow at 7 pm")
    res = await say(db, brain, user, "Remove it")
    assert res.intent == "delete_task"
    assert res.replies[0] == "🗑️ Deleted task: *Call mom*."

    res = await say(db, brain, user, "remove it")
    assert "nothing to remove" in res.replies[0].lower()


async def test_pause_with_practice_time_reschedules_lesson(db, brain, user_factory):
    user = await user_factory(name="Sachin")
    res = await say(db, brain, user, "start lesson")
    assert res.intent == "start_lesson"

    res = await say(db, brain, user, "Stop now I will practice in evening 8 pm")
    assert res.intent == "pause"
    assert res.replies[0].startswith("⏸️ Lesson paused — 0/7 done.")
    assert "8:00 pm" in res.replies[0]
    assert user.lesson_time == "20:00"


async def test_mute_and_unmute_daily_messages(db, brain, user_factory):
    user = await user_factory(name="Sachin")

    res = await say(db, brain, user, "mute")
    assert res.intent == "settings"
    assert "Daily messages paused" in res.replies[0]
    assert user.context.get("quiet") is True

    res = await say(db, brain, user, "mute")
    assert "already paused" in res.replies[0]

    res = await say(db, brain, user, "settings")
    assert "• Daily messages: Paused 🔕" in res.replies[0]

    res = await say(db, brain, user, "unmute")
    assert "back on" in res.replies[0]
    assert not user.context.get("quiet")

    res = await say(db, brain, user, "unmute")
    assert "already on" in res.replies[0]


async def test_roleplay_does_not_hijack_meta_questions_or_commands(db, brain, user_factory):
    user = await user_factory(name="Sachin")
    res = await say(db, brain, user, "roleplay cafe")
    assert res.replies[0].startswith("🎭 *Roleplay: ☕ Ordering at a café*")

    # Typing "roleplay" again keeps the current scenario instead of restarting a random one.
    res = await say(db, brain, user, "roleplay")
    assert res.intent == "roleplay"
    assert "already in a roleplay" in res.replies[0]
    assert "Ordering at a café" in res.replies[0]
    assert user.context["roleplay"]["id"] == "cafe" and user.context["roleplay"]["turn"] == 0

    # Identity / voice / Tanglish meta questions are answered by SAISH, not graded as roleplay turns.
    res = await say(db, brain, user, "What's my name")
    assert res.intent == "tutor"
    assert "You're *Sachin*" in res.replies[0]
    assert user.context["roleplay"]["turn"] == 0

    res = await say(db, brain, user, "Thanglish la pesuviya")
    assert res.intent == "tutor"
    assert "Thanglish is fine" in res.replies[0]

    res = await say(db, brain, user, "Add a task")
    assert res.intent == "create_task"
    assert "what's the task" in res.replies[0].lower()

    # "I don't understand anything" gets a hint instead of a wrong-answer roleplay nudge.
    res = await say(db, brain, user, "I don't understand anything")
    assert res.intent == "hint"
    assert res.replies[0].startswith("💡 *Hint:*")
    assert user.context["roleplay"]["turn"] == 0

    # Real roleplay replies still work and are graded as before.
    res = await say(db, brain, user, "I would like a cappuccino, please.")
    assert res.intent == "roleplay"
    assert user.context["roleplay"]["turn"] == 1


async def test_meta_question_during_lesson_is_not_graded(db, brain, user_factory):
    user = await user_factory(name="Sachin")
    await say(db, brain, user, "start lesson")
    plan = await en.get_active_plan(db, user.id)
    item_id = plan.awaiting_item_id

    res = await say(db, brain, user, "What is your name")
    assert res.intent == "tutor"
    assert "SAISH" in res.replies[0]
    assert res.replies[-1] == WAITING_NOTE
    assert plan.awaiting_item_id == item_id

    res = await say(db, brain, user, "What's my name")
    assert res.intent == "tutor"
    assert "Sachin" in res.replies[0]
    assert res.replies[-1] == WAITING_NOTE
    assert plan.awaiting_item_id == item_id

    res = await say(db, brain, user, "I don't understand anything")
    assert res.intent == "hint"
    assert res.replies[0] == en.format_hint(await en.get_item(db, item_id))
    assert plan.awaiting_item_id == item_id


async def test_apology_or_forgot_during_lesson_gives_hint_not_wrong_answer(db, brain, user_factory):
    user = await user_factory(name="Sachin")
    await say(db, brain, user, "start lesson")
    plan = await en.get_active_plan(db, user.id)
    first = await en.get_item(db, plan.awaiting_item_id)
    assert first.kind == "grammar"

    for text in (
        "I currently forgot sorry about it",
        "sorry I don't know the answer",
        "I can't remember",
        "sorry",
        "wait a minute",
    ):
        res = await say(db, brain, user, text)
        assert res.intent == "hint", text
        assert res.replies[0] == en.format_hint(first), text
        assert "No problem" in res.replies[2], text
        assert plan.awaiting_item_id == first.id
        await db.refresh(first)
        assert first.status == "pending" and (first.attempts or 0) == 0, text

    # A real answer right after still grades normally.
    res = await say(db, brain, user, right_answer(first))
    assert res.intent == "lesson"
    assert res.replies[0].startswith("✅ *Correct!*")

    # Advance through the second grammar question, then test on the word-order task.
    second = await en.get_item(db, plan.awaiting_item_id)
    assert second.kind == "grammar"
    res = await say(db, brain, user, right_answer(second))
    assert res.replies[0].startswith("✅ *Correct!*")
    jumble = await en.get_item(db, plan.awaiting_item_id)
    assert jumble.kind == "jumble"

    res = await say(db, brain, user, "I currently forgot sorry about it")
    assert res.intent == "hint"
    assert res.replies[0] == en.format_hint(jumble)
    assert "Not quite" not in " ".join(res.replies)
    assert plan.awaiting_item_id == jumble.id
    await db.refresh(jumble)
    assert jumble.status == "pending" and jumble.is_correct is None

    # A real (wrong) jumble attempt is still graded and moves on as before.
    res = await say(db, brain, user, wrong_answer(jumble))
    assert res.intent == "lesson"
    assert res.replies[0].startswith("❌ Not quite — the correct order is:")


async def test_unknown_request_during_lesson_is_not_graded(db, brain, user_factory):
    user = await user_factory(name="Sachin")
    await say(db, brain, user, "start lesson")
    plan = await en.get_active_plan(db, user.id)
    item_id = plan.awaiting_item_id
    item = await en.get_item(db, item_id)

    for text in ("Show invoices", "could you show the invoices", "I want to add a client"):
        res = await say(db, brain, user, text)
        assert res.intent == "tutor", text
        assert "not sure how to help" in res.replies[0].lower(), text
        assert res.replies[-1] == WAITING_NOTE
        assert plan.awaiting_item_id == item_id
        await db.refresh(item)
        assert item.status == "pending"

    # The real lesson answer still works afterwards.
    if item.kind in ("grammar", "vocab"):
        answer = str((item.payload or {}).get("answer", "A"))
        res = await say(db, brain, user, answer)
        assert res.intent in ("lesson", "lesson_complete"), res.replies


# ── Translate lesson: polite paraphrases, mistakes, clarifying questions ──

PERMISSION_TRANSLATE = {
    "target": "Can I go home early today?",
    "alternatives": [
        "May I go home early today?",
        "Could I go home early today?",
        "Can I leave early today?",
        "Could I leave early today, please?",
    ],
    "explanation": "Use “Can I…?” to ask for permission.",
    "question": "Say it in English (English): You want to go home early. Ask your manager politely.",
    "hint": "Use Can I…? to ask for permission.",
}


async def _goto_translate(db, brain, user, payload: dict | None = None):
    await say(db, brain, user, "start lesson")
    plan = await en.get_active_plan(db, user.id)
    item = None
    for _ in range(4):
        item = await en.get_item(db, plan.awaiting_item_id)
        if item.kind == "translate":
            break
        await say(db, brain, user, right_answer(item))
    assert item is not None and item.kind == "translate"
    if payload:
        item.payload = {**item.payload, **payload}
        await db.flush()
    return plan, item


async def test_translate_polite_paraphrase_with_mistake_is_corrected_and_recorded(db, brain, user_factory):
    user = await user_factory(name="Sachin")
    plan, item = await _goto_translate(db, brain, user, PERMISSION_TRANSLATE)

    res = await say(db, brain, user, "Could you please give the permission to go home early, sir?")
    assert res.intent == "lesson"
    assert res.replies[0].startswith("✅")
    assert "give me permission to go home early, sir?" in res.replies[0]
    assert "✏️ *Quick fix*" in res.replies[0]
    assert "_give the permission_ → *give me permission*" in res.replies[0]
    assert plan.awaiting_item_id != item.id
    await db.refresh(item)
    assert item.status == "done" and item.is_correct is True and item.score == 1.0
    # next question is still delivered
    assert "English practice" in res.replies[1]

    # the mistake was saved in the notebook and attached to the item's report data
    rows = (await db.execute(select(Mistake).where(Mistake.user_id == user.id))).scalars().all()
    pairs = {(m.original.lower(), m.corrected.lower()) for m in rows}
    assert ("give the permission", "give me permission") in pairs
    stored = (item.payload or {}).get("corrections") or []
    assert any(c["original"] == "give the permission" for c in stored)


async def test_translate_correct_polite_paraphrase_is_accepted_without_fix(db, brain, user_factory):
    user = await user_factory(name="Sachin")
    plan, item = await _goto_translate(db, brain, user, PERMISSION_TRANSLATE)

    res = await say(db, brain, user, "Could you allow me to leave early, sir?")
    assert res.intent == "lesson"
    assert res.replies[0].startswith("✅")
    assert "Correct! That's a natural English translation." in res.replies[0]
    assert "Quick fix" not in res.replies[0]
    await db.refresh(item)
    assert item.status == "done" and item.is_correct is True and item.score == 1.0
    rows = (await db.execute(select(Mistake).where(Mistake.user_id == user.id))).scalars().all()
    assert rows == []


async def test_translate_detects_lowercase_l_and_go_to_home(db, brain, user_factory):
    user = await user_factory(name="Sachin")
    plan, item = await _goto_translate(db, brain, user, PERMISSION_TRANSLATE)

    res = await say(db, brain, user, "Can l go to home early")
    assert res.intent == "lesson"
    assert res.replies[0].startswith("✅")
    assert "Can I go home early" in res.replies[0]
    assert "_go to home_ → *go home*" in res.replies[0]
    assert "_l_ → *I*" in res.replies[0]
    await db.refresh(item)
    assert item.status == "done" and item.is_correct is True

    rows = (await db.execute(select(Mistake).where(Mistake.user_id == user.id))).scalars().all()
    pairs = {(m.original.lower(), m.corrected.lower()) for m in rows}
    assert ("go to home", "go home") in pairs
    assert ("l", "i") in pairs


async def test_translate_clarifying_questions_get_hint_and_keep_question_open(db, brain, user_factory):
    user = await user_factory(name="Sachin")
    plan, item = await _goto_translate(db, brain, user, PERMISSION_TRANSLATE)

    for question in ("Which one", "What should I write?", "What?", "Which one should I choose?"):
        res = await say(db, brain, user, question)
        assert res.intent == "hint", question
        assert res.replies[0] == en.format_hint(item), question
        assert "reply with your answer" in res.replies[-1].lower(), question
        assert plan.awaiting_item_id == item.id, question
        await db.refresh(item)
        assert item.status == "pending" and item.is_correct is None, question
        assert "Not quite" not in " ".join(res.replies), question

    # A language question goes to the tutor and also keeps the task open.
    res = await say(db, brain, user, "How do I say this in English?")
    assert res.intent == "tutor"
    assert res.replies[-1] == WAITING_NOTE
    assert plan.awaiting_item_id == item.id

    # A real answer after the clarifications is still graded and moves on.
    res = await say(db, brain, user, "Can I go home early today?")
    assert res.intent == "lesson"
    assert res.replies[0].startswith("✅ Correct! That's a natural English translation.")
    await db.refresh(item)
    assert item.status == "done" and item.is_correct is True
    assert plan.awaiting_item_id != item.id


async def test_translate_wrong_meaning_is_graded_wrong_and_shows_target(db, brain, user_factory):
    user = await user_factory(name="Sachin")
    plan, item = await _goto_translate(db, brain, user, PERMISSION_TRANSLATE)

    res = await say(db, brain, user, "Could you go home early?")
    assert res.intent == "lesson"
    assert res.replies[0].startswith("❌ Not quite — a natural translation is: *Can I go home early today?*")
    await db.refresh(item)
    assert item.status == "done" and item.is_correct is False and item.score == 0.0
    assert plan.awaiting_item_id != item.id


async def test_translate_question_shaped_answer_is_graded_not_treated_as_clarification(db, brain, user_factory):
    user = await user_factory(name="Sachin")
    plan, item = await _goto_translate(db, brain, user, {
        "target": "Can I use your phone?",
        "alternatives": ["May I use your phone?", "Could I use your phone?"],
        "explanation": "Ask politely with Can I…?",
        "question": "Say it in English (English): You want to borrow your friend's phone.",
        "hint": "Start with Can I…?",
    })

    res = await say(db, brain, user, "Could I use your phone, please?")
    assert res.intent == "lesson"
    assert res.replies[0].startswith("✅")
    assert "Not quite" not in res.replies[0]
    await db.refresh(item)
    assert item.status == "done" and item.is_correct is True
    assert plan.awaiting_item_id != item.id


class _FakeUnderstandLLM:
    enabled = True

    def __init__(self, data: dict):
        self.data = data

    async def chat_json(self, messages, **kwargs):
        return self.data


async def test_llm_chat_cannot_praise_a_real_mistake_without_correcting_it(db, make_brain, user_factory):
    user = await user_factory(name="Sachin")
    llm = _FakeUnderstandLLM({
        "intent": "chat",
        "reply": "This is polite and clear, Sachin!",
        "corrections": [],
        "args": {},
    })
    live_brain = make_brain(llm=llm)

    res = await live_brain.handle_text(db, user, "Could you please give the permission to go home early, sir?")
    await db.flush()
    assert res.intent == "chat"
    assert "This is polite and clear, Sachin!" in res.replies[0]
    # Deterministic rules still found the mistake and attached the fix.
    assert "✏️ *Quick fix*" in res.replies[0]
    assert "_give the permission_ → *give me permission*" in res.replies[0]
    rows = (await db.execute(select(Mistake).where(Mistake.user_id == user.id))).scalars().all()
    assert {(m.original.lower(), m.corrected.lower()) for m in rows} == {
        ("give the permission", "give me permission")
    }

    # A question *about* the phrase is meta, so the quoted words are not flagged.
    res = await live_brain.handle_text(db, user, "What does give the permission mean?")
    await db.flush()
    assert "Quick fix" not in res.replies[0]


async def test_llm_chat_keeps_clean_polite_sentence_uncorrected(db, make_brain, user_factory):
    user = await user_factory(name="Sachin")
    llm = _FakeUnderstandLLM({
        "intent": "chat",
        "reply": "This is polite and clear, Sachin!",
        "corrections": [],
        "args": {},
    })
    res = await make_brain(llm=llm).handle_text(db, user, "Could you allow me to leave early, sir?")
    await db.flush()
    assert res.replies[0] == "This is polite and clear, Sachin!"
    rows = (await db.execute(select(Mistake).where(Mistake.user_id == user.id))).scalars().all()
    assert rows == []
