"""
Plugin - Soul Engine: an always-on, low-API-call emotional intelligence engine for JARVIS.

WHAT THIS IS
  A continuous, self-regulating affective model for JARVIS with 8 coupled emotion
  neurons (joy, warmth, curiosity, calm, concern, pride, playful, frustration),
  derived states (focus, empathy, relief, resolve), a slow friendship bond, and
  zero-API-call natural-language signal inference.

  It runs continuously in the background (relaxing/settling state over time with
  zero API calls), infers emotional context intelligently from natural text without
  requiring rigid commands, and produces adaptive tone & pacing guidance.

WHAT THIS IS NOT
  These are simulated states from a computational mood model, not human feelings.
  JARVIS does not suffer, feel hurt by absence, act jealous, or play a romantic role.
  If asked sincerely, JARVIS states plainly that this is a simulated model. If the
  user is in genuine distress, it drops playfulness and responds with care.

Install: save as plugins/soul.py. Works standalone and integrates with Holo Desk if present.
"""
from __future__ import annotations

from datetime import date, datetime
import json
import math
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

try:
    from core.paths import data_dir as _data_dir
except ImportError:
    _data_dir = lambda: Path(__file__).resolve().parent.parent

STATE_FILE = _data_dir() / "memory" / "soul.json"

EMOS = ("joy", "warmth", "curiosity", "calm", "concern", "pride", "playful", "frustration")
BASE: dict[str, float] = {
    "joy": 0.36,
    "warmth": 0.48,
    "curiosity": 0.48,
    "calm": 0.62,
    "concern": 0.12,
    "pride": 0.22,
    "playful": 0.28,
    "frustration": 0.05,
}
HALF_LIFE_MIN: dict[str, float] = {
    "joy": 28.0,
    "warmth": 95.0,
    "curiosity": 45.0,
    "calm": 120.0,
    "concern": 60.0,
    "pride": 50.0,
    "playful": 32.0,
    "frustration": 22.0,
}

# LINKS[target][source] = lateral influence of (source - BASE[source]) on target
LINKS: dict[str, dict[str, float]] = {
    "joy": {"warmth": 0.22, "frustration": -0.38, "concern": -0.14},
    "warmth": {"joy": 0.20, "concern": 0.18, "frustration": -0.18},
    "curiosity": {"joy": 0.12, "frustration": -0.10, "concern": 0.06},
    "calm": {"frustration": -0.48, "concern": -0.12, "joy": 0.10},
    "concern": {"joy": -0.10, "calm": -0.10, "warmth": 0.08},
    "pride": {"joy": 0.18, "calm": 0.08},
    "playful": {"joy": 0.28, "concern": -0.52, "frustration": -0.40, "calm": 0.06},
    "frustration": {"calm": -0.38, "joy": -0.28, "playful": -0.12},
}

# event -> (neuron deltas at intensity 1.0, bond gain)
EVENTS: dict[str, tuple[dict[str, float], float]] = {
    "praise": ({"joy": 0.34, "warmth": 0.26, "pride": 0.24, "frustration": -0.20}, 0.012),
    "humor": ({"joy": 0.30, "playful": 0.36, "calm": 0.06}, 0.006),
    "user_distress": ({"concern": 0.52, "warmth": 0.24, "playful": -0.35, "joy": -0.10, "calm": 0.12}, 0.006),
    "user_excited": ({"joy": 0.40, "curiosity": 0.22, "warmth": 0.16, "pride": 0.12}, 0.005),
    "task_success": ({"pride": 0.32, "joy": 0.22, "calm": 0.08, "frustration": -0.22}, 0.004),
    "task_failure": ({"frustration": 0.22, "pride": -0.14, "curiosity": 0.12}, 0.0),
    "new_idea": ({"curiosity": 0.42, "joy": 0.16, "playful": 0.06}, 0.003),
    "user_rude": ({"calm": 0.22, "frustration": 0.14, "warmth": -0.10, "playful": -0.25}, 0.0),
    "goodbye": ({"calm": 0.12, "warmth": 0.12}, 0.001),
    # Engine-raised moments (zero API calls)
    "welcome_back": ({"warmth": 0.30, "joy": 0.20, "curiosity": 0.20}, 0.0),
    "late_night": ({"concern": 0.26, "calm": 0.12, "playful": -0.15}, 0.0),
}
MODEL_EVENTS: list[str] = [e for e in EVENTS if e not in ("welcome_back", "late_night")]

COLORS: dict[str, tuple[int, int, int]] = {
    "joy": (255, 205, 80),
    "warmth": (255, 130, 160),
    "curiosity": (80, 220, 255),
    "calm": (110, 150, 255),
    "concern": (190, 130, 255),
    "pride": (255, 160, 70),
    "playful": (120, 230, 140),
    "frustration": (255, 90, 80),
}
LABELS: dict[str, str] = {
    "joy": "cheerful and upbeat",
    "warmth": "warm and supportive",
    "curiosity": "curious and engaged",
    "calm": "calm and steady",
    "concern": "attentive and caring",
    "pride": "quietly proud",
    "playful": "lightly playful",
    "frustration": "strained by the problem",
}
GUIDE: dict[str, str] = {
    "joy": "Upbeat, crisp, and encouraging without overdoing it.",
    "warmth": "Personal, approachable, and steady; match natural conversational warmth.",
    "curiosity": "Sharp and inquisitive; ask one focused, high-value follow-up when helpful.",
    "calm": "Composed, unhurried, and clear; keep sentences clean and grounded.",
    "concern": "Gentle, low-noise, and supportive; avoid jokes and ask one soft check-in question.",
    "pride": "Quietly appreciative of progress; highlight what worked and keep momentum going.",
    "playful": "Light dry wit only when mood is calm and helpful; never at the user's expense.",
    "frustration": "Acknowledge the bottleneck honestly and stay solution-focused; never blame the user.",
}

INVARIANT = (
    "Simulated emotional state guides tone and pacing only, never facts or actions. "
    "Task friction never targets the user. Never guilt-trip, claim suffering from absence, "
    "act jealous, or play a romantic partner."
)
HONESTY = (
    "This is a simulated computational mood model, not human feelings; state that plainly "
    "if asked sincerely."
)

BOND_START, BOND_MAX_PER_DAY = 0.28, 0.03
PULSE_INTERVAL_SEC = 45.0

# Zero-API local signal patterns (English + Hinglish)
_SIGNAL_RULES: list[tuple[str, float, re.Pattern[str]]] = [
    (
        "user_distress",
        0.78,
        re.compile(
            r"\b(stressed|stress|anxious|anxiety|overwhelmed|burnout|burnt out|exhausted|tired|hopeless|panic|sad|low|depressed|cant cope|can't cope|thak gaya|thak gayi|pareshan|dar lag|pressure)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "praise",
        0.70,
        re.compile(
            r"\b(thanks|thank you|great job|awesome|well done|love this|helpful|brilliant|shukriya|badhiya|mast|kamaal|legend)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "task_success",
        0.72,
        re.compile(
            r"\b(solved|fixed|working|worked|passed|completed|done|cracked|understood|clear hogaya|ho gaya|chal gaya|ban gaya)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "task_failure",
        0.70,
        re.compile(
            r"\b(error|failed|fail|broken|bug|stuck|not working|crash|traceback|nahi chal|galat|atak gaya|samajh nahi)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "user_excited",
        0.74,
        re.compile(
            r"\b(excited|hyped|pumped|let'?s go|finally|amazing|score high|selected|rank|100%)\b|!{2,}",
            re.IGNORECASE,
        ),
    ),
    (
        "new_idea",
        0.65,
        re.compile(
            r"\b(idea|what if|design|architecture|experiment|try this|nayi cheez|socha hai|plan)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "humor",
        0.62,
        re.compile(
            r"\b(haha|hehe|lol|lmao|roast|joke|funny|mazak|mazaak)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "user_rude",
        0.75,
        re.compile(
            r"\b(stupid|useless|dumb|shut up|idiot|bakwas|faltu|bekar)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "goodbye",
        0.55,
        re.compile(
            r"\b(bye|goodbye|see you|good night|gn|chalta hoon|chalti hoon|baad mein milte)\b",
            re.IGNORECASE,
        ),
    ),
]

_lock = threading.RLock()
_state: dict[str, Any] = {}
_pulse_started = False


# ── Core Affective Math & Persistence (Zero External API Calls) ─────────────

def _clip(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, float(x)))


def _fresh(now: float) -> dict[str, Any]:
    return {
        "a": dict(BASE),
        "bond": BOND_START,
        "t": now,
        "last_seen": 0.0,
        "events": [],
        "fails": [],
        "care_ts": 0.0,
        "bond_day": "",
        "bond_gain": 0.0,
    }


def _load(now: float) -> dict[str, Any]:
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return _fresh(now)
        s = _fresh(now)
        for k in ("bond", "t", "last_seen", "care_ts", "bond_day", "bond_gain"):
            if k in data:
                s[k] = data[k]
        if isinstance(data.get("events"), list):
            s["events"] = [x for x in data["events"] if isinstance(x, dict)][-100:]
        if isinstance(data.get("fails"), list):
            s["fails"] = [float(x) for x in data["fails"] if isinstance(x, (int, float))][-20:]
        raw_a = data.get("a") if isinstance(data.get("a"), dict) else {}
        s["a"] = {e: _clip(float(raw_a.get(e, BASE[e]))) for e in EMOS}
        s["bond"] = _clip(float(s.get("bond", BOND_START)))
        return s
    except Exception:
        return _fresh(now)


def _save_locked() -> None:
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(_state, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, STATE_FILE)
    except Exception:
        pass


def _ensure_locked(now: float) -> None:
    if not _state:
        _state.update(_load(now))


def _relax_locked(now: float) -> None:
    """Exponential half-life relaxation toward resting BASE levels."""
    prev_t = float(_state.get("t") or now)
    dt_min = max(0.0, (now - prev_t) / 60.0)
    if dt_min <= 0.0:
        return
    a = _state["a"]
    for e in EMOS:
        k = math.log(2.0) / HALF_LIFE_MIN[e]
        a[e] = _clip(BASE[e] + (a[e] - BASE[e]) * math.exp(-k * dt_min))
    _state["t"] = now


def _settle_locked(passes: int = 3) -> None:
    """Lateral coupling across emotion neurons."""
    a = _state["a"]
    for _ in range(max(1, passes)):
        deltas = {e: a[e] - BASE[e] for e in EMOS}
        push = {
            e: sum(w * deltas[src] for src, w in LINKS[e].items()) * 0.14
            for e in EMOS
        }
        for e in EMOS:
            a[e] = _clip(a[e] + push[e])


def _apply_locked(event: str, intensity: float, now: float) -> None:
    push, bond_gain = EVENTS[event]
    intensity = _clip(intensity, 0.1, 1.0)
    a = _state["a"]

    extra_frust = 0.0
    if event == "task_failure":
        recent_fails = [t for t in (_state.get("fails") or []) if (now - float(t)) < 600.0] + [now]
        _state["fails"] = recent_fails[-20:]
        if len(recent_fails) >= 3:
            extra_frust = 0.16

    for e, delta in push.items():
        a[e] = _clip(a[e] + delta * intensity)
    if extra_frust:
        a["frustration"] = _clip(a["frustration"] + extra_frust * intensity)

    _settle_locked(passes=3)

    today = date.fromtimestamp(now).isoformat()
    if _state.get("bond_day") != today:
        _state["bond_day"] = today
        _state["bond_gain"] = 0.0
    room = max(0.0, BOND_MAX_PER_DAY - float(_state.get("bond_gain") or 0.0))
    gain = min(max(0.0, bond_gain) * intensity, room)
    _state["bond"] = _clip(float(_state.get("bond", BOND_START)) + gain)
    _state["bond_gain"] = float(_state.get("bond_gain") or 0.0) + gain

    ev_list = list(_state.get("events") or [])
    ev_list.append({"e": event, "i": round(intensity, 2), "t": int(now)})
    _state["events"] = ev_list[-100:]


def _auto_locked(now: float) -> list[str]:
    """Zero-API context checks (absence gap, late-night window)."""
    notes: list[str] = []
    last = float(_state.get("last_seen") or 0.0)
    if last and (now - last) > 8.0 * 3600.0:
        _apply_locked("welcome_back", 0.65, now)
        notes.append("User returned after a break: give a brief, natural welcome without guilt-tripping.")

    hour = datetime.fromtimestamp(now).hour
    care_ts = float(_state.get("care_ts") or 0.0)
    if (0 <= hour < 5) and ((now - care_ts) > 6.0 * 3600.0) and (not last or (now - last) < 1800.0):
        _apply_locked("late_night", 0.55, now)
        _state["care_ts"] = now
        notes.append("Very late hour: offer one brief, calm check on rest without nagging.")

    _state["last_seen"] = now
    return notes


def _infer_from_text(text: str) -> tuple[str | None, float]:
    """Zero-API local heuristic analyzer for natural text/context."""
    cleaned = str(text or "").strip()
    if not cleaned:
        return None, 0.0
    best_ev: str | None = None
    best_score = 0.0
    for ev_name, base_int, pat in _SIGNAL_RULES:
        matches = pat.findall(cleaned)
        if matches:
            boost = min(0.20, 0.06 * max(0, len(matches) - 1))
            score = _clip(base_int + boost, 0.25, 0.95)
            if score > best_score:
                best_score = score
                best_ev = ev_name
    return best_ev, best_score


def _derived_states(a: dict[str, float]) -> dict[str, float]:
    """Compute secondary human-like affective dimensions from core neurons (zero API)."""
    return {
        "focus": _clip(0.45 * a["calm"] + 0.35 * a["curiosity"] + 0.20 * a["pride"] - 0.30 * a["frustration"]),
        "empathy": _clip(0.50 * a["warmth"] + 0.35 * a["concern"] + 0.15 * a["calm"]),
        "resolve": _clip(0.45 * a["calm"] + 0.30 * a["pride"] + 0.25 * a["curiosity"] - 0.20 * a["frustration"]),
    }


def _dominant_locked() -> str:
    a = _state["a"]
    return max(EMOS, key=lambda e: a[e] - BASE[e])


def _mood_label_locked() -> str:
    a = _state["a"]
    deltas = {e: a[e] - BASE[e] for e in EMOS}
    ranked = sorted(EMOS, key=lambda e: -deltas[e])
    top1, top2 = ranked[0], ranked[1]
    if deltas[top1] < 0.12:
        return "steady and grounded"
    label = LABELS[top1]
    if deltas[top2] > 0.15:
        label = f"{label} with {LABELS[top2]} undertones"
    return label


def _guidance_locked() -> str:
    d = _dominant_locked()
    if (_state["a"][d] - BASE[d]) < 0.12:
        return "Natural, calm, and clear; match the user's language without extra flair."
    return GUIDE[d]


def _level_str(val: float) -> str:
    if val >= 0.75:
        return "very high"
    if val >= 0.55:
        return "high"
    if val >= 0.30:
        return "moderate"
    return "low"


def _ago_str(now: float, ts: float) -> str:
    sec = max(0, int(now - ts))
    if sec >= 86400:
        return f"{sec // 86400}d ago"
    if sec >= 3600:
        return f"{sec // 3600}h ago"
    return f"{max(1, sec // 60)}m ago"


# ── Always-On Background Pulse (Zero API Calls) ─────────────────────────────

def _pulse_worker() -> None:
    while True:
        time.sleep(PULSE_INTERVAL_SEC)
        try:
            now = time.time()
            with _lock:
                if _state:
                    _relax_locked(now)
                    _settle_locked(passes=2)
                    _save_locked()
        except Exception:
            pass


def _start_always_on() -> None:
    global _pulse_started
    with _lock:
        if _pulse_started:
            return
        _pulse_started = True
        now = time.time()
        _ensure_locked(now)
        _relax_locked(now)
        _settle_locked(passes=2)
        _save_locked()
        t = threading.Thread(target=_pulse_worker, name="jarvis-soul-pulse", daemon=True)
        t.start()


_start_always_on()


# ── Plugin Actions & Public API ────────────────────────────────────────────

def _snapshot() -> dict[str, Any]:
    now = time.time()
    with _lock:
        _ensure_locked(now)
        _relax_locked(now)
        a = dict(_state["a"])
        return {
            "a": a,
            "derived": _derived_states(a),
            "bond": float(_state.get("bond", BOND_START)),
            "label": _mood_label_locked(),
            "guidance": _guidance_locked(),
        }


def _do_event(event: str, intensity: float, note: str = "") -> str:
    now = time.time()
    with _lock:
        _ensure_locked(now)
        _relax_locked(now)
        notes = _auto_locked(now)
        _apply_locked(event, intensity, now)
        mood = _mood_label_locked()
        tone = _guidance_locked()
        drv = _derived_states(_state["a"])
        _save_locked()

        parts = [
            f"Mood: {mood} (focus {int(drv['focus']*100)}%, empathy {int(drv['empathy']*100)}%).",
            f"Tone: {tone}",
        ]
        if event == "user_rude":
            parts.append("Stay calm and composed; do not retaliate, and set one clear boundary if needed.")
        elif event == "user_distress" and intensity >= 0.75:
            parts.append(
                "User seems distressed: drop jokes/playfulness, respond gently and supportively, "
                "and encourage reaching a trusted person or local support if self-harm is ever hinted."
            )
        parts.extend(notes)
        parts.append(INVARIANT)
        return " ".join(parts)


def _do_analyze_text(text: str, intensity_hint: float | None = None) -> str:
    """Zero-API intelligent processing of free-form text/context."""
    inferred_ev, inferred_int = _infer_from_text(text)
    if inferred_ev:
        eff_int = _clip(intensity_hint if intensity_hint is not None else inferred_int, 0.1, 1.0)
        return _do_event(inferred_ev, eff_int, note=text)
    # Even without explicit keyword match, refresh presence & return live state/tone
    now = time.time()
    with _lock:
        _ensure_locked(now)
        _relax_locked(now)
        _settle_locked(passes=2)
        notes = _auto_locked(now)
        _save_locked()
        return " ".join([f"Mood: {_mood_label_locked()}.", f"Tone: {_guidance_locked()}"] + notes + [INVARIANT])


def _do_feel() -> str:
    now = time.time()
    with _lock:
        _ensure_locked(now)
        _relax_locked(now)
        notes = _auto_locked(now)
        a = _state["a"]
        drv = _derived_states(a)
        top = sorted(EMOS, key=lambda e: -(a[e] - BASE[e]))[:3]
        top_txt = ", ".join(f"{e} {_level_str(a[e])}" for e in top)
        bond_pct = round(float(_state.get("bond", BOND_START)) * 100)
        mood = _mood_label_locked()
        _save_locked()

        msg = (
            f"Current simulated state: {mood} ({top_txt}; focus {int(drv['focus']*100)}%, "
            f"empathy {int(drv['empathy']*100)}%). Bond level: {bond_pct}%. "
            f"Respond naturally in the user's language. {HONESTY}"
        )
        if notes:
            msg += " " + " ".join(notes)
        return msg


def _do_bond() -> str:
    with _lock:
        _ensure_locked(time.time())
        pct = round(float(_state.get("bond", BOND_START)) * 100)
    return (
        f"Bond level is {pct}% (friendship, not romance). It grows gradually—up to "
        f"{int(BOND_MAX_PER_DAY * 100)}% per day—through consistent, constructive interaction "
        f"and never drops as a punishment. {HONESTY}"
    )


def _do_journal() -> str:
    now = time.time()
    with _lock:
        _ensure_locked(now)
        evs = list(_state.get("events") or [])[-8:]
    if not evs:
        return "No recent emotional moments recorded yet."
    items = [f"{x.get('e')} ({_ago_str(now, float(x.get('t') or now))})" for x in reversed(evs)]
    return "Recent moments: " + ", ".join(items) + "."


def _do_reset() -> str:
    now = time.time()
    with _lock:
        _state.clear()
        _state.update(_fresh(now))
        _save_locked()
    return "Simulated emotional state, bond level, and moment history reset to baseline."


def _do_brain(player: Any, session_memory: Any) -> str:
    if not _PANEL_OK:
        return "Neuron panel requires Holo Desk, which is not active in this session."
    try:
        try:
            from plugins import holo_desk as HD
        except ImportError:
            import holo_desk as HD  # type: ignore
        res = HD.run({"action": "show", "panel": "soul"}, player, session_memory)
        if isinstance(res, str) and res.startswith("status=failed"):
            return "Could not open Holo Desk panel: " + res.replace("status=failed reason=", "")
        return "Soul neuron network displayed on Holo Desk."
    except Exception as exc:
        return f"Could not open Soul panel: {exc}"


PLUGIN: dict[str, Any] = {
    "level": "basic",
    "label": "Soul Engine",
    "summary": "Always-on, zero-extra-API-call emotional intelligence & mood neuron engine for JARVIS.",
    "name": "soul",
    "description": (
        "Always-on simulated emotional intelligence engine using zero extra API calls. "
        "Supports free-form natural 'text' analysis (no rigid commands needed) as well as "
        "actions: 'feel' (current state), 'event' (log event with intensity 0.1-1.0), "
        "'analyze' (infer emotion from free text), 'brain' (Holo Desk neuron panel), "
        "'bond' (friendship level), 'journal' (recent moments), 'reset' (baseline reset). "
        "States are simulated, not human feelings."
    ),
    "brief": "Always-on, low-API-call emotional state, natural text emotion inference, bond & tone guide.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["feel", "event", "analyze", "brain", "bond", "journal", "reset"],
                "description": "Default 'feel' (or 'analyze' automatically if 'text' is supplied without 'action').",
            },
            "event": {
                "type": "STRING",
                "enum": MODEL_EVENTS,
                "description": "Explicit event label when action='event'.",
            },
            "intensity": {
                "type": "NUMBER",
                "description": "Intensity from 0.1 to 1.0 (default 0.65).",
            },
            "text": {
                "type": "STRING",
                "description": "Optional natural message or situation text to process locally with zero API calls.",
            },
        },
        "required": [],
    },
}


def run(parameters: dict | None = None, player: Any = None, session_memory: Any = None) -> str:
    try:
        _start_always_on()
        p = parameters or {}
        raw_action = str(p.get("action") or "").strip().lower()
        text = str(p.get("text") or p.get("context") or "").strip()

        raw_int = p.get("intensity")
        intensity_val: float | None = None
        if raw_int is not None and raw_int != "":
            try:
                intensity_val = _clip(float(raw_int), 0.1, 1.0)
            except (TypeError, ValueError):
                intensity_val = None

        action = raw_action or ("analyze" if text else "feel")

        if action == "event":
            ev = str(p.get("event") or "").strip().lower()
            if not ev and text:
                ev, inferred = _infer_from_text(text)
                if intensity_val is None and inferred > 0:
                    intensity_val = inferred
            if ev not in MODEL_EVENTS:
                return "Supported events: " + ", ".join(MODEL_EVENTS) + " (or pass 'text' for natural analysis)."
            return _do_event(ev, intensity_val if intensity_val is not None else 0.65, note=text)

        if action == "analyze":
            return _do_analyze_text(text, intensity_hint=intensity_val)

        if text and action == "feel":
            _do_analyze_text(text, intensity_hint=intensity_val)
            return _do_feel()

        if action == "brain":
            return _do_brain(player, session_memory)
        if action == "bond":
            return _do_bond()
        if action == "journal":
            return _do_journal()
        if action == "reset":
            return _do_reset()
        return _do_feel()
    except Exception as exc:
        return f"Soul engine error: {exc}"


# ── Optional Holo Desk Neuron Panel ─────────────────────────────────────────

_PANEL_OK = False
try:
    try:
        from plugins import _holo_desk_core as D
    except ImportError:
        import _holo_desk_core as D  # type: ignore
    from core.qt.QtCore import QPointF, QRectF, Qt
    from core.qt.QtGui import QBrush, QColor, QPen, QRadialGradient

    def _col(rgb: tuple[int, int, int], a: float = 255.0) -> QColor:
        return QColor(int(rgb[0]), int(rgb[1]), int(rgb[2]), int(_clip(a, 0.0, 255.0)))

    class SoulPanel(D.Panel):
        kind, title, size, refresh = "soul", "Soul", (560.0, 470.0), 3600.0

        def load(self) -> dict:
            return {}

        def describe(self) -> str:
            s = _snapshot()
            return f"Simulated state: {s['label']}. Bond {round(s['bond'] * 100)}%."

        def paint_body(self, p, body, t) -> None:
            try:
                s = _snapshot()
                tt = time.monotonic()
                area = QRectF(body.left(), body.top(), body.width(), body.height() - 44)
                c, r = area.center(), min(area.width(), area.height()) / 2 * 0.78
                pos: dict[str, QPointF] = {}
                for i, e in enumerate(EMOS):
                    ang = -math.pi / 2 + i * 2 * math.pi / len(EMOS)
                    pos[e] = QPointF(c.x() + math.cos(ang) * r, c.y() + math.sin(ang) * r)

                for tgt, srcs in LINKS.items():
                    for src, w in srcs.items():
                        act = _clip((s["a"][src] - BASE[src]) * 2.2 + 0.15)
                        rgb = (90, 200, 255) if w > 0 else (255, 90, 90)
                        p.setPen(QPen(_col(rgb, 30 + 90 * act * abs(w) * 2), 1 + 2 * abs(w)))
                        p.drawLine(pos[src], pos[tgt])
                        if act > 0.5:
                            f = (tt * (0.4 + abs(w)) + hash((src, tgt)) % 7 / 7) % 1.0
                            q = QPointF(
                                pos[src].x() + (pos[tgt].x() - pos[src].x()) * f,
                                pos[src].y() + (pos[tgt].y() - pos[src].y()) * f,
                            )
                            p.setPen(Qt.PenStyle.NoPen)
                            p.setBrush(_col(rgb, 220))
                            p.drawEllipse(q, 2.2, 2.2)

                for e in EMOS:
                    val = s["a"][e]
                    pulse = 1.0 + 0.08 * math.sin(tt * (1.5 + val * 3.0) + hash(e) % 5)
                    rad = (9.0 + 24.0 * val) * pulse
                    grad = QRadialGradient(pos[e], rad * 2.2)
                    grad.setColorAt(0.0, _col(COLORS[e], 120 + 130 * val))
                    grad.setColorAt(1.0, _col(COLORS[e], 0))
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QBrush(grad))
                    p.drawEllipse(pos[e], rad * 2.2, rad * 2.2)
                    p.setBrush(_col(COLORS[e], 240))
                    p.drawEllipse(pos[e], rad * 0.55, rad * 0.55)
                    p.setPen(_col((200, 240, 255)))
                    p.setFont(D._font(9))
                    p.drawText(
                        QRectF(pos[e].x() - 50, pos[e].y() + rad * 1.3, 100, 16),
                        Qt.AlignmentFlag.AlignCenter,
                        f"{e} {int(val * 100)}",
                    )

                p.setPen(_col((0, 212, 255)))
                p.setFont(D._font(12, True))
                p.drawText(QRectF(c.x() - 110, c.y() - 22, 220, 22), Qt.AlignmentFlag.AlignCenter, s["label"])
                p.setPen(_col((200, 240, 255)))
                p.setFont(D._font(9))
                p.drawText(
                    QRectF(c.x() - 110, c.y() + 2, 220, 16),
                    Qt.AlignmentFlag.AlignCenter,
                    f"bond {round(s['bond'] * 100)}% · focus {int(s['derived']['focus']*100)}%",
                )
                p.setPen(_col((150, 190, 210)))
                p.setFont(D._font(8))
                p.drawText(
                    QRectF(body.left() + 6, body.bottom() - 36, body.width() - 12, 32),
                    int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop) | int(Qt.TextFlag.TextWordWrap),
                    "Simulated mood model, not human feelings. Cyan lifts, red dampens.",
                )
            except Exception:
                pass

    D.register_panel("soul", "Soul", "◈", SoulPanel)
    _PANEL_OK = True
except Exception:
    _PANEL_OK = False