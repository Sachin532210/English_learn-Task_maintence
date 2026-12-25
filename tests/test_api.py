"""Dashboard JSON API: state, profile, overview, expenses, tasks, progress, chat, audio.

Every test talks to the real FastAPI app (``client`` fixture, demo mode) over
the test schema. The dashboard user is created lazily on the first request from
``settings.dashboard_wa_id``; ``_clean_db`` empties the tables before each test.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.models import EXPENSE_CATEGORIES, LEVEL_LABELS, LEVELS, Plan, PlanItem, User
from app.services import english as en
from app.services import summary as sm
from app.services import tasks as task_svc
from app.timeutil import format_due, format_long_date, format_weekday_short, local_now, local_today, utcnow
from helpers import right_answer

TZ = "Asia/Kolkata"
IST = ZoneInfo(TZ)
DASH_WA = "919999999999"
TOKEN = "secret-test-123"

# 18 words, grammatically clean, and not mistakable for an expense / task command.
SAFE_SPEAK = "Every morning I wake up early and go for a long walk in the park near my house."


def _at(day, hour: int, minute: int = 0) -> datetime:
    """A wall-clock time on ``day`` in Asia/Kolkata."""
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=IST)


async def _pending_answer(db, plan_id: int) -> str | None:
    """The right answer for the next pending item of a plan, read in a fresh snapshot."""
    await db.rollback()
    res = await db.execute(
        select(PlanItem)
        .where(PlanItem.plan_id == plan_id, PlanItem.status == "pending")
        .order_by(PlanItem.position.asc())
    )
    item = res.scalars().first()
    if item is None:
        return None
    return SAFE_SPEAK if item.kind == "speak" else right_answer(item)


async def _finish_lesson_via_chat(client, db) -> tuple[int, dict | None]:
    """Say "start lesson" and answer every question through the chat endpoint."""
    r = await client.post("/api/chat/send", json={"text": "start lesson"})
    assert r.status_code == 200
    await db.rollback()
    plan = (await db.execute(select(Plan).where(Plan.kind == "daily").order_by(Plan.id.desc()))).scalars().first()
    plan_id = plan.id
    last: dict | None = None
    for _ in range(12):
        answer = await _pending_answer(db, plan_id)
        if answer is None:
            break
        r = await client.post("/api/chat/send", json={"text": answer})
        assert r.status_code == 200
        last = r.json()
    return plan_id, last


# ── Health / state / profile ───────────────────────────────────────────


async def test_health_root_and_state(client):
    h = await client.get("/health")
    assert h.status_code == 200
    assert h.json() == {"status": "ok", "llm": False, "whatsapp": False, "tts": False}

    root = await client.get("/")
    assert root.status_code == 200
    assert "<html" in root.text.lower()

    st = (await client.get("/api/state")).json()
    profile = st["profile"]
    today = local_today(TZ)
    assert profile["wa_id"] == DASH_WA
    assert profile["name"] is None and profile["display_name"] == "there"
    assert profile["level"] == "intermediate" and profile["level_label"] == "Intermediate (B1–B2)"
    assert profile["native_language"] == "english" and profile["native_language_label"] == "English"
    assert profile["gems"] == 0 and profile["badges"] == []
    assert profile["voice_replies"] is False
    assert profile["lesson_time"] == "07:30" and profile["lesson_time_label"] == "7:30 am"
    assert profile["summary_time"] == "21:00" and profile["summary_time_label"] == "9:00 pm"
    assert profile["timezone"] == TZ
    assert profile["streak"] == 0 and profile["longest_streak"] == 0 and profile["lessons_completed"] == 0
    assert profile["last_lesson_date"] is None
    assert profile["onboarding_step"] == "done"
    assert isinstance(profile["id"], int)

    assert st["capabilities"] == {"llm": False, "stt": False, "tts": False, "whatsapp": False}
    assert st["currency_symbol"] == "₹"
    assert st["today"] == today.isoformat()
    assert st["long_date"] == format_long_date(today)
    assert st["greeting"] == sm.greeting_for(local_now(TZ))
    assert datetime.fromisoformat(st["now"]).tzinfo is not None
    assert st["dashboard_wa_id"] == DASH_WA
    assert st["auth_required"] is False
    assert st["expense_categories"] == list(EXPENSE_CATEGORIES)
    assert st["levels"] == [{"key": k, "label": LEVEL_LABELS[k]} for k in LEVELS]
    langs = st["native_languages"]
    assert len(langs) == 12 and langs[0] == {"key": "english", "label": "English", "native": "English"}
    assert {"key": "tamil", "label": "Tamil", "native": "தமிழ்"} in langs


async def test_profile_patch_and_validation(client):
    r = await client.patch("/api/profile", json={"name": "  Aarav  "})
    assert r.status_code == 200
    p = r.json()["profile"]
    assert p["name"] == "Aarav" and p["display_name"] == "Aarav"

    r = await client.patch(
        "/api/profile",
        json={
            "level": "beginner",
            "voice_replies": True,
            "lesson_time": "6:45 am",
            "summary_time": "21:30",
            "timezone": "Asia/Dubai",
        },
    )
    assert r.status_code == 200
    p = r.json()["profile"]
    assert p["level"] == "beginner" and p["level_label"] == "Beginner (A1–A2)"
    assert p["voice_replies"] is True
    assert p["lesson_time"] == "06:45" and p["lesson_time_label"] == "6:45 am"
    assert p["summary_time"] == "21:30" and p["summary_time_label"] == "9:30 pm"
    assert p["timezone"] == "Asia/Dubai"
    assert p["name"] == "Aarav"

    r = await client.patch("/api/profile", json={"native_language": "tamil"})
    assert r.status_code == 200
    p = r.json()["profile"]
    assert p["native_language"] == "tamil" and p["native_language_label"] == "Tamil"

    for body, detail in [
        ({"level": "expert"}, "Unknown level"),
        ({"lesson_time": "banana"}, "Could not read lesson_time"),
        ({"summary_time": "nope"}, "Could not read summary_time"),
        ({"timezone": "Mars/Olympus"}, "Unknown timezone"),
    ]:
        r = await client.patch("/api/profile", json=body)
        assert r.status_code == 422, body
        assert r.json()["detail"] == detail
    r = await client.patch("/api/profile", json={"native_language": "klingon"})
    assert r.status_code == 422 and "Unknown native language" in r.json()["detail"]

    # The rejected patches left the stored profile untouched.
    st = (await client.get("/api/state")).json()
    assert st["profile"]["level"] == "beginner"
    assert st["profile"]["lesson_time"] == "06:45"
    assert st["profile"]["summary_time"] == "21:30"
    assert st["profile"]["timezone"] == "Asia/Dubai"
    assert st["profile"]["name"] == "Aarav"
    assert st["profile"]["native_language"] == "tamil"


async def test_level_change_refreshes_a_ready_plan(client):
    ov1 = (await client.get("/api/overview")).json()
    lesson1 = ov1["lesson"]
    assert lesson1["status"] == "ready"
    assert lesson1["level"] == "intermediate"
    assert lesson1["topic"] == en.next_topic("intermediate", 0)

    r = await client.patch("/api/profile", json={"level": "advanced"})
    assert r.status_code == 200
    assert r.json()["profile"]["level"] == "advanced"

    lesson2 = (await client.get("/api/overview")).json()["lesson"]
    assert lesson2["plan_id"] == lesson1["plan_id"]
    assert lesson2["level"] == "advanced"
    assert lesson2["topic"] == en.next_topic("advanced", 0)
    assert lesson2["status"] == "ready"


# ── Overview + lesson ──────────────────────────────────────────────────


async def test_overview_and_lesson_progress(client, db):
    today = local_today(TZ)
    ov = (await client.get("/api/overview")).json()

    assert ov["date"] == today.isoformat()
    assert ov["long_date"] == format_long_date(today)
    assert ov["greeting"] == sm.greeting_for(local_now(TZ))
    assert ov["profile"]["wa_id"] == DASH_WA

    lesson = ov["lesson"]
    topic = en.next_topic("intermediate", 0)
    assert lesson["status"] == "ready" and lesson["level"] == "intermediate"
    assert lesson["topic"] == topic
    # A fresh plan is only "ready": its five questions are built when the lesson starts.
    assert lesson["score"] is None and lesson["items_total"] is None and lesson["items_done"] == 0
    assert lesson["awaiting"] is None
    assert lesson["active_kind"] is None and lesson["active_topic"] is None
    assert lesson["next_topic"] == topic
    assert lesson["streak"] == 0 and lesson["longest_streak"] == 0
    assert isinstance(lesson["plan_id"], int)
    assert lesson["report"] is None and lesson["items"] == []
    assert ov["roleplay"] == {"active": False, "completed": 0, "scenarios": 10}

    assert ov["tasks"] == {"pending": 0, "completed_today": 0, "overdue": 0, "due_today": 0, "items": []}
    money = ov["money"]
    for key in ("today", "yesterday", "week", "month", "all_time"):
        assert money[key] == 0
    assert money["today_categories"] == [] and money["month_categories"] == [] and money["recent"] == []
    series = money["series"]
    assert [p["date"] for p in series] == [(today - timedelta(days=i)).isoformat() for i in range(6, -1, -1)]
    assert all(p["total_paise"] == 0 for p in series)
    assert series[-1]["is_today"] is True and series[-1]["weekday"] == format_weekday_short(today)
    assert series[-1]["label"] == today.strftime("%d %b")

    text = ov["summary_text"]
    assert text.startswith("🌙 *Your day, wrapped* · ")
    assert text.endswith("See you tomorrow at 7:30 am. 🌱")

    # ── Start the lesson from the chat endpoint ──
    r = await client.post("/api/chat/send", json={"text": "start lesson"})
    assert r.status_code == 200
    started = r.json()
    assert started["intent"] == "start_lesson"
    assert len(started["replies"]) == 2
    assert started["replies"][0].startswith(f"📖 *Today's lesson: {topic}*")
    assert started["audio_url"] is None
    m_in, m_out1, m_out2 = started["messages"]
    assert (m_in["direction"], m_in["kind"], m_in["body"], m_in["intent"]) == ("in", "text", "start lesson", None)
    assert m_out1["direction"] == "out" and m_out1["body"] == started["replies"][0]
    assert m_out1["intent"] == "start_lesson" and m_out2["intent"] == "start_lesson"
    assert isinstance(m_out1["latency_ms"], int) and m_out1["latency_ms"] >= 0

    # ── While active, the overview exposes the awaiting question ──
    lesson = (await client.get("/api/overview")).json()["lesson"]
    assert lesson["status"] == "active"
    assert lesson["active_kind"] == "daily" and lesson["active_topic"] == topic
    aw = lesson["awaiting"]
    assert aw["kind"] == "grammar" and aw["label"] == "Grammar"
    assert aw["step"] == "rule" and aw["step_label"] == "Learn the rule"
    assert (aw["position"], aw["total"], aw["done"]) == (1, 7, 0)
    assert aw["plan_kind"] == "daily" and aw["topic"] == topic
    assert isinstance(aw["prompt"], str) and aw["prompt"]
    assert isinstance(aw["options"], list) and len(aw["options"]) == 4
    assert isinstance(aw["id"], int)
    assert len(lesson["items"]) == 7
    assert [it["kind"] for it in lesson["items"]] == [
        "grammar", "grammar", "jumble", "translate", "vocab", "sentence", "speak",
    ]
    assert [it["step_label"] for it in lesson["items"]] == [
        "Learn the rule", "Learn the rule", "Jumble & listen", "Translate it",
        "New words", "Build a sentence", "Free speaking",
    ]
    assert lesson["items"][0]["status"] == "pending" and lesson["items"][0]["is_correct"] is None

    # ── Answer every question correctly through the chat endpoint ──
    plan_id = lesson["plan_id"]
    last = None
    for _ in range(10):
        answer = await _pending_answer(db, plan_id)
        if answer is None:
            break
        r = await client.post("/api/chat/send", json={"text": answer})
        assert r.status_code == 200
        last = r.json()
    assert last is not None and last["intent"] == "lesson_complete"
    final = last["replies"][-1]
    assert "🎉 *Today's lesson is complete!*" in final
    assert f"*{topic}*" in final
    assert "Score: *99%* · 7/7 correct" in final
    assert "💎 Gems earned: *+22* · total 22" in final
    assert "Say *report* to see your speaking report." in final

    # ── Completed ──
    ov = (await client.get("/api/overview")).json()
    lesson = ov["lesson"]
    assert lesson["status"] == "completed" and lesson["score"] == 98.6
    assert lesson["items_done"] == 7 and lesson["items_total"] == 7
    assert all(it["status"] == "done" and it["is_correct"] is True for it in lesson["items"])
    assert lesson["awaiting"] is None
    assert lesson["active_kind"] is None and lesson["active_topic"] is None
    assert lesson["next_topic"] == en.next_topic("intermediate", 1)
    assert lesson["streak"] == 1 and lesson["longest_streak"] == 1
    report = lesson["report"]
    assert report["score"] == 99 and report["topic"] == topic
    assert report["items_done"] == 7 and report["items_total"] == 7
    assert report["words_spoken"] >= 16
    assert set(report["strengths"]) and set(report["focus"]) and set(report["next_steps"])
    assert ov["profile"]["streak"] == 1 and ov["profile"]["lessons_completed"] == 1
    assert ov["profile"]["last_lesson_date"] == today.isoformat()
    assert ov["profile"]["gems"] == 22
    assert set(ov["profile"]["badges"]) == {"first_lesson", "perfect_lesson"}
    assert f"✅ Lesson complete — *99%* on “{topic}”" in ov["summary_text"]

    prog = (await client.get("/api/progress")).json()
    assert prog["gems"] == 22 and prog["latest_report"]["score"] == 99
    assert len(prog["reports"]) == 1 and len(prog["badges"]) == 10


# ── Expenses ───────────────────────────────────────────────────────────


async def test_expenses_api(client):
    today = local_today(TZ)

    first = (await client.get("/api/expenses")).json()
    assert first["period"] == "month" and first["title"] == "This month"
    assert first["start"] == today.replace(day=1).isoformat() and first["end"] == today.isoformat()
    assert first["category_filter"] is None
    assert first["total_paise"] == 0 and first["count"] == 0 and first["items"] == []
    assert first["categories"] == [] and first["period_total_paise"] == 0
    assert first["all_categories"] == list(EXPENSE_CATEGORIES)
    assert first["currency_symbol"] == "₹"
    assert first["overview"] == {
        "today": 0, "yesterday": 0, "week": 0, "month": 0, "all_time": 0, "all_count": 0,
    }

    # Rupees → paise, category kept, defaults to today.
    r = await client.post("/api/expenses", json={"amount": 200, "category": "Food", "note": "lunch"})
    assert r.status_code == 201
    body = r.json()
    food = body["expense"]
    assert food["amount_paise"] == 20000 and food["amount"] == 200.0
    assert (food["category"], food["note"], food["spent_on"]) == ("Food", "lunch", today.isoformat())
    assert isinstance(food["id"], int) and food["created_at"]
    assert body["overview"]["today"] == 20000
    assert body["overview"]["month"] == 20000 and body["overview"]["all_time"] == 20000
    assert body["overview"]["all_count"] == 1

    # Paise directly, category alias normalised, explicit date.
    r = await client.post(
        "/api/expenses",
        json={"amount_paise": 5050, "category": "transport", "note": "Auto", "spent_on": today.isoformat()},
    )
    assert r.status_code == 201
    body = r.json()
    auto = body["expense"]
    assert (auto["amount_paise"], auto["amount"], auto["category"]) == (5050, 50.5, "Transport")
    assert body["overview"]["today"] == 25050 and body["overview"]["all_count"] == 2

    # Unknown category falls back to Other; fractional rupees become exact paise.
    r = await client.post("/api/expenses", json={"amount": 99.5, "category": "mystery"})
    assert r.status_code == 201
    other = r.json()["expense"]
    assert (other["amount_paise"], other["category"], other["spent_on"]) == (9950, "Other", today.isoformat())

    # Validation.
    for payload, status, detail in [
        ({}, 422, "amount is required"),
        ({"amount": 0}, 422, "Amount must be greater than zero"),
        ({"amount": -50}, 422, "Amount must be greater than zero"),
        ({"amount_paise": 0}, 422, "Amount must be greater than zero"),
        ({"amount": 10, "spent_on": "22-12-2026"}, 422, "spent_on must be YYYY-MM-DD"),
    ]:
        r = await client.post("/api/expenses", json=payload)
        assert r.status_code == status, payload
        assert r.json()["detail"] == detail
    assert (await client.post("/api/expenses", json={"amount": "abc"})).status_code == 422

    # Month view: all three expenses are today.
    month = (await client.get("/api/expenses")).json()
    assert month["total_paise"] == 35000 and month["count"] == 3
    assert month["period_total_paise"] == 35000
    assert [(c["category"], c["total_paise"], c["count"], c["share"]) for c in month["categories"]] == [
        ("Food", 20000, 1, 57.1),
        ("Other", 9950, 1, 28.4),
        ("Transport", 5050, 1, 14.4),
    ]
    assert [e["id"] for e in month["items"]] == [other["id"], auto["id"], food["id"]]
    assert month["series"][-1]["date"] == today.isoformat() and month["series"][-1]["total_paise"] == 35000
    assert all(p["total_paise"] == 0 for p in month["series"][:-1])
    assert month["overview"]["today"] == 35000 and month["overview"]["week"] == 35000
    assert month["overview"]["month"] == 35000 and month["overview"]["all_count"] == 3
    assert month["overview"]["yesterday"] == 0

    # Other period presets.
    daily = (await client.get("/api/expenses?period=today")).json()
    assert daily["title"] == "Today" and daily["total_paise"] == 35000 and daily["count"] == 3
    week = (await client.get("/api/expenses?period=week")).json()
    assert week["title"] == "This week" and week["total_paise"] == 35000 and week["count"] == 3
    assert week["start"] == (today - timedelta(days=today.weekday())).isoformat()
    alltime = (await client.get("/api/expenses?period=all")).json()
    assert alltime["title"] == "All time" and alltime["count"] == 3
    assert alltime["start"] == today.isoformat() and alltime["end"] == today.isoformat()
    yday = (await client.get("/api/expenses?period=yesterday")).json()
    assert yday["title"] == "Yesterday" and yday["total_paise"] == 0 and yday["count"] == 0 and yday["items"] == []
    last_month = (await client.get("/api/expenses?period=last_month")).json()
    assert last_month["title"] == "Last month" and last_month["total_paise"] == 0
    # Unrecognised period keywords fall back to the current month.
    fallback = (await client.get("/api/expenses?period=decade")).json()
    assert fallback["period"] == "decade" and fallback["title"] == "This month"
    assert fallback["start"] == today.replace(day=1).isoformat()
    assert fallback["total_paise"] == 35000 and fallback["count"] == 3

    # Category filter: only the matching expenses, but category totals cover the whole period.
    food_only = (await client.get("/api/expenses?period=today&category=Food")).json()
    assert food_only["category_filter"] == "Food"
    assert food_only["total_paise"] == 20000 and food_only["count"] == 1
    assert food_only["period_total_paise"] == 35000
    assert [e["note"] for e in food_only["items"]] == ["lunch"]
    assert [(c["category"], c["total_paise"], c["count"]) for c in food_only["categories"]] == [
        ("Food", 20000, 1),
        ("Other", 9950, 1),
        ("Transport", 5050, 1),
    ]
    # An unknown category name is normalised to Other.
    misc = (await client.get("/api/expenses?period=today&category=xyz")).json()
    assert misc["category_filter"] == "Other" and misc["total_paise"] == 9950 and misc["count"] == 1

    # Delete one expense.
    r = await client.delete(f"/api/expenses/{food['id']}")
    assert r.status_code == 200 and r.json() == {"deleted": food["id"]}
    after = (await client.get("/api/expenses?period=today")).json()
    assert after["total_paise"] == 15000 and after["count"] == 2
    assert "Food" not in [c["category"] for c in after["categories"]] and food["id"] not in [e["id"] for e in after["items"]]
    assert after["overview"]["all_count"] == 2
    for missing in (food["id"], 999999):
        r = await client.delete(f"/api/expenses/{missing}")
        assert r.status_code == 404 and r.json()["detail"] == "Expense not found"


# ── Tasks ──────────────────────────────────────────────────────────────


async def test_tasks_api(client):
    today = local_today(TZ)
    tomorrow = today + timedelta(days=1)

    empty = (await client.get("/api/tasks")).json()
    assert empty == {
        "pending": [], "completed": [],
        "counts": {"pending": 0, "completed": 0, "completed_today": 0, "overdue": 0},
        "recurrences": ["none", "daily", "weekly", "monthly"],
        "today": today.isoformat(),
    }

    # Create: plain one-off reminder (title trimmed, due defaults to the reminder time).
    call_ist = _at(tomorrow, 19)
    call_utc = call_ist.astimezone(timezone.utc)
    r = await client.post("/api/tasks", json={"title": "  Call mom  ", "remind_at": call_ist.isoformat()})
    assert r.status_code == 201
    call = r.json()["task"]
    assert call["title"] == "Call mom" and call["status"] == "pending" and call["recurrence"] == "none"
    assert call["due_label"] == "Tomorrow, 7:00 pm"
    assert datetime.fromisoformat(call["due_at"]) == call_utc
    assert datetime.fromisoformat(call["remind_at"]) == call_utc
    assert call["overdue"] is False and call["reminder_sent"] is False and call["completed_at"] is None
    assert call["index"] is None

    # Create: recurring reminder.
    gym_ist = _at(tomorrow, 8)
    gym_utc = gym_ist.astimezone(timezone.utc)
    r = await client.post(
        "/api/tasks", json={"title": "Morning workout", "remind_at": gym_ist.isoformat(), "recurrence": "daily"}
    )
    assert r.status_code == 201
    gym = r.json()["task"]
    assert gym["recurrence"] == "daily" and gym["due_label"] == "Tomorrow, 8:00 am"

    # Create: a reminder already in the past shows up as overdue.
    past = utcnow() - timedelta(hours=2)
    r = await client.post("/api/tasks", json={"title": "Pay bill", "remind_at": past.isoformat()})
    assert r.status_code == 201
    bill = r.json()["task"]
    assert bill["overdue"] is True
    assert bill["due_label"] == format_due(past, TZ)

    for payload, detail in [({"title": "   "}, "Title is required"), ({"title": "x" * 241}, None)]:
        r = await client.post("/api/tasks", json=payload)
        assert r.status_code == 422
        if detail:
            assert r.json()["detail"] == detail
    assert (await client.post("/api/tasks", json={})).status_code == 422

    # Listing: dated tasks first (soonest first), then undated; 1-based indexes.
    data = (await client.get("/api/tasks")).json()
    assert [t["title"] for t in data["pending"]] == ["Pay bill", "Morning workout", "Call mom"]
    assert [t["index"] for t in data["pending"]] == [1, 2, 3]
    assert [t["overdue"] for t in data["pending"]] == [True, False, False]
    assert data["counts"] == {"pending": 3, "completed": 0, "completed_today": 0, "overdue": 1}
    assert data["completed"] == []
    assert data["recurrences"] == ["none", "daily", "weekly", "monthly"]

    # The Today overview mirrors the task list.
    tasks_ov = (await client.get("/api/overview")).json()["tasks"]
    assert tasks_ov["pending"] == 3 and tasks_ov["overdue"] == 1
    assert tasks_ov["due_today"] == 0 and tasks_ov["completed_today"] == 0
    assert [t["index"] for t in tasks_ov["items"]] == [1, 2, 3]
    assert tasks_ov["items"][0]["title"] == "Pay bill" and tasks_ov["items"][0]["overdue"] is True

    # PATCH: rename.
    r = await client.patch(f"/api/tasks/{call['id']}", json={"title": "Call mother"})
    assert r.status_code == 200
    d = r.json()
    assert d["task"]["title"] == "Call mother" and d["task"]["index"] == 3
    assert d["next"] is None and d["completed_today"] == 0

    # PATCH: clear_due removes both dates and resets the reminder flag.
    r = await client.patch(f"/api/tasks/{call['id']}", json={"clear_due": True})
    assert r.status_code == 200
    t = r.json()["task"]
    assert t["due_at"] is None and t["remind_at"] is None and t["due_label"] == "No date"
    assert t["reminder_sent"] is False
    data = (await client.get("/api/tasks")).json()
    assert [x["title"] for x in data["pending"]] == ["Pay bill", "Morning workout", "Call mother"]
    assert [x["index"] for x in data["pending"]] == [1, 2, 3]

    # PATCH: validation and not-found.
    r = await client.patch(f"/api/tasks/{call['id']}", json={"recurrence": "yearly"})
    assert r.status_code == 422 and r.json()["detail"] == "Unknown recurrence"
    r = await client.patch(f"/api/tasks/{call['id']}", json={"title": "   "})
    assert r.status_code == 422 and r.json()["detail"] == "Title cannot be empty"
    r = await client.patch("/api/tasks/999999", json={"title": "x"})
    assert r.status_code == 404 and r.json()["detail"] == "Task not found"

    # PATCH done on a recurring task with no date: completes it, nothing to repeat.
    r = await client.patch(f"/api/tasks/{call['id']}", json={"recurrence": "weekly", "done": True})
    assert r.status_code == 200
    d = r.json()
    assert d["task"]["status"] == "done" and d["task"]["recurrence"] == "weekly"
    assert d["task"]["completed_at"] is not None and d["next"] is None
    assert d["completed_today"] == 1 and d["task"]["index"] is None

    # PATCH done on the dated daily task: a fresh occurrence is scheduled for the next day.
    r = await client.patch(f"/api/tasks/{gym['id']}", json={"done": True})
    assert r.status_code == 200
    d = r.json()
    assert d["task"]["status"] == "done" and d["task"]["completed_at"] is not None
    assert d["completed_today"] == 2
    nxt = d["next"]
    assert nxt is not None and nxt["id"] != gym["id"]
    assert (nxt["title"], nxt["status"], nxt["recurrence"]) == ("Morning workout", "pending", "daily")
    assert datetime.fromisoformat(nxt["remind_at"]) == gym_utc + timedelta(days=1)
    assert datetime.fromisoformat(nxt["due_at"]) == gym_utc + timedelta(days=1)
    assert nxt["due_label"] == format_due(gym_utc + timedelta(days=1), TZ, utcnow())

    # Completing an already-done task through the dedicated endpoint is a no-op.
    r = await client.post(f"/api/tasks/{gym['id']}/complete")
    assert r.status_code == 200
    d = r.json()
    assert d["task"]["status"] == "done" and d["next"] is None and d["completed_today"] == 2

    # Completing a plain task through POST .../complete.
    r = await client.post(f"/api/tasks/{bill['id']}/complete")
    assert r.status_code == 200
    d = r.json()
    assert d["task"]["status"] == "done" and d["next"] is None and d["completed_today"] == 3
    r = await client.post(f"/api/tasks/{bill['id']}/complete")
    assert r.status_code == 200 and r.json()["completed_today"] == 3
    r = await client.post("/api/tasks/999999/complete")
    assert r.status_code == 404 and r.json()["detail"] == "Task not found"

    data = (await client.get("/api/tasks")).json()
    assert [t["title"] for t in data["pending"]] == ["Morning workout"]
    assert data["pending"][0]["id"] == nxt["id"] and data["pending"][0]["index"] == 1
    assert sorted(t["title"] for t in data["completed"]) == ["Call mother", "Morning workout", "Pay bill"]
    assert data["counts"] == {"pending": 1, "completed": 3, "completed_today": 3, "overdue": 0}

    # Undo a completion by patching done=false: back to pending.
    r = await client.patch(f"/api/tasks/{call['id']}", json={"done": False})
    assert r.status_code == 200
    d = r.json()
    assert d["task"]["status"] == "pending" and d["task"]["completed_at"] is None
    assert d["task"]["index"] == 2 and d["completed_today"] == 2

    # Delete.
    r = await client.delete(f"/api/tasks/{nxt['id']}")
    assert r.status_code == 200 and r.json() == {"deleted": nxt["id"]}
    data = (await client.get("/api/tasks")).json()
    assert [t["title"] for t in data["pending"]] == ["Call mother"]
    for missing in (nxt["id"], 999999):
        r = await client.delete(f"/api/tasks/{missing}")
        assert r.status_code == 404 and r.json()["detail"] == "Task not found"

    # The overview counts agree with the list.
    ov = (await client.get("/api/overview")).json()
    assert ov["tasks"]["pending"] == 1 and ov["tasks"]["completed_today"] == 2
    assert ov["tasks"]["overdue"] == 0 and ov["tasks"]["due_today"] == 0


# ── Progress, mistakes notebook ────────────────────────────────────────


async def test_progress_api(client, db, brain):
    today = local_today(TZ)

    # ── Fresh user: everything zeroed, calendar all upcoming ──
    prog = (await client.get("/api/progress")).json()
    assert prog["level"] == "intermediate" and prog["level_label"] == "Intermediate (B1–B2)"
    assert prog["streak"] == 0 and prog["longest_streak"] == 0 and prog["lessons_completed"] == 0
    assert prog["last_lesson_date"] is None
    assert prog["total_lessons_in_bank"] == en.lesson_count("intermediate")
    assert prog["next_topic"] == en.next_topic("intermediate", 0)
    assert prog["today_status"] is None and prog["today_plan_id"] is None
    assert prog["today"] == today.isoformat()

    s = prog["summary"]
    assert s["total"] == 0 and s["correct"] == 0 and s["accuracy"] == 0.0
    assert [k["kind"] for k in s["skills"]] == [
        "grammar", "jumble", "translate", "vocab", "fix", "sentence", "speak",
    ]
    assert all(k["total"] == 0 and k["correct"] == 0 and k["accuracy"] == 0.0 and k["label"] for k in s["skills"])
    assert prog["gems"] == 0 and prog["native_language"] == "english"
    assert len(prog["badges"]) == 10 and all(b["earned"] is False for b in prog["badges"])
    assert prog["latest_report"] is None and prog["reports"] == []
    assert prog["trend"] == []

    cal = prog["calendar"]
    assert len(cal) == 28
    assert [c["date"] for c in cal] == [(today - timedelta(days=i)).isoformat() for i in range(27, -1, -1)]
    assert cal[-1]["date"] == today.isoformat() and cal[-1]["weekday"] == today.weekday()
    assert cal[-1]["score"] is None
    # Joined today: earlier days are neutral ("upcoming"), not "missed".
    assert {c["status"] for c in cal} == {"upcoming"}

    assert prog["mistakes"] == {"open": 0, "resolved": 0, "items": []}
    assert prog["vocab"] == {"total": 0, "due": 0, "items": []}

    # ── Complete today's lesson through the chat endpoint ──
    plan_id, last = await _finish_lesson_via_chat(client, db)
    assert last is not None and last["intent"] == "lesson_complete"

    # ── Record a grammar slip through the tutor (chat) ──
    await db.rollback()
    user = (await db.execute(select(User).where(User.wa_id == DASH_WA))).scalar_one()
    res = await brain.handle_text(db, user, "She don't like tea.")
    await db.commit()
    assert res.intent == "tutor"

    prog = (await client.get("/api/progress")).json()
    assert prog["streak"] == 1 and prog["longest_streak"] == 1 and prog["lessons_completed"] == 1
    assert prog["last_lesson_date"] == today.isoformat()
    assert prog["today_status"] == "completed" and prog["today_plan_id"] == plan_id
    assert prog["next_topic"] == en.next_topic("intermediate", 1)

    topic = en.next_topic("intermediate", 0)
    assert prog["trend"] == [
        {"date": today.isoformat(), "label": today.strftime("%d %b"), "score": 98.6, "topic": topic}
    ]

    s = prog["summary"]
    assert s["total"] == 7 and s["correct"] == 7 and s["accuracy"] == 100.0
    assert {k["kind"]: (k["correct"], k["total"], k["accuracy"]) for k in s["skills"]} == {
        "grammar": (2, 2, 100.0),
        "jumble": (1, 1, 100.0),
        "translate": (1, 1, 100.0),
        "vocab": (1, 1, 100.0),
        "fix": (0, 0, 0.0),
        "sentence": (1, 1, 100.0),
        "speak": (1, 1, 100.0),
    }

    cal = prog["calendar"]
    assert cal[-1]["status"] == "completed" and cal[-1]["score"] == 98.6
    # Only "today" falls on/after the user's join date, so the earlier days stay neutral.
    assert {c["status"] for c in cal[:-1]} == {"upcoming"}

    vocab = prog["vocab"]
    assert vocab["total"] == len(vocab["items"]) >= 1
    assert all(v["due"] is False for v in vocab["items"])  # new words are due tomorrow
    assert vocab["due"] == 0
    first_word = vocab["items"][0]
    assert set(first_word) == {
        "id", "word", "meaning", "example", "due_on", "due", "interval_days", "reps", "lapses", "ease",
        "last_reviewed_on",
    }
    assert first_word["due_on"] == (today + timedelta(days=1)).isoformat()
    assert first_word["word"] and first_word["meaning"]

    mistakes = prog["mistakes"]
    assert mistakes["open"] == 1 and mistakes["resolved"] == 0 and len(mistakes["items"]) == 1
    m = mistakes["items"][0]
    assert (m["original"], m["corrected"], m["status"], m["source"], m["category"]) == (
        "She don't", "She doesn't", "open", "chat", "grammar",
    )
    assert m["times_seen"] == 1 and isinstance(m["explanation"], str) and m["explanation"]
    assert m["last_seen_at"] and isinstance(m["id"], int)

    # ── Resolve / reopen from the dashboard ──
    mid = m["id"]
    r = await client.post(f"/api/mistakes/{mid}/resolve")
    assert r.status_code == 200 and r.json() == {"id": mid, "status": "resolved"}
    prog = (await client.get("/api/progress")).json()
    assert prog["mistakes"]["open"] == 0 and prog["mistakes"]["resolved"] == 1
    assert prog["mistakes"]["items"][0]["status"] == "resolved"

    r = await client.post(f"/api/mistakes/{mid}/reopen")
    assert r.status_code == 200 and r.json() == {"id": mid, "status": "open"}
    prog = (await client.get("/api/progress")).json()
    assert prog["mistakes"]["open"] == 1 and prog["mistakes"]["resolved"] == 0
    assert prog["mistakes"]["items"][0]["status"] == "open"

    for action in ("resolve", "reopen"):
        r = await client.post(f"/api/mistakes/999999/{action}")
        assert r.status_code == 404 and r.json()["detail"] == "Mistake not found"


# ── Chat ───────────────────────────────────────────────────────────────


async def test_chat_send_history_and_clear(client):
    r = await client.post("/api/chat/send", json={"text": "I spent ₹200 on food today"})
    assert r.status_code == 200
    spent = r.json()
    assert spent["intent"] == "log_expense" and len(spent["replies"]) == 1
    assert spent["replies"][0].startswith("✅ *Expense saved*\n*₹200* · Food")
    assert spent["audio_url"] is None
    first_in, first_out = spent["messages"]
    assert (first_in["direction"], first_in["kind"], first_in["body"], first_in["intent"]) == (
        "in", "text", "I spent ₹200 on food today", None,
    )
    assert first_in["media_url"] is None
    assert first_out["direction"] == "out" and first_out["kind"] == "text"
    assert first_out["body"] == spent["replies"][0] and first_out["intent"] == "log_expense"
    assert isinstance(first_out["latency_ms"], int)
    assert spent["profile"]["wa_id"] == DASH_WA and spent["profile"]["streak"] == 0

    r = await client.post("/api/chat/send", json={"text": "hello"})
    assert r.status_code == 200
    hello = r.json()
    assert hello["intent"] == "greeting" and len(hello["replies"]) == 1
    assert "Here's what I can do:" in hello["replies"][0]

    r = await client.post("/api/chat/send", json={"text": "remind me to call mom tomorrow at 7 pm"})
    assert r.status_code == 200
    todo = r.json()
    assert todo["intent"] == "create_task"
    assert todo["replies"][0].startswith("✅ *Task saved*\n*Call mom*\n⏰ Tomorrow, 7:00 pm")

    # Voice flag just asks for a spoken reply; TTS is off in tests so there is no audio.
    r = await client.post("/api/chat/send", json={"text": "settings", "voice": True})
    assert r.status_code == 200
    voice = r.json()
    assert voice["intent"] == "settings"
    assert voice["replies"][0].startswith("⚙️ *Your settings*")
    assert voice["audio_url"] is None
    assert len(voice["messages"]) == 2  # no voice-note message when TTS is unavailable

    # Validation.
    r = await client.post("/api/chat/send", json={"text": "   "})
    assert r.status_code == 422 and r.json()["detail"] == "Message is empty"
    assert (await client.post("/api/chat/send", json={"text": ""})).status_code == 422
    assert (await client.post("/api/chat/send", json={})).status_code == 422

    # History is chronological.
    history = (await client.get("/api/chat")).json()["messages"]
    assert len(history) == 8
    assert [m["id"] for m in history] == sorted(m["id"] for m in history)
    assert [m["direction"] for m in history] == ["in", "out"] * 4
    assert history[0]["body"] == "I spent ₹200 on food today"
    assert history[-1]["intent"] == "settings" and history[-2]["body"] == "settings"

    # limit keeps the most recent messages, still oldest → newest.
    limited = (await client.get("/api/chat?limit=2")).json()["messages"]
    assert [m["id"] for m in limited] == [history[-2]["id"], history[-1]["id"]]
    one = (await client.get("/api/chat?limit=1")).json()["messages"]
    assert [m["id"] for m in one] == [history[-1]["id"]]
    assert len((await client.get("/api/chat?limit=400")).json()["messages"]) == 8
    for bad in ("0", "401", "abc"):
        assert (await client.get(f"/api/chat?limit={bad}")).status_code == 422

    # Clear.
    r = await client.delete("/api/chat")
    assert r.status_code == 200 and r.json() == {"deleted": 8}
    assert (await client.get("/api/chat")).json() == {"messages": []}
    r = await client.delete("/api/chat")
    assert r.status_code == 200 and r.json() == {"deleted": 0}


# ── Voice notes + audio serving ────────────────────────────────────────


async def test_chat_voice_demo_and_audio_serving(client, settings):
    expected_reply = (
        "🎙️ I received your voice note, but voice transcription isn't switched on yet "
        "(add an `LLM_API_KEY`). Try the mic button with your browser's speech recognition, or type your message."
    )

    # ── WebM voice note in demo mode: stored, answered with the "no STT" notice ──
    r = await client.post(
        "/api/chat/voice", files={"file": ("note.webm", b"fake-webm-bytes", "audio/webm")}
    )
    assert r.status_code == 200
    data = r.json()
    assert data["transcript"] is None
    assert data["intent"] == "voice_error"
    assert data["replies"] == [expected_reply]
    assert data["audio_url"] is None
    assert data["profile"]["wa_id"] == DASH_WA
    m_in, m_out = data["messages"]
    assert (m_in["direction"], m_in["kind"], m_in["body"], m_in["mime"], m_in["intent"]) == (
        "in", "voice", "", "audio/webm", None,
    )
    assert m_in["media_url"].startswith("/api/audio/in/") and m_in["media_url"].endswith(".webm")
    assert m_out["direction"] == "out" and m_out["body"] == expected_reply and m_out["intent"] == "voice_error"

    fname = m_in["media_url"].rsplit("/", 1)[-1]
    saved = settings.audio_dir / "in" / fname
    assert saved.is_file() and saved.read_bytes() == b"fake-webm-bytes"

    # The saved note is served back with an <audio>-friendly MIME type (not video/webm).
    audio = await client.get(m_in["media_url"])
    assert audio.status_code == 200
    assert audio.headers["content-type"].startswith("audio/webm")
    assert audio.content == b"fake-webm-bytes"

    # ── OGG/Opus voice note: MIME parameters are stripped, ".ogg" is kept ──
    r = await client.post(
        "/api/chat/voice", files={"file": ("voice.ogg", b"OggS-fake-opus", "audio/ogg; codecs=opus")}
    )
    assert r.status_code == 200
    ogg = r.json()
    assert ogg["intent"] == "voice_error" and ogg["transcript"] is None
    assert ogg["messages"][0]["mime"] == "audio/ogg"
    ogg_url = ogg["messages"][0]["media_url"]
    assert ogg_url.startswith("/api/audio/in/") and ogg_url.endswith(".ogg")
    audio = await client.get(ogg_url)
    assert audio.status_code == 200
    assert audio.headers["content-type"].startswith("audio/ogg")
    assert audio.content == b"OggS-fake-opus"

    # Voice notes are part of the chat history.
    history = (await client.get("/api/chat")).json()["messages"]
    assert [m["kind"] for m in history] == ["voice", "text", "voice", "text"]
    assert history[0]["media_url"] == m_in["media_url"]

    # Empty uploads are rejected.
    r = await client.post("/api/chat/voice", files={"file": ("empty.webm", b"", "audio/webm")})
    assert r.status_code == 422 and r.json()["detail"] == "Empty audio upload"
    assert (await client.post("/api/chat/voice")).status_code == 422

    # ── Outbound audio (e.g. a TTS mp3) ──
    (settings.audio_dir / "out" / "unit-test-reply.mp3").write_bytes(b"ID3fake-mp3")
    audio = await client.get("/api/audio/out/unit-test-reply.mp3")
    assert audio.status_code == 200
    assert audio.headers["content-type"].startswith("audio/mpeg")
    assert audio.content == b"ID3fake-mp3"

    # ── Missing / unsafe paths ──
    for url in [
        "/api/audio/out/missing-file.mp3",
        "/api/audio/sideways/unit-test-reply.mp3",
        "/api/audio/out/note.txt",
        "/api/audio/out/bad%20name.mp3",
        "/api/audio/in/..%2F..%2Fsecret.txt",
        "/api/audio/in/%2E%2E%2Fout%2Funit-test-reply.mp3",
    ]:
        r = await client.get(url)
        assert r.status_code == 404, url
    (settings.audio_dir / "out" / "unit-test-reply.mp3").unlink(missing_ok=True)


# ── Optional dashboard token ───────────────────────────────────────────


async def test_dashboard_token_protection(settings):
    import httpx

    from app.main import create_app

    protected_settings = settings.model_copy(update={"dashboard_token": TOKEN})
    application = create_app(protected_settings)
    async with application.router.lifespan_context(application):
        transport = httpx.ASGITransport(app=application)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
            # Health stays open; the whole /api surface requires the token.
            assert (await c.get("/health")).status_code == 200
            for path in ("/api/state", "/api/overview", "/api/tasks", "/api/expenses", "/api/progress", "/api/chat"):
                r = await c.get(path)
                assert r.status_code == 401, path
                assert r.json()["detail"] == "Invalid or missing dashboard token"
            r = await c.get("/api/state", headers={"X-Dashboard-Token": "wrong-token"})
            assert r.status_code == 401
            r = await c.get("/api/state?token=wrong-token")
            assert r.status_code == 401
            assert (await c.post("/api/chat/send", json={"text": "hi"})).status_code == 401
            assert (await c.delete("/api/chat")).status_code == 401

            # Header or query token both unlock it.
            r = await c.get("/api/state", headers={"X-Dashboard-Token": TOKEN})
            assert r.status_code == 200
            assert r.json()["auth_required"] is True
            assert r.json()["profile"]["wa_id"] == DASH_WA
            r = await c.get(f"/api/state?token={TOKEN}")
            assert r.status_code == 200 and r.json()["auth_required"] is True

            r = await c.post("/api/chat/send", json={"text": "hello"}, headers={"X-Dashboard-Token": TOKEN})
            assert r.status_code == 200 and r.json()["intent"] == "greeting"

            # Media URLs carry the token so <audio src> works without custom headers.
            r = await c.post(
                "/api/chat/voice",
                files={"file": ("note.webm", b"token-audio", "audio/webm")},
                headers={"X-Dashboard-Token": TOKEN},
            )
            assert r.status_code == 200
            media_url = r.json()["messages"][0]["media_url"]
            assert media_url.startswith("/api/audio/in/") and media_url.endswith(f".webm?token={TOKEN}")

            # Without a token the audio (and every other /api route) is refused.
            bare_url = media_url.split("?", 1)[0]
            assert (await c.get(bare_url)).status_code == 401
            assert (await c.get(bare_url, params={"token": "nope"})).status_code == 401
            # With the query token (as embedded in the URL) it plays; the header works too.
            audio = await c.get(media_url)
            assert audio.status_code == 200
            assert audio.headers["content-type"].startswith("audio/webm")
            assert audio.content == b"token-audio"
            audio = await c.get(bare_url, headers={"X-Dashboard-Token": TOKEN})
            assert audio.status_code == 200 and audio.content == b"token-audio"

            # Chat history exposes the same tokenised media URL.
            history = (await c.get(f"/api/chat?token={TOKEN}")).json()["messages"]
            voice_msg = next(m for m in history if m["kind"] == "voice" and m["direction"] == "in")
            assert voice_msg["media_url"] == media_url


async def test_dashboard_chat_never_pushes_to_whatsapp(app, client):
    """Replies typed in the in-app dashboard must stay in the dashboard."""

    class RecordingWhatsApp:
        enabled = True

        def __init__(self):
            self.sent = []

        async def send_text(self, to, body):
            self.sent.append(("text", to, body))
            return "wamid.test"

        async def send_template(self, to, body):
            self.sent.append(("template", to, body))
            return "wamid.test"

        async def send_audio(self, to, audio, mime="audio/ogg"):
            self.sent.append(("audio", to, len(audio)))
            return "wamid.test"

    wa = RecordingWhatsApp()
    notifier = app.state.notifier
    original = notifier.whatsapp
    notifier.whatsapp = wa
    try:
        r = await client.post("/api/chat/send", json={"text": "hello"})
        assert r.status_code == 200 and r.json()["replies"]
        r = await client.post("/api/chat/send", json={"text": "What's my name?"})
        assert r.status_code == 200
    finally:
        notifier.whatsapp = original
    assert wa.sent == []


async def test_profile_quiet_toggle(client):
    assert (await client.get("/api/state")).json()["profile"]["quiet"] is False
    r = await client.patch("/api/profile", json={"quiet": True})
    assert r.status_code == 200 and r.json()["profile"]["quiet"] is True
    assert (await client.get("/api/state")).json()["profile"]["quiet"] is True
    r = await client.patch("/api/profile", json={"quiet": False})
    assert r.status_code == 200 and r.json()["profile"]["quiet"] is False
