"""
Plugin - OSINT Scout: "Is this link / site / email safe?" answered the way an
analyst would, from public sources, in a few seconds.

    "Is this link safe?  http://paypa1-secure.xyz/login"
    "Check this website:  sbi-kyc-update.top"
    "Who owns this IP?  8.8.8.8"
    "Is this email real?  alerts@hdfc-bank-secure.com"   (checks the DOMAIN only)
    "Check it deeply"                                    (also touches the site)

WHAT IT LOOKS AT (all public: nothing here needs an account or a key)
  * the link itself: look-alikes of big brands (paypa1, hdfc-secure-login),
    brand names hidden in sub-domains (paypal.com.evil.top), punycode and
    mixed-script tricks, '@' tricks, raw IPs, shorteners, odd endings
  * the domain's AGE from RDAP (new domains are the single best scam signal)
  * DNS over HTTPS (Cloudflare): does it exist, where is it hosted, who owns
    that network (RDAP for the IP), and for an email domain: MX, SPF, DMARC
  * DEEP mode only: the TLS certificate (valid? how new? who issued it?) and the
    redirect chain (HEAD requests only; no page is downloaded or run)

WHAT IT DELIBERATELY DOES NOT DO
  It looks at links, domains, IPs and sender domains. It does not look people
  up: no names, phones, addresses, social profiles, breach lists. Given an
  email address it uses only the part after the @.

HOW TO READ THE ANSWER
  A score and a verdict (LOW / MEDIUM / HIGH) with the reasons behind it. It is a
  set of heuristics, not proof: HIGH means "do not enter anything there", and
  LOW means "nothing obvious", never "guaranteed safe".

PRIVACY - the normal check never connects to the site you are checking. Your
question goes to Cloudflare (DNS) and public RDAP registries; the site never
learns you looked. Only 'deep' mode connects to it (and so reveals your IP), so
use deep on a link you already suspect only if you accept that.

Install: copy this file into plugins/. It uses only the Python standard library.
"""
from __future__ import annotations

import ipaddress
import json
import re
import socket
import ssl
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

PLUGIN = {
    "level": "basic",
    "label": "OSINT Scout",
    "summary": "Checks links, websites, IPs and email sender domains for scam and phishing signs, from public data.",
    "setup": [
        "Say: \"Is this link safe?\" and read or paste the link.",
        "Say: \"Check it deeply\" for a certificate and redirect check (this connects to the site).",
        "Say: \"Is this email real?\" with the sender address (only the domain is checked).",
    ],
    "name": "osint_scout",
    "description": (
        "OSINT Scout: investigates a LINK, WEBSITE, IP ADDRESS or EMAIL SENDER DOMAIN for phishing and scam "
        "signs using public data (domain age, look-alike brands, DNS, hosting, certificate, redirects). Use "
        "for: 'is this link safe', 'is this website a scam', 'check this URL', 'who owns this IP', 'is this "
        "email from a real company'. The user may speak any language; match on meaning. action='url' (the "
        "default) for links and domains, action='ip' for an IP address, action='email' for an email address "
        "or sender domain (only the domain is examined). target = the link, domain, IP or address. deep=true "
        "also checks the TLS certificate and redirects, which CONNECTS to the site: use only when the user "
        "asks for a deep check. NOT for finding information about a person (names, phone numbers, "
        "addresses, social accounts): refuse those. Not for the user's own accounts or files."
    ),
    "brief": "Checks a link, domain, IP or email sender domain for phishing signs from public data; score and reasons.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["url", "ip", "email"], "description": "What to check. Default 'url'."},
            "target": {"type": "STRING", "description": "The link, domain, IP address or email address."},
            "deep": {"type": "BOOLEAN", "description": "Also check certificate and redirects (connects to the site)."},
        },
        "required": ["target"],
    },
}

TIMEOUT = 6
UA = "Mozilla/5.0 (compatible; JarvisScout/1.0)"
_CACHE: dict = {}
_CACHE_TTL = 3600
_lock = threading.Lock()

# brand -> its real registered domains (a match here means "this is the real one")
BRANDS = {
    "google": {"google.com", "google.co.in", "gmail.com", "youtube.com", "goo.gl"},
    "paypal": {"paypal.com", "paypal.me"},
    "amazon": {"amazon.com", "amazon.in", "amazonaws.com", "amazon.co.uk"},
    "flipkart": {"flipkart.com"},
    "paytm": {"paytm.com", "paytmbank.com"},
    "phonepe": {"phonepe.com"},
    "sbi": {"sbi.co.in", "onlinesbi.sbi", "sbicard.com", "sbi.bank.in"},
    "hdfc": {"hdfcbank.com", "hdfc.com", "hdfcsec.com", "hdfclife.com"},
    "icici": {"icicibank.com", "icicidirect.com", "icicilombard.com"},
    "axis": {"axisbank.com"},
    "irctc": {"irctc.co.in"},
    "whatsapp": {"whatsapp.com", "whatsapp.net", "wa.me"},
    "instagram": {"instagram.com"},
    "facebook": {"facebook.com", "fb.com", "fb.me"},
    "microsoft": {"microsoft.com", "live.com", "office.com", "outlook.com", "microsoftonline.com"},
    "apple": {"apple.com", "icloud.com"},
    "netflix": {"netflix.com"},
    "aadhaar": {"uidai.gov.in"},
    "uidai": {"uidai.gov.in"},
    "telegram": {"telegram.org", "t.me"},
    "linkedin": {"linkedin.com"},
    "github": {"github.com", "githubusercontent.com"},
    "swiggy": {"swiggy.com"},
    "zomato": {"zomato.com"},
    "jio": {"jio.com", "ril.com"},
    "airtel": {"airtel.in", "airtel.com"},
}
SHORTENERS = {"bit.ly", "tinyurl.com", "t.co", "cutt.ly", "rb.gy", "is.gd", "goo.gl", "ow.ly", "shorturl.at",
              "tiny.cc", "rebrand.ly", "buff.ly", "s.id", "lnkd.in"}
ODD_TLDS = {"zip", "mov", "top", "xyz", "click", "link", "gq", "tk", "ml", "cf", "ga", "work", "country", "kim",
            "loan", "men", "review", "support", "icu", "cyou", "cfd", "sbs", "rest", "monster"}
BAIT_WORDS = ("login", "signin", "verify", "secure", "update", "kyc", "bank", "otp", "wallet", "reward", "claim",
              "free", "gift", "prize", "refund", "suspend", "unlock", "account", "confirm", "lottery")
SECOND_LEVEL = {"co", "com", "org", "net", "gov", "ac", "edu", "nic", "res", "mil", "bank"}
_LOOKALIKE = str.maketrans({"0": "o", "1": "l", "3": "e", "5": "s", "$": "s", "@": "a", "!": "i", "|": "l"})


# ── small helpers ────────────────────────────────────────────────────────────

def _get_json(url: str, headers: dict | None = None):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read(1_000_000).decode("utf-8", "replace"))


def _doh(name: str, rtype: str):
    """DNS over HTTPS. Returns {'status': int, 'answers': [str]} or None when the lookup itself failed."""
    try:
        q = urllib.parse.urlencode({"name": name, "type": rtype})
        data = _get_json("https://cloudflare-dns.com/dns-query?" + q, {"Accept": "application/dns-json"})
        answers = [str(a.get("data", "")).strip('"') for a in data.get("Answer", []) if a.get("type") in
                   {"A": 1, "AAAA": 28, "MX": 15, "TXT": 16, "NS": 2, "PTR": 12}.values()]
        return {"status": int(data.get("Status", 0)), "answers": answers}
    except Exception:
        return None


def _vcard_name(entity: dict):
    try:
        for item in entity.get("vcardArray", [None, []])[1]:
            if item[0] == "fn":
                return str(item[3])
    except Exception:
        pass
    return None


def _rdap_domain(domain: str):
    try:
        data = _get_json("https://rdap.org/domain/" + urllib.parse.quote(domain))
    except Exception:
        return None
    registered = None
    for ev in data.get("events", []):
        if ev.get("eventAction") == "registration":
            try:
                registered = datetime.fromisoformat(str(ev["eventDate"]).replace("Z", "+00:00"))
            except Exception:
                pass
    registrar = None
    for ent in data.get("entities", []):
        if "registrar" in (ent.get("roles") or []):
            registrar = _vcard_name(ent)
    return {"registered": registered, "registrar": registrar}


def _rdap_ip(ip: str):
    try:
        data = _get_json("https://rdap.org/ip/" + urllib.parse.quote(ip))
    except Exception:
        return None
    owner = None
    for ent in data.get("entities", []):
        owner = owner or _vcard_name(ent)
    return {"name": data.get("name"), "country": data.get("country"), "owner": owner,
            "range": f"{data.get('startAddress', '?')} - {data.get('endAddress', '?')}"}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def _is_local_host(host: str) -> bool:
    if host in ("localhost", "") or host.endswith(".local") or host.endswith(".internal"):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
    except ValueError:
        return False


def _redirect_chain(url: str, limit: int = 6):
    """HEAD requests only, never following a redirect into a private address."""
    opener = urllib.request.build_opener(_NoRedirect)
    chain = [url]
    for _ in range(limit):
        if _is_local_host((urllib.parse.urlsplit(chain[-1]).hostname or "").lower()):
            return chain, None, "redirects into a private or local address (stopped)"
        req = urllib.request.Request(chain[-1], method="HEAD", headers={"User-Agent": UA})
        try:
            with opener.open(req, timeout=TIMEOUT) as r:
                return chain, r.status, None
        except urllib.error.HTTPError as e:
            loc = e.headers.get("Location") if e.code in (301, 302, 303, 307, 308) else None
            if not loc:
                return chain, e.code, None
            chain.append(urllib.parse.urljoin(chain[-1], loc))
        except Exception as e:
            return chain, None, type(e).__name__
    return chain, None, "too many redirects"


def _tls_info(host: str, port: int = 443):
    ctx = ssl.create_default_context()
    try:
        with socket.create_connection((host, port), timeout=TIMEOUT) as s:
            with ctx.wrap_socket(s, server_hostname=host) as ss:
                cert = ss.getpeercert()
        issuer = dict(x[0] for x in cert.get("issuer", ())).get("organizationName", "unknown issuer")
        start = ssl.cert_time_to_seconds(cert["notBefore"])
        end = ssl.cert_time_to_seconds(cert["notAfter"])
        return {"ok": True, "issuer": issuer, "age_days": (time.time() - start) / 86400,
                "days_left": (end - time.time()) / 86400}
    except ssl.SSLCertVerificationError as e:
        return {"ok": False, "error": f"the certificate does not validate ({e.verify_message})"}
    except Exception as e:
        return {"ok": None, "error": f"no TLS connection could be made ({type(e).__name__})"}


def _registered_domain(host: str) -> str:
    labels = host.split(".")
    if len(labels) <= 2:
        return host
    if len(labels) >= 3 and labels[-2] in SECOND_LEVEL and len(labels[-1]) == 2:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def _levenshtein(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _age_days(dt):
    if not dt:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return max(0, (datetime.now(timezone.utc) - dt).days)


# ── the analysis ─────────────────────────────────────────────────────────────

def _brand_findings(host: str, reg: str, add) -> None:
    base = reg.split(".")[0]
    norm = base.translate(_LOOKALIKE).replace("rn", "m").replace("vv", "w")
    other_labels = [l for l in host.split(".")[:-len(reg.split("."))]]
    pieces = set(re.split(r"[-_.]", norm)) | {norm}
    for brand, official in BRANDS.items():
        if reg in official:
            return                      # the real thing
    for brand in BRANDS:
        hit = lambda t: t == brand or (len(brand) >= 4 and brand in t)
        if any(hit(l.translate(_LOOKALIKE)) for l in other_labels):
            add(30, f"The name '{brand}' is used as a sub-domain, but the real owner of this address is '{reg}'.")
            return
        if norm == brand or (len(brand) >= 5 and _levenshtein(norm, brand) == 1):
            add(35, f"'{reg}' is a look-alike of '{brand}' (one character off or swapped).")
            return
        if brand in pieces or (len(brand) >= 5 and brand in norm):
            add(18, f"'{reg}' contains the name '{brand}' but is not one of its real domains.")
            return


def _url_checks(host: str, parts, raw_url: str, add, findings: list) -> str:
    """Pure checks on the link text. Returns the registered domain."""
    if _is_ip(host):
        add(30, "The link uses a raw IP address instead of a name.")
        return host
    reg = _registered_domain(host)
    tld = host.rsplit(".", 1)[-1]
    if parts.scheme == "http":
        add(5, "The link is plain http (no encryption).")
    if parts.username is not None:
        add(25, "The link has a '@' in it: everything before it is decoration, the real site is after it.")
    if any(l.startswith("xn--") for l in host.split(".")):
        try:
            shown = host.encode("ascii").decode("idna")
        except Exception:
            shown = host
        add(20, f"The name uses punycode (shows as '{shown}'), a way to fake letters from other alphabets.")
    elif any(ord(c) > 127 for c in host):
        add(20, "The name contains non-English letters that can pass for English ones.")
    if len(unicodedata.normalize("NFKC", host)) != len(host):
        add(10, "The name uses unusual character forms.")
    if host in SHORTENERS or reg in SHORTENERS:
        add(15, "It is a link shortener: the real destination is hidden (use a deep check to unfold it).")
    if tld in ODD_TLDS:
        add(10, f"'.{tld}' is an ending that scam sites use a lot.")
    extra = len(host.split(".")) - len(reg.split("."))
    if extra >= 3:
        add(10, f"It has {extra} sub-domain levels, which is used to bury the real name.")
    if host.count("-") >= 3:
        add(8, "The name is stuffed with hyphens.")
    text = (host + " " + parts.path).lower()
    bait = sorted({w for w in BAIT_WORDS if w in text})
    if len(bait) >= 2:
        add(10, "Pressure words in the address: " + ", ".join(bait[:5]) + ".")
    _brand_findings(host, reg, add)
    return reg


def _score(findings: list):
    total = max(0, sum(p for p, _ in findings))
    verdict = "HIGH" if total >= 60 else "MEDIUM" if total >= 30 else "LOW"
    return min(total, 100), verdict


def _render(title: str, findings: list, extras: list) -> tuple[str, str]:
    score, verdict = _score(findings)
    ordered = sorted(findings, key=lambda f: -f[0])
    lines = [f"{title}", f"Risk: {verdict}  (score {score}/100)", ""]
    for pts, text in ordered:
        tag = "[!!]" if pts >= 20 else "[! ]" if pts >= 8 else "[i ]"
        lines.append(f"{tag} {text}")
    if extras:
        lines += [""] + extras
    lines += ["", "Heuristics, not proof. LOW means nothing obvious, not guaranteed safe."]
    spoken_reasons = [t for p, t in ordered if p >= 8][:3]
    spoken = f"Risk {verdict}, score {score} out of 100." + (" " + " ".join(spoken_reasons) if spoken_reasons else
                                                              " Nothing obvious stood out.")
    return "\n".join(lines), spoken


def _investigate_url(raw: str, deep: bool):
    url = raw.strip().strip("<>\"' ")
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", url):
        url = "http://" + url
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower().rstrip(".")
    if not host or " " in host:
        return None, "Sir, that does not look like a link or a domain."
    findings: list = []
    extras: list = []
    add = lambda pts, text: findings.append((pts, text))
    reg = _url_checks(host, parts, url, add, findings)
    is_ip = _is_ip(host)

    if _is_local_host(host):
        return None, "Sir, that address is local or private, so there is nothing public to check."

    dns = None
    with ThreadPoolExecutor(max_workers=4) as pool:
        f_dns = None if is_ip else pool.submit(_doh, host, "A")
        f_rdap = None if is_ip else pool.submit(_rdap_domain, reg)
        f_tls = pool.submit(_tls_info, host) if deep and parts.scheme in ("http", "https") else None
        f_chain = pool.submit(_redirect_chain, url) if deep else None
        dns = f_dns.result() if f_dns else {"status": 0, "answers": [host]}
        info = f_rdap.result() if f_rdap else None
        tls = f_tls.result() if f_tls else None
        chain = f_chain.result() if f_chain else None

    if dns is None:
        extras.append("DNS: the lookup failed (no internet?).")
    elif dns["status"] == 3:
        add(0, "This name does not exist (NXDOMAIN), so the link leads nowhere right now.")
    elif not dns["answers"]:
        extras.append("DNS: the name has no address record.")
    else:
        ips = [a for a in dns["answers"] if re.fullmatch(r"[0-9.]+", a)][:3]
        if ips:
            owner = _rdap_ip(ips[0])
            where = f" - hosted by {owner['owner'] or owner['name']} ({owner['country'] or '?'})" if owner else ""
            extras.append(f"Hosting: {', '.join(ips)}{where}")

    if info is None and not is_ip:
        extras.append("Registration: no public record found (some country registries do not publish one).")
    elif info:
        age = _age_days(info["registered"])
        if age is None:
            extras.append("Registration date: not published.")
        elif age < 7:
            add(40, f"The domain was registered {age} day(s) ago.")
        elif age < 30:
            add(30, f"The domain is only {age} days old.")
        elif age < 180:
            add(12, f"The domain is {age} days old (young).")
        elif age > 730:
            add(-10, f"The domain is {age // 365} years old, which counts in its favour.")
        else:
            extras.append(f"Domain age: about {age // 30} months.")
        if info.get("registrar"):
            extras.append(f"Registrar: {info['registrar']}")

    if deep:
        if tls:
            if tls["ok"] is False:
                add(30, "TLS: " + tls["error"] + ".")
            elif tls["ok"] is None:
                extras.append("TLS: " + tls["error"] + ".")
            else:
                extras.append(f"TLS: valid, issued by {tls['issuer']}, {int(tls['age_days'])} day(s) old.")
                if tls["age_days"] < 14:
                    add(10, f"Its certificate is only {int(tls['age_days'])} day(s) old.")
        if chain:
            hops, status, err = chain
            if len(hops) > 1:
                final = (urllib.parse.urlsplit(hops[-1]).hostname or "").lower()
                extras.append(f"Redirects: {len(hops) - 1} hop(s), ending at {final or hops[-1]}"
                              + (f" (status {status})" if status else ""))
                if len(hops) > 4:
                    add(10, f"It bounces through {len(hops) - 1} redirects.")
                if final and _registered_domain(final) != reg:
                    add(10, f"It sends you to a different site: {_registered_domain(final)}.")
                    fin_findings: list = []
                    _brand_findings(final, _registered_domain(final), lambda p, t: fin_findings.append((p, t)))
                    for p, t in fin_findings:
                        add(p, "After the redirect: " + t)
            else:
                extras.append("Redirects: none" + (f" (status {status})" if status else "") +
                              (f", {err}" if err else "") + ".")
    else:
        extras.append("Normal check: the site itself was not contacted. Say 'check it deeply' for certificate and redirects.")
    return _render(f"OSINT Scout - {reg if not is_ip else host}", findings, extras), None


def _investigate_ip(raw: str):
    try:
        ip = ipaddress.ip_address(raw.strip())
    except ValueError:
        return None, "Sir, that is not a valid IP address."
    if _is_local_host(str(ip)):
        return None, "Sir, that is a private or reserved address, so nothing public exists for it."
    extras = []
    info = _rdap_ip(str(ip))
    if info:
        extras.append(f"Network: {info['name'] or '?'} (owner: {info['owner'] or '?'}, country: {info['country'] or '?'})")
        extras.append(f"Range: {info['range']}")
    else:
        extras.append("Registration: no public record could be fetched.")
    if ip.version == 4:
        ptr = _doh(".".join(reversed(str(ip).split("."))) + ".in-addr.arpa", "PTR")
        if ptr and ptr["answers"]:
            extras.append("Reverse name: " + ", ".join(ptr["answers"][:2]))
    text = "\n".join([f"OSINT Scout - {ip}", ""] + extras + ["", "An IP shows who runs the network, not who is using it."])
    spoken = (f"{ip} belongs to {info['owner'] or info['name']} in {info['country'] or 'an unknown country'}."
              if info else f"No public record for {ip}.")
    return (text, spoken), None


def _investigate_email(raw: str):
    s = raw.strip().strip("<>\"' ")
    domain = s.rsplit("@", 1)[-1].lower().strip(".")
    if not re.fullmatch(r"[a-z0-9.-]+\.[a-z0-9-]{2,}", domain):
        return None, "Sir, I need an email address or a sender domain to check."
    findings: list = []
    extras = ["Only the domain after the @ was examined, never the person or the mailbox."]
    add = lambda pts, text: findings.append((pts, text))
    reg = _registered_domain(domain)
    _brand_findings(domain, reg, add)
    if any(l.startswith("xn--") for l in domain.split(".")):
        add(20, "The sender domain uses punycode, a way to fake letters.")
    if domain.rsplit(".", 1)[-1] in ODD_TLDS:
        add(10, f"'.{domain.rsplit('.', 1)[-1]}' is an ending that scam senders use a lot.")
    with ThreadPoolExecutor(max_workers=4) as pool:
        f_mx = pool.submit(_doh, domain, "MX")
        f_spf = pool.submit(_doh, domain, "TXT")
        f_dmarc = pool.submit(_doh, "_dmarc." + domain, "TXT")
        f_rdap = pool.submit(_rdap_domain, reg)
        mx, txt, dmarc, info = f_mx.result(), f_spf.result(), f_dmarc.result(), f_rdap.result()
    if mx is None:
        extras.append("DNS lookups failed (no internet?).")
    else:
        if mx["status"] == 3:
            add(30, "The sender domain does not exist at all.")
        elif not mx["answers"]:
            add(15, "The domain has no mail servers, which is odd for a real sender.")
        spf = [t for t in (txt or {}).get("answers", []) if t.lower().startswith("v=spf1")]
        dm = [t for t in (dmarc or {}).get("answers", []) if t.lower().startswith("v=dmarc1")]
        if mx["status"] != 3:
            if not spf:
                add(10, "No SPF record: anyone can send mail pretending to be this domain.")
            if not dm:
                add(10, "No DMARC record: nothing tells receivers to reject fake mail from this domain.")
            elif "p=none" in dm[0].lower().replace(" ", ""):
                add(5, "DMARC is set to 'none': fake mail is reported but not blocked.")
            else:
                extras.append("DMARC: present and enforcing.")
    if info and info["registered"]:
        age = _age_days(info["registered"])
        if age < 30:
            add(30, f"The sender domain is only {age} days old.")
        elif age < 180:
            add(12, f"The sender domain is {age} days old (young).")
        elif age > 730:
            add(-10, f"The sender domain is {age // 365} years old, which counts in its favour.")
    extras.append("Note: this cannot prove a particular email is genuine; it shows if the SENDING DOMAIN looks trustworthy.")
    return _render(f"OSINT Scout - sender domain {domain}", findings, extras), None


# ── entry point ──────────────────────────────────────────────────────────────

def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        target = str(p.get("target") or "").strip()
        action = str(p.get("action") or "url").strip().lower()
        deep = bool(p.get("deep"))
        if not target:
            return "Sir, which link, website, IP address or email should I check?"
        key = (action, target.lower(), deep)
        with _lock:
            hit = _CACHE.get(key)
        if hit and time.time() - hit[0] < _CACHE_TTL:
            result, err = hit[1], None
        else:
            if action == "ip":
                result, err = _investigate_ip(target)
            elif action == "email":
                result, err = _investigate_email(target)
            else:
                result, err = _investigate_url(target, deep)
            if result:
                with _lock:
                    _CACHE[key] = (time.time(), result)
        if err:
            return err
        text, spoken = result
        if player:
            try:
                player.show_content("🔎 OSINT SCOUT", text)
            except Exception:
                pass
        return spoken
    except Exception as e:
        return f"Sir, the check failed: {e}"
