"""Expense service: storing, filtering, totals and WhatsApp formatting."""

from __future__ import annotations

from datetime import date

import pytest

from app.services import expenses as ex
from app.timeutil import format_money

TODAY = date(2026, 12, 22)  # Tuesday


def test_format_money_uses_indian_grouping():
    assert format_money(20000) == "₹200"
    assert format_money(150000) == "₹1,500"
    assert format_money(12345678) == "₹1,23,456.78"
    assert format_money(0) == "₹0"
    assert format_money(20000, "$") == "$200"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, "Other"),
        ("", "Other"),
        ("food", "Food"),
        ("FOOD", "Food"),
        ("dining", "Food"),
        ("restaurant", "Food"),
        ("grocery", "Groceries"),
        ("bill", "Bills & Utilities"),
        ("bills", "Bills & Utilities"),
        ("medical", "Health"),
        ("gift", "Gifts & Donations"),
        ("Bills & Utilities", "Bills & Utilities"),
        ("something unknown", "Other"),
    ],
)
def test_normalize_category(raw, expected):
    assert ex.normalize_category(raw) == expected


async def test_add_expense_normalizes_and_persists(db, user_factory):
    user = await user_factory()
    e = await ex.add_expense(
        db, user.id, amount_paise=20000, category="food", note="  Lunch at office  ", spent_on=TODAY
    )
    assert e.id is not None
    assert e.category == "Food"
    assert e.note == "Lunch at office"
    assert e.amount_paise == 20000
    assert e.spent_on == TODAY
    fetched = await ex.get_expense(db, user.id, e.id)
    assert fetched is not None and fetched.amount_paise == 20000


async def test_list_sum_and_delete(db, user_factory):
    user = await user_factory()
    other = await user_factory(wa_id="918888888888", name="Other")
    a = await ex.add_expense(db, user.id, amount_paise=20000, category="Food", note="Lunch", spent_on=TODAY)
    b = await ex.add_expense(db, user.id, amount_paise=5000, category="Transport", note="Auto", spent_on=TODAY)
    c = await ex.add_expense(db, user.id, amount_paise=15000, category="Food", note="Dinner", spent_on=date(2026, 12, 20))
    await ex.add_expense(db, other.id, amount_paise=99900, category="Food", note="Not yours", spent_on=TODAY)

    all_rows = await ex.list_expenses(db, user.id)
    assert [e.id for e in all_rows] == [b.id, a.id, c.id]  # date desc, id desc

    today_rows = await ex.list_expenses(db, user.id, start=TODAY, end=TODAY)
    assert {e.id for e in today_rows} == {a.id, b.id}

    food_rows = await ex.list_expenses(db, user.id, category="food")
    assert {e.id for e in food_rows} == {a.id, c.id}

    total, count = await ex.sum_expenses(db, user.id, start=TODAY, end=TODAY)
    assert (total, count) == (25000, 2)
    total, count = await ex.sum_expenses(db, user.id, category="Food")
    assert (total, count) == (35000, 2)
    assert await ex.sum_expenses(db, user.id, start=date(2026, 1, 1), end=date(2026, 1, 31)) == (0, 0)

    # deleting someone else's expense is a no-op
    assert await ex.delete_expense(db, user.id, 99999) is None
    deleted = await ex.delete_expense(db, user.id, a.id)
    assert deleted is not None
    assert await ex.get_expense(db, user.id, a.id) is None

    # delete last = most recently added (highest id) for this user
    last = await ex.delete_last_expense(db, user.id)
    assert last is not None and last.id == c.id
    remaining = await ex.list_expenses(db, user.id)
    assert [e.id for e in remaining] == [b.id]


async def test_category_totals_shares_and_order(db, user_factory):
    user = await user_factory()
    await ex.add_expense(db, user.id, amount_paise=20000, category="Food", spent_on=TODAY)
    await ex.add_expense(db, user.id, amount_paise=10000, category="Food", spent_on=TODAY)
    await ex.add_expense(db, user.id, amount_paise=10000, category="Transport", spent_on=TODAY)

    cats = await ex.category_totals(db, user.id, start=TODAY, end=TODAY)
    assert [(c.category, c.total_paise, c.count) for c in cats] == [
        ("Food", 30000, 2),
        ("Transport", 10000, 1),
    ]
    assert pytest.approx(cats[0].share) == 0.75
    assert pytest.approx(cats[1].share) == 0.25


async def test_period_summary_and_daily_totals(db, user_factory):
    user = await user_factory()
    await ex.add_expense(db, user.id, amount_paise=20000, category="Food", note="Lunch", spent_on=TODAY)
    await ex.add_expense(db, user.id, amount_paise=10000, category="Transport", note="Auto", spent_on=date(2026, 12, 21))
    await ex.add_expense(db, user.id, amount_paise=50000, category="Rent", note="Rent", spent_on=date(2026, 12, 1))
    await ex.add_expense(db, user.id, amount_paise=30000, category="Groceries", note="Vegetables", spent_on=date(2026, 11, 30))

    summ = await ex.period_summary(db, user.id, start=date(2026, 12, 1), end=TODAY, title="This month")
    assert (summ.total_paise, summ.count) == (80000, 3)
    assert [c.category for c in summ.categories] == ["Rent", "Food", "Transport"]
    assert [e.note for e in summ.expenses] == ["Lunch", "Auto", "Rent"]

    food = await ex.period_summary(db, user.id, start=date(2026, 12, 1), end=TODAY, title="This month", category="food")
    assert (food.total_paise, food.count) == (20000, 1)
    assert len(food.categories) == 1 and food.categories[0].category == "Food"

    daily = await ex.daily_totals(db, user.id, start=date(2026, 12, 1), end=TODAY)
    assert daily == {date(2026, 12, 1): 50000, date(2026, 12, 21): 10000, TODAY: 20000}


async def test_overview_totals(db, user_factory):
    user = await user_factory()
    await ex.add_expense(db, user.id, amount_paise=20000, category="Food", spent_on=TODAY)
    await ex.add_expense(db, user.id, amount_paise=10000, category="Transport", spent_on=date(2026, 12, 21))
    await ex.add_expense(db, user.id, amount_paise=50000, category="Rent", spent_on=date(2026, 12, 1))
    await ex.add_expense(db, user.id, amount_paise=5000, category="Food", spent_on=date(2026, 12, 20))
    await ex.add_expense(db, user.id, amount_paise=30000, category="Groceries", spent_on=date(2026, 11, 30))

    ov = await ex.overview_totals(db, user.id, TODAY)
    assert ov["today"] == 20000
    assert ov["yesterday"] == 10000
    assert ov["week"] == 30000  # Monday 21st + Tuesday 22nd (the 20th was Sunday)
    assert ov["month"] == 85000  # December: 20000 + 10000 + 50000 + 5000
    assert ov["all_time"] == 115000
    assert ov["all_count"] == 5

    empty = await user_factory(wa_id="917777777777", name="Newbie")
    assert await ex.overview_totals(db, empty.id, TODAY) == {
        "today": 0, "yesterday": 0, "week": 0, "month": 0, "all_time": 0, "all_count": 0,
    }


async def test_format_saved_expense_text(db, user_factory):
    user = await user_factory()
    await ex.add_expense(db, user.id, amount_paise=5000, category="Transport", note="Auto", spent_on=date(2026, 12, 21))
    e = await ex.add_expense(db, user.id, amount_paise=20000, category="Food", note="Lunch", spent_on=TODAY)

    text = await ex.format_saved_expense(db, user.id, e, today=TODAY, tz_name="Asia/Kolkata")
    assert "Expense saved" in text
    assert "₹200" in text
    assert "Food" in text and "Lunch" in text
    assert "Today" in text
    assert "Today so far: *₹200*" in text
    assert "(300% more than yesterday)" in text
    assert "This month: *₹250*" in text

    old = await ex.add_expense(db, user.id, amount_paise=15000, category="Groceries", note="Vegetables", spent_on=date(2026, 12, 20))
    text = await ex.format_saved_expense(db, user.id, old, today=TODAY, tz_name="Asia/Kolkata")
    assert "That day: *₹150*" in text
    assert "This month: *₹400*" in text

    # note identical to the category isn't repeated
    rent = await ex.add_expense(db, user.id, amount_paise=100000, category="Rent", note="rent", spent_on=TODAY)
    text = await ex.format_saved_expense(db, user.id, rent, today=TODAY, tz_name="Asia/Kolkata")
    assert "Rent — " not in text


async def test_format_period_summary_text(db, user_factory):
    user = await user_factory()
    empty = await ex.period_summary(db, user.id, start=TODAY, end=TODAY, title="Today")
    text = ex.format_period_summary(empty)
    assert "*Today*" in text
    assert "No expenses recorded yet" in text

    await ex.add_expense(db, user.id, amount_paise=20000, category="Food", note="Lunch", spent_on=TODAY)
    await ex.add_expense(db, user.id, amount_paise=5000, category="Transport", note="Auto", spent_on=TODAY)
    summ = await ex.period_summary(db, user.id, start=TODAY, end=TODAY, title="Today")
    text = ex.format_period_summary(summ)
    assert "*Today*" in text
    assert "Total: *₹250* across 2 expenses" in text
    assert "• Food — *₹200* (80%)" in text
    assert "• Transport — *₹50* (20%)" in text
    assert "Lunch" in text

    food = await ex.period_summary(db, user.id, start=TODAY, end=TODAY, title="Today", category="Food")
    text = ex.format_period_summary(food, category="Food")
    assert "*Today* · Food" in text
    assert "Total: *₹200* across 1 expense" in text
    assert "By category" not in text
