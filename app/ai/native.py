"""Native-language support: language picker + Hindi/Tamil translation practice.

SAISH teaches English, but learners think in their own language.  This module
holds the small deterministic bank used for the daily *translate* step of the
SuperFluency lesson: a sentence in the learner's native language with one or
more accepted English translations.  Languages without a bank fall back to a
short "what would you say in English?" situation prompt.
"""

from __future__ import annotations

import re
import zlib
from typing import Any

# Order used by the onboarding picker (digits 1–12) and the settings dropdown.
LANGUAGE_ORDER: tuple[str, ...] = (
    "english",
    "hindi",
    "tamil",
    "telugu",
    "kannada",
    "malayalam",
    "marathi",
    "bengali",
    "gujarati",
    "punjabi",
    "odia",
    "urdu",
)

LANGUAGE_LABELS: dict[str, str] = {
    "english": "English",
    "hindi": "Hindi",
    "tamil": "Tamil",
    "telugu": "Telugu",
    "kannada": "Kannada",
    "malayalam": "Malayalam",
    "marathi": "Marathi",
    "bengali": "Bengali",
    "gujarati": "Gujarati",
    "punjabi": "Punjabi",
    "odia": "Odia",
    "urdu": "Urdu",
}

# Native-script names for the picker / settings UI.
LANGUAGE_NATIVE: dict[str, str] = {
    "english": "English",
    "hindi": "हिंदी",
    "tamil": "தமிழ்",
    "telugu": "తెలుగు",
    "kannada": "ಕನ್ನಡ",
    "malayalam": "മലയാളം",
    "marathi": "मराठी",
    "bengali": "বাংলা",
    "gujarati": "ગુજરાતી",
    "punjabi": "ਪੰਜਾਬੀ",
    "odia": "ଓଡ଼ିଆ",
    "urdu": "اردو",
}

_ALIASES: dict[str, tuple[str, ...]] = {
    "english": ("english", "angrezi", "angrez", "angreji"),
    "hindi": ("hindi", "hindhi", "hindi", "हिंदी", "हिन्दी"),
    "tamil": ("tamil", "tamizh", "thamil", "தமிழ்"),
    "telugu": ("telugu", "telgu", "తెలుగు"),
    "kannada": ("kannada", "kannad", "ಕನ್ನಡ"),
    "malayalam": ("malayalam", "malayali", "മലയാളം"),
    "marathi": ("marathi", "marati", "मराठी"),
    "bengali": ("bengali", "bangla", "bangali", "বাংলা"),
    "gujarati": ("gujarati", "gujarathi", "ગુજરાતી"),
    "punjabi": ("punjabi", "panjabi", "ਪੰਜਾਬੀ"),
    "odia": ("odia", "oriya", "odiya", "ଓଡ଼ିଆ"),
    "urdu": ("urdu", "اردو"),
}

_SKIP_WORDS = {"skip", "no", "none", "later", "not now", "anything", "any", "default", "same"}


def label_for(key: str | None) -> str:
    return LANGUAGE_LABELS.get((key or "english").lower(), (key or "English").title())


def language_list() -> list[dict[str, str]]:
    return [
        {"key": k, "label": LANGUAGE_LABELS[k], "native": LANGUAGE_NATIVE[k]}
        for k in LANGUAGE_ORDER
    ]


def parse_language(text: str | None) -> str | None:
    """Map user text ("2", "tamil", "தமிழ்", "in hindi") to a language key."""
    s = re.sub(r"\s+", " ", (text or "").strip().lower())
    if not s:
        return None
    s = s.strip(" .!?,:;")
    if s.isdigit():
        idx = int(s) - 1
        if 0 <= idx < len(LANGUAGE_ORDER):
            return LANGUAGE_ORDER[idx]
        return None
    for key in LANGUAGE_ORDER:
        for alias in _ALIASES[key]:
            a = alias.lower()
            if a.isascii():
                if re.search(rf"(?<![\w]){re.escape(a)}(?![\w])", s):
                    return key
            elif a in s:
                return key
    return None


def parse_language_choice(text: str | None) -> str | None:
    """Strict picker used by settings: only a number or a bare language name."""
    s = re.sub(r"\s+", " ", (text or "").strip().lower()).strip(" .!?,:;")
    if not s:
        return None
    if s.isdigit():
        idx = int(s) - 1
        return LANGUAGE_ORDER[idx] if 0 <= idx < len(LANGUAGE_ORDER) else None
    s = re.sub(r"^(?:in|to|as|please|language)\s+", "", s)
    s = re.sub(r"\s+(?:please|language)$", "", s)
    for key in LANGUAGE_ORDER:
        if s == key or s in (a.lower() for a in _ALIASES[key]):
            return key
    return None


def is_skip_reply(text: str | None) -> bool:
    s = re.sub(r"\s+", " ", (text or "").strip().lower()).strip(" .!?")
    if s in _SKIP_WORDS:
        return True
    return bool(re.match(r"^(?:skip|english|just english|no thanks|not now)\b", s))


# ── Translation banks ─────────────────────────────────────────────────
# Each entry: native-language `source`, an accepted English `target`,
# optional `alternatives`, and a short `explanation` / `hint`.

TRANSLATION_BANKS: dict[str, list[dict[str, Any]]] = {
    "hindi": [
        {
            "source": "मैं हर सुबह चाय पीता हूँ।",
            "target": "I drink tea every morning.",
            "alternatives": ["I drink tea each morning.", "Every morning I drink tea.", "I have tea every morning."],
            "hint": "Present simple for a daily habit. Start with “I drink…”.",
            "explanation": "Use the present simple for habits: I drink tea every morning.",
        },
        {
            "source": "वह रोज़ ऑफिस बस से जाती है।",
            "target": "She goes to the office by bus every day.",
            "alternatives": ["She goes to office by bus every day.", "Every day she goes to the office by bus.", "She goes to the office by bus daily."],
            "hint": "With she, go becomes goes. Use by bus for transport.",
            "explanation": "With he/she/it the verb takes -s: go → goes.",
        },
        {
            "source": "क्या आप मेरी मदद कर सकते हैं?",
            "target": "Can you help me?",
            "alternatives": ["Could you help me?", "Can you please help me?", "Could you please help me?"],
            "hint": "Ask politely with Can you… or Could you…?",
            "explanation": "Use can/could + base verb for polite requests.",
        },
        {
            "source": "मैं कल बाज़ार गया था।",
            "target": "I went to the market yesterday.",
            "alternatives": ["Yesterday I went to the market."],
            "hint": "Past simple of go is went. Say yesterday at the end.",
            "explanation": "Use the past simple with yesterday: go → went.",
        },
        {
            "source": "मुझे भूख लगी है।",
            "target": "I am hungry.",
            "alternatives": ["I'm hungry."],
            "hint": "English uses I am + adjective, not I have…",
            "explanation": "Say “I am hungry”, not “I have hunger”.",
        },
        {
            "source": "यह किताब बहुत दिलचस्प है।",
            "target": "This book is very interesting.",
            "alternatives": ["This book is really interesting.", "This is a very interesting book."],
            "hint": "This book + is + very + adjective.",
            "explanation": "Use very + adjective: very interesting.",
        },
        {
            "source": "मैं कल आपसे मिलूँगा।",
            "target": "I will meet you tomorrow.",
            "alternatives": ["I'll meet you tomorrow.", "I will see you tomorrow.", "I'll see you tomorrow."],
            "hint": "Future: will + base verb (will meet).",
            "explanation": "Use will + base verb for the future.",
        },
        {
            "source": "कृपया खिड़की बंद कर दीजिए।",
            "target": "Please close the window.",
            "alternatives": ["Could you please close the window?", "Please shut the window."],
            "hint": "Start with Please and use the verb close.",
            "explanation": "Polite requests start with please + verb.",
        },
    ],
    "tamil": [
        {
            "source": "நான் தினமும் காலையில் தேநீர் குடிப்பேன்.",
            "target": "I drink tea every morning.",
            "alternatives": ["I drink tea each morning.", "Every morning I drink tea.", "I have tea every morning."],
            "hint": "Present simple for a daily habit. Start with “I drink…”.",
            "explanation": "Use the present simple for habits: I drink tea every morning.",
        },
        {
            "source": "அவள் தினமும் பேருந்தில் அலுவலகம் செல்வாள்.",
            "target": "She goes to the office by bus every day.",
            "alternatives": ["She goes to office by bus every day.", "Every day she goes to the office by bus.", "She goes to the office by bus daily."],
            "hint": "With she, go becomes goes. Use by bus for transport.",
            "explanation": "With he/she/it the verb takes -s: go → goes.",
        },
        {
            "source": "நீங்கள் எனக்கு உதவ முடியுமா?",
            "target": "Can you help me?",
            "alternatives": ["Could you help me?", "Can you please help me?", "Could you please help me?"],
            "hint": "Ask politely with Can you… or Could you…?",
            "explanation": "Use can/could + base verb for polite requests.",
        },
        {
            "source": "நான் நேற்று கடைக்குச் சென்றேன்.",
            "target": "I went to the market yesterday.",
            "alternatives": ["Yesterday I went to the market."],
            "hint": "Past simple of go is went. Say yesterday at the end.",
            "explanation": "Use the past simple with yesterday: go → went.",
        },
        {
            "source": "எனக்கு பசி இருக்கிறது.",
            "target": "I am hungry.",
            "alternatives": ["I'm hungry."],
            "hint": "English uses I am + adjective, not I have…",
            "explanation": "Say “I am hungry”, not “I have hunger”.",
        },
        {
            "source": "இந்த புத்தகம் மிகவும் சுவாரஸ்யமாக உள்ளது.",
            "target": "This book is very interesting.",
            "alternatives": ["This book is really interesting.", "This is a very interesting book."],
            "hint": "This book + is + very + adjective.",
            "explanation": "Use very + adjective: very interesting.",
        },
        {
            "source": "நாளை நான் உங்களைச் சந்திப்பேன்.",
            "target": "I will meet you tomorrow.",
            "alternatives": ["I'll meet you tomorrow.", "I will see you tomorrow.", "I'll see you tomorrow."],
            "hint": "Future: will + base verb (will meet).",
            "explanation": "Use will + base verb for the future.",
        },
        {
            "source": "தயவுசெய்து ஜன்னலை மூடுங்கள்.",
            "target": "Please close the window.",
            "alternatives": ["Could you please close the window?", "Please shut the window."],
            "hint": "Start with Please and use the verb close.",
            "explanation": "Polite requests start with please + verb.",
        },
    ],
}

# Used for English and any language without a translation bank yet.
FALLBACK_BANK: list[dict[str, Any]] = [
    {
        "prompt": "You are at a café and want a cup of tea. What do you say to the waiter?",
        "target": "I would like a cup of tea, please.",
        "alternatives": ["I'd like a cup of tea, please.", "Can I have a cup of tea, please?", "Could I have a cup of tea, please?", "I would like a cup of tea."],
        "hint": "Start with “I would like…” or “Can I have…, please?”.",
        "explanation": "Use “I would like…” or “Can I have…, please?” for polite orders.",
    },
    {
        "prompt": "Someone asks, “How are you?” Give a short, friendly answer.",
        "target": "I am fine, thank you.",
        "alternatives": ["I'm fine, thank you.", "I am good, thank you.", "I'm good, thanks.", "I am fine, thanks.", "I'm fine, thanks."],
        "hint": "I am fine / I'm good — then thank them.",
        "explanation": "A simple “I'm fine, thank you” is always natural.",
    },
    {
        "prompt": "Ask a shopkeeper for the price of a shirt.",
        "target": "How much is this shirt?",
        "alternatives": ["How much does this shirt cost?", "What is the price of this shirt?", "How much is that shirt?"],
        "hint": "Start with “How much…?”.",
        "explanation": "Ask “How much is this…?” for a price.",
    },
    {
        "prompt": "Tell a friend that you are happy to see them.",
        "target": "I am happy to see you.",
        "alternatives": ["I'm happy to see you.", "It is nice to see you.", "It's nice to see you.", "I am glad to see you.", "I'm glad to see you."],
        "hint": "Start with “I am happy…”.",
        "explanation": "Use “happy/glad to see you”.",
    },
    {
        "prompt": "You want to go home early. Ask your manager politely.",
        "target": "Can I go home early today?",
        "alternatives": ["May I go home early today?", "Could I go home early today?", "Can I leave early today?", "Could I leave early today, please?"],
        "hint": "Ask with “Can I…?”.",
        "explanation": "Use “Can I…?” to ask for permission.",
    },
    {
        "prompt": "You are late. Say sorry and explain that the bus was late.",
        "target": "Sorry, the bus was late.",
        "alternatives": ["I am sorry, the bus was late.", "I'm sorry, the bus was late.", "Sorry I am late, the bus was late.", "Sorry, I am late because the bus was late."],
        "hint": "Say Sorry, then the bus was late (past simple of be = was).",
        "explanation": "Use was for the past of is: the bus was late.",
    },
]


def _stable_index(seed: str, n: int) -> int:
    if n <= 0:
        return 0
    return zlib.crc32(seed.encode("utf-8")) % n


def translation_item(native_language: str | None, seed: str) -> dict[str, Any]:
    """Deterministically pick a translate exercise for the learner's language."""
    lang = (native_language or "english").lower()
    bank = TRANSLATION_BANKS.get(lang)
    if bank:
        entry = bank[_stable_index(f"translate:{lang}:{seed}", len(bank))]
        label = label_for(lang)
        return {
            "native_language": lang,
            "lang_label": label,
            "fallback": False,
            "source": entry["source"],
            "target": entry["target"],
            "alternatives": list(entry.get("alternatives", [])),
            "hint": entry.get("hint", ""),
            "explanation": entry.get("explanation", ""),
            "question": f"Translate into English ({label}):\n“{entry['source']}”",
        }
    entry = FALLBACK_BANK[_stable_index(f"fallback:{lang}:{seed}", len(FALLBACK_BANK))]
    label = label_for(lang)
    return {
        "native_language": lang,
        "lang_label": label,
        "fallback": True,
        "source": "",
        "target": entry["target"],
        "alternatives": list(entry.get("alternatives", [])),
        "hint": entry.get("hint", ""),
        "explanation": entry.get("explanation", ""),
        "question": f"Say it in English ({label}): {entry['prompt']}",
    }
