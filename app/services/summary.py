"""Daily summary: English progress + tasks + money in one friendly wrap-up."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User
from app.services import english as english_svc
from app.services import expenses as expense_svc
from app.services import tasks as task_svc
from app.timeutil import (
    ensure_utc,
    format_money,
    format_hhmm,
    local_now,
    to_local,
    utcnow,
)


def greeting_for(local_dt) -> str:
    hour = local_dt.hour
    if 4 <= hour < 12:
        return "Good morning"
    if 12 <= hour < 17:
        return "Good afternoon"
    return "Good evening"


async def build_daily_summary_data(
    session: AsyncSession, user: User, today: date, tz_name: str, symbol: str = "₹", now=None
) -> dict[str, Any]:
    now = ensure_utc(now or utcnow())
    now_local = local_now(tz_name, now)
    loc_today = now_local.date()
    if today != loc_today:
        today = loc_today

    # English
    plan = await english_svc.get_plan_for_day(session, user.id, today, "daily")
    items = await english_svc.get_plan_items(session, plan.id) if plan else []
    done = [it for it in items if it.status == "done"]
    if plan is not None and plan.status != "completed":
        topic = plan.topic
        next_topic = plan.topic  # the lesson still waiting today
    else:
        topic = plan.topic if plan is not None else english_svc.next_topic(user.level, user.lessons_completed or 0)
        next_topic = english_svc.next_topic(
            user.level, (plan.lesson_index + 1) if plan is not None else (user.lessons_completed or 0)
        )
    english: dict[str, Any] = {
        "plan_id": plan.id if plan else None,
        "status": plan.status if plan else "none",
        "topic": topic,
        "score": float(plan.score) if plan and plan.score is not None else None,
        "items_total": len(items),
        "items_done": len(done),
        "streak": english_svc.live_streak(user, today),
        "longest_streak": max(user.longest_streak or 0, english_svc.live_streak(user, today)),
        "next_topic": next_topic,
    }

    # Tasks
    pending = await task_svc.pending_tasks(session, user.id)
    completed_today = await task_svc.completed_on(session, user.id, today, tz_name)
    overdue = [t for t in pending if t.remind_at and ensure_utc(t.remind_at) < now]
    due_today = [
        t for t in pending
        if t.remind_at and to_local(t.remind_at, tz_name).date() == today and ensure_utc(t.remind_at) >= now
    ]
    tasks: dict[str, Any] = {
        "pending": len(pending),
        "overdue": len(overdue),
        "due_today": len(due_today),
        "completed_today": len(completed_today),
        "pending_items": [
            {"id": t.id, "title": t.title, "due": task_svc.due_label(t, tz_name, now),
             "overdue": bool(t.remind_at and ensure_utc(t.remind_at) < now), "recurrence": t.recurrence}
            for t in pending[:15]
        ],
        "overdue_titles": [t.title for t in overdue[:3]],
    }

    # Money
    totals = await expense_svc.overview_totals(session, user.id, today)
    cats = await expense_svc.category_totals(session, user.id, start=today, end=today)
    top = cats[0] if cats else None
    money: dict[str, Any] = {
        "today": totals["today"],
        "yesterday": totals["yesterday"],
        "week": totals["week"],
        "month": totals["month"],
        "top_category": top.category if top else None,
        "top_category_paise": top.total_paise if top else 0,
    }

    return {
        "date": today.isoformat(),
        "greeting": greeting_for(now_local),
        "name": user.display_name,
        "english": english,
        "tasks": tasks,
        "money": money,
        "lesson_time": format_hhmm(user.lesson_time),
        "currency_symbol": symbol,
    }


def format_daily_summary(data: dict[str, Any]) -> str:
    symbol = data.get("currency_symbol", "₹")
    name = data.get("name") or "there"
    d = date.fromisoformat(data["date"])
    e, t, m = data["english"], data["tasks"], data["money"]

    lines: list[str] = [
        f"🌙 *Your day, wrapped* · {d.strftime('%a')}, {d.strftime('%d %b')}",
        "",
        "📘 *English*",
    ]
    status = e["status"]
    if status == "completed":
        lines.append(f"✅ Lesson complete — *{int(round(e['score'] or 0))}%* on “{e['topic']}”")
    elif status == "active":
        lines.append(f"⏳ In progress — {e['items_done']}/{e['items_total']} questions done on “{e['topic']}”")
        lines.append("_Say *start lesson* to pick up where you left off._")
    elif status == "ready":
        lines.append(f"📖 Today's lesson is ready: “{e['topic']}”")
        lines.append("_Say *start lesson* — it takes about 5 minutes._")
    else:
        lines.append(f"📖 Today's topic is waiting: “{e['topic']}”")
        lines.append("_Say *start lesson* — it takes about 5 minutes._")
    streak = e["streak"]
    if streak:
        lines.append(f"🔥 Streak: *{streak} day{'s' if streak != 1 else ''}*")
    else:
        lines.append("🔥 Start a streak today — one lesson is all it takes.")

    lines.append("")
    lines.append("✅ *Tasks*")
    if t["pending"] == 0:
        lines.append("No pending tasks — you're all clear! 🎉" if t["completed_today"] == 0 else f"No pending tasks — and you finished {t['completed_today']} today! 🎉")
    else:
        bits = [f"*{t['pending']}* pending"]
        if t["due_today"]:
            bits.append(f"{t['due_today']} still due today")
        if t["overdue"]:
            bits.append(f"{t['overdue']} overdue")
        lines.append(" · ".join(bits))
        for title in t["overdue_titles"]:
            lines.append(f"⚠️ Overdue: {title}")
        if t["completed_today"]:
            lines.append(f"Done today: {t['completed_today']} ✓")

    lines.append("")
    lines.append("💸 *Money*")
    if m["today"] == 0:
        lines.append("No expenses logged today.")
    else:
        txt = f"Today: *{format_money(m['today'], symbol)}*"
        if m["yesterday"] > 0:
            pct = round((m["today"] - m["yesterday"]) / m["yesterday"] * 100)
            if pct == 0:
                txt += " (same as yesterday)"
            else:
                txt += f" ({abs(pct)}% {'more' if pct > 0 else 'less'} than yesterday)"
        lines.append(txt)
        if m["top_category"]:
            lines.append(f"Top category: {m['top_category']} — {format_money(m['top_category_paise'], symbol)}")
    lines.append(f"This week: {format_money(m['week'], symbol)} · This month: {format_money(m['month'], symbol)}")

    lines.append("")
    who = name if name and name != "there" else ""
    if status in ("completed",):
        lead = f"Rest well, {who}" if who else "Rest well"
        lines.append(f"{lead} — tomorrow's lesson is “{e['next_topic']}”. See you at {data['lesson_time']} 🌱")
    else:
        lines.append(f"See you tomorrow at {data['lesson_time']}{f', {who}' if who else ''}. 🌱")
    return "\n".join(lines)


async def daily_summary(
    session: AsyncSession, user: User, today: date, tz_name: str, symbol: str = "₹", now=None
) -> str:
    data = await build_daily_summary_data(session, user, today, tz_name, symbol, now=now)
    return format_daily_summary(data)
