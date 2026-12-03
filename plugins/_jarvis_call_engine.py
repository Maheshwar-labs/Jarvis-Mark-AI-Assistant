"""
plugins/_jarvis_call_engine.py — Fault-Tolerant CallMeBot Calling & Scheduling Engine.

WHAT IT IS
    Core engine (underscore-prefixed helper; not loaded as a standalone tool) powering
    plugins/jarvis_call.py with:
      • Persistent scheduled call queue saved in memory/nexus_call_config.json
        (survives JARVIS restarts without losing upcoming study/reminder calls).
      • Natural clock & relative time parser ("20 min", "1.5 hr", "subah 6:30", "22:15").
      • Cooldown rate-limit guard + automatic retry with backoff for busy/transient errors.
      • Real-time dynamic AI voice script composer (zero static/canned call replies),
        grounded in current time, recent call history, and optional JEE telemetry.
      • Bounded call analytics & history log (last 30 calls) + optional JEE timer watcher.

HOW TO USE IT
    Imported by plugins/jarvis_call.py and tools/test_jarvis_call.py.

WHAT IT DOES NOT DO
    • Never touches Qt widgets or config/api_keys.json.
    • Never installs external pip packages.
    • Never spams CallMeBot or uses hardcoded canned call scripts.

WHAT TO KNOW BEFORE TRUSTING IT
    CallMeBot's free Telegram Voice Call API caps TTS text at 256 characters and
    supports Google Standard voices only. Requires /start sent once to
    @CallMeBot_txtbot and Telegram Calls privacy set to allow incoming calls.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path
import re
import threading
import time
from typing import Any, Callable
from urllib.parse import urlencode
from urllib.request import Request, urlopen

VOICE_MAP: dict[str, str] = {
    "hindi": "hi-IN-Standard-B",
    "hindi_f": "hi-IN-Standard-A",
    "jarvis": "en-GB-Standard-B",
    "us": "en-US-Standard-C",
}

USER_RE = re.compile(r"^(@[A-Za-z0-9_]{4,35}|\+[0-9]{10,15})$")
MP3_URL_RE = re.compile(r"^https?://\S+\.mp3(?:\?\S*)?$", re.IGNORECASE)

MAX_CALL_CHARS = 240
MAX_HISTORY = 30
MAX_SCHEDULED = 12
COOLDOWN_SEC = 20.0
STALE_JOB_GRACE_SEC = 600.0

_CALL_SCRIPT_PROMPT = (
    "You are JARVIS, a sharp, grounded personal mentor calling the user's mobile phone.\n"
    "Write ONLY the exact words you will speak aloud when they answer.\n"
    "Strict rules:\n"
    "- Speak in natural conversational Hinglish when target is Hinglish, or crisp English when target is English.\n"
    "- Strictly 1 to 2 short sentences, MAXIMUM 220 characters total.\n"
    "- Use the current time, call context, recent call history (avoid repeating the last line), and telemetry.\n"
    "- Start naturally like a real person calling—no robotic 'Hello sir this is JARVIS calling'.\n"
    "- Plain text only: NO markdown, NO emojis, NO quotes, NO bullet points, NO XML tags."
)


# ── Pure Helpers: Normalization, Sanitization & Natural Time Parser ──────────

def normalize_telegram_user(raw: str) -> str:
    s = re.sub(r"\s+", "", str(raw or "").strip())
    if not s:
        return ""
    if s.startswith("+"):
        return s
    if s.isdigit() and len(s) == 10:
        return f"+91{s}"
    if not s.startswith("@"):
        return f"@{s}"
    return s


def sanitize_call_text(raw: str, max_chars: int = MAX_CALL_CHARS) -> str:
    """Strip markup/emojis/URLs so CallMeBot URL encoding & Google TTS stay crystal clear."""
    txt = re.sub(r"<[^>]+>", " ", str(raw or ""))
    txt = re.sub(r"https?://\S+", "", txt)
    txt = re.sub(r"[*_`#\[\]\"'{}|~^]+", "", txt)
    # Keep printable ASCII + Devanagari block (0x0900-0x097F) so emojis never break TTS
    txt = "".join(ch for ch in txt if (32 <= ord(ch) <= 126) or (0x0900 <= ord(ch) <= 0x097F))
    txt = re.sub(r"\s+", " ", txt).strip()
    if len(txt) <= max_chars:
        return txt
    clipped = txt[:max_chars].rsplit(" ", 1)[0].rstrip(",;:-")
    if not clipped:
        clipped = txt[:max_chars]
    return clipped + ("." if clipped[-1] not in ".!?" else "")


def parse_schedule_target(
    delay_minutes: float | None = None,
    at_time: str = "",
    now_dt: datetime | None = None,
) -> tuple[float, str] | None:
    """Resolve either relative delay_minutes or natural clock string to (fire_epoch, human_label)."""
    ref = now_dt or datetime.now()

    if delay_minutes is not None:
        try:
            mins = float(delay_minutes)
            if 0.1 <= mins <= 1440.0:
                target = ref + timedelta(minutes=mins)
                return target.timestamp(), target.strftime("%I:%M %p")
        except Exception:
            pass

    raw = str(at_time or "").strip().lower()
    if not raw:
        return None

    # Relative patterns like "15 min", "2 ghante", "1.5 hr"
    m_rel = re.search(r"(\d+(?:\.\d+)?)\s*(sec|second|min|minute|m\b|hr|hour|ghant)", raw)
    if m_rel:
        val = float(m_rel.group(1))
        unit = m_rel.group(2)
        if unit.startswith("sec"):
            sec = max(10.0, min(86400.0, val))
        elif unit.startswith(("hr", "hour", "ghant")):
            sec = max(60.0, min(86400.0, val * 3600.0))
        else:
            sec = max(10.0, min(86400.0, val * 60.0))
        target = ref + timedelta(seconds=sec)
        return target.timestamp(), target.strftime("%I:%M %p")

    # Clock patterns like "7:30 pm", "22:15", "subah 6 baje", "raat 10:30"
    m_clk = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b", raw)
    if not m_clk:
        return None
    hr = int(m_clk.group(1))
    mn = int(m_clk.group(2) or 0)
    ampm = m_clk.group(3) or ""
    if mn > 59 or hr > 23:
        return None

    if ampm == "pm" and hr < 12:
        hr += 12
    elif ampm == "am" and hr == 12:
        hr = 0
    elif not ampm:
        if any(k in raw for k in ("raat", "sham", "shaam", "evening", "night")) and 1 <= hr <= 11:
            hr += 12
        elif any(k in raw for k in ("subah", "morning")) and hr == 12:
            hr = 0

    target = ref.replace(hour=hr, minute=mn, second=0, microsecond=0)
    if target <= ref:
        target += timedelta(days=1)
    return target.timestamp(), target.strftime("%d %b %I:%M %p")


# ── Persistent Storage (memory/nexus_call_config.json) ───────────────────────

def _config_path() -> Path:
    try:
        from plugins import _nexus_core as core
        return core.memory_dir() / "nexus_call_config.json"
    except Exception:
        p = Path(__file__).resolve().parents[1] / "memory"
        p.mkdir(parents=True, exist_ok=True)
        return p / "nexus_call_config.json"


def _default_store() -> dict[str, Any]:
    return {
        "telegram_user": "",
        "voice": "hindi",
        "auto_timer": True,
        "scheduled": [],     # [{id, fire_epoch, label, context, voice, mp3_url}]
        "history": [],       # [{ts, status, spoken, detail, target}]
    }


class CallEngine:
    """Thread-safe persistent mobile calling & scheduling engine."""

    def __init__(
        self,
        clock: Callable[[], float] = time.time,
        http_caller: Callable[[str, str, str, str], tuple[bool, bool, str]] | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._clock = clock
        self._http_caller = http_caller or self._callmebot_http
        self._stop_ev = threading.Event()
        self._worker_started = False
        self._last_dial_epoch = 0.0
        self._player: Any = None
        self._live_status = "idle"     # idle | composing | dialing | sent | cooldown | failed
        self._live_info = "Ready"
        self._last_spoken = ""
        self._store = self._load_store()
        self._prune_stale_schedules_locked()

    # ── Persistence ──────────────────────────────────────────────────────────

    def _load_store(self) -> dict[str, Any]:
        base = _default_store()
        try:
            from plugins import _nexus_core as core
            data = core.load_json("call_config", None)
            if isinstance(data, dict):
                for k, v in base.items():
                    data.setdefault(k, v)
                return data
        except Exception:
            pass
        fp = _config_path()
        if fp.is_file():
            try:
                data = json.loads(fp.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    for k, v in base.items():
                        data.setdefault(k, v)
                    return data
            except Exception:
                pass
        return base

    def _save_store_locked(self) -> None:
        self._store["scheduled"] = list(self._store.get("scheduled") or [])[:MAX_SCHEDULED]
        self._store["history"] = list(self._store.get("history") or [])[-MAX_HISTORY:]
        try:
            from plugins import _nexus_core as core
            core.save_json("call_config", self._store)
            return
        except Exception:
            pass
        try:
            _config_path().write_text(json.dumps(self._store, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _prune_stale_schedules_locked(self) -> None:
        now = self._clock()
        kept = [
            j for j in (self._store.get("scheduled") or [])
            if isinstance(j, dict) and float(j.get("fire_epoch") or 0) >= (now - STALE_JOB_GRACE_SEC)
        ]
        if len(kept) != len(self._store.get("scheduled") or []):
            self._store["scheduled"] = kept
            self._save_store_locked()

    # ── Setup & Inspection ───────────────────────────────────────────────────

    def set_player(self, player: Any) -> None:
        with self._lock:
            if player is not None:
                self._player = player

    def configure(
        self,
        telegram_user: str = "",
        voice: str = "",
        auto_timer: bool | None = None,
    ) -> tuple[bool, str]:
        with self._lock:
            changed: list[str] = []
            if telegram_user:
                norm = normalize_telegram_user(telegram_user)
                if not USER_RE.match(norm):
                    return False, "Valid Telegram @username ya +91 phone number do (jaise @yourname ya +9198XXXXXXXX)."
                self._store["telegram_user"] = norm
                changed.append(f"telegram={norm}")
            if voice:
                vk = voice.strip().lower()
                if vk not in VOICE_MAP:
                    return False, f"Voice options: {', '.join(VOICE_MAP.keys())}."
                self._store["voice"] = vk
                changed.append(f"voice={VOICE_MAP[vk]}")
            if auto_timer is not None:
                self._store["auto_timer"] = bool(auto_timer)
                changed.append(f"auto_timer={'ON' if self._store['auto_timer'] else 'OFF'}")
            if not changed:
                return True, self.status_text_locked()
            self._save_store_locked()
            return True, "Call setup saved (" + ", ".join(changed) + ")."

    def toggle_auto_timer(self) -> bool:
        with self._lock:
            val = not bool(self._store.get("auto_timer", True))
            self._store["auto_timer"] = val
            self._save_store_locked()
            return val

    def status_snapshot(self) -> dict[str, Any]:
        with self._lock:
            sched = sorted(list(self._store.get("scheduled") or []), key=lambda x: float(x.get("fire_epoch") or 0))
            hist = list(self._store.get("history") or [])
            now = self._clock()
            next_in = max(0, int(float(sched[0]["fire_epoch"]) - now)) if sched else -1
            return {
                "status": self._live_status,
                "info": self._live_info,
                "last_spoken": self._last_spoken,
                "telegram_user": str(self._store.get("telegram_user") or ""),
                "voice": str(self._store.get("voice") or "hindi"),
                "auto_timer": bool(self._store.get("auto_timer", True)),
                "scheduled": sched,
                "next_in_sec": next_in,
                "history": hist[-8:],
                "total_calls": len(hist),
            }

    def status_text_locked(self) -> str:
        u = self._store.get("telegram_user") or "not set"
        v = self._store.get("voice") or "hindi"
        at = "ON" if self._store.get("auto_timer", True) else "OFF"
        n_s = len(self._store.get("scheduled") or [])
        return f"Status: {self._live_status} | Target: {u} | Voice: {v} | Auto-Timer: {at} | Scheduled: {n_s}"

    # ── Dynamic Real-Time Voice Script Composer (Zero Static Templates) ──────

    def compose_live_script(self, context: str, voice_key: str) -> str:
        now_dt = datetime.fromtimestamp(self._clock())
        now_str = now_dt.strftime("%A, %I:%M %p")
        summary: dict[str, Any] = {}
        xml_block = ""
        try:
            from plugins import _jee_engine as eng
            summary = eng.TELEMETRY.summary()
            xml_block = eng.build_student_telemetry_xml(extra_context=context)
        except Exception:
            pass

        with self._lock:
            recent = [h.get("spoken", "") for h in (self._store.get("history") or [])[-2:] if h.get("spoken")]

        target_lang = "natural Hinglish" if voice_key.startswith("hindi") else "crisp natural English"
        ctx_block = (
            f"current_time: {now_str}\n"
            f"call_trigger: {context or 'spontaneous live check-in'}\n"
            f"previous_calls_to_avoid_repeating: {recent or 'none'}\n"
            + (xml_block if xml_block else "student_telemetry: standalone mode (no JEE telemetry loaded)")
        )

        try:
            from plugins import _nexus_core as core
            core.STORM.start_task("LIVE CALL VOICE")
            res = core.call_model(
                f"{_CALL_SCRIPT_PROMPT}\nTarget language: {target_lang}\n\n{ctx_block}",
                role="JarvisCallVoice",
                tier="FAST",
                expect_json=False,
                use_cache=False,
            )
            if res.get("ok") and res.get("text"):
                line = sanitize_call_text(res["text"])
                if len(line) >= 12:
                    return line
        except Exception:
            pass

        # Dynamic telemetry/clock fallback (built strictly from live runtime state)
        clock_t = now_dt.strftime("%I:%M %p")
        hrs = summary.get("today_hours")
        backlog = summary.get("backlog_top") or []
        parts = [f"Abhi {clock_t} baj rahe hain."]
        if context:
            parts.append(f"{context}.")
        if hrs is not None:
            parts.append(f"Aaj {hrs} ghante study log hua hai.")
        if backlog:
            parts.append(f"{backlog[0]} pending hai, 25 minute ka focus block abhi start karo.")
        else:
            parts.append("Quick check-in kar raha hoon, agla target lock karte hain.")
        return sanitize_call_text(" ".join(parts))

    # ── CallMeBot HTTP Transport With Busy Detection ─────────────────────────

    @staticmethod
    def _callmebot_http(tg_user: str, spoken_text: str, voice_key: str, mp3_url: str) -> tuple[bool, bool, str]:
        """Return (ok, retryable, detail_message)."""
        params: dict[str, str] = {"user": tg_user, "cc": "missed"}
        if mp3_url and MP3_URL_RE.match(mp3_url):
            params["file"] = mp3_url
        else:
            params["text"] = sanitize_call_text(spoken_text)
            params["lang"] = VOICE_MAP.get(voice_key, VOICE_MAP["hindi"])
            params["rpt"] = "2"

        url = f"https://api.callmebot.com/start.php?{urlencode(params)}"
        req = Request(url, headers={"User-Agent": "JARVIS-MarkLIX-CallEngine/4.0"})
        try:
            with urlopen(req, timeout=14.0) as resp:
                body = resp.read(2500).decode("utf-8", "ignore")
                plain = re.sub(r"<[^>]+>", " ", body)
                plain = re.sub(r"\s+", " ", plain).strip()
                low = plain.lower()
                if "not authorized" in low or ("authoriz" in low and "ok" not in low):
                    return False, False, "Telegram authorize nahi hua — @CallMeBot_txtbot ko /start bhejo aur Calls privacy Everybody karo."
                if "line is busy" in low and "started" not in low:
                    return False, True, "CallMeBot line abhi busy hai, retry kar raha hoon."
                if ("error" in low or "fail" in low) and not any(k in low for k in ("ok", "starting", "script started")):
                    return False, False, f"CallMeBot: {plain[:140]}"
                return True, False, f"Mobile par live voice call ring ho rahi hai ({tg_user})."
        except Exception as exc:
            return False, True, f"Network/timeout error ({type(exc).__name__})."

    # ── Execute Call (Cooldown + Retry + History Logging) ────────────────────

    def execute_call(
        self,
        context: str = "",
        voice_override: str = "",
        mp3_url: str = "",
        bypass_cooldown: bool = False,
        max_retries: int = 2,
    ) -> tuple[bool, str, str]:
        """Run full call pipeline synchronously (call from worker thread or CLI test)."""
        with self._lock:
            tg_user = str(self._store.get("telegram_user") or "")
            voice_key = voice_override if voice_override in VOICE_MAP else str(self._store.get("voice") or "hindi")
            now = self._clock()
            wait_left = COOLDOWN_SEC - (now - self._last_dial_epoch)
            player = self._player

        if not tg_user:
            msg = "Setup pending: Telegram par @CallMeBot_txtbot ko /start bhejo, phir bolo 'call setup karo mera telegram @username hai'."
            self._record_result("failed", "", msg, "")
            self._notify_player(player, False, "", msg, "")
            return False, "", msg

        if (not bypass_cooldown) and wait_left > 0.5:
            msg = f"Cooldown active: CallMeBot rate-limit se bachne ke liye {int(wait_left)}s ruk jao."
            with self._lock:
                self._live_status = "cooldown"
                self._live_info = msg
            return False, "", msg

        with self._lock:
            self._live_status = "composing"
            self._live_info = "Composing live voice line..."

        spoken = "[MP3 Audio Call]" if (mp3_url and MP3_URL_RE.match(mp3_url)) else self.compose_live_script(context, voice_key)

        with self._lock:
            self._live_status = "dialing"
            self._last_spoken = spoken
            self._live_info = f"Dialing {tg_user}..."
            self._last_dial_epoch = self._clock()

        ok = False
        detail = "Unknown error"
        for attempt in range(max_retries + 1):
            ok, retryable, detail = self._http_caller(tg_user, spoken, voice_key, mp3_url)
            if ok or not retryable or attempt >= max_retries:
                break
            if self._stop_ev.wait(2.0 * (attempt + 1)):
                detail = "Call cancelled during retry."
                break

        self._record_result("sent" if ok else "failed", spoken, detail, tg_user)
        self._notify_player(player, ok, spoken, detail, tg_user)
        return ok, spoken, detail

    def _record_result(self, status: str, spoken: str, detail: str, target: str) -> None:
        ts = datetime.fromtimestamp(self._clock()).strftime("%Y-%m-%d %H:%M:%S")
        with self._lock:
            self._live_status = status
            self._live_info = detail
            if spoken:
                self._last_spoken = spoken
            self._store["history"].append({
                "ts": ts,
                "status": status,
                "target": target,
                "spoken": spoken[:240],
                "detail": detail[:140],
            })
            self._save_store_locked()

    def _notify_player(self, player: Any, ok: bool, spoken: str, detail: str, target: str) -> None:
        if player is None:
            return
        try:
            if callable(getattr(player, "show_content", None)):
                player.show_content(
                    "LIVE MOBILE CALL // J.A.R.V.I.S.",
                    f"TARGET: {target or 'NOT SET'}\n"
                    f"STATUS: {'RINGING MOBILE' if ok else 'FAILED'}\n\n"
                    f"LIVE SPOKEN SCRIPT:\n{spoken or '(none)'}\n\nNOTE: {detail}",
                )
            if callable(getattr(player, "request_say", None)):
                line = "Maine tumhare mobile par real voice call laga di hai, abhi ring aayegi." if ok else detail
                player.request_say(f"[JARVIS CALL] Speak in 1 natural Hinglish sentence: {line}")
        except Exception:
            pass

    # ── Persistent Scheduler & JEE Auto-Timer Watcher ────────────────────────

    def schedule_call(
        self,
        context: str = "",
        delay_minutes: float | None = None,
        at_time: str = "",
        voice: str = "",
        mp3_url: str = "",
    ) -> tuple[bool, str]:
        now_dt = datetime.fromtimestamp(self._clock())
        parsed = parse_schedule_target(delay_minutes=delay_minutes, at_time=at_time, now_dt=now_dt)
        if parsed is None:
            return False, "Time samajh nahi aaya — jaise '15 min', 'subah 6:30', ya '22:00' bolo."
        fire_epoch, label = parsed
        job = {
            "id": f"c_{int(self._clock() * 1000)}",
            "fire_epoch": round(fire_epoch, 2),
            "label": label,
            "context": str(context or "")[:180],
            "voice": voice if voice in VOICE_MAP else "",
            "mp3_url": mp3_url if MP3_URL_RE.match(mp3_url or "") else "",
        }
        with self._lock:
            self._store["scheduled"].append(job)
            self._store["scheduled"].sort(key=lambda x: float(x.get("fire_epoch") or 0))
            self._save_store_locked()
            self._live_info = f"Scheduled for {label}"
        return True, f"Done — {label} par live context dekh kar tumhare mobile par call karunga (restart-safe)."

    def cancel_all(self) -> int:
        with self._lock:
            n = len(self._store.get("scheduled") or [])
            self._store["scheduled"] = []
            self._live_status = "idle"
            self._live_info = "All scheduled calls cancelled"
            self._save_store_locked()
            return n

    def start_background_loop(self) -> None:
        with self._lock:
            if self._worker_started:
                return
            self._worker_started = True
            self._stop_ev.clear()

        def _loop() -> None:
            prev_active = False
            prev_rem = 0
            prev_label = ""
            prev_mode = "idle"

            while not self._stop_ev.wait(1.2):
                # 1. Fire any due persistent scheduled calls
                due_jobs: list[dict[str, Any]] = []
                now = self._clock()
                with self._lock:
                    remaining: list[dict[str, Any]] = []
                    for job in (self._store.get("scheduled") or []):
                        if float(job.get("fire_epoch") or 0) <= now:
                            due_jobs.append(job)
                        else:
                            remaining.append(job)
                    if due_jobs:
                        self._store["scheduled"] = remaining
                        self._save_store_locked()

                for job in due_jobs:
                    threading.Thread(
                        target=self.execute_call,
                        kwargs={
                            "context": str(job.get("context") or ""),
                            "voice_override": str(job.get("voice") or ""),
                            "mp3_url": str(job.get("mp3_url") or ""),
                            "bypass_cooldown": True,
                        },
                        name=f"jarvis-sched-{job.get('id', 'job')}",
                        daemon=True,
                    ).start()

                # 2. Optional JEE Mentor timer auto-call watcher
                try:
                    with self._lock:
                        auto_ok = bool(self._store.get("auto_timer", True)) and bool(self._store.get("telegram_user"))
                    if not auto_ok:
                        prev_active = False
                        continue
                    from plugins import _jee_engine as eng
                    snap = eng.TIMER.snapshot()
                    active = bool(snap.get("active"))
                    rem = int(snap.get("remaining_s") or 0)
                    mode = str(snap.get("mode") or "idle")
                    label = str(snap.get("label") or "")
                    if prev_active and (not active) and prev_rem <= 4 and prev_mode in ("focus", "mock"):
                        threading.Thread(
                            target=self.execute_call,
                            kwargs={"context": f"{prev_label} timer abhi khatam hua hai — agla step lock karo", "bypass_cooldown": True},
                            name="jarvis-jee-autocall",
                            daemon=True,
                        ).start()
                    prev_active, prev_rem, prev_label, prev_mode = active, rem, label, mode
                except Exception:
                    prev_active = False

        threading.Thread(target=_loop, name="jarvis-call-scheduler", daemon=True).start()

    def shutdown(self) -> None:
        self._stop_ev.set()
        with self._lock:
            self._worker_started = False


ENGINE = CallEngine()