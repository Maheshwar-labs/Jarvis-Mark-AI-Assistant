"""Standalone preview for the STARK HOLOGRAM centrepiece — no mic, no API keys.

    python tools/stark_preview.py

Keys:  S = speaking on/off   T = thinking on/off   M = muted on/off
       B = replay boot       Esc = quit
"""
from __future__ import annotations

import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtGui import QColor, QFont, QPainter
from PyQt6.QtWidgets import QApplication, QWidget

from gui.stark import StarkHologram


class StarkPreview(QWidget):
    """Standalone test window running StarkHologram with simulated voice amplitude."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("STARK HOLOGRAM Preview")
        self.resize(980, 760)
        self.stark = StarkHologram()
        self.speaking = True
        self.thinking = False
        self.muted = False
        self.t0 = time.time()
        self.last = self.t0
        self.ms = 0.0
        self._font = QFont("Consolas")
        self._font.setPixelSize(12)

        self.tm = QTimer(self)
        self.tm.timeout.connect(self._tick)
        self.tm.start(16)

    def _amp(self) -> float:
        if self.muted or not self.speaking:
            return 0.0
        t = time.time() - self.t0
        return max(0.0, 0.50 + 0.50 * math.sin(t * 7.2) * math.sin(t * 2.1))

    def _tick(self) -> None:
        now = time.time()
        dt, self.last = now - self.last, now
        self.stark.step(dt, self.speaking, self.thinking, self.muted, 1.0, self._amp())
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(4, 9, 16))
        W, H = self.width(), self.height()
        r = min(W * 0.19, H / (StarkHologram.TOP + StarkHologram.BOTTOM))
        if self.muted:
            main, acc = QColor(95, 110, 125), QColor(125, 140, 155)
        elif self.thinking:
            main, acc = QColor(0, 212, 255), QColor(175, 125, 255)
        else:
            main, acc = QColor(0, 212, 255), QColor(145, 240, 255)

        amp = self._amp()
        live = (self.speaking or amp > 0.04) and not self.muted
        t = time.perf_counter()
        self.stark.paint(p, W * 0.5, H * 0.5, r, main, acc, QColor(255, 255, 255), amp, live, glow=1.0)
        self.ms += (time.perf_counter() - t) * 1000.0 * 0.08 - self.ms * 0.08

        p.setFont(self._font)
        p.setPen(QColor(150, 185, 210))
        p.drawText(
            14, 22,
            f"paint {self.ms:4.1f} ms  |  quality {self.stark.quality:.2f}  |  "
            f"S=speaking({int(self.speaking)})  T=thinking({int(self.thinking)})  "
            f"M=muted({int(self.muted)})  B=boot  Esc=quit"
        )
        p.end()

    def keyPressEvent(self, e) -> None:
        key = e.key()
        if key == Qt.Key.Key_Escape:
            self.close()
        elif key == Qt.Key.Key_S:
            self.speaking = not self.speaking
        elif key == Qt.Key.Key_T:
            self.thinking = not self.thinking
        elif key == Qt.Key.Key_M:
            self.muted = not self.muted
        elif key == Qt.Key.Key_B:
            self.stark.start_boot()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = StarkPreview()
    w.show()
    sys.exit(app.exec())
