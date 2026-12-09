"""Jarvis Mark LIX (Phase 4) - Two-Way Telegram Voice Bridge + Multi-Rule Scheduler."""
import argparse
import asyncio
import hashlib
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import time
import wave
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

BRIDGE_DIR = Path(__file__).resolve().parent
DOWNLOADS_DIR = Path.home() / "Downloads"
DEFAULT_CONFIG_PATH = DOWNLOADS_DIR / "telegram_call_config.json"
DEFAULT_SESSION_PATH = DOWNLOADS_DIR / "jarvis_caller"
HISTORY_PATH = DOWNLOADS_DIR / "telegram_call_history.json"
CACHE_DIR = DOWNLOADS_DIR / "call_audio_cache"
TMP_AUDIO_DIR = DOWNLOADS_DIR / "call_incoming_tmp"
WORKER_SCRIPT = BRIDGE_DIR / "jarvis_brain_worker.py"

HANGUP_KEYWORDS = ("bye", "hang up", "disconnect", "band karo", "call kaat")


def log(level: str, message: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] [{level}] {message}", flush=True)


def append_call_history(entry: dict[str, Any]) -> None:
    try:
        HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
        items: list[dict[str, Any]] = []
        if HISTORY_PATH.exists():
            raw = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                items = raw
        items.append(entry)
        items = items[-200:]
        tmp = HISTORY_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, HISTORY_PATH)
    except Exception:
        pass


def normalize_config(data: dict[str, Any]) -> dict[str, Any]:
    schedules = data.get("schedules")
    if not isinstance(schedules, list):
        schedules = []
    guardian = data.get("guardian")
    if not isinstance(guardian, dict):
        guardian = {}
    quiet = data.get("quiet_hours")
    if not isinstance(quiet, dict):
        quiet = {}

    return {
        "api_id": int(data.get("api_id") or 0),
        "api_hash": str(data.get("api_hash") or "").strip(),
        "target_phone": str(data.get("target_phone") or "").strip(),
        "caller_phone": str(data.get("caller_phone") or "").strip(),
        "default_lang": str(data.get("default_lang") or "hi").strip() or "hi",
        "call_timeout_s": max(15, min(180, int(data.get("call_timeout_s") or 60))),
        "auto_restart_bridge": bool(data.get("auto_restart_bridge", True)),
        "schedules": schedules,
        "quiet_hours": {
            "enabled": bool(quiet.get("enabled", True)),
            "start": str(quiet.get("start") or "23:30").strip(),
            "end": str(quiet.get("end") or "06:00").strip(),
        },
        "guardian": {
            "enabled": bool(guardian.get("enabled", False)),
            "low_battery_pct": max(5, min(90, int(guardian.get("low_battery_pct") or 20))),
            "high_ram_pct": max(50, min(99, int(guardian.get("high_ram_pct") or 88))),
            "high_cpu_pct": max(50, min(100, int(guardian.get("high_cpu_pct") or 92))),
            "internet_alert": bool(guardian.get("internet_alert", True)),
            "cooldown_min": max(1, min(240, int(guardian.get("cooldown_min") or 30))),
            "call_mode": str(guardian.get("call_mode") or "call").strip() or "call",
        },
    }


def load_call_config(config_path: Path = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    if not config_path.exists():
        raise FileNotFoundError(f"Config not found at {config_path}. Save settings in Jarvis UI first.")
    raw = json.loads(config_path.read_text(encoding="utf-8"))
    cfg = normalize_config(raw)
    if cfg["api_id"] <= 0 or len(cfg["api_hash"]) < 10 or not cfg["target_phone"].startswith("+"):
        raise ValueError(f"Invalid Telegram config in {config_path}")
    return cfg


def is_in_quiet_hours(cfg: dict[str, Any], now_dt: datetime | None = None) -> bool:
    qh = cfg.get("quiet_hours") or {}
    if not qh.get("enabled", False):
        return False
    try:
        start_s = str(qh.get("start") or "23:30")
        end_s = str(qh.get("end") or "06:00")
        sh, sm = [int(x) for x in start_s.split(":", 1)]
        eh, em = [int(x) for x in end_s.split(":", 1)]
        now = now_dt or datetime.now()
        cur_m = now.hour * 60 + now.minute
        start_m = sh * 60 + sm
        end_m = eh * 60 + em
        if start_m == end_m:
            return False
        if start_m < end_m:
            return start_m <= cur_m < end_m
        return cur_m >= start_m or cur_m < end_m
    except Exception:
        return False


def _day_matches(days_rule: str, now_dt: datetime) -> bool:
    rule = (days_rule or "daily").strip().lower()
    wd = now_dt.weekday()
    if rule in ("daily", "all", "everyday"):
        return True
    if rule in ("weekdays", "mon-fri", "workdays"):
        return wd < 5
    if rule in ("weekends", "sat-sun"):
        return wd >= 5
    return True


def pcm_rms(pcm_bytes: bytes) -> float:
    count = len(pcm_bytes) // 2
    if count == 0:
        return 0.0
    samples = struct.unpack(f"<{count}h", pcm_bytes[: count * 2])
    mean_sq = sum(s * s for s in samples) / count
    return math.sqrt(mean_sq)


def write_wav(pcm_bytes: bytes, out_path: Path, sample_rate: int = 48000, channels: int = 2) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)


def probe_duration(audio_path: Path, text: str) -> float:
    ffprobe = shutil.which("ffprobe")
    if ffprobe and audio_path.exists():
        try:
            proc = subprocess.run(
                [
                    ffprobe,
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "default=noprint_wrappers=1:nokey=1",
                    str(audio_path),
                ],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                val = float(proc.stdout.strip())
                if val > 0:
                    return val
        except Exception:
            pass
    return max(2.0, min(28.0, len(text) / 14.0))


async def synth_cached_tts(text: str, lang: str = "hi") -> tuple[Path, float, bool]:
    cleaned = " ".join(text.split()).strip()[:520]
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(f"gtts|{lang}|{cleaned}".encode("utf-8")).hexdigest()[:16]
    mp3_path = CACHE_DIR / f"reply_{key}.mp3"

    if mp3_path.exists() and mp3_path.stat().st_size > 256:
        return mp3_path, probe_duration(mp3_path, cleaned), True

    tmp_mp3 = mp3_path.with_suffix(".tmp.mp3")

    def _run() -> None:
        from gtts import gTTS

        gTTS(text=cleaned, lang=lang).save(str(tmp_mp3))

    await asyncio.to_thread(_run)
    os.replace(tmp_mp3, mp3_path)
    return mp3_path, probe_duration(mp3_path, cleaned), False


class BrainWorkerClient:
    def __init__(self, brain_python: str = "python", worker_script: Path = WORKER_SCRIPT) -> None:
        self.brain_python = brain_python
        self.worker_script = worker_script
        self.proc: asyncio.subprocess.Process | None = None
        self._lock = asyncio.Lock()

    async def start(self) -> dict[str, Any]:
        if not self.worker_script.exists():
            raise FileNotFoundError(f"Brain worker not found: {self.worker_script}")
        self.proc = await asyncio.create_subprocess_exec(
            self.brain_python,
            str(self.worker_script),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            cwd=str(self.worker_script.parent),
        )
        assert self.proc.stdout is not None
        deadline = time.monotonic() + 45.0
        info: dict[str, Any] | None = None
        while time.monotonic() < deadline:
            remaining = max(0.5, deadline - time.monotonic())
            raw = await asyncio.wait_for(self.proc.stdout.readline(), timeout=remaining)
            if not raw:
                break
            line = raw.decode("utf-8", errors="replace").strip()
            if not line.startswith("{"):
                continue
            try:
                parsed = json.loads(line)
                if isinstance(parsed, dict):
                    info = parsed
                    break
            except json.JSONDecodeError:
                continue
        if not info:
            raise RuntimeError("Brain worker exited before sending ready JSON.")
        log(
            "OK",
            f"Mark LIX Brain ready: {info.get('plugins_count', 0)} plugins | "
            f"Gemini={info.get('has_gemini')} | Dispatcher={info.get('has_dispatcher')}",
        )
        return info

    async def request(self, payload: dict[str, Any], timeout: float = 18.0) -> dict[str, Any]:
        async with self._lock:
            if self.proc is None or self.proc.stdin is None or self.proc.stdout is None:
                raise RuntimeError("Brain worker is not running.")
            line = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
            self.proc.stdin.write(line)
            await self.proc.stdin.drain()
            raw = await asyncio.wait_for(self.proc.stdout.readline(), timeout=timeout)
            if not raw:
                raise RuntimeError("Brain worker closed unexpectedly.")
            return json.loads(raw.decode("utf-8", errors="replace"))

    async def close(self) -> None:
        if self.proc is not None and self.proc.returncode is None:
            try:
                await self.request({"cmd": "shutdown"}, timeout=2.0)
            except Exception:
                self.proc.terminate()
            try:
                await asyncio.wait_for(self.proc.wait(), timeout=3.0)
            except Exception:
                self.proc.kill()


@dataclass
class VoiceTurnBuffer:
    energy_threshold: float = 180.0
    silence_seconds: float = 0.75
    min_speech_seconds: float = 0.35
    max_speech_seconds: float = 9.0
    sample_rate: int = 48000
    channels: int = 2

    def __post_init__(self) -> None:
        self.buf = bytearray()
        self.speaking = False
        self.speech_started_at = 0.0
        self.last_voice_at = 0.0

    def reset(self) -> None:
        self.buf.clear()
        self.speaking = False
        self.speech_started_at = 0.0
        self.last_voice_at = 0.0

    def feed(self, pcm: bytes) -> bytes | None:
        now = time.monotonic()
        rms = pcm_rms(pcm)

        if rms >= self.energy_threshold:
            if not self.speaking:
                self.speaking = True
                self.speech_started_at = now
                self.buf.clear()
            self.last_voice_at = now
            self.buf.extend(pcm)
            if now - self.speech_started_at >= self.max_speech_seconds:
                out = bytes(self.buf) if len(self.buf) >= 12000 else None
                self.reset()
                return out
            return None

        if self.speaking:
            self.buf.extend(pcm)
            if now - self.last_voice_at >= self.silence_seconds:
                dur = now - self.speech_started_at
                out = bytes(self.buf) if (dur >= self.min_speech_seconds and len(self.buf) >= 12000) else None
                self.reset()
                return out
        return None


def _sample_guardian_event(g_cfg: dict[str, Any], prev_online: bool | None) -> tuple[str | None, bool | None]:
    online = prev_online
    if g_cfg.get("internet_alert", True):
        try:
            import socket

            with socket.create_connection(("1.1.1.1", 53), timeout=1.2):
                now_online = True
        except Exception:
            now_online = False
        if prev_online is True and now_online is False:
            return "Internet connection drop ho gaya hai sir.", now_online
        if prev_online is False and now_online is True:
            return "Internet connection wapas aa gaya hai sir.", now_online
        online = now_online

    try:
        import psutil

        batt = psutil.sensors_battery()
        if batt is not None and not batt.power_plugged and int(batt.percent) <= int(g_cfg.get("low_battery_pct", 20)):
            return f"Laptop battery {int(batt.percent)} percent reh gayi hai, charger laga lijiye.", online

        ram_pct = int(psutil.virtual_memory().percent)
        if ram_pct >= int(g_cfg.get("high_ram_pct", 88)):
            return f"RAM usage {ram_pct} percent tak pahunch gaya hai sir.", online

        cpu_pct = int(psutil.cpu_percent(interval=0.2))
        if cpu_pct >= int(g_cfg.get("high_cpu_pct", 92)):
            return f"CPU load {cpu_pct} percent par hai sir.", online
    except Exception:
        pass

    return None, online


async def run_dry_run(brain_python: str, say_text: str = "") -> bool:
    if shutil.which("ffmpeg") is None:
        log("ERROR", "ffmpeg not found on PATH.")
        return False
    cfg = load_call_config()
    if say_text.strip():
        mp3_path, dur, cached = await synth_cached_tts(say_text.strip(), lang=cfg.get("default_lang", "hi"))
        log("OK", f"TTS synthesized: {mp3_path.name} ({dur:.1f}s, cached={cached})")
        return True

    worker = BrainWorkerClient(brain_python=brain_python)
    try:
        await worker.start()
        news_res = await worker.request({"cmd": "news"})
        reply = news_res.get("reply", "")
        log("INFO", f"News sample ({len(reply)} chars): {reply[:140]}...")
        mp3_path, dur, cached = await synth_cached_tts(reply[:240] or "Jarvis ready hai sir")
        log("OK", f"Dry-run passed! Audio={mp3_path.name} ({dur:.1f}s, cached={cached})")
        return True
    finally:
        await worker.close()


async def run_live_bridge(mode: str, brain_python: str, delay_min: float = 0.0, custom_say: str = "") -> None:
    if shutil.which("ffmpeg") is None:
        log("ERROR", "ffmpeg not found on PATH.")
        return

    cfg = load_call_config()
    worker = BrainWorkerClient(brain_python=brain_python)
    await worker.start()

    from pytgcalls import PyTgCalls, filters, types
    from telethon import TelegramClient

    client = TelegramClient(str(DEFAULT_SESSION_PATH), int(cfg["api_id"]), str(cfg["api_hash"]))
    calls = PyTgCalls(client)
    vad = VoiceTurnBuffer()
    active_chat_id: int | None = None
    is_speaking_until = 0.0
    turn_lock = asyncio.Lock()
    call_op_lock = asyncio.Lock()

    await client.start()
    me_target = await client.get_entity(cfg["target_phone"])
    allowed_user_id = me_target.id
    log("OK", "Strict Caller-ID Lock enabled (only your whitelisted main Telegram account is allowed).")

    async def speak_on_call(chat_id: int, text: str, lang: str | None = None) -> None:
        nonlocal is_speaking_until
        if not text.strip():
            return
        use_lang = lang or cfg.get("default_lang", "hi")
        mp3_path, dur, cached = await synth_cached_tts(text, lang=use_lang)
        log("INFO", f"Jarvis speaking ({dur:.1f}s, cached={cached}): {text[:90]}")
        is_speaking_until = time.monotonic() + dur + 0.35
        vad.reset()
        await calls.play(chat_id, str(mp3_path))
        await asyncio.sleep(dur + 0.25)

    async def place_outgoing_call(
        call_mode: str = "call",
        greeting: str = "Namaste sir, Jarvis online hai.",
        reason: str = "manual",
        ignore_quiet: bool = False,
    ) -> None:
        nonlocal active_chat_id
        cur_cfg = load_call_config()
        if not ignore_quiet and is_in_quiet_hours(cur_cfg):
            log("INFO", f"Skipped '{reason}' call due to Quiet Hours.")
            append_call_history({
                "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "mode": call_mode,
                "reason": reason,
                "status": "skipped_quiet_hours",
            })
            return

        if active_chat_id is not None or call_op_lock.locked():
            log("INFO", f"Skipped '{reason}' call because another call is already active.")
            return

        async with call_op_lock:
            timeout_s = float(cur_cfg.get("call_timeout_s", 60))
            active_chat_id = allowed_user_id
            log("INFO", f"Dialing main phone in '{call_mode}' mode ({reason}, timeout={int(timeout_s)}s)...")
            try:
                await asyncio.wait_for(
                    calls.record(
                        allowed_user_id,
                        types.RecordStream(audio=True, audio_parameters=types.AudioQuality.HIGH),
                    ),
                    timeout=timeout_s,
                )
                await speak_on_call(allowed_user_id, greeting, lang=cur_cfg.get("default_lang", "hi"))
                if call_mode == "news":
                    try:
                        news_res = await asyncio.wait_for(worker.request({"cmd": "news"}, timeout=10.0), timeout=11.0)
                        news_text = news_res.get("reply") or ""
                    except Exception:
                        news_text = ""
                    if news_text:
                        await speak_on_call(allowed_user_id, news_text, lang=cur_cfg.get("default_lang", "hi"))
                    else:
                        await speak_on_call(allowed_user_id, "Sir, abhi news fetch nahi ho paayi.", lang=cur_cfg.get("default_lang", "hi"))
                append_call_history({
                    "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "mode": call_mode,
                    "reason": reason,
                    "status": "connected",
                })
                log("INFO", "Two-way conversation active! Speak on your phone.")
            except Exception as exc:
                err_name = type(exc).__name__
                active_chat_id = None
                try:
                    await calls.leave_call(allowed_user_id, close=True)
                except Exception:
                    pass
                append_call_history({
                    "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "mode": call_mode,
                    "reason": reason,
                    "status": f"failed_{err_name}",
                })
                log("WARN", f"Call ended/timed out ({err_name}): {exc}")

    async def handle_utterance(chat_id: int, pcm_bytes: bytes) -> None:
        async with turn_lock:
            TMP_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
            wav_path = TMP_AUDIO_DIR / f"turn_{int(time.time() * 1000)}.wav"
            write_wav(pcm_bytes, wav_path, sample_rate=vad.sample_rate, channels=vad.channels)
            try:
                res = await worker.request({"cmd": "audio", "wav_path": str(wav_path)})
            finally:
                wav_path.unlink(missing_ok=True)

            transcript = str(res.get("transcript") or "").strip()
            reply = str(res.get("reply") or "").strip()
            tool = res.get("tool")
            if not transcript:
                return

            log("USER", f"Heard: {transcript} (tool={tool})")
            if any(k in transcript.lower() for k in HANGUP_KEYWORDS):
                await speak_on_call(chat_id, "Theek hai sir, call disconnect kar raha hoon.")
                await calls.leave_call(chat_id, close=True)
                return

            if reply:
                await speak_on_call(chat_id, reply)

    @calls.on_update(filters.stream_frame(types.Direction.INCOMING, types.Device.MICROPHONE))
    async def on_audio_frame(_: PyTgCalls, update: types.StreamFrames) -> None:
        if update.chat_id != allowed_user_id:
            return
        if time.monotonic() < is_speaking_until or turn_lock.locked():
            return
        for frame in getattr(update, "frames", []) or []:
            raw = getattr(frame, "frame", b"")
            if not raw:
                continue
            completed = vad.feed(raw)
            if completed:
                asyncio.create_task(handle_utterance(update.chat_id, completed))

    @calls.on_update(filters.chat_update(types.ChatUpdate.Status.INCOMING_CALL))
    async def on_incoming_call(_: PyTgCalls, update: types.ChatUpdate) -> None:
        nonlocal active_chat_id
        if update.chat_id != allowed_user_id:
            log("WARN", "Blocked unauthorized incoming call.")
            try:
                await calls.leave_call(update.chat_id, close=True)
            except Exception:
                pass
            return

        log("INFO", "Incoming call from your main phone! Accepting...")
        active_chat_id = update.chat_id
        await calls.record(
            update.chat_id,
            types.RecordStream(audio=True, audio_parameters=types.AudioQuality.HIGH),
        )
        append_call_history({
            "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "mode": "incoming",
            "reason": "mobile_ring",
            "status": "answered",
        })
        await speak_on_call(update.chat_id, "Namaste sir, Jarvis bol raha hai. Bataiye kya karna hai?")

    @calls.on_update(filters.chat_update(types.ChatUpdate.Status.DISCARDED_CALL))
    async def on_call_ended(_: PyTgCalls, update: types.ChatUpdate) -> None:
        nonlocal active_chat_id
        if update.chat_id == active_chat_id:
            log("INFO", "Call ended. Returning to standby.")
            active_chat_id = None
            vad.reset()

    async def scheduler_loop() -> None:
        fired_today: set[str] = set()
        last_day_str = datetime.now().strftime("%Y-%m-%d")
        last_guardian_alert = -1e9
        prev_online: bool | None = None

        while True:
            await asyncio.sleep(15.0)
            now_dt = datetime.now()
            day_str = now_dt.strftime("%Y-%m-%d")
            if day_str != last_day_str:
                last_day_str = day_str
                fired_today.clear()

            try:
                cur_cfg = load_call_config()
            except Exception:
                continue

            hhmm = now_dt.strftime("%H:%M")
            for idx, rule in enumerate(cur_cfg.get("schedules") or []):
                if not isinstance(rule, dict) or not rule.get("enabled", True):
                    continue
                r_time = str(rule.get("time") or "").strip()
                r_days = str(rule.get("days") or "daily").strip()
                r_mode = str(rule.get("mode") or "call").strip()
                r_msg = str(rule.get("message") or "Scheduled call from Jarvis sir.").strip()
                r_id = str(rule.get("id") or f"rule_{idx}_{r_time}")
                key = f"{day_str}:{r_id}:{r_time}"
                if r_time == hhmm and _day_matches(r_days, now_dt) and key not in fired_today:
                    fired_today.add(key)
                    asyncio.create_task(
                        place_outgoing_call(call_mode=r_mode, greeting=r_msg, reason=f"schedule:{r_time}", ignore_quiet=False)
                    )

            g_cfg = cur_cfg.get("guardian") or {}
            if g_cfg.get("enabled", False):
                cd_s = float(g_cfg.get("cooldown_min", 30)) * 60.0
                if (time.monotonic() - last_guardian_alert) >= cd_s:
                    alert_msg, prev_online = await asyncio.to_thread(_sample_guardian_event, g_cfg, prev_online)
                    if alert_msg:
                        last_guardian_alert = time.monotonic()
                        g_mode = str(g_cfg.get("call_mode") or "call")
                        asyncio.create_task(
                            place_outgoing_call(call_mode=g_mode, greeting=alert_msg, reason="guardian_alert", ignore_quiet=False)
                        )

    await calls.start()

    try:
        if delay_min > 0:
            sec = delay_min * 60.0
            log("INFO", f"Delay timer set: calling in {delay_min:g} minute(s)...")
            await asyncio.sleep(sec)
            say = custom_say.strip() or "Reminder call from Jarvis sir."
            await place_outgoing_call(
                call_mode=mode if mode in ("call", "news") else "call",
                greeting=say,
                reason=f"delay_{delay_min:g}m",
                ignore_quiet=True,
            )
        elif mode in ("call", "news"):
            say = custom_say.strip() or "Namaste sir, Jarvis online hai."
            await place_outgoing_call(
                call_mode=mode,
                greeting=say,
                reason=f"manual_{mode}",
                ignore_quiet=True,
            )
        elif mode == "schedule":
            log("OK", "Jarvis Auto-Call & Standby Engine running (Schedules + Guardian + Incoming Call).")
        else:
            log("OK", "Jarvis Phone Bridge is on STANDBY. Call 'JARWIS' from your mobile anytime.")

        sched_task = asyncio.create_task(scheduler_loop())
        try:
            while True:
                await asyncio.sleep(0.5)
        finally:
            sched_task.cancel()
    except (KeyboardInterrupt, asyncio.CancelledError):
        log("WARN", "Shutting down Jarvis Phone Bridge...")
    finally:
        if active_chat_id is not None:
            try:
                await calls.leave_call(active_chat_id, close=True)
            except Exception:
                pass
        await client.disconnect()
        await worker.close()
        log("INFO", "Bridge stopped cleanly.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Jarvis Mark LIX - Two-Way Telegram Voice Bridge.")
    parser.add_argument("--call", action="store_true", help="Dial your phone and start two-way Jarvis chat.")
    parser.add_argument("--news", action="store_true", help="Dial your phone, read news, then stay on line.")
    parser.add_argument("--schedule", action="store_true", help="Run scheduled calls, guardian triggers, and incoming standby.")
    parser.add_argument("--delay-min", type=float, default=0.0, help="Wait N minutes before placing call.")
    parser.add_argument("--say", type=str, default="", help="Custom greeting/message for call or dry-run TTS.")
    parser.add_argument("--dry-run", action="store_true", help="Test Brain Worker + TTS without calling.")
    parser.add_argument("--brain-python", default="python", help="Python executable for Jarvis-Mark-LIX.")
    args = parser.parse_args()

    try:
        if args.dry_run:
            ok = asyncio.run(run_dry_run(args.brain_python, say_text=args.say))
            sys.exit(0 if ok else 1)
        if args.schedule:
            mode = "schedule"
        elif args.news:
            mode = "news"
        elif args.call:
            mode = "call"
        else:
            mode = "standby"
        asyncio.run(run_live_bridge(mode=mode, brain_python=args.brain_python, delay_min=args.delay_min, custom_say=args.say))
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()