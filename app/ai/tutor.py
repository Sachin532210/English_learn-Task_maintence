"""Grading, correction formatting and free-form tutoring.

The deterministic helpers in this module work with no API key at all. When an
LLM is configured it is used for open-ended grading and intent detection, with
the rule-based engine as a fallback and safety net.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from app.ai.curriculum import all_vocab, word_forms
from app.ai.grammar_rules import check_grammar, has_english_content
from app.ai.llm import LLMClient
from app.services.tanglish import is_tanglish, looks_like_tanglish_question, to_english

LETTERS = "ABCD"


# ── Result containers ──────────────────────────────────────────────────


@dataclass
class GradeResult:
    score: float  # 0.0 – 1.0
    is_correct: bool
    feedback: str
    corrections: list[dict] = field(default_factory=list)

    @property
    def percent(self) -> int:
        return int(round(self.score * 100))


# ── Multiple choice ────────────────────────────────────────────────────


def _clean_choice_text(s: str) -> str:
    s = (s or "").strip().lower()
    s = s.replace("’", "'").replace("‘", "'")
    s = re.sub(r"[*_~`\"“”]", "", s)
    s = re.sub(r"^[\s>\-–—•]*", "", s)
    s = re.sub(r"[\s.!?,;:]+$", "", s)
    return re.sub(r"\s+", " ", s).strip()


def parse_choice(answer: str, options: list[str]) -> str | None:
    """Map a user's reply to 'A'..'D' (or None if it can't be understood).

    Accepts letters ("B", "option b", "b)"), numbers ("2"), or the full text
    of an option (with or without the letter prefix).
    """
    if not options:
        return None
    raw = answer or ""
    s = _clean_choice_text(raw)
    if not s:
        return None

    # strip a leading "answer is / it's / option"
    core = re.sub(r"^(?:the\s+)?(?:answer|option|choice|it'?s|its)\s*(?:is\s*)?", "", s).strip()
    core = re.sub(r"^(?:option|choice)\s*", "", core).strip()

    letters = LETTERS[: len(options)]
    if core in [l.lower() for l in letters]:
        return core.upper()
    m = re.fullmatch(r"\(?([a-d])\)?", core)
    if m:
        return m.group(1).upper()
    if re.fullmatch(r"[1-9]", core):
        idx = int(core) - 1
        if 0 <= idx < len(options):
            return letters[idx]
    m = re.fullmatch(r"(?:option\s*)?([1-9])\)?", core)
    if m:
        idx = int(m.group(1)) - 1
        if 0 <= idx < len(options):
            return letters[idx]

    # full-text match
    norm_opts = [_clean_choice_text(o) for o in options]
    for i, opt in enumerate(norm_opts):
        if s == opt or core == opt:
            return letters[i]
        if re.fullmatch(rf"\(?{letters[i].lower()}\)?\s*[:\-.)]?\s*{re.escape(opt)}", s):
            return letters[i]

    # option text embedded in a sentence ("the answer is goes because ...")
    candidates: list[tuple[int, int, str]] = []
    for i, opt in enumerate(norm_opts):
        if not opt:
            continue
        m = re.search(rf"(?<![\w']){re.escape(opt)}(?![\w'])", s)
        if m:
            # longer options are more specific (e.g. "an" vs "an engineer")
            candidates.append((len(opt), m.start(), letters[i]))
    if candidates:
        candidates.sort(key=lambda t: (-t[0], t[1]))
        best = candidates[0]
        # ambiguous: two different options of the same length matched
        top = [c for c in candidates if c[0] == best[0]]
        if len({c[2] for c in top}) > 1:
            return None
        return best[2]
    return None


# ── Rule-based open answer grading ─────────────────────────────────────


def _word_count(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9']+", text or ""))


def _contains_any_form(text: str, forms: list[str]) -> str | None:
    low = (text or "").lower()
    for form in sorted(set(forms), key=len, reverse=True):
        f = form.lower().strip()
        if not f:
            continue
        if re.search(rf"(?<![\w]){re.escape(f)}(?![\w])", low):
            return form
        # allow simple suffixes: commute → commuter, slowly from slow
        if re.search(rf"(?<![\w]){re.escape(f)}(?:s|es|ed|d|ing|ly|er|est|ment|ness)?(?![\w])", low):
            return form
    return None


def _corrections_to_dicts(corrections: list[Any]) -> list[dict]:
    out: list[dict] = []
    for c in corrections:
        if isinstance(c, dict):
            out.append(c)
        else:
            out.append({"original": c.original, "corrected": c.corrected,
                        "category": c.category, "explanation": c.explanation})
    return out


def _feedback_from_corrections(corrections: list[dict], praise: str, fallback: str) -> str:
    if not corrections:
        return f"{praise} {fallback}".strip()
    first = corrections[0]
    more = len(corrections) - 1
    extra = f" (+{more} more fix{'es' if more > 1 else ''} below)" if more else ""
    return f"{praise} Small fix: '{first['original']}' → '{first['corrected']}'{extra}."


def grade_choice(answer: str, correct_letter: str, options: list[str], explanation: str) -> tuple[bool, bool, str]:
    """Return (is_correct, understood, feedback)."""
    chosen = parse_choice(answer, options)
    if chosen is None:
        return False, False, ""
    correct_letter = correct_letter.upper()
    if chosen == correct_letter:
        return True, True, f"Correct! {explanation}".strip()
    idx = LETTERS.index(chosen) if chosen in LETTERS else -1
    picked = options[idx] if 0 <= idx < len(options) else chosen
    right_idx = LETTERS.index(correct_letter) if correct_letter in LETTERS else -1
    right_text = options[right_idx] if 0 <= right_idx < len(options) else ""
    return False, True, (
        f"Not quite — you chose *{chosen} ({picked})*, but the answer is *{correct_letter} ({right_text})*.\n"
        f"{explanation}"
    ).strip()


def heuristic_grade_sentence(prompt: str, answer: str, target: str, forms: list[str] | None = None) -> GradeResult:
    text = (answer or "").strip()
    words = _word_count(text)
    all_forms = word_forms(target, forms)
    found = _contains_any_form(text, all_forms)
    _, raw_corrections = check_grammar(text)
    corrections = _corrections_to_dicts(raw_corrections)

    score = 0.0
    notes: list[str] = []
    if found:
        score += 0.4
    else:
        notes.append(f"use the word *{target}* in your sentence")
    if words >= 5:
        score += 0.3
    elif words >= 3:
        score += 0.15
        notes.append("make the sentence a little longer")
    else:
        notes.append("write a full sentence with a subject and a verb")
    if text[:1].isupper():
        score += 0.05
    if text.endswith((".", "!", "?")):
        score += 0.05
    grammar_penalty = min(0.3, 0.15 * len(corrections))
    score += 0.2 - grammar_penalty
    score = max(0.0, min(1.0, score))
    is_correct = score >= 0.7 and bool(found) and words >= 4

    if is_correct and not corrections:
        feedback = "Well done — that sentence is clear, correct and uses the word naturally."
    elif is_correct:
        feedback = _feedback_from_corrections(
            corrections, "Good sentence — the word is used well!", "Tidy up the small slip and it's perfect."
        )
    else:
        reason = "; ".join(notes) if notes else "check the grammar"
        feedback = _feedback_from_corrections(
            corrections, "Good try.", f"To improve: {reason}."
        )
    return GradeResult(score=score, is_correct=is_correct, feedback=feedback, corrections=corrections)


def heuristic_grade_speaking(prompt: str, answer: str, tip: str = "") -> GradeResult:
    text = (answer or "").strip()
    words = _word_count(text)
    _, raw_corrections = check_grammar(text)
    corrections = _corrections_to_dicts(raw_corrections)

    if words >= 15:
        score = 0.9
    elif words >= 8:
        score = 0.78
    elif words >= 5:
        score = 0.6
    elif words >= 3:
        score = 0.4
    else:
        score = 0.2
    score = max(0.0, score - min(0.3, 0.15 * len(corrections)))
    is_correct = score >= 0.6 and words >= 5

    if is_correct and not corrections:
        feedback = f"Nice work — {words} words, clearly expressed. Keep speaking in full sentences like this!"
    elif is_correct:
        feedback = _feedback_from_corrections(
            corrections, f"Good effort — you expressed your idea in {words} words.", "Fix the slip below to sound more natural."
        )
    elif corrections:
        feedback = _feedback_from_corrections(corrections, "Good start.", "Try saying your answer in 3–4 full sentences next time.")
    else:
        feedback = "Good start — aim for 3–4 full sentences so I can give you better feedback."
    if tip and not is_correct:
        feedback += f"\nTip: {tip}"
    return GradeResult(score=score, is_correct=is_correct, feedback=feedback, corrections=corrections)


# ── LLM grading (optional) ─────────────────────────────────────────────


_GRADE_SYSTEM = """You are SAISH, a warm, accurate English teacher for Indian learners.
Grade the student's answer for the task. Be encouraging but honest. Reply ONLY with JSON:
{"score": <0-100>, "correct": <true|false>, "feedback": "<1-2 short sentences>",
 "corrections": [{"original": "<wrong part>", "corrected": "<fixed part>", "category": "grammar|vocabulary|spelling|sentence|speaking", "explanation": "<short reason>"}]}
Rules: corrections lists only real mistakes; if the answer is good, return an empty list.
Polite address words (Ma'am, Madam, Sir, Ji) are not mistakes.
Do not ask the student to add more details, reasons or examples.
For open sentence tasks require the target word to be used correctly and at least 4 words.
Always check the student's English carefully for real mistakes — articles, prepositions, verb patterns, word choice and spelling — even in a polite or casual sentence. Never call a sentence with a clear mistake fully correct. List each mistake in "corrections" with the exact wrong part and the fixed part (e.g. "give the permission" → "give me permission"; "go to home" → "go home"; lowercase "l" → "I")."""


def _coerce_llm_grade(data: dict[str, Any] | None, fallback: GradeResult) -> GradeResult | None:
    if not isinstance(data, dict):
        return None
    try:
        score = float(data.get("score", fallback.score * 100))
    except (TypeError, ValueError):
        score = fallback.score * 100
    score = max(0.0, min(1.0, score / 100.0))
    correct = data.get("correct")
    if not isinstance(correct, bool):
        correct = score >= 0.7
    feedback = str(data.get("feedback") or "").strip() or fallback.feedback
    corrections: list[dict] = []
    raw = data.get("corrections") or []
    if isinstance(raw, list):
        for c in raw[:5]:
            if not isinstance(c, dict):
                continue
            original = str(c.get("original") or "").strip()
            corrected = str(c.get("corrected") or "").strip()
            if not original and not corrected:
                continue
            corrections.append({
                "original": original or corrected,
                "corrected": corrected or original,
                "category": str(c.get("category") or "grammar").strip().lower()[:24],
                "explanation": str(c.get("explanation") or "").strip()[:400],
            })
    return GradeResult(score=score, is_correct=correct, feedback=feedback, corrections=corrections)


async def grade_sentence(
    llm: LLMClient | None, prompt: str, answer: str, target: str, forms: list[str] | None = None
) -> GradeResult:
    base = heuristic_grade_sentence(prompt, answer, target, forms)
    if llm is None or not llm.enabled:
        return base
    messages = [
        {"role": "system", "content": _GRADE_SYSTEM},
        {"role": "user", "content": (
            f"Task: {prompt}\nTarget word: {target}\nStudent answer: {answer}"
        )},
    ]
    data = await llm.chat_json(messages, temperature=0.2, max_tokens=350)
    graded = _coerce_llm_grade(data, base)
    if graded is None:
        return base
    # Never mark as correct when the required word is missing — the LLM can be lenient.
    if not _contains_any_form(answer, word_forms(target, forms)):
        graded.is_correct = False
        graded.score = min(graded.score, 0.45)
    return graded


async def grade_speaking(llm: LLMClient | None, prompt: str, answer: str, tip: str = "") -> GradeResult:
    base = heuristic_grade_speaking(prompt, answer, tip)
    if llm is None or not llm.enabled:
        return base
    messages = [
        {"role": "system", "content": _GRADE_SYSTEM + "\nThis task is a spoken answer transcribed to text; ignore missing punctuation from transcription."},
        {"role": "user", "content": f"Speaking task: {prompt}\nStudent's answer: {answer}"},
    ]
    data = await llm.chat_json(messages, temperature=0.2, max_tokens=350)
    graded = _coerce_llm_grade(data, base)
    return graded or base


_TRANSLATE_GRADE_RULES = """
This is a TRANSLATION task: the student must say the same thing in natural English.
- Mark correct=true if the student's sentence conveys the same meaning and tone (polite where asked), even if it uses different wording from the model answer. Example: for "Ask your manager politely if you can go home early", both "Can I go home early today?" and "Could you allow me to leave early, sir?" are correct.
- If the meaning is right but there is a real grammar mistake, still keep correct=true and list the mistake in "corrections" with the exact fix (e.g. "give the permission" → "give me permission"; "go to home" → "go home"; lowercase "l" → "I"). Mention the corrected sentence in feedback.
- If the sentence does not convey the task's meaning, set correct=false and give a natural corrected English sentence in feedback.
- Keep feedback to 1-2 short sentences."""


async def grade_translation(
    llm: LLMClient | None,
    question: str,
    target: str,
    alternatives: list[str] | None,
    explanation: str,
    answer: str,
) -> GradeResult | None:
    """LLM grading for open-ended translation tasks (accepts valid paraphrases)."""
    if llm is None or not llm.enabled:
        return None
    alts = "; ".join(str(a) for a in (alternatives or []) if str(a).strip())
    user_msg = (
        f"Translation task: {question}\n"
        f"Model answer: {target}\n"
        f"Other acceptable answers: {alts or '(none)'}\n"
        + (f"Note: {explanation}\n" if explanation else "")
        + f"Student's translation: {answer}"
    )
    messages = [
        {"role": "system", "content": _GRADE_SYSTEM + _TRANSLATE_GRADE_RULES},
        {"role": "user", "content": user_msg},
    ]
    data = await llm.chat_json(messages, temperature=0.2, max_tokens=400)
    graded = _coerce_llm_grade(data, GradeResult(score=0.0, is_correct=False, feedback=""))
    if graded is None:
        return None
    if not str(graded.feedback or "").strip():
        graded.feedback = "Good translation!" if graded.is_correct else f"A natural translation is: {target}"
    return graded


# ── Formatting ─────────────────────────────────────────────────────────


def format_corrections_block(corrections: list[dict]) -> str:
    """WhatsApp-friendly correction list:
    ✏️ *Quick fix*
    • you wrote _I goed_ → *I went*
      Go is irregular: go → went.
    """
    items = [c for c in corrections if c.get("original") or c.get("corrected")]
    if not items:
        return ""
    lines = ["✏️ *Quick fix*"]
    for c in items[:3]:
        original = str(c.get("original", "")).strip()
        corrected = str(c.get("corrected", "")).strip()
        explanation = str(c.get("explanation", "")).strip()
        if original and corrected and original.lower() != corrected.lower():
            line = f"• _{original}_ → *{corrected}*"
        elif corrected:
            line = f"• *{corrected}*"
        else:
            line = f"• _{original}_"
        lines.append(line)
        if explanation:
            lines.append(f"  {explanation}")
    if len(items) > 3:
        lines.append(f"…and {len(items) - 3} more in your notebook.")
    return "\n".join(lines)


# ── Demo-mode tutor (no LLM) ───────────────────────────────────────────


_VOCAB_LOOKUP: dict[str, dict[str, str]] = {w["word"].lower(): w for w in all_vocab()}

_CORRECT_TRIGGERS = re.compile(
    r"\b(?:correct|check)\s+(?:this|my)\b|\bis (?:this|it) (?:correct|right|grammatical)\b|"
    r"\bgrammar check\b|\bfix (?:this|my)\b|\bproofread\b|\bmistakes? in (?:this|my)\b",
    re.I,
)
_MEANING_RE = re.compile(
    r"\b(?:meaning of|means? of|define)\s+[\"']?([a-zA-Z][a-zA-Z\- ]{1,30}?)[\"']?\s*[?.!]*$",
    re.I,
)
_WHAT_DOES_RE = re.compile(
    r"\bwhat does\s+[\"']?([a-zA-Z][a-zA-Z\- ]{1,30}?)[\"']?\s+mean\b",
    re.I,
)
_PRONOUNCE_RE = re.compile(r"\bhow (?:do i|to|do you) pronounce\s+[\"']?([a-zA-Z\- ]{2,30})", re.I)


def _lookup_vocab(term: str) -> dict[str, str] | None:
    term = term.strip().lower().strip("?.!\"'")
    if term in _VOCAB_LOOKUP:
        return _VOCAB_LOOKUP[term]
    # try the first word ("commute to work" → commute) or stripped articles
    first = re.sub(r"^(?:a|an|the)\s+", "", term).split(" ")[0]
    return _VOCAB_LOOKUP.get(first)


_ACK_WORDS = {
    "yes", "yeah", "yep", "ya", "yup", "ok", "okay", "k", "kk", "sure", "confirm", "confirmed",
    "fine", "good", "great", "cool", "nice", "done", "got it", "noted", "alright", "all right",
    "hmm", "hm", "oh", "ah", "right", "true", "correct", "absolutely", "definitely", "exactly",
}
_DECLINE_WORDS = {
    "no", "nope", "nah", "not now", "later", "cancel", "never mind", "nevermind", "stop", "wait",
}
_BYE_WORDS = {"bye", "byebye", "goodbye", "good bye", "see you", "see ya", "cya", "good night", "goodnight", "ttyl"}
_IMPERATIVE_START_RE = re.compile(
    r"^(?:please\s+)?(?:show|list|display|view|add|create|delete|remove|update|edit|change|open|close|set|"
    r"send|get|find|search|follow[\s-]?up|assign|remind|start|stop|pause|wait|cancel|confirm|buy|order|book|"
    r"pay|new)\b",
    re.I,
)
_QUESTION_START_RE = re.compile(
    r"^(?:what|what's|how|how's|why|when|where|who|who's|which|whose|can|could|would|will|do|does|did|"
    r"is|are|am|should|shall|have|has)\b",
    re.I,
)
# Things that are always about learning English, so a request containing one of
# these (e.g. "could you check my English sentence?") is learning help, not an
# unsupported app request.
_LEARNING_WORD_RE = re.compile(
    r"\b(?:english|grammar|grammatical|word|words|sentence|sentences|meaning|mean|spell(?:ing)?|"
    r"pronounce|pronunciation|translate|translation|correct|correction|mistake|mistakes|lesson|"
    r"practice|practise|learn|learning|study|teach|explain|explanation|example|vocabulary|vocab|"
    r"speak|speaking|fluent|fluency|thanglish|tanglish|roleplay|role\s?play|hint|answer|question|"
    r"exercise|test|quiz|level|tense|verb|noun|pronoun|article|preposition)\b",
    re.I,
)
# Requests asking SAISH to run an action it does not offer. Kept generic (no
# domain keywords): such messages get an honest "I'm not sure how to help with
# that yet" menu instead of being mistaken for an English practice sentence.
_REQUEST_QUESTION_RE = re.compile(
    r"^(?:please\s+)?(?:can|could|would|will)\s+(?:you|u)\s+(?:please\s+)?"
    r"(?:show|list|display|view|give|send|get|find|open|close|add|create|delete|remove|update|edit|"
    r"change|assign|follow[\s-]?up|look\s+at|check|see|share|provide|make|do)\b",
    re.I,
)
_REQUEST_DESIRE_RE = re.compile(
    r"^(?:i|we)\s+(?:want|need|would\s+like|wanna|wish)\s+to\s+"
    r"(?:add|create|delete|remove|update|edit|show|list|view|assign|follow[\s-]?up|upload|download|submit)\b",
    re.I,
)
_LET_ME_RE = re.compile(r"^(?:please\s+)?let\s+me\s+(?:know|see|check|have|view|list|get)\b", re.I)

_FALLBACK_REPLY = (
    "I'm not sure how to help with that yet. I'm SAISH — your English tutor and personal assistant. I can help you:\n"
    "• practise English — _start lesson_, _roleplay_, or send me a sentence to check\n"
    "• track expenses — _I spent ₹200 on food today_\n"
    "• set tasks & reminders — _remind me to call mom tomorrow at 7 pm_\n"
    "Say *menu* to see everything."
)


def looks_like_unsupported_request(text: str) -> bool:
    """True for a plain request for an action outside SAISH's features.

    Deliberately generic — no product/domain words. Messages about learning
    English are never treated as unsupported requests.
    """
    raw = (text or "").strip()
    if not raw or _LEARNING_WORD_RE.search(raw):
        return False
    return bool(
        _IMPERATIVE_START_RE.match(raw)
        or _REQUEST_QUESTION_RE.match(raw)
        or _REQUEST_DESIRE_RE.match(raw)
        or _LET_ME_RE.match(raw)
    )
# Auxiliaries and common verbs: enough to tell a learner sentence from a command/fragment.
# (Bare pronouns are not enough — "Yes I more practice" isn't a sentence.)
_SENTENCE_HINT_RE = re.compile(
    r"\b(?:i'm|i've|i'll|i'd|we're|you're|he's|she's|it's|they're|there's|"
    r"am|is|are|was|were|be|been|have|has|had|do|does|did|can|could|will|would|should|must|may|might|"
    r"go|goes|went|like|likes|want|wants|need|needs|love|loves|eat|ate|drink|drank|work|works|play|plays|"
    r"study|studies|learn|learns|live|lives|come|came|see|saw|get|got|make|made|take|took|give|gave|"
    r"know|knew|think|thought|tell|told|say|said|speak|spoke|talk|talked|buy|bought|feel|felt|find|found|"
    r"write|wrote|read|watch|watched|sleep|slept|wake|woke|walk|walked|run|ran|sit|sat|stand|stood|"
    r"help|helped|use|used|try|tried|call|called|ask|asked|keep|kept|put|bring|brought|become|became|"
    r"begin|began|finish|finished|complete|completed|start|started|open|opened|close|closed|send|sent|"
    r"pay|paid|spend|spent|meet|met|happen|happened|look|looked|sound|sounds|remember|forget|forgot|"
    r"understand|understood|agree|believe|hope|wish)\b",
    re.I,
)


def _looks_like_practice_sentence(text: str) -> bool:
    raw = (text or "").strip()
    words = re.findall(r"[A-Za-z][A-Za-z']*", raw)
    if len(words) < 3:
        return False
    # Three-word fragments only count when they have a clear personal subject
    # ("I am fine", "I like tea") — not bare labels like "this is BNI".
    if len(words) == 3 and not re.match(
        r"^(?:i|i'm|we|we're|you|you're|he|he's|she|she's|they|they're|there|there's)\b", raw, re.I
    ):
        return False
    if _IMPERATIVE_START_RE.match(raw) or looks_like_unsupported_request(raw):
        return False
    return bool(_SENTENCE_HINT_RE.search(raw))


def _norm_short(text: str) -> str:
    s = (text or "").replace("\u2019", "'").strip().strip(" .!,;:?")
    return re.sub(r"\s+", " ", s).lower()


_SMALL_TALK_RE = re.compile(
    r"^(?:(?:good\s+(?:morning|afternoon|evening)|hi+|hey+|hello+|namaste|hola|yo)"
    r"(?:\s+there)?(?:\s+saish)?[\s,!.]*)?"
    r"(?:how\s+are\s+you(?:\s+doing)?|how(?:'s|\s+is)\s+it\s+going|how\s+do\s+you\s+do|"
    r"what(?:'s|\s+is)?\s*up|what\s+are\s+you\s+doing|how\s+was\s+your\s+day|how\s+are\s+things)"
    r"(?:\s+(?:today|now|these\s+days|saish))?[\s,.!?]*$",
    re.I,
)


_MENU_HINT = (
    "Say *menu* to see everything I can do: English lessons, grammar checks, expenses, tasks and reminders."
)


def demo_tutor_reply(text: str, name: str | None = None, level: str = "intermediate") -> dict[str, Any]:
    """Rule-based reply used when no LLM is configured. Returns {"reply", "corrections"}."""
    raw = (text or "").strip()
    # "help, <anything>" is a request for the menu — never graded as a sentence.
    if re.match(r"^help\s*[,:;!-]\s*\S", raw, re.I):
        return {"reply": _MENU_HINT, "corrections": []}
    # "Is this correct: She don't like tea." / 'correct this: "..."' → check only the quoted sentence.
    candidate = raw
    if _CORRECT_TRIGGERS.search(raw):
        if ":" in raw:
            tail = raw.split(":", 1)[1].strip()
            if tail:
                candidate = tail
        else:
            qm = re.search(r"[\"“']([^\"”']{6,})[\"”']", raw)
            if qm:
                candidate = qm.group(1).strip()
            else:
                candidate = re.sub(
                    r"^(?:please\s+)?(?:can you\s+|could you\s+)?(?:correct|check|fix|proofread)\s+(?:this|my)\s*(?:sentence|english|grammar|message)?\s*[:\-]?\s*",
                    "", raw, flags=re.I,
                ).strip() or raw
    corrected, raw_corrections = check_grammar(candidate)
    corrections = _corrections_to_dicts(raw_corrections)

    m = _MEANING_RE.search(raw) or _WHAT_DOES_RE.search(raw)
    if m:
        entry = _lookup_vocab(m.group(1))
        if entry:
            return {
                "reply": f"*{entry['word']}* — {entry['meaning']}.\nExample: _{entry['example']}_",
                "corrections": corrections,
            }
        return {
            "reply": (
                f"I don't have a ready definition for “{m.group(1).strip()}” in my offline word bank. "
                "Try asking again once an AI key is connected, or type a sentence with the word — "
                "I can still check your grammar."
            ),
            "corrections": corrections,
        }

    m = _PRONOUNCE_RE.search(raw)
    if m:
        return {
            "reply": (
                "Pronunciation tip: break the word into syllables, say it slowly three times, then use it in a short sentence. "
                "Send me a voice note with the word and I'll listen and correct your grammar too."
            ),
            "corrections": corrections,
        }

    if _CORRECT_TRIGGERS.search(raw):
        if corrections:
            return {
                "reply": "Here's the corrected version:\n*" + corrected + "*",
                "corrections": corrections,
            }
        return {
            "reply": "This looks correct to me — nice work!",
            "corrections": [],
        }

    if corrections:
        return {
            "reply": (
                "Good try! Here is the corrected sentence:\n*" + corrected + "*\n"
                "Read it aloud once, then send me a new sentence using the same pattern."
            ),
            "corrections": corrections,
        }

    # Thanglish chat (Tamil typed in Latin letters): SAISH understands it and
    # answers in English so the user keeps practising.
    if is_tanglish(raw) and not corrections and not _CORRECT_TRIGGERS.search(raw):
        return _tanglish_demo_reply(raw)

    low = _norm_short(raw)
    letters = re.findall(r"[A-Za-z]+", raw)

    if not letters:
        return {
            "reply": (
                "Let's keep practising in English! Try telling me one sentence about your day — "
                "for example: _I went to the market in the evening._\n"
                "You can also say *start lesson* for today's practice, or log an expense like _I spent ₹200 on food today_."
            ),
            "corrections": [],
        }

    # Quick WhatsApp replies: acknowledgements, declines, sign-offs.
    if low in _ACK_WORDS:
        return {
            "reply": (
                "Got it! 👍 What would you like to do next? Say *start lesson* for today's English practice, "
                "*menu* to see everything I can do, or send me an English sentence to check."
            ),
            "corrections": [],
        }
    if low in _DECLINE_WORDS:
        return {
            "reply": (
                "Okay, no problem. Whenever you're ready, say *menu* to see how I can help with English, "
                "expenses, tasks and reminders."
            ),
            "corrections": [],
        }
    if low in _BYE_WORDS:
        return {
            "reply": (
                "Bye! 👋 Keep practising a little English every day. Say *hello* whenever you're ready for "
                "another lesson or chat."
            ),
            "corrections": [],
        }
    if low in {"thanglish", "tanglish"} or re.search(
        r"\b(?:thanglish|tanglish)\s+(?:la|pesu|theriyuma|teriyuma|puriyuma|thevai)\b"
        r"|\b(?:pesuviya|pesalam|theriyuma|teriyuma|puriyuma)\b",
        low,
    ):
        return {
            "reply": (
                "Yes — Thanglish is fine! Type in Thanglish whenever you like; I'll understand it and reply in English "
                "so you keep practising.\nFor example: _enna panna mudiyum?_ (what can you do?)"
            ),
            "corrections": [],
        }
    if re.fullmatch(
        r"(?:i\s+(?:don'?t|do not|dont|can'?t|cannot)\s+(?:understand|get it|know|follow)\b.*"
        r"|i(?:'m| am)\s+(?:confused|lost|stuck)|i have no idea.*|i don'?t know anything.*|"
        r"i don'?t know what to (?:say|do|reply|write)|what should i (?:say|reply|write|do).*)",
        low,
    ):
        return {
            "reply": (
                "No worries — feeling stuck is part of learning. 😊\n"
                "Tell me the word or sentence that's confusing you, or send the sentence you want to say in your "
                "language and I'll help you build it in English step by step.\n"
                "Say *start lesson* for guided practice, or *menu* to see everything I can do."
            ),
            "corrections": [],
        }

    # Identity small talk (works even when the AI key is unavailable).
    if re.fullmatch(r"what(?:'s| is) my name|do you know my name|who am i", low):
        if name:
            return {
                "reply": f"You're *{name}*! 😊 Ready to practise some English? Say *start lesson* or *menu*.",
                "corrections": [],
            }
        return {
            "reply": "I don't know your name yet — tell me _call me Asha_ and I'll remember it.",
            "corrections": [],
        }
    if re.fullmatch(r"what(?:'s| is) your name|who are you|what are you", low):
        return {
            "reply": (
                "I'm *SAISH* — your English tutor and everyday personal assistant on WhatsApp. "
                "I help you practise English, track expenses and set tasks and reminders. " + _MENU_HINT
            ),
            "corrections": [],
        }
    if re.fullmatch(r"what(?:'s| is)?\s*(?:happening|happen|up|wrong)|what happened", low):
        return {
            "reply": (
                "Nothing much — I'm right here and ready to help! 😊 Say *start lesson* for today's English practice, "
                "*menu* to see everything I can do, or just tell me about your day in a sentence."
            ),
            "corrections": [],
        }
    if re.search(r"\bvoice\s*(?:notes?|msgs?|messages?|repl(?:y|ies))\b", low) and (
        low.endswith("?") or _QUESTION_START_RE.match(low)
    ):
        return {
            "reply": (
                "Yes — you can send me voice notes anytime and I'll understand them and reply. "
                "I reply in text by default; add _give voice_ to any message (or say _voice on_) when you'd like "
                "a spoken reply too. If voice transcription is temporarily down, just type your message and I'll help as usual."
            ),
            "corrections": [],
        }

    if not has_english_content(raw):
        if len(letters) == 1:
            word = letters[0].lower()
            return {
                "reply": (
                    f"Tell me a bit more about “{raw.strip()}”! Use it in a full sentence and I'll check your grammar — "
                    f"or ask _meaning of {word}_ to look it up."
                ),
                "corrections": [],
            }
        return {
            "reply": (
                "Let's keep practising in English! Try telling me one sentence about your day — "
                "for example: _I went to the market in the evening._\n"
                "You can also say *start lesson* for today's practice, or log an expense like _I spent ₹200 on food today_."
            ),
            "corrections": [],
        }

    if looks_like_unsupported_request(raw):
        return {"reply": _FALLBACK_REPLY, "corrections": []}

    # Greetings and small talk ("Hey how are you", "How are you doing?") are chat,
    # not an English sentence to grade — answer briefly and naturally.
    if _SMALL_TALK_RE.match(raw):
        return {"reply": "I'm doing great, thanks! 😊 How are you?", "corrections": []}

    if raw.rstrip().endswith("?") or _QUESTION_START_RE.match(raw.strip()):
        return {
            "reply": (
                "Good question! I can explain that in detail when an AI key is connected. "
                "In the meantime, try asking *meaning of <word>* for words from the lessons, or send me a sentence and I'll check your grammar."
            ),
            "corrections": [],
        }

    if not _looks_like_practice_sentence(raw):
        return {"reply": _FALLBACK_REPLY, "corrections": []}

    return {
        "reply": "That sentence is clear and correct — well done!",
        "corrections": [],
    }


_TANGLISH_LEFTOVER = re.compile(
    r"\b\w*(?:irukk\w*|pann\w*|soll\w*|paar\w*|padikk\w*|kathukk\w*|thaan|dhaan|vend\w*|illai|illaye|"
    r"poren|pogiren|vaang\w*|kuduth\w*|selavu|enna|epdi|evlo)\b",
    re.I,
)


def _tanglish_demo_reply(raw: str) -> dict[str, Any]:
    """Offline tutor reply for Thanglish input (no LLM key needed)."""
    low = raw.lower()
    if re.search(r"\b(?:english|grammar|speaking|fluency)\b", low) and (
        re.search(r"\b(?:improve|learn|practice|kathukk\w*|katrukk\w*|padikk\w*)\b", low)
        or re.search(r"\b(?:epdi|eppadi|yepdi)\b", low)
    ):
        return {
            "reply": (
                "Great goal! To improve your English a little every day:\n"
                "1. Learn 3 new words and use each in a sentence.\n"
                "2. Read one short paragraph aloud and note new phrases.\n"
                "3. Speak or write 5 sentences daily — I'll correct them.\n\n"
                "Start now: tell me one English sentence about your day, or say *start lesson*."
            ),
            "corrections": [],
        }
    if looks_like_tanglish_question(raw):
        return {
            "reply": (
                "Good question! 😊 I can understand your Thanglish — and I'll always reply in English so you keep practising.\n\n"
                "Try asking it in English too, or ask *meaning of <word>* for a quick explanation. "
                "When an AI key is connected I can explain anything in detail."
            ),
            "corrections": [],
        }
    english = to_english(raw)
    if (
        english
        and english.lower() != low
        and 1 <= len(english.split()) <= 14
        and not _TANGLISH_LEFTOVER.search(english)
    ):
        return {
            "reply": (
                f"I understood you! In English you could say:\n*{english}*\n\n"
                "Now try your own English sentence about today — I'll check the grammar for you."
            ),
            "corrections": [],
        }
    return {
        "reply": (
            "I understood your Thanglish! 😊 Let's say it in English together — "
            "try telling me one sentence in English about your day, for example: _I went to the market in the evening._\n"
            "You can also say *start lesson* for today's practice."
        ),
        "corrections": [],
    }


# ── LLM structured intent + tutoring ───────────────────────────────────

INTENTS = (
    "tutor", "chat", "log_expense", "query_expenses", "delete_last_expense", "create_task",
    "list_tasks", "complete_task", "delete_task", "summary", "start_lesson", "progress",
    "review", "set_level", "unknown",
)


def _intent_system_prompt(name: str | None, level: str, today: str, tz_name: str, now_local: str) -> str:
    return f"""You are SAISH, a friendly English tutor and personal life assistant on WhatsApp for Indian users.
Student's name: {name or 'unknown'}. English level: {level}. Their local date/time: {now_local} ({tz_name}).

Decide what the user's message means and write your reply. Return ONLY valid JSON:
{{
  "intent": one of {json.dumps(list(INTENTS))},
  "reply": "your WhatsApp reply in English (use *bold* sparingly; keep it under 90 words)",
  "corrections": [{{"original": "wrong part", "corrected": "fixed part", "category": "grammar|vocabulary|spelling|sentence", "explanation": "short reason"}}],
  "args": {{}}
}}

Intent guide:
- "tutor": English questions (meaning, grammar explanation, translation, "how do I say…", differences between words), requests to correct/improve English. ALWAYS scan the user's English carefully for real mistakes — even in polite requests or casual chat — and list each in "corrections" with the exact wrong part and fixed part (e.g. "give the permission" → "give me permission"; "go to home" → "go home"; "Can l go" → "Can I go"). Never call a sentence with a clear mistake completely correct; when there is a mistake, name the corrected sentence in "reply". Give a short, accurate reply. Keep it concise: 1-2 sentences; add an example only if the user asks for one.
- "chat": greetings, thanks, small talk, "how are you". Reply warmly and briefly (1-2 sentences); gently invite English practice only when it fits. Never grade a greeting or small talk as an English sentence. Correct any clear mistakes via "corrections".
- "log_expense": the user is recording money they spent: args {{"amount": number in rupees or null, "category": one of Food, Groceries, Transport, Shopping, Bills & Utilities, Rent, Health, Entertainment, Education, Travel, Personal Care, Gifts & Donations, Other, "note": short label, "date": "today"|"yesterday"|"YYYY-MM-DD"}}.
- "query_expenses": asking about spending totals: args {{"period": "today"|"yesterday"|"week"|"last_week"|"month"|"last_month", "category": category or null}}.
- "delete_last_expense": remove the most recently logged expense.
- "create_task": add a to-do / reminder: args {{"title": short task title, "when": natural time phrase from the message or null}}.
- "list_tasks", "summary" (day summary), "start_lesson", "progress", "review" (revise mistakes).
- "complete_task": args {{"index": task number from the pending list}}.
- "delete_task": args {{"index": number}}.
- "set_level": args {{"level": "beginner"|"intermediate"|"advanced"}}.
- "unknown": anything you truly cannot classify; still write a helpful "reply".

For "tutor"/"chat"/"unknown", "reply" must NOT repeat the corrections as a list (the app appends them separately) — just teach/praise naturally.
When the user asks to check or correct a sentence: if it is correct, reply simply "This is correct — well done!" (do NOT suggest adding details, reasons or examples). If it needs fixing, give the corrected sentence and at most a one-line reason; do not ask the student to add more details unless they asked for improvement tips.
Polite address words — Ma'am, Madam, Sir, Ji, Mr, Mrs, Ms — used when speaking to someone (e.g. "Ma'am I came yesterday", "I came yesterday, ma'am") are natural in Indian English. NEVER list them as mistakes, never tell the student to remove them, and do not mark a sentence wrong just because it includes them.
If the user says they want to keep or mention a word or phrase (e.g. "but I want to mention Ma'am"), respect their choice: confirm it is fine and show one natural sentence that includes it (e.g. "Ma'am, I came yesterday." or "I came yesterday, Ma'am."). Do not argue or just give a dictionary definition.
If the message includes a voice-reply request such as "give voice", "reply in voice" or "send a voice note", ignore that phrase when answering — it only asks the app to attach a voice note. Classify and grade the remaining message normally.
Today is {today}. Use this to resolve dates.
The user may write in Thanglish (Tamil words typed in Latin letters, e.g. "inniki food ku 200 selavu aachu", "naalaikku 7 manikku remind pannu", "english epdi improve pannalam"). Understand it and classify the intent exactly as if it were English, but always write "reply" in clear English because you are their English tutor. When the user asks what a Thanglish/Tamil word means ("meaning of seri"), explain that word — do not treat it as a spelling error. Put only real English mistakes in "corrections"; never list Thanglish or Tamil words as mis-spelled English."""


async def llm_understand(
    llm: LLMClient, text: str, *, name: str | None, level: str, today: str, tz_name: str, now_local: str
) -> dict[str, Any] | None:
    """Ask the LLM to classify the message and draft a reply. Returns parsed dict or None."""
    if llm is None or not llm.enabled:
        return None
    messages = [
        {"role": "system", "content": _intent_system_prompt(name, level, today, tz_name, now_local)},
        {"role": "user", "content": text},
    ]
    data = await llm.chat_json(messages, temperature=0.3, max_tokens=550)
    if not isinstance(data, dict):
        return None
    intent = str(data.get("intent") or "unknown").lower().strip()
    if intent not in INTENTS:
        intent = "unknown"
    reply = str(data.get("reply") or "").strip()
    corrections = _corrections_to_dicts(data.get("corrections") or [])
    args = data.get("args") if isinstance(data.get("args"), dict) else {}
    if not reply and intent in ("tutor", "chat", "unknown"):
        return None
    return {"intent": intent, "reply": reply, "corrections": corrections, "args": args}
