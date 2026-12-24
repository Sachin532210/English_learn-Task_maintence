"""User lookup / creation helpers."""

from __future__ import annotations

import re

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User
from app.timeutil import local_now, utcnow

_USERNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{2,31}$")


def normalize_username(raw: str | None) -> str | None:
    """Return a clean username (3–32 chars: letters, digits, . _ -) or None."""
    name = (raw or "").strip()
    return name if _USERNAME_RE.match(name) else None


def normalize_wa_id(raw: str | None, default_country_code: str = "91") -> str | None:
    """Digits-only WhatsApp id (country code included), or None when invalid.

    Accepts ``+91 88255 93308``, ``918825593308`` or a bare 10-digit Indian
    number (``8825593308`` → ``918825593308``).
    """
    text = (raw or "").strip()
    if not text:
        return None
    if any(ch.isalpha() for ch in text):
        return None
    digits = re.sub(r"\D", "", text)
    if digits.startswith("00"):
        digits = digits[2:]
    if len(digits) == 10:
        if digits.startswith("0"):
            return None
        digits = f"{default_country_code}{digits}"
    elif len(digits) == 11 and digits.startswith("0"):
        national = digits[1:]
        if national.startswith("0"):
            return None
        digits = f"{default_country_code}{national}"
    if not (10 <= len(digits) <= 15) or digits.startswith("0"):
        return None
    return digits


async def get_user_by_wa_id(session: AsyncSession, wa_id: str) -> User | None:
    res = await session.execute(select(User).where(User.wa_id == str(wa_id)))
    return res.scalar_one_or_none()


async def get_user_by_id(session: AsyncSession, user_id: int) -> User | None:
    return await session.get(User, user_id)


async def get_user_by_username(session: AsyncSession, username: str) -> User | None:
    """Case-insensitive dashboard username lookup."""
    clean = (username or "").strip()
    if not clean:
        return None
    res = await session.execute(select(User).where(func.lower(User.username) == clean.casefold()))
    return res.scalars().first()


async def get_or_create_user(
    session: AsyncSession,
    wa_id: str,
    *,
    tz_name: str,
    name: str | None = None,
) -> tuple[User, bool]:
    """Return (user, created). New users start in the onboarding step 'level'."""
    wa_id = str(wa_id)
    user = await get_user_by_wa_id(session, wa_id)
    if user is not None:
        if name and not user.name:
            user.name = name.strip()[:80]
        return user, False
    clean_name = (name or "").strip()[:80] or None
    user = User(
        wa_id=wa_id,
        name=clean_name,
        timezone=tz_name,
        level="intermediate",
        onboarding_step="level",
        voice_replies=False,
        lesson_time="07:30",
        summary_time="21:00",
        streak=0,
        longest_streak=0,
        lessons_completed=0,
        context={},
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    session.add(user)
    await session.flush()
    return user, True


def local_today_for(user: User, now=None):
    return local_now(user.timezone, now).date()
