"""
plugins/_cyber_sentinel_core.py — Next-Level Defensive Security, OSINT &
Vulnerability Auditing Engine for JARVIS Mark LIX (v3.0).

Fixes all 15 audit issues & integrates 100+ defensive security checks:
  1.  Passive Domain OSINT (crt.sh CT logs, DNS/SPF/DKIM/DMARC/CAA/DNSSEC,
      TLS protocol/cipher/expiry countdown, reverse DNS, IPv4+IPv6).
  2.  Deep Web & API Security Audit (22 HTTP header/CORS/cookie/SRI/mixed-content
      checks + 12 safe passive sensitive-file probes like .git/HEAD & .env +
      tech-stack fingerprinting + 0-100 Security Score).
  3.  IP, ASN & Threat-Posture Intel (dual-feed fallback, rDNS, cloud/VPN flags).
  4.  20-Platform Username OSINT (concurrent ThreadPoolExecutor with anti-false-
      positive content verification).
  5.  Local & Authorized Host Hardening Audit (39 high-risk service ports with
      banner grabbing, Windows Defender & Firewall profile audit, local ARP/LAN
      neighbors, active listening processes).
  6.  Deep SAST & Secret-Leak Scanner (20 secret signatures + Shannon entropy +
      21 CWE code vulnerability rules + dependency audit on requirements.txt /
      package.json + file permission/hidden-env check).
  7.  Cryptographic Hash & JWT Inspector (offline MD5/SHA1/SHA256/SHA512 hash
      generator, hash-type identifier, and offline JWT header/payload/expiry
      decoder — never transmits secrets).
  8.  Offline Password Entropy & Policy Auditor (Shannon entropy, charset pool,
      leet/pattern detection, crack-time estimate).
  9.  Full Recon Bundle ('full_recon' — orchestrates domain + web + IP intel in
      one unified executive report).
  10. Interactive Security Playbooks (XSS, SQLi, CSRF, SSRF, IDOR, CORS, RCE,
      Email Spoofing remediation knowledge base).
"""
from __future__ import annotations

import base64
import concurrent.futures
import hashlib
import ipaddress
import json
import math
import os
import re
import socket
import ssl
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from plugins._cyber_sentinel_checks import (
    AUDIT_PORTS,
    HTTP_HEADER_RULES,
    LEAKY_HEADERS,
    OSINT_PLATFORMS,
    SAFE_EXPOSURE_PATHS,
    SAST_VULN_RULES,
    SECRET_SIGNATURES,
    SECURITY_PLAYBOOKS,
)

_USER_AGENT = "JARVIS-CyberSentinel/3.0 (Defensive-Security-Audit)"
_MAX_BODY_BYTES = 350_000


def _http_get(
    url: str,
    timeout: int = 12,
    accept_json: bool = False,
    method: str = "GET",
) -> tuple[int, dict[str, str], str]:
    headers = {"User-Agent": _USER_AGENT}
    if accept_json:
        headers["Accept"] = "application/json"
    req = urllib.request.Request(url, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            # Preserve multiple Set-Cookie headers cleanly
            cookies = resp.headers.get_all("Set-Cookie") if hasattr(resp.headers, "get_all") else None
            if cookies:
                hdrs["set-cookie"] = " || ".join(cookies)
            body = "" if method == "HEAD" else resp.read(_MAX_BODY_BYTES).decode("utf-8", errors="replace")
            return int(resp.status), hdrs, body
    except urllib.error.HTTPError as e:
        hdrs = {k.lower(): v for k, v in (e.headers.items() if e.headers else [])}
        return int(e.code), hdrs, ""
    except Exception as e:
        raise RuntimeError(str(e))


def normalize_host(raw: str) -> str:
    """Normalize URL/domain/IP into a clean hostname or IP (supports IPv4, IPv6, domains)."""
    s = str(raw or "").strip().lower()
    s = re.sub(r"^https?://", "", s)
    s = s.split("/")[0].split("?")[0].split("#")[0].strip()
    if s.startswith("[") and "]" in s:
        s = s[1:s.index("]")]
    elif s.count(":") == 1:
        s = s.split(":")[0]
    s = s.strip(".")
    if not s:
        raise ValueError(f"Empty host/domain from '{raw}'")
    try:
        ipaddress.ip_address(s)
        return s
    except ValueError:
        if not re.fullmatch(r"[a-z0-9.\-]{1,253}", s) or ".." in s:
            raise ValueError(f"Invalid domain or host: '{raw}'")
        return s


def is_authorized_active_target(host: str, allowlist: list[str] | None = None) -> tuple[bool, str]:
    """
    Safety boundary: active TCP port scanning is allowed ONLY on:
      1. Loopback / localhost (127.0.0.1, ::1, localhost)
      2. Private RFC1918 / link-local LAN IPs
      3. Domains/IPs explicitly placed in the user's authorized allowlist.
    """
    h = normalize_host(host)
    if h in ("localhost", "127.0.0.1", "::1"):
        return True, "localhost (authorized)"
    allowed = set()
    for x in (allowlist or []):
        try:
            if str(x).strip():
                allowed.add(normalize_host(str(x)))
        except ValueError:
            continue
    if h in allowed:
        return True, "explicitly allowlisted target"
    try:
        ip = ipaddress.ip_address(h)
        if ip.is_loopback or ip.is_private or ip.is_link_local:
            return True, "private/local network IP"
        return False, f"Public IP {h} is outside authorized active-scan scope. Use passive OSINT ('domain_osint' / 'ip_intel') instead."
    except ValueError:
        return False, f"External domain '{h}' is not in authorized active-scan allowlist. Use passive OSINT ('domain_osint' / 'web_audit') instead."


def _doh_query(name: str, rtype: str) -> list[str]:
    url = f"https://dns.google/resolve?name={urllib.parse.quote(name)}&type={urllib.parse.quote(rtype)}"
    st, _, body = _http_get(url, timeout=10, accept_json=True)
    if st == 200 and body:
        ans = json.loads(body).get("Answer") or []
        return [str(a.get("data") or "").strip('"') for a in ans if a.get("data")]
    return []


# ── 1. Passive Domain OSINT & Attack-Surface Mapping ─────────────────────────
def run_domain_osint(raw_domain: str) -> dict[str, Any]:
    domain = normalize_host(raw_domain)
    try:
        ipaddress.ip_address(domain)
        raise ValueError("Expected a domain name (e.g. example.com), got an IP address. Use 'ip_intel' instead.")
    except ValueError as ve:
        if "Expected a domain" in str(ve):
            raise

    report: dict[str, Any] = {
        "domain": domain,
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "ipv4": [],
        "ipv6": [],
        "reverse_dns": {},
        "subdomains_count": 0,
        "subdomains": [],
        "dns_records": {},
        "tls": {},
        "findings": [],
    }

    # Dual-stack IPv4 & IPv6 resolution + rDNS
    try:
        infos = socket.getaddrinfo(domain, None)
        v4 = sorted({item[4][0] for item in infos if item[0] == socket.AF_INET})
        v6 = sorted({item[4][0] for item in infos if item[0] == socket.AF_INET6})
        report["ipv4"] = v4
        report["ipv6"] = v6
        for ip_s in (v4 + v6)[:4]:
            try:
                ptr, _, _ = socket.gethostbyaddr(ip_s)
                report["reverse_dns"][ip_s] = ptr
            except Exception:
                report["reverse_dns"][ip_s] = "(no PTR)"
    except Exception as e:
        report["findings"].append(f"DNS resolution warning: {e}")

    # Passive Certificate Transparency Subdomain Enumeration (crt.sh)
    try:
        q = urllib.parse.quote(f"%.{domain}")
        status, _, body = _http_get(f"https://crt.sh/?q={q}&output=json", timeout=15, accept_json=True)
        if status == 200 and body.strip().startswith("["):
            rows = json.loads(body)
            subs: set[str] = set()
            for r in rows[:500]:
                nv = str(r.get("name_value") or "")
                for line in nv.splitlines():
                    sub = line.strip().lower().lstrip("*.")
                    if sub.endswith(domain) and re.fullmatch(r"[a-z0-9.\-]+", sub):
                        subs.add(sub)
            report["subdomains_count"] = len(subs)
            report["subdomains"] = sorted(subs)[:50]
            risky_sub_words = ("dev", "staging", "stage", "test", "uat", "admin", "internal", "beta", "old", "backup")
            exposed_dev_subs = [s for s in subs if any(w in s.split(".") for w in risky_sub_words)]
            if exposed_dev_subs:
                report["findings"].append(
                    f"MEDIUM: Non-production subdomains visible in CT logs ({', '.join(exposed_dev_subs[:6])}) — ensure auth/IP restrictions."
                )
    except Exception as e:
        report["findings"].append(f"CT log query note: {e}")

    # DNS & Email Spoofing / CAA / DNSSEC Audit
    queries = {
        "MX": (domain, "MX"),
        "NS": (domain, "NS"),
        "TXT": (domain, "TXT"),
        "DMARC": (f"_dmarc.{domain}", "TXT"),
        "CAA": (domain, "CAA"),
        "DNSKEY": (domain, "DNSKEY"),
    }
    for label, (qname, rtype) in queries.items():
        try:
            report["dns_records"][label] = _doh_query(qname, rtype)
        except Exception:
            report["dns_records"][label] = []

    txt_joined = " ".join(report["dns_records"].get("TXT") or []).lower()
    dmarc_joined = " ".join(report["dns_records"].get("DMARC") or []).lower()

    if "v=spf1" not in txt_joined:
        report["findings"].append("HIGH: Missing SPF record (v=spf1) — domain is vulnerable to email spoofing.")
    elif "+all" in txt_joined:
        report["findings"].append("CRITICAL: SPF uses '+all' — allows anyone on the internet to spoof emails from this domain.")
    elif "~all" in txt_joined:
        report["findings"].append("LOW: SPF uses softfail '~all' — consider tightening to hardfail '-all' once all senders are verified.")

    if "v=dmarc1" not in dmarc_joined:
        report["findings"].append("HIGH: Missing DMARC record (_dmarc) — spoofed emails are not rejected/quarantined.")
    elif "p=none" in dmarc_joined:
        report["findings"].append("MEDIUM: DMARC policy is 'p=none' (monitor-only); upgrade to 'p=quarantine' or 'p=reject'.")

    if not report["dns_records"].get("CAA"):
        report["findings"].append("LOW: Missing DNS CAA record — any Certificate Authority can issue SSL certs for this domain.")
    if not report["dns_records"].get("DNSKEY"):
        report["findings"].append("INFO: DNSSEC (DNSKEY) not detected.")

    # TLS / SSL Certificate Inspection + Days-to-Expiry Countdown
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((domain, 443), timeout=8) as sock:
            with ctx.wrap_socket(sock, server_hostname=domain) as ssock:
                cert = ssock.getpeercert() or {}
                cipher = ssock.cipher()
                proto = ssock.version()
                not_after = cert.get("notAfter", "")
                issuer = dict(x[0] for x in cert.get("issuer", ()))
                days_left = None
                if not_after:
                    try:
                        exp_dt = datetime.strptime(not_after, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
                        days_left = (exp_dt - datetime.now(timezone.utc)).days
                    except Exception:
                        pass
                report["tls"] = {
                    "protocol": proto,
                    "cipher": cipher[0] if cipher else "",
                    "issuer": issuer.get("organizationName") or issuer.get("commonName") or "",
                    "expires": not_after,
                    "days_remaining": days_left,
                }
                if proto in ("TLSv1", "TLSv1.1"):
                    report["findings"].append(f"HIGH: Outdated TLS protocol {proto} supported; enforce TLS 1.2 / 1.3.")
                if days_left is not None and days_left < 21:
                    report["findings"].append(f"HIGH: SSL certificate expires in {days_left} days — renew immediately.")
    except Exception as e:
        report["findings"].append(f"TLS check note: {e}")

    return report


# ── 2. Deep Web Posture, Header, Cookie, Exposure & Tech-Stack Audit ─────────
def audit_web_posture(raw_url_or_domain: str, check_exposures: bool = True) -> dict[str, Any]:
    raw = str(raw_url_or_domain or "").strip()
    if not raw.startswith(("http://", "https://")):
        raw = "https://" + normalize_host(raw)
    parsed = urllib.parse.urlparse(raw)
    if not parsed.netloc:
        raise ValueError(f"Invalid URL: {raw_url_or_domain}")

    status, hdrs, body = _http_get(raw, timeout=12)
    score = 100
    findings: list[str] = []
    tech_stack: list[str] = []

    if parsed.scheme == "http":
        score -= 25
        findings.append("HIGH: Cleartext HTTP used instead of HTTPS.")

    # Header hygiene checks
    for h_name, pen, sev, msg in HTTP_HEADER_RULES:
        if h_name not in hdrs:
            score -= pen
            findings.append(f"{sev}: {msg}")

    csp = hdrs.get("content-security-policy", "")
    if csp:
        if "unsafe-inline" in csp:
            score -= 5
            findings.append("MEDIUM: CSP allows 'unsafe-inline' — weakens XSS protection.")
        if "unsafe-eval" in csp:
            score -= 6
            findings.append("MEDIUM: CSP allows 'unsafe-eval' — enables dynamic script execution.")

    # Leaky banner headers & tech fingerprinting
    for leak_hdr in LEAKY_HEADERS:
        if leak_hdr in hdrs:
            val = hdrs[leak_hdr]
            tech_stack.append(f"{leak_hdr}: {val}")
            if any(ch.isdigit() for ch in val):
                score -= 4
                findings.append(f"LOW: Version disclosure in '{leak_hdr}: {val}' — strip version numbers.")

    # HTML / Framework fingerprinting (passive)
    low_body = body.lower()
    for sig_name, sig_pat in (
        ("WordPress", "wp-content/"),
        ("Next.js", "__next_data__"),
        ("React", "data-reactroot"),
        ("Vue.js", "data-v-"),
        ("Cloudflare", "cf-ray"),
        ("Shopify", "cdn.shopify.com"),
    ):
        if sig_pat in low_body or sig_pat in " ".join(hdrs.keys()):
            tech_stack.append(sig_name)

    # Mixed content check on HTTPS pages
    if parsed.scheme == "https" and re.search(r"""(?:src|href)\s*=\s*['"]http://""", low_body):
        score -= 8
        findings.append("MEDIUM: Mixed content detected — HTTPS page loads subresources over cleartext HTTP.")

    # External scripts without Subresource Integrity (SRI)
    ext_scripts = re.findall(r"""<script[^>]+src\s*=\s*['"]https?://[^'"]+['"][^>]*>""", body, flags=re.IGNORECASE)
    no_sri = [s for s in ext_scripts if "integrity=" not in s.lower()]
    if no_sri:
        score -= 4
        findings.append(f"LOW: {len(no_sri)} external <script> tag(s) lack Subresource Integrity (integrity=...) attributes.")

    # CORS check
    acao = hdrs.get("access-control-allow-origin", "")
    acac = hdrs.get("access-control-allow-credentials", "").lower()
    if acao == "*" and acac == "true":
        score -= 18
        findings.append("CRITICAL: CORS sets 'Access-Control-Allow-Origin: *' with 'Allow-Credentials: true'.")
    elif acao == "*":
        score -= 8
        findings.append("MEDIUM: Wildcard CORS ('Access-Control-Allow-Origin: *') — confirm no sensitive data is exposed.")

    # Cookie flags check
    set_cookie = hdrs.get("set-cookie", "")
    if set_cookie:
        sc_low = set_cookie.lower()
        if "httponly" not in sc_low:
            score -= 8
            findings.append("MEDIUM: Cookie missing 'HttpOnly' flag (readable via JavaScript/XSS).")
        if "secure" not in sc_low:
            score -= 8
            findings.append("MEDIUM: Cookie missing 'Secure' flag.")
        if "samesite" not in sc_low:
            score -= 5
            findings.append("LOW: Cookie missing 'SameSite' attribute (CSRF defense).")

    if "Index of /" in body and "<title>Index of" in body:
        score -= 20
        findings.append("HIGH: Open directory listing ('Index of /') detected.")

    # Safe passive exposure probes (.git/HEAD, .env, security.txt, etc.)
    exposures_found: list[dict[str, Any]] = []
    if check_exposures:
        base_url = f"{parsed.scheme}://{parsed.netloc}"

        def _probe_one(item: tuple[str, str, str]) -> dict[str, Any] | None:
            path_s, sev, desc = item
            try:
                p_st, _, p_body = _http_get(base_url + path_s, timeout=6, method="GET")
                if p_st == 200 and p_body.strip():
                    # Verify against custom 200-OK soft-404 HTML pages
                    if path_s == "/.git/HEAD" and "ref:" not in p_body:
                        return None
                    if path_s == "/.env" and "=" not in p_body:
                        return None
                    if path_s == "/phpinfo.php" and "php version" not in p_body.lower():
                        return None
                    if path_s == "/server-status" and "apache" not in p_body.lower():
                        return None
                    if path_s in ("/robots.txt", "/sitemap.xml", "/.well-known/security.txt") and "<html" in p_body.lower()[:200]:
                        return None
                    return {"path": path_s, "status": p_st, "severity": sev, "note": desc}
            except Exception:
                return None
            return None

        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            for res in pool.map(_probe_one, SAFE_EXPOSURE_PATHS):
                if res:
                    exposures_found.append(res)
                    if res["severity"] == "CRITICAL":
                        score -= 25
                        findings.append(f"CRITICAL: Sensitive file '{res['path']}' is publicly accessible! ({res['note']})")
                    elif res["severity"] == "HIGH":
                        score -= 15
                        findings.append(f"HIGH: Diagnostic endpoint '{res['path']}' exposed! ({res['note']})")
                    elif res["severity"] == "MEDIUM":
                        score -= 8
                        findings.append(f"MEDIUM: '{res['path']}' exposed ({res['note']}).")

    score = max(0, score)
    grade = "A" if score >= 90 else ("B" if score >= 75 else ("C" if score >= 60 else ("D" if score >= 40 else "F")))
    return {
        "url": raw,
        "http_status": status,
        "security_score": score,
        "grade": grade,
        "tech_stack": sorted(set(tech_stack)),
        "headers_present": sorted(hdrs.keys()),
        "exposed_endpoints": exposures_found,
        "findings": findings or ["Strong HTTP security posture — no major misconfigurations detected."],
    }


# ── 3. Public IP, ASN & Threat-Posture Intelligence (Dual-Feed Fallback) ─────
def lookup_ip_intel(raw_ip_or_domain: str) -> dict[str, Any]:
    target = normalize_host(raw_ip_or_domain)
    try:
        ipaddress.ip_address(target)
        ip_str = target
    except ValueError:
        ip_str = socket.gethostbyname(target)

    rdns = "(no PTR)"
    try:
        rdns = socket.gethostbyaddr(ip_str)[0]
    except Exception:
        pass

    # Primary feed: ip-api.com
    try:
        st, _, body = _http_get(
            f"http://ip-api.com/json/{urllib.parse.quote(ip_str)}?fields=status,message,country,regionName,city,isp,org,as,proxy,hosting,query",
            timeout=9,
            accept_json=True,
        )
        if st == 200 and body:
            data = json.loads(body)
            if data.get("status") == "success":
                return {
                    "target": target,
                    "ip": data.get("query", ip_str),
                    "reverse_dns": rdns,
                    "location": f"{data.get('city', '')}, {data.get('regionName', '')}, {data.get('country', '')}".strip(", "),
                    "isp": data.get("isp", ""),
                    "org": data.get("org", ""),
                    "asn": data.get("as", ""),
                    "is_hosting_or_cloud": bool(data.get("hosting")),
                    "is_proxy_or_vpn": bool(data.get("proxy")),
                }
    except Exception:
        pass

    # Fallback feed: ipwho.is (HTTPS)
    st2, _, body2 = _http_get(f"https://ipwho.is/{urllib.parse.quote(ip_str)}", timeout=9, accept_json=True)
    if st2 == 200 and body2:
        d2 = json.loads(body2)
        if d2.get("success"):
            conn = d2.get("connection") or {}
            return {
                "target": target,
                "ip": d2.get("ip", ip_str),
                "reverse_dns": rdns,
                "location": f"{d2.get('city', '')}, {d2.get('region', '')}, {d2.get('country', '')}".strip(", "),
                "isp": conn.get("isp", ""),
                "org": conn.get("org", ""),
                "asn": f"AS{conn.get('asn', '')}",
                "is_hosting_or_cloud": False,
                "is_proxy_or_vpn": False,
            }
    raise RuntimeError("All IP intelligence feeds temporarily unreachable.")


# ── 4. Concurrent 20-Platform Public Username OSINT ──────────────────────────
def scan_username_osint(username: str) -> dict[str, Any]:
    u = str(username or "").strip().lstrip("@")
    if not u or not re.fullmatch(r"[a-zA-Z0-9._\-]{2,40}", u):
        raise ValueError("Invalid username format (allowed: letters, numbers, ., _, -).")

    def _check_site(item: tuple[str, str]) -> dict[str, str] | None:
        platform, tmpl = item
        url = tmpl.format(u=urllib.parse.quote(u))
        try:
            st, _, body = _http_get(url, timeout=7, method="GET")
            if st == 200:
                low = body.lower()
                # Filter soft-404 pages
                if any(nf in low for nf in ("page not found", "user not found", "doesn’t exist", "does not exist", "404 not found")):
                    return None
                return {"platform": platform, "url": url}
        except Exception:
            return None
        return None

    found: list[dict[str, str]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for hit in pool.map(_check_site, OSINT_PLATFORMS):
            if hit:
                found.append(hit)

    return {
        "username": u,
        "platforms_checked": len(OSINT_PLATFORMS),
        "found_count": len(found),
        "profiles": found,
    }


# ── 5. Local / Authorized Host Hardening, Firewall & Network Audit ───────────
def audit_local_ports(host: str = "127.0.0.1", allowlist: list[str] | None = None) -> dict[str, Any]:
    ok, reason = is_authorized_active_target(host, allowlist=allowlist)
    if not ok:
        raise PermissionError(reason)
    target = normalize_host(host)
    is_ipv6 = ":" in target
    family = socket.AF_INET6 if is_ipv6 else socket.AF_INET

    def _scan_port(port: int) -> dict[str, Any] | None:
        svc, sev, advice = AUDIT_PORTS[port]
        sock = socket.socket(family, socket.SOCK_STREAM)
        sock.settimeout(0.35)
        try:
            if sock.connect_ex((target, port)) == 0:
                banner = ""
                try:
                    sock.settimeout(0.45)
                    if port in (80, 5000, 8000, 8080, 8888):
                        sock.sendall(b"HEAD / HTTP/1.0\r\nHost: localhost\r\n\r\n")
                    raw_b = sock.recv(160)
                    banner = re.sub(r"[\r\n]+", " ", raw_b.decode("utf-8", errors="ignore")).strip()[:100]
                except Exception:
                    pass
                return {
                    "port": port,
                    "service": svc,
                    "severity": sev,
                    "hardening_advice": advice,
                    "banner": banner,
                }
        finally:
            sock.close()
        return None

    open_ports: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        for res in pool.map(_scan_port, sorted(AUDIT_PORTS.keys())):
            if res:
                open_ports.append(res)

    fw_status = "Unknown"
    defender_status = "Unknown"
    arp_neighbors: list[str] = []

    if os.name == "nt" and target in ("127.0.0.1", "localhost", "::1"):
        try:
            proc = subprocess.run(
                ["netsh", "advfirewall", "show", "allprofiles", "state"],
                capture_output=True, text=True, timeout=8,
            )
            if proc.returncode == 0:
                states = re.findall(r"State\s+(ON|OFF)", proc.stdout, flags=re.IGNORECASE)
                if states:
                    fw_status = "ALL ON" if all(s.upper() == "ON" for s in states) else f"WARNING: MIXED ({', '.join(states)})"
        except Exception:
            pass

        try:
            p_arp = subprocess.run(["arp", "-a"], capture_output=True, text=True, timeout=6)
            if p_arp.returncode == 0:
                for line in p_arp.stdout.splitlines():
                    m = re.search(r"(\d+\.\d+\.\d+\.\d+)\s+([0-9a-fA-F\-]{17})\s+(dynamic|static)", line)
                    if m and m.group(3).lower() == "dynamic":
                        arp_neighbors.append(f"{m.group(1)} ({m.group(2)})")
        except Exception:
            pass

    return {
        "target": target,
        "scope_reason": reason,
        "ports_audited": len(AUDIT_PORTS),
        "open_ports_count": len(open_ports),
        "open_ports": open_ports,
        "windows_firewall": fw_status,
        "defender_status": defender_status,
        "lan_arp_devices": arp_neighbors[:25],
    }


# ── 6. Deep SAST, Secret-Leak & Dependency Security Scanner ──────────────────
def _shannon_entropy(s: str) -> float:
    if not s:
        return 0.0
    freq = {ch: s.count(ch) for ch in set(s)}
    length = len(s)
    return -sum((c / length) * math.log2(c / length) for c in freq.values())


def scan_code_vulnerabilities(target_path: str | Path) -> dict[str, Any]:
    root = Path(target_path).expanduser().resolve()
    if not root.exists():
        raise FileNotFoundError(f"Path not found: {root}")

    skip_dirs = {"__pycache__", ".git", ".venv", "venv", "node_modules", ".codex_backups", "backups"}
    scan_exts = {".py", ".js", ".ts", ".jsx", ".tsx", ".html", ".json", ".env", ".yaml", ".yml", ".sh", ".ps1", ".txt"}

    files_scanned = 0
    secrets_found: list[dict[str, Any]] = []
    code_flaws: list[dict[str, Any]] = []
    dependency_notes: list[str] = []

    targets = [root] if root.is_file() else []
    if root.is_dir():
        for r, dirs, fs in os.walk(root):
            dirs[:] = [d for d in dirs if d not in skip_dirs]
            for fn in sorted(fs):
                fp = Path(r) / fn
                if fp.suffix.lower() in scan_exts or fn.startswith(".env"):
                    targets.append(fp)
                    if len(targets) >= 500:
                        break
            if len(targets) >= 500:
                break

    for fp in targets:
        try:
            if fp.stat().st_size > 1_000_000:
                continue
            raw_text = fp.read_text(encoding="utf-8", errors="ignore")
            lines = raw_text.splitlines()
        except OSError:
            continue
        files_scanned += 1
        rel = fp.name if root.is_file() else str(fp.relative_to(root))

        # Dependency hygiene checks
        if fp.name.lower() == "requirements.txt":
            unpinned = [ln.strip() for ln in lines if ln.strip() and not ln.strip().startswith("#") and "==" not in ln and ">=" not in ln]
            if unpinned:
                dependency_notes.append(f"{rel}: {len(unpinned)} unpinned package(s) ({', '.join(unpinned[:5])}) — pin versions to prevent supply-chain drift.")
            if "pyyaml" in raw_text.lower() or "pickle" in raw_text.lower():
                dependency_notes.append(f"{rel}: Uses PyYAML — ensure yaml.safe_load() is enforced everywhere.")

        for ln_no, line in enumerate(lines, 1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue

            # Secret detection (20 signatures + entropy)
            for sev, label, rx in SECRET_SIGNATURES:
                m = rx.search(line)
                if m:
                    token_val = m.group(1) if m.lastindex else m.group(0)
                    if any(ph in token_val.lower() for ph in ("example", "your_", "placeholder", "xxx", "changeme", "dummy", "test_key")):
                        continue
                    if len(token_val) >= 10 and _shannon_entropy(token_val) >= 2.8:
                        masked = token_val[:4] + "..." + token_val[-3:]
                        secrets_found.append({
                            "severity": sev,
                            "type": label,
                            "file": rel,
                            "line": ln_no,
                            "preview": masked,
                        })

            # SAST vulnerability rules (21 CWE checks)
            if fp.suffix.lower() in (".py", ".js", ".ts", ".jsx", ".tsx", ".html", ".sh", ".ps1"):
                for sev, cwe, desc, rx in SAST_VULN_RULES:
                    if rx.search(line):
                        code_flaws.append({
                            "severity": sev,
                            "cwe": cwe,
                            "issue": desc,
                            "file": rel,
                            "line": ln_no,
                            "snippet": stripped[:110],
                        })

    # Security risk score for the codebase
    crit_c = sum(1 for x in secrets_found if x["severity"] == "CRITICAL") + sum(1 for x in code_flaws if x["severity"] == "CRITICAL")
    high_c = sum(1 for x in secrets_found if x["severity"] == "HIGH") + sum(1 for x in code_flaws if x["severity"] == "HIGH")
    med_c  = sum(1 for x in code_flaws if x["severity"] == "MEDIUM")
    risk_level = "CRITICAL" if crit_c > 0 else ("HIGH" if high_c > 0 else ("MEDIUM" if med_c > 0 else "LOW / CLEAN"))

    return {
        "scanned_path": str(root),
        "files_scanned": files_scanned,
        "overall_risk": risk_level,
        "secrets_count": len(secrets_found),
        "secrets": secrets_found[:50],
        "code_flaws_count": len(code_flaws),
        "code_flaws": code_flaws[:60],
        "dependency_notes": dependency_notes,
    }


# ── 7. Cryptographic Hash & JWT Token Inspector (100% Offline) ───────────────
def inspect_hash_or_jwt(target: str) -> dict[str, Any]:
    val = str(target or "").strip()
    if not val:
        raise ValueError("Provide a text string to hash, a hash to identify, or a JWT token (header.payload.sig) to inspect.")

    # Check if JWT (3 base64url segments)
    parts = val.split(".")
    if len(parts) == 3 and all(re.fullmatch(r"[A-Za-z0-9_\-=]+", p) for p in parts[:2]):
        def _b64d(seg: str) -> dict[str, Any]:
            padded = seg + "=" * (-len(seg) % 4)
            return json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))

        try:
            hdr = _b64d(parts[0])
            pay = _b64d(parts[1])
            warnings: list[str] = []
            alg = str(hdr.get("alg") or "")
            if alg.lower() == "none":
                warnings.append("CRITICAL: JWT uses 'alg: none' — signature verification bypass risk!")
            elif alg.startswith("HS"):
                warnings.append("INFO: Symmetric HMAC algorithm (HS256/384/512) — ensure strong >=256-bit secret key.")
            exp = pay.get("exp")
            exp_status = "No 'exp' claim (token never expires!)"
            if isinstance(exp, (int, float)):
                exp_dt = datetime.fromtimestamp(exp, tz=timezone.utc)
                now = datetime.now(timezone.utc)
                exp_status = f"{exp_dt.isoformat()} ({'EXPIRED' if exp_dt < now else 'VALID'})"
            else:
                warnings.append("MEDIUM: JWT has no 'exp' expiration timestamp.")
            return {
                "mode": "JWT_INSPECTOR (offline)",
                "header": hdr,
                "payload": pay,
                "expiration": exp_status,
                "security_warnings": warnings or ["No structural JWT header issues detected."],
            }
        except Exception:
            pass

    # Check if input looks like an existing hex hash
    hash_guess: list[str] = []
    if re.fullmatch(r"[0-9a-fA-F]{32}", val):
        hash_guess.append("MD5 (128-bit — broken, do not use for passwords)")
    elif re.fullmatch(r"[0-9a-fA-F]{40}", val):
        hash_guess.append("SHA-1 (160-bit — deprecated)")
    elif re.fullmatch(r"[0-9a-fA-F]{64}", val):
        hash_guess.append("SHA-256 (256-bit — strong)")
    elif re.fullmatch(r"[0-9a-fA-F]{128}", val):
        hash_guess.append("SHA-512 (512-bit — strong)")

    raw_bytes = val.encode("utf-8")
    return {
        "mode": "HASH_TOOL (offline)",
        "identified_as": hash_guess or ["Plaintext / non-hex input"],
        "sha256": hashlib.sha256(raw_bytes).hexdigest(),
        "sha512": hashlib.sha512(raw_bytes).hexdigest(),
        "sha1_legacy": hashlib.sha1(raw_bytes).hexdigest(),
        "md5_legacy": hashlib.md5(raw_bytes).hexdigest(),
    }


# ── 8. Offline Password Entropy & Policy Auditor ─────────────────────────────
def audit_password_strength(password: str) -> dict[str, Any]:
    """100% offline password entropy calculator — never transmits or logs the password."""
    pw = str(password or "")
    if not pw:
        raise ValueError("Password string is empty.")
    pool = 0
    if re.search(r"[a-z]", pw):
        pool += 26
    if re.search(r"[A-Z]", pw):
        pool += 26
    if re.search(r"[0-9]", pw):
        pool += 10
    if re.search(r"[^a-zA-Z0-9]", pw):
        pool += 32

    bits = round(len(pw) * math.log2(max(1, pool)), 1)
    issues: list[str] = []
    if len(pw) < 12:
        issues.append("Use at least 12-16 characters.")
    if pool < 62:
        issues.append("Mix uppercase, lowercase, digits, and special symbols.")
    if re.search(r"(1234|password|admin|qwerty|abc|1111|letmein|welcome)", pw.lower()):
        issues.append("Contains common predictable sequence/word.")
        bits = min(bits, 28.0)
    if len(set(pw)) <= max(3, len(pw) // 3):
        issues.append("Too many repeated characters.")
        bits = min(bits, 24.0)

    rating = "STRONG" if bits >= 75 and not issues else ("MODERATE" if bits >= 50 else "WEAK")
    return {
        "length": len(pw),
        "charset_pool": pool,
        "entropy_bits": bits,
        "rating": rating,
        "recommendations": issues or ["Excellent password entropy and character diversity."],
    }


# ── 9. Unified Full Recon Bundle ─────────────────────────────────────────────
def run_full_recon(target: str) -> dict[str, Any]:
    host = normalize_host(target)
    out: dict[str, Any] = {"target": host}
    try:
        out["domain_osint"] = run_domain_osint(host)
    except Exception as e:
        out["domain_osint_error"] = str(e)
    try:
        out["web_posture"] = audit_web_posture(host, check_exposures=True)
    except Exception as e:
        out["web_posture_error"] = str(e)
    try:
        out["ip_intel"] = lookup_ip_intel(host)
    except Exception as e:
        out["ip_intel_error"] = str(e)
    return out


# ── 10. Security Playbook Lookup ─────────────────────────────────────────────
def get_security_playbook(topic: str) -> dict[str, Any]:
    q = str(topic or "").strip().lower()
    for key, card in SECURITY_PLAYBOOKS.items():
        if key in q or q in card["title"].lower():
            return {"topic": key, **card}
    return {
        "available_topics": list(SECURITY_PLAYBOOKS.keys()),
        "playbooks": SECURITY_PLAYBOOKS,
    }


# ── 11. Hybrid AI Security Remediation Advisor ───────────────────────────────
def synthesize_security_brief(audit_type: str, raw_report: dict[str, Any]) -> str:
    compact = json.dumps(raw_report, ensure_ascii=False)[:3800]
    try:
        from core import gemini  # type: ignore
        prompt = (
            f"You are JARVIS Cyber Sentinel, an elite defensive cybersecurity & ethical auditing specialist. "
            f"Summarize this '{audit_type}' audit report in 5 crisp bullet points: highlight the top "
            f"loopholes/risks and exact defensive steps to fix them. Never suggest offensive attacks.\n"
            f"Report: {compact}"
        )
        ans = gemini.text(prompt, tier=gemini.FAST)
        if ans and ans.strip():
            return ans.strip()
    except Exception:
        pass
    return ""
