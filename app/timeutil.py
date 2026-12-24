"""Timezone, date and money formatting helpers.

All datetimes are stored in UTC. Anything user-facing is rendered in the
user's local timezone (default Asia/Kolkata).
"""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

UTC = timezone.utc
DEFAULT_TZ = "Asia/Kolkata"

_WEEKDAYS_SHORT = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
_MONTHS_SHORT = [
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
]


def utcnow() -> datetime:
    return datetime.now(UTC)


def get_tz(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or DEFAULT_TZ)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(DEFAULT_TZ)


def ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def to_local(dt: datetime, tz_name: str | None) -> datetime:
    return ensure_utc(dt).astimezone(get_tz(tz_name))


def local_now(tz_name: str | None, now: datetime | None = None) -> datetime:
    return ensure_utc(now or utcnow()).astimezone(get_tz(tz_name))


def local_today(tz_name: str | None, now: datetime | None = None) -> date:
    return local_now(tz_name, now).date()


def at_local_time(day: date, hhmm: str, tz_name: str | None) -> datetime:
    """Return the UTC instant for `day` at local time `hhmm` ("07:30")."""
    parsed = parse_hhmm(hhmm)
    local_dt = datetime.combine(day, parsed, tzinfo=get_tz(tz_name))
    return local_dt.astimezone(UTC)


def parse_hhmm(value: str | None, default: time = time(8, 0)) -> time:
    if not value:
        return default
    m = re.match(r"^\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*$", value.strip().lower())
    if not m:
        return default
    hour = int(m.group(1))
    minute = int(m.group(2) or 0)
    meridiem = m.group(3)
    if meridiem == "pm" and hour < 12:
        hour += 12
    elif meridiem == "am" and hour == 12:
        hour = 0
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return default
    return time(hour, minute)


def parse_time_setting(raw: str | None) -> str | None:
    """Parse a user-typed clock time ('7', '7:30 am', '7.30pm', '19:30') into 'HH:MM'.

    Returns None when the text can't be read as a time.
    """
    m = re.match(r"^\s*(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?\s*$", (raw or "").strip().lower())
    if not m:
        return None
    raw_hour = int(m.group(1))
    minute = int(m.group(2) or 0)
    meridiem = (m.group(3) or "").replace(".", "")
    if meridiem and not (1 <= raw_hour <= 12):
        return None
    hour = raw_hour
    if meridiem == "pm" and hour < 12:
        hour += 12
    elif meridiem == "am" and hour == 12:
        hour = 0
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return f"{hour:02d}:{minute:02d}"


def format_hhmm(value: str | None) -> str:
    """'21:00' -> '9:00 pm'."""
    t = parse_hhmm(value)
    return format_time_12h(t.hour, t.minute)


def format_time_12h(hour: int, minute: int) -> str:
    suffix = "am" if hour < 12 else "pm"
    h12 = hour % 12 or 12
    return f"{h12}:{minute:02d} {suffix}"


def format_time_local(dt_utc: datetime, tz_name: str | None) -> str:
    loc = to_local(dt_utc, tz_name)
    return format_time_12h(loc.hour, loc.minute)


def format_day_short(d: date | datetime) -> str:
    """'22 Dec'."""
    if isinstance(d, datetime):
        d = d.date()
    return f"{d.day} {_MONTHS_SHORT[d.month - 1]}"


def format_weekday_short(d: date) -> str:
    return _WEEKDAYS_SHORT[d.weekday()]


def format_long_date(d: date) -> str:
    """'Monday, 22 December 2026'."""
    weekday = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"][d.weekday()]
    month = [
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December",
    ][d.month - 1]
    return f"{weekday}, {d.day} {month} {d.year}"


def format_due(dt_utc: datetime | None, tz_name: str | None, now: datetime | None = None) -> str:
    """Human friendly due label: 'Today, 7:00 pm', 'Tomorrow, 9:00 am', 'Mon, 29 Dec, 9:00 am'."""
    if dt_utc is None:
        return "No date"
    loc = to_local(dt_utc, tz_name)
    today = local_today(tz_name, now)
    delta = (loc.date() - today).days
    tpart = format_time_12h(loc.hour, loc.minute)
    if delta == 0:
        return f"Today, {tpart}"
    if delta == 1:
        return f"Tomorrow, {tpart}"
    if delta == -1:
        return f"Yesterday, {tpart}"
    if 1 < delta < 7:
        return f"{format_weekday_short(loc.date())}, {format_day_short(loc)}, {tpart}"
    if loc.year == today.year:
        return f"{format_day_short(loc)}, {tpart}"
    return f"{format_day_short(loc)}, {loc.year}, {tpart}"


def format_date_relative(d: date, today: date | None = None) -> str:
    today = today or date.today()
    delta = (d - today).days
    if delta == 0:
        return "Today"
    if delta == -1:
        return "Yesterday"
    if delta == 1:
        return "Tomorrow"
    if d.year == today.year:
        return f"{format_weekday_short(d)}, {format_day_short(d)}"
    return f"{format_day_short(d)}, {d.year}"


def start_of_week(d: date) -> date:
    """Monday-based week start."""
    return d - timedelta(days=d.weekday())


def start_of_month(d: date) -> date:
    return d.replace(day=1)


def add_months(d: date, months: int) -> date:
    """Calendar-safe month arithmetic (clamps the day to month end)."""
    total = (d.year * 12 + (d.month - 1)) + months
    year, month = divmod(total, 12)
    month += 1
    # highest valid day of target month
    if month == 12:
        next_first = date(year + 1, 1, 1)
    else:
        next_first = date(year, month + 1, 1)
    last_day = (next_first - timedelta(days=1)).day
    return date(year, month, min(d.day, last_day))


def iso(dt: datetime | None) -> str | None:
    return ensure_utc(dt).isoformat() if dt else None


# ── Money ──────────────────────────────────────────────────────────────


def format_money(paise: int, symbol: str = "₹") -> str:
    """Format integer paise with Indian digit grouping: 12345678 -> '₹1,23,456.78'."""
    negative = paise < 0
    rupees, fraction = divmod(abs(int(paise)), 100)
    s = str(rupees)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups: list[str] = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups) + "," + tail
    if fraction:
        s = f"{s}.{fraction:02d}"
    return f"{'-' if negative else ''}{symbol}{s}"


def rupees_to_paise(amount: float) -> int:
    return int(round(float(amount) * 100))


def paise_to_rupees(paise: int) -> float:
    return round(paise / 100, 2)


def format_qty(value: float) -> str:
    """82.5 -> '82.5', 80.0 -> '80'."""
    if value is None:
        return "0"
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return f"{value:.1f}"
