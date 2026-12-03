"""
Plugin - E.D.I.T.H. (Even Dead, I'm The Hero — Tactical OSINT, Phishing & Link Intelligence).

Strictly inside plugins/ (zero edits to main.py or ui.py).
100% Python 3.13 stdlib (zero extra pip packages).

Capabilities:
  • scan_url     : Unshortens URLs, traces redirect chains, checks SSL & phishing red flags (0-100 Safety Score).
  • domain_recon : DNS/IP resolution, SSL cert expiry/issuer, HTTP security headers audit & TCP latency.
  • port_probe   : Fast concurrent socket probe on common service ports (80, 443, 22, 8080, etc.).
  • ip_trace     : Public IP/Domain tactical geolocation & ISP/ASN lookup.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import re
import socket
import ssl
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

RISKY_TLDS: set[str] = {
    ".tk", ".ml", ".ga", ".cf", ".gq", ".xyz", ".top", ".buzz", ".click", ".zip", ".mov", ".work",
}
SHORTENERS: set[str] = {
    "bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd", "rb.gy", "cutt.ly", "shorturl.at",
}
COMMON_PORTS: list[tuple[int, str]] = [
    (21, "FTP"), (22, "SSH"), (53, "DNS"), (80, "HTTP"),
    (443, "HTTPS"), (3306, "MySQL"), (8080, "Alt-HTTP"), (8443, "Alt-HTTPS"),
]
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) EDITH-Tactical-Recon/1.0"

VOICE_CUE = (
    "[Voice Delivery: Speak as E.D.I.T.H. from Tony Stark's tactical glasses — crisp, calm, "
    "intelligent HUD precision ('Target acquired.', 'Link analysis complete.'). "
    "Match the user's language (English, Hindi, or Hinglish) concisely.]"
)

PLUGIN: dict[str, Any] = {
    "level": "basic",
    "label": "E.D.I.T.H. (OSINT & Link Recon)",
    "summary": "Tactical URL phishing scanner & unshortener (0-100 safety score), domain SSL/headers recon, port probe, and IP trace.",
    "setup": [
        "Save as plugins/edith_recon.py inside plugins/.",
        "Speak naturally: 'EDITH, yeh link safe hai kya scan karo', 'EDITH, github.com ka domain recon karo', or 'EDITH, is IP ko trace karo'.",
    ],
    "name": "edith_recon",
    "description": (
        "E.D.I.T.H. (Tactical OSINT & Web Link Intelligence): scans any URL/short-link for redirects, "
        "SSL validity, and phishing red flags with a 0-100 safety score (action='scan_url'), "
        "runs deep domain recon on DNS, SSL cert, security headers & latency (action='domain_recon'), "
        "probes common service ports on a host (action='port_probe'), "
        "or traces a public IP/domain's ISP, ASN & location (action='ip_trace')."
    ),
    "brief": "URL phishing scanner & unshortener, domain SSL/header recon, port probe, and IP trace.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["scan_url", "domain_recon", "port_probe", "ip_trace"],
                "description": "E.D.I.T.H. tactical intelligence operation.",
            },
            "target": {
                "type": "STRING",
                "description": "URL, domain name (e.g. 'github.com'), or IP address to analyze.",
            },
        },
        "required": ["action", "target"],
    },
}


def _normalize_url(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        return ""
    if not re.match(r"^https?://", s, re.IGNORECASE):
        s = "https://" + s
    return s


def _extract_host(raw: str) -> str:
    s = (raw or "").strip()
    if "://" in s:
        return (urlparse(s).hostname or "").strip().lower()
    return s.split("/")[0].split(":")[0].strip().lower()


def _get_ssl_info(host: str, port: int = 443) -> dict[str, Any]:
    ctx = ssl.create_default_context()
    with socket.create_connection((host, port), timeout=4) as sock:
        with ctx.wrap_socket(sock, server_hostname=host) as ssock:
            cert = ssock.getpeercert() or {}
            issuer_dict = dict(x[0] for x in cert.get("issuer", ()) if x)
            not_after = cert.get("notAfter", "")
            days_left = None
            if not_after:
                try:
                    dt = datetime.strptime(not_after, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
                    days_left = (dt - datetime.now(timezone.utc)).days
                except Exception:
                    pass
            return {
                "valid": True,
                "issuer": issuer_dict.get("organizationName") or issuer_dict.get("commonName") or "Unknown",
                "days_left": days_left,
                "protocol": ssock.version() or "TLS",
            }


class _TraceRedirectHandler(HTTPRedirectHandler):
    def __init__(self) -> None:
        self.chain: list[str] = []

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        self.chain.append(f"{code} -> {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _scan_url(raw_url: str) -> str:
    url = _normalize_url(raw_url)
    if not url:
        return f"E.D.I.T.H.: Scan karne ke liye koi URL ya link do.\n{VOICE_CUE}"

    score = 100
    flags: list[str] = []
    parsed_in = urlparse(url)
    in_host = (parsed_in.hostname or "").lower()

    if in_host in SHORTENERS:
        flags.append(f"Shortened URL ({in_host}) — tracing real destination.")

    tracer = _TraceRedirectHandler()
    opener = build_opener(tracer)
    final_url = url
    status_code = 0

    try:
        req = Request(url, headers={"User-Agent": UA}, method="HEAD")
        with opener.open(req, timeout=6) as resp:
            final_url = resp.geturl()
            status_code = int(getattr(resp, "status", 200))
    except HTTPError as he:
        status_code = int(he.code)
        final_url = he.geturl() or url
    except Exception:
        try:
            req = Request(url, headers={"User-Agent": UA}, method="GET")
            with opener.open(req, timeout=6) as resp:
                final_url = resp.geturl()
                status_code = int(getattr(resp, "status", 200))
        except Exception as exc:
            score -= 30
            flags.append(f"Connection/SSL Warning: {exc}")

    pf = urlparse(final_url)
    host = (pf.hostname or "").lower()

    if pf.scheme != "https":
        score -= 25
        flags.append("NO HTTPS: Unencrypted HTTP connection.")
    if re.match(r"^\d{1,3}(\.\d{1,3}){3}$", host):
        score -= 30
        flags.append("RAW IP URL: Legitimate sites rarely use raw IP addresses.")
    if "xn--" in host:
        score -= 25
        flags.append("PUNYCODE DETECTED: Possible lookalike homograph domain.")
    if any(host.endswith(t) for t in RISKY_TLDS):
        score -= 15
        flags.append(f"High-abuse TLD detected on '{host}'.")
    if host.count(".") >= 4:
        score -= 15
        flags.append("Excessive subdomains (classic phishing pattern).")
    if "@" in final_url:
        score -= 30
        flags.append("URL contains '@' credential-masking trick.")
    if len(tracer.chain) >= 3:
        score -= 10
        flags.append(f"Multi-hop redirect chain ({len(tracer.chain)} hops).")

    ssl_line = "N/A"
    if pf.scheme == "https" and host:
        try:
            si = _get_ssl_info(host)
            ssl_line = f"VALID ({si['protocol']}, Issuer: {si['issuer']}, {si['days_left']}d left)"
        except Exception as exc:
            score -= 35
            ssl_line = f"INVALID/ERROR ({exc})"
            flags.append("SSL certificate failed verification.")

    score = max(0, min(100, score))
    verdict = "SAFE" if score >= 80 else ("CAUTION" if score >= 50 else "DANGEROUS / PHISHING RISK")

    lines = [
        f"[E.D.I.T.H. LINK SCAN :: {score}/100 ({verdict})]",
        f"Input: {url}",
        f"Final Destination: {final_url} (HTTP {status_code or 'N/A'})",
        f"SSL Status: {ssl_line}",
    ]
    if tracer.chain:
        lines.append("Redirects: " + " | ".join(tracer.chain[:4]))
    if flags:
        lines.append("Flags:\n" + "\n".join(f"  ! {f}" for f in flags))
    else:
        lines.append("Flags: None — clean link profile.")
    lines.append(VOICE_CUE)
    return "\n".join(lines)


def _domain_recon(target: str) -> str:
    host = _extract_host(target)
    if not host:
        return f"E.D.I.T.H.: Domain recon ke liye valid domain naam do (e.g. 'github.com').\n{VOICE_CUE}"

    ips: list[str] = []
    try:
        infos = socket.getaddrinfo(host, None)
        ips = sorted({str(i[4][0]) for i in infos})[:6]
    except Exception as exc:
        return f"E.D.I.T.H.: DNS resolution failed for '{host}' ({exc}).\n{VOICE_CUE}"

    rdns = "N/A"
    if ips:
        try:
            rdns = socket.gethostbyaddr(ips[0])[0]
        except Exception:
            pass

    latency_ms = "N/A"
    try:
        t0 = time.perf_counter()
        with socket.create_connection((host, 443), timeout=3):
            latency_ms = f"{int((time.perf_counter() - t0) * 1000)} ms"
    except Exception:
        pass

    ssl_summary = "Unavailable"
    try:
        si = _get_ssl_info(host)
        ssl_summary = f"{si['protocol']} | {si['issuer']} | Expires in {si['days_left']} days"
    except Exception as exc:
        ssl_summary = f"Failed ({exc})"

    sec_headers: list[str] = []
    server_hdr = "Hidden"
    try:
        req = Request(f"https://{host}", headers={"User-Agent": UA}, method="HEAD")
        with urlopen(req, timeout=5) as resp:
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            server_hdr = hdrs.get("server", "Hidden")
            for h in ("strict-transport-security", "content-security-policy", "x-frame-options", "x-content-type-options"):
                sec_headers.append(f"{h.split('-')[0].upper()}:{'ON' if h in hdrs else 'OFF'}")
    except Exception:
        pass

    return (
        f"[E.D.I.T.H. DOMAIN RECON :: {host}]\n"
        f"- IPs: {', '.join(ips)}\n"
        f"- Reverse DNS: {rdns} | TCP Latency: {latency_ms}\n"
        f"- SSL/TLS: {ssl_summary}\n"
        f"- Server: {server_hdr}\n"
        f"- Security Headers: {', '.join(sec_headers) or 'N/A'}\n"
        f"{VOICE_CUE}"
    )


def _port_probe(target: str) -> str:
    host = _extract_host(target)
    if not host:
        return f"E.D.I.T.H.: Port probe ke liye host ya IP do.\n{VOICE_CUE}"

    try:
        ip = socket.gethostbyname(host)
    except Exception as exc:
        return f"E.D.I.T.H.: Host '{host}' resolve nahi hua ({exc}).\n{VOICE_CUE}"

    def _check(item: tuple[int, str]) -> str | None:
        port, svc = item
        try:
            with socket.create_connection((ip, port), timeout=0.6):
                return f"{port}/{svc}"
        except Exception:
            return None

    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(_check, COMMON_PORTS))

    open_ports = [r for r in results if r]
    return (
        f"[E.D.I.T.H. PORT PROBE :: {host} ({ip})]\n"
        f"Checked {len(COMMON_PORTS)} common ports.\n"
        f"Open Ports: {', '.join(open_ports) if open_ports else 'None detected (filtered/closed)'}\n"
        f"{VOICE_CUE}"
    )


def _ip_trace(target: str) -> str:
    host = _extract_host(target)
    if not host:
        return f"E.D.I.T.H.: Trace karne ke liye IP ya domain batao.\n{VOICE_CUE}"

    try:
        ip = socket.gethostbyname(host)
    except Exception as exc:
        return f"E.D.I.T.H.: '{host}' resolve nahi hua ({exc}).\n{VOICE_CUE}"

    try:
        req = Request(
            f"http://ip-api.com/json/{ip}?fields=status,country,regionName,city,isp,org,as,query",
            headers={"User-Agent": UA},
        )
        with urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        if data.get("status") == "success":
            return (
                f"[E.D.I.T.H. TACTICAL IP TRACE :: {ip}]\n"
                f"- Location: {data.get('city')}, {data.get('regionName')}, {data.get('country')}\n"
                f"- ISP / Org: {data.get('isp')} ({data.get('org')})\n"
                f"- ASN: {data.get('as')}\n"
                f"{VOICE_CUE}"
            )
    except Exception:
        pass

    return f"[E.D.I.T.H. IP TRACE :: {ip}]\nResolved IP: {ip} (Geo-API offline/rate-limited).\n{VOICE_CUE}"


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "scan_url").strip().lower()
        target = str(p.get("target") or p.get("url") or p.get("query") or "").strip()

        if action == "scan_url":
            return _scan_url(target)
        if action == "domain_recon":
            return _domain_recon(target)
        if action == "port_probe":
            return _port_probe(target)
        if action == "ip_trace":
            return _ip_trace(target)

        return f"E.D.I.T.H.: Unknown action '{action}'.\n{VOICE_CUE}"
    except Exception as exc:
        return f"E.D.I.T.H. error ({type(exc).__name__}): {exc}"