"""
JARVIS SUPREME v13 OMEGA — Full-Power Voice Command + Autonomous Guardian + Acoustic Launcher

Drop this file into your Jarvis-Mark-LIX root folder (replacing clap_launcher.pyw).

New Power Features in v13 OMEGA:
  1. Instant Voice App Launcher (Zero-Wait):
     - "Hey Jarvis open WhatsApp / Chrome / YouTube / VS Code / Notepad / Calculator / Explorer / Spotify / Settings"
  2. Instant Voice Volume & Media Suite:
     - "Hey Jarvis volume up / volume down / mute / pause / play / next / previous"
  3. Instant Voice Screenshot + Auto-Save:
     - "Hey Jarvis screenshot" -> Saves to Pictures/JARVIS_Screenshots/ & flashes HUD.
  4. Instant Voice Google Search & Time:
     - "Hey Jarvis search <anything>" -> Opens browser directly with results.
     - "Hey Jarvis time" -> Flashes live time & date on Stark HUD.
  5. Autonomous Internet / Wi-Fi Drop Guardian:
     - Watches Internet connectivity + Battery + RAM + CPU in background and
       alerts via Stark HUD when Wi-Fi drops or reconnects.
  6. All v12 Features Included:
     - Offline "Hey Jarvis" (openwakeword int16 + 2.5x boost) + SpeechRecognition.
     - Auto Screen Wake & Focus, Smart Night-Stealth (23:30–06:00),
       Deep Focus / JEE Pomodoro (25m / 50m), Live Mic Meter, and
       Multi-Gesture Clap/Chutki (2x Launch, 3x Action, 4x Stealth, .. - Morse).
"""
from __future__ import annotations

import ctypes
import json
import os
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import webbrowser
from collections import deque
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
LOG_DIR = ROOT / "logs"
LOG_DIR.mkdir(exist_ok=True)
_LOG = LOG_DIR / "clap_launcher.log"
_PROFILE_PATH = ROOT / "config" / "clap_supreme_profile.json"
_REARM_S = 6.0
_APP_ID = "JARVIS_ClapLauncher"
RATE = 16000


def log(msg: str) -> None:
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}"
    try:
        with open(_LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass
    if sys.stdout is not None:
        try:
            print(line, flush=True)
        except Exception:
            pass


def is_night_stealth_hour(hour: int | None = None, minute: int | None = None) -> bool:
    if hour is None or minute is None:
        lt = time.localtime()
        hour, minute = lt.tm_hour, lt.tm_min
    return (hour == 23 and minute >= 30) or (0 <= hour < 6)


def wake_display_and_focus() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.kernel32.SetThreadExecutionState(0x00000003)
        ctypes.windll.user32.mouse_event(0x0001, 0, 0, 0, 0)
    except Exception:
        pass


def play_chime(kind: str = "double", night_stealth: bool = True) -> None:
    if sys.platform != "win32":
        return
    if night_stealth and is_night_stealth_hour():
        return

    def _tone():
        try:
            import winsound
            if kind == "voice":
                winsound.Beep(784, 35)
                winsound.Beep(1046, 35)
                winsound.Beep(1568, 65)
            elif kind == "double":
                winsound.Beep(880, 35)
                winsound.Beep(1320, 55)
            elif kind == "triple":
                winsound.Beep(1046, 45)
            elif kind == "quad":
                winsound.Beep(660, 65)
                winsound.Beep(440, 80)
            elif kind == "morse":
                winsound.Beep(1174, 35)
                winsound.Beep(1568, 60)
            elif kind == "alert":
                winsound.Beep(987, 55)
                winsound.Beep(784, 75)
            elif kind == "focus_done":
                winsound.Beep(1046, 55)
                winsound.Beep(1318, 55)
                winsound.Beep(1568, 85)
        except Exception:
            pass

    threading.Thread(target=_tone, daemon=True).start()


def get_active_window_context() -> dict[str, str]:
    ctx = {"title": "", "mode": "general"}
    if sys.platform != "win32":
        return ctx
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ctx
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ctx
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        ctx["title"] = title[:120]
        tl = title.lower()
        if any(k in tl for k in ("visual studio code", ".py", "pycharm", "github", "cmd.exe", "powershell", "terminal")):
            ctx["mode"] = "coding"
        elif any(k in tl for k in ("jee", "physics", "chemistry", "math", "allen", "pw", "unacademy", "pdf", "notes")):
            ctx["mode"] = "jee_study"
        elif any(k in tl for k in ("youtube", "spotify", "vlc", "media player")):
            ctx["mode"] = "media"
        elif any(k in tl for k in ("chrome", "edge", "brave", "firefox")):
            ctx["mode"] = "browsing"
    except Exception:
        pass
    return ctx


def check_internet_online(timeout: float = 1.2) -> bool:
    try:
        with socket.create_connection(("1.1.1.1", 53), timeout=timeout):
            return True
    except Exception:
        return False


def get_system_vitals() -> dict:
    try:
        import psutil
        cpu = int(psutil.cpu_percent(interval=None))
        ram = int(psutil.virtual_memory().percent)
        batt = psutil.sensors_battery()
        if batt:
            b_pct = int(batt.percent)
            b_plug = bool(batt.power_plugged)
            b_str = f"{b_pct}%{' (Plugged)' if b_plug else ''}"
        else:
            b_pct, b_plug, b_str = -1, True, "AC"
        return {
            "cpu": f"{cpu}%", "ram": f"{ram}%", "battery": b_str,
            "cpu_num": cpu, "ram_num": ram, "batt_pct": b_pct, "batt_plugged": b_plug,
        }
    except Exception:
        return {
            "cpu": "?", "ram": "?", "battery": "?",
            "cpu_num": 0, "ram_num": 0, "batt_pct": -1, "batt_plugged": True,
        }


def take_quick_screenshot() -> str:
    """Captures screen to Pictures/JARVIS_Screenshots without external dependencies if possible."""
    out_dir = Path.home() / "Pictures" / "JARVIS_Screenshots"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"jarvis_shot_{time.strftime('%Y%m%d_%H%M%S')}.png"
    try:
        from PIL import ImageGrab
        img = ImageGrab.grab()
        img.save(str(out_path))
        return f"SCREENSHOT SAVED: {out_path.name}"
    except Exception:
        pass
    try:
        import pyautogui
        pyautogui.screenshot(str(out_path))
        return f"SCREENSHOT SAVED: {out_path.name}"
    except Exception as e:
        return f"Screenshot failed ({e})"


def launch_quick_app(target: str) -> str:
    """Opens common Windows apps or web apps immediately."""
    t = (target or "").lower().strip()
    try:
        if "whatsapp" in t:
            webbrowser.open("https://web.whatsapp.com")
            return "OPENED WHATSAPP WEB"
        if "youtube" in t:
            webbrowser.open("https://www.youtube.com")
            return "OPENED YOUTUBE"
        if "chrome" in t:
            subprocess.Popen(["cmd", "/c", "start", "", "chrome"], creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
            return "OPENED CHROME"
        if "vs code" in t or "vscode" in t or "code" in t:
            subprocess.Popen(["cmd", "/c", "start", "", "code"], creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
            return "OPENED VS CODE"
        if "notepad" in t:
            subprocess.Popen(["notepad.exe"])
            return "OPENED NOTEPAD"
        if "calc" in t:
            subprocess.Popen(["calc.exe"])
            return "OPENED CALCULATOR"
        if "explorer" in t or "files" in t:
            subprocess.Popen(["explorer.exe"])
            return "OPENED FILE EXPLORER"
        if "spotify" in t:
            webbrowser.open("https://open.spotify.com")
            return "OPENED SPOTIFY"
        if "setting" in t:
            os.startfile("ms-settings:")  # type: ignore[attr-defined]
            return "OPENED SETTINGS"
        if "cmd" in t or "terminal" in t:
            subprocess.Popen(["cmd.exe"])
            return "OPENED TERMINAL"
    except Exception as e:
        return f"App launch failed: {e}"
    return f"Unknown app: {target}"


def parse_voice_micro_command(text: str) -> tuple[str, str] | None:
    """
    Routes voice commands directly:
      Returns (cmd_type, payload) or None.
    """
    t = (text or "").lower().strip()
    wake_words = (
        "hey jarvis", "jarvis", "wake up jarvis", "hello jarvis",
        "ok jarvis", "jarwis", "hey jarwis", "javis", "hey javis",
    )
    matched = next((w for w in wake_words if w in t), None)
    if not matched:
        return None

    # Extract trailing phrase after wake word
    after = t.split(matched, 1)[-1].strip()

    if after.startswith("open "):
        return ("voice_open", after[5:].strip())
    if after.startswith("search "):
        return ("voice_search", after[7:].strip())
    if any(k in after for k in ("screenshot", "screen shot", "capture screen")):
        return ("voice_screenshot", "")
    if any(k in after for k in ("volume up", "louder", "increase volume", "awaaz badhao")):
        return ("voice_vol_up", "")
    if any(k in after for k in ("volume down", "quieter", "decrease volume", "awaaz kam")):
        return ("voice_vol_down", "")
    if any(k in after for k in ("next song", "next track", "skip song")):
        return ("voice_next", "")
    if any(k in after for k in ("previous song", "previous track", "last song")):
        return ("voice_prev", "")
    if any(k in after for k in ("time", "date", "kitne baje")):
        return ("voice_time", "")
    if any(k in after for k in ("lock", "stealth")):
        return ("voice_lock", "")
    if any(k in after for k in ("mute", "silent", "chup")):
        return ("voice_mute", "")
    if any(k in after for k in ("pause", "play", "resume")):
        return ("voice_media", "")
    if any(k in after for k in ("status", "battery", "vitals", "ram", "cpu")):
        return ("voice_vitals", "")
    return ("voice", "")


class ProactiveSystemGuardian:
    """Autonomous health & network watcher with smart cooldowns (zero spam)."""

    def __init__(self, cooldown_s: float = 300.0) -> None:
        self.cooldown_s = float(cooldown_s)
        self._last_alert: dict[str, float] = {}
        self._high_cpu_streak = 0
        self._last_online: bool | None = None

    def check(self, vitals: dict, online: bool | None = None, now_ts: float | None = None) -> str | None:
        now = time.monotonic() if now_ts is None else float(now_ts)

        def can_fire(key: str) -> bool:
            if (now - self._last_alert.get(key, -1e9)) >= self.cooldown_s:
                self._last_alert[key] = now
                return True
            return False

        if online is not None:
            if self._last_online is True and online is False:
                self._last_online = False
                return "INTERNET DISCONNECTED — Offline Mode Active"
            if self._last_online is False and online is True:
                self._last_online = True
                return "INTERNET RECONNECTED — Systems Online"
            self._last_online = online

        batt_pct = int(vitals.get("batt_pct", -1))
        plugged = bool(vitals.get("batt_plugged", True))
        if 0 <= batt_pct <= 20 and (not plugged) and can_fire("low_batt"):
            return f"LOW BATTERY ({batt_pct}%) — Plug in charger!"
        if batt_pct >= 99 and plugged and can_fire("full_batt"):
            return f"BATTERY FULL ({batt_pct}%) — Safe to unplug"

        ram_num = int(vitals.get("ram_num", 0))
        if ram_num >= 88 and can_fire("high_ram"):
            return f"HIGH RAM USAGE ({ram_num}%) — Close unused tabs"

        cpu_num = int(vitals.get("cpu_num", 0))
        if cpu_num >= 92:
            self._high_cpu_streak += 1
            if self._high_cpu_streak >= 3 and can_fire("high_cpu"):
                return f"CPU SPIKE ({cpu_num}%) — Heavy background load"
        else:
            self._high_cpu_streak = 0

        return None


class FocusPomodoroEngine:
    def __init__(self) -> None:
        self.active = False
        self.label = ""
        self.end_ts = 0.0
        self.total_min = 0

    def start(self, minutes: int, label: str = "DEEP FOCUS") -> str:
        self.active = True
        self.total_min = int(minutes)
        self.label = label
        self.end_ts = time.monotonic() + (self.total_min * 60.0)
        return f"{self.label} STARTED ({self.total_min} min)"

    def stop(self) -> str:
        self.active = False
        self.end_ts = 0.0
        return "FOCUS SESSION STOPPED"

    def remaining_text(self, now_ts: float | None = None) -> str:
        if not self.active:
            return ""
        now = time.monotonic() if now_ts is None else float(now_ts)
        rem = max(0, int(self.end_ts - now))
        return f"{rem // 60:02d}:{rem % 60:02d}"

    def check_done(self, now_ts: float | None = None) -> str | None:
        if not self.active:
            return None
        now = time.monotonic() if now_ts is None else float(now_ts)
        if now >= self.end_ts:
            done_msg = f"{self.label} COMPLETE ({self.total_min}m) — Take a 5 min break!"
            self.active = False
            self.end_ts = 0.0
            return done_msg
        return None


class SupremeAcousticProfile:
    FEATURE_KEYS = ("peak", "crest", "kurtosis", "centroid_khz", "flatness", "zcr", "hf_ratio", "attack")

    def __init__(self, path: Path = _PROFILE_PATH) -> None:
        self.path = path
        self.data: dict = {
            "clap_template": None,
            "snap_template": None,
            "trigger_count": 0,
            "false_reject_count": 0,
            "triple_action": "media_play_pause",
            "quad_stealth_enabled": True,
            "morse_vitals_enabled": True,
            "voice_wake_enabled": True,
            "voice_threshold": 0.35,
            "voice_gain": 2.5,
            "guardian_enabled": True,
            "night_stealth_enabled": True,
            "hud_pill_enabled": True,
            "chime_enabled": True,
            "adaptive_enabled": True,
        }
        self.load()

    def load(self) -> None:
        try:
            if self.path.exists():
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self.data.update(raw)
        except Exception:
            pass

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)
        except Exception:
            pass

    def update_template(self, feats_list: list[dict[str, float]], kind: str = "auto") -> None:
        if not self.data.get("adaptive_enabled", True) or not feats_list:
            return
        med_vec = {
            k: round(float(np.median([f[k] for f in feats_list if k in f])), 4)
            for k in self.FEATURE_KEYS
        }
        if kind == "auto":
            kind = "snap" if (med_vec.get("centroid_khz", 0.0) >= 3.3 and med_vec.get("peak", 1.0) < 0.18) else "clap"
        slot = "snap_template" if kind == "snap" else "clap_template"
        old = self.data.get(slot)
        if isinstance(old, dict):
            self.data[slot] = {
                k: round(0.80 * float(old.get(k, med_vec[k])) + 0.20 * med_vec[k], 4)
                for k in self.FEATURE_KEYS
            }
        else:
            self.data[slot] = med_vec
        self.data["trigger_count"] = int(self.data.get("trigger_count", 0)) + 1
        self.save()

    def reset_all(self) -> None:
        self.data["clap_template"] = None
        self.data["snap_template"] = None
        self.data["trigger_count"] = 0
        self.data["false_reject_count"] = 0
        self.save()


class HeyJarvisVoiceWake:
    def __init__(self, on_command, threshold: float = 0.35, gain: float = 2.5, logger=log) -> None:
        self.on_command = on_command
        self.threshold = float(threshold)
        self.gain = float(gain)
        self.logger = logger
        self.mode = "off"
        self._oww_det = None
        self._sr_buf: deque[np.ndarray] = deque(maxlen=65)
        self._sr_busy = False
        self._last_wake_ts = 0.0
        self._sr_last_check = 0.0
        self._sr_available = False

    def start(self) -> str:
        try:
            from core.wake_word import WakeWordDetector, is_ready
            if is_ready():
                det = WakeWordDetector(
                    on_detect=lambda: self._trigger("voice", ""),
                    threshold=self.threshold,
                    logger=lambda m: self.logger(f"[HeyJarvis-OWW] {m}"),
                )
                if det.start():
                    self._oww_det = det
                    self.mode = "openwakeword"
                    self.logger(
                        f"Hey Jarvis Voice Wake active (Offline openwakeword, thr={self.threshold:.2f}, gain={self.gain:.1f}x)."
                    )
                    return self.mode
        except Exception as e:
            self.logger(f"openwakeword unavailable, checking SpeechRecognition fallback: {e!r}")

        try:
            import speech_recognition as sr  # noqa: F401
            self._sr_available = True
            self.mode = "speech_recognition"
            self.logger(f"Hey Jarvis Voice Wake active (SpeechRecognition + Full Voice Commands, gain={self.gain:.1f}x).")
            return self.mode
        except Exception:
            self._sr_available = False
            self.mode = "off"
            self.logger("Voice wake inactive (install openwakeword or SpeechRecognition to enable).")
            return self.mode

    def stop(self) -> None:
        if self._oww_det is not None:
            try:
                self._oww_det.stop()
            except Exception:
                pass
            self._oww_det = None
        self._sr_buf.clear()
        self.mode = "off"

    def _trigger(self, cmd: str = "voice", payload: str = "") -> None:
        now = time.monotonic()
        if (now - self._last_wake_ts) < 3.0:
            return
        self._last_wake_ts = now
        try:
            self.on_command(cmd, payload)
        except Exception as e:
            self.logger(f"voice wake callback error: {e!r}")

    def feed(self, mono_block: np.ndarray) -> None:
        if self.mode == "off" or mono_block is None or len(mono_block) == 0:
            return

        if self.mode == "openwakeword" and self._oww_det is not None:
            try:
                pcm16 = (np.clip(mono_block * self.gain, -1.0, 1.0) * 32767.0).astype(np.int16)
                self._oww_det.feed(pcm16)
            except Exception:
                pass
            return

        if self.mode == "speech_recognition" and self._sr_available:
            self._sr_buf.append(np.asarray(mono_block, dtype=np.float32).copy())
            now = time.monotonic()
            rms = float(np.sqrt(np.mean(mono_block * mono_block)) + 1e-7)
            if (not self._sr_busy) and rms > 0.004 and (now - self._sr_last_check) >= 1.0 and len(self._sr_buf) >= 25:
                self._sr_last_check = now
                self._sr_busy = True
                audio_cat = np.concatenate(list(self._sr_buf))
                threading.Thread(target=self._sr_recognize, args=(audio_cat,), daemon=True).start()

    def _sr_recognize(self, audio_f32: np.ndarray) -> None:
        try:
            import speech_recognition as sr
            pcm16 = (np.clip(audio_f32 * self.gain, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()
            audio_data = sr.AudioData(pcm16, RATE, 2)
            rec = sr.Recognizer()
            text = rec.recognize_google(audio_data, language="en-IN").lower().strip()
            parsed = parse_voice_micro_command(text)
            if parsed:
                cmd, payload = parsed
                self.logger(f"Voice command heard: '{text}' -> {cmd}({payload})")
                self._trigger(cmd, payload)
        except Exception:
            pass
        finally:
            self._sr_busy = False


class SupremeClapSnapEngine:
    PRESETS = {
        "low":    {"min_peak": 0.145, "ratio": 7.0, "min_score": 0.66},
        "normal": {"min_peak": 0.090, "ratio": 5.5, "min_score": 0.56},
        "high":   {"min_peak": 0.060, "ratio": 4.5, "min_score": 0.48},
    }

    def __init__(
        self,
        profile: SupremeAcousticProfile | None = None,
        sensitivity: str = "normal",
        triple_enabled: bool = True,
        quad_enabled: bool = True,
        morse_enabled: bool = True,
        learn_mode: str = "",
    ) -> None:
        self.profile = profile
        self.sensitivity = str(sensitivity or "normal").lower()
        p = self.PRESETS.get(self.sensitivity, self.PRESETS["normal"])

        min_p = p["min_peak"]
        if profile:
            for slot in ("clap_template", "snap_template"):
                tpl = profile.data.get(slot)
                if isinstance(tpl, dict) and isinstance(tpl.get("peak"), (int, float)):
                    min_p = min(min_p, max(0.048, float(tpl["peak"]) * 0.52))
        self.min_peak = min_p
        self.ratio = p["ratio"]
        self.min_score = p["min_score"]
        self.triple_enabled = bool(triple_enabled)
        self.quad_enabled = bool(quad_enabled)
        self.morse_enabled = bool(morse_enabled)
        self.learn_mode = learn_mode

        self.trained_samples: list[dict[str, float]] = []
        self.last_reason: str = ""
        self.last_confidence: float = 0.0
        self.last_impulse_type: str = "clap"
        self.last_peak: float = 0.0

        self._floor_rms: float = 0.008
        self._recent_rms: deque[float] = deque(maxlen=4)
        self._hits: list[tuple[float, dict[str, float], float]] = []
        self._last_hit_ts: float = 0.0
        self._pending_decay_check: bool = False
        self._decay_frames: int = 0

        self._min_gap_s: float = 0.15
        self._max_gap_s: float = 0.90
        self._multi_wait_s: float = 0.48

        self._freqs = np.fft.rfftfreq(512, 1.0 / RATE).astype(np.float32)
        self._low_mask = (self._freqs >= 80) & (self._freqs < 800)
        self._mid_mask = (self._freqs >= 800) & (self._freqs < 2500)
        self._high_mask = (self._freqs >= 2500) & (self._freqs <= 7500)
        self._valid_mask = self._freqs >= 80
        self._win = np.hanning(512).astype(np.float32)

    def room_condition(self) -> str:
        if self._floor_rms < 0.012:
            return "Quiet Room"
        if self._floor_rms < 0.028:
            return "Moderate Noise"
        return "Noisy Room (Auto-Calibrated)"

    def reset(self) -> None:
        self._hits.clear()
        self._recent_rms.clear()
        self._last_hit_ts = 0.0
        self._pending_decay_check = False
        self._decay_frames = 0
        self.last_reason = ""

    def _extract_features(self, x: np.ndarray) -> dict[str, float]:
        if x.size != 512:
            buf = np.zeros(512, dtype=np.float32)
            n = min(512, x.size)
            buf[:n] = x[:n]
            x = buf

        peak = float(np.max(np.abs(x)))
        rms = float(np.sqrt(np.mean(x * x)) + 1e-7)
        crest = peak / rms

        xc = x - float(np.mean(x))
        m2 = float(np.mean(xc * xc)) + 1e-12
        m4 = float(np.mean(xc * xc * xc * xc))
        kurtosis = min(60.0, m4 / (m2 * m2))

        abs_x = np.abs(x)
        peak_idx = int(np.argmax(abs_x))
        above_15 = np.where(abs_x[:peak_idx + 1] >= (0.15 * peak))[0]
        rise_samples = max(1, peak_idx - int(above_15[0])) if len(above_15) > 0 else 1
        attack = min(1.0, (peak / rise_samples) * 8.0)

        signs = np.signbit(x)
        zcr = float(np.mean(signs[1:] != signs[:-1]))

        mag = np.abs(np.fft.rfft(xc * self._win)) + 1e-8
        v_mag = mag[self._valid_mask]
        v_freqs = self._freqs[self._valid_mask]
        mag_sum = float(np.sum(v_mag))

        centroid_khz = float(np.sum(v_freqs * v_mag) / mag_sum) / 1000.0
        geo_mean = float(np.exp(np.mean(np.log(v_mag))))
        flatness = geo_mean / (float(np.mean(v_mag)) + 1e-8)

        lo = float(np.sum(mag[self._low_mask]))
        mid = float(np.sum(mag[self._mid_mask]))
        hi = float(np.sum(mag[self._high_mask]))
        tot = lo + mid + hi + 1e-7
        hf_ratio = (0.4 * mid + hi) / tot

        return {
            "peak": peak, "rms": rms, "crest": crest, "kurtosis": kurtosis,
            "attack": attack, "zcr": zcr, "centroid_khz": centroid_khz,
            "flatness": flatness, "hf_ratio": hf_ratio,
        }

    def _template_similarity(self, f: dict[str, float], tpl: dict[str, float]) -> float:
        scales = {"crest": 2.5, "kurtosis": 15.0, "centroid_khz": 2.0, "flatness": 0.25, "hf_ratio": 0.45}
        diffs = [abs(float(f[k]) - float(tpl[k])) / sc for k, sc in scales.items() if k in tpl and k in f]
        if not diffs:
            return 0.0
        dist = sum(diffs) / len(diffs)
        return max(-0.08, min(0.14, 0.14 - 0.12 * dist))

    def _score_impulse(self, f: dict[str, float]) -> tuple[float, str]:
        s_hf = min(1.0, max(0.0, (f["hf_ratio"] - 0.22) / 0.45))
        s_crest = min(1.0, max(0.0, (f["crest"] - 2.2) / 2.2))
        s_kurt = min(1.0, max(0.0, (f["kurtosis"] - 5.0) / 18.0))
        s_cent = min(1.0, max(0.0, (f["centroid_khz"] - 1.0) / 2.2))
        s_flat = min(1.0, max(0.0, (f["flatness"] - 0.04) / 0.25))
        s_att = min(1.0, max(0.0, f["attack"]))

        score = 0.26 * s_hf + 0.22 * s_crest + 0.18 * s_kurt + 0.14 * s_cent + 0.10 * s_flat + 0.10 * s_att
        imp_type = "chutki" if f["centroid_khz"] >= 2.6 else "clap"
        if self.profile:
            best_bonus = 0.0
            for slot, label in (("clap_template", "clap"), ("snap_template", "chutki")):
                tpl = self.profile.data.get(slot)
                if isinstance(tpl, dict):
                    b = self._template_similarity(f, tpl)
                    if b > best_bonus:
                        best_bonus = b
                        imp_type = label
            score = min(1.0, max(0.0, score + best_bonus))
        return round(score, 3), imp_type

    def _classify_rhythm(self) -> str | None:
        n = len(self._hits)
        if n < 3:
            return "double" if n == 2 else None
        gaps = [self._hits[i][0] - self._hits[i - 1][0] for i in range(1, n)]
        if n == 3 and self.morse_enabled:
            if gaps[0] <= 0.34 and gaps[1] >= max(0.35, gaps[0] * 1.70):
                return "morse"
        mean_g = sum(gaps) / len(gaps)
        if mean_g <= 0.05:
            return None
        if all(abs(g - mean_g) / mean_g <= 0.65 for g in gaps):
            return "quad" if n >= 4 else "triple"
        return None

    def _evaluate_gesture(self, now: float) -> str | None:
        if not self._hits:
            return None
        while self._hits and (now - self._hits[0][0]) > (self._max_gap_s * 2.4):
            self._hits.pop(0)

        n = len(self._hits)
        if n >= 4 and self.quad_enabled:
            r_kind = self._classify_rhythm()
            feats = [h[1] for h in self._hits]
            avg_conf = sum(h[2] for h in self._hits) / n
            self.reset()
            self.last_confidence = round(avg_conf, 2)
            if r_kind == "quad":
                if self.profile:
                    self.profile.update_template(feats, "auto")
                self.last_reason = f"QUAD STEALTH ({avg_conf*100:.0f}%)"
                return "quad"
            self.last_reason = "rejected irregular 4-hit noise"
            return None

        if n == 3 and (self.triple_enabled or self.morse_enabled):
            elapsed = now - self._hits[-1][0]
            if (not self.quad_enabled) or (elapsed >= self._multi_wait_s):
                r_kind = self._classify_rhythm()
                feats = [h[1] for h in self._hits]
                avg_conf = sum(h[2] for h in self._hits) / n
                self.reset()
                self.last_confidence = round(avg_conf, 2)
                if r_kind in ("triple", "morse"):
                    if self.profile:
                        self.profile.update_template(feats, "auto")
                    self.last_reason = f"{r_kind.upper()} ({avg_conf*100:.0f}%)"
                    return r_kind
                self.last_reason = "rejected erratic rhythm"
                return None

        if n == 2:
            elapsed = now - self._hits[-1][0]
            if (not self.triple_enabled and not self.quad_enabled and not self.morse_enabled) or (elapsed >= self._multi_wait_s):
                feats = [h[1] for h in self._hits]
                avg_conf = sum(h[2] for h in self._hits) / n
                self.reset()
                self.last_confidence = round(avg_conf, 2)
                if self.profile:
                    self.profile.update_template(feats, "auto")
                self.last_reason = f"DOUBLE ({avg_conf*100:.0f}%) -> Launching JARVIS!"
                return "double"

        return None

    def feed(self, mono_block: np.ndarray, now_ts: float | None = None) -> str | None:
        if mono_block is None or len(mono_block) == 0:
            return None

        now = time.monotonic() if now_ts is None else float(now_ts)
        x = np.asarray(mono_block, dtype=np.float32)
        peak = float(np.max(np.abs(x)))
        rms = float(np.sqrt(np.mean(x * x)) + 1e-7)
        self.last_peak = peak

        matured = self._evaluate_gesture(now)
        if matured is not None:
            return matured

        if self._pending_decay_check:
            self._decay_frames += 1
            if rms > max(self._floor_rms * 3.4, 0.034) and self._decay_frames >= 3:
                if self._hits:
                    self._hits.pop()
                self._pending_decay_check = False
                self._decay_frames = 0
                if self.profile:
                    self.profile.data["false_reject_count"] = int(self.profile.data.get("false_reject_count", 0)) + 1
                self.last_reason = "blocked sustained speech/video"
            elif rms <= max(self._floor_rms * 2.5, 0.024) or self._decay_frames >= 4:
                self._pending_decay_check = False
                self._decay_frames = 0

        pre_rms = max(self._recent_rms) if self._recent_rms else self._floor_rms
        self._recent_rms.append(rms)

        if peak < max(self._floor_rms * 2.5, self.min_peak * 0.68):
            self._floor_rms = 0.95 * self._floor_rms + 0.05 * rms
            self._floor_rms = max(0.002, min(self._floor_rms, 0.055))
            return None

        if (now - self._last_hit_ts) < self._min_gap_s:
            return None

        if peak < self.min_peak or peak < (self._floor_rms * self.ratio):
            return None

        if pre_rms > max(self._floor_rms * 3.0, peak * 0.26):
            return None

        feats = self._extract_features(x)
        conf, imp_type = self._score_impulse(feats)
        if conf < self.min_score:
            return None

        self._last_hit_ts = now
        self.last_impulse_type = imp_type

        if self.learn_mode:
            self.trained_samples.append(feats)
            self.last_reason = f"trained {self.learn_mode} #{len(self.trained_samples)} (conf={conf*100:.0f}%)"
            return None

        if self._hits and (now - self._hits[-1][0]) > self._max_gap_s:
            self._hits.clear()

        self._hits.append((now, feats, conf))
        self._pending_decay_check = True
        self._decay_frames = 0
        self.last_reason = f"{imp_type} #{len(self._hits)} (conf={conf*100:.0f}%)"
        return self._evaluate_gesture(now)


def execute_smart_gesture_action(action: str) -> str:
    act = str(action or "media_play_pause").strip().lower()
    if sys.platform != "win32":
        return "Windows-only action"
    try:
        user32 = ctypes.windll.user32
        KEYEVENTF_KEYUP = 0x0002
        vk_map = {
            "media_play_pause": (0xB3, "Media Play / Pause"),
            "mute_toggle":      (0xAD, "System Mute Toggled"),
            "vol_up":           (0xAF, "Volume Up"),
            "vol_down":         (0xAE, "Volume Down"),
            "media_next":       (0xB0, "Next Track"),
            "media_prev":       (0xB1, "Previous Track"),
        }
        if act in vk_map:
            vk, label = vk_map[act]
            reps = 4 if act in ("vol_up", "vol_down") else 1
            for _ in range(reps):
                user32.keybd_event(vk, 0, 0, 0)
                user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
            return label
        if act == "lock_screen":
            user32.LockWorkStation()
            return "PC Screen Locked"
        if act == "quad_stealth":
            user32.keybd_event(0xAD, 0, 0, 0)
            user32.keybd_event(0xAD, 0, KEYEVENTF_KEYUP, 0)
            user32.LockWorkStation()
            return "Stealth Lock: Muted & Locked"
    except Exception as e:
        return f"Action failed: {e}"
    return "No action"


def python_exe() -> str:
    exe = Path(sys.executable)
    if sys.platform == "win32":
        w = exe.with_name("pythonw.exe")
        if w.exists():
            return str(w)
    return str(exe)


def _no_window() -> dict:
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}


def jarvis_running(exclude=()) -> bool:
    import psutil
    main_py = os.path.normcase(str(ROOT / "main.py"))
    root_dir = os.path.normcase(str(ROOT))
    for p in psutil.process_iter(["name"]):
        try:
            if p.pid in exclude or not (p.info.get("name") or "").lower().startswith("python"):
                continue
            cmd = [os.path.normcase(str(c)) for c in p.cmdline()]
            if main_py in cmd:
                return True
            if any(c.endswith("main.py") for c in cmd) and os.path.normcase(p.cwd()) == root_dir:
                return True
        except Exception:
            continue
    return False


class Autostart:
    @classmethod
    def enabled(cls) -> bool:
        if sys.platform != "win32":
            return False
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
                winreg.QueryValueEx(k, _APP_ID)
                return True
        except Exception:
            return False

    @classmethod
    def set(cls, on: bool) -> None:
        if sys.platform != "win32":
            return
        import winreg
        script = str(ROOT / "clap_launcher.pyw")
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                            winreg.KEY_ALL_ACCESS) as k:
            if on:
                winreg.SetValueEx(k, _APP_ID, 0, winreg.REG_SZ, f'"{python_exe()}" "{script}"')
            else:
                try:
                    winreg.DeleteValue(k, _APP_ID)
                except FileNotFoundError:
                    pass


def open_file(path: Path) -> None:
    try:
        if sys.platform == "win32":
            os.startfile(str(path))  # type: ignore[attr-defined]
    except Exception as e:
        log(f"could not open {path.name}: {e!r}")


def main() -> int:
    from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
    from PyQt6.QtGui import QAction, QActionGroup, QFont, QIcon
    from PyQt6.QtNetwork import QLocalServer
    from PyQt6.QtWidgets import QApplication, QLabel, QMenu, QSystemTrayIcon, QWidget

    from core import clap_ipc

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("JARVIS SUPREME OMEGA v13")

    if "--replace" in sys.argv:
        clap_ipc.ask("quit")
        time.sleep(0.5)
    elif clap_ipc.ask("show") is not None:
        log("already running - told it to show itself; this copy exits")
        return 0

    server = QLocalServer()
    QLocalServer.removeServer(clap_ipc.server_name())
    if not server.listen(clap_ipc.server_name()):
        log(f"control channel warning: {server.errorString()}")

    import sounddevice as sd
    from memory.config_manager import (get_clap_launcher, get_input_device,
                                       save_clap_launcher)

    settings = get_clap_launcher()
    if settings.get("sensitivity") not in ("low", "normal", "high"):
        settings["sensitivity"] = "normal"

    profile = SupremeAcousticProfile()
    guardian = ProactiveSystemGuardian()
    focus = FocusPomodoroEngine()

    class StarkHudPill(QWidget):
        def __init__(self) -> None:
            super().__init__()
            self.setWindowFlags(
                Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
                | Qt.WindowType.Tool
                | Qt.WindowType.WindowTransparentForInput
                | Qt.WindowType.WindowDoesNotAcceptFocus
            )
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
            self.lbl = QLabel(self)
            self.lbl.setFont(QFont("Consolas", 10, QFont.Weight.Bold))
            self.lbl.setStyleSheet(
                "background-color: rgba(10, 18, 30, 235);"
                "color: #00F0FF;"
                "border: 1px solid #00D8FF;"
                "border-radius: 12px;"
                "padding: 7px 14px;"
            )
            self._hide_timer = QTimer(self)
            self._hide_timer.setSingleShot(True)
            self._hide_timer.timeout.connect(self.hide)

        def flash(self, text: str, ms: int = 2300) -> None:
            if not profile.data.get("hud_pill_enabled", True):
                return
            self.lbl.setText(f"◈ {text}")
            self.lbl.adjustSize()
            self.resize(self.lbl.size())
            screen = QApplication.primaryScreen()
            if screen:
                geo = screen.availableGeometry()
                self.move(geo.right() - self.width() - 22, geo.bottom() - self.height() - 22)
            self.show()
            self._hide_timer.start(ms)

    hud_pill = StarkHudPill()

    class Bridge(QObject):
        gesture = pyqtSignal(str, str)
        heard = pyqtSignal(str)
        running = pyqtSignal(bool)
    bridge = Bridge()

    state = {"stream": None, "paused": False, "child": None, "launched_at": 0.0,
             "standby": None, "standby_at": 0.0, "standby_fails": 0, "running": False,
             "closed_at": 0.0, "learning": None}

    def _make_voice_wake() -> HeyJarvisVoiceWake:
        return HeyJarvisVoiceWake(
            on_command=lambda cmd, payload="": bridge.gesture.emit(cmd, payload),
            threshold=float(profile.data.get("voice_threshold", 0.35)),
            gain=float(profile.data.get("voice_gain", 2.5)),
            logger=log,
        )

    voice_box = {"vw": _make_voice_wake()}

    def _sync_voice_wake() -> None:
        voice_box["vw"].stop()
        voice_box["vw"] = _make_voice_wake()
        if profile.data.get("voice_wake_enabled", True):
            voice_box["vw"].start()

    def make_detector():
        return SupremeClapSnapEngine(
            profile=profile,
            sensitivity=settings.get("sensitivity", "normal"),
            triple_enabled=(profile.data.get("triple_action", "media_play_pause") != "disabled"),
            quad_enabled=bool(profile.data.get("quad_stealth_enabled", True)),
            morse_enabled=bool(profile.data.get("morse_vitals_enabled", True)),
        )

    detector = {"d": make_detector()}

    icon_path = next((p for p in (ROOT / "config" / "jarvis.ico", ROOT / "config" / "jarvis.png")
                      if p.exists()), None)
    base_icon = (QIcon(str(icon_path)) if icon_path
                 else app.style().standardIcon(app.style().StandardPixmap.SP_MediaPlay))
    dim_icon = QIcon(base_icon.pixmap(64, 64, QIcon.Mode.Disabled))
    tray = QSystemTrayIcon(base_icon)

    def notify(text: str, ms: int = 2400, critical: bool = False) -> None:
        tray.showMessage("JARVIS OMEGA v13", text,
                         QSystemTrayIcon.MessageIcon.Critical if critical
                         else QSystemTrayIcon.MessageIcon.Information, ms)

    def _chime(kind: str) -> None:
        if profile.data.get("chime_enabled", True):
            play_chime(kind, night_stealth=bool(profile.data.get("night_stealth_enabled", True)))

    def status_text() -> str:
        d = detector["d"]
        vw = voice_box["vw"]
        ftag = f" | Focus {focus.remaining_text()}" if focus.active else ""
        if state["learning"] is not None:
            return f"Training {state['learning'].learn_mode.upper()} Template (5x)..."
        if state["paused"]:
            return f"Paused{ftag}"
        if state["running"]:
            return f"JARVIS Online (Mic Handed Over){ftag}"
        if state["stream"] is None:
            return f"Microphone Unavailable{ftag}"
        rej = int(profile.data.get("false_reject_count", 0))
        trig = int(profile.data.get("trigger_count", 0))
        vtag = f" + HeyJarvis({vw.mode})" if vw.mode != "off" else ""
        return f"v13 OMEGA{vtag}: {d.room_condition()} | Hits:{trig} Blk:{rej}{ftag}"

    a_status = QAction("")
    a_status.setEnabled(False)

    def refresh() -> None:
        text = status_text()
        a_status.setText(("●  " if state["stream"] is not None else "○  ") + text)
        tray.setIcon(base_icon if state["stream"] is not None else dim_icon)
        tray.setToolTip(
            f"JARVIS SUPREME OMEGA (v13)\n{text}\n"
            "'Hey Jarvis' or 2x Clap/Chutki = Start JARVIS | 3x = Action | 4x = Stealth"
        )

    shown = {"reason": ""}

    def callback(indata, frames, time_info, status):
        try:
            mono = indata[:, 0]
            d = detector["d"]
            gest = d.feed(mono)
            if gest is None:
                voice_box["vw"].feed(mono)
            reason = d.last_reason
            if reason and reason != shown["reason"]:
                shown["reason"] = reason
                log(f"heard: {reason}")
                bridge.heard.emit(reason)
            if gest:
                shown["reason"] = ""
                d.last_reason = ""
                bridge.gesture.emit(gest, "")
        except Exception as e:
            log(f"detector error: {e!r}")

    def find_input_device():
        name = ""
        try:
            name = get_input_device()
            if name:
                devices = list(sd.query_devices())
                for test in (lambda d: d["name"] == name,
                             lambda d: d["name"].startswith(name[:24]) or name.startswith(d["name"][:24])):
                    for i, d in enumerate(devices):
                        if d["max_input_channels"] > 0 and test(d):
                            return i, name
        except Exception:
            pass
        return None, name

    def open_mic() -> None:
        if state["stream"] is not None or state["paused"] or state["running"]:
            refresh()
            return
        device, name = find_input_device()
        try:
            s = sd.InputStream(samplerate=RATE, channels=1, dtype="float32",
                               blocksize=512, device=device, callback=callback)
            s.start()
            state["stream"] = s
            detector["d"].reset()
            _sync_voice_wake()
            log(f"SUPREME OMEGA v13 listening (sens={settings.get('sensitivity')}, voice={voice_box['vw'].mode})")
        except Exception as e:
            log(f"could not open mic: {e!r}")
        refresh()

    def close_mic(reason: str) -> None:
        voice_box["vw"].stop()
        s, state["stream"] = state["stream"], None
        if s is not None:
            try:
                s.stop()
                s.close()
            except Exception:
                pass
            log(f"mic released: {reason}")
        refresh()

    def _env(standby: bool, win_ctx: dict[str, str] | None = None, gesture: str = "double") -> dict:
        ctx = win_ctx or get_active_window_context()
        env = dict(
            os.environ,
            JARVIS_WELCOME="1" if settings.get("greet", True) else "0",
            JARVIS_ACTIVE_MODE=ctx.get("mode", "general"),
            JARVIS_ACTIVE_WINDOW=ctx.get("title", ""),
            JARVIS_CLAP_GESTURE=gesture,
            PYTHONIOENCODING="utf-8",
            PYTHONUNBUFFERED="1",
        )
        env.pop("JARVIS_STANDBY", None)
        if standby:
            env["JARVIS_STANDBY"] = "1"
        return env

    def _out(source: str):
        out = open(LOG_DIR / "jarvis.log", "a", encoding="utf-8")
        out.write(f"\n===== {source} at {time.ctime()} =====\n")
        out.flush()
        return out

    def standby_alive() -> bool:
        sb = state["standby"]
        return sb is not None and sb.poll() is None

    def ensure_standby() -> None:
        if (not settings.get("preload", True) or standby_alive() or state["running"]
                or state["standby_fails"] >= 3):
            return
        sb = state["standby"]
        if sb is not None and time.monotonic() - state["standby_at"] < 30:
            state["standby_fails"] += 1
            if state["standby_fails"] >= 3:
                return
        try:
            out = _out("standby copy started")
            state["standby"] = subprocess.Popen(
                [python_exe(), str(ROOT / "main.py")], cwd=str(ROOT), env=_env(True),
                stdin=subprocess.PIPE, stdout=out, stderr=subprocess.STDOUT, **_no_window())
            out.close()
            state["standby_at"] = time.monotonic()
            log(f"standby ready (clipboard-safe), pid {state['standby'].pid}")
        except Exception as e:
            state["standby"] = None
            log(f"standby error: {e!r}")

    def stop_standby() -> None:
        sb, state["standby"] = state["standby"], None
        if sb is not None and sb.poll() is None:
            try:
                sb.stdin.close()
                sb.wait(3)
            except Exception:
                try:
                    sb.kill()
                except Exception:
                    pass

    def launch(source: str, gesture: str = "double") -> None:
        if time.monotonic() - state["launched_at"] < 5.0:
            return
        wake_display_and_focus()
        if state["running"]:
            hud_pill.flash("JARVIS Already Online", 1600)
            return
        win_ctx = get_active_window_context()
        close_mic("starting JARVIS")
        if standby_alive():
            try:
                sb = state["standby"]
                sb.stdin.write(b"go\n")
                sb.stdin.flush()
                state["child"], state["standby"] = sb, None
                state["launched_at"] = time.monotonic()
                state["running"] = True
                log(f"JARVIS started from standby ({source}, ctx={win_ctx['mode']}), pid {sb.pid}")
                refresh()
                QTimer.singleShot(4000, check_started)
                return
            except Exception:
                stop_standby()
        try:
            out = _out(f"started by {source}")
            state["child"] = subprocess.Popen(
                [python_exe(), str(ROOT / "main.py")], cwd=str(ROOT),
                env=_env(False, win_ctx=win_ctx, gesture=gesture),
                stdout=out, stderr=subprocess.STDOUT, **_no_window())
            out.close()
            state["launched_at"] = time.monotonic()
            state["running"] = True
            log(f"JARVIS started ({source}, ctx={win_ctx['mode']}), pid {state['child'].pid}")
            refresh()
            QTimer.singleShot(4000, check_started)
        except Exception as e:
            log(f"could not start JARVIS: {e!r}")
            notify(f"Could not start JARVIS: {e}", 4000, critical=True)
            open_mic()

    def check_started() -> None:
        child = state["child"]
        if child is not None and child.poll() is not None:
            log(f"JARVIS exited during start-up (code {child.returncode})")
            state.update(child=None, running=False, launched_at=0.0)
            open_mic()
            ensure_standby()

    def on_gesture(gest: str, payload: str = "") -> None:
        conf_pct = int(max(0.5, detector["d"].last_confidence) * 100)
        _chime("voice" if gest.startswith("voice") else gest)

        if gest == "voice":
            ctx = get_active_window_context()
            log(f"voice wake ('Hey Jarvis') -> opening JARVIS screen (ctx={ctx['mode']})")
            hud_pill.flash("HEY JARVIS DETECTED — OPENING SCREEN", 2200)
            launch("Hey Jarvis voice wake", gesture="voice_wake")
            return

        if gest == "voice_open":
            res = launch_quick_app(payload)
            hud_pill.flash(res, 2200)
            log(f"voice_open({payload}) -> {res}")
            return

        if gest == "voice_search":
            q = urllib.parse.quote_plus(payload)
            webbrowser.open(f"https://www.google.com/search?q={q}")
            hud_pill.flash(f"SEARCHING: {payload.upper()[:30]}", 2200)
            return

        if gest == "voice_screenshot":
            res = take_quick_screenshot()
            hud_pill.flash(res, 2600)
            log(res)
            return

        if gest == "voice_time":
            hud_pill.flash(time.strftime("%I:%M %p  |  %a, %d %b %Y"), 3000)
            return

        direct_map = {
            "voice_lock": "lock_screen",
            "voice_mute": "mute_toggle",
            "voice_media": "media_play_pause",
            "voice_vol_up": "vol_up",
            "voice_vol_down": "vol_down",
            "voice_next": "media_next",
            "voice_prev": "media_prev",
        }
        if gest in direct_map:
            res = execute_smart_gesture_action(direct_map[gest])
            hud_pill.flash(f"VOICE: {res.upper()}", 2000)
            return

        if gest in ("morse", "voice_vitals"):
            v = get_system_vitals()
            msg = f"VITALS: CPU {v['cpu']} | RAM {v['ram']} | BAT {v['battery']}"
            log(f"{gest} -> {msg}")
            hud_pill.flash(msg, 3400)
            refresh()
            return

        if gest == "quad":
            res = execute_smart_gesture_action("quad_stealth")
            log(f"quad stealth ({conf_pct}%) -> {res}")
            hud_pill.flash(f"4x STEALTH LOCK ({conf_pct}%)", 2000)
            refresh()
            return

        if gest == "triple":
            act = profile.data.get("triple_action", "media_play_pause")
            if act == "study_mode":
                hud_pill.flash(f"3x JEE STUDY MODE ({conf_pct}%)", 2000)
                launch("triple clap study mode", gesture="triple_study")
                return
            res = execute_smart_gesture_action(act)
            log(f"triple gesture ({conf_pct}%) -> {res}")
            hud_pill.flash(f"3x {res.upper()} ({conf_pct}%)", 2000)
            refresh()
            return

        ctx = get_active_window_context()
        log(f"double gesture ({conf_pct}%) -> launching JARVIS (context={ctx['mode']})")
        hud_pill.flash(f"JARVIS IGNITION ({conf_pct}% | {ctx['mode'].upper()})", 2000)
        launch("supreme double clap/snap", gesture="double")

    def on_heard(reason: str) -> None:
        if settings.get("notify_heard") and state["learning"] is None:
            hud_pill.flash(reason, 1100)

    bridge.gesture.connect(on_gesture)
    bridge.heard.connect(on_heard)

    tick_count = {"n": 0}

    def guardian_tick() -> None:
        tick_count["n"] += 1
        done = focus.check_done()
        if done:
            _chime("focus_done")
            hud_pill.flash(done, 4500)
            notify(done, 4500)
            log(f"focus: {done}")
            refresh()

        if profile.data.get("guardian_enabled", True):
            # Check internet every 2nd tick (30s) in a tiny non-blocking check
            online = check_internet_online(1.0) if (tick_count["n"] % 2 == 0) else None
            alert = guardian.check(get_system_vitals(), online=online)
            if alert:
                _chime("alert")
                hud_pill.flash(f"GUARDIAN: {alert}", 4000)
                log(f"guardian: {alert}")

    guardian_timer = QTimer()
    guardian_timer.timeout.connect(guardian_tick)
    guardian_timer.start(15000)

    busy = {"checking": False}

    def poll() -> None:
        if busy["checking"]:
            return
        busy["checking"] = True
        sb = state["standby"]
        exclude = {sb.pid} if sb is not None else set()

        def work():
            try:
                running = jarvis_running(exclude)
            except Exception:
                running = False
            bridge.running.emit(running)

        threading.Thread(target=work, daemon=True).start()

    def apply(running: bool) -> None:
        busy["checking"] = False
        was = state["running"]
        if running:
            state["running"] = True
            if state["stream"] is not None:
                close_mic("JARVIS is running")
            refresh()
            return
        if time.monotonic() - state["launched_at"] < 10.0:
            return
        state["running"] = False
        child = state["child"]
        if (was or (child is not None and child.poll() is not None)) and not state["closed_at"]:
            state["closed_at"] = time.monotonic()
            state["child"] = None
            ensure_standby()
        if time.monotonic() - (state["closed_at"] or 0.0) >= _REARM_S:
            state["closed_at"] = 0.0
            open_mic()
            ensure_standby()
        refresh()

    bridge.running.connect(apply)
    timer = QTimer()
    timer.timeout.connect(poll)
    timer.start(2000)

    def start_training(kind: str) -> None:
        if state["running"] or state["paused"] or state["stream"] is None:
            notify("Close JARVIS and un-pause first.", 3500)
            return
        state["learning"] = SupremeClapSnapEngine(profile=profile, sensitivity="high", learn_mode=kind)
        detector["d"] = state["learning"]
        refresh()
        label = "HAND CLAP" if kind == "clap" else "FINGER SNAP (CHUTKI)"
        hud_pill.flash(f"TRAINING {label}: Perform 5 times (1s apart)", 5500)
        QTimer.singleShot(9500, lambda: finish_training(kind))

    def finish_training(kind: str) -> None:
        d, state["learning"] = state["learning"], None
        if d and len(d.trained_samples) >= 3:
            profile.update_template(d.trained_samples, kind=kind)
            hud_pill.flash(f"{kind.upper()} TEMPLATE SAVED ({len(d.trained_samples)} samples)", 2600)
        else:
            hud_pill.flash("Training incomplete — try again closer to mic", 2600)
        detector["d"] = make_detector()
        refresh()

    def test_mic_level() -> None:
        if state["stream"] is None:
            hud_pill.flash("MIC INACTIVE (JARVIS Running or Paused)", 2200)
            return
        pk = int(min(1.0, detector["d"].last_peak) * 100)
        bars = "█" * max(1, pk // 10) + "░" * (10 - max(1, pk // 10))
        hud_pill.flash(f"MIC LEVEL [{bars}] {pk}% | Voice: {voice_box['vw'].mode}", 2600)

    def forget() -> None:
        profile.reset_all()
        detector["d"] = make_detector()
        hud_pill.flash("Acoustic Templates Reset", 2200)
        refresh()

    def on_connection() -> None:
        sock = server.nextPendingConnection()
        if sock is None:
            return

        def answer():
            line = bytes(sock.readAll()).decode("utf-8", "replace").strip().lower()
            if line == "status":
                reply = json.dumps({
                    "listening": state["stream"] is not None,
                    "paused": state["paused"],
                    "jarvis": state["running"],
                    "preloaded": standby_alive(),
                    "voice_mode": voice_box["vw"].mode,
                    "focus": focus.remaining_text() if focus.active else "",
                    "text": status_text(),
                })
            elif line == "show":
                hud_pill.flash(status_text(), 3000)
                reply = "ok"
            elif line == "quit":
                QTimer.singleShot(200, app.quit)
                reply = "ok"
            elif line == "ping":
                reply = "pong"
            else:
                reply = "?"
            sock.write((reply + "\n").encode("utf-8"))
            sock.flush()
            sock.disconnectFromServer()

        sock.readyRead.connect(answer)

    server.newConnection.connect(on_connection)

    menu = QMenu()
    menu.addAction(a_status)
    menu.addSeparator()
    menu.addAction("Start JARVIS now").triggered.connect(lambda: launch("tray menu"))
    menu.addAction("Quick Screenshot").triggered.connect(lambda: hud_pill.flash(take_quick_screenshot(), 2500))
    menu.addAction("Test Mic Level").triggered.connect(test_mic_level)

    m_focus = menu.addMenu("Deep Focus / JEE Pomodoro")
    m_focus.addAction("Start 25 min Focus").triggered.connect(
        lambda: (hud_pill.flash(focus.start(25, "JEE FOCUS"), 2500), refresh()))
    m_focus.addAction("Start 50 min Deep Work").triggered.connect(
        lambda: (hud_pill.flash(focus.start(50, "DEEP WORK"), 2500), refresh()))
    m_focus.addAction("Stop Focus Timer").triggered.connect(
        lambda: (hud_pill.flash(focus.stop(), 2000), refresh()))

    a_pause = menu.addAction("Pause listening")
    a_pause.setCheckable(True)
    a_pause.toggled.connect(lambda on: (state.update({"paused": on}), close_mic("paused") if on else open_mic()))

    a_voice = menu.addAction("Voice Wake 'Hey Jarvis' (Auto-Open Screen)")
    a_voice.setCheckable(True)
    a_voice.setChecked(bool(profile.data.get("voice_wake_enabled", True)))
    a_voice.toggled.connect(lambda on: (profile.data.update({"voice_wake_enabled": on}), profile.save(),
                                        _sync_voice_wake(), refresh()))

    m_vsens = menu.addMenu("'Hey Jarvis' Voice Sensitivity")
    g_vsens = QActionGroup(m_vsens)
    cur_thr = float(profile.data.get("voice_threshold", 0.35))
    for thr_val, thr_label in (
        (0.25, "High Sensitivity (Soft Voice / Far Mic)"),
        (0.35, "Balanced (Recommended Default)"),
        (0.50, "Strict (Noisy Room)"),
    ):
        a = m_vsens.addAction(thr_label)
        a.setCheckable(True)
        a.setChecked(abs(cur_thr - thr_val) < 0.03)
        g_vsens.addAction(a)
        a.triggered.connect(lambda _c=False, v=thr_val: (profile.data.update({"voice_threshold": v}), profile.save(),
                                                         _sync_voice_wake(), refresh()))

    a_guard = menu.addAction("Proactive Guardian (Wi-Fi / Battery / RAM / CPU)")
    a_guard.setCheckable(True)
    a_guard.setChecked(bool(profile.data.get("guardian_enabled", True)))
    a_guard.toggled.connect(lambda on: (profile.data.update({"guardian_enabled": on}), profile.save()))

    a_night = menu.addAction("Smart Night-Stealth (Silent Chimes 23:30–06:00)")
    a_night.setCheckable(True)
    a_night.setChecked(bool(profile.data.get("night_stealth_enabled", True)))
    a_night.toggled.connect(lambda on: (profile.data.update({"night_stealth_enabled": on}), profile.save()))

    m_triple = menu.addMenu("Triple Gesture Action (3x Clap/Chutki)")
    g_triple = QActionGroup(m_triple)
    for act_key, act_label in (
        ("media_play_pause", "Play / Pause Media (YouTube / Music)"),
        ("study_mode",       "Launch JARVIS in JEE Study Mode"),
        ("mute_toggle",      "Mute / Unmute System Volume"),
        ("lock_screen",      "Lock PC Screen"),
        ("disabled",         "Disabled"),
    ):
        a = m_triple.addAction(act_label)
        a.setCheckable(True)
        a.setChecked(profile.data.get("triple_action", "media_play_pause") == act_key)
        g_triple.addAction(a)
        a.triggered.connect(lambda _c=False, k=act_key: (profile.data.update({"triple_action": k}), profile.save(),
                                                         detector.update({"d": make_detector()}), refresh()))

    a_quad = menu.addAction("Quad Stealth Lock (4x -> Mute + Lock)")
    a_quad.setCheckable(True)
    a_quad.setChecked(bool(profile.data.get("quad_stealth_enabled", True)))
    a_quad.toggled.connect(lambda on: (profile.data.update({"quad_stealth_enabled": on}), profile.save(),
                                       detector.update({"d": make_detector()}), refresh()))

    a_morse = menu.addAction("Morse Vitals Brief (.. - -> CPU/RAM/Battery HUD)")
    a_morse.setCheckable(True)
    a_morse.setChecked(bool(profile.data.get("morse_vitals_enabled", True)))
    a_morse.toggled.connect(lambda on: (profile.data.update({"morse_vitals_enabled": on}), profile.save(),
                                        detector.update({"d": make_detector()}), refresh()))

    m_sens = menu.addMenu("Clap / Chutki Sensitivity")
    g_sens = QActionGroup(m_sens)
    for key, label in (
        ("low",    "Low (Loud Claps Only)"),
        ("normal", "Normal (Zero-False-Trigger Default)"),
        ("high",   "High (Softer Chutki)"),
    ):
        a = m_sens.addAction(label)
        a.setCheckable(True)
        a.setChecked(settings.get("sensitivity", "normal") == key)
        g_sens.addAction(a)
        a.triggered.connect(lambda _c=False, key=key: set_setting("sensitivity", key))

    menu.addSeparator()
    menu.addAction("Train Template A: Hand Clap (5x)...").triggered.connect(lambda: start_training("clap"))
    menu.addAction("Train Template B: Finger Snap / Chutki (5x)...").triggered.connect(lambda: start_training("snap"))
    menu.addAction("Reset Acoustic Templates").triggered.connect(forget)

    a_hud = menu.addAction("Floating Stark HUD Telemetry Pill")
    a_hud.setCheckable(True)
    a_hud.setChecked(bool(profile.data.get("hud_pill_enabled", True)))
    a_hud.toggled.connect(lambda on: (profile.data.update({"hud_pill_enabled": on}), profile.save()))

    a_chime = menu.addAction("Audio Confirmation Chime")
    a_chime.setCheckable(True)
    a_chime.setChecked(bool(profile.data.get("chime_enabled", True)))
    a_chime.toggled.connect(lambda on: (profile.data.update({"chime_enabled": on}), profile.save()))

    a_notify = menu.addAction("Live Impulse Debug HUD")
    a_notify.setCheckable(True)
    a_notify.setChecked(settings.get("notify_heard", False))
    a_notify.toggled.connect(lambda on: set_setting("notify_heard", on))
    menu.addSeparator()

    a_preload = menu.addAction("Instant start (Clipboard-Safe)")
    a_preload.setCheckable(True)
    a_preload.setChecked(settings.get("preload", True))
    a_preload.toggled.connect(lambda on: set_setting("preload", on))

    a_greet = menu.addAction("Greet me when it starts")
    a_greet.setCheckable(True)
    a_greet.setChecked(settings.get("greet", True))
    a_greet.toggled.connect(lambda on: set_setting("greet", on))

    a_auto = menu.addAction("Start when I log in")
    a_auto.setCheckable(True)
    a_auto.setChecked(Autostart.enabled())
    a_auto.toggled.connect(lambda on: Autostart.set(on))

    menu.addAction("Open the log").triggered.connect(lambda: open_file(_LOG))
    menu.addSeparator()
    menu.addAction("Quit").triggered.connect(app.quit)
    tray.setContextMenu(menu)
    tray.activated.connect(
        lambda reason: launch("tray double-click")
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick else None)

    def set_setting(key: str, value) -> None:
        settings[key] = value
        try:
            save_clap_launcher(**{key: value})
        except Exception:
            pass
        if key == "sensitivity" and state["learning"] is None:
            detector["d"] = make_detector()
        if key in ("preload", "greet"):
            stop_standby()
            state["standby_fails"] = 0
            ensure_standby()
        refresh()

    app.aboutToQuit.connect(stop_standby)
    tray.show()

    state["running"] = jarvis_running()
    if not state["running"]:
        open_mic()
        ensure_standby()
        hud_pill.flash("JARVIS SUPREME OMEGA v13 ONLINE", 2600)
    refresh()

    code = app.exec()
    close_mic("quitting")
    server.close()
    log("launcher stopped")
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        log("launcher crashed:\n" + traceback.format_exc())
        raise
