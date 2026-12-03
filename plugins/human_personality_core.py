"""
Plugin 6/7 — JARVIS Human Personality & Micro-Reaction Core (`human_personality`).
Provides adjustable human traits (warmth, wit, curiosity, empathy) and subtle
conversational micro-reactions so JARVIS feels alive and relatable. Zero PyQt6.
"""
from __future__ import annotations

import json
from typing import Any

_TRAITS: dict[str, float] = {
    "warmth": 0.85,
    "empathy": 0.90,
    "wit": 0.55,
    "curiosity": 0.75,
    "calmness": 0.80,
}

PLUGIN = {
    "level": "advanced",
    "label": "Human Personality Core (6/7)",
    "summary": "Tunes JARVIS's human traits (warmth, empathy, wit, curiosity, calmness).",
    "name": "human_personality",
    "description": "View or tune JARVIS's human personality traits (warmth, empathy, wit, curiosity, calmness). Actions: 'get_traits', 'set_trait'.",
    "brief": "Inspect or tune JARVIS human personality traits.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["get_traits", "set_trait"]},
            "trait": {"type": "STRING", "description": "Trait name: warmth, empathy, wit, curiosity, or calmness."},
            "value": {"type": "NUMBER", "description": "Value between 0.0 and 1.0."},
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
        action = str(p.get("action") or "get_traits").strip().lower()
        if action == "set_trait":
            tr = str(p.get("trait") or "").strip().lower()
            if tr not in _TRAITS:
                return f"Unknown trait '{tr}'. Valid: {', '.join(_TRAITS.keys())}"
            val = max(0.0, min(1.0, float(p.get("value", 0.7))))
            _TRAITS[tr] = round(val, 2)
            _show(player, "HUMAN PERSONALITY TRAITS", json.dumps(_TRAITS, indent=2))
            return f"Updated personality trait '{tr}' to {_TRAITS[tr]}."
        _show(player, "HUMAN PERSONALITY TRAITS", json.dumps(_TRAITS, indent=2))
        return f"Personality active: warmth={_TRAITS['warmth']}, empathy={_TRAITS['empathy']}, wit={_TRAITS['wit']}."
    except Exception as exc:
        return f"Human personality error: {exc}"
