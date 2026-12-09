from __future__ import annotations
import math

DIRECTIONS = ("UP", "RIGHT", "DOWN", "LEFT")

DEFAULT_RADIAL_ACTIONS: dict[str, dict[str, str]] = {
    "UP":    {"label": "COPY",     "hotkey": "ctrl+c"},
    "RIGHT": {"label": "PASTE",    "hotkey": "ctrl+v"},
    "DOWN":  {"label": "UNDO",     "hotkey": "ctrl+z"},
    "LEFT":  {"label": "DESKTOP",  "hotkey": "win+d"},
}

class StarkRadialSelector:
    """Pure-logic 4-way radial sector resolver for air-gesture marking menu."""

    def __init__(self, deadzone_px: float = 28.0, actions: dict[str, dict[str, str]] | None = None):
        self.deadzone_px = float(deadzone_px)
        self.actions = dict(actions or DEFAULT_RADIAL_ACTIONS)
        self.anchor: tuple[float, float] | None = None
        self.active = False

    def open_at(self, x: float, y: float) -> None:
        self.anchor = (float(x), float(y))
        self.active = True

    def close(self) -> None:
        self.anchor = None
        self.active = False

    def resolve_direction(self, x: float, y: float) -> str | None:
        if not self.active or self.anchor is None:
            return None
        dx = float(x) - self.anchor[0]
        dy = float(y) - self.anchor[1]
        if math.hypot(dx, dy) < self.deadzone_px:
            return None
        # Screen Y grows downward; UP has negative dy
        if abs(dx) >= abs(dy):
            return "RIGHT" if dx > 0 else "LEFT"
        return "DOWN" if dy > 0 else "UP"

    def resolve_action(self, x: float, y: float) -> dict[str, str] | None:
        d = self.resolve_direction(x, y)
        if d is None:
            return None
        item = dict(self.actions.get(d, {}))
        item["direction"] = d
        return item
