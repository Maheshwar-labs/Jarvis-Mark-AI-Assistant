"""
Plugin 1/7 — JARVIS Emotion & Sentiment Sensor (`emotion_sense`).
Detects 28 human emotions across English & Hinglish, calculates intensity &
PAD vector, and updates JARVIS's neural affective state. Zero PyQt6 imports.
"""
from __future__ import annotations

import json
from typing import Any

from plugins._emotion_neural_core import (
    detect_emotion_from_text,
    load_neural_state,
    save_neural_state,
    step_neural_network,
)

PLUGIN = {
    "level": "advanced",
    "label": "Emotion Sensor (1/7)",
    "summary": "Detects 28 human emotions in English & Hinglish and feeds the neural mood core.",
    "name": "emotion_sense",
    "description": "Analyzes user text for human emotions (joy, frustration, sadness, excitement, anxiety, etc.) and updates the neural state.",
    "brief": "Detect human emotions & intensity from user speech/text.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "text": {"type": "STRING", "description": "User message to analyze for emotional cues."},
            "update_state": {"type": "BOOLEAN", "description": "Whether to update persistent neural mood state (default true)."},
        },
        "required": ["text"],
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
        text = str(p.get("text") or "").strip()
        if not text:
            return "Please provide text to analyze."
        sig = detect_emotion_from_text(text)
        if p.get("update_state", True):
            st = load_neural_state()
            st = step_neural_network(st, sig, note=text)
            save_neural_state(st)
        _show(player, "EMOTION SENSOR", json.dumps(sig, indent=2))
        msg = f"Detected emotion: {sig['primary_emotion']} (confidence {sig['confidence']}, intensity {sig['intensity']})."
        _log(player, msg)
        return msg
    except Exception as exc:
        return f"Emotion sensor error: {exc}"
