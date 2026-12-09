from __future__ import annotations
from core.user_paths import get_user_data_dir

import asyncio
import json
import html as html_lib
import math
import os

import sys
import platform

# Hardware acceleration & WebGL flags for smooth 180fps+ rendering across Windows, macOS, and Linux
_base_chromium_flags = (
    "--enable-gpu-rasterization --enable-zero-copy --ignore-gpu-blocklist "
    "--enable-accelerated-2d-canvas --enable-webgl --enable-webgl2-compute-context "
    "--disable-frame-rate-limit --disable-gpu-vsync --num-raster-threads=4 --disable-gpu-driver-bug-workarounds"
)
if sys.platform == "win32":
    _base_chromium_flags += " --use-angle=d3d11"
elif sys.platform.startswith("linux"):
    _base_chromium_flags += " --no-sandbox --disable-dev-shm-usage"
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", _base_chromium_flags)
import random
import re
import sys
import threading
import time
from collections import deque
from pathlib import Path

import psutil
if platform.system() == "Windows":
    import winreg

from PyQt6.QtCore import (
    QEasingCurve, QEvent, QPoint, QPointF, QRectF, QSize, Qt,
    QTimer, QUrl, QPropertyAnimation, pyqtSignal, QCoreApplication,
)
from PyQt6.QtGui import (
    QAction, QBrush, QColor, QDragEnterEvent, QDropEvent, QFont,
    QIcon, QImage, QKeySequence, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
    QRadialGradient, QShortcut,
)
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QColorDialog, QComboBox, QDialog, QFileDialog, QFrame, QGraphicsOpacityEffect, QGridLayout, QHBoxLayout,
    QLabel, QLineEdit, QMenu, QMainWindow, QPushButton, QScrollArea, QSizePolicy, QSlider, QTextEdit,
    QGraphicsDropShadowEffect,
    QStyle, QSystemTrayIcon, QVBoxLayout, QWidget, QProgressBar,
    QStackedWidget, QInputDialog, QMessageBox,
)

try:
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
except Exception:
    pass

try:
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    WEB_ENGINE_AVAILABLE = True
except Exception:
    WEB_ENGINE_AVAILABLE = False

# removed unused discord_bot
from gesture_utils import estimate_gesture_state, estimate_two_hand_zoom, orient_cursor_for_display, GestureTracker
# removed unused smart_home
# unused
# unused
# unused
# unused
# unused

def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent

BASE_DIR = _base_dir()
CONFIG_DIR = BASE_DIR / "config"

class C:
    BG        = "#020305"
    PANEL     = "#07080b"
    PANEL2    = "#0d0f14"
    BORDER    = "rgba(0, 229, 255, 0.16)"
    BORDER_B  = "rgba(0, 229, 255, 0.35)"
    BORDER_A  = "rgba(255, 255, 255, 0.20)"
    PRI       = "#ffffff"
    PRI_DIM   = "#e2e8f0"
    PRI_GHO   = "rgba(255, 255, 255, 0.12)"
    ACC       = "#00e5ff"
    ACC2      = "#80ffff"
    GREEN     = "#37ff5f"
    GREEN_D   = "#1dcc43"
    RED       = "#ff3b30"
    MUTED_C   = "#00e5ff"
    TEXT      = "#f4f6f8"
    TEXT_DIM  = "#8e949d"
    TEXT_MED  = "#c5cad2"
    WHITE     = "#ffffff"
    DARK      = "#000000"
    BAR_BG    = "#222222"
    ICE       = "#00e5ff"
    ICE_DIM   = "#0099cc"
    ICE_GHO   = "rgba(0, 229, 255, 0.15)"
    _listeners: list = []

    @classmethod
    def register_listener(cls, callback):
        if callback not in cls._listeners:
            cls._listeners.append(callback)

    @classmethod
    def unregister_listener(cls, callback):
        if callback in cls._listeners:
            cls._listeners.remove(callback)

    @classmethod
    def load_theme(cls, theme_hex: str):
        if not theme_hex.startswith("#") or len(theme_hex) != 7:
            # Fallback to predefined colors if it's not a hex or just a word
            if theme_hex.lower() == "blue": theme_hex = "#007aff"
            elif theme_hex.lower() == "green": theme_hex = "#37ff5f"
            elif theme_hex.lower() == "red": theme_hex = "#ff3b30"
            elif theme_hex.lower() == "ice": theme_hex = "#00e5ff"
            elif theme_hex.lower() == "white": theme_hex = "#ffffff"
            else: theme_hex = "#ffffff"
            
        import colorsys
        try:
            r = int(theme_hex[1:3], 16)
            g = int(theme_hex[3:5], 16)
            b = int(theme_hex[5:7], 16)
        except Exception:
            r, g, b = 255, 255, 255
            theme_hex = "#ffffff"
            
        h, l, s = colorsys.rgb_to_hls(r/255.0, g/255.0, b/255.0)
        
        # Dim (darker by reducing l by 15%)
        l_dim = max(0.0, l - 0.15)
        r_dim, g_dim, b_dim = colorsys.hls_to_rgb(h, l_dim, s)
        hex_dim = f"#{int(r_dim*255):02x}{int(g_dim*255):02x}{int(b_dim*255):02x}"
        
        # Acc2 (lighter by increasing l by 15%)
        l_light = min(1.0, l + 0.15)
        r_light, g_light, b_light = colorsys.hls_to_rgb(h, l_light, s)
        hex_light = f"#{int(r_light*255):02x}{int(g_light*255):02x}{int(b_light*255):02x}"

        cls.PRI       = theme_hex
        cls.PRI_DIM   = hex_dim
        cls.PRI_GHO   = f"rgba({r}, {g}, {b}, 0.15)"
        cls.ACC       = "#00e5ff" if theme_hex.lower() in ("#ffffff", "#f4f6f8") else theme_hex
        cls.ACC2      = "#80ffff" if theme_hex.lower() in ("#ffffff", "#f4f6f8") else hex_light
        cls.MUTED_C   = "#00e5ff" if theme_hex.lower() in ("#ffffff", "#f4f6f8") else theme_hex
        cls.BORDER    = f"rgba({r}, {g}, {b}, 0.15)"
        cls.BORDER_B  = "rgba(0, 229, 255, 0.35)" if theme_hex.lower() in ("#ffffff", "#f4f6f8") else f"rgba({r}, {g}, {b}, 0.25)"
        cls.BORDER_A  = f"rgba({r}, {g}, {b}, 0.18)"

        for cb in list(cls._listeners):
            try:
                cb()
            except Exception:
                pass

class _GestureRenderCanvas(QWidget):
    CONNECTIONS = [
        (0, 1), (1, 2), (2, 3), (3, 4),
        (0, 5), (5, 6), (6, 7), (7, 8),
        (5, 9), (9, 10), (10, 11), (11, 12),
        (9, 13), (13, 14), (14, 15), (15, 16),
        (13, 17), (17, 18), (18, 19), (19, 20),
        (0, 17)
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setAutoFillBackground(False)
        self._landmarks: list[tuple[float, float, float]] = []
        self._hand_visible = False
        self._search_phase = 0
        self._target_opacity = 0.0
        self._skeleton_opacity = 0.0
        self._invert_x = False

    def set_invert_x(self, invert: bool):
        self._invert_x = invert
        self.update()

    def set_landmarks(self, landmarks: list[tuple[float, float, float]]):
        self._landmarks = landmarks or []
        self.update()

    def set_hand_visible(self, visible: bool):
        self._hand_visible = visible
        self._target_opacity = 1.0 if visible else 0.0
        self.update()

    def set_search_phase(self, phase: int):
        self._search_phase = phase
        self.update()

    def _normalized_points(self, rect: QRectF) -> list[QPointF]:
        if not self._landmarks:
            return []
        xs = [p[0] for p in self._landmarks]
        ys = [p[1] for p in self._landmarks]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        bbox_w = max_x - min_x
        bbox_h = max_y - min_y
        if bbox_w < 1e-4:
            bbox_w = 1e-4
        if bbox_h < 1e-4:
            bbox_h = 1e-4
        avail_w = rect.width() * 0.82
        avail_h = rect.height() * 0.82
        scale = min(avail_w / bbox_w, avail_h / bbox_h)
        center_x = rect.center().x()
        center_y = rect.center().y()
        mid_x = (min_x + max_x) / 2.0
        mid_y = (min_y + max_y) / 2.0
        points: list[QPointF] = []
        for x, y, _ in self._landmarks:
            if getattr(self, "_invert_x", False):
                px = center_x - (x - mid_x) * scale
            else:
                px = center_x + (x - mid_x) * scale
            py = center_y + (y - mid_y) * scale
            points.append(QPointF(px, py))
        return points

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        painter.fillRect(rect, QColor(3, 4, 7))

        if self._hand_visible and len(self._landmarks) >= 21:
            # animate opacity toward target
            self._skeleton_opacity += (self._target_opacity - self._skeleton_opacity) * 0.24
            pts = self._normalized_points(rect)
            if pts:
                # soft glow
                glow_pen = QPen(QColor(0, 229, 255, int(120 * self._skeleton_opacity)), 18,
                                Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
                painter.setPen(glow_pen)
                for a, b in self.CONNECTIONS:
                    painter.drawLine(pts[a], pts[b])

                edge_pen = QPen(QColor(255, 220, 150, int(220 * self._skeleton_opacity)), 4,
                                Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
                painter.setPen(edge_pen)
                for a, b in self.CONNECTIONS:
                    painter.drawLine(pts[a], pts[b])

                for point in pts:
                    radius = 7.0
                    grad = QRadialGradient(point, radius * 2.2)
                    grad.setColorAt(0.0, QColor(255, 255, 255, int(240 * self._skeleton_opacity)))
                    grad.setColorAt(0.15, QColor(0, 229, 255, int(180 * self._skeleton_opacity)))
                    grad.setColorAt(1.0, QColor(255, 160, 40, int(16 * self._skeleton_opacity)))
                    painter.setBrush(QBrush(grad))
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.drawEllipse(point, radius * 1.4, radius * 1.4)
                    painter.setBrush(QColor(255, 255, 255, int(230 * self._skeleton_opacity)))
                    painter.drawEllipse(point, 3.5, 3.5)
        else:
            self._skeleton_opacity += (self._target_opacity - self._skeleton_opacity) * 0.24
            dot_count = (self._search_phase // 8) % 4
            message = "Searching for hand" + ("." * dot_count)
            painter.setPen(QColor(200, 200, 220, 180))
            painter.setFont(QFont("Segoe UI", 10, QFont.Weight.Medium))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, message)

        painter.end()

class GestureCameraPreview(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("GestureCameraPreview")
        self.setStyleSheet(
            f"""
            QFrame#GestureCameraPreview {{
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 rgba(9, 10, 14, 255),
                    stop:1 rgba(3, 4, 7, 255));
                border: 1px solid rgba(0, 229, 255, 0.24);
                border-radius: 16px;
            }}
            QLabel {{ background: transparent; }}
            """
        )
        self._cap = None
        self._timer = None
        self._hands = None
        self._use_tasks_api = False
        self._vision_module = None
        self._prev_pinch = False
        self._gesture_tracker = GestureTracker()
        self._smoothed_cursor: tuple[float, float] | None = None
        self._smoothed_screen: tuple[float, float] | None = None
        self._smoothed_landmarks: list[tuple[float, float, float]] | None = None
        self._search_phase = 0
        self._smoothing_alpha = 0.8
        self._gesture_canvas_alpha = 0.0
        self._sensitivity = 2.2
        self._sensitivity_levels = {"Low": 1.6, "Medium": 2.2, "High": 3.0, "Ultra": 4.0}
        self._invert_cursor_x = False
        self._invert_cursor_y = False
        self._cursor_calibration_x_min: float | None = None
        self._cursor_calibration_x_max: float | None = None
        self._cursor_calibration_y_min: float | None = None
        self._cursor_calibration_y_max: float | None = None
        self._last_screen_pos: tuple[int, int] | None = None
        self._cursor_anchor: tuple[float, float] | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(10)

        title = QLabel("HAND TRACKING")
        title.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        title.setStyleSheet(f"color: {C.WHITE}; letter-spacing: 1px;")
        header_row.addWidget(title)
        header_row.addStretch(1)

        self._status_dot = QLabel()
        self._status_dot.setFixedSize(12, 12)
        self._status_dot.setStyleSheet("border-radius: 6px; background: #ffb347;")
        header_row.addWidget(self._status_dot)

        self._status_text = QLabel("SEARCHING")
        self._status_text.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        self._status_text.setStyleSheet("color: #ffb347;")
        header_row.addWidget(self._status_text)

        self._invert_btn = QPushButton("⇄ Invert: OFF")
        self._invert_btn.setCheckable(True)
        self._invert_btn.setChecked(False)
        self._invert_btn.setFixedHeight(26)
        self._invert_btn.setStyleSheet(
            "QPushButton { background: rgba(0, 229, 255, 0.15); color: #ffb347; border: 1px solid rgba(0, 229, 255, 0.4); border-radius: 6px; padding: 2px 8px; font-size: 11px; font-weight: bold; }"
            "QPushButton:!checked { background: rgba(255, 255, 255, 0.05); color: #888; border: 1px solid rgba(255, 255, 255, 0.15); }"
        )
        def _toggle_invert(checked):
            self._invert_cursor_x = checked
            self._hand_canvas.set_invert_x(checked)
            self._invert_btn.setText("⇄ Invert: ON" if checked else "⇄ Invert: OFF")
        self._invert_btn.toggled.connect(_toggle_invert)
        header_row.addWidget(self._invert_btn)

        self._sensitivity_select = QComboBox()
        self._sensitivity_select.addItems(["Low", "Medium", "High", "Ultra"])
        self._sensitivity_select.setCurrentText("Medium")
        self._sensitivity_select.setFixedWidth(84)
        self._sensitivity_select.setStyleSheet(
            "QComboBox { background: rgba(255,255,255,0.05); color: #f4f6f8; border: 1px solid rgba(0, 229, 255,0.24); border-radius: 8px; padding: 4px 8px; }"
            "QComboBox::drop-down { border: none; }")
        self._sensitivity_select.currentTextChanged.connect(self._set_sensitivity_level)
        header_row.addWidget(self._sensitivity_select)
        lay.addLayout(header_row)

        self._hand_canvas = _GestureRenderCanvas(self)
        self._hand_canvas.setFixedHeight(220)
        self._hand_canvas.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        lay.addWidget(self._hand_canvas)

        self._status_hint_label = QLabel("Initializing hand detection...")
        self._status_hint_label.setFont(QFont("Segoe UI", 8))
        self._status_hint_label.setStyleSheet(f"color: {C.TEXT_DIM};")
        self._status_hint_label.setWordWrap(True)
        lay.addWidget(self._status_hint_label)

        self._gesture_guide = QLabel(
            "GESTURES  •  Pinch: click  •  Open palm: play/pause  •  Swipe: next/previous"
            "  •  Peace: screenshot  •  Thumbs: volume  •  Three fingers: scroll  •  Two hands: browser zoom"
        )
        self._gesture_guide.setWordWrap(True)
        self._gesture_guide.setFont(QFont("Segoe UI", 7))
        self._gesture_guide.setStyleSheet("color: rgba(190, 205, 220, 180); padding: 2px 0;")
        lay.addWidget(self._gesture_guide)

        footer = QGridLayout()
        footer.setContentsMargins(0, 0, 0, 0)
        footer.setHorizontalSpacing(16)
        footer.setVerticalSpacing(8)

        self._status_value = QLabel("Searching")
        self._confidence_value = QLabel("0%")
        self._gesture_value = QLabel("None")
        self._cursor_value = QLabel("Inactive")

        for idx, (label_text, value_label) in enumerate([
            ("Status", self._status_value),
            ("Confidence", self._confidence_value),
            ("Gesture", self._gesture_value),
            ("Cursor", self._cursor_value),
        ]):
            label = QLabel(label_text.upper())
            label.setFont(QFont("Segoe UI", 7, QFont.Weight.DemiBold))
            label.setStyleSheet(f"color: {C.TEXT_DIM};")
            value_label.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            value_label.setStyleSheet(f"color: {C.WHITE};")
            footer.addWidget(label, idx, 0)
            footer.addWidget(value_label, idx, 1)

        lay.addLayout(footer)

        self._expanded_height = 344
        self._collapsed_height = 64

        try:
            self.setFixedHeight(self._expanded_height)
        except Exception:
            pass

        self._set_status("Camera offline", "lost")
        # Do not start camera automatically

    def closeEvent(self, event):
        self._stop_camera()
        super().closeEvent(event)

    def mousePressEvent(self, event):
        try:
            if event.button() == Qt.MouseButton.LeftButton:
                self._toggle_camera()
                event.accept()
                return
        except Exception:
            pass
        return super().mousePressEvent(event)

    def _set_status(self, text: str, level: str = "searching"):
        self._status_hint_label.setText(text)
        self._status_value.setText(level.capitalize())
        colors = {
            "tracking": C.GREEN,
            "searching": "#ffb347",
            "lost": C.RED,
        }
        color = colors.get(level, "#ffb347")
        self._status_dot.setStyleSheet(f"border-radius: 6px; background: {color};")
        self._status_text.setText(level.upper())
        self._status_text.setStyleSheet(f"color: {color};")

    def _start_camera(self):
        if self._cap is not None:
            return
        try:
            import cv2
            cap = None
            backends = [cv2.CAP_DSHOW] if hasattr(cv2, "CAP_DSHOW") else []
            backends.append(cv2.CAP_ANY)
            for backend in backends:
                for idx in (0, 1):
                    try:
                        c = cv2.VideoCapture(idx, backend)
                        if c is not None and c.isOpened():
                            c.set(cv2.CAP_PROP_FRAME_WIDTH, 320)
                            c.set(cv2.CAP_PROP_FRAME_HEIGHT, 240)
                            ret, test_frame = c.read()
                            if ret and test_frame is not None:
                                cap = c
                                break
                            c.release()
                    except Exception:
                        pass
                if cap is not None:
                    break

            if cap is None or not cap.isOpened():
                if cap is not None:
                    try:
                        cap.release()
                    except Exception:
                        pass
                raise RuntimeError("camera unavailable")
            self._cap = cap
            self._timer = QTimer(self)
            self._timer.timeout.connect(self._tick)
            self._timer.start(30)
            self._set_status("Camera ready. Move your hand to steer the cursor.", "searching")
            try:
                import pyautogui
                pyautogui.FAILSAFE = False
            except Exception:
                pass
        except Exception as exc:
            self._set_status(f"Gesture camera is offline: {exc}", "lost")

        if self._cap is not None:
            try:
                self.setFixedHeight(self._expanded_height)
            except Exception:
                pass

    def _stop_camera(self):
        if self._timer is not None:
            self._timer.stop()
            self._timer.deleteLater()
            self._timer = None
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:
                pass
            self._cap = None
        if self._hands is not None:
            try:
                self._hands.close()
            except Exception:
                pass
            self._hands = None

        # A restarted camera session must not inherit a held pinch, swipe
        # history, or stale cursor position from the previous session.
        self._gesture_tracker.reset()
        self._prev_pinch = False
        self._smoothed_cursor = None
        self._smoothed_screen = None
        self._smoothed_landmarks = None
        self._last_screen_pos = None
        self._cursor_anchor = None

        try:
            self.setFixedHeight(self._collapsed_height)
        except Exception:
            pass
        self._set_status("Camera stopped", "lost")

    def _download_hand_landmarker_model(self, model_path: Path) -> bool:
        temp_path = model_path.with_suffix(model_path.suffix + ".download")
        try:
            import urllib.request

            self._set_status("Downloading gesture model...", "searching")
            model_path.parent.mkdir(parents=True, exist_ok=True)
            req = urllib.request.Request(
                MODEL_DOWNLOAD_URL,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) BrahmaAI/1.0"}
            )
            with urllib.request.urlopen(req, timeout=60) as response:
                with open(temp_path, "wb") as out_file:
                    while True:
                        chunk = response.read(8192)
                        if not chunk:
                            break
                        out_file.write(chunk)
            temp_path.replace(model_path)
            return True
        except Exception as exc:
            try:
                if temp_path.exists():
                    temp_path.unlink()
            except Exception:
                pass
            self._set_status(
                f"Gesture model download failed: {exc}. "
                f"Put hand_landmarker.task into {model_path.parent} and restart.",
                "lost",
            )
            return False

    def _tick(self):
        if self._cap is None:
            return
        try:
            ret, frame = self._cap.read()
            if not ret or frame is None:
                self._set_status("Camera feed dropped. Trying again…", "lost")
                return
            self._process_frame(frame)
        except Exception as exc:
            self._set_status(f"Gesture camera error: {exc}", "lost")

    def _process_frame(self, frame):
        try:
            import cv2
        except Exception as exc:
            self._set_status(f"Gesture camera unavailable: {exc}", "lost")
            return

        # Mirror before detection so cursor coordinates already match the preview.
        # The cursor's Invert toggle is therefore OFF by default.
        frame = cv2.flip(frame, 1)

        import importlib

        mp = None
        try:
            mp = importlib.import_module("mediapipe")
        except Exception:
            pass

        if mp is None:
            self._set_status(
                "Gesture camera unavailable: mediapipe not found. "
                "Install it into the app venv: .venv\\Scripts\\python.exe -m pip install mediapipe",
                "lost",
            )
            return

        if self._hands is None:
            HandsClass = None
            try:
                solutions = getattr(mp, "solutions", None)
                if solutions is not None and hasattr(solutions, "hands"):
                    HandsClass = solutions.hands.Hands
            except Exception:
                HandsClass = None

            if HandsClass is not None:
                try:
                    self._hands = HandsClass(
                        static_image_mode=False,
                        max_num_hands=2,
                        min_detection_confidence=0.5,
                        min_tracking_confidence=0.5,
                    )
                    self._use_tasks_api = False
                except Exception as exc:
                    self._set_status(f"Gesture init error: {exc}", "lost")
                    return
            else:
                vision = None
                try:
                    vision = importlib.import_module("mediapipe.tasks.python.vision")
                except Exception:
                    vision = None

                if vision is None or not hasattr(vision, "HandLandmarker"):
                    self._set_status(
                        "Gesture camera unavailable: mediapipe Tasks API not available. "
                        "Install mediapipe into the app venv and restart.",
                        "lost",
                    )
                    return

                model_dir = CONFIG_DIR / "models"
                model_dir.mkdir(parents=True, exist_ok=True)
                model_path = model_dir / "hand_landmarker.task"
                if not model_path.exists():
                    # Check local bundled directories first before network download
                    found_bundled = None
                    candidate_dirs = [
                        BASE_DIR / "config" / "models",
                        Path(__file__).resolve().parent / "config" / "models",
                        BASE_DIR / "dist" / "BrahmaEvo" / "_internal" / "config" / "models",
                    ]
                    if hasattr(sys, "_MEIPASS"):
                        candidate_dirs.append(Path(sys._MEIPASS) / "config" / "models")
                    for c_dir in candidate_dirs:
                        c_file = c_dir / "hand_landmarker.task"
                        if c_file.exists() and c_file.stat().st_size > 1000:
                            found_bundled = c_file
                            break
                    if found_bundled:
                        try:
                            import shutil
                            shutil.copy2(str(found_bundled), str(model_path))
                        except Exception:
                            model_path = found_bundled
                    else:
                        self._set_status("Downloading model", "searching")
                        if not self._download_hand_landmarker_model(model_path):
                            return

                try:
                    # The Tasks API defaults to one hand. Explicitly request two
                    # so the two-hand spread/close zoom gesture can actually run.
                    tasks_python = importlib.import_module("mediapipe.tasks.python")
                    options = vision.HandLandmarkerOptions(
                        base_options=tasks_python.BaseOptions(model_asset_path=str(model_path)),
                        num_hands=2,
                    )
                    self._hands = vision.HandLandmarker.create_from_options(options)
                    self._use_tasks_api = True
                    self._vision_module = vision
                except Exception as exc:
                    self._set_status(f"Gesture init error: {exc}", "lost")
                    return

        height, width = frame.shape[:2]
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        landmarks: list[tuple[float, float, float]] = []
        hands_landmarks: list[list[tuple[float, float, float]]] = []
        confidence = 0.0

        if self._use_tasks_api:
            try:
                import numpy as np
                image_lib = importlib.import_module("mediapipe.tasks.python.vision.core.image")
                mp_image = image_lib.Image(image_lib.ImageFormat.SRGB, np.ascontiguousarray(rgb))
                results = self._hands.detect(mp_image)
            except Exception as exc:
                self._set_status(f"Gesture task detect error: {exc}", "lost")
                return
            for detected_hand in (getattr(results, "hand_landmarks", None) or [])[:2]:
                hand_points = [(point.x, point.y, point.z) for point in detected_hand]
                if hand_points:
                    hands_landmarks.append(hand_points)
            if hands_landmarks:
                landmarks = hands_landmarks[0]
                confidence = 1.0
        else:
            results = self._hands.process(rgb)
            for detected_hand in (getattr(results, "multi_hand_landmarks", None) or [])[:2]:
                hand_points = [(point.x, point.y, point.z) for point in detected_hand.landmark]
                if hand_points:
                    hands_landmarks.append(hand_points)
            if hands_landmarks:
                landmarks = hands_landmarks[0]
            if getattr(results, "multi_handedness", None) and results.multi_handedness:
                try:
                    confidence = float(results.multi_handedness[0].classification[0].score)
                except Exception:
                    confidence = 1.0 if landmarks else 0.0

        gesture = estimate_gesture_state(landmarks, tracker=self._gesture_tracker)
        two_hand_action = estimate_two_hand_zoom(hands_landmarks, tracker=self._gesture_tracker)
        world_lm = None
        try:
            _res = locals().get("results")
            _hwl = getattr(_res, "hand_world_landmarks", None)
            if _hwl:
                world_lm = [(pt.x, pt.y, pt.z) for pt in _hwl[0]]
            else:
                _mhwl = getattr(_res, "multi_hand_world_landmarks", None)
                if _mhwl:
                    world_lm = [(pt.x, pt.y, pt.z) for pt in _mhwl[0].landmark]
        except Exception:
            world_lm = None

        ctrl = self._get_neural_ctrl()
        if ctrl is not None:
            ctrl.set_invert_x(bool(getattr(self, "_invert_cursor_x", True)))
            out, pill = ctrl.process(landmarks, world_landmarks=world_lm, confidence=confidence)
            if pill:
                self._show_gesture_toast(f"⚡ JARVIS Air: {pill}")
            if out.paused:
                gesture["gesture_name"] = "Paused (Fist)"
            elif out.state != "HOVER":
                gesture["gesture_name"] = out.state.replace("_", " ").title()
            if not out.paused and out.state == "HOVER":
                if two_hand_action:
                    self._handle_air_action(two_hand_action)
                _act = gesture.get("action")
                if _act and _act not in ("volume_up", "volume_down") and not (len(hands_landmarks) > 1 and _act == "play_pause"):
                    self._handle_air_action(_act)
            self._prev_pinch = out.state in ("PINCH_ARMED", "DRAG", "WRIST_DIAL")
        else:
            if not gesture.get("hand_detected"):
                self._smoothed_cursor = None
                self._last_screen_pos = None
            if two_hand_action:
                self._handle_air_action(two_hand_action)
            if gesture.get("action") and not (len(hands_landmarks) > 1 and gesture.get("action") == "play_pause"):
                self._handle_air_action(gesture["action"])
            if gesture.get("cursor"):
                norm = self._calibrate_and_smooth_cursor(gesture["cursor"])
                self._move_cursor(norm)
            if gesture.get("pinch_triggered"):
                self._trigger_click()
            self._prev_pinch = bool(gesture.get("pinch", False))

        self._render_hand(landmarks, gesture, confidence)

    def _handle_air_action(self, action: str):
        try:
            from actions.spotify_controller import _press_media_key
            import pyautogui

            if action == "play_pause":
                _press_media_key("playpause")
                self._show_gesture_toast("✋ Air Gesture: Play / Pause")

            elif action == "swipe_right":
                # If tracking is inverted, swiping hand to user's right moves next
                _press_media_key("nexttrack")
                try:
                    pyautogui.press("right")
                except Exception:
                    pass
                self._show_gesture_toast("👉 Air Gesture: Next Track / Slide")

            elif action == "swipe_left":
                _press_media_key("prevtrack")
                try:
                    pyautogui.press("left")
                except Exception:
                    pass
                self._show_gesture_toast("👈 Air Gesture: Previous Track / Slide")

            elif action == "volume_up":
                _press_media_key("volumeup")
                self._show_gesture_toast("👍 Air Gesture: Volume Up")

            elif action == "volume_down":
                _press_media_key("volumedown")
                self._show_gesture_toast("👎 Air Gesture: Volume Down")

            elif action == "scroll_up":
                pyautogui.scroll(3)
                self._show_gesture_toast("☝️ Air Gesture: Scroll Up")

            elif action == "scroll_down":
                pyautogui.scroll(-3)
                self._show_gesture_toast("☝️ Air Gesture: Scroll Down")

            elif action in ("zoom_in", "zoom_out"):
                host_window = self.window()
                browser_window = getattr(host_window, "_embedded_browser_window", None)
                if browser_window is not None:
                    current_zoom = browser_window.view.zoomFactor()
                    delta = 0.10 if action == "zoom_in" else -0.10
                    browser_window.view.setZoomFactor(max(0.5, min(2.0, current_zoom + delta)))
                    self._show_gesture_toast("👐 Air Gesture: Browser Zoom In" if action == "zoom_in" else "👐 Air Gesture: Browser Zoom Out")
                else:
                    self._show_gesture_toast("Open the embedded browser to use two-hand zoom")

            elif action == "screenshot":
                from datetime import datetime
                from pathlib import Path
                desktop_dir = Path.home() / "Desktop"
                desktop_dir.mkdir(parents=True, exist_ok=True)
                ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                shot_path = desktop_dir / f"screenshot_{ts}.png"
                pyautogui.screenshot(str(shot_path))
                self._show_gesture_toast("✌️ Screenshot saved to Desktop!")

        except Exception as e:
            print(f"[AirGesture] Action '{action}' error: {e}")

    def _show_gesture_toast(self, text: str):
        try:
            if hasattr(self, "_status_hint_label"):
                self._status_hint_label.setText(text)
                self._status_hint_label.setStyleSheet("color: #ffb347; font-weight: bold;")
        except Exception:
            pass

    def _render_hand(self, landmarks: list[tuple[float, float, float]], gesture: dict, confidence: float):
        has_hand = bool(landmarks and len(landmarks) >= 21)
        if has_hand:
            if self._smoothed_landmarks is None or len(self._smoothed_landmarks) != len(landmarks):
                self._smoothed_landmarks = landmarks.copy()
            else:
                alpha = 0.32
                smoothed: list[tuple[float, float, float]] = []
                for prev, current in zip(self._smoothed_landmarks, landmarks):
                    sx, sy, sz = prev
                    tx, ty, tz = current
                    smoothed.append((sx + alpha * (tx - sx), sy + alpha * (ty - sy), sz + alpha * (tz - sz)))
                self._smoothed_landmarks = smoothed
            self._hand_canvas.set_landmarks(self._smoothed_landmarks)
            self._hand_canvas.set_hand_visible(True)
            self._hand_canvas.set_search_phase(0)
            self._set_status("Hand detected and tracking.", "tracking")
            self._confidence_value.setText(f"{int(confidence * 100)}%")
            self._gesture_value.setText(gesture.get("gesture_name", "Open Hand"))
            self._cursor_value.setText("Active" if gesture.get("cursor") else "Inactive")
        else:
            self._hand_canvas.set_hand_visible(False)
            self._search_phase = (self._search_phase + 1) % 32
            self._hand_canvas.set_search_phase(self._search_phase)
            self._set_status("Searching for hand...", "searching")
            self._confidence_value.setText("0%")
            self._gesture_value.setText("None")
            self._cursor_value.setText("Inactive")

    def _calibrate_and_smooth_cursor(self, cursor: tuple[float, float]) -> tuple[float, float]:
        raw_x = float(cursor[0])
        raw_y = float(cursor[1])

        raw_x, raw_y = orient_cursor_for_display(
            (raw_x, raw_y),
            invert_x=self._invert_cursor_x,
            invert_y=self._invert_cursor_y,
        )

        try:
            s = float(self._sensitivity)
        except Exception:
            s = 2.5

        # Expand central active range so comfortable hand movements easily reach 0.0 and 1.0 edges
        mapped_x = (raw_x - 0.5) * s + 0.5
        mapped_y = (raw_y - 0.5) * s + 0.5

        mapped_x = max(0.0, min(1.0, mapped_x))
        mapped_y = max(0.0, min(1.0, mapped_y))

        if self._smoothed_cursor is None:
            self._smoothed_cursor = (mapped_x, mapped_y)
        else:
            sx, sy = self._smoothed_cursor
            dist = math.hypot(mapped_x - sx, mapped_y - sy)
            # Dynamic smoothing: high responsiveness for quick movements to reach screen corners instantly
            a = max(0.60, min(0.95, 0.60 + dist * 2.5))
            self._smoothed_cursor = (sx + a * (mapped_x - sx), sy + a * (mapped_y - sy))

        return self._smoothed_cursor

    def _set_sensitivity_level(self, level: str) -> None:
        self._sensitivity = self._sensitivity_levels.get(level, self._sensitivity_levels["Medium"])

    def _move_cursor(self, cursor):
        try:
            import pyautogui
            pyautogui.PAUSE = 0

            try:
                import ctypes
                screen_w = int(ctypes.windll.user32.GetSystemMetrics(0))
                screen_h = int(ctypes.windll.user32.GetSystemMetrics(1))
            except Exception:
                screen_w, screen_h = pyautogui.size()

            if screen_w <= 0 or screen_h <= 0:
                screen_w, screen_h = pyautogui.size()

            nx = max(0.0, min(1.0, float(cursor[0])))
            ny = max(0.0, min(1.0, float(cursor[1])))

            target_x = int(round(nx * (screen_w - 1)))
            target_y = int(round(ny * (screen_h - 1)))

            target_x = max(0, min(screen_w - 1, target_x))
            target_y = max(0, min(screen_h - 1, target_y))

            dead_zone = 2
            if self._last_screen_pos is not None:
                last_x, last_y = self._last_screen_pos
                if abs(target_x - last_x) <= dead_zone and abs(target_y - last_y) <= dead_zone:
                    return

            self._last_screen_pos = (target_x, target_y)
            pyautogui.moveTo(target_x, target_y, _pause=False)
        except Exception:
            pass

    def _trigger_click(self):
        try:
            import pyautogui
            pyautogui.click(button="left")
        except Exception:
            pass

    def _get_neural_ctrl(self):
        if not hasattr(self, "_neural_ctrl"):
            try:
                from brahma.controller import BrahmaNeuralController
                self._neural_ctrl = BrahmaNeuralController(use_reticle=True)
            except Exception as exc:
                print(f"[JARVIS] Fallback to legacy gestures: {exc}")
                self._neural_ctrl = None
        return self._neural_ctrl

    def _neural_shutdown(self):
        ctrl = getattr(self, "_neural_ctrl", None)
        if ctrl is not None:
            ctrl.shutdown()

    def _toggle_camera(self):
        if self._cap is None:
            self._start_camera()
        else:
            self._stop_camera()

from PyQt6.QtCore import QEvent as _QEvent
from PyQt6.QtWidgets import QMenu as _QMenu
import json as _json
from pathlib import Path as _Path

_GESTURE_POS_FILE = _Path(__file__).resolve().parent.parent / "config" / "gesture_card_pos.json"

class FloatingGestureCard(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._drag_origin = self._card_origin = None
        self._drag_moved = False
        self._tracking_on = False
        self._headless = False
        self._saved_pos = self._load_saved_pos()
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(8)
        self.btn = QPushButton("\U0001f590 Gestures")
        self.btn.setFixedSize(116, 36)
        self.btn.setCursor(Qt.CursorShape.OpenHandCursor)
        self.btn.setToolTip("Click: Start/Stop | Hold & Drag: Move | Right-click: JARVIS Air Menu")
        self._s_idle = "QPushButton { background: #0c0e12; color: #fff; border: 1px solid rgba(0,229,255,0.25); border-radius: 8px; font-weight: bold; } QPushButton:hover { color: #00e5ff; border: 1px solid #00e5ff; }"
        self._s_on = "QPushButton { background: rgba(0,229,255,0.18); color: #00e5ff; border: 1px solid #00e5ff; border-radius: 8px; font-weight: bold; } QPushButton:hover { background: rgba(0,229,255,0.28); }"
        self.btn.setStyleSheet(self._s_idle)
        self.btn.clicked.connect(self.toggle_preview)
        self.btn.installEventFilter(self)
        btn_lay = QHBoxLayout()
        btn_lay.addStretch(1)
        btn_lay.addWidget(self.btn)
        self.lay.addLayout(btn_lay)
        self.preview = GestureCameraPreview()
        self.preview.setFixedSize(280, 210)
        self.preview.hide()
        self.lay.addWidget(self.preview)

    def _load_saved_pos(self):
        try:
            if _GESTURE_POS_FILE.exists():
                d = _json.loads(_GESTURE_POS_FILE.read_text(encoding="utf-8"))
                return (int(d["x"]), int(d["y"]))
        except Exception:
            pass
        return None

    def _save_pos(self, x: int, y: int) -> None:
        self._saved_pos = (int(x), int(y))
        try:
            _GESTURE_POS_FILE.parent.mkdir(parents=True, exist_ok=True)
            _GESTURE_POS_FILE.write_text(_json.dumps({"x": int(x), "y": int(y)}), encoding="utf-8")
        except Exception:
            pass

    def reset_position(self) -> None:
        self._saved_pos = None
        try:
            _GESTURE_POS_FILE.unlink(missing_ok=True)
        except Exception:
            pass
        if self.window() and hasattr(self.window(), "resizeEvent"):
            self.window().resizeEvent(None)

    def reposition(self, parent_widget, right_panel_w: int = 0) -> None:
        self.adjustSize()
        gw, gh = self.width(), self.height()
        pw, ph = parent_widget.width(), parent_widget.height()
        x, y = self._saved_pos if self._saved_pos is not None else (max(12, pw - right_panel_w - gw - 22), 18)
        self.setGeometry(max(6, min(x, max(6, pw - gw - 6))), max(6, min(y, max(6, ph - gh - 6))), gw, gh)
        self.raise_()

    def _open_menu(self, global_pos) -> None:
        menu = _QMenu(self)
        menu.setStyleSheet("QMenu { background: #0d1117; color: #e6f7ff; border: 1px solid #00e5ff; } QMenu::item:selected { background: rgba(0,229,255,0.22); }")
        ctrl = self.preview._get_neural_ctrl()
        mode_lbl = ctrl.cfg.pointer_mode.title() if ctrl else "Legacy"
        a_head = menu.addAction(f"{'Show' if self._headless else 'Hide'} Camera Box (Headless)")
        a_mode = menu.addAction(f"Pointer Mode: {mode_lbl} (Switch)")
        a_undo = menu.addAction("Undo Last Air Action")
        a_tune1 = menu.addAction("Self-Tune: Fewer Misclicks")
        a_tune2 = menu.addAction("Self-Tune: Faster Response")
        menu.addSeparator()
        a_rst = menu.addAction("Reset Button Position")
        chosen = menu.exec(global_pos)
        if chosen is None:
            return
        if chosen == a_head:
            self._headless = not self._headless
            if self._tracking_on:
                self.preview.setVisible(not self._headless)
                self.btn.setText("\U0001f590 Air ON" if self._headless else "\U0001f590 Gestures")
                self.adjustSize()
                if self.window() and hasattr(self.window(), "resizeEvent"):
                    self.window().resizeEvent(None)
        elif chosen == a_mode and ctrl is not None:
            m = ctrl.toggle_pointer_mode()
            self.preview._show_gesture_toast(f"Mode: {m.title()}")
        elif chosen == a_undo and ctrl is not None:
            self.preview._show_gesture_toast(ctrl.undo_last())
        elif chosen == a_tune1 and ctrl is not None:
            ctrl.cfg.self_tune("misclick")
            self.preview._show_gesture_toast("Tuned: higher precision")
        elif chosen == a_tune2 and ctrl is not None:
            ctrl.cfg.self_tune("laggy")
            self.preview._show_gesture_toast("Tuned: faster response")
        elif chosen == a_rst:
            self.reset_position()

    def eventFilter(self, obj, ev):
        if obj is self.btn:
            t = ev.type()
            if t == _QEvent.Type.MouseButtonPress:
                if ev.button() == Qt.MouseButton.RightButton:
                    self._open_menu(ev.globalPosition().toPoint())
                    return True
                if ev.button() == Qt.MouseButton.LeftButton:
                    self._drag_origin, self._card_origin, self._drag_moved = ev.globalPosition().toPoint(), self.pos(), False
                    self.btn.setCursor(Qt.CursorShape.ClosedHandCursor)
            elif t == _QEvent.Type.MouseMove and self._drag_origin is not None and (ev.buttons() & Qt.MouseButton.LeftButton):
                delta = ev.globalPosition().toPoint() - self._drag_origin
                if self._drag_moved or delta.manhattanLength() >= 6:
                    self._drag_moved = True
                    par = self.parentWidget()
                    nx, ny = self._card_origin.x() + delta.x(), self._card_origin.y() + delta.y()
                    if par is not None:
                        nx = max(6, min(nx, max(6, par.width() - self.width() - 6)))
                        ny = max(6, min(ny, max(6, par.height() - self.height() - 6)))
                    self.move(nx, ny)
                    self.raise_()
                    return True
            elif t == _QEvent.Type.MouseButtonRelease and ev.button() == Qt.MouseButton.LeftButton:
                self.btn.setCursor(Qt.CursorShape.OpenHandCursor)
                was_drag = self._drag_moved
                self._drag_origin = self._card_origin = None
                self._drag_moved = False
                if was_drag:
                    self.btn.setDown(False)
                    self._save_pos(self.x(), self.y())
                    return True
        return super().eventFilter(obj, ev)

    def toggle_preview(self):
        if self._tracking_on:
            self._tracking_on = False
            self.preview.hide()
            self.preview._stop_camera()
            self.preview._neural_shutdown()
            self.btn.setText("\U0001f590 Gestures")
            self.btn.setStyleSheet(self._s_idle)
        else:
            self._tracking_on = True
            self.preview.setVisible(not self._headless)
            self.preview._start_camera()
            self.btn.setText("\U0001f590 Air ON" if self._headless else "\U0001f590 Gestures")
            self.btn.setStyleSheet(self._s_on)
        self.adjustSize()
        if self.window() and hasattr(self.window(), "resizeEvent"):
            self.window().resizeEvent(None)
