"""Daily summary text + the background scheduler (reminders, lesson drops, summaries).

The scheduler is driven directly with a fixed ``now`` and a FakeNotifier, against
the real MySQL test schema, so every job is exercised end-to-end minus WhatsApp.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.ai.curriculum import get_lesson
from app.models import Plan, ScheduledLog, Task
from app.scheduler import Scheduler
from app.services import english as en
from app.services import expenses as ex
from app.services import summary as sm
from app.services import tasks as ts
from app.timeutil import at_local_time, local_now, local_today, to_local

TZ = "Asia/Kolkata"
# Fixed "today" for scheduler tests: Tuesday 22 Dec 2026
DAY = date(2026, 12, 22)
TEN_AM = at_local_time(DAY, "10:00", TZ)  # 04:30 UTC
LONG_AGO = datetime(2026, 12, 1, 4, 0, tzinfo=timezone.utc)


def ist(dt: datetime) -> str:
    return to_local(dt, TZ).strftime("%Y-%m-%d %H:%M")


def day_label_in_tz(day: date) -> str:
    return f"{day.strftime('%a')}, {day.strftime('%d %b')}"


# ── Pure formatting ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("hour", "expected"),
    [(4, "Good morning"), (9, "Good morning"), (11, "Good morning"), (12, "Good afternoon"),
     (16, "Good afternoon"), (17, "Good evening"), (23, "Good evening"), (3, "Good evening")],
)
def test_greeting_for(hour, expected):
    assert sm.greeting_for(datetime(2026, 12, 22, hour, 0)) == expected


def _summary_data(**overrides):
    data = {
        "date": "2026-12-22",
        "greeting": "Good evening",
        "name": "Aarav",
        "english": {
            "plan_id": 1, "status": "completed", "topic": "Present simple: habits and facts",
            "score": 98.0, "items_total": 5, "items_done": 5, "streak": 8, "longest_streak": 8,
            "next_topic": "Present continuous",
        },
        "tasks": {
            "pending": 2, "overdue": 1, "due_today": 1, "completed_today": 1,
            "pending_items": [], "overdue_titles": ["Pay electricity bill"],
        },
        "money": {
            "today": 20000, "yesterday": 10000, "week": 30000, "month": 85000,
            "top_category": "Food", "top_category_paise": 20000,
        },
        "lesson_time": "07:30",
        "currency_symbol": "₹",
    }
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(data.get(key), dict):
            data[key] = {**data[key], **value}
        else:
            data[key] = value
    return data


def test_format_daily_summary_full_message():
    text = sm.format_daily_summary(_summary_data())
    assert text == "\n".join([
        "🌙 *Your day, wrapped* · Tue, 22 Dec",
        "",
        "📘 *English*",
        "✅ Lesson complete — *98%* on “Present simple: habits and facts”",
        "🔥 Streak: *8 days*",
        "",
        "✅ *Tasks*",
        "*2* pending · 1 still due today · 1 overdue",
        "⚠️ Overdue: Pay electricity bill",
        "Done today: 1 ✓",
        "",
        "💸 *Money*",
        "Today: *₹200* (100% more than yesterday)",
        "Top category: Food — ₹200",
        "This week: ₹300 · This month: ₹850",
        "",
        "Rest well, Aarav — tomorrow's lesson is “Present continuous”. See you at 07:30 🌱",
    ])


def test_format_daily_summary_quiet_day_and_unnamed_user():
    data = _summary_data(
        name="there",
        english={"status": "none", "topic": "Past simple", "score": None, "items_done": 0,
                 "items_total": 0, "streak": 0, "next_topic": "Past simple"},
        tasks={"pending": 0, "overdue": 0, "due_today": 0, "completed_today": 0, "overdue_titles": []},
        money={"today": 0, "yesterday": 0, "week": 0, "month": 0, "top_category": None, "top_category_paise": 0},
    )
    text = sm.format_daily_summary(data)
    assert "📖 Today's topic is waiting: “Past simple”" in text
    assert "_Say *start lesson* — it takes about 5 minutes._" in text
    assert "🔥 Start a streak today — one lesson is all it takes." in text
    assert "No pending tasks — you're all clear! 🎉" in text
    assert "No expenses logged today." in text
    assert "This week: ₹0 · This month: ₹0" in text
    assert "Top category" not in text
    assert "⚠️ Overdue" not in text
    # no name → no ", there" and no "Rest well" (lesson not completed)
    assert "Rest well" not in text
    assert text.endswith("See you tomorrow at 07:30. 🌱")


def test_format_daily_summary_active_and_ready_states():
    active = _summary_data(
        english={"status": "active", "topic": "Present continuous", "score": None, "items_done": 2,
                 "items_total": 6, "streak": 1, "next_topic": "Present continuous"},
        tasks={"pending": 1, "overdue": 0, "due_today": 0, "completed_today": 0, "overdue_titles": []},
        money={"today": 10000, "yesterday": 10000, "week": 10000, "month": 10000,
               "top_category": "Food", "top_category_paise": 10000},
    )
    text = sm.format_daily_summary(active)
    assert "⏳ In progress — 2/6 questions done on “Present continuous”" in text
    assert "_Say *start lesson* to pick up where you left off._" in text
    assert "🔥 Streak: *1 day*" in text
    assert "*1* pending\n" in text  # no due-today/overdue/extra bits
    assert "Done today" not in text
    assert "Today: *₹100* (same as yesterday)" in text
    assert text.endswith("See you tomorrow at 07:30, Aarav. 🌱")

    ready = _summary_data(
        name="there",
        english={"status": "ready", "topic": "Modals", "score": None, "items_done": 0,
                 "items_total": 0, "streak": 3, "next_topic": "Modals"},
        tasks={"pending": 0, "overdue": 0, "due_today": 0, "completed_today": 2, "overdue_titles": []},
        money={"today": 5000, "yesterday": 10000, "week": 5000, "month": 5000,
               "top_category": "Transport", "top_category_paise": 5000},
    )
    text = sm.format_daily_summary(ready)
    assert "📖 Today's lesson is ready: “Modals”" in text
    assert "🔥 Streak: *3 days*" in text
    assert "No pending tasks — and you finished 2 today! 🎉" in text
    assert "Today: *₹50* (50% less than yesterday)" in text
    assert text.endswith("See you tomorrow at 07:30. 🌱")


def test_format_daily_summary_completed_without_name_starts_with_rest_well():
    data = _summary_data(name="there")
    text = sm.format_daily_summary(data)
    assert "Rest well — tomorrow's lesson is “Present continuous”. See you at 07:30 🌱" in text


# ── build_daily_summary_data ───────────────────────────────────────────


async def test_build_daily_summary_data_collects_everything(db, user_factory, plan_walker):
    today = local_today(TZ)
    now = at_local_time(today, "21:00", TZ)
    joined = datetime.combine(today - timedelta(days=10), datetime.min.time(), tzinfo=timezone.utc) + timedelta(hours=5)
    user = await user_factory(name="Meera", level="intermediate", created_at=joined)

    plan, _ = await plan_walker(user, today)
    topic = plan.topic
    next_topic = get_lesson("intermediate", 1)["topic"]

    overdue = await ts.create_task(db, user.id, title="Call plumber", remind_at=now - timedelta(hours=2))
    await ts.create_task(db, user.id, title="Buy groceries", remind_at=now + timedelta(hours=1))
    done = await ts.create_task(db, user.id, title="Stretch", due_at=now - timedelta(hours=4))
    await ts.complete_task(db, user.id, done, TZ, now - timedelta(hours=3))
    await ts.create_task(db, user.id, title="Someday")

    await ex.add_expense(db, user.id, amount_paise=20000, category="Food", note="Lunch", spent_on=today)
    await ex.add_expense(db, user.id, amount_paise=15000, category="Transport", note="Cab", spent_on=today)
    await ex.add_expense(db, user.id, amount_paise=10000, category="Food", note="Dinner", spent_on=today - timedelta(days=1))

    data = await sm.build_daily_summary_data(db, user, today, TZ, symbol="₹", now=now)

    assert data["date"] == today.isoformat()
    assert data["name"] == "Meera"
    assert data["greeting"] in ("Good morning", "Good afternoon", "Good evening")
    assert data["lesson_time"] == "7:30 am"
    assert data["currency_symbol"] == "₹"

    eng = data["english"]
    assert eng["plan_id"] == plan.id
    assert eng["status"] == "completed"
    assert eng["topic"] == topic
    assert eng["score"] == 98.6
    assert (eng["items_total"], eng["items_done"]) == (7, 7)
    assert (eng["streak"], eng["longest_streak"]) == (1, 1)
    assert eng["next_topic"] == next_topic

    tasks = data["tasks"]
    assert (tasks["pending"], tasks["overdue"], tasks["due_today"], tasks["completed_today"]) == (3, 1, 1, 1)
    assert tasks["overdue_titles"] == ["Call plumber"]
    assert [t["title"] for t in tasks["pending_items"]][0] in ("Call plumber", "Buy groceries")
    assert {t["title"] for t in tasks["pending_items"]} == {"Call plumber", "Buy groceries", "Someday"}
    assert [t["overdue"] for t in tasks["pending_items"]].count(True) == 1

    money = data["money"]
    assert money["today"] == 35000
    assert money["yesterday"] == 10000
    assert money["top_category"] == "Food" and money["top_category_paise"] == 20000

    text = await sm.daily_summary(db, user, today, TZ, symbol="₹", now=now)
    assert f"🌙 *Your day, wrapped* · {day_label_in_tz(today)}" in text
    assert f"✅ Lesson complete — *99%* on “{topic}”" in text
    assert "🔥 Streak: *1 day*" in text
    assert "*3* pending · 1 still due today · 1 overdue" in text
    assert "⚠️ Overdue: Call plumber" in text
    assert "Done today: 1 ✓" in text
    assert "Today: *₹350* (250% more than yesterday)" in text
    assert "Top category: Food — ₹200" in text
    assert "This week: ₹450 · This month: ₹450" in text
    assert f"Rest well, Meera — tomorrow's lesson is “{next_topic}”. See you at 7:30 am 🌱" in text


async def test_build_daily_summary_data_mid_lesson_and_fallback_topic(db, user_factory):
    today = local_today(TZ)
    now = at_local_time(today, "21:00", TZ)
    user = await user_factory(name="", level="beginner", created_at=LONG_AGO)
    assert user.display_name == "there"

    # No plan yet → topic falls back to the next lesson in the bank.
    data = await sm.build_daily_summary_data(db, user, today, TZ, now=now)
    first_topic = get_lesson("beginner", 0)["topic"]
    assert data["name"] == "there"
    assert data["english"]["status"] == "none"
    assert data["english"]["plan_id"] is None
    assert data["english"]["topic"] == first_topic
    assert data["english"]["next_topic"] == first_topic

    # Start the lesson and answer one question → in progress on both today's and the NEXT lesson.
    plan = await en.ensure_daily_plan(db, user, today)
    first, _ = await en.start_plan(db, user, plan)
    from helpers import right_answer

    await en.submit_answer(db, user, plan, first, right_answer(first), llm=None, today=today)
    data = await sm.build_daily_summary_data(db, user, today, TZ, now=now)
    assert data["english"]["status"] == "active"
    assert (data["english"]["items_done"], data["english"]["items_total"]) == (1, 7)
    # still finishing today's lesson, so both "topic" and "next topic" point at it
    assert data["english"]["topic"] == first_topic
    assert data["english"]["next_topic"] == first_topic

    text = sm.format_daily_summary(data)
    assert "⏳ In progress — 1/7 questions done" in text
    assert "See you tomorrow at 7:30 am. 🌱" in text


# ── Scheduler: task reminders ──────────────────────────────────────────


async def test_one_off_reminder_fires_once(db, user_factory, scheduler, fake_notifier):
    user = await user_factory(name="Aarav", created_at=LONG_AGO)
    task = await ts.create_task(db, user.id, title="Call mom", remind_at=TEN_AM - timedelta(minutes=5))
    future = await ts.create_task(db, user.id, title="Later", remind_at=TEN_AM + timedelta(hours=2))
    done = await ts.create_task(db, user.id, title="Already done", remind_at=TEN_AM - timedelta(minutes=5))
    done.status = "done"
    await db.commit()

    await scheduler._send_task_reminders(TEN_AM)

    assert len(fake_notifier.sent) == 1
    sent = fake_notifier.sent[0]
    assert sent["wa_id"] == user.wa_id
    assert sent["intent"] == "reminder"
    assert (sent["voice"], sent["template"]) == (False, False)
    text = sent["replies"][0]
    assert "🔔 *Reminder*" in text
    assert "*Call mom*" in text
    assert "When you're done" in text

    await db.refresh(task)
    assert task.reminder_sent is True
    assert task.status == "pending"  # the user still has to do it
    await db.refresh(future)
    assert future.reminder_sent is False
    await db.refresh(done)
    assert done.reminder_sent is False

    # the next tick does not send it again
    await scheduler._send_task_reminders(TEN_AM + timedelta(minutes=1))
    assert len(fake_notifier.sent) == 1


async def test_recurring_reminder_advances_and_fires_again(db, user_factory, scheduler, fake_notifier):
    user = await user_factory(name="Aarav", created_at=LONG_AGO)
    task = await ts.create_task(
        db, user.id, title="Take medicine", remind_at=at_local_time(DAY, "07:00", TZ), recurrence="daily"
    )
    await db.commit()

    await scheduler._send_task_reminders(at_local_time(DAY, "07:01", TZ))
    assert len(fake_notifier.sent) == 1

    await db.refresh(task)
    assert task.status == "pending"
    assert task.reminder_sent is False  # armed again for the next occurrence
    assert ist(task.remind_at) == "2026-12-23 07:00"
    assert ist(task.due_at) == "2026-12-23 07:00"

    # nothing else today
    await scheduler._send_task_reminders(at_local_time(DAY, "20:00", TZ))
    assert len(fake_notifier.sent) == 1

    # next morning it fires again, mentioning the repeat
    await scheduler._send_task_reminders(at_local_time(date(2026, 12, 23), "07:00", TZ))
    assert len(fake_notifier.sent) == 2
    assert "every day" in fake_notifier.sent[1]["replies"][0]
    # end the test session's REPEATABLE READ snapshot so the refresh sees the scheduler's commit
    await db.rollback()
    await db.refresh(task)
    assert ist(task.remind_at) == "2026-12-24 07:00"


async def test_reminder_uses_template_when_configured(db, user_factory, settings, session_factory, fake_notifier):
    sched = Scheduler(session_factory, settings.model_copy(update={"whatsapp_reminder_template": "saish_reminder"}), fake_notifier)
    user = await user_factory(name="Aarav", created_at=LONG_AGO)
    await ts.create_task(db, user.id, title="Pay rent", remind_at=TEN_AM - timedelta(minutes=1))
    await db.commit()

    await sched._send_task_reminders(TEN_AM)
    assert len(fake_notifier.sent) == 1
    assert fake_notifier.sent[0]["template"] is True


async def test_reminder_failure_is_rolled_back_and_retried(db, user_factory, settings, session_factory, fake_notifier):
    class FlakyNotifier:
        def __init__(self):
            self.calls = 0

        async def send_replies(self, session, user, replies, **kw):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("network down")
            return {"messages": [], "audio_path": None}

    notifier = FlakyNotifier()
    sched = Scheduler(session_factory, settings, notifier)
    user = await user_factory(name="Aarav", created_at=LONG_AGO)
    task = await ts.create_task(db, user.id, title="Call bank", remind_at=TEN_AM - timedelta(minutes=1))
    await db.commit()

    # first tick fails → nothing marked as sent
    await sched._send_task_reminders(TEN_AM)
    assert notifier.calls == 1
    await db.refresh(task)
    assert task.reminder_sent is False

    # next tick retries and succeeds
    await sched._send_task_reminders(TEN_AM + timedelta(seconds=30))
    assert notifier.calls == 2
    await db.rollback()  # fresh REPEATABLE READ snapshot
    await db.refresh(task)
    assert task.reminder_sent is True


# ── Scheduler: daily lesson drops ──────────────────────────────────────


async def test_lesson_drop_waits_for_lesson_time(db, user_factory, scheduler, fake_notifier):
    user = await user_factory(name="Aarav", level="intermediate", created_at=LONG_AGO, lesson_time="07:30")
    await db.commit()

    # 06:30 IST — too early
    await scheduler._send_lesson_drops(at_local_time(DAY, "06:30", TZ))
    assert fake_notifier.sent == []
    assert await en.get_plan_for_day(db, user.id, DAY) is None

    # 07:30 IST — drop goes out first thing
    await scheduler._send_lesson_drops(at_local_time(DAY, "07:30", TZ))
    assert len(fake_notifier.sent) == 1
    sent = fake_notifier.sent[0]
    assert sent["wa_id"] == user.wa_id
    assert sent["intent"] == "lesson_drop"
    assert (sent["voice"], sent["template"]) == (False, False)
    text = sent["replies"][0]
    topic = get_lesson("intermediate", 0)["topic"]
    assert text == "\n".join([
        "Good morning, Aarav! ☀️",
        "",
        f"*Today's English lesson is ready: {topic}*",
        "7 quick questions · about 5 minutes · level: intermediate.",
        "",
        "Reply *start lesson* to begin.",
        "🌱 One lesson today and your streak begins.",
        "",
        '_(Lesson time: 7:30 am · change it with "lesson time 6:30 am".)_',
    ])

    uid = user.id  # rollback expires ORM attributes; keep the id handy
    await db.rollback()  # fresh snapshot so the scheduler's commit is visible
    plan = await en.get_plan_for_day(db, uid, DAY)
    assert plan is not None and plan.status == "ready" and plan.kind == "daily"
    await db.commit()  # release the read snapshot before the next scheduler pass

    # later in the morning: already dropped, no duplicate
    await scheduler._send_lesson_drops(at_local_time(DAY, "09:15", TZ))
    assert len(fake_notifier.sent) == 1

    rows = (await db.execute(select(ScheduledLog).where(ScheduledLog.user_id == uid))).scalars().all()
    assert [r.job_key for r in rows] == ["lesson:2026-12-22"]


async def test_lesson_drop_skips_new_users_and_unonboarded(db, user_factory, scheduler, fake_notifier):
    await user_factory(wa_id="919111111111", name="New", created_at=datetime(2026, 12, 22, 1, 0, tzinfo=timezone.utc))
    await user_factory(
        wa_id="919222222222", name="Half", onboarding_step="level",
        created_at=LONG_AGO,
    )
    await db.commit()

    await scheduler._send_lesson_drops(TEN_AM)
    assert fake_notifier.sent == []


async def test_lesson_drop_streak_lines(db, user_factory, scheduler, fake_notifier):
    # Active streak: completed yesterday → "keep your streak alive"
    active = await user_factory(
        wa_id="919000000001", name="Asha", created_at=LONG_AGO,
        streak=5, longest_streak=7, lessons_completed=12, last_lesson_date=date(2026, 12, 21),
    )
    # Lapsed streak with a best > 1 → "start a fresh streak … your best is N days"
    lapsed = await user_factory(
        wa_id="919000000002", name="Ravi", created_at=LONG_AGO,
        streak=7, longest_streak=10, lessons_completed=20, last_lesson_date=date(2026, 12, 10),
    )
    # Lapsed but best is only 1 → plain "one lesson today" line
    fresh = await user_factory(
        wa_id="919000000003", name="Neha", created_at=LONG_AGO,
        streak=1, longest_streak=1, lessons_completed=1, last_lesson_date=date(2026, 12, 10),
    )
    await db.commit()

    await scheduler._send_lesson_drops(TEN_AM)
    by_wa = {s["wa_id"]: s["replies"][0] for s in fake_notifier.sent}
    assert set(by_wa) == {active.wa_id, lapsed.wa_id, fresh.wa_id}
    assert "🔥 Keep your 5-day streak alive." in by_wa[active.wa_id]
    assert "🌱 Start a fresh streak today — your best is 10 days." in by_wa[lapsed.wa_id]
    assert "🌱 One lesson today and your streak begins." in by_wa[fresh.wa_id]
    for text in by_wa.values():
        assert "Good morning" in text and "Reply *start lesson* to begin." in text


async def test_lesson_drop_mentions_half_done_and_completed_plans(db, user_factory, scheduler, fake_notifier, plan_walker):
    half = await user_factory(wa_id="919000000011", name="Half", created_at=LONG_AGO, level="beginner")
    full = await user_factory(wa_id="919000000012", name="Full", created_at=LONG_AGO, level="beginner")

    plan = await en.ensure_daily_plan(db, half, DAY)
    first, _ = await en.start_plan(db, half, plan)
    from helpers import right_answer

    await en.submit_answer(db, half, plan, first, right_answer(first), llm=None, today=DAY)
    # the second user already finished today's lesson before the drop job runs
    await plan_walker(full, DAY)
    await db.commit()

    await scheduler._send_lesson_drops(TEN_AM)
    by_wa = {s["wa_id"]: s["replies"][0] for s in fake_notifier.sent}
    assert set(by_wa) == {half.wa_id}
    topic = get_lesson("beginner", 0)["topic"]
    assert f"*Today's English lesson: {topic}* is half-done — let's finish it." in by_wa[half.wa_id]
    assert "Reply *continue* (or just send a voice note) to pick up where you left off." in by_wa[half.wa_id]

    # The user who already finished today's lesson gets no drop — but the job is logged.
    keys = (await db.execute(select(ScheduledLog.job_key).where(ScheduledLog.user_id == full.id))).scalars().all()
    assert list(keys) == ["lesson:2026-12-22"]

    # A later tick still does not send a second drop to the half-done user.
    await scheduler._send_lesson_drops(at_local_time(DAY, "10:05", TZ))
    assert [s["wa_id"] for s in fake_notifier.sent] == [half.wa_id]


async def test_lesson_drop_text_uses_afternoon_greeting(db, user_factory):
    user = await user_factory(name="Asha", created_at=LONG_AGO)
    plan = await en.ensure_daily_plan(db, user, DAY)
    sched = object.__new__(Scheduler)
    text = sched._lesson_drop_text(user, plan, local_now(TZ, at_local_time(DAY, "15:00", TZ)))
    assert text.startswith("Good afternoon, Asha! ☀️")
    assert "evening" not in text.lower().splitlines()[0]


# ── Scheduler: evening summary ─────────────────────────────────────────


async def test_summary_waits_for_summary_time_and_is_idempotent(db, user_factory, scheduler, fake_notifier):
    user = await user_factory(name="Tester", level="intermediate", created_at=LONG_AGO, summary_time="21:00")
    await db.commit()

    await scheduler._send_summaries(at_local_time(DAY, "20:59", TZ))
    assert fake_notifier.sent == []

    await scheduler._send_summaries(at_local_time(DAY, "21:00", TZ))
    assert len(fake_notifier.sent) == 1
    sent = fake_notifier.sent[0]
    assert sent["wa_id"] == user.wa_id
    assert sent["intent"] == "summary"
    assert (sent["voice"], sent["template"]) == (False, False)
    text = sent["replies"][0]
    topic = get_lesson("intermediate", 0)["topic"]
    assert "🌙 *Your day, wrapped* · Tue, 22 Dec" in text
    assert f"📖 Today's lesson is ready: “{topic}”" in text
    assert "🔥 Start a streak today — one lesson is all it takes." in text
    assert "No pending tasks — you're all clear! 🎉" in text
    assert "No expenses logged today." in text
    assert "This week: ₹0 · This month: ₹0" in text
    assert text.endswith("See you tomorrow at 7:30 am, Tester. 🌱")

    # a ready plan was created so the summary could name the topic
    plan = await en.get_plan_for_day(db, user.id, DAY)
    assert plan is not None and plan.status == "ready" and plan.topic == topic

    # idempotent: a later tick the same evening does nothing
    await scheduler._send_summaries(at_local_time(DAY, "21:30", TZ))
    assert len(fake_notifier.sent) == 1
    rows = (await db.execute(select(ScheduledLog).where(ScheduledLog.user_id == user.id))).scalars().all()
    assert [r.job_key for r in rows] == ["summary:2026-12-22"]

    # next evening it goes out again (with the plan from that day or a fresh one)
    await scheduler._send_summaries(at_local_time(date(2026, 12, 23), "21:00", TZ))
    assert len(fake_notifier.sent) == 2
    assert "Your day, wrapped* · Wed, 23 Dec" in fake_notifier.sent[1]["replies"][0]


async def test_summary_skips_new_and_unonboarded_users(db, user_factory, scheduler, fake_notifier):
    await user_factory(wa_id="919111111111", name="New", created_at=datetime(2026, 12, 22, 1, 0, tzinfo=timezone.utc))
    await user_factory(wa_id="919222222222", name="Half", onboarding_step="level", created_at=LONG_AGO)
    await db.commit()

    await scheduler._send_summaries(at_local_time(DAY, "22:00", TZ))
    assert fake_notifier.sent == []


async def test_summary_reflects_lesson_tasks_and_money(db, user_factory, scheduler, fake_notifier):
    today = local_today(TZ)
    now = at_local_time(today, "21:05", TZ)
    joined = datetime.combine(today - timedelta(days=9), datetime.min.time(), tzinfo=timezone.utc) + timedelta(hours=5)
    user = await user_factory(name="Meera", level="intermediate", created_at=joined)
    from helpers import SPEAK_ANSWER, right_answer

    plan = await en.ensure_daily_plan(db, user, today)
    first, _ = await en.start_plan(db, user, plan)
    item = first
    guard = 0
    while item is not None and guard < 20:
        guard += 1
        res = await en.submit_answer(db, user, plan, item, right_answer(item), llm=None, today=today)
        if res.plan_completed:
            break
        item = await en.get_item(db, plan.awaiting_item_id)
    task = await ts.create_task(db, user.id, title="Pay electricity bill", remind_at=now - timedelta(hours=3))
    await ts.create_task(db, user.id, title="Evening walk", remind_at=now + timedelta(hours=1))
    ok_task = await ts.create_task(db, user.id, title="Drink water", due_at=now - timedelta(hours=5))
    await ts.complete_task(db, user.id, ok_task, TZ, now - timedelta(hours=4))
    await ex.add_expense(db, user.id, amount_paise=20000, category="Food", note="Lunch", spent_on=today)
    await ex.add_expense(db, user.id, amount_paise=15000, category="Transport", note="Cab", spent_on=today)
    await ex.add_expense(db, user.id, amount_paise=10000, category="Food", note="Dinner", spent_on=today - timedelta(days=1))
    await db.commit()

    await scheduler._send_summaries(now)

    assert len(fake_notifier.sent) == 1
    text = fake_notifier.sent[0]["replies"][0]
    assert f"✅ Lesson complete — *99%* on “{plan.topic}”" in text
    assert "🔥 Streak: *1 day*" in text
    assert "*2* pending · 1 still due today · 1 overdue" in text
    assert "⚠️ Overdue: Pay electricity bill" in text
    assert "Done today: 1 ✓" in text
    assert "Today: *₹350* (250% more than yesterday)" in text
    assert "Top category: Food — ₹200" in text
    assert "Rest well, Meera — tomorrow's lesson is" in text
    assert SPEAK_ANSWER  # imported for parity with the lesson walker


# ── Scheduler: one full pass ───────────────────────────────────────────


async def test_run_due_runs_reminders_lesson_drops_and_summaries_in_order(db, user_factory, scheduler, fake_notifier):
    user = await user_factory(name="Aarav", created_at=LONG_AGO, lesson_time="07:30", summary_time="21:00")
    await ts.create_task(db, user.id, title="Pay rent", remind_at=at_local_time(DAY, "19:00", TZ))
    await db.commit()

    now = at_local_time(DAY, "21:05", TZ)
    await scheduler.run_due(now)
    assert fake_notifier.intents == ["reminder", "lesson_drop", "summary"]
    assert all(s["wa_id"] == user.wa_id for s in fake_notifier.sent)

    # a second pass a minute later sends nothing
    await scheduler.run_due(now + timedelta(minutes=1))
    assert len(fake_notifier.sent) == 3

    # the drop + summary are logged exactly once each
    rows = (await db.execute(select(ScheduledLog.job_key).where(ScheduledLog.user_id == user.id))).scalars().all()
    assert sorted(rows) == ["lesson:2026-12-22", "summary:2026-12-22"]


async def test_run_due_before_anything_is_due_sends_nothing(db, user_factory, scheduler, fake_notifier):
    await user_factory(name="Early bird", created_at=LONG_AGO, lesson_time="07:30", summary_time="21:00")
    await db.commit()
    await scheduler.run_due(at_local_time(DAY, "06:00", TZ))
    assert fake_notifier.sent == []


async def test_quiet_user_gets_no_lesson_drop_or_summary(db, user_factory, scheduler, fake_notifier):
    user = await user_factory(
        name="Quiet", created_at=LONG_AGO, lesson_time="07:30", summary_time="21:00", context={"quiet": True}
    )
    await db.commit()

    await scheduler.run_due(at_local_time(DAY, "21:05", TZ))
    assert fake_notifier.sent == []

    # Both jobs are marked handled so nothing arrives late if the user unmutes later that day.
    rows = (await db.execute(select(ScheduledLog.job_key).where(ScheduledLog.user_id == user.id))).scalars().all()
    assert sorted(rows) == ["lesson:2026-12-22", "summary:2026-12-22"]


async def test_user_ids_only_returns_onboarded_users(db, user_factory, scheduler):
    done = await user_factory(wa_id="919000000101", name="Done")
    await user_factory(wa_id="919000000102", name="Waiting", onboarding_step="level")
    await db.commit()
    assert await scheduler._user_ids() == [done.id]
