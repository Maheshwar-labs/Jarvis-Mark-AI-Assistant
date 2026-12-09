"""gui/sun.py — the Sun: a glowing 3-D globe with turning rings, optionally with
the animated face living inside it.

What it is
----------
A small model of a star, not a picture of one. A lit sphere sits in a soft
corona; plasma granules drift across its surface on a turning globe of
meridians; three gyroscope rings tumble round it on different axes and an
orbit ring carries three tracers; short rays stand off the limb and grow with
the voice; flat HUD arcs turn around all of it. Rings pass *behind* the sphere
and come out *in front* of it, because every line segment is projected from a
real 3-D point and knows how far it is from the camera.

Why it is light (i3 / 8 GB / no GPU)
------------------------------------
* Same software QPainter as gui/reactor.py and core/avatar.py — no OpenGL, no
  shader, no new pip dependency.
* Nothing that never changes shape is redrawn. The corona, the sphere body
  (with its lines of latitude, which turn about their own axis and so look the
  same) and the tick ring are painted once into pixmaps and blitted.
* Per frame only: ~60 soft sprites, a handful of polylines and ~70 rays.
* A quality governor measures its own paint time. If a frame takes too long it
  quietly drops granules, meridians and rays; when there is room again it adds
  them back. A slow machine gets a simpler sun, never a stuttering one.

The face
--------
With a `face=(avatar, bg)` argument the HoloAvatar from core/avatar.py is drawn
inside the sphere, clipped to it, so the head turns, blinks and lip-syncs from
the same audio level and viseme schedule it always did. The sun then dims its
own core so the face reads against it.

Like the other centrepieces it takes its colours as arguments, so the accent
picker retints it: pick amber or gold for a true sun.
"""
from __future__ import annotations

import math
import time

import numpy as np
from PyQt6.QtCore import QLineF, QPointF, QRectF, Qt
from PyQt6.QtGui import (QBrush, QColor, QPainter, QPainterPath, QPen, QPixmap,
                         QRadialGradient)

from gui.reactor import Reactor3D, _rx, _ry, _rz

_PITCH = math.radians(14.0)     # the camera looks slightly down on the sun
_CAM_D = 9.0                    # gentle perspective: rings foreshorten, nothing balloons
_N_RING = 72                    # points on a ring
_N_GRAN = 64                    # plasma granules at full quality
_N_RAY = 72                     # rays at full quality
_R_GYRO = (1.16, 1.26, 1.34)    # gyroscope ring radii, in sun radii
_R_ORBIT = 1.42                 # tracer orbit
_R_FLAT = 1.50                  # flat HUD arcs
_R_TICK = (1.54, 1.60)          # tick ring (short, long)


def _with_alpha(col: QColor, a: float) -> QColor:
    c = QColor(col)
    c.setAlphaF(max(0.0, min(1.0, a)))
    return c


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(int(a.red() + (b.red() - a.red()) * t),
                  int(a.green() + (b.green() - a.green()) * t),
                  int(a.blue() + (b.blue() - a.blue()) * t))


class SunOrb:
    """State + renderer. `step()` advances it, `paint()` draws a frame."""

    # Vertical extent above / below the centre, in sun radii (the HUD uses these
    # to size the sun so everything including the tick ring fits the band).
    TOP = 1.70
    BOTTOM = 1.70
    REACH = 1.62            # how far out the panel connector lines should end

    def __init__(self):
        rng = np.random.default_rng(59)
        g = rng.normal(size=(3, _N_GRAN))
        g /= np.linalg.norm(g, axis=0)
        self._gran = g                                            # unit vectors on the sphere
        self._gran_size = rng.uniform(0.10, 0.27, _N_GRAN)
        self._gran_ph = rng.uniform(0.0, 2 * math.pi, _N_GRAN)
        t = np.linspace(0.0, 2 * math.pi, _N_RING, endpoint=False)
        self._ring = np.vstack([np.cos(t), np.zeros_like(t), np.sin(t)])   # unit circle, XZ plane
        q = np.linspace(0.0, 2 * math.pi, 44, endpoint=False)
        self._glat = []
        for lat in (-60, -30, 0, 30, 60):
            la = math.radians(lat)
            self._glat.append(np.vstack([np.cos(q) * math.cos(la),
                                         np.full_like(q, math.sin(la)),
                                         np.sin(q) * math.cos(la)]))
        self._glon = []
        for k in range(6):
            lo = k * math.pi / 6
            self._glon.append(np.vstack([np.cos(q) * math.cos(lo), np.sin(q),
                                         np.cos(q) * math.sin(lo)]))
        self.spin = 0.0
        self._t = 0.0
        self._view = _rx(_PITCH)
        # quality governor
        self.quality = 1.0
        self._ema = 0.008
        self._frames = 0
        # caches
        self._key = None
        self._gbox = QRectF()
        self._bbox = QRectF()
        self._fbox = QRectF()
        self._glow_pm = None
        self._body_pm = None
        self._flat_pm = None
        self._sprite = None
        self._sprite_hot = None

    # ── motion ────────────────────────────────────────────────────────────────
    def step(self, dt: float, speaking: bool, thinking: bool, muted: bool,
             motion: float = 1.0) -> None:
        dt = min(0.10, max(0.0, dt)) * max(0.0, motion)
        rate = 0.10 if muted else 0.34 + (1.3 if thinking else 0.0) + (0.7 if speaking else 0.0)
        self.spin += dt * rate
        self._t += dt

    # ── projection ────────────────────────────────────────────────────────────
    def _project(self, pts, cx, cy, r, mat=None):
        v = (self._view if mat is None else self._view @ mat) @ pts
        s = _CAM_D / (_CAM_D - v[2])
        return cx + v[0] * s * r, cy - v[1] * s * r, v[2], s

    # ── the parts that never change, drawn once ───────────────────────────────
    @staticmethod
    def _layer(box: QRectF, dpr: float):
        pm = QPixmap(max(1, int(box.width() * dpr)), max(1, int(box.height() * dpr)))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)
        lp = QPainter(pm)
        lp.setRenderHint(QPainter.RenderHint.Antialiasing)
        lp.translate(-box.left(), -box.top())
        return pm, lp

    def _build(self, cx, cy, r, main, face, glow, dpr) -> None:
        white = QColor(255, 255, 255)
        hot = 0.22 if face else 0.88          # how white the core is
        gl = max(0.0, min(1.4, glow))

        # corona
        gs = r * 5.2
        self._gbox = QRectF(cx - gs / 2, cy - gs / 2, gs, gs)
        pm, p = self._layer(self._gbox, dpr)
        g = QRadialGradient(cx, cy, gs / 2)
        g.setColorAt(0.00, _with_alpha(_mix(white, main, 0.5), 0.80 * gl))
        g.setColorAt(0.30, _with_alpha(main, 0.55 * gl))
        g.setColorAt(0.385, _with_alpha(main, 0.42 * gl))
        g.setColorAt(0.55, _with_alpha(main, 0.16 * gl))
        g.setColorAt(0.75, _with_alpha(main, 0.05 * gl))
        g.setColorAt(1.00, _with_alpha(main, 0.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(cx, cy), gs / 2, gs / 2)
        p.end()
        self._glow_pm = pm

        # sphere body: hot off-centre core, limb darkening, rim light, latitudes
        bs = r * 2.1
        self._bbox = QRectF(cx - bs / 2, cy - bs / 2, bs, bs)
        pm, p = self._layer(self._bbox, dpr)
        fx, fy = cx - r * 0.16, cy - r * 0.20
        g = QRadialGradient(cx, cy, r, fx, fy)
        g.setColorAt(0.00, _with_alpha(_mix(main, white, hot), 1.0))
        g.setColorAt(0.30, _with_alpha(_mix(main, white, hot * 0.55), 0.97))
        g.setColorAt(0.68, _with_alpha(main, 0.93))
        g.setColorAt(0.90, _with_alpha(_mix(main, QColor(0, 0, 0), 0.55), 0.95))
        g.setColorAt(1.00, _with_alpha(_mix(main, QColor(0, 0, 0), 0.25), 1.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(cx, cy), r, r)
        lat_col = _mix(main, white, 0.55)
        for pts in self._glat:
            X, Y, Z, _ = self._project(pts * 0.985, cx, cy, r)
            Reactor3D._cued(p, X, Y, Z, lat_col, 0.30, 0.0, 1.0, "front")
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_with_alpha(_mix(main, white, 0.35), 0.95), max(1.2, r * 0.012)))
        p.drawEllipse(QPointF(cx, cy), r, r)
        p.end()
        self._body_pm = pm

        # tick ring + hairline circle, flat on the screen
        fs = r * 3.5
        self._fbox = QRectF(cx - fs / 2, cy - fs / 2, fs, fs)
        pm, p = self._layer(self._fbox, dpr)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_with_alpha(main, 0.22), 1.0))
        p.drawEllipse(QPointF(cx, cy), r * _R_FLAT, r * _R_FLAT)
        for i in range(72):
            a = i * math.pi / 36
            long_ = i % 6 == 0
            r0 = r * _R_TICK[0]
            r1 = r * (_R_TICK[1] if long_ else (_R_TICK[0] + _R_TICK[1]) / 2)
            p.setPen(QPen(_with_alpha(main, 0.62 if long_ else 0.30), 1.3 if long_ else 1.0))
            p.drawLine(QLineF(cx + math.cos(a) * r0, cy + math.sin(a) * r0,
                              cx + math.cos(a) * r1, cy + math.sin(a) * r1))
        p.end()
        self._flat_pm = pm

        # plasma sprites: a soft dot, one hot and one in the accent colour
        def dot(core: QColor, edge: QColor) -> QPixmap:
            s = QPixmap(48, 48)
            s.fill(Qt.GlobalColor.transparent)
            sp = QPainter(s)
            sp.setRenderHint(QPainter.RenderHint.Antialiasing)
            sg = QRadialGradient(24, 24, 24)
            sg.setColorAt(0.0, _with_alpha(core, 0.95))
            sg.setColorAt(0.45, _with_alpha(edge, 0.45))
            sg.setColorAt(1.0, _with_alpha(edge, 0.0))
            sp.setPen(Qt.PenStyle.NoPen)
            sp.setBrush(QBrush(sg))
            sp.drawEllipse(QPointF(24, 24), 24, 24)
            sp.end()
            return s
        self._sprite_hot = dot(_mix(main, white, 0.85), _mix(main, white, 0.4))
        self._sprite = dot(_mix(main, white, 0.25), main)

    # ── ring helper ───────────────────────────────────────────────────────────
    def _ring_pts(self, radius: float, mat) -> np.ndarray:
        step = 1 if self.quality > 0.5 else 2
        return (mat @ (self._ring[:, ::step] * radius))

    # ── frame ─────────────────────────────────────────────────────────────────
    def paint(self, p: QPainter, cx: float, cy: float, r: float, main: QColor, acc: QColor,
              white: QColor, amp: float, live: bool, face=None, glow: float = 1.0) -> None:
        """Draw the sun with its centre at (cx, cy) and sphere radius r.

        `face` is None, or (avatar, bg) to draw the HoloAvatar inside the sphere.
        `glow` is the user's GLOW slider as a multiplier (1.0 = default)."""
        t0 = time.perf_counter()
        amp = max(0.0, min(1.0, amp))
        spin, tm = self.spin, self._t
        q = self.quality
        dev = p.device()
        dpr = float(dev.devicePixelRatioF()) if dev is not None else 1.0
        has_face = face is not None
        key = (round(cx), round(cy), round(r, 1), main.rgba(), dpr, has_face, round(glow, 2))
        if key != self._key or self._body_pm is None:
            self._build(cx, cy, r, main, has_face, glow, dpr)
            self._key = key

        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        # 1. corona, breathing; louder when the voice is
        pulse = 0.80 + 0.12 * math.sin(tm * 1.7) + (0.30 * amp if live else 0.0)
        p.setOpacity(max(0.0, min(1.0, pulse)))
        p.drawPixmap(self._gbox.topLeft(), self._glow_pm)
        p.setOpacity(1.0)
        if live and amp > 0.03:
            br = r * (1.22 + 0.55 * amp)
            bg_ = QRadialGradient(cx, cy, br)
            bg_.setColorAt(0.0, _with_alpha(acc, 0.0))
            bg_.setColorAt(0.70, _with_alpha(acc, 0.10 + 0.22 * amp))
            bg_.setColorAt(1.0, _with_alpha(acc, 0.0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(bg_))
            p.drawEllipse(QPointF(cx, cy), br, br)

        # 2. rays standing off the limb — the voice, as a solar edge
        n_ray = max(24, int(_N_RAY * q) // 2 * 2)
        ang = np.linspace(0.0, 2 * math.pi, n_ray, endpoint=False) + spin * 0.12
        wob = 0.5 + 0.5 * np.sin(ang * 7.0 + tm * 2.2) * np.cos(ang * 3.0 - tm * 1.3)
        h = 1.07 + 0.04 * wob + (0.30 * amp * wob if live else 0.0)
        c, s = np.cos(ang), np.sin(ang)
        x0, y0 = cx + c * r * 1.03, cy + s * r * 1.03
        x1, y1 = cx + c * r * h, cy + s * r * h
        x0l, y0l, x1l, y1l = x0.tolist(), y0.tolist(), x1.tolist(), y1.tolist()
        for par, a in ((0, 0.40), (1, 0.70)):
            lines = [QLineF(x0l[i], y0l[i], x1l[i], y1l[i]) for i in range(par, n_ray, 2)]
            pen = QPen(_with_alpha(acc if live else main, a), 1.3)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawLines(lines)

        # 3. gyroscope rings + the orbit: back halves first, hidden by the sphere
        rings = []
        for k, (rad, tilt, rate, w, a) in enumerate((
                (_R_GYRO[0], math.radians(74), 0.95, 1.7, 0.80),
                (_R_GYRO[1], math.radians(-52), -0.62, 1.4, 0.65),
                (_R_GYRO[2], math.radians(18), 0.38, 1.2, 0.55))):
            mat = _ry(spin * rate + k * 1.3) @ _rx(tilt)
            X, Y, Z, _ = self._project(self._ring_pts(rad, np.eye(3)), cx, cy, r, mat)
            rings.append((X, Y, Z, w, a))
        omat = _ry(spin * 0.22) @ _rx(math.radians(12))
        oX, oY, oZ, _ = self._project(self._ring_pts(_R_ORBIT, np.eye(3)), cx, cy, r, omat)
        rings.append((oX, oY, oZ, 1.0, 0.40))
        for X, Y, Z, w, a in rings:
            Reactor3D._cued(p, X, Y, Z, main, a, a * 0.55, w, "back")

        # tracers on the orbit
        tr = []
        for k in range(3):
            a_ = spin * 1.5 + k * 2.0944
            pt = np.array([[math.cos(a_) * _R_ORBIT], [0.0], [math.sin(a_) * _R_ORBIT]])
            X, Y, Z, _ = self._project(pt, cx, cy, r, omat)
            tr.append((float(X[0]), float(Y[0]), float(Z[0])))

        def tracer(x, y, z):
            near = 0.55 + 0.45 * max(-1.0, min(1.0, z / _R_ORBIT))
            gr = r * 0.11
            tg = QRadialGradient(x, y, gr)
            tg.setColorAt(0.0, _with_alpha(acc, 0.85 * near))
            tg.setColorAt(1.0, _with_alpha(acc, 0.0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(tg))
            p.drawEllipse(QPointF(x, y), gr, gr)
            p.setBrush(QBrush(_with_alpha(white, 0.9 * near)))
            p.drawEllipse(QPointF(x, y), r * 0.026, r * 0.026)
        for x, y, z in tr:
            if z < 0:
                tracer(x, y, z)

        # 4. the sphere
        p.drawPixmap(self._bbox.topLeft(), self._body_pm)

        # 5. plasma granules on the near face, turning with the globe
        n_g = int(_N_GRAN * q)
        if n_g >= 8:
            gm = self._view @ _ry(spin * 0.30) @ _rz(0.30)
            v = gm @ self._gran[:, :n_g]
            vis = np.flatnonzero(v[2] > 0.05)
            flick = 0.65 + 0.35 * np.sin(tm * 1.4 + self._gran_ph[:n_g])
            xs = (cx + v[0] * r * 0.985).tolist()
            ys = (cy - v[1] * r * 0.985).tolist()
            zs = v[2].tolist()
            fl = flick.tolist()
            sz = self._gran_size[:n_g].tolist()
            k_dim = 0.45 if has_face else 0.85
            for i in vis.tolist():
                z = zs[i]
                d = r * sz[i] * (0.45 + 0.55 * z)
                p.setOpacity(max(0.0, min(1.0, k_dim * 0.80 * z * fl[i])))
                spr = self._sprite_hot if (i & 3) == 0 else self._sprite
                p.drawPixmap(QRectF(xs[i] - d, ys[i] - d, d * 2, d * 2), spr, QRectF(0, 0, 48, 48))
            p.setOpacity(1.0)

        # 6. meridians: the globe, turning
        n_m = 6 if q > 0.7 else (3 if q > 0.45 else 0)
        if n_m:
            mm = _ry(spin * 0.30)
            m_col = _mix(main, white, 0.5)
            for pts in self._glon[:n_m] if n_m == 6 else self._glon[::2][:n_m]:
                X, Y, Z, _ = self._project(pts * 0.985, cx, cy, r, mm)
                Reactor3D._cued(p, X, Y, Z, m_col, 0.26, 0.0, 1.0, "front")

        # 7. the face, inside the sphere
        if has_face:
            av, bg = face
            try:
                r_head = r * 1.50 / av.SPAN
                head_cy = cy - av.SPAN * r_head / 2.0 + r_head
                clip = QPainterPath()
                clip.addEllipse(QPointF(cx, cy), r * 0.97, r * 0.97)
                p.save()
                p.setClipPath(clip)
                av.paint(p, cx, head_cy, r_head, main, acc, bg)
                p.restore()
            except Exception:
                pass

        # 8. front halves of the rings, bright, over the sphere
        for X, Y, Z, w, a in rings:
            Reactor3D._cued(p, X, Y, Z, main, a, a * 0.55, w, "front")
        for x, y, z in tr:
            if z >= 0:
                tracer(x, y, z)

        # 9. flat HUD arcs and the tick ring
        p.drawPixmap(self._fbox.topLeft(), self._flat_pm)
        rr = r * _R_FLAT
        box = QRectF(cx - rr, cy - rr, rr * 2, rr * 2)
        base = (spin * 38.0) % 360.0
        pen = QPen(_with_alpha(acc if live else main, 0.75), 2.2)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for k in range(3):
            p.drawArc(box, int((base + k * 120.0) * 16), int(46 * 16))
        pen = QPen(_with_alpha(main, 0.40), 1.2)
        p.setPen(pen)
        for k in range(3):
            p.drawArc(box, int((-base * 0.6 + 60.0 + k * 120.0) * 16), int(18 * 16))

        p.restore()

        # quality governor: keep the sun smooth on slow machines
        dt = time.perf_counter() - t0
        self._ema += (dt - self._ema) * 0.08
        self._frames += 1
        if self._frames % 30 == 0:
            if self._ema > 0.020:
                self.quality = max(0.35, self.quality - 0.15)
            elif self._ema < 0.008 and self.quality < 1.0:
                self.quality = min(1.0, self.quality + 0.05)
