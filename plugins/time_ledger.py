"""
Plugin - Time Ledger: JARVIS keeps a private, local ledger of which program you
actually spend your day in, and answers by voice.

    "Start tracking my time"                  begins (see PRIVACY)
    "How was my day?" / "Where did my time go today?"
    "How was this week?"
    "Tell me when I pass 2 hours in Chrome"   a spoken nudge, once a day
    "Pause tracking" / "Resume" / "Stop tracking"
    "Forget today" / "Forget everything you tracked"

PRIVACY - this plugin watches what is on your screen, so it is deliberately plain:
  * It only starts when you ask. Nothing is recorded before "start tracking",
    and it does not restart by itself next time (the app has no startup hook for
    plugins), so say it when you begin your day.
  * It stores PROGRAM NAMES and seconds only ("chrome.exe: 5400"). No window
    titles, no web addresses, no screenshots, no keystrokes.
  * Everything stays in memory/time_ledger.json on this PC. Nothing is sent
    anywhere. Days older than 30 are deleted automatically.
  * You can pause, stop, or wipe it at any time by voice.
  * Because only the program is known, a browser is one program: "Chrome" covers
    every site. Limits therefore work per program, not per website.

HOW IT WORKS - a background thread looks at the front window every 5 seconds and
adds those seconds to that program's total for today. When you have not touched
the keyboard or mouse for 5 minutes it counts nothing (idle detection works on
Windows; on macOS and Linux the time counts even if you are idle). Windows,
macOS (osascript, may ask permission to control System Events) and Linux
(needs xdotool) are supported; psutil comes with JARVIS.

Install: copy this file into plugins/. Nothing else needs to change.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import threading
import time
from datetime import date, timedelta
from pathlib import Path

try:
    from core.paths import data_dir as _data_dir
except ImportError:          # a core older than core/paths.py
    _data_dir = lambda: Path(__file__).resolve().parent.parent

STATE_FILE = _data_dir() / "memory" / "time_ledger.json"

SAMPLE = 5           # seconds between looks at the front window
IDLE_LIMIT = 300     # seconds without input after which nothing is counted
FLUSH_EVERY = 60     # seconds between writes to disk
KEEP_DAYS = 30

PLUGIN = {
    "level": "basic",
    "label": "Time Ledger",
    "summary": "Tracks, privately and on this PC only, which programs you spend your day in.",
    "setup": [
        "Say: \"Start tracking my time.\" Only program names are stored, never titles or sites.",
        "Ask: \"How was my day?\" or \"How was this week?\"",
        "Say: \"Tell me when I pass 2 hours in Chrome.\"",
        "Say: \"Forget today\" or \"stop tracking\" any time.",
    ],
    "name": "time_ledger",
    "description": (
        "Time Ledger: a private, local log of which PROGRAMS the user spends time in on this computer. "
        "Use for: 'start tracking my time', 'how was my day', 'where did my time go', 'how much time did I "
        "spend in Chrome today', 'how was this week', 'tell me when I pass 2 hours in VS Code', 'pause "
        "tracking', 'stop tracking', 'forget today', 'delete everything you tracked'. The user may speak any "
        "language; match on meaning. action='start' begins tracking (only on request). action='stop' ends it. "
        "action='pause' / 'resume'. action='today' (the default) and action='week' report. "
        "action='limit' with app and minutes sets a once-a-day spoken nudge ('minutes' 0 removes it). "
        "action='forget' with scope 'today' or 'all'. It records program names only, never window titles or "
        "websites, so it cannot tell YouTube from other browser tabs. Not for water, pomodoro or calendar tools."
    ),
    "brief": "Private local log of time spent per program: start/stop, today and week reports, daily limits, forget.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["start", "stop", "pause", "resume", "today", "week", "limit", "forget"],
                "description": "What to do. Default 'today'.",
            },
            "app": {"type": "STRING", "description": "For limit: the program, e.g. 'chrome' or 'vs code'."},
            "minutes": {"type": "INTEGER", "description": "For limit: minutes per day; 0 removes the limit."},
            "scope": {"type": "STRING", "description": "For forget: 'today' or 'all'."},
        },
        "required": [],
    },
}

_lock = threading.Lock()
_live = {"running": False, "paused": False, "stop": None, "thread": None, "dirty": False}
_data: dict = {}

_NAMES = {
    "code": "VS Code", "chrome": "Chrome", "msedge": "Edge", "firefox": "Firefox", "brave": "Brave",
    "opera": "Opera", "explorer": "File Explorer", "whatsapp": "WhatsApp", "telegram": "Telegram",
    "spotify": "Spotify", "discord": "Discord", "python": "Python", "pythonw": "Python",
    "windowsterminal": "Terminal", "winword": "Word", "excel": "Excel", "powerpnt": "PowerPoint",
    "vlc": "VLC", "slack": "Slack", "zoom": "Zoom", "teams": "Teams", "notepad": "Notepad",
}


# ── data ─────────────────────────────────────────────────────────────────────

def _today() -> str:
    return date.today().isoformat()


def _fresh() -> dict:
    return {"days": {}, "limits": [], "notified": {"date": "", "keys": []}}


def _load() -> dict:
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError
    except Exception:
        data = _fresh()
    for k, v in _fresh().items():
        data.setdefault(k, v)
    return data


def _flush() -> None:
    with _lock:
        cutoff = (date.today() - timedelta(days=KEEP_DAYS)).isoformat()
        for d in [d for d in _data.get("days", {}) if d < cutoff]:
            del _data["days"][d]
        payload = json.dumps(_data, ensure_ascii=False)
        _live["dirty"] = False
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(payload, encoding="utf-8")
    except Exception:
        pass


def _pretty(proc: str) -> str:
    base = str(proc).rsplit(".", 1)[0] if "." in str(proc) else str(proc)
    key = base.lower().replace(" ", "")
    return _NAMES.get(key, base[:1].upper() + base[1:] if base else "Unknown")


def _aggregate(day: dict) -> dict:
    out: dict = {}
    for proc, secs in day.items():
        name = _pretty(proc)
        out[name] = out.get(name, 0) + int(secs)
    return out


def _fmt(seconds: float) -> str:
    seconds = int(seconds)
    if seconds < 60:
        return "under a minute"
    h, m = divmod(seconds // 60, 60)
    return f"{h}h {m:02d}m" if h else f"{m}m"


# ── looking at the screen ────────────────────────────────────────────────────

def _supported() -> bool:
    if sys.platform in ("win32", "darwin"):
        return True
    return bool(shutil.which("xdotool"))


def _foreground_app():
    """The program in front, or None (locked screen, nothing focused, not supported)."""
    try:
        import psutil
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            if not hwnd:
                return None
            pid = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if not pid.value:
                return None
            name = psutil.Process(pid.value).name()
            return None if name.lower() in ("lockapp.exe", "logonui.exe") else name
        if sys.platform == "darwin":
            out = subprocess.run(
                ["osascript", "-e",
                 'tell application "System Events" to get name of first application process '
                 "whose frontmost is true"],
                capture_output=True, text=True, timeout=3)
            return out.stdout.strip() or None
        if shutil.which("xdotool"):
            out = subprocess.run(["xdotool", "getactivewindow", "getwindowpid"],
                                 capture_output=True, text=True, timeout=3)
            pid = int(out.stdout.strip())
            return psutil.Process(pid).name()
    except Exception:
        return None
    return None


def _idle_seconds() -> float:
    """Seconds since the last key or mouse input (Windows only; 0 elsewhere)."""
    if sys.platform != "win32":
        return 0.0
    try:
        import ctypes
        from ctypes import wintypes

        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

        info = LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return 0.0
        now = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
        return ((now - info.dwTime) & 0xFFFFFFFF) / 1000.0
    except Exception:
        return 0.0


# ── the background loop ──────────────────────────────────────────────────────

def _say(player, instruction: str) -> None:
    if player and hasattr(player, "request_say"):
        try:
            player.request_say(instruction)
        except Exception:
            pass


def _log(player, msg: str) -> None:
    if player:
        try:
            player.write_log(msg)
        except Exception:
            pass


def _show(player, title: str, text: str) -> None:
    if player:
        try:
            player.show_content(title, text)
        except Exception:
            pass


def _due_limits(day: str) -> list:
    """Limits just crossed today (call with _lock held). Each is told once a day."""
    notified = _data["notified"]
    if notified.get("date") != day:
        notified["date"], notified["keys"] = day, []
    totals = _aggregate(_data["days"].get(day, {}))
    said = []
    for lim in _data.get("limits", []):
        key = str(lim.get("app", "")).strip().lower()
        minutes = int(lim.get("minutes") or 0)
        if not key or minutes <= 0 or key in notified["keys"]:
            continue
        spent = sum(s for name, s in totals.items() if key in name.lower())
        if spent >= minutes * 60:
            notified["keys"].append(key)
            said.append(
                f"Gently tell the user they have now spent {_fmt(spent)} in {lim.get('app')} today, "
                f"which is the limit of {minutes} minutes they asked to be reminded about. "
                "One short, friendly sentence."
            )
    return said


def _loop(player, stop: threading.Event) -> None:
    last_flush = time.monotonic()
    try:
        while not stop.wait(SAMPLE):
            try:
                if not _live["paused"] and _idle_seconds() < IDLE_LIMIT:
                    app = _foreground_app()
                    if app:
                        with _lock:
                            day = _today()
                            bucket = _data["days"].setdefault(day, {})
                            bucket[app] = bucket.get(app, 0) + SAMPLE
                            _live["dirty"] = True
                            due = _due_limits(day)
                        for line in due:
                            _say(player, line)
                if _live["dirty"] and time.monotonic() - last_flush >= FLUSH_EVERY:
                    _flush()
                    last_flush = time.monotonic()
            except Exception:
                pass
    finally:
        _flush()
        with _lock:
            _live["running"] = False


# ── reports ──────────────────────────────────────────────────────────────────

def _bars(items: list, total: float) -> str:
    lines = []
    for name, secs in items:
        n = max(1, round(10 * secs / total)) if total else 0
        lines.append(f"{name[:16]:<16} {'█' * n}{'░' * (10 - n)}  {_fmt(secs)}")
    return "\n".join(lines)


def _report_today(player) -> str:
    with _lock:
        agg = _aggregate(_data["days"].get(_today(), {}))
    state = "on" if _live["running"] and not _live["paused"] else ("paused" if _live["paused"] else "off")
    if not agg:
        return (f"Nothing is recorded for today yet (tracking is {state}). "
                "Say 'start tracking my time' to begin.")
    total = sum(agg.values())
    top = sorted(agg.items(), key=lambda kv: -kv[1])[:6]
    _show(player, "⏱ TIME LEDGER · TODAY", f"Active: {_fmt(total)}\n\n" + _bars(top, top[0][1]))
    spoken = ", ".join(f"{n} {_fmt(s)}" for n, s in top[:3])
    return f"Active time today: {_fmt(total)}. Most in: {spoken}. Tracking is {state}."


def _report_week(player) -> str:
    with _lock:
        days = {d: dict(v) for d, v in _data["days"].items()}
    since = [(date.today() - timedelta(days=i)).isoformat() for i in range(6, -1, -1)]
    per_day = [(d, sum(days.get(d, {}).values())) for d in since]
    merged: dict = {}
    for d in since:
        for name, secs in _aggregate(days.get(d, {})).items():
            merged[name] = merged.get(name, 0) + secs
    total = sum(s for _, s in per_day)
    if not total:
        return "Nothing is recorded for the last 7 days yet. Say 'start tracking my time' to begin."
    top = sorted(merged.items(), key=lambda kv: -kv[1])[:5]
    day_lines = "\n".join(f"{d[5:]}  {_fmt(s)}" for d, s in per_day)
    _show(player, "⏱ TIME LEDGER · 7 DAYS",
          f"Active: {_fmt(total)}\n\n{day_lines}\n\n" + _bars(top, top[0][1]))
    busiest = max(per_day, key=lambda kv: kv[1])
    spoken = ", ".join(f"{n} {_fmt(s)}" for n, s in top[:3])
    return (f"Last 7 days: {_fmt(total)} active in total. Busiest day {busiest[0]} with {_fmt(busiest[1])}. "
            f"Most in: {spoken}.")


# ── entry point ──────────────────────────────────────────────────────────────

def _start(player) -> str:
    if not _supported():
        return ("Sir, I cannot see the front window on this system. On Linux this needs "
                "'xdotool' (sudo apt install xdotool).")
    with _lock:
        if _live["running"]:
            _live["paused"] = False
            return "Time tracking is already on."
        _data.clear()
        _data.update(_load())
        stop = threading.Event()
        thread = threading.Thread(target=_loop, args=(player, stop), daemon=True, name="time-ledger")
        _live.update(running=True, paused=False, stop=stop, thread=thread)
    thread.start()
    _log(player, "JARVIS: Time Ledger started.")
    idle_note = "" if sys.platform == "win32" else " Idle time is not detected on this system."
    return ("Time tracking is on. It stores only program names and seconds, on this PC, and nothing "
            "leaves it. Say 'stop tracking' or 'forget today' any time." + idle_note)


def _forget(scope: str) -> str:
    scope = (scope or "today").strip().lower()
    with _lock:
        if not _data:
            _data.update(_load())
        if scope in ("all", "everything", "sab"):
            _data["days"] = {}
            _data["notified"] = {"date": "", "keys": []}
            what = "everything I had tracked"
        else:
            _data["days"].pop(_today(), None)
            what = "today's record"
    _flush()
    return f"Done, I deleted {what}."


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "today").strip().lower()

        if action == "start":
            return _start(player)

        if not _data:
            with _lock:
                _data.update(_load())

        if action == "stop":
            ev = _live.get("stop")
            if not _live["running"] or ev is None:
                return "Time tracking is not running."
            ev.set()
            return "Time tracking stopped. What was recorded is saved."
        if action == "pause":
            if not _live["running"]:
                return "Time tracking is not running."
            _live["paused"] = True
            return "Paused. Nothing is recorded until you say resume."
        if action == "resume":
            if not _live["running"]:
                return _start(player)
            _live["paused"] = False
            return "Resumed."
        if action == "limit":
            app = str(p.get("app") or "").strip()
            try:
                minutes = int(p.get("minutes"))
            except (TypeError, ValueError):
                return "Sir, tell me the program and how many minutes, for example 'Chrome, 120 minutes'."
            if not app:
                return "Sir, which program should I watch?"
            with _lock:
                _data["limits"] = [l for l in _data["limits"] if l.get("app", "").lower() != app.lower()]
                if minutes > 0:
                    _data["limits"].append({"app": app, "minutes": minutes})
            _flush()
            if minutes <= 0:
                return f"Removed the limit for {app}."
            note = "" if _live["running"] else " Tracking is off, so say 'start tracking my time' for it to work."
            return f"I will tell you once a day when you pass {minutes} minutes in {app}.{note}"
        if action == "forget":
            return _forget(str(p.get("scope") or "today"))
        if action == "week":
            return _report_week(player)
        return _report_today(player)
    except Exception as e:
        return f"Sir, the time ledger failed: {e}"
