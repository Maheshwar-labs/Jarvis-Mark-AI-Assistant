"""
plugins/_jarvis_engine_ui.py — Dark Futuristic First-Boot Setup Wizard &
Integrated J.A.R.V.I.S. Command Center (Pure Python stdlib `tkinter`).

On First Boot (or when "API Keys" is clicked):
  • Shows clean dark-charcoal + neon-cyan Setup Screen:
      "PASTE YOUR API KEYS HERE -> INITIALIZE SYSTEM"
  • Supports Groq API Key, Gemini API Key, and optional OpenRouter Key
  • Lets user pick primary provider (Groq or Gemini) with automatic fallback
  • Clicking "INITIALIZE SYSTEM" saves keys locally & boots the Command Center.

Zero PyQt6 imports. Lightweight (<25 MB RAM) for Dell Inspiron 5558 Core i3.
"""
from __future__ import annotations

import threading
from typing import Any

try:
    from plugins._jarvis_unified_core import IntegratedJarvisEngine, get_integrated_engine  # type: ignore
except Exception:
    from _jarvis_unified_core import IntegratedJarvisEngine, get_integrated_engine  # type: ignore

BG_DARK = "#0B101B"
BG_CARD = "#131C2E"
CYAN = "#00E5FF"
TEXT_MAIN = "#E6F1FF"
TEXT_MUTED = "#8892B0"
BTN_BG = "#00B8D4"
BTN_FG = "#061019"
DANGER = "#FF5252"


def launch_jarvis_engine_ui(engine: IntegratedJarvisEngine | None = None, force_setup: bool = False) -> str:
    """Launches the Tkinter Setup Wizard & Command Center on Windows/Desktop."""
    try:
        import tkinter as tk
        from tkinter import scrolledtext
    except Exception as exc:
        return f"Tkinter UI unavailable in this environment: {exc}"

    eng = engine or get_integrated_engine()

    root = tk.Tk()
    root.title("J.A.R.V.I.S. INTEGRATED ENGINE // MARK LIX PRO")
    root.geometry("760x560")
    root.configure(bg=BG_DARK)
    root.resizable(True, True)

    container = tk.Frame(root, bg=BG_DARK)
    container.pack(fill="both", expand=True, padx=18, pady=16)

    def clear_container() -> None:
        for w in container.winfo_children():
            w.destroy()

    def show_command_center() -> None:
        clear_container()

        # Header Bar
        hdr = tk.Frame(container, bg=BG_CARD, padx=12, pady=10)
        hdr.pack(fill="x", pady=(0, 10))
        tk.Label(
            hdr,
            text="J.A.R.V.I.S. INTEGRATED ENGINE  //  ONLINE",
            fg=CYAN, bg=BG_CARD, font=("Consolas", 13, "bold"),
        ).pack(side="left")

        tk.Button(
            hdr, text="API KEYS", command=show_setup_screen,
            bg="#1F2D45", fg=CYAN, relief="flat", padx=10, pady=3, font=("Consolas", 9, "bold"),
        ).pack(side="right")

        # Status & JEE Strip
        strip = tk.Frame(container, bg=BG_DARK)
        strip.pack(fill="x", pady=(0, 8))

        status_lbl = tk.Label(
            strip,
            text=f"Provider: {eng.brain.last_provider} | Mood: {eng.emotion_state['dominant_emotion']} | JEE Shield: {'ON' if eng.study_active else 'OFF'}",
            fg=TEXT_MUTED, bg=BG_DARK, font=("Consolas", 9),
        )
        status_lbl.pack(side="left")

        def refresh_status() -> None:
            status_lbl.config(
                text=f"Provider: {eng.brain.last_provider} | Mood: {eng.emotion_state['dominant_emotion']} | JEE Shield: {'ON' if eng.study_active else 'OFF'} (Blocked: {eng.tabs_closed})"
            )

        def toggle_jee() -> None:
            if not eng.study_active:
                res = eng.start_jee_study("Physics")
                append_log("SYSTEM", f"JEE Study Shield ACTIVATED ({res['subject']}, 3.5m grace, pw.live/YouTube JEE allowed, Instagram/Shorts blocked).")
            else:
                res = eng.stop_jee_study(force=False)
                append_log("JARVIS", res.get("message", f"JEE Study Shield STOPPED (Tabs blocked: {res.get('distractions_blocked', 0)})."))
            refresh_status()

        tk.Button(
            strip, text="TOGGLE JEE STUDY SHIELD", command=toggle_jee,
            bg=BTN_BG, fg=BTN_FG, relief="flat", padx=10, pady=4, font=("Consolas", 9, "bold"),
        ).pack(side="right")

        # Chat Console
        log_box = scrolledtext.ScrolledText(
            container, bg=BG_CARD, fg=TEXT_MAIN, insertbackground=CYAN,
            font=("Consolas", 10), relief="flat", wrap="word", height=18,
        )
        log_box.pack(fill="both", expand=True, pady=(0, 10))
        log_box.config(state="disabled")

        def append_log(sender: str, text: str) -> None:
            log_box.config(state="normal")
            log_box.insert("end", f"[{sender}] {text}\n\n")
            log_box.see("end")
            log_box.config(state="disabled")

        append_log("JARVIS", "System initialized, Maheshwar Sir. Groq + Gemini fallback chain ready. Boliye, kya karna hai?")

        # Input Row
        inp_frame = tk.Frame(container, bg=BG_DARK)
        inp_frame.pack(fill="x")
        entry = tk.Entry(
            inp_frame, bg=BG_CARD, fg=TEXT_MAIN, insertbackground=CYAN,
            font=("Consolas", 11), relief="flat",
        )
        entry.pack(side="left", fill="x", expand=True, ipady=7, padx=(0, 8))

        def send_msg(event: Any = None) -> None:
            msg = entry.get().strip()
            if not msg:
                return
            entry.delete(0, "end")
            append_log("YOU", msg)

            def _bg() -> None:
                res = eng.chat(msg)
                root.after(0, lambda: append_log(f"JARVIS ({res['provider']})", res["reply"]))
                root.after(0, refresh_status)

            threading.Thread(target=_bg, daemon=True).start()

        entry.bind("<Return>", send_msg)
        tk.Button(
            inp_frame, text="SEND", command=send_msg,
            bg=BTN_BG, fg=BTN_FG, relief="flat", padx=16, pady=6, font=("Consolas", 10, "bold"),
        ).pack(side="right")

    def show_setup_screen() -> None:
        clear_container()
        card = tk.Frame(container, bg=BG_CARD, padx=26, pady=24)
        card.pack(fill="both", expand=True)

        tk.Label(
            card, text="J.A.R.V.I.S. INTEGRATED ENGINE",
            fg=CYAN, bg=BG_CARD, font=("Consolas", 16, "bold"),
        ).pack(anchor="w")
        tk.Label(
            card, text="FIRST-BOOT API CONFIGURATION  //  PASTE YOUR KEY HERE",
            fg=TEXT_MUTED, bg=BG_CARD, font=("Consolas", 10),
        ).pack(anchor="w", pady=(2, 18))

        existing = eng.vault.load_keys()

        def make_field(label_txt: str, default_val: str) -> Any:
            tk.Label(card, text=label_txt, fg=TEXT_MAIN, bg=BG_CARD, font=("Consolas", 10, "bold")).pack(anchor="w", pady=(8, 2))
            e = tk.Entry(card, bg=BG_DARK, fg=CYAN, insertbackground=CYAN, show="*", font=("Consolas", 10), relief="flat")
            e.pack(fill="x", ipady=6)
            if default_val:
                e.insert(0, default_val)
            return e

        e_groq = make_field("GROQ API KEY (Fast Free Tier — Recommended Primary):", existing.get("groq_api_key", ""))
        e_gemini = make_field("GEMINI API KEY (Google AI Studio — Automatic Fallback):", existing.get("gemini_api_key", ""))
        e_or = make_field("OPENROUTER API KEY (Optional 3rd Fallback):", existing.get("openrouter_api_key", ""))

        pref_var = tk.StringVar(value=existing.get("preferred_provider", "groq"))
        radio_row = tk.Frame(card, bg=BG_CARD)
        radio_row.pack(fill="x", pady=(14, 6))
        tk.Label(radio_row, text="Primary Brain:", fg=TEXT_MAIN, bg=BG_CARD, font=("Consolas", 10, "bold")).pack(side="left", padx=(0, 12))
        for p_name in ("groq", "gemini", "openrouter"):
            tk.Radiobutton(
                radio_row, text=p_name.upper(), variable=pref_var, value=p_name,
                bg=BG_CARD, fg=CYAN, selectcolor=BG_DARK, activebackground=BG_CARD,
                font=("Consolas", 9, "bold"),
            ).pack(side="left", padx=8)

        info_lbl = tk.Label(card, text="Keys are saved locally in config/jarvis_engine_keys.json.", fg=TEXT_MUTED, bg=BG_CARD, font=("Consolas", 9))
        info_lbl.pack(anchor="w", pady=(8, 16))

        def on_initialize() -> None:
            eng.initialize_system(
                groq_key=e_groq.get().strip(),
                gemini_key=e_gemini.get().strip(),
                openrouter_key=e_or.get().strip(),
                preferred_provider=pref_var.get(),
            )
            show_command_center()

        tk.Button(
            card, text="INITIALIZE SYSTEM", command=on_initialize,
            bg=BTN_BG, fg=BTN_FG, relief="flat", padx=20, pady=10, font=("Consolas", 11, "bold"),
        ).pack(fill="x", pady=(4, 0))

    if force_setup or not eng.vault.has_any_key():
        show_setup_screen()
    else:
        show_command_center()

    root.mainloop()
    return "JARVIS Integrated Engine UI closed cleanly."
