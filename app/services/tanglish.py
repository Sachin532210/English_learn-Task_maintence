"""Thanglish (Tamil typed in Latin letters) → English normalisation.

The deterministic parsers in :mod:`app.services.parser` and the command
router in :mod:`app.brain` understand English.  This module rewrites common
Thanglish words and sentence shapes into that English *before* those rules
run, so messages like::

    naalaikku kaalaila 7 manikku amma ku call panna remind pannu
    naan inniki food ku 200 kuduthen
    inniki evlo selavu aachu

are understood without an LLM.  Replies stay in English (SAISH is an English
tutor), but the user may write in Thanglish whenever they like.
"""

from __future__ import annotations

import re

# ── Small helpers ─────────────────────────────────────────────────────

_ADDRESS_END = re.compile(
    r"(?:[\s,]+\b(?:please|pls|plz|da|pa|ma|di|dei|de|nga|bro|machan|anna|ok|okay|seri|sari)\b)+"
    r"([.!?]*)\s*$",
    re.I,
)
_ADDRESS_START = re.compile(
    r"^(?:please|pls|plz|seri|sari|ok|okay|da|pa|machan|bro)\b[\s,]+",
    re.I,
)


def _clean(text: str) -> str:
    s = (text or "").replace("\u2019", "'").replace("\u2018", "'")
    s = re.sub(r"\s+", " ", s).strip()
    # Drop leading/trailing addressee fillers ("please ...", "... da", "... please")
    # but never reduce the message to nothing.
    while True:
        m = _ADDRESS_START.match(s)
        if not m or len(s) <= m.end():
            break
        s = s[m.end():].strip()
    while True:
        m = _ADDRESS_END.search(s)
        if not m:
            break
        rest = s[: m.start()].strip()
        if not rest:
            break
        s = rest + (m.group(1) or "")
    s = re.sub(r"\s+([,.!?])", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


# ── Word / phrase dictionary (applied in order) ───────────────────────
# Order matters: longer phrases first, single words later.  English output
# words are never matched again by later Tanglish-only rules.

_WORDS: list[tuple[str, str]] = [
    # Greetings & small talk
    (r"\b(?:vanakkam|vanakam|vannakkam|vanakkangal)\b", "hello"),
    (r"\b(?:epdi|eppadi|yepdi|eppidy)\s+(?:irukka|irukkinga|irukkenga|irukkeenga|irukingala|irukkingala|irukengala|irukkeengala|irukka\s+da)\b", "hi"),
    (r"\b(?:epdi|eppadi|yepdi)\s+irukk(?:ingala|engala|eengala|ala)\b", "hi"),
    (r"\b(?:naan|nan)\s+(?:epdi|eppadi)\s+(?:irukken|irukkaen|iruken)\b", "how am i"),
    (r"\b(?:epdi|eppadi|yepdi)\s+(?:irukken|irukkaen|iruken)\b", "how am i"),
    (r"\b(?:epdi|eppadi|yepdi)\s+irukku\b", "how is it"),
    (r"\b(?:enna|ennda|ennada|yenna)\s+(?:panra|panringa|panreenga|panringala|pannura|pannuringa|seira|seiranga|seiyura)\b", "what are you doing"),
    (r"\b(?:enna|ennda|ennada)\s+(?:enna\s+|ellam\s+)?(?:panna|pannalam|panalam)(?:\s+mudiyum)?\b", "what can you do"),
    (r"\b(?:en|ennoda|enoda|yen|yennoda|my)\s+level\s+(?:enna|ennda|what|sollu\w*|kaattu\w*|paaru\w*)\b", "my level"),
    (r"\b(?:idhu|ithu)\s+enna\b|\benna\s+(?:idhu|ithu)\b", "what is this"),
    (r"\b(?:adhu|athu)\s+enna\b|\benna\s+(?:adhu|athu)\b", "what is that"),
    (r"\b(?:romba|rombaa|mikka|migavum|semma)\s+nandri\b|\bnandrigal\b|\bromba\s+thanks\b", "thank you so much"),
    (r"\b(?:nandri|nanri)\b", "thanks"),
    (r"\b(?:romba|rombaa|migavum|semma)\b", "very"),
    (r"\b(?:konjam|konjamkonjam)\b", "some"),
    (r"\b(?:aamaam|aamaa|aama|aamam)\b", "yes"),
    (r"\b(?:illa|illai|illaye|illayae|illada)\b", "no"),
    (r"\b(?:vendam|vendaam|venda|vendaa)\b", "no"),
    (r"\b(?:panna|pannu|pannanum|seiya|seiyya|seiyanum)\s+(?:vendum|venum)\b", ""),
    (r"\b(?:vendum|venum)\b", "want"),
    (r"\b(?:seri|sari|serii|seriii)\b", "ok"),
    (r"\b(?:hai|haih)\b", "hi"),

    # Name / pronouns / possessives
    (r"\b(?:en|ennoda|enoda|yen|yennoda|enadu|enudaiya)\s+(?:peyar|peru)\b", "my name is"),
    (r"\b(?:un|unnoda|unoda)\s+(?:peyar|peru)\b", "your name is"),
    (r"\b(?:ennoda|enoda|enadu|yenoda|enudaiya)\b", "my"),
    (r"\b(?:unnoda|unoda|unadu)\b", "your"),
    (r"\b(?:en|yen)\b", "my"),
    (r"\b(?:naan|nan|naane)\b", "i"),
    (r"\b(?:naanga|naangal|naam|namma)\b", "we"),
    (r"\b(?:neenga|neengal|nee|ni|neeyae)\b", "you"),
    (r"\b(?:avan|ivan|avaru|ivaru)\b", "he"),
    (r"\b(?:aval|ival|avalu|ivalu)\b", "she"),
    (r"\b(?:avanga|avangal|ivanga|ivangal)\b", "they"),
    (r"\b(?:enakku|enaku|yenakku)\b", "to me"),
    (r"\b(?:unakku|unaku)\b", "to you"),
    (r"\b(?:ellam|ellame|ellaam)\b", "all"),
    (r"\b(?:onnum\s+illai|onnumilla|onnum)\b", "nothing"),
    (r"\b(?:idhu|ithu|idha|ithai)\b", "this"),
    (r"\b(?:adhu|athu|adha|athai)\b", "that"),
    (r"\b(?:indha|intha|inda)\b", "this"),
    (r"\b(?:andha|antha|anda)\b", "that"),
    (r"\b(?:idhuku|adhuku|idhukku|adhukku|idhoda|adhoda|idhu|adhu)\s+(?:enna\s+)?(?:artha[m]?|meaning)\b", "meaning"),
    (r"\b(?:enna|ennda)\s+(?:artha[m]?|meaning)\b", "meaning"),
    (r"\b(?:artha[m]?|artham)\b", "meaning"),
    (r"\b([a-z]+)\s+(?:ku|oda|in|od)\s+(?:meaning|artha[m]?)\s+(?:enna|sollu(?:nga)?|kudu(?:nga)?|what)\b", r"what is the meaning of \1"),

    # Question words
    (r"\b(?:evlo|evvalavu|evvalo|evvalav|ethana|ethanai)\b", "how much"),
    (r"\b(?:epdi|eppadi|yepdi)\b", "how"),
    (r"\b(?:eppo|eppodhu|eppovu|eppoludhu)\b", "when"),
    (r"\b(?:enga|engae|engay|engirundhu)\b", "where"),
    (r"\b(?:yaar|yaaru|yar)\b", "who"),
    (r"\b(?:ethu|edhu)\b", "which"),
    (r"\b(?:enna|ennda|enney|yenna)\b", "what"),

    # Time & dates
    (r"\b(?:inniki|innaikku|innaiku|inaikku|innik|innikku|innakki|indru|inraikku|intraikku)\b", "today"),
    (r"\b(?:naalaikku|naalaiku|nalaikku|nalaiku|naalai|naalaykku|nallaikku|naalaku|naalay|naalaye|naaliki)\b", "tomorrow"),
    (r"\b(?:nethu|neththu|netthu|netru|nethikku|neththukku|nethuku|nethaikku)\b", "yesterday"),
    (r"\b(?:ippodhu|ippo|ippa|ippodhe|ippave)\b", "now"),
    (r"\b(?:kaalaila|kaalaiyil|kaalai|kalaila|kalaiyil|kaalaile|kalayile|kaalayile)\b", "morning"),
    (r"\b(?:saayangalam|sayangalam|saayangaalam|saayangaala|saayangalathula|saayangalathile|maalaiyil|maalaiyile|maalaaila|maalaile|maalai|maala)\b", "evening"),
    (r"\b(?:madhiyanam|madhiyaanam|madhyaanam|madhiyanathile|pagal|pakal|paagal)\b", "afternoon"),
    (r"\b(?:raathiri|rathiri|raathri|rathri|iravu|irravu|raathiriyile|rathiriyile|raathirila|rathirila)\b", "night"),
    (r"\b(?:nimisham|nimishamum|nimishangal|nimisha)\b", "minutes"),
    (r"\b(?:mani\s*neram|manineram)\b", "hours"),
    (r"\b(?:ovvoru\s+naalum|ovoru\s+naalum|ovor\s+naalum|thina\s*thinam|thinamum|dhinamum|naalum)\b", "every day"),
    (r"\b(?:ovvoru\s+vaaramum|ovoru\s+vaaramum|vaara\s+thorum|vaaramthorum)\b", "every week"),
    (r"\b(?:ovvoru\s+maadhamum|ovoru\s+maadhamum|maadha\s+thorum|madha\s+thorum)\b", "every month"),
    (r"\b(?:ovvoru|ovoru)\b", "every"),
    (r"\b(?:thingal\s+kilamai|thingal\s+kizhamai|thingal)\b", "monday"),
    (r"\b(?:sevvai|sevvaai|chevvaai|chevvai)\b", "tuesday"),
    (r"\b(?:budhan|puthan|bhudhan|buddhan)\b", "wednesday"),
    (r"\b(?:viyazhan|viyazhan|vyaazhan|viyazhakkizhamai|vyazhan)\b", "thursday"),
    (r"\b(?:velli\s+kilamai|velli\s+kizhamai|vellikkizhamai)\b", "friday"),
    (r"\b(?:sani\s+kilamai|sani\s+kizhamai|sanikkizhamai)\b", "saturday"),
    (r"\b(?:nyayiru|nyayitru|gnayiru|nyayirukizhamai|nayiru)\b", "sunday"),
    (r"\b(?:vaaram|vaarangal)\b", "week"),
    (r"\b(?:maadham|maatham|maasam|masam|madham)\b", "month"),
    (r"\b(?:varusham|varudam|aandu)\b", "year"),
    (r"\b(?:naatkal|natkal)\b", "days"),
    (r"\b(?:thinam|dhinam)\b", "day"),
    (r"\bnaal\b", "day"),
    (r"\b(?:poana|poyana|poyina)\b", "last"),
    (r"\b(?:kadaisi|kadaisee|kadaisiyana|kadaisiya|last)\b", "last"),
    (r"\b(?:adutha|aduththa)\b", "next"),
    (r"\b(?:oru|or)\b", "a"),
    (r"\b(?:one)\b", "1"),
    (r"\b(?:two)\b", "2"),
    (r"\b(?:three)\b", "3"),
    (r"\b(?:onnu|ondru|onru)\b", "1"),
    (r"\b(?:rendu|irandu|randu)\b", "2"),
    (r"\b(?:moonu|moondru|mundru)\b", "3"),
    (r"\b(?:naalu|naangu|nalu)\b", "4"),
    (r"\b(?:anju|aindhu|ainju)\b", "5"),
    (r"\b(?:aaru)\b", "6"),
    (r"\b(?:ezhu|elu)\b", "7"),
    (r"\b(?:ettu)\b", "8"),
    (r"\b(?:onbadhu|ombodhu)\b", "9"),
    (r"\b(?:pathu|patthu)\b", "10"),
    (r"\b(?:nooru|noore)\b", "100"),
    (r"\b(?:aayiram|ayiram|aayira)\b", "1000"),

    # Expenses & money
    (r"\b(?:selavu|selavugal)\s+(?:aachu|aachudhu|aachchu|aayiduchu|aayiduccu|aagum|aagirukku|irukku|iruku|pogudhu|poguthu|aanadhu|aana|mudinjadhu|mudinthadhu)\b", "spent"),
    (r"\b(?:selavachu|selavaachu|selavayiduchu|selavagirukku)\b", "spent"),
    (r"\b(?:selavu|selavu)\s*(?:pann|seiy|senj)\w*\b", "spent"),
    (r"\b(?:selavazh\w*|selavitt\w*|selavik\w*)\b", "spent"),
    (r"\b(?:selavu|selavugal)\b", "spent"),
    (r"\b(?:kharchu|kharcha|kharch)\s+pann\w*\b|\bkharch\w*\b", "spent"),
    (r"\b(?:khareed|kharid)\w*\b", "bought"),
    (r"\b(?:spend|spent)\s+pann\w*\b", "spent"),
    (r"\b(?:pay|paid)\s+pann(?:a|anum|alam|ala|uvom|alaam)\b", "pay"),
    (r"\b(?:pay|paid)\s+pann\w*\b", "paid"),
    (r"\b(?:kadai|kadaya|kadaikku|kadaiku|kadaiyil|kadayil|kadaiyin|kadaigal)\b", "shop"),
    (r"\b(?:poga|poganum|pogalam|pogunga|pogungo|povadhu|povathu)\s*(?:(?:vendum|venum|want))?\b", "go"),
    (r"\b(?:poren|pogiren|pogirukken|pogirukka|povom|povanga|pogiranga|poiten|poytiten|poitu)\b", "go"),
    (r"\b(?:kuduth\w*|koduth\w*)\b", "paid"),
    (r"\b(bill|bills|fees?|rent|tax|taxes|emi|loan)\s+pay\b", r"pay \1"),
    (r"\b(?:kudunga|kudungo|kodunga|kodungo|kuduka|koduka|kudukka|kuduppen|kuduven|kuduppaen)\b", "give"),
    (r"\b(?:kudichiten|kudichen|kudichaen|kudichan|kudichaan|kudichanga|kudichadhu|kudichu|kudichirukken|kudikuren|kudikanum|kudikalam|kudikka)\b", "drank"),
    (r"\b(?:vaanginen|vaanginaen|vaangiten|vaangittaen|vaangiyen|vaangiyaen|vaanginan|vaanginaan|vaanginanga|vaangitanga|vaangiyanga|vaangiyachu|vaangituchu|vaangiduchu|vaangitta|vaangiya|vanginen|vanginaen|vangiten|vangittaen|vangiyen|vangiyaen|vanginanga|vangitanga|vaangiyirukken|vaangiyirukaan)\b", "bought"),
    (r"\b(?:vaangi|vangi)\b", "bought"),
    (r"\b(?:vaangunga|vaangungo|vaanga|vangunga|vangungo|vaanganum|vanganum|vaangalam|vangalam|vaanguven|vaanguvan|vaangalaam)\b", "buy"),
    (r"\bsaap(?:p)?(?:it|t|d)?(?:en|aen|aan|an|anga|ten|taen|tan|tanga|tu|u)\b", "ate"),
    (r"\b(?:saapten|saaptaen|saaptaan|saaptu|saapiten|saapittaen|saapitaen|saapitan|saapitu|saapittanga|saaptanga)\b", "ate"),
    (r"\b(?:saapda|saapuda|saapunga|saapungo|saapdalam|saapalam|saapidanum|saapadanum|saapdu|saapda|saapida|saapada)\b", "eat"),
    (r"\b(?:saapadu|saappadu|saapaadu|sapadu|saapdaadu)\b", "food"),
    (r"\b(?:soru|sorru|unavu|tiffin|tifin)\b", "food"),
    (r"\b(?:kaapi|kapi|kaappi)\b", "coffee"),
    (r"\b(?:paal|paalu)\b", "milk"),
    (r"\b(?:kaaikari|kaaikarigal|kaikari|kaikarigal|kaaykari|kaaykarigal|kaakarigal|kaai|kaaigal|kaay|kaaygal)\b", "vegetables"),
    (r"\b(?:pazham|pazhangal|palam|palangal)\b", "fruit"),
    (r"\b(?:marundhu|marunthu|marundu|marundhugal|marundugal|marunthugal|maathirai|maathiraigal|mathirai|mathiraigal)\b", "medicine"),
    (r"\b(?:kaichal|kaaichal|kaychal)\b", "medicine"),
    (r"\b(?:veettu\s+vaadagai|veetu\s+vaadagai|room\s+vaadagai|vitu\s+vaadagai)\b", "rent"),
    (r"\b(?:vaadagai|vadagai|vaadaagai)\b", "rent"),
    (r"\b(?:pusthagam|pusthakam|puthagam|puthakam|puthagangal)\b", "book"),
    (r"\b(?:cinema|cinemaa|cinima|padam|padangal)\b", "movie"),
    (r"\b(?:thuni|thunigal|thuniigal)\b", "clothes"),
    (r"\b(?:parisu|parisugal)\b", "gift"),
    (r"\b(?:kaasu|panam|panangal|dabbus|dabbu)\b", "money"),
    (r"\b(?:ruba|rooba|rubaa|roobaa|rubai|rupai|rubay|rupay|rubaya|roobaya)\b", "rupees"),

    # Lesson & commands
    (r"\b(?:paadam|paadangal)\b", "lesson"),
    (r"\b(?:paadam|english)\s+padik\w*\b|\benglish\s+(?:kathukk\w*|kathuk\w*|katrukk\w*|learn\s+pann\w*)\b", "learn english"),
    (r"\bpadik(?:ka|kkanum|kanum|kalam|kalaam|kanam|kkanam|rathu|kka)\b", "learn english"),
    (r"\b(?:paadam|lesson|class)\s+(?:eduthukk\w*|eduthuk\w*|eduppom|edukkal\w*|edunga|edungal)\b", "start lesson"),
    (r"\b(?:eduthukk\w*|eduthuk\w*|eduppom|edukkal\w*)\b", "start"),
    (r"\b(?:aarambik\w*|arambik\w*|aarambam)\b", "start"),
    (r"\b(?:thallu|thallunga|thalli|thallidalam|thallalam)\b", "skip"),
    (r"\b(?:nirutth\w*|niruth\w*|nirth\w*|podhum|pothum)\b", "pause"),
    (r"\b(?:thodar\w*|continue\s+pann\w*)\b", "continue"),
    (r"\b(?:revision|repeat\s+pann\w*)\b", "review"),
    (r"\b(?:kuri|kurippu)\b", "hint"),
    (r"\b(?:thappugal|thappu|thavaru|thavarugal|thavugal|thappungal|tappu|tappugal)\b", "mistakes"),
    (r"\b(?:summari|sumari)\b", "summary"),
    (r"\b(?:leval)\b", "level"),

    # Reminder / task verbs
    (r"\bremind\s+(?:pannu|pannunga|pannanum|pannalam|pannuvom|podu|podunga|pannuda|pann\w*|seiy\w*|senj\w*)\b", "remind me"),
    (r"\bremember\s+pann\w*\b", "remind me"),
    (r"\b(?:g?nyabaga\w*\s+(?:paduth\w*|vaik\w*|vaikka|vaithid\w*|vaithudu|paduthunga)|g?nyabagapaduth\w*|g?nyabagapaduthi|nyabagapaduthunga|nyabagapaduthanum)\b", "remind me"),
    (r"\b(?:add\s+pann\w*|add\s+seiy\w*|add\s+podu\w*)\b", "add"),
    (r"\b(?:task|todo|to-do)\s+(?:podu|podunga|podungo|poda|kudu|kudunga|create\s+pann\w*)\b", "task add"),
    (r"\b(?:next\s+podu|next\s+podunga|next\s+podungo)\b", "next"),
    (r"\b(?:complete|finish|close|mark)\s+pann\w*\b", "complete"),
    (r"\b(?:mudich\w*|mudith\w*|mudinjadhu|mudinthadhu|mudinthudu|mudinju)\b", "done"),
    (r"\b(?:panniten|pannaen|panniren|pannitten|panniyachu|panniduchu|panniyaachu)\b", "did"),
    (r"\b(?:pannu|pannunga|pannungo|pannuda|pannanum|pannalam|pannalaam|pannuvom|panna|pannala)\b", ""),
    (r"\b(?:podu|podunga|podungo|poda|poduda)\b", ""),
]

_NUMBER = r"\d[\d,]*(?:\.\d+)?"
_K = r"\s*(k|thousand)?"
_CUR_PRE = r"(?:₹|rs\.?|inr)?\s*"
_CUR_POST = r"\s*(?:rupees?|rs\.?|inr|₹)?"
_AMT = rf"{_CUR_PRE}(?P<num>{_NUMBER}){_K}{_CUR_POST}"


def _clock_rule(s: str) -> str:
    """'7 manikku' / '7:30 mani' / '7 ku' → 'at 7' / 'at 7:30'."""
    def repl(m: re.Match[str]) -> str:
        minute = m.group("m")
        return f"at {m.group('h')}" + (f":{minute}" if minute else "")

    s = re.sub(
        r"(?<![\d:])(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*mani(?:kku|ku|ke|yil|yile|yum)?\b",
        repl, s, flags=re.I,
    )
    s = re.sub(
        r"(?<![\d.,:])(?P<h>\d{1,2})\s*(?:ku|kku)\b(?!\s*(?:rupees?|rs\.?|₹|inr|\d))",
        lambda m: f"at {m.group('h')}", s, flags=re.I,
    )
    return s


def _dative(s: str) -> str:
    """'school ku poren' → 'go to school'; 'amma ku call' → 'call amma'."""
    no_to = {
        "call", "phone", "message", "text", "whatsapp", "ping", "mail", "email",
        "remind", "tell", "ask", "answer", "teach", "help", "thank", "wish",
        "congratulate", "kiss", "hug", "meet", "see", "visit", "bring", "send",
    }

    when_rx = re.compile(
        r"^(?P<when>today|tomorrow|yesterday|every\s+day|every\s+week|every\s+month|daily|morning|afternoon|evening|night)\s+(?P<rest>.+)$",
        re.I,
    )

    def repl(m: re.Match[str]) -> str:
        obj = m.group("obj").strip()
        verb = m.group("verb").strip()
        head = verb.split()[0].lower() if verb else ""
        obj = re.sub(r"^(?:to|for)\s+", "", obj, flags=re.I).strip()
        when = ""
        wm = when_rx.match(obj)
        if wm:
            obj, when = wm.group("rest").strip(), " " + wm.group("when").lower()
        if not obj:
            return verb + when
        if head in no_to:
            return f"{verb} {obj}{when}"
        return f"{verb} to {obj}{when}"

    return re.sub(
        r"\b(?P<obj>[A-Za-z][A-Za-z&']{1,}(?:\s+[A-Za-z][A-Za-z&']+)?)\s+(?:ku|kku|ukku)\s+"
        r"(?P<verb>[A-Za-z]{2,}(?:\s+(?:am|go|come|eat|buy|pay|call|see|meet|eat|sleep|study|work|play|watch|drink|take|give|tell|ask|pray|wash|clean|cut|put|keep|sit|stand|walk|run|read|write|learn|do|make|get|send|bring|wait|try|start|finish))?)\b",
        repl, s, flags=re.I,
    )


def _go_order(s: str) -> str:
    """'school go' → 'go to school'; 'home go' → 'go home'; 'gym go' → 'go to gym'."""
    s = re.sub(
        r"\b(gym|school|college|office|temple|market|shop|bank|hospital|station|airport|hotel|restaurant|mosque|church)\s+(go|went)\b",
        r"\2 to \1", s, flags=re.I,
    )
    s = re.sub(r"\bhome\s+(go|went)\b", r"\1 home", s, flags=re.I)
    # "I today go to school" → "I go to school today"
    s = re.sub(
        r"^(?P<subj>i|we|he|she|they|you)\s+"
        r"(?P<when>today|tomorrow|yesterday|every\s+day|every\s+week|every\s+month|daily|morning|afternoon|evening|night|now)\s+"
        r"(?P<verb>[A-Za-z]+)\b(?P<rest>.*)$",
        lambda m: f"{m.group('subj')} {m.group('verb')}{m.group('rest')} {m.group('when')}".strip(),
        s, flags=re.I,
    )
    return s


def _translate_words(text: str) -> str:
    s = _clock_rule(text)
    for pat, repl in _WORDS:
        s = re.sub(pat, repl, s, flags=re.I)
    return re.sub(r"\s+", " ", s).strip()


# ── Raw (pre-translation) command rules ───────────────────────────────

_NAME_RE = re.compile(
    r"^(?:en|ennoda|enoda|yen|yennoda)\s+(?:peyar|peru)\s+(?P<name>[A-Za-z][A-Za-z .'\-]{1,38}?)"
    r"(?:\s+(?:nu(?:\s+(?:vaip\w*|vai\w*|sollu\w*))?|sollu\w*|dhaan|thaan))?[.!]*$",
    re.I,
)

_VOICE_RE = re.compile(
    r"^(?:please\s+)?voice\s+(?:ah|a|ai|na|oda)?\s*(?P<state>on|off|venum|vendam|venda|vendaam|vendum|podu|podunga|podungo)?"
    r"\s*(?:pann\w*|seiy\w*|maatru\w*|change\s+pann\w*)?\s*[.!?]*$",
    re.I,
)

_LEVEL_WORDS = (
    r"beginner|intermediate|advanced|basic|elementary|medium|moderate|expert|pro|fluent|"
    r"a1|a2|b1|b2|c1|c2|starter|[123]"
)
_LEVEL_RE = re.compile(
    rf"^(?:please\s+)?(?:(?:en|ennoda|enoda|my)\s+)?level\s*(?:ah|a|ai|na|ku|oda)?\s*"
    rf"(?P<lvl>{_LEVEL_WORDS})\s*(?:ah|a|ai|na|ku|oda)?\s*"
    r"(?:pannu\w*|pannunga|maatru\w*|maathu\w*|set\s+pann\w*|change\s+pann\w*|venum|podu\w*)?[.!?]*$",
    re.I,
)

_HELP_RE = re.compile(
    r"^(?:please\s+)?help\s+(?:venum|vendum|kudu|kudunga|sollu|sollunga|kaattu|kaatunga|pannu|pannunga)?[.!?]*$",
    re.I,
)

# Show / tell commands (run after word translation, verbs stay Tanglish)
_SHOW_PRE = (
    r"(?P<pre>(?:(?:please|pls|some|a|an|the|one|quick|my|our|today|yesterday|tomorrow|"
    r"this\s+week|this\s+month|last\s+week|last\s+month|daily|full|overall)\s+)*)"
)
_SHOW_NOUN = (
    r"(?P<noun>expense\s+summary|task\s+list|to-?do\s+list|daily\s+summary|"
    r"progress|stats|status|report|summary|wrap[\s-]?up|recap|"
    r"mistakes|mistake|thappugal|thappu|thavaru(?:gal)?|thavugal|errors?|"
    r"tasks|task|todos|to-?dos|reminders|reminder|"
    r"expenses|expense|spending|selavu(?:gal)?|"
    r"settings|setting|config|menu|options|features|help|"
    r"total|review|revision|hint|clue|level|voice)"
)
_SHOW_VERB = (
    r"(?P<verb>kaattu|kaatu|kattu|kattuda|kaatunga|kaattunga|kattunga|kaatuda|kaattuda|kaatungo|kattungo|"
    r"paaru|paru|parunga|paarunga|paarungo|"
    r"sollu|solu|sollunga|sollungo|"
    r"kudu|kudunga|kudungo|thaa|thanga|venum|vendum|want|enna|ennda|enndada)"
)
_SHOW_RE = re.compile(
    rf"^{_SHOW_PRE}{_SHOW_NOUN}(?:\s+(?:ah|a|ai|na|oda))?\s+{_SHOW_VERB}[.!?]*$",
    re.I,
)
# "tasks enna" (noun directly followed by question verb, no "ku")
_SHOW_Q_RE = re.compile(
    rf"^{_SHOW_PRE}{_SHOW_NOUN}(?:\s+(?:ah|a|ai|na|oda))?\s+{_SHOW_VERB}[.!?]*$",
    re.I,
)


def _show_command(s: str) -> str | None:
    m = _SHOW_RE.match(s)
    if not m:
        return None
    pre = " ".join(
        w for w in m.group("pre").lower().split()
        if w not in ("please", "pls", "my", "our", "some", "a", "an", "the", "one", "quick", "full", "overall")
    )
    noun = re.sub(r"\s+", " ", m.group("noun").lower().strip())
    if noun in ("expense summary", "expenses", "expense", "spending", "selavu", "selavugal"):
        return ("expenses " + pre).strip()
    if noun == "total":
        return ("total spent " + pre).strip()
    if noun in ("tasks", "task", "todos", "todo-list", "to-do list", "task list", "to-do list", "todo list", "reminders", "reminder"):
        return "my tasks"
    if noun in ("progress", "stats", "status", "report", "level", "progress"):
        return "progress"
    if noun in ("mistakes", "mistake", "thappugal", "thappu", "thavaru", "thavarugal", "thavugal", "error", "errors"):
        return "mistakes"
    if noun in ("summary", "daily summary", "wrap up", "wrap-up", "wrapup", "recap"):
        return "daily summary" if (noun == "daily summary" or pre == "daily") else "summary"
    if noun in ("settings", "setting", "config", "options", "features"):
        return "settings"
    if noun in ("menu", "help"):
        return "menu"
    if noun in ("review", "revision"):
        return "review"
    if noun == "hint" or noun == "clue":
        return "hint"
    return None


# ── Post-translation structural rules ────────────────────────────────

_SPEND_VERB = (
    r"spent|spend|paid|pay|bought|buy|purchased|purchase|did|done|gave|give|took|cost|costs|ate|eaten"
)
_EXP_OBJ = r"(?P<obj>[A-Za-z][A-Za-z&']*(?:\s+[A-Za-z][A-Za-z&']*){0,4}?)\s+"
_KU = r"(?:ku|kku|ukku|kaga|kaaga)"
_PARTICLE = r"(?:\s+(?:ah|a|ai|na|oda))?"
_DATE_ADVERB = re.compile(r"\b(today|yesterday|tomorrow)\b", re.I)


def _obj_and_dates(raw: str) -> tuple[str, str]:
    dates: list[str] = []

    def grab(m: re.Match[str]) -> str:
        dates.append(m.group(1).lower())
        return " "

    obj = _DATE_ADVERB.sub(grab, raw or "")
    obj = re.sub(r"\s+", " ", obj).strip(" ,.!-")
    obj = re.sub(r"^(?:(?:i|we|please|actually|and|also)(?:\s+|$))+", "", obj, flags=re.I).strip()
    obj = re.sub(r"\b(?:rupees?|rs\.?|inr|₹)\b", " ", obj, flags=re.I).strip(" ,.!-")
    obj = re.sub(r"\s+", " ", obj).strip()
    return obj, " ".join(dates)


def _spent_english(num: str, k: str | None, obj: str, dates: str, tail: str = "") -> str:
    out = f"spent ₹{num}{(k or '').strip()} "
    if obj:
        out += f"on {obj} "
    if dates:
        out += f"{dates} "
    out += (tail or "").strip()
    return re.sub(r"\s+", " ", out).strip()


def _is_clock_amount(s: str, m: re.Match[str]) -> bool:
    """True when the matched number is a clock time ('at 7', '7 pm'), not money."""
    pre = s[: m.start("num")]
    if re.search(r"\b(?:at|by|from|to)\s*$", pre, re.I):
        return True
    tail = s[m.end(): m.end() + 10]
    return bool(re.match(r"\s*(?:am|pm|a\.m|p\.m|o'?clock|hours?|hrs?|minutes?|mins?|days?|weeks?|months?)\b", tail, re.I))


def _expense_add(s: str) -> str | None:
    """Rewrite Thanglish expense sentences into 'spent ₹N on <label> <date>'."""
    # E1: "<obj> ku <amount> [particle] <spend verb> [tail]"
    m = re.search(
        rf"(?P<obj>[A-Za-z][A-Za-z&']*(?:\s+[A-Za-z][A-Za-z&']*){{0,4}}?)\s+{_KU}{_PARTICLE}\s*"
        rf"(?:₹|rs\.?|inr)?\s*(?P<num>{_NUMBER})\s*(?P<k>k|thousand)?\s*(?:rupees?|rs\.?|inr|₹|/-)?"
        rf"{_PARTICLE}\s+(?P<verb>{_SPEND_VERB})(?:\s+(?:ah|a|ai|na|oda|please|now))*\b(?P<tail>.*)$",
        s, flags=re.I,
    )
    if m:
        if _is_clock_amount(s, m) or m.group("obj").strip().lower() == "at":
            return None
        obj, dates = _obj_and_dates(m.group("obj"))
        tail = m.group("tail").strip()
        tail_dates = _DATE_ADVERB.findall(tail)
        if tail_dates:
            dates = (dates + " " + " ".join(d.lower() for d in tail_dates)).strip()
            tail = _DATE_ADVERB.sub(" ", tail)
        tail = re.sub(r"\b(?:please|now|only|itself)\b", " ", tail, flags=re.I)
        return _spent_english(m.group("num"), m.group("k"), obj, dates, tail)

    # E5: "<spend verb> <amount> [particle] <obj> ku" (verb first)
    m = re.match(
        rf"^(?P<verb>{_SPEND_VERB})\s+(?:₹|rs\.?|inr)?\s*(?P<num>{_NUMBER})\s*(?P<k>k|thousand)?\s*"
        rf"(?:rupees?|rs\.?|inr|₹)?\s*(?:on|for|to)?\s*(?P<obj>[A-Za-z][A-Za-z&']*(?:\s+[A-Za-z][A-Za-z&']*){{0,3}}?)"
        rf"\s+{_KU}{_PARTICLE}\s*[.!?]*$",
        s, flags=re.I,
    )
    if m:
        if _is_clock_amount(s, m):
            return None
        obj, dates = _obj_and_dates(m.group("obj"))
        return _spent_english(m.group("num"), m.group("k"), obj, dates)

    # E2: "[prefix] <amount> [<obj> ku] <spend verb> [tail]"
    m = re.match(
        rf"^(?P<pre>[^0-9]*?)(?:₹|rs\.?|inr)?\s*(?P<num>{_NUMBER})\s*(?P<k>k|thousand)?\s*(?:rupees?|rs\.?|inr|₹|/-)?"
        rf"{_PARTICLE}\s*(?:(?P<obj>[A-Za-z][A-Za-z&']*(?:\s+[A-Za-z][A-Za-z&']*){{0,3}}?)\s+{_KU}{_PARTICLE}\s*)?"
        rf"(?P<verb>{_SPEND_VERB})\b(?P<tail>.*)$",
        s, flags=re.I,
    )
    if m:
        if _is_clock_amount(s, m):
            return None
        pre = m.group("pre").strip()
        obj = m.group("obj") or ""
        if obj:
            obj, dates = _obj_and_dates(obj)
            pre_obj, pre_dates = _obj_and_dates(pre)
            if pre_obj and pre_obj.lower() not in ("i", "we"):
                obj = (obj + " " + pre_obj).strip()
                dates = (dates + " " + pre_dates).strip()
            elif pre_obj:
                dates = (pre_dates + " " + dates).strip()
        else:
            obj, dates = _obj_and_dates(pre)
        tail = m.group("tail").strip()
        tail_dates = _DATE_ADVERB.findall(tail)
        if tail_dates:
            dates = (dates + " " + " ".join(d.lower() for d in tail_dates)).strip()
            tail = _DATE_ADVERB.sub(" ", tail)
        tail = re.sub(r"\b(?:please|now|only|itself|ah|a|ai|na|oda)\b", " ", tail, flags=re.I).strip(" ,.!-")
        return _spent_english(m.group("num"), m.group("k"), obj, dates, tail)

    # E4: "<obj words> <amount> <spend verb> [tail]" (no ku)
    m = re.match(
        rf"^(?P<obj>(?:[A-Za-z][A-Za-z&']*)(?:\s+[A-Za-z][A-Za-z&']*){{0,4}})\s+"
        rf"(?:₹|rs\.?|inr)?\s*(?P<num>{_NUMBER})\s*(?P<k>k|thousand)?\s*(?:rupees?|rs\.?|inr|₹|/-)?"
        rf"{_PARTICLE}\s+(?P<verb>{_SPEND_VERB})\b(?P<tail>.*)$",
        s, flags=re.I,
    )
    if m:
        if _is_clock_amount(s, m):
            return None
        obj, dates = _obj_and_dates(m.group("obj"))
        tail = m.group("tail").strip()
        tail_dates = _DATE_ADVERB.findall(tail)
        if tail_dates:
            dates = (dates + " " + " ".join(d.lower() for d in tail_dates)).strip()
            tail = _DATE_ADVERB.sub(" ", tail)
        tail = re.sub(r"\b(?:please|now|only|itself|ah|a|ai|na|oda)\b", " ", tail, flags=re.I).strip(" ,.!-")
        return _spent_english(m.group("num"), m.group("k"), obj, dates, tail)

    # E3: short whole-message "<obj> ku <amount> [date tail]"
    m = re.match(
        rf"^(?P<pre>.*?)(?P<obj>[A-Za-z][A-Za-z&']*(?:\s+[A-Za-z][A-Za-z&']*){{0,4}}?)\s+{_KU}{_PARTICLE}\s*"
        rf"(?:₹|rs\.?|inr)?\s*(?P<num>{_NUMBER})\s*(?P<k>k|thousand)?\s*(?:rupees?|rs\.?|inr|₹|/-)?"
        rf"(?P<tail>(?:\s+(?:today|yesterday|tomorrow|only|itself|now|please))*)\s*[.!?]*$",
        s, flags=re.I,
    )
    if m:
        if _is_clock_amount(s, m):
            return None
        obj, dates = _obj_and_dates((m.group("pre") or "") + " " + m.group("obj"))
        tail_dates = _DATE_ADVERB.findall(m.group("tail") or "")
        if tail_dates:
            dates = (dates + " " + " ".join(d.lower() for d in tail_dates)).strip()
        return _spent_english(m.group("num"), m.group("k"), obj, dates)
    return None


def _expense_query(s: str) -> str | None:
    """'food ku how much spent' → 'how much spent on food'."""
    m = re.search(
        rf"(?P<cat>[A-Za-z][A-Za-z&']*(?:\s+[A-Za-z][A-Za-z&']*){{0,3}}?)\s+{_KU}\s+"
        r"how\s+much\s*(?:(?:money|rupees?|cash)\s*)?(?:(?:spent|expenses?|spending|total)\b)?(?P<rest>.*)$",
        s, flags=re.I,
    )
    if m:
        obj, dates = _obj_and_dates(m.group("cat"))
        rest = re.sub(r"\s+", " ", m.group("rest")).strip(" ,.!")
        parts = ["how much spent"]
        if obj:
            parts.append("on " + obj)
        if dates:
            parts.append(dates)
        if rest:
            parts.append(rest)
        if obj or rest:
            return " ".join(parts)
    # "total how much spent ..." → "how much spent total ..."
    m = re.match(
        r"^total\s+(?:how\s+much|money)\s*(?:spent|expenses?|spending|total)?\b(?P<rest>.*)$",
        s, flags=re.I,
    )
    if m:
        rest = re.sub(r"\s+", " ", m.group("rest")).strip(" ,.!")
        return ("how much spent total " + rest).strip()
    return None


def _reminder(s: str) -> str | None:
    m = re.search(r"\bremind\s+me\b", s, re.I)
    if not m:
        return None
    before = s[: m.start()].strip(" ,.!")
    after = s[m.end():].strip(" ,.!")
    body = (before + " " + after).strip()
    body = re.sub(r"^(?:to|about|that)\s+", "", body, flags=re.I).strip()
    body = _dative(_go_order(body))
    body = re.sub(r"\s+(?:please|now|ok|okay|seri|sari)$", "", body, flags=re.I).strip()
    if not body:
        return "remind me"
    return "remind me to " + body


def _task_rules(s: str) -> str | None:
    # Complete task: "task 2 done" / "2 ah done" / "done task 2"
    m = re.match(
        r"^(?:please\s+)?(?:(?:task|todo|to-do)\s*)?#?(\d+)\s*(?:ah|a|ai|na|oda)?\s*"
        r"(?:done|complete|completed|finished)\b.*[.!?]*$",
        s, flags=re.I,
    )
    if m:
        return f"done {m.group(1)}"
    m = re.match(
        r"^(?:please\s+)?(?:done|complete|completed|finish|finished|mark)\s+(?:as\s+)?(?:task\s*)?#?(\d+)\b.*[.!?]*$",
        s, flags=re.I,
    )
    if m:
        return f"done {m.group(1)}"
    # Delete task: "task 2 delete" / "2 ah delete" / "delete pannu task 2"
    m = re.match(
        r"^(?:please\s+)?(?:(?:task|todo|to-do)\s*)?#?(\d+)\s*(?:ah|a|ai|na|oda)?\s*"
        r"(?:delete|cancel|remove|drop)\b.*[.!?]*$",
        s, flags=re.I,
    )
    if m:
        return f"delete task {m.group(1)}"
    m = re.match(
        r"^(?:please\s+)?(?:delete|cancel|remove|drop)\s+(?:pannu\s+)?(?:task\s*|reminder\s*)?#?(\d+)(?:\s+(?:from\s+)?(?:my\s+)?(?:tasks?|list))?[.!?]*$",
        s, flags=re.I,
    )
    if m:
        return f"delete task {m.group(1)}"
    # Delete last: "last expenses delete" / "last task remove" / "kadaisi selavu delete"
    m = re.match(
        r"^(?:please\s+)?(?:the\s+)?last\s+(?P<kind>expenses?|expense|spent|spending|transaction|tasks?|task|reminders?|reminder)\s*"
        r"(?:ah|a|ai|na|oda)?\s*(?:delete|cancel|remove|drop|undo)\b.*[.!?]*$",
        s, flags=re.I,
    )
    if m:
        word = m.group("kind").lower()
        kind = "expense" if word in ("expense", "expenses", "spent", "spending", "transaction") else "task"
        return f"delete last {kind}"
    # Add task: "task add <body>" / "add <body>" / "<body> task add [tail]"
    kind_rx = r"(?:task|todo|to-do)"
    m = re.match(
        rf"^(?:please\s+)?(?:(?:a|an|the|new)\s+)?{kind_rx}\s+add(?:\s+(?:a|an|the|new))?\s*[:#\-–]?\s*(?P<body>.+)$",
        s, flags=re.I,
    )
    if m:
        body = m.group("body").strip(" ,.!-")
        return f"add task {body}" if body else None
    m = re.match(
        rf"^(?:please\s+)?add(?:\s+{kind_rx})?\s*[:#\-–]?\s*(?P<body>.+?)\s+{kind_rx}\s+add\s*[.!?]*$",
        s, flags=re.I,
    )
    if m:
        return "add task " + m.group("body").strip(" ,.!-")
    m = re.match(
        rf"^(?:please\s+)?(?P<body>.+?)\s+(?:(?:a|an|the)\s+)?{kind_rx}\s+add\b(?P<tail>.*)$",
        s, flags=re.I,
    )
    if m:
        body = re.sub(r"^(?:a|an|the)\s+", "", m.group("body").strip(" ,.!-"), flags=re.I)
        body = re.sub(r"\s+(?:a|an|the)$", "", body, flags=re.I)
        tail = m.group("tail").strip(" ,.!-")
        return ("add task " + body + (" " + tail if tail else "")).strip()
    m = re.match(
        r"^(?:please\s+)?add\s+(?!(?:task|todo|to-do)\b)(?P<body>.+)$",
        s, flags=re.I,
    )
    if m:
        body = m.group("body").strip(" ,.!-")
        return f"add task {body}" if body else None
    return None


_TIMED_START = re.compile(
    r"^(?:today|tomorrow|yesterday|every\s+(?:day|week|month|morning|evening|night)|"
    r"morning|afternoon|evening|night|at\s+\d{1,2}|on\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday))\b",
    re.I,
)
_TIMED_CUE = re.compile(
    r"\bat\s+\d{1,2}(?::\d{2})?\b|\bevery\s+(?:day|week|month|morning|evening|night)\b", re.I
)
_TIMED_QMARK = re.compile(r"\b(?:how|what|when|where|why|who|which|is|are|do|does|did|can)\b", re.I)


def _timed_action(s: str) -> str | None:
    """'tomorrow at 7 pay electricity bill' → 'remind me to ...' (a timed plan)."""
    body = s.strip(" .!")
    if not body or "?" in s:
        return None
    if not _TIMED_START.match(body) or not _TIMED_CUE.search(body):
        return None
    if _TIMED_QMARK.search(body) or len(body.split()) < 2:
        return None
    return "remind me to " + body


def _leading_it(s: str) -> str:
    """'this skip' / 'it pause' → 'skip' / 'pause' (Tanglish word order)."""
    return re.sub(
        r"^(?:(?:this|that|it|now)\s+)(?=(?:skip|pause|stop|start|continue|review|hint|progress|done|delete)\b)",
        "", s, flags=re.I,
    )


def _lesson_order(s: str) -> str:
    """'lesson start' / 'lesson ah start' → 'start lesson'."""
    m = re.match(
        r"^(?:please\s+)?(?:lesson|class|english)\s*(?:ah|a|ai|na|oda)?\s+"
        r"(?P<verb>start|begin|resume|continue)\b.*[.!?]*$",
        s, flags=re.I,
    )
    if m:
        return f"{m.group('verb').lower()} lesson"
    m = re.match(
        r"^(?:please\s+)?(?:learn|study)\s+english\s*[.!?]*$",
        s, flags=re.I,
    )
    if m:
        return "learn english"
    return s


# ── Public API ────────────────────────────────────────────────────────

_TANGLISH_HINTS = re.compile(
    r"\b(?:vanakkam|vanakam|vannakkam|nandri|nanri|epdi|eppadi|yepdi|irukka|irukkinga|irukkenga|"
    r"irukkeenga|irukingala|irukkingala|irukku|enna|ennda|ennada|yenna|panra|panringa|panreenga|"
    r"pannura|pannuringa|panna|pannalam|panalam|mudiyum|hai|haih|aamaam|aamaa|aama|illa|illai|"
    r"illaye|vendam|vendaam|venda|seri|sari|romba|rombaa|semma|mikka|konjam|"
    r"ennoda|enoda|enadu|yenoda|unnoda|unoda|enakku|enaku|unakku|unaku|peyar|peru|"
    r"naan|nan|naanga|naangal|naam|namma|neenga|neengal|nee|avan|ivan|aval|ival|avanga|ivanga|"
    r"indha|intha|andha|antha|idhu|ithu|adhu|athu|idha|adha|ellam|ellame|onnum|"
    r"evlo|evvalavu|evvalo|evvalav|ethana|ethanai|eppo|eppodhu|eppovu|enga|engae|yaar|yaaru|ethu|edhu|"
    r"inniki|innaikku|innaiku|inaikku|innik|innikku|indru|naalaikku|naalaiku|nalaikku|naalai|nethu|"
    r"neththu|netthu|netru|ippo|ippodhu|ippa|kaalaila|kaalaiyil|kaalai|kalaila|kalaiyil|saayangalam|"
    r"sayangalam|saayangaalam|maalai|maalaiyil|maala|maalaaila|madhiyanam|pagal|pakal|raathiri|rathiri|"
    r"iravu|nimisham|nimishangal|manineram|naalum|thinam|dhinam|thinamum|dhinamum|ovvoru|ovoru|"
    r"vaaram|vaarangal|maadham|maatham|maasam|masam|varusham|varudam|aandu|naatkal|naal|"
    r"thingal|sevvai|sevvaai|budhan|puthan|viyazhan|vyazhan|nyayiru|gnayiru|poana|poyana|adutha|oru|"
    r"onnu|ondru|rendu|irandu|randu|moonu|moondru|naalu|naangu|anju|aindhu|aaru|ezhu|ettu|pathu|nooru|"
    r"aayiram|ayiram|"
    r"selavu|selavugal|selavachu|selavazh\w*|selavitt\w*|selavik\w*|kharch\w*|khareed\w*|kuduth\w*|"
    r"koduth\w*|kudunga|kudunga|kodunga|kuduka|kudich\w*|vaang\w*|vang\w*|saap\w*|soru|unavu|tiffin|"
    r"kaapi|kapi|paal|paalu|kaaikari|kaikari|kaaykari|kaai|pazham|palam|marundhu|marunthu|marundu|"
    r"maathirai|mathirai|kaichal|kaaichal|vaadagai|vadagai|pusthagam|puthagam|cinema|cinemaa|padam|"
    r"thuni|parisu|kaasu|panam|dabbu|ruba|rooba|rubai|rupai|"
    r"paadam|paadangal|padik\w*|kathukk\w*|eduthukk\w*|eduppom|aarambik\w*|arambik\w*|thallu|thallunga|"
    r"nirutth\w*|niruth\w*|podhum|pothum|thodar\w*|revision|kuri|kurippu|thappugal|thappu|thavaru\w*|"
    r"thavugal|summari|leval|pannu|pannunga|pannungo|pannanum|pannalam|pannalaam|pannuvom|panna|"
    r"panniten|pannaen|pannitten|panniyachu|panniduchu|pannuda|pannala|podu|podunga|podungo|poda|"
    r"nyabag\w*|gnyabag\w*|kudu|kudunga|kaattu|kaatu|kattu|kattuda|kattunga|kaatunga|"
    r"kaattunga|kattunga|kaatuda|paaru|paru|parunga|paarunga|sollu|solu|sollunga|thaa|thanga|"
    r"venum|vendum|mudich\w*|mudith\w*|mudinjadhu|mudinthadhu)\b"
    r"|\b\d{1,2}\s*mani(?:kku|ku|yil|yile|yum)?\b|\b\d{1,2}\s*(?:ku|kku)\b|\b(?:en|yen|un)\s+(?:peyar|peru)\b|\b\w+\s+(?:ku|kku|ukku|kaga|kaaga)\b",
    re.I,
)


def is_tanglish(text: str) -> bool:
    """True when the text looks like Thanglish (Tamil words in Latin letters)."""
    return bool(text and _TANGLISH_HINTS.search(text))


def _polish(s: str) -> str:
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\s+([,.!?])", r"\1", s)
    s = re.sub(r"^i\b", "I", s)
    s = re.sub(r"\bi\b", "I", s)
    if s and s[0].isalpha():
        s = s[0].upper() + s[1:]
    return s


def to_english(text: str | None) -> str:
    """Translate Thanglish commands/sentences into English understood by SAISH.

    English text passes through unchanged.  Unknown Tamil words stay as-is.
    """
    if not text:
        return ""
    # Check meaning-questions on the raw text first: _clean() may drop a trailing
    # address filler that is actually the word being asked about ("meaning of seri").
    raw_meta = re.sub(r"\s+", " ", (text or "").replace("\u2019", "'").replace("\u2018", "'")).strip()
    if re.match(
        r"^(?:what\s+(?:is|does)\s+(?:the\s+)?(?:meaning|mean)|what\s+does\s+[A-Za-z']+\s+mean\b|"
        r"\bmeaning\s+of\b|\btranslate\b|\bpronounce\b|\bhow\s+(?:do\s+you|to)\s+say\b|\bspell\b)",
        raw_meta, flags=re.I,
    ):
        return raw_meta
    m = re.match(
        r"^(?P<word>[A-Za-z][A-Za-z']*)\s+(?:(?:oda|in|ku|kku|od|la)\s+)?(?:meaning|artha[m]?)\s*"
        r"(?:enna|ennda|sollu\w*|kudu\w*|what)?[.!?]*$",
        raw_meta, flags=re.I,
    )
    if m:
        return "what is the meaning of " + m.group("word").lower()
    m = re.match(
        r"^(?P<word>[A-Za-z][A-Za-z']*)\s+(?:enna|ennda|na\s+enna)\s+(?:meaning|artha[m]?)\b",
        raw_meta, flags=re.I,
    )
    if m:
        return "what is the meaning of " + m.group("word").lower()
    s = _clean(text)
    if not is_tanglish(s):
        return s

    # 1) Raw structural commands (before word-for-word translation)
    m = _NAME_RE.match(s)
    if m:
        return _polish("my name is " + m.group("name").strip(" ."))
    m = _VOICE_RE.match(s)
    if m:
        state = (m.group("state") or "").lower()
        if state in ("on", "venum", "vendum", "podu", "podunga", "podungo"):
            return "voice on"
        if state in ("off", "vendam", "venda", "vendaam"):
            return "voice off"
    m = _LEVEL_RE.match(s)
    if m:
        return "level " + m.group("lvl").lower()
    if _HELP_RE.match(s):
        return "help"

    # 2) Word / phrase translation (dative reordering waits until structural rules run)
    t = _translate_words(s)

    # 3) Show / tell commands (kaattu, sollu, kudu, venum ...)
    shown = _show_command(t)
    if shown is not None:
        return _polish(shown)

    # 4) Structural post-translation rules (before dative reordering)
    res = _lesson_order(t)
    if res != t:
        t = res

    done = False
    rem = _reminder(t)
    if rem is not None:
        t, done = rem, True
    if not done:
        res = _task_rules(t)
        if res is not None:
            t, done = res, True
    if not done:
        q = _expense_query(t)
        if q is not None:
            t, done = q, True
    if not done:
        exp = _expense_add(t)
        if exp is not None:
            t, done = exp, True
    if not done:
        t = _go_order(_dative(_leading_it(t)))
        timed = _timed_action(t)
        if timed is not None:
            t = timed

    # 5) Final clean-up
    t = re.sub(r"\b(?:please|pls|plz)\s*$", "", t, flags=re.I).strip()
    t = re.sub(r"\s+([,.!?])", r"\1", t)
    if not t:
        return ""
    return _polish(t)


def looks_like_tanglish_question(text: str) -> bool:
    """True when a Tanglish message is asking something ("idhu enna", "epdi irukku")."""
    if not text or not is_tanglish(text):
        return False
    s = _clean(text)
    if s.endswith("?"):
        return True
    return bool(re.search(
        r"\b(?:epdi|eppadi|yepdi|evlo|evvalavu|ethana|eppo|eppodhu|enga|engae|yaar|yaaru|edhu|ethu|enna|ennda|ennada|yenna)\b",
        s, flags=re.I,
    ))
