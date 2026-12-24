"""Roleplay conversations: guided real-life English dialogues on WhatsApp.

The active conversation lives in ``User.context["roleplay"]`` so it survives
across messages.  Every learner turn is matched against the scenario's
``keywords`` (on-topic), lightly checked for grammar slips (recorded to the
mistake notebook), scored, and rewarded with gems.  Finishing all turns
awards the completion bonus and counts toward the ``roleplay_5`` badge.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import scenarios
from app.ai.grammar_rules import check_grammar
from app.models import User
from app.services import english as english_svc

SOURCE = "roleplay"
GEM_TURN = english_svc.GEM_ROLEPLAY_TURN
GEM_COMPLETE = english_svc.GEM_ROLEPLAY_BONUS


# ── State helpers ──────────────────────────────────────────────────────


def current_state(user: User) -> dict[str, Any] | None:
    rp = (user.context or {}).get("roleplay")
    if isinstance(rp, dict) and rp.get("id"):
        return rp
    return None


def _set_state(user: User, state: dict[str, Any] | None) -> None:
    ctx = dict(user.context or {})
    if state is None:
        ctx.pop("roleplay", None)
    else:
        ctx["roleplay"] = state
    user.context = ctx


def overview(user: User) -> dict[str, Any]:
    """Small status dict for the dashboard overview."""
    ctx = user.context or {}
    completed = int(ctx.get("roleplay_completed") or 0)
    state = current_state(user)
    if state is None:
        return {
            "active": False,
            "completed": completed,
            "scenarios": len(scenarios.SCENARIOS),
        }
    scen = scenarios.get_scenario(state.get("id"))
    return {
        "active": True,
        "id": state.get("id"),
        "title": scen["title"] if scen else str(state.get("id") or "Roleplay"),
        "icon": scen["icon"] if scen else "🎭",
        "partner": scen["partner"] if scen else "Partner",
        "turn": int(state.get("turn") or 0) + 1,
        "total_turns": len(scen["turns"]) if scen else 0,
        "completed": completed,
        "scenarios": len(scenarios.SCENARIOS),
    }


# ── Text helpers ───────────────────────────────────────────────────────


def _norm(text: str) -> str:
    s = (text or "").lower().replace("’", "'")
    s = re.sub(r"[^a-z0-9\s']", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _keyword_in(keyword: str, norm_text: str) -> bool:
    kw = _norm(keyword)
    if not kw:
        return False
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", norm_text))


def _matched(text_norm: str, keywords: list[str] | tuple[str, ...]) -> bool:
    return any(_keyword_in(kw, text_norm) for kw in keywords or [])


def list_scenarios_text() -> str:
    lines = ["🎭 *Roleplay scenarios*", ""]
    for i, s in enumerate(scenarios.SCENARIOS, start=1):
        lines.append(f"*{i})* {s['icon']} {s['title']} — {s['goal']}")
    lines.append("")
    lines.append("Say *roleplay* for the next one, or *roleplay 2* / *roleplay interview* to pick. Every scenario takes about 2 minutes.")
    return "\n".join(lines)


# ── Starting / hinting ─────────────────────────────────────────────────


async def start(session: AsyncSession, user: User, today: date, query: str | None = None) -> str:
    if query:
        scen = scenarios.find_scenario(query)
        if scen is None:
            return (
                f"I couldn't find a scenario called “{query}” 🤔\n\n" + list_scenarios_text()
            )
    else:
        completed = int((user.context or {}).get("roleplay_completed") or 0)
        scen = scenarios.SCENARIOS[completed % len(scenarios.SCENARIOS)] if scenarios.SCENARIOS else None
        if scen is None:
            return "No roleplay scenarios are available right now — please try again later."
    state = {
        "id": scen["id"],
        "turn": 0,
        "turns_done": 0,
        "matched": 0,
        "scores": [],
        "started_on": today.isoformat(),
    }
    _set_state(user, state)
    await session.flush()
    return "\n".join([
        f"🎭 *Roleplay: {scen['icon']} {scen['title']}*",
        "",
        f"_{scen['setting']}_",
        f"*Your goal:* {scen['goal']}",
        "",
        f"*{scen['partner']}:* {scen['opening']}",
        "",
        "Reply in English as yourself. Say *hint* for help, *end roleplay* to stop, or *roleplay list* for other scenarios.",
    ])


def hint(user: User) -> str:
    state = current_state(user)
    if state is None:
        return "There's no roleplay running — say *roleplay* to start one."
    scen = scenarios.get_scenario(state.get("id"))
    idx = int(state.get("turn") or 0)
    if scen is None or idx >= len(scen["turns"]):
        return "💡 *Hint:* keep the conversation going with a full sentence."
    turn = scen["turns"][idx]
    return f"💡 *Hint:* {turn['hint']}\n_For example:_ {turn['model']}"


# ── Turns ──────────────────────────────────────────────────────────────


async def handle_turn(
    session: AsyncSession,
    user: User,
    text: str,
    today: date,
    *,
    match_text: str | None = None,
    record_grammar: bool = True,
) -> str:
    """Grade one learner reply inside the active scenario and advance it."""
    state = current_state(user)
    if state is None:
        return "There's no roleplay running right now. Say *roleplay* to start one!"
    scen = scenarios.get_scenario(state.get("id"))
    if scen is None:
        _set_state(user, None)
        await session.flush()
        return "Something went wrong with that roleplay — say *roleplay* to start a fresh one."

    idx = int(state.get("turn") or 0)
    turns = scen["turns"]
    if idx >= len(turns):
        return await finish(session, user, today, ended=False)

    turn = turns[idx]
    raw = (text or "").strip()
    words = re.findall(r"[A-Za-z']+", raw)
    if len(words) < 2:
        return (
            "🤔 Give me a full sentence — even three or four words is enough.\n" + hint(user)
        )

    match_source = _norm(match_text if match_text is not None else raw)
    matched = _matched(match_source, turn.get("keywords", ()))

    corrections: list[dict[str, str]] = []
    if record_grammar:
        _, raw_corr = check_grammar(raw)
        corrections = english_svc._merge_corrections([], [
            {"original": c.original, "corrected": c.corrected, "category": c.category, "explanation": c.explanation}
            for c in raw_corr
        ])

    # Score: on-topic 0.5 · a fuller answer (≥5 words) 0.2 · clean grammar 0.3
    sc = (0.5 if matched else 0.0) + (0.2 if len(words) >= 5 else 0.0) + (0.3 if not corrections else 0.0)

    gems = 0
    if matched:
        gems = GEM_TURN
        user.gems = (user.gems or 0) + gems
    if corrections:
        await english_svc.record_corrections(session, user.id, corrections, source=SOURCE)

    parts: list[str] = []
    if matched and not corrections:
        parts.append("✅ *Nice!*")
    elif matched:
        parts.append("👍 *Good reply!*")
    else:
        parts.append("🤔 *Keep going!*")
    reply = " ".join(parts)
    block = english_svc.format_corrections_block(corrections)
    if block:
        reply += "\n\n" + block
    if not matched:
        reply += f"\n_Try working in:_ {turn['hint']}"
    reply += f"\n\n*{scen['partner']}:* {turn['reply']}"
    if gems:
        reply += f"\n💎 +{gems} gems"

    new_state = {
        **state,
        "turn": idx + 1,
        "turns_done": int(state.get("turns_done") or 0) + 1,
        "matched": int(state.get("matched") or 0) + (1 if matched else 0),
        "scores": [*list(state.get("scores") or []), round(sc, 2)],
    }
    _set_state(user, new_state)
    await session.flush()

    if idx + 1 >= len(turns):
        closing = await finish(session, user, today, ended=False)
        reply += "\n\n" + closing
    return reply


# ── Ending ─────────────────────────────────────────────────────────────


async def finish(session: AsyncSession, user: User, today: date, *, ended: bool) -> str:
    state = current_state(user)
    if state is None:
        return "There's no roleplay running right now. Say *roleplay* to start one!"
    scen = scenarios.get_scenario(state.get("id"))
    scores = [float(x) for x in (state.get("scores") or [])]
    done = len(scores)
    turns_total = len(scen["turns"]) if scen else 0
    avg = int(round(100.0 * sum(scores) / len(scores))) if scores else 0
    matched = int(state.get("matched") or 0)
    completed = bool(scen) and turns_total > 0 and done >= turns_total

    ctx = dict(user.context or {})
    ctx.pop("roleplay", None)
    if completed:
        ctx["roleplay_completed"] = int(ctx.get("roleplay_completed") or 0) + 1
        user.gems = (user.gems or 0) + GEM_COMPLETE
    user.context = ctx
    await session.flush()

    title = scen["title"] if scen else "Roleplay"
    lines: list[str] = [
        f"🎭 *Roleplay {'ended' if ended else 'complete'} — {title}*",
        "",
        f"*Score:* {avg}% · {done}/{turns_total} turns · {matched} on-topic repl{'y' if matched == 1 else 'ies'}",
    ]
    if completed:
        lines.append(f"💎 +{GEM_COMPLETE} gems bonus · total {user.gems}")
    else:
        lines.append(f"💎 Gems total: {user.gems or 0}")
    if scen and scen.get("closing"):
        lines.append("")
        lines.append(scen["closing"])
    if avg >= 80:
        lines.append("🌟 Excellent — that sounded natural!")
    elif avg >= 50:
        lines.append("👍 Good job — a little more detail next time and you'll shine.")
    else:
        lines.append("🌱 Nice first steps — say *hint* during a roleplay for sentence starters.")
    lines.append("")
    lines.append("Say *roleplay* for another scenario, or *report* for your lesson speaking report.")

    if completed:
        new_badges = await english_svc.award_badges(session, user)
        for b in new_badges:
            lines.append(f"🏅 *New badge unlocked:* {b['icon']} {b['label']} — {b['description']}")
    return "\n".join(lines)


async def end(session: AsyncSession, user: User, today: date) -> str:
    if current_state(user) is None:
        return "There's no roleplay running right now. Say *roleplay* to start one!"
    return await finish(session, user, today, ended=True)
