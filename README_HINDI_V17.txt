JARVIS OMEGA v17 — 100% Clipboard-Safe 4-Trigger Launcher
=========================================================
Copy-Paste (Ctrl+C / Ctrl+V) kyun ruk raha tha? Dono root causes 100% FIXED:
  1. Hidden Standby Preload OFF by default: Pehle clap_launcher on hote hi background
     mein chhupa hua main.py chal jata tha, jo Windows clipboard (dataChanged) ko
     intercept karta tha aur 400 MB RAM bhi kha raha tha. Ab standby preload default
     OFF hai — direct clean launch hota hai.
  2. Zero Keyboard Polling / Zero Hooks: GetAsyncKeyState aur mouse_event poori tarah
     hata diye gaye hain. Ab Ctrl+C / Ctrl+V har app mein 100% smooth chalega.

Sirf 4 Dedicated Triggers:
  1. 2x Hand Clap        -> JARVIS khulega
  2. 2x Chutki (Snap)    -> JARVIS khulega
  3. "Hey Jarvis"        -> JARVIS khulega
  4. "Wake up Jarvis"    -> JARVIS khulega

Test suite chalane ke liye:
  python tools\omega_test_suite.py
Live mic test (optional):
  python tools\live_mic_diagnose.py
Launcher start karne ke liye:
  pythonw clap_launcher.pyw --replace
