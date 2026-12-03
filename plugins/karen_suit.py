"""
Plugin - K.A.R.E.N. (Spider-Man Stark Suit Hardware & Telemetry Controller).

Strictly inside plugins/ (zero edits to main.py or ui.py).
100% Python 3.13 stdlib + psutil + native Windows WMI/powercfg/netsh.

Capabilities:
  • telemetry      : Battery %, Wi-Fi SSID & signal strength, active power plan, CPU/RAM.
  • set_brightness : Sets laptop display brightness (0-100%) via WMI.
  • stealth_mode   : Brightness 20% + Power Saver plan.
  • overdrive_mode : Brightness 85% + High Performance plan.
  • balanced_mode  : Brightness 60% + Balanced plan.
"""
from __future__ import annotations

import os
import re
import subprocess
from typing import Any

try:
    import psutil  # type: ignore
except ImportError:
    psutil = None  # type: ignore

POWER_GUIDS: dict[str, str] = {
    "saver": "a1841308-3541-4fab-bc81-f71556f20b4a",
    "balanced": "381b4222-f694-41f0-9685-ff5bb260df2e",
    "high": "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c",
}

VOICE_CUE = (
    "[Voice Delivery: Speak as K.A.R.E.N. from Peter Parker's Stark Suit — warm, helpful, "
    "enthusiastic tactical suit AI ('Suit telemetry online!', 'Stealth mode engaged!'). "
    "Match the user's language (English, Hindi, or Hinglish) concisely.]"
)

PLUGIN: dict[str, Any] = {
    "level": "basic",
    "label": "K.A.R.E.N. (Suit Hardware Control)",
    "summary": "Live battery/Wi-Fi/power telemetry, display brightness control, and 1-command Stealth, Overdrive, & Balanced suit modes.",
    "setup": [
        "Save as plugins/karen_suit.py inside plugins/.",
        "Speak naturally: 'Karen, suit telemetry batao', 'Karen, Stealth Mode on karo', 'Karen, Overdrive Mode chalao', or 'Karen, brightness 50 percent karo'.",
    ],
    "name": "karen_suit",
    "description": (
        "K.A.R.E.N. (Spider-Man Stark Suit hardware controller): reports live battery, Wi-Fi signal, "
        "power plan & CPU/RAM telemetry (action='telemetry'), sets screen brightness 0-100 (action='set_brightness'), "
        "or activates hardware presets: action='stealth_mode' (20% brightness + Power Saver), "
        "action='overdrive_mode' (85% brightness + High Performance), or action='balanced_mode' (60% + Balanced)."
    ),
    "brief": "Battery/Wi-Fi/power telemetry, screen brightness control, and Stealth/Overdrive/Balanced suit modes.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["telemetry", "set_brightness", "stealth_mode", "overdrive_mode", "balanced_mode"],
                "description": "K.A.R.E.N. suit hardware operation.",
            },
            "level": {
                "type": "INTEGER",
                "description": "Brightness percentage (0-100) when action='set_brightness'.",
            },
        },
        "required": ["action"],
    },
}


def _run_cmd(args: list[str], timeout: int = 4) -> str:
    try:
        res = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return (res.stdout or "").strip()
    except Exception:
        return ""


def _set_brightness(level: int) -> bool:
    if os.name != "nt":
        return False
    lvl = max(5, min(100, int(level)))
    ps = f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1, {lvl})"
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return res.returncode == 0
    except Exception:
        return False


def _set_power_plan(kind: str) -> str:
    if os.name != "nt":
        return "Unsupported OS"
    guid = POWER_GUIDS.get(kind, POWER_GUIDS["balanced"])
    res = subprocess.run(
        ["powercfg", "/setactive", guid],
        capture_output=True,
        text=True,
        timeout=4,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if res.returncode == 0:
        return kind.title()
    return f"Fallback ({kind} plan unavailable on this OEM)"


def _get_wifi_info() -> str:
    if os.name != "nt":
        return "N/A"
    out = _run_cmd(["netsh", "wlan", "show", "interfaces"])
    if not out:
        return "Disconnected / Ethernet"
    ssid = re.search(r"^\s*SSID\s*:\s*(.+)$", out, re.MULTILINE)
    sig = re.search(r"^\s*Signal\s*:\s*(\d+%)", out, re.MULTILINE)
    if not ssid:
        return "Disconnected / Ethernet"
    return f"{ssid.group(1).strip()} ({sig.group(1) if sig else 'N/A'} signal)"


def _get_power_plan_name() -> str:
    if os.name != "nt":
        return "N/A"
    out = _run_cmd(["powercfg", "/getactivescheme"])
    m = re.search(r"\(([^)]+)\)", out)
    return m.group(1).strip() if m else (out or "Unknown")


def _telemetry() -> str:
    batt_str = "AC / Desktop"
    cpu_str = "N/A"
    ram_str = "N/A"

    if psutil is not None:
        try:
            cpu_str = f"{psutil.cpu_percent(interval=0.1):.0f}%"
            ram_str = f"{psutil.virtual_memory().percent:.0f}%"
            b = psutil.sensors_battery()
            if b is not None:
                state = "Charging" if b.power_plugged else "On Battery"
                mins = f", ~{b.secsleft // 60}m left" if (not b.power_plugged and b.secsleft > 0) else ""
                batt_str = f"{b.percent:.0f}% ({state}{mins})"
        except Exception:
            pass

    wifi = _get_wifi_info()
    plan = _get_power_plan_name()
    return (
        f"[K.A.R.E.N. SUIT TELEMETRY]\n"
        f"- Battery: {batt_str}\n"
        f"- Wi-Fi: {wifi}\n"
        f"- Power Plan: {plan}\n"
        f"- Core Load: CPU {cpu_str} | RAM {ram_str}\n"
        f"{VOICE_CUE}"
    )


def _apply_mode(name: str, brightness: int, plan_key: str) -> str:
    b_ok = _set_brightness(brightness)
    p_res = _set_power_plan(plan_key)
    b_msg = f"{brightness}%" if b_ok else "unchanged (display WMI unsupported)"
    return (
        f"[K.A.R.E.N. :: {name.upper()} ENGAGED]\n"
        f"- Brightness: {b_msg}\n"
        f"- Power Plan: {p_res}\n"
        f"{VOICE_CUE}"
    )


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "telemetry").strip().lower()
        try:
            level = int(p.get("level") if p.get("level") is not None else 60)
        except Exception:
            level = 60

        if action == "telemetry":
            return _telemetry()
        if action == "set_brightness":
            ok = _set_brightness(level)
            if ok:
                return f"[K.A.R.E.N. DISPLAY]\nBrightness set to {max(5, min(100, level))}%.\n{VOICE_CUE}"
            return f"K.A.R.E.N.: Brightness change nahi ho payi (WMI monitor control unsupported).\n{VOICE_CUE}"
        if action == "stealth_mode":
            return _apply_mode("Stealth Mode", brightness=20, plan_key="saver")
        if action == "overdrive_mode":
            return _apply_mode("Overdrive Mode", brightness=85, plan_key="high")
        if action == "balanced_mode":
            return _apply_mode("Balanced Mode", brightness=60, plan_key="balanced")

        return f"K.A.R.E.N.: Unknown action '{action}'.\n{VOICE_CUE}"
    except Exception as exc:
        return f"K.A.R.E.N. error ({type(exc).__name__}): {exc}"