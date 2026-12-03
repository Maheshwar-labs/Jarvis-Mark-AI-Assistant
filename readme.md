
# ⚙️ JARVIS MARK 59
**The Ultimate Cross-Platform Personal AI Assistant — Created by Maheshwar**

A real-time, voice-first AI assistant that can hear, see, speak, remember, and control your computer across **Windows, macOS, and Linux**. Built on the **Gemini Live API** with full support for local & third-party LLM/STT/TTS pipelines, delivering ultra-low latency, modular plugin architecture, and total local privacy.

---

## ✨ Overview

**JARVIS Mark 59** combines a fast, native desktop-control engine with an expandable Stark-inspired plugin ecosystem.

* **Knows when you are away:** Presence detection tracks system idle time and lock state (no camera required) so JARVIS never talks to an empty room, holds updates while you're gone, and briefs you when you return.
* **Remembers conversations:** Every exchange is stored locally in `memory/conversations/` and is instantly searchable by topic, keyword, or date.
* **Hands-free launch:** Double-clap via `clap_launcher.pyw` to wake JARVIS with a 60fps adaptive cinematic opening.
* **Modular & Fast:** Native OS actions (`actions/`) handle instant desktop/browser/media control, while drop-in custom plugins (`plugins/`) add OSINT, cybersecurity, vision, MCP bridging, and Stark protocols without bloating startup.

---

## 🆕 What's New in Mark 59

### 🛡️ Custom Intelligence, Cyber & OSINT Suite
* **OSINT & Recon (`osint_scout.py`, `edith_recon.py`, `gods_eye_launcher.py`)** — Structured open-source intelligence gathering and reconnaissance workflows.
* **Cyber Sentinel (`cyber_sentinel.py`, `mega_cyber_suite.py`, `network_radar.py`, `github_sentinel.py`)** — Security checks, network radar panel, and repository monitoring.
* **Stark Core & Vision (`stark_core.py`, `stark_protocols.py`, `maheshwar_vision.py`, `stark_vision.py`, `arc_reactor_os.py`)** — Custom Stark-class protocols, visual analysis, and HUD integrations.
* **Neural & Emotional Core (`emotion_master_orchestrator.py`, `neural_mood_engine.py`, `emotional_memory_vault.py`, `human_personality_core.py`, `barf_memory.py`)** — Context-aware emotional memory and adaptive response modulation.
* **Agentic & Bridge Plugins (`mcp_bridge.py`, `openclaw_skill_bridge.py`, `trace_optimizer.py`, `deep_coder_agent.py`, `omnichannel_hub.py`)** — External MCP server integration, OpenClaw skill importing, self-tuning trace optimization, and multi-channel messaging.
* **Media & Interactive HUD (`youtube_control.py`, `media_downloader.py`, `audio_ripper.py`, `holo_desk.py`, `holodex_hub.py`, `antariksh_cinema.py`, `brahmand_vfx.py`)** — Instant YouTube control, media tools, and interactive visual panels.

### 🚶 Presence & Conversation Memory
* **Presence Detection:** Automatically detects when your screen locks or input goes idle, queues incoming alerts/task completions, and delivers a concise catch-up when you return.
* **Searchable History:** `recall_conversation` searches past discussions locally with zero cloud dependency. Toggleable anytime from **⚙ → SETUP**.
* **Clap Launcher:** Lightweight tray listener (`clap_launcher.pyw`) that launches a preloaded JARVIS instance in ~0.1s on a double clap.

---

## 🚀 Core Capabilities

| Category | Features |
| :--- | :--- |
| **Voice & Engines** | Gemini Live API (native audio streaming), plus pluggable local/cloud stack (**Ollama, LM Studio, Groq, OpenRouter, OpenAI, DeepSeek, Mistral**) with **Whisper** (STT) and **Piper / ElevenLabs / System** (TTS). |
| **HUD & Avatar** | 60fps Command-Center HUD, software-rendered **3D Reactor Core** (~5ms/frame, no GPU needed), **Holographic Avatar** with real-time viseme lip-sync, live hue theming, and embedded HUD video player. |
| **Desktop Automation** | Instant app launching & window raising, browser & YouTube control, file management, clipboard intelligence, system telemetry (CPU/RAM/GPU/Temp), and verified tool outcomes (`done / unverified / failed`). |
| **Autonomy & Tasks** | Background multi-step tasks with checkpoints & resume, **Deep Research** agent with code-verified citations, unified **Routines** engine, and **Quiet Hours**. |
| **Safety & Control** | One-word **Undo** stack (files & settings), UI-enforced **Confirmation Gate** for irreversible actions (shutdown, restart, WiFi), self-echo guard, and untrusted web content boundaries. |
| **Remote & Accessibility** | Phone Remote Dashboard via QR code pairing, Telegram remote control, WhatsApp call/guard integration, Push-to-Talk (`Ctrl+Space`), and offline `"Hey Jarvis"` wake word. |

---

## ⚡ Quick Start

```bash
git clone [https://github.com/Maheshwar-labs/Jarvis-Mark-AI-Assistant.git](https://github.com/Maheshwar-labs/Jarvis-Mark-AI-Assistant.git)
cd Jarvis-Mark-AI-Assistant
python setup.py        # OS-aware dependency installer
python main.py

```

*Prefer manual setup?* Run `pip install -r requirements.txt` and then `python main.py`.
*On first launch, enter your free Gemini API key (saved locally in `config/api_keys.json`), or switch to a 100% local engine inside **⚙ → ENGINE & PROVIDERS**.*

---

## 📋 Requirements

* **OS:** Windows 10/11, macOS, or Linux (X11 for full screen/input automation; Wayland supports voice, memory, web, and app launching).
* **Python:** 3.11, 3.12, or 3.13
* **Hardware:** Microphone & speakers. **No GPU required** — HUD, 3D reactor, avatar, Whisper, and Piper all run smoothly on CPU.

---

## 🗂️ Project Structure

```text
Jarvis-Mark-AI-Assistant/
├── main.py               # Core loop — Live session, audio I/O, tool dispatch
├── ui.py                 # JarvisUI entry point & backward-compatible exports
├── clap_launcher.pyw     # Double-clap tray launcher
├── setup.py              # OS-aware dependency installer
├── actions/              # Core computer-control tools (browser, files, OS, tasks, routines)
├── plugins/              # Modular custom skills (OSINT, Cyber, Stark, Vision, MCP, Media, etc.)
├── core/                 # Engine internals (prompt, presence, memory, gemini ladder, undo, confirm)
├── gui/                  # 60fps HUD, 3D reactor, overlays, providers panel, metrics
├── providers/            # Optional local & third-party LLM / STT / TTS backends
├── agents/               # Background agent definitions (general.md, researcher.md)
├── dashboard/            # QR-paired local phone control server
├── memory/               # Local long-term memory, routines, and conversation logs (git-ignored)
└── config/               # Local API keys & certs (git-ignored)

```

---

## 🔒 Privacy & Local Data

Everything stays on your machine — no external telemetry, no required accounts.

* `config/api_keys.json`, `.env`, `memory/long_term.json`, `memory/conversations/`, and `memory/tasks/` are all listed in `.gitignore` to prevent accidental leaks.
* Run `python tools/make_release.py` anytime to package a clean public copy stripped of local keys, logs, and personal paths.

---

## 📄 License

This project is licensed under the **MIT License** — Copyright (c) 2026 **Maheshwar**. See the [LICENSE](https://www.google.com/search?q=LICENSE) file for details.

---

## 👤 Creator

**Maheshwar** — Student, aspiring software developer, and technology enthusiast focused on Artificial Intelligence, Python automation, cybersecurity, and next-gen personal assistant systems.

* **GitHub:** [Maheshwar-labs](https://www.google.com/search?q=https://github.com/Maheshwar-labs)
