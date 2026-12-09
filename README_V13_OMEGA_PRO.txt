JARVIS v13 OMEGA PRO — Clean 4-Trigger Clipboard-Safe Edition
=============================================================
Base: Proven v13 OMEGA acoustic & voice engine, stripped of all bloat & upgraded.

SIRF 4 DEDICATED TRIGGERS (Zero Lock Screen, Zero Volume/Media, Zero Clipboard Bugs):
  1. 2x Hand Clap        -> JARVIS khulega
  2. 2x Chutki (Snap)    -> JARVIS khulega
  3. "Hey Jarvis"        -> JARVIS khulega (Offline openwakeword + parallel VAD)
  4. "Wake up Jarvis"    -> JARVIS khulega (Parallel Speech-Band VAD)

Files included:
  clap_launcher.pyw              (Clean modular tray launcher, standby preload OFF by default)
  core/v13_omega_engine.py       (Upgraded v13 DSP + Anti-Bartan + Anti-Typing + Hybrid Voice)
  tools/v13_omega_benchmark.py   (18-scenario automated test & latency suite)
  tools/v13_live_mic_check.py    (Live real-mic diagnostic tool)

Verify:
  python tools\v13_omega_benchmark.py
Run Launcher:
  pythonw clap_launcher.pyw --replace
