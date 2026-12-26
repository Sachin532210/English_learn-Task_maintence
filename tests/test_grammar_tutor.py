"""Offline English teaching engine: grammar rules, grading heuristics, demo tutor, curriculum."""

from __future__ import annotations

import pytest

from app.ai import curriculum as C
from app.ai import grammar_rules as G
from app.ai import tutor as T


# ── Grammar checker ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("wrong", "right", "needle_in_explanation"),
    [
        ("She don't like tea.", "She doesn't like tea.", "doesn't"),
        ("He go to office every day.", "He goes to office every day.", "-s or -es"),
        ("I am agree with you.", "I agree with you.", "Agree"),
        ("We discussed about the plan.", "We discussed the plan.", "Discuss"),
        ("He is go to school.", "He is going to school.", "-ing"),
        ("There is many books on the table.", "There are many books on the table.", "there are"),
        ("I bought a apple yesterday.", "I bought an apple yesterday.", "an"),
        ("I did not went to school yesterday.", "I did not go to school yesterday.", "base verb"),
        ("I am living here since five years.", "I am living here for five years.", "for"),
        # polite permission requests (natural Indian English: "sir" is kept)
        (
            "Could you please give the permission to go home early, sir?",
            "Could you please give me permission to go home early, sir?",
            "permission",
        ),
        ("Can l go to home early", "Can I go home early", "home"),
    ],
)
def test_check_grammar_fixes_common_mistakes(wrong, right, needle_in_explanation):
    corrected, corrections = G.check_grammar(wrong)
    assert corrected == right
    assert corrections, wrong
    first = corrections[0]
    assert first.original and first.corrected
    assert needle_in_explanation.lower() in first.explanation.lower()


def test_check_grammar_fixes_common_typos():
    corrected, corrections = G.check_grammar("I recieve teh invoice.")
    assert corrected == "I receive the invoice."
    assert {c.category for c in corrections} == {"spelling"}
    corrected, corrections = G.check_grammar("There are no invoice deatils.")
    assert corrected == "There are no invoice details."
    assert corrections and corrections[0].original == "deatils"


@pytest.mark.parametrize(
    "sentence",
    [
        "Yesterday I went to the market with my sister.",
        "I am learning English because I want to speak confidently.",
        "She is knowing the answer.",  # not covered by the rule set — left untouched
        "she likes to play cricket",  # lowercase is not a grammar error
    ],
)
def test_check_grammar_leaves_correct_sentences_alone(sentence):
    corrected, corrections = G.check_grammar(sentence)
    assert corrected == sentence
    assert corrections == []


def test_has_english_content():
    assert G.has_english_content("I am fine") is True
    assert G.has_english_content("hello") is False
    assert G.has_english_content("1234") is False
    assert G.has_english_content("नमस्ते") is False


# ── Choice grading ─────────────────────────────────────────────────────


OPTIONS = ["go", "goes", "going", "gone"]


@pytest.mark.parametrize("answer", ["B", "b", "goes", "B) goes", "answer: goes"])
def test_grade_choice_accepts_letter_or_text(answer):
    ok, understood, feedback = T.grade_choice(answer, "B", OPTIONS, "He goes.")
    assert (ok, understood) == (True, True)
    assert "Correct" in feedback


def test_grade_choice_marks_wrong_answer():
    ok, understood, feedback = T.grade_choice("A", "B", OPTIONS, "He goes.")
    assert (ok, understood) == (False, True)
    assert "Not quite" in feedback
    assert "B (goes)" in feedback
    assert "He goes." in feedback


def test_grade_choice_unclear_answer():
    ok, understood, _ = T.grade_choice("banana", "B", OPTIONS, "He goes.")
    assert (ok, understood) == (False, False)


def test_parse_choice_returns_none_for_non_choice():
    assert T.parse_choice("banana", OPTIONS) is None
    assert T.parse_choice("C", OPTIONS) == "C"


# ── Heuristic grading (demo mode, no LLM) ──────────────────────────────


def test_heuristic_grade_sentence_accepts_good_sentence():
    res = T.heuristic_grade_sentence(
        "Write a sentence using 'commute'.",
        "I commute to work by metro every morning.",
        "commute",
    )
    assert res.is_correct is True
    assert res.score >= 0.7
    assert res.corrections == []


def test_heuristic_grade_sentence_needs_target_word():
    res = T.heuristic_grade_sentence(
        "Write a sentence using 'commute'.",
        "I go to the office by bus every single morning.",
        "commute",
    )
    assert res.is_correct is False
    assert "commute" in res.feedback


def test_heuristic_grade_sentence_flags_grammar_slip():
    res = T.heuristic_grade_sentence(
        "Write a sentence using 'commute'.",
        "I commute to work and he go by bus every day.",
        "commute",
    )
    # Still a pass (the word is used well) but the small slip is flagged and explained.
    assert res.is_correct is True
    assert res.corrections
    assert res.corrections[0]["original"] == "he go"
    assert res.corrections[0]["corrected"] == "he goes"
    assert "Small fix" in res.feedback


def test_heuristic_grade_speaking_rewards_full_answers():
    long_answer = (
        "Every morning I wake up at six o'clock, drink a cup of tea, read the news for ten minutes "
        "and then I commute to work by metro."
    )
    res = T.heuristic_grade_speaking("Tell me about your morning routine.", long_answer)
    assert res.is_correct is True
    assert res.score >= 0.6


def test_heuristic_grade_speaking_short_answer_fails():
    res = T.heuristic_grade_speaking("Tell me about your morning routine.", "I wake up.")
    assert res.is_correct is False


async def test_grade_sentence_without_llm_uses_heuristics():
    res = await T.grade_sentence(None, "Use 'commute' in a sentence.", "I commute by metro every day.", "commute")
    assert res.is_correct is True


async def test_grade_speaking_without_llm_uses_heuristics():
    res = await T.grade_speaking(None, "Describe your day.", "I woke up early and I went to the market with my friends.")
    assert res.is_correct is True


# ── Demo tutor replies ─────────────────────────────────────────────────


def test_demo_tutor_explains_vocab_word():
    out = T.demo_tutor_reply("What is the meaning of commute?")
    assert "commute" in out["reply"].lower()
    assert "travel regularly" in out["reply"].lower()
    assert out["corrections"] == []


def test_demo_tutor_handles_unknown_word():
    out = T.demo_tutor_reply("meaning of zyzzyva")
    assert "offline word bank" in out["reply"].lower()


def test_demo_tutor_corrects_requested_sentence():
    out = T.demo_tutor_reply("Is this correct: She don't like tea.")
    assert "She doesn't like tea." in out["reply"]
    assert out["corrections"]
    assert out["corrections"][0]["original"] == "She don't"
    assert out["corrections"][0]["corrected"] == "She doesn't"


def test_demo_tutor_confirms_correct_sentence():
    out = T.demo_tutor_reply("Is this correct: I went to the market yesterday.")
    assert out["reply"] == "This looks correct to me — nice work!"
    assert out["corrections"] == []


def test_llm_prompt_protects_polite_address_and_ignores_voice_request():
    from app.ai.tutor import _GRADE_SYSTEM, _intent_system_prompt

    prompt = _intent_system_prompt(
        "Sachin", "intermediate", "2026-12-25", "Asia/Kolkata",
        "Friday, 25 December 2026, 03:30 PM",
    )
    assert "Ma'am" in prompt and "NEVER list them as mistakes" in prompt
    assert "give voice" in prompt
    assert "add one short example" not in prompt
    assert "Polite address words (Ma'am, Madam, Sir, Ji) are not mistakes." in _GRADE_SYSTEM
    # The LLM is explicitly told to find and correct real mistakes everywhere.
    assert "give the permission" in prompt and "go to home" in prompt
    assert "give the permission" in _GRADE_SYSTEM and "go to home" in _GRADE_SYSTEM
    assert "give the permission" in T._TRANSLATE_GRADE_RULES


def test_check_grammar_keeps_polite_address_words_and_reports_only_real_faults():
    corrected, corrections = G.check_grammar("Can l go to home early, sir?")
    assert corrected == "Can I go home early, sir?"
    pairs = {(c.original, c.corrected) for c in corrections}
    assert ("go to home", "go home") in pairs
    assert ("l", "I") in pairs
    for c in corrections:
        assert "sir" not in c.original.lower() and "sir" not in c.corrected.lower()

    # Already-correct polite requests produce no corrections.
    for text in (
        "Could you allow me to leave early, sir?",
        "Can I go home early today?",
        "Could you please give me permission to go home early, sir?",
        "Could you please give the permission to him?",
    ):
        out, cs = G.check_grammar(text)
        assert out == text and cs == [], text

    # Third-person past tense "gave the permission" is not turned into "gave me permission".
    out, cs = G.check_grammar("The manager gave the permission for the event.")
    assert out == "The manager gave the permission for the event."
    assert cs == []


def test_demo_tutor_finds_and_fixes_polite_permission_mistake():
    out = T.demo_tutor_reply("Could you please give the permission to go home early, sir?")
    assert "clear and correct" not in out["reply"].lower()
    assert "give me permission to go home early, sir?" in out["reply"]
    assert any(c["original"] == "give the permission" and c["corrected"] == "give me permission" for c in out["corrections"])

    out = T.demo_tutor_reply("Can l go to home early")
    assert "Can I go home early" in out["reply"]
    pairs = {(c["original"], c["corrected"]) for c in out["corrections"]}
    assert ("go to home", "go home") in pairs and ("l", "I") in pairs


def test_demo_tutor_handles_small_talk_without_grading_it():
    for text in ("Hey how are you", "How are you doing?", "hey there how are you", "how are you today"):
        out = T.demo_tutor_reply(text)
        assert out["reply"] == "I'm doing great, thanks! 😊 How are you?", text
        assert "correct" not in out["reply"].lower(), text
        assert "detail" not in out["reply"].lower(), text


def test_demo_tutor_fixes_mistake_in_free_sentence():
    out = T.demo_tutor_reply("She go to office every day and she don't like tea.")
    assert out["corrections"]
    assert "corrected sentence" in out["reply"].lower()


def test_demo_tutor_prompts_english_for_non_english_input():
    out = T.demo_tutor_reply("12345")
    assert "practising in english" in out["reply"].lower()


def test_demo_tutor_praises_clean_sentence():
    out = T.demo_tutor_reply("Yesterday I went to the market with my sister.")
    assert out["reply"] == "That sentence is clear and correct — well done!"
    assert "detail" not in out["reply"].lower()
    assert out["corrections"] == []


def test_demo_tutor_handles_acknowledgements_and_signoffs():
    assert "got it" in T.demo_tutor_reply("ok")["reply"].lower()
    assert "got it" in T.demo_tutor_reply("Confirm")["reply"].lower()
    assert "got it" in T.demo_tutor_reply("yes")["reply"].lower()
    assert T.demo_tutor_reply("Bye")["reply"].startswith("Bye! 👋")
    assert "thanglish" in T.demo_tutor_reply("Thanglish")["reply"].lower()


def test_demo_tutor_does_not_praise_commands_fragments_or_unknown_requests():
    for text in (
        "Show the notes", "New word", "change name kumar", "Remove it", "this is BNI",
        "Yes I more practice", "Show invoices", "hello colud you show invoices",
        "I want to add a client", "let me know follow up invoices",
        "could you show the invoices",
    ):
        reply = T.demo_tutor_reply(text)["reply"]
        assert "clear and correct" not in reply.lower(), text
        assert "saish" in reply.lower(), text
        assert "good question" not in reply.lower(), text
    # A help-prefixed message gets the menu hint, not a lesson grade.
    assert "menu" in T.demo_tutor_reply("help, Show my invoices")["reply"].lower()


def test_demo_tutor_typo_sentence_gets_correction_not_praise():
    out = T.demo_tutor_reply("there are no invoice deatils")
    assert "invoice details" in out["reply"]
    assert "clear and correct" not in out["reply"].lower()


def test_demo_tutor_identity_and_voice_small_talk():
    assert "You're *Sachin*" in T.demo_tutor_reply("What's my name", name="Sachin")["reply"]
    assert "SAISH" in T.demo_tutor_reply("What is your name")["reply"]
    assert "voice notes" in T.demo_tutor_reply("Will you communicate with voice msg")["reply"]
    assert "ready to help" in T.demo_tutor_reply("What's happen?")["reply"]


# ── Curriculum ─────────────────────────────────────────────────────────


def test_curriculum_has_ten_valid_lessons_per_level():
    assert C.validate_bank() == []
    for level in C.LEVEL_ORDER:
        assert C.lesson_count(level) == 10
        for index in range(10):
            lesson = C.get_lesson(level, index)
            for key in ("topic", "concept", "examples", "grammar", "vocab", "vocab_quiz", "sentence", "speaking"):
                assert lesson.get(key), f"{level}[{index}] missing {key}"
            assert len(lesson["grammar"]) >= 2
            assert len(lesson["vocab"]) == 3
            for q in lesson["grammar"] + [lesson["vocab_quiz"]]:
                assert 2 <= len(q["options"]) <= 4
                assert q["answer"] in "ABCD"[: len(q["options"])]
            assert lesson["vocab_quiz"]["options"]
            assert lesson["sentence"]["target"]


def test_next_topic_wraps_within_the_level():
    assert C.next_topic("beginner", 0) == C.get_lesson("beginner", 0)["topic"]
    assert C.next_topic("beginner", 1) == C.get_lesson("beginner", 1)["topic"]
    # After the 10th lesson the bank starts again from the first topic of that level.
    assert C.next_topic("beginner", 10) == C.get_lesson("beginner", 0)["topic"]
    assert C.next_topic("advanced", 12) == C.get_lesson("advanced", 2)["topic"]


def test_word_forms_include_common_inflections():
    forms = T.word_forms("commute")
    assert "commute" in forms
    assert "commuting" in forms or "commuted" in forms
