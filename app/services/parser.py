"""Deterministic natural-language parsing for SAISH.

These rules are the first line of understanding for expenses, tasks, dates and
times. They are fast, predictable, work offline, and are covered by tests.
The LLM is only consulted when these rules don't recognise a message.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation

from app.timeutil import add_months, get_tz, start_of_month, start_of_week

# ──────────────────────────────────────────────────────────────────────
# Category knowledge
# ──────────────────────────────────────────────────────────────────────

CATEGORY_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("Groceries", (
        "grocer", "grocery", "groceries", "vegetable", "vegetables", "sabzi", "sabji",
        "milk", "fruits", "fruit", "bigbasket", "big basket", "dmart", "d-mart",
        "blinkit", "zepto", "instamart", "kirana", "ration", "provisions",
    )),
    ("Rent", ("rent", "house rent", "room rent", "landlord")),
    ("Bills & Utilities", (
        "electricity", "electric bill", "power bill", "water bill", "gas bill",
        "gas cylinder", "lpg", "cylinder", "recharge", "wifi", "wi-fi", "broadband",
        "internet", "bill", "bills", "dth", "postpaid", "utility", "utilities",
    )),
    ("Transport", (
        "transport", "commute", "auto", "rickshaw", "uber", "ola", "cab", "taxi",
        "bus", "metro", "train", "petrol", "diesel", "fuel", "parking", "toll",
        "rapido", "bike service", "car service", "ferry", "indrive", "blusmart",
        "petrol pump",
    )),
    ("Food", (
        "food", "lunch", "dinner", "breakfast", "snack", "snacks", "tea", "coffee",
        "chai", "restaurant", "cafe", "swiggy", "zomato", "pizza", "burger",
        "canteen", "tiffin", "meal", "brunch", "bakery", "juice", "dining",
        "dominos", "kfc", "mcdonald", "eating out", "eats",
    )),
    ("Health", (
        "medicine", "medicines", "doctor", "pharmacy", "medical", "hospital",
        "clinic", "lab test", "gym", "dentist", "health", "tablet", "tablets",
        "checkup", "chemist",
    )),
    ("Education", (
        "book", "books", "course", "fees", "fee", "tuition", "class", "classes",
        "coaching", "exam", "stationery", "notebook", "udemy", "coursera",
        "workshop", "school", "college",
    )),
    ("Entertainment", (
        "movie", "movies", "cinema", "netflix", "prime video", "hotstar",
        "spotify", "game", "games", "concert", "party", "outing", "club", "bar",
        "picnic", "subscription", "subscriptions",
    )),
    ("Travel", (
        "flight", "flights", "hotel", "trip", "travel", "vacation", "holiday",
        "tour", "visa", "airport",
    )),
    ("Personal Care", (
        "salon", "haircut", "spa", "grooming", "cosmetic", "cosmetics", "soap",
        "shampoo", "barber", "parlour", "parlor",
    )),
    ("Gifts & Donations", (
        "gift", "gifts", "donation", "donations", "donate", "charity", "temple",
        "birthday gift", "wedding gift",
    )),
    ("Shopping", (
        "shirt", "tshirt", "t-shirt", "jeans", "clothes", "clothing", "shoes",
        "amazon", "flipkart", "myntra", "dress", "shopping", "electronics",
        "headphones", "earphones", "phone", "mobile", "laptop", "watch", "bag",
        "furniture", "meesho", "ajio", "footwear",
    )),
    ("Other", ("other", "misc", "miscellaneous")),
]

_CATEGORY_RES = [
    (cat, [re.compile(r"\b" + re.escape(k) + r"\b", re.I) for k in keys])
    for cat, keys in CATEGORY_KEYWORDS
]

# Words that must not be treated as a merchant/label in the short "Uber 250" form.
_SHORT_FORM_STOPWORDS = {
    "i", "we", "they", "he", "she", "it", "you", "my", "our", "the", "a", "an",
    "task", "tasks", "remind", "reminder", "lesson", "lessons", "level", "option",
    "question", "questions", "chapter", "unit", "day", "days", "week", "month",
    "minutes", "minute", "hours", "hour", "step", "page", "part", "item", "today",
    "tomorrow", "yesterday", "how", "what", "when", "where", "why", "who", "is",
    "are", "was", "were", "do", "does", "did", "can", "could", "will", "would",
    "should", "call", "meet", "buy", "pay", "spend", "give", "go", "come", "add",
    "delete", "complete", "done", "mark", "show", "list", "summary", "progress",
    "score", "points", "rupees", "rs", "inr", "only", "around", "about", "please",
    "voice", "time", "times", "set", "start", "begin", "next", "last", "this",
}

_EXPENSE_VERBS = re.compile(
    r"\b(?:spent|spend|paid|pay|bought|buy|purchased|purchase|cost|costs|charged|"
    r"expense|expenses|kharch\w*|khareed\w*|khareeda|diya|diye|bhara|bhare|had|ate|ordered)\b",
    re.I,
)

_STRICT_SPEND_VERB = re.compile(
    r"\b(?:spent|spend|paid|pay|bought|buy|purchased|purchase|cost|costs|charged|"
    r"kharch\w*|khareed\w*|khareeda|diya|diye|bhara|bhare)\b",
    re.I,
)

_HELP_WORDS = re.compile(r"\b(?:help|how much|what|which|where|when|why|who|does|do|did|should|can|could|would|is|are)\b", re.I)

_WEEKDAYS = {
    "monday": 0, "mon": 0, "tuesday": 1, "tue": 1, "tues": 1, "wednesday": 2,
    "wed": 2, "thursday": 3, "thu": 3, "thur": 3, "thurs": 3, "friday": 4,
    "fri": 4, "saturday": 5, "sat": 5, "sunday": 6, "sun": 6,
}
_FULL_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10,
    "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
_NUMBER_WORDS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "fifteen": 15,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
}

_MONTH_PATTERN = "|".join(sorted(_MONTHS, key=len, reverse=True))
_WEEKDAY_PATTERN = "|".join(_FULL_WEEKDAYS)

# ──────────────────────────────────────────────────────────────────────
# Small helpers
# ──────────────────────────────────────────────────────────────────────


def normalize(text: str | None) -> str:
    s = (text or "").replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    return re.sub(r"\s+", " ", s).strip()


def clean_text(text: str) -> str:
    """Collapse whitespace and drop stray punctuation left after stripping spans."""
    s = re.sub(r"\s+", " ", text).strip()
    s = re.sub(r"^[\s,;:\-–—]+|[\s,;:\-–—]+$", "", s)
    return s


def title_case_first(s: str) -> str:
    s = s.strip()
    if not s:
        return s
    # keep acronyms/words as typed, only capitalise the first character
    return s[0].upper() + s[1:]


def guess_category(text: str | None) -> str | None:
    """Return the first matching category for `text`, or None."""
    if not text:
        return None
    for cat, patterns in _CATEGORY_RES:
        for p in patterns:
            if p.search(text):
                return cat
    return None


def _word_boundary_contains(text: str, keyword: str) -> bool:
    return bool(re.search(r"\b" + re.escape(keyword) + r"\b", text, re.I))


# ──────────────────────────────────────────────────────────────────────
# Amount parsing
# ──────────────────────────────────────────────────────────────────────

_CUR_PRE = r"(?:₹|rs\.?|inr|rupees?)\s*"
_CUR_POST = r"\s*(?:rupees?|rs\.?|inr|₹|bucks)\b"
_K_SUFFIX = r"\s*(?P<k>k|thousand)\b"
_NUM = r"(?P<num>\d[\d,]*(?:\.\d+)?)"

_AMOUNT_PATTERNS: list[re.Pattern[str]] = [
    # ₹200 / Rs. 1,250 / INR 500 / rupees 300 / 1.5k
    re.compile(r"(?:₹|rs\.?|inr)\s*" + _NUM + r"\s*(?P<k>k|thousand)?\b", re.I),
    re.compile(r"\brupees?\s+" + _NUM + r"\s*(?P<k>k|thousand)?\b", re.I),
    # 200 rupees / 200rs / 1.5k rupees / 200/-
    re.compile(_NUM + r"\s*(?P<k>k|thousand)?\s*(?:rupees?|rs\.?|inr|₹)(?!\w)", re.I),
    re.compile(_NUM + r"\s*(?P<k>k|thousand)?\s*/-", re.I),
    # spent 200 / paid 1.2k / bought for 499 / cost 300
    re.compile(
        r"\b(?:spent|spend|paid|pay|bought|buy|purchased|purchase|cost|costs|"
        r"charged|expense[sd]?|kharch\w*|khareed\w*|diya|diye|bhara|bhare)\s+"
        r"(?:of\s+|around\s+|about\s+|nearly\s+|almost\s+|only\s+|just\s+|like\s+|for\s+)?"
        + _NUM + r"\s*(?P<k>k|thousand)?\b",
        re.I,
    ),
    # 1.5k on food (number with k, even without a verb)
    re.compile(_NUM + _K_SUFFIX, re.I),
    # 200 on food / 200 for lunch
    re.compile(r"(?:^|\s)" + _NUM + r"\s*(?P<k>k|thousand)?\s*(?:on|for|towards)\s+[a-z]", re.I),
]

_SHORT_FORM = re.compile(
    r"^(?P<label>[a-zA-Z][a-zA-Z&' .-]{0,40}?)\s*[:\-–]?\s*"
    r"(?:₹|rs\.?|inr)?\s*" + _NUM + r"\s*(?P<k>k|thousand)?\s*(?:rupees?|rs\.?|inr|/-)?\s*$",
    re.I,
)


@dataclass
class AmountMatch:
    paise: int
    label: str | None
    cleaned: str
    short_form: bool = False


def _to_paise(num: str, k: str | None) -> int | None:
    try:
        value = Decimal(num.replace(",", ""))
    except (InvalidOperation, ValueError):
        return None
    if k:
        value *= 1000
    paise = int(round(value * 100))
    if paise <= 0 or paise > 10_00_00_000 * 100:  # ignore absurd amounts (> ₹10 crore)
        return None
    return paise


def _strip_amount(text: str, span: tuple[int, int]) -> str:
    cleaned = (text[: span[0]] + " " + text[span[1]:])
    return clean_text(cleaned)


def extract_amount(text: str) -> AmountMatch | None:
    """Find the first money amount in a message.

    Returns the amount in paise plus the text with the amount phrase removed
    (useful for deriving a label or task title).
    """
    s = normalize(text)

    # Short form: "Uber 250", "lunch 120", "chai 20" — checked last, and only
    # when the message looks like a bare "label amount" phrase.
    for pattern in _AMOUNT_PATTERNS:
        m = pattern.search(s)
        if not m:
            continue
        # The "1.5k" shortcut needs the k suffix (already guaranteed by pattern).
        num = m.group("num")
        k = m.groupdict().get("k")
        paise = _to_paise(num, k)
        if paise is None:
            continue
        cleaned = _strip_amount(s, m.span())
        return AmountMatch(paise=paise, label=None, cleaned=cleaned)

    s_short = re.sub(r"\s+\b(?:today|yesterday|tonight|day before yesterday)\b\s*$", "", s, flags=re.I).strip()
    m = _SHORT_FORM.match(s_short)
    if m and "?" not in s_short and not _HELP_WORDS.search(s_short):
        label = clean_text(m.group("label"))
        first_word = label.split(" ")[0].lower() if label else ""
        words = label.split()
        if (
            label
            and first_word not in _SHORT_FORM_STOPWORDS
            and len(words) <= 4
            and len(s_short.split()) <= 6
            and not _EXPENSE_VERBS.search(label)
        ):
            paise = _to_paise(m.group("num"), m.groupdict().get("k"))
            if paise is not None and paise >= 1000:  # at least ₹10, avoids "option 2" noise
                return AmountMatch(paise=paise, label=label, cleaned="", short_form=True)
    return None


# ──────────────────────────────────────────────────────────────────────
# Dates for expenses & period queries
# ──────────────────────────────────────────────────────────────────────

_SPENT_ON_RE = re.compile(
    r"\s*\b(?:on|for|towards|at|to)\b\s+(?P<label>[a-zA-Z][a-zA-Z0-9 &'/-]{1,60})", re.I
)
_DATE_NOISE = re.compile(
    r"\b(?:today|yesterday|tonight|tomorrow|tmrw|day before yesterday|"
    r"last night|this morning|this evening|in the morning|in the evening|"
    r"just now|right now|only|itself|also)\b",
    re.I,
)


def _extract_label(text: str, amount_cleaned: str) -> str:
    """Pull out the 'on/for X' phrase used to describe an expense."""
    # Prefer a label from the text after removing the amount, so "₹200 on food"
    # doesn't lose its "on" to the amount pattern.
    m = _SPENT_ON_RE.search(" " + amount_cleaned)
    if not m:
        return ""
    label = m.group("label")
    label = _DATE_NOISE.sub(" ", label)
    # strip explicit dates like "on 20 Dec", "on the 5th", "on 20/12"
    label = re.sub(rf"\b(?:on|of|last)\s+(?:the\s+)?(?:\d{{1,2}}\s*(?:st|nd|rd|th)?\s*(?:of\s+)?(?:{_MONTH_PATTERN})?|(?:{_MONTH_PATTERN})\s+\d{{1,2}}(?:st|nd|rd|th)?|\d{{1,2}}[/-]\d{{1,2}}(?:[/-]\d{{2,4}})?)\b", " ", label, flags=re.I)
    # cut at punctuation / trailing filler
    label = re.split(r"[.,!?;]|\b(?:and|but|because|so i|please|pls)\b", label, maxsplit=1, flags=re.I)[0]
    return clean_text(label).strip(" -").lower()


def parse_date_ref(text: str, today: date) -> date:
    """Find the day an expense happened on (default: today)."""
    s = normalize(text).lower()
    if re.search(r"\bday before yesterday\b", s):
        return today - timedelta(days=2)
    if re.search(r"\byesterday\b|\blast night\b", s):
        return today - timedelta(days=1)
    # "on 20 Dec" / "20 december" / "on 20/12" / "on 20-12-2026"
    m = re.search(rf"\b(\d{{1,2}})\s*(?:st|nd|rd|th)?\s+(?:of\s+)?({_MONTH_PATTERN})\b", s, re.I)
    if m:
        return _safe_date(today.year, _MONTHS[m.group(2).lower()], int(m.group(1)), today)
    m = re.search(rf"\b({_MONTH_PATTERN})\s+(\d{{1,2}})\s*(?:st|nd|rd|th)?\b", s, re.I)
    if m:
        return _safe_date(today.year, _MONTHS[m.group(1).lower()], int(m.group(2)), today)
    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b", s)
    if m:
        day, month = int(m.group(1)), int(m.group(2))
        year = today.year
        if m.group(3):
            y = int(m.group(3))
            year = y + 2000 if y < 100 else y
        d = _safe_date(year, month, day, today)
        if d > today:
            d = _safe_date(year - 1, month, day, today)
        return d
    m = re.search(rf"\b(?:on|last)\s+({'|'.join(_FULL_WEEKDAYS)})\b", s)
    if m:
        target = _WEEKDAYS[m.group(1)]
        days_since = (today.weekday() - target) % 7
        return today - timedelta(days=days_since)
    return today


def _safe_date(year: int, month: int, day: int, today: date) -> date:
    """Build a valid date; for dates without a year that fall in the future, roll back a year."""
    for y in (year, year - 1):
        try:
            d = date(y, month, day)
        except ValueError:
            continue
        if y == year and d > today and year == today.year:
            continue
        return d
    return today


# ──────────────────────────────────────────────────────────────────────
# Expense add / query
# ──────────────────────────────────────────────────────────────────────


@dataclass
class ExpenseParse:
    amount_paise: int | None
    category: str
    note: str
    spent_on: date
    needs_amount: bool = False


def looks_like_expense_add(text: str) -> bool:
    s = normalize(text)
    if not s:
        return False
    if _STRICT_SPEND_VERB.search(s):
        return True
    if re.search(r"(?:₹|rs\.?|inr)\s*\d", s, re.I):
        return True
    if re.match(r"^\d[\d,.]*\s*(?:rupees?|rs\.?|inr|k\b)\b", s, re.I):
        return True
    return False


def parse_expense_add(text: str, today: date) -> ExpenseParse | None:
    """Parse "I spent ₹200 on food today" style messages."""
    s = normalize(text)
    if not s:
        return None
    if re.search(r"\bhow much\b|\bhow many\b", s, re.I) and not extract_amount(s):
        return None
    match = extract_amount(s)
    verb = bool(_EXPENSE_VERBS.search(s))

    # "I bought vegetables for 250" / "I had lunch for 200": amount introduced
    # by "for" after a spending verb, without a currency marker.
    if match is None and verb:
        m2 = re.search(
            r"\bfor\s+(?:₹|rs\.?|inr)?\s*(\d[\d,]*(?:\.\d+)?)\s*(k|thousand)?\b"
            r"(?!\s*(?:minutes?|mins?|hours?|hrs?|days?|weeks?|months?|years?|people|persons|times|seconds?))",
            s, re.I,
        )
        if m2:
            paise = _to_paise(m2.group(1), m2.group(2))
            if paise is not None:
                # remove only the number so "for" survives for label extraction
                num_span = m2.span(1)
                cleaned = clean_text(s[: num_span[0]] + " " + s[num_span[1]:])
                match = AmountMatch(paise=paise, label=None, cleaned=cleaned)

    if match is None:
        if not _STRICT_SPEND_VERB.search(s):
            return None
        # "spent on food" (no amount yet) → ask for the amount. A bare "pay/buy/cost"
        # without "on <thing>" ("I want to pay the bill", "add task pay bill") isn't an expense yet.
        orphan = _SPENT_ON_RE.search(" " + re.sub(_EXPENSE_VERBS, " ", s))
        past_verb = re.search(
            r"\b(?:spent|spend|paid|bought|purchased|kharch\w*|khareed\w*|khareeda|diya|diye|bhara|bhare)\b", s, re.I
        )
        if not orphan and not past_verb:
            return None
        label = ""
        if orphan:
            label = clean_text(_DATE_NOISE.sub(" ", orphan.group("label"))).lower()
        category = guess_category(label) or "Other"
        return ExpenseParse(
            amount_paise=None, category=category, note=label, spent_on=parse_date_ref(s, today),
            needs_amount=True,
        )

    if not verb and not match.short_form:
        # Amount present without a spending verb: accept only clear forms like
        # "₹200 on food" or "200 for lunch"; otherwise it's probably not an expense.
        if not re.search(r"(?:₹|rs\.?|inr|rupees?)", s, re.I) and not re.search(r"\b(?:on|for)\s+[a-z]", s, re.I):
            return None
        if re.match(r"^\s*(?:set|remind|add|task|lesson|level)\b", s, re.I):
            return None

    label = match.label or ""
    if not label:
        # derive the label from the remaining text (after removing the amount phrase)
        leftover = match.cleaned
        label = _extract_label(s, leftover)
    spent_on = parse_date_ref(s, today)
    category = guess_category(label) or guess_category(match.cleaned) or "Other"
    note = label
    if not note and category != "Other":
        # e.g. "Paid 500 electricity bill" → note "electricity bill"
        tmp = re.sub(r"^\s*(?:i|we)\s+", "", match.cleaned, flags=re.I)
        tmp = re.sub(r"\b(?:i|we|paid|pay|spent|spend|bought|purchased|had|ate|ordered|of|on|for|today|yesterday)\b", " ", tmp, flags=re.I)
        note = clean_text(tmp).lower()
    note = note[:120]
    return ExpenseParse(amount_paise=match.paise, category=category, note=note, spent_on=spent_on)


@dataclass
class ExpenseQuery:
    period: str  # today | yesterday | week | last_week | month | last_month
    category: str | None = None


_QUERY_TRIGGERS = re.compile(
    r"\b(?:how much|expenses?|spending|spends?|spent so far|kharcha?|kharch|total spend|total spent|"
    r"where did my money go|money spent|expense report)\b",
    re.I,
)

# The menu advertises queries like "on food this month" (no "spending"/"expenses" word).
_LEAD_CATEGORY_QUERY = re.compile(
    r"^(?:on|for)\s+([a-z][a-z &]*?)\s+(?:today|yesterday|this week|last week|this month|last month|weekly|monthly)$",
    re.I,
)


def parse_expense_query(text: str, today: date | None = None) -> ExpenseQuery | None:
    s = normalize(text)
    if not s or len(s) > 120:
        return None
    s_clean = s.strip(" ?!.")
    trigger = _QUERY_TRIGGERS.search(s)
    lead = _LEAD_CATEGORY_QUERY.match(s_clean)
    if not trigger and not lead:
        return None
    if lead and not trigger and guess_category(lead.group(1)) is None:
        # "on my way to work today" is a sentence, not a spending query.
        return None
    # Messages that are actually logging an expense ("I spent 200 on food") are not queries.
    has_amount = extract_amount(s) is not None
    asks_how_much = bool(re.search(r"\bhow much\b|\bwhat(?:'s| is| was| were)? my\b|\bshow\b|\blist\b|\bdisplay\b|\bcheck\b|\btotal\b|\bview\b", s, re.I))
    if has_amount and not asks_how_much:
        return None
    if re.search(r"\bremind\b|\btask\b|\blesson\b", s, re.I):
        return None

    period = "month"
    if re.search(r"\blast week\b", s, re.I):
        period = "last_week"
    elif re.search(r"\b(?:this |the )?week\b|\bweekly\b", s, re.I):
        period = "week"
    elif re.search(r"\blast month\b|\bprevious month\b", s, re.I):
        period = "last_month"
    elif re.search(r"\b(?:this |the |current )?month\b|\bmonthly\b", s, re.I):
        period = "month"
    elif re.search(r"\byesterday(?:'s)?\b", s, re.I):
        period = "yesterday"
    elif re.search(r"\btoday(?:'s)?\b", s, re.I):
        period = "today"

    category = None
    m = re.search(r"\b(?:on|for)\s+([a-z &]+?)(?:\s+(?:today|yesterday|this|last|week|month|so far)\b|$)", s, re.I)
    if m:
        category = guess_category(m.group(1))
    if category is None and not re.search(r"\b(?:expenses?|spending|kharcha?)\b", s):
        # "how much did I spend on food this month" → "on food" matched above;
        # for bare "how much did I spend on transport" the group is the whole tail.
        m2 = re.search(r"\b(?:on|for)\s+([a-z &]+)", s, re.I)
        if m2:
            category = guess_category(m2.group(1))
    return ExpenseQuery(period=period, category=category)


def resolve_period(period: str, today: date) -> tuple[date, date, str]:
    """Return (start, end, title) for a period keyword."""
    if period == "today":
        return today, today, "Today"
    if period == "yesterday":
        d = today - timedelta(days=1)
        return d, d, "Yesterday"
    if period == "week":
        return start_of_week(today), today, "This week"
    if period == "last_week":
        start = start_of_week(today) - timedelta(days=7)
        return start, start + timedelta(days=6), "Last week"
    if period == "last_month":
        first_this = start_of_month(today)
        end = first_this - timedelta(days=1)
        return start_of_month(end), end, "Last month"
    return start_of_month(today), today, "This month"


# ──────────────────────────────────────────────────────────────────────
# Date & time extraction for reminders / tasks
# ──────────────────────────────────────────────────────────────────────


@dataclass
class DateTimeParse:
    dt: datetime | None  # UTC
    has_time: bool = False
    has_day: bool = False
    recurrence: str = "none"
    cleaned: str = ""
    extra: dict = field(default_factory=dict)


def _local(today: date, hour: int, minute: int, tz_name: str) -> datetime:
    tz = get_tz(tz_name)
    return datetime.combine(today, time(hour, minute), tzinfo=tz).astimezone(get_tz("UTC"))


def _apply_daypart_meridiem(hour: int, daypart: str | None) -> tuple[int, bool]:
    """'at 7 in the evening' → 19:00. Returns (hour24, still_ambiguous)."""
    if daypart == "morning":
        if hour == 12:
            return 0, False
        return (hour if hour < 12 else hour), False
    if daypart in ("afternoon", "evening", "night", "tonight"):
        if hour == 12:
            return 12, False
        return (hour + 12 if hour < 12 else hour), False
    return hour, True


def extract_datetime(
    text: str,
    now_utc: datetime,
    tz_name: str = "Asia/Kolkata",
    *,
    default_when_none: bool = False,
    default_hour_if_day_only: int = 9,
) -> DateTimeParse:
    """Extract a due/reminder datetime from free text.

    Understands phrases like:
      tomorrow at 7 pm, tonight, in 30 minutes, on Monday at 9,
      next friday, on 25th, 25 Dec, 25/12, every day at 8 am,
      every monday at 9, next week, day after tomorrow, noon, evening.
    Returns a UTC datetime plus the text with date/time phrases removed.
    """
    from app.timeutil import ensure_utc

    now_utc = ensure_utc(now_utc)
    tz = get_tz(tz_name)
    now_local = now_utc.astimezone(tz)
    today = now_local.date()

    s = normalize(text)
    s = re.sub(r"[?.!]+$", "", s)
    cleaned = s
    recurrence = "none"
    has_time = False
    has_day = False
    daypart: str | None = None
    time_candidates: list[tuple[int, int, bool]] | None = None  # (h, m, ambiguous)
    day_date: date | None = None
    day_kind: str = "none"  # today | future_day | weekday | none
    relative_delta: timedelta | None = None
    explicit_recurrence_text = ""

    def cut(pattern: str | re.Pattern[str], count: int = 1, flags: int = re.I) -> re.Match[str] | None:
        nonlocal cleaned
        m = re.search(pattern, cleaned, flags)
        if m:
            cleaned = cleaned[: m.start()] + " " + cleaned[m.end():]
            cleaned = re.sub(r"\s+", " ", cleaned)
            return m
        return None

    # 1) Recurrence ─────────────────────────────────────────────────────
    m = cut(r"\b(?:every\s+single\s+day|every\s*day|each\s+day|daily)\b")
    if m:
        recurrence = "daily"
        explicit_recurrence_text = m.group(0)
    if recurrence == "none":
        m = cut(r"\b(?:every\s+week|each\s+week|weekly)\b")
        if m:
            recurrence = "weekly"
    if recurrence == "none":
        m = cut(r"\b(?:every\s+month|each\s+month|monthly)\b")
        if m:
            recurrence = "monthly"
    if recurrence == "none":
        m = cut(r"\b(?:every|each)\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b")
        if m:
            recurrence = "weekly"
            has_day = True
            target = _WEEKDAYS[m.group(1).lower()]
            delta = (target - today.weekday()) % 7
            day_date = today + timedelta(days=delta)
            day_kind = "weekday"
    if recurrence == "none":
        m = cut(r"\b(?:every|each)\s+(morning|afternoon|evening|night)\b")
        if m:
            recurrence = "daily"
            daypart = m.group(1)
    if recurrence == "daily" or recurrence == "weekly":
        # "every morning at 7" leaves "at 7" to be parsed as time below
        if re.search(r"\b(?:every|each)\s+(morning|afternoon|evening|night)\b", cleaned, re.I):
            m2 = re.search(r"\b(?:every|each)\s+(morning|afternoon|evening|night)\b", cleaned, re.I)
            if m2:
                if daypart is None:
                    daypart = m2.group(1)
                cleaned = cleaned[: m2.start()] + " " + cleaned[m2.end():]

    # 2) Relative offset: "in 30 minutes", "in 2 hours", "in 3 days", "in a week"
    m = cut(
        r"\bin\s+(\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty|thirty|forty|fifty|sixty)\s*"
        r"(minutes?|mins?|hours?|hrs?|days?|weeks?|months?)\b"
    )
    if m:
        raw_n = m.group(1).lower()
        n = int(raw_n) if raw_n.isdigit() else _NUMBER_WORDS.get(raw_n, 1)
        unit = m.group(2).lower()
        if unit.startswith("min"):
            relative_delta = timedelta(minutes=n)
        elif unit.startswith("h"):
            relative_delta = timedelta(hours=n)
        elif unit.startswith("day"):
            relative_delta = timedelta(days=n)
        elif unit.startswith("week"):
            relative_delta = timedelta(weeks=n)
        else:
            relative_delta = timedelta(days=30 * n)
        has_time = True
        has_day = True
    if relative_delta is None:
        m = cut(r"\bin\s+half\s+an?\s+hour\b")
        if m:
            relative_delta = timedelta(minutes=30)
            has_time = True
            has_day = True

    # 3) Daypart words (kept as `daypart` for time resolution)
    today_dp = re.search(r"\b(tonight)\b", cleaned, re.I)
    if today_dp and not has_day and relative_delta is None:
        has_day = True
        day_date = today
        day_kind = "today"
        daypart = "tonight"
        cleaned = cleaned[: today_dp.start()] + " " + cleaned[today_dp.end():]

    if daypart is None:
        dp_re = re.compile(r"\b(noon|midnight|morning|afternoon|evening|night)\b", re.I)
        dp_matches = list(dp_re.finditer(cleaned))
        # "good morning" / "every night" style leftovers shouldn't set a time for tasks;
        # daypart only applies when the text also has a scheduling intent context.
        if dp_matches and not has_time:
            daypart = dp_matches[-1].group(1).lower()
            # "tomorrow morning" → drop the word; keep a single time anchor
            for mm in reversed(dp_matches):
                cleaned = cleaned[: mm.start()] + " " + cleaned[mm.end():]

    # 4) Explicit clock times ──────────────────────────────────────────
    if not has_time:
        # 4a) hour with am/pm, e.g. "7 pm", "7:30pm", "at 9 a.m."
        m = re.search(r"(?:\bat\b\s*|@\s*)?\b(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)(?!\w)", cleaned, re.I)
        if m:
            hour = int(m.group(1))
            minute = int(m.group(2) or 0)
            meridiem = m.group(3).lower().replace(".", "")
            if 1 <= hour <= 12 and minute < 60:
                hour24 = hour % 12 + (12 if meridiem == "pm" else 0)
                time_candidates = [(hour24, minute, False)]
                has_time = True
                cleaned = cleaned[: m.start()] + " " + cleaned[m.end():]
                cleaned = re.sub(r"\s+", " ", cleaned)

        # 4b) 24-hour with minutes, e.g. "at 18:30", "18:30"
        if not has_time:
            m = re.search(r"\b(\d{1,2}):(\d{2})\b", cleaned)
            if m:
                hour, minute = int(m.group(1)), int(m.group(2))
                if 0 <= hour <= 23 and minute < 60:
                    time_candidates = [(hour, minute, False)]
                    has_time = True
                    seg = cleaned[: m.start()] + " " + cleaned[m.end():]
                    cleaned = re.sub(r"\s+", " ", seg)

        # 4c) bare "at 7" / "at 7:30" — ambiguous AM/PM unless a daypart is present
        if not has_time:
            m = re.search(
                r"\bat\s+(\d{1,2})(?::(\d{2}))?\b(?!\s*(?:st|nd|rd|th|am|pm|a\.m|p\.m))",
                cleaned, re.I,
            )
            if m:
                hour, minute = int(m.group(1)), int(m.group(2) or 0)
                if 0 <= hour <= 23 and minute < 60:
                    if hour == 0 or hour > 12:
                        time_candidates = [(hour, minute, False)]
                    elif daypart in ("noon",):
                        time_candidates = [(12, 0, False)]
                    elif daypart == "midnight":
                        time_candidates = [(0, 0, False)]
                    elif hour == 12:
                        time_candidates = [(12, minute, True)]  # noon vs midnight
                    else:
                        h24, ambiguous = _apply_daypart_meridiem(hour, daypart)
                        if ambiguous:
                            time_candidates = [(hour, minute, True)]  # AM: hour, PM: hour+12
                        else:
                            time_candidates = [(h24, minute, False)]
                    has_time = True
                    seg = cleaned[: m.start()] + " " + cleaned[m.end():]
                    cleaned = re.sub(r"\s+", " ", seg)

    # A bare daypart without a clock time becomes a default time later.
    # 5) Calendar days ────────────────────────────────────────────────
    if relative_delta is None and not has_day:
        if cut(r"\bday\s+after\s+tomorrow\b"):
            day_date = today + timedelta(days=2)
            has_day = True
            day_kind = "future_day"
        elif cut(r"\btomorrow\b|\btmrw\b|\btomorow\b|\btomorrow's\b|\b2moro\b|\btmw\b"):
            day_date = today + timedelta(days=1)
            has_day = True
            day_kind = "future_day"
        elif cut(r"\btoday\b"):
            day_date = today
            has_day = True
            day_kind = "today"

    if relative_delta is None and not has_day:
        m = cut(r"\bnext\s+week\b")
        if m:
            day_date = today + timedelta(days=7)
            has_day = True
            day_kind = "future_day"
    if relative_delta is None and not has_day:
        m = cut(r"\bnext\s+month\b")
        if m:
            day_date = add_months(today, 1)
            has_day = True
            day_kind = "future_day"

    if relative_delta is None and not has_day:
        # Weekday names: full names anywhere, short forms only after a preposition.
        m = re.search(
            r"\b(?:(next|this|coming|on|by|before)\s+)?(" + _WEEKDAY_PATTERN + r"|mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)\b",
            cleaned, re.I,
        )
        if m:
            prefix = (m.group(1) or "").lower()
            name = m.group(2).lower()
            is_abbrev = name not in _FULL_WEEKDAYS
            # Avoid stripping ordinary words: abbreviations need a prefix, and
            # a weekday name that starts the sentence without any context and
            # is followed by a verb is left alone when there is no prefix.
            if not is_abbrev or prefix:
                target = _WEEKDAYS[name]
                delta = (target - today.weekday()) % 7
                if prefix == "next":
                    delta = delta if delta > 0 else 7
                day_date = today + timedelta(days=delta)
                has_day = True
                day_kind = "weekday"
                cleaned = cleaned[: m.start()] + " " + cleaned[m.end():]
                cleaned = re.sub(r"\s+", " ", cleaned)

    if relative_delta is None and not has_day:
        # Explicit dates: "on the 25th", "25 Dec", "Dec 25", "on 25/12(/2026)"
        m = re.search(r"\b(?:on|by|before|till|until)\s+(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)\b", cleaned, re.I)
        if not m:
            m = re.search(r"\bthe\s+(\d{1,2})(?:st|nd|rd|th)\s*(?:$|[,.!?]|\s+(?:at|on|by)\b)", cleaned, re.I)
        if m and 1 <= int(m.group(1)) <= 31:
            dnum = int(m.group(1))
            nm = _next_month_day(today, dnum)
            day_date = nm
            has_day = True
            day_kind = "future_day"
            cleaned = cleaned[: m.start()] + " " + cleaned[m.end():]
        else:
            m = re.search(rf"\b(?:on\s+)?(\d{{1,2}})\s*(?:st|nd|rd|th)?\s+(?:of\s+)?({_MONTH_PATTERN})\b", cleaned, re.I)
            if m:
                day_date, ok = _month_day_in_future(today, int(m.group(1)), _MONTHS[m.group(2).lower()])
                has_day, day_kind = True, "future_day"
                cleaned = cleaned[: m.start()] + " " + cleaned[m.end():]
            else:
                m = re.search(rf"\b(?:on\s+)?({_MONTH_PATTERN})\s+(\d{{1,2}})\s*(?:st|nd|rd|th)?\b", cleaned, re.I)
                if m:
                    day_date, ok = _month_day_in_future(today, int(m.group(2)), _MONTHS[m.group(1).lower()])
                    has_day, day_kind = True, "future_day"
                    cleaned = cleaned[: m.start()] + " " + cleaned[m.end():]
                else:
                    m = re.search(r"\b(?:on\s+)?(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b", cleaned)
                    if m:
                        dd, mm = int(m.group(1)), int(m.group(2))
                        if 1 <= dd <= 31 and 1 <= mm <= 12:
                            if m.group(3):
                                y = int(m.group(3))
                                y = y + 2000 if y < 100 else y
                                try:
                                    day_date = date(y, mm, dd)
                                except ValueError:
                                    day_date = None
                            else:
                                day_date, _ = _month_day_in_future(today, dd, mm)
                            has_day = True
                            day_kind = "future_day"
                            cleaned = cleaned[: m.start()] + " " + cleaned[m.end():]

    # 6) Resolve to a concrete instant ────────────────────────────────
    dt_utc: datetime | None = None
    if relative_delta is not None:
        dt_utc = (now_local + relative_delta).replace(second=0, microsecond=0).astimezone(get_tz("UTC"))
    elif time_candidates is not None:
        # expand ambiguous "at 7" into AM and PM candidates
        expanded: list[tuple[int, int]] = []
        for h, mnt, amb in time_candidates:
            if amb:
                if h == 12:
                    expanded.extend([(12, mnt), (0, mnt)])
                else:
                    expanded.extend([(h, mnt), (h + 12, mnt)])
            else:
                expanded.append((h, mnt))
        tz2 = tz

        def cand(d: date) -> list[datetime]:
            out = [datetime.combine(d, time(h % 24, mnt), tzinfo=tz2).astimezone(get_tz("UTC")) for h, mnt in expanded]
            return sorted(out)

        if day_date is not None:
            opts = cand(day_date)
            future = [o for o in opts if o > now_utc]
            if future:
                dt_utc = future[0]
            elif day_kind == "today":
                dt_utc = cand(day_date + timedelta(days=1))[0]
            elif day_kind == "weekday" and recurrence == "weekly":
                dt_utc = cand(day_date + timedelta(days=7))[0]
            elif day_kind == "weekday":
                dt_utc = cand(day_date + timedelta(days=7))[0]
            else:
                dt_utc = opts[0]
        else:
            opts = cand(today) + cand(today + timedelta(days=1))
            future = [o for o in opts if o > now_utc]
            dt_utc = future[0] if future else opts[-1]
    elif daypart is not None:
        hours = {"morning": 9, "afternoon": 15, "evening": 18, "night": 20, "noon": 12, "midnight": 0}
        hr = hours.get(daypart, 9)
        if day_date is not None:
            candidate = datetime.combine(day_date, time(hr, 0), tzinfo=tz).astimezone(get_tz("UTC"))
            dt_utc = candidate
        else:
            c1 = datetime.combine(today, time(hr, 0), tzinfo=tz).astimezone(get_tz("UTC"))
            c2 = datetime.combine(today + timedelta(days=1), time(hr, 0), tzinfo=tz).astimezone(get_tz("UTC"))
            dt_utc = c1 if c1 > now_utc else c2
        has_time = False  # it's an implicit time
    elif day_date is not None:
        # A day was given with no time → morning default
        hr = default_hour_if_day_only
        dt_utc = datetime.combine(day_date, time(hr, 0), tzinfo=tz).astimezone(get_tz("UTC"))
        if dt_utc <= now_utc and day_kind == "today":
            dt_utc = datetime.combine(day_date + timedelta(days=1), time(hr, 0), tzinfo=tz).astimezone(get_tz("UTC"))
        has_time = False
    elif default_when_none:
        # No date/time at all → today 8 pm if still ahead, else tomorrow 9 am.
        eight_pm = datetime.combine(today, time(20, 0), tzinfo=tz).astimezone(get_tz("UTC"))
        if eight_pm > now_utc:
            dt_utc = eight_pm
        else:
            dt_utc = datetime.combine(today + timedelta(days=1), time(9, 0), tzinfo=tz).astimezone(get_tz("UTC"))
        has_day = True

    cleaned = clean_text(cleaned)
    # drop dangling prepositions left behind by removed phrases
    while True:
        new_cleaned = re.sub(r"[\s,]+\b(?:at|on|by|in|for|of|the|to)\s*$", "", cleaned, flags=re.I).strip()
        if new_cleaned == cleaned:
            break
        cleaned = new_cleaned
    return DateTimeParse(
        dt=dt_utc, has_time=has_time, has_day=has_day, recurrence=recurrence, cleaned=cleaned,
        extra={"daypart": daypart},
    )


def _next_month_day(today: date, day_num: int) -> date:
    for offset in range(0, 13):
        d = add_months(today.replace(day=1), offset)
        try:
            cand = d.replace(day=day_num)
        except ValueError:
            continue
        if cand >= today:
            return cand
    return today


def _month_day_in_future(today: date, day_num: int, month: int) -> tuple[date, bool]:
    """Pick the next occurrence of day/month (this year, or next year if past)."""
    for year in (today.year, today.year + 1):
        try:
            cand = date(year, month, day_num)
        except ValueError:
            continue
        if cand >= today:
            return cand, True
    return today, False


# ──────────────────────────────────────────────────────────────────────
# Task intent parsing
# ──────────────────────────────────────────────────────────────────────

_REMIND_RE = re.compile(
    r"\b(?:remind\s+me(?:\s+(?:to|about|that|for))?|"
    r"set\s+(?:a\s+|an\s+)?reminder(?:\s+(?:to|for|about))?|"
    r"remember\s+to|don'?t\s+let\s+me\s+forget\s+to|ping\s+me\s+to|nudge\s+me\s+to)\s*",
    re.I,
)
_TASK_ADD_RE = re.compile(
    r"^(?:(?:please\s+)?(?:add|create|make|new|set)\s+(?:a\s+|an\s+|the\s+)?(?:task|todo|to-do|reminder)\s*(?:to\s+|for\s+)?[:#\-–]?\s*"
    r"|(?:task|todo|to-do)\s*[:#\-–]\s*"
    r"|add\s+to\s+(?:my\s+)?(?:task|todo|to-do)\s*(?:list)?\s*[:#\-–]?\s*)",
    re.I,
)
_LIST_RE = re.compile(
    r"\b(?:show|list|view|see|check|what(?:'s| is| are)?|my|pending|open|due|today'?s?|any)\b.*\b(?:tasks?|to-?dos?|reminders?)\b"
    r"|\b(?:tasks?|to-?dos?|reminders?)\s*(?:list|summary|today|pending|please)?\s*\??$",
    re.I,
)
_COMPLETE_RES = [
    re.compile(r"\b(?:mark|complete|finish|check\s*off|close)\s+(?:task\s*)?#?(\d+)\b", re.I),
    re.compile(r"\b(?:task\s*)?#?(\d+)\s+(?:is\s+|as\s+)?(?:done|completed|finished|complete)\b", re.I),
    re.compile(r"^\s*(?:done|completed|finished|✓|✔)\s*#?(\d+)\s*$", re.I),
    re.compile(r"^\s*#?(\d+)\s*(?:done|completed|✓|✔)\s*$", re.I),
    re.compile(r"\b(?:i(?:'ve| have)?\s+)?(?:did|finished|completed|done)\s+(?:task\s*)?#?(\d+)\b", re.I),
]
_DELETE_RES = [
    re.compile(r"\b(?:delete|cancel|remove|drop)\s+(?:task\s*|reminder\s*)?#?(\d+)\b", re.I),
]
_DELETE_LAST_RE = re.compile(
    r"\b(?:delete|cancel|remove|undo)\s+(?:my\s+)?(?:last|latest|most recent|previous)\s+"
    r"(expense|spending|transaction|task|reminder)\b",
    re.I,
)
# "Remove that 200 on food today" / "delete 200 rupees food" / "remove 200 on food"
# → undo the matching-looking last expense. Bare numbers ("delete 1") stay task commands.
_DELETE_NAMED_EXPENSE_RE = re.compile(
    r"^\s*(?:please\s+)?(?:delete|cancel|remove|undo)\s+(?:"
    r"(?:that|this|the|my)\s+(?:(?:₹|rs\.?|inr)\s*)?\d[\d,]*(?:\.\d+)?\s*"
    r"(?:k\b|rupees?|rs\.?|inr)?(?:\s*(?:on|for|of|towards|spent\s+on)?\s*[a-z][a-z&\s]{0,30}?)?"
    r"(?:\s+(?:today|yesterday|this\s+(?:week|month)))?"
    r"|(?:(?:₹|rs\.?|inr)\s*)?\d[\d,]*(?:\.\d+)?\s*(?:k\b|rupees?|rs\.?|inr)\b"
    r"(?:\s+(?:(?:on|for|of|towards|spent\s+on)\s+)?[a-z][a-z&\s]{0,30}?)?"
    r"(?:\s+(?:today|yesterday|this\s+(?:week|month)))?"
    r"|(?:(?:₹|rs\.?|inr)\s*)?\d[\d,]*(?:\.\d+)?\s*(?:on|for|of|towards|spent\s+on)\s+"
    r"[a-z][a-z&\s]{0,30}?(?:\s+(?:today|yesterday|this\s+(?:week|month)))?"
    r")\s*[.!?]*$",
    re.I,
)
# Bare "remove it" / "undo" → remove the last logged expense, or the last task if none.
_DELETE_IT_RE = re.compile(
    r"^\s*(?:please\s+)?(?:(?:delete|remove|undo|cancel)\s+(?:it|that|this|that one|this one|the last one|last one)"
    r"(?:\s+please)?|undo)[\s.!?]*$",
    re.I,
)


@dataclass
class TaskParse:
    title: str
    dt: datetime | None
    recurrence: str
    has_time: bool
    has_day: bool


def is_reminder_message(text: str) -> bool:
    return bool(_REMIND_RE.match(normalize(text)))


def parse_reminder(text: str, now_utc: datetime, tz_name: str) -> TaskParse | None:
    """Parse "remind me to call mom tomorrow at 7 pm" (or the reversed order)."""
    s = normalize(text)
    m = _REMIND_RE.match(s)
    if not m:
        return None
    body = s[m.end():].strip()
    # "remind me" with nothing else, or followed by a question → not a task
    if not body or re.match(r"^(?:what|when|how|why|who|which)\b.*\?$", body, re.I):
        return None
    parsed = extract_datetime(body, now_utc, tz_name)
    title = parsed.cleaned
    title = re.sub(r"^(?:to|about|that|for|of)\s+", "", title, flags=re.I)
    title = re.sub(r"^(?:that\s+)?i\s+(?:have|need|must|should|want)\s+to\s+", "", title, flags=re.I)
    # strip filler words at the edges
    title = re.sub(r"^[\s,:;\-–]+|[\s,:;\-–]+$", "", title)
    title = re.sub(r"\b(?:please|pls|for me|ok|okay)\s*$", "", title, flags=re.I).strip(" ,.")
    if not title:
        return None
    title = title_case_first(title)
    title = title[0].upper() + title[1:] if title else title
    return TaskParse(
        title=title[:200], dt=parsed.dt, recurrence=parsed.recurrence,
        has_time=parsed.has_time, has_day=parsed.has_day,
    )


def parse_task_add(text: str, now_utc: datetime, tz_name: str) -> TaskParse | None:
    """Parse "add task pay electricity bill by Friday" / "task: buy milk"."""
    s = normalize(text)
    m = _TASK_ADD_RE.match(s)
    if not m:
        return None
    body = s[m.end():].strip()
    if not body:
        return None
    parsed = extract_datetime(body, now_utc, tz_name)
    title = parsed.cleaned
    title = re.sub(r"^(?:to|about|that|for)\s+", "", title, flags=re.I)
    title = re.sub(r"^[\s,:;\-–]+|[\s,:;\-–]+$", "", title)
    title = re.sub(r"\b(?:please|pls)\s*$", "", title, flags=re.I).strip(" ,.")
    if not title:
        return None
    title = title[0].upper() + title[1:]
    return TaskParse(
        title=title[:200], dt=parsed.dt, recurrence=parsed.recurrence,
        has_time=parsed.has_time, has_day=parsed.has_day,
    )


def parse_task_list(text: str) -> bool:
    s = normalize(text)
    if len(s) > 80:
        return False
    if _LIST_RE.search(s) and not re.search(r"\badd\b|\bremind\b|\bset\b|\bcreate\b", s, re.I):
        return True
    return bool(re.match(r"^(?:my\s+)?(?:tasks|todos|to-dos|reminders)\b[?.!]*$", s, re.I))


def parse_complete_index(text: str) -> int | None:
    s = normalize(text)
    for rx in _COMPLETE_RES:
        m = rx.search(s)
        if m:
            try:
                return int(m.group(1))
            except (ValueError, IndexError):
                return None
    return None


def parse_delete_index(text: str) -> int | None:
    s = normalize(text)
    for rx in _DELETE_RES:
        m = rx.search(s)
        if m:
            try:
                return int(m.group(1))
            except (ValueError, IndexError):
                return None
    return None


def parse_delete_last(text: str) -> str | None:
    s = normalize(text)
    m = _DELETE_LAST_RE.search(s)
    if m:
        word = m.group(1).lower()
        return "expense" if word in ("expense", "spending", "transaction") else "task"
    if _DELETE_NAMED_EXPENSE_RE.match(s):
        return "expense"
    if _DELETE_IT_RE.match(s):
        return "auto"
    return None


# ──────────────────────────────────────────────────────────────────────
# Level selection & small commands
# ──────────────────────────────────────────────────────────────────────

_LEVEL_WORDS: list[tuple[str, tuple[str, ...]]] = [
    ("beginner", ("beginner", "basic", "elementary", "a1", "a2", "starter")),
    ("intermediate", ("intermediate", "medium", "b1", "b2", "moderate")),
    ("advanced", ("advanced", "c1", "c2", "expert", "pro", "fluent")),
]
_LEVEL_DIGITS = {"1": "beginner", "2": "intermediate", "3": "advanced"}


def parse_level(text: str) -> str | None:
    s = normalize(text).lower().strip(" .!,")
    if s in _LEVEL_DIGITS:
        return _LEVEL_DIGITS[s]
    tokens = re.findall(r"[a-z0-9]+", s)
    if len(tokens) > 5:
        return None
    for level, words in _LEVEL_WORDS:
        if any(tok in words for tok in tokens):
            return level
    return None
