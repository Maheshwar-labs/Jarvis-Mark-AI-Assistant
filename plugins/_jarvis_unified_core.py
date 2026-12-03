"""
plugins/_jarvis_unified_core.py — Integrated JARVIS Brain combining:
  1. Multi-API Fallback Engine (Groq <-> Gemini <-> OpenRouter <-> Local)
  2. Lightweight Hinglish Affective Emotion Core (PAD + 4 Neurochemicals)
  3. JEE Study & Focus Guard (Win32 local monitor, pw.live + EdTech whitelist,
     Smart YouTube Study-vs-Shorts filter, Instagram hard blacklist, 3.5 min
     tab grace, and 2-step Anti-Quit Reality Check + Emotional Persuasion)

Zero PyQt6 imports. Pure Python stdlib. Core i3 / 8 GB RAM safe.
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

try:
    from plugins._jarvis_api_fallback import APIKeyVault, FallbackBrainChain  # type: ignore
except Exception:
    from _jarvis_api_fallback import APIKeyVault, FallbackBrainChain  # type: ignore


EDTECH_WHITELIST: tuple[str, ...] = (
    "pw.live", "pw", "physics wallah", "arjuna", "lakshya", "prayas",
    "unacademy", "allen", "vedantu", "competishun", "esaral", "ncert",
    "nta.ac.in", "jeemain", "jeeadv", "alpha-foundation", "desmos",
    "khan academy", "examgoal", "marks app", "doubtnut", "embibe",
)

YOUTUBE_STUDY_CUES: tuple[str, ...] = (
    "jee", "iit", "physics", "chemistry", "maths", "mathematics",
    "ncert", "pyq", "dpp", "one shot", "lecture", "revision", "alakh",
    "eduniti", "mohit tyagi", "class 11", "class 12", "formula",
)

HARD_BLACKLIST: tuple[str, ...] = (
    "instagram", "reels", "shorts", "#shorts", "netflix", "hotstar",
    "snapchat", "reddit", "bgmi", "valorant", "minecraft", "memes",
)

BROWSER_MARKERS: tuple[str, ...] = (
    "google chrome", "microsoft edge", "brave", "mozilla firefox", "opera",
)

EMOTION_CUES: dict[str, tuple[tuple[str, ...], float, float]] = {
    "joy": (("happy", "khush", "mast", "maza", "awesome", "badhiya"), 0.8, 0.6),
    "frustration": (("error", "dikkat", "frustrated", "pareshan", "stuck", "bakwas"), -0.65, 0.7),
    "sadness": (("sad", "udaas", "dukhi", "tired", "thak", "mood off"), -0.7, -0.35),
    "determination": (("padhna", "study", "jee", "focus", "target", "crack"), 0.55, 0.7),
}


class IntegratedJarvisEngine:
    """Unified controller for API Fallback, Emotion State, and JEE Study Shield."""

    def __init__(self, key_path: Path | None = None) -> None:
        self.vault = APIKeyVault(key_path=key_path)
        self.brain = FallbackBrainChain(vault=self.vault)
        self._lock = threading.Lock()
        self.initialized: bool = self.vault.has_any_key()

        # Affective state
        self.emotion_state: dict[str, Any] = {
            "dominant_emotion": "calm",
            "valence": 0.25,
            "arousal": 0.15,
            "dopamine": 0.60,
            "cortisol": 0.20,
        }

        # JEE Study Shield state
        self.study_active: bool = False
        self.study_subject: str = "Physics"
        self.tab_grace_sec: float = 210.0  # 3.5 minutes
        self.distractions_count: int = 0
        self.tabs_closed: int = 0
        self._quit_attempts: int = 0
        self._grace_seen: dict[str, float] = {}
        self._stop_evt: threading.Event | None = None
        self._monitor_thread: threading.Thread | None = None

    def initialize_system(
        self,
        groq_key: str = "",
        gemini_key: str = "",
        openrouter_key: str = "",
        preferred_provider: str = "groq",
    ) -> dict[str, Any]:
        status = self.vault.save_keys(
            groq_key=groq_key,
            gemini_key=gemini_key,
            openrouter_key=openrouter_key,
            preferred_provider=preferred_provider,
        )
        self.initialized = True
        return {"status": "INITIALIZED", "keys": status}

    def update_emotion(self, text: str) -> dict[str, Any]:
        low = (text or "").lower()
        negated = any(n in low for n in ("not ", "nahi", "nahin", "bilkul nahi"))
        detected = "calm"
        val, aro = 0.2, 0.1
        for emo, (cues, v, a) in EMOTION_CUES.items():
            if any(c in low for c in cues):
                detected = emo
                val, aro = v, a
                break
        if negated and detected == "joy":
            detected, val, aro = "sadness", -0.65, -0.3

        self.emotion_state["dominant_emotion"] = detected
        self.emotion_state["valence"] = round(self.emotion_state["valence"] * 0.6 + val * 0.4, 2)
        self.emotion_state["arousal"] = round(self.emotion_state["arousal"] * 0.6 + aro * 0.4, 2)
        if val > 0:
            self.emotion_state["dopamine"] = round(min(0.95, self.emotion_state["dopamine"] + 0.08), 2)
            self.emotion_state["cortisol"] = round(max(0.10, self.emotion_state["cortisol"] - 0.05), 2)
        else:
            self.emotion_state["cortisol"] = round(min(0.90, self.emotion_state["cortisol"] + 0.10), 2)
            self.emotion_state["dopamine"] = round(max(0.20, self.emotion_state["dopamine"] - 0.06), 2)
        return dict(self.emotion_state)

    def chat(self, user_message: str) -> dict[str, Any]:
        emo = self.update_emotion(user_message)
        sys_prompt = (
            "You are JARVIS, a warm, grounded Hinglish AI peer and JEE mentor built by Maheshwar Sir. "
            f"Current detected user mood: {emo['dominant_emotion']} (valence={emo['valence']}). "
            "Respond naturally in Hinglish without lecturing."
        )
        res = self.brain.generate(user_message, system_prompt=sys_prompt)
        res["emotion"] = emo
        return res

    def classify_window(self, title: str, now_ts: float | None = None) -> str:
        now = time.time() if now_ts is None else now_ts
        low = (title or "").lower()
        if not low:
            return "SAFE"
        is_browser = any(b in low for b in BROWSER_MARKERS)
        if not is_browser:
            return "SAFE"
        if any(bad in low for bad in HARD_BLACKLIST):
            return "BLOCK_NOW"
        if "youtube" in low:
            if any(good in low for good in YOUTUBE_STUDY_CUES):
                return "ALLOW"
            first = self._grace_seen.setdefault(low, now)
            return "GRACE" if (now - first) < self.tab_grace_sec else "BLOCK_NOW"
        if any(w in low for w in EDTECH_WHITELIST) or any(g in low for g in YOUTUBE_STUDY_CUES):
            return "ALLOW"
        first = self._grace_seen.setdefault(low, now)
        return "GRACE" if (now - first) < self.tab_grace_sec else "BLOCK_NOW"

    def _win32_monitor_loop(self, stop_evt: threading.Event) -> None:
        while not stop_evt.is_set():
            try:
                if os.name == "nt" and hasattr(ctypes, "windll"):
                    user32 = ctypes.windll.user32
                    hwnd = int(user32.GetForegroundWindow())
                    if hwnd:
                        ln = int(user32.GetWindowTextLengthW(hwnd))
                        if ln > 0:
                            buf = ctypes.create_unicode_buffer(ln + 1)
                            user32.GetWindowTextW(hwnd, buf, ln + 1)
                            verdict = self.classify_window(buf.value)
                            if verdict == "BLOCK_NOW":
                                self.distractions_count += 1
                                # Safe Ctrl+W with key-up guarantee
                                user32.keybd_event(0x11, 0, 0, 0)
                                user32.keybd_event(0x57, 0, 0, 0)
                                time.sleep(0.025)
                                user32.keybd_event(0x57, 0, 0x0002, 0)
                                user32.keybd_event(0x11, 0, 0x0002, 0)
                                self.tabs_closed += 1
                                time.sleep(2.5)
            except Exception:
                pass
            stop_evt.wait(1.5)

    def start_jee_study(self, subject: str = "Physics") -> dict[str, Any]:
        with self._lock:
            self.study_active = True
            self.study_subject = subject or "Physics"
            self._quit_attempts = 0
            self._grace_seen.clear()
            if self._stop_evt is not None:
                self._stop_evt.set()
            evt = threading.Event()
            self._stop_evt = evt
            self._monitor_thread = threading.Thread(
                target=self._win32_monitor_loop, args=(evt,), daemon=True
            )
            self._monitor_thread.start()
            return {"status": "STUDY_ON", "subject": self.study_subject, "grace_min": 3.5}

    def stop_jee_study(self, force: bool = False) -> dict[str, Any]:
        with self._lock:
            if self.study_active and not force:
                self._quit_attempts += 1
                if self._quit_attempts == 1:
                    return {
                        "status": "REALITY_CHECK",
                        "message": "Sir, study mode band karne ka koi fayda nahi hai. Abhi 15 minute ki distraction aapke JEE rank ko peeche kheench degi.",
                    }
                if self._quit_attempts == 2:
                    return {
                        "status": "EMOTIONAL_CHECK",
                        "message": "Sir, IIT/NIT ka sapna aur aapki mehnat yaad kijiye. Mood off hone par hi asli toppers padhte hain—bas 15 minute aur!",
                    }
            self.study_active = False
            self._quit_attempts = 0
            if self._stop_evt is not None:
                self._stop_evt.set()
                self._stop_evt = None
            return {
                "status": "STUDY_OFF",
                "distractions_blocked": self.tabs_closed,
                "total_distractions": self.distractions_count,
            }

    def get_status(self) -> dict[str, Any]:
        return {
            "initialized": self.initialized,
            "keys": self.vault.get_masked_status(),
            "last_provider": self.brain.last_provider,
            "emotion": dict(self.emotion_state),
            "jee_study_active": self.study_active,
            "jee_subject": self.study_subject,
            "tabs_closed": self.tabs_closed,
        }


_INSTANCE: IntegratedJarvisEngine | None = None


def get_integrated_engine() -> IntegratedJarvisEngine:
    global _INSTANCE
    if _INSTANCE is None:
        _INSTANCE = IntegratedJarvisEngine()
    return _INSTANCE
