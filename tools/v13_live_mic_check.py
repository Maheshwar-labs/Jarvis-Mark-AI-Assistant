"""Live Real-Mic Check for JARVIS v13 OMEGA PRO (No API keys required).

    python tools/v13_live_mic_check.py

Clap 2x or snap (chutki) 2x near your Dell laptop mic to watch live detection,
floor RMS, peak level, and DSP speed in real time. Press Ctrl+C to exit.
"""
from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.v13_omega_engine import BLOCK_SIZE, RATE, SupremeV13ProEngine


def main() -> int:
    import sounddevice as sd
    eng = SupremeV13ProEngine(sensitivity="normal")
    print("=" * 68)
    print("  JARVIS v13 OMEGA PRO — LIVE MIC CHECK (Clipboard-Safe / Zero Hooks)")
    print("  Clap 2x or Snap (chutki) 2x now. Press Ctrl+C to quit.")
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
        print("\nLive mic check stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
