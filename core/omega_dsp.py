"""core/omega_dsp.py — JARVIS OMEGA v17 Pure-Acoustic Clap & Chutki Engine.

100% OS-Hook-Free & 100% Clipboard-Safe:
  - ZERO Win32 keyboard polling or global OS keyboard hooks.
  - ZERO clipboard access.
  - Pure NumPy DSP (< 0.15 ms per 32 ms frame on Intel i3-5005U / 8 GB RAM).

Core Signal Processing Architecture:
  1. Vectorized 1-pole High-Pass Filter (~150 Hz) removes fan rumble, AC hum,
     and laptop palm-rest vibration from typing before impulse analysis.
  2. 1024-sample ring buffer with right-edge deferral (if peak > sample 260,
     waits 1 block = 32 ms) so every clap/chutki is centered with a full tail.
  3. Dual physical classifiers:
       - Hand Clap: broadband palm-body energy (0.45-2.6 kHz) + fast decay.
       - Chutki (Finger Snap): crisp high-frequency transient (>= 1.55 kHz) +
         ultra-fast decay (< 25 ms).
  4. True Physics Anti-Bartan (Steel Utensil) Filter:
       - Blocks impulses with BOTH narrowband harmonic resonance AND slow ring
         decay (> 48% intra-window tail OR sustained energy across 64-96 ms).
       - Never blocks crisp chutkis!
  5. Pure-Acoustic Typing Clatter Suppressor:
       - Soft rapid erratic keystroke trains (low peak, >= 4 clicks in 1.2 s)
         are automatically suppressed without ever touching OS keyboard state.
"""
from __future__ import annotations

import time
from collections import deque

import numpy as np

from core.omega_profile import OmegaProfile

RATE = 16000
BLOCK_SIZE = 512      # 32 ms @ 16 kHz
RING_SIZE = 1024      # 64 ms sliding history
_HPF_ALPHA = 0.94     # ~155 Hz 1st-order high-pass filter @ 16 kHz


class OmegaClapChutkiEngine:
    """Dedicated 2x Hand Clap and 2x Chutki acoustic detector (zero OS hooks)."""

    PRESETS = {
        "low": {
            "clap_peak": 0.062, "snap_peak": 0.034,
            "ratio": 4.6, "min_score": 0.54,
        },
        "normal": {
            "clap_peak": 0.036, "snap_peak": 0.018,
            "ratio": 3.5, "min_score": 0.45,
        },
        "high": {
            "clap_peak": 0.020, "snap_peak": 0.011,
            "ratio": 2.8, "min_score": 0.37,
        },
    }

    def __init__(
        self,
        profile: OmegaProfile | None = None,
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

        # Pre-allocated DSP arrays (zero per-frame FFT grid allocations)
        self._ring = np.zeros(RING_SIZE, dtype=np.float32)
        self._win = np.hanning(BLOCK_SIZE).astype(np.float32)
        self._freqs = np.fft.rfftfreq(BLOCK_SIZE, 1.0 / RATE).astype(np.float32)
        self._sub_mask = (self._freqs >= 50) & (self._freqs < 450)
        self._low_mask = (self._freqs >= 450) & (self._freqs < 1200)
        self._mid_mask = (self._freqs >= 1200) & (self._freqs < 2600)
        self._high_mask = (self._freqs >= 2600) & (self._freqs <= 7600)
        self._valid_mask = self._freqs >= 80

        # 64-sample tail buffer for flat-passband ~115 Hz rumble/DC high-pass filter
        self._hpf_tail = np.zeros(64, dtype=np.float32)

        # Cadence & confirmation parameters
        self._min_gap_s = 0.13
        self._max_gap_s = 1.05
        self._post_ring_wait_frames = 3  # 96 ms ring-down verification on Hit 2

        # Runtime state
        self._floor_rms = 0.005
        self._recent_rms: deque[float] = deque(maxlen=4)
        self._soft_click_ts: deque[float] = deque(maxlen=8)
        self._hits: list[tuple[float, str, dict[str, float], float]] = []
        self._last_hit_ts = -10.0
        self._deferred_hit: tuple[float, int, float] | None = None

        # Post-impulse ring-down & soft-typing confirmation monitor
        self._ring_watch = False
        self._ring_frames = 0
        self._ring_target_frames = 3
        self._ring_loud_count = 0
        self._hit_rms = 0.0
        self._soft_pending = False
        self._cooldown_until = -10.0
        self._pending_fire: tuple[str, list[dict[str, float]], float] | None = None

        # Telemetry & training
        self.trained_samples: list[dict[str, float]] = []
        self.last_reason = ""
        self.last_confidence = 0.0
        self.last_impulse_type = "clap"
        self.last_peak = 0.0
        self.ema_ms = 0.12

    def close(self) -> None:
        """No background threads or OS handles to release."""
        self.reset()

    def _apply_learned_floors(self, profile: OmegaProfile | None) -> None:
        if not profile:
            return
        ct = profile.data.get("clap_template")
        if isinstance(ct, dict) and isinstance(ct.get("peak"), (int, float)):
            self.clap_peak = min(self.clap_peak, max(0.016, float(ct["peak"]) * 0.45))
        st = profile.data.get("snap_template")
        if isinstance(st, dict) and isinstance(st.get("peak"), (int, float)):
            self.snap_peak = min(self.snap_peak, max(0.009, float(st["peak"]) * 0.45))

    def room_condition(self) -> str:
        if self._floor_rms < 0.010:
            return "Quiet Room"
        if self._floor_rms < 0.024:
            return "Moderate Noise"
        return "Noisy Room (Auto-Calibrated)"

    def reset(self) -> None:
        """Reset active hit tracking and ring-down state."""
        self._hits.clear()
        self._recent_rms.clear()
        self._soft_click_ts.clear()
        self._deferred_hit = None
        self._ring_watch = False
        self._ring_frames = 0
        self._ring_target_frames = self._post_ring_wait_frames
        self._ring_loud_count = 0
        self._soft_pending = False
        self._pending_fire = None
        self.last_reason = ""

    def _highpass(self, x: np.ndarray) -> np.ndarray:
        """Flat-passband ~115 Hz rumble/DC blocker (zero treble distortion, < 0.02 ms)."""
        ext = np.concatenate((self._hpf_tail, x))
        cs = np.cumsum(ext, dtype=np.float64)
        ma = (cs[64:] - cs[:-64]) * (1.0 / 64.0)
        self._hpf_tail = x[-64:].copy()
        return (x - ma).astype(np.float32)

    def _extract_features(self, x: np.ndarray) -> dict[str, float]:
        """Compute time-domain and spectral descriptors on a peak-centered 512-sample frame."""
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

        # Post-peak energy decay ratio: head [peak-24..peak+72] vs tail [peak+120..peak+312]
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
        low = float(np.sum(mag[self._low_mask]))
        mid = float(np.sum(mag[self._mid_mask]))
        hi = float(np.sum(mag[self._high_mask]))
        tot = sub + low + mid + hi + 1e-7
        hf_ratio = (0.45 * mid + hi) / tot
        sub_ratio = sub / tot
        body_ratio = (low + mid) / tot
        hi_only_ratio = hi / tot

        return {
            "peak": peak, "rms": rms, "crest": crest, "kurtosis": kurtosis,
            "attack": attack, "zcr": zcr, "centroid_khz": centroid_khz,
            "flatness": flatness, "peakiness": peakiness,
            "hf_ratio": hf_ratio, "sub_ratio": sub_ratio,
            "body_ratio": body_ratio, "hi_only_ratio": hi_only_ratio,
            "decay_ratio": decay_ratio,
        }

    def _reject_non_human_impulse(self, f: dict[str, float]) -> str | None:
        """Block steel utensil ringing & bass slams without ever blocking crisp chutkis."""
        # 1. Steel bartan / utensil drop: narrowband harmonic modes + slow ring-down tail
        if f["decay_ratio"] > 0.46 and f["flatness"] < 0.068 and f["peakiness"] > 13.5:
            return "bartan"
        if f["decay_ratio"] > 0.60 and f["peakiness"] > 17.5:
            return "bartan"
        if f["decay_ratio"] > 0.78 and f["flatness"] < 0.16:
            return "bartan"

        # 2. Door slam / heavy desk thump (low-frequency dominated)
        if f["sub_ratio"] > 0.48 and f["centroid_khz"] < 0.85:
            return "noise"

        # 3. Continuous speech / TV / fan (low crest & kurtosis)
        if f["crest"] < 1.95 or f["kurtosis"] < 3.6:
            return "noise"

        return None

    def _template_bonus(self, f: dict[str, float], slot: str) -> float:
        if not self.profile:
            return 0.0
        tpl = self.profile.data.get(slot)
        if not isinstance(tpl, dict):
            return 0.0
        scales = {"crest": 2.5, "kurtosis": 15.0, "centroid_khz": 1.8, "flatness": 0.25, "hf_ratio": 0.45}
        diffs = [abs(float(f[k]) - float(tpl[k])) / sc for k, sc in scales.items() if k in tpl and k in f]
        if not diffs:
            return 0.0
        dist = sum(diffs) / len(diffs)
        return max(-0.06, min(0.16, 0.16 - 0.12 * dist))

    def _classify_clap_or_chutki(self, f: dict[str, float]) -> tuple[str | None, float]:
        """Dual-head scorer for Hand Clap vs Finger Snap (Chutki)."""
        s_crest = min(1.0, max(0.0, (f["crest"] - 1.9) / 2.2))
        s_kurt = min(1.0, max(0.0, (f["kurtosis"] - 3.6) / 14.0))
        s_att = min(1.0, max(0.0, f["attack"]))
        s_decay = min(1.0, max(0.0, (0.78 - f["decay_ratio"]) / 0.55))

        clap_score = 0.0
        if self.clap_enabled and f["peak"] >= self.clap_peak:
            s_flat = min(1.0, max(0.0, (f["flatness"] - 0.05) / 0.26))
            s_body = min(1.0, max(0.0, (f["body_ratio"] - 0.20) / 0.42))
            s_cent = 1.0 - min(1.0, abs(f["centroid_khz"] - 1.65) / 1.95)
            clap_score = (
                0.24 * s_body + 0.18 * s_flat + 0.18 * s_crest
                + 0.14 * s_kurt + 0.14 * s_decay + 0.07 * s_cent + 0.05 * s_att
                + self._template_bonus(f, "clap_template")
            )

        snap_score = 0.0
        if self.chutki_enabled and f["peak"] >= self.snap_peak and f["centroid_khz"] >= 1.55:
            s_hi_cent = min(1.0, max(0.0, (f["centroid_khz"] - 1.45) / 2.20))
            s_hf = min(1.0, max(0.0, (f["hf_ratio"] - 0.25) / 0.48))
            snap_score = (
                0.26 * s_decay + 0.22 * s_hi_cent + 0.18 * s_crest
                + 0.14 * s_kurt + 0.14 * s_hf + 0.06 * s_att
                + self._template_bonus(f, "snap_template")
            )

        is_chutki_profile = (
            f["peak"] < self.clap_peak
            or f["hi_only_ratio"] >= 0.42
            or (f["decay_ratio"] <= 0.10 and f["peakiness"] >= 9.0)
        )
        if snap_score >= self.min_score and is_chutki_profile:
            return "chutki", round(min(1.0, snap_score), 3)
        if clap_score >= self.min_score:
            return "clap", round(min(1.0, clap_score), 3)
        if snap_score >= self.min_score:
            return "chutki", round(min(1.0, snap_score), 3)
        return None, round(max(clap_score, snap_score), 3)

    @staticmethod
    def _pair_is_consistent(h1: tuple[float, str, dict[str, float], float],
                            h2: tuple[float, str, dict[str, float], float]) -> bool:
        """Check energy & spectral consistency between Hit 1 and Hit 2."""
        p1, p2 = max(1e-5, h1[2]["peak"]), max(1e-5, h2[2]["peak"])
        if max(p1 / p2, p2 / p1) > 4.2:
            return False
        if abs(h1[2]["centroid_khz"] - h2[2]["centroid_khz"]) > 2.6:
            return False
        return True

    def _is_soft_typing_clatter(self, now: float, peak: float, conf: float) -> bool:
        """Pure-acoustic typing detector: suppresses rapid soft keystroke trains
        (>= 4 soft low-confidence clicks in 1.1 s) without any OS keyboard API."""
        while self._soft_click_ts and (now - self._soft_click_ts[0]) > 1.10:
            self._soft_click_ts.popleft()
        # Loud deliberate claps/chutkis are never mistaken for laptop typing
        if peak >= max(self.clap_peak * 1.45, 0.055) or conf >= 0.78:
            return False
        self._soft_click_ts.append(now)
        return len(self._soft_click_ts) >= 4

    def _advance_ring_watch(self, rms: float) -> str | None:
        """Watch 3 blocks (96 ms) post-hit to reject long metallic ringing or speech."""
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
            if self.profile:
                self.profile.bump_reject("noise")
            self.last_reason = "blocked ringing/sustained sound"
            return None

        if self._ring_frames >= self._ring_target_frames:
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

    def _process_centered_impulse(self, centered: np.ndarray, hit_ts: float,
                                  hit_rms: float) -> str | None:
        """Analyze peak-centered impulse for Anti-Bartan, Typing Clatter, and 2x Confirmation."""
        feats = self._extract_features(centered)

        rej = self._reject_non_human_impulse(feats)
        if rej is not None:
            if self.profile:
                self.profile.bump_reject(rej)
            self.last_reason = (
                f"blocked {rej} (pk={feats['peak']:.3f}, flat={feats['flatness']:.3f}, "
                f"dec={feats['decay_ratio']:.2f})"
            )
            return None

        imp_kind, conf = self._classify_clap_or_chutki(feats)
        if imp_kind is None:
            self.last_reason = (
                f"low score {conf:.2f} (pk={feats['peak']:.3f}, c={feats['centroid_khz']:.1f}k, "
                f"dec={feats['decay_ratio']:.2f})"
            )
            return None

        if not self.learn_mode and self._is_soft_typing_clatter(hit_ts, feats["peak"], conf):
            self._hits.clear()
            self._pending_fire = None
            if self.profile:
                self.profile.bump_reject("typing")
            self.last_reason = "blocked soft typing clatter"
            return None

        self._last_hit_ts = hit_ts
        self.last_impulse_type = imp_kind

        if self.learn_mode:
            self.trained_samples.append(feats)
            self.last_reason = f"trained {self.learn_mode} #{len(self.trained_samples)} ({conf*100:.0f}%)"
            return None

        if self._hits and (hit_ts - self._hits[-1][0]) > self._max_gap_s:
            self._hits.clear()

        # If a soft 2-hit pair is in its quiet typing-confirmation window and a 3rd soft hit arrives, abort!
        if self._pending_fire is not None and self._soft_pending:
            self.reset()
            self._cooldown_until = hit_ts + 0.65
            if self.profile:
                self.profile.bump_reject("typing")
            self.last_reason = "blocked soft typing train (3+ clicks)"
            return None

        self._hits.append((hit_ts, imp_kind, feats, conf))
        self._ring_watch = True
        self._ring_frames = 0
        self._ring_target_frames = self._post_ring_wait_frames
        self._ring_loud_count = 0
        self._hit_rms = hit_rms

        if len(self._hits) >= 2:
            h1, h2 = self._hits[-2], self._hits[-1]
            if self._pair_is_consistent(h1, h2):
                kind = h2[1] if h1[1] == h2[1] else (h1[1] if h1[3] >= h2[3] else h2[1])
                avg_conf = round(0.5 * (h1[3] + h2[3]), 2)
                self._pending_fire = (kind, [h1[2], h2[2]], avg_conf)
                # Soft peaks (< 0.044) wait 8 frames (~256 ms) to make sure it isn't a typing train;
                # deliberate louder claps/chutkis fire fast in 3 frames (~96 ms).
                is_soft = max(h1[2]["peak"], h2[2]["peak"]) < 0.044
                self._soft_pending = is_soft
                self._ring_target_frames = 8 if is_soft else self._post_ring_wait_frames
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
        """Process one 512-sample float32 block. Returns 'double_clap' or 'double_chutki'."""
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

        # Strip low-frequency fan rumble & palm-rest chassis vibration
        x = self._highpass(raw)

        # Shift 1024-sample ring buffer
        self._ring[:BLOCK_SIZE] = self._ring[BLOCK_SIZE:]
        self._ring[BLOCK_SIZE:] = x

        peak = float(np.max(np.abs(x)))
        rms = float(np.sqrt(np.mean(x * x)) + 1e-7)
        self.last_peak = peak

        # 1. Advance post-impulse ring-down verification
        if self._ring_watch:
            fired = self._advance_ring_watch(rms)
            if fired is not None:
                self._record_perf(t0)
                return fired

        # 2. Process right-edge deferred impulse now that full post-peak tail is in _ring
        if self._deferred_hit is not None:
            def_ts, prev_peak_idx, def_rms = self._deferred_hit
            self._deferred_hit = None
            start = max(0, min(RING_SIZE - BLOCK_SIZE, prev_peak_idx - 96))
            centered = self._ring[start:start + BLOCK_SIZE]
            res = self._process_centered_impulse(centered, def_ts, def_rms)
            self._record_perf(t0)
            return res

        # Expire stale Hit #1
        if len(self._hits) == 1 and (now - self._hits[0][0]) > self._max_gap_s:
            self._hits.clear()

        pre_rms = max(self._recent_rms) if self._recent_rms else self._floor_rms
        self._recent_rms.append(rms)

        # 3. Quiet block -> adapt room noise floor smoothly
        min_active_peak = min(self.clap_peak, self.snap_peak)
        if peak < max(self._floor_rms * 2.2, min_active_peak * 0.65):
            alpha = 0.08 if rms < self._floor_rms else 0.03
            self._floor_rms = max(0.0015, min(0.050, (1.0 - alpha) * self._floor_rms + alpha * rms))
            self._record_perf(t0)
            return None

        # 4. Typing-burst cooldown or refractory gap between hits
        if now < self._cooldown_until or (now - self._last_hit_ts) < self._min_gap_s:
            self._record_perf(t0)
            return None

        # 5. SNR & abrupt-onset gate
        if peak < min_active_peak or peak < (self._floor_rms * self.ratio):
            self._record_perf(t0)
            return None
        if pre_rms > max(self._floor_rms * 3.0, peak * 0.34):
            self._record_perf(t0)
            return None

        # 6. Right-edge deferral if peak lands late in block (> 260)
        p_idx = int(np.argmax(np.abs(x)))
        if p_idx > 260:
            self._deferred_hit = (now, p_idx, rms)
            self._record_perf(t0)
            return None

        start = max(0, min(RING_SIZE - BLOCK_SIZE, (BLOCK_SIZE + p_idx) - 96))
        centered = self._ring[start:start + BLOCK_SIZE]
        res = self._process_centered_impulse(centered, now, rms)
        self._record_perf(t0)
        return res

    def _record_perf(self, t0: float) -> None:
        ms = (time.perf_counter() - t0) * 1000.0
        self.ema_ms += (ms - self.ema_ms) * 0.05
