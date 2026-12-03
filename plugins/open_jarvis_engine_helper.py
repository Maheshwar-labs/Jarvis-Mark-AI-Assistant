"""
plugins/open_jarvis_engine_helper.py — Dedicated Auto-Launcher Helper Plugin
for JARVIS Integrated Engine Pro (`open_jarvis_engine`).

Why this helper exists:
  JARVIS Mark LIX runs PyQt6 on its main thread. Launching Tkinter inside a
  background thread of a PyQt6 process causes silent crashes or freezes on
  Windows. This helper spawns `jarvis_integrated_engine.py` in its own clean,
  isolated Python subprocess so the Setup Wizard & Command Center open
  instantly and reliably directly from inside JARVIS (zero CMD needed).

Zero PyQt6 imports. Pure Python stdlib.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

_PROC: subprocess.Popen | None = None

PLUGIN = {
    "level": "basic",
    "label": "J-Engine Auto Launcher Helper",
    "summary": (
        "Opens the JARVIS Integrated Engine (API Key Setup & Command Center UI) "
        "directly from inside JARVIS without CMD."
    ),
    "name": "open_jarvis_engine",
    "description": (
        "Helper plugin that automatically locates and launches `jarvis_integrated_engine.py` "
        "in a clean separate window directly from inside JARVIS. Use whenever the user says "
        "'J Engine kholo', 'Integrated Engine kholo', 'API setup kholo', or 'Engine band karo'. "
        "Actions: 'open' (launch UI), 'open_setup' (force API key setup screen), 'status', 'close'."
    ),
    "brief": "Open or close the JARVIS Integrated Engine UI directly from inside JARVIS.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "Action to perform: 'open', 'open_setup', 'status', or 'close'.",
                "enum": ["open", "open_setup", "status", "close"],
            },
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


def _find_engine_script() -> Path | None:
    here = Path(__file__).resolve().parent
    candidates = [
        here / "jarvis_integrated_engine.py",
        Path.cwd() / "plugins" / "jarvis_integrated_engine.py",
        Path.cwd() / "jarvis_integrated_engine.py",
    ]
    for c in candidates:
        if c.exists() and c.is_file():
            return c
    return None


def _is_running() -> bool:
    return _PROC is not None and _PROC.poll() is None


def run(parameters: dict, player: Any = None, session_memory: Any = None) -> str:
    global _PROC
    try:
        p = parameters if isinstance(parameters, dict) else {}
        action = str(p.get("action") or "open").strip().lower()

        if action == "status":
            if _is_running():
                return f"J-Engine UI is currently RUNNING (PID {_PROC.pid})."
            return "J-Engine UI is currently NOT running."

        if action == "close":
            if not _is_running():
                return "J-Engine UI is already closed."
            try:
                _PROC.terminate()
                _PROC.wait(timeout=3)
            except Exception:
                try:
                    _PROC.kill()
                except Exception:
                    pass
            _PROC = None
            msg = "J-Engine UI closed cleanly."
            _log(player, msg)
            return msg

        if action in ("open", "open_setup"):
            if _is_running():
                return f"J-Engine UI is already open (PID {_PROC.pid})."

            script = _find_engine_script()
            if script is None:
                return (
                    "jarvis_integrated_engine.py not found in the plugins folder. "
                    "Please verify all 4 files from Jarvis-Integrated-Engine-Pro.zip are inside plugins/."
                )

            # Use pythonw.exe on Windows if available so no extra black CMD console pops up
            py_exe = sys.executable
            if os.name == "nt":
                pyw = Path(py_exe).with_name("pythonw.exe")
                if pyw.exists():
                    py_exe = str(pyw)

            if action == "open_setup":
                code = (
                    f"import sys; sys.path.insert(0, {str(script.parent)!r}); "
                    "from _jarvis_engine_ui import launch_jarvis_engine_ui; "
                    "launch_jarvis_engine_ui(force_setup=True)"
                )
                cmd = [py_exe, "-c", code]
            else:
                cmd = [py_exe, str(script)]

            kwargs: dict[str, Any] = {"cwd": str(script.parent.parent)}
            if os.name == "nt":
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

            _PROC = subprocess.Popen(cmd, **kwargs)
            msg = (
                f"J-Engine {'API Setup ' if action == 'open_setup' else ''}UI launched "
                f"directly from JARVIS (PID {_PROC.pid})."
            )
            _log(player, msg)
            return msg

        return "Supported actions: open, open_setup, status, close."
    except Exception as exc:
        err = f"J-Engine launcher helper error: {exc}"
        _log(player, err)
        return err
