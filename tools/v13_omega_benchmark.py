"""18-Scenario Acoustic, Voice, Security & Latency Verification for v13 OMEGA PRO.

    python tools/v13_omega_benchmark.py
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.v13_omega_engine import (
    BLOCK_SIZE,
    RATE,
    OmegaV13Profile,
    SpeechBandVAD,
    SupremeV13ProEngine,
    match_wake_phrase,
)


def _synth_clap(rng: np.random.Generator, amp: float = 0.22) -> np.ndarray:
    t = np.arange(BLOCK_SIZE, dtype=np.float32) / RATE
    noise = rng.normal(0.0, 1.0, BLOCK_SIZE).astype(np.float32)
    spec = np.fft.rfft(noise)
    freqs = np.fft.rfftfreq(BLOCK_SIZE, 1.0 / RATE)
    gain = np.where((freqs >= 700) & (freqs <= 2700), 1.0, 0.18)
    shaped = np.fft.irfft(spec * gain, n=BLOCK_SIZE).astype(np.float32)
    sig = shaped * np.exp(-t * 210.0)
    sig /= (float(np.max(np.abs(sig))) + 1e-7)
    return (sig * amp).astype(np.float32)


def _synth_chutki(rng: np.random.Generator, amp: float = 0.034, freq: float = 2350.0) -> np.ndarray:
    t = np.arange(BLOCK_SIZE, dtype=np.float32) / RATE
    pop = np.sin(2.0 * np.pi * freq * t) + 0.35 * rng.normal(0.0, 1.0, BLOCK_SIZE)
    sig = pop * np.exp(-t * 380.0)
    sig /= (float(np.max(np.abs(sig))) + 1e-7)
    return (sig * amp).astype(np.float32)


def _synth_bartan() -> np.ndarray:
    t = np.arange(BLOCK_SIZE, dtype=np.float32) / RATE
    ring = (
        0.55 * np.sin(2.0 * np.pi * 2180.0 * t)
        + 0.35 * np.sin(2.0 * np.pi * 4390.0 * t)
        + 0.15 * np.sin(2.0 * np.pi * 6240.0 * t)
    )
    return (ring * np.exp(-t * 9.0) * 0.38).astype(np.float32)


def _synth_door_slam() -> np.ndarray:
    t = np.arange(BLOCK_SIZE, dtype=np.float32) / RATE
    thump = np.sin(2.0 * np.pi * 130.0 * t) + 0.6 * np.sin(2.0 * np.pi * 240.0 * t)
    return (thump * np.exp(-t * 85.0) * 0.42).astype(np.float32)


def main() -> int:
    rng = np.random.default_rng(2026)
    quiet = rng.normal(0.0, 0.0022, BLOCK_SIZE).astype(np.float32)
    t_now = 100.0

    def run_seq(eng: SupremeV13ProEngine, blocks: list[np.ndarray]) -> list[str]:
        nonlocal t_now
        out = []
        for b in blocks:
            t_now += 0.032
            res = eng.feed(b, now_ts=t_now)
            if res:
                out.append(res)
        return out

    def fresh(sens: str = "normal") -> SupremeV13ProEngine:
        e = SupremeV13ProEngine(sensitivity=sens)
        run_seq(e, [quiet] * 8)
        return e

    # 1. Normal 2x Hand Clap
    e1 = fresh()
    r1 = run_seq(e1, [_synth_clap(rng, 0.20)] + [quiet] * 8 + [_synth_clap(rng, 0.20)] + [quiet] * 6)
    assert r1 == ["double_clap"], f"Fail 1: {r1} ({e1.last_reason})"
    print(f"[PASS]  1. 2x Hand Clap (normal)           -> {r1[0]}")

    # 2. Soft Laptop-Mic 2x Chutki
    e2 = fresh()
    r2 = run_seq(e2, [_synth_chutki(rng, 0.032, 2300.0)] + [quiet] * 8 + [_synth_chutki(rng, 0.034, 2350.0)] + [quiet] * 10)
    assert r2 == ["double_chutki"], f"Fail 2: {r2} ({e2.last_reason})"
    print(f"[PASS]  2. Soft Laptop-Mic 2x Chutki       -> {r2[0]}")

    # 3. Crisp High-Freq 2x Chutki
    e3 = fresh()
    r3 = run_seq(e3, [_synth_chutki(rng, 0.095, 3600.0)] + [quiet] * 7 + [_synth_chutki(rng, 0.095, 3650.0)] + [quiet] * 6)
    assert r3 == ["double_chutki"], f"Fail 3: {r3} ({e3.last_reason})"
    print(f"[PASS]  3. Crisp High-Freq 2x Chutki       -> {r3[0]}")

    # 4. Right-Edge Block Split 2x Chutki
    e4 = fresh()
    ch = _synth_chutki(rng, 0.045, 2600.0)
    edge_a = np.concatenate([quiet[:440], ch[:72]])
    edge_b = np.concatenate([ch[72:], quiet[:72]])
    r4 = run_seq(e4, [edge_a, edge_b] + [quiet] * 8 + [edge_a, edge_b] + [quiet] * 10)
    assert r4 == ["double_chutki"], f"Fail 4: {r4} ({e4.last_reason})"
    print(f"[PASS]  4. Right-Edge Block 2x Chutki      -> {r4[0]}")

    # 5. Concrete Room Reverb 2x Clap
    e5 = fresh()
    c = _synth_clap(rng, 0.22)
    r5 = run_seq(e5, [c, c * 0.25] + [quiet] * 7 + [c, c * 0.25] + [quiet] * 6)
    assert r5 == ["double_clap"], f"Fail 5: {r5} ({e5.last_reason})"
    print(f"[PASS]  5. Concrete Room Reverb 2x Clap    -> {r5[0]}")

    # 6. Repeated 4x Chutki Snaps Wakes Up
    e6 = fresh()
    r6 = run_seq(
        e6,
        [_synth_chutki(rng, 0.055, 2500.0)] + [quiet] * 7
        + [_synth_chutki(rng, 0.055, 2500.0)] + [quiet] * 7
        + [_synth_chutki(rng, 0.055, 2500.0)] + [quiet] * 7
        + [_synth_chutki(rng, 0.055, 2500.0)] + [quiet] * 6,
    )
    assert "double_chutki" in r6, f"Fail 6: {r6} ({e6.last_reason})"
    print(f"[PASS]  6. Repeated 4x Chutki Wakes Up     -> {r6[0]}")

    # 7. Fan Rumble + 2x Clap (115 Hz HPF test)
    e7 = fresh()
    t_b = np.arange(BLOCK_SIZE, dtype=np.float32) / RATE
    fan = (0.04 * np.sin(2.0 * np.pi * 60.0 * t_b)).astype(np.float32)
    run_seq(e7, [fan] * 10)
    r7 = run_seq(e7, [_synth_clap(rng, 0.20) + fan] + [fan] * 8 + [_synth_clap(rng, 0.20) + fan] + [fan] * 6)
    assert r7 == ["double_clap"], f"Fail 7 (fan rumble): {r7} ({e7.last_reason})"
    print(f"[PASS]  7. Fan Rumble + 2x Clap            -> {r7[0]}")

    # 8-10. Voice Wake Phrase Matcher
    assert match_wake_phrase("Hey Jarvis") == "hey_jarvis"
    assert match_wake_phrase("wake up jarvis") == "wake_up_jarvis"
    assert match_wake_phrase("jarvis wake up") == "wake_up_jarvis"
    assert match_wake_phrase("lock screen volume up open whatsapp") is None
    print("[PASS]  8. 'Hey Jarvis' Matched            -> hey_jarvis")
    print("[PASS]  9. 'Wake up Jarvis' Matched        -> wake_up_jarvis")
    print("[PASS] 10. Non-Wake Phrases Ignored        -> None")

    # 11. SpeechBandVAD distinguishes speech vs quiet
    vad = SpeechBandVAD()
    for _ in range(5):
        assert vad.is_speech(quiet) is False
    voice_tone = (0.06 * np.sin(2.0 * np.pi * 900.0 * t_b)).astype(np.float32)
    assert vad.is_speech(voice_tone) is True
    print("[PASS] 11. Speech-Band VAD Gate            -> Speech=True, Quiet=False")

    # 12. Steel Bartan Drop Blocked
    e12 = fresh()
    b = _synth_bartan()
    r12 = run_seq(e12, [b, b * 0.85, b * 0.72, b * 0.60] + [quiet] * 6 + [b, b * 0.85, b * 0.72] + [quiet] * 6)
    assert r12 == [], f"Fail 12 (bartan): {r12}"
    print(f"[PASS] 12. Steel Bartan Drop Blocked       -> {e12.last_reason}")

    # 13. Soft Keyboard Typing Train Blocked (Pure Acoustic — Zero OS hooks!)
    e13 = fresh()
    soft_key = (rng.normal(0.0, 1.0, BLOCK_SIZE).astype(np.float32) * np.exp(-np.arange(BLOCK_SIZE) / 80.0))
    soft_key = (soft_key / (float(np.max(np.abs(soft_key))) + 1e-7) * 0.025).astype(np.float32)
    r13 = run_seq(e13, ([soft_key] + [quiet] * 5) * 6 + [quiet] * 12)
    assert r13 == [], f"Fail 13 (soft typing): {r13}"
    print(f"[PASS] 13. Soft Keyboard Typing Blocked    -> {e13.last_reason or 'filtered'}")

    # 14. Door Slam / Bass Thump Blocked
    e14 = fresh()
    slam = _synth_door_slam()
    r14 = run_seq(e14, [slam] + [quiet] * 8 + [slam] + [quiet] * 6)
    assert r14 == [], f"Fail 14 (door slam): {r14}"
    print(f"[PASS] 14. Door Slam / Bass Blocked        -> {e14.last_reason}")

    # 15. Sustained TV / Speech Blocked
    e15 = fresh()
    tv = rng.normal(0.0, 0.12, BLOCK_SIZE).astype(np.float32)
    r15 = run_seq(e15, [tv] * 10 + [quiet] * 6)
    assert r15 == [], f"Fail 15 (TV noise): {r15}"
    print(f"[PASS] 15. Sustained TV/Speech Blocked     -> {e15.last_reason}")

    # 16. Mismatched Random Noise Pair Blocked
    e16 = fresh()
    r16 = run_seq(e16, [_synth_clap(rng, 0.55)] + [quiet] * 8 + [_synth_chutki(rng, 0.028, 3800.0)] + [quiet] * 6)
    assert r16 == [], f"Fail 16 (mismatched): {r16}"
    print(f"[PASS] 16. Mismatched Noise Pair Blocked   -> {e16.last_reason}")

    # 17. Soft Far-Away 2x Clap
    e17 = fresh()
    r17 = run_seq(e17, [_synth_clap(rng, 0.056)] + [quiet] * 8 + [_synth_clap(rng, 0.052)] + [quiet] * 6)
    assert r17 == ["double_clap"], f"Fail 17: {r17} ({e17.last_reason})"
    print(f"[PASS] 17. Soft Far-Away 2x Clap           -> {r17[0]}")

    # 18. Zero-Bloat & Clipboard-Safety Static Audit
    assert OmegaV13Profile.DEFAULTS["standby_preload"] is False
    for rel in ("clap_launcher.pyw", "core/v13_omega_engine.py"):
        src = (ROOT / rel).read_text(encoding="utf-8")
        for forbidden in (
            "GetAsyncKeyState", "SetWindowsHookEx", "OpenClipboard",
            "QApplication.clipboard", "mouse_event", "LockWorkStation",
            "keybd_event", "pynput", "take_quick_screenshot",
            "ProactiveSystemGuardian", "FocusPomodoroEngine", "quad_stealth",
        ):
            assert forbidden not in src, f"Forbidden API/bloat '{forbidden}' found in {rel}!"
    print("[PASS] 18. Clipboard-Safe Zero-Bloat Audit -> 100% CLEAN")

    # Latency benchmark
    eb = fresh()
    t0 = time.perf_counter()
    for _ in range(1000):
        eb.feed(quiet, now_ts=t_now)
        t_now += 0.032
    tot_ms = (time.perf_counter() - t0) * 1000.0
    print(f"\n[PERF] 1000 blocks processed in {tot_ms:.1f} ms ({tot_ms/1000:.3f} ms/frame — budget 32.0 ms)")
    print("ALL 18 JARVIS v13 OMEGA PRO TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
