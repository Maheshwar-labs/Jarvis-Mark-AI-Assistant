"""
Plugin 4/7 — JARVIS Emotional Memory & Bond Vault (`emotional_memory`).
Tracks recent emotional moments, highs/lows, and rapport score across sessions
so JARVIS remembers how the user has been feeling. Zero PyQt6 imports.
"""
from __future__ import annotations

import json
from typing import Any

from plugins._emotion_neural_core import load_neural_state

PLUGIN = {
    "level": "advanced",
    "label": "Emotional Memory Vault (4/7)",
    "summary": "Recalls recent emotional history, recurring moods, and rapport level across sessions.",
    "name": "emotional_memory",
    "description": "Summarizes recent emotional history and rapport from JARVIS's local emotional memory vault. Actions: 'summary', 'recent'.",
    "brief": "Recall user's recent emotional context & rapport.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["summary", "recent"]},
            "limit": {"type": "INTEGER", "description": "Number of recent entries (default 10)."},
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
        action = str(p.get("action") or "summary").strip().lower()
        limit = max(1, min(int(p.get("limit") or 10), 40))
        st = load_neural_state()
        hist = st.get("history", [])
        if action == "recent":
            data = {"rapport_score": st.get("rapport_score", 0.65), "recent_events": hist[-limit:]}
            _show(player, "EMOTIONAL MEMORY — RECENT", json.dumps(data, indent=2, ensure_ascii=False))
            return f"Loaded {len(data['recent_events'])} recent emotional memories (rapport {data['rapport_score']})."
        counts: dict[str, int] = {}
        for h in hist:
            e = str(h.get("emotion") or "neutral")
            counts[e] = counts.get(e, 0) + 1
        top_emo = max(counts, key=counts.get) if counts else st.get("dominant_emotion", "calm")
        summary = {
            "dominant_recent_emotion": top_emo,
            "total_logged_moments": len(hist),
            "rapport_score": st.get("rapport_score", 0.65),
            "emotion_breakdown": counts,
        }
        _show(player, "EMOTIONAL MEMORY — SUMMARY", json.dumps(summary, indent=2, ensure_ascii=False))
        return f"Emotional memory: {len(hist)} moments logged, most frequent '{top_emo}', rapport {summary['rapport_score']}."
    except Exception as exc:
        return f"Emotional memory error: {exc}"
