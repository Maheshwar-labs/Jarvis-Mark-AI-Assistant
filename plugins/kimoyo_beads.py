"""
Plugin - Wakanda Kimoyo Beads (Zero-Cable Wi-Fi File & Clipboard Bridge).

Strictly inside plugins/ (zero edits to main.py or ui.py).
100% Python 3.13 stdlib (no cgi module, no extra pip packages required).

Capabilities:
  • start          : Launches the Vibranium Web HUD on local Wi-Fi with 4-digit PIN security.
  • stop           : Shuts down the local Kimoyo Beads server cleanly.
  • status         : Shows server URL, PIN, and number of files in Kimoyo_Drops.
  • beam_file      : Copies any local file into Downloads/Kimoyo_Drops/ for instant phone download.
  • sync_clipboard : Reads or updates the laptop clipboard for instant phone sync.
"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import random
import re
import shutil
import socket
import subprocess
import threading
import time
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

try:
    import psutil  # type: ignore
except ImportError:
    psutil = None  # type: ignore

DROP_DIR = Path.home() / "Downloads" / "Kimoyo_Drops"
DEFAULT_PORT = 8765

VOICE_CUE = (
    "[Voice Delivery: Speak as Shuri from Wakanda — energetic, brilliant, playful tech-genius energy "
    "('Wakanda tech online!', 'Zero cables needed, brother!'), matching the user's language (English, Hindi, or Hinglish) concisely.]"
)

PLUGIN: dict[str, Any] = {
    "level": "basic",
    "label": "Wakanda Kimoyo Beads",
    "summary": "Zero-cable local Wi-Fi bridge (Phone <-> Laptop) with Vibranium Web HUD, 4-digit PIN, file beam, and live clipboard sync.",
    "setup": [
        "Save as plugins/kimoyo_beads.py inside plugins/.",
        "Speak naturally: 'Kimoyo Beads start karo', 'Kimoyo status batao', or 'Kimoyo Beads band karo'.",
    ],
    "name": "kimoyo_beads",
    "description": (
        "Wakanda Kimoyo Beads (zero-cable Wi-Fi bridge between laptop and phone): starts a PIN-protected "
        "local Vibranium Web HUD (action='start') for fast file transfer and two-way clipboard sync, "
        "checks active URL/PIN (action='status'), stages a laptop file for phone download (action='beam_file'), "
        "or shuts down the bridge (action='stop')."
    ),
    "brief": "Zero-cable Wi-Fi file & clipboard bridge between laptop and phone with Wakanda Web HUD.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["start", "stop", "status", "beam_file"],
                "description": "Kimoyo Beads operation to execute.",
            },
            "file": {
                "type": "STRING",
                "description": "Optional local file path to stage for phone download when action='beam_file'.",
            },
            "port": {
                "type": "INTEGER",
                "description": "Optional port number (default: 8765).",
            },
        },
        "required": ["action"],
    },
}


# ── Helpers: LAN IP, Clipboard & Vitals ──────────────────────────────────────

def _get_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(0.5)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except Exception:
        pass
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip:
            return ip
    except Exception:
        pass
    return "127.0.0.1"


def _get_clipboard() -> str:
    if os.name != "nt":
        return ""
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"],
            capture_output=True,
            text=True,
            timeout=3,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return (res.stdout or "").rstrip("\r\n")
    except Exception:
        return ""


def _set_clipboard(text: str) -> bool:
    if os.name != "nt":
        return False
    try:
        env = dict(os.environ)
        env["KIMOYO_CLIP"] = text
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value $env:KIMOYO_CLIP"],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=3,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return True
    except Exception:
        return False


def _get_vitals() -> dict[str, Any]:
    if psutil is None:
        return {"cpu": "N/A", "ram": "N/A", "battery": "N/A"}
    try:
        cpu = round(float(psutil.cpu_percent(interval=0.05)))
        ram = round(float(psutil.virtual_memory().percent))
        b = psutil.sensors_battery()
        batt = f"{round(b.percent)}% {'⚡' if b.power_plugged else ''}".strip() if b else "AC"
        return {"cpu": f"{cpu}%", "ram": f"{ram}%", "battery": batt}
    except Exception:
        return {"cpu": "N/A", "ram": "N/A", "battery": "N/A"}


def _safe_filename(name: str) -> str:
    base = Path(unquote(name or "file.bin")).name
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", base).strip(" .")
    return clean or f"beam_{int(time.time())}.bin"


def _unique_path(folder: Path, filename: str) -> Path:
    dest = folder / filename
    if not dest.exists():
        return dest
    stem, suf = dest.stem, dest.suffix
    i = 1
    while True:
        cand = folder / f"{stem}_{i}{suf}"
        if not cand.exists():
            return cand
        i += 1


# ── Vibranium Web HUD (Mobile-First Dark Neon UI) ────────────────────────────

HUD_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1">
<title>KIMOYO BEADS // WAKANDA LINK</title>
<style>
  :root{--bg:#06040f;--card:#100a24;--uv:#a855f7;--cyan:#00f3ff;--pink:#ff0055;--txt:#eef6ff;--mut:#94a3b8}
  *{box-sizing:border-box;font-family:'Segoe UI',system-ui,sans-serif}
  body{margin:0;background:radial-gradient(circle at top,#1a0b3b 0%,var(--bg) 60%);color:var(--txt);min-height:100vh;padding:16px}
  .wrap{max-width:560px;margin:0 auto}
  .hdr{display:flex;justify-content:space-between;align-items:center;border:1px solid rgba(0,243,255,.35);background:rgba(16,10,36,.85);padding:14px 16px;border-radius:14px;box-shadow:0 0 24px rgba(168,85,247,.2)}
  .title{font-weight:800;letter-spacing:1.5px;font-size:15px;color:var(--cyan)}
  .sub{font-size:11px;color:var(--uv);letter-spacing:1px;margin-top:2px}
  .vitals{font-size:11px;font-family:Consolas,monospace;color:#cbd5e1;text-align:right}
  .card{margin-top:14px;background:rgba(16,10,36,.88);border:1px solid rgba(168,85,247,.38);border-radius:14px;padding:16px;box-shadow:0 6px 24px rgba(0,0,0,.4)}
  h3{margin:0 0 10px;font-size:13px;letter-spacing:1.4px;color:var(--cyan);text-transform:uppercase}
  input[type=text],textarea{width:100%;background:#090517;border:1px solid rgba(0,243,255,.3);color:var(--txt);border-radius:10px;padding:10px 12px;font-size:14px;outline:none}
  textarea{min-height:84px;resize:vertical}
  .row{display:flex;gap:8px;margin-top:10px;flex-wrap:wrap}
  button{flex:1;min-width:110px;background:linear-gradient(135deg,#6d28d9,#0891b2);color:#fff;border:none;border-radius:10px;padding:11px 14px;font-weight:700;letter-spacing:.6px;cursor:pointer;font-size:13px}
  button.sec{background:rgba(0,243,255,.12);border:1px solid rgba(0,243,255,.45);color:var(--cyan)}
  button:active{transform:scale(.98)}
  .drop{border:1.5px dashed rgba(0,243,255,.5);border-radius:12px;padding:22px 14px;text-align:center;background:rgba(0,243,255,.04);cursor:pointer}
  .bar-bg{height:8px;background:#1e1638;border-radius:99px;overflow:hidden;margin-top:10px;display:none}
  .bar{height:100%;width:0%;background:linear-gradient(90deg,var(--uv),var(--cyan));transition:width .15s}
  .list{display:flex;flex-direction:column;gap:8px;margin-top:8px}
  .item{display:flex;justify-content:space-between;align-items:center;gap:10px;background:#0a061b;border:1px solid rgba(168,85,247,.25);padding:10px 12px;border-radius:10px}
  .fname{font-size:13px;word-break:break-all}
  .fmeta{font-size:11px;color:var(--mut)}
  .dl{text-decoration:none;background:rgba(0,243,255,.15);border:1px solid var(--cyan);color:var(--cyan);padding:6px 12px;border-radius:8px;font-size:12px;font-weight:700;white-space:nowrap}
  .toast{margin-top:10px;font-size:12px;color:var(--cyan);min-height:16px}
  .hidden{display:none}
</style>
</head>
<body>
<div class="wrap">
  <div class="hdr">
    <div>
      <div class="title">✦ KIMOYO BEADS</div>
      <div class="sub">WAKANDA ZERO-CABLE LINK</div>
    </div>
    <div class="vitals" id="vitals">LINKING...</div>
  </div>

  <div class="card" id="pinCard">
    <h3>Vibranium Access PIN</h3>
    <input type="text" id="pinInput" inputmode="numeric" maxlength="6" placeholder="Enter 4-digit PIN shown on Laptop">
    <div class="row"><button onclick="unlock()">UNLOCK KIMOYO LINK</button></div>
    <div class="toast" id="pinMsg"></div>
  </div>

  <div id="mainApp" class="hidden">
    <div class="card">
      <h3>Beam Files → Laptop</h3>
      <div class="drop" onclick="document.getElementById('fileIn').click()">
        <div style="font-size:14px;font-weight:700;color:#00f3ff">Tap to Select Files (Photos, PDFs, APKs, Videos)</div>
        <div style="font-size:11px;color:#94a3b8;margin-top:4px">Saves directly to Downloads/Kimoyo_Drops/</div>
      </div>
      <input type="file" id="fileIn" multiple class="hidden" onchange="uploadFiles(this.files)">
      <div class="bar-bg" id="barBg"><div class="bar" id="bar"></div></div>
      <div class="toast" id="upMsg"></div>
    </div>

    <div class="card">
      <h3>Telepathic Clipboard Sync</h3>
      <textarea id="clipBox" placeholder="Paste text, code, or links here..."></textarea>
      <div class="row">
        <button onclick="pushClip()">Send → Laptop Clipboard</button>
        <button class="sec" onclick="pullClip()">Pull ← Laptop Clipboard</button>
      </div>
      <div class="toast" id="clipMsg"></div>
    </div>

    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center">
        <h3 style="margin:0">Laptop → Phone Vault</h3>
        <button class="sec" style="flex:0;min-width:auto;padding:5px 10px;font-size:11px" onclick="loadFiles()">Refresh</button>
      </div>
      <div class="list" id="fileList"><div class="fmeta">Loading...</div></div>
    </div>
  </div>
</div>
<script>
let PIN = sessionStorage.getItem('kimoyo_pin') || '';
function hdrs(extra){ return Object.assign({'X-Kimoyo-Pin': PIN}, extra||{}); }

async function unlock(){
  PIN = document.getElementById('pinInput').value.trim();
  const r = await fetch('/api/status', {headers: hdrs()});
  if(r.ok){
    sessionStorage.setItem('kimoyo_pin', PIN);
    document.getElementById('pinCard').classList.add('hidden');
    document.getElementById('mainApp').classList.remove('hidden');
    refreshAll();
  } else {
    document.getElementById('pinMsg').textContent = 'Invalid PIN — check Laptop terminal/Jarvis.';
  }
}

async function refreshAll(){
  const r = await fetch('/api/status', {headers: hdrs()});
  if(!r.ok) return;
  const d = await r.json();
  document.getElementById('vitals').innerHTML = `CPU ${d.vitals.cpu} · RAM ${d.vitals.ram}<br>BAT ${d.vitals.battery}`;
  loadFiles();
}

async function loadFiles(){
  const r = await fetch('/api/files', {headers: hdrs()});
  if(!r.ok) return;
  const d = await r.json();
  const el = document.getElementById('fileList');
  if(!d.files.length){ el.innerHTML = '<div class="fmeta">No files in Kimoyo_Drops yet.</div>'; return; }
  el.innerHTML = d.files.map(f => `
    <div class="item">
      <div><div class="fname">${f.name}</div><div class="fmeta">${f.size_str}</div></div>
      <a class="dl" href="/api/download?name=${encodeURIComponent(f.name)}&pin=${encodeURIComponent(PIN)}">GET</a>
    </div>`).join('');
}

async function uploadFiles(files){
  if(!files || !files.length) return;
  const bg = document.getElementById('barBg'), bar = document.getElementById('bar'), msg = document.getElementById('upMsg');
  bg.style.display = 'block';
  let done = 0;
  for(const f of files){
    msg.textContent = `Beaming ${f.name}...`;
    bar.style.width = Math.round((done / files.length) * 100) + '%';
    const r = await fetch('/api/upload', {
      method: 'POST',
      headers: hdrs({'X-Filename': encodeURIComponent(f.name)}),
      body: f
    });
    if(!r.ok){ msg.textContent = `Failed: ${f.name}`; return; }
    done++;
    bar.style.width = Math.round((done / files.length) * 100) + '%';
  }
  msg.textContent = `✦ Beamed ${done} file(s) to Laptop!`;
  loadFiles();
}

async function pushClip(){
  const txt = document.getElementById('clipBox').value;
  const r = await fetch('/api/clipboard', {method:'POST', headers: hdrs({'Content-Type':'application/json'}), body: JSON.stringify({text: txt})});
  document.getElementById('clipMsg').textContent = r.ok ? '✦ Copied to Laptop Clipboard!' : 'Clipboard error';
}

async function pullClip(){
  const r = await fetch('/api/clipboard', {headers: hdrs()});
  if(!r.ok) return;
  const d = await r.json();
  document.getElementById('clipBox').value = d.text || '';
  document.getElementById('clipMsg').textContent = '✦ Pulled Laptop Clipboard!';
}

if(PIN){ document.getElementById('pinInput').value = PIN; unlock(); }
setInterval(() => { if(PIN && !document.getElementById('mainApp').classList.contains('hidden')) refreshAll(); }, 10000);
</script>
</body>
</html>
"""


# ── Local Threading HTTP Server ──────────────────────────────────────────────

class _KimoyoState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.server: ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None
        self.port: int = DEFAULT_PORT
        self.pin: str = ""
        self.lan_ip: str = "127.0.0.1"


_STATE = _KimoyoState()


class _KimoyoHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return  # Keep terminal clean

    def _check_pin(self, query_pin: str = "") -> bool:
        hdr_pin = (self.headers.get("X-Kimoyo-Pin") or query_pin or "").strip()
        return hdr_pin == _STATE.pin

    def _send_json(self, obj: dict[str, Any], code: int = 200) -> None:
        raw = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        route = parsed.path
        qs = parse_qs(parsed.query)
        qpin = (qs.get("pin") or [""])[0]

        if route == "/" or route == "/index.html":
            raw = HUD_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return

        if not self._check_pin(qpin):
            self._send_json({"error": "Unauthorized"}, code=401)
            return

        if route == "/api/status":
            self._send_json({"ok": True, "vitals": _get_vitals()})
            return

        if route == "/api/clipboard":
            self._send_json({"ok": True, "text": _get_clipboard()})
            return

        if route == "/api/files":
            DROP_DIR.mkdir(parents=True, exist_ok=True)
            files: list[dict[str, Any]] = []
            for p in sorted(DROP_DIR.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
                if not p.is_file():
                    continue
                sz = p.stat().st_size
                sz_s = f"{sz / (1024 * 1024):.1f} MB" if sz >= 1024 * 1024 else f"{max(1, sz // 1024)} KB"
                files.append({"name": p.name, "size": sz, "size_str": sz_s})
            self._send_json({"ok": True, "files": files[:60]})
            return

        if route == "/api/download":
            fname = _safe_filename((qs.get("name") or [""])[0])
            target = (DROP_DIR / fname).resolve()
            if not target.is_file() or target.parent != DROP_DIR.resolve():
                self._send_json({"error": "File not found"}, code=404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", f'attachment; filename="{target.name}"')
            self.send_header("Content-Length", str(target.stat().st_size))
            self.end_headers()
            with target.open("rb") as f:
                shutil.copyfileobj(f, self.wfile, length=65536)
            return

        self._send_json({"error": "Not found"}, code=404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        route = parsed.path

        if not self._check_pin():
            self._send_json({"error": "Unauthorized"}, code=401)
            return

        length = int(self.headers.get("Content-Length") or "0")

        if route == "/api/clipboard":
            body = self.rfile.read(min(length, 512_000))
            try:
                data = json.loads(body.decode("utf-8", errors="ignore"))
                ok = _set_clipboard(str(data.get("text") or ""))
                self._send_json({"ok": ok})
            except Exception:
                self._send_json({"ok": False}, code=400)
            return

        if route == "/api/upload":
            DROP_DIR.mkdir(parents=True, exist_ok=True)
            fname = _safe_filename(self.headers.get("X-Filename") or "beam.bin")
            dest = _unique_path(DROP_DIR, fname)
            remaining = length
            try:
                with dest.open("wb") as out:
                    while remaining > 0:
                        chunk = self.rfile.read(min(65536, remaining))
                        if not chunk:
                            break
                        out.write(chunk)
                        remaining -= len(chunk)
                self._send_json({"ok": True, "saved": dest.name})
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)}, code=500)
            return

        self._send_json({"error": "Not found"}, code=404)


def _start_server(port: int = DEFAULT_PORT) -> str:
    with _STATE.lock:
        if _STATE.server is not None:
            url = f"http://{_STATE.lan_ip}:{_STATE.port}"
            return (
                f"[KIMOYO BEADS ALREADY ACTIVE]\n"
                f"Phone Browser URL: {url}\n"
                f"Vibranium PIN: {_STATE.pin}\n"
                f"Drop Folder: {DROP_DIR}\n{VOICE_CUE}"
            )

        DROP_DIR.mkdir(parents=True, exist_ok=True)
        lan_ip = _get_lan_ip()
        pin = f"{random.randint(1000, 9999)}"

        srv: ThreadingHTTPServer | None = None
        chosen_port = port
        for cand in (port, port + 1, port + 2, 0):
            try:
                srv = ThreadingHTTPServer(("0.0.0.0", cand), _KimoyoHandler)
                chosen_port = int(srv.server_address[1])
                break
            except OSError:
                continue

        if srv is None:
            return f"Kimoyo Beads: Local port bind nahi ho paya.\n{VOICE_CUE}"

        _STATE.server = srv
        _STATE.port = chosen_port
        _STATE.pin = pin
        _STATE.lan_ip = lan_ip

        t = threading.Thread(target=srv.serve_forever, name="kimoyo-beads-server", daemon=True)
        _STATE.thread = t
        t.start()

        url = f"http://{lan_ip}:{chosen_port}"
        return (
            f"[WAKANDA KIMOYO BEADS ONLINE]\n"
            f"1. Phone aur Laptop same Wi-Fi/Hotspot par rakho.\n"
            f"2. Phone browser mein kholo: {url}\n"
            f"3. Vibranium PIN daalo: {pin}\n"
            f"Drop Folder: {DROP_DIR}\n{VOICE_CUE}"
        )


def _stop_server() -> str:
    with _STATE.lock:
        if _STATE.server is None:
            return f"Kimoyo Beads pehle se offline hai.\n{VOICE_CUE}"
        try:
            _STATE.server.shutdown()
            _STATE.server.server_close()
        except Exception:
            pass
        _STATE.server = None
        _STATE.thread = None
        return f"[KIMOYO BEADS OFFLINE]\nWakanda Wi-Fi bridge safely shut down.\n{VOICE_CUE}"


def _status_server() -> str:
    with _STATE.lock:
        if _STATE.server is None:
            return f"Kimoyo Beads abhi offline hai. 'Kimoyo Beads start karo' bolo chalu karne ke liye.\n{VOICE_CUE}"
        cnt = len([p for p in DROP_DIR.iterdir() if p.is_file()]) if DROP_DIR.is_dir() else 0
        return (
            f"[KIMOYO BEADS STATUS — ONLINE]\n"
            f"URL: http://{_STATE.lan_ip}:{_STATE.port} | PIN: {_STATE.pin} | Files Ready: {cnt}\n{VOICE_CUE}"
        )


def _beam_file(file_arg: str) -> str:
    if not file_arg:
        return f"Kimoyo Beads: Kis file ko phone par beam karna hai? File ka naam ya path batao.\n{VOICE_CUE}"
    src = Path(file_arg).expanduser()
    if not src.is_file():
        cand = Path.home() / "Downloads" / file_arg
        if cand.is_file():
            src = cand
        else:
            return f"Kimoyo Beads: File nahi mili — {file_arg}\n{VOICE_CUE}"

    DROP_DIR.mkdir(parents=True, exist_ok=True)
    dest = _unique_path(DROP_DIR, src.name)
    shutil.copy2(src, dest)
    status_note = f"http://{_STATE.lan_ip}:{_STATE.port} (PIN: {_STATE.pin})" if _STATE.server else "Start Kimoyo Beads to download"
    return f"[KIMOYO FILE BEAMED]\n'{dest.name}' phone download ke liye ready hai! Link: {status_note}\n{VOICE_CUE}"


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "start").strip().lower()
        file_arg = str(p.get("file") or "").strip()
        try:
            port = int(p.get("port") or DEFAULT_PORT)
        except Exception:
            port = DEFAULT_PORT

        if action == "start":
            return _start_server(port=port)
        if action == "stop":
            return _stop_server()
        if action == "status":
            return _status_server()
        if action == "beam_file":
            return _beam_file(file_arg=file_arg)

        return f"Kimoyo Beads: Unknown action '{action}'.\n{VOICE_CUE}"
    except Exception as exc:
        return f"Kimoyo Beads error ({type(exc).__name__}): {exc}"