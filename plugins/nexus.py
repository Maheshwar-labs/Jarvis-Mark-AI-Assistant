"""
plugins/nexus.py — Single entry-point plugin for the JARVIS NEXUS family.

WHAT IT IS
    The ONE tool JARVIS sees for all 18 NEXUS features across 5 wings (Think,
    Create, Perceive, Grow, Show), plus quota mode control, offline visual demo,
    kill switch, and local data export/deletion.

HOW TO USE IT
    Drop plugins/nexus.py alongside plugins/_nexus_*.py and restart JARVIS.
    Speak in any language; the model selects `feature` and fills generic params.

WHAT IT DOES NOT DO
    • Never executes PC control actions (no clicks, app control, or messages).
    • Never blocks the live voice thread; slow reasoning runs in background threads.
    • Never reads or modifies config/api_keys.json.

WHAT TO KNOW BEFORE TRUSTING IT
    Phase 1 enables Hub, Neural Storm, Fuel Gauge, Mode control, Offline Demo,
    Kill Switch, and Data Export/Delete. Think/Create/Perceive/Grow wings are
    lazy-loaded as later phases are added.
"""
from __future__ import annotations

import importlib
from typing import Any

# ── Per-Plugin Settings Schema (read by memory/config_manager.py) ────────────

PLUGIN_SETTINGS = {
    "namespace": "nexus",
    "title": "JARVIS NEXUS — Estimated Quota Guards (Adjustable)",
    "fields": [
        {
            "key": "default_mode",
            "label": "Default mode (eco / balanced / overdrive)",
            "type": "text",
            "placeholder": "balanced",
        },
        {
            "key": "rpm_limit",
            "label": "Estimated requests/min cap (set from your account)",
            "type": "text",
            "placeholder": "10",
        },
        {
            "key": "daily_limit",
            "label": "Estimated requests/day cap (resets local midnight)",
            "type": "text",
            "placeholder": "120",
        },
        {
            "key": "overdrive_max_calls",
            "label": "Hard cap on calls per Overdrive command",
            "type": "text",
            "placeholder": "8",
        },
        {
            "key": "cache_ttl_sec",
            "label": "Cache duration in seconds",
            "type": "text",
            "placeholder": "600",
        },
    ],
}

# ── Plugin Declaration (language-neutral, concise, tier="core") ──────────────

PLUGIN = {
    "name": "nexus",
    "tier": "core",
    "brief": (
        "NEXUS thinking, creation, visual explanation, growth tracker, "
        "and Holo Desk panels with quota protection."
    ),
    "description": (
        "Unified deep-thinking and Holo Desk visualization suite with a quota governor. "
        "Supports status, Holo Desk panels (hub, storm, fuel), offline visual demo (demo), "
        "quota mode control (set_mode: eco/balanced/overdrive), global stop (stop), "
        "local data export/delete (export_data, delete_data), and lazy-loaded wings "
        "(council, futures, debate, premortem, blindspot, pitch, story, galaxy, "
        "object_whisper, screen_coach, whiteboard, mission, skill_tree, diary, show_off)."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "feature": {
                "type": "STRING",
                "enum": [
                    "status", "hub", "storm", "fuel", "demo", "set_mode", "stop",
                    "export_data", "delete_data",
                    "council", "futures", "debate", "premortem", "blindspot",
                    "pitch", "story", "galaxy",
                    "object_whisper", "screen_coach", "whiteboard",
                    "mission", "skill_tree", "diary", "show_off",
                ],
                "description": "Feature or control action to run.",
            },
            "topic": {
                "type": "STRING",
                "description": "Main subject, decision, goal, or skill.",
            },
            "text": {
                "type": "STRING",
                "description": "Extra context, user answer, choice, or progress update.",
            },
            "mode": {
                "type": "STRING",
                "description": "Quota mode (eco, balanced, overdrive) or sub-mode.",
            },
            "option": {
                "type": "STRING",
                "description": "Optional flag (e.g. 'confirm' for Overdrive, or sub-action).",
            },
        },
        "required": ["feature"],
    },
}

_WING_ROUTES: dict[str, tuple[str, int]] = {
    # feature -> (helper_module_name, estimated_overdrive_calls)
    "council": ("plugins._nexus_think", 5),
    "futures": ("plugins._nexus_think", 3),
    "debate": ("plugins._nexus_think", 7),
    "premortem": ("plugins._nexus_think", 2),
    "blindspot": ("plugins._nexus_think", 2),
    "pitch": ("plugins._nexus_create", 4),
    "story": ("plugins._nexus_create", 1),
    "galaxy": ("plugins._nexus_create", 1),
    "object_whisper": ("plugins._nexus_perceive", 1),
    "screen_coach": ("plugins._nexus_perceive", 1),
    "whiteboard": ("plugins._nexus_perceive", 1),
    "mission": ("plugins._nexus_grow", 1),
    "skill_tree": ("plugins._nexus_grow", 1),
    "diary": ("plugins._nexus_grow", 1),
    "show_off": ("plugins._nexus_show", 0),
}

# Register Holo Desk panels best-effort without breaking headless imports
try:
    from plugins import _nexus_show as _show_init
    _show_init.register_panels()
except Exception:
    pass


def _format_status(fuel: dict[str, Any], storm: dict[str, Any]) -> str:
    return (
        f"Mode: {fuel['mode'].upper()} ({fuel['depth']} thinking)\n"
        f"Estimated Daily Quota: {fuel['used_today']} / {fuel['daily_limit']} "
        f"({fuel['pct_remaining']:.0f}% remaining — local estimate)\n"
        f"Estimated RPM Window: {fuel['rpm_used']} / {fuel['rpm_limit']}\n"
        f"Active Neural Calls: {storm['in_flight']}  |  Task: {storm['task'] or 'Idle'}\n"
        "Note: Adjust limits in NEXUS plugin settings to match your own Google AI account."
    )


def _dispatch_wing(feature: str, params: dict[str, Any], player, session_memory) -> str:
    from plugins import _nexus_core as core

    mod_name, est_calls = _WING_ROUTES[feature]
    # Overdrive cost notice before executing multi-call commands
    if core.GOVERNOR.mode == "overdrive" and est_calls > 1:
        if str(params.get("option") or "").strip().lower() != "confirm":
            cap = core.GOVERNOR.profile()["max_calls"]
            use_n = min(est_calls, cap)
            return (
                f"Overdrive mode will use roughly {use_n} Gemini calls for {feature}. "
                "Confirm to proceed, or switch to eco or balanced mode."
            )

    try:
        mod = importlib.import_module(mod_name)
    except ModuleNotFoundError:
        return (
            f"The '{feature}' module ({mod_name}) is not installed yet in Phase 1; "
            "it arrives in the next build phase."
        )
    except Exception as exc:
        return f"Could not load module for '{feature}': {type(exc).__name__}."

    handler = getattr(mod, "handle", None)
    if not callable(handler):
        return f"The '{feature}' feature is not active yet in this phase."

    core.GOVERNOR.reset_cancel()
    return str(handler(feature, params, player=player, session_memory=session_memory) or "Started.")


def run(parameters: dict, player=None, session_memory=None) -> str:
    """Fast non-blocking dispatcher. Never raises."""
    try:
        from plugins import _nexus_core as core
        from plugins import _nexus_show as show

        params = dict(parameters or {})
        feature = str(params.get("feature") or "status").strip().lower()
        topic = str(params.get("topic") or "").strip()
        mode = str(params.get("mode") or "").strip().lower()

        if feature == "status":
            fuel = core.GOVERNOR.estimate_fuel()
            storm = core.STORM.snapshot()
            core.ui_content(player, "NEXUS STATUS (ESTIMATED)", _format_status(fuel, storm))
            return (
                f"NEXUS is ready in {fuel['mode']} mode with an estimated "
                f"{fuel['pct_remaining']:.0f}% daily fuel remaining."
            )

        if feature == "set_mode":
            ok, msg = core.GOVERNOR.set_mode(mode or str(params.get("option") or ""))
            if ok:
                fuel = core.GOVERNOR.estimate_fuel()
                core.ui_content(player, "NEXUS MODE", _format_status(fuel, core.STORM.snapshot()))
            return msg

        if feature == "stop":
            core.GOVERNOR.cancel_all()
            core.ui_log(player, "NEXUS kill switch triggered — pending work cancelled.")
            return "Stopped all active and pending NEXUS tasks."

        if feature in ("hub", "storm", "fuel"):
            kind = f"nexus_{feature}"
            return show.open_panel(kind, player=player)

        if feature == "demo":
            show.open_panel("nexus_storm", player=player)
            return show.trigger_offline_demo(player=player, topic=topic or "Visual Stage Check")

        if feature == "export_data":
            ok, path_or_err = core.export_all_data()
            if ok:
                core.ui_content(player, "NEXUS DATA EXPORT", f"Exported local NEXUS data to:\n{path_or_err}")
                return "Exported all local NEXUS data into the memory folder."
            return path_or_err

        if feature == "delete_data":
            def _do_delete():
                n = core.delete_all_data()
                core.ui_log(player, f"Deleted {n} local NEXUS data file(s).")
                core.ui_say(
                    player,
                    f"[NEXUS PRIVACY] Deleted {n} local NEXUS data files as confirmed. Inform the user briefly.",
                )

            ok, msg = core.request_confirmation(
                "Delete all NEXUS local data",
                "Removes memory/nexus_*.json (diary, stories, skill trees, cache).",
                _do_delete,
            )
            return msg

        if feature in _WING_ROUTES:
            return _dispatch_wing(feature, params, player, session_memory)

        return f"Unknown NEXUS feature '{feature}'. Try status, hub, storm, fuel, demo, set_mode, or stop."
    except Exception as exc:
        return f"NEXUS hit an error: {type(exc).__name__}: {exc}"