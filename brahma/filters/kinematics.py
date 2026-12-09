from __future__ import annotations
from dataclasses import dataclass
import math
from brahma.core.config import NeuralAirConfig

PALM_IDS = (0, 5, 9, 13, 17)

def _d2(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])

def _d3(a, b) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)

@dataclass(slots=True)
class HandKinematics:
    palm_x: float
    palm_y: float
    scale: float
    pinch_idx_ratio: float
    pinch_mid_ratio: float
    analog_pinch: float
    roll_rad: float
    palm_nz: float
    is_fist: bool
    is_open_palm: bool
    in_work_zone: bool
    confidence: float

def extract_kinematics(landmarks, cfg: NeuralAirConfig, world_landmarks=None, det_confidence: float = 0.9) -> HandKinematics | None:
    if not landmarks or len(landmarks) < 21:
        return None
    px = sum(landmarks[i][0] for i in PALM_IDS) / 5.0
    py = sum(landmarks[i][1] for i in PALM_IDS) / 5.0
    if cfg.invert_x:
        px = 1.0 - px
    s2d = max(1e-4, _d2(landmarks[0], landmarks[9]))
    if world_landmarks and len(world_landmarks) >= 21:
        sw = max(1e-4, _d3(world_landmarks[0], world_landmarks[9]))
        r_idx = _d3(world_landmarks[4], world_landmarks[8]) / sw
        r_mid = _d3(world_landmarks[4], world_landmarks[12]) / sw
        v1 = tuple(world_landmarks[5][k] - world_landmarks[0][k] for k in range(3))
        v2 = tuple(world_landmarks[17][k] - world_landmarks[0][k] for k in range(3))
        nx, ny, nz = v1[1]*v2[2]-v1[2]*v2[1], v1[2]*v2[0]-v1[0]*v2[2], v1[0]*v2[1]-v1[1]*v2[0]
        palm_nz = min(1.0, abs(nz) / max(1e-6, math.sqrt(nx*nx + ny*ny + nz*nz)))
    else:
        r_idx = _d2(landmarks[4], landmarks[8]) / s2d
        r_mid = _d2(landmarks[4], landmarks[12]) / s2d
        palm_nz = max(0.0, min(1.0, (_d2(landmarks[5], landmarks[17]) / s2d - 0.25) / 0.45))
    analog = max(0.0, min(1.0, (cfg.pinch_r_hi - r_idx) / max(1e-4, cfg.pinch_r_hi - cfg.pinch_r_lo)))
    ax = (landmarks[17][0] - landmarks[5][0]) * (-1.0 if cfg.invert_x else 1.0)
    ay = landmarks[17][1] - landmarks[5][1]
    roll_rad = math.atan2(ay, ax)
    w = landmarks[0]
    ext = curled = 0
    for tip, pip in ((8, 6), (12, 10), (16, 14), (20, 18)):
        dtip, dpip = _d2(landmarks[tip], w), _d2(landmarks[pip], w)
        if dtip > dpip * 1.12:
            ext += 1
        elif dtip < dpip * 0.98:
            curled += 1
    in_zone = (cfg.zone_margin_x <= px <= 1.0 - cfg.zone_margin_x and cfg.zone_margin_y <= py <= 1.0 - cfg.zone_margin_y and cfg.min_hand_scale <= s2d <= cfg.max_hand_scale)
    conf = max(0.0, min(1.0, float(det_confidence) * (0.4 + 0.6 * palm_nz)))
    return HandKinematics(px, py, s2d, r_idx, r_mid, analog, roll_rad, palm_nz, curled >= 4, ext >= 4 and r_idx > 0.42, in_zone, conf)

def sigmoid_cd_gain(speed_cam_px_s: float, cfg: NeuralAirConfig) -> float:
    z = max(-20.0, min(20.0, -cfg.gain_k * (speed_cam_px_s - cfg.gain_v0)))
    return cfg.gain_min + (cfg.gain_max - cfg.gain_min) / (1.0 + math.exp(z))
