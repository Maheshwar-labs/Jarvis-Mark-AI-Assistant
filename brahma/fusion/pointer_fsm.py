from __future__ import annotations
from dataclasses import dataclass, field
import math
from brahma.core.config import NeuralAirConfig
from brahma.core.sensor_frame import CursorRingBuffer
from brahma.filters.kinematics import extract_kinematics, sigmoid_cd_gain
from brahma.filters.one_euro import OneEuro2D, OneEuroAngle

@dataclass(slots=True)
class PointerOutput:
    state: str
    cursor_x: float
    cursor_y: float
    analog_pinch: float
    paused: bool
    confidence: float
    events: list[tuple[str, dict]] = field(default_factory=list)

class NeuralPointerFSM:
    CAM_W, CAM_H = 640.0, 480.0

    def __init__(self, cfg: NeuralAirConfig, screen_w: int = 1920, screen_h: int = 1080):
        self.cfg = cfg
        self.screen_w, self.screen_h = float(screen_w), float(screen_h)
        self.pos_filter = OneEuro2D(cfg.min_cutoff, cfg.beta, cfg.d_cutoff)
        self.roll_filter = OneEuroAngle(1.6, 0.02, 1.0)
        self.ring = CursorRingBuffer(max_age_s=0.40)
        self.cursor_x, self.cursor_y = self.screen_w * 0.5, self.screen_h * 0.5
        self.state, self.paused = "HOVER", False
        self._prev_cam = self._prev_t = None
        self._prev_analog = 0.0
        self._idx_streak = self._mid_streak = 0
        self._mid_latched = False
        self._pinch_t = 0.0
        self._pinch_anchor = (self.cursor_x, self.cursor_y)
        self._last_click_t = -10.0
        self._dial_deg = 0.0
        self._fist_t = None
        self._fist_done = False

    def sync_cursor(self, x: float, y: float) -> None:
        self.cursor_x = max(0.0, min(self.screen_w - 1.0, float(x)))
        self.cursor_y = max(0.0, min(self.screen_h - 1.0, float(y)))

    def on_hand_lost(self) -> list[tuple[str, dict]]:
        ev = [("drag_end", {})] if self.state == "DRAG" else []
        self.state = "PAUSED_CLUTCH" if self.paused else "HOVER"
        self._prev_cam = self._prev_t = self._fist_t = None
        self._idx_streak = self._mid_streak = 0
        self._mid_latched = self._fist_done = False
        self.pos_filter.reset(); self.roll_filter.reset()
        return ev

    def step(self, landmarks, t: float, world_landmarks=None, det_confidence: float = 0.9, away_blocked: bool = False) -> PointerOutput:
        ev: list[tuple[str, dict]] = []
        if away_blocked or not landmarks or len(landmarks) < 21:
            ev.extend(self.on_hand_lost())
            return PointerOutput(self.state, self.cursor_x, self.cursor_y, 0.0, self.paused, 0.0, ev)
        kin = extract_kinematics(landmarks, self.cfg, world_landmarks, det_confidence)
        if kin is None:
            ev.extend(self.on_hand_lost())
            return PointerOutput(self.state, self.cursor_x, self.cursor_y, 0.0, self.paused, 0.0, ev)

        if kin.is_fist and self.state not in ("DRAG", "WRIST_DIAL"):
            if self._fist_t is None:
                self._fist_t, self._fist_done = t, False
            elif (not self._fist_done) and (t - self._fist_t) >= self.cfg.clutch_hold_s:
                self.paused = not self.paused
                self._fist_done = True
                self.state = "PAUSED_CLUTCH" if self.paused else "HOVER"
                ev.append(("clutch_toggle", {"paused": self.paused}))
        else:
            self._fist_t, self._fist_done = None, False

        if self.paused:
            self.state, self._prev_cam, self._prev_t = "PAUSED_CLUTCH", None, t
            return PointerOutput(self.state, self.cursor_x, self.cursor_y, kin.analog_pinch, True, kin.confidence, ev)

        fx, fy, vx, vy = self.pos_filter.update(kin.palm_x * self.CAM_W, kin.palm_y * self.CAM_H, t)
        dt = max(1e-4, t - self._prev_t) if self._prev_t is not None else (1.0 / 30.0)
        self._prev_t = t
        da_dt = (kin.analog_pinch - self._prev_analog) / dt
        self._prev_analog = kin.analog_pinch
        damp = 0.15 if (kin.analog_pinch > 0.50 and da_dt > 0.6 and self.state == "HOVER") else 1.0

        if self.state != "WRIST_DIAL":
            spd = math.hypot(vx, vy)
            if self.cfg.pointer_mode == "relative":
                if self._prev_cam is not None:
                    dx, dy = fx - self._prev_cam[0], fy - self._prev_cam[1]
                    if math.hypot(dx, dy) >= self.cfg.deadzone_px:
                        g = sigmoid_cd_gain(spd, self.cfg) * damp
                        self.cursor_x = max(0.0, min(self.screen_w - 1.0, self.cursor_x + dx * g * (self.screen_w / self.CAM_W)))
                        self.cursor_y = max(0.0, min(self.screen_h - 1.0, self.cursor_y + dy * g * (self.screen_h / self.CAM_H)))
                        ev.append(("move", {"x": self.cursor_x, "y": self.cursor_y}))
            else:
                px, py = fx, fy
                if spd > self.cfg.vel_lead_min_speed and damp == 1.0:
                    px += vx * self.cfg.vel_lead_s; py += vy * self.cfg.vel_lead_s
                self.cursor_x = max(0.0, min(1.0, (px / self.CAM_W - 0.14) / 0.72)) * (self.screen_w - 1.0)
                self.cursor_y = max(0.0, min(1.0, (py / self.CAM_H - 0.14) / 0.72)) * (self.screen_h - 1.0)
                ev.append(("move", {"x": self.cursor_x, "y": self.cursor_y}))

        self._prev_cam = (fx, fy)
        self.ring.push(t, self.cursor_x, self.cursor_y)
        _, d_roll = self.roll_filter.update(kin.roll_rad, t)
        d_deg = math.degrees(d_roll) if kin.palm_nz >= self.cfg.dial_min_palm_nz else 0.0
        ok = kin.in_work_zone and (kin.confidence >= 0.35)

        if ok and self.state == "HOVER" and kin.pinch_mid_ratio < self.cfg.pinch_down and kin.pinch_idx_ratio > self.cfg.pinch_up:
            self._mid_streak += 1
            if self._mid_streak >= self.cfg.pinch_confirm_frames and not self._mid_latched:
                self._mid_latched = True
                lx, ly = self.ring.lookup_back(t, self.cfg.lookback_ms / 1000.0) or (self.cursor_x, self.cursor_y)
                ev.append(("right_click", {"x": lx, "y": ly}))
        elif kin.pinch_mid_ratio > self.cfg.pinch_up:
            self._mid_streak, self._mid_latched = 0, False

        if self.state == "HOVER":
            if ok and kin.pinch_idx_ratio < self.cfg.pinch_down:
                self._idx_streak += 1
                if self._idx_streak >= self.cfg.pinch_confirm_frames:
                    lx, ly = self.ring.lookup_back(t, self.cfg.lookback_ms / 1000.0) or (self.cursor_x, self.cursor_y)
                    self.state, self._pinch_t, self._pinch_anchor, self._dial_deg = "PINCH_ARMED", t, (lx, ly), 0.0
                    ev.append(("pinch_armed", {"x": lx, "y": ly}))
            else:
                self._idx_streak = 0
        elif self.state == "PINCH_ARMED":
            if kin.pinch_idx_ratio > self.cfg.pinch_up:
                lx, ly = self._pinch_anchor
                if (t - self._last_click_t) <= self.cfg.double_click_window_s:
                    ev.append(("double_click", {"x": lx, "y": ly})); self._last_click_t = -10.0
                else:
                    ev.append(("left_click", {"x": lx, "y": ly})); self._last_click_t = t
                self.state, self._idx_streak = "HOVER", 0
            else:
                md = math.hypot(self.cursor_x - self._pinch_anchor[0], self.cursor_y - self._pinch_anchor[1])
                self._dial_deg += d_deg
                if abs(self._dial_deg) >= self.cfg.dial_enter_deg and md < self.cfg.drag_move_px:
                    self.state, self._dial_deg = "WRIST_DIAL", 0.0
                    ev.append(("dial_start", {}))
                elif md >= self.cfg.drag_move_px or (t - self._pinch_t) >= self.cfg.drag_delay_s:
                    self.state = "DRAG"
                    ev.append(("drag_start", {"x": self._pinch_anchor[0], "y": self._pinch_anchor[1]}))
        elif self.state == "DRAG":
            if kin.pinch_idx_ratio > self.cfg.pinch_up:
                ev.append(("drag_end", {"x": self.cursor_x, "y": self.cursor_y}))
                self.state, self._idx_streak = "HOVER", 0
        elif self.state == "WRIST_DIAL":
            if kin.pinch_idx_ratio > self.cfg.pinch_up:
                ev.append(("dial_end", {}))
                self.state, self._idx_streak = "HOVER", 0
            else:
                if abs(d_deg) >= self.cfg.dial_deadzone_deg * 0.25:
                    self._dial_deg += d_deg
                steps = int(self._dial_deg / self.cfg.dial_step_deg)
                if steps:
                    self._dial_deg -= steps * self.cfg.dial_step_deg
                    ev.append(("dial_step", {"steps": steps}))

        return PointerOutput(self.state, self.cursor_x, self.cursor_y, kin.analog_pinch, False, kin.confidence, ev)
