"""Ultra-Fast Human TTS: edge-tts (Neural) -> gTTS fallback + <1ms miniaudio duration (NO ffprobe lag)."""
from __future__ import annotations

import asyncio
import hashlib
import os
from pathlib import Path

DOWNLOADS_DIR = Path.home() / "Downloads"
CACHE_DIR = DOWNLOADS_DIR / "call_audio_cache"

DEFAULT_VOICES = {
    "hi": "hi-IN-MadhurNeural",
    "en": "en-IN-PrabhatNeural",
}


def probe_duration(audio_path: Path, text: str) -> float:
    """In-process <1ms MP3 duration (no slow ffprobe.exe subprocess)."""
    if audio_path.exists():
        try:
            import miniaudio

            info = miniaudio.mp3_get_file_info(str(audio_path))
            if info and getattr(info, "duration", 0) > 0:
                return float(info.duration)
        except Exception:
            pass
        # Fast fallback: edge-tts 48kbps MP3 ~ 6000 bytes/sec
        try:
            size = audio_path.stat().st_size
            if size > 512:
                return max(0.6, min(28.0, size / 6000.0))
        except Exception:
            pass
    return max(0.8, min(28.0, len(text) / 16.0))


async def _synth_edge_tts(text: str, out_path: Path, voice: str, rate: str, pitch: str) -> None:
    import edge_tts

    comm = edge_tts.Communicate(text=text, voice=voice, rate=rate, pitch=pitch)
    await comm.save(str(out_path))


def _synth_gtts_sync(text: str, out_path: Path, lang: str) -> None:
    from gtts import gTTS

    gTTS(text=text, lang=lang).save(str(out_path))


async def synth_human_tts(
    text: str,
    lang: str = "hi",
    voice: str = "",
    rate: str = "+12%",
    pitch: str = "+0Hz",
) -> tuple[Path, float, bool, str]:
    """Return (mp3_path, duration_s, from_cache, engine_used)."""
    cleaned = " ".join((text or "").split()).strip()[:520]
    if not cleaned:
        cleaned = "Haan sir."
    use_voice = (voice or "").strip() or DEFAULT_VOICES.get(lang, "hi-IN-MadhurNeural")
    use_rate = (rate or "+12%").strip()
    use_pitch = (pitch or "+0Hz").strip()

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(f"edge|{use_voice}|{use_rate}|{use_pitch}|{cleaned}".encode("utf-8")).hexdigest()[:16]
    mp3_path = CACHE_DIR / f"human_{key}.mp3"

    if mp3_path.exists() and mp3_path.stat().st_size > 256:
        return mp3_path, probe_duration(mp3_path, cleaned), True, "edge-tts(cache)"

    tmp_mp3 = mp3_path.with_suffix(".tmp.mp3")
    try:
        await asyncio.wait_for(_synth_edge_tts(cleaned, tmp_mp3, use_voice, use_rate, use_pitch), timeout=5.0)
        if tmp_mp3.exists() and tmp_mp3.stat().st_size > 256:
            os.replace(tmp_mp3, mp3_path)
            return mp3_path, probe_duration(mp3_path, cleaned), False, "edge-tts"
    except Exception:
        if tmp_mp3.exists():
            tmp_mp3.unlink(missing_ok=True)

    # Fallback: gTTS
    fb_key = hashlib.sha256(f"gtts|{lang}|{cleaned}".encode("utf-8")).hexdigest()[:16]
    fb_path = CACHE_DIR / f"reply_{fb_key}.mp3"
    if fb_path.exists() and fb_path.stat().st_size > 256:
        return fb_path, probe_duration(fb_path, cleaned), True, "gtts(cache)"

    fb_tmp = fb_path.with_suffix(".tmp.mp3")
    await asyncio.to_thread(_synth_gtts_sync, cleaned, fb_tmp, lang)
    os.replace(fb_tmp, fb_path)
    return fb_path, probe_duration(fb_path, cleaned), False, "gtts"