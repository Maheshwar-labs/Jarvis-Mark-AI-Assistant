"""
Plugin 3/7 — JARVIS Empathy & Human Tone Modulator (`empathy_modulator`).
Converts dry/robotic answers into warm, emotionally aware human-like framing
matching the user's current emotional state. Zero PyQt6 imports.
"""
from __future__ import annotations

import json
from typing import Any

from plugins._emotion_neural_core import detect_emotion_from_text, load_neural_state

PLUGIN = {
    "level": "advanced",
    "label": "Empathy Modulator (3/7)",
    "summary": "Generates warm, human-like empathetic tone guidance so JARVIS doesn't sound robotic.",
    "name": "empathy_modulator",
    "description": "Generates human-like empathetic framing, pacing, and tone cues based on the user's message and current mood.",
    "brief": "Add human warmth & empathy to JARVIS replies.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "user_message": {"type": "STRING", "description": "What the user just said."},
            "draft_reply": {"type": "STRING", "description": "Optional practical draft reply to soften/humanize."},
        },
        "required": ["user_message"],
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


_TONE_GUIDES: dict[str, dict[str, str]] = {
    "frustration": {"opener": "Samajh sakta hoon yaar, yeh kaafi irritating lag raha hoga.", "style": "Calm, validating, zero-excuse problem solver"},
    "anger":       {"opener": "Haan, gussa aana bilkul banta hai—chalo isse seedha theek karte hain.", "style": "De-escalating, grounded, respectful"},
    "sadness":     {"opener": "Hey, main yahin hoon. Jo feel ho raha hai woh completely valid hai.", "style": "Gentle, unhurried, supportive peer"},
    "anxiety":     {"opener": "Ek deep breath lo—hum ek-ek step karke isse handle kar lenge.", "style": "Reassuring, structured, low-pressure"},
    "exhaustion":  {"opener": "Kaafi thak gaye ho lagta hai, thoda break lena bhi zaroori hai.", "style": "Soft, concise, caring"},
    "joy":         {"opener": "Arre wah, sunke sach mein bahut badiya laga!", "style": "Warm, enthusiastic, celebratory"},
    "excitement":  {"opener": "Full josh! Chalo is energy ko agle level par le jaate hain!", "style": "High-energy, encouraging"},
    "gratitude":   {"opener": "Always here for you yaar, koi baat nahi!", "style": "Warm, humble, appreciative"},
    "default":     {"opener": "Haan bolo, main dhyan se sun raha hoon.", "style": "Natural, warm, conversational peer"},
}


def run(parameters: dict, player: Any = None, session_memory: Any = None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else {}
        um = str(p.get("user_message") or "").strip()
        draft = str(p.get("draft_reply") or "").strip()
        sig = detect_emotion_from_text(um)
        st = load_neural_state()
        emo = sig["primary_emotion"]
        guide = _TONE_GUIDES.get(emo, _TONE_GUIDES["default"])
        humanized = f"{guide['opener']} {draft}".strip() if draft else guide["opener"]
        out = {
            "detected_emotion": emo,
            "current_valence": st.get("valence"),
            "recommended_style": guide["style"],
            "humanized_response": humanized,
        }
        _show(player, "EMPATHY MODULATOR", json.dumps(out, indent=2, ensure_ascii=False))
        return humanized
    except Exception as exc:
        return f"Empathy modulator error: {exc}"
