"""Dashboard JSON API: profile, overview, chat (text + voice), expenses, tasks, progress."""

from __future__ import annotations

import logging
import mimetypes
import re
import secrets
import time
import uuid
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import SESSION_COOKIE, is_admin_username, verify_session_token
from app.ai import native as native_ai
from app.models import EXPENSE_CATEGORIES, LEVEL_LABELS, LEVELS, Expense, Message, Task, User
from app.services import english as english_svc
from app.services import expenses as expense_svc
from app.services import roleplay as roleplay_svc
from app.services import summary as summary_svc
from app.services import tasks as task_svc
from app.services.parser import resolve_period
from app.services.users import get_or_create_user, get_user_by_id, normalize_wa_id
from app.timeutil import (
    ensure_utc,
    format_day_short,
    format_hhmm,
    format_long_date,
    format_weekday_short,
    iso,
    local_now,
    local_today,
    parse_time_setting,
    rupees_to_paise,
    utcnow,
)

log = logging.getLogger("saish.api")

router = APIRouter(prefix="/api")

_SAFE_AUDIO_RE = re.compile(r"^[A-Za-z0-9_\-]+\.(?:mp3|ogg|oga|m4a|wav|webm|aac|amr)$")
_AUDIO_MIME = {
    ".ogg": "audio/ogg", ".oga": "audio/ogg", ".opus": "audio/ogg", ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4", ".wav": "audio/wav", ".webm": "audio/webm", ".aac": "audio/aac", ".amr": "audio/amr",
}
_SUFFIX_BY_MIME = {
    "audio/ogg": ".ogg", "audio/opus": ".ogg", "audio/mpeg": ".mp3", "audio/mp3": ".mp3",
    "audio/mp4": ".m4a", "audio/webm": ".webm", "audio/wav": ".wav", "audio/x-wav": ".wav",
    "audio/aac": ".aac", "audio/amr": ".amr",
}


# ── Dependencies ───────────────────────────────────────────────────────


def require_token(request: Request) -> None:
    settings = request.app.state.settings
    if not settings.auth_required:
        return
    # 1) Signed-in dashboard session (cookie set by POST /api/auth/login).
    if verify_session_token(request.cookies.get(SESSION_COOKIE), settings) is not None:
        return
    # 2) Optional shared token for scripts / API clients (header or ?token=).
    token = settings.dashboard_token
    if token:
        provided = (
            request.headers.get("X-Dashboard-Token")
            or request.query_params.get("token")
            or ""
        )
        if provided and secrets.compare_digest(
            provided.encode("utf-8"), token.encode("utf-8")
        ):
            return
    raise HTTPException(status_code=401, detail="Invalid or missing dashboard token")


router.dependencies.append(Depends(require_token))


async def get_session(request: Request):
    async with request.app.state.session_factory() as session:
        yield session


async def get_dashboard_user(
    request: Request, session: AsyncSession = Depends(get_session)
) -> User:
    """The account behind this request.

    A signed-in session cookie picks its own ``users`` row, so every dashboard
    visitor only ever sees their own lessons, reminders, money and chat. When
    no account is signed in (shared ``DASHBOARD_TOKEN`` scripts, or an open
    local dashboard with sign-in disabled) the request acts as the owner
    number from ``DASHBOARD_WA_ID``.
    """
    settings = request.app.state.settings
    principal = verify_session_token(request.cookies.get(SESSION_COOKIE), settings)
    if principal is not None:
        user = await get_user_by_id(session, principal.user_id)
        if (
            user is None
            or not user.username
            or user.username.casefold() != principal.username.casefold()
        ):
            raise HTTPException(
                status_code=401, detail="Your session is no longer valid. Please sign in again."
            )
        return user
    user, created = await get_or_create_user(
        session, settings.dashboard_wa_id, tz_name=settings.default_tz
    )
    if created:
        # The dashboard is the owner's own space — skip the WhatsApp onboarding question.
        user.onboarding_step = "done"
        await session.commit()
    return user


# ── Serialisers ────────────────────────────────────────────────────────


def _audio_url(media_path: str | None, request: Request | None = None) -> str | None:
    if not media_path:
        return None
    clean = media_path.replace("\\", "/").lstrip("/")
    url = f"/api/audio/{clean}"
    if request is not None:
        token = request.app.state.settings.dashboard_token
        if token:
            url += f"?token={token}"
    return url


def _user_profile(user: User, settings: Any = None) -> dict[str, Any]:
    _, _, today, _ = _today_for(user)
    streak = english_svc.live_streak(user, today)
    return {
        "id": user.id,
        "username": user.username,
        "is_admin": bool(settings is not None and is_admin_username(settings, user.username)),
        "wa_id": user.wa_id,
        "name": user.name,
        "display_name": user.display_name,
        "level": user.level,
        "level_label": LEVEL_LABELS.get(user.level, user.level),
        "native_language": user.native_language or "english",
        "native_language_label": native_ai.label_for(user.native_language),
        "gems": user.gems or 0,
        "badges": [str(b) for b in (user.badges or [])],
        "voice_replies": bool(user.voice_replies),
        "quiet": bool((user.context or {}).get("quiet")),
        "lesson_time": user.lesson_time,
        "lesson_time_label": format_hhmm(user.lesson_time),
        "summary_time": user.summary_time,
        "summary_time_label": format_hhmm(user.summary_time),
        "timezone": user.timezone,
        "streak": streak,
        "longest_streak": max(user.longest_streak or 0, streak),
        "lessons_completed": user.lessons_completed or 0,
        "last_lesson_date": user.last_lesson_date.isoformat() if user.last_lesson_date else None,
        "onboarding_step": user.onboarding_step,
    }


def _task_dict(task: Task, tz: str, now: datetime, *, last_pending_index: int | None = None) -> dict[str, Any]:
    overdue = bool(
        task.status == "pending" and task.remind_at is not None and ensure_utc(task.remind_at) < now
    )
    return {
        "id": task.id,
        "title": task.title,
        "due_at": iso(task.due_at),
        "remind_at": iso(task.remind_at),
        "due_label": task_svc.due_label(task, tz, now),
        "recurrence": task.recurrence,
        "status": task.status,
        "overdue": overdue,
        "reminder_sent": bool(task.reminder_sent),
        "completed_at": iso(task.completed_at),
        "created_at": iso(task.created_at),
        "index": last_pending_index,
    }


def _expense_dict(expense: Expense, today: date | None = None) -> dict[str, Any]:
    return {
        "id": expense.id,
        "amount_paise": expense.amount_paise,
        "amount": round(expense.amount_paise / 100, 2),
        "category": expense.category,
        "note": expense.note,
        "spent_on": expense.spent_on.isoformat(),
        "created_at": iso(expense.created_at),
    }


def _message_dict(msg: Message, request: Request | None = None) -> dict[str, Any]:
    return {
        "id": msg.id,
        "direction": msg.direction,
        "kind": msg.kind,
        "body": msg.body,
        "media_url": _audio_url(msg.media_path, request),
        "mime": msg.mime,
        "intent": msg.intent,
        "latency_ms": msg.latency_ms,
        "wa_message_id": msg.wa_message_id,
        "created_at": iso(msg.created_at),
    }


def _today_for(user: User) -> tuple[str, datetime, date, datetime]:
    tz = user.timezone or "Asia/Kolkata"
    now = utcnow()
    now_local = local_now(tz, now)
    return tz, now, now_local.date(), now_local


# ── State / profile ────────────────────────────────────────────────────


@router.get("/state")
async def get_state(request: Request, user: User = Depends(get_dashboard_user)):
    settings = request.app.state.settings
    tz, now, today, now_local = _today_for(user)
    return {
        "profile": _user_profile(user, settings),
        "capabilities": {
            "llm": settings.llm_enabled,
            "stt": settings.stt_enabled,
            "tts": settings.tts_active,
            "whatsapp": settings.whatsapp_live,
        },
        "currency_symbol": settings.currency_symbol,
        "today": today.isoformat(),
        "long_date": format_long_date(today),
        "greeting": summary_svc.greeting_for(now_local),
        "now": now.isoformat(),
        "dashboard_wa_id": user.wa_id,
        "assistant_whatsapp_number": settings.assistant_whatsapp_number,
        # Account creation is only offered inside the admin's own session.
        "signup_enabled": bool(
            settings.signup_enabled and is_admin_username(settings, user.username)
        ),
        "auth_required": settings.auth_required,
        "expense_categories": list(EXPENSE_CATEGORIES),
        "levels": [{"key": k, "label": LEVEL_LABELS[k]} for k in LEVELS],
        "native_languages": native_ai.language_list(),
    }


class ProfilePatch(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    whatsapp_number: str | None = Field(default=None, max_length=40)
    level: str | None = None
    native_language: str | None = None
    voice_replies: bool | None = None
    quiet: bool | None = None
    lesson_time: str | None = None
    summary_time: str | None = None
    timezone: str | None = None


@router.patch("/profile")
async def patch_profile(
    payload: ProfilePatch,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_dashboard_user),
):
    if payload.name is not None:
        user.name = payload.name.strip()[:80] or None
    if payload.whatsapp_number is not None:
        new_wa_id = normalize_wa_id(payload.whatsapp_number)
        if new_wa_id is None:
            raise HTTPException(
                status_code=422,
                detail="Enter a valid WhatsApp number with country code, e.g. 919876543210.",
            )
        if new_wa_id != user.wa_id:
            res = await session.execute(select(User).where(User.wa_id == new_wa_id))
            other = res.scalars().first()
            if other is not None and other.id != user.id:
                raise HTTPException(
                    status_code=409,
                    detail="That WhatsApp number is already linked to another account.",
                )
            user.wa_id = new_wa_id
    if payload.level is not None:
        if payload.level not in LEVELS:
            raise HTTPException(status_code=422, detail="Unknown level")
        if payload.level != user.level:
            user.level = payload.level
            today = local_today(user.timezone)
            plan = await english_svc.get_plan_for_day(session, user.id, today, "daily")
            if plan is not None and plan.status == "ready":
                items = await english_svc.get_plan_items(session, plan.id)
                if not items:
                    res = await session.execute(
                        select(func.count(english_svc.Plan.id)).where(
                            english_svc.Plan.user_id == user.id,
                            english_svc.Plan.kind == "daily",
                            english_svc.Plan.status == "completed",
                            english_svc.Plan.plan_date < today,
                        )
                    )
                    from app.ai.curriculum import get_lesson, lesson_count

                    idx = int(res.scalar() or 0) % lesson_count(payload.level)
                    lesson = get_lesson(payload.level, idx)
                    plan.level = payload.level
                    plan.lesson_index = idx
                    plan.topic = lesson["topic"]
    if payload.native_language is not None:
        lang = native_ai.parse_language(payload.native_language)
        if lang is None:
            raise HTTPException(
                status_code=422,
                detail="Unknown native language. Supported: " + ", ".join(native_ai.LANGUAGE_LABELS[k] for k in native_ai.LANGUAGE_ORDER),
            )
        user.native_language = lang
    if payload.voice_replies is not None:
        user.voice_replies = bool(payload.voice_replies)
    if payload.quiet is not None:
        ctx = dict(user.context or {})
        if payload.quiet:
            ctx["quiet"] = True
        else:
            ctx.pop("quiet", None)
        user.context = ctx
    if payload.lesson_time is not None:
        hhmm = parse_time_setting(payload.lesson_time)
        if hhmm is None:
            raise HTTPException(status_code=422, detail="Could not read lesson_time")
        user.lesson_time = hhmm
    if payload.summary_time is not None:
        hhmm = parse_time_setting(payload.summary_time)
        if hhmm is None:
            raise HTTPException(status_code=422, detail="Could not read summary_time")
        user.summary_time = hhmm
    if payload.timezone is not None:
        try:
            ZoneInfo(payload.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise HTTPException(status_code=422, detail="Unknown timezone")
        user.timezone = payload.timezone
    await session.commit()
    return {"profile": _user_profile(user, request.app.state.settings)}


# ── Overview (Today view) ──────────────────────────────────────────────


@router.get("/overview")
async def get_overview(
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_dashboard_user),
):
    settings = request.app.state.settings
    tz, now, today, now_local = _today_for(user)

    plan = await english_svc.ensure_daily_plan(session, user, today)
    items = await english_svc.get_plan_items(session, plan.id)
    await session.commit()
    items_done = sum(1 for it in items if it.status in ("done", "skipped"))
    active_plan = await english_svc.get_active_plan(session, user.id)
    if plan.status == "completed":
        next_topic = english_svc.next_topic(user.level, plan.lesson_index + 1)
    else:
        next_topic = plan.topic

    awaiting = None
    active_kind = None
    active_topic = None
    if active_plan is not None:
        active_kind = active_plan.kind
        active_topic = active_plan.topic
        active_items = await english_svc.get_plan_items(session, active_plan.id)
        active_done = sum(1 for it in active_items if it.status in ("done", "skipped"))
        item = (
            await english_svc.get_item(session, active_plan.awaiting_item_id)
            if active_plan.awaiting_item_id
            else None
        )
        if item is not None and item.status == "pending":
            payload = item.payload or {}
            step = payload.get("step") or english_svc.KIND_STEP.get(item.kind)
            awaiting = {
                "id": item.id,
                "kind": item.kind,
                "label": english_svc.KIND_LABEL.get(item.kind, item.kind),
                "step": step,
                "step_label": english_svc.STEP_LABELS.get(step or "", step or ""),
                "position": item.position,
                "total": len(active_items),
                "prompt": payload.get("question") or item.prompt,
                "options": payload.get("options"),
                "done": active_done,
                "plan_kind": active_plan.kind,
                "topic": active_plan.topic,
            }

    lesson_rows = []
    for it in items:
        payload = it.payload or {}
        step = payload.get("step") or english_svc.KIND_STEP.get(it.kind)
        lesson_rows.append({
            "id": it.id,
            "position": it.position,
            "kind": it.kind,
            "label": english_svc.KIND_LABEL.get(it.kind, it.kind),
            "step": step,
            "step_label": english_svc.STEP_LABELS.get(step or "", step or ""),
            "status": it.status,
            "is_correct": it.is_correct,
        })

    # SuperFluency step ladder preview — used before a plan's items are built
    # and as the step legend for the dashboard.
    step_preview = [
        {"step": step, "label": english_svc.STEP_LABELS[step]}
        for step in ("rule", "jumble", "translate", "vocab", "fix", "sentence", "speak")
    ]

    lesson = {
        "plan_id": plan.id,
        "status": plan.status,
        "topic": plan.topic,
        "level": plan.level,
        "score": float(plan.score) if plan.score is not None else None,
        "items_total": len(items) or None,
        "items_done": items_done,
        "items": lesson_rows,
        "report": plan.report,
        "step_preview": step_preview,
        "estimated_minutes": english_svc.estimated_minutes(max(len(items), len(step_preview))),
        "streak": english_svc.live_streak(user, today),
        "longest_streak": max(user.longest_streak or 0, english_svc.live_streak(user, today)),
        "next_topic": next_topic,
        "active_kind": active_kind,
        "active_topic": active_topic,
        "awaiting": awaiting,
    }

    pending = await task_svc.pending_tasks(session, user.id)
    completed_today = await task_svc.completed_on(session, user.id, today, tz)
    pending_rows = [_task_dict(t, tz, now, last_pending_index=i) for i, t in enumerate(pending[:12], start=1)]
    overdue_n = sum(1 for t in pending if t.remind_at and ensure_utc(t.remind_at) < now)
    due_today_n = sum(
        1
        for t in pending
        if t.remind_at
        and local_now(tz, t.remind_at).date() == today
        and ensure_utc(t.remind_at) >= now
    )

    totals = await expense_svc.overview_totals(session, user.id, today)
    cats = await expense_svc.category_totals(session, user.id, start=today.replace(day=1), end=today)
    series_start = today - timedelta(days=6)
    daily = await expense_svc.daily_totals(session, user.id, start=series_start, end=today)
    series = []
    d = series_start
    while d <= today:
        series.append({
            "date": d.isoformat(), "label": format_day_short(d), "weekday": format_weekday_short(d),
            "total_paise": daily.get(d, 0), "is_today": d == today,
        })
        d += timedelta(days=1)
    recent = await expense_svc.list_expenses(session, user.id, limit=5)
    today_cats = await expense_svc.category_totals(session, user.id, start=today, end=today)

    data = await summary_svc.build_daily_summary_data(
        session, user, today, tz, symbol=settings.currency_symbol, now=now
    )

    return {
        "date": today.isoformat(),
        "long_date": format_long_date(today),
        "greeting": summary_svc.greeting_for(now_local),
        "profile": _user_profile(user, settings),
        "lesson": lesson,
        "roleplay": roleplay_svc.overview(user),
        "tasks": {
            "pending": len(pending),
            "completed_today": len(completed_today),
            "overdue": overdue_n,
            "due_today": due_today_n,
            "items": pending_rows,
        },
        "money": {
            "today": totals["today"],
            "yesterday": totals["yesterday"],
            "week": totals["week"],
            "month": totals["month"],
            "all_time": totals["all_time"],
            "today_categories": [
                {"category": c.category, "total_paise": c.total_paise, "share": round(c.share * 100, 1)}
                for c in today_cats
            ],
            "month_categories": [
                {"category": c.category, "total_paise": c.total_paise, "count": c.count, "share": round(c.share * 100, 1)}
                for c in cats
            ],
            "series": series,
            "recent": [_expense_dict(e) for e in recent],
        },
        "summary_text": summary_svc.format_daily_summary(data),
    }


# ── Expenses ───────────────────────────────────────────────────────────


@router.get("/expenses")
async def list_expenses(
    request: Request,
    period: str = Query("month"),
    category: str | None = Query(None),
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_dashboard_user),
):
    settings = request.app.state.settings
    tz, now, today, _ = _today_for(user)
    period = (period or "month").lower().strip()
    if period == "all":
        res = await session.execute(select(func.min(Expense.spent_on)).where(Expense.user_id == user.id))
        earliest = res.scalar()
        if isinstance(earliest, str):
            earliest = date.fromisoformat(earliest[:10])
        start_date = earliest or today
        end_date = today
        title = "All time"
    else:
        try:
            start_date, end_date, title = resolve_period(period, today)
        except Exception:  # noqa: BLE001
            raise HTTPException(status_code=422, detail="Unknown period")

    cat = expense_svc.normalize_category(category) if category else None
    summ = await expense_svc.period_summary(
        session, user.id, start=start_date, end=end_date, title=title, category=cat
    )
    all_cats = await expense_svc.category_totals(session, user.id, start=start_date, end=end_date)
    overview = await expense_svc.overview_totals(session, user.id, today)

    series_start = max(start_date, end_date - timedelta(days=13))
    daily = await expense_svc.daily_totals(session, user.id, start=series_start, end=end_date)
    series = []
    d = series_start
    while d <= end_date:
        series.append({
            "date": d.isoformat(), "label": format_day_short(d), "weekday": format_weekday_short(d),
            "total_paise": daily.get(d, 0),
        })
        d += timedelta(days=1)

    return {
        "period": period,
        "title": title,
        "start": start_date.isoformat(),
        "end": end_date.isoformat(),
        "category_filter": cat,
        "total_paise": summ.total_paise,
        "period_total_paise": sum(c.total_paise for c in all_cats),
        "count": summ.count,
        "categories": [
            {"category": c.category, "total_paise": c.total_paise, "count": c.count, "share": round(c.share * 100, 1)}
            for c in all_cats
        ],
        "items": [_expense_dict(e) for e in summ.expenses[:300]],
        "series": series,
        "overview": {
            "today": overview["today"], "yesterday": overview["yesterday"], "week": overview["week"],
            "month": overview["month"], "all_time": overview["all_time"], "all_count": overview["all_count"],
        },
        "all_categories": list(EXPENSE_CATEGORIES),
        "currency_symbol": settings.currency_symbol,
    }


class ExpenseIn(BaseModel):
    amount: float | None = None  # rupees
    amount_paise: int | None = None
    category: str = "Other"
    note: str = ""
    spent_on: str | None = None  # YYYY-MM-DD


@router.post("/expenses", status_code=201)
async def create_expense(
    payload: ExpenseIn,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_dashboard_user),
):
    tz, now, today, _ = _today_for(user)
    if payload.amount_paise is not None:
        paise = int(payload.amount_paise)
    elif payload.amount is not None:
        paise = rupees_to_paise(payload.amount)
    else:
        raise HTTPException(status_code=422, detail="amount is required")
    if paise <= 0:
        raise HTTPException(status_code=422, detail="Amount must be greater than zero")
    spent_on = today
    if payload.spent_on:
        try:
            spent_on = date.fromisoformat(payload.spent_on[:10])
        except ValueError:
            raise HTTPException(status_code=422, detail="spent_on must be YYYY-MM-DD")
    expense = await expense_svc.add_expense(
        session, user.id, amount_paise=paise, category=payload.category, note=payload.note, spent_on=spent_on
    )
    await session.commit()
    overview = await expense_svc.overview_totals(session, user.id, today)
    return {"expense": _expense_dict(expense, today), "overview": overview}


@router.delete("/expenses/{expense_id}")
async def delete_expense(
    expense_id: int,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_dashboard_user),
):
    expense = await expense_svc.delete_expense(session, user.id, expense_id)
    if expense is None:
        raise HTTPException(status_code=404, detail="Expense not found")
    await session.commit()
    return {"deleted": expense_id}


# ── Tasks ──────────────────────────────────────────────────────────────


@router.get("/tasks")
async def list_tasks(
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_dashboard_user),
):
    tz, now, today, _ = _today_for(user)
    pending = await task_svc.pending_tasks(session, user.id)
    done = await task_svc.completed_tasks(session, user.id, limit=30)
    completed_today = await task_svc.completed_on(session, user.id, today, tz)
    return {
        "pending": [_task_dict(t, tz, now, last_pending_index=i) for i, t in enumerate(pending, start=1)],
        "completed": [_task_dict(t, tz, now) for t in done],
        "counts": {
            "pending": len(pending),
            "completed": len(done),
            "completed_today": len(completed_today),
            "overdue": sum(1 for t in pending if t.remind_at and ensure_utc(t.remind_at) < now),
        },
        "recurrences": ["none", "daily", "weekly", "monthly"],
        "today": today.isoformat(),
    }


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=240)
    due_at: datetime | None = None
    remind_at: datetime | None = None
    recurrence: str = "none"


class TaskPatch(BaseModel):
    title: str | None = Field(default=None, max_length=240)
    due_at: datetime | None = None
    remind_at: datetime | None = None
    recurrence: str | None = None
    done: bool | None = None
    clear_due: bool = False


@router.post("/tasks", status_code=201)
async def create_task_endpoint(
    payload: TaskIn,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_dashboard_user),
):
    tz, now, today, _ = _today_for(user)
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="Title is required")
    remind_at = ensure_utc(payload.remind_at) if payload.remind_at else None
    due_at = ensure_utc(payload.due_at) if payload.due_at else remind_at
    task = await task_svc.create_task(
        session, user.id, title=title, due_at=due_at, remind_at=remind_at or due_at, recurrence=payload.recurrence
    )
    await session.commit()
    return {"task": _task_dict(task, tz, now)}


@router.patch("/tasks/{task_id}")
async def patch_task(
    task_id: int,
    payload: TaskPatch,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_dashboard_user),
):
    tz, now, today, _ = _today_for(user)
    task = await task_svc.get_task(session, user.id, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    next_task = None
    if payload.title is not None:
        title = payload.title.strip()
        if not title:
            raise HTTPException(status_code=422, detail="Title cannot be empty")
        task.title = title[:240]
    if payload.clear_due:
        task.due_at = None
        task.remind_at = None
        task.reminder_sent = False
    else:
        if payload.due_at is not None:
            task.due_at = ensure_utc(payload.due_at)
            task.reminder_sent = False
        if payload.remind_at is not None:
            task.remind_at = ensure_utc(payload.remind_at)
            task.reminder_sent = False
    if payload.recurrence is not None:
        if payload.recurrence not in ("none", "daily", "weekly", "monthly"):
            raise HTTPException(status_code=422, detail="Unknown recurrence")
        task.recurrence = payload.recurrence
    if payload.done is True and task.status != "done":
        next_task = await task_svc.complete_task(session, user.id, task, tz, now)
    elif payload.done is False and task.status == "done":
        task.status = "pending"
        task.completed_at = None
        task.reminder_sent = False
    task.updated_at = now
    await session.commit()
    pending = await task_svc.pending_tasks(session, user.id)
    index = next((i for i, t in enumerate(pending, start=1) if t.id == task.id), None)
    return {
        "task": _task_dict(task, tz, now, last_pending_index=index),
        "next": _task_dict(next_task, tz, now) if next_task else None,
        "completed_today": len(await task_svc.completed_on(session, user.id, today, tz)),
    }


@router.post("/tasks/{task_id}/complete")
async def complete_task_endpoint(
    task_id: int,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_dashboard_user),
):
    tz, now, today, _ = _today_for(user)
    task = await task_svc.get_task(session, user.id, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.status == "done":
        return {"task": _task_dict(task, tz, now), "next": None,
                "completed_today": len(await task_svc.completed_on(session, user.id, today, tz))}
    next_task = await task_svc.complete_task(session, user.id, task, tz, now)
    await session.commit()
    return {
        "task": _task_dict(task, tz, now),
        "next": _task_dict(next_task, tz, now) if next_task else None,
        "completed_today": len(await task_svc.completed_on(session, user.id, today, tz)),
    }


@router.delete("/tasks/{task_id}")
async def delete_task_endpoint(
    task_id: int,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_dashboard_user),
):
    task = await task_svc.delete_task(session, user.id, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    await session.commit()
    return {"deleted": task_id}


# ── Progress ───────────────────────────────────────────────────────────


@router.get("/progress")
async def get_progress(
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_dashboard_user),
):
    tz, now, today, _ = _today_for(user)
    data = await english_svc.progress_overview(session, user, today, tz)
    data["today"] = today.isoformat()
    data["next_topic"] = (
        english_svc.next_topic(user.level, user.lessons_completed or 0)
        if data.get("today_status") != "completed"
        else data.get("next_topic")
    )
    return data


@router.post("/mistakes/{mistake_id}/resolve")
async def resolve_mistake_endpoint(
    mistake_id: int,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_dashboard_user),
):
    mistake = await english_svc.resolve_mistake(session, user.id, mistake_id)
    if mistake is None:
        raise HTTPException(status_code=404, detail="Mistake not found")
    await session.commit()
    return {"id": mistake.id, "status": mistake.status}


@router.post("/mistakes/{mistake_id}/reopen")
async def reopen_mistake_endpoint(
    mistake_id: int,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_dashboard_user),
):
    res = await session.execute(
        select(english_svc.Mistake).where(
            english_svc.Mistake.id == mistake_id, english_svc.Mistake.user_id == user.id
        )
    )
    mistake = res.scalar_one_or_none()
    if mistake is None:
        raise HTTPException(status_code=404, detail="Mistake not found")
    mistake.status = "open"
    mistake.resolved_at = None
    await session.commit()
    return {"id": mistake.id, "status": mistake.status}


# ── Chat ───────────────────────────────────────────────────────────────


@router.get("/chat")
async def chat_history(
    request: Request,
    limit: int = Query(150, ge=1, le=400),
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_dashboard_user),
):
    res = await session.execute(
        select(Message).where(Message.user_id == user.id).order_by(Message.id.desc()).limit(limit)
    )
    msgs = list(reversed(res.scalars().all()))
    return {"messages": [_message_dict(m, request) for m in msgs]}


class ChatIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    voice: bool = False  # ask for a spoken reply too (browser "call" mode)


@router.post("/chat/send")
async def chat_send(
    payload: ChatIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_dashboard_user),
):
    state = request.app.state
    text = payload.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="Message is empty")
    in_msg = await state.notifier.log_message(session, user.id, "in", text, kind="text")
    started = time.perf_counter()
    result = await state.brain.handle_text(session, user, text, source="dashboard", is_voice=False)
    if payload.voice:
        result.voice = True
    latency_ms = int((time.perf_counter() - started) * 1000)
    delivered = await state.notifier.send_replies(
        session, user, result.replies, intent=result.intent, voice=result.voice, latency_ms=latency_ms,
        deliver=False,
    )
    await session.commit()
    audio_url = _audio_url(delivered.get("audio_path"), request)
    return {
        "replies": result.replies,
        "intent": result.intent,
        "audio_url": audio_url,
        "messages": [_message_dict(m, request) for m in [in_msg, *delivered["messages"]]],
        "profile": _user_profile(user, state.settings),
    }


@router.post("/chat/voice")
async def chat_voice(
    request: Request,
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_dashboard_user),
):
    state = request.app.state
    settings = state.settings
    data = await file.read()
    if not data:
        raise HTTPException(status_code=422, detail="Empty audio upload")
    mime = (file.content_type or "audio/ogg").split(";")[0].strip().lower()
    suffix = _SUFFIX_BY_MIME.get(mime, ".webm")
    settings.ensure_dirs()
    filename = f"{uuid.uuid4().hex}{suffix}"
    (settings.audio_dir / "in" / filename).write_bytes(data)

    if not state.speech.stt_available:
        if getattr(state.speech, "stt_degraded", False):
            reply = (
                "🎙️ Voice transcription is temporarily unavailable right now — please type your message, "
                "or use the mic button with your browser's speech recognition."
            )
        else:
            reply = (
                "🎙️ I received your voice note, but voice transcription isn't switched on yet "
                "(add an `LLM_API_KEY`). Try the mic button with your browser's speech recognition, or type your message."
            )
        in_msg = await state.notifier.log_message(
            session, user.id, "in", "", kind="voice", media_path=f"in/{filename}", mime=mime
        )
        delivered = await state.notifier.send_replies(
            session, user, [reply], intent="voice_error", voice=False, deliver=False
        )
        await session.commit()
        return {
            "transcript": None, "replies": [reply], "intent": "voice_error", "audio_url": None,
            "messages": [_message_dict(m, request) for m in [in_msg, *delivered["messages"]]],
            "profile": _user_profile(user, settings),
        }

    started = time.perf_counter()
    transcript = ""
    try:
        transcript = (await state.brain.transcribe_audio(data, mime=mime, filename=f"voice{suffix}")) or ""
    except Exception:  # noqa: BLE001
        log.exception("Transcription failed")
    transcript = transcript.strip()
    in_msg = await state.notifier.log_message(
        session, user.id, "in", transcript, kind="voice", media_path=f"in/{filename}", mime=mime
    )
    if not transcript:
        if getattr(state.speech, "stt_degraded", False):
            reply = (
                "🎙️ Voice transcription is temporarily unavailable right now — please type your message, "
                "or use the mic button with your browser's speech recognition."
            )
        else:
            reply = "🎙️ Sorry, I couldn't make out the words in that voice note. Could you try again a little closer to the mic?"
        delivered = await state.notifier.send_replies(
            session, user, [reply], intent="voice_error", voice=False, deliver=False
        )
        await session.commit()
        return {
            "transcript": None, "replies": [reply], "intent": "voice_error", "audio_url": None,
            "messages": [_message_dict(m, request) for m in [in_msg, *delivered["messages"]]],
            "profile": _user_profile(user, settings),
        }

    result = await state.brain.handle_text(session, user, transcript, source="dashboard", is_voice=True)
    latency_ms = int((time.perf_counter() - started) * 1000)
    delivered = await state.notifier.send_replies(
        session, user, result.replies, intent=result.intent, voice=True, latency_ms=latency_ms,
        deliver=False,
    )
    await session.commit()
    return {
        "transcript": transcript,
        "replies": result.replies,
        "intent": result.intent,
        "audio_url": _audio_url(delivered.get("audio_path"), request),
        "messages": [_message_dict(m, request) for m in [in_msg, *delivered["messages"]]],
        "profile": _user_profile(user, settings),
    }


@router.delete("/chat")
async def clear_chat(
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_dashboard_user),
):
    res = await session.execute(delete(Message).where(Message.user_id == user.id))
    await session.commit()
    return {"deleted": int(res.rowcount or 0)}


# ── Audio files ────────────────────────────────────────────────────────


@router.get("/audio/{direction}/{filename}")
async def get_audio(direction: str, filename: str, request: Request):
    if direction not in ("in", "out") or not _SAFE_AUDIO_RE.match(filename):
        raise HTTPException(status_code=404, detail="Not found")
    audio_root = request.app.state.settings.audio_dir
    path = (audio_root / direction / filename).resolve()
    try:
        path.relative_to(audio_root.resolve())
    except ValueError:
        raise HTTPException(status_code=404, detail="Not found")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Not found")
    # Prefer our own audio types: mimetypes reports ".webm" as "video/webm", which
    # some browsers refuse to feed to an <audio> element.
    media_type = _AUDIO_MIME.get(path.suffix.lower()) or mimetypes.guess_type(filename)[0] or "application/octet-stream"
    return FileResponse(path, media_type=media_type)
