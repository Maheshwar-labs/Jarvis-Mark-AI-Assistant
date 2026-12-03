"""
Plugin - Kamar-Taj Sling Ring (Doctor Strange Workspace Portals & Eye of Agamotto Time Stone).

Strictly inside plugins/ (zero edits to main.py or ui.py).
100% Python stdlib (zero extra pip packages).

Capabilities:
  • open_portal   : Instantly opens a saved workspace portal (apps, folders, URLs).
  • create_portal : Forges a new custom workspace portal in memory/sling_portals.json.
  • list_portals  : Lists all available Multiverse portals.
  • time_stone    : Starts an Eye of Agamotto focus timer in the background.
  • time_status   : Checks remaining time on the active Time Stone loop.
  • cancel_time   : Cancels the active Time Stone timer.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
from typing import Any
import webbrowser

try:
    import winsound
except ImportError:
    winsound = None  # type: ignore

try:
    from core.paths import data_dir as _data_dir
except ImportError:
    _data_dir = lambda: Path(__file__).resolve().parent.parent

ROOT_DIR = _data_dir()
PORTAL_FILE = ROOT_DIR / "memory" / "sling_portals.json"

DEFAULT_PORTALS: dict[str, dict[str, Any]] = {
    "stark_lab": {
        "label": "Stark Lab (Jarvis Dev)",
        "apps": ["code"],
        "folders": [str(ROOT_DIR / "plugins")],
        "urls": ["https://aistudio.google.com"],
        "holodex": True,
    },
    "coding": {
        "label": "Coding Multiverse",
        "apps": ["code"],
        "folders": [str(ROOT_DIR)],
        "urls": ["https://github.com"],
        "holodex": False,
    },
    "music_studio": {
        "label": "Music & Creative Lab",
        "apps": [],
        "folders": [str(Path.home() / "Downloads")],
        "urls": ["https://www.youtube.com"],
        "holodex": False,
    },
    "battle_mode": {
        "label": "Avengers Command Center",
        "apps": [],
        "folders": [],
        "urls": [],
        "holodex": True,
    },
}

VOICE_CUE = (
    "[Voice Delivery: Speak as Doctor Strange, Sorcerer Supreme — calm, mystical, authoritative, "
    "slightly dry wit ('Portal opened.', 'The Eye of Agamotto is set.'). "
    "Match the user's language (English, Hindi, or Hinglish) concisely.]"
)

PLUGIN: dict[str, Any] = {
    "level": "basic",
    "label": "Sling Ring (Portals & Time Stone)",
    "summary": "Doctor Strange workspace portals (launch apps/folders/URLs in 1 command) and Eye of Agamotto focus timer.",
    "setup": [
        "Save as plugins/sling_ring.py inside plugins/.",
        "Speak naturally: 'Sling Ring, Stark Lab portal kholo', 'Time Stone 25 minute ke liye set karo', or 'Saare portals dikhao'.",
    ],
    "name": "sling_ring",
    "description": (
        "Kamar-Taj Sling Ring (Doctor Strange workspace teleporter & Time Stone): "
        "opens a multi-app/folder/URL workspace portal (action='open_portal'), "
        "creates a custom portal (action='create_portal'), lists all portals (action='list_portals'), "
        "or controls the Eye of Agamotto focus timer (action='time_stone', 'time_status', 'cancel_time')."
    ),
    "brief": "Workspace portals (apps/folders/URLs) and Eye of Agamotto focus timer.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["open_portal", "create_portal", "list_portals", "time_stone", "time_status", "cancel_time"],
                "description": "Sling Ring operation to execute.",
            },
            "portal": {
                "type": "STRING",
                "description": "Portal name (e.g. 'stark_lab', 'coding', 'music_studio', 'battle_mode', or custom name).",
            },
            "urls": {
                "type": "ARRAY",
                "items": {"type": "STRING"},
                "description": "Optional URLs when creating a custom portal.",
            },
            "folders": {
                "type": "ARRAY",
                "items": {"type": "STRING"},
                "description": "Optional folder paths when creating a custom portal.",
            },
            "minutes": {
                "type": "INTEGER",
                "description": "Duration in minutes for Eye of Agamotto time_stone timer (default: 25).",
            },
            "label": {
                "type": "STRING",
                "description": "Optional focus session label for time_stone.",
            },
        },
        "required": ["action"],
    },
}

_TIME_LOCK = threading.Lock()
_TIME_CANCEL: threading.Event | None = None
_TIME_END_MONO: float = 0.0
_TIME_LABEL: str = ""


def _load_portals() -> dict[str, dict[str, Any]]:
    data = dict(DEFAULT_PORTALS)
    if PORTAL_FILE.is_file():
        try:
            raw = json.loads(PORTAL_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                data.update(raw)
        except Exception:
            pass
    return data


def _save_portals(portals: dict[str, dict[str, Any]]) -> None:
    PORTAL_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = PORTAL_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(portals, indent=2), encoding="utf-8")
    os.replace(tmp, PORTAL_FILE)


def _open_portal(name: str, player: Any = None, session_memory: Any = None) -> str:
    portals = _load_portals()
    key = (name or "stark_lab").strip().lower().replace(" ", "_")
    if key not in portals:
        avail = ", ".join(sorted(portals.keys()))
        return f"Sling Ring: Portal '{name}' exist nahi karta. Available portals: {avail}\n{VOICE_CUE}"

    cfg = portals[key]
    opened: list[str] = []

    for app in cfg.get("apps", []):
        bin_path = shutil.which(str(app))
        if bin_path:
            try:
                args = [bin_path, str(ROOT_DIR)] if str(app).lower() == "code" else [bin_path]
                subprocess.Popen(
                    args,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                opened.append(f"App:{app}")
            except Exception:
                pass

    for folder in cfg.get("folders", []):
        p = Path(str(folder)).expanduser()
        if p.is_dir():
            try:
                os.startfile(str(p))  # type: ignore[attr-defined]
                opened.append(f"Folder:{p.name}")
            except Exception:
                pass

    for url in cfg.get("urls", []):
        try:
            webbrowser.open(str(url))
            opened.append(f"URL:{url}")
        except Exception:
            pass

    if cfg.get("holodex"):
        try:
            from plugins import holodex_hub as hh
            hh.run({"action": "open_roster"}, player, session_memory)
            opened.append("Holodex HUD")
        except Exception:
            pass

    return (
        f"[SLING RING PORTAL OPENED :: {cfg.get('label', key)}]\n"
        f"Teleported: {', '.join(opened) or 'Portal ready'}.\n{VOICE_CUE}"
    )


def _create_portal(name: str, urls: list[str] | None, folders: list[str] | None) -> str:
    key = (name or "").strip().lower().replace(" ", "_")
    if not key:
        return f"Sling Ring: Naye portal ka naam batao.\n{VOICE_CUE}"
    portals = _load_portals()
    portals[key] = {
        "label": name.strip().title(),
        "apps": [],
        "folders": [str(f) for f in (folders or []) if str(f).strip()],
        "urls": [str(u) for u in (urls or []) if str(u).strip()],
        "holodex": False,
    }
    _save_portals(portals)
    return f"[SLING RING PORTAL FORGED :: {key}]\nSaved custom portal '{key}' to Kamar-Taj registry.\n{VOICE_CUE}"


def _list_portals() -> str:
    portals = _load_portals()
    lines = [
        f"- {k} ({v.get('label', k)}): {len(v.get('apps', []))} apps, {len(v.get('folders', []))} folders, {len(v.get('urls', []))} URLs"
        for k, v in sorted(portals.items())
    ]
    return "[KAMAR-TAJ MULTIVERSE PORTALS]\n" + "\n".join(lines) + f"\n{VOICE_CUE}"


def _start_time_stone(minutes: int, label: str, player: Any = None) -> str:
    global _TIME_CANCEL, _TIME_END_MONO, _TIME_LABEL
    mins = max(1, min(180, int(minutes or 25)))
    secs = mins * 60
    lbl = (label or "Deep Focus Loop").strip()

    with _TIME_LOCK:
        if _TIME_CANCEL is not None:
            _TIME_CANCEL.set()
        cancel = threading.Event()
        _TIME_CANCEL = cancel
        _TIME_END_MONO = time.monotonic() + secs
        _TIME_LABEL = lbl

        def _watcher() -> None:
            if cancel.wait(secs):
                return
            if winsound is not None:
                try:
                    for freq in (660, 880, 1100):
                        winsound.Beep(freq, 180)
                except Exception:
                    pass
            if player is not None:
                for attr in ("write_log", "log", "show_status"):
                    fn = getattr(player, attr, None)
                    if callable(fn):
                        try:
                            fn(f"[EYE OF AGAMOTTO] Time loop complete: {lbl} ({mins}m)!")
                        except Exception:
                            pass
                        break

        threading.Thread(target=_watcher, name="eye-of-agamotto-timer", daemon=True).start()

    return (
        f"[EYE OF AGAMOTTO ENGAGED]\n"
        f"Time Stone locked for {mins} minute(s) — '{lbl}'. Main loop complete hote hi alert de dunga.\n{VOICE_CUE}"
    )


def _time_status() -> str:
    with _TIME_LOCK:
        if _TIME_CANCEL is None or _TIME_CANCEL.is_set() or time.monotonic() >= _TIME_END_MONO:
            return f"Eye of Agamotto: Koi active time loop nahi chal raha.\n{VOICE_CUE}"
        rem = int(_TIME_END_MONO - time.monotonic())
        m, s = divmod(rem, 60)
        return f"[EYE OF AGAMOTTO STATUS]\nActive Loop: '{_TIME_LABEL}' — {m}m {s:02d}s remaining.\n{VOICE_CUE}"


def _cancel_time() -> str:
    global _TIME_CANCEL, _TIME_END_MONO
    with _TIME_LOCK:
        if _TIME_CANCEL is not None:
            _TIME_CANCEL.set()
            _TIME_CANCEL = None
            _TIME_END_MONO = 0.0
            return f"[EYE OF AGAMOTTO CLOSED]\nTime loop safely cancelled.\n{VOICE_CUE}"
    return f"Eye of Agamotto: Koi timer active nahi tha.\n{VOICE_CUE}"


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "list_portals").strip().lower()
        portal = str(p.get("portal") or "stark_lab").strip()
        urls = p.get("urls") if isinstance(p.get("urls"), list) else None
        folders = p.get("folders") if isinstance(p.get("folders"), list) else None
        label = str(p.get("label") or "").strip()
        try:
            minutes = int(p.get("minutes") or 25)
        except Exception:
            minutes = 25

        if action == "open_portal":
            return _open_portal(portal, player=player, session_memory=session_memory)
        if action == "create_portal":
            return _create_portal(portal, urls=urls, folders=folders)
        if action == "list_portals":
            return _list_portals()
        if action == "time_stone":
            return _start_time_stone(minutes=minutes, label=label, player=player)
        if action == "time_status":
            return _time_status()
        if action == "cancel_time":
            return _cancel_time()

        return f"Sling Ring: Unknown action '{action}'.\n{VOICE_CUE}"
    except Exception as exc:
        return f"Sling Ring error ({type(exc).__name__}): {exc}"