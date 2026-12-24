"""Task & reminder service: CRUD, recurrence, due reminders, formatting."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.models import Task
from app.services import tasks as ts
from app.timeutil import to_local

TZ = "Asia/Kolkata"
IST = ZoneInfo(TZ)
# 2026-12-22 10:00 IST
NOW = datetime(2026, 12, 22, 4, 30, tzinfo=timezone.utc)


def ist(dt: datetime) -> datetime:
    return to_local(dt, TZ)


# ── Recurrence maths ───────────────────────────────────────────────────


def test_advance_recurrence_daily():
    due = datetime(2026, 12, 22, 1, 30, tzinfo=timezone.utc)  # 07:00 IST
    nxt = ts.advance_recurrence(due, "daily", TZ, after=NOW)
    assert ist(nxt).strftime("%Y-%m-%d %H:%M") == "2026-12-23 07:00"

    # If several occurrences were missed, jump forward to the next future one.
    nxt = ts.advance_recurrence(due, "daily", TZ, after=datetime(2026, 12, 26, 4, 0, tzinfo=timezone.utc))
    assert ist(nxt).strftime("%Y-%m-%d %H:%M") == "2026-12-27 07:00"


def test_advance_recurrence_weekly():
    due = datetime(2026, 12, 21, 3, 30, tzinfo=timezone.utc)  # Mon 09:00 IST
    nxt = ts.advance_recurrence(due, "weekly", TZ, after=NOW)
    assert ist(nxt).strftime("%Y-%m-%d %H:%M") == "2026-12-28 09:00"


def test_advance_recurrence_monthly_clamps_short_months():
    due = datetime(2026, 1, 31, 3, 30, tzinfo=timezone.utc)  # 31 Jan 09:00 IST
    nxt = ts.advance_recurrence(due, "monthly", TZ, after=datetime(2026, 1, 31, 5, 0, tzinfo=timezone.utc))
    assert ist(nxt).strftime("%Y-%m-%d %H:%M") == "2026-02-28 09:00"
    nxt2 = ts.advance_recurrence(nxt, "monthly", TZ, after=datetime(2026, 2, 28, 5, 0, tzinfo=timezone.utc))
    assert ist(nxt2).strftime("%Y-%m-%d %H:%M") == "2026-03-28 09:00"


def test_advance_recurrence_none_returns_same():
    due = datetime(2026, 12, 22, 1, 30, tzinfo=timezone.utc)
    assert ts.advance_recurrence(due, "none", TZ, after=NOW) == due


# ── CRUD ───────────────────────────────────────────────────────────────


async def test_create_task_defaults_and_order(db, user_factory):
    user = await user_factory()
    t1 = await ts.create_task(db, user.id, title="  Buy milk  ")
    assert t1.title == "Buy milk"
    assert t1.status == "pending"
    assert t1.recurrence == "none"
    assert t1.due_at is None and t1.remind_at is None
    assert t1.reminder_sent is False

    # remind_at without due_at → due_at mirrors it
    future = NOW + timedelta(hours=3)
    t2 = await ts.create_task(db, user.id, title="Call mom", remind_at=future, recurrence="weekly")
    assert t2.due_at == future and t2.remind_at == future
    assert t2.recurrence == "weekly"

    # unknown recurrence falls back to none
    t3 = await ts.create_task(db, user.id, title="Odd", recurrence="yearly")
    assert t3.recurrence == "none"

    earlier = NOW + timedelta(hours=1)
    t0 = await ts.create_task(db, user.id, title="Urgent", due_at=earlier)
    pending = await ts.pending_tasks(db, user.id)
    # dated tasks first (soonest first), undated tasks last (oldest first)
    assert [t.title for t in pending] == ["Urgent", "Call mom", "Buy milk", "Odd"]
    # "last pending" = most recently created pending task
    last = await ts.last_pending_task(db, user.id)
    assert last is not None and last.title == "Urgent"
    assert [t.title for t in await ts.tasks_due_on(db, user.id, NOW.astimezone(IST).date(), TZ)] == ["Urgent", "Call mom"]


async def test_complete_non_recurring_task(db, user_factory):
    user = await user_factory()
    task = await ts.create_task(db, user.id, title="Pay bill", due_at=NOW - timedelta(hours=1))
    nxt = await ts.complete_task(db, user.id, task, TZ, NOW)
    assert nxt is None
    assert task.status == "done"
    assert task.completed_at == NOW
    assert await ts.pending_tasks(db, user.id) == []
    done = await ts.completed_tasks(db, user.id)
    assert [t.id for t in done] == [task.id]
    # completed today (local date of NOW = 22 Dec 2026)
    today_done = await ts.completed_on(db, user.id, NOW.astimezone(IST).date(), TZ)
    assert [t.id for t in today_done] == [task.id]
    assert await ts.completed_on(db, user.id, NOW.astimezone(IST).date() - timedelta(days=1), TZ) == []


@pytest.mark.parametrize(
    ("recurrence", "expected_local"),
    [("daily", "2026-12-23 09:00"), ("weekly", "2026-12-29 09:00"), ("monthly", "2027-01-22 09:00")],
)
async def test_complete_recurring_task_spawns_next_occurrence(db, user_factory, recurrence, expected_local):
    user = await user_factory()
    due = datetime(2026, 12, 22, 3, 30, tzinfo=timezone.utc)  # 22 Dec 09:00 IST
    task = await ts.create_task(db, user.id, title="Water plants", due_at=due, recurrence=recurrence)
    nxt = await ts.complete_task(db, user.id, task, TZ, NOW)
    assert nxt is not None and nxt.id != task.id
    assert task.status == "done"
    assert nxt.status == "pending"
    assert nxt.recurrence == recurrence
    assert nxt.title == "Water plants"
    assert nxt.reminder_sent is False
    assert ist(nxt.remind_at).strftime("%Y-%m-%d %H:%M") == expected_local
    assert nxt.due_at == nxt.remind_at
    assert [t.id for t in await ts.pending_tasks(db, user.id)] == [nxt.id]


async def test_get_and_delete_are_scoped_to_owner(db, user_factory):
    user = await user_factory()
    other = await user_factory(wa_id="918888888888", name="Other")
    task = await ts.create_task(db, user.id, title="Mine")
    assert await ts.get_task(db, other.id, task.id) is None
    assert await ts.delete_task(db, other.id, task.id) is None
    assert await ts.get_task(db, user.id, task.id) is not None
    assert (await ts.delete_task(db, user.id, task.id)).id == task.id
    assert await ts.get_task(db, user.id, task.id) is None


# ── Reminders ──────────────────────────────────────────────────────────


async def test_due_reminders_selection(db, user_factory):
    user = await user_factory()
    overdue = await ts.create_task(db, user.id, title="Overdue", remind_at=NOW - timedelta(minutes=5))
    await ts.create_task(db, user.id, title="Future", remind_at=NOW + timedelta(hours=1))
    await ts.create_task(db, user.id, title="No date")
    already = await ts.create_task(db, user.id, title="Already sent", remind_at=NOW - timedelta(minutes=5))
    already.reminder_sent = True
    done = await ts.create_task(db, user.id, title="Done", remind_at=NOW - timedelta(minutes=5))
    done.status = "done"
    await db.flush()

    due = await ts.due_reminders(db, NOW)
    assert [t.id for t in due] == [overdue.id]


async def test_advance_after_reminder_behavior():
    one_off = Task(title="One-off", recurrence="none", status="pending", reminder_sent=False,
                   remind_at=NOW - timedelta(minutes=2), due_at=NOW - timedelta(minutes=2))
    await ts.advance_after_reminder(one_off, TZ, NOW)
    assert one_off.reminder_sent is True
    assert one_off.remind_at == NOW - timedelta(minutes=2)

    repeating = Task(title="Daily", recurrence="daily", status="pending", reminder_sent=True,
                     remind_at=datetime(2026, 12, 22, 2, 0, tzinfo=timezone.utc),  # 07:30 IST
                     due_at=datetime(2026, 12, 22, 2, 0, tzinfo=timezone.utc))
    await ts.advance_after_reminder(repeating, TZ, NOW)
    assert repeating.reminder_sent is False
    assert repeating.status == "pending"
    assert ist(repeating.remind_at).strftime("%Y-%m-%d %H:%M") == "2026-12-23 07:30"
    assert repeating.due_at == repeating.remind_at


# ── Formatting ─────────────────────────────────────────────────────────


async def test_format_task_list_and_saved_and_nudge(db, user_factory):
    user = await user_factory()
    empty = ts.format_task_list([], TZ, NOW)
    assert "No pending tasks" in empty

    overdue = await ts.create_task(db, user.id, title="Pay electricity bill", remind_at=NOW - timedelta(hours=2))
    today_task = await ts.create_task(db, user.id, title="Buy vegetables", remind_at=NOW + timedelta(hours=3))
    weekly = await ts.create_task(db, user.id, title="Water plants", remind_at=NOW + timedelta(days=1), recurrence="weekly")
    undated = await ts.create_task(db, user.id, title="Read a book")
    tasks = await ts.pending_tasks(db, user.id)

    text = ts.format_task_list(tasks, TZ, NOW)
    assert "*Your tasks* · 4 pending" in text
    assert "*1.* Pay electricity bill" in text
    assert "Overdue" in text
    assert "Buy vegetables" in text and "today" in text
    assert "Water plants" in text
    assert "every week" in text
    assert "Read a book" in text and "No date" in text
    assert "Reply *done 1*" in text

    saved_dated = ts.format_task_saved(today_task, TZ, NOW)
    assert "Task saved" in saved_dated and "Buy vegetables" in saved_dated
    saved_recurring = ts.format_task_saved(weekly, TZ, NOW)
    assert "Reminder set" in saved_recurring and "every week" in saved_recurring
    saved_undated = ts.format_task_saved(undated, TZ, NOW)
    assert "Task added" in saved_undated and "No date set" in saved_undated

    nudge = ts.format_reminder_nudge(overdue, TZ, NOW)
    assert "Reminder" in nudge and "Pay electricity bill" in nudge
    assert "When you're done" in nudge
