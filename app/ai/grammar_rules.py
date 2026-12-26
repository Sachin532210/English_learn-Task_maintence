"""Rule-based grammar checker for common learner errors (especially Indian English).

Used in two places:
  * free-form chat when no LLM is configured (demo mode)
  * as extra corrections alongside LLM feedback

Each rule returns human-readable corrections with a short explanation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from typing import Optional


@dataclass
class Correction:
    original: str
    corrected: str
    category: str
    explanation: str

    def dict(self) -> dict:
        return asdict(self)


# ── Word maps ────────────────────────────────────────────────────────────

WRONG_PAST = {
    "goed": "went", "buyed": "bought", "eated": "ate", "runned": "ran", "comed": "came",
    "bringed": "brought", "teached": "taught", "thinked": "thought", "drinked": "drank",
    "writed": "wrote", "taked": "took", "gived": "gave", "maked": "made", "getted": "got",
    "speaked": "spoke", "breaked": "broke", "catched": "caught", "sayed": "said",
    "telled": "told", "feelt": "felt", "sleeped": "slept", "sendded": "sent",
    "spended": "spent", "finded": "found", "leaved": "left", "sitted": "sat",
    "standed": "stood", "knowed": "knew", "begined": "began", "choosed": "chose",
    "drived": "drove", "meeted": "met", "payed": "paid", "keeped": "kept", "builded": "built",
}

BASE_FROM_PAST = {
    "went": "go", "came": "come", "ate": "eat", "saw": "see", "bought": "buy", "took": "take",
    "gave": "give", "made": "make", "got": "get", "had": "have", "did": "do", "said": "say",
    "told": "tell", "knew": "know", "thought": "think", "found": "find", "left": "leave",
    "felt": "feel", "met": "meet", "paid": "pay", "sent": "send", "spent": "spend",
    "wrote": "write", "drank": "drink", "spoke": "speak", "ran": "run", "sat": "sit",
    "stood": "stand", "began": "begin", "chose": "choose", "drove": "drive", "broke": "break",
    "caught": "catch", "taught": "teach", "brought": "bring", "slept": "sleep", "woke": "wake",
    "had": "have", "has": "have", "goes": "go", "does": "do", "likes": "like", "wants": "want",
    "needs": "need", "watched": "watch", "played": "play", "worked": "work", "walked": "walk",
    "talked": "talk", "called": "call", "asked": "ask", "helped": "help", "looked": "look",
    "studied": "study", "tried": "try", "used": "use", "started": "start", "finished": "finish",
    "cooked": "cook", "cleaned": "clean", "visited": "visit", "enjoyed": "enjoy",
    "planned": "plan", "applied": "apply", "arrived": "arrive", "waited": "wait",
    "changed": "change", "moved": "move", "opened": "open", "closed": "close",
    "turned": "turn", "learned": "learn", "learnt": "learn", "liked": "like", "wanted": "want",
    "needed": "need", "looked": "look", "completed": "complete", "decided": "decide",
}

BASE_FROM_THIRD = {
    "goes": "go", "likes": "like", "wants": "want", "needs": "need", "has": "have",
    "does": "do", "makes": "make", "takes": "take", "plays": "play", "works": "work",
    "lives": "live", "knows": "know", "thinks": "think", "watches": "watch",
    "studies": "study", "writes": "write", "reads": "read", "speaks": "speak",
    "eats": "eat", "comes": "come", "drinks": "drink", "gives": "give", "gets": "get",
    "says": "say", "tells": "tell", "feels": "feel", "sleeps": "sleep", "walks": "walk",
    "runs": "run", "sits": "sit", "stands": "stand", "buys": "buy", "pays": "pay",
    "spends": "spend", "helps": "help", "loves": "love", "tries": "try", "uses": "use",
    "calls": "call", "asks": "ask", "looks": "look", "seems": "seem", "becomes": "become",
    "teaches": "teach", "starts": "start", "finishes": "finish", "arrives": "arrive",
    "sings": "sing", "sends": "send", "brings": "bring", "finds": "find", "leaves": "leave",
    "drives": "drive", "swims": "swim", "throws": "throw", "catches": "catch", "buys": "buy",
    "keeps": "keep", "meets": "meet", "opens": "open", "closes": "close", "plans": "plan",
    "travels": "travel", "orders": "order", "thanks": "thank", "smiles": "smile", "laughs": "laugh",
    "listens": "listen", "waits": "wait", "jumps": "jump", "kicks": "kick", "dances": "dance",
    "saves": "save", "shares": "share", "shops": "shop", "rests": "rest", "hopes": "hope",
}

BASE_TO_PAST = {
    "go": "went", "come": "came", "eat": "ate", "buy": "bought", "take": "took", "see": "saw",
    "watch": "watched", "play": "played", "study": "studied", "work": "worked", "meet": "met",
    "call": "called", "visit": "visited", "do": "did", "have": "had", "make": "made",
    "get": "got", "give": "gave", "tell": "told", "say": "said", "drink": "drank",
    "write": "wrote", "read": "read", "sleep": "slept", "wake": "woke", "send": "sent",
    "spend": "spent", "bring": "brought", "think": "thought", "know": "knew", "feel": "felt",
    "find": "found", "leave": "left", "run": "ran", "sit": "sat", "stand": "stood",
    "speak": "spoke", "drive": "drove", "cook": "cooked", "clean": "cleaned", "wash": "washed",
    "finish": "finished", "start": "started", "like": "liked", "want": "wanted",
    "need": "needed", "help": "helped", "talk": "talked", "ask": "asked", "look": "looked",
    "stay": "stayed", "plan": "planned", "travel": "travelled", "attend": "attended",
    "arrive": "arrived", "order": "ordered", "pay": "paid", "buy": "bought", "attend": "attended",
}

_THIRD_SINGULAR = {
    "go": "goes", "come": "comes", "eat": "eats", "like": "likes", "want": "wants",
    "need": "needs", "have": "has", "do": "does", "make": "makes", "take": "takes",
    "play": "plays", "work": "works", "live": "lives", "know": "knows", "think": "thinks",
    "watch": "watches", "study": "studies", "write": "writes", "read": "reads",
    "speak": "speaks", "teach": "teaches", "drink": "drinks", "give": "gives", "get": "gets",
    "say": "says", "tell": "tells", "feel": "feels", "sleep": "sleeps", "walk": "walks",
    "run": "runs", "sit": "sits", "stand": "stands", "buy": "buys", "pay": "pays",
    "spend": "spends", "help": "helps", "love": "loves", "try": "tries", "use": "uses",
    "call": "calls", "ask": "asks", "look": "looks", "seem": "seems", "become": "becomes",
    "start": "starts", "finish": "finishes", "arrive": "arrives", "order": "orders",
    "wake": "wakes", "send": "sends", "bring": "brings", "find": "finds", "leave": "leaves",
}

_NOUN_PLURALS = {
    "friend": "friends", "book": "books", "teacher": "teachers", "student": "students",
    "brother": "brothers", "sister": "sisters", "colleague": "colleagues", "cousin": "cousins",
    "uncle": "uncles", "aunt": "aunts", "neighbour": "neighbours", "neighbor": "neighbors",
    "dream": "dreams", "goal": "goals", "reason": "reasons", "problem": "problems",
    "idea": "ideas", "team": "teams", "member": "members", "city": "cities", "country": "countries",
    "favourite": "favourites", "favorite": "favorites", "hobby": "hobbies", "way": "ways",
    "thing": "things", "person": "people", "place": "places", "teacher": "teachers",
}
# After "one of my friends…" the head of the subject is "one", so the verb stays singular.
_ONE_OF_VERBS = {v: v for v in ("is", "was", "has", "does", "goes", "comes", "lives", "works",
                                "likes", "wants", "needs", "plays", "speaks")}

# Irregular past forms that can never be a subject, safe to fix after a modal or auxiliary.
_IRREGULAR_BASES = {
    "went": "go", "came": "come", "ate": "eat", "saw": "see", "bought": "buy", "took": "take",
    "gave": "give", "made": "make", "got": "get", "had": "have", "did": "do", "said": "say",
    "told": "tell", "knew": "know", "thought": "think", "found": "find", "left": "leave",
    "felt": "feel", "met": "meet", "paid": "pay", "sent": "send", "spent": "spend",
    "wrote": "write", "drank": "drink", "spoke": "speak", "ran": "run", "sat": "sit",
    "stood": "stand", "began": "begin", "chose": "choose", "drove": "drive", "broke": "break",
    "caught": "catch", "taught": "teach", "brought": "bring", "slept": "sleep", "woke": "wake",
}
_MODALS = r"(?:can|could|will|would|should|must|may|might|shall|cannot|can't|couldn't|won't|wouldn't|shouldn't|mustn't|mightn't)"
_MODAL_RE = re.compile(r"\b(" + _MODALS + r")\s+([a-z]+)\b", re.I)

_PLACE_NAMES = (
    "english", "hindi", "india", "indian", "delhi", "mumbai", "bengaluru", "bangalore", "chennai",
    "kolkata", "hyderabad", "pune", "gurgaon", "noida", "kerala", "punjab", "rajasthan", "gujarat",
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
    "january", "february", "march", "april", "june", "july", "august", "september", "october",
    "november", "december",
)
_PLACE_RE = re.compile(r"\b(" + "|".join(_PLACE_NAMES) + r")\b", re.I)

# "I am go to office" → "I am going to office". Only explicit pronoun + be + base verb
# (so "This is work" or "They are like brothers" are never touched).
_BE_BASE_ING = {
    "go": "going", "come": "coming", "eat": "eating", "want": "wanting", "need": "needing",
    "play": "playing", "work": "working", "live": "living", "know": "knowing", "think": "thinking",
    "watch": "watching", "study": "studying", "write": "writing", "read": "reading",
    "speak": "speaking", "drink": "drinking", "give": "giving", "get": "getting", "say": "saying",
    "tell": "telling", "feel": "feeling", "sleep": "sleeping", "walk": "walking", "run": "running",
    "sit": "sitting", "stand": "standing", "buy": "buying", "pay": "paying", "spend": "spending",
    "try": "trying", "use": "using", "call": "calling", "ask": "asking", "look": "looking",
    "make": "making", "take": "taking", "have": "having", "do": "doing",
}

_STATIVE_HAVE_SKIP = (
    "lunch", "dinner", "breakfast", "tea", "coffee", "fun", "party", "meeting", "bath", "shower",
    "snack", "snacks", "meal", "drink", "drinks", "time", "trouble", "difficulty", "problem",
    "problems", "good", "great", "nice", "wonderful", "rest", "break", "look", "word", "chat",
    "conversation", "argument", "fight", "discussion", "class", "lesson", "test", "exam",
    "operation", "surgery", "cold", "fever", "headache", "pain", "work", "business", "holiday",
    "vacation", "baby", "walk", "ride", "swim", "nap", "sleep", "dream", "feeling", "thought",
    "idea", "plan", "chance", "opportunity", "try", "go", "look",
)

_A_VOWEL_SOUND = (
    "apple", "orange", "egg", "hour", "honest", "honour", "umbrella", "engineer", "actor",
    "actor", "artist", "idea", "island", "owl", "elephant", "ice cream", "airport", "option",
    "example", "interview", "email", "offer", "amazing", "interesting", "important", "easy",
    "old", "early", "introvert", "extrovert", "MBA", "FIR", "RTI", "IPS", "IAS", "LLM", "NRI",
    "MLA", "MP", "X-ray", "SMS", "FAQ", "IQ", "MLA", "upgrade", "uncle", "aunt",
)
_A_CONSONANT_SOUND = (
    "university", "uniform", "union", "unique", "useful", "user", "European", "european",
    "one", "once", "unit", "united", "usual", "ukulele", "utility", "US", "U.S.", "hotel",
    "hospital", "history", "happy", "house", "home", "hill", "hero", "heavy", "holiday",
    "hand", "heart", "high", "huge", "hundred", "hair", "bike", "car", "book", "pen", "table",
    "chair", "teacher", "student", "doctor", "man", "woman", "boy", "girl", "friend", "big",
    "small", "good", "bad", "nice", "new", "red", "blue", "green", "young", "tall", "short",
    "fast", "slow", "busy", "free", "daily", "week", "month", "year", "question", "movie",
)
_A_VOWEL_RE = re.compile(r"\b(a)\s+(" + "|".join(re.escape(w) for w in _A_VOWEL_SOUND) + r")\b", re.I)
_AN_CONSONANT_RE = re.compile(r"\b(an)\s+(" + "|".join(re.escape(w) for w in _A_CONSONANT_SOUND) + r")\b", re.I)

_UNCOUNTABLE_PLURALS = {
    "informations": "information", "advices": "advice", "furnitures": "furniture",
    "luggages": "luggage", "equipments": "equipment", "homeworks": "homework",
    "knowledges": "knowledge", "softwares": "software", "staffs": "staff",
    "traffics": "traffic", "moneys": "money", "newses": "news", "breads": "bread",
    "rices": "rice", "waters": "water", "electricities": "electricity",
}
_MANY_MUCH_MASS = {
    "money": "money", "water": "water", "rice": "rice", "sugar": "sugar", "time": "time",
    "traffic": "traffic", "information": "information", "advice": "advice",
    "furniture": "furniture", "luggage": "luggage", "work": "work", "homework": "homework",
    "bread": "bread", "electricity": "electricity", "salt": "salt", "milk": "milk",
    "tea": "tea", "coffee": "coffee", "patience": "patience", "equipment": "equipment",
    "software": "software", "garbage": "garbage", "pollution": "pollution", "noise": "noise",
}
_MUCH_MANY_C = {
    "people": "people", "books": "books", "friends": "friends", "things": "things",
    "places": "places", "cars": "cars", "students": "students", "shops": "shops",
    "problems": "problems", "questions": "questions", "apples": "apples", "coins": "coins",
    "expenses": "expenses", "tasks": "tasks", "messages": "messages", "calls": "calls",
    "emails": "emails", "days": "days", "mistakes": "mistakes", "words": "words",
    "sentences": "sentences", "opportunities": "opportunities", "jobs": "jobs",
    "options": "options", "ideas": "ideas", "cities": "cities", "countries": "countries",
    "hours": "hours", "minutes": "minutes", "rupees": "rupees", "dollars": "dollars",
}
_PROFESSIONS = (
    "student", "teacher", "engineer", "doctor", "nurse", "driver", "manager", "developer",
    "designer", "accountant", "lawyer", "farmer", "chef", "singer", "writer", "businessman",
    "worker", "clerk", "officer", "soldier", "banker", "scientist", "professor", "pilot",
    "entrepreneur", "architect", "consultant", "analyst", "intern", "housewife",
)
_STATES = (
    "from", "in", "at", "here", "there", "hungry", "tired", "happy", "sad", "busy", "ready",
    "interested", "good", "fine", "sorry", "sure", "excited", "bored", "angry", "free",
    "available", "married", "single", "afraid", "worried", "confused", "nervous",
)
_DAYPARTS = {"morning": "morning", "afternoon": "afternoon", "evening": "evening", "night": "night"}

_PAST_TIME_RE = r"(?:yesterday|last night|last week|last month|last year|last sunday|last monday|last tuesday|last wednesday|last thursday|last friday|last saturday)"
_SUBJECTS = r"(?:i|we|they|he|she|it|you|[A-Z][a-z]+)"
_AUX_BEFORE = re.compile(
    r"(?:\b(?:did|does|do|will|would|can|could|should|must|may|might|shall|to|let|lets|make|makes|made|help|helps|helped|not|don't|doesn't|didn't|won't|can't|cannot|never|please)\s+)$",
    re.I,
)


def _preserve_case(original: str, replacement: str) -> str:
    if original[:1].isupper() and replacement[:1].islower():
        return replacement[0].upper() + replacement[1:]
    if original.isupper() and len(original) > 1:
        return replacement.upper()
    return replacement


def _pluralize(word: str) -> str:
    low = word.lower()
    if low in _NOUN_PLURALS:
        return _NOUN_PLURALS[low]
    if low.endswith("y") and low[-2:-1] not in "aeiou":
        return word[:-1] + "ies"
    if low.endswith(("s", "sh", "ch", "x", "z")):
        return word + "es"
    return word + "s"


Rule = tuple  # (pattern, handler, category)


def _simple_lookup_rule(pattern: re.Pattern[str], lookup: dict[str, str], category: str, explanation: str):
    def run(text: str) -> tuple[str, list[Correction]]:
        corrections: list[Correction] = []

        def repl(m: re.Match[str]) -> Optional[str]:
            if pattern.groups >= 2:
                prefix = m.group(1)
                word = m.group(2)
            else:
                prefix = ""
                word = m.group(1)
            fixed_word = lookup.get(word.lower())
            if not fixed_word:
                return None
            fixed = _preserve_case(word, fixed_word)
            corrections.append(Correction(m.group(0), f"{prefix}{fixed}", category, explanation))
            return f"{prefix}{fixed}"

        new = pattern.sub(repl, text)
        return new, corrections

    return run


# ── Rules ────────────────────────────────────────────────────────────────
# Each rule: (callable(text) -> (text, corrections))

_R_IRREGULAR = _simple_lookup_rule(
    re.compile(r"\b(" + "|".join(sorted(WRONG_PAST, key=len, reverse=True)) + r")\b", re.I),
    WRONG_PAST, "grammar",
    "Some verbs are irregular in the past simple — they don't take -ed. Learn the correct past form as a pair (go → went).",
)


_BASE_PAST_FOR_AUX = {**BASE_FROM_PAST, **_IRREGULAR_BASES}


def _rule_aux_past_after(text: str) -> tuple[str, list[Correction]]:
    """'didn't went' → 'didn't go', 'doesn't likes' → 'doesn't like', 'did you went' → 'did you go'."""
    corrections: list[Correction] = []
    out = text

    # aux + verb directly: "didn't went", "doesn't likes", "does not goes"
    pat = re.compile(
        r"\b(did not|does not|do not|didn't|doesn't|don't|did|does|do)\s+([a-z]+)\b", re.I
    )
    pos = 0
    while True:
        m = pat.search(out, pos)
        if not m:
            break
        aux, verb = m.group(1), m.group(2)
        low = verb.lower()
        fixed_word = _BASE_PAST_FOR_AUX.get(low)
        if fixed_word:
            fixed = _preserve_case(verb, fixed_word)
            original = m.group(0)
            replacement = f"{aux} {fixed}"
            aux_low = aux.lower()
            if aux_low.startswith(("did", "do")):
                expl = "After did/didn't/do/does, use the base verb: 'didn't go', not 'didn't went'; 'doesn't like', not 'doesn't likes'."
            else:
                expl = "In questions and negatives with do/does/did, use the base verb: 'Does she like…?', not 'Does she likes…?'"
            corrections.append(Correction(original, replacement, "grammar", expl))
            out = out[: m.start()] + replacement + out[m.end():]
            pos = m.start() + len(replacement)
        else:
            pos = m.end()

    # aux + subject + verb: "Did you went…?" / "Does she likes…?"
    pat_q = re.compile(
        r"\b(did|does|do)\s+(i|you|we|they|he|she|it|[A-Z][a-z]+)\s+([a-z]+)\b", re.I
    )
    pos = 0
    while True:
        m = pat_q.search(out, pos)
        if not m:
            break
        aux, subj, verb = m.group(1), m.group(2), m.group(3)
        low = verb.lower()
        fixed_word = _BASE_PAST_FOR_AUX.get(low) or BASE_FROM_THIRD.get(low)
        if fixed_word and subj.lower() not in ("dinner", "lunch", "work", "homework"):
            fixed = _preserve_case(verb, fixed_word)
            replacement = f"{aux} {subj} {fixed}"
            corrections.append(Correction(
                m.group(0), replacement, "grammar",
                "In questions with do/does/did, use the base verb: 'Did you go…?', not 'Did you went…?'; 'Does she like…?', not 'Does she likes…?'.",
            ))
            out = out[: m.start()] + replacement + out[m.end():]
            pos = m.start() + len(replacement)
        else:
            pos = m.end()
    return out, corrections


def _rule_modal_verb(text: str) -> tuple[str, list[Correction]]:
    """'She can sings', 'You should to study', 'would went' → base verb after a modal."""
    corrections: list[Correction] = []
    out = text

    # modal + "to" + verb → drop "to"
    rx = re.compile(r"\b(" + _MODALS + r")\s+to\s+([a-z]+)\b", re.I)
    for m in reversed(list(rx.finditer(out))):
        fixed = f"{m.group(1)} {m.group(2)}"
        corrections.append(Correction(m.group(0), fixed, "grammar",
                                      "A modal verb is followed directly by the base verb: 'should go', not 'should to go'."))
        out = out[: m.start()] + fixed + out[m.end():]

    # modal + inflected verb → base verb
    pos = 0
    while True:
        m = _MODAL_RE.search(out, pos)
        if not m:
            break
        modal, verb = m.group(1), m.group(2)
        low = verb.lower()
        fixed_word = None
        if low in BASE_FROM_THIRD:
            fixed_word = BASE_FROM_THIRD[low]
        elif low in _IRREGULAR_BASES and low not in ("had", "did", "got", "made", "left", "found", "felt", "met"):
            fixed_word = _IRREGULAR_BASES[low]
        if fixed_word:
            fixed = _preserve_case(verb, fixed_word)
            replacement = f"{modal} {fixed}"
            corrections.append(Correction(m.group(0), replacement, "grammar",
                                          "Use the base verb (without -s or -ed) after a modal: 'can sing', 'will go', 'would have'."))
            out = out[: m.start()] + replacement + out[m.end():]
            pos = m.start() + len(replacement)
        else:
            pos = m.end()
    return out, corrections


def _rule_subject_verb(text: str) -> tuple[str, list[Correction]]:
    corrections: list[Correction] = []
    out = text

    # he/she/it + base verb → third-person singular (skip after auxiliaries/modals/to)
    pat3 = re.compile(r"\b(he|she|it)\s+(" + "|".join(sorted(_THIRD_SINGULAR, key=len, reverse=True)) + r")\b", re.I)
    pos = 0
    while True:
        m = pat3.search(out, pos)
        if not m:
            break
        before = out[: m.start()]
        if _AUX_BEFORE.search(before):
            pos = m.end()
            continue
        verb = m.group(2)
        fixed = _preserve_case(verb, _THIRD_SINGULAR[verb.lower()])
        replacement = f"{m.group(1)} {fixed}"
        corrections.append(Correction(
            m.group(0), replacement, "grammar",
            "With he/she/it in the present simple, add -s or -es to the verb: 'she goes', 'he likes'.",
        ))
        out = out[: m.start()] + replacement + out[m.end():]
        pos = m.start() + len(replacement)

    # I/we/you/they + third-person verb → base verb
    patp = re.compile(r"\b(i|we|you|they)\s+(" + "|".join(sorted(BASE_FROM_THIRD, key=len, reverse=True)) + r")\b", re.I)
    pos = 0
    while True:
        m = patp.search(out, pos)
        if not m:
            break
        before = out[: m.start()]
        if _AUX_BEFORE.search(before):
            pos = m.end()
            continue
        verb = m.group(2)
        fixed = _preserve_case(verb, BASE_FROM_THIRD[verb.lower()])
        replacement = f"{m.group(1)} {fixed}"
        corrections.append(Correction(
            m.group(0), replacement, "grammar",
            "With I/you/we/they in the present simple, use the base verb without -s: 'they go', 'I have'.",
        ))
        out = out[: m.start()] + replacement + out[m.end():]
        pos = m.start() + len(replacement)

    # he/she/it don't → doesn't ; I/we/they doesn't → don't
    for subj, wrong, right in (("he", "don't", "doesn't"), ("she", "don't", "doesn't"), ("it", "don't", "doesn't"),
                               ("i", "doesn't", "don't"), ("we", "doesn't", "don't"), ("they", "doesn't", "don't"), ("you", "doesn't", "don't")):
        rx = re.compile(rf"\b({subj})\s+{re.escape(wrong)}\b", re.I)
        for m in list(rx.finditer(out)):
            rep = f"{m.group(1)} {right}"
            corrections.append(Correction(m.group(0), rep, "grammar",
                                          "Use 'doesn't' with he/she/it and 'don't' with I/you/we/they."))
            out = out[: m.start()] + rep + out[m.end():]

    # people is / everyone are …
    for wrong, right, expl in (
        (r"\bpeople\s+is\b", "people are", "'People' is plural, so use 'people are'."),
        (r"\b(?:everyone|everybody|someone|somebody|nobody|anyone|anybody)\s+are\b", None, "Words like 'everyone' and 'everybody' take a singular verb: 'everyone is'."),
        (r"\b(?:everyone|everybody|someone|somebody|nobody|anyone|anybody)\s+have\b", None, "Use 'has' with 'everyone/everybody': 'everyone has'."),
    ):
        rx = re.compile(wrong, re.I)
        for m in list(rx.finditer(out)):
            base = m.group(0)
            if right is None:
                rep = re.sub(r"\bare\b", "is", base, flags=re.I)
                rep = re.sub(r"\bhave\b", "has", rep, flags=re.I)
            else:
                rep = right
            corrections.append(Correction(base, rep, "grammar", expl))
            out = out[: m.start()] + rep + out[m.end():]
    return out, corrections


def _rule_past_time(text: str) -> tuple[str, list[Correction]]:
    """'Yesterday I go…' / 'I go yesterday' → past simple."""
    corrections: list[Correction] = []
    verbs = "|".join(sorted(BASE_TO_PAST, key=len, reverse=True))
    out = text

    def make_repl(m: re.Match[str], verb_group: int, time_group: int) -> str:
        verb = m.group(verb_group)
        fixed = _preserve_case(verb, BASE_TO_PAST[verb.lower()])
        groups = list(m.groups())
        groups[verb_group - 1] = fixed
        # rebuild by slicing the match
        start, end = m.span(verb_group)
        new_match = m.group(0)[: start - m.start()] + fixed + m.group(0)[end - m.start():]
        corrections.append(Correction(m.group(0), new_match, "grammar",
                                      "With a finished past time like 'yesterday' or 'last week', use the past simple: 'went', not 'go'."))
        return new_match

    # "Yesterday I go to office."  (time first)
    pat1 = re.compile(rf"\b({_PAST_TIME_RE})\s*,?\s+(i|we|they|he|she|you)\s+({verbs})\b", re.I)
    pos = 0
    while True:
        m = pat1.search(out, pos)
        if not m:
            break
        before = out[: m.start()]
        if re.search(r"\b(?:did|do|does|will|would|can|could|should|to)\s*$", before, re.I):
            pos = m.end()
            continue
        new = make_repl(m, 3, 1)
        out = out[: m.start()] + new + out[m.end():]
        pos = m.start() + len(new)

    # "I go to office yesterday."  (time last)
    pat2 = re.compile(rf"\b(i|we|they|he|she|you)\s+({verbs})\b([^.?!]*?)\b({_PAST_TIME_RE})\b", re.I)
    pos = 0
    while True:
        m = pat2.search(out, pos)
        if not m:
            break
        before = out[: m.start()]
        if _AUX_BEFORE.search(before):
            pos = m.end()
            continue
        new = make_repl(m, 2, 4)
        out = out[: m.start()] + new + out[m.end():]
        pos = m.start() + len(new)
    return out, corrections


def _rule_fixed_phrases(text: str) -> tuple[str, list[Correction]]:
    corrections: list[Correction] = []
    out = text
    rules = [
        (r"\bam\s+agree\b", "agree", "grammar", "'Agree' is a verb, so say 'I agree' — not 'I am agree'."),
        (r"\b(discuss(?:ed|ing|es)?)\s+about\b", r"\1", "grammar", "'Discuss' takes a direct object: 'discuss the plan', not 'discuss about the plan'."),
        (r"\breturn\s+back\b", "return", "grammar", "'Return' already means 'go back', so 'return back' is redundant."),
        (r"\brevert\s+back\b", "reply", "vocabulary", "Use 'reply' or 'get back to you' — 'revert back' is not standard English."),
        (r"\bmore\s+better\b", "better", "grammar", "Don't use 'more' with a comparative: 'better', not 'more better'."),
        (r"\bmost\s+best\b", "best", "grammar", "Use the superlative alone: 'best', not 'most best'."),
        (r"\bmore\s+(easier|faster|cheaper|simpler|bigger|smaller|happier|longer|shorter|older|younger|higher|lower|greater)\b", r"\1", "grammar",
         "Don't use 'more' with a comparative ending in -er: say 'easier', not 'more easier'."),
        (r"\b(send|give|tell|show|write|bring|buy)\s+me\s+to\s+know\b", r"\1 me know", "grammar", "Say 'let me know' or 'send me…' without 'to'."),
        (r"\bdidn'?t\s+knew\b", "didn't know", "grammar", "After 'didn't', use the base verb: 'didn't know'."),
        (r"\bdidn'?t\s+understood\b", "didn't understand", "grammar", "After 'didn't', use the base verb: 'didn't understand'."),
        (r"\bcousin\s+(brother|sister)\b", "cousin", "vocabulary", "In English, 'cousin' covers both male and female cousins — there is no need to add 'brother' or 'sister'."),
        (r"\bpeople(s)\b(?!\s+(?:of|in|from)\b)", "people", "grammar", "'People' is already plural — say 'many people', not 'many peoples'."),
        (r"\b(go|goes|went|going|come|comes|came|coming|get|gets|got|getting|reach|reaches|reached|return|returns|returned|walk|walks|walked|run|runs|ran)\s+to\s+home\b", r"\1 home", "grammar",
         "Say 'go home', 'come home' or 'get home' — 'home' does not need 'to' after these verbs."),
        (r"\b(give|grant)\s+the\s+permission\b(?!\s+to\s+(?:me|him|her|them|us|you)\b)", r"\1 me permission", "grammar",
         "Say 'give me permission' or 'allow me to…', not 'give the permission'."),
        (r"\b(give|gives|gave|giving|grant|grants|granted|granting)\s+(?:the\s+)?permission\s+to\s+me\b", r"\1 me permission", "grammar",
         "Put 'me' before 'permission': 'give me permission to…'."),
        (r"\b(take|takes|took|taking|get|gets|got|getting|obtain|obtains|obtained|seek|seeks|sought)\s+the\s+permission\b", r"\1 permission", "grammar",
         "Say 'take permission' or 'get permission' — drop 'the'."),
        (r"\b(ask|asks|asked|asking)\s+the\s+permission\b", r"\1 for permission", "grammar",
         "Say 'ask for permission', not 'ask the permission'."),
    ]
    for pattern, repl, category, expl in rules:
        rx = re.compile(pattern, re.I)
        for m in list(rx.finditer(out)):
            fixed = m.expand(repl) if "\\" in repl else repl
            fixed = _preserve_case(m.group(0), fixed)
            corrections.append(Correction(m.group(0), fixed, category, expl))
            out = out[: m.start()] + fixed + out[m.end():]

    # "my all friends" → "all my friends"
    rx = re.compile(r"\b(my|his|her|our|their|your)\s+all\s+([a-z]+)\b", re.I)
    for m in reversed(list(rx.finditer(out))):
        det = m.group(1)
        fixed = f"all {det.lower()} {m.group(2)}"
        if m.group(0)[:1].isupper():
            fixed = fixed[0].upper() + fixed[1:]
        corrections.append(Correction(m.group(0), fixed, "grammar",
                                      f"Put 'all' before the possessive: 'all {det.lower()} {m.group(2)}', not '{det.lower()} all {m.group(2)}'."))
        out = out[: m.start()] + fixed + out[m.end():]

    # "can you able to help" → "can you help"
    rx = re.compile(r"\b(can|could|will|would|should)\s+(i|you|we|they|he|she|it)\s+able\s+to\s+", re.I)
    for m in reversed(list(rx.finditer(out))):
        fixed = f"{m.group(1)} {m.group(2)} "
        corrections.append(Correction(m.group(0).strip(), fixed.strip(), "grammar",
                                      "Don't mix 'can' with 'able to'. Say 'Can you help me?' or 'Are you able to help me?'."))
        out = out[: m.start()] + fixed + out[m.end():]
    rx = re.compile(r"\b(can|could)\s+able\s+to\s+", re.I)
    for m in reversed(list(rx.finditer(out))):
        fixed = f"{m.group(1)} "
        corrections.append(Correction(m.group(0).strip(), fixed.strip(), "grammar",
                                      "Don't mix 'can' with 'able to'. Use either 'can help' or 'be able to help'."))
        out = out[: m.start()] + fixed + out[m.end():]

    # "each of the students have" → "has"
    rx = re.compile(r"\b(each|neither|either)\s+of\s+([^.?!,;]*?)\s+(have|are|were|do|don't|weren't)\b", re.I)
    fixed_forms = {"have": "has", "are": "is", "were": "was", "do": "does", "don't": "doesn't", "weren't": "wasn't"}
    for m in reversed(list(rx.finditer(out))):
        verb = m.group(3)
        fixed_verb = fixed_forms.get(verb.lower(), verb)
        if verb[:1].isupper():
            fixed_verb = fixed_verb.capitalize()
        fixed = f"{m.group(1)} of {m.group(2)} {fixed_verb}"
        corrections.append(Correction(m.group(0), fixed, "grammar",
                                      f"'{m.group(1)} of…' is singular, so use '{fixed_verb}', not '{verb}'."))
        out = out[: m.start()] + fixed + out[m.end():]

    # "since 3 years" → "for 3 years"
    rx = re.compile(r"\bsince\s+(\d+|a\s+few|a\s+long|two|three|four|five|six|seven|eight|nine|ten|many|several|few)\s+(minutes?|hours?|days?|weeks?|months?|years?)\b", re.I)
    for m in list(rx.finditer(out)):
        fixed = f"for {m.group(1)} {m.group(2)}"
        corrections.append(Correction(m.group(0), fixed, "grammar",
                                      "Use 'for' with a length of time ('for three years'). Use 'since' with a starting point ('since 2020')."))
        out = out[: m.start()] + fixed + out[m.end():]
    return out, corrections


def _rule_articles_and_capital(text: str) -> tuple[str, list[Correction]]:
    corrections: list[Correction] = []
    out = text

    for m in list(_A_VOWEL_RE.finditer(out)):
        fixed = f"{'An' if m.group(1)[:1].isupper() else 'an'} {m.group(2)}"
        corrections.append(Correction(m.group(0), fixed, "grammar",
                                      "Use 'an' before a vowel sound: 'an apple', 'an hour', 'an engineer'."))
        out = out[: m.start()] + fixed + out[m.end():]
    for m in list(_AN_CONSONANT_RE.finditer(out)):
        fixed = f"{'A' if m.group(1)[:1].isupper() else 'a'} {m.group(2)}"
        corrections.append(Correction(m.group(0), fixed, "grammar",
                                      "Use 'a' before a consonant sound: 'a university', 'a hotel', 'a European country'."))
        out = out[: m.start()] + fixed + out[m.end():]

    # uncountable plurals
    rx = re.compile(r"\b(" + "|".join(_UNCOUNTABLE_PLURALS) + r")\b", re.I)
    for m in list(rx.finditer(out)):
        fixed = _preserve_case(m.group(1), _UNCOUNTABLE_PLURALS[m.group(1).lower()])
        corrections.append(Correction(m.group(0), fixed, "grammar",
                                      "This noun is uncountable and has no plural form (e.g. 'information', 'advice', 'furniture')."))
        out = out[: m.start()] + fixed + out[m.end():]

    # many/much mix-ups
    rx = re.compile(r"\b(many|too many|so many|how many)\s+(" + "|".join(_MANY_MUCH_MASS) + r")\b", re.I)
    for m in list(rx.finditer(out)):
        det = m.group(1).lower().replace("many", "much")
        fixed = f"{det} {m.group(2)}"
        corrections.append(Correction(m.group(0), fixed, "grammar",
                                      f"'{m.group(2)}' is uncountable, so use '{det}', not '{m.group(1)}'."))
        out = out[: m.start()] + fixed + out[m.end():]
    rx = re.compile(r"\b(much|too much|so much|how much)\s+(" + "|".join(_MUCH_MANY_C) + r")\b", re.I)
    for m in list(rx.finditer(out)):
        det = m.group(1).lower().replace("much", "many")
        fixed = f"{det} {m.group(2)}"
        corrections.append(Correction(m.group(0), fixed, "grammar",
                                      f"'{m.group(2)}' is countable and plural, so use '{det}', not '{m.group(1)}'."))
        out = out[: m.start()] + fixed + out[m.end():]

    # good in English → good at English
    rx = re.compile(r"\b(good|bad|weak|excellent|strong|poor|better|best)\s+in\s+(english|maths?|math|science|hindi|cricket|studies|cooking|communication|grammar|speaking|writing|computers?|it|programming)\b", re.I)
    for m in list(rx.finditer(out)):
        fixed = f"{m.group(1)} at {m.group(2)}"
        corrections.append(Correction(m.group(0), fixed, "grammar",
                                      "Say 'good at English', not 'good in English'."))
        out = out[: m.start()] + fixed + out[m.end():]

    # one of my friend is → one of my friends is  (keep the verb singular: the subject is "one")
    rx = re.compile(r"\b(one of (?:my|the|his|her|our|their|your))\s+([a-z]+)\s+(is|was|has|does|goes|comes|lives|works|wants|needs|plays|speaks)\b", re.I)
    for m in list(rx.finditer(out)):
        noun = m.group(2)
        if noun.lower() in ("best", "good", "close", "closest", "favourite", "favorite", "old", "new", "young", "own"):
            continue
        prefix = m.group(1)
        fixed = f"{prefix} {_pluralize(noun)} {m.group(3)}"
        corrections.append(Correction(m.group(0), fixed, "grammar",
                                      "After 'one of', use a plural noun: 'one of my friends is a doctor' (the verb stays singular because the subject is 'one')."))
        out = out[: m.start()] + fixed + out[m.end():]

    # "I student" → "I am a student", "I from India" → "I am from India"
    prof = "|".join(_PROFESSIONS)
    rx = re.compile(rf"\bI\s+({prof})\b")
    for m in list(rx.finditer(out)):
        noun = m.group(1)
        article = "an" if noun[0].lower() in "aeiou" else "a"
        fixed = f"I am {article} {noun}"
        corrections.append(Correction(m.group(0), fixed, "grammar",
                                      f"Add the verb 'am' and an article: 'I am {article} {noun}'."))
        out = out[: m.start()] + fixed + out[m.end():]
    rx = re.compile(r"\bI\s+(" + "|".join(_STATES) + r")\b")
    for m in list(rx.finditer(out)):
        fixed = f"I am {m.group(1)}"
        corrections.append(Correction(m.group(0), fixed, "grammar",
                                      f"Add the verb 'am': 'I am {m.group(1)}'."))
        out = out[: m.start()] + fixed + out[m.end():]

    # pronoun I and proper nouns
    rx = re.compile(r"(?<![\w.])i(?=[\s,'’]|$)(?!\.e\.)")
    for m in reversed(list(rx.finditer(out))):
        corrections.append(Correction("i", "I", "spelling", "The pronoun 'I' is always capitalised."))
        out = out[: m.start()] + "I" + out[m.end():]

    # lowercase "l" typed in place of the pronoun "I" ("Can l go home?")
    rx = re.compile(r"(?<![\w.])l(?=\s+[a-z])")
    for m in reversed(list(rx.finditer(out))):
        corrections.append(Correction("l", "I", "spelling",
                                      "Use a capital 'I' for the pronoun — 'l' is a lowercase L."))
        out = out[: m.start()] + "I" + out[m.end():]
    for m in reversed(list(_PLACE_RE.finditer(out))):
        word = m.group(1)
        if word[0].islower():
            fixed = word[0].upper() + word[1:]
            corrections.append(Correction(word, fixed, "spelling",
                                          f"Capitalise names of languages, places, days and months: '{fixed}'."))
            out = out[: m.start()] + fixed + out[m.end():]
    return out, corrections


def _rule_stative_have(text: str) -> tuple[str, list[Correction]]:
    """'I am having a car' → 'I have a car' (possession is not used in the continuous)."""
    corrections: list[Correction] = []
    out = text
    skip = "|".join(_STATIVE_HAVE_SKIP)
    rx = re.compile(
        r"\b(am|is|are|was|were)\s+having\s+((?:a|an|the|my|your|his|her|our|their|this|that|two|three|four|five|six|seven|eight|nine|ten|\d+)\s+(?!(?:" + skip + r")\b)[a-z]+)\b",
        re.I,
    )
    pos = 0
    while True:
        m = rx.search(out, pos)
        if not m:
            break
        be, obj = m.group(1), m.group(2)
        be_low = be.lower()
        verb = "have" if be_low in ("am", "are", "was", "were") else "has"
        if be_low in ("was", "were"):
            verb = "had"
        if be[:1].isupper():
            verb = verb.capitalize()
        replacement = f"{verb} {obj}"
        corrections.append(Correction(
            m.group(0), replacement, "grammar",
            "For possession, use 'have' — not the continuous form: 'I have a car', not 'I am having a car'. (But 'I am having lunch' is correct.)",
        ))
        out = out[: m.start()] + replacement + out[m.end():]
        pos = m.start() + len(replacement)
    return out, corrections


def _rule_be_base_verb(text: str) -> tuple[str, list[Correction]]:
    """'I am go to office' → 'I am going to office'."""
    corrections: list[Correction] = []
    out = text
    pat = re.compile(
        r"\b(i|he|she|we|they|you)\s+(am|is|are)\s+(" + "|".join(sorted(_BE_BASE_ING, key=len, reverse=True)) + r")\b",
        re.I,
    )
    pos = 0
    while True:
        m = pat.search(out, pos)
        if not m:
            break
        before = out[: m.start()]
        if _AUX_BEFORE.search(before):
            pos = m.end()
            continue
        verb = m.group(3)
        fixed = _preserve_case(verb, _BE_BASE_ING[verb.lower()])
        replacement = f"{m.group(1)} {m.group(2)} {fixed}"
        corrections.append(Correction(
            m.group(0), replacement, "grammar",
            "After am/is/are, use the -ing form for an action happening now: 'I am going', not 'I am go'.",
        ))
        out = out[: m.start()] + replacement + out[m.end():]
        pos = m.start() + len(replacement)
    return out, corrections


def _rule_there_is(text: str) -> tuple[str, list[Correction]]:
    corrections: list[Correction] = []
    out = text
    rx = re.compile(r"\b(there)\s+(is|was)\s+(many|two|three|four|five|six|seven|eight|nine|ten|several|some|a lot of|lots of|few|a few)\b", re.I)
    for m in list(rx.finditer(out)):
        verb = "are" if m.group(2).lower() == "is" else "were"
        fixed = f"{m.group(1)} {verb} {m.group(3)}"
        corrections.append(Correction(m.group(0), fixed, "grammar",
                                      "Use 'there are' with plural nouns and 'there is' with singular nouns."))
        out = out[: m.start()] + fixed + out[m.end():]
    rx = re.compile(r"\b(there)\s+(are|were)\s+(a|an|one)\b", re.I)
    for m in list(rx.finditer(out)):
        verb = "is" if m.group(2).lower() == "are" else "was"
        fixed = f"{m.group(1)} {verb} {m.group(3)}"
        corrections.append(Correction(m.group(0), fixed, "grammar",
                                      "Use 'there is' with singular nouns and 'there are' with plural nouns."))
        out = out[: m.start()] + fixed + out[m.end():]
    return out, corrections


# ── Common typos in everyday writing (case-preserving fix) ─────────────

_COMMON_MISSPELLINGS = {
    "teh": "the", "adn": "and", "nad": "and", "taht": "that", "waht": "what", "whcih": "which",
    "wich": "which", "thier": "their", "freind": "friend", "freinds": "friends", "recieve": "receive",
    "recieved": "received", "seperate": "separate", "seperately": "separately", "definately": "definitely",
    "occured": "occurred", "untill": "until", "beleive": "believe", "beleived": "believed",
    "accomodate": "accommodate", "acheive": "achieve", "adress": "address", "buisness": "business",
    "calender": "calendar", "collegue": "colleague", "comming": "coming", "comittee": "committee",
    "completly": "completely", "diffrent": "different", "existance": "existence", "foriegn": "foreign",
    "goverment": "government", "grammer": "grammar", "happend": "happened", "immediatly": "immediately",
    "knowlege": "knowledge", "neccessary": "necessary", "necesary": "necessary", "occassion": "occasion",
    "persue": "pursue", "posession": "possession", "publically": "publicly", "recomend": "recommend",
    "refered": "referred", "relevent": "relevant", "responsable": "responsible", "succesful": "successful",
    "successfull": "successful", "tommorow": "tomorrow", "tomorow": "tomorrow", "truely": "truly",
    "wierd": "weird", "writting": "writing", "speling": "spelling",
    "deatils": "details", "detials": "details", "requirment": "requirement", "requirments": "requirements",
}


def _rule_common_misspellings(text: str) -> tuple[str, list[Correction]]:
    corrections: list[Correction] = []
    out = text
    for wrong, right in _COMMON_MISSPELLINGS.items():
        rx = re.compile(rf"\b{re.escape(wrong)}\b", re.I)
        for m in list(rx.finditer(out)):
            word = m.group(0)
            if word.isupper():
                fixed = right.upper()
            elif word[:1].isupper():
                fixed = right.capitalize()
            else:
                fixed = right
            corrections.append(Correction(word, fixed, "spelling", f"Common spelling: '{right}'."))
            out = out[: m.start()] + fixed + out[m.end():]
    return out, corrections


RULES = [
    _R_IRREGULAR,
    _rule_aux_past_after,
    _rule_modal_verb,
    _rule_subject_verb,
    _rule_past_time,
    _rule_fixed_phrases,
    _rule_stative_have,
    _rule_be_base_verb,
    _rule_articles_and_capital,
    _rule_there_is,
    _rule_common_misspellings,
]


def check_grammar(text: str) -> tuple[str, list[Correction]]:
    """Return (corrected_text, corrections). An empty list means no known errors."""
    if not text or not text.strip():
        return text, []
    out = text.strip()
    all_corrections: list[Correction] = []
    for rule in RULES:
        try:
            out, found = rule(out)
        except Exception:  # noqa: BLE001 - a faulty rule must never break a reply
            found = []
        for c in found:
            # skip no-op corrections
            if c.original.strip().lower() == c.corrected.strip().lower():
                continue
            all_corrections.append(c)
    # de-duplicate identical corrections
    seen: set[tuple[str, str]] = set()
    unique: list[Correction] = []
    for c in all_corrections:
        key = (c.original.lower(), c.corrected.lower())
        if key in seen:
            continue
        seen.add(key)
        unique.append(c)
    return out, unique


def has_english_content(text: str) -> bool:
    """At least two English words made of Latin letters."""
    words = re.findall(r"[A-Za-z][A-Za-z']+", text or "")
    return len(words) >= 2
