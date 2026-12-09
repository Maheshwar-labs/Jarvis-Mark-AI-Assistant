from __future__ import annotations
from dataclasses import dataclass
from collections import deque
import time

@dataclass(slots=True)
class SensorFrame:
    t_ns: int
    t_src_ns: int | None
    source: str
    seq: int
    ch: tuple[float, ...]
    quality: float = 1.0

class CursorRingBuffer:
    def __init__(self, max_age_s: float = 0.40, maxlen: int = 48):
        self._max_age = max_age_s
        self._buf: deque[tuple[float, float, float]] = deque(maxlen=maxlen)

    def push(self, t: float, x: float, y: float) -> None:
        self._buf.append((t, x, y))
        cutoff = t - self._max_age
        while len(self._buf) > 2 and self._buf[0][0] < cutoff:
            self._buf.popleft()

    def lookup_back(self, t_now: float, lookback_s: float = 0.10) -> tuple[float, float] | None:
        if not self._buf:
            return None
        target_t = t_now - lookback_s
        best = min(self._buf, key=lambda item: abs(item[0] - target_t))
        return (best[1], best[2])

    def clear(self) -> None:
        self._buf.clear()

def monotonic_ns() -> int:
    return time.perf_counter_ns()
