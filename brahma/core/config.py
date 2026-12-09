from __future__ import annotations
from dataclasses import dataclass, asdict
from pathlib import Path
import json

CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "neural_air_config.json"

@dataclass
class NeuralAirConfig:
    min_cutoff: float = 1.15
    beta: float = 0.012
    d_cutoff: float = 1.0
    vel_lead_s: float = 0.035
    vel_lead_min_speed: float = 140.0
    pointer_mode: str = "relative"
    gain_min: float = 0.85
    gain_max: float = 4.8
    gain_v0: float = 175.0
    gain_k: float = 0.016
    deadzone_px: float = 1.2
    invert_x: bool = True
    pinch_r_hi: float = 0.55
    pinch_r_lo: float = 0.18
    pinch_down: float = 0.23
    pinch_up: float = 0.36
    pinch_confirm_frames: int = 2
    lookback_ms: float = 100.0
    drag_delay_s: float = 0.30
    drag_move_px: float = 16.0
    double_click_window_s: float = 0.38
    dial_enter_deg: float = 14.0
    dial_step_deg: float = 9.0
    dial_deadzone_deg: float = 4.0
    dial_min_palm_nz: float = 0.35
    clutch_hold_s: float = 0.85
    zone_margin_x: float = 0.05
    zone_margin_y: float = 0.06
    min_hand_scale: float = 0.06
    max_hand_scale: float = 0.65
    headless_tracking: bool = False
    target_inference_hz: int = 18
    magnet_enabled: bool = True
    magnet_radius_px: float = 42.0
    magnet_strength: float = 0.28

    @classmethod
    def load(cls, path: Path = CONFIG_PATH) -> "NeuralAirConfig":
        cfg = cls()
        try:
            if path.exists():
                for k, v in json.loads(path.read_text(encoding="utf-8")).items():
                    if hasattr(cfg, k):
                        setattr(cfg, k, v)
        except Exception:
            pass
        return cfg

    def save(self, path: Path = CONFIG_PATH) -> None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        except Exception:
            pass

    def self_tune(self, event: str) -> None:
        if event == "misclick":
            self.min_cutoff = max(0.6, round(self.min_cutoff - 0.08, 3))
            self.pinch_down = max(0.18, round(self.pinch_down - 0.01, 3))
            self.lookback_ms = min(150.0, round(self.lookback_ms + 10.0, 1))
            self.save()
        elif event == "laggy":
            self.beta = min(0.04, round(self.beta + 0.003, 4))
            self.save()
