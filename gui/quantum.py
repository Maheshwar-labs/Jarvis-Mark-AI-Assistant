"""gui/quantum.py — Quantum Globe Core: glowing neural-mesh 3-D globe suspended
inside a vertical energy column, bottom holographic emitter pedestal, top
containment collar, segmented equatorial belt, and criss-crossing 3-D orbits
with glossy orbiting spheres.

Pure PyQt6 QPainter + NumPy 3-D renderer tuned for Intel i3 / 8 GB / no GPU.
"""
from __future__ import annotations

import math
import time

import numpy as np
from PyQt6.QtCore import QLineF, QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush, QColor, QLinearGradient, QPainter, QPen, QPixmap, QPolygonF,
    QRadialGradient,
)

from gui.reactor import _rx, _ry, _rz

# ── Camera & geometry constants (tweakable) ──────────────────────────────────
_PITCH = math.radians(15.0)
_CAM_D = 8.8
_N_RING = 72
_N_CRUST = 62
_N_INNER = 24
_N_COL_STREAKS = 18
_N_BOLTS = 8
_MAX_WAVES = 4
_BOOT_DUR = 2.5
_BOLT_HZ = 12.0


def _with_alpha(col: QColor, a: float) -> QColor:
    """Return a copy of `col` with clamped alpha `a` (never mutates input)."""
    c = QColor(col)
    c.setAlphaF(max(0.0, min(1.0, float(a))))
    return c


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    """Linearly interpolate between two QColors."""
    t = max(0.0, min(1.0, float(t)))
    return QColor(
        int(a.red() + (b.red() - a.red()) * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue() + (b.blue() - a.blue()) * t),
    )


def _scale_col(col: QColor, factor: float) -> QColor:
    """Scale RGB channels of `col` by `factor` (derives dark shading safely)."""
    f = max(0.0, min(2.0, float(factor)))
    return QColor(
        min(255, int(col.red() * f)),
        min(255, int(col.green() * f)),
        min(255, int(col.blue() * f)),
    )


def _desaturate(col: QColor, amount: float) -> QColor:
    """Pull `col` toward its own luminance grey for muted state."""
    lum = int(0.299 * col.red() + 0.587 * col.green() + 0.114 * col.blue())
    return _mix(col, QColor(lum, lum, lum), amount)


def _chroma_tint(col: QColor, dr: int, db: int, a: float) -> QColor:
    """Create a subtle red/blue-shifted tint derived from `col`."""
    return _with_alpha(
        QColor(
            max(0, min(255, col.red() + dr)),
            col.green(),
            max(0, min(255, col.blue() + db)),
        ),
        a,
    )


def _fibonacci_web(n: int, max_dist: float, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """Generate `n` nearly-uniform jittered points on a unit sphere and web edges."""
    idx = np.arange(n, dtype=float) + 0.5
    phi = np.arccos(1.0 - 2.0 * idx / n)
    theta = math.pi * (1.0 + 5.0 ** 0.5) * idx
    pts = np.vstack([
        np.sin(phi) * np.cos(theta),
        np.cos(phi),
        np.sin(phi) * np.sin(theta),
    ])
    pts += rng.normal(0.0, 0.08, pts.shape)
    pts /= np.maximum(1e-9, np.linalg.norm(pts, axis=0))
    d = np.linalg.norm(pts[:, :, None] - pts[:, None, :], axis=0)
    d[d < 1e-9] = 9.0
    ii, jj = np.where(np.triu(d < max_dist))
    return pts, np.array([ii, jj])


def _octa_cage() -> tuple[np.ndarray, np.ndarray]:
    """Return unit-radius octahedron vertices (3, 6) and edges (2, 12)."""
    verts = [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)]
    v = np.array(verts, dtype=float).T
    d = np.linalg.norm(v[:, :, None] - v[:, None, :], axis=0)
    d[d < 1e-9] = 9.0
    ii, jj = np.where(np.triu(d < float(d.min()) * 1.03))
    return v, np.array([ii, jj])


class QuantumGlobe:
    """Central 3-D Quantum Globe with vertical energy column, emitter pedestal,
    neural-mesh sphere, segmented equatorial belt, and orbiting 3-D spheres."""

    TOP = 1.98
    BOTTOM = 2.02
    REACH = 1.88

    # Tilted orbital tracks: (radius, tilt_x_deg, tilt_z_deg, spin_rate, width, alpha)
    _ORBITS = (
        (1.42, 14.0, 4.0, 0.52, 2.0, 0.85),
        (1.58, 14.0, 4.0, -0.36, 1.5, 0.65),
        (1.36, 36.0, 26.0, 0.62, 1.35, 0.72),
        (1.52, -34.0, -28.0, -0.54, 1.35, 0.68),
        (1.68, 56.0, -22.0, 0.44, 1.20, 0.56),
        (1.76, -52.0, 32.0, -0.38, 1.15, 0.52),
    )

    # Glossy orbiting spheres: (orbit_idx, phase_rad, speed_mult, size_in_r)
    _NODES = (
        (0, 0.4, 1.25, 0.085),
        (1, 3.6, -1.10, 0.072),
        (2, 1.1, 1.45, 0.078),
        (2, 4.3, 1.45, 0.056),
        (3, 2.2, -1.35, 0.082),
        (3, 5.4, -1.35, 0.058),
        (4, 0.9, 1.20, 0.068),
        (5, 3.8, -1.15, 0.064),
    )

    def __init__(self) -> None:
        """Initialise 3-D neural globe meshes, orbits, streaks, and caches."""
        rng = np.random.default_rng(7015)
        self._rng = rng
        self._crust_v, self._crust_e = _fibonacci_web(_N_CRUST, 0.66, rng)
        self._inner_v, self._inner_e = _fibonacci_web(_N_INNER, 0.98, rng)
        self._cage_v, self._cage_e = _octa_cage()

        ang = np.linspace(0.0, 2.0 * math.pi, _N_RING, endpoint=False)
        self._ring = np.vstack([np.cos(ang), np.zeros(_N_RING), np.sin(ang)])

        # Vertical energy column animated filaments
        self._col_x = rng.uniform(-0.22, 0.22, _N_COL_STREAKS)
        self._col_y = rng.uniform(-1.65, 1.65, _N_COL_STREAKS)
        self._col_sp = rng.uniform(0.65, 1.75, _N_COL_STREAKS) * rng.choice([-1.0, 1.0], _N_COL_STREAKS)
        self._col_len = rng.uniform(0.16, 0.48, _N_COL_STREAKS)

        # Lightning bolts from star core to globe crust (re-seeded at 12 Hz)
        self._b_pick = rng.integers(0, _N_CRUST, _N_BOLTS)
        self._b_jitter = np.zeros((_N_BOLTS, 8), dtype=float)
        self._bolt_accum = 0.0

        # Expanding shockwave rings on voice peaks
        self._waves: list[float] = []
        self._since_wave = 9.0
        self._amp_prev = 0.0

        # Simulation state
        self.spin = 0.0
        self._t = 0.0
        self._view = _rx(_PITCH)
        self._muted = False
        self._thinking = False
        self._speaking = False

        # Quality governor & cached HiDPI pixmaps
        self.quality = 1.0
        self._ema = 0.0055
        self._frames = 0
        self._key = None
        self._halo_pm: QPixmap | None = None
        self._globe_pm: QPixmap | None = None
        self._pedestal_pm: QPixmap | None = None
        self._orb_pm: QPixmap | None = None
        self._hbox = QRectF()
        self._gbox = QRectF()
        self._pbox = QRectF()

        self._boot = 0.0
        self.start_boot()

    def start_boot(self) -> None:
        """Restart the ~2.5-second holographic startup build-up."""
        self._boot = 0.0

    def step(self, dt: float, speaking: bool, thinking: bool, muted: bool,
             motion: float = 1.0, amp: float = 0.0) -> None:
        """Advance globe rotation, column filaments, lightning, waves, and boot."""
        dt = min(0.10, max(0.0, float(dt)))
        motion = max(0.0, float(motion))
        amp = max(0.0, min(1.0, float(amp)))
        self._muted = bool(muted)
        self._thinking = bool(thinking)
        self._speaking = bool(speaking)

        if motion <= 0.0:
            self._boot = 1.0
            return

        eff_dt = dt * motion
        self._boot = min(1.0, self._boot + eff_dt / _BOOT_DUR)
        rate = 0.09 if muted else (0.36 + (1.35 if thinking else 0.0) + (0.68 if speaking else 0.0))
        self.spin += eff_dt * rate
        self._t += eff_dt

        # Flow vertical energy filaments along the column
        flow = eff_dt * (0.65 + 1.15 * amp + (0.85 if thinking else 0.0))
        self._col_y += self._col_sp * flow
        self._col_y = ((self._col_y + 1.65) % 3.30) - 1.65

        # Re-randomise synaptic arcs at ~12 Hz
        self._bolt_accum += eff_dt
        if self._bolt_accum >= (1.0 / _BOLT_HZ):
            self._bolt_accum %= (1.0 / _BOLT_HZ)
            self._b_jitter = self._rng.normal(0.0, 0.45, (_N_BOLTS, 8))
            self._b_jitter[:, 0] = 0.0
            self._b_jitter[:, -1] = 0.0

        # Shockwaves on voice peaks or calm idle heartbeat
        self._since_wave += eff_dt
        rising = amp > 0.46 and amp > self._amp_prev + 0.035
        if not muted and ((rising and self._since_wave > 0.26) or self._since_wave > 3.0):
            self._waves.append(0.0)
            self._waves = self._waves[-_MAX_WAVES:]
            self._since_wave = 0.0
        self._amp_prev = amp
        self._waves = [age + eff_dt for age in self._waves if age + eff_dt < 1.60]

    def _proj(self, pts: np.ndarray, cx: float, cy: float, r: float,
              mat: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Project (3, N) points through the tilted perspective camera."""
        v = (self._view if mat is None else self._view @ mat) @ pts
        s = _CAM_D / np.maximum(1.0, _CAM_D - v[2])
        return cx + v[0] * s * r, cy - v[1] * s * r, v[2]

    @staticmethod
    def _layer(w: float, h: float, dpr: float, ox: float = 0.0, oy: float = 0.0) -> tuple[QPixmap, QPainter]:
        """Create a HiDPI transparent QPixmap and antialiased QPainter."""
        pm = QPixmap(max(1, int(w * dpr)), max(1, int(h * dpr)))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)
        lp = QPainter(pm)
        lp.setRenderHint(QPainter.RenderHint.Antialiasing)
        lp.translate(-ox, -oy)
        return pm, lp

    def _build_cache(self, cx: float, cy: float, r: float, main: QColor,
                     acc: QColor, white: QColor, glow: float, dpr: float) -> None:
        """Render static halo, translucent Fresnel globe shell, pedestal, and orb sprite."""
        gl = max(0.0, min(1.5, glow))
        hot = _mix(main, white, 0.80)
        dark = _scale_col(main, 0.14)

        # 1. Soft atmospheric halo
        hs = r * 5.0
        self._hbox = QRectF(cx - hs * 0.5, cy - hs * 0.5, hs, hs)
        pm, p = self._layer(hs, hs, dpr, self._hbox.left(), self._hbox.top())
        g = QRadialGradient(cx, cy, hs * 0.5)
        g.setColorAt(0.00, _with_alpha(hot, 0.72 * gl))
        g.setColorAt(0.24, _with_alpha(main, 0.42 * gl))
        g.setColorAt(0.55, _with_alpha(main, 0.13 * gl))
        g.setColorAt(1.00, _with_alpha(main, 0.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(cx, cy), hs * 0.5, hs * 0.5)
        p.end()
        self._halo_pm = pm

        # 2. Translucent Fresnel-rimmed glass-plasma globe shell (r = 1.00 * r)
        gs = r * 2.35
        self._gbox = QRectF(cx - gs * 0.5, cy - gs * 0.5, gs, gs)
        pm, p = self._layer(gs, gs, dpr, self._gbox.left(), self._gbox.top())
        sg = QRadialGradient(cx, cy, r, cx - r * 0.22, cy - r * 0.26)
        sg.setColorAt(0.00, _with_alpha(hot, 0.22))
        sg.setColorAt(0.50, _with_alpha(main, 0.18))
        sg.setColorAt(0.84, _with_alpha(dark, 0.36))
        sg.setColorAt(0.95, _with_alpha(hot, 0.72))
        sg.setColorAt(1.00, _with_alpha(white, 0.92))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(sg))
        p.drawEllipse(QPointF(cx, cy), r, r)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_with_alpha(hot, 0.90), max(1.4, r * 0.018)))
        p.drawEllipse(QPointF(cx, cy), r, r)
        p.setPen(QPen(_with_alpha(main, 0.34), max(3.5, r * 0.045)))
        p.drawEllipse(QPointF(cx, cy), r * 0.99, r * 0.99)
        p.end()
        self._globe_pm = pm

        self._build_pedestal_and_orb_cache(cx, cy, r, main, acc, hot, white, dark, gl, dpr)

    def _build_pedestal_and_orb_cache(self, cx: float, cy: float, r: float, main: QColor,
                                      acc: QColor, hot: QColor, white: QColor, dark: QColor,
                                      gl: float, dpr: float) -> None:
        """Build static bottom pedestal glow/rings, top collar, and glossy 3-D orb sprite."""
        pw, ph = r * 4.2, r * 4.2
        self._pbox = QRectF(cx - pw * 0.5, cy - ph * 0.5, pw, ph)
        pm, p = self._layer(pw, ph, dpr, self._pbox.left(), self._pbox.top())

        # Bottom holographic emitter base at y = cy + 1.66r
        by = cy + r * 1.66
        bg = QRadialGradient(cx, by, r * 1.50)
        bg.setColorAt(0.00, _with_alpha(white, 0.75 * gl))
        bg.setColorAt(0.25, _with_alpha(hot, 0.52 * gl))
        bg.setColorAt(0.62, _with_alpha(main, 0.24 * gl))
        bg.setColorAt(1.00, _with_alpha(main, 0.0))
        p.save()
        p.translate(cx, by)
        p.scale(1.0, 0.25)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(bg))
        p.drawEllipse(QPointF(0.0, 0.0), r * 1.50, r * 1.50)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for rk, al, wid in ((1.46, 0.55, 2.2), (1.20, 0.75, 1.8), (0.88, 0.60, 1.4), (0.54, 0.80, 1.8)):
            p.setPen(QPen(_with_alpha(hot if rk < 0.9 else main, al), wid))
            p.drawEllipse(QPointF(0.0, 0.0), r * rk, r * rk)
        p.restore()

        # Top containment collar & side energy fins at y = cy - 1.66r
        ty = cy - r * 1.66
        p.setBrush(Qt.BrushStyle.NoBrush)
        for rk, al, wid in ((0.70, 0.55, 1.6), (0.48, 0.78, 1.4)):
            p.setPen(QPen(_with_alpha(hot, al), wid))
            p.drawEllipse(QPointF(cx, ty), r * rk, r * rk * 0.24)
        p.setPen(QPen(_with_alpha(main, 0.55), 1.4))
        for side in (-1.0, 1.0):
            p.drawLine(QLineF(cx + side * r * 0.72, ty, cx + side * r * 1.08, ty - r * 0.14))
            p.drawLine(QLineF(cx + side * r * 1.08, ty - r * 0.14, cx + side * r * 1.32, ty - r * 0.14))
        p.end()
        self._pedestal_pm = pm

        # Glossy 3-D orbiting sphere sprite (36x36)
        os_sz = 36
        pm, p = self._layer(os_sz, os_sz, dpr)
        og = QRadialGradient(18.0, 18.0, 15.0, 12.0, 11.0)
        og.setColorAt(0.00, _with_alpha(white, 1.0))
        og.setColorAt(0.28, _with_alpha(hot, 0.95))
        og.setColorAt(0.62, _with_alpha(main, 0.90))
        og.setColorAt(0.88, _with_alpha(dark, 0.95))
        og.setColorAt(1.00, _with_alpha(acc, 0.85))
        p.setPen(QPen(_with_alpha(hot, 0.85), 1.1))
        p.setBrush(QBrush(og))
        p.drawEllipse(QPointF(18.0, 18.0), 14.0, 14.0)
        p.end()
        self._orb_pm = pm

    @staticmethod
    def _draw_segs(p: QPainter, xs: np.ndarray, ys: np.ndarray, zs: np.ndarray,
                   ia: np.ndarray, ib: np.ndarray, col: QColor,
                   a_front: float, a_back: float, width: float,
                   part: str, zscale: float) -> None:
        """Batch-draw depth-cued 3-D line segments in 3 alpha buckets."""
        zm = (zs[ia] + zs[ib]) * 0.5
        denom = max(1e-4, zscale)
        if part == "back":
            mask = zm < 0.0
            alpha = a_back * (0.30 + 0.70 * np.maximum(1.0 + zm / denom, 0.0))
        else:
            mask = zm >= 0.0
            alpha = a_front * (0.55 + 0.45 * np.minimum(zm / denom, 1.0))
        idx = np.flatnonzero(mask)
        if idx.size == 0:
            return
        av = alpha[idx]
        top = float(av.max())
        if top <= 1e-4:
            return
        lv = np.minimum((av * (2.999 / top)).astype(np.int8), 2).tolist()
        x0, y0 = xs[ia[idx]].tolist(), ys[ia[idx]].tolist()
        x1, y1 = xs[ib[idx]].tolist(), ys[ib[idx]].tolist()
        buckets: tuple[list[QLineF], list[QLineF], list[QLineF]] = ([], [], [])
        for i, k in enumerate(lv):
            buckets[k].append(QLineF(x0[i], y0[i], x1[i], y1[i]))
        for k, lines in enumerate(buckets):
            if lines:
                pen = QPen(_with_alpha(col, top * (0.45 + 0.275 * k)), width)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(pen)
                p.drawLines(lines)

    def _draw_halo(self, p: QPainter, amp: float, b_halo: float) -> None:
        """Blit soft atmospheric bloom behind the quantum globe."""
        if self._halo_pm is None or b_halo <= 0.0:
            return
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        dim = 0.45 if self._muted else 1.0
        pulse = (0.76 + 0.12 * math.sin(self._t * 1.7) + 0.26 * amp) * b_halo * dim
        p.setOpacity(max(0.0, min(1.0, pulse)))
        p.drawPixmap(self._hbox.topLeft(), self._halo_pm)
        p.setOpacity(1.0)

    def _draw_energy_column(self, p: QPainter, cx: float, cy: float, r: float,
                            main: QColor, acc: QColor, hot: QColor, white: QColor,
                            amp: float, b_col: float) -> None:
        """Draw the vertical luminous plasma beam running from top collar to bottom pedestal."""
        if b_col <= 0.02:
            return
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        dim = 0.38 if self._muted else 1.0
        top_y = cy - r * 1.88 * b_col
        bot_y = cy + r * 1.70 * b_col
        bw = r * (0.42 + 0.14 * amp)

        # Horizontal cross-section glow of the vertical beam
        hg = QLinearGradient(cx - bw, cy, cx + bw, cy)
        hg.setColorAt(0.00, _with_alpha(main, 0.0))
        hg.setColorAt(0.28, _with_alpha(main, (0.28 + 0.14 * amp) * dim))
        hg.setColorAt(0.45, _with_alpha(hot, (0.58 + 0.22 * amp) * dim))
        hg.setColorAt(0.50, _with_alpha(white, (0.82 + 0.18 * amp) * dim))
        hg.setColorAt(0.55, _with_alpha(hot, (0.58 + 0.22 * amp) * dim))
        hg.setColorAt(0.72, _with_alpha(main, (0.28 + 0.14 * amp) * dim))
        hg.setColorAt(1.00, _with_alpha(main, 0.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(hg))
        p.drawRect(QRectF(cx - bw, top_y, bw * 2.0, bot_y - top_y))

        # Flowing vertical data/plasma filaments inside the column
        n_f = max(6, int(_N_COL_STREAKS * self.quality))
        lines: list[QLineF] = []
        for i in range(n_f):
            fx = cx + float(self._col_x[i]) * r * (1.0 + 0.3 * amp)
            fy = cy + float(self._col_y[i]) * r * b_col
            fl = float(self._col_len[i]) * r * (0.7 + 0.5 * amp)
            lines.append(QLineF(fx, max(top_y, fy - fl * 0.5), fx, min(bot_y, fy + fl * 0.5)))
        pen = QPen(_with_alpha(acc, (0.45 + 0.35 * amp) * dim), 1.2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLines(lines)

    def _draw_pedestal_and_collar(self, p: QPainter, cx: float, cy: float, r: float,
                                  main: QColor, acc: QColor, hot: QColor,
                                  amp: float, live: bool, b_col: float) -> None:
        """Draw bottom holographic emitter pedestal, suspended lower rings, and top collar."""
        if b_col <= 0.02:
            return
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        dim = 0.45 if self._muted else 1.0
        if self._pedestal_pm is not None:
            p.setOpacity(max(0.0, min(1.0, b_col * dim)))
            p.drawPixmap(self._pbox.topLeft(), self._pedestal_pm)
            p.setOpacity(1.0)

        # Rotating glowing LED segments on bottom emitter base
        by = cy + r * 1.66
        p.save()
        p.translate(cx, by)
        p.scale(1.0, 0.25)
        p.setBrush(Qt.BrushStyle.NoBrush)
        base_deg = (self.spin * 28.0) % 360.0
        for rad_k, count, span, spd, wid, col in (
            (1.34, 16, 12.0, 1.0, 5.2, acc if live else hot),
            (1.04, 8, 26.0, -1.4, 3.2, main),
            (0.70, 6, 34.0, 1.8, 2.6, hot),
        ):
            rr = r * rad_k * b_col
            box = QRectF(-rr, -rr, rr * 2.0, rr * 2.0)
            pen = QPen(_with_alpha(col, (0.78 + 0.20 * amp) * dim), wid)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            p.setPen(pen)
            step = 360.0 / count
            for k in range(count):
                p.drawArc(box, int((base_deg * spd + k * step) * 16), int(span * 16))
        p.restore()

        # Two suspended calibrated halo rings beneath the globe (as in reference image)
        for y_off, rk, spd in ((1.18, 1.12, 0.8), (1.36, 0.84, -1.1)):
            ry_c = cy + r * y_off
            rx_r = r * rk * b_col
            ry_r = rx_r * 0.22
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(_with_alpha(main, 0.50 * dim), 1.3))
            p.drawEllipse(QPointF(cx, ry_c), rx_r, ry_r)
            pen = QPen(_with_alpha(hot, 0.78 * dim), 2.2)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            p.setPen(pen)
            box = QRectF(cx - rx_r, ry_c - ry_r, rx_r * 2.0, ry_r * 2.0)
            for k in range(4):
                p.drawArc(box, int((base_deg * spd + k * 90.0) * 16), int(38 * 16))

        # Rotating top containment collar segments
        ty = cy - r * 1.66
        rx_t, ry_t = r * 0.59 * b_col, r * 0.59 * 0.24 * b_col
        tbox = QRectF(cx - rx_t, ty - ry_t, rx_t * 2.0, ry_t * 2.0)
        pen = QPen(_with_alpha(hot, 0.80 * dim), 2.4)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        p.setPen(pen)
        for k in range(6):
            p.drawArc(tbox, int((-base_deg * 1.3 + k * 60.0) * 16), int(32 * 16))

    def _build_orbit_data(self, cx: float, cy: float, r: float,
                          b_orb: float) -> tuple[list[tuple], list[tuple]]:
        """Project all tilted orbital rings and orbiting 3-D glossy spheres."""
        step = 1 if self.quality > 0.55 else 2
        ring_pts = self._ring[:, ::step]
        orbits = []
        orbit_mats = []
        for idx, (rad, tx_deg, tz_deg, spd, wid, alpha) in enumerate(self._ORBITS):
            mat = _rz(math.radians(tz_deg)) @ _rx(math.radians(tx_deg)) @ _ry(self.spin * spd + idx * 0.5)
            orbit_mats.append((mat, rad * b_orb, spd))
            X, Y, Z = self._proj(ring_pts * (rad * b_orb), cx, cy, r, mat)
            orbits.append((idx, np.asarray(X), np.asarray(Y), np.asarray(Z), wid, alpha, rad))

        nodes = []
        n_nodes = max(4, int(len(self._NODES) * self.quality))
        for oi, ph, sp_m, sz in self._NODES[:n_nodes]:
            mat, rad_b, spd = orbit_mats[oi]
            a = ph + self.spin * spd * sp_m * 1.8
            pt = np.array([[math.cos(a) * rad_b], [0.0], [math.sin(a) * rad_b]])
            X, Y, Z = self._proj(pt, cx, cy, r, mat)
            nodes.append((float(X[0]), float(Y[0]), float(Z[0]), sz * r * b_orb))
        nodes.sort(key=lambda item: item[2])
        return orbits, nodes

    def _draw_orbit_half(self, p: QPainter, orbits: list[tuple], nodes: list[tuple],
                         main: QColor, acc: QColor, hot: QColor,
                         amp: float, live: bool, part: str) -> None:
        """Draw either back (z < 0) or front (z >= 0) halves of orbits, belt blocks, and spheres."""
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        dim = 0.45 if self._muted else 1.0
        for idx, X, Y, Z, wid, alpha, rad in orbits:
            n = len(X)
            ia = np.arange(n)
            ib = (ia + 1) % n
            col = (acc if live else hot) if idx == 0 else main
            self._draw_segs(p, X, Y, Z, ia, ib, col, alpha * dim, alpha * 0.42 * dim, wid, part, rad)
            # Thick glowing segmented blocks on the main equatorial belt (idx == 0)
            if idx == 0:
                seg_mask = (ia % 6) < 3
                self._draw_segs(p, X, Y, Z, ia[seg_mask], ib[seg_mask], hot,
                                (0.85 + 0.15 * amp) * dim, 0.38 * dim, wid * 2.5, part, rad)
                if part == "front" and self.quality >= 0.60 and not self._muted:
                    self._draw_segs(p, X + 1.5, Y, Z, ia[seg_mask], ib[seg_mask],
                                    _chroma_tint(main, 55, -40, 0.28), 0.28, 0.0, wid * 1.4, "front", rad)
                    self._draw_segs(p, X - 1.5, Y, Z, ia[seg_mask], ib[seg_mask],
                                    _chroma_tint(main, -40, 55, 0.28), 0.28, 0.0, wid * 1.4, "front", rad)

        # Draw depth-sorted glossy 3-D orbiting spheres
        if self._orb_pm is None:
            return
        for nx, ny, nz, nr in nodes:
            if (nz >= 0.0) != (part == "front"):
                continue
            near = 0.55 + 0.45 * max(-1.0, min(1.0, nz / 1.8))
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
            glow_r = nr * 2.1
            og = QRadialGradient(nx, ny, glow_r)
            og.setColorAt(0.0, _with_alpha(hot, 0.62 * near * dim))
            og.setColorAt(1.0, _with_alpha(main, 0.0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(og))
            p.drawEllipse(QPointF(nx, ny), glow_r, glow_r)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            p.setOpacity(max(0.25, min(1.0, near * dim)))
            p.drawPixmap(QRectF(nx - nr, ny - nr, nr * 2.0, nr * 2.0),
                         self._orb_pm, QRectF(0.0, 0.0, self._orb_pm.width(), self._orb_pm.height()))
            p.setOpacity(1.0)

    def _draw_globe_back(self, p: QPainter, cx: float, cy: float, r: float,
                         main: QColor, acc: QColor, hot: QColor,
                         crust: tuple, inner: tuple, cage: tuple,
                         b_globe: float) -> None:
        """Draw far halves (z < 0) of the neural-mesh sphere and translucent glass shell."""
        if b_globe <= 0.02:
            return
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        dim = 0.45 if self._muted else 1.0
        for (X, Y, Z), (ia, ib), wid, al, rad in (
            (crust, self._crust_e, 1.0, 0.48, 0.96),
            (inner, self._inner_e, 1.15, 0.52, 0.62),
            (cage, self._cage_e, 1.25, 0.62, 0.36),
        ):
            self._draw_segs(p, X, Y, Z, ia, ib, main, al * dim, al * 0.50 * dim, wid, "back", rad)

        # Translucent Fresnel-rimmed glass globe body
        if self._globe_pm is not None:
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            p.setOpacity(max(0.0, min(1.0, b_globe * (0.65 if self._muted else 0.95))))
            if b_globe >= 0.99:
                p.drawPixmap(self._gbox.topLeft(), self._globe_pm)
            else:
                rad_s = self._gbox.width() * 0.5 * b_globe
                p.drawPixmap(QRectF(cx - rad_s, cy - rad_s, rad_s * 2.0, rad_s * 2.0),
                             self._globe_pm,
                             QRectF(0.0, 0.0, self._globe_pm.width(), self._globe_pm.height()))
            p.setOpacity(1.0)

    def _draw_core(self, p: QPainter, cx: float, cy: float, r: float,
                   main: QColor, acc: QColor, hot: QColor, white: QColor,
                   amp: float, live: bool, b_globe: float) -> None:
        """Draw the blazing white-hot star core and tight inner energy halo."""
        if b_globe <= 0.02:
            return
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        dim = 0.42 if self._muted else 1.0
        cr = r * (0.28 + 0.14 * amp) * b_globe

        g = QRadialGradient(cx, cy, cr * 2.2)
        g.setColorAt(0.00, _with_alpha(white, 1.0 * dim))
        g.setColorAt(0.20, _with_alpha(hot, 0.96 * dim))
        g.setColorAt(0.52, _with_alpha(acc if live else main, 0.54 * dim))
        g.setColorAt(1.00, _with_alpha(main, 0.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(cx, cy), cr * 2.2, cr * 2.2)

        p.setBrush(QBrush(_with_alpha(white, 0.95 * dim)))
        p.drawEllipse(QPointF(cx, cy), cr * 0.38, cr * 0.38)

        # Tight counter-rotating inner containment ring around star core
        ir = r * 0.34 * b_globe
        ibox = QRectF(cx - ir, cy - ir, ir * 2.0, ir * 2.0)
        pen = QPen(_with_alpha(hot, 0.72 * dim), 1.5)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(pen)
        ang0 = (-self.spin * 64.0) % 360.0
        for k in range(3):
            p.drawArc(ibox, int((ang0 + k * 120.0) * 16), int(68 * 16))

    def _draw_energy(self, p: QPainter, cx: float, cy: float, r: float,
                     acc: QColor, hot: QColor, amp: float,
                     crust: tuple, b_globe: float) -> None:
        """Draw synaptic lightning arcs inside the globe and expanding voice shockwaves."""
        if b_globe <= 0.15 or self._muted:
            return
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        cX, cY, _ = crust
        n_b = int(_N_BOLTS * self.quality)
        if n_b > 0 and len(cX) > 0:
            s = np.linspace(0.0, 1.0, 8)
            env = np.sin(s * math.pi)
            amt = (0.025 + 0.11 * amp + (0.05 if self._thinking else 0.0)) * r
            segs: list[QLineF] = []
            for k in range(n_b):
                j = int(self._b_pick[k]) % len(cX)
                dx, dy = float(cX[j]) - cx, float(cY[j]) - cy
                ln = math.hypot(dx, dy) or 1.0
                nx, ny = -dy / ln, dx / ln
                off = self._b_jitter[k] * env * amt
                px, py = (cx + dx * s + nx * off).tolist(), (cy + dy * s + ny * off).tolist()
                for i in range(7):
                    segs.append(QLineF(px[i], py[i], px[i + 1], py[i + 1]))
            for col_b, al_b, wid_b in ((acc, 0.20 + 0.25 * amp, 3.0), (hot, 0.48 + 0.45 * amp, 1.1)):
                pen = QPen(_with_alpha(col_b, al_b), wid_b)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(pen)
                p.drawLines(segs)

        # Expanding tilted shockwaves along equatorial plane
        n_w = self._ring.shape[1]
        ia_w, ib_w = np.arange(n_w), (np.arange(n_w) + 1) % n_w
        w_mat = _rx(math.radians(14.0))
        for age in self._waves:
            u = age / 1.60
            rad = 0.72 + 1.12 * (1.0 - (1.0 - u) ** 2)
            X, Y, Z = self._proj(self._ring * rad, cx, cy, r, w_mat)
            xs, ys, zs = np.asarray(X), np.asarray(Y), np.asarray(Z)
            fade = (1.0 - u) ** 1.5
            self._draw_segs(p, xs, ys, zs, ia_w, ib_w, acc, 0.68 * fade, 0.30 * fade, 1.5, "back", 1.8)
            self._draw_segs(p, xs, ys, zs, ia_w, ib_w, acc, 0.68 * fade, 0.30 * fade, 1.5, "front", 1.8)

    def _draw_globe_front(self, p: QPainter, cx: float, cy: float, r: float,
                          main: QColor, acc: QColor, hot: QColor, white: QColor,
                          amp: float, live: bool, crust: tuple, inner: tuple,
                          cage: tuple, b_globe: float) -> None:
        """Draw near halves (z >= 0) of the neural-mesh web and glowing synaptic nodes."""
        if b_globe <= 0.02:
            return
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        dim = 0.45 if self._muted else 1.0
        wcol = acc if live else hot

        # Scale neural edge density cleanly with quality governor
        step_e = 1 if self.quality >= 0.70 else 2
        e_c = (self._crust_e[0][::step_e], self._crust_e[1][::step_e])
        for (X, Y, Z), (ia, ib), col, wid, al, rad in (
            (crust, e_c, main, 1.15, 0.74 + 0.20 * amp, 0.96),
            (inner, self._inner_e, wcol, 1.25, 0.78 + 0.18 * amp, 0.62),
            (cage, self._cage_e, hot, 1.40, 0.88, 0.36),
        ):
            self._draw_segs(p, X, Y, Z, ia, ib, col, al * dim, al * 0.40 * dim, wid, "front", rad)

        # Glowing synaptic nodes on front neural crust vertices
        cX, cY, cZ = crust
        xl, yl, zl = cX.tolist(), cY.tolist(), cZ.tolist()
        nr = max(1.3, r * 0.020)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(_with_alpha(white, 0.85 * dim)))
        for i in range(0, len(xl), step_e):
            if zl[i] >= 0.0:
                p.drawEllipse(QPointF(xl[i], yl[i]), nr, nr)

    def _draw_flare(self, p: QPainter, cx: float, cy: float, r: float,
                    acc: QColor, hot: QColor, white: QColor,
                    amp: float, b_globe: float) -> None:
        """Draw anamorphic horizontal/vertical lens flare and subtle ghost discs."""
        if b_globe <= 0.20:
            return
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        dim = 0.35 if self._muted else 1.0
        sl = r * (1.75 + 0.95 * amp) * b_globe
        lg = QLinearGradient(cx - sl, cy, cx + sl, cy)
        lg.setColorAt(0.0, _with_alpha(acc, 0.0))
        lg.setColorAt(0.5, _with_alpha(hot, 0.78 * dim))
        lg.setColorAt(1.0, _with_alpha(acc, 0.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(lg))
        p.drawEllipse(QPointF(cx, cy), sl, r * 0.024)

        vl = r * (0.68 + 0.45 * amp) * b_globe
        vg = QLinearGradient(cx, cy - vl, cx, cy + vl)
        vg.setColorAt(0.0, _with_alpha(acc, 0.0))
        vg.setColorAt(0.5, _with_alpha(hot, 0.48 * dim))
        vg.setColorAt(1.0, _with_alpha(acc, 0.0))
        p.setBrush(QBrush(vg))
        p.drawEllipse(QPointF(cx, cy), r * 0.015, vl)

        if self.quality >= 0.55:
            for dk, rk, al in ((-0.52, 0.045, 0.14), (0.60, 0.038, 0.14), (1.05, 0.070, 0.08)):
                p.setBrush(QBrush(_with_alpha(white if rk < 0.05 else acc, al * (0.7 + 0.5 * amp) * dim)))
                p.drawEllipse(QPointF(cx + r * dk * 0.85, cy + r * dk * 0.20), r * rk, r * rk)

    def _draw_boot(self, p: QPainter, cx: float, cy: float, r: float,
                   acc: QColor, white: QColor) -> None:
        """Draw smooth completion ring at the end of the 2.5 s holographic boot."""
        if self._boot <= 0.76 or self._boot >= 1.0:
            return
        u = (self._boot - 0.76) / 0.24
        fade = math.sin(u * math.pi) * 0.45
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        p.setBrush(Qt.BrushStyle.NoBrush)
        rad = r * (0.45 + 1.40 * u)
        p.setPen(QPen(_with_alpha(white, fade), 2.2))
        p.drawEllipse(QPointF(cx, cy), rad, rad)
        p.setPen(QPen(_with_alpha(acc, fade * 0.70), 1.2))
        p.drawEllipse(QPointF(cx, cy), rad * 0.84, rad * 0.84)

    def _project_globe(self, cx: float, cy: float, r: float,
                       amp: float, b_globe: float) -> tuple[tuple, tuple, tuple]:
        """Rotate and project the outer neural crust, inner lattice, and core cage."""
        sc = max(0.05, b_globe) * (1.0 + 0.03 * amp)
        m_crust = _ry(self.spin * 0.38) @ _rx(self.spin * 0.14)
        m_inner = _ry(-self.spin * 0.58) @ _rz(self.spin * 0.24)
        m_cage = _rz(self.spin * 0.65) @ _ry(self.spin * 0.85) @ _rx(self.spin * 0.42)
        return (
            self._proj(self._crust_v * (0.96 * sc), cx, cy, r, m_crust),
            self._proj(self._inner_v * (0.62 * sc), cx, cy, r, m_inner),
            self._proj(self._cage_v * (0.36 * sc), cx, cy, r, m_cage),
        )

    def paint(self, p: QPainter, cx: float, cy: float, r: float,
              main: QColor, acc: QColor, white: QColor,
              amp: float, live: bool, glow: float = 1.0) -> None:
        """Render the complete Quantum Globe Core frame and update quality governor."""
        if r <= 1.0:
            return
        t0 = time.perf_counter()
        amp = max(0.0, min(1.0, float(amp)))
        glow = max(0.0, min(1.5, float(glow)))

        c_main = _desaturate(main, 0.55) if self._muted else main
        c_acc = _desaturate(acc, 0.55) if self._muted else acc
        hot = _mix(c_main, white, 0.82)

        dev = p.device()
        dpr = float(dev.devicePixelRatioF()) if dev is not None else 1.0
        key = (round(cx), round(cy), round(r, 1), c_main.rgba(), dpr, round(glow, 2))
        if key != self._key or self._halo_pm is None:
            self._build_cache(cx, cy, r, c_main, c_acc, white, glow, dpr)
            self._key = key

        b = self._boot
        b_halo = min(1.0, b / 0.25)
        b_col = max(0.0, min(1.0, (b - 0.08) / 0.38))
        b_globe = max(0.0, min(1.0, (b - 0.22) / 0.44))
        b_orb = max(0.0, min(1.0, (b - 0.36) / 0.44))

        crust, inner, cage = self._project_globe(cx, cy, r, amp, b_globe)
        orbits, nodes = self._build_orbit_data(cx, cy, r, max(0.05, b_orb))

        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        self._draw_halo(p, amp, b_halo)
        self._draw_energy_column(p, cx, cy, r, c_main, c_acc, hot, white, amp, b_col)
        self._draw_pedestal_and_collar(p, cx, cy, r, c_main, c_acc, hot, amp, live, b_col)
        if b_orb > 0.02:
            self._draw_orbit_half(p, orbits, nodes, c_main, c_acc, hot, amp, live, "back")
        self._draw_globe_back(p, cx, cy, r, c_main, c_acc, hot, crust, inner, cage, b_globe)
        self._draw_core(p, cx, cy, r, c_main, c_acc, hot, white, amp, live, b_globe)
        self._draw_energy(p, cx, cy, r, c_acc, hot, amp, crust, b_globe)
        self._draw_globe_front(p, cx, cy, r, c_main, c_acc, hot, white, amp, live, crust, inner, cage, b_globe)
        if b_orb > 0.02:
            self._draw_orbit_half(p, orbits, nodes, c_main, c_acc, hot, amp, live, "front")
        self._draw_flare(p, cx, cy, r, c_acc, hot, white, amp, b_globe)
        self._draw_boot(p, cx, cy, r, c_acc, white)

        p.setOpacity(1.0)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        p.restore()

        dt_paint = time.perf_counter() - t0
        self._ema += (dt_paint - self._ema) * 0.08
        self._frames += 1
        if self._frames % 30 == 0:
            if self._ema > 0.008:
                self.quality = max(0.35, self.quality - 0.12)
            elif self._ema < 0.0045 and self.quality < 1.0:
                self.quality = min(1.0, self.quality + 0.05)
