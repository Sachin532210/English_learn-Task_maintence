"""Background scheduler: task reminders, daily lesson drops, evening summaries.

The loop wakes up every ``SCHEDULER_INTERVAL`` seconds (default 20) and checks
what is due. Every job is idempotent per user, so missed or duplicated ticks
never double-send.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.models import Plan, ScheduledLog, Task, User
from app.services import english as english_svc
from app.services import summary as summary_svc
from app.services import tasks as task_svc
from app.timeutil import at_local_time, ensure_utc, format_hhmm, local_now, to_local, utcnow

log = logging.getLogger("saish.scheduler")


class Scheduler:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession], settings: Settings, notifier) -> None:
        self.session_factory = session_factory
        self.settings = settings
        self.notifier = notifier

    # ── One pass over everything that might be due ─────────────────────

    async def run_due(self, now: datetime | None = None) -> None:
        now = ensure_utc(now or utcnow())
        await self._send_task_reminders(now)
        await self._send_lesson_drops(now)
        await self._send_summaries(now)

    async def run_forever(self, stop_event: asyncio.Event | None = None) -> None:
        interval = max(5.0, float(self.settings.scheduler_interval))
        log.info("Scheduler started (every %.0fs)", interval)
        while True:
            if stop_event is not None and stop_event.is_set():
                break
            try:
                await self.run_due()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - the loop must survive any single bad tick
                log.exception("Scheduler tick failed")
            try:
                if stop_event is not None:
                    await asyncio.wait_for(stop_event.wait(), timeout=interval)
                else:
                    await asyncio.sleep(interval)
            except asyncio.TimeoutError:
                continue
            except asyncio.CancelledError:
                raise

    # ── Task reminders ─────────────────────────────────────────────────

    async def _send_task_reminders(self, now: datetime) -> None:
        async with self.session_factory() as session:
            ids = [t.id for t in await task_svc.due_reminders(session, now)]
        for tid in ids:
            async with self.session_factory() as session:
                try:
                    task = await session.get(Task, tid)
                    if task is None or task.status != "pending" or task.reminder_sent:
                        continue
                    if task.remind_at is None or ensure_utc(task.remind_at) > now:
                        continue
                    user = await session.get(User, task.user_id)
                    if user is None:
                        continue
                    text = task_svc.format_reminder_nudge(task, user.timezone or self.settings.default_tz, now)
                    await self.notifier.send_replies(
                        session, user, [text], intent="reminder", voice=False,
                        template=bool(self.settings.whatsapp_reminder_template),
                    )
                    await task_svc.advance_after_reminder(task, user.timezone or self.settings.default_tz, now)
                    await session.commit()
                except asyncio.CancelledError:
                    raise
                except Exception:  # noqa: BLE001
                    log.exception("Reminder failed for task #%s", tid)
                    await session.rollback()

    # ── Daily lesson drops ─────────────────────────────────────────────

    async def _send_lesson_drops(self, now: datetime) -> None:
        for user_id in await self._user_ids():
            async with self.session_factory() as session:
                try:
                    await self._lesson_drop_for(session, user_id, now)
                except asyncio.CancelledError:
                    raise
                except IntegrityError:
                    await session.rollback()
                except Exception:  # noqa: BLE001
                    log.exception("Lesson drop failed for user #%s", user_id)
                    await session.rollback()

    async def _lesson_drop_for(self, session: AsyncSession, user_id: int, now: datetime) -> None:
        user = await session.get(User, user_id)
        if user is None or user.onboarding_step != "done":
            return
        tz = user.timezone or self.settings.default_tz
        loc = local_now(tz, now)
        today = loc.date()
        due_at = at_local_time(today, user.lesson_time or "07:30", tz)
        if now < due_at:
            return
        # Don't drop a lesson on the same day the user joined — they just went through onboarding.
        if user.created_at is not None and to_local(user.created_at, tz).date() >= today:
            return
        key = f"lesson:{today.isoformat()}"
        if await self._already_logged(session, user_id, key):
            return
        if (user.context or {}).get("quiet"):
            # Daily messages muted: mark today's drop as handled so it doesn't arrive late on unmute.
            session.add(ScheduledLog(user_id=user_id, job_key=key, created_at=now))
            await session.commit()
            return
        plan = await english_svc.ensure_daily_plan(session, user, today)
        if plan.status == "completed":
            session.add(ScheduledLog(user_id=user_id, job_key=key, created_at=now))
            await session.commit()
            return
        if plan.status == "ready":
            # Build the question list now (idempotent) so the drop shows the real count.
            try:
                items_n = len(await english_svc.build_plan_items(session, user, plan))
            except Exception:  # noqa: BLE001
                log.exception("Could not prepare lesson items for user #%s", user_id)
                await session.rollback()
                return
        else:
            items_n = len(await english_svc.get_plan_items(session, plan.id))
        text = self._lesson_drop_text(user, plan, loc, items_total=items_n or None)
        await self.notifier.send_replies(session, user, [text], intent="lesson_drop", voice=False)
        session.add(ScheduledLog(user_id=user_id, job_key=key, created_at=now))
        await session.commit()

    def _lesson_drop_text(self, user: User, plan: Plan, loc: datetime, *, items_total: int | None = None) -> str:
        greeting = summary_svc.greeting_for(loc)
        name = user.display_name
        lines = [f"{greeting}, {name}! ☀️", ""]
        if plan.status == "active":
            lines.append(f"*Today's English lesson: {plan.topic}* is half-done — let's finish it.")
            lines.append("Reply *continue* (or just send a voice note) to pick up where you left off.")
        else:
            n = items_total or 7
            lines.append(f"*Today's English lesson is ready: {plan.topic}*")
            lines.append(f"{n} quick questions · about {english_svc.estimated_minutes(n)} minutes · level: {plan.level}.")
            lines.append("")
            lines.append("Reply *start lesson* to begin.")
        streak = english_svc.live_streak(user, loc.date())
        if streak > 0:
            lines.append(f"🔥 Keep your {streak}-day streak alive.")
        elif (user.longest_streak or 0) > 1:
            lines.append(f"🌱 Start a fresh streak today — your best is {user.longest_streak} days.")
        else:
            lines.append("🌱 One lesson today and your streak begins.")
        lines.append("")
        lines.append(f"_(Lesson time: {format_hhmm(user.lesson_time)} · change it with \"lesson time 6:30 am\".)_")
        return "\n".join(lines)

    # ── Evening summaries ──────────────────────────────────────────────

    async def _send_summaries(self, now: datetime) -> None:
        for user_id in await self._user_ids():
            async with self.session_factory() as session:
                try:
                    await self._summary_for(session, user_id, now)
                except asyncio.CancelledError:
                    raise
                except IntegrityError:
                    await session.rollback()
                except Exception:  # noqa: BLE001
                    log.exception("Daily summary failed for user #%s", user_id)
                    await session.rollback()

    async def _summary_for(self, session: AsyncSession, user_id: int, now: datetime) -> None:
        user = await session.get(User, user_id)
        if user is None or user.onboarding_step != "done":
            return
        tz = user.timezone or self.settings.default_tz
        loc = local_now(tz, now)
        today = loc.date()
        due_at = at_local_time(today, user.summary_time or "21:00", tz)
        if now < due_at:
            return
        if user.created_at is not None and to_local(user.created_at, tz).date() >= today:
            return
        key = f"summary:{today.isoformat()}"
        if await self._already_logged(session, user_id, key):
            return
        if (user.context or {}).get("quiet"):
            session.add(ScheduledLog(user_id=user_id, job_key=key, created_at=now))
            await session.commit()
            return
        # Make sure a ready plan exists for today so the summary can name the topic even if none was built yet.
        await english_svc.ensure_daily_plan(session, user, today)
        text = await summary_svc.daily_summary(
            session, user, today, tz, symbol=self.settings.currency_symbol, now=now
        )
        await self.notifier.send_replies(session, user, [text], intent="summary", voice=False)
        session.add(ScheduledLog(user_id=user_id, job_key=key, created_at=now))
        await session.commit()

    # ── Helpers ────────────────────────────────────────────────────────

    async def _user_ids(self) -> list[int]:
        async with self.session_factory() as session:
            res = await session.execute(select(User.id).where(User.onboarding_step == "done"))
            return [int(x) for x in res.scalars().all()]

    async def _already_logged(self, session: AsyncSession, user_id: int, key: str) -> bool:
        res = await session.execute(
            select(ScheduledLog.id).where(ScheduledLog.user_id == user_id, ScheduledLog.job_key == key)
        )
        return res.scalar_one_or_none() is not None
