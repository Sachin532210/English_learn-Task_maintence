"""Database models for SAISH.

Conventions
-----------
* Datetimes are always stored in UTC (MySQL ``DATETIME`` columns hold naive
  UTC wall time; use ``app.timeutil.ensure_utc`` when reading).
* Money is stored as integer paise (₹1 = 100 paise) so arithmetic is exact.
* Dates tied to a person's day (expense day, plan day, SRS due date) are local
  calendar dates in the user's timezone.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.timeutil import utcnow


class Base(DeclarativeBase):
    pass


# ── Users ──────────────────────────────────────────────────────────────

LEVELS = ("beginner", "intermediate", "advanced")
LEVEL_LABELS = {
    "beginner": "Beginner (A1–A2)",
    "intermediate": "Intermediate (B1–B2)",
    "advanced": "Advanced (C1)",
}


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    wa_id: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    # Dashboard login (optional: WhatsApp-only users exist before they sign up).
    username: Mapped[str | None] = mapped_column(String(40), unique=True, index=True, nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata")
    level: Mapped[str] = mapped_column(String(16), default="intermediate")
    onboarding_step: Mapped[str] = mapped_column(String(16), default="level")  # level | native | done
    native_language: Mapped[str] = mapped_column(String(24), default="english")
    voice_replies: Mapped[bool] = mapped_column(Boolean, default=False)
    lesson_time: Mapped[str] = mapped_column(String(5), default="07:30")
    summary_time: Mapped[str] = mapped_column(String(5), default="21:00")

    streak: Mapped[int] = mapped_column(Integer, default=0)
    longest_streak: Mapped[int] = mapped_column(Integer, default=0)
    last_lesson_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    lessons_completed: Mapped[int] = mapped_column(Integer, default=0)
    # SuperFluency gamification: gems earned for practice, badge ids in earn order.
    gems: Mapped[int] = mapped_column(Integer, default=0)
    badges: Mapped[list] = mapped_column(JSON, default=list)

    context: Mapped[dict] = mapped_column(JSON, default=dict)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    @property
    def display_name(self) -> str:
        return self.name.strip() if self.name else "there"


# ── Conversation log ───────────────────────────────────────────────────


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    direction: Mapped[str] = mapped_column(String(3))  # "in" | "out"
    kind: Mapped[str] = mapped_column(String(12), default="text")  # "text" | "voice"
    body: Mapped[str] = mapped_column(Text, default="")
    media_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    mime: Mapped[str | None] = mapped_column(String(64), nullable=True)
    intent: Mapped[str | None] = mapped_column(String(40), nullable=True)
    wa_message_id: Mapped[str | None] = mapped_column(String(160), unique=True, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )


# ── Expenses ───────────────────────────────────────────────────────────

EXPENSE_CATEGORIES = (
    "Food",
    "Groceries",
    "Transport",
    "Shopping",
    "Bills & Utilities",
    "Rent",
    "Health",
    "Entertainment",
    "Education",
    "Travel",
    "Personal Care",
    "Gifts & Donations",
    "Other",
)


class Expense(Base):
    __tablename__ = "expenses"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    amount_paise: Mapped[int] = mapped_column(Integer)
    category: Mapped[str] = mapped_column(String(40), default="Other")
    note: Mapped[str] = mapped_column(String(200), default="")
    spent_on: Mapped[date] = mapped_column(Date, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ── Tasks & reminders ──────────────────────────────────────────────────

RECURRENCES = ("none", "daily", "weekly", "monthly")


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(240))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    remind_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    recurrence: Mapped[str] = mapped_column(String(10), default="none")
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)  # pending | done
    reminder_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


# ── English learning ───────────────────────────────────────────────────


class Plan(Base):
    """A daily lesson (or a mistake-review session)."""

    __tablename__ = "plans"
    __table_args__ = (UniqueConstraint("user_id", "plan_date", "kind", name="uq_plan_user_day_kind"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    plan_date: Mapped[date] = mapped_column(Date, index=True)
    kind: Mapped[str] = mapped_column(String(12), default="daily")  # daily | review
    status: Mapped[str] = mapped_column(String(12), default="ready")  # ready | active | completed
    lesson_index: Mapped[int] = mapped_column(Integer, default=0)
    topic: Mapped[str] = mapped_column(String(160), default="")
    level: Mapped[str] = mapped_column(String(16), default="intermediate")
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Speaking report built when the lesson is completed (Plan.report JSON).
    report: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    awaiting_item_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PlanItem(Base):
    __tablename__ = "plan_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plans.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(16))  # grammar | jumble | translate | vocab | fix | sentence | speak
    prompt: Mapped[str] = mapped_column(Text, default="")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending | done
    user_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    feedback: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Mistake(Base):
    __tablename__ = "mistakes"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    category: Mapped[str] = mapped_column(String(24), default="grammar")
    original: Mapped[str] = mapped_column(Text)
    corrected: Mapped[str] = mapped_column(Text)
    explanation: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(12), default="chat")  # chat | lesson | voice
    status: Mapped[str] = mapped_column(String(10), default="open", index=True)  # open | resolved
    times_seen: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class VocabItem(Base):
    """A word in the user's personal vocabulary bank with SM-2 style scheduling."""

    __tablename__ = "vocab_items"
    __table_args__ = (UniqueConstraint("user_id", "word", name="uq_vocab_user_word"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    word: Mapped[str] = mapped_column(String(60))
    meaning: Mapped[str] = mapped_column(String(240), default="")
    example: Mapped[str] = mapped_column(String(300), default="")
    ease: Mapped[float] = mapped_column(Float, default=2.5)
    interval_days: Mapped[int] = mapped_column(Integer, default=1)
    reps: Mapped[int] = mapped_column(Integer, default=0)
    lapses: Mapped[int] = mapped_column(Integer, default=0)
    due_on: Mapped[date] = mapped_column(Date, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_reviewed_on: Mapped[date | None] = mapped_column(Date, nullable=True)


# ── Scheduler idempotency ──────────────────────────────────────────────


class ScheduledLog(Base):
    __tablename__ = "scheduled_log"
    __table_args__ = (UniqueConstraint("user_id", "job_key", name="uq_sched_user_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    job_key: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
