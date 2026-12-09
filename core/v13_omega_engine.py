"""core/v13_omega_engine.py — JARVIS v13 OMEGA PRO Core Acoustic & Voice Engine.

Built directly on the proven v13 SupremeClapSnapEngine + HeyJarvisVoiceWake
architecture, stripped of all bloat/lock-screen/volume bugs, and upgraded for
100% clipboard-safe precision on ONLY 4 launch triggers:
  1. 2x Hand Clap
  2. 2x Chutki (Finger Snap)
  3. "Hey Jarvis"
  4. "Wake up Jarvis"

Hardware target: Intel i3 (5th/6th Gen), 8 GB RAM, Windows 10/11, no GPU.
"""
from __future__ import annotations

import json
import os
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np

RATE = 16000
BLOCK_SIZE = 512      # 32 ms @ 16 kHz
RING_SIZE = 1024      # 64 ms sliding history

# Strict wake phrase lists — ONLY "Hey Jarvis" and "Wake up Jarvis"
_WAKE_UP_PHRASES = (
    "wake up jarvis", "wakeup jarvis", "wake up jarwis", "wake up javis",
    "jarvis wake up", "jarwis wake up", "woke up jarvis", "wake up service",
)
_HEY_JARVIS_PHRASES = (
    "hey jarvis", "he jarvis", "hey jarwis", "hey javis", "hay jarvis",
    "hi jarvis", "ok jarvis", "hello jarvis", "hey service",
)


def match_wake_phrase(text: str) -> str | None:
    """Return 'wake_up_jarvis', 'hey_jarvis', or None. Ignores all other speech."""
    cleaned = " ".join((text or "").lower().strip().split())
    if not cleaned:
        return None
    for phrase in _WAKE_UP_PHRASES:
        if phrase in cleaned:
            return "wake_up_jarvis"
    for phrase in _HEY_JARVIS_PHRASES:
        if phrase in cleaned:
            return "hey_jarvis"
    return None


class OmegaV13Profile:
    """Crash-safe atomic JSON profile for learned Clap & Chutki templates."""

    FEATURE_KEYS = (
        "peak", "crest", "kurtosis", "centroid_khz",
        "flatness", "zcr", "hf_ratio", "attack", "decay_ratio",
    )

    DEFAULTS: dict = {
        "clap_template": None,
        "snap_template": None,
        "trigger_count": 0,
        "bartan_reject_count": 0,
        "typing_reject_count": 0,
        "noise_reject_count": 0,
        "clap_enabled": True,
        "chutki_enabled": True,
        "voice_wake_enabled": True,
        "standby_preload": False,       # OFF by default -> 100% clipboard-safe
        "voice_threshold": 0.35,
        "voice_gain": 2.5,
        "night_stealth_enabled": True,
        "hud_pill_enabled": True,
        "chime_enabled": True,
        "adaptive_enabled": True,
    }

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.data: dict = dict(self.DEFAULTS)
        self.load()

    def load(self) -> None:
        """Load JSON safely, preserving defaults for missing keys."""
        try:
            if self.path.exists():
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    for key in self.DEFAULTS:
                        if key in raw:
                            self.data[key] = raw[key]
        except Exception:
            pass

    def save(self) -> None:
        """Write JSON atomically using a temporary file and os.replace."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)
        except Exception:
            pass

    def update_template(self, feats_list: list[dict[str, float]], kind: str) -> None:
        """Update learned clap or chutki template via 80/20 EMA smoothing."""
        if not self.data.get("adaptive_enabled", True) or not feats_list:
            return
        if kind not in ("clap", "snap", "chutki"):
            return
        slot = "snap_template" if kind in ("snap", "chutki") else "clap_template"
        med = {
            k: round(float(np.median([float(f.get(k, 0.0)) for f in feats_list])), 4)
            for k in self.FEATURE_KEYS
        }
        old = self.data.get(slot)
        if isinstance(old, dict):
            self.data[slot] = {
                k: round(0.80 * float(old.get(k, med[k])) + 0.20 * med[k], 4)
                for k in self.FEATURE_KEYS
            }
        else:
            self.data[slot] = med
        self.data["trigger_count"] = int(self.data.get("trigger_count", 0)) + 1
        self.save()

    def bump_reject(self, category: str) -> None:
        """Increment rejection counters in memory without disk writes."""
        key = {
            "bartan": "bartan_reject_count",
            "typing": "typing_reject_count",
        }.get(category, "noise_reject_count")
        self.data[key] = int(self.data.get(key, 0)) + 1

    def total_rejected(self) -> int:
        return (
            int(self.data.get("bartan_reject_count", 0))
            + int(self.data.get("typing_reject_count", 0))
            + int(self.data.get("noise_reject_count", 0))
        )

    def reset_templates(self) -> None:
        """Reset all learned acoustic templates and hit counters."""
        self.data["clap_template"] = None
        self.data["snap_template"] = None
        self.data["trigger_count"] = 0
        self.data["bartan_reject_count"] = 0
        self.data["typing_reject_count"] = 0
        self.data["noise_reject_count"] = 0
        self.save()


class SpeechBandVAD:
    """Fast pure-NumPy 300-3400 Hz speech activity gate (zero extra packages)."""

    def __init__(self) -> None:
        self._freqs = np.fft.rfftfreq(BLOCK_SIZE, 1.0 / RATE).astype(np.float32)
        self._speech_mask = (self._freqs >= 300.0) & (self._freqs <= 3400.0)
        self._win = np.hanning(BLOCK_SIZE).astype(np.float32)
        self._floor = 0.005

    def is_speech(self, block: np.ndarray) -> bool:
        """Return True when voice-band energy rises clearly above room noise."""
        if block.size != BLOCK_SIZE:
            return False
        rms = float(np.sqrt(np.mean(block * block)) + 1e-7)
        if rms < max(0.004, self._floor * 1.85):
            self._floor = max(0.002, min(0.04, 0.96 * self._floor + 0.04 * rms))
            return False
        mag = np.abs(np.fft.rfft((block - float(np.mean(block))) * self._win)) + 1e-8
        ratio = float(np.sum(mag[self._speech_mask]) / (np.sum(mag) + 1e-8))
        return ratio >= 0.42


class HybridV13VoiceWake:
    """Parallel Dual-Path Voice Wake for ONLY 'Hey Jarvis' and 'Wake up Jarvis'.

    Path 1 (Offline): openwakeword with v13's proven 2.5x boost + soft-clip AGC.
    Path 2 (Parallel VAD): Speech-band VAD dispatches short spoken utterances to
    SpeechRecognition in a background thread so 'Wake up Jarvis' always works
    even while openwakeword is active.
    """

    def __init__(self, on_wake, threshold: float = 0.35, gain: float = 2.5, logger=print) -> None:
        self.on_wake = on_wake
        self.threshold = float(threshold)
        self.gain = float(gain)
        self.logger = logger

        self.mode = "off"
        self._oww_det = None
        self._sr_available = False
        self._vad = SpeechBandVAD()

        self._pre_buf: deque[np.ndarray] = deque(maxlen=10)
        self._utt_blocks: list[np.ndarray] = []
        self._in_speech = False
        self._silence_count = 0
        self._sr_busy = False
        self._last_sr_ts = 0.0
        self._last_wake_ts = 0.0

    def start(self) -> str:
        """Initialize offline openwakeword and parallel SpeechRecognition fallback."""
        oww_ok = False
        try:
            from core.wake_word import WakeWordDetector, is_ready
            if is_ready():
                det = WakeWordDetector(
                    on_detect=lambda: self._fire("hey_jarvis"),
                    threshold=self.threshold,
                    logger=lambda m: self.logger(f"[V13-OWW] {m}"),
                )
                if det.start():
                    self._oww_det = det
                    oww_ok = True
        except Exception as e:
            self.logger(f"openwakeword unavailable: {e!r}")

        sr_ok = False
        try:
            import speech_recognition as _sr  # noqa: F401
            self._sr_available = True
            sr_ok = True
        except Exception:
            self._sr_available = False

        if oww_ok and sr_ok:
            self.mode = "hybrid"
        elif oww_ok:
            self.mode = "offline"
        elif sr_ok:
            self.mode = "speech_rec"
        else:
            self.mode = "off"

        self.logger(f"Voice Wake active (mode={self.mode}, thr={self.threshold:.2f}, gain={self.gain:.1f}x)")
        return self.mode

    def stop(self) -> None:
        """Stop detectors and clear audio queues."""
        if self._oww_det is not None:
            try:
                self._oww_det.stop()
            except Exception:
                pass
            self._oww_det = None
        self._pre_buf.clear()
        self._utt_blocks.clear()
        self._in_speech = False
        self._silence_count = 0
        self.mode = "off"

    def _fire(self, kind: str) -> None:
        now = time.monotonic()
        if (now - self._last_wake_ts) < 3.5:
            return
        self._last_wake_ts = now
        try:
            self.on_wake(kind)
        except Exception as e:
            self.logger(f"voice wake callback error: {e!r}")

    def _soft_pcm16(self, block: np.ndarray) -> np.ndarray:
        """Apply soft-limited gain (v13's 2.5x boost without harsh digital clipping)."""
        boosted = np.tanh(block * self.gain * 0.88) * 0.96
        return (np.clip(boosted, -1.0, 1.0) * 32767.0).astype(np.int16)

    def feed(self, mono_block: np.ndarray) -> None:
        """Feed one 512-sample float32 block to both offline and VAD phrase paths."""
        if self.mode == "off" or mono_block is None or len(mono_block) == 0:
            return

        blk = np.asarray(mono_block, dtype=np.float32)

        # Path 1: Always-on offline openwakeword ("Hey Jarvis")
        if self._oww_det is not None:
            try:
                self._oww_det.feed(self._soft_pcm16(blk))
            except Exception:
                pass

        # Path 2: Parallel speech-gated phrase catcher ("Wake up Jarvis" & "Hey Jarvis")
        if not self._sr_available:
            return

        if self._vad.is_speech(blk):
            if not self._in_speech:
                self._in_speech = True
                self._utt_blocks = list(self._pre_buf)
            self._utt_blocks.append(blk.copy())
            self._silence_count = 0
            if len(self._utt_blocks) >= 72:
                self._dispatch_phrase()
        else:
            self._pre_buf.append(blk.copy())
            if self._in_speech:
                self._utt_blocks.append(blk.copy())
                self._silence_count += 1
                if self._silence_count >= 8:
                    self._dispatch_phrase()

    def _dispatch_phrase(self) -> None:
        blocks = self._utt_blocks
        self._utt_blocks = []
        self._in_speech = False
        self._silence_count = 0

        now = time.monotonic()
        if len(blocks) < 14 or self._sr_busy or (now - self._last_sr_ts) < 0.8:
            return

        self._sr_busy = True
        self._last_sr_ts = now
        audio_f32 = np.concatenate(blocks)
        threading.Thread(target=self._recognize_bg, args=(audio_f32,), daemon=True).start()

    def _recognize_bg(self, audio_f32: np.ndarray) -> None:
        try:
            import speech_recognition as sr
            pcm16 = self._soft_pcm16(audio_f32).tobytes()
            audio_data = sr.AudioData(pcm16, RATE, 2)
            rec = sr.Recognizer()
            text = rec.recognize_google(audio_data, language="en-IN")
            kind = match_wake_phrase(text)
            if kind is not None:
                self.logger(f"Voice wake verified: '{text}' -> {kind}")
                self._fire(kind)
        except Exception:
            pass
        finally:
            self._sr_busy = False


class SupremeV13ProEngine:
    """Upgraded v13 acoustic engine for ONLY 2x Hand Clap & 2x Chutki.

    Keeps v13's proven, responsive 6-feature scoring intact while adding:
      - Flat-passband ~115 Hz fan/desk-thump high-pass blocker
      - 1024-sample ring buffer + right-edge deferral (zero split-block misses)
      - Dedicated low peak floor for soft laptop-mic Chutki
      - Physics-based Anti-Bartan filter (narrowband harmonic + slow decay)
      - Zero-hook Pure-Acoustic Typing Clatter Suppressor (clipboard-safe)
    """

    PRESETS = {
        "low":    {"clap_peak": 0.085, "snap_peak": 0.045, "ratio": 5.5, "min_score": 0.58},
        "normal": {"clap_peak": 0.048, "snap_peak": 0.022, "ratio": 4.0, "min_score": 0.48},
        "high":   {"clap_peak": 0.028, "snap_peak": 0.014, "ratio": 3.2, "min_score": 0.40},
    }

    def __init__(
        self,
        profile: OmegaV13Profile | None = None,
        sensitivity: str = "normal",
        clap_enabled: bool = True,
        chutki_enabled: bool = True,
        learn_mode: str = "",
    ) -> None:
        self.profile = profile
        self.sensitivity = str(sensitivity or "normal").lower()
        p = self.PRESETS.get(self.sensitivity, self.PRESETS["normal"])

        self.clap_peak = p["clap_peak"]
        self.snap_peak = p["snap_peak"]
        self._apply_learned_floors(profile)

        self.ratio = p["ratio"]
        self.min_score = p["min_score"]
        self.clap_enabled = bool(clap_enabled)
        self.chutki_enabled = bool(chutki_enabled)
        self.learn_mode = str(learn_mode or "").lower()

        # Pre-allocated DSP buffers
        self._ring = np.zeros(RING_SIZE, dtype=np.float32)
        self._hpf_tail = np.zeros(64, dtype=np.float32)
        self._win = np.hanning(BLOCK_SIZE).astype(np.float32)
        self._freqs = np.fft.rfftfreq(BLOCK_SIZE, 1.0 / RATE).astype(np.float32)
        self._sub_mask = (self._freqs >= 50) & (self._freqs < 450)
        self._low_mask = (self._freqs >= 80) & (self._freqs < 800)
        self._mid_mask = (self._freqs >= 800) & (self._freqs < 2500)
        self._high_mask = (self._freqs >= 2500) & (self._freqs <= 7500)
        self._valid_mask = self._freqs >= 80

        # Cadence & confirmation state
        self._min_gap_s = 0.13
        self._max_gap_s = 1.00
        self._base_ring_frames = 3      # 96 ms fast confirm for deliberate claps/snaps
        self._soft_typing_frames = 8    # 256 ms quiet confirm for soft keyboard-level clicks

        self._floor_rms = 0.006
        self._recent_rms: deque[float] = deque(maxlen=4)
        self._soft_click_ts: deque[float] = deque(maxlen=8)
        self._hits: list[tuple[float, str, dict[str, float], float]] = []
        self._last_hit_ts = -10.0
        self._cooldown_until = -10.0
        self._deferred_hit: tuple[float, int, float] | None = None

        self._ring_watch = False
        self._ring_frames = 0
        self._ring_target = self._base_ring_frames
        self._ring_loud_count = 0
        self._hit_rms = 0.0
        self._soft_pending = False
        self._pending_fire: tuple[str, list[dict[str, float]], float] | None = None

        # Telemetry & training
        self.trained_samples: list[dict[str, float]] = []
        self.last_reason = ""
        self.last_confidence = 0.0
        self.last_impulse_type = "clap"
        self.last_peak = 0.0
        self.ema_ms = 0.10

    def _apply_learned_floors(self, profile: OmegaV13Profile | None) -> None:
        if not profile:
            return
        ct = profile.data.get("clap_template")
        if isinstance(ct, dict) and isinstance(ct.get("peak"), (int, float)):
            self.clap_peak = min(self.clap_peak, max(0.020, float(ct["peak"]) * 0.48))
        st = profile.data.get("snap_template")
        if isinstance(st, dict) and isinstance(st.get("peak"), (int, float)):
            self.snap_peak = min(self.snap_peak, max(0.011, float(st["peak"]) * 0.48))

    def room_condition(self) -> str:
        """Describe current room noise level from adaptive RMS floor."""
        if self._floor_rms < 0.011:
            return "Quiet Room"
        if self._floor_rms < 0.026:
            return "Moderate Noise"
        return "Noisy Room (Auto-Calibrated)"

    def reset(self) -> None:
        """Clear pending hits and decay monitors."""
        self._hits.clear()
        self._recent_rms.clear()
        self._soft_click_ts.clear()
        self._deferred_hit = None
        self._ring_watch = False
        self._ring_frames = 0
        self._ring_target = self._base_ring_frames
        self._ring_loud_count = 0
        self._soft_pending = False
        self._pending_fire = None
        self.last_reason = ""

    def _rumble_filter(self, x: np.ndarray) -> np.ndarray:
        """Flat-passband ~115 Hz moving-average DC/fan rumble blocker (< 0.02 ms)."""
        ext = np.concatenate((self._hpf_tail, x))
        cs = np.cumsum(ext, dtype=np.float64)
        ma = (cs[64:] - cs[:-64]) * (1.0 / 64.0)
        self._hpf_tail = x[-64:].copy()
        return (x - ma).astype(np.float32)

    def _extract_features(self, x: np.ndarray) -> dict[str, float]:
        """Extract v13's proven features plus decay_ratio & spectral peakiness."""
        peak = float(np.max(np.abs(x)))
        rms = float(np.sqrt(np.mean(x * x)) + 1e-7)
        crest = peak / rms

        xc = x - float(np.mean(x))
        m2 = float(np.mean(xc * xc)) + 1e-12
        m4 = float(np.mean(xc * xc * xc * xc))
        kurtosis = min(65.0, m4 / (m2 * m2))

        abs_x = np.abs(x)
        p_idx = int(np.argmax(abs_x))
        above = np.where(abs_x[:p_idx + 1] >= (0.15 * peak))[0]
        rise = max(1, p_idx - int(above[0])) if len(above) > 0 else 1
        attack = min(1.0, (peak / rise) * 8.0)

        h0 = max(0, p_idx - 24)
        h1 = min(BLOCK_SIZE, p_idx + 72)
        t0 = min(BLOCK_SIZE - 48, p_idx + 120)
        t1 = min(BLOCK_SIZE, t0 + 192)
        head_rms = float(np.sqrt(np.mean(x[h0:h1] ** 2)) + 1e-7)
        tail_rms = float(np.sqrt(np.mean(x[t0:t1] ** 2)) + 1e-7)
        decay_ratio = tail_rms / head_rms

        signs = np.signbit(x)
        zcr = float(np.mean(signs[1:] != signs[:-1]))

        mag = np.abs(np.fft.rfft(xc * self._win)) + 1e-8
        v_mag = mag[self._valid_mask]
        v_freqs = self._freqs[self._valid_mask]
        mag_sum = float(np.sum(v_mag))

        centroid_khz = float(np.sum(v_freqs * v_mag) / mag_sum) / 1000.0
        geo_mean = float(np.exp(np.mean(np.log(v_mag))))
        mean_mag = float(np.mean(v_mag)) + 1e-8
        flatness = geo_mean / mean_mag
        peakiness = float(np.max(v_mag) / mean_mag)

        sub = float(np.sum(mag[self._sub_mask]))
        lo = float(np.sum(mag[self._low_mask]))
        mid = float(np.sum(mag[self._mid_mask]))
        hi = float(np.sum(mag[self._high_mask]))
        tot = lo + mid + hi + 1e-7
        hf_ratio = (0.40 * mid + hi) / tot
        hi_only = hi / tot
        sub_ratio = sub / (tot + sub + 1e-7)

        return {
            "peak": peak, "rms": rms, "crest": crest, "kurtosis": kurtosis,
            "attack": attack, "zcr": zcr, "centroid_khz": centroid_khz,
            "flatness": flatness, "peakiness": peakiness, "hf_ratio": hf_ratio,
            "hi_only": hi_only, "sub_ratio": sub_ratio, "decay_ratio": decay_ratio,
        }

    def _reject_non_human(self, f: dict[str, float]) -> str | None:
        """Block metallic bartan drops, heavy door slams, and flat speech/TV noise."""
        # 1. Steel bartan / utensil: narrowband harmonic peak AND slow ring-down tail
        if f["decay_ratio"] > 0.46 and f["flatness"] < 0.068 and f["peakiness"] > 13.5:
            return "bartan"
        if f["decay_ratio"] > 0.60 and f["peakiness"] > 17.5:
            return "bartan"
        if f["decay_ratio"] > 0.78 and f["flatness"] < 0.16:
            return "bartan"
        # 2. Door slam / heavy desk thump (< 450 Hz bass)
        if f["sub_ratio"] > 0.44 and f["centroid_khz"] < 0.85:
            return "noise"
        # 3. Sustained hum / speech / TV (not a crisp impulse)
        if f["crest"] < 1.95 or f["kurtosis"] < 3.6:
            return "noise"
        return None

    def _template_similarity(self, f: dict[str, float], slot: str) -> float:
        if not self.profile:
            return 0.0
        tpl = self.profile.data.get(slot)
        if not isinstance(tpl, dict):
            return 0.0
        scales = {"crest": 2.5, "kurtosis": 15.0, "centroid_khz": 2.0, "flatness": 0.25, "hf_ratio": 0.45}
        diffs = [abs(float(f[k]) - float(tpl[k])) / sc for k, sc in scales.items() if k in tpl and k in f]
        if not diffs:
            return 0.0
        dist = sum(diffs) / len(diffs)
        return max(-0.06, min(0.15, 0.15 - 0.12 * dist))

    def _score_v13(self, f: dict[str, float]) -> tuple[str | None, float]:
        """v13's proven 6-feature scoring enhanced with fast-decay reward & Clap/Chutki routing."""
        s_hf = min(1.0, max(0.0, (f["hf_ratio"] - 0.20) / 0.45))
        s_crest = min(1.0, max(0.0, (f["crest"] - 2.0) / 2.2))
        s_kurt = min(1.0, max(0.0, (f["kurtosis"] - 4.0) / 16.0))
        s_cent = min(1.0, max(0.0, (f["centroid_khz"] - 0.95) / 2.2))
        s_flat = min(1.0, max(0.0, (f["flatness"] - 0.04) / 0.25))
        s_att = min(1.0, max(0.0, f["attack"]))
        s_dec = min(1.0, max(0.0, (0.76 - f["decay_ratio"]) / 0.55))

        base = (
            0.22 * s_hf + 0.19 * s_crest + 0.16 * s_kurt + 0.13 * s_cent
            + 0.12 * s_dec + 0.09 * s_flat + 0.09 * s_att
        )

        # Classify cleanly as Chutki vs Clap using physical peak, high-band ratio, & decay
        is_chutki = (
            f["peak"] < self.clap_peak
            or f["hi_only"] >= 0.50
            or (f["decay_ratio"] <= 0.12 and f["peakiness"] >= 8.5)
        )
        imp_kind = "chutki" if is_chutki else "clap"

        if imp_kind == "clap" and not self.clap_enabled:
            return None, round(base, 3)
        if imp_kind == "chutki" and not self.chutki_enabled:
            return None, round(base, 3)
        if imp_kind == "clap" and f["peak"] < self.clap_peak:
            return None, round(base, 3)
        if imp_kind == "chutki" and (f["peak"] < self.snap_peak or f["centroid_khz"] < 1.50):
            return None, round(base, 3)

        slot = "snap_template" if imp_kind == "chutki" else "clap_template"
        score = min(1.0, max(0.0, base + self._template_similarity(f, slot)))
        if score < self.min_score:
            return None, round(score, 3)
        return imp_kind, round(score, 3)

    @staticmethod
    def _pair_consistent(h1: tuple[float, str, dict[str, float], float],
                         h2: tuple[float, str, dict[str, float], float]) -> bool:
        """Verify two hits belong together (not two unrelated room noises)."""
        p1, p2 = max(1e-5, h1[2]["peak"]), max(1e-5, h2[2]["peak"])
        if max(p1 / p2, p2 / p1) > 4.2:
            return False
        if abs(h1[2]["centroid_khz"] - h2[2]["centroid_khz"]) > 2.6:
            return False
        return True

    def _check_soft_typing_burst(self, now: float, peak: float, conf: float) -> bool:
        """Pure-acoustic keyboard guard: suppresses rapid soft keystroke bursts."""
        while self._soft_click_ts and (now - self._soft_click_ts[0]) > 1.15:
            self._soft_click_ts.popleft()
        if peak >= max(self.clap_peak * 1.35, 0.060) or conf >= 0.80:
            return False
        self._soft_click_ts.append(now)
        return len(self._soft_click_ts) >= 4

    def _advance_ring_watch(self, rms: float) -> str | None:
        """Watch post-impulse frames to reject metallic ring-down and soft typing trains."""
        self._ring_frames += 1
        ring_thresh = max(self._floor_rms * 3.4, self._hit_rms * 0.48, 0.022)
        if self._ring_frames >= 2 and rms > ring_thresh:
            self._ring_loud_count += 1

        if self._ring_loud_count >= 2:
            if self._hits:
                self._hits.pop()
            self._pending_fire = None
            self._ring_watch = False
            self._ring_frames = 0
            self._ring_loud_count = 0
            self._soft_pending = False
            if self.profile:
                self.profile.bump_reject("noise")
            self.last_reason = "blocked ringing/sustained noise"
            return None

        if self._ring_frames >= self._ring_target:
            self._ring_watch = False
            self._ring_frames = 0
            self._ring_loud_count = 0
            self._soft_pending = False
            if self._pending_fire is not None:
                kind, feats_pair, avg_conf = self._pending_fire
                self._pending_fire = None
                self.reset()
                self.last_confidence = avg_conf
                self.last_impulse_type = kind
                if self.profile:
                    self.profile.update_template(feats_pair, kind=kind)
                self.last_reason = f"2x {kind.upper()} ({avg_conf*100:.0f}%) -> Launching JARVIS!"
                return f"double_{kind}"
        return None

    def _analyze_centered(self, centered: np.ndarray, hit_ts: float, hit_rms: float) -> str | None:
        """Score a peak-centered 512-sample impulse and update the 2-hit state machine."""
        feats = self._extract_features(centered)
        rej = self._reject_non_human(feats)
        if rej is not None:
            if self.profile:
                self.profile.bump_reject(rej)
            self.last_reason = (
                f"blocked {rej} (pk={feats['peak']:.3f}, flat={feats['flatness']:.3f}, "
                f"dec={feats['decay_ratio']:.2f})"
            )
            return None

        imp_kind, conf = self._score_v13(feats)
        if imp_kind is None:
            self.last_reason = (
                f"low score {conf:.2f} (pk={feats['peak']:.3f}, c={feats['centroid_khz']:.1f}k)"
            )
            return None

        if not self.learn_mode and self._check_soft_typing_burst(hit_ts, feats["peak"], conf):
            self.reset()
            self._cooldown_until = hit_ts + 0.65
            if self.profile:
                self.profile.bump_reject("typing")
            self.last_reason = "blocked soft keyboard typing clatter"
            return None

        self._last_hit_ts = hit_ts
        self.last_impulse_type = imp_kind

        if self.learn_mode:
            self.trained_samples.append(feats)
            self.last_reason = f"trained {self.learn_mode} #{len(self.trained_samples)} ({conf*100:.0f}%)"
            return None

        # Abort soft pending pair if a 3rd soft keystroke arrives during quiet confirm
        if self._pending_fire is not None and self._soft_pending:
            self.reset()
            self._cooldown_until = hit_ts + 0.65
            if self.profile:
                self.profile.bump_reject("typing")
            self.last_reason = "blocked typing train (3+ soft clicks)"
            return None

        if self._hits and (hit_ts - self._hits[-1][0]) > self._max_gap_s:
            self._hits.clear()

        self._hits.append((hit_ts, imp_kind, feats, conf))
        self._ring_watch = True
        self._ring_frames = 0
        self._ring_target = self._base_ring_frames
        self._ring_loud_count = 0
        self._hit_rms = hit_rms

        if len(self._hits) >= 2:
            h1, h2 = self._hits[-2], self._hits[-1]
            if self._pair_consistent(h1, h2):
                kind = h2[1] if h1[1] == h2[1] else (h1[1] if h1[3] >= h2[3] else h2[1])
                avg_conf = round(0.5 * (h1[3] + h2[3]), 2)
                self._pending_fire = (kind, [h1[2], h2[2]], avg_conf)
                is_soft = max(h1[2]["peak"], h2[2]["peak"]) < 0.044
                self._soft_pending = is_soft
                self._ring_target = self._soft_typing_frames if is_soft else self._base_ring_frames
                self.last_reason = f"{imp_kind} #2 ({conf*100:.0f}%) verifying..."
            else:
                self._hits = [h2]
                if self.profile:
                    self.profile.bump_reject("noise")
                self.last_reason = "mismatched pair -> reset to hit #1"
        else:
            self.last_reason = f"{imp_kind} #1 ({conf*100:.0f}%)"
        return None

    def feed(self, mono_block: np.ndarray, now_ts: float | None = None) -> str | None:
        """Process one 512-sample float32 audio block. Returns 'double_clap' or 'double_chutki'."""
        if mono_block is None or len(mono_block) == 0:
            return None

        t0 = time.perf_counter()
        now = time.monotonic() if now_ts is None else float(now_ts)
        raw = np.asarray(mono_block, dtype=np.float32)
        if raw.size != BLOCK_SIZE:
            buf = np.zeros(BLOCK_SIZE, dtype=np.float32)
            n = min(BLOCK_SIZE, raw.size)
            buf[:n] = raw[:n]
            raw = buf

        x = self._rumble_filter(raw)
        self._ring[:BLOCK_SIZE] = self._ring[BLOCK_SIZE:]
        self._ring[BLOCK_SIZE:] = x

        peak = float(np.max(np.abs(x)))
        rms = float(np.sqrt(np.mean(x * x)) + 1e-7)
        self.last_peak = peak

        if self._ring_watch:
            fired = self._advance_ring_watch(rms)
            if fired is not None:
                self._record_perf(t0)
                return fired

        if self._deferred_hit is not None:
            def_ts, prev_peak_idx, def_rms = self._deferred_hit
            self._deferred_hit = None
            start = max(0, min(RING_SIZE - BLOCK_SIZE, prev_peak_idx - 96))
            res = self._analyze_centered(self._ring[start:start + BLOCK_SIZE], def_ts, def_rms)
            self._record_perf(t0)
            return res

        if len(self._hits) == 1 and (now - self._hits[0][0]) > self._max_gap_s:
            self._hits.clear()

        pre_rms = max(self._recent_rms) if self._recent_rms else self._floor_rms
        self._recent_rms.append(rms)

        min_pk = min(self.clap_peak, self.snap_peak)
        if peak < max(self._floor_rms * 2.2, min_pk * 0.65):
            alpha = 0.08 if rms < self._floor_rms else 0.03
            self._floor_rms = max(0.0015, min(0.050, (1.0 - alpha) * self._floor_rms + alpha * rms))
            self._record_perf(t0)
            return None

        if now < self._cooldown_until or (now - self._last_hit_ts) < self._min_gap_s:
            self._record_perf(t0)
            return None

        if peak < min_pk or peak < (self._floor_rms * self.ratio):
            self._record_perf(t0)
            return None

        if pre_rms > max(self._floor_rms * 3.0, peak * 0.34):
            self._record_perf(t0)
            return None

        p_idx = int(np.argmax(np.abs(x)))
        if p_idx > 260:
            self._deferred_hit = (now, p_idx, rms)
            self._record_perf(t0)
            return None

        start = max(0, min(RING_SIZE - BLOCK_SIZE, (BLOCK_SIZE + p_idx) - 96))
        res = self._analyze_centered(self._ring[start:start + BLOCK_SIZE], now, rms)
        self._record_perf(t0)
        return res

    def _record_perf(self, t0: float) -> None:
        ms = (time.perf_counter() - t0) * 1000.0
        self.ema_ms += (ms - self.ema_ms) * 0.05
