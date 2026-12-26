"""SAISH's brain: one text (or transcribed voice note) in, a helpful reply out.

Order of routing
----------------
1. Onboarding (choose level, then native language) for brand-new users.
2. Settings / small commands ("voice on", "call me Asha", "lesson time 7 am", "level beginner", "native language tamil", "settings").
3. A pending question from SAISH ("How much did it cost?") → amount.
4. Lesson controls (start, pause, skip, hint, review, report, progress, mistakes).
5. An active roleplay conversation (or "roleplay" to start/switch one).
6. Admin commands (expenses, tasks, day summary, greeting/menu).
7. If a lesson question is awaiting an answer → grade it.
8. Otherwise: LLM (if configured) or the built-in demo tutor.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import native as native_ai
from app.ai.curriculum import get_lesson, lesson_count
from app.ai.grammar_rules import check_grammar
from app.ai.llm import LLMClient
from app.ai.speech import SpeechService
from app.ai.tutor import (
    demo_tutor_reply,
    format_corrections_block,
    grade_choice,
    looks_like_unsupported_request,
    llm_understand,
)
from app.config import Settings
from app.models import LEVEL_LABELS, Plan, User
from app.notifier import is_bare_voice_request, wants_voice_reply
from app.services import english as english_svc
from app.services import expenses as expense_svc
from app.services import roleplay as roleplay_svc
from app.services import summary as summary_svc
from app.services import tasks as task_svc
from app.services.tanglish import is_tanglish, to_english
from app.services.parser import (
    clean_text,
    extract_amount,
    extract_datetime,
    normalize,
    parse_expense_add,
    parse_expense_query,
    parse_delete_last,
    parse_level,
    parse_reminder,
    parse_task_add,
    parse_task_list,
    resolve_period,
)
from app.timeutil import (
    format_date_relative,
    format_hhmm,
    format_money,
    local_now,
    local_today,
    parse_time_setting as _parse_time_setting,
    rupees_to_paise,
    utcnow,
)

log = logging.getLogger("saish.brain")


# ── Result type ────────────────────────────────────────────────────────


@dataclass
class BrainResult:
    replies: list[str]
    intent: str = "chat"
    voice: bool = False


@dataclass
class Turn:
    session: AsyncSession
    user: User
    text: str
    low: str
    voice: bool
    is_voice: bool
    now: datetime
    today: date
    now_local: datetime
    tz: str
    sym: str
    orig_text: str = ""
    orig_low: str = ""


# ── Small text patterns ────────────────────────────────────────────────

_GREET_RE = re.compile(
    r"^(?:hi+|hii+|hello+|hey+|namaste|namaskar|hola|yo|good\s+(?:morning|afternoon|evening|day)|morning|evening)"
    r"(?:\s+(?:saish|there|ji|dear))?[\s,!.]*$",
    re.I,
)
_MENU_WORDS = {
    "menu", "help", "what can you do", "commands", "options", "guide", "how do you work",
    "how to use this", "how to use you", "what all can you do", "features",
}
_THANKS_RE = re.compile(r"^(?:thanks|thank you|thank u|thnx|thanx|tysm|thank you so much|thanks a lot|dhanyavad|shukriya)\b[\s,!.]*(?:saish|so much|a lot)?[\s,!.]*$", re.I)

_VOICE_ON_RE = re.compile(
    r"\b(?:turn|switch|put)\s+on\s+(?:the\s+)?voice\b|\benable\s+voice\b|\bvoice\s+(?:replies|notes?)\s+on\b"
    r"|\bsend\s+(?:me\s+)?voice\s+(?:notes?|replies)\b|\bstart\s+voice\s+(?:replies|notes?|mode)\b"
    r"|\bvoice\s+mode\s+on\b|\bon\s+voice\s+(?:replies|notes?)\b",
)
_VOICE_OFF_RE = re.compile(
    r"\b(?:turn|switch|put)\s+off\s+(?:the\s+)?voice\b|\bdisable\s+voice\b|\bvoice\s+(?:replies|notes?)\s+off\b"
    r"|\bstop\s+(?:the\s+)?voice\s+(?:replies|notes?)\b|\bvoice\s+mode\s+off\b|\bno\s+voice\b|\boff\s+voice\b",
)
_NAME_RE = re.compile(
    r"^(?:call me|my name is|name is|(?:change|set|update)\s+(?:my\s+)?name(?:\s+to)?|change my name to)\s+"
    r"([A-Za-z][A-Za-z .'\-]{1,40})$",
    re.I,
)
_LESSON_TIME_RE = [
    re.compile(r"^(?:please\s+)?(?:change|set|update|move)?\s*(?:my\s+|the\s+)?(?:daily\s+)?(?:lesson|class|practice|study)\s*(?:time|reminder)?\s*(?:to|at|for|=|:)\s*(.+)$", re.I),
    re.compile(r"^(?:please\s+)?(?:send|deliver|drop)\s+(?:me\s+)?(?:my\s+|the\s+)?(?:daily\s+)?(?:lesson|class|practice)\s+(?:at|by)\s+(.+)$", re.I),
    re.compile(r"^(?:lesson|class|practice)\s+time\s+(.+)$", re.I),
]
_SUMMARY_TIME_RE = [
    re.compile(r"^(?:please\s+)?(?:change|set|update|move)?\s*(?:my\s+|the\s+)?(?:daily\s+|day\s+|night\s+)?(?:summary|wrap[\s\-]?up|report|recap)\s*(?:time|reminder)?\s*(?:to|at|for|=|:)\s*(.+)$", re.I),
    re.compile(r"^(?:please\s+)?(?:send|deliver|drop)\s+(?:me\s+)?(?:my\s+|the\s+)?(?:daily\s+|day\s+)?(?:summary|wrap[\s\-]?up|report|recap)\s+(?:at|by)\s+(.+)$", re.I),
    re.compile(r"^(?:summary|wrap[\s\-]?up|report)\s+time\s+(.+)$", re.I),
]
_SETTINGS_WORDS = {"settings", "my settings", "preferences", "profile", "my profile", "show settings", "config", "my account"}
_LEVEL_CHANGE_RE = [
    re.compile(r"^(?:please\s+)?(?:change|set|update|switch)\s+(?:my\s+)?(?:english\s+)?level\s*(?:to|as|=|:)?\s*(.+)$", re.I),
    re.compile(r"^(?:my\s+)?(?:english\s+)?level\s*(?:to|is|=|:)\s*(.+)$", re.I),
    re.compile(r"^level\s+(.+)$", re.I),
    re.compile(r"^i\s+am\s+(?:a\s+)?(beginner|basic|intermediate|advanced|fluent)$", re.I),
]

_PURE_LEVEL_WORDS = {
    "beginner", "intermediate", "advanced", "basic", "elementary", "medium", "moderate", "expert", "pro",
    "fluent", "a1", "a2", "b1", "b2", "c1", "c2", "starter", "i", "am", "im", "i'm", "a", "an", "my",
    "level", "is", "option", "choose", "pick", "start", "with", "please", "english", "set", "to", "me",
}

_HINT_RE = re.compile(r"^(?:can you\s+)?(?:give me\s+|give\s+|need\s+|i need\s+|any\s+|show me\s+)?(?:a\s+|an\s+|the\s+)?(?:hint|clue)(?:\s+please)?[.!?]*$", re.I)
_SKIP_WORDS = {"skip", "skip it", "skip this", "skip this one", "skip question", "skip please", "next", "next one", "next question", "next please", "pass", "pass this", "i don't know", "idk", "no idea"}
_PAUSE_WORDS = {
    "stop", "stop lesson", "stop the lesson", "end lesson", "end the lesson", "quit", "quit lesson",
    "pause", "pause lesson", "pause the lesson", "exit lesson", "finish lesson", "finish for now",
    "enough for now", "stop for now", "take a break", "break", "exit", "bye for now", "let's stop",
    "lets stop", "ok stop",
}
_START_WORDS = {
    "start", "start lesson", "start the lesson", "begin", "begin lesson", "daily lesson", "learn",
    "learn english", "teach me", "teach me english", "start english", "start practice", "practice",
    "english practice", "daily english", "resume", "continue", "resume lesson", "continue lesson",
    "lesson", "english lesson", "start my lesson", "start learning", "lets learn", "let's learn",
    "lets start", "let's start", "start today's lesson", "start today lesson", "today's lesson",
    "todays lesson", "start class", "new lesson", "next lesson", "lets do it", "let's do it",
}
_START_RE = re.compile(
    r"^(?:please\s+)?(?:start|begin|resume|continue|do|take|give me|i want to do|i wanna do|let'?s do)\s+"
    r"(?:my\s+|the\s+|today'?s\s+|a\s+|an\s+|new\s+|daily\s+|english\s+|quick\s+)*(?:lesson|practice|class|exercise|english|quiz|test|session)\b",
    re.I,
)
_LESSON_ASK_RE = re.compile(
    r"^(?:today\s+)?(?:do\s+i\s+have|have\s+(?:i|we)\s+(?:got\s+)?|is\s+there|any|today\s+have)\s+"
    r"(?:any\s+|a\s+|an\s+)?(?:english\s+)?(?:lesson|class|practice|test|quiz)"
    r"(?:\s+and\s+(?:practice|lesson|class))?(?:\s+today)?$",
    re.I,
)
_REVIEW_WORDS = {
    "review", "review mistakes", "mistake review", "mistakes review", "revise", "revise mistakes",
    "drill", "practice mistakes", "mistakes practice", "fix my mistakes", "review my mistakes",
    "revise my mistakes", "do review", "start review", "review please", "quiz me", "test me",
    "mistakes practice", "drill me",
}
_REVIEW_RE = re.compile(
    r"^(?:please\s+)?(?:start|do|let'?s do|give me|i want to do)?\s*(?:a\s+|my\s+|the\s+|quick\s+)?(?:mistake[s]?\s+)?(?:review|revision|drill)\b",
    re.I,
)
_MISTAKES_WORDS = {
    "mistakes", "my mistakes", "mistake notebook", "my mistake notebook", "errors", "my errors",
    "notebook", "show mistakes", "show my mistakes", "list mistakes", "mistake list", "mistakes list",
    "open mistakes", "my open mistakes",
}
_MISTAKES_RE = re.compile(r"^(?:show|list|view|see|open|check)\s+(?:me\s+)?(?:my\s+)?(?:open\s+)?(?:mistakes|errors)\b", re.I)
_PROGRESS_WORDS = {
    "progress", "my progress", "english progress", "show progress", "show my progress", "stats", "my stats",
    "performance", "how am i doing", "how am i progressing", "my level",
    "how is my english", "my english progress",
}
_PROGRESS_RE = re.compile(
    r"^(?:how\s+(?:am\s+i|is\s+my\s+(?:english|learning|progress))\s*(?:doing|going|progressing)?|(?:show|check|see|view)\s+(?:me\s+)?(?:my\s+)?(?:english\s+)?(?:progress|stats))\b",
    re.I,
)
# Speaking report ("report" / "speaking report") — its own command, separate from progress.
_REPORT_WORDS = {
    "report", "my report", "show report", "show my report", "latest report", "last report",
    "speaking report", "my speaking report", "show speaking report", "english report",
    "english speaking report", "speaking feedback", "my speaking feedback", "speaking review",
    "speech report", "show my speaking report",
}
_REPORT_RE = re.compile(
    r"^(?:(?:show|give|send|view|see|open|check)\s+)?(?:me\s+)?(?:my\s+|the\s+|latest\s+|last\s+)?"
    r"(?:(?:english|speaking|speech)\s+){1,2}(?:report|feedback|review|score)$"
    r"|^(?:(?:show|give|send|view|see|open|check)\s+)?(?:me\s+)?(?:my\s+|the\s+|latest\s+|last\s+)?report$",
    re.I,
)
_SUMMARY_WORDS = {
    "summary", "today's summary", "today summary", "daily summary", "day summary", "my summary",
    "wrap up", "wrapup", "wrap-up", "day wrap up", "day wrap-up", "recap", "daily recap",
    "how was my day", "summary of my day", "daily report", "today's report", "end of day summary",
}
_SUMMARY_RE = re.compile(
    r"^(?:show|give|send|what'?s)?\s*(?:me\s+)?(?:my\s+|today'?s\s+|daily\s+|day\s+)?(?:summary|wrap[\s\-]?up|recap)\b"
    r"|^(?:show|give|send|what'?s)?\s*(?:me\s+)?(?:my\s+|today'?s\s+|daily\s+|day\s+)(?:report)\b",
    re.I,
)

# Native-language preference ("native language tamil", "explain in hindi", ...).
_NATIVE_LANG_RES = [
    re.compile(r"^(?:please\s+)?(?:change|set|update|switch)\s+(?:my\s+|the\s+)?(?:native|explanation|preferred|first|mother)\s*language\s*(?:to|as|=|:)?\s*(.+)$", re.I),
    re.compile(r"^(?:my\s+|the\s+)?native\s+language\s*(?:is|to|=|:)\s*(.+)$", re.I),
    re.compile(r"^native\s+(?:language\s+)?(?:to|as|=|:)?\s*(.+)$", re.I),
    re.compile(r"^(?:explain|teach)\s+(?:me\s+)?in\s+(.+)$", re.I),
]

# Roleplay commands (tolerates common typos like "rolepaly" / "rolepay").
_ROLEPLAY_CMD_RE = re.compile(
    r"^(?:(?:start|begin|do|try|play|let'?s\s+(?:do|try|play|start))\s+)?(?:a\s+|the\s+)?"
    r"role?\s*-?\s*(?:play|paly|pay|plaay)(?:s)?(?:\s+(?:about\s+|with\s+)?(.+))?$",
    re.I,
)
_END_ROLEPLAY_RE = re.compile(
    r"^(?:end|stop|exit|quit|finish|cancel)\s+(?:the\s+|this\s+|my\s+)?role\s?-?play$"
    r"|^role\s?-?play\s+(?:end|stop|exit|quit|over)$",
    re.I,
)
# Things that are never roleplay turns: questions about SAISH, admin commands,
# Thanglish meta-chat and the like. They fall through to the normal router.
_ROLEPLAY_ESCAPE_RE = re.compile(
    r"^(?:please\s+)?(?:"
    r"what(?:'s| is) my name|what(?:'s| is) your name|who are you|what are you|what can you do|"
    r"what(?:'s| is)?\s*(?:happening|happen|wrong|up)|what happened|"
    r"(?:will|can|could|do)\s+you\s+(?:communicate|talk|reply|send|speak|understand)[^.!?]*voice[^.!?]*|"
    r"voice\s*(?:msg|msgs|message|messages|note|notes|repl(?:y|ies))[^.!?]*|"
    r"thanglish|tanglish|thanglish\s+la\b.*|tanglish\s+la\b.*|"
    r"(?:add|create|make|new|set)\s+(?:a\s+|an\s+|the\s+|my\s+)?(?:task|todo|to-do|reminder)\b.*|"
    r"remind\s+me\b.*|"
    r"(?:my|show|list|view|pending|today'?s?|all)\s+(?:tasks?|reminders?)\b.*|"
    r"(?:delete|remove|complete|done|finish)\s+(?:task\s*)?#?\d+\b.*|"
    r"(?:expenses?|spending)\b.*|"
    r"(?:menu|help|commands|settings|my settings|profile)\b.*"
    r")[\s.!?]*$",
    re.I,
)
# A confused learner during roleplay or a lesson question should get a hint, not a wrong-answer mark.
_CONFUSED_RE = re.compile(
    r"^(?:i\s+(?:don'?t|do not|dont|can'?t|cannot)\s+(?:understand|get\s+it|know|follow|get\s+what)[^.!?]*"
    r"|i(?:'m| am)\s+(?:confused|lost|stuck|not\s+able\s+to\s+understand)[^.!?]*"
    r"|(?:i\s+)?(?:don'?t|do not)\s+(?:understand|know)\s+(?:anything|what\s+to\s+(?:say|do|reply)|this|it)"
    r"|what\s+should\s+i\s+(?:say|reply|answer|write)[^.!?]*"
    r"|(?:i\s+have\s+)?no\s+idea(?:\s+what\s+to\s+(?:say|reply))?)$",
    re.I,
)
# A short apology / "I forgot" / "I'm not sure" / "wait" sent while a lesson
# question is waiting is not an answer. Give a hint and keep the question open
# instead of marking it wrong and moving on.
_NO_ANSWER_WORDS = frozenset({
    "i", "im", "i'm", "me", "my", "am", "it", "its", "it's", "this", "that", "the", "a", "an",
    "one", "to", "about", "on", "with", "for", "of", "and", "but", "so", "too", "very", "really",
    "just", "only", "now", "currently", "actually", "honestly", "totally", "completely", "bit",
    "little", "kind", "please", "pls", "plz", "ya", "yeah", "ok", "okay", "hmm", "um", "uh",
    "answer", "question", "word", "sentence", "right", "again", "example", "meaning",
    "sorry", "apologies", "apologize", "apologise", "apology", "bad", "oops",
    "forgot", "forget", "forgotten", "forgetting", "remember", "remembered", "recall", "recollect",
    "memory", "mind", "blank", "empty", "slipped", "slip",
    "don't", "dont", "do", "not", "didn't", "didnt", "did", "can't", "cant", "cannot", "couldn't",
    "couldnt", "could", "able", "unable", "know", "no", "idea", "clue", "guess",
    "understand", "understood", "get", "getting", "got", "follow", "catch", "caught",
    "confused", "stuck", "lost", "unsure", "sure", "difficult", "hard", "tough",
    "how", "what", "why", "should", "can", "you", "help", "explain", "tell", "say", "reply",
    "write", "type", "start", "begin", "solve", "give", "up", "wait", "hold", "let",
    "think", "thinking", "minute", "second", "moment", "need", "want",
})
_NO_ANSWER_TRIGGER_RE = re.compile(
    r"\b(?:sorry|apologies|apologize|apologise|apology|oops|my\s+bad|"
    r"forgot|forget|forgotten|forgetting|remember|remembered|recall|recollect|"
    r"blank|idea|clue|confused|stuck|lost|unsure|difficult|hard|tough|"
    r"understand|understood|thinking|help|give\s+up|"
    r"(?:don'?t|do\s+not|didn'?t|did\s+not|can'?t|cannot|can\s+not|couldn'?t|could\s+not|unable)\s+"
    r"(?:know|remember|understand|get|follow|answer|do)\b|"
    r"not\s+(?:sure|able|getting)|no\s+(?:idea|clue)|"
    r"tell\s+me\s+the\s+answer|give\s+me\s+the\s+answer|"
    r"wait|hold\s+on|one\s+(?:minute|second|moment)|let\s+me\s+think|"
    r"give\s+me\s+a\s+(?:minute|second|moment))\b",
    re.I,
)


def _looks_like_no_answer(text: str) -> bool:
    """True for short meta replies like "I currently forgot sorry about it" or "wait a minute"."""
    s = (text or "").strip().lower()
    if not s or len(s) > 120:
        return False
    words = re.findall(r"[a-z']+", s)
    if not (0 < len(words) <= 14):
        return False
    if any(w not in _NO_ANSWER_WORDS for w in words):
        return False
    return bool(_NO_ANSWER_TRIGGER_RE.search(s))


def _looks_like_real_answer(item: Any, raw: str) -> bool:
    """True when `raw` is an actual attempt at `item`, even if it sounds like an apology."""
    p = item.payload or {}
    low = (raw or "").strip().lower()
    if english_svc.answer_matches(item, raw):
        return True
    if item.kind == "fix":
        corrected = str(p.get("corrected", "")).strip().lower()
        original = str(p.get("original", "")).strip().lower()
        if corrected and corrected in low and (not original or original not in low):
            return True
    if item.kind in ("sentence", "speak"):
        target = str(p.get("target", "")).strip().lower()
        if target and re.search(rf"(?<![\w]){re.escape(target)}(?![\w])", low):
            return True
    if item.kind in ("grammar", "vocab") and p.get("options"):
        _, understood, _ = grade_choice(raw, str(p.get("answer", "A")).upper(), p.get("options", []), "")
        if understood:
            return True
    return False

# Daily-message mute / unmute (daily lesson drops + evening summaries only).
_QUIET_ON_RE = re.compile(
    r"^(?:please\s+)?(?:mute(?:\s+(?:me|it|daily|messages|all))?|quiet\s+mode|"
    r"(?:pause|stop|turn\s+off|disable|switch\s+off)\s+(?:the\s+)?(?:my\s+)?(?:daily\s+|scheduled\s+)?"
    r"(?:messages?|lesson\s+(?:drops?|messages?)|daily\s+lessons?|summar(?:y|ies)|nudges?|notifications?))"
    r"[\s.!?]*$",
    re.I,
)
_QUIET_OFF_RE = re.compile(
    r"^(?:please\s+)?(?:unmute(?:\s+(?:me|it|daily|messages|all))?|"
    r"(?:resume|start|turn\s+on|enable|switch\s+on|restart)\s+(?:the\s+)?(?:my\s+)?(?:daily\s+|scheduled\s+)?"
    r"(?:messages?|lesson\s+(?:drops?|messages?)|daily\s+lessons?|summar(?:y|ies)|nudges?|notifications?))"
    r"[\s.!?]*$",
    re.I,
)
# "Stop now I will practice in evening 8 pm" — a stop/pause word followed by anything.
_PAUSE_PREFIX_RE = re.compile(r"^(?:ok(?:ay)?\s+|please\s+)?(?:stop|pause|quit|exit)\b", re.I)
_EMPTY_PAUSE_RE = re.compile(
    r"^(?:ok(?:ay)?\s+|please\s+)?(?:stop|pause|quit|exit)\s+"
    r"(?:now|it|this|here|for\s+now|please|the\s+lesson|lesson|practice|studying|class|chat)(?:\s+(?:for\s+now|please|now))?$",
    re.I,
)
# Explicit "add a task" with nothing after it → ask what the task is.
_ADD_TASK_BARE_RE = re.compile(
    r"^(?:please\s+)?(?:add|create|make|new|set)\s+(?:a\s+|an\s+|the\s+|my\s+)?(?:task|todo|to-do|reminder)"
    r"(?:\s+please)?[\s.!?]*$",
    re.I,
)
# Questions about SAISH / the user that should never be graded as a lesson answer or roleplay turn.
_META_QUESTION_RE = re.compile(
    r"^(?:what(?:'s| is) my name|what(?:'s| is) your name|who are you|what are you|what can you do|"
    r"what(?:'s| is)?\s*(?:happening|happen|wrong|up)|what happened|"
    r"(?:will|can|could|do)\s+you\s+(?:communicate|talk|reply|send|speak|understand)[^.!?]*voice[^.!?]*|"
    r"voice\s*(?:msg|msgs|message|messages|note|notes|repl(?:y|ies))|"
    r"thanglish|tanglish)\b",
    re.I,
)

_COMPLETE_CMD_RE = re.compile(
    r"^(?:(?:please\s+|i(?:'ve| have)?\s+)?(?:mark|complete|finish|check\s*off|close|did|done|completed|finished)\s+"
    r"(?:task\s*)?#?(\d+)(?:\s+(?:as\s+)?(?:done|complete|completed|finished))?"
    r"|(?:task\s*)?#?(\d+)\s+(?:is\s+|as\s+)?(?:done|completed|finished|complete)"
    r"|(?:done|completed|finished|✓|✔)\s+(?:task\s*)?#?(\d+)"
    r"|#?(\d+)\s*(?:done|completed|✓|✔))[.!]*$",
    re.I,
)
_DELETE_TASK_CMD_RE = re.compile(
    r"^(?:please\s+)?(?:delete|cancel|remove|drop)\s+(?:task\s*|reminder\s*)?#?(\d+)(?:\s+(?:from\s+)?(?:my\s+)?(?:tasks?|list))?[.!]*$",
    re.I,
)
_QUESTION_START_RE = re.compile(
    r"^(?:what\s+(?:does|is|do)|what's\s+the\s+meaning|meaning\s+of|what\s+is\s+the\s+meaning|"
    r"how\s+(?:do\s+you|to)\s+pronounce|how\s+do\s+i\s+say|translate|explain|difference\s+between|"
    r"tell\s+me\s+the\s+meaning|define)\b",
    re.I,
)
# Clarifying questions about the waiting task itself ("Which one?", "What should
# I write?", "Can I use 'could'?") — not answers to be graded wrong.
_CLARIFY_RE = re.compile(
    r"^(?:"
    r"(?:which|what)\s+(?:one|answer|option|letter|question|number|word|sentence)\b.*|"
    r"what(?:\?+|$).*|"
    r"which(?:\?+|$).*|"
    r"huh+\??$|"
    r"what\s+(?:should|do)\s+i\s+(?:say|answer|write|reply|type|choose|pick|use|do)\b.*|"
    r"(?:which|what)\s+(?:should|do)\s+i\s+(?:choose|pick|use|say|answer|write|reply)\b.*|"
    r"what(?:'s| is)\s+(?:the\s+)?(?:answer|question|hint)\b.*|"
    r"how\s+(?:do|should|can|to)\s+(?:i\s+)?(?:say|answer|write|reply|type|translate|solve|do|use)\b.*|"
    r"(?:can|could|should|shall|do|does|did|is|are|will|would)\s+(?:i|we|you)\s+(?:use|say|write|answer|choose|pick|type|reply|mean)\b.*|"
    r"what\s+do\s+you\s+mean\b.*|"
    r"do\s+you\s+mean\b.*|"
    r"(?:is|am)\s+(?:it|this|that|i)\s+(?:correct|right|ok|okay)\b.*"
    r")",
    re.I,
)
# A bare reply to "How much did it cost?" — "250", "₹250", "1.5k", "250 only".
# (extract_amount deliberately ignores plain numbers like "level 2", so the
# pending-expense follow-up needs its own, stricter, whole-message check.)
_BARE_AMOUNT_RE = re.compile(
    r"^(?:₹|rs\.?|inr)?\s*(\d[\d,]*(?:\.\d{1,2})?)\s*(k)?\s*(?:rs\.?|rupees?|inr|only)?$", re.I
)


def _bare_amount(text: str) -> int | None:
    m = _BARE_AMOUNT_RE.match((text or "").strip())
    if not m:
        return None
    try:
        value = float(m.group(1).replace(",", ""))
    except ValueError:
        return None
    if m.group(2):
        value *= 1000
    paise = int(round(value * 100))
    return paise if 0 < paise <= 1_000_000_000 else None


def _is_greeting(text: str) -> bool:
    return bool(_GREET_RE.match(text.strip()))


def _is_pure_level(text: str) -> bool:
    s = normalize(text).strip(" .!,").lower()
    if s in ("1", "2", "3"):
        return True
    words = re.findall(r"[a-z0-9']+", s)
    return 0 < len(words) <= 5 and all(w in _PURE_LEVEL_WORDS for w in words)


def _resolve_llm_date(raw: Any, today: date) -> date:
    if raw is None:
        return today
    s = str(raw).strip().lower()
    if s in ("", "today", "now"):
        return today
    if s == "yesterday":
        return today - timedelta(days=1)
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return today


def _first_int(*groups: str | None) -> int | None:
    for g in groups:
        if g is not None:
            try:
                return int(g)
            except ValueError:
                continue
    return None


# ── The Brain ──────────────────────────────────────────────────────────


class Brain:
    def __init__(self, settings: Settings, llm: LLMClient | None = None, speech: SpeechService | None = None) -> None:
        self.settings = settings
        self.llm = llm
        self.speech = speech

    # ── Entry points ───────────────────────────────────────────────────

    async def transcribe_audio(self, audio: bytes, *, mime: str = "audio/ogg", filename: str = "voice.ogg") -> str | None:
        if self.speech is None or not self.speech.stt_available:
            return None
        return await self.speech.transcribe(audio, filename=filename, mime=mime)

    async def handle_text(
        self,
        session: AsyncSession,
        user: User,
        text: str,
        *,
        source: str = "whatsapp",
        is_voice: bool = False,
    ) -> BrainResult:
        text = clean_text(text or "")
        now = utcnow()
        tz = user.timezone or self.settings.default_tz
        today = local_today(tz, now)
        now_local = local_now(tz, now)
        # Voice notes are opt-in per message: reply by voice only when the user
        # asks for it ("give voice", "send a voice note", ...) or has turned on
        # the persistent `voice on` preference. Incoming voice notes and other
        # messages get normal text replies by default.
        voice = bool(user.voice_replies) or wants_voice_reply(text)
        if user.context is None:
            user.context = {}

        if not text:
            return BrainResult(
                ["I didn't catch any words there. You can type a message or send a voice note — say *menu* to see what I can do."],
                "empty", False,
            )

        # Tanglish (Tamil in Latin letters) is normalised to English for command routing.
        cmd_text = to_english(text) or text

        if user.onboarding_step != "done":
            return await self._handle_onboarding(session, user, text, now=now, today=today, now_local=now_local, tz=tz, voice=voice, is_voice=is_voice)

        t = Turn(
            session=session, user=user, text=cmd_text, low=normalize(cmd_text).lower(), voice=voice, is_voice=is_voice,
            now=now, today=today, now_local=now_local, tz=tz, sym=self.settings.currency_symbol,
            orig_text=text, orig_low=normalize(text).lower(),
        )
        res = await self._route(t)
        await session.flush()
        return res

    # ── Onboarding ─────────────────────────────────────────────────────

    def _language_picker_text(self) -> str:
        lines = [
            "*Which language do you think in?*",
            "",
            "I'll use it for quick explanations and the daily translation step — English stays the main focus.",
            "",
        ]
        for i, key in enumerate(native_ai.LANGUAGE_ORDER, start=1):
            native = native_ai.LANGUAGE_NATIVE.get(key, "")
            extra = f" — {native}" if key != "english" and native else ""
            lines.append(f"*{i})* {native_ai.LANGUAGE_LABELS[key]}{extra}")
        lines.append("")
        lines.append("Reply with a number or the language name (e.g. _tamil_). You can change it anytime in Settings.")
        return "\n".join(lines)

    def _onboarding_prompt(self, user: User) -> str:
        name = user.name.strip() if user.name else None
        hi = f"Hi {name}! 👋" if name else "Hi there! 👋"
        if user.onboarding_step == "native":
            return f"{hi} One quick thing before we start.\n\n" + self._language_picker_text()
        return (
            f"{hi} I'm *SAISH* — your English tutor and everyday life assistant on WhatsApp.\n\n"
            "Before we begin, which level describes your English today?\n\n"
            "*1)* Beginner — I know basic words and simple sentences\n"
            "*2)* Intermediate — I can manage conversations, but grammar trips me up\n"
            "*3)* Advanced — I'm fairly fluent and want polish\n\n"
            "Reply with *1, 2 or 3* (you can change it anytime with _level beginner_)."
        )

    async def _handle_onboarding(
        self, session: AsyncSession, user: User, text: str, *, now: datetime, today: date, now_local: datetime,
        tz: str, voice: bool, is_voice: bool,
    ) -> BrainResult:
        cmd = to_english(text) or text
        is_greeting_or_menu = (
            _is_greeting(text)
            or _is_greeting(cmd)
            or normalize(text).lower().strip(" ?!.") in _MENU_WORDS
            or normalize(cmd).lower().strip(" ?!.") in _MENU_WORDS
        )

        if user.onboarding_step == "native":
            raw = text.strip()
            lang = (
                native_ai.parse_language(raw)
                or native_ai.parse_language(cmd)
                or native_ai.parse_language(normalize(raw))
            )
            if lang is None and is_greeting_or_menu:
                return BrainResult([self._onboarding_prompt(user)], "onboarding", voice)
            skipped = lang is None and native_ai.is_skip_reply(cmd or raw)
            chosen = lang or (user.native_language or "english")
            user.native_language = chosen
            user.onboarding_step = "done"
            user.updated_at = utcnow()
            prefixed = [
                f"Got it — I'll use *{native_ai.label_for(chosen)}* for quick explanations and translation practice. "
                "You can change it anytime in Settings or with _native language tamil_."
            ]
            command_like = bool(re.search(
                r"\b(lesson|roleplay|review|progress|report|expense|spent|task|remind|start|menu|settings|hint|pause)\b",
                (cmd or raw).lower(),
            ))
            bare_language = bool(lang) and not command_like and len(raw) <= 24
            if bare_language or skipped:
                prefixed.append(self._menu_text(user))
                await session.flush()
                return BrainResult(prefixed, "onboarding", voice)
            # Unrecognised reply that looks like a real command/message: finish onboarding
            # with the current language and route it right away.
            t = Turn(
                session=session, user=user, text=cmd, low=normalize(cmd).lower(), voice=voice, is_voice=is_voice,
                now=now, today=today, now_local=now_local, tz=tz, sym=self.settings.currency_symbol,
                orig_text=text, orig_low=normalize(text).lower(),
            )
            res = await self._route(t)
            await session.flush()
            return BrainResult(prefixed + res.replies, res.intent, voice)

        # step == "level"
        level = parse_level(cmd) if len(text) <= 48 else None
        if level is None and is_greeting_or_menu:
            return BrainResult([self._onboarding_prompt(user)], "onboarding", voice)

        prefixed: list[str] = []
        if level is not None:
            user.level = level
            user.onboarding_step = "native"
            user.updated_at = utcnow()
            prefixed.append(
                f"Perfect — you're set to *{LEVEL_LABELS.get(level, level)}*. "
                "You can change it anytime with _level beginner_, _level intermediate_ or _level advanced_."
            )
            if _is_pure_level(text) or _is_pure_level(cmd):
                prefixed.append(self._onboarding_prompt(user))
                await session.flush()
                return BrainResult(prefixed, "onboarding", voice)
        else:
            # Unrecognised reply at the level step: keep the default level and move on to
            # the very first message so nothing the user typed is lost.
            user.onboarding_step = "done"
            user.updated_at = utcnow()
            prefixed.append(
                f"No worries — I've set your level to *{LEVEL_LABELS.get(user.level, user.level)}* for now. "
                "Say _level beginner_ or _level advanced_ anytime to change it."
            )

        t = Turn(
            session=session, user=user, text=cmd, low=normalize(cmd).lower(), voice=voice, is_voice=is_voice,
            now=now, today=today, now_local=now_local, tz=tz, sym=self.settings.currency_symbol,
            orig_text=text, orig_low=normalize(text).lower(),
        )
        res = await self._route(t)
        await session.flush()
        return BrainResult(prefixed + res.replies, res.intent, voice)

    # ── Router ─────────────────────────────────────────────────────────

    async def _route(self, t: Turn) -> BrainResult:
        res = await self._try_settings(t)
        if res is not None:
            return res
        res = await self._try_pending_expense(t)
        if res is not None:
            return res
        res = await self._try_lesson_control(t)
        if res is not None:
            return res
        res = await self._try_roleplay(t)
        if res is not None:
            return res
        # A jumble/translate answer that happens to look like a command
        # (e.g. "How much is this shirt?") must still be graded as the lesson answer.
        active = await english_svc.get_active_plan(t.session, t.user.id)
        if active is not None and active.awaiting_item_id:
            aw = await english_svc.get_item(t.session, active.awaiting_item_id)
            if (
                aw is not None and aw.status == "pending" and aw.kind in ("jumble", "translate")
                and english_svc.answer_matches(aw, (t.orig_text or t.text).strip())
            ):
                res = await self._try_answer(t)
                if res is not None:
                    return res
        res = await self._try_admin(t)
        if res is not None:
            return await self._with_waiting_note(t, res)
        res = await self._try_answer(t)
        if res is not None:
            return res
        res = await self._tutor(t)
        return res

    async def _waiting_note(self, t: Turn) -> str | None:
        plan = await english_svc.get_active_plan(t.session, t.user.id)
        if plan is None or not plan.awaiting_item_id:
            return None
        item = await english_svc.get_item(t.session, plan.awaiting_item_id)
        if item is None or item.status != "pending":
            return None
        return "📘 _Your lesson question is still waiting — reply with your answer, or say *skip* or *pause*._"

    async def _with_waiting_note(self, t: Turn, res: BrainResult) -> BrainResult:
        note = await self._waiting_note(t)
        if note:
            res.replies = list(res.replies) + [note]
        return res

    # ── Menu / settings helpers ────────────────────────────────────────

    def _menu_text(self, user: User, *, greeting: str | None = None) -> str:
        sym = self.settings.currency_symbol
        name = user.display_name
        head = f"{greeting}, {name}! 👋" if greeting else "Here's what I can do:"
        return (
            f"{head}\n\n"
            "*English*\n"
            "• _start lesson_ — today's SuperFluency practice (grammar → word order → translate → vocabulary → speaking)\n"
            "• _roleplay_ — a real-life conversation (café, interview, doctor, hotel…)\n"
            "• _report_ — your speaking report: fluency, grammar and vocabulary scores\n"
            "• _review_ — drill your past mistakes\n"
            "• _progress_ — streak, scores and words to revise\n"
            "• Or just chat with me in English — I'll gently correct slips and explain why.\n"
            "• _Thanglish is fine too_ — I'll understand it and reply in English.\n\n"
            "*Money*\n"
            f"• _I spent {sym}200 on food today_\n"
            "• _expenses today_ · _spending this week_ · _on food this month_\n\n"
            "*Tasks*\n"
            "• _remind me to call mom tomorrow at 7 pm_\n"
            "• _my tasks_ · _done 1_ · _delete 1_\n\n"
            "*Settings*\n"
            "• _level beginner_ · _voice on_ · _call me Asha_ · _settings_\n"
            "• _mute_ / _unmute_ — pause or resume the scheduled daily messages\n"
            "• Add _give voice_ to any message for a one-time voice note reply\n\n"
            "You can send a voice note for anything. What would you like to do?"
        )

    def _settings_text(self, user: User) -> str:
        voice = "On 🔊" if user.voice_replies else "Off"
        daily = "Paused 🔕" if (user.context or {}).get("quiet") else "On"
        return (
            "⚙️ *Your settings*\n"
            f"• Name: {user.display_name if user.name else '_not set_'}\n"
            f"• Level: {LEVEL_LABELS.get(user.level, user.level)}\n"
            f"• Native language: {native_ai.label_for(user.native_language)}\n"
            f"• Voice replies: {voice}\n"
            f"• Daily messages: {daily}\n"
            f"• Daily lesson: {format_hhmm(user.lesson_time)}\n"
            f"• Daily summary: {format_hhmm(user.summary_time)}\n"
            f"• Timezone: {user.timezone}\n\n"
            "Change them anytime: _call me Asha_, _level intermediate_, _native language tamil_, _voice on_, "
            "_lesson time 6:30 am_, _summary time 9 pm_, _mute_ / _unmute_ daily messages. "
            "For a one-time voice note, add _give voice_ to any message."
        )

    # ── Settings commands ──────────────────────────────────────────────

    async def _try_settings(self, t: Turn) -> BrainResult | None:
        user, low = t.user, t.low
        s = low.strip(" .!?")
        ctx = dict(user.context or {})

        # Daily messages: mute / unmute (pauses lesson drops + evening summaries only).
        if _QUIET_ON_RE.match(s) and not _QUIET_OFF_RE.match(s):
            if ctx.get("quiet"):
                return BrainResult(
                    ["🔕 Daily messages are already paused. Say _unmute_ whenever you want the daily lesson drop and evening summary back."],
                    "settings", t.voice,
                )
            ctx["quiet"] = True
            user.context = ctx
            return BrainResult(
                ["🔕 *Daily messages paused.* I won't send the scheduled lesson drop or evening summary until you say _unmute_ — "
                 "you can still message me anytime (say *start lesson* or *menu*)."],
                "settings", t.voice,
            )
        if _QUIET_OFF_RE.match(s):
            if not ctx.get("quiet"):
                return BrainResult(
                    ["🔔 Daily messages are already on — say _mute_ to pause the scheduled lesson drop and evening summary."],
                    "settings", t.voice,
                )
            ctx.pop("quiet", None)
            user.context = ctx
            return BrainResult(
                ["🔔 *Daily messages are back on.* I'll send your lesson drop and evening summary at the usual times again."],
                "settings", t.voice,
            )

        # Standalone "give voice" / "voice note" request: answer with a voice note.
        if is_bare_voice_request(t.text):
            return BrainResult(
                ["🔊 Sure — here's my voice reply! Add _give voice_ to any message and I'll send a voice note "
                 "along with my text."],
                "voice_request", True,
            )

        # Voice replies on/off
        if _VOICE_OFF_RE.search(low) or s in {"voice off", "voice replies off", "voice notes off", "text only", "stop voice"}:
            if not user.voice_replies and s not in ("voice off",):
                return BrainResult(["🔇 Voice replies are already *off* — I'll reply in text."], "settings", False)
            user.voice_replies = False
            return BrainResult(["🔇 *Voice replies are off.* I'll reply in text from now on. Say _voice on_ anytime."], "settings", False)
        if _VOICE_ON_RE.search(low) or s in {"voice on", "voice replies on", "voice notes on", "voice on please", "on voice"}:
            if user.voice_replies:
                return BrainResult(["🔊 Voice replies are already *on* — I'll send a voice note along with my text."], "settings", True)
            user.voice_replies = True
            return BrainResult(
                ["🔊 *Voice replies are on.* From now on you'll get a voice note along with my text. Say _voice off_ to stop — "
                 "or add _give voice_ to a single message for a one-time voice note."],
                "settings", True,
            )

        # Name
        m = _NAME_RE.match(t.text.strip())
        if m:
            new_name = re.sub(r"\s+", " ", m.group(1)).strip(" .")
            new_name = " ".join(w.capitalize() if w.islower() else w for w in new_name.split())
            user.name = new_name[:80]
            return BrainResult([f"Lovely to meet you, {new_name}! I'll call you that from now on. ✨"], "settings", t.voice)

        # Lesson time
        for rx in _LESSON_TIME_RE:
            m = rx.match(s)
            if m:
                hhmm = _parse_time_setting(m.group(1))
                if hhmm is None:
                    return BrainResult(["I couldn't read that time 🤔 Try something like _lesson time 7:00 am_ or _lesson time 19:30_."], "settings", t.voice)
                user.lesson_time = hhmm
                return BrainResult(
                    [f"⏰ Done — I'll send your daily lesson at *{format_hhmm(hhmm)}* ({user.timezone}) every day."],
                    "settings", t.voice,
                )
        # Summary time
        for rx in _SUMMARY_TIME_RE:
            m = rx.match(s)
            if m:
                hhmm = _parse_time_setting(m.group(1))
                if hhmm is None:
                    return BrainResult(["I couldn't read that time 🤔 Try something like _summary time 9:00 pm_."], "settings", t.voice)
                user.summary_time = hhmm
                return BrainResult(
                    [f"🌙 Done — I'll send your day summary at *{format_hhmm(hhmm)}* ({user.timezone}) every day."],
                    "settings", t.voice,
                )

        # Settings view
        if s in _SETTINGS_WORDS:
            return BrainResult([self._settings_text(user)], "settings", t.voice)

        # Native language for explanations & translation practice
        for rx in _NATIVE_LANG_RES:
            m = rx.match(s)
            if m:
                lang = native_ai.parse_language_choice(m.group(1))
                if lang is None:
                    names = ", ".join(native_ai.LANGUAGE_LABELS[k] for k in native_ai.LANGUAGE_ORDER)
                    return BrainResult(
                        [f"I couldn't recognise that language 🤔 I support: {names}. Example: _native language tamil_."],
                        "settings", t.voice,
                    )
                user.native_language = lang
                return BrainResult(
                    [f"🌐 Done — I'll use *{native_ai.label_for(lang)}* for quick explanations and translation practice. "
                     "My replies to you stay in English."],
                    "settings", t.voice,
                )

        # Explicit level change
        for rx in _LEVEL_CHANGE_RE:
            m = rx.match(s)
            if m:
                lvl = parse_level(m.group(1))
                if lvl is None:
                    return BrainResult(
                        ["I know three levels: *beginner*, *intermediate* and *advanced*. Say for example _level beginner_."],
                        "settings", t.voice,
                    )
                return await self._set_level(t, lvl)
        return None

    async def _set_level(self, t: Turn, lvl: str) -> BrainResult:
        user = t.user
        old = user.level
        user.level = lvl
        plan = await english_svc.get_plan_for_day(t.session, user.id, t.today, "daily")
        topic_note = ""
        if plan is not None and plan.status == "ready":
            items = await english_svc.get_plan_items(t.session, plan.id)
            if not items:
                res = await t.session.execute(
                    select(func.count(Plan.id)).where(
                        Plan.user_id == user.id, Plan.kind == "daily", Plan.status == "completed", Plan.plan_date < t.today
                    )
                )
                prior = int(res.scalar() or 0)
                idx = prior % lesson_count(lvl)
                lesson = get_lesson(lvl, idx)
                plan.level = lvl
                plan.lesson_index = idx
                plan.topic = lesson["topic"]
                topic_note = f" Today's lesson is ready: “{plan.topic}” — say *start lesson*."
        if old == lvl:
            head = f"You're already at *{LEVEL_LABELS.get(lvl, lvl)}* 👍"
        else:
            head = f"🎚️ Level changed from {LEVEL_LABELS.get(old, old)} to *{LEVEL_LABELS.get(lvl, lvl)}*."
        return BrainResult([head + topic_note], "set_level", t.voice)

    # ── Pending expense amount ─────────────────────────────────────────

    async def _try_pending_expense(self, t: Turn) -> BrainResult | None:
        ctx = dict(t.user.context or {})
        pending = ctx.get("pending_expense")
        if not pending:
            return None
        ctx.pop("pending_expense", None)
        t.user.context = ctx
        if t.low.strip(" .!?") in {"cancel", "never mind", "nevermind", "forget it", "no", "nope", "stop"}:
            return BrainResult(["Okay, cancelled. 👍 Anything else?"], "cancel", t.voice)

        p2 = parse_expense_add(t.text, t.today)
        if p2 is not None and p2.amount_paise:
            return await self._cmd_log_expense(t, p2.amount_paise, p2.category, p2.note, p2.spent_on)

        amt = extract_amount(t.text)
        paise = amt.paise if amt is not None else _bare_amount(t.text)
        if paise is not None and len(t.text) <= 28:
            try:
                spent_on = date.fromisoformat(pending.get("spent_on") or t.today.isoformat())
            except ValueError:
                spent_on = t.today
            return await self._cmd_log_expense(
                t, paise, pending.get("category", "Other"), pending.get("note", ""), spent_on
            )
        # They said something else — drop the pending question and carry on.
        return None

    # ── Lesson controls ────────────────────────────────────────────────

    async def _try_lesson_control(self, t: Turn) -> BrainResult | None:
        low, s = t.low, t.low.strip(" .!?")
        session, user = t.session, t.user
        active = await english_svc.get_active_plan(session, user.id)
        has_question = bool(active and active.awaiting_item_id)

        # Hint
        if _HINT_RE.match(s):
            if not has_question:
                if roleplay_svc.current_state(user) is not None:
                    return BrainResult([roleplay_svc.hint(user)], "hint", t.voice)
                return BrainResult(["There's no question waiting right now. Say *start lesson* to begin today's practice."], "hint", t.voice)
            item = await english_svc.get_item(session, active.awaiting_item_id)
            if item is None:
                return None
            return BrainResult([english_svc.format_hint(item)], "hint", t.voice)

        # Skip / next
        if s in _SKIP_WORDS or re.match(r"^(?:skip|next)\s+(?:this|it|question|one|please)(?:\s+question)?$", s):
            if not has_question:
                if s in ("next", "next lesson", "skip"):
                    return await self._cmd_start_lesson(t)
                return BrainResult(["There's no question to skip right now. Say *start lesson* to begin today's practice."], "skip", t.voice)
            res = await english_svc.skip_current(session, user, active, llm=self.llm)
            replies = [res.reply] + ([res.next_message] if res.next_item is not None and res.next_message else [])
            return BrainResult(replies, "skip", t.voice)

        # "I don't understand anything" / "I forgot, sorry" during a lesson or roleplay → hint, never a wrong answer.
        hint_item = await english_svc.get_item(session, active.awaiting_item_id) if has_question else None
        wants_hint = bool(_CONFUSED_RE.match(s))
        if not wants_hint and hint_item is not None and _looks_like_no_answer(s):
            raw = (t.orig_text or t.text).strip()
            if not _looks_like_real_answer(hint_item, raw):
                wants_hint = True
        if wants_hint:
            if hint_item is not None:
                return BrainResult(
                    [
                        english_svc.format_hint(hint_item),
                        "",
                        "_No problem at all — take your time. Reply with your answer when you're ready, or say *skip* to move on._",
                    ],
                    "hint", t.voice,
                )
            if roleplay_svc.current_state(user) is not None:
                return BrainResult([roleplay_svc.hint(user)], "hint", t.voice)
            # Nothing to hint at → let the tutor answer.

        # "Do I have any lesson/practice today?"
        if _LESSON_ASK_RE.match(s):
            plan_q = await english_svc.get_plan_for_day(session, user.id, t.today, "daily")
            if plan_q is not None and plan_q.status == "completed":
                return BrainResult(
                    [
                        f"🎉 You've already finished today's English lesson — *{int(round(plan_q.score or 0))}%* on “{plan_q.topic}”.\n"
                        "Say *review* to drill your mistakes, or *roleplay* for real-life speaking practice."
                    ],
                    "lesson_info", t.voice,
                )
            if active is not None and active.status == "active":
                return BrainResult(
                    ["▶️ Yes — today's English lesson is in progress. Reply to the question waiting above, or say *continue* to pick it up."],
                    "lesson_info", t.voice,
                )
            topic = plan_q.topic if plan_q is not None else english_svc.next_topic(user.level, user.lessons_completed or 0)
            return BrainResult(
                [
                    f"📖 Yes! Today's English lesson is ready: *{topic}*.\n"
                    "Say *start lesson* to begin (about 5 minutes), or *roleplay* for real-life conversation practice."
                ],
                "lesson_info", t.voice,
            )

        # Pause / stop (also catches "stop now I will practice in evening 8 pm")
        is_pause = (
            s in _PAUSE_WORDS
            or bool(_EMPTY_PAUSE_RE.match(s))
            or (bool(_PAUSE_PREFIX_RE.match(s)) and len(s) <= 90)
        ) and not _END_ROLEPLAY_RE.match(s)
        if is_pause:
            if active is not None and active.status == "active":
                items = await english_svc.get_plan_items(session, active.id)
                done_n = sum(1 for it in items if it.status in ("done", "skipped"))
                active.status = "ready"
                active.awaiting_item_id = None
                await session.flush()
                pause_text = f"⏸️ Lesson paused — {done_n}/{len(items)} done. Say *start lesson* whenever you're ready to pick it up."
                # If they mentioned when they'll practise ("...in evening 8 pm"), move the daily drop there.
                tm = re.search(r"\b(\d{1,2}(?::\d{2})?\s*(?:am|pm))\b", t.text, re.I) or re.search(
                    r"\b(?:at|by)\s+(\d{1,2}(?::\d{2})?)\b", t.text, re.I
                )
                if tm:
                    hhmm = _parse_time_setting(tm.group(1))
                    if hhmm is not None:
                        user.lesson_time = hhmm
                        pause_text += f"\n⏰ I'll also send your daily lesson at *{format_hhmm(hhmm)}* from now on."
                return BrainResult([pause_text], "pause", t.voice)
            if s in _PAUSE_WORDS or _EMPTY_PAUSE_RE.match(s) or re.search(r"\b(?:lesson|practice|class|chat|studying)\b", s):
                return BrainResult(
                    ["There's nothing to pause right now. Say *start lesson* to begin today's practice, or *menu* to see everything I can do."],
                    "pause", t.voice,
                )

        # Start lesson
        if s in _START_WORDS or _START_RE.match(s):
            return await self._cmd_start_lesson(t)

        # Review
        if s in _REVIEW_WORDS or (len(s) <= 40 and _REVIEW_RE.match(s) and "preview" not in s):
            return await self._cmd_review(t)

        # Speaking report (before progress so bare "report" shows the latest lesson report)
        if s in _REPORT_WORDS or _REPORT_RE.match(s):
            return await self._cmd_report(t)

        # Progress
        if s in _PROGRESS_WORDS or _PROGRESS_RE.match(s):
            return await self._cmd_progress(t)

        # Mistakes notebook
        if s in _MISTAKES_WORDS or _MISTAKES_RE.match(s):
            return await self._cmd_mistakes(t)

        return None

    async def _cmd_start_lesson(self, t: Turn) -> BrainResult:
        session, user = t.session, t.user
        plan = await english_svc.ensure_daily_plan(session, user, t.today)
        if plan.status == "completed":
            nxt = english_svc.next_topic(user.level, plan.lesson_index + 1)
            return BrainResult(
                [
                    f"🎉 You've already completed today's lesson — *{int(round(plan.score or 0))}%* on “{plan.topic}”.\n\n"
                    f"Want more practice? Say *review* to drill your mistakes, or come back tomorrow for *{nxt}*. "
                    "You can also just chat with me in English — I'll correct you as we go."
                ],
                "start_lesson", t.voice,
            )
        existing_items = await english_svc.get_plan_items(session, plan.id)
        done_before = sum(1 for it in existing_items if it.status in ("done", "skipped"))
        was_active = plan.status == "active"
        first, msg = await english_svc.start_plan(session, user, plan)
        if not msg:
            return BrainResult(["I couldn't put a lesson together just now — please try again in a moment."], "start_lesson", t.voice)
        items = await english_svc.get_plan_items(session, plan.id)
        if first is None:
            # Nothing left to answer — msg is the completion wrap-up.
            return BrainResult([msg], "start_lesson", t.voice)
        replies: list[str] = []
        if done_before > 0 and (was_active or plan.plan_date == t.today):
            replies.append(f"▶️ Picking up where you left off — {done_before}/{len(items)} done.")
        else:
            minutes = english_svc.estimated_minutes(len(items))
            replies.append(
                f"📖 *Today's lesson: {plan.topic}* · {len(items)} quick questions, about {minutes} minutes.\n"
                "Answer with *A, B, C or D*, a typed sentence, or a voice note. Say *hint* anytime, *skip* to move on, or *pause* to stop for now."
            )
        replies.append(msg)
        return BrainResult(replies, "start_lesson", t.voice)

    async def _cmd_review(self, t: Turn) -> BrainResult:
        session, user = t.session, t.user
        plan = await english_svc.ensure_review_plan(session, user, t.today)
        if plan is None:
            open_m = await english_svc.list_mistakes(session, user.id, status="open")
            if not open_m:
                return BrainResult(
                    [
                        "📕 *Nothing to review yet* — your mistakes notebook is empty. 🎉\n\n"
                        "Chat with me in English or do today's lesson, and any slip I spot lands here for a quick drill later. "
                        "Say *start lesson* if you haven't done today's practice."
                    ],
                    "review", t.voice,
                )
            return BrainResult(["I couldn't build a review just now — try again in a moment."], "review", t.voice)
        if plan.status == "completed":
            return BrainResult(
                ["✅ You've already done today's mistake review. New slips get added to your notebook automatically — come back tomorrow, or say *start lesson*."],
                "review", t.voice,
            )
        first, msg = await english_svc.start_plan(session, user, plan)
        if not msg or first is None:
            return BrainResult([msg or "I couldn't build a review just now — try again in a moment."], "review", t.voice)
        items = await english_svc.get_plan_items(session, plan.id)
        return BrainResult(
            [f"🔁 *Mistake review* · {len(items)} question{'s' if len(items) != 1 else ''} from your notebook. Fix the slip in each sentence.", msg],
            "review", t.voice,
        )

    async def _cmd_progress(self, t: Turn) -> BrainResult:
        text = await english_svc.format_progress_message(t.session, t.user, t.today, t.tz)
        return BrainResult([text], "progress", t.voice)

    async def _cmd_report(self, t: Turn) -> BrainResult:
        text = await english_svc.format_latest_report_message(t.session, t.user)
        return BrainResult([text], "report", t.voice)

    # ── Roleplay conversations ─────────────────────────────────────────

    async def _try_roleplay(self, t: Turn) -> BrainResult | None:
        low = t.low.strip(" .!?")
        active = roleplay_svc.current_state(t.user)

        if _END_ROLEPLAY_RE.match(low):
            if active is None:
                return BrainResult(
                    ["There's no roleplay running right now. Say *roleplay* to start a real-life conversation — café, interview, doctor, hotel and more."],
                    "roleplay", t.voice,
                )
            return BrainResult([await roleplay_svc.end(t.session, t.user, t.today)], "roleplay", t.voice)

        # "roleplay" while one is already open should not restart a random scenario.
        m = _ROLEPLAY_CMD_RE.match(low)
        if m:
            query = (m.group(1) or "").strip(" .!?")
            if query in ("list", "scenarios", "options", "all", "help"):
                return BrainResult([roleplay_svc.list_scenarios_text()], "roleplay", t.voice)
            if active is not None and not query:
                ov = roleplay_svc.overview(t.user)
                return BrainResult(
                    [
                        f"🎭 You're already in a roleplay — *{ov.get('icon', '🎭')} {ov.get('title', 'Roleplay')}*, "
                        f"turn {ov.get('turn', 1)}/{ov.get('total_turns', 1)}.\n"
                        "Keep replying in character (an English sentence per turn).\n"
                        "Say *end roleplay* to stop, or *switch roleplay doctor* (or any scenario name) to try a different one."
                    ],
                    "roleplay", t.voice,
                )
            text = await roleplay_svc.start(t.session, t.user, t.today, query=query or None)
            return BrainResult([text], "roleplay", t.voice)

        if active is not None:
            raw = (t.orig_text or t.text).strip()
            # Questions about SAISH, admin commands and other non-roleplay messages
            # escape to the normal router instead of being graded as a roleplay turn.
            if _ROLEPLAY_ESCAPE_RE.match(low) or _ROLEPLAY_ESCAPE_RE.match(normalize(raw).lower().strip(" .!?")):
                return None
            if is_tanglish(raw):
                # Thanglish is understood (matched via its English gloss) but never graded as an English answer.
                reply = await roleplay_svc.handle_turn(
                    t.session, t.user, raw, t.today, match_text=t.text, record_grammar=False
                )
            else:
                reply = await roleplay_svc.handle_turn(t.session, t.user, raw, t.today)
            return BrainResult([reply], "roleplay", t.voice)
        return None

    async def _cmd_mistakes(self, t: Turn) -> BrainResult:
        open_m = await english_svc.list_mistakes(t.session, t.user.id, status="open")
        resolved_count = int((await t.session.execute(
            select(func.count(english_svc.Mistake.id)).where(
                english_svc.Mistake.user_id == t.user.id, english_svc.Mistake.status == "resolved"
            )
        )).scalar() or 0)
        return BrainResult([english_svc.format_mistakes_message(open_m, resolved_count)], "mistakes", t.voice)

    # ── Admin commands: expenses, tasks, summary, greeting ─────────────

    async def _try_admin(self, t: Turn) -> BrainResult | None:
        low, s = t.low, t.low.strip(" .!?")
        session, user = t.session, t.user

        # Daily summary
        if s in _SUMMARY_WORDS or _SUMMARY_RE.match(s) or "summary of my day" in s or "day summary" in s or "wrap up my day" in s:
            return await self._cmd_summary(t)

        # Explicit task commands first: "remind me to ..." / "add task ...". These are
        # unambiguous, and checking them early stops "add task pay the bill" being read
        # as an expense.
        tp = parse_reminder(t.text, t.now, t.tz) or parse_task_add(t.text, t.now, t.tz)
        if tp is not None:
            task = await task_svc.create_task(
                session, user.id, title=tp.title, due_at=tp.dt, remind_at=tp.dt, recurrence=tp.recurrence
            )
            return BrainResult([task_svc.format_task_saved(task, t.tz, t.now)], "create_task", t.voice)
        if _ADD_TASK_BARE_RE.match(s):
            return BrainResult(
                [
                    "Sure — what's the task? Tell me in one line, for example:\n"
                    "• _add task pay electricity bill by Friday_\n"
                    "• _remind me to call mom tomorrow at 7 pm_"
                ],
                "create_task", t.voice,
            )

        # Delete last (expense / task) — before add so "delete last expense" is never parsed as an add
        what = parse_delete_last(t.text)
        if what is not None:
            return await self._cmd_delete_last(t, what)

        # Expense query
        q = parse_expense_query(t.text, t.today)
        if q is not None:
            return await self._cmd_expense_query(t, q.period, q.category)

        # Expense add
        ep = parse_expense_add(t.text, t.today)
        if ep is not None:
            if ep.amount_paise:
                return await self._cmd_log_expense(t, ep.amount_paise, ep.category, ep.note, ep.spent_on)
            return await self._cmd_ask_expense_amount(t, ep.category, ep.note, ep.spent_on)

        # Task list
        if parse_task_list(t.text):
            return await self._cmd_task_list(t)

        # Complete task by number
        m = _COMPLETE_CMD_RE.match(t.text.strip())
        if m:
            idx = _first_int(*m.groups())
            if idx is not None:
                return await self._cmd_complete_index(t, idx)

        # Delete task by number
        m = _DELETE_TASK_CMD_RE.match(t.text.strip())
        if m:
            idx = _first_int(m.group(1))
            if idx is not None:
                return await self._cmd_delete_task_index(t, idx)

        # Greeting / menu / thanks ("help, ..." is treated like "help")
        if s in _MENU_WORDS or re.match(r"^help\s*[,:;!-]", s):
            return BrainResult([self._menu_text(user)], "menu", t.voice)
        if _is_greeting(t.text) or (s in {"hi saish", "hello saish", "hey saish", "hi there saish"}):
            greeting = summary_svc.greeting_for(t.now_local)
            plan = await english_svc.get_plan_for_day(session, user.id, t.today, "daily")
            if plan is not None and plan.status == "completed":
                status = f"✅ Today's lesson (“{plan.topic}”) is done. Nice work!"
            elif plan is not None and plan.status == "active":
                status = f"📖 We're in the middle of today's lesson (“{plan.topic}”) — let's finish it!"
            else:
                topic = plan.topic if plan is not None else english_svc.next_topic(user.level, user.lessons_completed or 0)
                status = f"Today's lesson is ready: *{topic}* — just say *start lesson*."
            return BrainResult([f"{greeting}, {user.display_name}! 👋 {status}\n\n" + self._menu_text(user)], "greeting", t.voice)
        if _THANKS_RE.match(t.text.strip()):
            return BrainResult(
                [f"You're welcome, {user.display_name}! 😊 Come back anytime you want to practise English, log a spend or set a reminder."],
                "chat", t.voice,
            )
        return None

    async def _cmd_summary(self, t: Turn) -> BrainResult:
        text = await summary_svc.daily_summary(t.session, t.user, t.today, t.tz, symbol=t.sym, now=t.now)
        return BrainResult([text], "summary", t.voice)

    async def _cmd_expense_query(self, t: Turn, period: str, category: str | None) -> BrainResult:
        start, end, title = resolve_period(period, t.today)
        summ = await expense_svc.period_summary(
            t.session, t.user.id, start=start, end=end, title=title, category=category
        )
        txt = expense_svc.format_period_summary(summ, symbol=t.sym, category=category)
        return BrainResult([txt], "query_expenses", t.voice)

    async def _cmd_log_expense(
        self, t: Turn, amount_paise: int, category: str, note: str, spent_on: date
    ) -> BrainResult:
        exp = await expense_svc.add_expense(
            t.session, t.user.id, amount_paise=amount_paise, category=category, note=note, spent_on=spent_on
        )
        txt = await expense_svc.format_saved_expense(
            t.session, t.user.id, exp, today=t.today, tz_name=t.tz, symbol=t.sym
        )
        return BrainResult([txt], "log_expense", t.voice)

    async def _cmd_ask_expense_amount(self, t: Turn, category: str, note: str, spent_on: date) -> BrainResult:
        t.user.context = {
            **(t.user.context or {}),
            "pending_expense": {"category": category, "note": note, "spent_on": spent_on.isoformat()},
        }
        what = note if note and note.lower() not in ("", category.lower()) else category
        return BrainResult(
            [f"💸 Noted — {what}. How much did it cost? Reply with just the amount, like _250_ (or say _cancel_)."],
            "log_expense", t.voice,
        )

    async def _cmd_delete_last(self, t: Turn, kind: str) -> BrainResult:
        if kind in ("expense", "auto"):
            exp = await expense_svc.delete_last_expense(t.session, t.user.id)
            if exp is not None:
                note = f" · {exp.note}" if exp.note and exp.note.lower() != exp.category.lower() else ""
                return BrainResult(
                    [f"🗑️ Removed the last expense: *{format_money(exp.amount_paise, t.sym)}* · {exp.category}{note} ({format_date_relative(exp.spent_on, t.today)})."],
                    "delete_last_expense", t.voice,
                )
            if kind == "expense":
                return BrainResult(["You haven't logged any expenses yet — there's nothing to remove."], "delete_last_expense", t.voice)
        task = await task_svc.last_pending_task(t.session, t.user.id)
        if task is None:
            if kind == "auto":
                return BrainResult(["There's nothing to remove — you have no logged expenses and no pending tasks."], "delete_task", t.voice)
            return BrainResult(["You have no pending tasks to delete. 🎉"], "delete_task", t.voice)
        title = task.title
        await t.session.delete(task)
        await t.session.flush()
        return BrainResult([f"🗑️ Deleted task: *{title}*."], "delete_task", t.voice)

    async def _cmd_task_list(self, t: Turn) -> BrainResult:
        tasks = await task_svc.pending_tasks(t.session, t.user.id)
        return BrainResult([task_svc.format_task_list(tasks, t.tz, t.now)], "list_tasks", t.voice)

    async def _cmd_complete_index(self, t: Turn, idx: int) -> BrainResult:
        tasks = await task_svc.pending_tasks(t.session, t.user.id)
        if not tasks:
            return BrainResult(["You have no pending tasks — you're all clear! 🎉\n\nAdd one like _remind me to call mom tomorrow at 7 pm_."], "complete_task", t.voice)
        if idx < 1 or idx > len(tasks):
            return BrainResult(
                [f"I only see {len(tasks)} pending task{'s' if len(tasks) != 1 else ''}. Say *my tasks* to see the numbered list, then e.g. _done 1_."],
                "complete_task", t.voice,
            )
        task = tasks[idx - 1]
        title = task.title
        nxt = await task_svc.complete_task(t.session, t.user.id, task, t.tz, t.now)
        done_today = len(await task_svc.completed_on(t.session, t.user.id, t.today, t.tz))
        remaining = len(tasks) - 1
        lines = [f"✅ *Done!* “{title}” checked off."]
        if nxt is not None:
            lines.append(f"🔁 It repeats — next one is set for *{task_svc.due_label(nxt, t.tz, t.now)}*.")
        tail = f"{done_today} completed today"
        tail += f" · {remaining} still pending." if remaining else " · no pending tasks left. 🎉"
        lines.extend(["", tail])
        return BrainResult(["\n".join(lines)], "complete_task", t.voice)

    async def _cmd_delete_task_index(self, t: Turn, idx: int) -> BrainResult:
        tasks = await task_svc.pending_tasks(t.session, t.user.id)
        if not tasks:
            return BrainResult(["You have no pending tasks to delete. 🎉"], "delete_task", t.voice)
        if idx < 1 or idx > len(tasks):
            return BrainResult(
                [f"I only see {len(tasks)} pending task{'s' if len(tasks) != 1 else ''}. Say *my tasks* to see the numbered list."],
                "delete_task", t.voice,
            )
        task = tasks[idx - 1]
        title = task.title
        await t.session.delete(task)
        await t.session.flush()
        return BrainResult([f"🗑️ Deleted task: *{title}*."], "delete_task", t.voice)

    # ── Answering the active lesson question ───────────────────────────

    async def _try_answer(self, t: Turn) -> BrainResult | None:
        session, user = t.session, t.user
        plan = await english_svc.get_active_plan(session, user.id)
        if plan is None:
            return None
        item = await english_svc.get_item(session, plan.awaiting_item_id) if plan.awaiting_item_id else None
        if item is None or item.status != "pending":
            items = await english_svc.get_plan_items(session, plan.id)
            item = next((it for it in items if it.status == "pending"), None)
            if item is None:
                # Active plan with nothing pending — finalise it cleanly.
                plan.awaiting_item_id = None
                msg = await english_svc.complete_plan(session, user, plan, items)
                return BrainResult([msg], "lesson_complete", t.voice)
            plan.awaiting_item_id = item.id

        payload = item.payload or {}
        raw = (t.orig_text or t.text).strip()
        raw_low = (t.orig_low or t.low).strip()
        matches_item = english_svc.answer_matches(item, raw)
        # A translation attempt can look like a polite request ("Could you please
        # give me permission to go home early, sir?") — never treat that as an
        # unsupported app request or a question about the task.
        translate_attempt = item.kind == "translate" and english_svc.looks_like_translate_attempt(item, raw)
        # Thanglish is fine for commands and chat, but it isn't an English answer —
        # hand it to the tutor instead of grading it as a wrong sentence.
        if is_tanglish(raw):
            res = await self._tutor(t)
            res.intent = "tutor"
            return await self._with_waiting_note(t, res)
        # Questions about SAISH itself / the user are never graded as lesson answers.
        if _META_QUESTION_RE.match(raw_low) and not matches_item:
            res = await self._tutor(t)
            res.intent = "tutor"
            return await self._with_waiting_note(t, res)
        # A request for something SAISH doesn't offer ("show invoices", "could you
        # show the invoices", ...) is not a wrong lesson answer — answer it as the
        # tutor normally would and keep the question waiting.
        if looks_like_unsupported_request(raw) and not matches_item and not translate_attempt:
            target = str(payload.get("target", "")).lower()
            if item.kind not in ("sentence", "speak") or not target or target not in raw_low:
                res = await self._tutor(t)
                res.intent = "tutor"
                return await self._with_waiting_note(t, res)
        # For choice questions, a full option text that happens to start with a
        # question word is still a valid answer.
        choice_understood = False
        if item.kind in ("grammar", "vocab") and payload.get("options"):
            _, choice_understood, _ = grade_choice(
                raw, str(payload.get("answer", "A")).upper(), payload.get("options", []), payload.get("explanation", "")
            )
        is_question = raw.rstrip().endswith("?") or bool(_QUESTION_START_RE.match(raw))
        meta_language_question = bool(_QUESTION_START_RE.match(raw))
        clarify = meta_language_question or bool(_CLARIFY_RE.match(raw_low))
        if clarify and not matches_item and not choice_understood:
            # "What is the meaning of…?" → teach; "Which one?" / "What should
            # I write?" → hint. In both cases the question stays open.
            if meta_language_question:
                res = await self._tutor(t)
                res.intent = "tutor"
                return await self._with_waiting_note(t, res)
            # A translation can itself be question-shaped ("Could I use your
            # phone, please?") — if it looks like an attempt, grade it.
            if not translate_attempt:
                return BrainResult(
                    [
                        english_svc.format_hint(item),
                        "",
                        "📘 _Your lesson question is still waiting — reply with your answer, or say *skip* or *pause*._",
                    ],
                    "hint", t.voice,
                )
        if is_question and not matches_item and not choice_understood:
            if item.kind in ("jumble",):
                res = await self._tutor(t)
                res.intent = "tutor"
                return await self._with_waiting_note(t, res)
            if item.kind in ("sentence", "speak"):
                target = str(payload.get("target", "")).lower()
                if not target or target not in raw_low:
                    res = await self._tutor(t)
                    res.intent = "tutor"
                    return await self._with_waiting_note(t, res)
            if item.kind in ("grammar", "vocab") and payload.get("options") and len(raw.split()) >= 3:
                res = await self._tutor(t)
                res.intent = "tutor"
                return await self._with_waiting_note(t, res)
            # Translate answers themselves are often question-shaped ("Could you
            # allow me to leave early, sir?"), so they fall through to grading.

        res = await english_svc.submit_answer(
            session, user, plan, item, raw, llm=self.llm,
            source="voice" if t.is_voice else "text", today=t.today,
        )
        replies = [res.reply]
        if res.next_item is not None and res.next_message:
            replies.append(res.next_message)
        intent = "lesson_complete" if res.plan_completed else "lesson"
        return BrainResult(replies, intent, t.voice)

    # ── Free-form tutor / LLM fallback ─────────────────────────────────

    async def _tutor(self, t: Turn) -> BrainResult:
        user = t.user
        source = "voice" if t.is_voice else "chat"
        raw = (t.orig_text or t.text).strip()
        if self.llm is not None and self.llm.enabled:
            data = await llm_understand(
                self.llm, raw, name=user.name, level=user.level, today=t.today.isoformat(),
                tz_name=t.tz, now_local=t.now_local.strftime("%A, %d %B %Y, %I:%M %p"),
            )
            if data:
                res = await self._execute_llm(t, data)
                if res is not None:
                    return res
        demo = demo_tutor_reply(raw, name=user.name, level=user.level)
        corrections = demo.get("corrections") or []
        if corrections:
            await english_svc.record_corrections(t.session, user.id, corrections, source=source)
        reply = (demo.get("reply") or "").strip() or "Tell me a little more and I'll help you with it."
        return BrainResult([reply], "tutor", t.voice)

    async def _execute_llm(self, t: Turn, data: dict[str, Any]) -> BrainResult | None:
        user = t.user
        intent = str(data.get("intent") or "unknown").lower()
        reply = str(data.get("reply") or "").strip()
        corrections = data.get("corrections") or []
        args = data.get("args") if isinstance(data.get("args"), dict) else {}

        if intent in ("tutor", "chat", "unknown"):
            if intent == "unknown" and not reply:
                return None
            # Safety net: never let a real, known mistake slip through as
            # "correct" just because the LLM missed it. Skip meta questions
            # (meanings, pronunciation, quoted phrases) where the words are
            # being discussed rather than used by the learner.
            raw = (t.orig_text or t.text).strip()
            if (
                raw
                and not is_tanglish(raw)
                and not _QUESTION_START_RE.match(raw)
                and not _META_QUESTION_RE.match(raw.lower())
                and not re.match(r"^(?:is\s+this\s+correct|correct\s+this|check\s+this|fix\s+this|proofread)\b", raw, re.I)
                and not re.search(r"[\"'“”:]", raw)
            ):
                rule_corr = [
                    {"original": c.original, "corrected": c.corrected,
                     "category": c.category, "explanation": c.explanation}
                    for c in check_grammar(raw)[1]
                ]
                if rule_corr:
                    corrections = english_svc._merge_corrections(corrections, rule_corr)
            if corrections:
                await english_svc.record_corrections(
                    t.session, user.id, corrections, source="voice" if t.is_voice else "chat"
                )
            block = format_corrections_block(corrections)
            text = reply or "Tell me a little more and I'll help you with it."
            if block:
                text = text + "\n\n" + block
            return BrainResult([text], intent, t.voice)

        if intent == "log_expense":
            raw_amount = args.get("amount")
            try:
                amount = float(raw_amount) if raw_amount is not None and str(raw_amount).strip() != "" else None
            except (TypeError, ValueError):
                amount = None
            category = expense_svc.normalize_category(args.get("category")) if args.get("category") else "Other"
            note = str(args.get("note") or "").strip()[:200]
            spent_on = _resolve_llm_date(args.get("date"), t.today)
            if amount is None or amount <= 0 or amount > 10_000_000:
                return await self._cmd_ask_expense_amount(t, category, note, spent_on)
            return await self._cmd_log_expense(t, rupees_to_paise(amount), category, note, spent_on)

        if intent == "query_expenses":
            period = str(args.get("period") or "today").strip().lower().replace(" ", "_")
            if period not in ("today", "yesterday", "week", "last_week", "month", "last_month"):
                period = "today"
            category = str(args.get("category") or "").strip() or None
            return await self._cmd_expense_query(t, period, category)

        if intent == "delete_last_expense":
            return await self._cmd_delete_last(t, "expense")

        if intent == "create_task":
            title = str(args.get("title") or "").strip()
            when = args.get("when")
            dt = None
            rec = "none"
            if when:
                parsed = extract_datetime(str(when), t.now, t.tz)
                dt, rec = parsed.dt, parsed.recurrence
            if not title:
                if reply:
                    return BrainResult([reply], "create_task", t.voice)
                return None
            task = await task_svc.create_task(t.session, user.id, title=title[:200], due_at=dt, remind_at=dt, recurrence=rec)
            return BrainResult([task_svc.format_task_saved(task, t.tz, t.now)], "create_task", t.voice)

        if intent == "list_tasks":
            return await self._cmd_task_list(t)
        if intent == "summary":
            return await self._cmd_summary(t)
        if intent == "start_lesson":
            return await self._cmd_start_lesson(t)
        if intent == "progress":
            return await self._cmd_progress(t)
        if intent == "review":
            return await self._cmd_review(t)
        if intent == "set_level":
            lvl = parse_level(str(args.get("level") or "")) or parse_level(reply)
            if lvl:
                return await self._set_level(t, lvl)
            return None
        if intent == "complete_task":
            try:
                idx = int(args.get("index"))
            except (TypeError, ValueError):
                return None
            return await self._cmd_complete_index(t, idx)
        if intent == "delete_task":
            try:
                idx = int(args.get("index"))
            except (TypeError, ValueError):
                return None
            return await self._cmd_delete_task_index(t, idx)
        return None
