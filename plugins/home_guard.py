"""
Plugin - Home Guard: the checks an ethical hacker runs on THEIR OWN machine and
home network, as a voice command.

    "Run a security check on my PC"           firewall, antivirus, UAC, remote desktop
    "What is open on my computer?"            listening ports and who owns them
    "Is my Wi-Fi secure?"                     the encryption your Wi-Fi really uses
    "Who is on my Wi-Fi?"                     devices on your network
    "Save these devices as known"             a baseline, so the next check shows NEW ones
    "Scan my printer 192.168.1.20"            common ports of one device on YOUR network
    "Check the security headers of mysite.com"

WHAT THIS IS
  A defensive audit of things you own. Every check has a plain-language result and
  a fix. It never changes a setting: it only reads and reports.

WHAT THIS IS NOT, ON PURPOSE
  There is no password cracking, no Wi-Fi cracking, no deauthentication, no
  exploiting, no brute forcing, no scanning of other people's computers. The one
  active check (the port scan) refuses any address that is not on a private
  network or this PC, looks at about 30 common ports only, and waits for you to
  press CONFIRM on the HUD first. Only test devices you own or are allowed to test.

WHAT TO KNOW BEFORE YOU TRUST IT
  * "Listening" is not "reachable": Windows Firewall may still block a port that
    is open on the PC. The audit says so and checks the firewall next to it.
  * "Open" is not "vulnerable". It tells you what exists, not what is broken.
  * The PC checks are written for Windows in English (they read netsh/registry
    output). On another system or language, a check says "unknown" instead of
    guessing. Some checks give fuller answers when JARVIS runs as administrator.
  * The device list comes from your computer's address table: it shows devices that
    talked to your network recently. A ping sweep (say "scan my network") wakes
    more of them up. Phones with a private Wi-Fi address appear with a random MAC.

Install: copy this file into plugins/. It uses the standard library and psutil
(which JARVIS already installs).
"""
from __future__ import annotations

import ipaddress
import json
import re
import socket
import subprocess
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

try:
    from core.paths import data_dir as _data_dir
except ImportError:
    _data_dir = lambda: Path(__file__).resolve().parent.parent

STATE_FILE = _data_dir() / "memory" / "home_guard.json"

PLUGIN = {
    "level": "basic",
    "label": "Home Guard",
    "summary": "Checks your own PC and home network for weak spots: open ports, Wi-Fi security, firewall, unknown devices.",
    "setup": [
        "Say: \"Run a security check on my PC.\"",
        "Say: \"Who is on my Wi-Fi?\" then \"save these as known\" - later checks show new devices.",
        "Say: \"Scan my printer at 192.168.1.20\" (own devices only; you confirm on the HUD).",
    ],
    "name": "home_guard",
    "description": (
        "Home Guard: defensive security checks of the USER'S OWN computer and home network. Use for: 'run a "
        "security check', 'what ports are open on my PC', 'is my Wi-Fi secure', 'who is on my Wi-Fi', 'is "
        "there an unknown device on my network', 'save these devices as known', 'scan my printer / router / "
        "NAS' (a device on their own network), 'check the security headers of my website'. The user may speak "
        "any language; match on meaning. action='posture' (firewall, antivirus, UAC, remote desktop), "
        "'ports' (listening ports on this PC), 'wifi', 'devices' (sweep=true actively pings the local "
        "network first), 'baseline' (remember current devices as known), 'scan' (target = a private IP or "
        "localhost; asks for on-screen confirmation), 'headers' (target = a web address). Read-only: it never "
        "changes settings. NEVER for attacking, cracking, or probing anyone else's network, devices or "
        "accounts: refuse password cracking, Wi-Fi cracking, deauth, exploits, brute force, or scanning "
        "addresses that are not the user's own."
    ),
    "brief": "Defensive audit of the user's own PC and LAN: ports, Wi-Fi, firewall/antivirus, device list, own-LAN scan, web headers.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING",
                       "enum": ["posture", "ports", "wifi", "devices", "baseline", "scan", "headers"],
                       "description": "What to check. Default 'posture'."},
            "target": {"type": "STRING", "description": "For scan: a private IP or 'localhost'. For headers: a web address."},
            "sweep": {"type": "BOOLEAN", "description": "For devices/baseline: actively ping the local network first."},
        },
        "required": [],
    },
}

TIMEOUT = 6
RISKY_PORTS = {
    21: "FTP sends passwords in clear text", 23: "Telnet has no encryption", 135: "Windows RPC",
    139: "NetBIOS file sharing", 445: "SMB file sharing (the target of most worms)",
    1433: "SQL Server", 3306: "MySQL", 3389: "Remote Desktop", 5432: "PostgreSQL",
    5900: "VNC remote screen", 5985: "Windows remote management (WinRM)", 6379: "Redis (often has no password)",
    27017: "MongoDB", 9200: "Elasticsearch", 11434: "Ollama model server (has no login)",
}
SCAN_PORTS = (21, 22, 23, 25, 53, 80, 110, 135, 139, 143, 443, 445, 631, 1433, 1883, 3306, 3389, 5000,
              5432, 5900, 5985, 6379, 8000, 8080, 8443, 9100, 11434, 27017, 32400)
SERVICE_NAMES = {21: "FTP", 22: "SSH", 23: "Telnet", 25: "SMTP", 53: "DNS", 80: "HTTP", 110: "POP3", 135: "RPC",
                 139: "NetBIOS", 143: "IMAP", 443: "HTTPS", 445: "SMB", 631: "Printing (IPP)", 1433: "SQL Server",
                 1883: "MQTT", 3306: "MySQL", 3389: "Remote Desktop", 5000: "UPnP / NAS panel", 5432: "PostgreSQL",
                 5900: "VNC", 5985: "WinRM", 6379: "Redis", 8000: "Web (alt)", 8080: "Web (alt)",
                 8443: "HTTPS (alt)", 9100: "Printer raw port", 11434: "Ollama", 27017: "MongoDB", 32400: "Plex"}
_lock = threading.Lock()


# ── helpers ──────────────────────────────────────────────────────────────────

def _run(cmd: list, timeout: int = 12):
    try:
        flags = 0x08000000 if sys.platform == "win32" else 0      # no console flash
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, creationflags=flags)
        return out.returncode, (out.stdout or "") + (out.stderr or "")
    except Exception as e:
        return -1, f"{type(e).__name__}: {e}"


def _render(title: str, findings: list, footer: str = "") -> tuple[str, str]:
    """findings: (level, text) with level bad / warn / ok / info."""
    tags = {"bad": "[!!]", "warn": "[! ]", "ok": "[ok]", "info": "[i ]"}
    order = {"bad": 0, "warn": 1, "info": 2, "ok": 3}
    lines = [title, ""]
    for lvl, text in sorted(findings, key=lambda f: order[f[0]]):
        lines.append(f"{tags[lvl]} {text}")
    if footer:
        lines += ["", footer]
    bad = [t for l, t in findings if l == "bad"]
    warn = [t for l, t in findings if l == "warn"]
    if bad or warn:
        spoken = f"{len(bad)} serious and {len(warn)} minor issue(s). " + " ".join((bad + warn)[:3])
    else:
        spoken = "Nothing worrying found."
    return "\n".join(lines), spoken


def _present(player, title: str, text: str, spoken: str = "") -> None:
    if not player:
        return
    try:
        player.show_content(title, text)
    except Exception:
        pass
    if spoken and hasattr(player, "request_say"):
        try:
            player.request_say("Tell the user briefly, in their language: " + spoken)
        except Exception:
            pass


def _is_private(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback or ip.is_link_local
    except ValueError:
        return False


# ── ports ────────────────────────────────────────────────────────────────────

def _listening() -> list:
    import psutil
    seen: dict = {}
    for c in psutil.net_connections(kind="inet"):
        if c.status != psutil.CONN_LISTEN or not c.laddr:
            continue
        ip, port = c.laddr.ip, c.laddr.port
        try:
            exposed = not ipaddress.ip_address(ip).is_loopback
        except ValueError:
            exposed = True
        name = "unknown (run as administrator to see)"
        if c.pid:
            try:
                name = psutil.Process(c.pid).name()
            except Exception:
                pass
        seen[(port, exposed)] = name
    return [{"port": p, "exposed": e, "process": n} for (p, e), n in sorted(seen.items())]


def _check_ports():
    try:
        rows = _listening()
    except Exception as e:
        return None, f"Sir, I could not read the open ports ({type(e).__name__}). On some systems this needs administrator rights."
    findings = []
    exposed = [r for r in rows if r["exposed"]]
    local = [r for r in rows if not r["exposed"]]
    for r in exposed:
        note = RISKY_PORTS.get(r["port"])
        if note:
            findings.append(("warn", f"Port {r['port']} ({r['process']}) is open to the network: {note}."))
        else:
            findings.append(("info", f"Port {r['port']} ({r['process']}) is open to the network."))
    if not exposed:
        findings.append(("ok", "Nothing on this PC is listening for connections from the network."))
    findings.append(("info", f"{len(local)} more port(s) listen on this PC only (127.0.0.1), which is normal."))
    return _render("Home Guard - open ports on this PC", findings,
                   "Open on the PC is not always reachable: Windows Firewall may still block it. "
                   "Run 'security check' to see the firewall."), None


# ── wifi ─────────────────────────────────────────────────────────────────────

def _check_wifi():
    findings = []
    ssid = auth = cipher = None
    if sys.platform == "win32":
        rc, out = _run(["netsh", "wlan", "show", "interfaces"])
        info = {}
        for line in out.splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                info.setdefault(k.strip(), v.strip())
        ssid, auth, cipher = info.get("SSID"), info.get("Authentication"), info.get("Cipher")
    elif sys.platform.startswith("linux"):
        rc, out = _run(["nmcli", "-t", "-f", "ACTIVE,SSID,SECURITY", "dev", "wifi"])
        for line in out.splitlines():
            parts = line.split(":")
            if parts and parts[0] == "yes":
                ssid, auth = parts[1] if len(parts) > 1 else None, (parts[2] if len(parts) > 2 else "")
                break
    else:
        return None, "Sir, the Wi-Fi check is written for Windows and Linux."
    if not ssid and not auth:
        return None, "Sir, I could not see an active Wi-Fi connection (a wired connection, or Wi-Fi is off)."
    a = (auth or "").upper()
    if not a or "OPEN" in a or a in ("--", "NONE"):
        findings.append(("bad", f"'{ssid}' is an OPEN network: anyone nearby can read your traffic. Use WPA2 or WPA3."))
    elif "WEP" in a:
        findings.append(("bad", f"'{ssid}' uses WEP, which can be broken in minutes. Switch the router to WPA2 or WPA3."))
    elif "WPA3" in a:
        findings.append(("ok", f"'{ssid}' uses WPA3, the strongest standard ({auth})."))
    elif "WPA2" in a:
        findings.append(("ok", f"'{ssid}' uses WPA2 ({auth}), which is fine with a long password."))
    elif "WPA" in a:
        findings.append(("warn", f"'{ssid}' uses the old WPA ({auth}). Move the router to WPA2 or WPA3."))
    else:
        findings.append(("info", f"'{ssid}' reports security '{auth}', which I do not recognise."))
    if cipher and "TKIP" in cipher.upper():
        findings.append(("warn", "The Wi-Fi cipher is TKIP, which is outdated. Choose AES/CCMP in the router."))
    findings.append(("info", "I cannot see the Wi-Fi password strength, and WPS (a router setting) is worth turning off."))
    return _render("Home Guard - Wi-Fi", findings), None


# ── PC posture ───────────────────────────────────────────────────────────────

def _reg_value(path: str, name: str, hive=None):
    try:
        import winreg
        with winreg.OpenKey(hive if hive is not None else winreg.HKEY_LOCAL_MACHINE, path) as k:
            return winreg.QueryValueEx(k, name)[0]
    except Exception:
        return None


def _check_posture():
    if sys.platform != "win32":
        return None, "Sir, the PC security check is written for Windows."
    findings = []

    rc, out = _run(["netsh", "advfirewall", "show", "allprofiles", "state"])
    profile, states = None, {}
    for line in out.splitlines():
        s = line.strip()
        if s.lower().endswith("profile settings:"):
            profile = s.split()[0]
        elif s.lower().startswith("state") and profile:
            states[profile] = s.split()[-1].upper()
    if not states:
        findings.append(("info", "Firewall: could not read its state (non-English Windows, or not allowed)."))
    for prof, st in states.items():
        findings.append(("ok", f"Firewall ({prof}) is ON.") if st == "ON" else
                        ("bad", f"Firewall ({prof}) is OFF. Turn it on in Windows Security."))

    rc, out = _run(["powershell", "-NoProfile", "-Command",
                    "Get-MpComputerStatus | Select-Object AntivirusEnabled,RealTimeProtectionEnabled,"
                    "AntivirusSignatureAge | ConvertTo-Json -Compress"], timeout=20)
    try:
        d = json.loads(out.strip().splitlines()[-1])
        if not d.get("AntivirusEnabled") or not d.get("RealTimeProtectionEnabled"):
            findings.append(("bad", "Microsoft Defender real-time protection is OFF (fine only if another antivirus is active)."))
        else:
            findings.append(("ok", "Microsoft Defender is on with real-time protection."))
        age = d.get("AntivirusSignatureAge")
        if isinstance(age, int) and age > 7:
            findings.append(("warn", f"Defender's virus definitions are {age} days old. Run Windows Update."))
    except Exception:
        findings.append(("info", "Antivirus: Defender did not answer (another antivirus may be in charge)."))

    uac = _reg_value(r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System", "EnableLUA")
    if uac == 0:
        findings.append(("bad", "User Account Control is OFF: programs can change the system without asking."))
    elif uac == 1:
        findings.append(("ok", "User Account Control is on."))
    rdp = _reg_value(r"SYSTEM\CurrentControlSet\Control\Terminal Server", "fDenyTSConnections")
    if rdp == 0:
        findings.append(("warn", "Remote Desktop is ENABLED. If you do not use it, turn it off: it is a common attack path."))
    elif rdp == 1:
        findings.append(("ok", "Remote Desktop is off."))
    return _render("Home Guard - security check of this PC", findings,
                   "Read-only. BitLocker, update status and Windows Hello need administrator rights, so they are not judged here."), None


# ── devices on the network ───────────────────────────────────────────────────

def _local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))          # UDP: nothing is sent, this only picks the right interface
        return s.getsockname()[0]
    except Exception:
        return None
    finally:
        s.close()


def _ping(ip: str) -> None:
    cmd = ["ping", "-n", "1", "-w", "400", ip] if sys.platform == "win32" else ["ping", "-c", "1", "-W", "1", ip]
    _run(cmd, timeout=3)


def _arp_table(net) -> dict:
    rc, out = _run(["arp", "-a"])
    found: dict = {}
    for m in re.finditer(r"(\d+\.\d+\.\d+\.\d+)\)?\s+(?:at\s+)?([0-9a-fA-F]{2}(?:[:-][0-9a-fA-F]{2}){5})", out):
        ip, mac = m.group(1), m.group(2).lower().replace("-", ":")
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if addr not in net or mac == "ff:ff:ff:ff:ff:ff" or mac.startswith("01:00:5e") or addr == net.broadcast_address:
            continue
        found[mac] = ip
    return found


def _devices(sweep: bool):
    ip = _local_ip()
    if not ip or not ipaddress.ip_address(ip).is_private:
        return None, "Sir, I could not find a private home network to look at."
    net = ipaddress.ip_network(ip + "/24", strict=False)
    if sweep:
        with ThreadPoolExecutor(max_workers=64) as pool:
            list(pool.map(_ping, [str(h) for h in net.hosts()]))
    return _arp_table(net), net


def _load_baseline() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8")).get("devices", {})
    except Exception:
        return {}


def _save_baseline(devices: dict) -> None:
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps({"devices": devices}, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def _check_devices(sweep: bool, save: bool = False):
    found, net = _devices(sweep)
    if found is None:
        return None, net
    base = _load_baseline()
    findings = []
    for mac, ip in sorted(found.items(), key=lambda kv: ipaddress.ip_address(kv[1])):
        random_mac = bool(int(mac[:2], 16) & 0x02)
        tag = " (private/random address: usually a phone)" if random_mac else ""
        if base and mac not in base:
            findings.append(("warn", f"NEW device {ip}  {mac}{tag}: not in your known list."))
        else:
            findings.append(("ok" if base else "info", f"{ip}  {mac}{tag}"))
    gone = [m for m in base if m not in found]
    if save:
        merged = {m: {"ip": ip, "seen": date.today().isoformat()} for m, ip in found.items()}
        _save_baseline(merged)
        findings.append(("info", f"Saved {len(merged)} device(s) as your known list."))
    elif not base:
        findings.append(("info", "No known list yet. Say 'save these devices as known' to start catching new ones."))
    footer = (f"Network {net}. {len(found)} device(s) answered." +
              (f" {len(gone)} known device(s) did not show up (they may just be off)." if gone and not save else "") +
              ("" if sweep else " Say 'scan my network' for a fuller sweep."))
    text, spoken = _render("Home Guard - devices on your network", findings, footer)
    new = sum(1 for l, _ in findings if l == "warn")
    spoken = (f"{len(found)} devices on the network" + (f", {new} of them new." if new else ".")
              + (" Saved as your known list." if save else ""))
    return (text, spoken), None


# ── port scan of one device on the user's own network ────────────────────────

def _scan(host: str) -> str:
    target = "127.0.0.1" if host.lower() == "localhost" else host

    def probe(port: int):
        try:
            with socket.create_connection((target, port), timeout=0.6):
                return port
        except Exception:
            return None

    with ThreadPoolExecutor(max_workers=32) as pool:
        open_ports = sorted(p for p in pool.map(probe, SCAN_PORTS) if p)
    findings = []
    for p in open_ports:
        note = RISKY_PORTS.get(p)
        svc = SERVICE_NAMES.get(p, "service")
        findings.append(("warn", f"Port {p} ({svc}) is open: {note}.") if note else
                        ("info", f"Port {p} ({svc}) is open."))
    if not open_ports:
        findings.append(("ok", f"None of the {len(SCAN_PORTS)} common ports answered."))
    text, spoken = _render(f"Home Guard - common ports on {host}", findings,
                           f"Checked {len(SCAN_PORTS)} common ports only. Open does not mean vulnerable.")
    return text + "\n\nSPOKEN: " + spoken


def _start_scan(target: str, player):
    t = target.strip().lower()
    if not t:
        return None, "Sir, which device on your network should I scan? Give me its IP address."
    if not _is_private(t):
        return None, ("Sir, I only scan your own network: a private address like 192.168.x.x, or this PC. "
                      "I will not scan anything else.")
    try:
        from core import confirm
    except Exception:
        return None, "Sir, the confirmation screen is not available, so I have not scanned anything."

    def work() -> str:
        return _scan(t)

    def report(result: str) -> None:
        text, _, spoken = result.partition("\n\nSPOKEN: ")
        _present(player, "🛡 HOME GUARD", text, spoken)

    detail = (f"Check about {len(SCAN_PORTS)} common ports on {t}. Only continue if this is a device "
              "you own or are allowed to test.")
    return confirm.request("home_guard_scan", f"Scan {t}", detail, work, report=report), None


# ── security headers of a website ────────────────────────────────────────────

def _check_headers(raw: str):
    url = raw.strip().strip("<>\"' ")
    if not url:
        return None, "Sir, which web address should I check?"
    if "://" not in url:
        url = "https://" + url
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; JarvisGuard/1.0)"})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            headers, final, status = r.headers, r.geturl(), r.status
    except urllib.error.HTTPError as e:
        headers, final, status = e.headers, url, e.code
    except Exception as e:
        return None, f"Sir, I could not reach that address ({type(e).__name__})."
    h = {k.lower(): v for k, v in headers.items()}
    findings = []
    https = final.startswith("https://")
    if not https:
        findings.append(("bad", "The site is not served over HTTPS."))
    if https and "strict-transport-security" not in h:
        findings.append(("warn", "No HSTS header: browsers are not told to always use HTTPS."))
    elif https:
        findings.append(("ok", "HSTS is set."))
    csp = h.get("content-security-policy")
    findings.append(("ok", "A Content-Security-Policy is set.") if csp else
                    ("warn", "No Content-Security-Policy: weaker defence against injected scripts (XSS)."))
    if "x-frame-options" in h or (csp and "frame-ancestors" in csp):
        findings.append(("ok", "Clickjacking protection is set."))
    else:
        findings.append(("warn", "No clickjacking protection (X-Frame-Options or frame-ancestors)."))
    if h.get("x-content-type-options", "").lower() != "nosniff":
        findings.append(("warn", "X-Content-Type-Options: nosniff is missing."))
    if "referrer-policy" not in h:
        findings.append(("info", "No Referrer-Policy: full page addresses may leak to other sites."))
    if "permissions-policy" not in h:
        findings.append(("info", "No Permissions-Policy header."))
    srv = h.get("server", "")
    if re.search(r"\d+\.\d+", srv):
        findings.append(("warn", f"The Server header reveals a version ({srv}); attackers look these up."))
    cookies = headers.get_all("Set-Cookie") or []
    for c in cookies[:5]:
        name = c.split("=", 1)[0]
        low = c.lower()
        missing = [f for f, k in (("Secure", "secure"), ("HttpOnly", "httponly"), ("SameSite", "samesite")) if k not in low]
        if missing:
            findings.append(("warn", f"Cookie '{name}' lacks: {', '.join(missing)}."))
    return _render(f"Home Guard - security headers of {urllib.parse.urlsplit(final).hostname}", findings,
                   f"One normal request (status {status}). Missing headers are weaknesses to fix, not proof of a hack."), None


# ── entry point ──────────────────────────────────────────────────────────────

def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "posture").strip().lower()
        sweep = bool(p.get("sweep"))
        target = str(p.get("target") or "")

        if action == "ports":
            result, err = _check_ports()
        elif action == "wifi":
            result, err = _check_wifi()
        elif action == "devices":
            result, err = _check_devices(sweep)
        elif action == "baseline":
            result, err = _check_devices(sweep, save=True)
        elif action == "scan":
            result, err = _start_scan(target, player)
            if result:                      # the confirmation sentence for the model
                return result
        elif action == "headers":
            result, err = _check_headers(target)
        else:
            result, err = _check_posture()
        if err:
            return err
        text, spoken = result
        _present(player, "🛡 HOME GUARD", text)
        return spoken
    except Exception as e:
        return f"Sir, the security check failed: {e}"
