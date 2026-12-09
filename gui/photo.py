"""gui/photo.py — the REAL centrepiece: a photographic hologram, brought to life.

Instead of trying to draw a photo-real scene with lines, this uses the picture
itself (gui/assets/holo_scene.jpg: glass sphere, ring bands, light column,
platform) and animates ON TOP of it, in the picture's own coordinates:

  * the core pulses and throws flare spikes, brighter with your voice;
  * light packets and sparks run up the beam;
  * comets travel round the ring bands, passing BEHIND the sphere on the far
    side and in front on the near side;
  * comets circle the platform rings and ripples roll out from the beam on
    every beat of the voice;
  * twinkles shimmer inside the glass sphere and a scan band sweeps through it;
  * dust drifts upward through the whole scene;
  * WINGS: the picture is nearly square but the HUD area is wide, so the empty
    space left and right is filled in the same style — larger and larger ring
    ellipses and floor spokes that grow out of the picture's edges, with
    comets running on them, and a lens streak through the core. Nothing is
    stretched, so the sphere stays round;
  * a cheap bloom (a small blurred copy of the picture, added back) swells
    with the voice.

The picture follows the accent colour: it is hue-rotated once per colour (and
cached), so AUTO COLOUR / the COLOUR picker re-tint the photo too. Whites stay
white.

Why it is light (i3 / 8 GB / no GPU)
------------------------------------
The photo is scaled ONCE to the size on screen and then blitted 1:1, so the
per-frame cost of the photo is one memory copy. Everything animated is a few
dozen additive lines/sprites. A quality governor thins particles and drops the
bloom if a frame runs long. While the window is being resized the old picture
is stretched until the size settles (then it is re-scaled once).

If the image file is missing, `ok` is False and the HUD falls back to its
normal centrepiece — nothing breaks.
"""
from __future__ import annotations

import math
import time
from pathlib import Path

import numpy as np
from PyQt6.QtCore import QLineF, QPointF, QRectF, Qt
from PyQt6.QtGui import (QBrush, QColor, QImage, QLinearGradient, QPainter, QPainterPath,
                         QPen, QPixmap, QRadialGradient)

_ASSET = Path(__file__).with_name("assets") / "holo_scene.jpg"

# ── the picture's own coordinate system (pixels of holo_scene.jpg) ───────────
_SW, _SH = 940.0, 900.0
_CX, _CY, _SR = 470.0, 375.0, 200.0          # sphere centre and radius
_BEAM_X, _BEAM_BOTTOM = 470.0, 735.0
_BASE_HUE = 210.0                            # dominant hue of the photo (blue)
# ring bands (centre x, centre y, radius x, radius y) — measured on the photo
_RINGS = ((470.0, 430.0, 452.0, 100.0), (470.0, 398.0, 408.0, 98.0),
          (470.0, 540.0, 338.0, 92.0), (470.0, 662.0, 160.0, 27.0))
_RING_OCCLUDED = (True, True, True, False)   # far half passes behind the sphere
# platform rings
_PLAT = ((470.0, 768.0, 448.0, 100.0), (470.0, 762.0, 340.0, 74.0), (470.0, 742.0, 215.0, 46.0))
_HOT = (470.0, 733.0)                        # where the beam lands

# (ring index, start phase, speed rad/s, direction)
_RING_COMETS = ((0, 0.4, 0.55, 1), (0, 3.6, 0.55, 1), (1, 1.9, 0.80, -1), (1, 5.0, 0.80, -1),
                (2, 0.9, 0.65, 1), (2, 4.1, 0.65, 1), (3, 2.2, 1.10, 1))
_PLAT_COMETS = ((0, 0.3, 0.50, 1), (0, 3.4, 0.50, 1), (1, 1.2, 0.80, -1), (1, 4.3, 0.80, -1),
                (2, 2.0, 1.20, 1))
_N_SPARK, _N_DUST, _N_TWINKLE = 70, 44, 40
# wing families: (centre y, radius x, radius y, strength) — the photo's own rings,
# repeated at growing scales out to the edges of the HUD
_WING_BASE = ((430.0, 452.0, 100.0, 0.50), (398.0, 408.0, 98.0, 0.45),
              (540.0, 338.0, 92.0, 0.38), (768.0, 448.0, 100.0, 0.55),
              (762.0, 340.0, 74.0, 0.42))
_WING_SCALES = (1.45, 2.0, 2.8, 3.8, 5.2)
# comets on the wings: (base ring, scale index, phase, speed, direction)
_WING_COMETS = ((1, 0, 0.8, 0.50, 1), (0, 1, 3.9, 0.45, -1), (3, 0, 2.2, 0.55, 1),
                (3, 1, 5.3, 0.40, -1), (2, 0, 1.4, 0.60, 1), (0, 2, 4.4, 0.35, 1),
                (1, 2, 2.9, 0.40, -1), (4, 1, 0.3, 0.50, 1))


def _alpha(col: QColor, a: float) -> QColor:
    c = QColor(col)
    c.setAlphaF(max(0.0, min(1.0, a)))
    return c


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(int(a.red() + (b.red() - a.red()) * t),
                  int(a.green() + (b.green() - a.green()) * t),
                  int(a.blue() + (b.blue() - a.blue()) * t))


def _hue_matrix(deg: float) -> np.ndarray:
    """RGB matrix that rotates hue by `deg` degrees and keeps greys and whites."""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([
        [.213 + c * .787 - s * .213, .715 - c * .715 - s * .715, .072 - c * .072 + s * .928],
        [.213 - c * .213 + s * .143, .715 + c * .285 + s * .140, .072 - c * .072 - s * .283],
        [.213 - c * .213 - s * .787, .715 - c * .715 + s * .715, .072 + c * .928 + s * .072]],
        dtype=np.float32)


class PhotoHolo:
    """State + renderer. `step()` advances it, `paint()` draws a frame."""

    # extents in sphere radii, measured from the picture (sphere radius = 200 px)
    TOP = _CY / _SR            # 1.875 above the sphere centre
    BOTTOM = (_SH - _CY) / _SR  # 2.625 below it (platform)
    WIDE = _SW / 2.0 / _SR      # 2.35 either side
    REACH = 1.9

    def __init__(self):
        self.ok = False
        self._src = QPixmap(str(_ASSET)) if _ASSET.exists() else QPixmap()
        try:
            self.ok = bool(_ASSET.exists()) and not self._src.isNull()
        except Exception:
            self.ok = False
        rng = np.random.default_rng(7)
        self._sp_x = np.clip(rng.normal(0.0, 24.0, _N_SPARK), -62, 62)
        self._sp_y = rng.uniform(0.0, _BEAM_BOTTOM, _N_SPARK)
        self._sp_v = rng.uniform(110.0, 330.0, _N_SPARK)
        self._sp_l = rng.uniform(8.0, 24.0, _N_SPARK)
        self._du_x = rng.uniform(0.0, 1.0, _N_DUST)      # fraction of the HUD width
        self._du_y = rng.uniform(0.0, _SH, _N_DUST)
        self._du_v = rng.uniform(6.0, 22.0, _N_DUST)
        self._du_ph = rng.uniform(0.0, 6.283, _N_DUST)
        self._tw_r = np.sqrt(rng.uniform(0.0, 1.0, _N_TWINKLE)) * 0.93
        self._tw_a = rng.uniform(0.0, 6.283, _N_TWINKLE)
        self._tw_ph = rng.uniform(0.0, 6.283, _N_TWINKLE)
        self._inside = QPainterPath()
        self._inside.addEllipse(QPointF(_CX, _CY), _SR - 3.0, _SR - 3.0)
        self._outside = QPainterPath()
        self._outside.addRect(-60.0, -60.0, _SW + 120.0, _SH + 120.0)
        self._outside.addEllipse(QPointF(_CX, _CY), _SR - 2.0, _SR - 2.0)
        self._outside.setFillRule(Qt.FillRule.OddEvenFill)
        self.spin = 0.0
        self._t = 0.0
        self._thinking = False
        self._kb = 1.0                      # state brightness, smoothed
        self._waves: list[float] = []
        self._since_wave = 9.0
        self._amp_prev = 0.0
        self.quality = 1.0
        self._ema = 0.008
        self._frames = 0
        self._recoloured: dict[int, QPixmap] = {}
        self._scaled = None
        self._small = None
        self._dot = None
        self._key = None
        self._want = None
        self._want_t = 0.0

    # ── motion ────────────────────────────────────────────────────────────────
    def step(self, dt: float, speaking: bool, thinking: bool, muted: bool,
             motion: float = 1.0, amp: float = 0.0) -> None:
        dt = min(0.10, max(0.0, dt)) * max(0.0, motion)
        self._thinking = thinking
        rate = 0.15 if muted else 1.0 + (1.6 if thinking else 0.0) + (0.6 if speaking else 0.0)
        self.spin += dt * rate
        self._t += dt
        target = 0.35 if muted else 1.0
        self._kb += (target - self._kb) * min(1.0, dt * 4.0)
        # ripples ride the beat of the voice, plus a faint heartbeat when idle
        self._since_wave += dt
        rising = amp > 0.5 and amp > self._amp_prev + 0.04
        if not muted and ((rising and self._since_wave > 0.25) or self._since_wave > 2.8):
            self._waves = (self._waves + [0.0])[-4:]
            self._since_wave = 0.0
        self._amp_prev = amp
        self._waves = [a + dt for a in self._waves if a + dt < 1.8]
        # sparks climb the beam; dust drifts up through the whole scene
        boost = 1.0 + 1.5 * amp + (1.0 if thinking else 0.0)
        self._sp_y -= self._sp_v * dt * boost
        gone = self._sp_y < 0.0
        if gone.any():
            self._sp_y[gone] += _BEAM_BOTTOM
        self._du_y -= self._du_v * dt
        self._du_x = (self._du_x + np.sin(self._t * 0.4 + self._du_ph) * dt * 0.006) % 1.0
        low = self._du_y < 0.0
        if low.any():
            self._du_y[low] += _SH

    # ── the picture, scaled once and recoloured per accent ────────────────────
    def _tinted(self, main: QColor) -> QPixmap:
        """The source picture hue-rotated to the accent colour (cached)."""
        try:
            if main.saturationF() < 0.12 or main.hueF() < 0.0:
                return self._src
            hue = int(round(main.hueF() * 360.0)) % 360
            if abs(((hue - _BASE_HUE + 180.0) % 360.0) - 180.0) < 10.0:
                return self._src
            if hue in self._recoloured:
                return self._recoloured[hue]
            img = self._src.toImage().convertToFormat(QImage.Format.Format_RGB888)
            w, h, bpl = img.width(), img.height(), img.bytesPerLine()
            ptr = img.constBits()
            ptr.setsize(img.sizeInBytes())
            arr = np.frombuffer(ptr, dtype=np.uint8).reshape(h, bpl)[:, :w * 3]
            arr = arr.reshape(h, w, 3).astype(np.float32)
            out = np.clip(arr @ _hue_matrix(hue - _BASE_HUE).T, 0, 255).astype(np.uint8)
            img2 = QImage(out.tobytes(), w, h, w * 3, QImage.Format.Format_RGB888).copy()
            pm = QPixmap.fromImage(img2)
            if len(self._recoloured) > 6:
                self._recoloured.clear()
            self._recoloured[hue] = pm
            return pm
        except Exception:
            return self._src

    def _rebuild(self, k: float, dpr: float, main: QColor) -> None:
        """Scale the (tinted) picture to its on-screen size, once."""
        src = self._tinted(main)
        tw, th = max(2, int(round(_SW * k * dpr))), max(2, int(round(_SH * k * dpr)))
        sc = src.scaled(tw, th, Qt.AspectRatioMode.IgnoreAspectRatio,
                        Qt.TransformationMode.SmoothTransformation)
        sc.setDevicePixelRatio(dpr)
        self._small = sc.scaled(max(2, tw // 8), max(2, th // 8),
                                Qt.AspectRatioMode.IgnoreAspectRatio,
                                Qt.TransformationMode.SmoothTransformation)
        self._scaled = sc
        # soft dot sprite for twinkles
        dot = QPixmap(32, 32)
        dot.fill(Qt.GlobalColor.transparent)
        dp = QPainter(dot)
        dp.setRenderHint(QPainter.RenderHint.Antialiasing)
        g = QRadialGradient(16, 16, 16)
        g.setColorAt(0.0, _alpha(_mix(main, QColor(255, 255, 255), 0.9), 1.0))
        g.setColorAt(0.4, _alpha(_mix(main, QColor(255, 255, 255), 0.5), 0.5))
        g.setColorAt(1.0, _alpha(main, 0.0))
        dp.setPen(Qt.PenStyle.NoPen)
        dp.setBrush(QBrush(g))
        dp.drawEllipse(QPointF(16, 16), 16, 16)
        dp.end()
        self._dot = dot

    # ── the wings: fill the HUD width beside the picture ──────────────────────
    def _wings(self, p, xmin, xmax, ymin, ymax, main, acc, hot, amp, kb, tm, spin, q):
        """Ring ellipses, floor spokes, comets and a lens streak out to the HUD
        edges. Drawn only outside the picture (x < 30 and x > 910) so they never
        cross the sphere; each stroke fades in from the picture and out at the
        edge of the HUD."""
        wide = max(-xmin, xmax - _SW)
        p.save()
        # a lens streak through the core, full HUD width (also over the picture)
        p.setClipRect(QRectF(xmin, ymin, xmax - xmin, ymax - ymin))
        if wide > 40.0:
            for yy, ph_, w_ in ((_CY, 0.0, 1.0), (_HOT[1], 1.3, 0.55)):
                st = QLinearGradient(xmin, yy, xmax, yy)
                st.setColorAt(0.0, _alpha(main, 0.0))
                st.setColorAt(0.5, _alpha(hot, min(1.0, (0.30 + 0.45 * amp) * w_ * kb)))
                st.setColorAt(1.0, _alpha(main, 0.0))
                p.setPen(QPen(QBrush(st), 1.6 + 2.0 * amp))
                p.drawLine(QLineF(xmin, yy, xmax, yy))
        if wide <= 80.0:
            p.restore()
            return
        # ambient haze along the floor and the middle, so the sides are lit, not empty
        reach = max(xmax - _CX, _CX - xmin)
        p.save()
        p.translate(_CX, 520.0)
        p.scale(1.0, 0.42)
        hg = QRadialGradient(0.0, 0.0, reach)
        hg.setColorAt(0.00, _alpha(main, 0.0))
        hg.setColorAt(0.30, _alpha(main, min(1.0, 0.20 * (0.8 + 0.5 * amp) * kb)))
        hg.setColorAt(0.65, _alpha(main, 0.07 * kb))
        hg.setColorAt(1.00, _alpha(main, 0.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(hg))
        p.drawEllipse(QPointF(0.0, 0.0), reach, reach)
        p.restore()
        clip = QPainterPath()
        clip.addRect(QRectF(xmin, ymin, 30.0 - xmin, ymax - ymin))
        clip.addRect(QRectF(_SW - 30.0, ymin, xmax - _SW + 30.0, ymax - ymin))
        p.setClipPath(clip)
        span = max(1.0, xmax - xmin)

        def fade_pen(strength: float, width: float) -> QPen:
            """Brush: dark at the HUD edge, full in the middle of each wing, dark
            again where the wing meets the picture (so there is no hard seam)."""
            g = QLinearGradient(xmin, 0.0, xmax, 0.0)
            a = max(0.0, min(1.0, strength * kb))
            f = lambda x: max(0.0, min(1.0, (x - xmin) / span))     # noqa: E731
            lw, rw = 30.0 - xmin, xmax - (_SW - 30.0)               # wing lengths
            for pos, al in ((0.0, 0.0), (f(xmin + 0.25 * lw), a), (f(-40.0), a), (f(30.0), 0.0),
                            (f(_SW - 30.0), 0.0), (f(_SW + 40.0), a), (f(xmax - 0.25 * rw), a),
                            (1.0, 0.0)):
                g.setColorAt(pos, _alpha(main, al))
            return QPen(QBrush(g), width)

        n_s = len(_WING_SCALES) if q > 0.5 else 3
        p.setBrush(Qt.BrushStyle.NoBrush)
        for si in range(n_s):
            sc = _WING_SCALES[si]
            if _SW / 2.0 * sc - _SW / 2.0 > wide * 1.25:
                break
            for cy_, rx, ry, st_ in _WING_BASE:
                p.setPen(fade_pen(st_ * 1.5 / sc ** 0.9 * (0.8 + 0.5 * amp), 1.8))
                p.drawEllipse(QPointF(_CX, cy_), rx * sc, ry * sc)
        # floor spokes: rays across the platform plane, out to the HUD edges
        if q > 0.5:
            lines = []
            rho_max = max(wide, 200.0) + _SW / 2.0 + 60.0
            for i in range(28):
                a = (i + 0.5) * 2.0 * math.pi / 28.0
                if abs(math.cos(a)) < 0.30:
                    continue
                lines.append(QLineF(_CX + math.cos(a) * 470.0, 768.0 + math.sin(a) * 470.0 * 0.225,
                                    _CX + math.cos(a) * rho_max, 768.0 + math.sin(a) * rho_max * 0.225))
            p.setPen(fade_pen(0.42 * (0.8 + 0.5 * amp), 1.3))
            p.drawLines(lines)
        # comets running on the wings
        for base, si, ph, sp_, dr in _WING_COMETS:
            if si >= n_s:
                continue
            cy_, rx, ry, _ = _WING_BASE[base]
            sc = _WING_SCALES[si]
            if _SW / 2.0 * sc - _SW / 2.0 > wide * 1.25:
                continue
            th0 = ph + dr * sp_ * (1.0 + 0.8 * amp) * spin / max(0.6, sc * 0.6)
            for s in range(9):
                a0, a1 = th0 - dr * 0.05 * s, th0 - dr * 0.05 * (s + 1)
                pen = QPen(_alpha(hot, 0.8 * (1.0 - s / 9.0) * kb), max(0.9, 3.0 - 0.25 * s))
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(pen)
                p.drawLine(QLineF(_CX + rx * sc * math.cos(a0), cy_ + ry * sc * math.sin(a0),
                                  _CX + rx * sc * math.cos(a1), cy_ + ry * sc * math.sin(a1)))
        p.restore()

    # ── frame ─────────────────────────────────────────────────────────────────
    def paint(self, p: QPainter, cx: float, cy: float, r: float, main: QColor, acc: QColor,
              white: QColor, amp: float, live: bool, glow: float = 1.0,
              bounds=None) -> None:
        """Draw the scene with the sphere centre at (cx, cy) and sphere radius r.

        `bounds` = (left, top, right, bottom) of the area the HUD owns, in the
        painter's coordinates. When it is wider than the picture the wings fill
        the rest; None keeps the picture alone."""
        if not self.ok:
            return
        t0 = time.perf_counter()
        amp = max(0.0, min(1.0, amp))
        k = max(0.05, r / _SR)
        tm, spin, q, kb = self._t, self.spin, self.quality, self._kb
        dev = p.device()
        dpr = float(dev.devicePixelRatioF()) if dev is not None else 1.0
        x0, y0 = cx - _CX * k, cy - _CY * k
        tw, th = _SW * k, _SH * k
        key = (round(k, 3), dpr, main.rgba())
        stale = False
        if self._scaled is None:
            self._rebuild(k, dpr, main)
            self._key = key
        elif key != self._key:
            if self._want != key:
                self._want, self._want_t = key, t0
            if t0 - self._want_t > 0.25:
                self._rebuild(k, dpr, main)
                self._key = key
            else:
                stale = True                 # window still changing: stretch the old picture

        hot = _mix(main, QColor(255, 255, 255), 0.82)
        Plus = QPainter.CompositionMode.CompositionMode_Plus
        Over = QPainter.CompositionMode.CompositionMode_SourceOver
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        # 1. the picture (dimmed when muted) and its voice-driven bloom. Drawn
        # ADDITIVELY: its pure black adds nothing, so it melts into the HUD.
        p.setCompositionMode(Plus)
        p.setOpacity(0.55 + 0.45 * kb)
        if stale:
            p.drawPixmap(QRectF(x0, y0, tw, th), self._scaled,
                         QRectF(0, 0, self._scaled.width(), self._scaled.height()))
        else:
            p.drawPixmap(QPointF(x0, y0), self._scaled)
        if q >= 0.5 and self._small is not None:
            p.setCompositionMode(Plus)
            op = (0.20 + 0.55 * amp + 0.06 * math.sin(tm * 1.6)) * kb * min(1.4, max(0.0, glow))
            p.setOpacity(max(0.0, min(1.0, op)))
            p.drawPixmap(QRectF(x0, y0, tw, th), self._small,
                         QRectF(0, 0, self._small.width(), self._small.height()))
        p.setOpacity(1.0)

        # everything below is drawn in the picture's own coordinates
        p.translate(x0, y0)
        p.scale(k, k)
        p.setCompositionMode(Plus)
        p.setPen(Qt.PenStyle.NoPen)
        pulse = 0.55 + 0.25 * math.sin(tm * 2.1) + 0.7 * amp
        if bounds is not None:
            bl, bt, br_, bb = bounds
        else:
            bl, bt, br_, bb = x0, y0, x0 + tw, y0 + th
        xmin, xmax = (bl - x0) / k, (br_ - x0) / k          # HUD edges in picture units
        ymin, ymax = (bt - y0) / k, (bb - y0) / k
        self._wings(p, xmin, xmax, ymin, ymax, main, acc, hot, amp, kb, tm, spin, q)

        # 2. core pulse and flare spikes
        g = QRadialGradient(_CX, _CY, 140.0)
        g.setColorAt(0.00, _alpha(QColor(255, 255, 255), 0.55 * pulse * kb))
        g.setColorAt(0.25, _alpha(hot, 0.35 * pulse * kb))
        g.setColorAt(0.60, _alpha(main, 0.12 * pulse * kb))
        g.setColorAt(1.00, _alpha(main, 0.0))
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(_CX, _CY), 140.0, 140.0)
        spikes_w, spikes_t = [], []
        for i in range(4):
            a = spin * 0.15 + i * math.pi / 4.0
            ln = 170.0 + 90.0 * amp
            ln_ = QLineF(_CX - math.cos(a) * ln, _CY - math.sin(a) * ln,
                         _CX + math.cos(a) * ln, _CY + math.sin(a) * ln)
            spikes_w.append(ln_)
            spikes_t.append(ln_)
        p.setPen(QPen(_alpha(main, 0.07 * pulse * kb), 6.0))
        p.drawLines(spikes_w)
        p.setPen(QPen(_alpha(hot, 0.35 * pulse * kb), 1.2))
        p.drawLines(spikes_t)
        p.setPen(Qt.PenStyle.NoPen)

        # 3. light packets climbing the beam
        for j in range(3):
            y = _BEAM_BOTTOM - ((tm * (240.0 + 80.0 * amp) + j * 245.0) % _BEAM_BOTTOM)
            env = math.sin(math.pi * y / _BEAM_BOTTOM)
            p.save()
            p.translate(_BEAM_X, y)
            p.scale(1.0, 5.0)
            pg = QRadialGradient(0.0, 0.0, 11.0)
            pg.setColorAt(0.0, _alpha(hot, (0.55 * env + 0.3 * amp) * kb))
            pg.setColorAt(1.0, _alpha(main, 0.0))
            p.setBrush(QBrush(pg))
            p.drawEllipse(QPointF(0.0, 0.0), 11.0, 11.0)
            p.restore()

        # 4. sparks up the beam, dust through the scene
        n_sp = int(_N_SPARK * q)
        if n_sp:
            ys = self._sp_y[:n_sp]
            env = np.sqrt(np.clip(np.sin(math.pi * ys / _BEAM_BOTTOM), 0.0, 1.0))
            xs = (_BEAM_X + self._sp_x[:n_sp]).tolist()
            y0l, y1l = ys.tolist(), (ys + self._sp_l[:n_sp]).tolist()
            el = env.tolist()
            bright = [QLineF(xs[i], y0l[i], xs[i], y1l[i]) for i in range(n_sp) if el[i] > 0.55]
            soft = [QLineF(xs[i], y0l[i], xs[i], y1l[i]) for i in range(n_sp) if el[i] <= 0.55]
            for lines, a, w in ((soft, 0.40, 1.3), (bright, 0.85, 1.7)):
                if lines:
                    pen = QPen(_alpha(hot, a * kb), w)
                    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                    p.setPen(pen)
                    p.drawLines(lines)
        n_du = int(_N_DUST * q)
        if n_du:
            dx_ = (xmin + self._du_x[:n_du] * (xmax - xmin)).tolist()
            dl = [QLineF(dx_[i], self._du_y[i], dx_[i], self._du_y[i] + 1.6)
                  for i in range(n_du)]
            pen = QPen(_alpha(acc, 0.40 * kb), 1.8)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawLines(dl)
        p.setPen(Qt.PenStyle.NoPen)

        # 5. inside the glass sphere: twinkles and a scan band
        p.save()
        p.setClipPath(self._inside)
        if self._dot is not None:
            for i in range(int(_N_TWINKLE * q)):
                a = self._tw_a[i] + spin * 0.05
                x = _CX + math.cos(a) * self._tw_r[i] * _SR
                y = _CY + math.sin(a) * self._tw_r[i] * _SR
                f = 0.5 + 0.5 * math.sin(tm * 2.0 + self._tw_ph[i])
                s = 3.0 + 9.0 * f * f
                p.setOpacity(max(0.0, min(1.0, (0.25 + 0.75 * f * f) * (0.6 + 0.4 * pulse) * kb)))
                p.drawPixmap(QRectF(x - s, y - s, 2 * s, 2 * s), self._dot, QRectF(0, 0, 32, 32))
            p.setOpacity(1.0)
        sy = _CY + 185.0 * math.sin(tm * (0.8 + (2.2 if self._thinking else 0.0)))
        sg = QLinearGradient(0.0, sy - 16.0, 0.0, sy + 16.0)
        sg.setColorAt(0.0, _alpha(acc, 0.0))
        sg.setColorAt(0.5, _alpha(hot, 0.30 * kb))
        sg.setColorAt(1.0, _alpha(acc, 0.0))
        p.fillRect(QRectF(_CX - _SR, sy - 16.0, 2 * _SR, 32.0), QBrush(sg))
        p.restore()

        # 6. comets round the ring bands: far half behind the sphere, near half in front
        far, near, heads_far, heads_near = [], [], [], []
        for ring, ph, sp_, dr in _RING_COMETS:
            rcx, rcy, rx, ry = _RINGS[ring]
            sp_ *= 1.0 + 0.8 * amp
            th0 = ph + dr * sp_ * spin
            for s in range(10):
                a0, a1 = th0 - dr * 0.055 * s, th0 - dr * 0.055 * (s + 1)
                x0_, y0_ = rcx + rx * math.cos(a0), rcy + ry * math.sin(a0)
                x1_, y1_ = rcx + rx * math.cos(a1), rcy + ry * math.sin(a1)
                is_far = _RING_OCCLUDED[ring] and math.sin((a0 + a1) / 2.0) < 0.0
                seg = (QLineF(x0_, y0_, x1_, y1_), 0.85 * (1.0 - s / 10.0), 3.2 - 0.2 * s)
                (far if is_far else near).append(seg)
            hx, hy = rcx + rx * math.cos(th0), rcy + ry * math.sin(th0)
            (heads_far if (_RING_OCCLUDED[ring] and math.sin(th0) < 0.0) else heads_near).append((hx, hy))

        def comets(segs, heads):
            for ln_, a, w in segs:
                pen = QPen(_alpha(hot, a * kb), max(0.8, w))
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(pen)
                p.drawLine(ln_)
            p.setPen(Qt.PenStyle.NoPen)
            for hx, hy in heads:
                hg = QRadialGradient(hx, hy, 11.0)
                hg.setColorAt(0.0, _alpha(QColor(255, 255, 255), 0.95 * kb))
                hg.setColorAt(0.3, _alpha(hot, 0.7 * kb))
                hg.setColorAt(1.0, _alpha(main, 0.0))
                p.setBrush(QBrush(hg))
                p.drawEllipse(QPointF(hx, hy), 11.0, 11.0)

        p.save()
        p.setClipPath(self._outside)
        comets(far, heads_far)
        p.restore()
        comets(near, heads_near)

        # 7. platform: hot spot, comets on the rings, ripples from the beam
        p.save()
        p.translate(_HOT[0], _HOT[1])
        p.scale(1.0, 0.22)
        hg = QRadialGradient(0.0, 0.0, 170.0)
        hg.setColorAt(0.0, _alpha(QColor(255, 255, 255), min(1.0, (0.45 + 0.5 * amp) * kb)))
        hg.setColorAt(0.3, _alpha(hot, (0.30 + 0.3 * amp) * kb))
        hg.setColorAt(0.7, _alpha(main, 0.10 * kb))
        hg.setColorAt(1.0, _alpha(main, 0.0))
        p.setBrush(QBrush(hg))
        p.drawEllipse(QPointF(0.0, 0.0), 170.0, 170.0)
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        for ring, ph, sp_, dr in _PLAT_COMETS:
            rcx, rcy, rx, ry = _PLAT[ring]
            th0 = ph + dr * sp_ * (1.0 + 0.8 * amp) * spin
            for s in range(9):
                a0, a1 = th0 - dr * 0.06 * s, th0 - dr * 0.06 * (s + 1)
                pen = QPen(_alpha(hot, 0.9 * (1.0 - s / 9.0) * kb), max(0.9, 3.4 - 0.3 * s))
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(pen)
                p.drawLine(QLineF(rcx + rx * math.cos(a0), rcy + ry * math.sin(a0),
                                  rcx + rx * math.cos(a1), rcy + ry * math.sin(a1)))
        for age in self._waves:
            u = age / 1.8
            rx = 60.0 + 400.0 * (1.0 - (1.0 - u) ** 2)
            p.setPen(QPen(_alpha(acc, 0.65 * (1.0 - u) ** 1.5 * kb), 2.4))
            p.drawEllipse(QPointF(_HOT[0], _HOT[1] + 14.0), rx, rx * 0.225)

        p.restore()

        # quality governor: keep it smooth on slow machines
        dt = time.perf_counter() - t0
        self._ema += (dt - self._ema) * 0.08
        self._frames += 1
        if self._frames % 30 == 0:
            if self._ema > 0.022:
                self.quality = max(0.35, self.quality - 0.15)
            elif self._ema < 0.009 and self.quality < 1.0:
                self.quality = min(1.0, self.quality + 0.05)
