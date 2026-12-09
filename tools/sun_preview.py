"""Preview the SUN centrepiece on its own — no microphone, no API keys.

    python tools/sun_preview.py

Keys:  F = toggle the face inside the sun   S = toggle "speaking"   Esc = quit
Prints the paint time and the quality level the governor settled on, so you can
see how it behaves on your machine.
"""
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QApplication, QWidget

from gui.sun import SunOrb

try:
    from core.avatar import HoloAvatar
except Exception:
    HoloAvatar = None


class Preview(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SUN preview")
        self.resize(900, 700)
        self.sun = SunOrb()
        self.av = HoloAvatar() if HoloAvatar else None
        self.face_on = self.av is not None
        self.speaking = True
        self.t0 = time.time()
        self.last = self.t0
        self.ms = 0.0
        self.tm = QTimer(self)
        self.tm.timeout.connect(self.tick)
        self.tm.start(16)

    def amp(self):
        t = time.time() - self.t0
        return max(0.0, 0.5 + 0.5 * math.sin(t * 7.0) * math.sin(t * 2.3)) if self.speaking else 0.0

    def tick(self):
        now = time.time()
        dt, self.last = now - self.last, now
        self.sun.step(dt, self.speaking, False, False)
        if self.face_on and self.av is not None:
            self.av.step(dt, self.amp(), speaking=self.speaking, muted=False, state="SPEAKING"
                         if self.speaking else "IDLE")
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(4, 8, 14))
        W, H = self.width(), self.height()
        r = min(W * 0.22, H / (SunOrb.TOP + SunOrb.BOTTOM))
        main, acc = QColor(255, 170, 40), QColor(255, 228, 120)
        face = (self.av, QColor(4, 8, 14)) if (self.face_on and self.av) else None
        t = time.perf_counter()
        self.sun.paint(p, W / 2, H / 2, r, main, acc, QColor(255, 255, 255),
                       self.amp(), self.speaking, face=face)
        self.ms += (time.perf_counter() - t) * 1000 * 0.05 - self.ms * 0.05
        p.setPen(QColor(150, 170, 190))
        p.drawText(12, 20, f"paint {self.ms:4.1f} ms   quality {self.sun.quality:.2f}   "
                           f"F=face  S=speaking  Esc=quit")
        p.end()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.close()
        elif e.key() == Qt.Key.Key_F and self.av is not None:
            self.face_on = not self.face_on
        elif e.key() == Qt.Key.Key_S:
            self.speaking = not self.speaking


if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = Preview()
    w.show()
    sys.exit(app.exec())
