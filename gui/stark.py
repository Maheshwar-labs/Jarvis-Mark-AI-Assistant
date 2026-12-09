"""gui/stark.py — Stark Hologram: volumetric light beams, nested 3-D solids,
energy arcs, accretion vortex, and a Tony-Stark holographic telemetry UI.

Software QPainter + NumPy 3-D renderer built for Intel i3 / 8 GB / no GPU.
"""
from __future__ import annotations

import math
import time

import numpy as np
from PyQt6.QtCore import QLineF, QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush, QColor, QConicalGradient, QFont, QLinearGradient, QPainter,
    QPen, QPixmap, QPolygonF, QRadialGradient,
)

from gui.reactor import _rx, _ry, _rz

# ── Camera & 3-D constants ───────────────────────────────────────────────────
_PITCH = math.radians(16.0)
_CAM_D = 8.4
_PHI = (1.0 + 5.0 ** 0.5) / 2.0

# ── Effect counts & timings (tweakable) ──────────────────────────────────────
_N_BEAMS = 18
_N_DISC = 220
_N_SPARKS = 48
_N_SHARDS = 30
_N_BOLTS = 10
_MAX_WAVES = 4
_BOOT_DUR = 2.5
_GLITCH_PERIOD = 4.4
_GLITCH_WINDOW = 0.08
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


def _desaturate(col: QColor, amount: float) -> QColor:
    """Softly pull `col` toward its own luminance grey for muted state."""
    lum = int(0.299 * col.red() + 0.587 * col.green() + 0.114 * col.blue())
    return _mix(col, QColor(lum, lum, lum), amount)


def _chroma_tint(col: QColor, red_shift: int, blue_shift: int, a: float) -> QColor:
    """Shift a derived colour slightly red-ward or blue-ward for aberration."""
    return _with_alpha(
        QColor(
            max(0, min(255, col.red() + red_shift)),
            max(0, min(255, col.green())),
            max(0, min(255, col.blue() + blue_shift)),
        ),
        a,
    )


def _build_solid(verts) -> tuple[np.ndarray, np.ndarray]:
    """Return unit-radius vertices (3, N) and unique shortest-distance edges (2, E)."""
    v = np.array(verts, dtype=float).T
    v /= np.maximum(1e-9, np.linalg.norm(v, axis=0))
    d = np.linalg.norm(v[:, :, None] - v[:, None, :], axis=0)
    d[d < 1e-9] = 9.0
    lo = float(d.min())
    ii, jj = np.where(np.triu(d < lo * 1.03))
    return v, np.array([ii, jj])


def _icosa_verts():
    out = []
    for a in (-1, 1):
        for b in (-_PHI, _PHI):
            out += [(0, a, b), (a, b, 0), (b, 0, a)]
    return out


def _dodeca_verts():
    out = [(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
    ip = 1.0 / _PHI
    for a in (-1, 1):
        for b in (-1, 1):
            out += [(0, a * ip, b * _PHI), (a * ip, b * _PHI, 0), (a * _PHI, 0, b * ip)]
    return out


def _octa_verts():
    return [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)]


class StarkHologram:
    """Film-style Stark holographic core with volumetric beams, 3-D solids, and UI."""

    TOP = 2.05
    BOTTOM = 2.05
    REACH = 1.96

    # (radius_in_r, (rx_spd, ry_spd, rz_spd), front_alpha, vertex_node_radius)
    _SHELLS = (
        (0.52, (0.52, 0.92, 0.24), 0.92, 0.028),
        (0.80, (-0.38, 0.60, -0.30), 0.78, 0.024),
        (1.08, (0.26, -0.50, 0.44), 0.64, 0.030),
    )

    def __init__(self) -> None:
        """Initialise 3-D solids, particles, fonts, caches, and boot state."""
        rng = np.random.default_rng(3000)
        self._rng = rng
        self._geo = [
            _build_solid(_icosa_verts()),
            _build_solid(_dodeca_verts()),
            _build_solid(_octa_verts()),
        ]
        self._init_arrays(rng)

        self.spin = 0.0
        self._t = 0.0
        self._compass_deg = 0.0
        self._scan_deg = 0.0
        self._glitch_timer = 0.0
        self._glitch_off = 0.0
        self._glitch_y = 0.0
        self._view = _rx(_PITCH)
        self._disc_mat = _rz(0.34) @ _rx(math.radians(72.0))
        self._muted = False
        self._thinking = False
        self._speaking = False

        self._tel_pwr = 98.2
        self._tel_temp = 412.0
        self._tel_sync = 99.8
        self._tel_load = 22.0

        self._font_hud = QFont("Consolas")
        self._font_hud.setPixelSize(10)
        self._font_hud.setBold(True)
        self._font_small = QFont("Consolas")
        self._font_small.setPixelSize(8)

        self.quality = 1.0
        self._ema = 0.0055
        self._frames = 0
        self._key = None
        self._halo_pm: QPixmap | None = None
        self._compass_pm: QPixmap | None = None
        self._frame_pm: QPixmap | None = None
        self._hex_pm: QPixmap | None = None
        self._hbox = QRectF()
        self._csize = 1.0
        self._fbox = QRectF()
        self._hex_sz = 1.0

        self._boot = 0.0
        self.start_boot()

    def _init_arrays(self, rng: np.random.Generator) -> None:
        """Populate vectorised NumPy state for beams, vortex, sparks, shards, and bolts."""
        self._beam_ang = np.linspace(0.0, 2.0 * math.pi, _N_BEAMS, endpoint=False)
        self._beam_ang += rng.uniform(-0.07, 0.07, _N_BEAMS)
        self._beam_len = rng.uniform(1.18, 1.86, _N_BEAMS)
        self._beam_w = rng.uniform(0.030, 0.072, _N_BEAMS)
        self._beam_ph = rng.uniform(0.0, 2.0 * math.pi, _N_BEAMS)

        self._d_rho = rng.uniform(0.64, 1.64, _N_DISC)
        self._d_th = rng.uniform(0.0, 2.0 * math.pi, _N_DISC)
        self._d_y = rng.normal(0.0, 0.022, _N_DISC)
        self._d_sp = 0.96 / (self._d_rho ** 1.45)

        self._sp_dir = rng.normal(size=(3, _N_SPARKS))
        self._sp_dir /= np.maximum(1e-9, np.linalg.norm(self._sp_dir, axis=0))
        self._sp_r = rng.uniform(1.8, 2.2, _N_SPARKS)
        self._sp_v = rng.uniform(0.85, 1.95, _N_SPARKS)

        self._s_rho = rng.uniform(0.94, 1.56, _N_SHARDS)
        self._s_inc = rng.uniform(-1.15, 1.15, _N_SHARDS)
        self._s_node = rng.uniform(0.0, 2.0 * math.pi, _N_SHARDS)
        self._s_ph = rng.uniform(0.0, 2.0 * math.pi, _N_SHARDS)
        self._s_sp = rng.uniform(0.28, 0.84, _N_SHARDS) * rng.choice([-1.0, 1.0], _N_SHARDS)
        self._s_sz = rng.uniform(0.032, 0.070, _N_SHARDS)
        self._s_tum = rng.uniform(0.9, 2.4, _N_SHARDS)
        self._tri = np.array([[1.0, -0.5, -0.5], [0.0, 0.82, -0.82], [0.0, 0.0, 0.0]])

        self._b_pick = rng.integers(0, 6, _N_BOLTS)
        self._b_jitter = np.zeros((_N_BOLTS, 9), dtype=float)
        self._bolt_accum = 0.0

        ang_w = np.linspace(0.0, 2.0 * math.pi, 52, endpoint=False)
        self._wave_ring = np.vstack([np.cos(ang_w), np.zeros(52), np.sin(ang_w)])
        self._waves: list[float] = []
        self._since_wave = 9.0
        self._amp_prev = 0.0

    def start_boot(self) -> None:
        """Restart the ~2.5-second holographic boot build-up sequence."""
        self._boot = 0.0

    def step(self, dt: float, speaking: bool, thinking: bool, muted: bool,
             motion: float = 1.0, amp: float = 0.0) -> None:
        """Advance all 3-D motion, particles, lightning, shockwaves, and boot."""
        dt = min(0.10, max(0.0, float(dt)))
        motion = max(0.0, float(motion))
        amp = max(0.0, min(1.0, float(amp)))
        self._muted = bool(muted)
        self._thinking = bool(thinking)
        self._speaking = bool(speaking)

        if motion <= 0.0:
            self._boot = 1.0
            self._glitch_off = 0.0
            return

        eff_dt = dt * motion
        self._boot = min(1.0, self._boot + eff_dt / _BOOT_DUR)
        rate = 0.10 if muted else (0.40 + (1.40 if thinking else 0.0) + (0.72 if speaking else 0.0))
        self.spin += eff_dt * rate
        self._t += eff_dt
        self._compass_deg = (self._compass_deg + eff_dt * (16.0 if thinking else 5.5)) % 360.0
        self._scan_deg = (self._scan_deg + eff_dt * (160.0 if thinking else 52.0)) % 360.0

        self._bolt_accum += eff_dt
        if self._bolt_accum >= (1.0 / _BOLT_HZ):
            self._bolt_accum %= (1.0 / _BOLT_HZ)
            self._b_jitter = self._rng.normal(0.0, 0.55, (_N_BOLTS, 9))
            self._b_jitter[:, 0] = 0.0
            self._b_jitter[:, -1] = 0.0

        self._glitch_timer = (self._glitch_timer + eff_dt) % _GLITCH_PERIOD
        if not muted and self._glitch_timer > (_GLITCH_PERIOD - _GLITCH_WINDOW):
            self._glitch_off = 4.0 if (self._glitch_timer * 25.0) % 2.0 < 1.0 else -3.5
            self._glitch_y = -0.35 + 0.70 * ((self._t * 0.37) % 1.0)
        else:
            self._glitch_off = 0.0

        self._d_th = (self._d_th + eff_dt * self._d_sp * (1.15 + 0.95 * amp)) % (2.0 * math.pi)
        self._sp_r += eff_dt * self._sp_v * (0.45 + 1.55 * amp)
        reset_mask = self._sp_r > 1.78
        if np.any(reset_mask) and amp > 0.32 and not muted:
            self._sp_r[reset_mask] = self._rng.uniform(0.18, 0.38, int(reset_mask.sum()))

        self._since_wave += eff_dt
        rising = amp > 0.45 and amp > self._amp_prev + 0.035
        if not muted and ((rising and self._since_wave > 0.24) or self._since_wave > 2.8):
            self._waves.append(0.0)
            self._waves = self._waves[-_MAX_WAVES:]
            self._since_wave = 0.0
        self._amp_prev = amp
        self._waves = [age + eff_dt for age in self._waves if age + eff_dt < 1.65]

        k_s = min(1.0, eff_dt * 6.0)
        self._tel_pwr += (96.4 + 3.4 * amp + 0.3 * math.sin(self._t * 1.4) - self._tel_pwr) * k_s
        self._tel_temp += (408.0 + 190.0 * amp + (55.0 if thinking else 0.0) - self._tel_temp) * k_s
        self._tel_load += ((82.0 if thinking else 24.0) + 18.0 * amp - self._tel_load) * k_s
        self._tel_sync = 42.0 if muted else (99.4 + 0.5 * math.sin(self._t * 0.9))

    def _proj(self, pts: np.ndarray, cx: float, cy: float, r: float,
              mat: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Project (3, N) points through the tilted perspective camera."""
        v = (self._view if mat is None else self._view @ mat) @ pts
        s = _CAM_D / np.maximum(1.0, _CAM_D - v[2])
        return cx + v[0] * s * r, cy - v[1] * s * r, v[2]

    @staticmethod
    def _layer(w: float, h: float, dpr: float, ox: float = 0.0, oy: float = 0.0) -> tuple[QPixmap, QPainter]:
        """Create a HiDPI transparent QPixmap and an antialiased QPainter."""
        pm = QPixmap(max(1, int(w * dpr)), max(1, int(h * dpr)))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)
        lp = QPainter(pm)
        lp.setRenderHint(QPainter.RenderHint.Antialiasing)
        lp.translate(-ox, -oy)
        return pm, lp

    def _build_cache(self, cx: float, cy: float, r: float, main: QColor,
                     white: QColor, glow: float, dpr: float) -> None:
        """Build cached pixmaps for halo, rotating compass, outer frame, and hex patch."""
        gl = max(0.0, min(1.5, glow))
        hs = r * 5.2
        self._hbox = QRectF(cx - hs * 0.5, cy - hs * 0.5, hs, hs)
        pm, p = self._layer(hs, hs, dpr, self._hbox.left(), self._hbox.top())
        g = QRadialGradient(cx, cy, hs * 0.5)
        g.setColorAt(0.00, _with_alpha(_mix(white, main, 0.30), 0.92 * gl))
        g.setColorAt(0.14, _with_alpha(_mix(white, main, 0.58), 0.62 * gl))
        g.setColorAt(0.32, _with_alpha(main, 0.30 * gl))
        g.setColorAt(0.58, _with_alpha(main, 0.09 * gl))
        g.setColorAt(1.00, _with_alpha(main, 0.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(cx, cy), hs * 0.5, hs * 0.5)
        p.end()
        self._halo_pm = pm

        self._build_ui_caches(cx, cy, r, main, dpr)

    def _build_ui_caches(self, cx: float, cy: float, r: float, main: QColor, dpr: float) -> None:
        """Build cached pixmaps for compass ring, corner frame, and hex mesh patch."""
        cs = r * 4.2
        self._csize = cs
        pm, p = self._layer(cs, cs, dpr, -cs * 0.5, -cs * 0.5)
        r_tick = r * 1.82
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_with_alpha(main, 0.22), 1.0))
        p.drawEllipse(QPointF(0.0, 0.0), r_tick, r_tick)
        p.setFont(self._font_small)
        for i in range(120):
            deg = i * 3
            a = math.radians(deg - 90.0)
            maj, med = (deg % 30 == 0), (deg % 15 == 0)
            r1 = r_tick + r * (0.075 if maj else (0.045 if med else 0.022))
            p.setPen(QPen(_with_alpha(main, 0.62 if maj else 0.28), 1.2 if maj else 0.9))
            p.drawLine(QLineF(math.cos(a) * r_tick, math.sin(a) * r_tick,
                              math.cos(a) * r1, math.sin(a) * r1))
            if maj and r > 52.0:
                tx, ty = math.cos(a) * (r_tick + r * 0.145), math.sin(a) * (r_tick + r * 0.145)
                p.setPen(QPen(_with_alpha(main, 0.54)))
                p.drawText(QRectF(tx - 14.0, ty - 7.0, 28.0, 14.0),
                           Qt.AlignmentFlag.AlignCenter, f"{deg:03d}")
        p.end()
        self._compass_pm = pm

        fs = r * 4.2
        self._fbox = QRectF(cx - fs * 0.5, cy - fs * 0.5, fs, fs)
        pm, p = self._layer(fs, fs, dpr, self._fbox.left(), self._fbox.top())
        fw, arm = r * 1.98, r * 0.22
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_with_alpha(main, 0.12), 1.0))
        p.drawRect(QRectF(cx - fw, cy - fw, fw * 2.0, fw * 2.0))
        p.setPen(QPen(_with_alpha(main, 0.52), 1.5))
        for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
            x0, y0 = cx + sx * fw, cy + sy * fw
            p.drawLine(QLineF(x0, y0, x0 - sx * arm, y0))
            p.drawLine(QLineF(x0, y0, x0, y0 - sy * arm))
        p.end()
        self._frame_pm = pm

        hsz = max(16.0, r * 0.72)
        self._hex_sz = hsz
        pm, p = self._layer(hsz, hsz, dpr, -hsz * 0.5, -hsz * 0.5)
        cell = r * 0.072
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_with_alpha(main, 0.42), 0.95))
        for gx in range(-1, 2):
            for gy in range(-1, 2):
                hx = gx * cell * 1.62
                hy = gy * cell * 1.42 + (cell * 0.71 if gx % 2 else 0.0)
                poly = QPolygonF([
                    QPointF(hx + math.cos(math.radians(k * 60)) * cell,
                            hy + math.sin(math.radians(k * 60)) * cell)
                    for k in range(6)
                ])
                p.drawPolygon(poly)
        p.end()
        self._hex_pm = pm

    @staticmethod
    def _draw_segs(p: QPainter, xs: np.ndarray, ys: np.ndarray, zs: np.ndarray,
                   ia: np.ndarray, ib: np.ndarray, col: QColor,
                   a_front: float, a_back: float, width: float,
                   part: str, zscale: float) -> None:
        """Batch-draw depth-cued 3-D edges in 3 alpha buckets."""
        zm = (zs[ia] + zs[ib]) * 0.5
        denom = max(1e-4, zscale)
        if part == "back":
            mask = zm < 0.0
            alpha = a_back * (0.32 + 0.68 * np.maximum(1.0 + zm / denom, 0.0))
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

    def _draw_halo(self, p: QPainter, cx: float, cy: float, r: float,
                   amp: float, b_fade: float) -> None:
        """Blit the cached soft bloom behind everything, pulsing with voice."""
        if self._halo_pm is None or b_fade <= 0.0:
            return
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        dim = 0.45 if self._muted else 1.0
        pulse = (0.76 + 0.14 * math.sin(self._t * 1.8) + 0.28 * amp) * b_fade * dim
        p.setOpacity(max(0.0, min(1.0, pulse)))
        p.drawPixmap(self._hbox.topLeft(), self._halo_pm)
        p.setOpacity(1.0)

    def _draw_beams(self, p: QPainter, cx: float, cy: float, r: float,
                    main: QColor, acc: QColor, hot: QColor,
                    amp: float, live: bool, b_scale: float) -> None:
        """Draw rotating volumetric god-ray wedges (shared radial fade) and thin lasers."""
        if b_scale <= 0.02:
            return
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        n_b = max(12, int(_N_BEAMS * self.quality))
        rot = self.spin * 0.24
        max_len = r * (1.88 * (0.76 + 0.54 * amp) * b_scale)
        dim = 0.35 if self._muted else 1.0

        rg = QRadialGradient(cx, cy, max(1.0, max_len))
        rg.setColorAt(0.00, _with_alpha(hot, (0.28 + 0.22 * amp) * dim))
        rg.setColorAt(0.35, _with_alpha(acc if live else main, (0.14 + 0.12 * amp) * dim))
        rg.setColorAt(1.00, _with_alpha(main, 0.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(rg))

        lasers: list[QLineF] = []
        for i in range(n_b):
            flicker = 0.68 + 0.32 * math.sin(self._t * 3.0 + float(self._beam_ph[i]))
            blen = r * float(self._beam_len[i]) * (0.72 + 0.56 * amp) * flicker * b_scale
            ang = float(self._beam_ang[i]) + rot * (1.0 if i % 2 == 0 else -0.65)
            w = float(self._beam_w[i]) * (1.0 + 0.45 * amp)
            ca, sa = math.cos(ang), math.sin(ang)
            nx, ny = -sa, ca
            tip = QPointF(cx + ca * r * 0.12, cy + sa * r * 0.12)
            ex, ey = cx + ca * blen, cy + sa * blen
            sp = blen * w
            p.setOpacity(max(0.0, min(1.0, flicker)))
            p.drawPolygon(QPolygonF([tip, QPointF(ex + nx * sp, ey + ny * sp),
                                     QPointF(ex - nx * sp, ey - ny * sp)]))
            if i % 3 == 0:
                lasers.append(QLineF(tip.x(), tip.y(), cx + ca * blen * 1.08, cy + sa * blen * 1.08))
        p.setOpacity(1.0)
        if lasers:
            pen = QPen(_with_alpha(hot, (0.26 + 0.34 * amp) * dim), 1.0)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawLines(lasers)

    def _draw_disc_half(self, p: QPainter, cx: float, cy: float, r: float,
                        acc: QColor, hot: QColor, amp: float,
                        b_scale: float, front: bool) -> None:
        """Draw either the far (z < 0) or near (z >= 0) half of the accretion disc."""
        n_d = int(_N_DISC * self.quality)
        if n_d < 24:
            return
        th = self._d_th[:n_d]
        rho = self._d_rho[:n_d] * max(0.1, b_scale)
        y = self._d_y[:n_d]
        pts = np.vstack([np.cos(th) * rho, y, np.sin(th) * rho])
        tail_ang = th - 0.075 * (1.0 + 0.85 * amp)
        tail = np.vstack([np.cos(tail_ang) * rho, y, np.sin(tail_ang) * rho])
        X, Y, Z = self._proj(pts, cx, cy, r, self._disc_mat)
        X2, Y2, _ = self._proj(tail, cx, cy, r, self._disc_mat)
        xs, ys, xs2, ys2, zs = X.tolist(), Y.tolist(), X2.tolist(), Y2.tolist(), Z.tolist()
        nr = ((1.64 - self._d_rho[:n_d]) / 1.0).tolist()
        dim = 0.45 if self._muted else 1.0
        for hot_b in (False, True):
            lines = [QLineF(xs[i], ys[i], xs2[i], ys2[i]) for i in range(n_d)
                     if (zs[i] >= 0.0) == front and (nr[i] > 0.55) == hot_b]
            if lines:
                al = (0.82 if hot_b else 0.46) * (1.0 if front else 0.50) * dim
                pen = QPen(_with_alpha(hot if hot_b else acc, al), 1.8 if hot_b else 1.3)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(pen)
                p.drawLines(lines)

    def _draw_back_geometry(self, p: QPainter, cx: float, cy: float, r: float,
                            main: QColor, acc: QColor, hot: QColor,
                            amp: float, live: bool, b_scale: float,
                            shells: list[tuple], shards: list[tuple]) -> None:
        """Draw far halves (z < 0) of accretion disc, nested 3-D solids, and shards."""
        if b_scale <= 0.02:
            return
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        self._draw_disc_half(p, cx, cy, r, acc, hot, amp, b_scale, front=False)
        wcol = acc if live else main
        for X, Y, Z, edges, alpha, _node, rad in shells:
            self._draw_segs(p, X, Y, Z, edges[0], edges[1], wcol, alpha, alpha * 0.45, 1.2, "back", rad)
        ia, ib = np.array([0, 1, 2]), np.array([1, 2, 0])
        for X, Y, Z in shards:
            if float(Z.mean()) < 0.0:
                self._draw_segs(p, X, Y, Z, ia, ib, acc, 0.72, 0.40, 1.0, "back", 1.6)

    def _draw_core(self, p: QPainter, cx: float, cy: float, r: float,
                   main: QColor, acc: QColor, hot: QColor, white: QColor,
                   amp: float, live: bool, b_scale: float) -> None:
        """Draw white-hot centre, bright inner disc, and counter-rotating arc triangles."""
        if b_scale <= 0.02:
            return
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        dim = 0.45 if self._muted else 1.0
        cr = r * (0.28 + 0.15 * amp) * b_scale
        g = QRadialGradient(cx, cy, cr * 2.0)
        g.setColorAt(0.00, _with_alpha(white, 1.0 * dim))
        g.setColorAt(0.24, _with_alpha(hot, 0.94 * dim))
        g.setColorAt(0.58, _with_alpha(main, 0.50 * dim))
        g.setColorAt(1.00, _with_alpha(main, 0.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(cx, cy), cr * 2.0, cr * 2.0)

        p.setBrush(QBrush(_with_alpha(white, 0.92 * dim)))
        p.drawEllipse(QPointF(cx, cy), cr * 0.42, cr * 0.42)

        tr_r = r * 0.37 * b_scale
        p.setPen(QPen(_with_alpha(acc if live else hot, 0.72 * dim), 1.0))
        p.setBrush(QBrush(_with_alpha(acc if live else main, 0.25 * dim)))
        for i in range(12):
            a = -self.spin * 0.92 + (i / 12.0) * 2.0 * math.pi
            ca, sa = math.cos(a), math.sin(a)
            nx, ny = -sa, ca
            p0 = QPointF(cx + ca * (tr_r + r * 0.046), cy + sa * (tr_r + r * 0.046))
            p1 = QPointF(cx + ca * tr_r + nx * r * 0.022, cy + sa * tr_r + ny * r * 0.022)
            p2 = QPointF(cx + ca * tr_r - nx * r * 0.022, cy + sa * tr_r - ny * r * 0.022)
            p.drawPolygon(QPolygonF([p0, p1, p2]))

    def _draw_bolts_and_waves(self, p: QPainter, cx: float, cy: float, r: float,
                              acc: QColor, hot: QColor, amp: float,
                              b_scale: float, outer_shell: tuple) -> None:
        """Draw jittered lightning arcs to the outer lattice and tilted shockwaves."""
        n_b = int(_N_BOLTS * self.quality)
        if n_b > 0 and b_scale > 0.15 and not self._muted:
            oX, oY, *_ = outer_shell
            if len(oX) > 0:
                s = np.linspace(0.0, 1.0, 9)
                env = np.sin(s * math.pi)
                amt = (0.028 + 0.135 * amp) * r
                segs: list[QLineF] = []
                for k in range(n_b):
                    j = int(self._b_pick[k]) % len(oX)
                    dx, dy = float(oX[j]) - cx, float(oY[j]) - cy
                    ln = math.hypot(dx, dy) or 1.0
                    nx, ny = -dy / ln, dx / ln
                    off = self._b_jitter[k] * env * amt
                    px, py = (cx + dx * s + nx * off).tolist(), (cy + dy * s + ny * off).tolist()
                    for i in range(8):
                        segs.append(QLineF(px[i], py[i], px[i + 1], py[i + 1]))
                for col_b, al_b, wid_b in ((acc, 0.22 + 0.26 * amp, 3.2), (hot, 0.50 + 0.45 * amp, 1.15)):
                    pen = QPen(_with_alpha(col_b, al_b), wid_b)
                    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                    p.setPen(pen)
                    p.drawLines(segs)

        n_w = self._wave_ring.shape[1]
        ia_w, ib_w = np.arange(n_w), (np.arange(n_w) + 1) % n_w
        w_mat = _rx(math.radians(68.0))
        for age in self._waves:
            u = age / 1.65
            rad = 0.65 + 1.25 * (1.0 - (1.0 - u) ** 2)
            X, Y, Z = self._proj(self._wave_ring * rad, cx, cy, r, w_mat)
            xs, ys, zs = np.asarray(X), np.asarray(Y), np.asarray(Z)
            fade = (1.0 - u) ** 1.5
            self._draw_segs(p, xs, ys, zs, ia_w, ib_w, acc, 0.72 * fade, 0.35 * fade, 1.5, "back", 1.9)
            self._draw_segs(p, xs, ys, zs, ia_w, ib_w, acc, 0.72 * fade, 0.35 * fade, 1.5, "front", 1.9)

    def _draw_front_geometry(self, p: QPainter, cx: float, cy: float, r: float,
                             main: QColor, acc: QColor, hot: QColor,
                             amp: float, live: bool, b_scale: float,
                             shells: list[tuple], shards: list[tuple]) -> None:
        """Draw lightning, near 3-D solids with glowing nodes, near shards, and shockwaves."""
        if b_scale <= 0.02:
            return
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        self._draw_bolts_and_waves(p, cx, cy, r, acc, hot, amp, b_scale, shells[2])
        wcol = acc if live else main
        for X, Y, Z, edges, alpha, node, rad in shells:
            self._draw_segs(p, X, Y, Z, edges[0], edges[1], wcol, alpha, alpha * 0.45, 1.45, "front", rad)
            nr = max(1.3, r * node)
            xl, yl, zl = X.tolist(), Y.tolist(), Z.tolist()
            p.setPen(Qt.PenStyle.NoPen)
            for want_front, al in ((False, 0.26), (True, 0.90)):
                p.setBrush(QBrush(_with_alpha(hot, al)))
                for i in range(len(xl)):
                    if (zl[i] >= 0.0) == want_front:
                        p.drawEllipse(QPointF(xl[i], yl[i]), nr, nr)
        ia, ib = np.array([0, 1, 2]), np.array([1, 2, 0])
        for X, Y, Z in shards:
            if float(Z.mean()) >= 0.0:
                self._draw_segs(p, X, Y, Z, ia, ib, acc, 0.88, 0.48, 1.15, "front", 1.6)

    def _draw_particles(self, p: QPainter, cx: float, cy: float, r: float,
                        main: QColor, acc: QColor, hot: QColor,
                        amp: float, b_scale: float) -> None:
        """Draw near half of accretion vortex plus outward peak-triggered sparks."""
        if b_scale <= 0.02:
            return
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        self._draw_disc_half(p, cx, cy, r, acc, hot, amp, b_scale, front=True)

        n_sp = int(_N_SPARKS * self.quality)
        active = self._sp_r[:n_sp] < 1.74
        if not np.any(active):
            return
        dirs = self._sp_dir[:, :n_sp][:, active]
        rr = self._sp_r[:n_sp][active]
        p_head = dirs * rr
        p_tail = dirs * np.maximum(0.14, rr - (0.10 + 0.14 * amp))
        X, Y, _ = self._proj(p_head, cx, cy, r)
        X2, Y2, _ = self._proj(p_tail, cx, cy, r)
        lines = [QLineF(float(X[i]), float(Y[i]), float(X2[i]), float(Y2[i])) for i in range(len(X))]
        pen = QPen(_with_alpha(hot, 0.55 + 0.35 * amp), 1.4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLines(lines)

    def _draw_ui_rings(self, p: QPainter, cx: float, cy: float, r: float,
                       main: QColor, acc: QColor, white: QColor,
                       amp: float, live: bool, b_arc: float) -> None:
        """Draw cached rotating compass, shimmering hex patches, frame, and segmented HUD arcs."""
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        if b_arc <= 0.02:
            return

        if self._frame_pm is not None:
            p.setOpacity(min(1.0, b_arc))
            p.drawPixmap(self._fbox.topLeft(), self._frame_pm)
        if self._compass_pm is not None:
            p.save()
            p.translate(cx, cy)
            p.rotate(self._compass_deg)
            p.setOpacity(min(1.0, b_arc))
            p.drawPixmap(QPointF(-self._csize * 0.5, -self._csize * 0.5), self._compass_pm)
            p.restore()
        if self._hex_pm is not None and self.quality >= 0.55:
            for ox, oy, ph in ((-1.46, -1.32, 0.0), (1.46, 1.32, 2.1), (-1.42, 1.34, 4.2)):
                sh = (0.18 + 0.38 * (0.5 + 0.5 * math.sin(self._t * 1.6 + ph))) * b_arc
                p.setOpacity(max(0.0, min(1.0, sh)))
                p.drawPixmap(QPointF(cx + ox * r - self._hex_sz * 0.5, cy + oy * r - self._hex_sz * 0.5),
                             self._hex_pm)
        p.setOpacity(1.0)

        p.setBrush(Qt.BrushStyle.NoBrush)
        if self.quality >= 0.55 and not self._muted:
            r_ca = r * 1.66
            for dx, dr, db in ((-1.6, 52, -40), (1.6, -40, 52)):
                p.setPen(QPen(_chroma_tint(main, dr, db, 0.22 * b_arc), 1.3))
                p.drawEllipse(QPointF(cx + dx, cy), r_ca, r_ca)

        base = (self.spin * 36.0) % 360.0
        specs = (
            (1.66, 2.3, 4, 52.0, 1.0, acc if live else main, 0.84),
            (1.52, 1.4, 6, 32.0, -1.4, main, 0.58),
            (1.36, 1.9, 3, 74.0, 0.85, acc if live else main, 0.66),
            (1.22, 1.1, 8, 22.0, -1.9, main, 0.44),
        )
        for idx, (rk, wid, count, span, spd, col, al) in enumerate(specs):
            rr = r * rk
            box = QRectF(cx - rr, cy - rr, rr * 2.0, rr * 2.0)
            pen = QPen(_with_alpha(col, al * b_arc), wid)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            p.setPen(pen)
            step_deg = 360.0 / count
            for k in range(count):
                p.drawArc(box, int((base * spd + k * step_deg) * 16), int(span * b_arc * 16))
            if self._glitch_off != 0.0 and idx in (0, 2):
                p.save()
                gy = cy + self._glitch_y * r
                p.setClipRect(QRectF(cx - rr - 10.0, gy - r * 0.14, rr * 2.0 + 20.0, r * 0.28))
                p.translate(self._glitch_off, 0.0)
                p.setPen(QPen(_with_alpha(white, 0.48 * b_arc), wid))
                for k in range(count):
                    p.drawArc(box, int((base * spd + k * step_deg) * 16), int(span * b_arc * 16))
                p.restore()

    def _draw_scan(self, p: QPainter, cx: float, cy: float, r: float,
                   main: QColor, acc: QColor, b_arc: float) -> None:
        """Draw sweeping radar/scan beam with fading conical trail."""
        if b_arc <= 0.25 or self._muted:
            return
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        sr = r * 1.64
        col = acc if self._thinking else main
        cg = QConicalGradient(cx, cy, -self._scan_deg)
        cg.setColorAt(0.00, _with_alpha(col, (0.26 if self._thinking else 0.18) * b_arc))
        cg.setColorAt(0.12, _with_alpha(col, 0.0))
        cg.setColorAt(1.00, _with_alpha(col, 0.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(cg))
        p.drawEllipse(QPointF(cx, cy), sr, sr)

        a_rad = math.radians(self._scan_deg)
        p.setPen(QPen(_with_alpha(col, 0.58 * b_arc), 1.25))
        p.drawLine(QLineF(cx, cy, cx + math.cos(a_rad) * sr, cy + math.sin(a_rad) * sr))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

    def _draw_callouts(self, p: QPainter, cx: float, cy: float, r: float,
                       main: QColor, acc: QColor, white: QColor,
                       amp: float, b_text: float) -> None:
        """Draw 5 leader-line telemetry callouts with bracket corners and boot typing."""
        if b_text <= 0.02 or r < 62.0:
            return
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        p.setFont(self._font_hud)
        link_txt = "STANDBY" if self._muted else ("SCAN" if self._thinking else "ACTIVE")
        items = (
            (-144.0, -1, f"PWR {self._tel_pwr:4.1f}%"),
            (144.0, -1, f"CORE TEMP {self._tel_temp:3.0f}K"),
            (-36.0, 1, f"SYNC {self._tel_sync:4.1f}%"),
            (36.0, 1, f"NEURAL LOAD {self._tel_load:2.0f}%"),
            (-168.0, -1, f"LINK {link_txt}"),
        )
        for deg, side, label in items:
            a = math.radians(deg)
            ax, ay = cx + math.cos(a) * r * 1.66, cy + math.sin(a) * r * 1.66
            ex = ax + side * r * 0.20
            ey = ay + (-r * 0.12 if math.sin(a) < 0.0 else r * 0.12)
            tx = ex + side * r * 0.42

            p.setPen(QPen(_with_alpha(main, (0.58 + 0.25 * amp) * b_text), 1.1))
            p.drawLine(QLineF(ax, ay, ex, ey))
            p.drawLine(QLineF(ex, ey, tx, ey))

            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(_with_alpha(acc, 0.92 * b_text)))
            p.drawEllipse(QPointF(ax, ay), 2.3, 2.3)

            shown = label[:max(1, int(len(label) * b_text))]
            p.setPen(QPen(_with_alpha(white, (0.85 + 0.15 * amp) * b_text)))
            align = Qt.AlignmentFlag.AlignLeft if side > 0 else Qt.AlignmentFlag.AlignRight
            p.drawText(QRectF(min(ex, tx), ey - 15.0, abs(tx - ex), 13.0),
                       align | Qt.AlignmentFlag.AlignVCenter, shown)

            p.setPen(QPen(_with_alpha(acc, 0.60 * b_text), 1.1))
            p.drawLine(QLineF(tx, ey, tx, ey - 6.0))
            p.drawLine(QLineF(tx, ey - 6.0, tx - side * 5.0, ey - 6.0))

    def _draw_flare(self, p: QPainter, cx: float, cy: float, r: float,
                    acc: QColor, hot: QColor, white: QColor,
                    amp: float, b_scale: float) -> None:
        """Draw anamorphic horizontal/vertical streaks and diagonal lens-flare ghosts."""
        if b_scale <= 0.15:
            return
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        dim = 0.40 if self._muted else 1.0
        sl = r * (1.92 + 1.15 * amp) * b_scale
        lg = QLinearGradient(cx - sl, cy, cx + sl, cy)
        lg.setColorAt(0.0, _with_alpha(acc, 0.0))
        lg.setColorAt(0.5, _with_alpha(hot, 0.84 * dim))
        lg.setColorAt(1.0, _with_alpha(acc, 0.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(lg))
        p.drawEllipse(QPointF(cx, cy), sl, r * 0.026)

        vl = r * (0.72 + 0.48 * amp) * b_scale
        vg = QLinearGradient(cx, cy - vl, cx, cy + vl)
        vg.setColorAt(0.0, _with_alpha(acc, 0.0))
        vg.setColorAt(0.5, _with_alpha(hot, 0.52 * dim))
        vg.setColorAt(1.0, _with_alpha(acc, 0.0))
        p.setBrush(QBrush(vg))
        p.drawEllipse(QPointF(cx, cy), r * 0.016, vl)

        if self.quality >= 0.50:
            for dist_k, rad_k, al in ((-0.52, 0.052, 0.16), (-0.98, 0.088, 0.10),
                                      (0.60, 0.046, 0.15), (1.14, 0.092, 0.08)):
                gx, gy = cx + r * dist_k * 0.88, cy + r * dist_k * 0.26
                col_g = white if rad_k < 0.055 else acc
                p.setBrush(QBrush(_with_alpha(col_g, al * (0.75 + 0.55 * amp) * dim)))
                p.drawEllipse(QPointF(gx, gy), r * rad_k, r * rad_k)

    def _draw_boot(self, p: QPainter, cx: float, cy: float, r: float,
                   acc: QColor, white: QColor) -> None:
        """Draw smooth expanding flash pulse at the finale of the 2.5 s boot sequence."""
        if self._boot <= 0.76 or self._boot >= 1.0:
            return
        u = (self._boot - 0.76) / 0.24
        fade = math.sin(u * math.pi) * 0.46
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        p.setBrush(Qt.BrushStyle.NoBrush)
        rad = r * (0.42 + 1.50 * u)
        p.setPen(QPen(_with_alpha(white, fade), 2.2))
        p.drawEllipse(QPointF(cx, cy), rad, rad)
        p.setPen(QPen(_with_alpha(acc, fade * 0.72), 1.2))
        p.drawEllipse(QPointF(cx, cy), rad * 0.82, rad * 0.82)

    def _build_shells(self, cx: float, cy: float, r: float,
                      amp: float, b_scale: float) -> list[tuple]:
        """Rotate and project the 3 nested wireframe solids."""
        shells = []
        sc = max(0.05, b_scale) * (1.0 + 0.045 * amp)
        for k, ((rad, (ax, ay, az), alpha, node), (verts, edges)) in enumerate(
            zip(self._SHELLS, self._geo)
        ):
            mat = _rz(az * self.spin) @ _ry(ay * self.spin) @ _rx(ax * self.spin + k * 0.65)
            X, Y, Z = self._proj(verts * (rad * sc), cx, cy, r, mat)
            shells.append((np.asarray(X), np.asarray(Y), np.asarray(Z), edges, alpha, node, rad))
        return shells

    def _build_shards(self, cx: float, cy: float, r: float, b_scale: float) -> list[tuple]:
        """Rotate and project orbiting triangular shards."""
        n_s = int(_N_SHARDS * self.quality)
        shards = []
        sc = max(0.05, b_scale)
        for i in range(n_s):
            a = float(self._s_ph[i]) + self.spin * float(self._s_sp[i]) * 1.55
            rho = float(self._s_rho[i]) * sc
            c = np.array([[math.cos(a) * rho], [0.0], [math.sin(a) * rho]])
            om = _ry(float(self._s_node[i])) @ _rx(float(self._s_inc[i]))
            tm = _ry(self.spin * float(self._s_tum[i])) @ _rz(self.spin * float(self._s_tum[i]) * 0.7)
            tri = (om @ c) + om @ (tm @ (self._tri * float(self._s_sz[i]) * sc))
            X, Y, Z = self._proj(tri, cx, cy, r)
            shards.append((np.asarray(X), np.asarray(Y), np.asarray(Z)))
        return shards

    def paint(self, p: QPainter, cx: float, cy: float, r: float,
              main: QColor, acc: QColor, white: QColor,
              amp: float, live: bool, glow: float = 1.0) -> None:
        """Render the complete Stark Hologram frame onto `p` and update quality."""
        if r <= 1.0:
            return
        t0 = time.perf_counter()
        amp = max(0.0, min(1.0, float(amp)))
        glow = max(0.0, min(1.5, float(glow)))

        c_main = _desaturate(main, 0.55) if self._muted else main
        c_acc = _desaturate(acc, 0.55) if self._muted else acc
        hot = _mix(c_main, white, 0.84)

        dev = p.device()
        dpr = float(dev.devicePixelRatioF()) if dev is not None else 1.0
        key = (round(cx), round(cy), round(r, 1), c_main.rgba(), dpr, round(glow, 2))
        if key != self._key or self._halo_pm is None:
            self._build_cache(cx, cy, r, c_main, white, glow, dpr)
            self._key = key

        b = self._boot
        b_halo = min(1.0, b / 0.28)
        b_arc = max(0.0, min(1.0, (b - 0.14) / 0.44))
        b_geom = max(0.0, min(1.0, (b - 0.24) / 0.44))
        b_text = max(0.0, min(1.0, (b - 0.54) / 0.34))

        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        shells = self._build_shells(cx, cy, r, amp, b_geom)
        shards = self._build_shards(cx, cy, r, b_geom)

        self._draw_halo(p, cx, cy, r, amp, b_halo)
        self._draw_beams(p, cx, cy, r, c_main, c_acc, hot, amp, live, b_geom)
        self._draw_back_geometry(p, cx, cy, r, c_main, c_acc, hot, amp, live, b_geom, shells, shards)
        self._draw_core(p, cx, cy, r, c_main, c_acc, hot, white, amp, live, b_geom)
        self._draw_front_geometry(p, cx, cy, r, c_main, c_acc, hot, amp, live, b_geom, shells, shards)
        self._draw_particles(p, cx, cy, r, c_main, c_acc, hot, amp, b_geom)
        self._draw_ui_rings(p, cx, cy, r, c_main, c_acc, white, amp, live, b_arc)
        self._draw_scan(p, cx, cy, r, c_main, c_acc, b_arc)
        self._draw_callouts(p, cx, cy, r, c_main, c_acc, white, amp, b_text)
        self._draw_flare(p, cx, cy, r, c_acc, hot, white, amp, b_geom)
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
