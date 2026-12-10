"""Advance lightweight Adaptive VAD (RMS + ZCR + EMA noise floor + Pre-roll) for 48 kHz PCM."""
from __future__ import annotations

import math
import struct
from collections import deque
from dataclasses import dataclass, field


def pcm_rms(pcm_bytes: bytes) -> float:
    """16-bit signed PCM ka RMS energy nikalta hai."""
    count = len(pcm_bytes) // 2
    if count <= 0:
        return 0.0
    samples = struct.unpack(f"<{count}h", pcm_bytes[: count * 2])
    return math.sqrt(sum(s * s for s in samples) / count)


def pcm_zcr(pcm_bytes: bytes) -> float:
    """Zero-Crossing Rate (0.0 - 1.0): human speech vs constant low fan hum pehchanne ke liye."""
    count = len(pcm_bytes) // 2
    if count <= 1:
        return 0.0
    samples = struct.unpack(f"<{count}h", pcm_bytes[: count * 2])
    crossings = 0
    prev = samples[0]
    for s in samples[1:]:
        if (prev >= 0 > s) or (prev < 0 <= s):
            crossings += 1
        prev = s
    return crossings / (count - 1)


@dataclass
class AdaptiveVoiceTurnBuffer:
    sample_rate: int = 48000
    channels: int = 2
    preroll_seconds: float = 0.20
    short_silence_seconds: float = 0.36   # Chhote replies ("haan", "ok") jaldi end hon
    long_silence_seconds: float = 0.48    # Lambe sentences mein saans lene par cut na ho
    short_speech_cutoff_ms: float = 1200.0
    min_speech_seconds: float = 0.28
    max_speech_seconds: float = 9.0
    calibration_chunks: int = 12
    min_threshold: float = 135.0
    threshold_multiplier: float = 2.5
    noise_ema_alpha: float = 0.08
    _preroll: deque[bytes] = field(default_factory=deque, init=False)
    _noise_samples: list[float] = field(default_factory=list, init=False)
    _buf: bytearray = field(default_factory=bytearray, init=False)
    speaking: bool = field(default=False, init=False)
    noise_floor: float = field(default=55.0, init=False)
    speech_ms: float = field(default=0.0, init=False)
    silence_ms: float = field(default=0.0, init=False)

    def reset_turn(self) -> None:
        """Sirf current speech turn reset karo, calibrated noise floor safe rakho."""
        self._buf.clear()
        self.speaking = False
        self.speech_ms = 0.0
        self.silence_ms = 0.0

    def reset_all(self) -> None:
        """Nayi call start hone par sab reset karo."""
        self.reset_turn()
        self._preroll.clear()
        self._noise_samples.clear()
        self.noise_floor = 55.0

    def current_threshold(self) -> float:
        return max(self.min_threshold, self.noise_floor * self.threshold_multiplier)

    def _chunk_duration_ms(self, pcm_bytes: bytes) -> float:
        bytes_per_frame = 2 * max(1, self.channels)
        frames = len(pcm_bytes) // bytes_per_frame
        return (frames / max(1, self.sample_rate)) * 1000.0

    def _is_voice_chunk(self, rms: float, zcr: float, thresh: float) -> bool:
        if rms < thresh:
            return False
        # Pure high-frequency static hiss (zcr > 0.65) aur pure DC hum (zcr < 0.002) ignore karo
        if zcr > 0.65 and rms < thresh * 1.6:
            return False
        return True

    def _target_silence_ms(self) -> float:
        if self.speech_ms <= self.short_speech_cutoff_ms:
            return self.short_silence_seconds * 1000.0
        return self.long_silence_seconds * 1000.0

    def feed(self, pcm: bytes) -> tuple[bytes | None, dict[str, float | bool | str]]:
        if not pcm:
            return None, {
                "rms": 0.0,
                "zcr": 0.0,
                "noise_floor": self.noise_floor,
                "threshold": self.current_threshold(),
                "level_pct": 0.0,
                "speaking": self.speaking,
            }

        rms = pcm_rms(pcm)
        zcr = pcm_zcr(pcm)
        dur_ms = self._chunk_duration_ms(pcm)
        max_preroll = max(1, int((self.preroll_seconds * 1000.0) / max(10.0, dur_ms)))
        level_pct = min(100.0, round((rms / 3000.0) * 100.0, 1))

        if not self.speaking:
            self._preroll.append(pcm)
            while len(self._preroll) > max_preroll:
                self._preroll.popleft()

            thresh = self.current_threshold()
            if self._is_voice_chunk(rms, zcr, thresh):
                self.speaking = True
                self.speech_ms = dur_ms
                self.silence_ms = 0.0
                self._buf.clear()
                for pre in self._preroll:
                    self._buf.extend(pre)
                return None, {
                    "rms": rms,
                    "zcr": zcr,
                    "noise_floor": self.noise_floor,
                    "threshold": thresh,
                    "level_pct": level_pct,
                    "speaking": True,
                }

            # Silence ke dauran noise floor calibrate aur dheere-dheere adapt karo
            if rms < max(self.min_threshold * 1.3, 240.0):
                if len(self._noise_samples) < self.calibration_chunks:
                    self._noise_samples.append(rms)
                    s_noise = sorted(self._noise_samples)
                    self.noise_floor = s_noise[len(s_noise) // 2]
                else:
                    self.noise_floor = (1.0 - self.noise_ema_alpha) * self.noise_floor + self.noise_ema_alpha * rms

            return None, {
                "rms": rms,
                "zcr": zcr,
                "noise_floor": self.noise_floor,
                "threshold": self.current_threshold(),
                "level_pct": level_pct,
                "speaking": False,
            }

        # Speaking state mein audio jama karo
        self._buf.extend(pcm)
        self.speech_ms += dur_ms
        thresh = self.current_threshold()

        # Speaking chalte waqt thoda soft hysteresis (0.85x) taaki word endings na katein
        if self._is_voice_chunk(rms, zcr, thresh * 0.85):
            self.silence_ms = 0.0
        else:
            self.silence_ms += dur_ms

        if self.speech_ms >= self.max_speech_seconds * 1000.0:
            out = bytes(self._buf)
            self.reset_turn()
            return out, {
                "rms": rms,
                "zcr": zcr,
                "noise_floor": self.noise_floor,
                "threshold": thresh,
                "level_pct": level_pct,
                "speaking": False,
                "reason": "max_len",
            }

        if self.silence_ms >= self._target_silence_ms():
            out = bytes(self._buf) if self.speech_ms >= self.min_speech_seconds * 1000.0 else None
            self.reset_turn()
            return out, {
                "rms": rms,
                "zcr": zcr,
                "noise_floor": self.noise_floor,
                "threshold": thresh,
                "level_pct": level_pct,
                "speaking": False,
                "reason": "silence",
            }

        return None, {
            "rms": rms,
            "zcr": zcr,
            "noise_floor": self.noise_floor,
            "threshold": thresh,
            "level_pct": level_pct,
            "speaking": True,