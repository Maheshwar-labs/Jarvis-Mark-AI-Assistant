"""16-scenario verification + clipboard-safety audit for JARVIS OMEGA v17.

    python tools/omega_test_suite.py
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.omega_dsp import BLOCK_SIZE, RATE, OmegaClapChutkiEngine
from core.omega_profile import OmegaProfile
from core.omega_voice import match_wake_phrase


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


def _synth_chutki(rng: np.random.Generator, amp: float = 0.032, freq: float = 2250.0) -> np.ndarray:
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
    return (ring * np.exp(-t * 9.0) * 0.36).astype(np.float32)


def _synth_door_slam() -> np.ndarray:
    t = np.arange(BLOCK_SIZE, dtype=np.float32) / RATE
    thump = np.sin(2.0 * np.pi * 130.0 * t) + 0.6 * np.sin(2.0 * np.pi * 240.0 * t)
    return (thump * np.exp(-t * 85.0) * 0.40).astype(np.float32)


def main() -> int:
    rng = np.random.default_rng(2026)
    quiet = rng.normal(0.0, 0.0022, BLOCK_SIZE).astype(np.float32)
    t_now = 100.0

    def run_seq(eng: OmegaClapChutkiEngine, blocks: list[np.ndarray]) -> list[str]:
        nonlocal t_now
        out = []
        for b in blocks:
            t_now += 0.032
            res = eng.feed(b, now_ts=t_now)
            if res:
                out.append(res)
        return out

    def fresh() -> OmegaClapChutkiEngine:
        e = OmegaClapChutkiEngine(sensitivity="normal")
        run_seq(e, [quiet] * 8)
        return e

    # 1. Normal 2x Hand Clap
    e1 = fresh()
    r1 = run_seq(e1, [_synth_clap(rng, 0.18)] + [quiet] * 8 + [_synth_clap(rng, 0.18)] + [quiet] * 6)
    assert r1 == ["double_clap"], f"Fail 1: {r1} ({e1.last_reason})"
    print(f"[PASS]  1. 2x Hand Clap (normal)          -> {r1[0]}")

    # 2. Soft Laptop-Mic 2x Chutki
    e2 = fresh()
    r2 = run_seq(e2, [_synth_chutki(rng, 0.030, 2250.0)] + [quiet] * 8 + [_synth_chutki(rng, 0.032, 2300.0)] + [quiet] * 10)
    assert r2 == ["double_chutki"], f"Fail 2: {r2} ({e2.last_reason})"
    print(f"[PASS]  2. Soft Laptop-Mic 2x Chutki      -> {r2[0]}")

    # 3. Crisp High-Freq 2x Chutki
    e3 = fresh()
    r3 = run_seq(e3, [_synth_chutki(rng, 0.09, 3600.0)] + [quiet] * 7 + [_synth_chutki(rng, 0.09, 3650.0)] + [quiet] * 6)
    assert r3 == ["double_chutki"], f"Fail 3: {r3} ({e3.last_reason})"
    print(f"[PASS]  3. Crisp High-Freq 2x Chutki      -> {r3[0]}")

    # 4. Right-Edge Block Peak 2x Chutki
    e4 = fresh()
    ch = _synth_chutki(rng, 0.045, 2600.0)
    edge_a = np.concatenate([quiet[:440], ch[:72]])
    edge_b = np.concatenate([ch[72:], quiet[:72]])
    r4 = run_seq(e4, [edge_a, edge_b] + [quiet] * 8 + [edge_a, edge_b] + [quiet] * 10)
    assert r4 == ["double_chutki"], f"Fail 4: {r4} ({e4.last_reason})"
    print(f"[PASS]  4. Right-Edge Block 2x Chutki     -> {r4[0]}")

    # 5. Concrete Room Reverb 2x Clap
    e5 = fresh()
    c = _synth_clap(rng, 0.22)
    r5 = run_seq(e5, [c, c * 0.25] + [quiet] * 7 + [c, c * 0.25] + [quiet] * 6)
    assert r5 == ["double_clap"], f"Fail 5: {r5} ({e5.last_reason})"
    print(f"[PASS]  5. Concrete Room Reverb 2x Clap   -> {r5[0]}")

    # 6. Repeated 4x Chutki Snaps STILL Wakes Up
    e6 = fresh()
    r6 = run_seq(
        e6,
        [_synth_chutki(rng, 0.055, 2500.0)] + [quiet] * 7
        + [_synth_chutki(rng, 0.055, 2500.0)] + [quiet] * 7
        + [_synth_chutki(rng, 0.055, 2500.0)] + [quiet] * 7
        + [_synth_chutki(rng, 0.055, 2500.0)] + [quiet] * 6,
    )
    assert "double_chutki" in r6, f"Fail 6: {r6} ({e6.last_reason})"
    print(f"[PASS]  6. Repeated 4x Chutki Wakes Up    -> {r6[0]}")

    # 7-9. Voice Triggers
    assert match_wake_phrase("Hey Jarvis") == "hey_jarvis"
    assert match_wake_phrase("wake up jarvis") == "wake_up_jarvis"
    assert match_wake_phrase("lock screen volume up") is None
    print("[PASS]  7. 'Hey Jarvis' Matched           -> hey_jarvis")
    print("[PASS]  8. 'Wake up Jarvis' Matched       -> wake_up_jarvis")
    print("[PASS]  9. Non-Wake Phrases Ignored       -> None")

    # 10. Steel Bartan Drop Blocked
    e10 = fresh()
    b = _synth_bartan()
    r10 = run_seq(e10, [b, b * 0.85, b * 0.72, b * 0.60] + [quiet] * 6 + [b, b * 0.85, b * 0.72] + [quiet] * 6)
    assert r10 == [], f"Fail 10 (bartan): {r10}"
    print(f"[PASS] 10. Steel Bartan Drop Blocked      -> {e10.last_reason}")

    # 11. Pure-Acoustic Soft Keyboard Typing Train Blocked (ZERO OS hooks!)
    e11 = fresh()
    soft_key = (rng.normal(0.0, 1.0, BLOCK_SIZE).astype(np.float32) * np.exp(-np.arange(BLOCK_SIZE) / 80.0))
    soft_key = (soft_key / (float(np.max(np.abs(soft_key))) + 1e-7) * 0.022).astype(np.float32)
    r11 = run_seq(e11, ([soft_key] + [quiet] * 5) * 6 + [quiet] * 12)
    assert r11 == [], f"Fail 11 (soft typing): {r11}"
    print(f"[PASS] 11. Soft Keyboard Typing Blocked   -> {e11.last_reason or 'filtered'}")

    # 12. Door Slam / Bass Thump Blocked
    e12 = fresh()
    slam = _synth_door_slam()
    r12 = run_seq(e12, [slam] + [quiet] * 8 + [slam] + [quiet] * 6)
    assert r12 == [], f"Fail 12 (door slam): {r12}"
    print(f"[PASS] 12. Door Slam / Bass Blocked       -> {e12.last_reason}")

    # 13. Sustained TV / Speech Blocked
    e13 = fresh()
    tv = rng.normal(0.0, 0.12, BLOCK_SIZE).astype(np.float32)
    r13 = run_seq(e13, [tv] * 10 + [quiet] * 6)
    assert r13 == [], f"Fail 13 (TV noise): {r13}"
    print(f"[PASS] 13. Sustained TV/Speech Blocked    -> {e13.last_reason}")

    # 14. Mismatched Random Noise Pair Blocked
    e14 = fresh()
    r14 = run_seq(e14, [_synth_clap(rng, 0.55)] + [quiet] * 8 + [_synth_chutki(rng, 0.028, 3800.0)] + [quiet] * 6)
    assert r14 == [], f"Fail 14 (mismatched): {r14}"
    print(f"[PASS] 14. Mismatched Pair Blocked        -> {e14.last_reason}")

    # 15. Soft Far-Away 2x Clap
    e15 = fresh()
    r15 = run_seq(e15, [_synth_clap(rng, 0.048)] + [quiet] * 8 + [_synth_clap(rng, 0.045)] + [quiet] * 6)
    assert r15 == ["double_clap"], f"Fail 15: {r15} ({e15.last_reason})"
    print(f"[PASS] 15. Soft Far-Away 2x Clap          -> {r15[0]}")

    # 16. Clipboard-Safety & Zero-Hook Static Security Audit
    assert OmegaProfile.DEFAULTS["standby_preload"] is False
    for rel in ("clap_launcher.pyw", "core/omega_dsp.py", "core/omega_voice.py", "core/omega_profile.py"):
        src = (ROOT / rel).read_text(encoding="utf-8")
        for forbidden in ("GetAsyncKeyState", "SetWindowsHookEx", "OpenClipboard",
                          "QApplication.clipboard", "mouse_event", "LockWorkStation",
                          "keybd_event", "pynput"):
            assert forbidden not in src, f"Forbidden API '{forbidden}' found in {rel}!"
    print("[PASS] 16. Clipboard-Safe Zero-Hook Audit -> 100% CLEAN (Zero hooks/clipboard/preload)")

    # Latency benchmark
    eb = fresh()
    t0 = time.perf_counter()
    for _ in range(1000):
        eb.feed(quiet, now_ts=t_now)
        t_now += 0.032
    tot_ms = (time.perf_counter() - t0) * 1000.0
    print(f"\n[PERF] 1000 blocks processed in {tot_ms:.1f} ms ({tot_ms/1000:.3f} ms/frame)")
    print("ALL 16 OMEGA v17 CLIPBOARD-SAFE TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
