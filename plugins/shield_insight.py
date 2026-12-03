"""
Plugin - S.H.I.E.L.D. Project Insight (Ethical Hacker Self-Pentest & Threat Radar).

Strictly inside plugins/ (zero edits to main.py or ui.py).
Lightweight, pure Python stdlib + psutil (zero heavy background drain).

Capabilities:
  • self_pentest    : Ethical-hacker audit of open ports, public binds, firewall & Defender (0-100 score).
  • threat_hunt     : Behavioral hunt for Temp-folder executables, encoded PowerShell, reverse shells & Registry persistence.
  • integrity_watch : SHA-256 File Integrity Monitor (FIM) for Windows hosts file & JARVIS plugins.
  • lan_radar       : Scans local Wi-Fi/LAN ARP table to reveal connected devices.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import time
from typing import Any

try:
    import psutil  # type: ignore
except ImportError:
    psutil = None  # type: ignore

try:
    import winreg  # type: ignore
except ImportError:
    winreg = None  # type: ignore

try:
    from core.paths import data_dir as _data_dir
except ImportError:
    _data_dir = lambda: Path(__file__).resolve().parent.parent

ROOT_DIR = _data_dir()
FIM_FILE = ROOT_DIR / "memory" / "shield_fim_baseline.json"
HOSTS_PATH = Path(r"C:\Windows\System32\drivers\etc\hosts")

RISKY_PORTS: dict[int, str] = {
    21: "FTP (Unencrypted)",
    22: "SSH",
    23: "Telnet (Critical Risk)",
    135: "RPC",
    139: "NetBIOS",
    445: "SMB (Ransomware Target)",
    3389: "RDP (Remote Desktop)",
    4444: "Metasploit Default",
    5900: "VNC Remote",
    8080: "Alt-HTTP",
}

VOICE_CUE = (
    "[Voice Delivery: Speak as Nick Fury, Director of S.H.I.E.L.D. — sharp, commanding, "
    "tactical, zero-nonsense intelligence briefing style. Match the user's language (English, Hindi, or Hinglish) concisely.]"
)

PLUGIN: dict[str, Any] = {
    "level": "basic",
    "label": "S.H.I.E.L.D. Insight (Security)",
    "summary": "Ethical-hacker self-pentest (0-100 defense score), malware/RAT behavioral hunter, Registry persistence audit, hosts FIM, and Wi-Fi device radar.",
    "setup": [
        "Save as plugins/shield_insight.py inside plugins/.",
        "Speak naturally: 'SHIELD, mere PC ka ethical hacker audit karo', 'SHIELD, threat hunt chalao', 'SHIELD, hosts file integrity check karo', or 'SHIELD, Wi-Fi par kaun connected hai'.",
    ],
    "name": "shield_insight",
    "description": (
        "S.H.I.E.L.D. Project Insight (defensive ethical hacker & security radar): "
        "runs a self-pentest checking exposed ports, firewall & Defender for a 0-100 defense score (action='self_pentest'), "
        "hunts for suspicious Temp processes, encoded PowerShell, reverse shells & Registry persistence (action='threat_hunt'), "
        "verifies SHA-256 integrity of Windows hosts file & plugins against tampering (action='integrity_watch'), "
        "or scans the local Wi-Fi/LAN ARP table for connected devices (action='lan_radar')."
    ),
    "brief": "Ethical-hacker self-pentest, RAT/malware behavior hunter, hosts file integrity guard, and Wi-Fi radar.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["self_pentest", "threat_hunt", "integrity_watch", "lan_radar"],
                "description": "S.H.I.E.L.D. security operation to execute.",
            },
            "reset_baseline": {
                "type": "BOOLEAN",
                "description": "If true during integrity_watch, resets the trusted SHA-256 baseline.",
            },
        },
        "required": ["action"],
    },
}


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _check_firewall_and_defender() -> tuple[dict[str, str], bool | None]:
    fw: dict[str, str] = {}
    defender_rt: bool | None = None
    if os.name != "nt":
        return fw, defender_rt

    try:
        out = subprocess.run(
            ["netsh", "advfirewall", "show", "allprofiles", "state"],
            capture_output=True,
            text=True,
            timeout=4,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
        cur = ""
        for line in out.splitlines():
            s = line.strip()
            if s.endswith("Profile Settings:"):
                cur = s.replace("Profile Settings:", "").strip()
            elif s.lower().startswith("state") and cur:
                fw[cur] = s.split()[-1].upper()
    except Exception:
        pass

    try:
        ps = "(Get-MpComputerStatus).RealTimeProtectionEnabled"
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True,
            text=True,
            timeout=4,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout.strip().lower()
        if out == "true":
            defender_rt = True
        elif out == "false":
            defender_rt = False
    except Exception:
        pass

    return fw, defender_rt


def _run_self_pentest() -> str:
    score = 100
    findings: list[str] = []

    fw, defender_rt = _check_firewall_and_defender()
    if fw:
        off_profiles = [k for k, v in fw.items() if v != "ON"]
        if off_profiles:
            score -= 20
            findings.append(f"- FIREWALL OFF: {', '.join(off_profiles)} profile(s) disabled.")
    else:
        findings.append("- Firewall status: could not verify.")

    if defender_rt is False:
        score -= 25
        findings.append("- DEFENDER REAL-TIME PROTECTION: DISABLED (High Risk).")
    elif defender_rt is True:
        findings.append("- Defender Real-Time Protection: ACTIVE.")

    exposed_risky: list[str] = []
    public_binds = 0
    if psutil is not None:
        try:
            for c in psutil.net_connections(kind="inet"):
                if c.status != "LISTEN" or not c.laddr:
                    continue
                ip = str(c.laddr.ip)
                port = int(c.laddr.port)
                is_public = ip in ("0.0.0.0", "::")
                if is_public:
                    public_binds += 1
                if port in RISKY_PORTS and is_public:
                    exposed_risky.append(f"Port {port} ({RISKY_PORTS[port]}) on {ip}")
        except Exception:
            pass

    if exposed_risky:
        score -= min(30, len(exposed_risky) * 8)
        findings.append("- EXPOSED RISKY PORTS: " + ", ".join(exposed_risky[:5]))
    else:
        findings.append(f"- Risky public ports: 0 critical exposures (total 0.0.0.0 binds: {public_binds}).")

    # Check hosts file for suspicious non-comment redirects
    if HOSTS_PATH.is_file():
        try:
            redirects = [
                ln.strip()
                for ln in HOSTS_PATH.read_text(encoding="utf-8", errors="ignore").splitlines()
                if ln.strip() and not ln.strip().startswith("#")
            ]
            if redirects:
                score -= 10
                findings.append(f"- HOSTS FILE ENTRIES: {len(redirects)} active redirect(s) detected — verify manually.")
            else:
                findings.append("- Hosts file: clean (0 custom redirects).")
        except Exception:
            pass

    score = max(0, min(100, score))
    grade = "FORTRESS" if score >= 85 else ("MODERATE" if score >= 65 else "VULNERABLE")
    return (
        f"[S.H.I.E.L.D. SELF-PENTEST :: SCORE {score}/100 ({grade})]\n"
        f"Host: {socket.gethostname()}\n"
        + "\n".join(findings)
        + f"\n{VOICE_CUE}"
    )


def _read_registry_run_keys() -> list[str]:
    entries: list[str] = []
    if winreg is None:
        return entries
    targets = [
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", "HKCU"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Run", "HKLM"),
    ]
    for hive, subkey, tag in targets:
        try:
            with winreg.OpenKey(hive, subkey) as key:
                i = 0
                while True:
                    try:
                        name, val, _ = winreg.EnumValue(key, i)
                        entries.append(f"{tag}:{name} -> {str(val)[:90]}")
                        i += 1
                    except OSError:
                        break
        except Exception:
            continue
    return entries


def _run_threat_hunt() -> str:
    alerts: list[str] = []
    suspicious_procs: list[str] = []
    suspicious_net: list[str] = []

    if psutil is not None:
        temp_markers = ("\\appdata\\local\\temp\\", "\\users\\public\\", "\\programdata\\")
        for proc in psutil.process_iter(["pid", "name", "exe", "cmdline"]):
            try:
                info = proc.info or {}
                name = str(info.get("name") or "")
                exe = str(info.get("exe") or "").lower()
                cmd = " ".join(info.get("cmdline") or []).lower()

                if exe and any(m in exe for m in temp_markers) and "\\programdata\\microsoft\\windows defender\\" not in exe:
                    suspicious_procs.append(f"{name} (PID {info.get('pid')}) running from {exe}")

                if name.lower() in ("powershell.exe", "pwsh.exe", "cmd.exe"):
                    if any(flag in cmd for flag in ("-enc", "-encodedcommand", "downloadstring", "iex(", "frombase64string")):
                        suspicious_procs.append(f"ENCODED/STAGER CMD: {name} (PID {info.get('pid')})")
            except Exception:
                continue

        try:
            for c in psutil.net_connections(kind="inet"):
                if c.status == "ESTABLISHED" and c.raddr:
                    rip = str(c.raddr.ip)
                    rport = int(c.raddr.port)
                    if not rip.startswith(("127.", "192.168.", "10.", "172.16.")) and rport not in (80, 443, 53, 5228, 5222):
                        pname = ""
                        try:
                            pname = psutil.Process(c.pid).name() if c.pid else "unknown"
                        except Exception:
                            pname = "unknown"
                        suspicious_net.append(f"{pname} -> {rip}:{rport}")
        except Exception:
            pass

    reg_runs = _read_registry_run_keys()
    sus_reg = [r for r in reg_runs if any(k in r.lower() for k in ("temp", "powershell", "vbs", "wscript", "mshta", "appdata\\roaming"))]

    if suspicious_procs:
        alerts.append("Suspicious Processes:\n" + "\n".join(f"  ! {x}" for x in suspicious_procs[:6]))
    if sus_reg:
        alerts.append("Suspicious Startup/Registry Persistence:\n" + "\n".join(f"  ! {x}" for x in sus_reg[:6]))
    if suspicious_net:
        alerts.append("Non-Standard External Connections (Review):\n" + "\n".join(f"  - {x}" for x in suspicious_net[:6]))

    if not alerts:
        return (
            f"[S.H.I.E.L.D. THREAT HUNT — ALL CLEAR]\n"
            f"0 Temp-folder executables, 0 encoded stagers, 0 suspicious Registry persistence keys "
            f"(audited {len(reg_runs)} startup entries).\n{VOICE_CUE}"
        )

    return (
        f"[S.H.I.E.L.D. THREAT HUNT REPORT]\n"
        + "\n".join(alerts)
        + f"\n(Total Registry Run entries audited: {len(reg_runs)})\n{VOICE_CUE}"
    )


def _run_integrity_watch(reset_baseline: bool = False) -> str:
    watched: dict[str, Path] = {}
    if HOSTS_PATH.is_file():
        watched["windows_hosts"] = HOSTS_PATH
    plugins_dir = ROOT_DIR / "plugins"
    if plugins_dir.is_dir():
        for p in sorted(plugins_dir.glob("*.py")):
            watched[f"plugin:{p.name}"] = p

    current: dict[str, str] = {}
    for key, path in watched.items():
        try:
            current[key] = _sha256_file(path)
        except Exception:
            continue

    if reset_baseline or not FIM_FILE.is_file():
        FIM_FILE.parent.mkdir(parents=True, exist_ok=True)
        FIM_FILE.write_text(
            json.dumps({"timestamp": time.strftime("%Y-%m-%d %H:%M:%S"), "hashes": current}, indent=2),
            encoding="utf-8",
        )
        return (
            f"[S.H.I.E.L.D. INTEGRITY BASELINE LOCKED]\n"
            f"Monitoring {len(current)} critical files (Windows hosts + {len(current) - 1} plugins) via SHA-256.\n{VOICE_CUE}"
        )

    try:
        saved = json.loads(FIM_FILE.read_text(encoding="utf-8")).get("hashes", {})
    except Exception:
        saved = {}

    modified = [k for k, h in current.items() if k in saved and saved[k] != h]
    added = [k for k in current if k not in saved]
    removed = [k for k in saved if k not in current]

    if not modified and not added and not removed:
        return (
            f"[S.H.I.E.L.D. INTEGRITY VERIFIED]\n"
            f"All {len(current)} monitored files match their SHA-256 baseline. Zero tampering detected.\n{VOICE_CUE}"
        )

    lines = ["[S.H.I.E.L.D. INTEGRITY ALERT — CHANGES DETECTED]"]
    if modified:
        lines.append(f"- MODIFIED ({len(modified)}): {', '.join(modified[:8])}")
    if added:
        lines.append(f"- NEW FILES ({len(added)}): {', '.join(added[:8])}")
    if removed:
        lines.append(f"- REMOVED ({len(removed)}): {', '.join(removed[:8])}")
    lines.append("(Agar yeh changes tumne khud kiye hain, toh reset_baseline=true chalao.)")
    return "\n".join(lines) + f"\n{VOICE_CUE}"


def _run_lan_radar() -> str:
    if os.name != "nt":
        return f"S.H.I.E.L.D. LAN Radar Windows par supported hai.\n{VOICE_CUE}"
    try:
        out = subprocess.run(
            ["arp", "-a"],
            capture_output=True,
            text=True,
            timeout=4,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
    except Exception as exc:
        return f"S.H.I.E.L.D. LAN Radar error: {exc}\n{VOICE_CUE}"

    devices: list[str] = []
    pat = re.compile(r"^\s*(\d+\.\d+\.\d+\.\d+)\s+([0-9a-fA-F\-]{17})\s+(\w+)")
    for line in out.splitlines():
        m = pat.match(line)
        if not m:
            continue
        ip, mac, kind = m.group(1), m.group(2), m.group(3).lower()
        if kind == "dynamic" and not ip.endswith(".255") and not ip.startswith(("224.", "239.")):
            devices.append(f"- {ip}  |  MAC: {mac.upper()}")

    if not devices:
        return f"[S.H.I.E.L.D. LAN RADAR]\nKoi active dynamic neighbor device ARP table mein nahi mila.\n{VOICE_CUE}"

    return (
        f"[S.H.I.E.L.D. WI-FI / LAN RADAR — {len(devices)} DEVICES DETECTED]\n"
        + "\n".join(devices[:15])
        + f"\n{VOICE_CUE}"
    )


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "self_pentest").strip().lower()
        reset_baseline = bool(p.get("reset_baseline", False))

        if action == "self_pentest":
            return _run_self_pentest()
        if action == "threat_hunt":
            return _run_threat_hunt()
        if action == "integrity_watch":
            return _run_integrity_watch(reset_baseline=reset_baseline)
        if action == "lan_radar":
            return _run_lan_radar()

        return f"S.H.I.E.L.D. Insight: Unknown action '{action}'.\n{VOICE_CUE}"
    except Exception as exc:
        return f"S.H.I.E.L.D. Insight error ({type(exc).__name__}): {exc}"