from __future__ import annotations
import math
from PyQt6.QtCore import Qt, QRectF, QPointF
from PyQt6.QtGui import QPainter, QColor, QPen, QFont
from PyQt6.QtWidgets import QWidget

SECTOR_ANGLES = {
    'RIGHT': (-45.0, 45.0),
    'DOWN': (45.0, 135.0),
    'LEFT': (135.0, 225.0),
    'UP': (-135.0, -45.0),
}

class StarkRadialOverlay(QWidget):
    def __init__(self, radius: int = 120, deadzone: int = 22) -> None:
        super().__init__(None)
        self.radius = radius
        self.deadzone = deadzone
        self.center = QPointF(radius + 20, radius + 20)
        self.active_dir: str | None = None
        self.labels: dict[str, str] = {
            'UP': 'COPY',
            'RIGHT': 'PASTE',
            'DOWN': 'DESKTOP',
            'LEFT': 'UNDO',
        }
        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        size = (radius + 20) * 2
        self.setFixedSize(size, size)
        self.hide()

    def show_at(self, screen_x: float, screen_y: float, labels: dict[str, str] | None = None) -> None:
        if labels:
            self.labels.update(labels)
        self.active_dir = None
        self.move(int(screen_x - self.width() / 2), int(screen_y - self.height() / 2))
        self.show()
        self.raise_()
        self.update()

    def update_hover(self, screen_x: float, screen_y: float) -> str | None:
        local_x = screen_x - self.x()
        local_y = screen_y - self.y()
        dx = local_x - self.center.x()
        dy = local_y - self.center.y()
        dist = math.hypot(dx, dy)
        if dist < self.deadzone:
            new_dir = None
        else:
            deg = math.degrees(math.atan2(dy, dx))
            if -45.0 <= deg < 45.0:
                new_dir = 'RIGHT'
            elif 45.0 <= deg < 135.0:
                new_dir = 'DOWN'
            elif deg >= 135.0 or deg < -135.0:
                new_dir = 'LEFT'
            else:
                new_dir = 'UP'
        if new_dir != self.active_dir:
            self.active_dir = new_dir
            self.update()
        return self.active_dir

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx, cy = self.center.x(), self.center.y()
        outer_rect = QRectF(cx - self.radius, cy - self.radius, self.radius * 2, self.radius * 2)
        font = QFont('Segoe UI', 9, QFont.Weight.Bold)
        painter.setFont(font)

        for direction, (start_deg, span_deg) in SECTOR_ANGLES.items():
            is_hot = (direction == self.active_dir)
            fill = QColor(0, 210, 255, 110) if is_hot else QColor(12, 24, 38, 165)
            border = QPen(QColor(0, 240, 255, 230) if is_hot else QColor(0, 175, 215, 110), 2.0 if is_hot else 1.2)
            painter.setBrush(fill)
            painter.setPen(border)
            painter.drawPie(outer_rect, int(-start_deg * 16), int(-90 * 16))

            mid_rad = math.radians(start_deg + 45.0)
            lx = cx + math.cos(mid_rad) * (self.radius * 0.64)
            ly = cy + math.sin(mid_rad) * (self.radius * 0.64)
            label_txt = self.labels.get(direction, direction)
            painter.setPen(QColor(255, 255, 255, 245) if is_hot else QColor(170, 225, 245, 200))
            painter.drawText(QRectF(lx - 38, ly - 12, 76, 24), Qt.AlignmentFlag.AlignCenter, label_txt)

        dz_rect = QRectF(cx - self.deadzone, cy - self.deadzone, self.deadzone * 2, self.deadzone * 2)
        painter.setBrush(QColor(8, 16, 26, 210))
        painter.setPen(QPen(QColor(0, 220, 255, 160), 1.5))
        painter.drawEllipse(dz_rect)
