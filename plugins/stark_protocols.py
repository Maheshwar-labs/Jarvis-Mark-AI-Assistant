"""
Plugin - Stark Protocols (Veronica, Barn Door, House Party, Clean Slate).

Strictly inside plugins/ (zero edits to main.py or ui.py).
Safety-first design:
  • Veronica ALWAYS scans first (confirm=False) and asks the user for explicit confirmation
    before terminating any heavy application (confirm=True).
  • Never terminates Windows system processes or Mark 59 / Python itself.
"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Any

try:
    import psutil  # type: ignore
except ImportError:
    psutil = None  # type: ignore

try:
    from core.paths import data_dir as _data_dir
except ImportError:
    _data_dir = lambda: Path(__file__).resolve().parent.parent

# Processes Veronica is NEVER allowed to touch
PROTECTED_PROCS: set[str] = {
    "system", "system idle process", "registry", "smss.exe", "csrss.exe",
    "wininit.exe", "services.exe", "lsass.exe", "svchost.exe", "dwm.exe",
    "winlogon.exe", "explorer.exe", "audiodg.exe", "conhost.exe", "fontdrvhost.exe",
    "sihost.exe", "taskhostw.exe", "ctfmon.exe", "searchhost.exe", "shellexperiencehost.exe",
    "startmenuexperiencehost.exe", "runtimebroker.exe", "securityhealthservice.exe",
    "msmpeng.exe", "python.exe", "pythonw.exe", "py.exe", "powershell.exe", "cmd.exe",
    "windowsterminal.exe", "jarvis.exe",
}

PLUGIN: dict[str, Any] = {
    "level": "basic",
    "label": "Stark Protocols",
    "summary": "Veronica (confirmation-based heavy app killer), Barn Door (instant privacy), House Party (workspace launcher), and Clean Slate (temp cleaner).",
    "setup": [
        "Save as plugins/stark_protocols.py inside plugins/.",
        "Speak naturally: 'Deploy Veronica', 'Barn Door protocol chalao', 'House Party coding mode', or 'Clean Slate chalao'.",
    ],
    "name": "stark_protocols",
    "description": (
        "Executes Tony Stark system protocols on Windows. "
        "CRITICAL RULE FOR VERONICA: When the user first asks to deploy Veronica or free RAM/kill heavy apps, "
        "ALWAYS call protocol='veronica' with confirm=false FIRST to scan and list the heavy apps and ask the user "
        "for permission. ONLY call protocol='veronica' with confirm=true AFTER the user explicitly says yes/confirm. "
        "Also supports protocol='barn_door' (minimize all + mute + optional lock), protocol='house_party' (launch "
        "coding/study workspace), protocol='clean_slate' (clean temp junk), and protocol='status' (CPU/RAM vitals)."
    ),
    "brief": "Veronica (confirm-before-kill RAM relief), Barn Door privacy, House Party workspace, Clean Slate cleaner.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "protocol": {
                "type": "STRING",
                "enum": ["veronica", "barn_door", "house_party", "clean_slate", "status"],
                "description": (
                    "veronica: scan heavy apps (confirm=false) or kill confirmed apps (confirm=true); "
                    "barn_door: minimize all windows & mute volume (plus lock_screen if requested); "
                    "house_party: open coding or study workspace; "
                    "clean_slate: safely clear Windows temp junk files; "
                    "status: quick CPU/RAM/top apps report."
                ),
            },
            "confirm": {
                "type": "BOOLEAN",
                "description": "MUST be false on first Veronica call. Set true ONLY after user explicitly approves killing the listed apps.",
            },
            "apps": {
                "type": "ARRAY",
                "items": {"type": "STRING"},
                "description": "Optional specific app names to kill (e.g. ['chrome.exe']) if user only approves certain apps.",
            },
            "mode": {
                "type": "STRING",
                "enum": ["coding", "study"],
                "description": "Workspace mode for house_party (default: coding).",
            },
            "lock_screen": {
                "type": "BOOLEAN",
                "description": "If true during barn_door, also locks the Windows screen.",
            },
        },
        "required": ["protocol"],
    },
}

_STATE_LOCK = threading.Lock()
_PENDING_TARGETS: list[dict[str, Any]] = []
_PENDING_EXPIRES: float = 0.0
_MY_PID = os.getpid()


def _scan_heavy_apps(limit: int = 5, min_mb: float = 80.0) -> tuple[float, float, list[dict[str, Any]]]:
    """Groups non-protected user apps by process name and sums their RAM usage."""
    if psutil is None:
        raise RuntimeError("psutil is not installed.")

    cpu = float(psutil.cpu_percent(interval=0.15))
    ram_pct = float(psutil.virtual_memory().percent)

    grouped: dict[str, dict[str, Any]] = {}
    for proc in psutil.process_iter(["pid", "name", "memory_info"]):
        try:
            info = proc.info or {}
            pid = int(info.get("pid") or 0)
            name = str(info.get("name") or "").strip()
            if not name or pid == _MY_PID or name.lower() in PROTECTED_PROCS:
                continue
            mem = info.get("memory_info")
            mb = (float(mem.rss) / (1024.0 * 1024.0)) if mem else 0.0
            key = name.lower()
            if key not in grouped:
                grouped[key] = {"name": name, "ram_mb": 0.0, "pids": []}
            grouped[key]["ram_mb"] += mb
            grouped[key]["pids"].append(pid)
        except Exception:
            continue

    heavy = [v for v in grouped.values() if v["ram_mb"] >= min_mb]
    heavy.sort(key=lambda x: x["ram_mb"], reverse=True)
    return cpu, ram_pct, heavy[:limit]


def _run_veronica(confirm: bool, requested_apps: list[str] | None = None) -> str:
    global _PENDING_TARGETS, _PENDING_EXPIRES
    if psutil is None:
        return "Veronica unavailable: psutil package install nahi hai."

    # STEP 1: Scan only & ask user for confirmation
    if not confirm:
        cpu, ram_pct, heavy = _scan_heavy_apps(limit=5, min_mb=80.0)
        if not heavy:
            return (
                f"Veronica scan complete: CPU {cpu:.0f}%, RAM {ram_pct:.0f}%. "
                "Koi bhi heavy non-system app 80 MB se upar nahi mila — sab normal hai."
            )

        with _STATE_LOCK:
            _PENDING_TARGETS = heavy
            _PENDING_EXPIRES = time.monotonic() + 180.0  # 3-minute confirmation window

        lines = "\n".join(
            f"- {item['name']} ({len(item['pids'])} proc) — {item['ram_mb']:.0f} MB RAM"
            for item in heavy
        )
        return (
            f"[VERONICA SCAN — CONFIRMATION REQUIRED]\n"
            f"Current Load: CPU {cpu:.0f}% | RAM {ram_pct:.0f}%\n"
            f"Heavy Apps Found:\n{lines}\n\n"
            "[IMPORTANT: DO NOT kill anything yet. Read out the top 2-3 heavy apps with their RAM usage "
            "and clearly ask the user: 'Kya main in sabko ya kisi specific app ko band kar doon?' "
            "Wait for their confirmation before calling veronica with confirm=true.]"
        )

    # STEP 2: User explicitly confirmed -> kill approved targets safely
    with _STATE_LOCK:
        pending = list(_PENDING_TARGETS) if time.monotonic() <= _PENDING_EXPIRES else []

    if not pending and not requested_apps:
        return (
            "Veronica: Confirmation expire ho gayi ya pehle scan nahi hua tha. "
            "Pehle Veronica scan chalao taaki main aapko heavy apps ki list dikha sakoon."
        )

    target_names: set[str] = set()
    if requested_apps:
        for raw in requested_apps:
            clean = str(raw or "").strip().lower()
            if not clean:
                continue
            if not clean.endswith(".exe"):
                clean_exe = clean + ".exe"
            else:
                clean_exe = clean
            if clean not in PROTECTED_PROCS and clean_exe not in PROTECTED_PROCS:
                target_names.add(clean)
                target_names.add(clean_exe)
    else:
        for item in pending:
            target_names.add(str(item["name"]).lower())

    killed_apps: dict[str, int] = {}
    freed_mb = 0.0
    failed = 0

    for proc in psutil.process_iter(["pid", "name", "memory_info"]):
        try:
            info = proc.info or {}
            pid = int(info.get("pid") or 0)
            name = str(info.get("name") or "")
            low = name.lower()
            if pid == _MY_PID or low in PROTECTED_PROCS:
                continue
            if low in target_names or low.removesuffix(".exe") in target_names:
                mem = info.get("memory_info")
                mb = (float(mem.rss) / (1024.0 * 1024.0)) if mem else 0.0
                proc.terminate()
                killed_apps[name] = killed_apps.get(name, 0) + 1
                freed_mb += mb
        except Exception:
            failed += 1

    with _STATE_LOCK:
        _PENDING_TARGETS = []
        _PENDING_EXPIRES = 0.0

    if not killed_apps:
        return "Veronica: Koi matching app running nahi mila (ya woh protected system app tha)."

    time.sleep(0.3)
    new_ram = float(psutil.virtual_memory().percent)
    summary = ", ".join(f"{n} ({c})" for n, c in killed_apps.items())
    return (
        f"[VERONICA EXECUTED]\n"
        f"Terminated: {summary}\n"
        f"Estimated RAM Freed: ~{freed_mb:.0f} MB | New RAM Usage: {new_ram:.0f}%"
        + (f" | Skipped/Access-Denied: {failed}" if failed else "")
    )


def _run_barn_door(lock_screen: bool = False) -> str:
    """Instant privacy: minimize all windows, mute audio, optional Windows lock."""
    actions: list[str] = []
    if os.name == "nt":
        # 1. Minimize all windows cleanly via Shell.Application
        try:
            subprocess.Popen(
                ["powershell", "-NoProfile", "-Command", "(New-Object -ComObject Shell.Application).MinimizeAll()"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            actions.append("all windows minimized")
        except Exception:
            pass

        # 2. Toggle/Mute master volume (WM_APPCOMMAND -> APPCOMMAND_VOLUME_MUTE)
        try:
            ctypes.windll.user32.SendMessageW(0xFFFF, 0x0319, 0, 0x80000)
            actions.append("audio muted")
        except Exception:
            pass

        # 3. Optional Windows Lock Screen
        if lock_screen:
            try:
                threading.Timer(0.6, ctypes.windll.user32.LockWorkStation).start()
                actions.append("workstation locking")
            except Exception:
                pass

    return f"[BARN DOOR PROTOCOL ACTIVE] {', '.join(actions) or 'privacy mode triggered'}."


def _run_house_party(mode: str = "coding", player: Any = None, session_memory: Any = None) -> str:
    """Launches a ready-to-go coding or study workspace."""
    launched: list[str] = []
    root = _data_dir()

    if mode == "study":
        try:
            os.startfile("https://www.pw.live")  # type: ignore[attr-defined]
            launched.append("Study Portal")
        except Exception:
            pass
    else:
        # Coding workspace: VS Code in Jarvis root + Holodex HUD
        code_bin = shutil.which("code")
        if code_bin:
            try:
                subprocess.Popen(
                    [code_bin, str(root)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                launched.append("VS Code")
            except Exception:
                pass
        try:
            from plugins import holodex_hub as hh
            hh.run({"action": "open_roster"}, player, session_memory)
            launched.append("Holodex HUD")
        except Exception:
            pass

    return (
        f"[HOUSE PARTY PROTOCOL — {mode.upper()} MODE]\n"
        f"Deployed: {', '.join(launched) or 'Workspace ready'}."
    )


def _run_clean_slate() -> str:
    """Safely clears unlocked temporary junk files from Windows %TEMP%."""
    temp_dir = Path(tempfile.gettempdir())
    removed_files = 0
    freed_bytes = 0

    for item in temp_dir.iterdir():
        try:
            if item.is_file() or item.is_symlink():
                sz = item.stat().st_size
                item.unlink()
                removed_files += 1
                freed_bytes += sz
            elif item.is_dir():
                sz = sum(f.stat().st_size for f in item.rglob("*") if f.is_file())
                shutil.rmtree(item, ignore_errors=False)
                removed_files += 1
                freed_bytes += sz
        except Exception:
            continue

    freed_mb = freed_bytes / (1024.0 * 1024.0)
    return (
        f"[CLEAN SLATE PROTOCOL COMPLETE]\n"
        f"Cleared {removed_files} temporary items and freed {freed_mb:.1f} MB from Temp."
    )


def _run_status() -> str:
    if psutil is None:
        return "System status unavailable (psutil missing)."
    cpu, ram_pct, heavy = _scan_heavy_apps(limit=3, min_mb=40.0)
    top = ", ".join(f"{h['name']} ({h['ram_mb']:.0f}MB)" for h in heavy) or "None"
    return f"[STARK SYSTEM VITALS] CPU: {cpu:.0f}% | RAM: {ram_pct:.0f}% | Top Apps: {top}"


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        proto = str(p.get("protocol") or "status").strip().lower()
        confirm = bool(p.get("confirm", False))
        raw_apps = p.get("apps")
        apps = [str(a) for a in raw_apps] if isinstance(raw_apps, list) else None
        mode = str(p.get("mode") or "coding").strip().lower()
        lock_screen = bool(p.get("lock_screen", False))

        if proto == "veronica":
            return _run_veronica(confirm=confirm, requested_apps=apps)
        if proto == "barn_door":
            return _run_barn_door(lock_screen=lock_screen)
        if proto == "house_party":
            return _run_house_party(mode=mode, player=player, session_memory=session_memory)
        if proto == "clean_slate":
            return _run_clean_slate()
        if proto == "status":
            return _run_status()

        return f"Unknown Stark protocol '{proto}'."
    except Exception as exc:
        return f"Stark Protocols error ({type(exc).__name__}): {exc}"