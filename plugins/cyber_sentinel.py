"""
Plugin — JARVIS Cyber Sentinel v3.0 (Next-Level Defensive Cybersecurity, OSINT,
Vulnerability Auditing & Hardening Specialist).

Built strictly following AGENTS.md:
  • Never imports or touches PyQt6 / Qt widgets.
  • Returns immediately from `run()` and executes network/disk scans on a
    background `threading.Thread`, delivering full reports via thread-safe
    `player.write_log()` and `player.show_content()`.
  • Strictly defensive & ethically bounded:
      - Passive OSINT (`domain_osint`, `web_audit`, `ip_intel`, `username_osint`, `full_recon`)
      - Authorized local/LAN/allowlisted port & firewall hardening (`local_port_audit`)
      - Deep SAST CWE vulnerability, dependency & secret-leak scanner (`code_audit`)
      - Offline cryptographic hash & JWT security inspector (`hash_jwt_audit`)
      - Offline password entropy & policy auditor (`password_audit`)
      - Interactive defensive remediation playbooks (`security_playbook`)
"""
from __future__ import annotations

import json
import threading

from memory.config_manager import get_plugin_config
from plugins._cyber_sentinel_core import (
    audit_local_ports,
    audit_password_strength,
    audit_web_posture,
    get_security_playbook,
    inspect_hash_or_jwt,
    lookup_ip_intel,
    run_domain_osint,
    run_full_recon,
    scan_code_vulnerabilities,
    scan_username_osint,
    synthesize_security_brief,
)

_NS = "cyber_sentinel"

PLUGIN = {
    "level": "advanced",
    "label": "Cyber Sentinel",
    "summary": (
        "Next-level defensive cybersecurity & OSINT specialist: passive domain/DNS/CAA/DNSSEC/TLS recon, "
        "web header/CSP/CORS/cookie & sensitive-file exposure audit, IP/ASN & 20-site username OSINT, "
        "39-port local hardening & firewall audit, 41-rule SAST code/secret scanner, JWT/hash inspector, "
        "and defensive remediation playbooks."
    ),
    "setup": [
        "Works out-of-the-box with zero extra API keys (Certificate Transparency, DNS-over-HTTPS, SAST & offline crypto tools).",
        "Optional: add comma-separated authorized domains/IPs under 'authorized_targets' in plugin settings for active port checks on your own lab hosts.",
        "Say: 'Run full recon on example.com', 'Audit security headers of https://example.com', 'Run local port audit', or 'Scan my project folder for vulnerabilities'.",
    ],
    "name": "cyber_sentinel",
    "description": (
        "Performs defensive cybersecurity audits, passive OSINT reconnaissance, and "
        "loophole detection for authorized security hardening. Actions: "
        "'full_recon' (combined domain OSINT + web posture + IP/ASN intel), "
        "'domain_osint' (crt.sh subdomains, SPF/DMARC/CAA/DNSSEC, TLS & expiry countdown), "
        "'web_audit' (HTTP headers, CSP/HSTS/CORS/cookies, SRI, tech stack, safe .git/.env exposure probes & 0-100 grade), "
        "'ip_intel' (IP geolocation, rDNS, ISP, ASN, hosting/VPN flags), "
        "'username_osint' (concurrent 20-platform public developer/social profile scan), "
        "'local_port_audit' (39 high-risk ports, service banners, Windows Firewall & LAN ARP check on localhost/LAN/allowlisted targets), "
        "'code_audit' (41-rule SAST CWE vulnerability, dependency & leaked API key scanner), "
        "'hash_jwt_audit' (offline JWT header/payload/expiry inspector & SHA-256/512 hash tool), "
        "'password_audit' (offline password entropy & strength check), "
        "'security_playbook' (defensive remediation guide for xss, sqli, csrf, ssrf, idor, cors, rce, spoofing). "
        "Strictly defensive; never performs exploitation or brute-force attacks."
    ),
    "brief": (
        "Defensive cybersecurity & OSINT specialist: full recon, web/DNS/TLS loopholes, 20-site username OSINT, "
        "local port hardening, 41-rule code/secret SAST scanner, JWT/hash & password audits."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "Defensive security audit or OSINT operation to execute.",
                "enum": [
                    "full_recon",
                    "domain_osint",
                    "web_audit",
                    "ip_intel",
                    "username_osint",
                    "local_port_audit",
                    "code_audit",
                    "hash_jwt_audit",
                    "password_audit",
                    "security_playbook",
                ],
            },
            "target": {
                "type": "STRING",
                "description": (
                    "Domain, URL, IP address, username, local folder path (for code_audit), "
                    "JWT/hash/text (for hash_jwt_audit), password (for password_audit), "
                    "or vulnerability topic (for security_playbook)."
                ),
            },
            "ai_summary": {
                "type": "BOOLEAN",
                "description": "Generate an AI executive remediation summary alongside technical findings (default true).",
            },
        },
        "required": ["action", "target"],
    },
}

PLUGIN_SETTINGS = {
    "namespace": _NS,
    "title": "🛡️  CYBER SENTINEL v3.0 (DEFENSIVE OSINT & SAST)",
    "fields": [
        {
            "key": "authorized_targets",
            "label": "Authorized Active-Scan Targets (comma-separated)",
            "placeholder": "127.0.0.1, 192.168.1.1 (localhost & private LAN allowed by default)",
            "secret": False,
        },
    ],
}


def _as_bool(val, default: bool = True) -> bool:
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() in ("true", "1", "yes", "y", "on")


def _safe_log(player, text: str) -> None:
    if player is None:
        return
    try:
        player.write_log(f"JARVIS: {text}")
    except Exception:
        pass


def _safe_show(player, title: str, text: str) -> None:
    if player is None:
        return
    try:
        player.show_content(title, text)
    except Exception:
        pass


def _get_allowlist() -> list[str]:
    try:
        cfg = get_plugin_config(_NS) or {}
        raw = str(cfg.get("authorized_targets") or "")
        return [x.strip() for x in raw.split(",") if x.strip()]
    except Exception:
        return []


def _format_report(action: str, data: dict, ai_brief: str) -> str:
    lines = [f"=== CYBER SENTINEL v3.0 REPORT [{action.upper()}] ===\n"]
    if ai_brief:
        lines.append("EXECUTIVE REMEDIATION BRIEF:")
        lines.append(ai_brief)
        lines.append("\n" + "-" * 52 + "\n")
    lines.append("TECHNICAL FINDINGS:")
    lines.append(json.dumps(data, indent=2, ensure_ascii=False))
    return "\n".join(lines)


def _worker(action: str, target: str, use_ai: bool, player) -> None:
    try:
        _safe_log(player, f"Cyber Sentinel executing '{action}'...")
        if action == "full_recon":
            data = run_full_recon(target)
        elif action == "domain_osint":
            data = run_domain_osint(target)
        elif action == "web_audit":
            data = audit_web_posture(target, check_exposures=True)
        elif action == "ip_intel":
            data = lookup_ip_intel(target)
        elif action == "username_osint":
            data = scan_username_osint(target)
        elif action == "local_port_audit":
            data = audit_local_ports(target or "127.0.0.1", allowlist=_get_allowlist())
        elif action == "code_audit":
            data = scan_code_vulnerabilities(target)
        else:
            raise ValueError(f"Unsupported background action: {action}")

        ai_brief = synthesize_security_brief(action, data) if use_ai else ""
        full_text = _format_report(action, data, ai_brief)

        _safe_log(player, f"Cyber Sentinel '{action}' complete. Full report displayed in panel.")
        _safe_show(player, f"CYBER SENTINEL — {action.upper()}", full_text)
    except Exception as e:
        err = f"Cyber Sentinel ({action}) notice: {e}"
        _safe_log(player, err)
        _safe_show(player, "CYBER SENTINEL — NOTICE", err)


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        action = str(parameters.get("action") or "").strip().lower()
        target = str(parameters.get("target") or "").strip()
        use_ai = _as_bool(parameters.get("ai_summary"), True)

        valid = {
            "full_recon", "domain_osint", "web_audit", "ip_intel",
            "username_osint", "local_port_audit", "code_audit",
            "hash_jwt_audit", "password_audit", "security_playbook",
        }
        if action not in valid:
            return f"Unknown cyber_sentinel action '{action}'. Supported: {', '.join(sorted(valid))}."

        if not target and action == "local_port_audit":
            target = "127.0.0.1"
        if not target and action == "security_playbook":
            target = "all"
        if not target:
            return f"Please specify a target for {action}."

        # Instant offline actions (never transmit sensitive values)
        if action == "password_audit":
            res = audit_password_strength(target)
            msg = (
                f"Password Rating: {res['rating']} ({res['entropy_bits']} bits entropy, length {res['length']}). "
                + " ".join(res["recommendations"])
            )
            _safe_log(player, f"Password audit complete: {res['rating']} ({res['entropy_bits']} bits).")
            _safe_show(player, "CYBER SENTINEL — PASSWORD AUDIT", json.dumps(res, indent=2))
            return msg

        if action == "hash_jwt_audit":
            res = inspect_hash_or_jwt(target)
            _safe_log(player, f"Offline {res['mode']} complete.")
            _safe_show(player, f"CYBER SENTINEL — {res['mode']}", json.dumps(res, indent=2, ensure_ascii=False))
            if res["mode"].startswith("JWT"):
                return f"JWT inspected ({res['expiration']}). Warnings: {'; '.join(res['security_warnings'])}"
            return f"Hash computed (SHA-256: {res['sha256'][:16]}...). Full hashes shown in panel."

        if action == "security_playbook":
            res = get_security_playbook(target)
            _safe_log(player, f"Loaded security remediation playbook for '{target}'.")
            _safe_show(player, "CYBER SENTINEL — REMEDIATION PLAYBOOK", json.dumps(res, indent=2, ensure_ascii=False))
            if "title" in res:
                return f"{res['title']}: {res['fix']}"
            return f"Available security playbooks: {', '.join(res['available_topics'])}."

        t = threading.Thread(
            target=_worker,
            args=(action, target, use_ai, player),
            name=f"jarvis-cyber-{action}",
            daemon=True,
        )
        t.start()

        label_target = "local system" if action == "local_port_audit" and target in ("127.0.0.1", "localhost", "::1") else target
        start_msg = f"Running defensive {action} on {label_target} in the background. Full report will appear in the panel."
        _safe_log(player, start_msg)
        return start_msg

    except Exception as e:
        return f"Cyber Sentinel error: {e}"
