from __future__ import annotations

import statistics
import time
from dataclasses import dataclass, field


@dataclass
class TurnTimer:
    turn_id: int
    vad_end_s: float = field(default_factory=time.perf_counter)
    stt_done_s: float | None = None
    llm_first_token_s: float | None = None
    tts_first_audio_s: float | None = None
    playing_s: float | None = None
    filler_played: bool = False

    def mark_stt_done(self) -> None:
        if self.stt_done_s is None:
            self.stt_done_s = time.perf_counter()

    def mark_llm_first_token(self) -> None:
        if self.llm_first_token_s is None:
            self.llm_first_token_s = time.perf_counter()

    def mark_tts_first_audio(self) -> None:
        if self.tts_first_audio_s is None:
            self.tts_first_audio_s = time.perf_counter()

    def mark_playing(self) -> None:
        if self.playing_s is None:
            self.playing_s = time.perf_counter()

    def _ms(self, t: float | None) -> float | None:
        return None if t is None else round((t - self.vad_end_s) * 1000.0, 1)

    def as_dict(self) -> dict:
        return {
            "turn": self.turn_id,
            "stt_ms": self._ms(self.stt_done_s),
            "llm_first_ms": self._ms(self.llm_first_token_s),
            "tts_first_ms": self._ms(self.tts_first_audio_s),
            "first_audio_ms": self._ms(self.playing_s),
            "filler_played": self.filler_played,
        }

    def format_line(self) -> str:
        d = self.as_dict()
        return (
            f"[stt: {d['stt_ms']}ms] -> [llm: {d['llm_first_ms']}ms] -> "
            f"[tts: {d['tts_first_ms']}ms] -> [playing: {d['first_audio_ms']}ms]"
        )


class CallLatencyStats:
    def __init__(self) -> None:
        self.turns: list[dict] = []

    def add(self, timer: TurnTimer) -> None:
        self.turns.append(timer.as_dict())

    def summary_text(self) -> str:
        vals = [
            float(t["first_audio_ms"])
            for t in self.turns
            if isinstance(t.get("first_audio_ms"), (int, float))
        ]
        if not vals:
            return "Latency summary: no turns."
        return (
            f"Latency summary ({len(vals)} turns): "
            f"avg={round(sum(vals) / len(vals), 1)}ms | "
            f"median={round(statistics.median(vals), 1)}ms"
        )