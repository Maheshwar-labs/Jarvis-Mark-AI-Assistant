"""
Plugin 5/7 — JARVIS Social Vibe & Energy Mirror (`social_vibe_mirror`).
Calibrates JARVIS's conversational energy, response length, and pacing to match
or gently balance the user's emotional energy. Zero PyQt6 imports.
"""
from __future__ import annotations

import json
from typing import Any

from plugins._emotion_neural_core import load_neural_state

PLUGIN = {
    "level": "advanced",
    "label": "Social Vibe Mirror (5/7)",
    "summary": "Balances JARVIS's energy, pacing, and warmth to match or ground the user's vibe.",
    "name": "social_vibe_mirror",
    "description": "Computes ideal conversational energy, pacing, and grounding strategy from JARVIS's current neural mood state.",
    "brief": "Calibrate JARVIS energy & pacing to user's vibe.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "context": {"type": "STRING", "description": "Optional context (e.g. 'study', 'late_night', 'coding', 'chill')."},
        },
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
        ctx = str(p.get("context") or "general").strip().lower()
        st = load_neural_state()
        val = float(st.get("valence", 0.2))
        aro = float(st.get("arousal", 0.1))

        if val < -0.25 and aro > 0.35:
            mode = "grounding_calm"
            pacing = "slow_and_steady"
            advice = "Keep replies short, reassuring, and action-focused to lower stress."
        elif val < -0.25:
            mode = "gentle_companion"
            pacing = "warm_unhurried"
            advice = "Listen warmly, validate feelings, avoid lecturing."
        elif val > 0.45 and aro > 0.40:
            mode = "hype_peer"
            pacing = "energetic_crisp"
            advice = "Match enthusiasm and celebrate momentum."
        else:
            mode = "balanced_friend"
            pacing = "natural_conversational"
            advice = "Stay warm, direct, and naturally engaging."

        out = {"context": ctx, "vibe_mode": mode, "pacing": pacing, "guidance": advice, "valence": val, "arousal": aro}
        _show(player, "SOCIAL VIBE MIRROR", json.dumps(out, indent=2))
        return f"Vibe mode: {mode} ({pacing}) — {advice}"
    except Exception as exc:
        return f"Social vibe mirror error: {exc}"
