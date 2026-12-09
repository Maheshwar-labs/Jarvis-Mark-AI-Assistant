from __future__ import annotations
import math, sys, time

_CLICKABLE_TYPES = (
    "ButtonControl",
    "CheckBoxControl",
    "RadioButtonControl",
    "ComboBoxControl",
    "TabItemControl",
    "HyperlinkControl",
)

class UIAutomationMagnet:
    """Lightweight throttled Windows UIAutomation magnetic target snapper."""

    def __init__(self, radius_px: float = 42.0, strength: float = 0.28, min_interval_s: float = 0.12):
        self.radius_px = float(radius_px)
        self.strength = max(0.0, min(0.85, float(strength)))
        self.min_interval_s = float(min_interval_s)
        self._last_query_t = 0.0
        self._cached_target: tuple[float, float] | None = None
        self._available = sys.platform == "win32"
        self._uia = None
        if self._available:
            try:
                import uiautomation as auto
                self._uia = auto
            except Exception:
                self._available = False

    def _query_target(self, x: float, y: float) -> tuple[float, float] | None:
        if not self._available or self._uia is None:
            return None
        try:
            ctrl = self._uia.ControlFromPoint(int(round(x)), int(round(y)))
            cur = ctrl
            for _ in range(4):
                if cur is None:
                    break
                ctype = getattr(cur, "ControlTypeName", "") or ""
                rect = getattr(getattr(cur, "BoundingRectangle", None), "__dict__", None)
                if rect is None and hasattr(cur, "BoundingRectangle"):
                    br = cur.BoundingRectangle
                    left, top, right, bottom = br.left, br.top, br.right, br.bottom
                else:
                    return None
                w = right - left
                h = bottom - top
                if ctype in _CLICKABLE_TYPES and 6 <= w <= 420 and 6 <= h <= 160:
                    cx = (left + right) * 0.5
                    cy = (top + bottom) * 0.5
                    if math.hypot(cx - x, cy - y) <= self.radius_px:
                        return (cx, cy)
                cur = cur.GetParentControl()
        except Exception:
            return None
        return None

    def snap(self, x: float, y: float, now: float | None = None, enabled: bool = True) -> tuple[float, float, bool]:
        if not enabled or not self._available or self.strength <= 0.0:
            return float(x), float(y), False
        t = time.monotonic() if now is None else float(now)
        if (t - self._last_query_t) >= self.min_interval_s:
            self._last_query_t = t
            self._cached_target = self._query_target(x, y)
        tgt = self._cached_target
        if tgt is None:
            return float(x), float(y), False
        tx, ty = tgt
        dist = math.hypot(tx - x, ty - y)
        if dist > self.radius_px or dist < 0.5:
            return float(x), float(y), (dist < 0.5)
        k = self.strength * (1.0 - (dist / max(1.0, self.radius_px)) * 0.5)
        return (x + (tx - x) * k, y + (ty - y) * k, True)
