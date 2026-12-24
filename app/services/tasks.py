"""Task & reminder management."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from sqlalchemy import case, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Task
from app.timeutil import (
    add_months,
    at_local_time,
    ensure_utc,
    format_date_relative,
    format_due,
    local_now,
    to_local,
    utcnow,
)


# ── CRUD ───────────────────────────────────────────────────────────────


async def create_task(
    session: AsyncSession,
    user_id: int,
    *,
    title: str,
    due_at: datetime | None = None,
    remind_at: datetime | None = None,
    recurrence: str = "none",
) -> Task:
    due_at = ensure_utc(due_at) if due_at else None
    remind_at = ensure_utc(remind_at) if remind_at else None
    if due_at is None and remind_at is not None:
        due_at = remind_at
    task = Task(
        user_id=user_id,
        title=title.strip()[:240],
        due_at=due_at,
        remind_at=remind_at if remind_at is not None else due_at,
        recurrence=recurrence if recurrence in ("none", "daily", "weekly", "monthly") else "none",
        status="pending",
        reminder_sent=False,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    session.add(task)
    await session.flush()
    return task


async def get_task(session: AsyncSession, user_id: int, task_id: int) -> Task | None:
    res = await session.execute(select(Task).where(Task.id == task_id, Task.user_id == user_id))
    return res.scalar_one_or_none()


def _pending_order():
    return (
        case((Task.due_at.is_(None), 1), else_=0),
        Task.due_at.asc(),
        Task.id.asc(),
    )


async def pending_tasks(session: AsyncSession, user_id: int, limit: int | None = None) -> list[Task]:
    stmt = (
        select(Task)
        .where(Task.user_id == user_id, Task.status == "pending")
        .order_by(*_pending_order())
    )
    if limit:
        stmt = stmt.limit(limit)
    res = await session.execute(stmt)
    return list(res.scalars().all())


async def last_pending_task(session: AsyncSession, user_id: int) -> Task | None:
    """The most recently created pending task."""
    res = await session.execute(
        select(Task).where(Task.user_id == user_id, Task.status == "pending").order_by(Task.id.desc()).limit(1)
    )
    return res.scalar_one_or_none()


async def completed_tasks(session: AsyncSession, user_id: int, limit: int = 20) -> list[Task]:
    stmt = (
        select(Task)
        .where(Task.user_id == user_id, Task.status == "done")
        .order_by(Task.completed_at.desc(), Task.id.desc())
        .limit(limit)
    )
    res = await session.execute(stmt)
    return list(res.scalars().all())


async def tasks_due_on(session: AsyncSession, user_id: int, day: date, tz_name: str) -> list[Task]:
    """Pending tasks whose due date falls on `day` in the user's local calendar."""
    tasks = await pending_tasks(session, user_id)
    return [t for t in tasks if t.due_at and to_local(t.due_at, tz_name).date() == day]


async def completed_on(session: AsyncSession, user_id: int, day: date, tz_name: str) -> list[Task]:
    tasks = await completed_tasks(session, user_id, limit=100)
    return [t for t in tasks if t.completed_at and to_local(t.completed_at, tz_name).date() == day]


async def complete_task(
    session: AsyncSession, user_id: int, task: Task, tz_name: str, now: datetime | None = None
) -> Task | None:
    """Mark `task` done. For recurring tasks a fresh next occurrence is created and returned."""
    now = ensure_utc(now or utcnow())
    task.status = "done"
    task.completed_at = now
    task.updated_at = now
    next_task: Task | None = None
    if task.recurrence and task.recurrence != "none":
        base = task.remind_at or task.due_at
        if base is not None:
            nxt = advance_recurrence(base, task.recurrence, tz_name, after=now)
            next_task = Task(
                user_id=user_id,
                title=task.title,
                due_at=nxt,
                remind_at=nxt,
                recurrence=task.recurrence,
                status="pending",
                reminder_sent=False,
                created_at=now,
                updated_at=now,
            )
            session.add(next_task)
    await session.flush()
    return next_task


async def delete_task(session: AsyncSession, user_id: int, task_id: int) -> Task | None:
    task = await get_task(session, user_id, task_id)
    if task is None:
        return None
    await session.delete(task)
    await session.flush()
    return task


async def due_reminders(session: AsyncSession, now: datetime | None = None) -> list[Task]:
    now = ensure_utc(now or utcnow())
    stmt = (
        select(Task)
        .where(
            Task.status == "pending",
            Task.reminder_sent.is_(False),
            Task.remind_at.is_not(None),
            Task.remind_at <= now,
        )
        .order_by(Task.remind_at.asc(), Task.id.asc())
    )
    res = await session.execute(stmt)
    return list(res.scalars().all())


async def advance_after_reminder(task: Task, tz_name: str, now: datetime) -> None:
    """For recurring tasks keep them pending at the next occurrence; otherwise mark as sent."""
    if task.recurrence and task.recurrence != "none":
        base = task.remind_at or task.due_at or now
        nxt = advance_recurrence(base, task.recurrence, tz_name, after=now)
        task.remind_at = nxt
        task.due_at = nxt
        task.reminder_sent = False
    else:
        task.reminder_sent = True
    task.updated_at = now


# ── Recurrence helpers ─────────────────────────────────────────────────


def advance_recurrence(dt_utc: datetime, recurrence: str, tz_name: str, after: datetime | None = None) -> datetime:
    """Next occurrence of a recurring reminder, strictly after `after` (default now).

    Works on the user's local calendar so "daily at 7 am" stays at 7 am local
    even across DST changes, and monthly reminders clamp to short months.
    """
    dt_utc = ensure_utc(dt_utc)
    after = ensure_utc(after or utcnow())
    loc = to_local(dt_utc, tz_name)
    local_time: time = loc.time().replace(second=0, microsecond=0, tzinfo=None)
    day = loc.date()
    candidate = dt_utc
    for _ in range(5000):
        if recurrence == "daily":
            day = day + timedelta(days=1)
        elif recurrence == "weekly":
            day = day + timedelta(days=7)
        elif recurrence == "monthly":
            day = add_months(day, 1)
        else:
            return dt_utc
        candidate = at_local_time(day, f"{local_time.hour:02d}:{local_time.minute:02d}", tz_name)
        if candidate > after:
            return candidate
    return candidate


# ── WhatsApp formatting ────────────────────────────────────────────────


_RECURRENCE_LABEL = {"daily": "every day", "weekly": "every week", "monthly": "every month"}


def due_label(task: Task, tz_name: str, now: datetime | None = None, *, short: bool = False) -> str:
    if task.remind_at is None:
        return "No date"
    return format_due(task.remind_at, tz_name, now)


def format_task_list(tasks: list[Task], tz_name: str, now: datetime | None = None, *, symbols: str = "₹") -> str:
    if not tasks:
        return (
            "🎉 *No pending tasks!*\n\n"
            "Add one in plain English, like:\n"
            "_remind me to call mom tomorrow at 7 pm_\n"
            "_add task pay electricity bill by Friday 6 pm_"
        )
    now = ensure_utc(now or utcnow())
    today = local_now(tz_name, now).date()
    n = len(tasks)
    lines = [f"📋 *Your tasks* · {n} pending", ""]
    shown = tasks[:15]
    for i, t in enumerate(shown, start=1):
        label = due_label(t, tz_name, now)
        overdue = bool(t.remind_at and ensure_utc(t.remind_at) < now)
        repeat = _RECURRENCE_LABEL.get(t.recurrence, "")
        meta_bits: list[str] = []
        if overdue:
            meta_bits.append(f"⚠️ Overdue — was {label}")
        elif t.remind_at is not None:
            meta_bits.append(f"⏰ {label}")
        else:
            meta_bits.append("No date")
        if repeat:
            meta_bits.append(f"🔁 {repeat}")
        # mark tasks due today clearly
        marker = ""
        if t.remind_at and to_local(t.remind_at, tz_name).date() == today and not overdue:
            marker = " · today"
        lines.append(f"*{i}.* {t.title}")
        lines.append(f"    {' · '.join(meta_bits)}{marker}")
    if n > len(shown):
        lines.append(f"…and {n - len(shown)} more (see the dashboard for the full list).")
    lines.append("")
    lines.append("Reply *done 1* to complete a task or *delete 1* to remove it.")
    return "\n".join(lines)


def format_task_saved(task: Task, tz_name: str, now: datetime | None = None) -> str:
    now = ensure_utc(now or utcnow())
    repeat = _RECURRENCE_LABEL.get(task.recurrence, "")
    if task.remind_at is not None:
        when = due_label(task, tz_name, now)
        if task.recurrence != "none" and repeat:
            title = f"🔔 *Reminder set*"
            body = f"*{task.title}*\n⏰ {when} · 🔁 {repeat}\n\nI'll message you then."
        else:
            title = "✅ *Task saved*"
            body = f"*{task.title}*\n⏰ {when}\n\nI'll remind you on WhatsApp."
    else:
        title = "✅ *Task added*"
        body = f"*{task.title}*\nNo date set — say _remind me to {task.title.lower()} tomorrow at 9 am_ to schedule a reminder."
    return f"{title}\n{body}"


def format_reminder_nudge(task: Task, tz_name: str, now: datetime | None = None) -> str:
    now = ensure_utc(now or utcnow())
    repeat = _RECURRENCE_LABEL.get(task.recurrence, "")
    lines = [f"🔔 *Reminder*", f"*{task.title}*"]
    if task.remind_at is not None:
        lines.append(f"⏰ {due_label(task, tz_name, now)}" + (f" · 🔁 {repeat}" if repeat else ""))
    lines.append("")
    lines.append("When you're done, say *done* or check it off in the app.")
    return "\n".join(lines)
