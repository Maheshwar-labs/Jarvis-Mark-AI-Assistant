"""
plugins/stark_core.py — Tony Stark Core Intelligence Suite for JARVIS.

Unifies three core capabilities in one drop-in, guidelines-compliant plugin:
  1. Advanced Decision Making  — Fuses live PC telemetry, active app, memory,
     recent conversations, and upcoming routines to anticipate needs & propose
     or run safe next steps before you ask.
  2. Synchronous Multi-Modal   — Lightweight background watcher that combines
     screen state (change-triggered, low CPU), hand/gesture state (from shared
     _hands.SERVICE without fighting for the camera), presence, and recent voice
     context into unified situational awareness.
  3. Universal Digital Control — Single command router across local PC tools,
     smart-home/IoT (Home Assistant, MQTT, HTTP webhooks for home/car/office/
     Android Tasker), and multi-environment scenes with safety guardrails.

Drop into `plugins/stark_core.py` and restart JARVIS. Zero extra dependencies.
"""
from __future__ import annotations

import atexit
import inspect
import json
import math
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

# ── Plugin Declaration (auto-discovered by core/plugin_loader.py) ────────────

PLUGIN = {
    "name": "stark_core",
    "tier": 1,
    "brief": (
        "Tony Stark core: anticipate needs, sync voice+screen+gesture awareness, "
        "and control PC, home, car, phone, and office devices together."
    ),
    "description": (
        "Unified Tony Stark intelligence module with three capabilities: "
        "(1) Advanced Decision Making ('anticipate'): analyzes active apps, system load, "
        "memory, recent chats, and upcoming routines to predict needs and prepare workflows; "
        "(2) Synchronous Multi-Modal Understanding ('watch_start', 'watch_stop', 'sync_snapshot'): "
        "combines voice context, screen changes, and live hand/presence cues in real time; "
        "(3) Universal Digital Control ('control', 'run_scene', 'register_device', 'list_devices', "
        "'save_scene'): orchestrates PC tools, smart home, car/office/Android webhooks, and MQTT "
        "devices together across environments. Call 'status' to check current state."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": (
                    "anticipate | watch_start | watch_stop | sync_snapshot | "
                    "control | run_scene | register_device | list_devices | "
                    "save_scene | status"
                ),
            },
            "goal": {
                "type": "STRING",
                "description": (
                    "User's current goal, scenario, or multi-device command "
                    "(e.g. 'prepare for JEE physics study', 'turn on desk lamp and open Chrome', "
                    "'what should I do next?')."
                ),
            },
            "scene": {
                "type": "STRING",
                "description": (
                    "Scene name for run_scene/save_scene: "
                    "deep_work | study_mode | cinema_mode | leaving_home | welcome_home "
                    "or any custom scene name."
                ),
            },
            "environment": {
                "type": "STRING",
                "description": "Device environment: home | car | office | phone | pc | digital.",
            },
            "device_name": {
                "type": "STRING",
                "description": "Friendly name of a device when registering or controlling it.",
            },
            "protocol": {
                "type": "STRING",
                "description": "For register_device: http | mqtt | jarvis_tool.",
            },
            "endpoint": {
                "type": "STRING",
                "description": (
                    "URL (for http webhook/Tasker/Home Assistant), 'host:port/topic' (for mqtt), "
                    "or JARVIS tool name (for jarvis_tool)."
                ),
            },
            "payload": {
                "type": "STRING",
                "description": "Optional JSON string or command payload for device/scene execution.",
            },
            "auto_execute": {
                "type": "BOOLEAN",
                "description": "If true during 'anticipate', automatically run safe preparation steps.",
            },
            "interval_sec": {
                "type": "NUMBER",
                "description": "Polling interval in seconds for watch_start (default 8, min 4).",
            },
        },
        "required": ["action"],
    },
}

# ── Paths & Safety Boundaries ────────────────────────────────────────────────

_BASE_DIR = Path(__file__).resolve().parents[1]
_STATE_FILE = _BASE_DIR / "memory" / "stark_core_state.json"
_STATE_LOCK = threading.Lock()

# Never run these automatically from anticipatory planning or multi-step chains
_BLOCKED_AUTONOMOUS_TOOLS = {
    "shutdown_jarvis",
    "send_message",
    "gmail_control",
    "whatsapp_call",
    "whatsapp_guard",
    "file_controller",
    "dev_agent",
    "code_helper",
    "stark_core",
}

_BLOCKED_SETTINGS_ACTIONS = {
    "shutdown", "restart", "sleep", "lock", "logoff", "toggle_wifi", "wifi_off",
}

_DEFAULT_SCENES: dict[str, dict[str, Any]] = {
    "deep_work": {
        "description": "Quiet focus environment on PC and connected smart devices.",
        "steps": [
            {"kind": "jarvis_tool", "tool": "computer_settings", "args": {"action": "volume_set", "level": 25}},
            {"kind": "jarvis_tool", "tool": "pomodoro", "args": {"action": "start"}},
        ],
    },
    "study_mode": {
        "description": "Distraction-free study session with focus timer and moderate volume.",
        "steps": [
            {"kind": "jarvis_tool", "tool": "computer_settings", "args": {"action": "volume_set", "level": 35}},
            {"kind": "jarvis_tool", "tool": "pomodoro", "args": {"action": "start"}},
        ],
    },
    "cinema_mode": {
        "description": "Dim lights (if registered) and set comfortable playback volume.",
        "steps": [
            {"kind": "jarvis_tool", "tool": "computer_settings", "args": {"action": "volume_set", "level": 70}},
        ],
    },
    "leaving_home": {
        "description": "Prepare devices when heading out (switches off registered home devices).",
        "steps": [],
    },
    "welcome_home": {
        "description": "Welcome routine across PC and registered home devices.",
        "steps": [
            {"kind": "jarvis_tool", "tool": "weather_report", "args": {}},
        ],
    },
}


# ── Persistent State (never touches config/api_keys.json) ────────────────────

def _load_state() -> dict[str, Any]:
    with _STATE_LOCK:
        try:
            if _STATE_FILE.is_file():
                data = json.loads(_STATE_FILE.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    data.setdefault("devices", {})
                    data.setdefault("scenes", {})
                    return data
        except Exception as exc:
            print(f"[StarkCore] state load fallback: {exc}")
        return {"devices": {}, "scenes": {}}


def _save_state(state: dict[str, Any]) -> None:
    with _STATE_LOCK:
        try:
            _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = _STATE_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(_STATE_FILE)
        except Exception as exc:
            print(f"[StarkCore] state save error: {exc}")


# ── Safe UI Helpers ──────────────────────────────────────────────────────────

def _ui_log(player, text: str) -> None:
    if player is not None and callable(getattr(player, "write_log", None)):
        try:
            player.write_log(str(text))
        except Exception:
            pass


def _ui_content(player, title: str, text: str) -> None:
    if player is not None and callable(getattr(player, "show_content", None)):
        try:
            player.show_content(str(title)[:48], str(text)[:3900])
        except Exception:
            pass


def _ui_say(player, instruction: str) -> None:
    if player is not None and callable(getattr(player, "request_say", None)):
        try:
            player.request_say(str(instruction))
        except Exception:
            pass


def _safe_catalog(player) -> list[dict]:
    if player is not None and callable(getattr(player, "tool_catalog", None)):
        try:
            return list(player.tool_catalog() or [])
        except Exception:
            return []
    return []


def _safe_run_tool(player, name: str, args: dict, allow_sensitive: bool = False) -> tuple[str, str]:
    """Run a JARVIS tool via player.run_tool with autonomous safety checks.
    Returns (status: 'done'|'blocked'|'failed', detail)."""
    if player is None or not callable(getattr(player, "run_tool", None)):
        return "failed", "tool runner unavailable"
    clean_name = str(name or "").strip()
    args = dict(args or {})

    if not allow_sensitive:
        if clean_name in _BLOCKED_AUTONOMOUS_TOOLS:
            return "blocked", f"skipped '{clean_name}' (requires direct user confirmation)"
        if clean_name == "computer_settings":
            act = str(args.get("action") or "").lower().strip()
            if act in _BLOCKED_SETTINGS_ACTIONS:
                return "blocked", f"skipped computer_settings '{act}' (irreversible action)"

    try:
        out = str(player.run_tool(clean_name, args) or "").strip()
        low = out.lower()
        if low.startswith(("failed", "error", "unknown tool", "tool '")):
            return "failed", out[:180]
        return "done", (out[:180] if out else "completed")
    except Exception as exc:
        return "failed", f"{type(exc).__name__}: {exc}"


# ── Safe Gemini Wrapper (always via core.gemini) ─────────────────────────────

def _gemini_json(prompt: str) -> Optional[dict]:
    try:
        from core import gemini
        res = gemini.as_json(prompt, tier=gemini.SMART)
        return res if isinstance(res, dict) else None
    except Exception as exc:
        print(f"[StarkCore] gemini.as_json failed: {exc}")
        return None


def _gemini_text(prompt: str, image_bytes: Optional[bytes] = None) -> Optional[str]:
    try:
        from core import gemini
        if image_bytes:
            # Auto-detect if this Mark's core.gemini supports image input
            for fn_name in ("vision", "analyze_image", "text"):
                fn = getattr(gemini, fn_name, None)
                if not callable(fn):
                    continue
                try:
                    sig = inspect.signature(fn)
                    for kw in ("image", "image_bytes", "images", "media"):
                        if kw in sig.parameters:
                            val = [image_bytes] if kw in ("images", "media") else image_bytes
                            out = fn(prompt, **{kw: val})
                            if out:
                                return str(out).strip()
                except Exception:
                    continue
        out = gemini.text(prompt, tier=gemini.FAST)
        return str(out).strip() if out else None
    except Exception as exc:
        print(f"[StarkCore] gemini.text failed: {exc}")
        return None


# ── Context & Multi-Modal Sensing (Lightweight, CPU-Friendly) ────────────────

def _capture_screen_metrics() -> dict[str, Any]:
    """Capture a tiny downscaled screen frame via mss + numpy for change detection."""
    info: dict[str, Any] = {
        "captured": False,
        "brightness": None,
        "resolution": "",
        "thumb": None,
        "jpeg": None,
    }
    try:
        import mss
        import numpy as np
        with mss.mss() as sct:
            mon = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
            raw = sct.grab(mon)
            arr = np.asarray(raw)[:, :, :3]  # BGR
            h, w = arr.shape[:2]
            info["resolution"] = f"{w}x{h}"
            # Downscale by slicing (zero heavy resize cost) to ~160x90
            step_y = max(1, h // 90)
            step_x = max(1, w // 160)
            thumb = arr[::step_y, ::step_x, :].astype(np.float32)
            info["thumb"] = thumb
            info["brightness"] = round(float(thumb.mean() / 255.0), 3)
            info["captured"] = True
    except Exception as exc:
        info["error"] = f"{type(exc).__name__}: {exc}"
    return info


def _active_window_info() -> dict[str, Any]:
    out = {"active_title": "", "open_windows": []}
    try:
        import pygetwindow as gw
        active = gw.getActiveWindow()
        if active and getattr(active, "title", ""):
            out["active_title"] = str(active.title).strip()[:120]
        titles = [
            str(t).strip()[:70]
            for t in gw.getAllTitles()
            if t and str(t).strip()
        ]
        # Deduplicate preserving order
        seen = set()
        uniq = []
        for t in titles:
            if t not in seen:
                seen.add(t)
                uniq.append(t)
        out["open_windows"] = uniq[:12]
    except Exception:
        pass
    return out


def _system_telemetry() -> dict[str, Any]:
    tel: dict[str, Any] = {"time": datetime.now().strftime("%A %H:%M")}
    try:
        import psutil
        tel["cpu_pct"] = round(float(psutil.cpu_percent(interval=0.1)), 1)
        vm = psutil.virtual_memory()
        tel["ram_pct"] = round(float(vm.percent), 1)
        tel["ram_free_gb"] = round(float(vm.available / (1024 ** 3)), 2)
        bat = psutil.sensors_battery()
        if bat is not None:
            tel["battery_pct"] = round(float(bat.percent), 0)
            tel["plugged_in"] = bool(bat.power_plugged)
        procs = []
        for p in psutil.process_iter(["name", "memory_percent"]):
            try:
                mp = float(p.info.get("memory_percent") or 0.0)
                if mp >= 2.0:
                    procs.append((mp, str(p.info.get("name") or "")))
            except Exception:
                continue
        procs.sort(reverse=True)
        tel["heavy_apps"] = [f"{name} ({mp:.1f}%)" for mp, name in procs[:5]]
    except Exception:
        pass
    return tel


def _gesture_and_presence_state() -> dict[str, Any]:
    """Reads live hand/gesture cues from shared _hands.SERVICE (never grabs camera)
    and away/active state from core.presence."""
    state: dict[str, Any] = {"hands_active": False, "hand_poses": [], "presence": "active"}
    try:
        from plugins import _hands as hands_mod
        if hands_mod.SERVICE.running():
            hands, _frame, ts = hands_mod.SERVICE.latest()
            if hands and (time.monotonic() - ts) < 1.5:
                state["hands_active"] = True
                state["hand_poses"] = [
                    {"side": h.side, "pose": h.pose, "pinching": bool(h.pinching)}
                    for h in hands
                ]
    except Exception:
        pass
    try:
        from core import situation
        desc = situation.describe() if callable(getattr(situation, "describe", None)) else ""
        if desc:
            state["presence"] = str(desc)[:200]
    except Exception:
        pass
    return state


def _memory_and_schedule_context() -> dict[str, Any]:
    ctx: dict[str, Any] = {"memory": "", "recent_chat": "", "upcoming_routines": []}
    try:
        from memory.memory_manager import load_memory, format_memory_for_prompt
        mem = load_memory()
        ctx["memory"] = str(format_memory_for_prompt(mem) or "")[:900]
    except Exception:
        pass
    try:
        from memory import conversations
        ctx["recent_chat"] = str(conversations.prompt_block() or "")[:900]
    except Exception:
        pass
    try:
        from core.routines import desktop as routines_desktop
        eng = routines_desktop.engine()
        if eng is not None:
            now_ts = time.time()
            upcoming = []
            for r in eng.list():
                nxt = r.get("next_ts")
                if r.get("enabled") and not r.get("system") and nxt and float(nxt) >= now_ts:
                    mins = int((float(nxt) - now_ts) // 60)
                    upcoming.append((mins, str(r.get("name") or r.get("text") or "")[:60]))
            upcoming.sort()
            ctx["upcoming_routines"] = [f"in {m}m: {n}" for m, n in upcoming[:5]]
    except Exception:
        pass
    return ctx


def _build_full_context(goal: str = "") -> dict[str, Any]:
    win = _active_window_info()
    tel = _system_telemetry()
    vis = _gesture_and_presence_state()
    mem = _memory_and_schedule_context()
    scr = _capture_screen_metrics()
    state = _load_state()
    return {
        "goal": goal,
        "telemetry": tel,
        "window": win,
        "visual_cues": vis,
        "screen": {
            "captured": scr.get("captured", False),
            "resolution": scr.get("resolution", ""),
            "brightness": scr.get("brightness"),
        },
        "memory": mem["memory"],
        "recent_chat": mem["recent_chat"],
        "upcoming_routines": mem["upcoming_routines"],
        "registered_devices": list(state.get("devices", {}).keys()),
    }


# ── Pillar 2: Synchronous Multi-Modal Background Watcher ─────────────────────

class _MultiModalWatcher:
    """Runs on a single daemon thread. Detects meaningful screen/app/gesture
    shifts and fuses them with recent voice context without spamming CPU or API."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._player = None
        self._interval = 8.0
        self._last_thumb = None
        self._last_title = ""
        self._last_pose = ""
        self._last_say_ts = 0.0
        self._latest_summary = "Watcher not started yet."
        self._events_seen = 0

    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive() and not self._stop.is_set())

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "running": self.running(),
                "interval_sec": self._interval,
                "events_seen": self._events_seen,
                "latest_summary": self._latest_summary,
            }

    def start(self, player, interval_sec: float = 8.0) -> str:
        with self._lock:
            self._player = player
            self._interval = max(4.0, min(60.0, float(interval_sec or 8.0)))
            if self.running():
                return f"Multi-modal watcher is already active (checking every {self._interval:.0f}s)."
            self._stop.clear()
            self._last_thumb = None
            self._thread = threading.Thread(
                target=self._loop, name="stark-multimodal-watch", daemon=True
            )
            self._thread.start()
        _ui_log(player, f"SYS: Stark Multi-Modal Sync started ({self._interval:.0f}s interval).")
        return (
            f"Multi-modal awareness is now active. I am syncing your screen, active apps, "
            f"hand cues, and voice context every {self._interval:.0f} seconds."
        )

    def stop(self) -> str:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        return "Multi-modal watcher stopped."

    def _loop(self) -> None:
        import numpy as np

        while not self._stop.is_set():
            try:
                win = _active_window_info()
                title = win.get("active_title", "")
                scr = _capture_screen_metrics()
                vis = _gesture_and_presence_state()

                thumb = scr.get("thumb")
                diff_score = 0.0
                if thumb is not None and self._last_thumb is not None and thumb.shape == self._last_thumb.shape:
                    diff_score = float(np.mean(np.abs(thumb - self._last_thumb)) / 255.0)
                if thumb is not None:
                    self._last_thumb = thumb

                pose_str = ",".join(
                    f"{h['side']}:{h['pose']}" for h in vis.get("hand_poses", [])
                )
                title_changed = bool(title and title != self._last_title)
                pose_changed = bool(pose_str and pose_str != self._last_pose)
                screen_shifted = diff_score >= 0.09

                self._last_title = title or self._last_title
                self._last_pose = pose_str

                if title_changed or screen_shifted or pose_changed:
                    self._handle_shift(title, diff_score, pose_str, scr.get("brightness"))
            except Exception as exc:
                print(f"[StarkCore] watcher loop error: {exc}")

            self._stop.wait(self._interval)

    def _handle_shift(self, title: str, diff_score: float, pose_str: str, brightness: Optional[float]) -> None:
        now = time.monotonic()
        tel = _system_telemetry()
        mem = _memory_and_schedule_context()

        # Always keep a zero-cost local summary up to date
        parts = [f"Window: {title or 'Desktop'}"]
        if pose_str:
            parts.append(f"Hands: {pose_str}")
        if tel.get("cpu_pct") is not None:
            parts.append(f"CPU {tel['cpu_pct']}% / RAM {tel['ram_pct']}%")
        summary = " | ".join(parts)

        with self._lock:
            self._events_seen += 1
            self._latest_summary = summary

        # Proactive voice alert only on meaningful cues + strict 90s cooldown
        if now - self._last_say_ts < 90.0:
            return

        urgent_hint = ""
        low_title = title.lower()
        if any(k in low_title for k in ("error", "exception", "crash", "traceback", "not responding")):
            urgent_hint = f"Possible error window detected: '{title}'."
        elif (tel.get("ram_pct") or 0) >= 88.0:
            urgent_hint = f"RAM is critically high at {tel['ram_pct']}% while using '{title}'."
        elif (tel.get("battery_pct") is not None and not tel.get("plugged_in")
              and tel["battery_pct"] <= 15):
            urgent_hint = f"Battery is low at {tel['battery_pct']:.0f}%."

        if not urgent_hint:
            return

        self._last_say_ts = now
        prompt = (
            "You are JARVIS monitoring the user's live workspace.\n"
            f"Signal: {urgent_hint}\n"
            f"Live state: {summary}\n"
            f"Recent chat: {mem['recent_chat'][:300]}\n"
            "Write ONE concise, calm, helpful proactive sentence in the user's language offering concrete help. "
            "If nothing is needed, return NONE."
        )
        advice = _gemini_text(prompt) or urgent_hint
        if advice and advice.upper().strip() != "NONE":
            _ui_content(self._player, "MULTI-MODAL SYNC ALERT", f"{summary}\n\n{advice}")
            _ui_say(
                self._player,
                f"[PROACTIVE MULTI-MODAL INSIGHT] {advice} — Speak this briefly to the user.",
            )


_WATCHER = _MultiModalWatcher()
atexit.register(_WATCHER.stop)


# ── Pillar 1: Advanced Decision Making Engine ────────────────────────────────

def _fallback_anticipation(ctx: dict[str, Any]) -> dict[str, Any]:
    """Deterministic zero-API reasoning fallback when offline or rate-limited."""
    tel = ctx["telemetry"]
    title = ctx["window"].get("active_title") or "Desktop"
    insights = []
    next_steps = []

    if (tel.get("ram_pct") or 0) >= 80:
        insights.append(f"RAM load is high ({tel['ram_pct']}%) — heavy apps: {', '.join(tel.get('heavy_apps', [])[:3])}.")
        next_steps.append("Close unused browser tabs or heavy background apps to keep performance smooth.")
    if (tel.get("cpu_pct") or 0) >= 80:
        insights.append(f"CPU load is spiked at {tel['cpu_pct']}%.")
    if ctx["upcoming_routines"]:
        insights.append("Upcoming schedule: " + "; ".join(ctx["upcoming_routines"][:2]) + ".")
        next_steps.append(f"Prepare ahead for: {ctx['upcoming_routines'][0]}.")
    if any(k in title.lower() for k in ("code", "pycharm", "python", "cmd", "powershell", "github")):
        insights.append(f"Active coding session detected in '{title}'.")
        next_steps.append("Keep distractions muted and save/commit progress periodically.")
    elif any(k in title.lower() for k in ("pdf", "jee", "physics", "chem", "math", "youtube", "lecture")):
        insights.append(f"Study/learning session detected in '{title}'.")
        next_steps.append("Start a 25-minute Pomodoro block and keep formula notes handy.")

    if not insights:
        insights.append(f"Workspace is steady on '{title}' (CPU {tel.get('cpu_pct', '?')}%, RAM {tel.get('ram_pct', '?')}%).")
    if not next_steps:
        next_steps.append("Ready for your next task — ask me to activate study mode, deep work, or multi-modal watch.")

    return {
        "situation": f"Working in {title}",
        "anticipated_needs": insights,
        "recommended_actions": next_steps,
        "safe_tools": [],
        "spoken_summary": f"Current focus is {title}. {insights[0]} {next_steps[0]}",
    }


def _run_anticipation(goal: str, auto_execute: bool, player) -> str:
    ctx = _build_full_context(goal)
    catalog = _safe_catalog(player)
    safe_tool_names = [
        t.get("name") for t in catalog
        if isinstance(t, dict) and t.get("name") and t.get("name") not in _BLOCKED_AUTONOMOUS_TOOLS
    ][:25]

    prompt = (
        "You are JARVIS's Advanced Decision Engine.\n"
        "Analyze the live workspace, system load, user memory, recent conversation, and upcoming schedule.\n"
        "Anticipate what the user will need next BEFORE they ask.\n\n"
        f"CONTEXT:\n{json.dumps(ctx, ensure_ascii=False)[:2600]}\n\n"
        f"SAFE AVAILABLE TOOLS: {safe_tool_names}\n\n"
        "Return ONLY valid JSON with these exact keys:\n"
        "{\n"
        '  "situation": "1-line summary of what is happening right now",\n'
        '  "anticipated_needs": ["2-4 predicted upcoming needs or risks"],\n'
        '  "recommended_actions": ["2-4 concrete, high-value next steps"],\n'
        '  "safe_tools": [{"tool": "tool_name", "args": {}}],\n'
        '  "spoken_summary": "2 concise sentences summarizing the key insight and best next step"\n'
        "}\n"
        "Only put strictly non-destructive, immediately helpful tools in safe_tools (max 2)."
    )
    plan = _gemini_json(prompt) or _fallback_anticipation(ctx)

    executed_lines = []
    if auto_execute and isinstance(plan.get("safe_tools"), list):
        for step in plan["safe_tools"][:2]:
            if not isinstance(step, dict):
                continue
            tname = str(step.get("tool") or "").strip()
            targs = step.get("args") if isinstance(step.get("args"), dict) else {}
            if not tname:
                continue
            st, msg = _safe_run_tool(player, tname, targs, allow_sensitive=False)
            executed_lines.append(f"• {tname}: [{st}] {msg}")

    lines = [
        f"SITUATION: {plan.get('situation', 'Active workspace')}",
        "",
        "ANTICIPATED NEEDS:",
        *[f"  • {item}" for item in (plan.get("anticipated_needs") or [])],
        "",
        "RECOMMENDED NEXT STEPS:",
        *[f"  • {item}" for item in (plan.get("recommended_actions") or [])],
    ]
    if executed_lines:
        lines += ["", "AUTO-PREPARED:", *executed_lines]

    _ui_content(player, "STARK DECISION BRIEF", "\n".join(lines))
    spoken = str(plan.get("spoken_summary") or "Tactical brief is ready on screen.").strip()
    if executed_lines:
        spoken += f" Prepared {len(executed_lines)} safe step(s)."
    return spoken


# ── Pillar 3: Universal Digital Control Engine ───────────────────────────────

def _dispatch_device(dev: dict[str, Any], payload_obj: Any, player) -> tuple[str, str]:
    """Send a verified command to a registered home/car/office/phone/PC device."""
    proto = str(dev.get("protocol") or "http").lower().strip()
    endpoint = str(dev.get("endpoint") or "").strip()

    if proto == "http":
        if not endpoint.startswith(("http://", "https://")):
            return "failed", f"invalid HTTP URL '{endpoint}'"
        try:
            import requests
            body = payload_obj if isinstance(payload_obj, dict) else {"command": str(payload_obj or "trigger")}
            resp = requests.post(endpoint, json=body, timeout=6)
            if 200 <= resp.status_code < 300:
                return "done", f"HTTP {resp.status_code}"
            return "failed", f"HTTP {resp.status_code}: {resp.text[:80]}"
        except Exception as exc:
            return "failed", f"HTTP request error: {exc}"

    if proto == "mqtt":
        # Endpoint format: host:port/topic/path  or  host/topic/path
        if "/" not in endpoint:
            return "failed", "MQTT endpoint must be 'host[:port]/topic'"
        host_port, topic = endpoint.split("/", 1)
        host, _, port_str = host_port.partition(":")
        port = int(port_str) if port_str.isdigit() else 1883
        try:
            import paho.mqtt.publish as mqtt_pub
            msg = json.dumps(payload_obj) if isinstance(payload_obj, (dict, list)) else str(payload_obj or "ON")
            mqtt_pub.single(topic, payload=msg, hostname=host, port=port, keepalive=10)
            return "done", f"published to mqtt://{host}:{port}/{topic}"
        except ImportError:
            return "failed", "paho-mqtt is not installed"
        except Exception as exc:
            return "failed", f"MQTT error: {exc}"

    if proto == "jarvis_tool":
        args = payload_obj if isinstance(payload_obj, dict) else {}
        return _safe_run_tool(player, endpoint, args, allow_sensitive=False)

    return "failed", f"unsupported protocol '{proto}'"


def _execute_scene(scene_name: str, player) -> str:
    key = str(scene_name or "").lower().strip().replace(" ", "_")
    state = _load_state()
    scenes = {**_DEFAULT_SCENES, **state.get("scenes", {})}
    spec = scenes.get(key)
    if not spec:
        avail = ", ".join(sorted(scenes.keys()))
        return f"Scene '{scene_name}' not found. Available scenes: {avail}."

    results = []
    for step in spec.get("steps", []):
        kind = str(step.get("kind") or "jarvis_tool")
        if kind == "jarvis_tool":
            st, msg = _safe_run_tool(player, step.get("tool", ""), step.get("args") or {})
            results.append((step.get("tool", "tool"), st, msg))
        elif kind == "device":
            dname = str(step.get("device") or "")
            dev = state.get("devices", {}).get(dname.lower())
            if dev:
                st, msg = _dispatch_device(dev, step.get("payload"), player)
                results.append((dname, st, msg))
            else:
                results.append((dname, "failed", "device not registered"))

    # Also trigger environment-matched registered devices for home/leaving scenes
    if key in ("leaving_home", "welcome_home", "cinema_mode"):
        cmd = "off" if key == "leaving_home" else ("dim" if key == "cinema_mode" else "on")
        for dkey, dev in state.get("devices", {}).items():
            if str(dev.get("environment") or "").lower() == "home":
                st, msg = _dispatch_device(dev, {"scene": key, "state": cmd}, player)
                results.append((dev.get("name", dkey), st, msg))

    if not results:
        return (
            f"Scene '{key}' has no configured devices or steps yet. "
            "Register a home, car, or office device first or save custom steps to this scene."
        )

    done_n = sum(1 for _, st, _ in results if st == "done")
    report = "\n".join(f"• {name}: [{st.upper()}] {msg}" for name, st, msg in results)
    _ui_content(player, f"UNIVERSAL SCENE — {key.upper()}", report)
    return f"Scene '{key}' finished: {done_n} of {len(results)} actions verified."


def _universal_control(goal: str, device_name: str, payload_raw: str, player) -> str:
    state = _load_state()
    devices = state.get("devices", {})

    # Direct dispatch if user named a registered external device
    if device_name:
        dev = devices.get(device_name.lower().strip())
        if dev is not None:
            try:
                payload_obj = json.loads(payload_raw) if payload_raw else {"command": goal or "trigger"}
            except Exception:
                payload_obj = {"command": payload_raw or goal or "trigger"}
            st, msg = _dispatch_device(dev, payload_obj, player)
            _ui_content(player, f"DEVICE — {dev['name'].upper()}", f"Status: {st.upper()}\nDetail: {msg}")
            return f"{dev['name']} ({dev.get('environment', 'digital')}): {st} — {msg}."

    if not goal:
        return "Tell me what you want to control across your PC, home, car, phone, or office."

    # Plan cross-environment orchestration using available JARVIS tools + registered devices
    catalog = [
        {"name": t.get("name"), "brief": (t.get("brief") or t.get("description") or "")[:120]}
        for t in _safe_catalog(player)
        if isinstance(t, dict) and t.get("name") and t.get("name") not in _BLOCKED_AUTONOMOUS_TOOLS
    ][:28]

    prompt = (
        "You are JARVIS's Universal Digital Control Router.\n"
        f"USER COMMAND: {goal}\n"
        f"REGISTERED EXTERNAL DEVICES: {json.dumps(devices, ensure_ascii=False)[:1000]}\n"
        f"AVAILABLE LOCAL TOOLS: {json.dumps(catalog, ensure_ascii=False)[:2200]}\n\n"
        "Convert the command into up to 4 safe, concrete steps across PC tools and registered devices.\n"
        "Return ONLY valid JSON:\n"
        "{\n"
        '  "steps": [\n'
        '    {"kind": "jarvis_tool", "tool": "name", "args": {}},\n'
        '    {"kind": "device", "device": "registered_device_key", "payload": {}}\n'
        "  ],\n"
        '  "missing": "optional short note if a requested device is not yet registered"\n'
        "}"
    )
    plan = _gemini_json(prompt)
    if not plan or not isinstance(plan.get("steps"), list):
        return (
            "I could not map that command to a connected device or tool automatically. "
            "Try registering your smart device first or naming a specific app or scene."
        )

    outcomes = []
    for step in plan["steps"][:4]:
        if not isinstance(step, dict):
            continue
        kind = str(step.get("kind") or "jarvis_tool")
        if kind == "device":
            dkey = str(step.get("device") or "").lower().strip()
            dev = devices.get(dkey)
            if not dev:
                outcomes.append((dkey or "device", "failed", "not registered"))
            else:
                st, msg = _dispatch_device(dev, step.get("payload"), player)
                outcomes.append((dev.get("name", dkey), st, msg))
        else:
            tname = str(step.get("tool") or "").strip()
            targs = step.get("args") if isinstance(step.get("args"), dict) else {}
            if tname:
                st, msg = _safe_run_tool(player, tname, targs, allow_sensitive=False)
                outcomes.append((tname, st, msg))

    missing = str(plan.get("missing") or "").strip()
    lines = [f"COMMAND: {goal}", ""]
    lines += [f"• {name}: [{st.upper()}] {msg}" for name, st, msg in outcomes]
    if missing:
        lines += ["", f"NOTE: {missing}"]
    _ui_content(player, "UNIVERSAL CONTROL", "\n".join(lines))

    if not outcomes:
        return missing or "No matching connected devices or tools were found for that command."
    done_n = sum(1 for _, st, _ in outcomes if st == "done")
    reply = f"Universal control executed: {done_n} of {len(outcomes)} actions verified."
    if missing:
        reply += f" {missing}"
    return reply


# ── Background Worker Helper (keeps run() fast per AGENTS.md) ────────────────

def _run_async_or_sync(player, label: str, work_fn, ack_msg: str) -> str:
    """If player exists, run heavy LLM/network work on a daemon thread and speak
    the result via player.request_say(). If player is None (tests/headless), run inline."""
    if player is None:
        return str(work_fn())

    def _job():
        try:
            res = str(work_fn() or "Done.")
            _ui_say(
                player,
                f"[STARK_CORE RESULT — {label}] {res} — Summarize this briefly to the user in their language.",
            )
        except Exception as exc:
            _ui_log(player, f"ERR: stark_core ({label}) — {exc}")

    threading.Thread(target=_job, name=f"stark-{label}", daemon=True).start()
    return ack_msg


# ── Main Plugin Entry Point ──────────────────────────────────────────────────

def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "status").lower().strip()
        goal = str(params.get("goal") or "").strip()
        scene = str(params.get("scene") or "").strip()
        env = str(params.get("environment") or "home").lower().strip()
        dev_name = str(params.get("device_name") or "").strip()
        protocol = str(params.get("protocol") or "http").lower().strip()
        endpoint = str(params.get("endpoint") or "").strip()
        payload_raw = str(params.get("payload") or "").strip()
        auto_exec = bool(params.get("auto_execute", False))
        interval = float(params.get("interval_sec") or 8.0)

        # ── 1. Advanced Decision Making ──────────────────────────────────────
        if action in ("anticipate", "analyze", "decide", "predict"):
            return _run_async_or_sync(
                player,
                "decision",
                lambda: _run_anticipation(goal, auto_exec, player),
                "Analyzing your workspace, memory, and schedule to anticipate your next move.",
            )

        # ── 2. Synchronous Multi-Modal Understanding ─────────────────────────
        if action in ("watch_start", "start_watch", "multimodal_on"):
            return _WATCHER.start(player, interval_sec=interval)

        if action in ("watch_stop", "stop_watch", "multimodal_off"):
            return _WATCHER.stop()

        if action in ("sync_snapshot", "snapshot", "multimodal_now"):
            def _snap():
                ctx = _build_full_context(goal or "Give a synchronized multi-modal situational update.")
                prompt = (
                    "Combine the user's screen state, active app, hand/presence cues, system health, "
                    "and recent conversation into a sharp 2-sentence Tony Stark style tactical status.\n"
                    f"DATA:\n{json.dumps(ctx, ensure_ascii=False)[:2200]}"
                )
                txt = _gemini_text(prompt) or (
                    f"Active on {ctx['window'].get('active_title') or 'Desktop'}, "
                    f"CPU {ctx['telemetry'].get('cpu_pct', '?')}%, RAM {ctx['telemetry'].get('ram_pct', '?')}%."
                )
                _ui_content(
                    player,
                    "SYNCHRONOUS MULTI-MODAL SNAPSHOT",
                    f"Window: {ctx['window'].get('active_title') or 'Desktop'}\n"
                    f"Hands: {ctx['visual_cues'].get('hand_poses') or 'None'}\n"
                    f"CPU/RAM: {ctx['telemetry'].get('cpu_pct', '?')}% / {ctx['telemetry'].get('ram_pct', '?')}%\n\n"
                    f"{txt}",
                )
                return txt

            return _run_async_or_sync(
                player,
                "snapshot",
                _snap,
                "Syncing your screen, visual cues, and recent voice context now.",
            )

        # ── 3. Universal Digital Control ─────────────────────────────────────
        if action == "register_device":
            if not dev_name or not endpoint:
                return "Please provide both device_name and endpoint (HTTP URL, MQTT host/topic, or tool name)."
            if protocol not in ("http", "mqtt", "jarvis_tool"):
                return "Supported protocols are 'http', 'mqtt', and 'jarvis_tool'."
            state = _load_state()
            state["devices"][dev_name.lower()] = {
                "name": dev_name,
                "environment": env,
                "protocol": protocol,
                "endpoint": endpoint,
                "added_at": datetime.now().isoformat(timespec="seconds"),
            }
            _save_state(state)
            return f"Registered {dev_name} under {env} using {protocol}."

        if action == "list_devices":
            state = _load_state()
            devs = state.get("devices", {})
            scenes = sorted({**_DEFAULT_SCENES, **state.get("scenes", {})}.keys())
            if not devs:
                txt = (
                    "No external devices registered yet.\n"
                    "You can register Home Assistant/ESP32/Car/Android Tasker webhooks or MQTT topics.\n\n"
                    f"Available Scenes: {', '.join(scenes)}"
                )
                _ui_content(player, "UNIVERSAL DEVICE HUB", txt)
                return f"No external devices registered yet. Built-in scenes ready: {', '.join(scenes)}."
            lines = [
                f"• {d['name']} [{d.get('environment', 'digital')}] — {d['protocol']} → {d['endpoint']}"
                for d in devs.values()
            ]
            lines += ["", f"Scenes: {', '.join(scenes)}"]
            _ui_content(player, "UNIVERSAL DEVICE HUB", "\n".join(lines))
            return f"{len(devs)} connected device(s) listed on screen, plus {len(scenes)} scenes."

        if action == "save_scene":
            if not scene:
                return "Tell me a scene name to save."
            try:
                steps = json.loads(payload_raw) if payload_raw else []
            except Exception:
                return "Payload for save_scene must be a valid JSON list of steps."
            if not isinstance(steps, list):
                return "Steps must be a JSON list."
            state = _load_state()
            key = scene.lower().strip().replace(" ", "_")
            state["scenes"][key] = {"description": goal or f"Custom scene {scene}", "steps": steps}
            _save_state(state)
            return f"Saved custom scene '{key}' with {len(steps)} step(s)."

        if action == "run_scene":
            if not scene:
                return "Which scene should I activate? Options: deep_work, study_mode, cinema_mode, leaving_home, welcome_home."
            return _run_async_or_sync(
                player,
                f"scene-{scene}",
                lambda: _execute_scene(scene, player),
                f"Activating {scene.replace('_', ' ')} across your connected environment.",
            )

        if action == "control":
            return _run_async_or_sync(
                player,
                "control",
                lambda: _universal_control(goal, dev_name, payload_raw, player),
                "Routing your universal control command across connected tools and devices.",
            )

        # ── Status Overview ──────────────────────────────────────────────────
        w = _WATCHER.status()
        state = _load_state()
        devs_n = len(state.get("devices", {}))
        scenes_n = len({**_DEFAULT_SCENES, **state.get("scenes", {})})
        summary = (
            f"1. Decision Engine: Ready\n"
            f"2. Multi-Modal Sync: {'ACTIVE' if w['running'] else 'STANDBY'} "
            f"(events: {w['events_seen']}, last: {w['latest_summary']})\n"
            f"3. Universal Hub: {devs_n} external device(s), {scenes_n} scene(s)"
        )
        _ui_content(player, "STARK CORE STATUS", summary)
        return (
            f"Stark Core online. Multi-modal watcher is {'active' if w['running'] else 'on standby'}, "
            f"and {devs_n} external devices with {scenes_n} scenes are configured."
        )

    except Exception as exc:
        return f"Stark Core encountered an error: {exc}"