"""Expense tracking: create, query, aggregate and format WhatsApp replies."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import EXPENSE_CATEGORIES, Expense, User
from app.timeutil import format_date_relative, format_money, utcnow


def normalize_category(raw: str | None) -> str:
    if not raw:
        return "Other"
    low = raw.strip().lower()
    for cat in EXPENSE_CATEGORIES:
        if cat.lower() == low:
            return cat
    aliases = {
        "food & dining": "Food", "dining": "Food", "restaurant": "Food", "groceries": "Groceries",
        "grocery": "Groceries", "transport": "Transport", "travel": "Travel", "shopping": "Shopping",
        "bill": "Bills & Utilities", "bills": "Bills & Utilities", "utilities": "Bills & Utilities",
        "rent": "Rent", "health": "Health", "medical": "Health", "entertainment": "Entertainment",
        "education": "Education", "personal care": "Personal Care", "gifts": "Gifts & Donations",
        "gift": "Gifts & Donations", "donation": "Gifts & Donations", "other": "Other",
    }
    return aliases.get(low, "Other")


async def add_expense(
    session: AsyncSession,
    user_id: int,
    *,
    amount_paise: int,
    category: str = "Other",
    note: str = "",
    spent_on: date | None = None,
) -> Expense:
    expense = Expense(
        user_id=user_id,
        amount_paise=int(amount_paise),
        category=normalize_category(category),
        note=(note or "").strip()[:200],
        spent_on=spent_on or utcnow().date(),
        created_at=utcnow(),
    )
    session.add(expense)
    await session.flush()
    return expense


async def get_expense(session: AsyncSession, user_id: int, expense_id: int) -> Expense | None:
    res = await session.execute(
        select(Expense).where(Expense.id == expense_id, Expense.user_id == user_id)
    )
    return res.scalar_one_or_none()


async def delete_expense(session: AsyncSession, user_id: int, expense_id: int) -> Expense | None:
    expense = await get_expense(session, user_id, expense_id)
    if expense is None:
        return None
    await session.delete(expense)
    await session.flush()
    return expense


async def delete_last_expense(session: AsyncSession, user_id: int) -> Expense | None:
    res = await session.execute(
        select(Expense).where(Expense.user_id == user_id).order_by(Expense.id.desc()).limit(1)
    )
    expense = res.scalar_one_or_none()
    if expense is None:
        return None
    await session.delete(expense)
    await session.flush()
    return expense


async def list_expenses(
    session: AsyncSession,
    user_id: int,
    *,
    start: date | None = None,
    end: date | None = None,
    category: str | None = None,
    limit: int | None = None,
) -> list[Expense]:
    stmt = select(Expense).where(Expense.user_id == user_id)
    if start is not None:
        stmt = stmt.where(Expense.spent_on >= start)
    if end is not None:
        stmt = stmt.where(Expense.spent_on <= end)
    if category:
        stmt = stmt.where(Expense.category == normalize_category(category))
    stmt = stmt.order_by(Expense.spent_on.desc(), Expense.id.desc())
    if limit:
        stmt = stmt.limit(limit)
    res = await session.execute(stmt)
    return list(res.scalars().all())


async def sum_expenses(
    session: AsyncSession,
    user_id: int,
    *,
    start: date | None = None,
    end: date | None = None,
    category: str | None = None,
) -> tuple[int, int]:
    """Return (total_paise, count)."""
    stmt = select(func.coalesce(func.sum(Expense.amount_paise), 0), func.count(Expense.id)).where(
        Expense.user_id == user_id
    )
    if start is not None:
        stmt = stmt.where(Expense.spent_on >= start)
    if end is not None:
        stmt = stmt.where(Expense.spent_on <= end)
    if category:
        stmt = stmt.where(Expense.category == normalize_category(category))
    res = await session.execute(stmt)
    total, count = res.one()
    return int(total or 0), int(count or 0)


@dataclass
class CategoryTotal:
    category: str
    total_paise: int
    count: int
    share: float = 0.0  # 0..1 of the period total


@dataclass
class PeriodSummary:
    start: date
    end: date
    title: str
    total_paise: int
    count: int
    categories: list[CategoryTotal] = field(default_factory=list)
    expenses: list[Expense] = field(default_factory=list)


async def category_totals(
    session: AsyncSession, user_id: int, *, start: date | None = None, end: date | None = None
) -> list[CategoryTotal]:
    stmt = (
        select(
            Expense.category,
            func.coalesce(func.sum(Expense.amount_paise), 0),
            func.count(Expense.id),
        )
        .where(Expense.user_id == user_id)
    )
    if start is not None:
        stmt = stmt.where(Expense.spent_on >= start)
    if end is not None:
        stmt = stmt.where(Expense.spent_on <= end)
    stmt = stmt.group_by(Expense.category).order_by(func.sum(Expense.amount_paise).desc())
    res = await session.execute(stmt)
    rows = [(str(cat), int(total or 0), int(cnt or 0)) for cat, total, cnt in res.all()]
    grand = sum(r[1] for r in rows) or 1
    return [
        CategoryTotal(category=cat, total_paise=total, count=cnt, share=total / grand)
        for cat, total, cnt in rows
    ]


async def period_summary(
    session: AsyncSession,
    user_id: int,
    *,
    start: date,
    end: date,
    title: str,
    category: str | None = None,
    include_expenses: bool = True,
) -> PeriodSummary:
    cat = normalize_category(category) if category else None
    expenses = await list_expenses(session, user_id, start=start, end=end, category=cat) if include_expenses else []
    total, count = await sum_expenses(session, user_id, start=start, end=end, category=cat)
    if cat:
        categories = [CategoryTotal(category=cat, total_paise=total, count=count, share=1.0 if total else 0.0)]
    else:
        categories = await category_totals(session, user_id, start=start, end=end)
    return PeriodSummary(
        start=start, end=end, title=title, total_paise=total, count=count,
        categories=categories, expenses=expenses,
    )


async def daily_totals(
    session: AsyncSession, user_id: int, *, start: date, end: date
) -> dict[date, int]:
    stmt = (
        select(Expense.spent_on, func.coalesce(func.sum(Expense.amount_paise), 0))
        .where(Expense.user_id == user_id, Expense.spent_on >= start, Expense.spent_on <= end)
        .group_by(Expense.spent_on)
    )
    res = await session.execute(stmt)
    out: dict[date, int] = {}
    for day, total in res.all():
        if isinstance(day, str):
            day = date.fromisoformat(day[:10])
        out[day] = int(total or 0)
    return out


async def overview_totals(session: AsyncSession, user_id: int, today: date) -> dict[str, int]:
    week_start = today - timedelta(days=today.weekday())
    month_start = today.replace(day=1)
    yesterday = today - timedelta(days=1)
    today_total, _ = await sum_expenses(session, user_id, start=today, end=today)
    y_total, _ = await sum_expenses(session, user_id, start=yesterday, end=yesterday)
    week_total, _ = await sum_expenses(session, user_id, start=week_start, end=today)
    month_total, _ = await sum_expenses(session, user_id, start=month_start, end=today)
    all_total, all_count = await sum_expenses(session, user_id)
    return {
        "today": today_total,
        "yesterday": y_total,
        "week": week_total,
        "month": month_total,
        "all_time": all_total,
        "all_count": all_count,
    }


# ── WhatsApp formatting ────────────────────────────────────────────────


def _signed_pct(value: int, reference: int) -> str:
    if reference <= 0:
        return ""
    pct = round((value - reference) / reference * 100)
    if pct == 0:
        return "same as yesterday"
    return f"{abs(pct)}% {'more' if pct > 0 else 'less'} than yesterday"


async def format_saved_expense(
    session: AsyncSession, user_id: int, expense: Expense, *, today: date, tz_name: str, symbol: str = "₹"
) -> str:
    """Confirmation message after logging an expense, including today's and month's running totals."""
    amount = format_money(expense.amount_paise, symbol)
    head = f"✅ *Expense saved*\n*{amount}* · {expense.category}"
    if expense.note and expense.note.lower() not in expense.category.lower():
        head += f" — {expense.note}"
    head += f"\n_{format_date_relative(expense.spent_on, today)}, {expense.spent_on.strftime('%d %b')}_"

    totals = await overview_totals(session, user_id, today)
    today_total = totals["today"]
    if expense.spent_on != today:
        # The running "today" figure stays about today; show that day's total instead.
        day_total, _ = await sum_expenses(session, user_id, start=expense.spent_on, end=expense.spent_on)
        lines = [head, "", f"That day: *{format_money(day_total, symbol)}* · This month: *{format_money(totals['month'], symbol)}*"]
        return "\n".join(lines)
    compare = _signed_pct(today_total, totals["yesterday"])
    compare_txt = f" ({compare})" if compare else ""
    return "\n".join([
        head,
        "",
        f"Today so far: *{format_money(today_total, symbol)}*{compare_txt}",
        f"This month: *{format_money(totals['month'], symbol)}*",
    ])


def format_period_summary(summary: PeriodSummary, *, symbol: str = "₹", category: str | None = None, max_rows: int = 8) -> str:
    if summary.count == 0:
        scope = f" for *{category}*" if category else ""
        return f"💸 *{summary.title}*{scope}\nNo expenses recorded yet. Log one like _I spent ₹200 on food today_."
    unit = "expense" if summary.count == 1 else "expenses"
    scope = f" · {category}" if category else ""
    lines = [
        f"💸 *{summary.title}*{scope}",
        f"Total: *{format_money(summary.total_paise, symbol)}* across {summary.count} {unit}",
    ]
    if len(summary.categories) > 1 or not category:
        lines.append("")
        lines.append("*By category*")
        for c in summary.categories[:max_rows]:
            pct = round(c.share * 100)
            lines.append(f"• {c.category} — *{format_money(c.total_paise, symbol)}* ({pct}%)")
        if len(summary.categories) > max_rows:
            lines.append(f"…and {len(summary.categories) - max_rows} more categories")
    if summary.expenses:
        lines.append("")
        lines.append("*Recent*")
        for e in summary.expenses[:6]:
            note = f" · {e.note}" if e.note and e.note.lower() != e.category.lower() else ""
            lines.append(f"• {format_date_relative(e.spent_on)} — {e.category}{note} — {format_money(e.amount_paise, symbol)}")
        if len(summary.expenses) > 6:
            lines.append(f"…and {len(summary.expenses) - 6} more")
    lines.append("")
    lines.append("_Say \"expenses today\", \"spending this week\" or \"on food this month\" anytime._")
    return "\n".join(lines)


def format_expense_line(expense: Expense, *, symbol: str = "₹") -> str:
    return f"{expense.category} — {format_money(expense.amount_paise, symbol)}" + (f" ({expense.note})" if expense.note else "")
