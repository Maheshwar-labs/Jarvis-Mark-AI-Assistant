"""Live Real-Mic Diagnostic Tool for JARVIS OMEGA v17.

    python tools/live_mic_diagnose.py

Clap 2x or snap (chutki) 2x to see exact real-mic numbers in real time.
Press Ctrl+C to exit.
"""
from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.omega_dsp import BLOCK_SIZE, RATE, OmegaClapChutkiEngine


def main() -> int:
    import sounddevice as sd
    eng = OmegaClapChutkiEngine(sensitivity="normal")
    print("=" * 68)
    print("  JARVIS OMEGA v17 — LIVE MIC DIAGNOSTIC (Zero-Hook / Clipboard-Safe)")
    print("  Snap (chutki) 2x or Clap 2x now. Press Ctrl+C to exit.")
    print("=" * 68)

    last_msg = ""

    def cb(indata, frames, time_info, status):
        nonlocal last_msg
        res = eng.feed(indata[:, 0])
        if res:
            print(f"  >>> TRIGGERED: {res.upper()}  |  {eng.last_reason}", flush=True)
            last_msg = ""
        elif eng.last_reason and eng.last_reason != last_msg:
            last_msg = eng.last_reason
            print(f"  [event] floor={eng._floor_rms:.4f} peak={eng.last_peak:.4f} -> {last_msg}", flush=True)

    try:
        with sd.InputStream(samplerate=RATE, channels=1, dtype="float32", blocksize=BLOCK_SIZE, callback=cb):
            while True:
                time.sleep(0.2)
    except KeyboardInterrupt:
        print("\nDiagnostic stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
