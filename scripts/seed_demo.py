"""Fill SAISH with ~3 weeks of believable demo history so the dashboard has something to show.

Usage (from the project root, with the project virtualenv / Python active):

    python scripts/seed_demo.py            # seed only if the dashboard account has no history yet
    python scripts/seed_demo.py --reset    # wipe the dashboard account's data, then seed again

What gets created for DASHBOARD_WA_ID (default 919999999999):

* a profile (name "Sachin" if the account has no name yet, joined 26 days ago)
* 23 completed daily lessons across the last 25 days (two rest days) — planned and
  graded through the real learning engine, so scores, skill accuracy, the vocabulary
  bank with spaced-repetition dates, and the mistakes notebook are all consistent
* about 3 weeks of expenses in ₹ (including a few for today)
* pending, recurring, overdue and completed tasks / reminders
* a vocabulary bank with a healthy mix of due and scheduled words
* a short recent chat thread

Today's lesson is deliberately left unstarted so the dashboard opens on "Start lesson".
The script is safe to run more than once; without --reset it does nothing when history exists.
"""

from __future__ import annotations

import argparse
import asyncio
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import delete, func, select  # noqa: E402

from app.ai.curriculum import LETTERS  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.database import init_db, make_engine, make_session_factory  # noqa: E402
from app.models import (  # noqa: E402
    Expense,
    Message,
    Mistake,
    Plan,
    PlanItem,
    ScheduledLog,
    Task,
    User,
    VocabItem,
)
from app.services import english as english_svc  # noqa: E402
from app.services import tasks as task_svc  # noqa: E402
from app.services.users import get_or_create_user  # noqa: E402
from app.timeutil import at_local_time, local_now, utcnow  # noqa: E402

HISTORY_DAYS = 25
REST_DAYS_AGO = (15, 9)  # two skipped days → the streak graph has a realistic gap
JOINED_DAYS_AGO = 26
DEFAULT_NAME = "Sachin"


# ── Expenses ───────────────────────────────────────────────────────────

# One-off expenses keyed by "days before today": (category, note, rupees, local time)
SPECIAL_EXPENSES: dict[int, list[tuple[str, str, float, str]]] = {
    24: [("Education", "English workbook", 260, "18:10")],
    21: [("Food", "Sunday brunch with family", 540, "11:30")],
    20: [("Bills & Utilities", "Mobile recharge", 299, "09:15")],
    18: [("Transport", "Metro card recharge", 500, "08:40")],
    16: [("Travel", "Bus ticket to Pune", 420, "06:45")],
    13: [("Health", "Medicines for cold", 185, "19:20")],
    11: [("Bills & Utilities", "Electricity bill", 1180, "11:05")],
    8: [("Personal Care", "Haircut", 150, "18:30")],
    6: [("Entertainment", "Movie tickets — Friday show", 380, "19:45")],
    4: [("Gifts & Donations", "Birthday gift for Riya", 650, "17:10")],
    3: [("Shopping", "New T-shirt", 749, "13:25")],
    2: [("Groceries", "Monthly grocery run", 1420, "10:35")],
    1: [("Food", "Dinner with friends", 620, "21:10")],
}

TODAY_EXPENSES: list[tuple[str, str, float, str]] = [
    ("Food", "Chai and snacks", 30, "08:40"),
    ("Transport", "Auto to office", 65, "09:20"),
    ("Food", "Lunch at office canteen", 160, "13:10"),
]


def _build_expenses(rng: random.Random, today: date) -> list[tuple[Expense, str]]:
    """Return (unsaved expense rows, local HH:MM) for the last HISTORY_DAYS days."""
    rows: list[tuple[Expense, str]] = []

    def add(day: date, category: str, note: str, rupees: float, hhmm: str) -> None:
        rows.append((
            Expense(
                amount_paise=int(round(rupees * 100)),
                category=category,
                note=note,
                spent_on=day,
                created_at=at_local_time(day, hhmm, tz),
            ),
            hhmm,
        ))

    for ago in range(HISTORY_DAYS, 0, -1):
        day = today - timedelta(days=ago)
        # morning chai / snacks
        if rng.random() < 0.8:
            add(day, "Food", rng.choice(["Chai and biscuits", "Masala chai", "Evening snacks", "Tea and samosa"]),
                rng.choice([20, 25, 30, 35, 40, 45, 50, 60]), "17:40" if rng.random() < 0.5 else "08:30")
        # commute
        if rng.random() < 0.85:
            add(day, "Transport", rng.choice(["Auto to metro", "Metro ride", "Auto to office", "Bus fare"]),
                rng.choice([25, 30, 35, 40, 45, 50, 60, 75, 90]), "09:10" if rng.random() < 0.6 else "18:50")
        # lunch out
        if rng.random() < 0.4:
            add(day, "Food", rng.choice(["Lunch at office canteen", "Thali for lunch", "Sandwich and coffee"]),
                rng.choice([120, 140, 160, 180, 200]), "13:15")
        # small top-up shop
        if ago % 5 == 0 and ago not in SPECIAL_EXPENSES:
            add(day, "Groceries", rng.choice(["Milk, eggs and bread", "Fruits", "Vegetables"]),
                rng.choice([120, 165, 210, 260]), "19:05")
        for category, note, rupees, hhmm in SPECIAL_EXPENSES.get(ago, []):
            add(day, category, note, rupees, hhmm)

    for category, note, rupees, hhmm in TODAY_EXPENSES:
        add(today, category, note, rupees, hhmm)
    return rows


# ── Lesson answers ─────────────────────────────────────────────────────

SPEAK_ANSWERS = [
    "Yesterday I went to the market with my sister, and we bought fresh vegetables for the week.",
    "Every morning I wake up at six o'clock, drink a cup of tea and read the news for ten minutes.",
    "Last weekend my friends and I watched a cricket match at the stadium and it was very exciting.",
    "I am learning English because I want to speak confidently in my office meetings and with new people.",
    "On Sunday I cooked rice and dal for my family, and everyone said it tasted really good.",
    "After dinner I usually walk for twenty minutes and listen to a podcast in English.",
    "My favourite part of the day is the quiet hour after lunch when I can read a few pages of a book.",
]


def _pick_answer(rng: random.Random, item: PlanItem) -> str:
    p = item.payload or {}
    if item.kind in ("grammar", "vocab"):
        letter = str(p.get("answer", "A")).upper()
        options = p.get("options") or []
        # now and then a genuine slip (only on grammar warm-ups) so scores vary a little
        if item.kind == "grammar" and rng.random() < 0.16:
            others = [l for l in LETTERS[: len(options)] if l != letter]
            if others:
                return rng.choice(others)
        # sometimes type the full option instead of the letter
        if options and rng.random() < 0.25 and letter in LETTERS:
            idx = LETTERS.index(letter)
            if 0 <= idx < len(options):
                return str(options[idx])
        return letter
    if item.kind == "fix":
        return str(p.get("corrected") or "")
    if item.kind == "sentence":
        forms = p.get("forms") or []
        form = str(forms[0]) if forms else str(p.get("target") or "practise")
        # occasionally write a sentence with a typical slip → lands in the mistakes notebook
        if rng.random() < 0.14:
            return f"Yesterday I {form} with my friends and she don't like it."
        return f"I always {form} whenever I get the chance."
    return rng.choice(SPEAK_ANSWERS)


CURATED_MISTAKES: list[dict] = [
    {
        "original": "She don't like tea.",
        "corrected": "She doesn't like tea.",
        "explanation": "With he / she / it use doesn't (not don't) in the present simple.",
        "category": "subject-verb agreement",
        "days_ago": 12,
        "resolve": False,
    },
    {
        "original": "I am agree with you.",
        "corrected": "I agree with you.",
        "explanation": "Agree is a verb, so it doesn't take 'am / is / are'. Say 'I agree', not 'I am agree'.",
        "category": "verb form",
        "days_ago": 9,
        "resolve": True,
    },
    {
        "original": "I have visited my grandmother yesterday.",
        "corrected": "I visited my grandmother yesterday.",
        "explanation": "Use the past simple with a finished time like 'yesterday', not the present perfect.",
        "category": "tense",
        "days_ago": 6,
        "resolve": False,
    },
    {
        "original": "We discussed about the plan.",
        "corrected": "We discussed the plan.",
        "explanation": "'Discuss' already means 'talk about', so it doesn't need 'about' after it.",
        "category": "preposition",
        "days_ago": 4,
        "resolve": False,
    },
    {
        "original": "He go to office every day.",
        "corrected": "He goes to the office every day.",
        "explanation": "In the present simple, he / she / it takes -s on the verb: he goes. We also say 'the office'.",
        "category": "subject-verb agreement",
        "days_ago": 3,
        "resolve": True,
    },
    {
        "original": "She is knowing the answer.",
        "corrected": "She knows the answer.",
        "explanation": "Know is a state verb — use the present simple, not the continuous form.",
        "category": "verb form",
        "days_ago": 2,
        "resolve": False,
    },
]

EXTRA_VOCAB = [
    ("commute", "to travel regularly between home and work", "I commute to work by metro.", 0),
    ("deadline", "the latest time or date by which something must be finished", "The deadline for the report is Friday.", 0),
    ("follow up", "to check on something again after some time", "I will follow up with the client tomorrow.", 0),
    ("confident", "feeling sure about your own abilities", "I feel more confident speaking English now.", 3),
    ("clarify", "to make something easier to understand", "Could you clarify the last point?", 6),
]

CHAT_THREAD: list[tuple[int, str, str]] = [
    # (minutes before "now", direction, text]
    (1560, "in", "What does 'commute' mean?"),
    (1560, "out", "*commute* — to travel regularly between home and work.\nExample: _I commute to work by metro._\n\nAdded to your word bank 🌱"),
    (1548, "in", "Check my grammar: He go to office every day."),
    (1548, "out", "Almost! One small fix:\n• He go to office every day. → *He goes to the office every day.*\n_He / she / it takes -s on the verb in the present simple._\n\nSaved to your mistakes notebook 📕 Say *review* to practise it."),
    (300, "in", "I spent ₹180 on lunch today"),
    (299, "out", "✅ *Expense saved*\n₹180 · Food — lunch\n_Today, 22 Dec_"),
    (120, "in", "remind me to call mom tomorrow at 7 pm"),
    (119, "out", "⏰ *Reminder set*\nCall mom\n_Tomorrow, 7:00 pm_\n\nI'll nudge you on WhatsApp. Reply *done* when it's finished or *cancel* to remove it."),
]

tz = "Asia/Kolkata"  # replaced with the user's timezone in seed()


# ── Reset ──────────────────────────────────────────────────────────────


async def reset_user_data(session, user: User) -> None:
    """Delete everything SAISH knows about `user` (not the user row itself)."""
    uid = user.id
    await session.execute(delete(PlanItem).where(PlanItem.user_id == uid))
    for model in (Message, Expense, Task, Mistake, VocabItem, ScheduledLog, Plan):
        await session.execute(delete(model).where(model.user_id == uid))
    user.streak = 0
    user.longest_streak = 0
    user.last_lesson_date = None
    user.lessons_completed = 0
    user.context = {}
    await session.flush()


# ── Seed ───────────────────────────────────────────────────────────────


async def seed(session, user: User, settings) -> dict:
    global tz
    tz = user.timezone or settings.default_tz
    now = utcnow()
    now_local = local_now(tz, now)
    today = now_local.date()
    rng = random.Random(f"saish-demo-{today.isoformat()}")
    stats = {"lessons": 0, "expenses": 0, "tasks": 0, "mistakes": 0, "vocab": 0, "messages": 0}

    # ── Profile ────────────────────────────────────────────────────────
    if not user.name:
        user.name = DEFAULT_NAME
    user.onboarding_step = "done"
    user.created_at = at_local_time(today - timedelta(days=JOINED_DAYS_AGO), "10:05", tz)
    user.updated_at = now

    # ── Expenses ───────────────────────────────────────────────────────
    for expense, _hhmm in _build_expenses(rng, today):
        expense.user_id = user.id
        session.add(expense)
        stats["expenses"] += 1

    # ── Tasks & reminders ──────────────────────────────────────────────
    def at(days_from_today: int, hhmm: str) -> datetime:
        return at_local_time(today + timedelta(days=days_from_today), hhmm, tz)

    async def add_task(
        title: str, *, due: datetime | None = None, recurrence: str = "none",
        created_ago_days: int = 0, done_at: datetime | None = None, reminder_sent: bool = False,
    ) -> Task:
        task = await task_svc.create_task(
            session, user.id, title=title, due_at=due, remind_at=due, recurrence=recurrence,
        )
        task.created_at = at(-created_ago_days, "08:00") if created_ago_days else now
        task.updated_at = task.created_at
        task.reminder_sent = reminder_sent
        if done_at is not None:
            task.status = "done"
            task.completed_at = done_at
        stats["tasks"] += 1
        return task

    await add_task("Buy vegetables", due=at(0, "18:30"), created_ago_days=1)
    await add_task("Call mom", due=at(0, "19:30"), created_ago_days=1)
    await add_task("Pay electricity bill", due=at(-1, "18:00"), recurrence="monthly", created_ago_days=6)
    await add_task("Water the plants", due=at(1, "08:00"), recurrence="daily", created_ago_days=3)
    await add_task("Book dentist appointment", due=at(2, "11:00"), created_ago_days=1)
    await add_task("Submit English writing assignment", due=at(3, "17:00"), created_ago_days=2)
    # a few already finished
    await add_task("Morning walk", due=at(0, "06:30"), recurrence="daily", created_ago_days=5,
                   done_at=at(0, "06:55"), reminder_sent=True)
    await add_task("Send rent to landlord", due=at(-3, "10:00"), recurrence="monthly", created_ago_days=8,
                   done_at=at(-3, "09:40"), reminder_sent=True)
    await add_task("Renew library books", due=at(-2, "17:00"), created_ago_days=5,
                   done_at=at(-2, "16:20"), reminder_sent=True)
    await add_task("Revise 10 new words", due=at(-1, "20:00"), created_ago_days=2,
                   done_at=at(-1, "20:15"), reminder_sent=True)

    # ── English lessons for the past 25 days ───────────────────────────
    rest_days = {today - timedelta(days=n) for n in REST_DAYS_AGO}
    day = today - timedelta(days=HISTORY_DAYS)
    while day < today:
        if day not in rest_days:
            plan = await english_svc.ensure_daily_plan(session, user, day)
            await english_svc.start_plan(session, user, plan)
            guard = 0
            while plan.awaiting_item_id and guard < 24:
                guard += 1
                item = await english_svc.get_item(session, plan.awaiting_item_id)
                if item is None:
                    break
                answer = _pick_answer(rng, item)
                await english_svc.submit_answer(session, user, plan, item, answer, llm=None, today=day)
            if plan.status == "completed":
                started = at_local_time(day, "07:31", tz)
                finished = at_local_time(day, "07:49", tz)
                plan.created_at = at_local_time(day, "07:20", tz)
                plan.started_at = started
                plan.completed_at = finished
                items = await english_svc.get_plan_items(session, plan.id)
                for i, it in enumerate([x for x in items if x.completed_at is not None]):
                    it.completed_at = started + timedelta(seconds=40 * (i + 1)) if i < 20 else finished
                stats["lessons"] += 1
        day += timedelta(days=1)

    # ── Mistakes notebook ──────────────────────────────────────────────
    seen: set[tuple[str, str]] = set()
    for spec in CURATED_MISTAKES:
        m = await english_svc.record_mistake(
            session, user.id,
            original=spec["original"], corrected=spec["corrected"],
            explanation=spec["explanation"], category=spec["category"], source="chat",
        )
        if m is None:
            continue
        seen.add((m.original.lower(), m.corrected.lower()))
        when = at(-spec["days_ago"], "20:15")
        m.created_at = when
        m.last_seen_at = when + timedelta(minutes=5)
        if spec["resolve"]:
            m.status = "resolved"
            m.resolved_at = at(-max(spec["days_ago"] - 2, 0), "07:45")
        else:
            m.status = "open"
            m.resolved_at = None
    # lesson-generated mistakes: date them to roughly when they happened and keep them open
    res = await session.execute(select(Mistake).where(Mistake.user_id == user.id))
    for m in res.scalars().all():
        if (m.original.lower(), m.corrected.lower()) in seen:
            continue
        when = at(-rng.randint(1, 10), f"{rng.randint(8, 21):02d}:{rng.choice(['05', '15', '25', '35', '45'])}")
        m.created_at = when
        m.last_seen_at = when
    stats["mistakes"] = (await session.execute(
        select(func.count(Mistake.id)).where(Mistake.user_id == user.id)
    )).scalar() or 0

    # ── Vocabulary bank top-ups ────────────────────────────────────────
    for word, meaning, example, due_in in EXTRA_VOCAB:
        await english_svc.add_vocab_word(
            session, user.id, word=word, meaning=meaning, example=example,
            due_on=today + timedelta(days=due_in),
        )
    stats["vocab"] = (await session.execute(
        select(func.count(VocabItem.id)).where(VocabItem.user_id == user.id)
    )).scalar() or 0

    # ── A short recent chat thread ─────────────────────────────────────
    for minutes_ago, direction, body in CHAT_THREAD:
        session.add(Message(
            user_id=user.id, direction=direction, kind="text", body=body,
            intent=None, latency_ms=380 if direction == "out" else None,
            created_at=now - timedelta(minutes=minutes_ago),
        ))
        stats["messages"] += 1

    await session.flush()
    return stats


async def main(reset: bool) -> None:
    settings = get_settings()
    engine = make_engine(settings)
    await init_db(engine)
    factory = make_session_factory(engine)
    try:
        async with factory() as session:
            user, _created = await get_or_create_user(
                session, settings.dashboard_wa_id, tz_name=settings.default_tz
            )
            user.onboarding_step = "done"
            completed = (await session.execute(
                select(func.count(Plan.id)).where(Plan.user_id == user.id, Plan.status == "completed")
            )).scalar() or 0
            if completed and not reset:
                print(
                    f"SAISH already has history for +{user.wa_id} ({completed} completed lessons). "
                    "Nothing to do — re-run with --reset to wipe and rebuild the demo data."
                )
                await session.commit()
                return
            if reset:
                await reset_user_data(session, user)
                print(f"Cleared existing data for +{user.wa_id}.")
            stats = await seed(session, user, settings)
            await session.commit()
            print(
                "Demo history seeded for +{} ({}) on database: {}\n"
                "  lessons completed : {}\n"
                "  expenses          : {}\n"
                "  tasks             : {} (pending + completed)\n"
                "  mistakes          : {}\n"
                "  words in bank     : {}\n"
                "  chat messages     : {}\n"
                "  streak            : {} days (best {})".format(
                    user.wa_id, user.name, settings.database_url.split("@")[-1],
                    stats["lessons"], stats["expenses"], stats["tasks"], stats["mistakes"],
                    stats["vocab"], stats["messages"], user.streak, user.longest_streak,
                )
            )
            print("Today's lesson is left unstarted — open the dashboard and press “Start lesson”.")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed SAISH with demo history.")
    parser.add_argument("--reset", action="store_true", help="delete the dashboard account's data first")
    args = parser.parse_args()
    asyncio.run(main(args.reset))
