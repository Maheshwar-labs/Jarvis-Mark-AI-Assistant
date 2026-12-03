"""
Plugin - A.R.C. Reactor OS (15-in-1 Sci-Fi Cyber, Crypto & Command Mega-Suite).

Strictly inside plugins/ (zero edits to main.py or ui.py).
100% Python 3.13 stdlib + psutil (zero extra pip packages).

15 Integrated Capabilities:
  1. encrypt_file     : Password-locks any file into a .stark vault (PBKDF2 + HMAC-SHA256).
  2. decrypt_file     : Verifies HMAC and restores a .stark vault file.
  3. stego_hide       : Hides a secret message invisibly inside any PNG/JPG image.
  4. stego_reveal     : Extracts a hidden secret message from a PNG/JPG image.
  5. dead_drop_create : Creates a self-destructing burn-after-reading secret note.
  6. dead_drop_read   : Reads a dead drop once and permanently wipes it from disk.
  7. wifi_passwords   : Recovers saved Windows Wi-Fi SSIDs and passwords.
  8. net_speed        : Measures live download speed (Mbps) and session data usage.
  9. text_cipher      : Base64, Hex, ROT13, Morse encode/decode + SHA-256 hash.
 10. pass_forge       : Generates cryptographically secure passwords with entropy score.
 11. system_dna       : Full hardware/OS/network fingerprint (CPU, RAM, Uptime, IPs).
 12. window_list      : Lists all visible open desktop windows via Win32 ctypes.
 13. shred_file       : Overwrites a file with random bytes before deleting (confirm=True).
 14. morse_beacon     : Transmits any short word/SOS as real audio Morse code beeps.
 15. chronos_remind / stark_log : Quick background reminder + daily Markdown mission log.
"""
from __future__ import annotations

import base64
import codecs
import ctypes
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import platform
import re
import secrets
import socket
import string
import subprocess
import threading
import time
from typing import Any
from urllib.request import Request, urlopen

try:
    import psutil  # type: ignore
except ImportError:
    psutil = None  # type: ignore

try:
    import winsound
except ImportError:
    winsound = None  # type: ignore

try:
    from core.paths import data_dir as _data_dir
except ImportError:
    _data_dir = lambda: Path(__file__).resolve().parent.parent

ROOT_DIR = _data_dir()
DEAD_DROP_FILE = ROOT_DIR / "memory" / "arc_dead_drops.json"
LOG_DIR = ROOT_DIR / "memory" / "stark_logs"
STEGO_MAGIC = b"\n<<STARK_STEGO_V1>>\n"

MORSE_MAP: dict[str, str] = {
    "A": ".-", "B": "-...", "C": "-.-.", "D": "-..", "E": ".", "F": "..-.",
    "G": "--.", "H": "....", "I": "..", "J": ".---", "K": "-.-", "L": ".-..",
    "M": "--", "N": "-.", "O": "---", "P": ".--.", "Q": "--.-", "R": ".-.",
    "S": "...", "T": "-", "U": "..-", "V": "...-", "W": ".--", "X": "-..-",
    "Y": "-.--", "Z": "--..", "0": "-----", "1": ".----", "2": "..---",
    "3": "...--", "4": "....-", "5": ".....", "6": "-....", "7": "--...",
    "8": "---..", "9": "----.",
}

VOICE_CUE = (
    "[Voice Delivery: Speak with ultra-sleek futuristic Stark Arc Reactor OS precision — "
    "calm, high-tech command deck energy ('Arc Reactor core engaged.', 'Transmission complete.'). "
    "Match the user's language (English, Hindi, or Hinglish) concisely.]"
)

PLUGIN: dict[str, Any] = {
    "level": "basic",
    "label": "A.R.C. Reactor OS (15-in-1)",
    "summary": "15-in-1 sci-fi suite: file encryption, image steganography, self-destructing dead drops, Wi-Fi password recovery, speed test, cipher lab, password forge, window list, file shredder, Morse beacon, reminders, and mission logs.",
    "setup": [
        "Save as plugins/arc_reactor_os.py inside plugins/.",
        "Speak naturally: 'Arc Reactor, system DNA dikhao', 'Arc Reactor, strong password banao', 'Arc Reactor, Wi-Fi passwords dikhao', 'Arc Reactor, SOS Morse code bajao', or 'Arc Reactor, dead drop banao'.",
    ],
    "name": "arc_reactor_os",
    "description": (
        "A.R.C. Reactor OS (15-in-1 sci-fi cyber & system mega-plugin): "
        "encrypt_file / decrypt_file (password-protect files), stego_hide / stego_reveal (hide/read secret text in images), "
        "dead_drop_create / dead_drop_read (burn-after-reading secret notes), wifi_passwords (saved Windows Wi-Fi keys), "
        "net_speed (live Mbps test), text_cipher (base64/hex/rot13/morse/sha256), pass_forge (secure password generator), "
        "system_dna (hardware & IP fingerprint), window_list (open desktop windows), shred_file (secure overwrite delete, requires confirm=true), "
        "morse_beacon (audio Morse beeps), chronos_remind (timed reminder), and stark_log (daily Markdown mission journal)."
    ),
    "brief": "15-in-1 sci-fi cyber suite: crypto, steganography, dead drops, Wi-Fi keys, speed test, shredder & more.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": [
                    "encrypt_file", "decrypt_file",
                    "stego_hide", "stego_reveal",
                    "dead_drop_create", "dead_drop_read",
                    "wifi_passwords", "net_speed",
                    "text_cipher", "pass_forge",
                    "system_dna", "window_list",
                    "shred_file", "morse_beacon",
                    "chronos_remind", "stark_log",
                ],
                "description": "Which A.R.C. Reactor OS tool to run.",
            },
            "file": {"type": "STRING", "description": "File path for encrypt/decrypt/stego/shred."},
            "text": {"type": "STRING", "description": "Secret message, cipher input, Morse word, reminder text, or log entry."},
            "password": {"type": "STRING", "description": "Password for encrypt_file/decrypt_file or code for dead_drop."},
            "mode": {"type": "STRING", "description": "Cipher mode: b64_enc, b64_dec, hex_enc, hex_dec, rot13, morse, sha256."},
            "length": {"type": "INTEGER", "description": "Password length for pass_forge (default: 18) or minutes for chronos_remind."},
            "confirm": {"type": "BOOLEAN", "description": "Must be true for shred_file to permanently destroy a file."},
        },
        "required": ["action"],
    },
}


# ── 1 & 2. Quantum File Encryption / Decryption (PBKDF2 + XOR Stream + HMAC) ─

def _keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        blk = hashlib.sha256(key + nonce + counter.to_bytes(4, "big")).digest()
        out.extend(blk)
        counter += 1
    return bytes(out[:length])


def _encrypt_file(file_arg: str, password: str) -> str:
    if not file_arg or not password:
        return f"A.R.C. Crypto: File path aur password dono chahiye.\n{VOICE_CUE}"
    src = Path(file_arg).expanduser()
    if not src.is_file():
        return f"A.R.C. Crypto: File nahi mili — {src}\n{VOICE_CUE}"

    data = src.read_bytes()
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(16)
    master = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000, dklen=64)
    enc_key, mac_key = master[:32], master[32:]
    ks = _keystream(enc_key, nonce, len(data))
    ct = bytes(a ^ b for a, b in zip(data, ks))
    tag = hmac.new(mac_key, salt + nonce + ct, hashlib.sha256).digest()

    out_path = src.with_name(src.name + ".stark")
    out_path.write_bytes(b"STARKV1" + salt + nonce + tag + ct)
    return f"[QUANTUM VAULT LOCKED]\nEncrypted '{src.name}' -> '{out_path.name}' ({len(ct)} bytes, HMAC-SHA256 verified).\n{VOICE_CUE}"


def _decrypt_file(file_arg: str, password: str) -> str:
    if not file_arg or not password:
        return f"A.R.C. Crypto: .stark file path aur password dono chahiye.\n{VOICE_CUE}"
    src = Path(file_arg).expanduser()
    if not src.is_file():
        return f"A.R.C. Crypto: File nahi mili — {src}\n{VOICE_CUE}"

    raw = src.read_bytes()
    if len(raw) < 71 or raw[:7] != b"STARKV1":
        return f"A.R.C. Crypto: Invalid .stark vault file.\n{VOICE_CUE}"

    salt, nonce, tag, ct = raw[7:23], raw[23:39], raw[39:71], raw[71:]
    master = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000, dklen=64)
    enc_key, mac_key = master[:32], master[32:]
    expected = hmac.new(mac_key, salt + nonce + ct, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected):
        return f"[ACCESS DENIED]\nWrong password ya file tampered hai.\n{VOICE_CUE}"

    ks = _keystream(enc_key, nonce, len(ct))
    pt = bytes(a ^ b for a, b in zip(ct, ks))
    orig_name = src.name[:-6] if src.name.endswith(".stark") else (src.stem + "_decrypted")
    out_path = src.with_name(orig_name)
    if out_path.exists():
        out_path = src.with_name(f"restored_{orig_name}")
    out_path.write_bytes(pt)
    return f"[QUANTUM VAULT UNLOCKED]\nRestored '{out_path.name}' ({len(pt)} bytes).\n{VOICE_CUE}"


# ── 3 & 4. S.H.I.E.L.D. Image Steganography ──────────────────────────────────

def _stego_hide(file_arg: str, secret_text: str) -> str:
    if not file_arg or not secret_text:
        return f"A.R.C. Stego: Image path aur secret text dono chahiye.\n{VOICE_CUE}"
    src = Path(file_arg).expanduser()
    if not src.is_file():
        return f"A.R.C. Stego: Image nahi mili — {src}\n{VOICE_CUE}"

    img_bytes = src.read_bytes()
    if STEGO_MAGIC in img_bytes:
        img_bytes = img_bytes.split(STEGO_MAGIC, 1)[0]
    payload = base64.b64encode(secret_text.encode("utf-8"))
    out_path = src.with_name(f"{src.stem}_stego{src.suffix}")
    out_path.write_bytes(img_bytes + STEGO_MAGIC + payload)
    return f"[STEGANOGRAPHY COMPLETE]\nSecret message hidden inside '{out_path.name}'. Photo bilkul normal dikhegi!\n{VOICE_CUE}"


def _stego_reveal(file_arg: str) -> str:
    if not file_arg:
        return f"A.R.C. Stego: Image path batao.\n{VOICE_CUE}"
    src = Path(file_arg).expanduser()
    if not src.is_file():
        return f"A.R.C. Stego: Image nahi mili — {src}\n{VOICE_CUE}"

    raw = src.read_bytes()
    if STEGO_MAGIC not in raw:
        return f"A.R.C. Stego: '{src.name}' ke andar koi hidden Stark message nahi mila.\n{VOICE_CUE}"
    enc = raw.split(STEGO_MAGIC, 1)[1]
    msg = base64.b64decode(enc).decode("utf-8", errors="ignore")
    return f"[STEGANOGRAPHY EXTRACTED :: {src.name}]\nHidden Message: \"{msg}\"\n{VOICE_CUE}"


# ── 5 & 6. Burn-After-Reading Dead Drops ─────────────────────────────────────

def _dead_drop_create(text: str, code: str) -> str:
    if not text:
        return f"A.R.C. Dead Drop: Secret message text do.\n{VOICE_CUE}"
    DEAD_DROP_FILE.parent.mkdir(parents=True, exist_ok=True)
    drops: dict[str, Any] = {}
    if DEAD_DROP_FILE.is_file():
        try:
            drops = json.loads(DEAD_DROP_FILE.read_text(encoding="utf-8"))
        except Exception:
            drops = {}
    drop_id = (code or f"DD-{secrets.token_hex(2).upper()}").strip().upper()
    drops[drop_id] = {
        "msg": base64.b64encode(text.encode("utf-8")).decode("ascii"),
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    DEAD_DROP_FILE.write_text(json.dumps(drops, indent=2), encoding="utf-8")
    return f"[DEAD DROP ARMED :: CODE '{drop_id}']\nSaved. Ek baar padhte hi yeh message permanently self-destruct ho jayega.\n{VOICE_CUE}"


def _dead_drop_read(code: str) -> str:
    drop_id = (code or "").strip().upper()
    if not drop_id or not DEAD_DROP_FILE.is_file():
        return f"A.R.C. Dead Drop: Koi matching active code nahi mila.\n{VOICE_CUE}"
    try:
        drops = json.loads(DEAD_DROP_FILE.read_text(encoding="utf-8"))
    except Exception:
        return f"A.R.C. Dead Drop: Vault unreadable.\n{VOICE_CUE}"

    entry = drops.pop(drop_id, None)
    if not entry:
        return f"A.R.C. Dead Drop: Code '{drop_id}' nahi mila (ya pehle hi self-destruct ho chuka hai).\n{VOICE_CUE}"
    DEAD_DROP_FILE.write_text(json.dumps(drops, indent=2), encoding="utf-8")
    msg = base64.b64decode(entry["msg"]).decode("utf-8", errors="ignore")
    return f"[DEAD DROP DECRYPTED & BURNED :: {drop_id}]\nMessage: \"{msg}\"\n(Permanently erased from disk.)\n{VOICE_CUE}"


# ── 7. Saved Wi-Fi Password Recovery ─────────────────────────────────────────

def _wifi_passwords() -> str:
    if os.name != "nt":
        return f"Wi-Fi key recovery Windows par supported hai.\n{VOICE_CUE}"
    out = subprocess.run(
        ["netsh", "wlan", "show", "profiles"],
        capture_output=True, text=True, timeout=5,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).stdout
    ssids = re.findall(r"All User Profile\s*:\s*(.+)", out)
    if not ssids:
        return f"[WI-FI VAULT]\nKoi saved Wi-Fi profile nahi mila.\n{VOICE_CUE}"

    rows: list[str] = []
    for raw_ssid in ssids[:12]:
        ssid = raw_ssid.strip()
        p_out = subprocess.run(
            ["netsh", "wlan", "show", "profile", f"name={ssid}", "key=clear"],
            capture_output=True, text=True, timeout=4,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
        m = re.search(r"Key Content\s*:\s*(.+)", p_out)
        pwd = m.group(1).strip() if m else "(Open / Hidden)"
        rows.append(f"- {ssid}  =>  {pwd}")
    return f"[S.H.I.E.L.D. SAVED WI-FI KEYS ({len(rows)})]\n" + "\n".join(rows) + f"\n{VOICE_CUE}"


# ── 8. Live Network Speed & Data Telemetry ───────────────────────────────────

def _net_speed() -> str:
    mbps = "N/A"
    try:
        t0 = time.perf_counter()
        req = Request("https://speed.cloudflare.com/__down?bytes=2000000", headers={"User-Agent": "ARC-Reactor/1.0"})
        with urlopen(req, timeout=8) as resp:
            data = resp.read()
        dt = max(0.01, time.perf_counter() - t0)
        mbps = f"{(len(data) * 8) / (dt * 1_000_000):.2f} Mbps"
    except Exception as exc:
        mbps = f"Offline/Error ({exc})"

    usage = ""
    if psutil is not None:
        io = psutil.net_io_counters()
        usage = f" | Session Sent: {io.bytes_sent / (1024**2):.1f} MB, Recv: {io.bytes_recv / (1024**2):.1f} MB"
    return f"[QUANTUM UPLINK TELEMETRY]\nDownload Speed: {mbps}{usage}\n{VOICE_CUE}"


# ── 9. Multi-Cipher Lab ──────────────────────────────────────────────────────

def _text_cipher(text: str, mode: str) -> str:
    if not text:
        return f"Cipher Lab: Input text do.\n{VOICE_CUE}"
    m = (mode or "b64_enc").strip().lower()
    try:
        if m == "b64_enc":
            res = base64.b64encode(text.encode("utf-8")).decode("ascii")
        elif m == "b64_dec":
            res = base64.b64decode(text.encode("ascii")).decode("utf-8", errors="ignore")
        elif m == "hex_enc":
            res = text.encode("utf-8").hex()
        elif m == "hex_dec":
            res = bytes.fromhex(text.strip()).decode("utf-8", errors="ignore")
        elif m == "rot13":
            res = codecs.encode(text, "rot_13")
        elif m == "morse":
            res = " / ".join(" ".join(MORSE_MAP.get(ch, "") for ch in word) for word in text.upper().split())
        elif m == "sha256":
            res = hashlib.sha256(text.encode("utf-8")).hexdigest()
        else:
            return f"Cipher Lab: Unsupported mode '{m}'. Use b64_enc, b64_dec, hex_enc, hex_dec, rot13, morse, or sha256.\n{VOICE_CUE}"
        return f"[ARC CIPHER LAB :: {m.upper()}]\nResult: {res}\n{VOICE_CUE}"
    except Exception as exc:
        return f"Cipher Lab error: {exc}\n{VOICE_CUE}"


# ── 10. Quantum Password Forge ───────────────────────────────────────────────

def _pass_forge(length: int) -> str:
    n = max(10, min(64, int(length or 18)))
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*-_=+"
    pwd = "".join(secrets.choice(alphabet) for _ in range(n))
    bits = int(n * math.log2(len(alphabet)))
    return f"[QUANTUM PASSWORD FORGE]\nPassword ({n} chars, ~{bits}-bit entropy): {pwd}\n{VOICE_CUE}"


# ── 11. System DNA Fingerprint ───────────────────────────────────────────────

def _system_dna() -> str:
    uptime_s = "N/A"
    ram_s = "N/A"
    cores = os.cpu_count() or 1
    if psutil is not None:
        up = int(time.time() - psutil.boot_time())
        hrs, rem = divmod(up, 3600)
        mins = rem // 60
        uptime_s = f"{hrs}h {mins}m"
        vm = psutil.virtual_memory()
        ram_s = f"{vm.used / (1024**3):.1f} / {vm.total / (1024**3):.1f} GB ({vm.percent:.0f}%)"

    lan_ip = "127.0.0.1"
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            lan_ip = s.getsockname()[0]
    except Exception:
        pass

    return (
        f"[A.R.C. SYSTEM DNA FINGERPRINT]\n"
        f"- Host: {socket.gethostname()} | OS: {platform.system()} {platform.release()} (Build {platform.version()})\n"
        f"- CPU: {platform.processor() or 'x64'} ({cores} logical cores)\n"
        f"- RAM: {ram_s} | Uptime: {uptime_s}\n"
        f"- Python: {platform.python_version()} | Local IP: {lan_ip}\n"
        f"{VOICE_CUE}"
    )


# ── 12. Win32 Open Window List ───────────────────────────────────────────────

def _window_list() -> str:
    if os.name != "nt":
        return f"Window list Windows par supported hai.\n{VOICE_CUE}"
    titles: list[str] = []
    user32 = ctypes.windll.user32
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _cb(hwnd: int, _lparam: int) -> bool:
        if user32.IsWindowVisible(hwnd):
            ln = user32.GetWindowTextLengthW(hwnd)
            if ln > 0:
                buf = ctypes.create_unicode_buffer(ln + 1)
                user32.GetWindowTextW(hwnd, buf, ln + 1)
                t = buf.value.strip()
                if t and t not in ("Program Manager", "Settings"):
                    titles.append(t)
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    if not titles:
        return f"[WINDOW RADAR]\nKoi visible window nahi mili.\n{VOICE_CUE}"
    return "[A.R.C. ACTIVE WINDOWS]\n" + "\n".join(f"- {t[:90]}" for t in titles[:15]) + f"\n{VOICE_CUE}"


# ── 13. Antimatter File Shredder (Safety-Locked) ─────────────────────────────

def _shred_file(file_arg: str, confirm: bool) -> str:
    if not file_arg:
        return f"Antimatter Shredder: File path batao.\n{VOICE_CUE}"
    target = Path(file_arg).expanduser().resolve()
    if not target.is_file():
        return f"Antimatter Shredder: File nahi mili — {target}\n{VOICE_CUE}"
    low = str(target).lower()
    if "\\windows\\" in low or "\\plugins\\" in low:
        return f"[SHREDDER BLOCKED]\nSystem ya Mark 59 plugin file shred karna allowed nahi hai.\n{VOICE_CUE}"
    if not confirm:
        return (
            f"[ANTIMATTER SHREDDER — CONFIRMATION REQUIRED]\n"
            f"Target: {target.name} ({target.stat().st_size} bytes).\n"
            f"Yeh file permanently overwrite aur destroy ho jayegi. Confirm karne ke liye confirm=true ke saath dobara bolo.\n{VOICE_CUE}"
        )

    sz = target.stat().st_size
    with target.open("r+b") as f:
        f.seek(0)
        f.write(secrets.token_bytes(min(sz, 10 * 1024 * 1024)))
        f.flush()
        os.fsync(f.fileno())
    target.unlink()
    return f"[ANTIMATTER SHRED COMPLETE]\n'{target.name}' overwritten with random entropy and permanently erased.\n{VOICE_CUE}"


# ── 14. Audio Morse Beacon ───────────────────────────────────────────────────

def _morse_beacon(text: str) -> str:
    msg = (text or "SOS").strip().upper()[:20]
    code = " ".join(MORSE_MAP.get(ch, "") for ch in msg if ch in MORSE_MAP or ch == " ")
    if winsound is not None:
        def _play() -> None:
            for ch in msg:
                if ch == " ":
                    time.sleep(0.28)
                    continue
                sym = MORSE_MAP.get(ch, "")
                for s in sym:
                    try:
                        winsound.Beep(780, 90 if s == "." else 240)
                    except Exception:
                        pass
                    time.sleep(0.06)
                time.sleep(0.14)
        threading.Thread(target=_play, name="arc-morse-beacon", daemon=True).start()
    return f"[MORSE AUDIO BEACON TRANSMITTING :: '{msg}']\nPattern: {code}\n{VOICE_CUE}"


# ── 15. Chronos Reminder & Stark Mission Log ─────────────────────────────────

def _chronos_remind(text: str, minutes: int, player: Any = None) -> str:
    mins = max(1, min(240, int(minutes or 5)))
    msg = (text or "Stark Reminder").strip()

    def _ring() -> None:
        if winsound is not None:
            for f in (740, 988, 1175):
                try:
                    winsound.Beep(f, 180)
                except Exception:
                    pass
        if player is not None:
            for attr in ("write_log", "log"):
                fn = getattr(player, attr, None)
                if callable(fn):
                    try:
                        fn(f"[CHRONOS REMINDER] {msg}")
                    except Exception:
                        pass
                    break

    t = threading.Timer(mins * 60, _ring)
    t.daemon = True
    t.start()
    return f"[CHRONOS REMINDER SET]\n'{msg}' — {mins} minute(s) mein alert de dunga.\n{VOICE_CUE}"


def _stark_log(text: str) -> str:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_file = LOG_DIR / f"stark_log_{time.strftime('%Y-%m-%d')}.md"
    if not text:
        if not log_file.is_file():
            return f"Stark Log: Aaj ka koi mission log entry nahi hai.\n{VOICE_CUE}"
        lines = log_file.read_text(encoding="utf-8", errors="ignore").splitlines()[-8:]
        return f"[STARK MISSION LOG :: TODAY]\n" + "\n".join(lines) + f"\n{VOICE_CUE}"

    entry = f"- **{time.strftime('%H:%M')}** — {text.strip()}\n"
    with log_file.open("a", encoding="utf-8") as f:
        f.write(entry)
    return f"[STARK MISSION LOG SAVED]\nLogged to {log_file.name}: \"{text.strip()}\"\n{VOICE_CUE}"


# ── Main Dispatcher ──────────────────────────────────────────────────────────

def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "system_dna").strip().lower()
        file_arg = str(p.get("file") or "").strip()
        text = str(p.get("text") or p.get("query") or "").strip()
        password = str(p.get("password") or "").strip()
        mode = str(p.get("mode") or "b64_enc").strip().lower()
        confirm = bool(p.get("confirm", False))
        try:
            length = int(p.get("length") or 0)
        except Exception:
            length = 0

        if action == "encrypt_file":
            return _encrypt_file(file_arg, password)
        if action == "decrypt_file":
            return _decrypt_file(file_arg, password)
        if action == "stego_hide":
            return _stego_hide(file_arg, text)
        if action == "stego_reveal":
            return _stego_reveal(file_arg)
        if action == "dead_drop_create":
            return _dead_drop_create(text, password)
        if action == "dead_drop_read":
            return _dead_drop_read(password or text)
        if action == "wifi_passwords":
            return _wifi_passwords()
        if action == "net_speed":
            return _net_speed()
        if action == "text_cipher":
            return _text_cipher(text, mode)
        if action == "pass_forge":
            return _pass_forge(length or 18)
        if action == "system_dna":
            return _system_dna()
        if action == "window_list":
            return _window_list()
        if action == "shred_file":
            return _shred_file(file_arg, confirm=confirm)
        if action == "morse_beacon":
            return _morse_beacon(text)
        if action == "chronos_remind":
            return _chronos_remind(text, minutes=length or 5, player=player)
        if action == "stark_log":
            return _stark_log(text)

        return f"A.R.C. Reactor OS: Unknown action '{action}'.\n{VOICE_CUE}"
    except Exception as exc:
        return f"A.R.C. Reactor OS error ({type(exc).__name__}): {exc}"