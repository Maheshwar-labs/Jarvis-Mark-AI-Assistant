JARVIS OMEGA v15 — Dedicated 4-Trigger Launcher
===============================================
SIRF 4 TRIGGERS (Lock Screen, Volume, Media, Pomodoro sab hata diya gaya hai):
  1. 2x Hand Clap        -> JARVIS khulega
  2. 2x Chutki (Snap)    -> JARVIS khulega
  3. "Hey Jarvis"        -> JARVIS khulega
  4. "Wake up Jarvis"    -> JARVIS khulega

Kya-kya Naye Anti-False-Trigger Protections hain:
  - Anti-Typing Guard: Keyboard par type karte waqt koi false trigger nahi hoga.
  - Strict "2-and-ONLY-2" Gate: 2 hits ke baad 0.30s shanti check hoti hai;
    agar 3rd/4th hit aaye (typing ya bartan khanakna), pura burst block ho jata hai.
  - Steel Bartan Rejection: Metallic ringing (narrowband resonance + slow decay) block.
  - Peak-Centered 1024-Sample Ring Buffer: Block border par aane wali tali/chutki bhi miss nahi hoti.
  - Hit-Pair Consistency: Dono hits ki aawaz aur frequency match honi chahiye.

Files included:
  clap_launcher.pyw
  core/omega_dsp.py
  core/omega_voice.py
  core/omega_profile.py
  tools/omega_test_suite.py

Test karne ke liye:
  python tools\omega_test_suite.py
Chalu karne ke liye:
  pythonw clap_launcher.pyw
