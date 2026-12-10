"""Jarvis Mark LIX (Human-Mode Voice Bridge) - Neural Edge-TTS + Real-Time Barge-In + Streaming."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sys
import time
import wave
from datetime import datetime
from pathlib import Path
from typing import Any, AsyncIterator

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

BRIDGE_DIR = Path(__file__).resolve().parent
if str(BRIDGE_DIR) not in sys.path:
    sys.path.insert(0, str(BRIDGE_DIR))

from call_latency import CallLatencyStats, TurnTimer
from call_tts import synth_human_tts
from call_vad import AdaptiveVoiceTurnBuffer, pcm_rms

DOWNLOADS_DIR = Path.home() / "Downloads"
DEFAULT_CONFIG_PATH = DOWNLOADS_DIR / "telegram_call_config.json"
DEFAULT_SESSION_PATH = DOWNLOADS_DIR / "jarvis_caller"
HISTORY_PATH = DOWNLOADS_DIR / "telegram_call_history.json"
TMP_AUDIO_DIR = DOWNLOADS_DIR / "call_incoming_tmp"
WORKER_SCRIPT = BRIDGE_DIR / "jarvis_brain_worker.py"
FILLER_PHRASES = ("haan sir", "ji sir", "ek second")

try:
    from call_schedule import day_matches as _cs_day_matches, describe as _cs_describe, due_times, validate_schedules
except ImportError:
    _cs_day_matches = None
    _cs_describe = None
    due_times = None
    validate_schedules = None

HANGUP_KEYWORDS = ("bye", "hang up", "disconnect", "band karo", "call kaat", "phone rakho", "rakh do")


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
    except Exception as exc:
        log("WARN", f"History write failed: {exc}")


def normalize_config(data: dict[str, Any]) -> dict[str, Any]:
    schedules = data.get("schedules") if isinstance(data.get("schedules"), list) else []
    guardian = data.get("guardian") if isinstance(data.get("guardian"), dict) else {}
    quiet = data.get("quiet_hours") if isinstance(data.get("quiet_hours"), dict) else {}

    return {
        "api_id": int(data.get("api_id") or 0),
        "api_hash": str(data.get("api_hash") or "").strip(),
        "target_phone": str(data.get("target_phone") or "").strip(),
        "caller_phone": str(data.get("caller_phone") or "").strip(),
        "default_lang": str(data.get("default_lang") or "hi").strip() or "hi",
        "tts_voice": str(data.get("tts_voice") or "").strip(),
        "tts_rate": str(data.get("tts_rate") or "+10%").strip(),
        "tts_pitch": str(data.get("tts_pitch") or "+0Hz").strip(),
        "barge_in_enabled": bool(data.get("barge_in_enabled", True)),
        "call_timeout_s": max(15, min(180, int(data.get("call_timeout_s") or 60))),
        "auto_restart_bridge": bool(data.get("auto_restart_bridge", True)),
        "filler_delay_s": max(0.3, min(5.0, float(data.get("filler_delay_s") or 1.0))),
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
        sh, sm = [int(x) for x in str(qh.get("start") or "23:30").split(":", 1)]
        eh, em = [int(x) for x in str(qh.get("end") or "06:00").split(":", 1)]
        now = now_dt or datetime.now()
        cur_m, start_m, end_m = now.hour * 60 + now.minute, sh * 60 + sm, eh * 60 + em
        if start_m == end_m:
            return False
        return (start_m <= cur_m < end_m) if start_m < end_m else (cur_m >= start_m or cur_m < end_m)
    except Exception as exc:
        log("WARN", f"Quiet hours parse error: {exc}")
        return False


def _day_matches(days_rule: str, now_dt: datetime) -> bool:
    if _cs_day_matches is not None:
        return _cs_day_matches(days_rule, now_dt)
    rule = (days_rule or "daily").strip().lower()
    wd = now_dt.weekday()
    if rule in ("daily", "all", "everyday"):
        return True
    if rule in ("weekdays", "mon-fri", "workdays"):
        return wd < 5
    if rule in ("weekends", "sat-sun"):
        return wd >= 5
    return True


def write_wav(pcm_bytes: bytes, out_path: Path, sample_rate: int = 48000, channels: int = 2) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)


async def synth_cached_tts(text: str, lang: str = "hi", cfg: dict[str, Any] | None = None) -> tuple[Path, float, bool]:
    """Human-like edge-tts wrapper."""
    c = cfg or {}
    path, dur, cached, _eng = await synth_human_tts(
        text=text,
        lang=lang,
        voice=str(c.get("tts_voice") or ""),
        rate=str(c.get("tts_rate") or "+10%"),
        pitch=str(c.get("tts_pitch") or "+0Hz"),
    )
    return path, dur, cached


async def warm_filler_cache(cfg: dict[str, Any]) -> dict[str, tuple[Path, float]]:
    clips: dict[str, tuple[Path, float]] = {}
    lang = str(cfg.get("default_lang") or "hi")
    for phrase in FILLER_PHRASES:
        try:
            path, dur, _ = await synth_cached_tts(phrase, lang=lang, cfg=cfg)
            clips[phrase] = (path, dur)
        except Exception as exc:
            log("WARN", f"Filler synth failed for '{phrase}': {exc}")
    return clips


def split_for_tts(text: str) -> list[str]:
    cleaned = " ".join((text or "").split()).strip()
    if not cleaned:
        return []
    parts = [p.strip() for p in cleaned.split("।") if p.strip()] if "।" in cleaned else [cleaned]
    chunks: list[str] = []
    for p in parts:
        for sub in p.split(". "):
            sub = sub.strip()
            if sub:
                chunks.append(sub)
    return chunks or [cleaned]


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

    async def ping(self) -> bool:
        try:
            res = await self.request({"cmd": "ping"}, timeout=4.0)
            return bool(res.get("ok"))
        except Exception:
            return False

    async def ensure_warm(self) -> None:
        if self.proc is None or self.proc.returncode is not None:
            await self.start()
            return
        if not await self.ping():
            await self.close()
            await self.start()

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

    async def request_stream(self, payload: dict[str, Any], timeout: float = 20.0) -> AsyncIterator[dict[str, Any]]:
        async with self._lock:
            if self.proc is None or self.proc.stdin is None or self.proc.stdout is None:
                raise RuntimeError("Brain worker is not running.")
            line = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
            self.proc.stdin.write(line)
            await self.proc.stdin.drain()
            done_seen = False
            try:
                while True:
                    raw = await asyncio.wait_for(self.proc.stdout.readline(), timeout=timeout)
                    if not raw:
                        raise RuntimeError("Brain worker closed unexpectedly.")
                    ev = json.loads(raw.decode("utf-8", errors="replace"))
                    if ev.get("event") == "done" or "event" not in ev:
                        done_seen = True
                        yield ev
                        break
                    yield ev
            finally:
                while not done_seen:
                    try:
                        raw = await asyncio.wait_for(self.proc.stdout.readline(), timeout=3.0)
                        if not raw:
                            break
                        ev = json.loads(raw.decode("utf-8", errors="replace"))
                        if ev.get("event") == "done" or "event" not in ev:
                            done_seen = True
                    except Exception:
                        break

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


VoiceTurnBuffer = AdaptiveVoiceTurnBuffer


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
    except Exception as exc:
        log("WARN", f"Guardian telemetry check error: {exc}")

    return None, online


async def run_dry_run(brain_python: str, say_text: str = "") -> bool:
    if shutil.which("ffmpeg") is None:
        log("ERROR", "ffmpeg not found on PATH.")
        return False
    cfg = load_call_config()
    if say_text.strip():
        mp3_path, dur, cached, eng = await synth_human_tts(
            say_text.strip(),
            lang=cfg.get("default_lang", "hi"),
            voice=cfg.get("tts_voice", ""),
            rate=cfg.get("tts_rate", "+10%"),
            pitch=cfg.get("tts_pitch", "+0Hz"),
        )
        log("OK", f"Human TTS [{eng}]: {mp3_path.name} ({dur:.1f}s, cached={cached})")
        return True

    worker = BrainWorkerClient(brain_python=brain_python)
    try:
        await worker.start()
        news_res = await worker.request({"cmd": "news"})
        reply = news_res.get("reply", "")
        log("INFO", f"News sample ({len(reply)} chars): {reply[:140]}...")
        mp3_path, dur, cached, eng = await synth_human_tts(
            reply[:240] or "Haan sir, Jarvis ready hai.",
            lang=cfg.get("default_lang", "hi"),
            voice=cfg.get("tts_voice", ""),
            rate=cfg.get("tts_rate", "+10%"),
        )
        log("OK", f"Dry-run passed [{eng}]! Audio={mp3_path.name} ({dur:.1f}s, cached={cached})")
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
    filler_clips = await warm_filler_cache(cfg)
    latency_stats = CallLatencyStats()
    turn_counter = 0

    from pytgcalls import PyTgCalls, filters, types
    from telethon import TelegramClient

    client = TelegramClient(str(DEFAULT_SESSION_PATH), int(cfg["api_id"]), str(cfg["api_hash"]))
    calls = PyTgCalls(client)
    vad = AdaptiveVoiceTurnBuffer()
    active_chat_id: int | None = None
    is_speaking = False
    barge_in_event = asyncio.Event()
    turn_lock = asyncio.Lock()
    call_op_lock = asyncio.Lock()

    await client.start()
    me_target = await client.get_entity(cfg["target_phone"])
    allowed_user_id = me_target.id
    log("OK", "Human-Mode Voice Bridge Ready (Neural Edge-TTS + Real-Time Barge-In + Caller-ID Lock).")

    async def stop_playback_now(chat_id: int) -> None:
        for method_name in ("pause", "pause_stream", "mute_stream"):
            fn = getattr(calls, method_name, None)
            if callable(fn):
                try:
                    await fn(chat_id)
                    return
                except Exception:
                    continue

    async def play_audio_file(
        chat_id: int,
        mp3_path: Path,
        dur: float,
        timer: TurnTimer | None = None,
        is_first_reply: bool = False,
    ) -> bool:
        nonlocal is_speaking
        barge_in_event.clear()
        is_speaking = True
        try:
            await calls.play(chat_id, str(mp3_path))
            if timer is not None and is_first_reply:
                timer.mark_playing()
            try:
                await asyncio.wait_for(barge_in_event.wait(), timeout=dur + 0.15)
                log("INFO", "Barge-in detected! Jarvis chup hokar tumhari baat sun raha hai...")
                await stop_playback_now(chat_id)
                return False
            except asyncio.TimeoutError:
                return True
        finally:
            is_speaking = False

    async def speak_chunks_pipelined(
        chat_id: int,
        chunks: list[str],
        lang: str | None = None,
        timer: TurnTimer | None = None,
    ) -> None:
        clean_chunks = [c.strip() for c in chunks if c and c.strip()]
        if not clean_chunks:
            return
        use_lang = lang or cfg.get("default_lang", "hi")
        queue: asyncio.Queue[tuple[int, str, Path, float, bool] | None] = asyncio.Queue(maxsize=2)
        cancelled = False

        async def _producer() -> None:
            for idx, chunk in enumerate(clean_chunks):
                if cancelled:
                    break
                mp3_path, dur, cached = await synth_cached_tts(chunk, lang=use_lang, cfg=cfg)
                if timer is not None and idx == 0:
                    timer.mark_tts_first_audio()
                await queue.put((idx, chunk, mp3_path, dur, cached))
            await queue.put(None)

        prod_task = asyncio.create_task(_producer())
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                idx, chunk, mp3_path, dur, cached = item
                log("INFO", f"Jarvis [{idx + 1}/{len(clean_chunks)}] ({dur:.1f}s): {chunk[:90]}")
                ok = await play_audio_file(chat_id, mp3_path, dur, timer=timer, is_first_reply=(idx == 0))
                if not ok:
                    cancelled = True
                    break
        finally:
            cancelled = True
            prod_task.cancel()
            try:
                await prod_task
            except BaseException:
                pass

    async def speak_on_call(chat_id: int, text: str, lang: str | None = None, timer: TurnTimer | None = None) -> None:
        await speak_chunks_pipelined(chat_id, split_for_tts(text), lang=lang, timer=timer)

    async def place_outgoing_call(
        call_mode: str = "call",
        greeting: str = "Haan sir, Jarvis bol raha hoon. Bataiye kya kaam hai?",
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
            await worker.ensure_warm()
            timeout_s = float(cur_cfg.get("call_timeout_s", 60))
            active_chat_id = allowed_user_id
            vad.reset_all()
            log("INFO", f"Dialing your phone in '{call_mode}' mode ({reason}, timeout={int(timeout_s)}s)...")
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
                    except Exception as exc:
                        log("WARN", f"News fetch failed on call: {exc}")
                        news_text = ""
                    await speak_on_call(
                        allowed_user_id,
                        news_text or "Sir, abhi news fetch nahi ho paayi.",
                        lang=cur_cfg.get("default_lang", "hi"),
                    )
                append_call_history({
                    "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "mode": call_mode,
                    "reason": reason,
                    "status": "connected",
                })
                log("INFO", "Human-Mode conversation active! Bolna shuru karo (beech mein tok bhi sakte ho).")
            except Exception as exc:
                err_name = type(exc).__name__
                active_chat_id = None
                try:
                    await calls.leave_call(allowed_user_id, close=True)
                except Exception as leave_exc:
                    log("WARN", f"Leave call error after failure: {leave_exc}")
                append_call_history({
                    "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "mode": call_mode,
                    "reason": reason,
                    "status": f"failed_{err_name}",
                })
                log("WARN", f"Call ended/timed out ({err_name}): {exc}")

    async def _filler_watchdog(chat_id: int, delay_s: float, stop_evt: asyncio.Event, timer: TurnTimer) -> None:
        try:
            await asyncio.wait_for(stop_evt.wait(), timeout=delay_s)
            return
        except asyncio.TimeoutError:
            pass
        if stop_evt.is_set() or not filler_clips:
            return
        phrase = FILLER_PHRASES[turn_counter % len(FILLER_PHRASES)]
        clip = filler_clips.get(phrase)
        if clip:
            mp3_path, dur = clip
            timer.filler_played = True
            await play_audio_file(chat_id, mp3_path, dur)

    async def handle_utterance(chat_id: int, pcm_bytes: bytes) -> None:
        nonlocal turn_counter
        async with turn_lock:
            turn_counter += 1
            timer = TurnTimer(turn_id=turn_counter)
            TMP_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
            wav_path = TMP_AUDIO_DIR / f"turn_{int(time.time() * 1000)}.wav"
            write_wav(pcm_bytes, wav_path, sample_rate=vad.sample_rate, channels=vad.channels)

            stop_filler = asyncio.Event()
            filler_task = asyncio.create_task(
                _filler_watchdog(chat_id, float(cfg.get("filler_delay_s", 1.0)), stop_filler, timer)
            )

            use_lang = cfg.get("default_lang", "hi")
            audio_queue: asyncio.Queue[tuple[int, str, Path, float, bool] | None] = asyncio.Queue(maxsize=2)
            want_hangup = False
            transcript = ""
            tool_used: str | None = None
            sent_count = 0
            interrupted = False

            async def _player_consumer() -> None:
                nonlocal interrupted
                while True:
                    item = await audio_queue.get()
                    if item is None:
                        break
                    idx, chunk, mp3_path, dur, cached = item
                    log("INFO", f"Jarvis stream #{idx + 1} ({dur:.1f}s): {chunk[:90]}")
                    ok = await play_audio_file(chat_id, mp3_path, dur, timer=timer, is_first_reply=(idx == 0))
                    if not ok:
                        interrupted = True
                        break

            player_task = asyncio.create_task(_player_consumer())
            try:
                await worker.ensure_warm()
                async for ev in worker.request_stream({"cmd": "audio_stream", "wav_path": str(wav_path)}):
                    if interrupted:
                        break
                    etype = ev.get("event")
                    if etype == "transcript":
                        timer.mark_stt_done()
                        transcript = str(ev.get("transcript") or "").strip()
                        if not transcript:
                            stop_filler.set()
                            break
                        if any(k in transcript.lower() for k in HANGUP_KEYWORDS):
                            want_hangup = True
                            stop_filler.set()
                            break
                    elif etype == "sentence":
                        chunk = str(ev.get("text") or "").strip()
                        if not chunk:
                            continue
                        if sent_count == 0:
                            timer.mark_llm_first_token()
                            stop_filler.set()
                            await filler_task
                        tool_used = ev.get("tool") or tool_used
                        mp3_path, dur, cached = await synth_cached_tts(chunk, lang=use_lang, cfg=cfg)
                        if sent_count == 0:
                            timer.mark_tts_first_audio()
                        await audio_queue.put((sent_count, chunk, mp3_path, dur, cached))
                        sent_count += 1
                    elif etype == "done":
                        tool_used = ev.get("tool") or tool_used
                        break
            finally:
                stop_filler.set()
                await filler_task
                await audio_queue.put(None)
                await player_task
                wav_path.unlink(missing_ok=True)

            if not transcript:
                return

            log("USER", f"Heard: {transcript} (tool={tool_used})")
            if want_hangup:
                timer.mark_llm_first_token()
                await speak_on_call(chat_id, "Theek hai sir, call rakh raha hoon.", timer=timer)
                await calls.leave_call(chat_id, close=True)

            latency_stats.add(timer)
            log("INFO", f"Turn {timer.turn_id} timing: {timer.format_line()}")

    @calls.on_update(filters.stream_frame(types.Direction.INCOMING, types.Device.MICROPHONE))
    async def on_audio_frame(_: PyTgCalls, update: types.StreamFrames) -> None:
        if update.chat_id != allowed_user_id:
            return
        for frame in getattr(update, "frames", []) or []:
            raw = getattr(frame, "frame", b"")
            if not raw:
                continue
            if is_speaking:
                if cfg.get("barge_in_enabled", True) and pcm_rms(raw) >= max(vad.current_threshold() * 1.35, 280.0):
                    barge_in_event.set()
                    vad.feed(raw)
                continue
            if turn_lock.locked():
                continue
            completed, _ = vad.feed(raw)
            if completed:
                asyncio.create_task(handle_utterance(update.chat_id, completed))

    @calls.on_update(filters.chat_update(types.ChatUpdate.Status.INCOMING_CALL))
    async def on_incoming_call(_: PyTgCalls, update: types.ChatUpdate) -> None:
        nonlocal active_chat_id
        if update.chat_id != allowed_user_id:
            log("WARN", "Blocked unauthorized incoming call.")
            try:
                await calls.leave_call(update.chat_id, close=True)
            except Exception as leave_exc:
                log("WARN", f"Failed rejecting unauthorized call: {leave_exc}")
            return

        log("INFO", "Incoming call from your main phone! Accepting...")
        active_chat_id = update.chat_id
        vad.reset_all()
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
        await speak_on_call(update.chat_id, "Haan sir, Jarvis bol raha hoon. Bataiye?")

    @calls.on_update(filters.chat_update(types.ChatUpdate.Status.DISCARDED_CALL))
    async def on_call_ended(_: PyTgCalls, update: types.ChatUpdate) -> None:
        nonlocal active_chat_id
        if update.chat_id == active_chat_id:
            log("INFO", "Call ended. Returning to standby.")
            log("INFO", latency_stats.summary_text())
            active_chat_id = None
            vad.reset_turn()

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
            except Exception as cfg_exc:
                log("WARN", f"Config reload skipped in scheduler: {cfg_exc}")
                continue

            sched_list = cur_cfg.get("schedules") or []
            if validate_schedules is not None:
                problems = validate_schedules(sched_list)
                if problems != getattr(scheduler_loop, "_last_problems", None):
                    scheduler_loop._last_problems = problems
                    for pr in problems:
                        log("WARN", f"Schedule problem -> {pr}")
                sig = repr(sched_list)
                if sig != getattr(scheduler_loop, "_last_sig", None):
                    scheduler_loop._last_sig = sig
                    for i, rl in enumerate(sched_list):
                        if isinstance(rl, dict) and rl.get("enabled", True):
                            desc = _cs_describe(rl) if _cs_describe else str(rl.get("time", ""))
                            log("INFO", f"Schedule loaded: {rl.get('id') or 'rule_' + str(i + 1)} -> {desc} [{rl.get('mode') or 'call'}]")

            hhmm = now_dt.strftime("%H:%M")
            for idx, rule in enumerate(sched_list):
                if not isinstance(rule, dict) or not rule.get("enabled", True):
                    continue
                r_days = rule.get("days") or "daily"
                r_mode = str(rule.get("mode") or "call").strip()
                r_msg = str(rule.get("message") or "Scheduled call from Jarvis sir.").strip()
                r_ignore_quiet = bool(rule.get("ignore_quiet", False))
                due = due_times(rule, now_dt) if due_times is not None else (
                    [str(rule.get("time") or "").strip()] if (str(rule.get("time") or "").strip() == hhmm and _day_matches(str(r_days), now_dt)) else []
                )
                for r_time in due:
                    r_id = str(rule.get("id") or f"rule_{idx}")
                    key = f"{day_str}:{r_id}:{r_time}"
                    if key in fired_today:
                        continue
                    fired_today.add(key)
                    log("INFO", f"Schedule due: {r_id} at {r_time} ({r_mode})")
                    asyncio.create_task(
                        place_outgoing_call(call_mode=r_mode, greeting=r_msg, reason=f"schedule:{r_time}", ignore_quiet=r_ignore_quiet)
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
            say = custom_say.strip() or "Haan sir, Jarvis bol raha hoon. Bataiye kya kaam hai?"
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
            except Exception as leave_exc:
                log("WARN", f"Cleanup leave_call error: {leave_exc}")
        log("INFO", latency_stats.summary_text())
        await client.disconnect()
        await worker.close()
        log("INFO", "Bridge stopped cleanly.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Jarvis Mark LIX - Human-Mode Telegram Voice Bridge.")
    parser.add_argument("--call", action="store_true", help="Dial your phone and start two-way Jarvis chat.")
    parser.add_argument("--news", action="store_true", help="Dial your phone, read news, then stay on line.")
    parser.add_argument("--schedule", action="store_true", help="Run scheduled calls, guardian triggers, and incoming standby.")
    parser.add_argument("--delay-min", type=float, default=0.0, help="Wait N minutes before placing call.")
    parser.add_argument("--say", type=str, default="", help="Custom greeting/message for call or dry-run TTS.")
    parser.add_argument("--dry-run", action="store_true", help="Test Brain Worker + Human TTS without calling.")
    parser.add_argument("--brain-python", default="python", help="Python executable for Jarvis-Mark-LIX.")
    args = parser.parse_args()

    try:
        if args.dry_run:
            ok = asyncio.run(run_dry_run(args.brain_python, say_text=args.say))
            sys.exit(0 if ok else 1)
        mode = "schedule" if args.schedule else ("news" if args.news else ("call" if args.call else "standby"))
        asyncio.run(run_live_bridge(mode=mode, brain_python=args.brain_python, delay_min=args.delay_min, custom_say=args.say))
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()