"""
plugins/maheshwar_vision.py — MAHESHWAR VISION (Stark-Style Tactical HUD &
Hands-Free Head-Gaze Vision Control) for JARVIS Mark LIX.

Features:
  1. Vision Control (Helmet Mode):
     Uses the local YuNet 5-point facial landmark model (models/face/) on CPU
     with automatic neutral-pose calibration. Control media, scrolling, or
     browser tabs hands-free with head gaze & tilt while viewing a live
     Iron-Man AR HUD stream in JARVIS's camera overlay.
  2. Tactical AR Target-Lock Scan (Screen / Camera):
     Captures the screen or webcam, detects faces/objects/key elements (via
     Gemini Vision + local YuNet fallback), renders a Stark-style HUD with
     target lock boxes, leader lines, compass bar, and live PC telemetry, and
     displays it directly on JARVIS's main HUD via player.show_image().
  3. Visual Inspect:
     Ask any question about what is on screen or held in front of the camera —
     returns both a target-locked HUD image and a concise spoken tactical brief.

Strictly follows AGENTS.md:
  - Zero PyQt widgets created on worker threads.
  - Lazy third-party imports (fast startup).
  - Safe with player=None, never raises from run().
  - Shares _hands.SERVICE camera if already active.
"""
from __future__ import annotations

import atexit
import json
import math
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any, Optional

# ── Plugin Declaration (auto-discovered by core/plugin_loader.py) ────────────

PLUGIN = {
    "name": "maheshwar_vision",
    "tier": 1,
    "brief": (
        "Maheshwar Vision: Stark-style tactical AR HUD scan (screen/camera) and "
        "hands-free head-gaze vision control."
    ),
    "description": (
        "Activates or controls 'Maheshwar Vision' (Stark Vision HUD). "
        "Capabilities: "
        "(1) 'start_vision' / 'stop_vision' / 'set_mode': hands-free head-gaze and head-tilt "
        "control over PC media, scrolling, or browser tabs with a live Iron-Man AR HUD overlay; "
        "(2) 'scan_screen' / 'scan_camera': captures screen or webcam, locks targets with AI + "
        "local vision, renders a Stark tactical HUD image on the main display, and summarizes it; "
        "(3) 'inspect': answers a specific visual question about the screen or camera with target lock; "
        "(4) 'recalibrate' / 'close_hud' / 'status'."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": (
                    "start_vision | stop_vision | set_mode | recalibrate | "
                    "scan_screen | scan_camera | inspect | close_hud | status"
                ),
            },
            "mode": {
                "type": "STRING",
                "description": (
                    "Control mode for vision control: "
                    "'media' (volume + next/prev + play/pause, default) | "
                    "'scroll' (scroll up/down + back/forward) | "
                    "'browser' (switch tabs + scroll + refresh)."
                ),
            },
            "source": {
                "type": "STRING",
                "description": "For 'inspect': 'camera' or 'screen' (default 'camera').",
            },
            "question": {
                "type": "STRING",
                "description": "Specific question or focus for tactical scan / inspect.",
            },
        },
        "required": ["action"],
    },
}

# ── Constants & Palette (BGR for OpenCV) ─────────────────────────────────────

_BASE_DIR = Path(__file__).resolve().parents[1]
_SHOT_DIR = _BASE_DIR / "screenshots"
_DETECTOR_FILE = "face_detection_yunet_2023mar.onnx"

# Stark / Maheshwar Cyber-Command BGR Colors
_CYAN = (255, 212, 0)
_CYAN_DIM = (145, 115, 0)
_GOLD = (40, 198, 255)
_GREEN = (136, 255, 0)
_RED = (82, 58, 255)
_WHITE = (242, 248, 255)
_DARK = (12, 16, 22)

_VALID_MODES = ("media", "scroll", "browser")


# ── Safe UI Helpers ──────────────────────────────────────────────────────────

def _ui_log(player, msg: str) -> None:
    if player is not None and callable(getattr(player, "write_log", None)):
        try:
            player.write_log(str(msg))
        except Exception:
            pass


def _ui_content(player, title: str, text: str) -> None:
    if player is not None and callable(getattr(player, "show_content", None)):
        try:
            player.show_content(str(title)[:48], str(text)[:3900])
        except Exception:
            pass


def _ui_image(player, path: str, title: str) -> None:
    if player is not None and callable(getattr(player, "show_image", None)):
        try:
            player.show_image(str(path), str(title)[:48])
        except Exception:
            pass


def _ui_cam_frame(player, jpg_bytes: bytes) -> None:
    if jpg_bytes and player is not None and callable(getattr(player, "show_camera_frame", None)):
        try:
            player.show_camera_frame(jpg_bytes)
        except Exception:
            pass


def _ui_say(player, instruction: str) -> None:
    if player is not None and callable(getattr(player, "request_say", None)):
        try:
            player.request_say(str(instruction))
        except Exception:
            pass


# ── Model & Telemetry Helpers ────────────────────────────────────────────────

def _yunet_path() -> Optional[Path]:
    try:
        from core.paths import resource
        p = Path(resource("models", "face", _DETECTOR_FILE))
        if p.is_file():
            return p
    except Exception:
        pass
    p = _BASE_DIR / "models" / "face" / _DETECTOR_FILE
    return p if p.is_file() else None


def _get_telemetry() -> dict[str, Any]:
    out: dict[str, Any] = {"cpu": 0.0, "ram": 0.0, "bat": None, "time": time.strftime("%H:%M:%S")}
    try:
        import psutil
        out["cpu"] = float(psutil.cpu_percent(interval=None))
        out["ram"] = float(psutil.virtual_memory().percent)
        b = psutil.sensors_battery()
        if b is not None:
            out["bat"] = int(b.percent)
    except Exception:
        pass
    return out


# ── Lightweight Face Pose Estimator (YuNet 5-Point Landmarks) ────────────────

class _FacePoseEngine:
    """Computes face boxes and 3D-like head yaw, pitch, and roll from YuNet's
    5 facial landmarks (eyes, nose tip, mouth corners) in a few ms on CPU."""

    def __init__(self) -> None:
        self._det = None
        self._size = (0, 0)
        self._ready = False
        self._load()

    def _load(self) -> None:
        model = _yunet_path()
        if model is None:
            return
        try:
            import cv2
            self._det = cv2.FaceDetectorYN.create(str(model), "", (320, 240), 0.78, 0.3, 15)
            self._ready = True
        except Exception as exc:
            print(f"[MaheshwarVision] YuNet init failed: {exc}")

    @property
    def ready(self) -> bool:
        return self._ready and self._det is not None

    def detect(self, bgr) -> list[dict[str, Any]]:
        if not self.ready or bgr is None:
            return []
        h, w = bgr.shape[:2]
        if (w, h) != self._size:
            self._det.setInputSize((w, h))
            self._size = (w, h)
        _, rows = self._det.detect(bgr)
        if rows is None or len(rows) == 0:
            return []

        faces = []
        for row in rows:
            fx, fy, fw, fh = (float(v) for v in row[:4])
            pts = row[4:14].reshape(5, 2)
            # Sort eyes left -> right in image space
            e0, e1 = pts[0], pts[1]
            if e0[0] > e1[0]:
                e0, e1 = e1, e0
            nose = pts[2]
            m0, m1 = pts[3], pts[4]

            # Yaw along eye axis (immune to flat head roll)
            axis = e1 - e0
            span2 = float(axis[0] ** 2 + axis[1] ** 2)
            if span2 < 4.0:
                yaw = 0.0
            else:
                yaw = float(((nose[0] - e0[0]) * axis[0] + (nose[1] - e0[1]) * axis[1]) / span2 - 0.5)

            # Pitch: nose vertical ratio between eye midpoint and mouth midpoint
            eye_mid_y = 0.5 * (float(e0[1]) + float(e1[1]))
            mouth_mid_y = 0.5 * (float(m0[1]) + float(m1[1]))
            v_span = max(6.0, mouth_mid_y - eye_mid_y)
            pitch = float((float(nose[1]) - eye_mid_y) / v_span)

            # Roll: eye-line angle in degrees
            roll = math.degrees(math.atan2(float(e1[1] - e0[1]), max(1.0, float(e1[0] - e0[0]))))

            faces.append({
                "box": (fx, fy, fw, fh),
                "pts": pts,
                "score": float(row[14]),
                "yaw": yaw,
                "pitch": pitch,
                "roll": roll,
            })
        faces.sort(key=lambda f: f["box"][2] * f["box"][3], reverse=True)
        return faces


# ── Iron-Man / Maheshwar Vision HUD Drawing (Pure OpenCV) ────────────────────

def _glow_line(img, p1, p2, col, thickness: int = 2) -> None:
    import cv2
    dim = tuple(int(c * 0.35) for c in col)
    cv2.line(img, p1, p2, dim, thickness + 3, cv2.LINE_AA)
    cv2.line(img, p1, p2, col, thickness, cv2.LINE_AA)


def _draw_brackets(img, x: int, y: int, w: int, h: int, col, pad: int = 0) -> None:
    x1, y1 = max(2, x - pad), max(2, y - pad)
    x2, y2 = min(img.shape[1] - 3, x + w + pad), min(img.shape[0] - 3, y + h + pad)
    n = max(12, int(min(w, h) * 0.22))
    for cx, cy, dx, dy in ((x1, y1, 1, 1), (x2, y1, -1, 1), (x1, y2, 1, -1), (x2, y2, -1, -1)):
        _glow_line(img, (cx, cy), (cx + dx * n, cy), col, 2)
        _glow_line(img, (cx, cy), (cx, cy + dy * n), col, 2)


def _draw_hud_chrome(img, header: str, sub: str, tel: dict[str, Any], t: float) -> None:
    """Draws Stark-style visor corners, top compass bar, and telemetry pills."""
    import cv2
    h, w = img.shape[:2]

    # Subtle dark tint bar on top & bottom for crisp legibility
    over = img.copy()
    cv2.rectangle(over, (0, 0), (w, 46), _DARK, -1)
    cv2.rectangle(over, (0, h - 38), (w, h), _DARK, -1)
    cv2.addWeighted(over, 0.58, img, 0.42, 0, img)

    # Outer visor frame brackets
    _draw_brackets(img, 10, 52, w - 20, h - 98, _CYAN_DIM, pad=0)

    # Top-left title & top-right live telemetry
    cv2.putText(img, header, (18, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.56, _CYAN, 1, cv2.LINE_AA)
    cv2.putText(img, sub, (18, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.40, _GOLD, 1, cv2.LINE_AA)

    bat_txt = f"  BAT {tel['bat']}%" if tel.get("bat") is not None else ""
    rhs = f"CPU {tel['cpu']:.0f}%  RAM {tel['ram']:.0f}%{bat_txt}  {tel['time']}"
    (tw, _), _ = cv2.getTextSize(rhs, cv2.FONT_HERSHEY_SIMPLEX, 0.44, 1)
    cv2.putText(img, rhs, (max(18, w - tw - 18), 26), cv2.FONT_HERSHEY_SIMPLEX, 0.44, _WHITE, 1, cv2.LINE_AA)

    # Animated compass tick ribbon along top center
    cx = w // 2
    offset = int(t * 28) % 24
    for dx in range(-120, 121, 24):
        tx = cx + dx - offset + 12
        if 260 < tx < w - 260:
            tall = 8 if (dx % 48 == 0) else 4
            cv2.line(img, (tx, 46 - tall), (tx, 46), _CYAN_DIM, 1, cv2.LINE_AA)


def _draw_live_vision_hud(
    frame,
    face: Optional[dict[str, Any]],
    mode: str,
    calibrated: bool,
    cal_pct: float,
    dyaw: float,
    dpitch: float,
    roll: float,
    active_cmd: str,
    last_cmd: str,
    t: float,
    tel: dict[str, Any],
):
    import cv2
    img = frame.copy()
    h, w = img.shape[:2]

    # Subtle cyan tech tint
    img = cv2.addWeighted(img, 0.88, img * 0 + _DARK, 0.12, 0)

    status_txt = f"MODE: {mode.upper()}  |  {'LOCKED' if calibrated else f'CALIBRATING {int(cal_pct * 100)}%'}"
    _draw_hud_chrome(img, "MAHESHWAR VISION // MK-LIX", status_txt, tel, t)

    if face is not None:
        fx, fy, fw, fh = (int(v) for v in face["box"])
        col = _GREEN if active_cmd else (_CYAN if calibrated else _GOLD)
        _draw_brackets(img, fx, fy, fw, fh, col, pad=12)

        # Rotating Arc-Reactor targeting ring around face
        cx, cy = fx + fw // 2, fy + fh // 2
        rad = int(max(fw, fh) * 0.72)
        spin = int((t * 55) % 360)
        for k in range(0, 360, 45):
            cv2.ellipse(img, (cx, cy), (rad, rad), 0, k + spin, k + spin + 18, col, 1, cv2.LINE_AA)

        # Gaze vector indicator from nose tip
        nx, ny = int(face["pts"][2][0]), int(face["pts"][2][1])
        gx = int(nx + dyaw * 240)
        gy = int(ny + dpitch * 200)
        _glow_line(img, (nx, ny), (gx, gy), _GOLD if active_cmd else _CYAN, 2)
        cv2.circle(img, (gx, gy), 5, _GREEN if active_cmd else _GOLD, -1, cv2.LINE_AA)

        # Biometric side callout next to target box
        tx = min(w - 175, fx + fw + 22)
        ty = max(70, fy + 16)
        cv2.line(img, (fx + fw + 10, fy + 20), (tx - 6, ty), col, 1, cv2.LINE_AA)
        cv2.putText(img, "PILOT: MAHESHWAR", (tx, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.42, _WHITE, 1, cv2.LINE_AA)
        cv2.putText(img, f"YAW  : {dyaw:+.2f}", (tx, ty + 18), cv2.FONT_HERSHEY_SIMPLEX, 0.38, _CYAN, 1, cv2.LINE_AA)
        cv2.putText(img, f"PITCH: {dpitch:+.2f}", (tx, ty + 34), cv2.FONT_HERSHEY_SIMPLEX, 0.38, _CYAN, 1, cv2.LINE_AA)
        cv2.putText(img, f"ROLL : {roll:+.1f} deg", (tx, ty + 50), cv2.FONT_HERSHEY_SIMPLEX, 0.38, _GOLD, 1, cv2.LINE_AA)
    else:
        # Searching reticle at center
        cx, cy = w // 2, h // 2
        r = 54 + int(5 * math.sin(t * 4.0))
        cv2.circle(img, (cx, cy), r, _GOLD, 1, cv2.LINE_AA)
        cv2.putText(img, "SCANNING FOR PILOT...", (cx - 88, cy + r + 24),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.48, _GOLD, 1, cv2.LINE_AA)

    # Bottom command readout bar
    foot = f"ACTIVE: {active_cmd or 'TRACKING'}   |   LAST CMD: {last_cmd or 'NONE'}"
    cv2.putText(img, foot, (18, h - 13), cv2.FONT_HERSHEY_SIMPLEX, 0.44,
                _GREEN if active_cmd else _WHITE, 1, cv2.LINE_AA)
    return img


def _draw_tactical_scan(frame, targets: list[dict[str, Any]], title: str, summary: str, tel: dict[str, Any]):
    """Renders Stark-style target-lock bounding boxes & callouts onto a captured frame."""
    import cv2
    img = frame.copy()
    h, w = img.shape[:2]

    # Cap max width for crisp, fast HUD rendering
    if w > 1280:
        nh = int(h * 1280 / w)
        img = cv2.resize(img, (1280, nh), interpolation=cv2.INTER_AREA)
        h, w = img.shape[:2]

    _draw_hud_chrome(img, f"MAHESHWAR VISION // {title.upper()}", "TACTICAL AR TARGET-LOCK", tel, time.monotonic())

    for idx, item in enumerate(targets[:8], 1):
        box = item.get("box")
        if not (isinstance(box, (list, tuple)) and len(box) == 4):
            continue
        ymin, xmin, ymax, xmax = (float(v) for v in box)
        x1 = max(8, min(w - 20, int(xmin / 1000.0 * w)))
        y1 = max(52, min(h - 50, int(ymin / 1000.0 * h)))
        x2 = max(x1 + 20, min(w - 8, int(xmax / 1000.0 * w)))
        y2 = max(y1 + 20, min(h - 42, int(ymax / 1000.0 * h)))

        kind = str(item.get("kind") or "info").lower()
        col = _RED if kind in ("alert", "problem", "warning") else (_GOLD if kind == "person" else _CYAN)

        _draw_brackets(img, x1, y1, x2 - x1, y2 - y1, col, pad=4)

        # Center target crosshair
        cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
        cv2.circle(img, (cx, cy), 4, col, 1, cv2.LINE_AA)

        # Numbered label pill above or below box
        label = f"[{idx}] {str(item.get('label') or 'TARGET')[:28]}"
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.45, 1)
        lx = max(12, min(w - tw - 18, x1))
        ly = y1 - 10 if y1 > 76 else min(h - 46, y2 + th + 12)
        cv2.rectangle(img, (lx - 4, ly - th - 5), (lx + tw + 6, ly + 4), _DARK, -1)
        cv2.rectangle(img, (lx - 4, ly - th - 5), (lx + tw + 6, ly + 4), col, 1)
        cv2.putText(img, label, (lx, ly), cv2.FONT_HERSHEY_SIMPLEX, 0.45, _WHITE, 1, cv2.LINE_AA)

    short_sum = (summary or "Tactical scan complete.")[:95]
    cv2.putText(img, short_sum, (18, h - 13), cv2.FONT_HERSHEY_SIMPLEX, 0.44, _CYAN, 1, cv2.LINE_AA)
    return img


# ── Vision Control Executor (Real PC Actions) ────────────────────────────────

def _trigger_pc_control(mode: str, direction: str) -> str:
    """Executes the mapped OS command for a confirmed head-gaze/tilt gesture."""
    try:
        import pyautogui
        pyautogui.FAILSAFE = False
        scroll_step = 360 if sys.platform == "win32" else 4

        if mode == "media":
            if direction == "up":
                pyautogui.press("volumeup")
                pyautogui.press("volumeup")
                return "VOLUME UP"
            if direction == "down":
                pyautogui.press("volumedown")
                pyautogui.press("volumedown")
                return "VOLUME DOWN"
            if direction == "right":
                pyautogui.press("nexttrack")
                return "NEXT TRACK"
            if direction == "left":
                pyautogui.press("prevtrack")
                return "PREV TRACK"
            if direction in ("tilt_left", "tilt_right"):
                pyautogui.press("playpause")
                return "PLAY / PAUSE"

        elif mode == "scroll":
            if direction == "up":
                pyautogui.scroll(scroll_step)
                return "SCROLL UP"
            if direction == "down":
                pyautogui.scroll(-scroll_step)
                return "SCROLL DOWN"
            if direction == "left":
                pyautogui.hotkey("alt", "left")
                return "GO BACK"
            if direction == "right":
                pyautogui.hotkey("alt", "right")
                return "GO FORWARD"
            if direction in ("tilt_left", "tilt_right"):
                pyautogui.press("space")
                return "SPACE / PAUSE"

        elif mode == "browser":
            if direction == "right":
                pyautogui.hotkey("ctrl", "tab")
                return "NEXT TAB"
            if direction == "left":
                pyautogui.hotkey("ctrl", "shift", "tab")
                return "PREV TAB"
            if direction == "up":
                pyautogui.scroll(scroll_step)
                return "SCROLL UP"
            if direction == "down":
                pyautogui.scroll(-scroll_step)
                return "SCROLL DOWN"
            if direction in ("tilt_left", "tilt_right"):
                pyautogui.press("f5")
                return "REFRESH PAGE"
    except Exception as exc:
        print(f"[MaheshwarVision] control '{direction}' failed: {exc}")
        return f"ERR: {direction}"
    return direction.upper()


# ── Live Maheshwar Vision Controller (Background Thread) ─────────────────────

class _VisionController:
    """Runs hands-free head-gaze control + live AR HUD streaming on one daemon thread."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._player = None
        self._mode = "media"
        self._calibrated = False
        self._cal_samples: list[tuple[float, float]] = []
        self._yaw0 = 0.0
        self._pitch0 = 0.50
        self._last_cmd = ""
        self._cmd_count = 0

    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive() and not self._stop.is_set())

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "running": self.running(),
                "mode": self._mode,
                "calibrated": self._calibrated,
                "last_cmd": self._last_cmd,
                "commands_executed": self._cmd_count,
            }

    def set_mode(self, mode: str) -> str:
        m = str(mode or "media").lower().strip()
        if m not in _VALID_MODES:
            return f"Invalid mode '{mode}'. Choose from: {', '.join(_VALID_MODES)}."
        with self._lock:
            self._mode = m
        return f"Maheshwar Vision switched to {m} control mode."

    def recalibrate(self) -> str:
        with self._lock:
            self._calibrated = False
            self._cal_samples = []
        return "Recalibrating your neutral gaze. Look straight at the screen for one second."

    def start(self, player, mode: str = "media") -> str:
        if _yunet_path() is None:
            return "YuNet face model is missing from models/face/, so live vision control cannot start."
        m = str(mode or "media").lower().strip()
        if m not in _VALID_MODES:
            m = "media"
        with self._lock:
            self._player = player
            self._mode = m
            self._calibrated = False
            self._cal_samples = []
            if self.running():
                return f"Maheshwar Vision is already active in {m} mode."
            self._stop.clear()
            self._thread = threading.Thread(
                target=self._loop, name="maheshwar-vision-live", daemon=True
            )
            self._thread.start()
        _ui_log(player, f"SYS: Maheshwar Vision online ({m} mode) — calibrating gaze.")
        return (
            f"Maheshwar Vision activated in {m} mode. Look straight at the screen for a second to calibrate, "
            "then look left, right, up, down, or tilt your head to control."
        )

    def stop(self) -> str:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.5)
        return "Maheshwar Vision disengaged."

    def _open_camera(self):
        """Returns (cam_obj_or_None, using_shared_hands_bool)."""
        try:
            from plugins import _hands as hands_mod
            if hands_mod.SERVICE.running():
                return None, True
        except Exception:
            pass
        from core import cameras
        try:
            cam = cameras.Camera(cameras.chosen(), fast=True, want=(640, 480, 20))
        except TypeError:
            cam = cameras.Camera(cameras.chosen())
        if not cam.open():
            return None, False
        return cam, False

    def _read_frame(self, cam, shared: bool):
        import cv2
        if shared:
            try:
                from plugins import _hands as hands_mod
                if hands_mod.SERVICE.running():
                    _, frame, _ = hands_mod.SERVICE.latest()
                    if frame is not None:
                        h, w = frame.shape[:2]
                        if w > 640:
                            return cv2.resize(frame, (640, int(h * 640 / w)), interpolation=cv2.INTER_AREA)
                        return frame.copy()
            except Exception:
                pass
            return None
        if cam is None:
            return None
        frame = cam.read()
        if frame is None:
            return None
        h, w = frame.shape[:2]
        if w > 640:
            frame = cv2.resize(frame, (640, int(h * 640 / w)), interpolation=cv2.INTER_AREA)
        return cv2.flip(frame, 1)

    def _loop(self) -> None:
        import cv2
        engine = _FacePoseEngine()
        if not engine.ready:
            _ui_log(self._player, "ERR: Maheshwar Vision could not initialize YuNet detector.")
            return

        cam, shared = self._open_camera()
        if cam is None and not shared:
            _ui_log(self._player, "ERR: Maheshwar Vision could not open webcam.")
            return

        hold_dir = ""
        hold_since = 0.0
        last_fire = 0.0
        last_tel_t = 0.0
        tel = _get_telemetry()

        try:
            while not self._stop.is_set():
                t0 = time.monotonic()
                frame = self._read_frame(cam, shared)
                if frame is None:
                    time.sleep(0.08)
                    continue

                if t0 - last_tel_t >= 1.5:
                    tel = _get_telemetry()
                    last_tel_t = t0

                faces = engine.detect(frame)
                face = faces[0] if faces else None
                dyaw = dpitch = roll = 0.0
                active_cmd = ""

                with self._lock:
                    mode = self._mode
                    calibrated = self._calibrated
                    last_cmd = self._last_cmd

                if face is not None:
                    roll = face["roll"]
                    if not calibrated:
                        self._cal_samples.append((face["yaw"], face["pitch"]))
                        if len(self._cal_samples) >= 8:
                            self._yaw0 = sum(s[0] for s in self._cal_samples) / len(self._cal_samples)
                            self._pitch0 = sum(s[1] for s in self._cal_samples) / len(self._cal_samples)
                            with self._lock:
                                self._calibrated = True
                                calibrated = True
                    else:
                        dyaw = face["yaw"] - self._yaw0
                        dpitch = face["pitch"] - self._pitch0

                        # Classify intentional gaze/tilt past deadzone
                        cand = ""
                        if dyaw <= -0.13:
                            cand = "left"
                        elif dyaw >= 0.13:
                            cand = "right"
                        elif dpitch <= -0.11:
                            cand = "up"
                        elif dpitch >= 0.12:
                            cand = "down"
                        elif roll <= -17.5:
                            cand = "tilt_left"
                        elif roll >= 17.5:
                            cand = "tilt_right"

                        if cand and cand == hold_dir:
                            need_hold = 0.35 if (mode in ("scroll", "browser") and cand in ("up", "down")) else 0.50
                            cooldown = 0.42 if (mode in ("scroll", "browser") and cand in ("up", "down")) else 1.15
                            if (t0 - hold_since) >= need_hold and (t0 - last_fire) >= cooldown:
                                label = _trigger_pc_control(mode, cand)
                                active_cmd = label
                                last_fire = t0
                                with self._lock:
                                    self._last_cmd = label
                                    self._cmd_count += 1
                                    last_cmd = label
                        else:
                            hold_dir = cand
                            hold_since = t0
                else:
                    hold_dir = ""

                cal_pct = min(1.0, len(self._cal_samples) / 8.0)
                hud = _draw_live_vision_hud(
                    frame, face, mode, calibrated, cal_pct,
                    dyaw, dpitch, roll, active_cmd, last_cmd, t0, tel,
                )
                ok, buf = cv2.imencode(".jpg", hud, [cv2.IMWRITE_JPEG_QUALITY, 72])
                if ok:
                    _ui_cam_frame(self._player, buf.tobytes())

                # Target ~11 FPS to keep dual-core CPU cool
                elapsed = time.monotonic() - t0
                sleep_s = max(0.02, 0.09 - elapsed)
                self._stop.wait(sleep_s)
        except Exception as exc:
            print(f"[MaheshwarVision] live loop error: {exc}")
        finally:
            if cam is not None:
                try:
                    cam.release()
                except Exception:
                    pass


_VISION = _VisionController()
atexit.register(_VISION.stop)


# ── Tactical AR Scan (Screen / Camera + AI Target-Lock + Local Fallback) ─────

def _capture_single_frame(source: str):
    """Returns BGR numpy image from 'screen' or 'camera', or None."""
    import cv2
    import numpy as np

    if source == "screen":
        try:
            import mss
            with mss.mss() as sct:
                mon = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
                raw = sct.grab(mon)
                return np.asarray(raw)[:, :, :3].copy()
        except Exception as exc:
            print(f"[MaheshwarVision] screen capture failed: {exc}")
            return None

    # Camera capture: reuse shared _hands.SERVICE if active
    try:
        from plugins import _hands as hands_mod
        if hands_mod.SERVICE.running():
            _, frame, _ = hands_mod.SERVICE.latest()
            if frame is not None:
                return frame.copy()
    except Exception:
        pass

    try:
        from core import cameras
        try:
            cam = cameras.Camera(cameras.chosen(), fast=True, want=(1280, 720, 30))
        except TypeError:
            cam = cameras.Camera(cameras.chosen())
        if not cam.open():
            return None
        try:
            frame = None
            for _ in range(5):
                frame = cam.read()
                if frame is not None:
                    break
                time.sleep(0.06)
            return cv2.flip(frame, 1) if frame is not None else None
        finally:
            cam.release()
    except Exception as exc:
        print(f"[MaheshwarVision] camera capture failed: {exc}")
        return None


def _analyze_frame_with_ai(jpeg_bytes: bytes, source: str, question: str) -> Optional[dict[str, Any]]:
    """Uses Gemini multimodal (respecting api_keys.json) to detect targets [ymin,xmin,ymax,xmax]
    in 0-1000 coordinates and produce a tactical summary. Returns None if offline/unavailable."""
    prompt = (
        "You are JARVIS's 'Maheshwar Vision' tactical AR analyzer.\n"
        f"Source: {source.upper()}.\n"
        f"User focus: {question or 'Identify the most important objects, people, UI areas, or anomalies.'}\n"
        "Return ONLY valid JSON with this exact schema:\n"
        "{\n"
        '  "summary": "2 concise tactical sentences answering the user or describing the scene",\n'
        '  "targets": [\n'
        '    {"label": "short name (max 24 chars)", "kind": "info|person|alert", '
        '"box": [ymin, xmin, ymax, xmax]}\n'
        "  ]\n"
        "}\n"
        "Coordinates must be integers 0-1000. Include 2 to 6 key targets."
    )

    def _parse(text: str) -> Optional[dict[str, Any]]:
        if not text:
            return None
        clean = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.I)
        try:
            obj = json.loads(clean)
            return obj if isinstance(obj, dict) else None
        except Exception:
            m = re.search(r"\{.*\}", clean, flags=re.S)
            if m:
                try:
                    obj = json.loads(m.group(0))
                    return obj if isinstance(obj, dict) else None
                except Exception:
                    return None
        return None

    # 1. Try core.gemini first if this Mark exposes an image-capable helper
    try:
        import inspect
        from core import gemini
        for fn_name in ("vision_json", "as_json", "vision", "text"):
            fn = getattr(gemini, fn_name, None)
            if not callable(fn):
                continue
            sig = inspect.signature(fn)
            for kw in ("image", "image_bytes", "jpeg", "images", "media"):
                if kw in sig.parameters:
                    val = [jpeg_bytes] if kw in ("images", "media") else jpeg_bytes
                    res = fn(prompt, **{kw: val})
                    if isinstance(res, dict):
                        return res
                    parsed = _parse(str(res or ""))
                    if parsed:
                        return parsed
    except Exception:
        pass

    # 2. Fallback to google.genai using stored key (only if Gemini isn't disabled)
    try:
        from memory.config_manager import load_api_keys
        cfg = load_api_keys()
        api_key = str(cfg.get("gemini_api_key") or "").strip()
        if not api_key or cfg.get("local_only"):
            return None
        from google import genai
        from google.genai import types
        client = genai.Client(api_key=api_key, http_options={"timeout": 18_000})
        part = types.Part.from_bytes(data=jpeg_bytes, mime_type="image/jpeg")
        for model_name in ("gemini-2.5-flash", "gemini-2.0-flash", "gemini-flash-latest"):
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=[part, prompt],
                )
                parsed = _parse(getattr(resp, "text", "") or "")
                if parsed:
                    return parsed
            except Exception:
                continue
    except Exception as exc:
        print(f"[MaheshwarVision] AI vision fallback skipped: {exc}")
    return None


def _local_fallback_targets(frame, source: str) -> dict[str, Any]:
    """100% offline fallback: uses YuNet faces on camera or salient UI regions on screen."""
    import cv2
    h, w = frame.shape[:2]
    targets: list[dict[str, Any]] = []

    if source == "camera":
        eng = _FacePoseEngine()
        for idx, f in enumerate(eng.detect(frame)[:4], 1):
            fx, fy, fw, fh = f["box"]
            targets.append({
                "label": f"SUBJECT {idx} ({int(f['score'] * 100)}%)",
                "kind": "person",
                "box": [
                    int(fy / h * 1000), int(fx / w * 1000),
                    int((fy + fh) / h * 1000), int((fx + fw) / w * 1000),
                ],
            })
        summary = (
            f"Local optical scan locked {len(targets)} subject(s) in camera view."
            if targets else "Local camera HUD scan complete; no faces detected in frame."
        )
        return {"summary": summary, "targets": targets}

    # Screen fallback: highlight active window / high-detail regions
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 80, 180)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (25, 25))
    closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel)
    cnts, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cnts = sorted(cnts, key=cv2.contourArea, reverse=True)[:4]
    for idx, c in enumerate(cnts, 1):
        x, y, bw, bh = cv2.boundingRect(c)
        if bw * bh < (w * h) * 0.015:
            continue
        targets.append({
            "label": f"UI SECTOR {idx}",
            "kind": "info",
            "box": [int(y / h * 1000), int(x / w * 1000), int((y + bh) / h * 1000), int((x + bw) / w * 1000)],
        })
    return {
        "summary": f"Local tactical screen scan mapped {len(targets)} active UI sector(s).",
        "targets": targets,
    }


def _perform_tactical_scan(source: str, question: str, player) -> str:
    import cv2
    frame = _capture_single_frame(source)
    if frame is None:
        return f"Maheshwar Vision could not capture the {source}."

    # Encode compressed JPEG for fast multimodal analysis
    h, w = frame.shape[:2]
    small = cv2.resize(frame, (960, int(h * 960 / w)), interpolation=cv2.INTER_AREA) if w > 960 else frame
    ok, buf = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 78])
    jpg_bytes = buf.tobytes() if ok else b""

    analysis = _analyze_frame_with_ai(jpg_bytes, source, question) if jpg_bytes else None
    if not analysis:
        analysis = _local_fallback_targets(frame, source)

    summary = str(analysis.get("summary") or "Tactical scan complete.").strip()
    targets = analysis.get("targets") if isinstance(analysis.get("targets"), list) else []

    hud_img = _draw_tactical_scan(frame, targets, f"{source} scan", summary, _get_telemetry())
    _SHOT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = _SHOT_DIR / f"maheshwar_vision_{source}.png"
    cv2.imwrite(str(out_path), hud_img)

    _ui_image(player, str(out_path), f"MAHESHWAR VISION — {source.upper()}")
    target_lines = [f"• {t.get('label', 'Target')} [{t.get('kind', 'info')}]" for t in targets[:8]]
    panel_text = summary + ("\n\nLOCKED TARGETS:\n" + "\n".join(target_lines) if target_lines else "")
    _ui_content(player, "MAHESHWAR VISION SCAN", panel_text)
    return summary


# ── Main Plugin Entry Point ──────────────────────────────────────────────────

def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "status").lower().strip()
        mode = str(params.get("mode") or "media").lower().strip()
        source = str(params.get("source") or "camera").lower().strip()
        question = str(params.get("question") or "").strip()

        if action in ("start_vision", "start", "on", "enable", "helmet"):
            return _VISION.start(player, mode=mode)

        if action in ("stop_vision", "stop", "off", "disable"):
            return _VISION.stop()

        if action == "set_mode":
            return _VISION.set_mode(mode)

        if action == "recalibrate":
            if not _VISION.running():
                return "Maheshwar Vision live control is not running right now."
            return _VISION.recalibrate()

        if action == "close_hud":
            if player is not None and callable(getattr(player, "stop_video", None)):
                try:
                    player.stop_video()
                except Exception:
                    pass
            return "Closed the Maheshwar Vision HUD image."

        if action in ("scan_screen", "scan_camera", "inspect"):
            src = "screen" if action == "scan_screen" else ("camera" if action == "scan_camera" else (
                "screen" if source == "screen" else "camera"
            ))
            if player is None:
                return _perform_tactical_scan(src, question, None)

            def _worker():
                try:
                    res = _perform_tactical_scan(src, question, player)
                    _ui_say(
                        player,
                        f"[MAHESHWAR VISION RESULT] {res} — Deliver this concisely in the user's language.",
                    )
                except Exception as exc:
                    _ui_log(player, f"ERR: maheshwar_vision scan — {exc}")

            threading.Thread(target=_worker, name="maheshwar-vision-scan", daemon=True).start()
            return f"Initiating Maheshwar Vision tactical {src} scan now."

        # Status
        st = _VISION.status()
        text = (
            f"Vision Control: {'ACTIVE' if st['running'] else 'STANDBY'}\n"
            f"Control Mode: {st['mode'].upper()}\n"
            f"Gaze Calibrated: {'YES' if st['calibrated'] else 'NO'}\n"
            f"Last Command: {st['last_cmd'] or 'None'} (total: {st['commands_executed']})"
        )
        _ui_content(player, "MAHESHWAR VISION STATUS", text)
        return (
            f"Maheshwar Vision is {'active in ' + st['mode'] + ' mode' if st['running'] else 'on standby'}. "
            "Say 'start Maheshwar Vision', 'scan screen', or 'scan camera' anytime."
        )
    except Exception as exc:
        return f"Maheshwar Vision encountered an error: {exc}"