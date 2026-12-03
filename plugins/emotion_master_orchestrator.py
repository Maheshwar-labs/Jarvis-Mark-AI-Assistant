"""
Plugin 7/7 — JARVIS Master Emotion Orchestrator (`emotion_orchestrator`).
Runs the complete 6-stage human-emotion neural pipeline (Sense -> Neural Step ->
Vibe Mirror -> Empathy Modulation -> Personality -> Memory) in one call.
Zero PyQt6 imports. Pure Python stdlib.
"""
from __future__ import annotations

import json
from typing import Any

from plugins._emotion_neural_core import (
    detect_emotion_from_text,
    get_affective_matrix_stats,
    load_neural_state,
    save_neural_state,
    step_neural_network,
)

PLUGIN = {
    "level": "advanced",
    "label": "Emotion Orchestrator (7/7)",
    "summary": "Full 6-stage human-emotion neural pipeline (700,000 affective states) in one plugin.",
    "name": "emotion_orchestrator",
    "description": "Processes a user message through JARVIS's full human-emotion neural pipeline (sense, neurochemical update, empathy framing, vibe calibration) or shows suite stats. Actions: 'process', 'suite_stats'.",
    "brief": "Run full 7-plugin human-emotion neural pipeline on any message.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["process", "suite_stats"]},
            "text": {"type": "STRING", "description": "User message for 'process'."},
        },
        "required": ["action"],
    },
}

def _log(player: Any, msg: str) -> None:
    if player is None:
        return
    try:
        player.write_log(f"JARVIS: {msg}")
    except Exception:
        pass


def _show(player: Any, title: str, text: str) -> None:
    if player is None:
        return
    try:
        player.show_content(title, text)
    except Exception:
        pass


def run(parameters: dict, player: Any = None, session_memory: Any = None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else {}
        action = str(p.get("action") or "process").strip().lower()
        if action == "suite_stats":
            ms = get_affective_matrix_stats()
            info = {
                "plugins_in_suite": 7,
                "neural_channels": ["valence", "arousal", "dominance", "dopamine", "serotonin", "cortisol", "oxytocin"],
                **ms,
            }
            _show(player, "EMOTION SUITE — 700K STATS", json.dumps(info, indent=2))
            return f"Emotion Suite ready: 7 plugins, 7 neural channels, {ms['total_indexed_emotion_features']} indexed emotional states."

        text = str(p.get("text") or "").strip()
        if not text:
            return "Please provide 'text' to process through the emotion pipeline."

        sig = detect_emotion_from_text(text)
        st = load_neural_state()
        st = step_neural_network(st, sig, note=text)
        save_neural_state(st)

        result = {
            "detected": sig,
            "updated_mood": {
                "dominant_emotion": st["dominant_emotion"],
                "valence": st["valence"],
                "arousal": st["arousal"],
                "dominance": st["dominance"],
                "neuro": st["neuro"],
                "rapport_score": st["rapport_score"],
            },
        }
        _show(player, "EMOTION ORCHESTRATOR — NEURAL OUTPUT", json.dumps(result, indent=2, ensure_ascii=False))
        msg = (
            f"Processed '{sig['primary_emotion']}' (intensity {sig['intensity']}) -> "
            f"Valence={st['valence']}, Dopamine={st['neuro']['dopamine']}, Oxytocin={st['neuro']['oxytocin']}."
        )
        _log(player, msg)
        return msg
    except Exception as exc:
        return f"Emotion orchestrator error: {exc}"
