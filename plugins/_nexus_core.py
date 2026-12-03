"""
plugins/_nexus_core.py — Shared core engine for the JARVIS NEXUS plugin family.

WHAT IT IS
    Helper module (underscore-prefixed; not auto-loaded as a tool) that owns:
      • QuotaGovernor: Eco / Balanced / Overdrive modes, shared RPM token
        bucket, local-midnight daily counter, bounded retry/backoff, automatic
        mode downgrade on quota exhaustion, and a global kill switch.
      • Model wrapper: calls core.gemini (never reads config/api_keys.json),
        supports parallel fan-out, strict JSON validation with ONE repair call,
        plain-text fallback, TTL caching, and an offline demo simulator.
      • StormTracker: lock-free-style snapshot of in-flight calls for the
        Neural Storm Holo Desk panel.
      • Bounded JSON persistence under memory/nexus_*.json via core/paths.py.
      • Versioned prompt library (PROMPT_VERSION).

HOW TO USE IT
    Imported lazily by plugins/nexus.py and the _nexus_*.py wing modules.

WHAT IT DOES NOT DO
    • Never touches Qt widgets or runs model calls on a UI/paint thread.
    • Never controls the PC (no clicks, keystrokes, or external messages).
    • Never reads, prints, logs, or edits config/api_keys.json.

WHAT TO KNOW BEFORE TRUSTING IT
    Google does not expose your real remaining Gemini free-tier quota to this
    app. All Fuel Gauge figures are local ESTIMATES based on calls made by
    NEXUS and the adjustable limits in plugin settings.
"""
from __future__ import annotations

import atexit
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
import hashlib
import inspect
import json
import os
from pathlib import Path
import random
import re
import threading
import time
from typing import Any, Callable, Optional

# ── Prompt Library (Versioned so wording can be tuned without touching logic) ─

PROMPT_VERSION = "1.0.0"

COMMON_RULES = (
    "Follow these rules strictly:\n"
    "1. Answer in the exact language and script/style the user used (including Hinglish).\n"
    "2. Clearly separate verified facts from opinion, assumptions, or speculation.\n"
    "3. If you do not know something or lack current data, say 'I do not know' instead of guessing.\n"
    "4. Never invent statistics, percentages, or fake precision.\n"
    "5. If the answer depends on recent/live facts, say so clearly."
)

SENSITIVE_DISCLAIMER_RULE = (
    "6. This topic touches medical, legal, or financial decisions: include a brief, plain note "
    "stating this is a thinking aid and not professional advice, and name the appropriate "
    "qualified professional (doctor, lawyer, or certified financial advisor) to consult."
)

PROMPTS: dict[str, str] = {
    "json_repair": (
        "You repair malformed JSON. Return ONLY a single valid JSON object matching the requested "
        "keys. Do not add markdown fences, commentary, or invented facts."
    ),
    "demo_expert": (
        "Offline demo node prompt placeholder used only for telemetry labeling."
    ),
}

# ── Adjustable Default Settings (NOT presented as Google's official quota) ───

DEFAULT_SETTINGS: dict[str, Any] = {
    "default_mode": "balanced",       # eco | balanced | overdrive
    "rpm_limit": 10,                  # adjustable estimate — set from your Google AI Studio page
    "daily_limit": 120,               # adjustable estimate — set from your Google AI Studio page
    "overdrive_max_calls": 8,         # hard cap per Overdrive command
    "cache_ttl_sec": 600,             # reuse identical responses within 10 minutes
    "max_file_kb": 256,               # per-file persistence cap under memory/
}

MODE_PROFILES: dict[str, dict[str, Any]] = {
    "eco": {"max_parallel": 1, "max_calls": 1, "tier": "FAST", "depth": "LIGHT"},
    "balanced": {"max_parallel": 3, "max_calls": 4, "tier": "SMART", "depth": "NORMAL"},
    "overdrive": {"max_parallel": 6, "max_calls": 8, "tier": "SMART", "depth": "DEEP"},
}

_SENSITIVE_TERMS = (
    "diagnos", "symptom", "medicine", "dosage", "surgery", "cancer", "depression",
    "therapy", "doctor", "prescription", "lawsuit", "legal", "contract", "court",
    "tax", "invest", "stock", "crypto", "loan", "mortgage", "insurance", "bankruptcy",
    "dawai", "ilaaj", "kanoon", "share market",
)

_QUOTA_ERR_TOKENS = (
    "429", "quota", "rate limit", "rate_limit", "resource_exhausted",
    "too many requests", "exhausted",
)

_BASE_DIR = Path(__file__).resolve().parents[1]
_FILE_LOCK = threading.Lock()


# ── Paths & Bounded Persistence (memory/nexus_*.json only) ───────────────────

def memory_dir() -> Path:
    """Resolve the repo's memory/ directory via core/paths.py with safe fallback."""
    try:
        from core import paths as core_paths
        for attr in ("memory_dir", "data_dir"):
            fn = getattr(core_paths, attr, None)
            if callable(fn):
                res = Path(fn())
                if res.name.lower() == "memory":
                    res.mkdir(parents=True, exist_ok=True)
                    return res
                sub = res / "memory"
                sub.mkdir(parents=True, exist_ok=True)
                return sub
    except Exception:
        pass
    p = _BASE_DIR / "memory"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _nexus_path(stem: str) -> Path:
    clean = re.sub(r"[^a-zA-Z0-9_-]", "_", str(stem or "state")).strip("_") or "state"
    if not clean.startswith("nexus_"):
        clean = f"nexus_{clean}"
    return memory_dir() / f"{clean}.json"


def _max_bytes() -> int:
    cfg = get_settings()
    return max(32, min(1024, int(cfg.get("max_file_kb", 256)))) * 1024


def load_json(stem: str, default: Any = None) -> Any:
    path = _nexus_path(stem)
    with _FILE_LOCK:
        try:
            if path.is_file():
                return json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            log_event(f"load_json({path.name}) fallback: {type(exc).__name__}")
    return {} if default is None else default


def save_json(stem: str, data: Any) -> bool:
    """Atomically write JSON under memory/nexus_*.json with a strict byte cap."""
    path = _nexus_path(stem)
    cap = _max_bytes()
    payload = _enforce_size_cap(data, cap)
    text = json.dumps(payload, indent=2, ensure_ascii=False)
    if len(text.encode("utf-8")) > cap:
        text = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    if len(text.encode("utf-8")) > cap:
        log_event(f"save_json({path.name}) refused: exceeds {cap} byte cap after pruning")
        return False
    with _FILE_LOCK:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".json.tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(path)
            return True
        except Exception as exc:
            log_event(f"save_json({path.name}) error: {type(exc).__name__}")
            return False


def _enforce_size_cap(data: Any, cap_bytes: int) -> Any:
    """Trim oldest list entries if serialized JSON exceeds cap_bytes."""
    raw = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if len(raw) <= cap_bytes:
        return data
    if isinstance(data, list):
        trimmed = list(data)
        while trimmed and len(json.dumps(trimmed, separators=(",", ":"), ensure_ascii=False).encode("utf-8")) > cap_bytes:
            trimmed.pop(0)
        return trimmed
    if isinstance(data, dict):
        copy_d = dict(data)
        for key in ("entries", "items", "history", "scenes", "decisions", "records", "cache"):
            val = copy_d.get(key)
            if isinstance(val, list):
                trimmed = list(val)
                while trimmed and len(json.dumps(copy_d, separators=(",", ":"), ensure_ascii=False).encode("utf-8")) > cap_bytes:
                    trimmed.pop(0)
                    copy_d[key] = trimmed
            elif isinstance(val, dict):
                keys = list(val.keys())
                while keys and len(json.dumps(copy_d, separators=(",", ":"), ensure_ascii=False).encode("utf-8")) > cap_bytes:
                    val.pop(keys.pop(0), None)
        return copy_d
    return data


def list_nexus_files() -> list[Path]:
    mdir = memory_dir()
    if not mdir.is_dir():
        return []
    return sorted(mdir.glob("nexus_*.json"))


def export_all_data() -> tuple[bool, str]:
    """Bundle all local memory/nexus_*.json data into memory/nexus_export.json."""
    bundle: dict[str, Any] = {
        "exported_at": datetime.now().isoformat(timespec="seconds"),
        "prompt_version": PROMPT_VERSION,
        "files": {},
    }
    for p in list_nexus_files():
        if p.name == "nexus_export.json":
            continue
        try:
            bundle["files"][p.name] = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            bundle["files"][p.name] = None
    out = _nexus_path("export")
    with _FILE_LOCK:
        try:
            out.write_text(json.dumps(bundle, indent=2, ensure_ascii=False), encoding="utf-8")
            return True, str(out)
        except Exception as exc:
            return False, f"Export failed: {type(exc).__name__}"


def delete_all_data() -> int:
    """Delete all memory/nexus_*.json files and reset in-memory caches."""
    removed = 0
    with _FILE_LOCK:
        for p in list_nexus_files():
            try:
                p.unlink()
                removed += 1
            except Exception:
                pass
    CACHE.clear()
    GOVERNOR.reset_daily_memory()
    return removed


# ── Per-Plugin Settings (via memory/config_manager.py, never api_keys.json) ──

def get_settings() -> dict[str, Any]:
    merged = dict(DEFAULT_SETTINGS)
    try:
        from memory.config_manager import get_plugin_config
        saved = get_plugin_config("nexus")
        if isinstance(saved, dict):
            for k, default_v in DEFAULT_SETTINGS.items():
                raw = saved.get(k)
                if raw is None or raw == "":
                    continue
                if isinstance(default_v, int):
                    try:
                        merged[k] = max(1, int(float(raw)))
                    except Exception:
                        pass
                else:
                    merged[k] = str(raw).strip().lower()
    except Exception:
        pass
    if merged["default_mode"] not in MODE_PROFILES:
        merged["default_mode"] = "balanced"
    return merged


# ── Minimal Logger & Topic Guard ─────────────────────────────────────────────

def log_event(msg: str) -> None:
    print(f"[NEXUS] {msg}", flush=True)


def needs_sensitive_disclaimer(text: str) -> bool:
    low = str(text or "").lower()
    return any(tok in low for tok in _SENSITIVE_TERMS)


def build_system_rules(topic_text: str = "") -> str:
    rules = COMMON_RULES
    if needs_sensitive_disclaimer(topic_text):
        rules = rules + "\n" + SENSITIVE_DISCLAIMER_RULE
    return rules


# ── Neural Storm Live Telemetry Registry ─────────────────────────────────────

class StormTracker:
    """Thread-safe snapshot of in-flight and recent calls for Neural Storm UI."""

    MAX_NODES = 20

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._nodes: list[dict[str, Any]] = []
        self._seq = 0
        self._active_task = ""
        self._task_started = 0.0

    def start_task(self, title: str) -> None:
        with self._lock:
            self._active_task = str(title or "")[:48]
            self._task_started = time.monotonic()

    def register(self, role: str, tier: str, demo: bool = False) -> int:
        with self._lock:
            self._seq += 1
            cid = self._seq
            self._nodes.append({
                "id": cid,
                "role": str(role or "node")[:20],
                "tier": str(tier or "SMART"),
                "status": "thinking",
                "demo": bool(demo),
                "started": time.monotonic(),
                "finished": 0.0,
            })
            if len(self._nodes) > self.MAX_NODES:
                self._nodes = self._nodes[-self.MAX_NODES:]
            return cid

    def finish(self, cid: int, status: str = "done") -> None:
        now = time.monotonic()
        with self._lock:
            for n in self._nodes:
                if n["id"] == cid:
                    n["status"] = status
                    n["finished"] = now
                    break

    def cancel_active(self) -> None:
        now = time.monotonic()
        with self._lock:
            for n in self._nodes:
                if n["status"] == "thinking":
                    n["status"] = "cancelled"
                    n["finished"] = now
            self._active_task = "STOPPED"

    def snapshot(self) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            nodes = [dict(n) for n in self._nodes]
            in_flight = sum(1 for n in nodes if n["status"] == "thinking")
            elapsed = (now - self._task_started) if (in_flight > 0 and self._task_started > 0) else 0.0
            return {
                "task": self._active_task,
                "in_flight": in_flight,
                "elapsed": elapsed,
                "nodes": nodes,
            }


STORM = StormTracker()


# ── Central Quota Governor ───────────────────────────────────────────────────

class QuotaGovernor:
    """Shared token-bucket RPM limiter, local-midnight daily counter, mode
    manager, backoff helper, and global kill switch."""

    def __init__(self, clock: Callable[[], float] = time.monotonic,
                 date_fn: Callable[[], str] = lambda: datetime.now().strftime("%Y-%m-%d")) -> None:
        self._lock = threading.Lock()
        self._clock = clock
        self._date_fn = date_fn
        self._cancel = threading.Event()
        self._mode = get_settings().get("default_mode", "balanced")
        self._tokens = float(get_settings().get("rpm_limit", 10))
        self._last_refill = clock()
        self._day = date_fn()
        self._used_today = 0
        self._rpm_window: list[float] = []
        self._last_quota_error = ""
        self._load_daily()

    def _load_daily(self) -> None:
        saved = load_json("quota", {})
        today = self._date_fn()
        if isinstance(saved, dict) and saved.get("day") == today:
            self._day = today
            self._used_today = max(0, int(saved.get("used_today", 0)))
            m = str(saved.get("mode", "")).lower()
            if m in MODE_PROFILES:
                self._mode = m

    def _persist_daily(self) -> None:
        save_json("quota", {
            "day": self._day,
            "used_today": self._used_today,
            "mode": self._mode,
            "note": "Estimated local count only; adjust limits in plugin settings.",
        })

    def reset_daily_memory(self) -> None:
        with self._lock:
            self._day = self._date_fn()
            self._used_today = 0
            self._rpm_window.clear()

    @property
    def mode(self) -> str:
        with self._lock:
            return self._mode

    def profile(self) -> dict[str, Any]:
        cfg = get_settings()
        with self._lock:
            m = self._mode
        prof = dict(MODE_PROFILES[m])
        if m == "overdrive":
            prof["max_calls"] = max(2, min(12, int(cfg.get("overdrive_max_calls", 8))))
        return prof

    def set_mode(self, mode: str) -> tuple[bool, str]:
        m = str(mode or "").strip().lower()
        if m not in MODE_PROFILES:
            return False, "Valid modes are eco, balanced, or overdrive."
        with self._lock:
            self._mode = m
            self._persist_daily()
        return True, f"NEXUS mode set to {m}."

    def downgrade_mode(self) -> str:
        with self._lock:
            order = ("overdrive", "balanced", "eco")
            idx = order.index(self._mode) if self._mode in order else 1
            nxt = order[min(len(order) - 1, idx + 1)]
            self._mode = nxt
            self._persist_daily()
            return nxt

    def cancel_all(self) -> None:
        self._cancel.set()
        STORM.cancel_active()

    def reset_cancel(self) -> None:
        self._cancel.clear()

    def is_cancelled(self) -> bool:
        return self._cancel.is_set()

    def _roll_day_locked(self) -> None:
        today = self._date_fn()
        if today != self._day:
            self._day = today
            self._used_today = 0
            self._persist_daily()

    def _refill_locked(self, rpm_limit: int) -> None:
        now = self._clock()
        elapsed = max(0.0, now - self._last_refill)
        self._last_refill = now
        rate_per_sec = float(rpm_limit) / 60.0
        self._tokens = min(float(rpm_limit), self._tokens + elapsed * rate_per_sec)
        cutoff = now - 60.0
        self._rpm_window = [t for t in self._rpm_window if t >= cutoff]

    def acquire(self, *, count_call: bool = True) -> tuple[bool, str]:
        """Attempt to consume 1 RPM token and 1 daily slot. Never blocks indefinitely."""
        if self._cancel.is_set():
            return False, "Stopped by kill switch."
        cfg = get_settings()
        rpm_limit = max(1, int(cfg.get("rpm_limit", 10)))
        daily_limit = max(1, int(cfg.get("daily_limit", 120)))

        with self._lock:
            self._roll_day_locked()
            self._refill_locked(rpm_limit)
            if self._used_today >= daily_limit:
                self._last_quota_error = "Daily estimated limit reached."
                return False, "Estimated daily quota limit reached; wait for midnight or adjust settings."
            if self._tokens < 1.0:
                self._last_quota_error = "Per-minute rate limit reached."
                return False, "Per-minute rate limit reached; slowing down to protect your free quota."
            if count_call:
                self._tokens -= 1.0
                self._used_today += 1
                self._rpm_window.append(self._clock())
                self._persist_daily()
        return True, ""

    def estimate_fuel(self) -> dict[str, Any]:
        cfg = get_settings()
        rpm_limit = max(1, int(cfg.get("rpm_limit", 10)))
        daily_limit = max(1, int(cfg.get("daily_limit", 120)))
        with self._lock:
            self._roll_day_locked()
            self._refill_locked(rpm_limit)
            used = self._used_today
            rpm_used = len(self._rpm_window)
            mode = self._mode
            last_err = self._last_quota_error

        rem_pct = max(0.0, min(100.0, 100.0 * (1.0 - used / float(daily_limit))))
        zone = "cyan" if rem_pct > 50.0 else ("amber" if rem_pct > 20.0 else "red")
        return {
            "estimated": True,
            "mode": mode,
            "depth": MODE_PROFILES[mode]["depth"],
            "used_today": used,
            "daily_limit": daily_limit,
            "rpm_used": rpm_used,
            "rpm_limit": rpm_limit,
            "pct_remaining": round(rem_pct, 1),
            "zone": zone,
            "day": self._day,
            "last_error": last_err,
        }


GOVERNOR = QuotaGovernor()


# ── Bounded Response Cache ───────────────────────────────────────────────────

class ResponseCache:
    MAX_ITEMS = 48

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._lock = threading.Lock()
        self._clock = clock
        self._store: dict[str, tuple[float, Any]] = {}

    def _key(self, role: str, prompt: str, tier: str, expect_json: bool) -> str:
        raw = f"{PROMPT_VERSION}|{role}|{tier}|{int(expect_json)}|{prompt}".encode("utf-8", "ignore")
        return hashlib.sha256(raw).hexdigest()[:24]

    def get(self, role: str, prompt: str, tier: str, expect_json: bool) -> tuple[bool, Any]:
        k = self._key(role, prompt, tier, expect_json)
        now = self._clock()
        with self._lock:
            hit = self._store.get(k)
            if hit is None:
                return False, None
            exp, val = hit
            if now > exp:
                self._store.pop(k, None)
                return False, None
            return True, val

    def put(self, role: str, prompt: str, tier: str, expect_json: bool, value: Any, ttl: float) -> None:
        k = self._key(role, prompt, tier, expect_json)
        exp = self._clock() + max(5.0, float(ttl))
        with self._lock:
            self._store[k] = (exp, value)
            if len(self._store) > self.MAX_ITEMS:
                oldest = min(self._store.items(), key=lambda kv: kv[1][0])[0]
                self._store.pop(oldest, None)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


CACHE = ResponseCache()


# ── JSON Extraction, Validation & Repair ─────────────────────────────────────

def parse_strict_json(raw_text: str, required_keys: Optional[list[str]] = None) -> Optional[dict[str, Any]]:
    if not raw_text:
        return None
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", str(raw_text).strip(), flags=re.IGNORECASE)
    obj = None
    try:
        obj = json.loads(cleaned)
    except Exception:
        m = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if m:
            try:
                obj = json.loads(m.group(0))
            except Exception:
                return None
    if not isinstance(obj, dict):
        return None
    if required_keys:
        for k in required_keys:
            if k not in obj:
                return None
    return obj


def _is_quota_error(err_or_msg: Any) -> bool:
    low = str(err_or_msg or "").lower()
    return any(tok in low for tok in _QUOTA_ERR_TOKENS)


# ── Official core.gemini Wrapper (Zero Direct HTTP Client) ───────────────────

def _invoke_core_gemini(prompt: str, tier_name: str, timeout_s: float) -> tuple[Optional[str], str]:
    """Call core.gemini.text using whatever signature this Mark exposes."""
    try:
        from core import gemini
    except Exception as exc:
        return None, f"core.gemini unavailable: {type(exc).__name__}"

    tier_val = getattr(gemini, tier_name, getattr(gemini, "SMART", tier_name))
    fn = getattr(gemini, "text", None)
    if not callable(fn):
        return None, "core.gemini.text not found"

    try:
        sig = inspect.signature(fn)
        params = sig.parameters
        kwargs: dict[str, Any] = {}
        if "tier" in params:
            kwargs["tier"] = tier_val
        if "timeout_ms" in params:
            kwargs["timeout_ms"] = int(timeout_s * 1000)
        elif "timeout" in params:
            kwargs["timeout"] = timeout_s
        if kwargs:
            out = fn(prompt, **kwargs)
        else:
            out = fn(prompt, tier_val)
        return (str(out).strip() if out else None), ""
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


def _simulate_demo_reply(role: str, prompt: str, expect_json: bool,
                         required_keys: Optional[list[str]]) -> Any:
    """Offline demo simulation — lets the user see Neural Storm fire with zero quota cost."""
    delay = random.uniform(0.35, 0.85)
    deadline = time.monotonic() + delay
    while time.monotonic() < deadline:
        if GOVERNOR.is_cancelled():
            return None
        time.sleep(0.05)

    if expect_json:
        obj: dict[str, Any] = {
            "role": role,
            "summary": f"[OFFLINE DEMO] {role} completed simulated reasoning with zero quota used.",
            "confidence": "demo",
            "points": [
                "Offline demo mode verifies Neural Storm and HUD flow safely.",
                "Switch off demo mode to run live Gemini reasoning.",
            ],
        }
        for k in (required_keys or []):
            obj.setdefault(k, f"demo_{k}")
        return obj
    return f"[OFFLINE DEMO] {role} completed simulated analysis (0 API calls spent)."


def call_model(
    prompt: str,
    *,
    role: str = "nexus",
    tier: Optional[str] = None,
    expect_json: bool = False,
    required_keys: Optional[list[str]] = None,
    use_cache: bool = True,
    demo: bool = False,
    timeout_s: float = 30.0,
    _allow_repair: bool = True,
) -> dict[str, Any]:
    """Central guarded model call. Always returns a structured result dict:
    {ok, data, text, cached, demo, error, quota_exhausted}."""
    prof = GOVERNOR.profile()
    use_tier = str(tier or prof["tier"]).upper()

    if GOVERNOR.is_cancelled():
        return {"ok": False, "data": None, "text": "", "cached": False, "demo": demo,
                "error": "Cancelled by stop switch.", "quota_exhausted": False}

    if not demo and use_cache:
        hit, val = CACHE.get(role, prompt, use_tier, expect_json)
        if hit:
            return {"ok": True, "data": val if expect_json else None,
                    "text": "" if expect_json else str(val),
                    "cached": True, "demo": False, "error": "", "quota_exhausted": False}

    cid = STORM.register(role, use_tier, demo=demo)

    if demo:
        sim = _simulate_demo_reply(role, prompt, expect_json, required_keys)
        if sim is None:
            STORM.finish(cid, "cancelled")
            return {"ok": False, "data": None, "text": "", "cached": False, "demo": True,
                    "error": "Cancelled.", "quota_exhausted": False}
        STORM.finish(cid, "done")
        return {"ok": True, "data": sim if expect_json else None,
                "text": "" if expect_json else str(sim),
                "cached": False, "demo": True, "error": "", "quota_exhausted": False}

    # Bounded retries (max 2) with exponential backoff + jitter on rate-limit/quota errors
    max_retries = 2
    last_err = ""
    raw_text: Optional[str] = None
    quota_hit = False

    for attempt in range(max_retries + 1):
        if GOVERNOR.is_cancelled():
            STORM.finish(cid, "cancelled")
            return {"ok": False, "data": None, "text": "", "cached": False, "demo": False,
                    "error": "Cancelled.", "quota_exhausted": False}

        ok_q, q_err = GOVERNOR.acquire(count_call=True)
        if not ok_q:
            quota_hit = True
            last_err = q_err
            break

        raw_text, call_err = _invoke_core_gemini(prompt, use_tier, timeout_s)
        if raw_text:
            break

        last_err = call_err or "Empty response from model."
        if _is_quota_error(last_err):
            quota_hit = True
            if attempt < max_retries:
                backoff = (1.2 * (2 ** attempt)) + random.uniform(0.1, 0.5)
                end_w = time.monotonic() + backoff
                while time.monotonic() < end_w and not GOVERNOR.is_cancelled():
                    time.sleep(0.05)
                continue
            break
        # Non-quota empty/transient failure: stop without retry storm
        break

    if not raw_text:
        STORM.finish(cid, "error")
        if quota_hit:
            new_mode = GOVERNOR.downgrade_mode()
            last_err = f"Quota exhausted or rate-limited ({last_err}). Switched NEXUS to {new_mode} mode."
        return {"ok": False, "data": None, "text": "", "cached": False, "demo": False,
                "error": last_err, "quota_exhausted": quota_hit}

    STORM.finish(cid, "done")
    ttl = float(get_settings().get("cache_ttl_sec", 600))

    if not expect_json:
        if use_cache:
            CACHE.put(role, prompt, use_tier, False, raw_text, ttl)
        return {"ok": True, "data": None, "text": raw_text, "cached": False,
                "demo": False, "error": "", "quota_exhausted": False}

    parsed = parse_strict_json(raw_text, required_keys)
    if parsed is not None:
        if use_cache:
            CACHE.put(role, prompt, use_tier, True, parsed, ttl)
        return {"ok": True, "data": parsed, "text": raw_text, "cached": False,
                "demo": False, "error": "", "quota_exhausted": False}

    # Attempt AT MOST ONE repair call, then fall back cleanly to plain text
    if _allow_repair and not GOVERNOR.is_cancelled():
        req_hint = ", ".join(required_keys or []) or "the fields present in the text"
        repair_prompt = (
            f"{PROMPTS['json_repair']}\nRequired keys: {req_hint}\n\n"
            f"BROKEN OUTPUT:\n{raw_text[:2400]}"
        )
        rep = call_model(
            repair_prompt, role=f"{role}_repair", tier="FAST",
            expect_json=False, use_cache=False, demo=False, _allow_repair=False,
        )
        if rep["ok"]:
            repaired = parse_strict_json(rep["text"], required_keys)
            if repaired is not None:
                if use_cache:
                    CACHE.put(role, prompt, use_tier, True, repaired, ttl)
                return {"ok": True, "data": repaired, "text": rep["text"], "cached": False,
                        "demo": False, "error": "", "quota_exhausted": False}

    fallback = {"_parsed": False, "_fallback_text": raw_text}
    return {"ok": True, "data": fallback, "text": raw_text, "cached": False,
            "demo": False, "error": "JSON fallback to plain text.", "quota_exhausted": False}


def call_parallel(tasks: list[dict[str, Any]], *, demo: bool = False) -> list[dict[str, Any]]:
    """Run independent model calls in parallel inside the current mode's worker
    and per-command call caps. Returns results in original task order."""
    prof = GOVERNOR.profile()
    cap = len(tasks) if demo else min(len(tasks), int(prof["max_calls"]))
    sliced = list(tasks[:cap])
    if not sliced:
        return []
    workers = max(1, min(int(prof["max_parallel"]), len(sliced)))
    results: list[Optional[dict[str, Any]]] = [None] * len(sliced)

    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="nexus-ai") as pool:
        fut_map = {}
        for idx, spec in enumerate(sliced):
            fut = pool.submit(
                call_model,
                spec["prompt"],
                role=spec.get("role", f"node_{idx + 1}"),
                tier=spec.get("tier"),
                expect_json=bool(spec.get("expect_json", False)),
                required_keys=spec.get("required_keys"),
                use_cache=bool(spec.get("use_cache", True)),
                demo=demo,
            )
            fut_map[fut] = idx

        for fut in as_completed(fut_map):
            idx = fut_map[fut]
            try:
                results[idx] = fut.result()
            except Exception as exc:
                results[idx] = {"ok": False, "data": None, "text": "", "cached": False,
                                "demo": demo, "error": f"{type(exc).__name__}: {exc}",
                                "quota_exhausted": False}
    return [r or {"ok": False, "data": None, "text": "", "error": "No result"} for r in results]


# ── Safe core/confirm.py Adapter & Thread-Safe Player Helpers ────────────────

def request_confirmation(title: str, detail: str, on_confirm: Callable[[], None]) -> tuple[bool, str]:
    """Gate irreversible or cloud-upload actions via core/confirm.request(...).
    Adapts cleanly whether confirm.request takes a callback or returns bool."""
    try:
        from core import confirm
        fn = getattr(confirm, "request", None)
        if not callable(fn):
            return False, "Confirmation gate unavailable; action cancelled for safety."
        sig = inspect.signature(fn)
        names = list(sig.parameters.keys())
        kwargs: dict[str, Any] = {}
        for k in ("on_confirm", "callback", "action", "fn"):
            if k in names:
                kwargs[k] = on_confirm
                break
        if kwargs:
            if "title" in names and "detail" in names:
                fn(title=title, detail=detail, **kwargs)
            elif "summary" in names:
                fn(summary=f"{title}: {detail}", **kwargs)
            else:
                fn(f"{title}: {detail}", **kwargs)
            return True, f"Confirmation requested on screen: {title}."
        # Blocking boolean style
        approved = bool(fn(f"{title}: {detail}"))
        if approved:
            on_confirm()
            return True, f"Confirmed: {title}."
        return False, f"Cancelled: {title}."
    except Exception as exc:
        log_event(f"confirm adapter failed: {type(exc).__name__}: {exc}")
        return False, "Could not show confirmation prompt; action cancelled for safety."


def ui_log(player, text: str) -> None:
    if player is not None and callable(getattr(player, "write_log", None)):
        try:
            player.write_log(f"SYS: {text}")
        except Exception:
            pass


def ui_content(player, title: str, text: str) -> None:
    if player is not None and callable(getattr(player, "show_content", None)):
        try:
            player.show_content(str(title)[:48], str(text)[:3950])
        except Exception:
            pass


def ui_say(player, instruction: str) -> None:
    if player is not None and callable(getattr(player, "request_say", None)):
        try:
            player.request_say(str(instruction))
        except Exception:
            pass


# ── Managed Background Job Runner (keeps nexus.run() < 100 ms) ───────────────

_ACTIVE_THREADS: list[threading.Thread] = []
_THREAD_LOCK = threading.Lock()


def submit_background(name: str, fn: Callable[[], None]) -> threading.Thread:
    def _wrapped():
        try:
            fn()
        except Exception as exc:
            log_event(f"background job '{name}' error: {type(exc).__name__}: {exc}")
        finally:
            with _THREAD_LOCK:
                _ACTIVE_THREADS[:] = [t for t in _ACTIVE_THREADS if t.is_alive()]

    th = threading.Thread(target=_wrapped, name=f"nexus-{name}", daemon=True)
    with _THREAD_LOCK:
        _ACTIVE_THREADS.append(th)
    th.start()
    return th


atexit.register(GOVERNOR.cancel_all)