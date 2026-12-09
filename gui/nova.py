"""gui/nova.py — the VFX core: a white-hot star held inside turning 3-D geometry.

The look is the one from the big-screen "artificial mind wakes up" scenes: a
blinding core, nested wireframe solids turning against each other, shards of
debris on tilted orbits, lightning leaping from the core to the outer lattice,
an accretion disc of streaking particles, shockwaves rolling out on every
beat of the voice and a lens-flare streak across the middle. All of it is real
3-D: every point is rotated, projected through a camera and depth-cued, so the
solids pass in front of and behind the core.

Light on purpose (i3 / 8 GB / no GPU)
-------------------------------------
Same software QPainter as gui/sun.py and gui/reactor.py — no OpenGL, no new
dependency. The halo and the tick ring are painted once and blitted. Everything
else is a few hundred line segments per frame, drawn in batches. Glow comes
from additive blending (CompositionMode_Plus), not from blur. A quality
governor times each paint and thins particles, shards and lightning on a slow
machine, then adds them back when there is room.

Colours come in as arguments, so the accent picker retints it.
"""
from __future__ import annotations

import math
import time

import numpy as np
from PyQt6.QtCore import QLineF, QPointF, QRectF, Qt
from PyQt6.QtGui import (QBrush, QColor, QLinearGradient, QPainter, QPen, QPixmap,
                         QRadialGradient)

from gui.reactor import _rx, _ry, _rz

_PITCH = math.radians(16.0)
_CAM_D = 8.0
_PHI = (1.0 + 5.0 ** 0.5) / 2.0
_N_DISC = 150
_N_SHARD = 32
_N_BOLT = 10


def _with_alpha(col: QColor, a: float) -> QColor:
    c = QColor(col)
    c.setAlphaF(max(0.0, min(1.0, a)))
    return c


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(int(a.red() + (b.red() - a.red()) * t),
                  int(a.green() + (b.green() - a.green()) * t),
                  int(a.blue() + (b.blue() - a.blue()) * t))


def _solid(verts):
    """Unit-radius vertices (3, N) and the edge list of a regular solid: an edge
    is any pair of vertices at the shortest distance."""
    v = np.array(verts, dtype=float).T
    v /= np.linalg.norm(v, axis=0)
    d = np.linalg.norm(v[:, :, None] - v[:, None, :], axis=0)
    d[d < 1e-9] = 9.0
    lo = d.min()
    ii, jj = np.where(np.triu(d < lo * 1.02))
    return v, np.array([ii, jj])


def _icosa():
    out = []
    for a in (-1, 1):
        for b in (-_PHI, _PHI):
            out += [(0, a, b), (a, b, 0), (b, 0, a)]
    return out


def _dodeca():
    out = [(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
    ip = 1.0 / _PHI
    for a in (-1, 1):
        for b in (-1, 1):
            out += [(0, a * ip, b * _PHI), (a * ip, b * _PHI, 0), (a * _PHI, 0, b * ip)]
    return out


def _octa():
    return [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)]


class NovaCore:
    """State + renderer. `step()` advances it, `paint()` draws a frame."""

    TOP = 1.95
    BOTTOM = 1.95
    REACH = 1.9

    # radius (core radii), spin rates about x/y/z, line alpha, node size
    _SHELLS = (
        (0.50, (0.55, 0.85, 0.20), 0.95, 0.030),
        (0.78, (-0.40, 0.55, 0.30), 0.80, 0.026),
        (1.02, (0.30, -0.70, 0.50), 0.65, 0.022),
        (1.40, (0.18, -0.25, 0.10), 0.50, 0.032),
    )

    def __init__(self):
        rng = np.random.default_rng(2015)
        self._geo = [_solid(_icosa()), _solid(_dodeca()), _solid(_octa()), _solid(_icosa())]
        # accretion disc
        self._d_rho = rng.uniform(0.75, 1.80, _N_DISC)
        self._d_th = rng.uniform(0.0, 2 * math.pi, _N_DISC)
        self._d_y = rng.normal(0.0, 0.025, _N_DISC)
        self._d_sp = 0.9 / self._d_rho ** 1.5
        # shards
        self._s_rho = rng.uniform(1.08, 1.78, _N_SHARD)
        self._s_inc = rng.uniform(-1.2, 1.2, _N_SHARD)
        self._s_node = rng.uniform(0.0, 2 * math.pi, _N_SHARD)
        self._s_ph = rng.uniform(0.0, 2 * math.pi, _N_SHARD)
        self._s_sp = rng.uniform(0.25, 0.8, _N_SHARD) * rng.choice([-1, 1], _N_SHARD)
        self._s_sz = rng.uniform(0.035, 0.085, _N_SHARD)
        self._s_tum = rng.uniform(0.8, 2.4, _N_SHARD)
        self._tri = np.array([[1.0, -0.5, -0.5], [0.0, 0.8, -0.8], [0.0, 0.0, 0.0]])
        # lightning
        self._b_pick = rng.integers(0, 12, _N_BOLT)
        self._b_seed = rng.uniform(0, 100, _N_BOLT)
        self._ring = np.vstack([np.cos(np.linspace(0, 2 * math.pi, 56, endpoint=False)),
                                np.zeros(56),
                                np.sin(np.linspace(0, 2 * math.pi, 56, endpoint=False))])
        self._waves: list[float] = []
        self._since_wave = 9.0
        self._amp_prev = 0.0
        self.spin = 0.0
        self._t = 0.0
        self._view = _rx(_PITCH)
        self.quality = 1.0
        self._ema = 0.008
        self._frames = 0
        self._key = None
        self._halo = None
        self._ticks = None
        self._hbox = QRectF()

    # ── motion ────────────────────────────────────────────────────────────────
    def step(self, dt: float, speaking: bool, thinking: bool, muted: bool,
             motion: float = 1.0, amp: float = 0.0) -> None:
        dt = min(0.10, max(0.0, dt)) * max(0.0, motion)
        rate = 0.12 if muted else 0.40 + (1.2 if thinking else 0.0) + (0.7 if speaking else 0.0)
        self.spin += dt * rate
        self._t += dt
        # shockwaves ride the beat of the voice, with a faint heartbeat when idle
        self._since_wave += dt
        rising = amp > 0.5 and amp > self._amp_prev + 0.04
        if not muted and ((rising and self._since_wave > 0.22) or self._since_wave > 2.6):
            self._waves.append(0.0)
            self._waves = self._waves[-4:]
            self._since_wave = 0.0
        self._amp_prev = amp
        self._waves = [a + dt for a in self._waves if a + dt < 1.7]

    # ── projection ────────────────────────────────────────────────────────────
    def _proj(self, pts, cx, cy, r, mat=None):
        v = (self._view if mat is None else self._view @ mat) @ pts
        s = _CAM_D / (_CAM_D - v[2])
        return cx + v[0] * s * r, cy - v[1] * s * r, v[2]

    @staticmethod
    def _layer(box: QRectF, dpr: float):
        pm = QPixmap(max(1, int(box.width() * dpr)), max(1, int(box.height() * dpr)))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)
        lp = QPainter(pm)
        lp.setRenderHint(QPainter.RenderHint.Antialiasing)
        lp.translate(-box.left(), -box.top())
        return pm, lp

    def _build(self, cx, cy, r, main, glow, dpr) -> None:
        white = QColor(255, 255, 255)
        gl = max(0.0, min(1.4, glow))
        hs = r * 5.0
        self._hbox = QRectF(cx - hs / 2, cy - hs / 2, hs, hs)
        pm, p = self._layer(self._hbox, dpr)
        g = QRadialGradient(cx, cy, hs / 2)
        g.setColorAt(0.00, _with_alpha(_mix(white, main, 0.35), 0.95 * gl))
        g.setColorAt(0.10, _with_alpha(_mix(white, main, 0.6), 0.70 * gl))
        g.setColorAt(0.26, _with_alpha(main, 0.38 * gl))
        g.setColorAt(0.48, _with_alpha(main, 0.12 * gl))
        g.setColorAt(0.75, _with_alpha(main, 0.035 * gl))
        g.setColorAt(1.00, _with_alpha(main, 0.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(cx, cy), hs / 2, hs / 2)
        p.end()
        self._halo = pm

        pm, p = self._layer(self._hbox, dpr)
        rr = r * 1.93
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_with_alpha(main, 0.22), 1.0))
        p.drawEllipse(QPointF(cx, cy), rr, rr)
        for i in range(96):
            a = i * math.pi / 48
            lg = i % 8 == 0
            r0 = rr + r * 0.03
            r1 = r0 + r * (0.075 if lg else 0.035)
            p.setPen(QPen(_with_alpha(main, 0.6 if lg else 0.28), 1.3 if lg else 1.0))
            p.drawLine(QLineF(cx + math.cos(a) * r0, cy + math.sin(a) * r0,
                              cx + math.cos(a) * r1, cy + math.sin(a) * r1))
        p.end()
        self._ticks = pm

    # ── batched, depth-cued segments ──────────────────────────────────────────
    @staticmethod
    def _draw_segs(p, xs, ys, zs, ia, ib, col, a_front, a_back, width, part, zscale):
        """Draw edges (ia[k], ib[k]) of one projected point set, either the half
        behind the depth plane or the half in front, in three alpha buckets."""
        zm = (zs[ia] + zs[ib]) * 0.5
        if part == "back":
            mask = zm < 0
            alpha = a_back * (0.35 + 0.65 * np.maximum(1.0 + zm / zscale, 0.0))
        else:
            mask = zm >= 0
            alpha = a_front * (0.55 + 0.45 * np.minimum(zm / zscale, 1.0))
        idx = np.flatnonzero(mask)
        if idx.size == 0:
            return
        av = alpha[idx]
        top = float(av.max())
        lv = np.minimum((av * (2.999 / max(1e-6, top))).astype(np.int8), 2).tolist()
        x0, y0 = xs[ia[idx]].tolist(), ys[ia[idx]].tolist()
        x1, y1 = xs[ib[idx]].tolist(), ys[ib[idx]].tolist()
        buckets = ([], [], [])
        for i, k in enumerate(lv):
            buckets[k].append(QLineF(x0[i], y0[i], x1[i], y1[i]))
        for k, lines in enumerate(buckets):
            if lines:
                pen = QPen(_with_alpha(col, top * (0.45 + 0.275 * k)), width)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(pen)
                p.drawLines(lines)

    # ── frame ─────────────────────────────────────────────────────────────────
    def paint(self, p: QPainter, cx: float, cy: float, r: float, main: QColor, acc: QColor,
              white: QColor, amp: float, live: bool, glow: float = 1.0) -> None:
        t0 = time.perf_counter()
        amp = max(0.0, min(1.0, amp))
        spin, tm, q = self.spin, self._t, self.quality
        dev = p.device()
        dpr = float(dev.devicePixelRatioF()) if dev is not None else 1.0
        key = (round(cx), round(cy), round(r, 1), main.rgba(), dpr, round(glow, 2))
        if key != self._key or self._halo is None:
            self._build(cx, cy, r, main, glow, dpr)
            self._key = key
        hot = _mix(main, QColor(255, 255, 255), 0.82)
        Plus = QPainter.CompositionMode.CompositionMode_Plus
        Over = QPainter.CompositionMode.CompositionMode_SourceOver

        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        # 1. halo, breathing; the tick ring over it
        p.setCompositionMode(Plus)
        p.setOpacity(max(0.0, min(1.0, 0.78 + 0.14 * math.sin(tm * 1.9) + 0.30 * amp)))
        p.drawPixmap(self._hbox.topLeft(), self._halo)
        p.setOpacity(1.0)
        p.setCompositionMode(Over)
        p.drawPixmap(self._hbox.topLeft(), self._ticks)

        # 2. accretion disc — streaking particles, far half first
        n_d = int(_N_DISC * q)
        if n_d >= 20:
            th = self._d_th[:n_d] + spin * self._d_sp[:n_d] * 2.2
            rho = self._d_rho[:n_d]
            pts = np.vstack([np.cos(th) * rho, self._d_y[:n_d], np.sin(th) * rho])
            tail = np.vstack([np.cos(th - 0.07 * (1.0 + 0.8 * amp)) * rho, self._d_y[:n_d],
                              np.sin(th - 0.07 * (1.0 + 0.8 * amp)) * rho])
            dm = _rz(0.38) @ _rx(math.radians(71))
            X, Y, Z = self._proj(pts, cx, cy, r, dm)
            X2, Y2, _ = self._proj(tail, cx, cy, r, dm)
            near = (1.8 - rho) / 1.05            # inner particles burn hotter
            disc = (X.tolist(), Y.tolist(), X2.tolist(), Y2.tolist(), Z.tolist(), near.tolist())
        else:
            disc = None

        def draw_disc(front: bool):
            if disc is None:
                return
            xs, ys, xs2, ys2, zs, nr = disc
            for hotb in (False, True):
                lines = [QLineF(xs[i], ys[i], xs2[i], ys2[i]) for i in range(len(xs))
                         if (zs[i] >= 0) == front and (nr[i] > 0.55) == hotb]
                if lines:
                    a = (0.85 if hotb else 0.5) * (1.0 if front else 0.55)
                    pen = QPen(_with_alpha(hot if hotb else acc, a), 1.9 if hotb else 1.4)
                    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                    p.setPen(pen)
                    p.drawLines(lines)

        p.setCompositionMode(Plus)
        draw_disc(False)

        # 3. the nested solids: build, then far halves
        shells = []
        for k, ((rad, (ax, ay, az), a, node), (verts, edges)) in enumerate(zip(self._SHELLS, self._geo)):
            mat = _rz(az * spin) @ _ry(ay * spin) @ _rx(ax * spin + k * 0.7)
            X, Y, Z = self._proj(verts * rad * (1.0 + 0.04 * amp), cx, cy, r, mat)
            shells.append((np.asarray(X), np.asarray(Y), np.asarray(Z), edges, a, node, rad))
        wcol = acc if live else main
        for X, Y, Z, edges, a, node, rad in shells:
            self._draw_segs(p, X, Y, Z, edges[0], edges[1], wcol, a, a * 0.5, 1.3, "back", rad)

        # shards, far ones first
        shards = []
        n_s = int(_N_SHARD * q)
        for i in range(n_s):
            a_ = self._s_ph[i] + spin * self._s_sp[i] * 1.6
            c = np.array([[math.cos(a_) * self._s_rho[i]], [0.0], [math.sin(a_) * self._s_rho[i]]])
            om = _ry(self._s_node[i]) @ _rx(self._s_inc[i])
            tm_ = _ry(spin * self._s_tum[i]) @ _rz(spin * self._s_tum[i] * 0.7)
            tri = (om @ c) + om @ (tm_ @ (self._tri * self._s_sz[i]))
            X, Y, Z = self._proj(tri, cx, cy, r)
            shards.append((np.asarray(X), np.asarray(Y), np.asarray(Z)))
        ia, ib = np.array([0, 1, 2]), np.array([1, 2, 0])
        for X, Y, Z in shards:
            if float(Z.mean()) < 0:
                self._draw_segs(p, X, Y, Z, ia, ib, acc, 0.8, 0.5, 1.1, "back", 1.8)

        # 4. the core: additive, white-hot, thumping with the voice
        cr = r * (0.34 + 0.16 * amp)
        g = QRadialGradient(cx, cy, cr * 1.9)
        g.setColorAt(0.0, _with_alpha(QColor(255, 255, 255), 1.0))
        g.setColorAt(0.22, _with_alpha(hot, 0.95))
        g.setColorAt(0.55, _with_alpha(main, 0.55))
        g.setColorAt(1.0, _with_alpha(main, 0.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(cx, cy), cr * 1.9, cr * 1.9)

        # 5. lightning from the core out to the outer lattice
        n_b = int(_N_BOLT * q)
        if n_b:
            oX, oY, oZ, *_ = shells[3]
            env = np.sin(np.linspace(0.0, math.pi, 9))
            amt = (0.03 + 0.14 * amp) * r
            glow_l, bright_l = [], []
            for k in range(n_b):
                j = int(self._b_pick[k]) % len(oX)
                tx, ty = float(oX[j]), float(oY[j])
                s = np.linspace(0.0, 1.0, 9)
                dx, dy = tx - cx, ty - cy
                ln = math.hypot(dx, dy) or 1.0
                nx, ny = -dy / ln, dx / ln
                ph = tm * 11.0 + self._b_seed[k] * 3.0
                off = (np.sin(s * 13.0 + ph) + 0.6 * np.sin(s * 29.0 - ph * 1.7)) * env * amt
                px = (cx + dx * s + nx * off).tolist()
                py = (cy + dy * s + ny * off).tolist()
                for i in range(8):
                    ln_ = QLineF(px[i], py[i], px[i + 1], py[i + 1])
                    glow_l.append(ln_)
                    bright_l.append(ln_)
            pen = QPen(_with_alpha(acc, 0.20 + 0.25 * amp), 3.4)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawLines(glow_l)
            pen = QPen(_with_alpha(hot, 0.45 + 0.45 * amp), 1.2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawLines(bright_l)

        # 6. near halves of the solids, with glowing nodes on the vertices
        for X, Y, Z, edges, a, node, rad in shells:
            self._draw_segs(p, X, Y, Z, edges[0], edges[1], wcol, a, a * 0.5, 1.5, "front", rad)
            nr = max(1.4, r * node)
            xl, yl, zl = X.tolist(), Y.tolist(), Z.tolist()
            for want, al in ((False, 0.30), (True, 0.95)):
                p.setBrush(QBrush(_with_alpha(hot, al)))
                p.setPen(Qt.PenStyle.NoPen)
                for i in range(len(xl)):
                    if (zl[i] >= 0) == want:
                        p.drawEllipse(QPointF(xl[i], yl[i]), nr, nr)
        for X, Y, Z in shards:
            if float(Z.mean()) >= 0:
                self._draw_segs(p, X, Y, Z, ia, ib, acc, 0.9, 0.5, 1.2, "front", 1.8)

        # 7. disc, near half
        draw_disc(True)

        # 8. shockwaves rolling out
        for age in self._waves:
            u = age / 1.7
            rad = 0.8 + 1.15 * (1.0 - (1.0 - u) ** 2)
            X, Y, Z = self._proj(self._ring * rad, cx, cy, r, _rx(math.radians(68)))
            xs, ys = np.asarray(X), np.asarray(Y)
            n = len(xs)
            ia_, ib_ = np.arange(n), (np.arange(n) + 1) % n
            self._draw_segs(p, xs, ys, np.asarray(Z), ia_, ib_, acc,
                            0.75 * (1.0 - u) ** 1.5, 0.4 * (1.0 - u) ** 1.5, 1.6, "back", 2.0)
            self._draw_segs(p, xs, ys, np.asarray(Z), ia_, ib_, acc,
                            0.75 * (1.0 - u) ** 1.5, 0.4 * (1.0 - u) ** 1.5, 1.6, "front", 2.0)

        # 9. lens-flare streaks through the core
        sl = r * (1.9 + 1.1 * amp)
        lg = QLinearGradient(cx - sl, cy, cx + sl, cy)
        lg.setColorAt(0.0, _with_alpha(acc, 0.0))
        lg.setColorAt(0.5, _with_alpha(hot, 0.85))
        lg.setColorAt(1.0, _with_alpha(acc, 0.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(lg))
        p.drawEllipse(QPointF(cx, cy), sl, r * 0.028)
        vl = r * (0.75 + 0.5 * amp)
        vg = QLinearGradient(cx, cy - vl, cx, cy + vl)
        vg.setColorAt(0.0, _with_alpha(acc, 0.0))
        vg.setColorAt(0.5, _with_alpha(hot, 0.55))
        vg.setColorAt(1.0, _with_alpha(acc, 0.0))
        p.setBrush(QBrush(vg))
        p.drawEllipse(QPointF(cx, cy), r * 0.018, vl)

        # 10. flat HUD arcs
        p.setCompositionMode(Over)
        rr = r * 1.93
        box = QRectF(cx - rr, cy - rr, rr * 2, rr * 2)
        base = (spin * 34.0) % 360.0
        pen = QPen(_with_alpha(acc if live else main, 0.8), 2.3)
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for k in range(4):
            p.drawArc(box, int((base + k * 90.0) * 16), int(34 * 16))
        p.setPen(QPen(_with_alpha(main, 0.4), 1.2))
        for k in range(4):
            p.drawArc(box, int((-base * 0.7 + 45.0 + k * 90.0) * 16), int(12 * 16))

        p.restore()

        dt = time.perf_counter() - t0
        self._ema += (dt - self._ema) * 0.08
        self._frames += 1
        if self._frames % 30 == 0:
            if self._ema > 0.022:
                self.quality = max(0.35, self.quality - 0.15)
            elif self._ema < 0.009 and self.quality < 1.0:
                self.quality = min(1.0, self.quality + 0.05)
