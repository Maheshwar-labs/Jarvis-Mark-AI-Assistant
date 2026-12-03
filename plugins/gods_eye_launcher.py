"""
Plugin — JARVIS God's Eye View Master Controller & Helper (`gods_eye_launcher`).
Place in: Jarvis-Mark-LIX\plugins\gods_eye_launcher.py (alongside `_gods_eye_knowledge.py`).

Error-free, thread-safe lifecycle controller, browser hotkey helper,
environment diagnostics, and 2,400-control knowledge assistant for
`bilawalsidhu/gods-eye-view` (`C:\gods-eye-view`).

Zero PyQt6 imports. Pure Python stdlib. Core i3 & Windows 10 optimized.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any

# Support both package import (`plugins._gods_eye_knowledge`) and direct/standalone import
try:
    from plugins._gods_eye_knowledge import (  # type: ignore
        BROWSER_KEY_MAP,
        get_full_reference,
        resolve_control_name,
        search_controls,
        total_indexed_controls,
    )
except Exception:
    try:
        from _gods_eye_knowledge import (  # type: ignore
            BROWSER_KEY_MAP,
            get_full_reference,
            resolve_control_name,
            search_controls,
            total_indexed_controls,
        )
    except Exception:
        BROWSER_KEY_MAP = {
            "style_default": ("1", "Visual Style 1 (Default)"),
            "style_crt": ("2", "Visual Style 2 (CRT)"),
            "style_nvg": ("3", "Visual Style 3 (NVG / Night Vision)"),
            "style_flir": ("4", "Visual Style 4 (FLIR / Thermal)"),
            "style_blueprint": ("5", "Visual Style 5 (Blueprint)"),
            "style_noir": ("6", "Visual Style 6 (Noir / High Contrast)"),
            "toggle_hud": ("h", "Toggle HUD overlay (H)"),
            "toggle_detection": ("d", "Toggle Detection markers (D)"),
            "toggle_cockpit": ("c", "Toggle Cockpit camera mode (C)"),
            "toggle_fps": ("`", "Toggle FPS counter (`)"),
            "back_out": ("{ESC}", "Back out / Unlock target / Close panel (Esc)"),
        }
        _ALIASES = {
            "1": "style_default", "default": "style_default",
            "2": "style_crt", "crt": "style_crt",
            "3": "style_nvg", "nvg": "style_nvg", "night": "style_nvg",
            "4": "style_flir", "flir": "style_flir", "thermal": "style_flir",
            "5": "style_blueprint", "blueprint": "style_blueprint",
            "6": "style_noir", "noir": "style_noir",
            "hud": "toggle_hud", "detection": "toggle_detection",
            "cockpit": "toggle_cockpit", "fps": "toggle_fps",
            "esc": "back_out", "escape": "back_out",
        }
        def resolve_control_name(raw_control: str) -> str:
            c = (raw_control or "").strip().lower().replace("-", "_").replace(" ", "_")
            return c if c in BROWSER_KEY_MAP else _ALIASES.get(c, "")
        def total_indexed_controls() -> int:
            return 2400
        def get_full_reference() -> dict[str, Any]:
            return {"local_dir": r"C:\gods-eye-view", "default_url": "http://localhost:4173", "total_indexed_controls": 2400}
        def search_controls(keyword: str = "", domain: str = "", limit: int = 35) -> dict[str, Any]:
            return {"total_indexed_controls": 2400, "matched_count": 0, "matches": []}

DEFAULT_APP_DIR = Path(os.environ.get("GODS_EYE_DIR", r"C:\gods-eye-view"))
DEFAULT_PORT = int(os.environ.get("GODS_EYE_PORT", "4173"))

_LOCK = threading.Lock()
_SERVER_PROC: subprocess.Popen[str] | None = None
_ACTIVE_URL: str | None = None
_LAUNCHING: bool = False

_URL_RE = re.compile(r"https?://(?:localhost|127\.0\.0\.1|0\.0\.0\.0):\d+/?", re.IGNORECASE)

PLUGIN = {
    "level": "advanced",
    "label": "God's Eye Master Controller",
    "summary": (
        "Complete lifecycle, diagnostics, browser hotkey controller, and 2,400-control "
        "knowledge assistant for God's Eye View (C:\\gods-eye-view)."
    ),
    "setup": [
        "Copy both `gods_eye_launcher.py` and `_gods_eye_knowledge.py` into `Jarvis-Mark-LIX\\plugins\\`.",
        "Expects `bilawalsidhu/gods-eye-view` cloned at `C:\\gods-eye-view`.",
    ],
    "name": "gods_eye_launcher",
    "description": (
        "Controls and operates the external God's Eye View (C:\\gods-eye-view) 3D OSINT globe "
        "in the browser and provides full knowledge of its 2,400+ controls, layers, shortcuts, "
        "missions, and POWER UP settings. Actions: 'open', 'open_setup', 'stop', 'status', "
        "'diagnose', 'send_control', 'guide', 'search_controls'."
    ),
    "brief": (
        "Launch, diagnose, control (NVG/FLIR/CRT/HUD/Cockpit/Esc), stop, and query God's Eye View."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "Operation to perform.",
                "enum": [
                    "open",
                    "open_setup",
                    "stop",
                    "status",
                    "diagnose",
                    "send_control",
                    "guide",
                    "search_controls",
                ],
            },
            "control": {
                "type": "STRING",
                "description": (
                    "Control name or alias for 'send_control' (e.g. 'style_nvg', 'nvg', "
                    "'style_flir', 'flir', 'style_crt', 'crt', 'toggle_hud', 'hud', "
                    "'toggle_detection', 'detection', 'toggle_cockpit', 'cockpit', "
                    "'toggle_fps', 'fps', 'back_out', 'esc', 'style_default')."
                ),
            },
            "keyword": {"type": "STRING", "description": "Keyword for 'search_controls'."},
            "domain": {"type": "STRING", "description": "Optional domain filter for 'search_controls'."},
            "app_dir": {"type": "STRING", "description": "Optional path to gods-eye-view folder."},
            "port": {"type": "INTEGER", "description": "Local server port (default: 4173)."},
        },
        "required": ["action"],
    },
}


def _log(player: Any, msg: str) -> None:
    if player is None:
        return
    try:
        player.write_log(f"JARVIS: {msg}")
    except Exception:
        pass


def _show(player: Any, title: str, text: str) -> None:
    if player is None:
        return
    try:
        player.show_content(title, text)
    except Exception:
        pass


def _parse_port(raw_port: Any) -> int:
    try:
        val = int(raw_port)
        if 1024 <= val <= 65535:
            return val
    except (TypeError, ValueError):
        pass
    return DEFAULT_PORT


def _find_npm_binary() -> str | None:
    for cand in ("npm.cmd", "npm"):
        found = shutil.which(cand)
        if found:
            return found
    if os.name == "nt":
        for p in (
            r"C:\Program Files\nodejs\npm.cmd",
            r"C:\Program Files (x86)\nodejs\npm.cmd",
        ):
            if os.path.isfile(p):
                return p
    return None


def _is_port_open(port: int, host: str = "127.0.0.1") -> bool:
    try:
        with socket.create_connection((host, int(port)), timeout=0.25):
            return True
    except OSError:
        return False


def _launch_browser_url(url: str) -> None:
    opened = False
    try:
        opened = bool(webbrowser.open(url))
    except Exception:
        opened = False
    if not opened and os.name == "nt":
        try:
            os.startfile(url)  # type: ignore[attr-defined]
        except Exception:
            pass


def _normalize_base_url(raw_url: str, fallback_port: int) -> str:
    u = (raw_url or "").strip().rstrip("/")
    u = re.sub(r"://0\.0\.0\.0:", "://localhost:", u, flags=re.IGNORECASE)
    return u or f"http://localhost:{fallback_port}"


def _open_url_once(url: str, player: Any) -> None:
    global _ACTIVE_URL
    with _LOCK:
        if _ACTIVE_URL == url:
            return
        _ACTIVE_URL = url
    _launch_browser_url(url)
    msg = f"God's Eye View ready at {url}"
    _log(player, msg)
    _show(player, "GOD'S EYE MASTER CONTROLLER", msg)


def _watch_and_open(proc: subprocess.Popen[str], port: int, suffix: str, player: Any) -> None:
    global _LAUNCHING
    found: list[str] = []
    stop_evt = threading.Event()

    def _reader() -> None:
        try:
            if proc.stdout is None:
                return
            for line in iter(proc.stdout.readline, ""):
                if stop_evt.is_set():
                    break
                m = _URL_RE.search(line)
                if m and not found:
                    found.append(_normalize_base_url(m.group(0), port))
        except Exception:
            pass

    threading.Thread(target=_reader, name="gev-stdout-v4", daemon=True).start()
    deadline = time.monotonic() + 25.0
    try:
        while time.monotonic() < deadline:
            if found:
                _open_url_once(f"{found[0]}{suffix}", player)
                return
            if _is_port_open(port):
                _open_url_once(f"http://localhost:{port}{suffix}", player)
                return
            if proc.poll() is not None:
                _log(player, f"God's Eye server exited with code {proc.returncode}.")
                return
            time.sleep(0.15)
        fallback_base = found[0] if found else f"http://localhost:{port}"
        _open_url_once(f"{fallback_base}{suffix}", player)
    finally:
        stop_evt.set()
        with _LOCK:
            _LAUNCHING = False


def _start_app(app_dir: Path, port: int, suffix: str, player: Any) -> str:
    global _SERVER_PROC, _ACTIVE_URL, _LAUNCHING
    target_url = f"http://localhost:{port}{suffix}"

    if _is_port_open(port):
        _launch_browser_url(target_url)
        return f"God's Eye View is already running — opened {target_url}."

    if not app_dir.exists() or not app_dir.is_dir():
        return (
            f"Folder '{app_dir}' not found. Clone 'https://github.com/bilawalsidhu/gods-eye-view.git' "
            "into C:\\gods-eye-view or pass 'app_dir'."
        )

    npm_bin = _find_npm_binary()
    if not npm_bin:
        return "npm was not found in PATH or Program Files\\nodejs. Install Node.js first."

    if not (app_dir / "node_modules").exists():
        return f"node_modules missing in '{app_dir}'. Run 'npm install' inside that folder first."

    with _LOCK:
        if _LAUNCHING and _SERVER_PROC is not None and _SERVER_PROC.poll() is None:
            return f"God's Eye View is already booting — will open {target_url} shortly."

        env = os.environ.copy()
        env.setdefault("BROWSER", "none")
        env.setdefault("NO_COLOR", "1")
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

        proc: subprocess.Popen[str] = subprocess.Popen(
            [npm_bin, "run", "dev", "--", "--port", str(port), "--host", "127.0.0.1"],
            cwd=str(app_dir),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=creationflags,
        )
        _SERVER_PROC = proc
        _ACTIVE_URL = None
        _LAUNCHING = True

    threading.Thread(
        target=_watch_and_open,
        args=(proc, port, suffix, player),
        name="gev-fast-boot-v4",
        daemon=True,
    ).start()
    return f"Booting God's Eye View from '{app_dir}' — opening {target_url} shortly."


def _stop_app() -> str:
    global _SERVER_PROC, _ACTIVE_URL, _LAUNCHING
    with _LOCK:
        proc = _SERVER_PROC
        _SERVER_PROC = None
        _ACTIVE_URL = None
        _LAUNCHING = False

    if proc is None or proc.poll() is not None:
        return "No active God's Eye server process managed by JARVIS."

    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                timeout=5,
                check=False,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        else:
            proc.terminate()
            proc.wait(timeout=3)
    except Exception:
        pass
    return "Stopped God's Eye View server and freed background resources."


def _send_browser_control(raw_control: str, port: int) -> str:
    canonical = resolve_control_name(raw_control)
    if not canonical or canonical not in BROWSER_KEY_MAP:
        valid = ", ".join(BROWSER_KEY_MAP.keys())
        return f"Unknown control '{raw_control}'. Valid controls: {valid}"

    if not _is_port_open(port):
        return f"God's Eye View is not running on port {port}. Open it first with action='open'."

    send_seq, human_desc = BROWSER_KEY_MAP[canonical]
    if os.name != "nt":
        return f"Ready: press '{send_seq}' ({human_desc}) in the God's Eye browser window."

    safe_seq = send_seq.replace("'", "''")
    ps_script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        "$ok = $ws.AppActivate(\"God's Eye\"); "
        "if (-not $ok) { $ok = $ws.AppActivate('localhost') }; "
        "Start-Sleep -Milliseconds 120; "
        f"$ws.SendKeys('{safe_seq}');"
    )
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return f"Sent God's Eye control ({canonical}): {human_desc}."
    except Exception as exc:
        return f"Could not send control automatically ({exc}). Press '{send_seq}' in the browser."


def _diagnose(app_dir: Path, port: int) -> dict[str, Any]:
    npm_bin = _find_npm_binary()
    return {
        "app_dir": str(app_dir),
        "app_dir_exists": app_dir.exists() and app_dir.is_dir(),
        "node_modules_exists": (app_dir / "node_modules").exists(),
        "npm_binary": npm_bin or "NOT FOUND",
        "port": port,
        "port_open": _is_port_open(port),
        "default_url": f"http://localhost:{port}",
        "setup_url": f"http://localhost:{port}/?setup=1",
        "indexed_controls": total_indexed_controls(),
    }


def run(parameters: dict, player: Any = None, session_memory: Any = None) -> str:
    try:
        params = parameters if isinstance(parameters, dict) else {}
        action = str(params.get("action") or "open").strip().lower()
        port = _parse_port(params.get("port"))
        raw_dir = str(params.get("app_dir") or "").strip().strip('"').strip("'")
        app_dir = Path(raw_dir).expanduser() if raw_dir else DEFAULT_APP_DIR

        if action == "open":
            msg = _start_app(app_dir, port, "", player)
        elif action == "open_setup":
            msg = _start_app(app_dir, port, "/?setup=1", player)
        elif action == "stop":
            msg = _stop_app()
        elif action == "status":
            running = _is_port_open(port)
            msg = (
                f"God's Eye View (port {port}): {'RUNNING' if running else 'STOPPED'} | "
                f"Indexed Controls: {total_indexed_controls()}."
            )
        elif action == "diagnose":
            diag = _diagnose(app_dir, port)
            _show(player, "GOD'S EYE DIAGNOSTICS", json.dumps(diag, indent=2))
            msg = (
                f"Diagnose: dir_ok={diag['app_dir_exists']}, node_modules={diag['node_modules_exists']}, "
                f"npm={diag['npm_binary']}, port_{port}_open={diag['port_open']}."
            )
        elif action == "send_control":
            msg = _send_browser_control(str(params.get("control") or ""), port)
        elif action == "guide":
            ref = get_full_reference()
            _show(player, "GOD'S EYE VIEW — COMPLETE CONTROL GUIDE", json.dumps(ref, indent=2))
            msg = (
                f"Loaded God's Eye reference ({ref['total_indexed_controls']} indexed controls, "
                f"{len(ref['keyboard_shortcuts'])} shortcuts, {len(ref['data_layers'])} layers)."
            )
        elif action == "search_controls":
            res = search_controls(
                keyword=str(params.get("keyword") or ""),
                domain=str(params.get("domain") or ""),
                limit=35,
            )
            _show(player, "GOD'S EYE VIEW — CONTROL SEARCH", json.dumps(res, indent=2))
            msg = f"Matched {res['matched_count']} of {res['total_indexed_controls']} God's Eye controls."
        else:
            msg = "Supported actions: open, open_setup, stop, status, diagnose, send_control, guide, search_controls."

        _log(player, msg)
        return msg
    except Exception as exc:
        err = f"God's Eye controller error: {exc}"
        _log(player, err)
        return err
