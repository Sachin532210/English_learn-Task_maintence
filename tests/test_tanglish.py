"""Thanglish (Tamil typed in Latin letters) support.

Two layers are covered:

* ``app.services.tanglish.to_english`` / ``is_tanglish`` — pure unit tests for
  normalisation; English messages must pass through untouched.
* Brain flows — Thanglish chat, expenses, reminders/tasks, lesson controls and
  settings work end-to-end, replies stay in English, and Tanglish is never
  graded as an English answer.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.models import Expense, Mistake, Task
from app.services import english as en
from app.services.tanglish import is_tanglish, to_english
from app.timeutil import local_today

TZ = "Asia/Kolkata"

WAITING_NOTE = (
    "📘 _Your lesson question is still waiting — reply with your answer, or say *skip* or *pause*._"
)


async def say(db, brain, user, text: str, **kwargs):
    res = await brain.handle_text(db, user, text, **kwargs)
    await db.flush()
    return res


# ── Normalisation unit tests ───────────────────────────────────────────


@pytest.mark.parametrize(
    "thanglish, english",
    [
        # Greetings / small talk
        ("vanakkam", "Hello"),
        ("vanakkam saish", "Hello saish"),
        ("epdi irukka", "Hi"),
        ("epdi irukkinga saish", "Hi saish"),
        ("enna panra", "What are you doing"),
        ("enna panna mudiyum", "What can you do"),
        ("nandri", "Thanks"),
        ("romba nandri", "Thank you so much"),
        ("seri", "Ok"),
        ("aamaam", "Yes"),
        ("illa", "No"),
        ("idhu enna", "What is this"),
        ("adhu enna", "What is that"),
        # Menu / show commands
        ("menu kaattu", "Menu"),
        ("help venum", "help"),
        ("my tasks kaattu", "My tasks"),
        ("tasks kattu", "My tasks"),
        ("ennoda tasks kaattu", "My tasks"),
        ("progress kaattu", "Progress"),
        ("ennoda progress kaattu", "Progress"),
        ("mistakes kaattu", "Mistakes"),
        ("thappugal kaattu", "Mistakes"),
        ("settings kaattu", "Settings"),
        ("summary sollu", "Summary"),
        ("inniki summary", "Today summary"),
        ("daily summary kudu", "Daily summary"),
        ("en level enna", "My level"),
        # Lesson controls & settings
        ("lesson start pannu", "Start lesson"),
        ("paadam start pannunga", "Start lesson"),
        ("english padikkanum", "Learn english"),
        ("skip pannu", "Skip"),
        ("next podu", "Next"),
        ("pause pannu", "Pause"),
        ("nirutthu", "Pause"),
        ("podhum", "Pause"),
        ("hint kudu", "Hint"),
        ("hint venum", "Hint"),
        ("review pannu", "Review"),
        ("revision pannu", "Review"),
        ("voice on pannu", "voice on"),
        ("voice off pannu", "voice off"),
        ("voice venum", "voice on"),
        ("voice vendam", "voice off"),
        ("level intermediate pannu", "level intermediate"),
        ("en peyar Sachin", "My name is Sachin"),
        ("en peyar Asha nu vaipom", "My name is Asha"),
        # Expense add
        ("naan inniki food ku 200 spend pannen", "Spent ₹200 on food today"),
        ("inniki food ku 200 kuduthen", "Spent ₹200 on food today"),
        ("inniki food ku 200 selavu aachu", "Spent ₹200 on food today"),
        ("food ku 200 selavu aachu", "Spent ₹200 on food"),
        ("auto ku 50 kuduthen", "Spent ₹50 on auto"),
        ("auto ku 50", "Spent ₹50 on auto"),
        ("nethu vegetables ku 250 vaanginen", "Spent ₹250 on vegetables yesterday"),
        ("nethu kaikari ku 250 vaanginen", "Spent ₹250 on vegetables yesterday"),
        ("marundhu ku 150 selavu aachu", "Spent ₹150 on medicine"),
        ("200 rupees food ku kuduthen", "Spent ₹200 on food"),
        ("naan 500 rupees clothes ku spend pannen", "Spent ₹500 on clothes"),
        ("naan inniki 200 kuduthen", "Spent ₹200 today"),
        # Expense queries
        ("inniki evlo selavu aachu", "Today how much spent"),
        ("evlo selavu aachu", "How much spent"),
        ("indha week evlo selavu aachu", "This week how much spent"),
        ("this week evlo selavu", "This week how much spent"),
        ("this month evlo selavu aachu", "This month how much spent"),
        ("food ku evlo selavu aachu", "How much spent on food"),
        ("inniki food ku evlo selavu aachu", "How much spent on food today"),
        ("inniki evlo kaasu selavu aachu", "Today how much money spent"),
        ("nethu evlo selavu aachu", "Yesterday how much spent"),
        ("total evlo selavu aachu", "How much spent total"),
        ("transport ku evlo selavu aachu this month", "How much spent on transport this month"),
        # Delete last
        ("last expense delete pannu", "Delete last expense"),
        ("kadaisi selavu delete pannu", "Delete last expense"),
        ("last task delete pannu", "Delete last task"),
        # Tasks & reminders
        ("naalaikku kaalaila 7 manikku amma ku call panna remind pannu", "Remind me to tomorrow morning at 7 call amma"),
        ("naalaikku 7 manikku call panna remind pannu", "Remind me to tomorrow at 7 call"),
        ("naalaikku 7 manikku amma ku call pannu", "Remind me to tomorrow at 7 call amma"),
        ("amma ku call panna remind pannu", "Remind me to call amma"),
        ("nyabagapaduthu naalaikku 7 manikku car wash", "Remind me to tomorrow at 7 car wash"),
        ("naalaikku kaalaila 7 manikku car wash nyabagapaduthu", "Remind me to tomorrow morning at 7 car wash"),
        ("naalaikku 7 manikku pay electricity bill", "Remind me to tomorrow at 7 pay electricity bill"),
        ("innaikku saayangalam 6 manikku gym poganum", "Remind me to today evening at 6 go to gym"),
        ("inniki 8 manikku doctor appointment", "Remind me to today at 8 doctor appointment"),
        ("maalaaila 6 manikku tea kadaya ku poga vendum", "Remind me to evening at 6 go to tea shop"),
        ("every day kaalaila 6 manikku wake up panna vendum", "Remind me to every day morning at 6 wake up"),
        ("task add pannu pay electricity bill", "Add task pay electricity bill"),
        ("pay electricity bill task add pannu", "Add task pay electricity bill"),
        ("naalaikku 7 manikku bill pay panna oru task podu", "Add task tomorrow at 7 pay bill"),
        ("pay bill task podu naalaikku", "Add task pay bill tomorrow"),
        ("task podu buy milk", "Add task buy milk"),
        ("buy milk task podu", "Add task buy milk"),
        # Task list / done / delete
        ("1 done pannu", "Done 1"),
        ("task 2 complete pannu", "Done 2"),
        ("2 ah mudichiten", "Done 2"),
        ("rendu mudichiten", "Done 2"),
        ("mudinjadhu task 1", "Done 1"),
        ("task 2 delete pannu", "Delete task 2"),
        ("2 ah delete pannu", "Delete task 2"),
        ("task 2 ah remove pannu", "Delete task 2"),
        # Chat
        ("naan school ku poren", "I go to school"),
        ("naan inniki school ku poren", "I go to school today"),
        ("car oda meaning enna", "what is the meaning of car"),
        ("car meaning enna", "what is the meaning of car"),
    ],
)
def test_to_english_normalises_thanglish(thanglish, english):
    assert is_tanglish(thanglish) is True
    assert to_english(thanglish) == english


@pytest.mark.parametrize(
    "english",
    [
        "I spent ₹200 on food today",
        "remind me to call mom tomorrow at 7 pm",
        "my tasks",
        "progress",
        "delete last expense",
        "add task pay bill",
        "start lesson",
        "level beginner",
        "voice on",
        "call me Asha",
        "How do you pronounce schedule?",
    ],
)
def test_english_is_left_alone(english):
    assert is_tanglish(english) is False
    assert to_english(english) == english


def test_meaning_question_about_tanglish_word_is_not_mangled():
    # "seri" is a Tanglish word, but the question about it is plain English and stays as-is.
    assert to_english("what is the meaning of seri") == "what is the meaning of seri"
    assert to_english("What does seri mean?") == "What does seri mean?"


# ── Brain flows ────────────────────────────────────────────────────────


async def test_onboarding_in_thanglish(db, brain):
    from app.services.users import get_or_create_user

    user, created = await get_or_create_user(db, "919000000101", tz_name=TZ, name="Aarav")
    assert created and user.onboarding_step == "level"

    res = await say(db, brain, user, "vanakkam")
    assert res.intent == "onboarding"
    assert "which level describes your English today?" in res.replies[0]
    assert user.onboarding_step == "level"

    res = await say(db, brain, user, "epdi irukkinga saish")
    assert res.intent == "onboarding"

    res = await say(db, brain, user, "level beginner pannu")
    assert user.onboarding_step == "native" and user.level == "beginner"
    assert res.replies[0] == (
        "Perfect — you're set to *Beginner (A1–A2)*. "
        "You can change it anytime with _level beginner_, _level intermediate_ or _level advanced_."
    )
    assert res.replies[1].startswith("Hi Aarav! 👋 One quick thing before we start.")
    assert "*Which language do you think in?*" in res.replies[1]

    res = await say(db, brain, user, "tamil")
    assert user.onboarding_step == "done" and user.native_language == "tamil"
    assert res.replies[0].startswith("Got it — I'll use *Tamil* for quick explanations and translation practice.")
    assert res.replies[1].startswith("Here's what I can do:\n\n*English*")


async def test_thanglish_greeting_menu_thanks_and_chat(db, brain, user_factory):
    user = await user_factory(name="Tester")

    res = await say(db, brain, user, "epdi irukka")
    assert res.intent == "greeting"
    assert f"Tester! 👋 Today's lesson is ready:" in res.replies[0]
    assert "Here's what I can do:" in res.replies[0]

    res = await say(db, brain, user, "vanakkam saish")
    assert res.intent == "greeting"

    res = await say(db, brain, user, "menu kaattu")
    assert res.intent == "menu"
    assert res.replies[0].startswith("Here's what I can do:\n\n*English*")

    res = await say(db, brain, user, "help venum")
    assert res.intent == "menu"

    res = await say(db, brain, user, "enna panna mudiyum")
    assert res.intent == "menu"

    res = await say(db, brain, user, "nandri")
    assert res.intent == "chat"
    assert res.replies[0] == (
        "You're welcome, Tester! 😊 Come back anytime you want to practise English, log a spend or set a reminder."
    )

    res = await say(db, brain, user, "romba nandri")
    assert res.intent == "chat"

    # Thanglish chat is understood by the tutor and answered in English.
    res = await say(db, brain, user, "naan inniki school ku poren")
    assert res.intent == "tutor"
    assert "I understood you!" in res.replies[0]
    assert "*I go to school today*" in res.replies[0]

    res = await say(db, brain, user, "idhu enna")
    assert res.intent == "tutor"
    assert "Good question!" in res.replies[0]

    res = await say(db, brain, user, "english epdi improve pannalam")
    assert res.intent == "tutor"
    assert "To improve your English" in res.replies[0]

    # Asking the meaning of a Tanglish word is not treated as a mistake.
    res = await say(db, brain, user, "what is the meaning of seri?")
    assert res.intent == "tutor"
    assert res.replies[0].startswith("I don't have a ready definition for “seri”") or "seri" in res.replies[0].lower()
    mistakes = (await db.execute(select(func.count(Mistake.id)).where(Mistake.user_id == user.id))).scalar()
    assert mistakes == 0


async def test_thanglish_expenses_add_query_and_delete_last(db, brain, user_factory):
    user = await user_factory(name="Aarav")
    today = local_today(TZ)

    res = await say(db, brain, user, "naan inniki food ku 200 spend pannen")
    assert res.intent == "log_expense"
    assert res.replies[0].startswith("✅ *Expense saved*\n*₹200* · Food\n_Today, ")
    assert "Today so far: *₹200*" in res.replies[0]

    res = await say(db, brain, user, "auto ku 50 kuduthen")
    assert res.intent == "log_expense"
    assert "*₹50* · Transport — auto" in res.replies[0]

    res = await say(db, brain, user, "nethu kaikari ku 250 vaanginen")
    assert res.intent == "log_expense"
    assert "*₹250* · Groceries — vegetables" in res.replies[0]
    assert "_Yesterday, " in res.replies[0]

    rows = (await db.execute(select(Expense).where(Expense.user_id == user.id).order_by(Expense.id))).scalars().all()
    assert [(r.amount_paise, r.category, r.spent_on) for r in rows] == [
        (20000, "Food", today),
        (5000, "Transport", today),
        (25000, "Groceries", today - timedelta(days=1)),
    ]

    # Queries in Thanglish.
    res = await say(db, brain, user, "inniki evlo selavu aachu")
    assert res.intent == "query_expenses"
    assert res.replies[0].startswith("💸 *Today*\n")
    assert "Total: *₹250* across 2 expenses" in res.replies[0]
    assert "Food" in res.replies[0] and "Transport" in res.replies[0]

    res = await say(db, brain, user, "food ku evlo selavu aachu")
    assert res.intent == "query_expenses"
    assert res.replies[0].startswith("💸 *This month* · Food")
    assert "Total: *₹200* across 1 expense" in res.replies[0]

    res = await say(db, brain, user, "indha week evlo selavu aachu")
    assert res.intent == "query_expenses"
    assert res.replies[0].startswith("💸 *This week*")

    res = await say(db, brain, user, "total evlo selavu aachu")
    assert res.intent == "query_expenses"

    # Delete last expense in Thanglish.
    res = await say(db, brain, user, "kadaisi selavu delete pannu")
    assert res.intent == "delete_last_expense"
    assert res.replies[0] == "🗑️ Removed the last expense: *₹250* · Groceries · vegetables (Yesterday)."
    rows = (await db.execute(select(Expense).where(Expense.user_id == user.id).order_by(Expense.id))).scalars().all()
    assert [r.amount_paise for r in rows] == [20000, 5000]


async def test_thanglish_expense_missing_amount_asks_then_logs(db, brain, user_factory):
    user = await user_factory(name="Aarav")

    res = await say(db, brain, user, "food ku selavu aachu")
    assert res.intent == "log_expense"
    assert res.replies[0] == (
        "💸 Noted — Food. How much did it cost? Reply with just the amount, like _250_ (or say _cancel_)."
    )
    assert user.context["pending_expense"]["category"] == "Food"

    res = await say(db, brain, user, "250")
    assert res.intent == "log_expense"
    assert res.replies[0].startswith("✅ *Expense saved*\n*₹250* · Food\n_Today, ")
    assert "pending_expense" not in (user.context or {})

    res = await say(db, brain, user, "food ku selavu aachu")
    res = await say(db, brain, user, "vendam")
    assert res.intent == "cancel"
    assert "pending_expense" not in (user.context or {})
    count = (await db.execute(select(func.count(Expense.id)).where(Expense.user_id == user.id))).scalar()
    assert count == 1


async def test_thanglish_tasks_and_reminders(db, brain, user_factory):
    user = await user_factory(name="Aarav")
    today = local_today(TZ)

    res = await say(db, brain, user, "naalaikku kaalaila 7 manikku amma ku call panna remind pannu")
    assert res.intent == "create_task"
    assert res.replies[0] == (
        "✅ *Task saved*\n*Call amma*\n⏰ Tomorrow, 7:00 am\n\nI'll remind you on WhatsApp."
    )

    res = await say(db, brain, user, "naalaikku 7 manikku bill pay panna oru task podu")
    assert res.intent == "create_task"
    assert res.replies[0].startswith("✅ *Task saved*\n*Pay bill*\n⏰ Tomorrow, 7:00 am")

    res = await say(db, brain, user, "task podu buy milk")
    assert res.intent == "create_task"
    assert res.replies[0].startswith("✅ *Task added*\n*Buy milk*\nNo date set")

    res = await say(db, brain, user, "nyabagapaduthu naalaikku 7 manikku car wash")
    assert res.intent == "create_task"
    assert res.replies[0].startswith("✅ *Task saved*\n*Car wash*\n⏰ Tomorrow, 7:00 am")

    tasks = (await db.execute(select(Task).where(Task.user_id == user.id).order_by(Task.id))).scalars().all()
    assert [t.title for t in tasks] == ["Call amma", "Pay bill", "Buy milk", "Car wash"]
    call_at = tasks[0].remind_at
    assert call_at is not None
    # 7:00 am Asia/Kolkata = 01:30 UTC; the due date is tomorrow (or the next 7 am slot).
    assert (call_at.hour, call_at.minute) == (1, 30)
    assert tasks[2].remind_at is None

    # Undated Thanglish reminder works too.
    res = await say(db, brain, user, "police ku call panna remind pannu")
    assert res.intent == "create_task"

    res = await say(db, brain, user, "my tasks kaattu")
    assert res.intent == "list_tasks"
    assert res.replies[0].startswith("📋 *Your tasks*")
    for title in ("Call amma", "Pay bill", "Buy milk", "Car wash"):
        assert title in res.replies[0]

    # Complete task 2 by its number.
    res = await say(db, brain, user, "rendu mudichiten")
    assert res.intent == "complete_task"
    assert res.replies[0].startswith("✅ *Done!* “Pay bill” checked off.")

    # Delete task 1 (the soonest pending task).
    res = await say(db, brain, user, "my tasks kaattu")
    first_title = next(
        ln.split(".* ", 1)[1] for ln in res.replies[0].splitlines() if ln.startswith("*1.* ")
    )
    res = await say(db, brain, user, "onnu delete pannu")
    assert res.intent == "delete_task"
    assert res.replies[0] == f"🗑️ Deleted task: *{first_title}*."

    pending = (await db.execute(select(func.count(Task.id)).where(Task.user_id == user.id))).scalar()
    done = (
        await db.execute(select(func.count(Task.id)).where(Task.user_id == user.id, Task.status == "done"))
    ).scalar()
    assert pending == 4 and done == 1  # 5 total: 1 completed, 1 deleted

    # Delete the last task / last expense.
    res = await say(db, brain, user, "kadaisi task delete pannu")
    assert res.intent == "delete_task"
    assert res.replies[0] == "🗑️ Deleted task: *Call police*."

    await say(db, brain, user, "tea ku 20 kuduthen")
    res = await say(db, brain, user, "last selavu delete pannu")
    assert res.intent == "delete_last_expense"
    assert res.replies[0] == "🗑️ Removed the last expense: *₹20* · Food · tea (Today)."


async def test_thanglish_lesson_controls_and_tutor_not_graded(db, brain, user_factory):
    user = await user_factory(name="Tester")
    today = local_today(TZ)
    topic = en.next_topic("intermediate", 0)

    # Controls before a lesson starts.
    res = await say(db, brain, user, "hint kudu")
    assert res.intent == "hint"
    assert res.replies[0] == "There's no question waiting right now. Say *start lesson* to begin today's practice."

    res = await say(db, brain, user, "pause pannu")
    assert res.intent == "pause"
    assert "There's nothing to pause right now." in res.replies[0]

    # Start the lesson in Thanglish.
    res = await say(db, brain, user, "lesson start pannu")
    assert res.intent == "start_lesson"
    assert res.replies[0].startswith(f"📖 *Today's lesson: {topic}* · 7 quick questions")
    assert res.replies[1].startswith("📘 *English practice · 1/7 · Grammar*")

    plan = await en.get_plan_for_day(db, user.id, today)
    assert plan.status == "active"
    first = await en.get_item(db, plan.awaiting_item_id)
    assert first.kind == "grammar" and first.position == 1 and first.status == "pending"

    res = await say(db, brain, user, "hint venum")
    assert res.intent == "hint"
    assert res.replies[0].startswith("💡 *Hint:*")

    # A Thanglish sentence during the lesson goes to the tutor, NOT graded as an answer.
    res = await say(db, brain, user, "naan inniki school ku poren")
    assert res.intent == "tutor"
    assert "I understood you!" in res.replies[0]
    assert res.replies[1] == WAITING_NOTE
    assert plan.awaiting_item_id == first.id
    await db.refresh(first)
    assert first.status == "pending" and first.is_correct is None
    assert (await db.execute(select(func.count(Mistake.id)).where(Mistake.user_id == user.id))).scalar() == 0

    # A correct English answer still moves the lesson forward.
    from helpers import right_answer

    res = await say(db, brain, user, right_answer(first))
    assert res.intent == "lesson"
    assert res.replies[0].startswith("✅ *Correct!*")
    assert res.replies[1].startswith("📘 *English practice · 2/7 · Grammar*")

    res = await say(db, brain, user, "skip pannu")
    assert res.intent == "skip"
    assert res.replies[0] == "⏭️ No problem — skipped."

    res = await say(db, brain, user, "pause pannu")
    assert res.intent == "pause"
    assert res.replies[0] == "⏸️ Lesson paused — 2/7 done. Say *start lesson* whenever you're ready to pick it up."

    res = await say(db, brain, user, "continue pannu")
    assert res.intent == "start_lesson"
    assert res.replies[0] == "▶️ Picking up where you left off — 2/7 done."

    # Lesson controls work mid-lesson; admin commands still add the waiting note.
    res = await say(db, brain, user, "progress kaattu")
    assert res.intent == "progress"
    assert res.replies[0].startswith("📈 *Your English progress*")

    res = await say(db, brain, user, "inniki evlo selavu aachu")
    assert res.intent == "query_expenses"
    assert res.replies[0].startswith("💸 *Today*")
    assert res.replies[-1] == WAITING_NOTE

    res = await say(db, brain, user, "mistakes kaattu")
    assert res.intent == "mistakes"
    assert "mistakes notebook" in res.replies[0]

    res = await say(db, brain, user, "review pannu")
    assert res.intent == "review"
    assert "Nothing to review yet" in res.replies[0]

    res = await say(db, brain, user, "inniki summary")
    assert res.intent == "summary"
    assert res.replies[0].startswith("🌙 *Your day, wrapped* · ")

    res = await say(db, brain, user, "ennoda progress kaattu")
    assert res.intent == "progress"


async def test_thanglish_settings(db, brain, user_factory):
    user = await user_factory(name="Tester")

    res = await say(db, brain, user, "voice on pannu")
    assert (res.intent, res.voice) == ("settings", True)
    assert user.voice_replies is True
    assert "Voice replies are on" in res.replies[0]

    res = await say(db, brain, user, "voice off pannu")
    assert (res.intent, res.voice) == ("settings", False)
    assert user.voice_replies is False

    res = await say(db, brain, user, "settings kaattu")
    assert res.intent == "settings"
    assert res.replies[0].startswith("⚙️ *Your settings*\n• Name: Tester")

    res = await say(db, brain, user, "en peyar Asha nu vaipom")
    assert res.intent == "settings"
    assert res.replies[0] == "Lovely to meet you, Asha! I'll call you that from now on. ✨"
    assert user.name == "Asha"

    res = await say(db, brain, user, "level advanced pannu")
    assert res.intent == "set_level"
    assert user.level == "advanced"
    assert "to *Advanced (C1)*" in res.replies[0]

    res = await say(db, brain, user, "en level enna")
    assert res.intent == "progress"
    assert "*Level:* Advanced (C1)" in res.replies[0]


async def test_english_paths_unchanged_beside_thanglish(db, brain, user_factory):
    user = await user_factory(name="Aarav")

    res = await say(db, brain, user, "I spent ₹200 on food today")
    assert res.intent == "log_expense"
    assert res.replies[0].startswith("✅ *Expense saved*\n*₹200* · Food\n_Today, ")

    res = await say(db, brain, user, "how much did I spend on food today")
    assert res.intent == "query_expenses"
    assert "Total: *₹200* across 1 expense" in res.replies[0]

    res = await say(db, brain, user, "remind me to call mom tomorrow at 7 pm")
    assert res.intent == "create_task"
    assert res.replies[0].startswith("✅ *Task saved*\n*Call mom*\n⏰ Tomorrow, 7:00 pm")

    res = await say(db, brain, user, "my tasks")
    assert res.intent == "list_tasks"
    assert "Call mom" in res.replies[0]

    res = await say(db, brain, user, "delete last task")
    assert res.replies[0] == "🗑️ Deleted task: *Call mom*."

    res = await say(db, brain, user, "She don't like tea.")
    assert res.intent == "tutor"
    assert res.replies[0].startswith("Good try! Here is the corrected sentence:\n*She doesn't like tea.*")
    rows = (await db.execute(select(Mistake).where(Mistake.user_id == user.id))).scalars().all()
    assert [(m.original, m.corrected) for m in rows] == [("She don't", "She doesn't")]
