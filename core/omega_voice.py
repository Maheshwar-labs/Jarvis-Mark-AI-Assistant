"""core/omega_voice.py — Hybrid Voice Wake Engine for JARVIS OMEGA v17.

Strictly handles ONLY TWO voice triggers to launch JARVIS:
  1. "Hey Jarvis"
  2. "Wake up Jarvis"

Zero unwanted micro-commands (no lock screen, no volume, no mute, no media).
Uses two complementary paths for maximum reliability on Intel i3 / 8 GB:
  - Fast Offline Path: `openwakeword` (detects "Hey Jarvis" 100% offline with
    soft-clipping Automatic Gain Control so quiet/loud voices both work).
  - Speech-Gated Phrase Path: Pure-NumPy speech-band VAD (300-3400 Hz) triggers
    background verification ONLY after a short spoken phrase ends, catching
    both "Wake up Jarvis" and "Hey Jarvis" (including Indian-English phonetics).
"""
from __future__ import annotations

import threading
import time
from collections import deque

import numpy as np

RATE = 16000
BLOCK_SIZE = 512

# Strict wake phrase matching — ONLY "Hey Jarvis" and "Wake up Jarvis"
_WAKE_UP_VARIANTS = (
    "wake up jarvis", "wakeup jarvis", "wake up jarwis", "wake up javis",
    "jarvis wake up", "jarwis wake up", "wake up service", "woke up jarvis",
)
_HEY_JARVIS_VARIANTS = (
    "hey jarvis", "he jarvis", "hey jarwis", "hey javis", "hay jarvis",
    "a jarvis", "hey service", "hi jarvis", "ok jarvis", "hello jarvis",
)


def match_wake_phrase(text: str) -> str | None:
    """Return 'wake_up_jarvis', 'hey_jarvis', or None. Strictly ignores everything else."""
    t = " ".join((text or "").lower().strip().split())
    if not t:
        return None
    for phrase in _WAKE_UP_VARIANTS:
        if phrase in t:
            return "wake_up_jarvis"
    for phrase in _HEY_JARVIS_VARIANTS:
        if phrase in t:
            return "hey_jarvis"
    return None


class SpeechBandVAD:
    """Ultra-lightweight NumPy voice activity detector (300-3400 Hz band)."""

    def __init__(self) -> None:
        self._freqs = np.fft.rfftfreq(BLOCK_SIZE, 1.0 / RATE).astype(np.float32)
        self._speech_mask = (self._freqs >= 300.0) & (self._freqs <= 3400.0)
        self._win = np.hanning(BLOCK_SIZE).astype(np.float32)
        self._floor = 0.005

    def is_speech(self, block: np.ndarray) -> bool:
        """Return True if the 32 ms block contains voice-band energy above room floor."""
        if block.size != BLOCK_SIZE:
            return False
        rms = float(np.sqrt(np.mean(block * block)) + 1e-7)
        if rms < max(0.004, self._floor * 1.9):
            self._floor = max(0.002, min(0.04, 0.96 * self._floor + 0.04 * rms))
            return False
        mag = np.abs(np.fft.rfft((block - float(np.mean(block))) * self._win)) + 1e-8
        speech_ratio = float(np.sum(mag[self._speech_mask]) / (np.sum(mag) + 1e-8))
        return speech_ratio >= 0.42


class OmegaVoiceWake:
    """Hybrid offline + speech-gated wake detector for 'Hey Jarvis' & 'Wake up Jarvis'."""

    def __init__(self, on_wake, threshold: float = 0.34, gain: float = 2.2, logger=print) -> None:
        self.on_wake = on_wake
        self.threshold = float(threshold)
        self.gain = float(gain)
        self.logger = logger

        self.mode = "off"
        self._oww_det = None
        self._sr_available = False
        self._vad = SpeechBandVAD()

        # Rolling speech buffer (up to ~2.4 s = 75 blocks)
        self._pre_buf: deque[np.ndarray] = deque(maxlen=10)
        self._utt_blocks: list[np.ndarray] = []
        self._in_speech = False
        self._silence_count = 0
        self._sr_busy = False
        self._last_sr_ts = 0.0
        self._last_wake_ts = 0.0

    def start(self) -> str:
        """Start offline openwakeword and check SpeechRecognition availability."""
        oww_ok = False
        try:
            from core.wake_word import WakeWordDetector, is_ready
            if is_ready():
                det = WakeWordDetector(
                    on_detect=lambda: self._fire("hey_jarvis"),
                    threshold=self.threshold,
                    logger=lambda m: self.logger(f"[Voice-OWW] {m}"),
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

        self.logger(f"OmegaVoiceWake active (mode={self.mode}, thr={self.threshold:.2f}, gain={self.gain:.1f}x)")
        return self.mode

    def stop(self) -> None:
        """Stop detectors and release buffers."""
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

    def _fire(self, trigger_kind: str) -> None:
        now = time.monotonic()
        if (now - self._last_wake_ts) < 3.5:
            return
        self._last_wake_ts = now
        try:
            self.on_wake(trigger_kind)
        except Exception as e:
            self.logger(f"voice wake callback error: {e!r}")

    def _soft_agc_int16(self, block: np.ndarray) -> np.ndarray:
        """Apply soft-limited gain so whisper and loud voice both stay clean for ASR/OWW."""
        boosted = np.tanh(block * self.gain * 0.85) * 0.96
        return (np.clip(boosted, -1.0, 1.0) * 32767.0).astype(np.int16)

    def feed(self, mono_block: np.ndarray) -> None:
        """Feed one 512-sample float32 block into the active wake detectors."""
        if self.mode == "off" or mono_block is None or len(mono_block) == 0:
            return

        blk = np.asarray(mono_block, dtype=np.float32)

        # Path 1: Always-on zero-latency offline openwakeword ("Hey Jarvis")
        if self._oww_det is not None:
            try:
                self._oww_det.feed(self._soft_agc_int16(blk))
            except Exception:
                pass

        # Path 2: Speech-gated VAD phrase catcher ("Wake up Jarvis" & "Hey Jarvis")
        if not self._sr_available:
            return

        speaking = self._vad.is_speech(blk)
        if speaking:
            if not self._in_speech:
                self._in_speech = True
                self._utt_blocks = list(self._pre_buf)
            self._utt_blocks.append(blk.copy())
            self._silence_count = 0
            # Cap max utterance length to ~2.4s (75 blocks)
            if len(self._utt_blocks) >= 75:
                self._dispatch_utterance()
        else:
            self._pre_buf.append(blk.copy())
            if self._in_speech:
                self._utt_blocks.append(blk.copy())
                self._silence_count += 1
                # ~256 ms of trailing silence ends the spoken phrase
                if self._silence_count >= 8:
                    self._dispatch_utterance()

    def _dispatch_utterance(self) -> None:
        blocks = self._utt_blocks
        self._utt_blocks = []
        self._in_speech = False
        self._silence_count = 0

        now = time.monotonic()
        # Require at least ~0.48 s of speech and avoid overlapping STT requests
        if len(blocks) < 15 or self._sr_busy or (now - self._last_sr_ts) < 0.8:
            return

        self._sr_busy = True
        self._last_sr_ts = now
        audio_f32 = np.concatenate(blocks)
        threading.Thread(target=self._recognize_phrase, args=(audio_f32,), daemon=True).start()

    def _recognize_phrase(self, audio_f32: np.ndarray) -> None:
        try:
            import speech_recognition as sr
            pcm16 = self._soft_agc_int16(audio_f32).tobytes()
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
