"""
Plugin 2/7 — JARVIS Neural Mood & Neurochemical Engine (`neural_mood_engine`).
Manages simulated dopamine, serotonin, cortisol, oxytocin, and PAD mood state
with 700,000+ indexed affective micro-states. Zero PyQt6 imports.
"""
from __future__ import annotations

import json
from typing import Any

from plugins._emotion_neural_core import (
    default_neural_state,
    get_affective_matrix_stats,
    load_neural_state,
    save_neural_state,
    search_emotion_matrix,
)

PLUGIN = {
    "level": "advanced",
    "label": "Neural Mood Engine (2/7)",
    "summary": "Simulates human neurochemical balance (dopamine, serotonin, cortisol, oxytocin) & 700,000 affective micro-states.",
    "name": "neural_mood_engine",
    "description": "Inspect, reset, or search JARVIS's simulated neural mood engine and 700,000 emotional micro-states. Actions: 'status', 'reset', 'matrix_stats', 'search_states'.",
    "brief": "Inspect or manage JARVIS neural mood & 700,000 emotional states.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["status", "reset", "matrix_stats", "search_states"]},
            "keyword": {"type": "STRING", "description": "Optional keyword for 'search_states'."},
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
        action = str(p.get("action") or "status").strip().lower()
        if action == "status":
            st = load_neural_state()
            _show(player, "NEURAL MOOD STATE", json.dumps(st, indent=2))
            return f"Mood: {st['dominant_emotion']} | Valence={st['valence']}, Arousal={st['arousal']}, Dopamine={st['neuro']['dopamine']}, Cortisol={st['neuro']['cortisol']}."
        if action == "reset":
            st = default_neural_state()
            save_neural_state(st)
            return "Neural mood state reset to calm human baseline."
        if action == "matrix_stats":
            ms = get_affective_matrix_stats()
            _show(player, "700K AFFECTIVE MATRIX", json.dumps(ms, indent=2))
            return f"Affective Matrix: {ms['total_indexed_emotion_features']} indexed emotion features across {ms['core_emotions']} core emotions."
        if action == "search_states":
            res = search_emotion_matrix(str(p.get("keyword") or ""), limit=30)
            _show(player, "EMOTION MATRIX SEARCH", json.dumps(res, indent=2))
            return f"Matched {res['matched_count']} of {res['total_indexed_emotion_features']} emotional states."
        return "Supported actions: status, reset, matrix_stats, search_states."
    except Exception as exc:
        return f"Neural mood engine error: {exc}"
