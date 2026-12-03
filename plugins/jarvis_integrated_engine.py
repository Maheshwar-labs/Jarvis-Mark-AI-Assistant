"""
Plugin + Standalone Launcher — JARVIS Integrated Engine Pro (`jarvis_integrated_engine`).

Can be used in TWO ways:
  1. Drop all 4 `.py` files into `Jarvis-Mark-LIX\plugins\` and control via voice/text.
  2. Run `python jarvis_integrated_engine.py` directly to boot the First-Boot API Key
     Setup Wizard ("Paste your key here -> Initialize System") & Command Center.

Zero PyQt6 imports. Pure Python stdlib. Core i3 / 8 GB RAM optimized.
"""
from __future__ import annotations

import json
import threading
from typing import Any

try:
    from plugins._jarvis_unified_core import get_integrated_engine  # type: ignore
    from plugins._jarvis_engine_ui import launch_jarvis_engine_ui  # type: ignore
except Exception:
    from _jarvis_unified_core import get_integrated_engine  # type: ignore
    from _jarvis_engine_ui import launch_jarvis_engine_ui  # type: ignore

PLUGIN = {
    "level": "advanced",
    "label": "JARVIS Integrated Engine Pro",
    "summary": (
        "All-in-one JARVIS Engine with First-Boot API Key Setup UI (Groq + Gemini + "
        "OpenRouter fallback), Hinglish Emotion Core, and JEE Study Shield."
    ),
    "name": "jarvis_integrated_engine",
    "description": (
        "Launches or controls the Integrated JARVIS Engine with First-Boot API Key Setup "
        "interface ('Paste your key here' -> 'Initialize System'), Groq + Gemini automatic "
        "fallback chain, Hinglish Emotion Engine, and JEE Study Shield. "
        "Actions: 'launch_ui', 'setup_keys', 'chat', 'start_jee_study', 'stop_jee_study', 'status'."
    ),
    "brief": (
        "First-Boot API Key Setup UI + Groq/Gemini Fallback Engine + Emotion + JEE Study Shield."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["launch_ui", "setup_keys", "chat", "start_jee_study", "stop_jee_study", "status"],
            },
            "groq_key": {"type": "STRING", "description": "Groq API key for 'setup_keys'."},
            "gemini_key": {"type": "STRING", "description": "Gemini API key for 'setup_keys'."},
            "openrouter_key": {"type": "STRING", "description": "Optional OpenRouter key for 'setup_keys'."},
            "preferred_provider": {"type": "STRING", "description": "Primary API: 'groq', 'gemini', or 'openrouter'."},
            "message": {"type": "STRING", "description": "User message for 'chat'."},
            "subject": {"type": "STRING", "description": "JEE subject for 'start_jee_study'."},
            "force": {"type": "BOOLEAN", "description": "Bypass anti-quit check for 'stop_jee_study'."},
            "force_setup": {"type": "BOOLEAN", "description": "Force First-Boot Key Setup screen in 'launch_ui'."},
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
        eng = get_integrated_engine()

        if action == "launch_ui":
            force_setup = bool(p.get("force_setup", False))
            threading.Thread(
                target=launch_jarvis_engine_ui,
                kwargs={"engine": eng, "force_setup": force_setup},
                daemon=True,
            ).start()
            msg = "Launched JARVIS Integrated Engine Setup & Command Center UI."
            _log(player, msg)
            return msg

        if action == "setup_keys":
            res = eng.initialize_system(
                groq_key=str(p.get("groq_key") or ""),
                gemini_key=str(p.get("gemini_key") or ""),
                openrouter_key=str(p.get("openrouter_key") or ""),
                preferred_provider=str(p.get("preferred_provider") or "groq"),
            )
            _show(player, "JARVIS ENGINE — INITIALIZED", json.dumps(res, indent=2))
            return f"System initialized! Primary={res['keys']['preferred_provider']}, Groq={res['keys']['groq']}, Gemini={res['keys']['gemini']}."

        if action == "chat":
            msg_txt = str(p.get("message") or "").strip()
            if not msg_txt:
                return "Please provide 'message' for chat."
            res = eng.chat(msg_txt)
            _show(player, f"JARVIS ({res['provider']})", res["reply"])
            return res["reply"]

        if action == "start_jee_study":
            res = eng.start_jee_study(str(p.get("subject") or "Physics"))
            _show(player, "JEE STUDY SHIELD — ON", json.dumps(res, indent=2))
            return f"JEE Study Shield ON ({res['subject']}, 3.5m tab grace)."

        if action == "stop_jee_study":
            res = eng.stop_jee_study(force=bool(p.get("force", False)))
            _show(player, "JEE STUDY SHIELD — STOP", json.dumps(res, indent=2))
            return res.get("message", f"JEE Study Shield STOPPED (Tabs blocked: {res.get('distractions_blocked', 0)}).")

        if action == "status":
            st = eng.get_status()
            _show(player, "JARVIS INTEGRATED ENGINE — STATUS", json.dumps(st, indent=2))
            return (
                f"Initialized={st['initialized']} | Primary={st['keys']['preferred_provider']} | "
                f"Mood={st['emotion']['dominant_emotion']} | JEE Shield={'ON' if st['jee_study_active'] else 'OFF'}."
            )

        return "Supported actions: launch_ui, setup_keys, chat, start_jee_study, stop_jee_study, status."
    except Exception as exc:
        return f"JARVIS Integrated Engine error: {exc}"


if __name__ == "__main__":
    launch_jarvis_engine_ui()
