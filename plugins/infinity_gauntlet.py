"""
Plugin - The Infinity Gauntlet (Master 6-Stone Marvel Ecosystem Orchestrator).

Strictly inside plugins/ (zero edits to main.py or ui.py).
100% Python stdlib — dynamically chains all Marvel Industry plugins in one command.

Snaps:
  • status_snap    : Audits all 6 Stones / Marvel Industry modules for readiness.
  • morning_snap   : S.H.I.E.L.D. Self-Pentest + TVA Nexus Scan + Stark Lab Portal.
  • creator_snap   : Starts Kimoyo Beads Wi-Fi bridge + Cerebro scan + Coding Portal.
  • night_snap     : DUM-E Plugins ZIP Backup + Clean Slate temp clean + Barn Door privacy.
  • emergency_snap : S.H.I.E.L.D. Threat Hunt + Veronica RAM scan (safe confirm=False) + Barn Door.
"""
from __future__ import annotations

import importlib
import time
from typing import Any

STONES: list[tuple[str, str, str]] = [
    ("Mind Stone", "stark_vision", "V.I.S.I.O.N. Screen & Vault"),
    ("Power Stone", "stark_protocols", "Veronica, Barn Door & Clean Slate"),
    ("Reality Stone", "dume_workshop", "DUM-E Organizer & Backups"),
    ("Time Stone", "tva_tempad", "TVA Sacred Timeline & Rollback"),
    ("Space Stone", "kimoyo_beads", "Wakanda Kimoyo Wi-Fi Bridge"),
    ("Soul Stone", "shield_insight", "S.H.I.E.L.D. Ethical Hacker Radar"),
    ("Kamar-Taj", "sling_ring", "Doctor Strange Portals & Timer"),
    ("Cerebro", "cerebro_search", "Professor X PC Telepath"),
    ("E.D.I.T.H.", "edith_recon", "Tactical OSINT & Phishing Scanner"),
    ("B.A.R.F.", "barf_memory", "Clipboard & Thought Time-Machine"),
    ("Pym Tech", "pym_particles", "Ant-Man Storage Shrinker & Radar"),
    ("K.A.R.E.N.", "karen_suit", "Spider-Man Suit Hardware Control"),
    ("Arc Reactor", "arc_reactor_os", "15-in-1 Cyber, Crypto & OS Suite"),
]

VOICE_CUE = (
    "[Voice Delivery: Speak with epic, calm Avengers Command authority — like Tony Stark activating "
    "the Nano Gauntlet ('All six stones aligned.', 'Snap executed.'). "
    "Match the user's language (English, Hindi, or Hinglish) concisely.]"
)

PLUGIN: dict[str, Any] = {
    "level": "basic",
    "label": "Infinity Gauntlet (Master Snap)",
    "summary": "Master orchestrator that chains all Marvel Industry plugins into single-command Snaps (Morning, Creator, Night, Emergency, Status).",
    "setup": [
        "Save as plugins/infinity_gauntlet.py inside plugins/.",
        "Speak naturally: 'Infinity Gauntlet status dikhao', 'Morning Snap chalao', 'Creator Snap chalao', 'Night Snap chalao', or 'Emergency Snap!'.",
    ],
    "name": "infinity_gauntlet",
    "description": (
        "The Infinity Gauntlet (Master Marvel Industry macro engine): chains multiple Marvel plugins "
        "in a single command. Supports snap='status_snap' (checks all Marvel modules), "
        "snap='morning_snap' (security audit + nexus scan + Stark Lab portal), "
        "snap='creator_snap' (Kimoyo Wi-Fi bridge + Cerebro scan + Coding portal), "
        "snap='night_snap' (DUM-E plugins backup + Clean Slate + Barn Door privacy), "
        "and snap='emergency_snap' (S.H.I.E.L.D. threat hunt + Veronica scan + Barn Door)."
    ),
    "brief": "Master 6-Stone Snap Engine chaining all Marvel plugins in one command.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "snap": {
                "type": "STRING",
                "enum": ["status_snap", "morning_snap", "creator_snap", "night_snap", "emergency_snap"],
                "description": "Which Infinity Gauntlet Snap sequence to execute.",
            },
            "lock_screen": {
                "type": "BOOLEAN",
                "description": "Optional: if true during night_snap or emergency_snap, also locks Windows.",
            },
        },
        "required": ["snap"],
    },
}


def _invoke_plugin(mod_name: str, params: dict[str, Any], player: Any = None, session_memory: Any = None) -> str:
    try:
        mod = importlib.import_module(f"plugins.{mod_name}")
        fn = getattr(mod, "run", None)
        if not callable(fn):
            return f"[{mod_name}] missing run()."
        out = str(fn(params, player, session_memory) or "").strip()
        # Strip nested voice cues so the final Gauntlet report stays clean
        lines = [ln for ln in out.splitlines() if not ln.strip().startswith("[Voice Delivery:")]
        return "\n".join(lines).strip()
    except Exception as exc:
        return f"[{mod_name}] skipped ({type(exc).__name__}: {exc})"


def _status_snap() -> str:
    online = 0
    rows: list[str] = []
    for stone, mod_name, role in STONES:
        try:
            mod = importlib.import_module(f"plugins.{mod_name}")
            if callable(getattr(mod, "run", None)):
                online += 1
                rows.append(f"- [ONLINE]  {stone:<13} :: {mod_name:<16} ({role})")
            else:
                rows.append(f"- [BROKEN]  {stone:<13} :: {mod_name:<16}")
        except Exception:
            rows.append(f"- [OFFLINE] {stone:<13} :: {mod_name:<16}")

    return (
        f"[INFINITY GAUNTLET :: {online}/{len(STONES)} MARVEL MODULES ALIGNED]\n"
        + "\n".join(rows)
        + f"\n{VOICE_CUE}"
    )


def _run_chain(title: str, steps: list[tuple[str, str, dict[str, Any]]], player: Any, session_memory: Any) -> str:
    t0 = time.perf_counter()
    results: list[str] = [f"[INFINITY GAUNTLET :: {title}]"]
    for label, mod_name, params in steps:
        res = _invoke_plugin(mod_name, params, player=player, session_memory=session_memory)
        first_lines = "\n".join(res.splitlines()[:4])
        results.append(f"\n>> {label}:\n{first_lines}")

    ms = int((time.perf_counter() - t0) * 1000)
    results.append(f"\n[Snap completed in {ms} ms]")
    results.append(VOICE_CUE)
    return "\n".join(results)


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        snap = str(p.get("snap") or "status_snap").strip().lower()
        lock_screen = bool(p.get("lock_screen", False))

        if snap == "status_snap":
            return _status_snap()

        if snap == "morning_snap":
            return _run_chain(
                "MORNING SNAP (STARK TOWER IGNITION)",
                [
                    ("Soul Stone — S.H.I.E.L.D. Pentest", "shield_insight", {"action": "self_pentest"}),
                    ("Time Stone — TVA Nexus Scan", "tva_tempad", {"action": "detect_nexus"}),
                    ("Kamar-Taj — Stark Lab Portal", "sling_ring", {"action": "open_portal", "portal": "stark_lab"}),
                ],
                player,
                session_memory,
            )

        if snap == "creator_snap":
            return _run_chain(
                "CREATOR SNAP (DEV & WIRELESS SYNC)",
                [
                    ("Space Stone — Wakanda Kimoyo Beads", "kimoyo_beads", {"action": "start"}),
                    ("Cerebro — PC Telepathic Index", "cerebro_search", {"action": "scan_mind"}),
                    ("Kamar-Taj — Coding Portal", "sling_ring", {"action": "open_portal", "portal": "coding"}),
                ],
                player,
                session_memory,
            )

        if snap == "night_snap":
            return _run_chain(
                "NIGHT SNAP (VAULT & LOCKDOWN)",
                [
                    ("Reality Stone — DUM-E Plugins Backup", "dume_workshop", {"action": "backup_plugins"}),
                    ("Power Stone — Clean Slate Temp Cleaner", "stark_protocols", {"protocol": "clean_slate"}),
                    ("Power Stone — Barn Door Privacy", "stark_protocols", {"protocol": "barn_door", "lock_screen": lock_screen}),
                ],
                player,
                session_memory,
            )

        if snap == "emergency_snap":
            return _run_chain(
                "EMERGENCY SNAP (RED ALERT DEFENSE)",
                [
                    ("Soul Stone — S.H.I.E.L.D. Threat Hunt", "shield_insight", {"action": "threat_hunt"}),
                    ("Power Stone — Veronica Scan (Safe)", "stark_protocols", {"protocol": "veronica", "confirm": False}),
                    ("Power Stone — Barn Door Privacy", "stark_protocols", {"protocol": "barn_door", "lock_screen": lock_screen}),
                ],
                player,
                session_memory,
            )

        return f"Infinity Gauntlet: Unknown snap '{snap}'.\n{VOICE_CUE}"
    except Exception as exc:
        return f"Infinity Gauntlet error ({type(exc).__name__}): {exc}"