"""Deterministic natural-language parsing: expenses, dates, tasks, commands."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from app.services import parser as P
from app.services.parser import _local

TODAY = date(2026, 12, 22)
# Tuesday 22 Dec 2026, 10:00 IST
NOW = datetime(2026, 12, 22, 4, 30, tzinfo=timezone.utc)
TZ = "Asia/Kolkata"


def local(now: datetime, hhmm: str) -> datetime:
    h, m = (int(x) for x in hhmm.split(":"))
    return _local(now.astimezone(P.get_tz(TZ)).date(), h, m, TZ)


# ── Amounts & categories ───────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "paise"),
    [
        ("I spent ₹200 on food", 20000),
        ("spent rs. 249.50 on lunch", 24950),
        ("paid 1,200 for electricity", 120000),
        ("spent 1.5k on shoes", 150000),
        ("spent 12k on rent", 1200000),
        ("I spent 200 rupees on auto", 20000),
    ],
)
def test_extract_amount_forms(text, paise):
    m = P.extract_amount(text)
    assert m is not None
    assert m.paise == paise


def test_extract_amount_ignores_non_money_numbers():
    assert P.extract_amount("remind me in 20 minutes") is None
    assert P.extract_amount("level 2") is None
    assert P.extract_amount("no numbers here") is None


@pytest.mark.parametrize(
    ("text", "category"),
    [
        ("masala chai and samosa", "Food"),
        ("vegetables from the market", "Groceries"),
        ("auto to office", "Transport"),
        ("electricity bill", "Bills & Utilities"),
        ("house rent", "Rent"),
        ("medicines", "Health"),
        ("netflix subscription", "Entertainment"),
        ("English book", "Education"),
        ("flight tickets", "Travel"),
        ("haircut", "Personal Care"),
        ("birthday gift", "Gifts & Donations"),
        ("new t-shirt", "Shopping"),
        ("new phone", "Shopping"),
    ],
)
def test_guess_category(text, category):
    assert P.guess_category(text) == category


@pytest.mark.parametrize("text", ["something random", "", "car", "English workbook"])
def test_guess_category_returns_none_when_unknown(text):
    # Callers fall back to "Other" when no keyword matches.
    assert P.guess_category(text) is None


# ── Expense logging ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "paise", "category", "spent_on", "note"),
    [
        ("I spent ₹200 on food today", 20000, "Food", TODAY, "food"),
        ("spent 250 on groceries yesterday", 25000, "Groceries", date(2026, 12, 21), "groceries"),
        ("Paid 500 electricity bill", 50000, "Bills & Utilities", TODAY, "electricity bill"),
        ("chai 20", 2000, "Food", TODAY, "chai"),
        ("Coffee 120", 12000, "Food", TODAY, "Coffee"),
        ("I bought vegetables for 250", 25000, "Groceries", TODAY, "vegetables"),
        ("I had lunch for 200", 20000, "Food", TODAY, "lunch"),
        ("spent 75 rupees on tea today", 7500, "Food", TODAY, "tea"),
        ("paid 300 for cab", 30000, "Transport", TODAY, "cab"),
        ("bought medicines for 150", 15000, "Health", TODAY, "medicines"),
        ("₹300 on medicines", 30000, "Health", TODAY, "medicines"),
        ("netflix subscription 199", 19900, "Entertainment", TODAY, "netflix subscription"),
        ("spent 12k on rent", 1200000, "Rent", TODAY, "rent"),
        ("I spent ₹1,25,000 on a car", 12500000, "Other", TODAY, "a car"),
    ],
)
def test_parse_expense_add(text, paise, category, spent_on, note):
    r = P.parse_expense_add(text, TODAY)
    assert r is not None, text
    assert r.amount_paise == paise
    assert r.category == category
    assert r.spent_on == spent_on
    assert r.note == note
    assert r.needs_amount is False


def test_parse_expense_add_without_amount_asks_for_it():
    r = P.parse_expense_add("I spent on food", TODAY)
    assert r is not None
    assert r.amount_paise is None
    assert r.needs_amount is True
    assert r.category == "Food"


@pytest.mark.parametrize(
    "text",
    [
        "add 100 to my wallet",
        "salary 50000 credited",
        "how much did I spend on food today",
        "I spent 200 on food today",  # a log, not a query
        "hello there",
        "",
    ],
)
def test_expense_parse_rejects_non_matches(text):
    if text == "I spent 200 on food today":
        assert P.parse_expense_query(text, TODAY) is None
    else:
        assert P.parse_expense_add(text, TODAY) is None


# ── Expense queries ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "period", "category"),
    [
        ("how much did I spend this week", "week", None),
        ("spending this month", "month", None),
        ("expenses today", "today", None),
        ("yesterday's expenses", "yesterday", None),
        ("last month expenses", "last_month", None),
        ("show my expenses", "month", None),
        ("where did my money go", "month", None),
        ("how much did I spend on food this month", "month", "Food"),
        ("total spend on transport", "month", "Transport"),
        ("expenses on groceries this week", "week", "Groceries"),
        # Category-first queries (the ones suggested by the menu/footer).
        ("on food this month", "month", "Food"),
        ("on transport this week", "week", "Transport"),
        ("on groceries today", "today", "Groceries"),
        ("for bills last month", "last_month", "Bills & Utilities"),
    ],
)
def test_parse_expense_query(text, period, category):
    q = P.parse_expense_query(text, TODAY)
    assert q is not None, text
    assert (q.period, q.category) == (period, category)


@pytest.mark.parametrize(
    "text",
    [
        "on food",
        "on my way to work today",
        "on food this month I spent 200",
        "for 200 on food this month",
    ],
)
def test_parse_expense_query_category_first_rejects_non_queries(text):
    assert P.parse_expense_query(text, TODAY) is None


def test_resolve_period_ranges():
    # 22 Dec 2026 is a Tuesday → week starts Monday 21 Dec
    assert P.resolve_period("today", TODAY) == (TODAY, TODAY, "Today")
    assert P.resolve_period("yesterday", TODAY) == (date(2026, 12, 21), date(2026, 12, 21), "Yesterday")
    assert P.resolve_period("week", TODAY) == (date(2026, 12, 21), TODAY, "This week")
    assert P.resolve_period("last_week", TODAY) == (date(2026, 12, 14), date(2026, 12, 20), "Last week")
    assert P.resolve_period("month", TODAY) == (date(2026, 12, 1), TODAY, "This month")
    assert P.resolve_period("last_month", TODAY) == (date(2026, 11, 1), date(2026, 11, 30), "Last month")


# ── Date & time extraction ─────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "expected_local", "has_time", "has_day", "recurrence"),
    [
        ("tomorrow at 7 pm", "2026-12-23 19:00", True, True, "none"),
        ("in 30 minutes", "2026-12-22 10:30", True, True, "none"),
        ("in 2 hours", "2026-12-22 12:00", True, True, "none"),
        ("in half an hour", "2026-12-22 10:30", True, True, "none"),
        ("by Friday 5 pm", "2026-12-25 17:00", True, True, "none"),
        ("on 25th", "2026-12-25 09:00", False, True, "none"),
        ("on 25 Dec at 4 pm", "2026-12-25 16:00", True, True, "none"),
        ("next Monday at 10 am", "2026-12-28 10:00", True, True, "none"),
        ("day after tomorrow", "2026-12-24 09:00", False, True, "none"),
        ("next week", "2026-12-29 09:00", False, True, "none"),
        ("at 6:30 pm", "2026-12-22 18:30", True, False, "none"),
        ("every morning at 6", "2026-12-23 06:00", True, False, "daily"),
        ("daily at 8 am", "2026-12-23 08:00", True, False, "daily"),
        ("every day at 8 pm", "2026-12-22 20:00", True, False, "daily"),
        ("every Monday at 9", "2026-12-28 09:00", True, True, "weekly"),
        ("every week on Monday at 9 am", "2026-12-28 09:00", True, True, "weekly"),
        ("monthly on 5th at 10 am", "2027-01-05 10:00", True, True, "monthly"),
    ],
)
def test_extract_datetime(text, expected_local, has_time, has_day, recurrence):
    r = P.extract_datetime(text, NOW, TZ)
    assert r.dt is not None, text
    assert r.dt.astimezone(P.get_tz(TZ)).strftime("%Y-%m-%d %H:%M") == expected_local
    assert (r.has_time, r.has_day, r.recurrence) == (has_time, has_day, recurrence)
    assert r.cleaned == ""


def test_extract_datetime_strips_phrase_and_keeps_title():
    r = P.extract_datetime("Submit the report by Friday 5 pm", NOW, TZ)
    assert r.cleaned == "Submit the report"

    r = P.extract_datetime("Call the plumber tomorrow at 11 am", NOW, TZ)
    assert r.cleaned == "Call the plumber"


def test_tonight_is_today():
    r = P.extract_datetime("tonight", NOW, TZ)
    assert r.dt is not None
    assert r.has_day is True
    assert r.dt.astimezone(P.get_tz(TZ)).date() == TODAY


def test_extract_datetime_without_time_returns_none():
    r = P.extract_datetime("buy milk", NOW, TZ)
    assert r.dt is None
    assert r.has_time is False and r.has_day is False


# ── Reminders & tasks ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "title", "expected_local", "recurrence"),
    [
        ("remind me to call mom tomorrow at 7 pm", "Call mom", "2026-12-23 19:00", "none"),
        ("remind me to pay electricity bill on 25th", "Pay electricity bill", "2026-12-25 09:00", "none"),
        ("remind me to take medicine in 30 minutes", "Take medicine", "2026-12-22 10:30", "none"),
        ("remind me to submit report by Friday 5 pm", "Submit report", "2026-12-25 17:00", "none"),
        ("remind me to go to gym every morning at 6", "Go to gym", "2026-12-23 06:00", "daily"),
        ("remind me to water plants daily at 8 am", "Water plants", "2026-12-23 08:00", "daily"),
        ("remind me to call the dentist Monday at 11 am", "Call the dentist", "2026-12-28 11:00", "none"),
        ("add task pay electricity bill by Friday 6 pm", "Pay electricity bill", "2026-12-25 18:00", "none"),
        ("task: buy milk", "Buy milk", None, "none"),
        ("add todo finish assignment tomorrow", "Finish assignment", "2026-12-23 09:00", "none"),
    ],
)
def test_parse_reminder_and_task_add(text, title, expected_local, recurrence):
    r = P.parse_reminder(text, NOW, TZ) or P.parse_task_add(text, NOW, TZ)
    assert r is not None, text
    assert r.title == title
    assert r.recurrence == recurrence
    if expected_local is None:
        assert r.dt is None
    else:
        assert r.dt is not None
        assert r.dt.astimezone(P.get_tz(TZ)).strftime("%Y-%m-%d %H:%M") == expected_local


@pytest.mark.parametrize("text", ["remind me", "remind me what is the capital of France?", "remind me to"])
def test_parse_reminder_ignores_questions_and_empty(text):
    assert P.parse_reminder(text, NOW, TZ) is None


@pytest.mark.parametrize("text", ["my tasks", "show my pending tasks", "what are my reminders", "tasks", "today's tasks?"])
def test_parse_task_list(text):
    assert P.parse_task_list(text) is True


@pytest.mark.parametrize("text", ["add task buy milk", "remind me to x", "hello"])
def test_parse_task_list_rejects_others(text):
    assert P.parse_task_list(text) is False


@pytest.mark.parametrize(
    ("text", "index"),
    [("done 1", 1), ("mark task 2 as done", 2), ("complete #3", 3), ("task 2 is done", 2), ("finished task 4", 4)],
)
def test_parse_complete_index(text, index):
    assert P.parse_complete_index(text) == index


def test_parse_complete_index_none():
    assert P.parse_complete_index("done") is None


@pytest.mark.parametrize(
    ("text", "index"),
    [("delete task 2", 2), ("remove task #1", 1), ("cancel task 3", 3)],
)
def test_parse_delete_index(text, index):
    assert P.parse_delete_index(text) == index


@pytest.mark.parametrize(
    ("text", "kind"),
    [("delete last task", "task"), ("remove last task", "task"), ("undo last expense", "expense"),
     ("delete last expense", "expense")],
)
def test_parse_delete_last(text, kind):
    assert P.parse_delete_last(text) == kind


@pytest.mark.parametrize(
    ("text", "level"),
    [("beginner", "beginner"), ("I am a beginner", "beginner"), ("level intermediate", "intermediate"),
     ("advanced please", "advanced"), ("2", "intermediate"), ("my level is beginner", "beginner"),
     ("3", "advanced"), ("1", "beginner")],
)
def test_parse_level(text, level):
    assert P.parse_level(text) == level


def test_parse_level_none_for_unrelated_text():
    assert P.parse_level("I went to the market yesterday") is None
