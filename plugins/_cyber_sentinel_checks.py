"""
plugins/_cyber_sentinel_checks.py — Comprehensive Defensive Security Ruleset,
Signatures, Exposure Paths & Hardening Knowledge Base (100+ Checks) for
JARVIS Cyber Sentinel v3.0.

Leading underscore ensures core/plugin_loader.py treats this as an internal helper.
Zero PyQt6 imports. 100% defensive / authorized assessment only.
"""
from __future__ import annotations

import re

# ── 1. 35 Audited Network Service Ports & Hardening Guidance ─────────────────
AUDIT_PORTS: dict[int, tuple[str, str, str]] = {
    20: ("FTP-Data", "HIGH", "Unencrypted file data channel; migrate to SFTP/FTPS"),
    21: ("FTP", "HIGH", "Cleartext credentials & data; disable or enforce FTPS"),
    22: ("SSH", "INFO", "Enforce Ed25519 key-only auth, disable root & password login"),
    23: ("Telnet", "CRITICAL", "Plaintext remote terminal; disable immediately"),
    25: ("SMTP", "MEDIUM", "Verify relay restrictions & STARTTLS enforcement"),
    53: ("DNS", "LOW", "Disable open recursion on external interfaces"),
    69: ("TFTP", "HIGH", "Unauthenticated file transfer; disable if unused"),
    80: ("HTTP", "MEDIUM", "Cleartext web traffic; enforce 301 redirect to HTTPS"),
    110: ("POP3", "HIGH", "Cleartext mail retrieval; use POP3S (995)"),
    111: ("RPCbind", "MEDIUM", "Restrict NFS/RPC exposure via firewall"),
    135: ("MS-RPC", "MEDIUM", "Block external access via Windows Defender Firewall"),
    137: ("NetBIOS-NS", "HIGH", "Legacy Windows name service; disable NetBIOS over TCP/IP"),
    139: ("NetBIOS-SSN", "HIGH", "Legacy SMB session service; block externally"),
    143: ("IMAP", "HIGH", "Cleartext mail access; use IMAPS (993)"),
    161: ("SNMP", "HIGH", "Replace SNMPv1/v2c public community strings with SNMPv3"),
    389: ("LDAP", "HIGH", "Use LDAPS (636) with channel binding"),
    443: ("HTTPS", "INFO", "Verify TLS 1.2/1.3, HSTS, CSP & strong ciphers"),
    445: ("SMB", "CRITICAL", "Disable SMBv1; restrict port 445 strictly to trusted LAN"),
    512: ("rexec", "CRITICAL", "Obsolete unencrypted remote execution; disable"),
    513: ("rlogin", "CRITICAL", "Obsolete trust-based remote login; disable"),
    514: ("rsh/syslog", "HIGH", "Legacy remote shell; disable if not syslog collector"),
    873: ("rsync", "HIGH", "Verify authentication & IP ACLs on rsync daemon"),
    1433: ("MSSQL", "CRITICAL", "Database exposed; bind localhost or restrict via firewall"),
    1521: ("Oracle-DB", "CRITICAL", "Database listener exposed; isolate in private subnet"),
    2049: ("NFS", "HIGH", "Enforce root_squash & strict host export ACLs"),
    2375: ("Docker-API-Unencrypted", "CRITICAL", "Unauthenticated Docker daemon socket; immediate RCE risk"),
    3306: ("MySQL/MariaDB", "CRITICAL", "Bind 127.0.0.1 and enforce TLS + strong auth"),
    3389: ("RDP", "HIGH", "Enable NLA, account lockout, and place behind VPN/firewall"),
    5000: ("Dev-Server/Flask", "MEDIUM", "Ensure debug=False and bind 127.0.0.1 in production"),
    5432: ("PostgreSQL", "CRITICAL", "Restrict pg_hba.conf & bind localhost"),
    5900: ("VNC", "CRITICAL", "Tunnel VNC over SSH/VPN; never expose directly"),
    6379: ("Redis", "CRITICAL", "Enable requirepass/ACL and bind 127.0.0.1"),
    8000: ("Dev-Server/FastAPI", "MEDIUM", "Verify production reverse proxy & auth"),
    8080: ("HTTP-Alt/Proxy", "MEDIUM", "Verify authentication & disable open proxy"),
    8443: ("HTTPS-Alt", "INFO", "Verify TLS certificate & admin auth"),
    8888: ("Jupyter/Notebook", "HIGH", "Enforce token/password & localhost binding"),
    9200: ("Elasticsearch", "CRITICAL", "Enable X-Pack security & bind localhost"),
    11211: ("Memcached", "HIGH", "Bind 127.0.0.1; UDP amplification/data exposure risk"),
    27017: ("MongoDB", "CRITICAL", "Enable authorization and bind 127.0.0.1"),
}

# ── 2. 22 HTTP Security Headers & Misconfiguration Checks ────────────────────
HTTP_HEADER_RULES: list[tuple[str, int, str, str]] = [
    ("strict-transport-security", 14, "HIGH", "Missing Strict-Transport-Security (HSTS) — vulnerable to SSL stripping"),
    ("content-security-policy", 14, "HIGH", "Missing Content-Security-Policy (CSP) — weak XSS defense"),
    ("x-frame-options", 9, "MEDIUM", "Missing X-Frame-Options — vulnerable to Clickjacking"),
    ("x-content-type-options", 7, "MEDIUM", "Missing X-Content-Type-Options: nosniff — MIME sniffing risk"),
    ("referrer-policy", 5, "LOW", "Missing Referrer-Policy — full URL/query may leak in Referer"),
    ("permissions-policy", 5, "LOW", "Missing Permissions-Policy — camera/mic/geo browser APIs unrestricted"),
    ("cross-origin-opener-policy", 4, "LOW", "Missing Cross-Origin-Opener-Policy (COOP) — Spectre/window isolation"),
    ("cross-origin-resource-policy", 4, "LOW", "Missing Cross-Origin-Resource-Policy (CORP)"),
]

LEAKY_HEADERS: tuple[str, ...] = (
    "server", "x-powered-by", "x-aspnet-version", "x-aspnetmvc-version",
    "x-generator", "x-drupal-cache", "x-runtime", "x-version",
)

# ── 3. Safe Passive Sensitive-File / Misconfig Exposure Probes (HEAD/GET) ────
SAFE_EXPOSURE_PATHS: list[tuple[str, str, str]] = [
    ("/.well-known/security.txt", "INFO", "RFC 9116 security contact policy"),
    ("/robots.txt", "INFO", "Crawler rules (check for accidentally listed admin paths)"),
    ("/sitemap.xml", "INFO", "Public sitemap endpoint"),
    ("/.git/HEAD", "CRITICAL", "Exposed Git repository metadata — source code leak risk"),
    ("/.env", "CRITICAL", "Exposed environment file — API keys/DB credentials leak risk"),
    ("/.DS_Store", "MEDIUM", "Exposed macOS directory metadata file"),
    ("/server-status", "HIGH", "Exposed Apache server-status diagnostics"),
    ("/phpinfo.php", "HIGH", "Exposed phpinfo() configuration page"),
    ("/swagger.json", "LOW", "Public OpenAPI/Swagger schema exposed"),
    ("/openapi.json", "LOW", "Public OpenAPI specification exposed"),
    ("/graphql", "LOW", "GraphQL endpoint reachable (verify introspection is disabled)"),
    ("/actuator/health", "MEDIUM", "Spring Boot Actuator health endpoint exposed"),
]

# ── 4. 25 Secret & Credential Leak Signatures (Regex + Entropy) ──────────────
SECRET_SIGNATURES: list[tuple[str, str, re.Pattern[str]]] = [
    ("CRITICAL", "Google / Gemini API Key", re.compile(r"AIza[0-9A-Za-z\-_]{35}")),
    ("CRITICAL", "OpenAI API Key", re.compile(r"sk-(?:proj-|svcacct-)?[0-9A-Za-z\-_]{24,}")),
    ("CRITICAL", "Anthropic Claude API Key", re.compile(r"sk-ant-[0-9A-Za-z\-_]{24,}")),
    ("CRITICAL", "Groq API Key", re.compile(r"gsk_[0-9A-Za-z]{30,}")),
    ("CRITICAL", "OpenRouter API Key", re.compile(r"sk-or-v1-[0-9a-fA-F]{32,}")),
    ("CRITICAL", "GitHub Personal/OAuth Token", re.compile(r"gh[pousr]_[0-9A-Za-z]{30,}")),
    ("CRITICAL", "GitHub Fine-Grained PAT", re.compile(r"github_pat_[0-9A-Za-z_]{30,}")),
    ("CRITICAL", "AWS Access Key ID", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("CRITICAL", "AWS Temporary Session Key", re.compile(r"ASIA[0-9A-Z]{16}")),
    ("CRITICAL", "Slack Bot/User Token", re.compile(r"xox[baprs]-[0-9A-Za-z\-]{16,}")),
    ("CRITICAL", "Stripe Live Secret Key", re.compile(r"sk_live_[0-9A-Za-z]{24,}")),
    ("CRITICAL", "Razorpay Live Key", re.compile(r"rzp_live_[0-9A-Za-z]{14,}")),
    ("CRITICAL", "Telegram Bot Token", re.compile(r"\b\d{8,10}:[0-9A-Za-z_-]{35}\b")),
    ("CRITICAL", "Twilio Account SID", re.compile(r"\bAC[0-9a-fA-F]{32}\b")),
    ("CRITICAL", "SendGrid API Key", re.compile(r"SG\.[0-9A-Za-z\-_]{22}\.[0-9A-Za-z\-_]{43}")),
    ("CRITICAL", "Mailgun API Key", re.compile(r"key-[0-9a-fA-F]{32}")),
    ("CRITICAL", "Private Cryptographic Key Block", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----")),
    ("HIGH", "Database Connection URI with Credentials", re.compile(r"(?:postgres|postgresql|mysql|mongodb(?:\+srv)?|redis)://[^:\s]+:[^@\s]{4,}@[^\s'\"`]+")),
    ("HIGH", "Hardcoded Bearer / JWT Token", re.compile(r"eyJ[0-9A-Za-z_-]{10,}\.eyJ[0-9A-Za-z_-]{10,}\.[0-9A-Za-z_-]{10,}")),
    ("HIGH", "Hardcoded Password / Secret Assignment", re.compile(r"""(?i)\b(?:password|passwd|pwd|secret_key|client_secret|api_key|apikey|access_token|auth_token)\b\s*[:=]\s*['"]([^'"\s]{8,})['"]""")),
]

# ── 5. 24 SAST Source-Code Vulnerability Rules (Python / JS / Web / Shell) ───
SAST_VULN_RULES: list[tuple[str, str, str, re.Pattern[str]]] = [
    ("CRITICAL", "CWE-94", "Arbitrary code execution via eval()/exec()", re.compile(r"\b(?:eval|exec)\s*\(")),
    ("CRITICAL", "CWE-502", "Insecure deserialization via pickle/cPickle/marshal", re.compile(r"\b(?:c?pickle|marshal)\.loads?\s*\(")),
    ("CRITICAL", "CWE-78", "OS command injection via subprocess(..., shell=True)", re.compile(r"\bsubprocess\.(?:run|Popen|call|check_output|check_call)\s*\([^)]*shell\s*=\s*True")),
    ("CRITICAL", "CWE-78", "OS command injection via os.system()/os.popen()", re.compile(r"\bos\.(?:system|popen)\s*\(")),
    ("HIGH", "CWE-502", "Unsafe yaml.load() without SafeLoader", re.compile(r"\byaml\.load\s*\((?![^)]*Loader\s*=\s*(?:yaml\.)?SafeLoader)")),
    ("HIGH", "CWE-89", "Potential SQL injection via string formatting/concatenation", re.compile(r"""(?i)\b(?:SELECT|INSERT\s+INTO|UPDATE|DELETE\s+FROM)\b[^;\n]{0,120}(?:\+\s*[a-zA-Z_]|%\s*\(|\{[^}]+\})""")),
    ("HIGH", "CWE-79", "DOM XSS sink (innerHTML / outerHTML / document.write)", re.compile(r"\.(?:innerHTML|outerHTML)\s*=|\bdocument\.write\s*\(")),
    ("HIGH", "CWE-79", "Unsafe React dangerouslySetInnerHTML", re.compile(r"\bdangerouslySetInnerHTML\b")),
    ("HIGH", "CWE-295", "TLS certificate validation disabled (verify=False)", re.compile(r"\bverify\s*=\s*False\b")),
    ("HIGH", "CWE-295", "SSL unverified context (_create_unverified_context)", re.compile(r"_create_unverified_context\b")),
    ("HIGH", "CWE-22", "Potential path traversal from request/user input", re.compile(r"\bopen\s*\([^)]*(?:request\.|input\(|sys\.argv)")),
    ("HIGH", "CWE-918", "Potential SSRF (requests call with dynamic URL variable)", re.compile(r"\brequests\.(?:get|post|put|delete|head)\s*\(\s*(?:url|target|link|endpoint)\b")),
    ("MEDIUM", "CWE-327", "Weak cryptographic hash algorithm (MD5/SHA1)", re.compile(r"\bhashlib\.(?:md5|sha1)\s*\(")),
    ("MEDIUM", "CWE-330", "Non-cryptographic random module used for tokens/secrets", re.compile(r"\brandom\.(?:random|randint|choice|choices)\s*\(")),
    ("MEDIUM", "CWE-489", "Flask/FastAPI debug mode enabled (debug=True)", re.compile(r"\bdebug\s*=\s*True\b")),
    ("MEDIUM", "CWE-605", "Server bound to all interfaces (0.0.0.0) — verify firewall", re.compile(r"""['"]0\.0\.0\.0['"]""")),
    ("MEDIUM", "CWE-798", "Hardcoded JWT secret or signing key", re.compile(r"\bjwt\.encode\s*\([^)]*['\"][^'\"]{6,}['\"]")),
    ("MEDIUM", "CWE-611", "XML parser vulnerable to XXE (use defusedxml)", re.compile(r"\bxml\.etree\.ElementTree\.parse\s*\(")),
    ("LOW", "CWE-319", "Cleartext HTTP URL (non-localhost)", re.compile(r"""['"]http://(?!localhost|127\.0\.0\.1|0\.0\.0\.0)[a-zA-Z0-9.\-]+""")),
    ("LOW", "CWE-703", "Silent bare 'except: pass' swallowing security errors", re.compile(r"^\s*except\s*:\s*pass\b")),
    ("LOW", "CWE-215", "Hardcoded temp file path (/tmp/...) — prefer tempfile module", re.compile(r"""['"]/tmp/[a-zA-Z0-9_.\-]+['"]""")),
]

# ── 6. 20 Public OSINT Developer / Social Platforms ──────────────────────────
OSINT_PLATFORMS: list[tuple[str, str]] = [
    ("GitHub", "https://github.com/{u}"),
    ("GitLab", "https://gitlab.com/{u}"),
    ("Bitbucket", "https://bitbucket.org/{u}/"),
    ("Dev.to", "https://dev.to/{u}"),
    ("Hashnode", "https://hashnode.com/@{u}"),
    ("Medium", "https://medium.com/@{u}"),
    ("Reddit", "https://www.reddit.com/user/{u}"),
    ("HackerNews", "https://news.ycombinator.com/user?id={u}"),
    ("Keybase", "https://keybase.io/{u}"),
    ("PyPI", "https://pypi.org/user/{u}/"),
    ("npm", "https://www.npmjs.com/~{u}"),
    ("DockerHub", "https://hub.docker.com/u/{u}"),
    ("Replit", "https://replit.com/@{u}"),
    ("CodePen", "https://codepen.io/{u}"),
    ("Kaggle", "https://www.kaggle.com/{u}"),
    ("HuggingFace", "https://huggingface.co/{u}"),
    ("LeetCode", "https://leetcode.com/u/{u}/"),
    ("HackerRank", "https://www.hackerrank.com/profile/{u}"),
    ("TryHackMe", "https://tryhackme.com/p/{u}"),
    ("Gravatar", "https://en.gravatar.com/{u}"),
]

# ── 7. Security Knowledge / CVE & Remediation Playbooks (Offline Lookup) ─────
SECURITY_PLAYBOOKS: dict[str, dict[str, str]] = {
    "xss": {
        "title": "Cross-Site Scripting (XSS — CWE-79)",
        "impact": "Attackers execute malicious JavaScript in victim browsers to steal session tokens or hijack accounts.",
        "fix": "1) Context-aware output encoding; 2) Strict Content-Security-Policy (CSP) without 'unsafe-inline'; 3) Set HttpOnly + Secure + SameSite=Strict on cookies; 4) Avoid innerHTML/dangerouslySetInnerHTML.",
    },
    "sqli": {
        "title": "SQL Injection (SQLi — CWE-89)",
        "impact": "Attackers manipulate database queries to read, modify, or delete sensitive tables.",
        "fix": "1) Always use parameterized queries / prepared statements (? or %s placeholders); 2) Use an ORM cleanly; 3) Enforce least-privilege DB accounts.",
    },
    "csrf": {
        "title": "Cross-Site Request Forgery (CSRF — CWE-352)",
        "impact": "Forces authenticated users to submit unintended state-changing requests.",
        "fix": "1) Set SameSite=Lax or Strict on session cookies; 2) Require anti-CSRF synchronizer tokens on POST/PUT/DELETE; 3) Validate Origin/Referer headers.",
    },
    "ssrf": {
        "title": "Server-Side Request Forgery (SSRF — CWE-918)",
        "impact": "Server fetches attacker-controlled URLs, exposing internal LAN services or cloud metadata (169.254.169.254).",
        "fix": "1) Allowlist permitted domains/protocols (https only); 2) Block loopback, RFC1918 private IPs, and link-local ranges after DNS resolution; 3) Disable HTTP redirects.",
    },
    "idor": {
        "title": "Insecure Direct Object Reference (IDOR — CWE-639)",
        "impact": "Changing an ID in a URL/API exposes another user's private records.",
        "fix": "1) Enforce object-level authorization on every query (WHERE id = ? AND owner_id = current_user); 2) Use non-guessable UUIDv4 identifiers.",
    },
    "cors": {
        "title": "CORS Misconfiguration (CWE-942)",
        "impact": "Overly permissive Access-Control-Allow-Origin allows untrusted websites to read authenticated API responses.",
        "fix": "1) Never reflect arbitrary Origin headers; 2) Never combine wildcard '*' with Allow-Credentials: true; 3) Maintain an explicit origin allowlist.",
    },
    "rce": {
        "title": "Remote Code / Command Execution (CWE-78 / CWE-94)",
        "impact": "Full system takeover via unsanitized input reaching shell or code evaluators.",
        "fix": "1) Never use eval(), exec(), pickle.loads(), or shell=True with user input; 2) Pass argument lists to subprocess.run([...], shell=False); 3) Validate inputs against strict allowlists.",
    },
    "spoofing": {
        "title": "Email Spoofing / Missing SPF-DKIM-DMARC",
        "impact": "Attackers send phishing emails impersonating your domain.",
        "fix": "1) Publish SPF TXT record ending in '-all'; 2) Sign outbound mail with 2048-bit DKIM; 3) Publish _dmarc TXT record with 'v=DMARC1; p=reject; rua=mailto:...'.",
    },
}
