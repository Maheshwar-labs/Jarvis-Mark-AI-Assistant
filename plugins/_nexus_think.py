"""
plugins/_nexus_think.py — Wing 1 (THINK) engine for JARVIS NEXUS.

WHAT IT IS
    Implements features 1-5 of NEXUS:
      1. council   — Oracle Council (clarifying check, 4 parallel experts, Judge)
      2. futures   — Futures Simulator (cautious / likely / bold timelines)
      3. debate    — Debate Arena (3-round two-sided argument + Judge)
      4. premortem — Premortem Machine (failure causes, warnings, rescue steps)
      5. blindspot — Blindspot Finder (assumptions, gaps, opposing view)

HOW TO USE IT
    Lazy-loaded by plugins/nexus.py via handle(feature, params, player=..., session_memory=...).
    Runs model calls on background threads so run() returns quickly.

WHAT IT DOES NOT DO
    • Never touches Qt widgets or blocks the live voice thread.
    • Never executes PC actions or reads config/api_keys.json.

WHAT TO KNOW BEFORE TRUSTING IT
    Uses plugins._nexus_core for quota governance, retries, JSON validation/repair,
    and capped persistence under memory/nexus_diary.json.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from plugins import _nexus_core as core

core.PROMPTS.update({
    "clarify_check": (
        "You decide whether 2-3 short clarifying questions would materially change the answer "
        "to the user's question/decision.\n"
        "Return ONLY valid JSON: {\"needs_clarification\": bool, \"questions\": [str, ...]}.\n"
        "Keep questions concise (max 3). Set needs_clarification=false if enough context is given."
    ),
    "expert_strategist": (
        "Role: Strategist. Map high-leverage paths, sequencing, and practical advantages.\n"
    ),
    "expert_skeptic": (
        "Role: Skeptic. Focus ONLY on flaws, weak assumptions, edge cases, and failure modes.\n"
    ),
    "expert_risk": (
        "Role: Risk Officer. Identify operational, financial, reputational, or timeline risks and mitigations.\n"
    ),
    "expert_realist": (
        "Role: Realist. Ground the analysis in realistic constraints, effort, and stated user situation.\n"
    ),
    "council_judge": (
        "Role: Council Judge. Read all four expert notes and produce a ranked verdict, "
        "confidence level (low/medium/high), and 'the one fact that would flip this answer'.\n"
        "Return ONLY valid JSON: {\"verdict\": str, \"confidence\": str, \"flip_fact\": str, "
        "\"ranked_options\": [str, ...], \"spoken_summary\": str}."
    ),
    "futures_sim": (
        "Simulate 3 timelines (cautious, likely, bold) for the user's decision or goal.\n"
        "Each timeline must cover 1_month, 1_year, 5_years, mood, and risk.\n"
        "Return ONLY valid JSON: {\"cautious\": {...}, \"likely\": {...}, \"bold\": {...}, "
        "\"spoken_summary\": str}."
    ),
    "debate_side": (
        "Argue the assigned stance clearly and fairly across 3 structured rounds (round_1, round_2, round_3). "
        "Do not demean or target any group.\n"
        "Return ONLY valid JSON: {\"side\": str, \"round_1\": str, \"round_2\": str, \"round_3\": str}."
    ),
    "debate_judge": (
        "Score both sides fairly across 3 rounds. If the topic is political or contested, "
        "give both sides fair weight and state what is empirically disputed rather than picking a winner.\n"
        "Return ONLY valid JSON: {\"disputed_facts\": [str, ...], \"balance_note\": str, "
        "\"spoken_summary\": str}."
    ),
    "premortem": (
        "Assume this plan or project failed one year from now. List ranked causes, "
        "early warning signs, and a concrete rescue plan for each cause.\n"
        "Return ONLY valid JSON: {\"causes\": [{\"cause\": str, \"warning_sign\": str, \"rescue_plan\": str}], "
        "\"spoken_summary\": str}."
    ),
    "blindspot": (
        "Examine the user's plan or belief kindly and specifically. Name hidden assumptions, "
        "missing information, and the strongest opposing view.\n"
        "Return ONLY valid JSON: {\"assumptions\": [str, ...], \"missing_info\": [str, ...], "
        "\"strongest_opposing_view\": str, \"spoken_summary\": str}."
    ),
})


def _record_council_diary(topic: str, verdict: str, confidence: str, flip_fact: str) -> None:
    """Save Council verdict in memory/nexus_diary.json with date for later follow-up."""
    diary = core.load_json("diary", {"entries": []})
    if not isinstance(diary, dict):
        diary = {"entries": []}
    entries = list(diary.get("entries") or [])
    entries.append({
        "id": f"d_{int(datetime.now().timestamp())}_{len(entries) + 1}",
        "date": datetime.now().strftime("%Y-%m-%d"),
        "topic": str(topic or "")[:200],
        "verdict": str(verdict or "")[:600],
        "confidence": str(confidence or "medium")[:40],
        "flip_fact": str(flip_fact or "")[:300],
        "outcome": "",
        "reminded": False,
    })
    diary["entries"] = entries[-60:]
    core.save_json("diary", diary)


def _due_diary_reminder() -> Optional[dict[str, Any]]:
    """Return oldest un-reminded Council decision from 14+ days ago, if any."""
    diary = core.load_json("diary", {"entries": []})
    entries = diary.get("entries") if isinstance(diary, dict) else []
    if not isinstance(entries, list):
        return None
    today = datetime.now().date()
    for item in entries:
        if not isinstance(item, dict) or item.get("reminded") or item.get("outcome"):
            continue
        try:
            d = datetime.strptime(str(item.get("date", "")), "%Y-%m-%d").date()
            if (today - d).days >= 14:
                return item
        except Exception:
            continue
    return None


def _run_council(topic: str, extra_text: str, player, demo: bool) -> None:
    core.STORM.start_task(f"COUNCIL: {topic[:28]}")
    rules = core.build_system_rules(f"{topic} {extra_text}")
    context_block = f"Topic: {topic}\nContext: {extra_text or 'None provided.'}"

    # Step 0: Check clarifying questions only when context is sparse and user hasn't answered yet
    if not demo and not extra_text and len(topic.split()) <= 5:
        q_res = core.call_model(
            f"{core.PROMPTS['clarify_check']}\n{rules}\n\nQuestion: {topic}",
            role="Clarifier",
            tier="FAST",
            expect_json=True,
            required_keys=["needs_clarification", "questions"],
            demo=False,
        )
        if q_res.get("ok") and isinstance(q_res.get("data"), dict):
            q_data = q_res["data"]
            qs = [str(x).strip() for x in (q_data.get("questions") or []) if str(x).strip()][:3]
            if q_data.get("needs_clarification") and qs:
                panel_txt = "Before running the full Oracle Council, please clarify:\n" + "\n".join(
                    f"{i + 1}. {q}" for i, q in enumerate(qs)
                )
                core.ui_content(player, "ORACLE COUNCIL — CLARIFY", panel_txt)
                core.ui_say(
                    player,
                    f"[ORACLE COUNCIL] Ask these brief clarifying questions first in the user's language: {' / '.join(qs)}",
                )
                return

    prof = core.GOVERNOR.profile()
    expert_specs = [
        ("Strategist", core.PROMPTS["expert_strategist"]),
        ("Skeptic", core.PROMPTS["expert_skeptic"]),
        ("RiskOfficer", core.PROMPTS["expert_risk"]),
        ("Realist", core.PROMPTS["expert_realist"]),
    ]

    # Eco mode runs 1 consolidated call; Balanced/Overdrive run parallel experts
    if not demo and core.GOVERNOR.mode == "eco":
        single = core.call_model(
            f"{rules}\nProvide brief sections for Strategist, Skeptic, Risk Officer, and Realist.\n{context_block}",
            role="CouncilEco",
            tier="FAST",
            expect_json=False,
            demo=False,
        )
        expert_notes = single.get("text") or single.get("error") or "No response."
    else:
        tasks = [
            {
                "role": role,
                "tier": prof["tier"],
                "expect_json": False,
                "prompt": f"{role_prompt}{rules}\n\n{context_block}",
            }
            for role, role_prompt in expert_specs
        ]
        ex_results = core.call_parallel(tasks, demo=demo)
        parts = []
        for (role, _), res in zip(expert_specs, ex_results):
            if res.get("ok"):
                txt = str(res.get("text") or (res.get("data") or {}).get("summary") or "").strip()
            else:
                txt = f"[{res.get('error') or 'unavailable'}]"
            parts.append(f"[{role}]\n{txt}")
        expert_notes = "\n\n".join(parts)

    judge_res = core.call_model(
        f"{core.PROMPTS['council_judge']}\n{rules}\n\n{context_block}\n\nEXPERT INPUTS:\n{expert_notes[:3500]}",
        role="CouncilJudge",
        tier="SMART",
        expect_json=True,
        required_keys=["verdict", "confidence", "flip_fact"],
        demo=demo,
    )

    jdata = judge_res.get("data") if isinstance(judge_res.get("data"), dict) else {}
    verdict = str(jdata.get("verdict") or jdata.get("_fallback_text") or judge_res.get("text") or "Analysis complete.").strip()
    confidence = str(jdata.get("confidence") or "medium").strip()
    flip_fact = str(jdata.get("flip_fact") or "New concrete constraints or evidence.").strip()
    spoken = str(jdata.get("spoken_summary") or "").strip()

    if not demo and verdict:
        _record_council_diary(topic, verdict, confidence, flip_fact)

    due = _due_diary_reminder()
    reminder_line = ""
    if due is not None:
        reminder_line = f"\n\nDecision Diary check-in: you decided '{due.get('topic', '')}' on {due.get('date', '')} — how did it go?"

    full_hud = (
        f"TOPIC: {topic}\nCONFIDENCE: {confidence}\n\n"
        f"JUDGE VERDICT:\n{verdict}\n\n"
        f"ONE FACT THAT WOULD FLIP THIS:\n{flip_fact}\n\n"
        f"EXPERT NOTES:\n{expert_notes[:1600]}{reminder_line}"
    )
    core.ui_content(player, "ORACLE COUNCIL VERDICT", full_hud)
    core.ui_say(
        player,
        f"[ORACLE COUNCIL RESULT] {spoken or verdict[:260]} "
        f"(Confidence: {confidence}. Flip factor: {flip_fact[:120]}.) "
        "Deliver concisely in 1-3 sentences in the user's language.",
    )


def _run_structured_feature(feature: str, topic: str, extra_text: str, player, demo: bool) -> None:
    core.STORM.start_task(f"{feature.upper()}: {topic[:28]}")
    rules = core.build_system_rules(f"{topic} {extra_text}")
    body = f"Topic/Plan: {topic}\nDetails: {extra_text or 'None.'}"

    cfg_map = {
        "futures": (core.PROMPTS["futures_sim"], ["cautious", "likely", "bold"], "FUTURES SIMULATOR"),
        "debate": (core.PROMPTS["debate_side"], ["round_1", "round_2", "round_3"], "DEBATE ARENA"),
        "premortem": (core.PROMPTS["premortem"], ["causes"], "PREMORTEM MACHINE"),
        "blindspot": (core.PROMPTS["blindspot"], ["assumptions", "missing_info", "strongest_opposing_view"], "BLINDSPOT FINDER"),
    }
    sys_p, req_keys, title = cfg_map[feature]

    if feature == "debate":
        side_a = core.call_model(
            f"{sys_p}\n{rules}\nStance: Side A (in favor / strong case for the motion).\n{body}",
            role="DebateSideA",
            expect_json=True,
            required_keys=req_keys,
            demo=demo,
        )
        side_b = core.call_model(
            f"{sys_p}\n{rules}\nStance: Side B (counter-perspective / strong case against or alternative).\n{body}",
            role="DebateSideB",
            expect_json=True,
            required_keys=req_keys,
            demo=demo,
        )
        judge = core.call_model(
            f"{core.PROMPTS['debate_judge']}\n{rules}\nTopic: {topic}\n"
            f"Side A: {side_a.get('data') or side_a.get('text')}\n"
            f"Side B: {side_b.get('data') or side_b.get('text')}",
            role="DebateJudge",
            tier="SMART",
            expect_json=True,
            required_keys=["disputed_facts", "balance_note"],
            demo=demo,
        )
        combined = f"SIDE A:\n{side_a.get('data') or side_a.get('text')}\n\nSIDE B:\n{side_b.get('data') or side_b.get('text')}\n\nJUDGE:\n{judge.get('data') or judge.get('text')}"
        core.ui_content(player, title, combined[:3900])
        spoken = (judge.get("data") or {}).get("spoken_summary") or (judge.get("data") or {}).get("balance_note") or "Debate complete."
        core.ui_say(player, f"[DEBATE ARENA] {spoken} Summarize in 1-3 sentences in the user's language.")
        return

    res = core.call_model(
        f"{sys_p}\n{rules}\n\n{body}",
        role=feature.capitalize(),
        expect_json=True,
        required_keys=req_keys,
        demo=demo,
    )
    data = res.get("data")
    if isinstance(data, dict) and data.get("_parsed") is not False:
        formatted = "\n".join(f"{k.upper()}: {v}" for k, v in data.items())
        spoken = str(data.get("spoken_summary") or f"{title} analysis ready for {topic}.")
    else:
        formatted = str(res.get("text") or res.get("error") or "No output.")
        spoken = formatted[:240]

    core.ui_content(player, title, formatted[:3900])
    core.ui_say(player, f"[{title}] {spoken} Answer concisely in 1-3 sentences in the user's language.")


def handle(feature: str, params: dict[str, Any], player=None, session_memory=None) -> str:
    """Non-blocking entry point for Wing 1 (THINK) features 1-5."""
    topic = str((params or {}).get("topic") or (params or {}).get("text") or "").strip()
    extra = str((params or {}).get("text") or "").strip()
    if extra == topic:
        extra = ""
    if not topic:
        return f"Please share a topic or decision for {feature}."

    demo = str((params or {}).get("mode") or "").strip().lower() == "demo"

    if feature == "council":
        core.submit_background("think-council", lambda: _run_council(topic, extra, player, demo))
        return "Convening the Oracle Council now; results will appear on screen shortly."

    if feature in ("futures", "debate", "premortem", "blindspot"):
        core.submit_background(
            f"think-{feature}",
            lambda f=feature: _run_structured_feature(f, topic, extra, player, demo),
        )
        return f"Running {feature} on background threads; I will share the summary right away."

    return f"Unsupported THINK feature '{feature}'."