"""Aggregates the curated lesson bank and exposes helpers for building plans."""

from __future__ import annotations

from typing import Any

from app.ai import lessons_advanced, lessons_beginner, lessons_intermediate

LEVEL_ORDER = ("beginner", "intermediate", "advanced")
LEVEL_LABELS = {
    "beginner": "Beginner",
    "intermediate": "Intermediate",
    "advanced": "Advanced",
}
LETTERS = "ABCD"

BANK: dict[str, list[dict[str, Any]]] = {
    "beginner": lessons_beginner.LESSONS,
    "intermediate": lessons_intermediate.LESSONS,
    "advanced": lessons_advanced.LESSONS,
}

_EXTRA_FORMS: dict[str, list[str]] = {
    "commute": ["commute", "commutes", "commuted", "commuting"],
    "hurry": ["hurry", "hurries", "hurried", "hurrying"],
    "spend": ["spend", "spent", "spends", "spending"],
    "practice": ["practice", "practices", "practiced", "practicing", "practise", "practising"],
    "prepare": ["prepare", "prepares", "prepared", "preparing"],
    "reply": ["reply", "replies", "replied", "replying"],
    "afford": ["afford", "affords", "affordable", "affording"],
    "avoid": ["avoid", "avoids", "avoided", "avoiding"],
    "comply": ["comply", "complies", "complied", "complying"],
    "apply": ["apply", "applies", "applied", "applying"],
    "accomplish": ["accomplish", "accomplishes", "accomplished", "accomplishing"],
    "procrastinate": ["procrastinate", "procrastinates", "procrastinated", "procrastinating"],
    "interrupt": ["interrupt", "interrupts", "interrupted", "interrupting"],
    "regret": ["regret", "regrets", "regretted", "regretting"],
    "mitigate": ["mitigate", "mitigates", "mitigated", "mitigating"],
    "encompass": ["encompass", "encompasses", "encompassed", "encompassing"],
    "emphasize": ["emphasize", "emphasizes", "emphasized", "emphasizing", "emphasise"],
    "realize": ["realize", "realizes", "realized", "realizing", "realise"],
}


def word_forms(word: str, custom: list[str] | None = None) -> list[str]:
    """All likely surface forms of a vocabulary word, for lenient matching."""
    w = word.lower().strip()
    forms = {w}
    if custom:
        forms.update(f.lower() for f in custom)
    if w in _EXTRA_FORMS:
        forms.update(_EXTRA_FORMS[w])
    # regular inflections
    forms.add(w + "s")
    forms.add(w + "es")
    forms.add(w + "ed")
    forms.add(w + "ing")
    if w.endswith("e"):
        forms.add(w + "d")
        forms.add(w[:-1] + "ing")
    if w.endswith("y") and len(w) > 2:
        forms.add(w[:-1] + "ies")
        forms.add(w[:-1] + "ied")
        forms.add(w[:-1] + "ier")
        forms.add(w[:-1] + "iest")
    if w.endswith("e") and w.endswith("le") is False:
        pass
    return sorted(forms)


def get_lesson(level: str, index: int) -> dict[str, Any]:
    lessons = BANK.get(level) or BANK["intermediate"]
    return lessons[index % len(lessons)]


def lesson_count(level: str) -> int:
    return len(BANK.get(level) or BANK["intermediate"])


def next_topic(level: str, index: int) -> str:
    return get_lesson(level, index)["topic"]


def all_vocab() -> list[dict[str, str]]:
    """Every word in the bank, de-duplicated, in bank order (good distractor pool)."""
    seen: set[str] = set()
    out: list[dict[str, str]] = []
    for level in LEVEL_ORDER:
        for lesson in BANK[level]:
            for w in lesson["vocab"]:
                key = w["word"].lower()
                if key in seen:
                    continue
                seen.add(key)
                out.append(w)
    return out


def validate_bank() -> list[str]:
    """Sanity-check the curated content. Returns a list of problems (empty = OK)."""
    problems: list[str] = []
    for level, lessons in BANK.items():
        if len(lessons) != 10:
            problems.append(f"{level}: expected 10 lessons, found {len(lessons)}")
        for li, lesson in enumerate(lessons):
            tag = f"{level}[{li}] {lesson.get('topic')!r}"
            for key in ("topic", "concept", "examples", "grammar", "vocab", "vocab_quiz", "sentence", "speaking"):
                if key not in lesson:
                    problems.append(f"{tag}: missing {key}")
            if len(lesson.get("grammar", [])) != 2:
                problems.append(f"{tag}: needs exactly 2 grammar items")
            for gi, item in enumerate(lesson.get("grammar", [])):
                opts = item.get("options", [])
                if len(opts) != 4:
                    problems.append(f"{tag} grammar[{gi}]: needs 4 options")
                if item.get("answer") not in list(LETTERS[: len(opts)]):
                    problems.append(f"{tag} grammar[{gi}]: answer {item.get('answer')!r} out of range")
                if len({o.strip().lower() for o in opts}) != len(opts):
                    problems.append(f"{tag} grammar[{gi}]: duplicate options")
                if not item.get("explanation"):
                    problems.append(f"{tag} grammar[{gi}]: missing explanation")
            vocab = lesson.get("vocab", [])
            if len(vocab) != 3:
                problems.append(f"{tag}: needs 3 vocab words")
            for w in vocab:
                for k in ("word", "meaning", "example"):
                    if not w.get(k):
                        problems.append(f"{tag}: vocab word missing {k}")
            q = lesson.get("vocab_quiz", {})
            opts = q.get("options", [])
            if len(opts) != 4:
                problems.append(f"{tag} vocab_quiz: needs 4 options")
            if q.get("answer") not in list(LETTERS[: len(opts)]):
                problems.append(f"{tag} vocab_quiz: answer out of range")
            if len({o.strip().lower() for o in opts}) != len(opts):
                problems.append(f"{tag} vocab_quiz: duplicate options")
            s = lesson.get("sentence", {})
            if not s.get("prompt") or not s.get("target"):
                problems.append(f"{tag} sentence: needs prompt and target")
            sp = lesson.get("speaking", {})
            if not sp.get("prompt"):
                problems.append(f"{tag} speaking: needs prompt")
    return problems
