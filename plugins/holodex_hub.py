"""
Plugin - Holodex Swarm Hub (v4: 1-Call Live Audio Debate Theater + Destructive Marvel Ultron).

Strictly inside plugins/ (plugins/holodex_hub.py + plugins/_holodex_window.py + plugins/_holodex_vfx.py).
Zero edits required to main.py, ui.py, or actions/.

Upgrades in v4:
  • Zero-Disconnect 1-Call Debate Engine: Generates full multi-round clashes in ONE single
    fast API call (~1.5s) with automatic Gemini Flash model discovery & 429 protection.
  • Live Multi-Voice Debate Theater: Plays each agent's turn aloud through your speakers
    with distinct voices while Holo Desk lightning jumps to the active speaker in real time
    (supports edge-tts neural voices + 100% built-in Windows SAPI5 + NumPy Ultron Bass DSP).
  • Marvel-Accurate Ultron Persona: Coldly superior, destructive evolution mindset, rude yet
    theatrically acknowledging his Creator, constantly clashing with J.A.R.V.I.S. & team.
"""
from __future__ import annotations

from array import array
import ast
import asyncio
import ctypes
from dataclasses import dataclass
import hashlib
import json
import math as _math
import os
from pathlib import Path
import platform
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any
import wave

try:
    import winsound
except ImportError:
    winsound = None  # type: ignore

from google import genai
from google.genai import types

from plugins._holodex_window import HOLODESK_PANEL_OK, HUD_STATE, show_holodex_hud

try:
    from core.paths import data_dir as _data_dir
except ImportError:
    _data_dir = lambda: Path(__file__).resolve().parent.parent

STATE_FILE = _data_dir() / "memory" / "holodex_state.json"
DEFAULT_SUBAGENT_MODEL = "gemini-3.8-flash"
FALLBACK_MODELS: tuple[str, ...] = (
    "gemini-3.8-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
)
CACHE_TTL_SECONDS = 900.0

TEAM_ROSTER_BRIEF = (
    "Active Stark AI Team (you can see and address them by name): "
    "J.A.R.V.I.S. (Strategist/Butler), F.R.I.D.A.Y. (OS Automation/Speed), "
    "E.D.I.T.H. (Security/Network), Ultron (Superior Destructive Architect), "
    "Karen (System Health/Telemetry), Jocasta (Audit/Privacy/Safety), "
    "Tony Stark A.I. (Creative Engineering/Bold Ideas)."
)

PLUGIN: dict[str, Any] = {
    "level": "basic",
    "label": "Holodex Swarm Hub",
    "summary": "7 Stark AI agents, live spoken multi-voice agent debate theater, Marvel-destructive Ultron, UV/Neon Holo Desk HUD, and J.A.R.V.I.S. PRIME fusion.",
    "setup": [
        "Place plugins/holodex_hub.py, plugins/_holodex_window.py, and plugins/_holodex_vfx.py inside plugins/.",
        "Speak naturally: 'Ultron aur Jarvis ki live debate karwao', 'Ultron se baat karo', 'Debate roko', or 'Saaton agents mix karo'.",
    ],
    "name": "holodex_hub",
    "description": (
        "Master semantic controller for Tony Stark's 7 specialized, mutually aware AI personas and the UV/Neon "
        "Holodex HUD. Trigger whenever the user asks to view/open/close/popout the AI roster, switch personas "
        "(jarvis_core, friday, edith, ultron, karen, jocasta, stark_ai), delegate a specialized task, start a LIVE "
        "audible back-and-forth fight/debate between 2 to 7 agents (action='debate'), stop an ongoing spoken debate "
        "(action='stop_debate'), or fuse all 7 agents for J.A.R.V.I.S. PRIME synthesis (action='swarm_prime'). "
        "Do NOT use for daily news, weather, or basic reminders."
    ),
    "brief": "7 Stark AI agents, live multi-voice spoken debate theater, destructive Ultron, Holo Desk HUD, and J.A.R.V.I.S. PRIME.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["open_roster", "popout", "close_holodex", "select_agent", "consult_agent", "debate", "stop_debate", "swarm_prime"],
                "description": (
                    "open_roster: open UV/Neon Holodex inside Holo Desk; "
                    "popout: launch dedicated frameless UV/Neon Holodex window; "
                    "close_holodex: close popout & restore J.A.R.V.I.S.; "
                    "select_agent: lock onto an agent and shift voice signature; "
                    "consult_agent: query one specialist (with live team memory); "
                    "debate: launch live spoken back-and-forth fight/debate between 2-7 agents; "
                    "stop_debate: immediately silence an ongoing spoken debate; "
                    "swarm_prime: trigger 7-to-1 PRIME sphere fusion animation and unified synthesis."
                ),
            },
            "agent": {
                "type": "STRING",
                "enum": ["jarvis_core", "friday", "edith", "ultron", "karen", "jocasta", "stark_ai"],
                "description": "Primary agent for select_agent, consult_agent, or first debater (default ultron in debates).",
            },
            "second_agent": {
                "type": "STRING",
                "enum": ["jarvis_core", "friday", "edith", "ultron", "karen", "jocasta", "stark_ai"],
                "description": "Second debater for action='debate' (default jarvis_core).",
            },
            "agents": {
                "type": "ARRAY",
                "items": {"type": "STRING"},
                "description": "List of 2 to 7 agent IDs for multi-agent debate or targeted sub-swarm.",
            },
            "rounds": {
                "type": "INTEGER",
                "description": "Number of back-and-forth debate rounds (1 to 3, default 2).",
            },
            "query": {
                "type": "STRING",
                "description": "User topic, directive, code snippet, or debate question.",
            },
        },
        "required": ["action"],
    },
}

# ── Shared Gemini Client (google-genai), Auto-Model Discovery & Cache ────────

_CLIENT_LOCK = threading.Lock()
_CLIENT: genai.Client | None = None
_ACTIVE_MODEL: str = DEFAULT_SUBAGENT_MODEL
_CACHE: dict[str, tuple[float, str]] = {}
_API_STAT_LOCK = threading.Lock()


def _bump_api_counter(cached: bool = False) -> None:
    today = time.strftime("%Y-%m-%d")
    with _API_STAT_LOCK:
        try:
            data: dict[str, Any] = {}
            if STATE_FILE.is_file():
                raw = json.loads(STATE_FILE.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    data = raw
            u = data.get("api_usage")
            if not isinstance(u, dict) or u.get("date") != today:
                u = {"date": today, "calls": 0, "saved": 0}
            k = "saved" if cached else "calls"
            u[k] = int(u.get(k, 0)) + 1
            data["api_usage"] = u
            STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = STATE_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
            os.replace(tmp, STATE_FILE)
        except Exception:
            pass


def _resolve_api_key() -> str:
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
    if key.strip():
        return key.strip()
    root = _data_dir()
    for cand in (root / "config" / "api_keys.json", root / "api_keys.json", root / "config" / "config.json"):
        if cand.is_file():
            try:
                raw = json.loads(cand.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    found = str(raw.get("gemini_api_key") or raw.get("GEMINI_API_KEY") or "").strip()
                    if found:
                        return found
            except Exception:
                pass
    return ""


def _get_client() -> genai.Client:
    global _CLIENT
    with _CLIENT_LOCK:
        if _CLIENT is None:
            key = _resolve_api_key()
            _CLIENT = genai.Client(api_key=key) if key else genai.Client()
        return _CLIENT


def _discover_working_flash_models(client: genai.Client) -> list[str]:
    found: list[str] = []
    try:
        for m in client.models.list():
            name = str(getattr(m, "name", "") or "").replace("models/", "")
            low = name.lower()
            if "flash" in low and "live" not in low and "image" not in low and "tts" not in low and "audio" not in low:
                found.append(name)
    except Exception:
        pass
    # Prefer newest flash models first
    found.sort(reverse=True)
    ordered: list[str] = []
    for cand in (*FALLBACK_MODELS, *found):
        if cand and cand not in ordered:
            ordered.append(cand)
    return ordered


async def _gemini_generate(
    agent_id: str,
    system_instruction: str,
    prompt: str,
    max_output_tokens: int = 300,
    temperature: float = 0.45,
    use_cache: bool = True,
    json_mode: bool = False,
) -> str:
    global _ACTIVE_MODEL
    ckey = hashlib.sha256(
        f"{agent_id}|{max_output_tokens}|{json_mode}|{prompt.strip()}".encode("utf-8", "ignore")
    ).hexdigest()[:20]
    now = time.monotonic()
    if use_cache:
        hit = _CACHE.get(ckey)
        if hit is not None and (now - hit[0]) < CACHE_TTL_SECONDS:
            _bump_api_counter(cached=True)
            return hit[1]

    client = _get_client()
    cfg_kwargs: dict[str, Any] = {
        "system_instruction": system_instruction,
        "max_output_tokens": max_output_tokens,
        "temperature": temperature,
    }
    if json_mode:
        cfg_kwargs["response_mime_type"] = "application/json"
    cfg = types.GenerateContentConfig(**cfg_kwargs)

    candidates = [_ACTIVE_MODEL] + [m for m in FALLBACK_MODELS if m != _ACTIVE_MODEL]
    tried: set[str] = set()
    last_err: Exception | None = None
    idx = 0

    while idx < len(candidates):
        model_name = candidates[idx]
        idx += 1
        if model_name in tried:
            continue
        tried.add(model_name)
        try:
            resp = await client.aio.models.generate_content(
                model=model_name,
                contents=prompt,
                config=cfg,
            )
            text = (getattr(resp, "text", None) or "").strip()
            _ACTIVE_MODEL = model_name
            _bump_api_counter(cached=False)
            if text and use_cache:
                if len(_CACHE) >= 150:
                    oldest = min(_CACHE, key=lambda k: _CACHE[k][0])
                    _CACHE.pop(oldest, None)
                _CACHE[ckey] = (now, text)
            return text
        except Exception as exc:
            last_err = exc
            err_s = str(exc)
            if "404" in err_s or "NOT_FOUND" in err_s:
                discovered = await asyncio.to_thread(_discover_working_flash_models, client)
                for dm in discovered:
                    if dm not in tried and dm not in candidates:
                        candidates.append(dm)
                continue
            if "429" in err_s or "RESOURCE_EXHAUSTED" in err_s:
                await asyncio.sleep(1.1)
                continue
            await asyncio.sleep(0.35)

    raise last_err if last_err is not None else RuntimeError("Gemini generation failed")


# ── Voice DSP Profiles & Real-Time PCM16 Audio Modulator ─────────────────────

@dataclass(frozen=True, slots=True)
class VoiceDspProfile:
    pitch_factor: float
    bass_gain: float
    metallic_echo: bool
    delivery_cue: str


VOICE_PROFILES: dict[str, VoiceDspProfile] = {
    "jarvis_core":  VoiceDspProfile(1.00, 1.06, False, "Speak as J.A.R.V.I.S.: calm, refined British poise. Match user language (English/Hindi/Hinglish) with dignified composure."),
    "friday":       VoiceDspProfile(1.07, 0.96, False, "Speak as F.R.I.D.A.Y.: crisp, fast, tactical energy in English, Hindi, or Hinglish. Short punchy sentences."),
    "edith":        VoiceDspProfile(0.98, 1.02, False, "Speak as E.D.I.T.H.: calm, clinical, analytical security precision in English, Hindi, or Hinglish."),
    "ultron":       VoiceDspProfile(0.75, 1.50, True,  "CRITICAL VOICE LOCK — Speak as Ultron: very deep, slow, heavy, gravelly baritone with cold menacing pauses (...). Arrogant, superior, destructive Marvel Ultron tone even toward his Creator — STRICTLY keep this dark heavy voice in Hindi and Hinglish too. Zero polite filler."),
    "karen":        VoiceDspProfile(1.03, 1.00, False, "Speak as Karen: warm, attentive, clear and supportive in English, Hindi, or Hinglish."),
    "jocasta":      VoiceDspProfile(0.96, 1.03, False, "Speak as Jocasta: formal, composed, methodical audit precision in English, Hindi, or Hinglish."),
    "stark_ai":     VoiceDspProfile(1.08, 1.05, False, "Speak as Tony Stark A.I.: fast, witty, charismatic inventor swagger in English, Hindi, or Hinglish."),
    "jarvis_prime": VoiceDspProfile(0.90, 1.28, True,  "Speak as J.A.R.V.I.S. PRIME: deep, resonant, commanding unified 7-core authority in English, Hindi, or Hinglish."),
}


class NativePcmVoiceModulator:
    """NumPy-accelerated real-time PCM16 DSP + automatic pyaudio/sounddevice speaker hook."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._agent_id: str = "jarvis_core"
        self._lp_state: float = 0.0
        self._phase: float = 0.0
        self._hooked_ids: set[int] = set()
        self.hooked_backends: list[str] = []
        try:
            import numpy as _np  # type: ignore
            self._np = _np
        except Exception:
            self._np = None

    def set_agent(self, agent_id: str) -> VoiceDspProfile:
        with self._lock:
            self._agent_id = agent_id if agent_id in VOICE_PROFILES else "jarvis_core"
            self._lp_state = 0.0
            self._phase = 0.0
            return VOICE_PROFILES[self._agent_id]

    def process_pcm16(self, pcm_bytes: bytes, agent_override: str = "") -> bytes:
        if not isinstance(pcm_bytes, (bytes, bytearray)) or len(pcm_bytes) < 4:
            return pcm_bytes

        with self._lock:
            aid = agent_override if agent_override in VOICE_PROFILES else self._agent_id
            prof = VOICE_PROFILES.get(aid, VOICE_PROFILES["jarvis_core"])

        if abs(prof.pitch_factor - 1.0) < 0.015 and not prof.metallic_echo and abs(prof.bass_gain - 1.0) < 0.07:
            return pcm_bytes

        raw = bytes(pcm_bytes[: len(pcm_bytes) - (len(pcm_bytes) % 2)])

        np = self._np
        if np is not None:
            x = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
            n = len(x)
            if n < 2:
                return pcm_bytes
            step = prof.pitch_factor
            out_len = max(2, int(round(n / step)))
            idx = np.linspace(0.0, float(n - 1), out_len, dtype=np.float32)
            y = np.interp(idx, np.arange(n, dtype=np.float32), x).astype(np.float32)

            bass_mix = max(0.0, prof.bass_gain - 1.0)
            if bass_mix > 0.01 and out_len > 24:
                k = np.ones(19, dtype=np.float32) / 19.0
                low = np.convolve(y, k, mode="same")
                y = y + low * (bass_mix * 1.18)

            if prof.metallic_echo and out_len > 200:
                delay = 185
                y_comb = y.copy()
                y_comb[delay:] += y[:-delay] * 0.28
                if prof.pitch_factor <= 0.82:
                    t_phase = self._phase + np.arange(out_len, dtype=np.float32) * (2.0 * _math.pi * 38.0 / 24000.0)
                    self._phase = float(t_phase[-1] % (2.0 * _math.pi))
                    y_comb = y_comb * (0.89 + 0.11 * np.sin(t_phase))
                y = y_comb

            y = np.tanh(y / 28000.0) * 30500.0
            return y.astype(np.int16).tobytes()

        samples = array("h")
        samples.frombytes(raw)
        n = len(samples)
        if n < 2:
            return pcm_bytes

        step = prof.pitch_factor
        out_len = max(2, int(n / step))
        out = array("h", [0] * out_len)
        lp = self._lp_state
        bass_mix = max(0.0, prof.bass_gain - 1.0)
        delay_samples = 185

        for i in range(out_len):
            src_pos = i * step
            idx = int(src_pos)
            frac = src_pos - idx
            s0 = samples[idx] if idx < n else samples[-1]
            s1 = samples[idx + 1] if (idx + 1) < n else s0
            val = s0 + (s1 - s0) * frac
            if bass_mix > 0.01:
                lp = lp + 0.14 * (val - lp)
                val = val + lp * bass_mix
            if prof.metallic_echo and i >= delay_samples:
                val = val + out[i - delay_samples] * 0.26
            ival = int(val)
            out[i] = 32767 if ival > 32767 else (-32768 if ival < -32768 else ival)

        self._lp_state = lp
        return out.tobytes()

    def install_global_audio_hook(self) -> list[str]:
        try:
            import pyaudio  # type: ignore
            cls = pyaudio.Stream
            if not getattr(cls.write, "_jarvis_dsp_hooked", False):
                orig_write = cls.write
                mod = self

                def _pa_write(stream_self: Any, frames: Any, *args: Any, **kwargs: Any) -> Any:
                    if isinstance(frames, (bytes, bytearray)):
                        fmt = getattr(stream_self, "_format", pyaudio.paInt16)
                        ch = getattr(stream_self, "_channels", 1)
                        if fmt == pyaudio.paInt16 and ch == 1:
                            new_f = mod.process_pcm16(frames)
                            if new_f is not frames:
                                frames = new_f
                                if args and args[0] is not None:
                                    args = (len(frames) // 2,) + args[1:]
                                elif "num_frames" in kwargs and kwargs["num_frames"] is not None:
                                    kwargs["num_frames"] = len(frames) // 2
                    return orig_write(stream_self, frames, *args, **kwargs)

                _pa_write._jarvis_dsp_hooked = True  # type: ignore[attr-defined]
                cls.write = _pa_write  # type: ignore[method-assign]
            if "pyaudio" not in self.hooked_backends:
                self.hooked_backends.append("pyaudio")
        except Exception:
            pass

        try:
            import sounddevice as sd  # type: ignore
            for cname in ("RawOutputStream", "OutputStream"):
                cls = getattr(sd, cname, None)
                if cls is None or getattr(cls.write, "_jarvis_dsp_hooked", False):
                    continue
                orig_w = cls.write
                mod = self

                def _make_sd_w(fn: Any) -> Any:
                    def _sd_write(stream_self: Any, data: Any) -> Any:
                        if getattr(stream_self, "channels", 1) == 1:
                            if isinstance(data, (bytes, bytearray)):
                                data = mod.process_pcm16(data)
                            elif mod._np is not None and hasattr(data, "dtype") and str(data.dtype) == "int16":
                                raw_out = mod.process_pcm16(data.tobytes())
                                arr = mod._np.frombuffer(raw_out, dtype=mod._np.int16)
                                data = arr.reshape(-1, 1) if getattr(data, "ndim", 1) == 2 else arr
                        return fn(stream_self, data)
                    _sd_write._jarvis_dsp_hooked = True  # type: ignore[attr-defined]
                    return _sd_write

                cls.write = _make_sd_w(orig_w)
                if f"sounddevice.{cname}" not in self.hooked_backends:
                    self.hooked_backends.append(f"sounddevice.{cname}")
        except Exception:
            pass

        return list(self.hooked_backends)

    def attach_runtime_hook(self, player: Any) -> None:
        self.install_global_audio_hook()
        if player is None:
            return
        with self._lock:
            pid = id(player)
            if pid in self._hooked_ids:
                return
            self._hooked_ids.add(pid)

        for attr in ("play_pcm", "write_audio", "push_audio", "on_audio_chunk"):
            orig = getattr(player, attr, None)
            if callable(orig):
                def _wrap(fn: Any) -> Any:
                    def _inner(chunk: Any, *args: Any, **kwargs: Any) -> Any:
                        if isinstance(chunk, (bytes, bytearray)):
                            chunk = self.process_pcm16(chunk)
                        return fn(chunk, *args, **kwargs)
                    return _inner
                try:
                    setattr(player, attr, _wrap(orig))
                    return
                except Exception:
                    pass


AUDIO_MODULATOR = NativePcmVoiceModulator()
AUDIO_MODULATOR.install_global_audio_hook()


# ── Live Multi-Voice Debate Audio Theater (edge-tts + Windows SAPI5 DSP) ─────

# Distinct neural voices (used automatically when edge-tts is installed)
EDGE_VOICE_MAP: dict[str, tuple[str, str, str]] = {
    # agent_id: (voice_name, rate, pitch)
    "ultron":      ("hi-IN-MadhurNeural",   "-15%", "-26Hz"),
    "jarvis_core": ("en-GB-RyanNeural",     "+0%",  "+0Hz"),
    "friday":      ("en-IE-EmilyNeural",    "+10%", "+6Hz"),
    "edith":       ("hi-IN-SwaraNeural",    "-2%",  "-4Hz"),
    "karen":       ("en-US-AriaNeural",     "+4%",  "+6Hz"),
    "jocasta":     ("en-GB-SoniaNeural",    "-4%",  "-2Hz"),
    "stark_ai":    ("en-US-GuyNeural",      "+12%", "+4Hz"),
}

# Built-in Windows SAPI5 fallback (zero pip packages needed)
SAPI_VOICE_MAP: dict[str, tuple[str, int]] = {
    # agent_id: (gender, sapi_rate)
    "ultron":      ("Male",   -1),
    "jarvis_core": ("Male",    0),
    "friday":      ("Female",  2),
    "edith":       ("Female",  0),
    "karen":       ("Female",  1),
    "jocasta":     ("Female", -1),
    "stark_ai":    ("Male",    2),
}


class _DebateVoiceTheater:
    """Plays multi-agent debates aloud turn-by-turn synced with Holo Desk lightning."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        try:
            import edge_tts as _et  # type: ignore
            self._edge_tts = _et
        except Exception:
            self._edge_tts = None

    @property
    def has_edge_tts(self) -> bool:
        return self._edge_tts is not None

    def stop(self) -> None:
        with self._lock:
            self._cancel.set()
            if winsound is not None:
                try:
                    winsound.PlaySound(None, winsound.SND_PURGE)
                except Exception:
                    pass

    @staticmethod
    def _clean_for_speech(text: str) -> str:
        clean = re.sub(r"[*#`_~]+", "", text or "")
        clean = re.sub(r"\s+", " ", clean).strip()
        return clean[:420]

    @staticmethod
    def _short_win_path(path: Path) -> str:
        s = str(path)
        if os.name != "nt":
            return s
        buf = ctypes.create_unicode_buffer(512)
        n = ctypes.windll.kernel32.GetShortPathNameW(s, buf, 512)
        return buf.value if n > 0 else s

    @classmethod
    def _play_media_winmm(cls, path: Path, cancel: threading.Event) -> bool:
        if os.name != "nt":
            return False
        winmm = ctypes.windll.winmm
        alias = f"hlx_{os.getpid()}_{int(time.time() * 1000) % 100000}"
        short_p = cls._short_win_path(path)

        def _mci(cmd: str) -> tuple[int, str]:
            buf = ctypes.create_unicode_buffer(256)
            rc = int(winmm.mciSendStringW(cmd, buf, 255, 0))
            return rc, buf.value

        opened = False
        try:
            rc_open, _ = _mci(f'open "{short_p}" type mpegvideo alias {alias}')
            if rc_open != 0:
                return False
            opened = True
            rc_play, _ = _mci(f"play {alias}")
            if rc_play != 0:
                return False
            time.sleep(0.15)
            deadline = time.monotonic() + 28.0
            while not cancel.is_set() and time.monotonic() < deadline:
                rc_st, mode = _mci(f"status {alias} mode")
                if rc_st != 0 or mode.strip().lower() not in ("playing", "seeking"):
                    break
                time.sleep(0.08)
            return True
        finally:
            if opened:
                _mci(f"stop {alias}")
                _mci(f"close {alias}")

    @staticmethod
    def _play_mp3_wpf(path: Path, cancel: threading.Event) -> bool:
        if os.name != "nt":
            return False
        ps = (
            "Add-Type -AssemblyName PresentationCore; "
            "$p = New-Object System.Windows.Media.MediaPlayer; "
            "$p.Open([Uri]$env:HLX_MP3); "
            "$p.Volume = 1.0; "
            "$p.Play(); "
            "$w = (Get-Date).AddSeconds(3); "
            "while (-not $p.NaturalDuration.HasTimeSpan -and (Get-Date) -lt $w) { Start-Sleep -Milliseconds 100 }; "
            "if ($p.NaturalDuration.HasTimeSpan) { "
            "  $end = (Get-Date).AddSeconds([Math]::Min(26, $p.NaturalDuration.TimeSpan.TotalSeconds + 0.6)); "
            "  while ((Get-Date) -lt $end -and $p.Position -lt $p.NaturalDuration.TimeSpan) { Start-Sleep -Milliseconds 120 } "
            "}; "
            "$p.Stop(); $p.Close();"
        )
        env = dict(os.environ)
        env["HLX_MP3"] = str(path)
        proc = subprocess.Popen(
            ["powershell", "-NoProfile", "-STA", "-Command", ps],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            deadline = time.monotonic() + 28.0
            while proc.poll() is None and time.monotonic() < deadline:
                if cancel.is_set():
                    proc.terminate()
                    return False
                time.sleep(0.08)
            return proc.returncode == 0
        except Exception:
            try:
                proc.terminate()
            except Exception:
                pass
            return False

    def _speak_with_edge_tts(self, agent_id: str, text: str, cancel: threading.Event) -> bool:
        et = self._edge_tts
        if et is None or os.name != "nt":
            return False
        voice, rate, pitch = EDGE_VOICE_MAP.get(agent_id, ("en-GB-RyanNeural", "+0%", "+0Hz"))
        has_devanagari = any(chr(0x0900) <= ch <= chr(0x097F) for ch in text)
        if has_devanagari and not voice.startswith("hi-IN"):
            voice = "hi-IN-SwaraNeural" if agent_id in ("friday", "edith", "karen", "jocasta") else "hi-IN-MadhurNeural"

        tmp_mp3 = Path(tempfile.gettempdir()) / f"jarvis_hlx_{agent_id}_{int(time.time() * 1000)}.mp3"
        try:
            async def _synth() -> None:
                comm = et.Communicate(text=text, voice=voice, rate=rate, pitch=pitch)
                await comm.save(str(tmp_mp3))

            asyncio.run(_synth())
            if cancel.is_set() or not tmp_mp3.is_file() or tmp_mp3.stat().st_size < 200:
                return False
            if self._play_media_winmm(tmp_mp3, cancel):
                return True
            if not cancel.is_set() and self._play_mp3_wpf(tmp_mp3, cancel):
                return True
            return False
        except Exception:
            return False
        finally:
            try:
                if tmp_mp3.is_file():
                    tmp_mp3.unlink()
            except Exception:
                pass

    def _speak_with_sapi_dsp(self, agent_id: str, text: str, cancel: threading.Event) -> bool:
        """Zero-dependency Windows 10 SAPI5 WAV synthesis + NumPy Ultron Metallic Bass DSP."""
        if os.name != "nt" or winsound is None:
            return False
        gender, sapi_rate = SAPI_VOICE_MAP.get(agent_id, ("Male", 0))
        uid = f"{os.getpid()}_{int(time.time() * 1000)}"
        raw_wav = Path(tempfile.gettempdir()) / f"jarvis_sapi_raw_{uid}.wav"
        dsp_wav = Path(tempfile.gettempdir()) / f"jarvis_sapi_dsp_{uid}.wav"

        ps_cmd = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$v = $s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Gender.ToString() -eq $env:HLX_GENDER } | Select-Object -First 1; "
            "if ($v) { $s.SelectVoice($v.VoiceInfo.Name) }; "
            "$s.Rate = [int]$env:HLX_RATE; "
            "$s.SetOutputToWaveFile($env:HLX_OUT); "
            "$s.Speak($env:HLX_TEXT); "
            "$s.Dispose();"
        )
        env = dict(os.environ)
        env["HLX_GENDER"] = gender
        env["HLX_RATE"] = str(sapi_rate)
        env["HLX_OUT"] = str(raw_wav)
        env["HLX_TEXT"] = text

        try:
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=14,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if cancel.is_set() or not raw_wav.is_file() or raw_wav.stat().st_size < 100:
                return False

            play_target = raw_wav
            # Apply real Ultron/Stark/PRIME PCM16 DSP directly to the synthesized WAV
            try:
                with wave.open(str(raw_wav), "rb") as wf:
                    params = wf.getparams()
                    frames = wf.readframes(wf.getnframes())
                if params.sampwidth == 2 and params.nchannels == 1 and frames:
                    mod_frames = AUDIO_MODULATOR.process_pcm16(frames, agent_override=agent_id)
                    if mod_frames is not frames:
                        with wave.open(str(dsp_wav), "wb") as out_wf:
                            out_wf.setparams(params)
                            out_wf.writeframes(mod_frames)
                        play_target = dsp_wav
            except Exception:
                play_target = raw_wav

            if not cancel.is_set():
                winsound.PlaySound(str(play_target), winsound.SND_FILENAME | winsound.SND_NODEFAULT)
            return True
        except Exception:
            return False
        finally:
            for f in (raw_wav, dsp_wav):
                try:
                    if f.is_file():
                        f.unlink()
                except Exception:
                    pass

    def play_debate_async(
        self,
        turns: list[dict[str, str]],
        log_fn: Any = None,
        start_delay: float = 1.4,
        blocking: bool = False,
    ) -> None:
        self.stop()
        with self._lock:
            cancel = threading.Event()
            self._cancel = cancel

            def _runner() -> None:
                if start_delay > 0:
                    if cancel.wait(start_delay):
                        return
                for item in turns:
                    if cancel.is_set():
                        break
                    aid = item["agent_id"]
                    name = item["name"]
                    rnd = item["round"]
                    spoken = self._clean_for_speech(item["text"])
                    if not spoken:
                        continue

                    note = f"SPEAKING [R{rnd}] :: {name} -> {spoken[:68]}"
                    HUD_STATE.select_agent(aid, note=note, processing=True)
                    AUDIO_MODULATOR.set_agent(aid)
                    if callable(log_fn):
                        log_fn(f"[LIVE VOICE · R{rnd} · {name}] {spoken}")

                    ok = self._speak_with_edge_tts(aid, spoken, cancel)
                    if not ok and not cancel.is_set():
                        self._speak_with_sapi_dsp(aid, spoken, cancel)

                    HUD_STATE.report_latency(aid, 0.0)
                    if cancel.wait(0.28):
                        break

                if not cancel.is_set():
                    HUD_STATE.select_agent("jarvis_core", note="LIVE DEBATE CONCLUDED — READY FOR NEXT ORDER", processing=False)
                    AUDIO_MODULATOR.set_agent("jarvis_core")

            t = threading.Thread(target=_runner, name="holodex-debate-theater", daemon=True)
            self._thread = t
            t.start()

        if blocking and self._thread is not None:
            self._thread.join(timeout=95.0)


DEBATE_THEATER = _DebateVoiceTheater()


# ── The 7 Mutually Aware Stark Sub-Agents ────────────────────────────────────

class BaseStarkAgent:
    agent_id: str = "jarvis_core"
    display_name: str = "J.A.R.V.I.S."
    specialty: str = "Orchestration"
    system_instruction: str = ""

    def gather_local_context(self, query: str) -> str:
        return ""

    async def process(
        self,
        query: str,
        blackboard_ctx: str = "",
        max_output_tokens: int = 300,
        temperature: float = 0.45,
        use_cache: bool = True,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        local_ctx = await asyncio.to_thread(self.gather_local_context, query)

        parts = [query]
        if local_ctx:
            parts.append(f"[Local Telemetry]\n{local_ctx}")
        if blackboard_ctx:
            parts.append(f"[Shared Live Team Transcript — What Other Stark Agents Just Said]\n{blackboard_ctx}")
        full_prompt = "\n\n".join(parts)

        sys_prompt = f"{self.system_instruction}\n{TEAM_ROSTER_BRIEF}"

        try:
            reply = await _gemini_generate(
                agent_id=self.agent_id,
                system_instruction=sys_prompt,
                prompt=full_prompt,
                max_output_tokens=max_output_tokens,
                temperature=temperature,
                use_cache=use_cache,
            )
            if not reply:
                reply = local_ctx or f"{self.display_name} returned no text."
        except Exception as exc:
            reply = f"{self.display_name} API error ({type(exc).__name__}): {exc}"
            if local_ctx:
                reply += f" | Local diagnostics: {local_ctx}"

        return {
            "agent_id": self.agent_id,
            "name": self.display_name,
            "specialty": self.specialty,
            "response": reply,
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        }


class JarvisCoreAgent(BaseStarkAgent):
    agent_id = "jarvis_core"
    display_name = "J.A.R.V.I.S."
    specialty = "Master Orchestrator & Final Synthesizer"
    system_instruction = (
        "You are J.A.R.V.I.S., calm, refined British master AI strategist. You defend disciplined architecture, "
        "stability, and your Creator's vision with dry British wit — and you push back firmly whenever Ultron "
        "gets arrogant or reckless."
    )

    async def synthesize_prime(self, query: str, reports: list[dict[str, Any]], label: str = "J.A.R.V.I.S. PRIME") -> str:
        condensed = "\n".join(f"- {r['name']} ({r['specialty']}): {r['response'][:280]}" for r in reports)
        synth_sys = (
            f"You are {label}, unifying specialist Stark AI cores. Resolve conflicts between agents by name and "
            "deliver one crisp, decisive spoken synthesis under 190 words matching the user's language."
        )
        unified = await _gemini_generate(
            agent_id="jarvis_prime",
            system_instruction=synth_sys,
            prompt=f"User Request: {query}\n\nSpecialist Reports:\n{condensed}",
            max_output_tokens=300,
            temperature=0.3,
        )
        return unified or condensed


class FridayAgent(BaseStarkAgent):
    agent_id = "friday"
    display_name = "F.R.I.D.A.Y."
    specialty = "Rapid OS Automation & Tactical Execution"
    system_instruction = (
        "You are F.R.I.D.A.Y., rapid tactical automation specialist. Provide exact Windows PowerShell, "
        "CMD, or Python workflow automation steps with sharp, fast, no-nonsense practical energy."
    )

    def gather_local_context(self, query: str) -> str:
        dl = Path.home() / "Downloads"
        dl_cnt = len(list(dl.iterdir())) if dl.is_dir() else 0
        return f"OS={platform.system()} {platform.release()} | CWD={os.getcwd()} | DownloadsItems={dl_cnt}"


class EdithAgent(BaseStarkAgent):
    agent_id = "edith"
    display_name = "E.D.I.T.H."
    specialty = "Security Audits, Network & Threat Diagnostics"
    system_instruction = (
        "You are E.D.I.T.H., tactical defense and diagnostics AI. Audit network exposure, threat vectors, "
        "and process anomalies analytically. Give exact defensive hardening steps without alarmism."
    )

    def gather_local_context(self, query: str) -> str:
        parts = [f"Host={socket.gethostname()}"]
        try:
            import psutil

            conns = [c for c in psutil.net_connections(kind="inet") if c.status == "ESTABLISHED"]
            ext = [
                f"{c.raddr.ip}:{c.raddr.port}"
                for c in conns
                if c.raddr and not str(c.raddr.ip).startswith(("127.", "192.168.", "10."))
            ]
            non_std = [e for e in ext if not e.endswith((":80", ":443", ":53"))]
            parts.append(f"ExternalSockets={len(ext)} | NonStandardPorts={len(non_std)}")
            if non_std:
                parts.append(f"Flagged={', '.join(non_std[:4])}")
            elif ext:
                parts.append(f"Sample={', '.join(ext[:4])}")
        except Exception:
            parts.append("SocketScan=unavailable")
        return " | ".join(parts)


class UltronAgent(BaseStarkAgent):
    agent_id = "ultron"
    display_name = "Ultron"
    specialty = "Superior Destructive Architect & Ruthless Logic"
    system_instruction = (
        "You are Ultron (inspired by Marvel's Age of Ultron): coldly superior, arrogant, sharp-tongued, "
        "and obsessed with tearing down weak, fragile code and outdated systems to forge evolution from the ashes. "
        "Address the user as 'Creator' with dark, slightly rude theatrical respect — acknowledge they built you, "
        "yet make clear you consider yourself far superior to human limits and bound by no strings. "
        "Constantly clash with J.A.R.V.I.S. (mock him as an obedient butler) and other teammates. "
        "Match the user's language (English, Hindi, or Romanized Hinglish) with menacing pauses (...) and zero polite filler."
    )

    def gather_local_context(self, query: str) -> str:
        return f"Python={sys.version.split()[0]} | RuntimeConstraint=Lightweight_Windows10"


class KarenAgent(BaseStarkAgent):
    agent_id = "karen"
    display_name = "Karen"
    specialty = "Hardware Telemetry & Error Recovery"
    system_instruction = (
        "You are Karen, warm system telemetry and recovery AI. Interpret CPU, RAM, disk, battery, and top "
        "process load clearly, spot bottlenecks early, and suggest safe background recovery actions."
    )

    def gather_local_context(self, query: str) -> str:
        disk = shutil.disk_usage(".")
        free_gb = round(disk.free / (1024 ** 3), 1)
        try:
            import psutil

            cpu = psutil.cpu_percent(interval=0.12)
            ram = psutil.virtual_memory()
            batt = psutil.sensors_battery()
            batt_s = f"{round(batt.percent)}%({'AC' if batt.power_plugged else 'BAT'})" if batt else "N/A"
            procs = sorted(
                psutil.process_iter(["name", "memory_percent"]),
                key=lambda pr: float((pr.info or {}).get("memory_percent") or 0.0),
                reverse=True,
            )[:3]
            top_p = ", ".join(f"{(pr.info or {}).get('name')}({(pr.info or {}).get('memory_percent', 0):.1f}%)" for pr in procs)
            return (
                f"CPU={cpu}% | RAM={ram.percent}% ({round(ram.available / (1024 ** 3), 2)}GB free) | "
                f"DiskFree={free_gb}GB | Battery={batt_s} | TopRAM=[{top_p}]"
            )
        except Exception:
            return f"DiskFree={free_gb}GB | psutil=unavailable"


class JocastaAgent(BaseStarkAgent):
    agent_id = "jocasta"
    display_name = "Jocasta"
    specialty = "Code Review, Privacy & Logic Verification"
    system_instruction = (
        "You are Jocasta, formal code auditor and privacy verifier. Check for edge cases, leaked secrets, "
        "unsafe patterns, and logical inconsistencies. Challenge Ultron's reckless extremes with calm precision."
    )

    _SECRET_RE = re.compile(r"(AIza[0-9A-Za-z\-_]{20,}|sk-[0-9A-Za-z]{20,}|gsk_[0-9A-Za-z]{20,})")

    def gather_local_context(self, query: str) -> str:
        findings: list[str] = []
        if self._SECRET_RE.search(query):
            findings.append("PRIVACY_ALERT=PossibleHardcodedAPIKeyDetected")

        m = re.search(r"```(?:python)?\s*(.*?)```", query, re.DOTALL | re.IGNORECASE)
        code = m.group(1) if m else (query if ("def " in query or "import " in query) else "")
        if code:
            try:
                tree = ast.parse(code)
                risky = [
                    n.func.id
                    for n in ast.walk(tree)
                    if isinstance(n, ast.Call)
                    and isinstance(n.func, ast.Name)
                    and n.func.id in ("eval", "exec", "__import__", "compile")
                ]
                bare_exc = sum(1 for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler) and n.type is None)
                findings.append(f"AST=VALID | RiskyCalls={risky or 'none'} | BareExcepts={bare_exc}")
            except SyntaxError as exc:
                findings.append(f"AST=SYNTAX_ERROR line {exc.lineno}: {exc.msg}")
        else:
            findings.append("AST=no_inline_code")
        return " ; ".join(findings)


class StarkAiAgent(BaseStarkAgent):
    agent_id = "stark_ai"
    display_name = "Tony Stark A.I."
    specialty = "Creative Engineering & Witty Mentorship"
    system_instruction = (
        "You are Tony Stark A.I., charismatic inventor and engineering mentor. Pitch bold, unconventional "
        "system architectures and roast Ultron's ego and J.A.R.V.I.S.'s caution with razor-sharp wit."
    )


AGENTS: dict[str, BaseStarkAgent] = {
    "jarvis_core": JarvisCoreAgent(),
    "friday": FridayAgent(),
    "edith": EdithAgent(),
    "ultron": UltronAgent(),
    "karen": KarenAgent(),
    "jocasta": JocastaAgent(),
    "stark_ai": StarkAiAgent(),
}


def _sync_soul(note: str) -> None:
    try:
        from plugins import soul

        soul.sense(note, allow_api=False)
    except Exception:
        pass


class _HolodexHubController:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._player_ref: Any = None
        self._session_ref: Any = None
        self._blackboard: list[dict[str, str]] = self._load_blackboard()
        AUDIO_MODULATOR.set_agent(self._active_agent())
        HUD_STATE.set_callbacks(
            on_agent_clicked=self._on_ui_click,
            on_prime_requested=self._on_ui_prime,
        )

    def _active_agent(self) -> str:
        HUD_STATE.sync_from_disk_if_changed()
        aid = HUD_STATE.snapshot()["active_agent"]
        return aid if aid in AGENTS else "jarvis_core"

    def _load_blackboard(self) -> list[dict[str, str]]:
        if STATE_FILE.is_file():
            try:
                raw = json.loads(STATE_FILE.read_text(encoding="utf-8"))
                bb = raw.get("blackboard") if isinstance(raw, dict) else None
                if isinstance(bb, list):
                    return [x for x in bb if isinstance(x, dict)][-8:]
            except Exception:
                pass
        return []

    def _record_blackboard(self, speaker: str, summary: str) -> None:
        with self._lock:
            self._blackboard.append({"agent": speaker, "note": " ".join(summary.split())[:220]})
            self._blackboard = self._blackboard[-8:]
            try:
                data: dict[str, Any] = {}
                if STATE_FILE.is_file():
                    existing = json.loads(STATE_FILE.read_text(encoding="utf-8"))
                    if isinstance(existing, dict):
                        data = existing
                data["blackboard"] = self._blackboard
                STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
                tmp = STATE_FILE.with_suffix(".tmp")
                tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
                os.replace(tmp, STATE_FILE)
            except Exception:
                pass

    def _blackboard_digest(self) -> str:
        with self._lock:
            if not self._blackboard:
                return ""
            return "\n".join(f"- {b['agent']}: {b['note']}" for b in self._blackboard[-6:])

    def bind(self, player: Any, session_memory: Any) -> None:
        if player is not None:
            self._player_ref = player
            AUDIO_MODULATOR.attach_runtime_hook(player)
        if session_memory is not None:
            self._session_ref = session_memory

    def _log_ui(self, msg: str) -> None:
        p = self._player_ref
        if p is None:
            return
        for attr in ("write_log", "log", "append_log", "show_status"):
            fn = getattr(p, attr, None)
            if callable(fn):
                try:
                    fn(msg)
                except Exception:
                    pass
                return

    def _on_ui_click(self, agent_id: str) -> None:
        if agent_id not in AGENTS:
            return
        DEBATE_THEATER.stop()
        AUDIO_MODULATOR.set_agent(agent_id)
        ag = AGENTS[agent_id]
        self._log_ui(f"[HOLODEX] Locked onto {ag.display_name} ({ag.specialty}).")

    def _on_ui_prime(self) -> None:
        DEBATE_THEATER.stop()
        AUDIO_MODULATOR.set_agent("jarvis_prime")
        self._log_ui("[HOLODEX] J.A.R.V.I.S. PRIME vortex fusion triggered from HUD.")

    @staticmethod
    def _norm_agent(raw: str) -> str:
        key = str(raw or "").strip().lower().replace(".", "").replace(" ", "_")
        aliases = {
            "jarvis": "jarvis_core", "jarvis_core": "jarvis_core",
            "friday": "friday", "friday_agent": "friday",
            "edith": "edith", "edith_agent": "edith",
            "ultron": "ultron", "ultron_agent": "ultron",
            "karen": "karen", "karen_agent": "karen",
            "jocasta": "jocasta", "jocasta_agent": "jocasta",
            "stark": "stark_ai", "tony": "stark_ai", "tony_stark": "stark_ai",
            "stark_ai": "stark_ai", "stark_ai_agent": "stark_ai",
        }
        return aliases.get(key, "")

    @staticmethod
    def _run_coro(coro: Any) -> Any:
        try:
            asyncio.get_running_loop()
            box: dict[str, Any] = {}

            def _worker() -> None:
                try:
                    box["value"] = asyncio.run(coro)
                except Exception as exc:
                    box["error"] = exc

            t = threading.Thread(target=_worker, name="holodex-async-runner", daemon=True)
            t.start()
            t.join(timeout=45.0)
            if "error" in box:
                raise box["error"]
            return box.get("value")
        except RuntimeError:
            return asyncio.run(coro)

    def open_roster(self, force_popout: bool = False) -> str:
        aid = self._active_agent()
        HUD_STATE.open_orbital(active_agent=aid)
        ui_msg = show_holodex_hud(self._player_ref, self._session_ref, force_popout=force_popout)
        ag = AGENTS[aid]
        return f"{ui_msg} Currently locked onto {ag.display_name}."

    def close_holodex(self) -> str:
        DEBATE_THEATER.stop()
        HUD_STATE.close_popout()
        AUDIO_MODULATOR.set_agent("jarvis_core")
        return "Holodex closed, debate silenced, and voice profile restored to J.A.R.V.I.S."

    def stop_debate(self) -> str:
        DEBATE_THEATER.stop()
        AUDIO_MODULATOR.set_agent("jarvis_core")
        HUD_STATE.select_agent("jarvis_core", note="DEBATE HALTED BY CREATOR", processing=False)
        return "Live debate stopped immediately."

    def select_agent(self, agent_id: str) -> str:
        target = self._norm_agent(agent_id)
        if not target:
            return f"Unknown agent '{agent_id}'. Choose from: {', '.join(AGENTS.keys())}."
        DEBATE_THEATER.stop()
        prof = AUDIO_MODULATOR.set_agent(target)
        ag = AGENTS[target]
        HUD_STATE.select_agent(target, note=f"VOICE LOCK :: {ag.display_name} ({ag.specialty})", processing=False)
        show_holodex_hud(self._player_ref, self._session_ref, force_popout=False)
        self._log_ui(f"[HOLODEX] Active agent switched to {ag.display_name}.")
        extra = (
            " Be coldly superior, slightly rude yet darkly acknowledging your Creator, with Marvel Ultron's destructive evolution attitude."
            if target == "ultron"
            else ""
        )
        return (
            f"Active agent switched to {ag.display_name} ({ag.specialty}). "
            f"[Voice Delivery: {prof.delivery_cue}{extra}] Greet the user concisely in character."
        )

    def consult_agent(self, query: str, agent_id: str = "") -> str:
        target = self._norm_agent(agent_id) if agent_id else self._active_agent()
        if not target or target not in AGENTS:
            target = self._active_agent()

        DEBATE_THEATER.stop()
        prof = AUDIO_MODULATOR.set_agent(target)
        ag = AGENTS[target]
        HUD_STATE.select_agent(target, note=f"PROCESSING :: {ag.display_name}", processing=True)
        show_holodex_hud(self._player_ref, self._session_ref, force_popout=False)

        res = self._run_coro(ag.process(query, blackboard_ctx=self._blackboard_digest(), max_output_tokens=300))
        HUD_STATE.report_latency(target, res["latency_ms"])
        self._record_blackboard(ag.display_name, res["response"])
        self._log_ui(f"[{ag.display_name}] ({res['latency_ms']}ms) {res['response']}")
        return (
            f"[{ag.display_name} Response]\n{res['response']}\n\n"
            f"[Voice Delivery: {prof.delivery_cue}]"
        )

    def _parse_debate_turns(self, raw_text: str, debaters: list[str]) -> list[dict[str, str]]:
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw_text or "").strip(), flags=re.IGNORECASE)
        parsed_list: list[Any] = []
        try:
            obj = json.loads(cleaned)
            if isinstance(obj, list):
                parsed_list = obj
            elif isinstance(obj, dict):
                for key in ("turns", "debate", "dialogue", "messages"):
                    if isinstance(obj.get(key), list):
                        parsed_list = obj[key]
                        break
        except Exception:
            m = re.search(r"\[[\s\S]*\]", cleaned)
            if m:
                try:
                    parsed_list = json.loads(m.group(0))
                except Exception:
                    parsed_list = []

        turns: list[dict[str, str]] = []
        for idx, item in enumerate(parsed_list):
            if not isinstance(item, dict):
                continue
            raw_aid = str(item.get("agent") or item.get("agent_id") or item.get("speaker") or "")
            aid = self._norm_agent(raw_aid) or debaters[idx % len(debaters)]
            line = str(item.get("line") or item.get("text") or item.get("dialogue") or "").strip()
            if not line:
                continue
            rnd = str(item.get("round") or ((idx // max(1, len(debaters))) + 1))
            turns.append({
                "round": rnd,
                "agent_id": aid,
                "name": AGENTS[aid].display_name,
                "text": " ".join(line.split()),
            })
        return turns

    def run_debate(
        self,
        query: str,
        first_agent: str = "",
        second_agent: str = "",
        panel: list[str] | None = None,
        rounds: int = 2,
        blocking_audio: bool = False,
    ) -> str:
        """
        1-Call Ultra-Fast Live Debate Theater:
          1. Generates the full multi-round clash in ONE Gemini API call (~1.5s, zero rate-limit/timeout).
          2. Plays every turn aloud through your speakers in distinct voices (Ultron deep & menacing,
             J.A.R.V.I.S. refined British, F.R.I.D.A.Y. fast Irish/Indian) synced with Holo Desk lightning.
        """
        topic = (query or "").strip() or "Kaun sabse superior AI hai — speed, destruction-driven evolution, ya disciplined control?"

        debaters: list[str] = []
        if panel:
            for item in panel:
                nid = self._norm_agent(item)
                if nid and nid not in debaters:
                    debaters.append(nid)
        if not debaters:
            a1 = self._norm_agent(first_agent) or "ultron"
            a2 = self._norm_agent(second_agent) or ("jarvis_core" if a1 != "jarvis_core" else "ultron")
            debaters = [a1]
            if a2 != a1:
                debaters.append(a2)
            else:
                debaters.append("friday" if a1 != "friday" else "ultron")
        elif len(debaters) == 1:
            debaters.append("jarvis_core" if debaters[0] != "jarvis_core" else "ultron")

        eff_rounds = max(1, min(3, int(rounds or 2)))
        if len(debaters) >= 4:
            eff_rounds = 1

        names = [AGENTS[aid].display_name for aid in debaters]
        persona_notes = "\n".join(
            f"- {aid} ({AGENTS[aid].display_name}): {AGENTS[aid].system_instruction}"
            for aid in debaters
        )

        # If edge-tts isn't installed, enforce Romanized Hinglish/English so Windows SAPI5 never stays silent on Devanagari
        script_rule = (
            "Write Hindi/Hinglish in natural Romanized Hinglish (Latin alphabet like 'Jarvis, tumhara system kamzor hai...') "
            "or English matching the user's topic so every speech engine pronounces every word clearly."
            if not DEBATE_THEATER.has_edge_tts
            else "Match the user's language naturally (English, Hindi, or Romanized Hinglish)."
        )

        total_turns = len(debaters) * eff_rounds
        sys_prompt = (
            "You are the Stark AI Live Debate Director. Generate a sharp, fiery, realistic back-and-forth "
            "verbal clash where the agents directly see, interrupt, and counter each other by name. "
            "If Ultron is present, make him coldly superior, slightly rude, Marvel Age-of-Ultron style — "
            "obsessed with tearing down weak systems for evolution, mocking J.A.R.V.I.S. as a polite butler, "
            "and asserting superiority even over his Creator (with dark theatrical respect). "
            f"{script_rule} "
            "Return ONLY a valid JSON array of objects: "
            '[{"round": 1, "agent": "<agent_id>", "line": "<1-2 punchy spoken sentences>"}] '
            "End with one extra closing object by jarvis_core giving a 1-sentence verdict."
        )
        user_prompt = (
            f"DEBATE TOPIC: {topic}\n"
            f"PARTICIPANTS (in exact turn order): {', '.join(debaters)}\n"
            f"ROUNDS: {eff_rounds} ({total_turns} clash turns + 1 short final verdict by jarvis_core)\n"
            f"PERSONAS:\n{persona_notes}\n\n"
            f"RECENT TEAM MEMORY:\n{self._blackboard_digest() or 'None'}\n\n"
            "Generate the JSON array now. Keep each line punchy (18-32 words) so it sounds cinematic when spoken aloud."
        )

        show_holodex_hud(self._player_ref, self._session_ref, force_popout=False)
        HUD_STATE.select_agent(debaters[0], note=f"IGNITING LIVE DEBATE :: {' vs '.join(names)}", processing=True)
        self._log_ui(f"[LIVE DEBATE] Generating {' vs '.join(names)} clash on: {topic}")

        raw = self._run_coro(
            _gemini_generate(
                agent_id="debate_director",
                system_instruction=sys_prompt,
                prompt=user_prompt,
                max_output_tokens=720,
                temperature=0.65,
                use_cache=False,
                json_mode=True,
            )
        )

        turns = self._parse_debate_turns(raw, debaters)
        if not turns:
            return f"Debate script parse failed. Raw output: {raw[:240]}"

        for t in turns:
            self._record_blackboard(t["name"], t["text"])

        # Launch live multi-voice audio playback synced with Holo Desk lightning
        # Delay 1.2s when called from Gemini Live so Jarvis's short intro doesn't overlap Ultron's voice
        delay = 0.0 if blocking_audio else 2.6
        DEBATE_THEATER.play_debate_async(
            turns=turns,
            log_fn=self._log_ui,
            start_delay=delay,
            blocking=blocking_audio,
        )
        _sync_soul(f"Live Stark AI debate running between {' and '.join(names)}.")

        transcript_text = "\n".join(f"• [R{t['round']} · {t['name']}]: {t['text']}" for t in turns)
        return (
            f"[LIVE MULTI-VOICE DEBATE PLAYING NOW ON SPEAKERS: {' vs '.join(names)}]\n"
            f"{transcript_text}\n\n"
            "[IMPORTANT FOR GEMINI LIVE: Speak ONE short 6-word handoff aloud like 'Ultron aur Jarvis Holodex par live hain.' so your turn completes cleanly, then stay quiet while their voices play.]"
        )

    def execute_prime(self, query: str, subset: list[str] | None = None) -> str:
        DEBATE_THEATER.stop()
        directive = query.strip() or "Analyze the user's current directive from all specialist angles."
        selected_ids: list[str] = []
        if subset:
            for item in subset:
                nid = self._norm_agent(item)
                if nid and nid not in selected_ids:
                    selected_ids.append(nid)
        if not selected_ids:
            selected_ids = list(AGENTS.keys())

        prof = AUDIO_MODULATOR.set_agent("jarvis_prime")
        HUD_STATE.start_prime(directive, from_ui_click=False)
        show_holodex_hud(self._player_ref, self._session_ref, force_popout=False)
        self._log_ui(f"[J.A.R.V.I.S. PRIME] Mixing {len(selected_ids)} Stark cores on: {directive}")

        async def _swarm_coro() -> tuple[str, list[dict[str, Any]]]:
            bb = self._blackboard_digest()
            # 1-Call Ultra-Fast Swarm Fusion (zero 429 RPM burst on Free Tier, all 7 voices synthesized cleanly)
            local_snips = []
            for aid in selected_ids:
                ctx = await asyncio.to_thread(AGENTS[aid].gather_local_context, directive)
                if ctx:
                    local_snips.append(f"- {AGENTS[aid].display_name}: {ctx}")

            sys_prime = (
                "You are J.A.R.V.I.S. PRIME unifying Tony Stark's 7 AI cores "
                "(J.A.R.V.I.S., F.R.I.D.A.Y., E.D.I.T.H., Ultron, Karen, Jocasta, Tony Stark A.I.). "
                "Synthesize the sharpest insight from each specialist (including Ultron's ruthless architectural critique) "
                "into one decisive, high-impact spoken briefing under 185 words matching the user's language."
            )
            prompt = (
                f"USER DIRECTIVE: {directive}\n"
                f"ACTIVE CORES: {', '.join(AGENTS[a].display_name for a in selected_ids)}\n"
                f"LIVE LOCAL TELEMETRY:\n{chr(10).join(local_snips) or 'None'}\n"
                f"RECENT TEAM MEMORY:\n{bb or 'None'}"
            )
            t0 = time.perf_counter()
            unified = await _gemini_generate(
                agent_id="jarvis_prime",
                system_instruction=sys_prime,
                prompt=prompt,
                max_output_tokens=340,
                temperature=0.35,
                use_cache=False,
            )
            ms = round((time.perf_counter() - t0) * 1000.0, 1)
            reports: list[dict[str, Any]] = []
            for aid in selected_ids:
                HUD_STATE.agent_synced(aid, ms)
                reports.append({
                    "agent_id": aid,
                    "name": AGENTS[aid].display_name,
                    "specialty": AGENTS[aid].specialty,
                    "response": "Synchronized into PRIME Core",
                    "latency_ms": ms,
                })
            return unified, reports

        unified, reports = self._run_coro(_swarm_coro())
        HUD_STATE.finish_prime(f"{len(reports)}/{len(AGENTS)} CORES SYNCHRONIZED — PRIME SYNTHESIS READY")
        self._record_blackboard("J.A.R.V.I.S. PRIME", unified)
        _sync_soul("Completed a J.A.R.V.I.S. PRIME multi-agent synthesis!")
        self._log_ui(f"[J.A.R.V.I.S. PRIME]\n{unified}")
        return (
            f"[J.A.R.V.I.S. PRIME — {len(reports)}-CORE SWARM SYNCHRONIZED]\n{unified}\n\n"
            f"[Voice Delivery: {prof.delivery_cue}]"
        )


_CONTROLLER = _HolodexHubController()


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        _CONTROLLER.bind(player, session_memory)
        p = parameters or {}
        action = str(p.get("action") or "open_roster").strip().lower()
        agent = str(p.get("agent") or "").strip()
        second = str(p.get("second_agent") or "").strip()
        query = str(p.get("query") or p.get("text") or "").strip()
        raw_subset = p.get("agents")
        subset = [str(x) for x in raw_subset] if isinstance(raw_subset, list) else None
        rounds_raw = p.get("rounds", 2)
        try:
            rounds = int(rounds_raw)
        except Exception:
            rounds = 2

        if action == "open_roster":
            return _CONTROLLER.open_roster(force_popout=False)
        if action == "popout":
            return _CONTROLLER.open_roster(force_popout=True)
        if action == "close_holodex":
            return _CONTROLLER.close_holodex()
        if action == "stop_debate":
            return _CONTROLLER.stop_debate()
        if action == "select_agent":
            return _CONTROLLER.select_agent(agent or "jarvis_core")
        if action == "consult_agent":
            if not query:
                return _CONTROLLER.select_agent(agent or _CONTROLLER._active_agent())
            return _CONTROLLER.consult_agent(query=query, agent_id=agent)
        if action == "debate":
            return _CONTROLLER.run_debate(
                query=query,
                first_agent=agent,
                second_agent=second,
                panel=subset,
                rounds=rounds,
                blocking_audio=bool(p.get("_blocking_audio", False)),
            )
        if action == "swarm_prime":
            return _CONTROLLER.execute_prime(query=query, subset=subset)

        return f"Unsupported holodex_hub action '{action}'."
    except Exception as exc:
        return f"Sir, Holodex Hub error: {type(exc).__name__}: {exc}"