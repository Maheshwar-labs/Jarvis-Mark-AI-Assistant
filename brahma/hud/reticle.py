from __future__ import annotations
import math, time
from PyQt6.QtCore import Qt, QTimer, QRectF
from PyQt6.QtGui import QColor, QFont, QPainter, QPen, QBrush
from PyQt6.QtWidgets import QWidget
from brahma.hud.win32_flags import apply_click_through

class StarkCursorReticle(QWidget):
    """Tiny 150x150 click-through raster Arc-Reactor reticle with 60Hz interpolation."""
    SIZE = 150

    def __init__(self):
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFixedSize(self.SIZE, self.SIZE)

        self._tx = self._ty = self._rx = self._ry = 400.0
        self._state = "HOVER"
        self._analog = 0.0
        self._pill = ""
        self._pill_until = 0.0
        self._last_seen = 0.0
        self._phase = 0.0
        self._flags_applied = False

        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)

    def update_state(self, x: float, y: float, state: str, analog_pinch: float, pill: str = "") -> None:
        now = time.monotonic()
        if not self.isVisible():
            self._rx, self._ry = x, y
            self.move(int(x - self.SIZE * 0.5), int(y - self.SIZE * 0.5))
            self.show()
            if not self._flags_applied:
                self._flags_applied = apply_click_through(self)
            self._timer.start()
        self._tx, self._ty = float(x), float(y)
        self._state = state
        self._analog = max(0.0, min(1.0, float(analog_pinch)))
        self._last_seen = now
        if pill:
            self._pill = pill
            self._pill_until = now + 1.1

    def hide_reticle(self) -> None:
        self._timer.stop()
        if self.isVisible():
            self.hide()

    def _tick(self) -> None:
        now = time.monotonic()
        if (now - self._last_seen) > 1.3:
            self.hide_reticle()
            return
        self._rx += (self._tx - self._rx) * 0.42
        self._ry += (self._ty - self._ry) * 0.42
        self._phase = (self._phase + 4.0) % 360.0
        self.move(int(self._rx - self.SIZE * 0.5), int(self._ry - self.SIZE * 0.5))
        self.update()

    def _palette(self) -> QColor:
        if self._state == "PAUSED_CLUTCH":
            return QColor(255, 179, 71, 215)   # Amber
        if self._state in ("DRAG", "WRIST_DIAL"):
            return QColor(255, 215, 64, 235)   # Gold
        if self._state == "PINCH_ARMED":
            return QColor(0, 255, 160, 240)    # Neon Green
        return QColor(0, 229, 255, 210)        # Stark Cyan

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx, cy = self.SIZE * 0.5, self.SIZE * 0.5
        col = self._palette()

        # Outer segmented rotating halo
        r_out = 26.0 - 4.0 * self._analog
        pen = QPen(col, 1.8)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        rect_out = QRectF(cx - r_out, cy - r_out, r_out * 2, r_out * 2)
        for offset in (0, 120, 240):
            p.drawArc(rect_out, int((self._phase + offset) * 16), 72 * 16)

        # Analog semi-pinch closing gauge ring
        if self._analog > 0.08:
            r_in = 17.0 - 5.0 * self._analog
            col_in = QColor(col.red(), col.green(), col.blue(), 240)
            p.setPen(QPen(col_in, 2.4))
            rect_in = QRectF(cx - r_in, cy - r_in, r_in * 2, r_in * 2)
            p.drawArc(rect_in, 90 * 16, int(-360 * self._analog * 16))

        # Center pinpoint dot
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(col))
        p.drawEllipse(QRectF(cx - 2.2, cy - 2.2, 4.4, 4.4))

        # Micro status pill below reticle
        label = self._pill if time.monotonic() < self._pill_until else (
            "PAUSED" if self._state == "PAUSED_CLUTCH" else (
                "DIAL" if self._state == "WRIST_DIAL" else (
                    "DRAG" if self._state == "DRAG" else ""
                )
            )
        )
        if label:
            p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            fm = p.fontMetrics()
            tw = fm.horizontalAdvance(label) + 14
            th = fm.height() + 6
            pill_r = QRectF(cx - tw * 0.5, cy + 32, tw, th)
            p.setBrush(QBrush(QColor(10, 14, 20, 210)))
            p.setPen(QPen(col, 1.0))
            p.drawRoundedRect(pill_r, 6.0, 6.0)
            p.setPen(QPen(col))
            p.drawText(pill_r, Qt.AlignmentFlag.AlignCenter, label)
