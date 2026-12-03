"""
plugins/antariksh_cinema.py — Cinematic Antariksh, Gargantua Black Hole &
Beyond-the-Universe 3D Hologram Panel for JARVIS Holo Desk.

Drop this single file into `plugins/` and restart JARVIS:
  • Auto-registers panel kind "antariksh" in Holo Desk's dock and pinch-ring
    (completely separate from any existing "cosmos" panel).
  • Runs smoothly on CPU-only laptops via vectorized numpy shaders + native QPainter vectors.
  • Supports hand pinch-drag, two-hand resize, depth zoom, hand-twist 3D camera orbit,
    tap-to-switch acts, and voice control.
"""
from __future__ import annotations

import math
import time
from typing import Optional

import numpy as np

from core.qt.QtCore import QPointF, QRectF, Qt
from core.qt.QtGui import (
    QBrush, QColor, QImage, QPainter, QPainterPath, QPen, QRadialGradient,
)
from core.qt.QtWidgets import QApplication

try:
    from plugins import _holo_desk_core as hd_core
except ImportError:
    hd_core = None  # type: ignore

# ── Plugin declaration (auto-discovered by core/plugin_loader.py) ────────────

PLUGIN = {
    "name": "antariksh_cinema",
    "brief": "Show cinematic 3D space, Gargantua black hole, galaxy, or beyond-the-universe in Holo Desk.",
    "description": (
        "Opens or controls the cinematic 3D Antariksh hologram inside Holo Desk. "
        "Use when the user asks to see space (antariksh), a black hole, the Milky Way galaxy, "
        "beyond the universe (antariksh ke bahar / multiverse / cosmic web), or a cinematic space movie "
        "in Holo Desk. Can switch scenes, toggle auto-cinema tour, pause/resume, or make it big/centered."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "scene": {
                "type": "STRING",
                "description": (
                    "Scene to display: 'cinema' (auto movie tour through all acts, default), "
                    "'space' (deep space nebula & ringed planet), 'galaxy' (3D Milky Way spiral), "
                    "'blackhole' (Gargantua black hole with gravitational lensing), "
                    "'beyond' (outside the universe — cosmic web & multiverse void)."
                ),
            },
            "action": {
                "type": "STRING",
                "description": (
                    "Optional action: 'show' (default), 'pause', 'resume', 'big' (enlarge & center), "
                    "'next' (next cinematic act), or 'close'."
                ),
            },
        },
        "required": [],
    },
}

# ── Scene metadata ───────────────────────────────────────────────────────────

PANEL_KIND = "antariksh"
SCENES = ("space", "galaxy", "blackhole", "beyond")

SCENE_META = {
    "space": {
        "act": "ACT I  //  DEEP ANTARIKSH",
        "title": "CARINA NEBULA SECTOR",
        "telemetry": "WARP 4.2c  ·  8,500 LY",
        "desc": "Deep space starfield with glowing cyan-gold nebula clouds and a ringed exoplanet.",
    },
    "galaxy": {
        "act": "ACT II  //  MILKY WAY SPIRAL",
        "title": "GALACTIC CORE ORBIT",
        "telemetry": "DIAMETER 105,700 LY  ·  400B STARS",
        "desc": "A rotating 3D barred spiral galaxy with luminous arms and a glowing core.",
    },
    "blackhole": {
        "act": "ACT III  //  GARGANTUA SINGULARITY",
        "title": "EVENT HORIZON & LENSING",
        "telemetry": "1 HR = 7 YRS  ·  SPIN 0.998c",
        "desc": "A supermassive black hole with gravitational lensing, Doppler-shifted accretion disk, photon ring, and polar jets.",
    },
    "beyond": {
        "act": "ACT IV  //  OUTSIDE THE UNIVERSE",
        "title": "COSMIC WEB & MULTIVERSE VOID",
        "telemetry": "DIST > 46.5 GLY  ·  HYPER-VOID",
        "desc": "View from outside the observable universe showing the glowing cosmic web bubble and neighbouring multiverse branes.",
    },
}

ACT_DURATION = 11.5  # seconds per act in Cinema Movie mode
BUF_W, BUF_H = 240, 148  # exact multiples of 4 for fast 4x bloom


# ── Pure-numpy fast optical bloom (zero OpenCV dependency) ───────────────────

def _fast_bloom(rgb: np.ndarray, strength: float = 0.52) -> np.ndarray:
    h, w, _ = rgb.shape
    h4, w4 = h // 4, w // 4
    small = rgb.reshape(h4, 4, w4, 4, 3).mean(axis=(1, 3))
    for _ in range(2):
        p = np.pad(small, ((1, 1), (1, 1), (0, 0)), mode="edge")
        small = (
            p[:-2, :-2] + p[:-2, 1:-1] + p[:-2, 2:]
            + p[1:-1, :-2] + p[1:-1, 1:-1] + p[1:-1, 2:]
            + p[2:, :-2] + p[2:, 1:-1] + p[2:, 2:]
        ) * (1.0 / 9.0)
    up = np.repeat(np.repeat(small, 4, axis=0), 4, axis=1)
    return rgb + up * strength


def _rgb_to_qimage(rgb: np.ndarray) -> QImage:
    """Filmic tone-map float32 RGB -> QImage (little-endian BGRA / RGB32)."""
    mapped = rgb / (1.0 + 0.48 * np.maximum(0.0, rgb))
    u8 = np.clip(mapped * 255.0, 0.0, 255.0).astype(np.uint8)
    h, w, _ = u8.shape
    bgra = np.empty((h, w, 4), dtype=np.uint8)
    bgra[..., 0] = u8[..., 2]  # B
    bgra[..., 1] = u8[..., 1]  # G
    bgra[..., 2] = u8[..., 0]  # R
    bgra[..., 3] = 255
    return QImage(bgra.data, w, h, 4 * w, QImage.Format.Format_RGB32).copy()


# ── Holo Desk Panel Implementation ───────────────────────────────────────────

if hd_core is not None:

    class AntarikshPanel(hd_core.Panel):
        """Interactive 3D Antariksh & Black Hole Cinematic Hologram for Holo Desk."""

        kind = PANEL_KIND
        title = "Antariksh // Cinema"
        size = (640.0, 420.0)
        refresh = -1
        scrollable = False

        def __init__(self, x: float, y: float, **options):
            super().__init__(x, y, **options)
            raw_scene = str(options.get("scene") or "cinema").lower().strip()
            if raw_scene in SCENES:
                self.scene = raw_scene
                self.cinema = bool(options.get("cinema", False))
            else:
                self.scene = "blackhole" if raw_scene == "bh" else "space"
                self.cinema = True

            self.paused = False
            self.sim_t = 0.0
            self.act_t = 0.0
            self.yaw = 0.0
            self.pitch = 0.22
            self.yaw_vel = 0.0
            self.warp_flash = 0.0

            self._last_buf_t = -1e9
            self._cached_img: Optional[QImage] = None
            self._btn_rects: list[tuple[str, QRectF]] = []

            # Precompute aspect-corrected shader coordinates (BUF_H x BUF_W)
            aspect = BUF_W / float(BUF_H)
            yy, xx = np.mgrid[0:BUF_H, 0:BUF_W].astype(np.float32)
            self._u = (xx / (BUF_W - 1) * 2.0 - 1.0) * aspect
            self._v = yy / (BUF_H - 1) * 2.0 - 1.0
            self._r = np.sqrt(self._u * self._u + self._v * self._v + 1e-6)

            self._init_geometry()

        def _init_geometry(self) -> None:
            rng = np.random.default_rng(2090)

            # 1. Deep space 3D warp starfield (N x 4: x, y, z, color_id)
            n_stars = 220
            self._stars = np.column_stack([
                rng.uniform(-1.8, 1.8, n_stars),
                rng.uniform(-1.15, 1.15, n_stars),
                rng.uniform(0.15, 1.8, n_stars),
                rng.integers(0, 4, n_stars),
            ]).astype(np.float32)

            # 2. 3D Milky Way spiral galaxy particles (1,500 stars)
            n_gal = 1500
            arms = 4
            arm_idx = rng.integers(0, arms, n_gal)
            rad = (rng.random(n_gal) ** 1.45) * 1.12
            theta = arm_idx * (2.0 * math.pi / arms) + rad * 4.9 + rng.normal(0.0, 0.34 / (rad + 0.25), n_gal)
            gx = rad * np.cos(theta)
            gz = rad * np.sin(theta)
            gy = rng.normal(0.0, 0.055 * np.exp(-rad * 1.3) + 0.014, n_gal)
            self._gal_pts = np.column_stack([gx, gy, gz]).astype(np.float32)
            self._gal_rad = rad.astype(np.float32)

            # 3. 3D Cosmic Web supercluster nodes + filament edges (inside universe bubble)
            n_nodes = 44
            phi = rng.uniform(0.0, 2.0 * math.pi, n_nodes)
            costh = rng.uniform(-1.0, 1.0, n_nodes)
            sinth = np.sqrt(np.maximum(0.0, 1.0 - costh * costh))
            rr = (rng.random(n_nodes) ** 0.45) * 0.78
            self._web_pts = np.column_stack([
                rr * sinth * np.cos(phi),
                rr * costh,
                rr * sinth * np.sin(phi),
            ]).astype(np.float32)
            edges = []
            for i in range(n_nodes):
                dists = np.linalg.norm(self._web_pts - self._web_pts[i], axis=1)
                nearest = np.argsort(dists)[1:4]
                for j in nearest:
                    if i < j and dists[j] < 0.62:
                        edges.append((int(i), int(j)))
            self._web_edges = edges

            # 4. Multiverse branes floating outside our observable universe
            self._branes = [
                # (angle, elev, dist, radius, (R, G, B), name)
                (0.45, 0.32, 1.42, 34.0, (175, 110, 255), "UNIV-B7"),
                (1.85, -0.28, 1.55, 26.0, (255, 170, 70), "UNIV-K4"),
                (2.95, 0.22, 1.35, 30.0, (60, 245, 185), "UNIV-E9"),
                (4.15, -0.35, 1.62, 22.0, (255, 95, 130), "UNIV-R2"),
                (5.35, 0.36, 1.48, 28.0, (90, 200, 255), "UNIV-X1"),
            ]

        def set_mode(self, scene: Optional[str] = None, cinema: Optional[bool] = None,
                     paused: Optional[bool] = None) -> None:
            if scene in SCENES and scene != self.scene:
                self.scene = scene
                self.act_t = 0.0
                self.warp_flash = 0.85
                self._last_buf_t = -1e9
            if cinema is not None:
                self.cinema = bool(cinema)
                if self.cinema:
                    self.act_t = 0.0
            if paused is not None:
                self.paused = bool(paused)
            self.options["scene"] = "cinema" if self.cinema else self.scene
            self.options["cinema"] = self.cinema

        def next_act(self) -> str:
            idx = (SCENES.index(self.scene) + 1) % len(SCENES)
            self.scene = SCENES[idx]
            self.act_t = 0.0
            self.warp_flash = 0.9
            self._last_buf_t = -1e9
            self.options["scene"] = "cinema" if self.cinema else self.scene
            return self.scene

        def twist(self, angle: float) -> None:
            self.yaw += angle * 1.9
            self.yaw_vel = angle * 4.0

        def step(self, dt: float) -> None:
            super().step(dt)
            if self.paused:
                return
            self.sim_t += dt
            self.act_t += dt
            self.yaw += (0.22 + self.yaw_vel) * dt
            self.yaw_vel *= math.exp(-4.5 * dt)
            self.pitch = 0.24 + 0.10 * math.sin(self.sim_t * 0.32)
            if self.warp_flash > 0.0:
                self.warp_flash = max(0.0, self.warp_flash - dt * 1.45)

            # Advance deep-space stars towards camera
            warp_boost = 1.0 + 5.5 * self.warp_flash
            speed = (0.42 if self.scene == "space" else 0.14) * warp_boost
            self._stars[:, 2] -= dt * speed
            reset = self._stars[:, 2] <= 0.12
            if np.any(reset):
                self._stars[reset, 2] = 1.8

            # Auto cinematic movie tour across all 4 acts
            if self.cinema and self.act_t >= ACT_DURATION:
                self.next_act()

        def state(self) -> dict:
            return {"scene": "cinema" if self.cinema else self.scene, "cinema": self.cinema}

        def describe(self) -> str:
            meta = SCENE_META.get(self.scene, SCENE_META["blackhole"])
            mode = "Cinematic movie tour" if self.cinema else "Manual view"
            return f"Antariksh Hologram ({mode}) — {meta['act']}: {meta['title']}. {meta['desc']}"

        # ── Procedural Shaders (CPU-friendly vectorized numpy) ───────────────

        def _render_space_buf(self, t: float) -> np.ndarray:
            u, v = self._u, self._v
            dx = 0.18 * math.sin(t * 0.22) + self.yaw * 0.08
            dy = 0.10 * math.cos(t * 0.18)
            ux, vy = u + dx, v + dy

            w1 = np.sin(ux * 2.6 + np.cos(vy * 3.1 + t * 0.35) * 1.4)
            w2 = np.cos(vy * 3.4 - np.sin(ux * 2.2 - t * 0.28) * 1.5)
            neb = np.clip((w1 * w2 + 0.45) * 0.72, 0.0, 1.0)
            fil = np.exp(-((vy + 0.28 * np.sin(ux * 2.1 + t * 0.2)) ** 2) / 0.18)

            r = 0.015 + 0.34 * (neb ** 1.8) * (0.45 + 0.55 * np.sin(ux + t * 0.2)) + 0.42 * (fil ** 2) * neb
            g = 0.030 + 0.52 * (neb ** 1.5) * fil + 0.22 * (neb ** 2)
            b = 0.075 + 0.78 * (neb ** 1.3) + 0.32 * fil

            # Distant atmospheric exoplanet with sunlit crescent
            px, py, pr = 0.62, 0.04, 0.36
            pd = np.sqrt((u - px) ** 2 + (v - py) ** 2 + 1e-6)
            in_p = pd < pr
            rim = np.exp(-((pd - pr) ** 2) / 0.0022) * np.clip(-(u - px) / pr + 0.45, 0.0, 1.2)
            crescent = np.clip((-(u - px) * 0.85 - (v - py) * 0.35) / pr, 0.0, 1.0) * np.exp(-((pd - pr * 0.92) ** 2) / 0.035)
            p_r = np.where(in_p, 0.04 + 0.35 * crescent, r) + rim * 0.30
            p_g = np.where(in_p, 0.07 + 0.58 * crescent, g) + rim * 0.78
            p_b = np.where(in_p, 0.12 + 0.75 * crescent, b) + rim * 1.15

            # Tilted planetary rings
            ru = (u - px) * 0.94 + (v - py) * 0.34
            rv = (-(u - px) * 0.34 + (v - py) * 0.94) / 0.24
            rr = np.sqrt(ru * ru + rv * rv + 1e-6)
            ring = (
                np.exp(-((rr - 0.62) ** 2) / 0.018)
                * (0.65 + 0.35 * np.sin(rr * 55.0))
                * np.where((pd < pr) & (rv < 0.0), 0.0, 1.0)
            )
            rgb = np.stack([
                p_r + ring * 0.68,
                p_g + ring * 0.76,
                p_b + ring * 0.92,
            ], axis=-1).astype(np.float32)
            return _fast_bloom(rgb, 0.42)

        def _render_galaxy_buf(self, t: float) -> np.ndarray:
            u, v = self._u, self._v
            tilt = max(0.32, 0.50 + 0.14 * math.sin(self.pitch))
            yp = v / tilt
            rg = np.sqrt(u * u + yp * yp + 1e-6)
            ang = np.arctan2(yp, u) - self.yaw * 0.85

            spiral = np.cos(ang * 2.0 - rg * 5.2) * 0.5 + 0.5
            arms = np.exp(-rg * 1.7) * (0.28 + 0.72 * (spiral ** 2.2))
            core = np.exp(-(rg * rg) / 0.055) * 1.55

            r = 0.012 + core * 1.18 + arms * 0.48
            g = 0.022 + core * 0.92 + arms * 0.64
            b = 0.055 + core * 0.68 + arms * 1.12
            rgb = np.stack([r, g, b], axis=-1).astype(np.float32)
            return _fast_bloom(rgb, 0.48)

        def _render_blackhole_buf(self, t: float) -> np.ndarray:
            u, v = self._u, self._v
            roll = 0.11 * math.sin(t * 0.28)
            cr, sr = math.cos(roll), math.sin(roll)
            ur = u * cr - v * sr
            vr = u * sr + v * cr
            rr = np.sqrt(ur * ur + vr * vr + 1e-6)

            rs = 0.275
            tilt = float(np.clip(0.24 + 0.11 * math.sin(self.pitch), 0.14, 0.44))
            spin = t * 1.55

            # 1. Main equatorial accretion disk
            y_plane = vr / tilt
            rd = np.sqrt(ur * ur + y_plane * y_plane + 1e-6)
            ang_d = np.arctan2(y_plane, ur) + self.yaw * 0.75

            spiral = np.sin(ang_d * 2.0 + rd * 13.0 - spin * 2.1)
            rings = 0.56 + 0.44 * np.sin(rd * 34.0 - spin * 3.1 + 1.35 * spiral)
            clumps = 0.66 + 0.34 * np.cos(ang_d * 5.0 - rd * 8.5 - spin * 2.6)

            inner = np.clip((rd - rs * 1.03) / (rs * 0.22), 0.0, 1.0)
            outer = np.exp(-((np.maximum(0.0, rd - rs * 1.24)) ** 2) / 0.38)
            disk = inner * outer * rings * clumps * 1.42
            disk = np.where((rr < rs * 0.99) & (vr < -0.015), 0.0, disk)

            # 2. Gravitationally lensed upper & lower arches (Gargantua halo)
            ang_h = np.arctan2(vr, ur) + self.yaw * 0.45
            d_top = np.abs(rr - (rs * 1.15 + 0.045 * np.maximum(0.0, vr / rr)))
            d_bot = np.abs(rr - (rs * 1.11 + 0.024 * np.maximum(0.0, -vr / rr)))
            arch_top = np.exp(-(d_top * d_top) / 0.0125) * np.clip(vr / rr + 0.16, 0.0, 1.0)
            arch_bot = np.exp(-(d_bot * d_bot) / 0.0068) * np.clip(-vr / rr + 0.10, 0.0, 1.0) * 0.76
            halo_tex = 0.62 + 0.38 * np.sin(ang_h * 3.0 + rr * 22.0 - spin * 2.5)
            halo = (arch_top + arch_bot) * halo_tex * np.where(rr < rs * 0.985, 0.0, 1.0) * 1.22

            # 3. Razor-sharp Photon Ring
            photon = np.exp(-((rr - rs * 1.015) ** 2) / 0.00045) * 1.95

            # 4. Relativistic Doppler beaming
            doppler = np.clip(1.08 - 0.52 * (ur / (rr + 0.26)), 0.42, 1.68)
            total = (disk + halo) * doppler + photon

            # Event Horizon shadow
            front_strip = (vr >= -0.025) & (vr < rs * 0.56) & (disk > 0.09)
            shadow = (rr < rs * 0.975) & (~front_strip)
            total = np.where(shadow, 0.0, total)

            # 5. Subtle relativistic polar quasar jets
            jet_w = 0.0032 + 0.0095 * np.abs(vr)
            jet = (
                np.exp(-(ur * ur) / jet_w)
                * np.clip((np.abs(vr) - rs * 0.96) / 0.24, 0.0, 1.0)
                * np.exp(-np.abs(vr) * 1.45)
                * 0.52
            )

            bg_glow = np.exp(-(rr * rr) / 2.2) * np.where(shadow, 0.0, 1.0)
            r = 0.008 + bg_glow * 0.04 + total * 1.38 + (total ** 2) * 0.42 + jet * 0.22
            g = 0.012 + bg_glow * 0.07 + (total ** 1.24) * 0.78 + (total ** 2.15) * 0.34 + jet * 0.80
            b = 0.024 + bg_glow * 0.14 + (total ** 2.05) * 0.52 + np.maximum(0.0, doppler - 1.02) * total * 0.44 + jet * 1.35

            rgb = np.stack([r, g, b], axis=-1).astype(np.float32)
            return _fast_bloom(rgb, 0.56)

        def _render_beyond_buf(self, t: float) -> np.ndarray:
            r = self._r
            pulse = 0.88 + 0.12 * math.sin(t * 1.8)
            u_rad = 0.56
            shell = np.exp(-((r - u_rad) ** 2) / 0.0032) * 1.15 * pulse
            interior = np.where(r < u_rad, np.exp(-(r * r) / 0.28) * 0.55, 0.0)
            void_wave = np.sin(r * 10.0 - t * 1.3) * 0.5 + 0.5
            void = np.where(r >= u_rad, np.exp(-(r - u_rad) * 1.8) * (0.14 + 0.12 * void_wave), 0.0)

            rc = 0.014 + interior * 0.28 + shell * 0.45 + void * 0.32
            gc = 0.016 + interior * 0.65 + shell * 0.92 + void * 0.18
            bc = 0.042 + interior * 0.95 + shell * 1.35 + void * 0.68
            rgb = np.stack([rc, gc, bc], axis=-1).astype(np.float32)
            return _fast_bloom(rgb, 0.46)

        def _get_shader_image(self, now: float) -> QImage:
            if self._cached_img is None or (now - self._last_buf_t >= 0.038 and not self.paused):
                if self.scene == "space":
                    rgb = self._render_space_buf(self.sim_t)
                elif self.scene == "galaxy":
                    rgb = self._render_galaxy_buf(self.sim_t)
                elif self.scene == "blackhole":
                    rgb = self._render_blackhole_buf(self.sim_t)
                else:
                    rgb = self._render_beyond_buf(self.sim_t)
                self._cached_img = _rgb_to_qimage(rgb)
                self._last_buf_t = now
            return self._cached_img

        # ── Crisp Native Vector Layers Over Shader ───────────────────────────

        def _paint_stars(self, p: QPainter, view: QRectF) -> None:
            cx, cy = view.center().x(), view.center().y()
            sx, sy = view.width() * 0.5, view.height() * 0.5
            palette = (
                QColor(215, 244, 255),
                QColor(255, 232, 185),
                QColor(150, 210, 255),
                QColor(255, 255, 255),
            )
            bh_mode = self.scene == "blackhole"
            rs_px = min(view.width(), view.height()) * 0.16

            for x, y, z, cid in self._stars:
                inv_z = 1.0 / max(0.12, float(z))
                px = cx + float(x) * inv_z * sx * 0.58
                py = cy + float(y) * inv_z * sy * 0.58

                if bh_mode:
                    dx, dy = px - cx, py - cy
                    d = math.hypot(dx, dy) + 1e-4
                    if d < rs_px * 0.92:
                        continue
                    deflect = (rs_px * rs_px) / (d * 1.35)
                    px += (dx / d) * deflect
                    py += (dy / d) * deflect

                if not view.contains(QPointF(px, py)):
                    continue
                alpha = int(min(245, max(35, (1.85 - float(z)) * 160)))
                col = QColor(palette[int(cid)])
                col.setAlpha(alpha)

                if self.warp_flash > 0.08 or (self.scene == "space" and z < 0.7):
                    streak = (0.04 + 0.14 * self.warp_flash) * inv_z
                    px2 = cx + (px - cx) * (1.0 - streak)
                    py2 = cy + (py - cy) * (1.0 - streak)
                    p.setPen(QPen(col, 1.3))
                    p.drawLine(QPointF(px, py), QPointF(px2, py2))
                else:
                    rad = 1.9 if z < 0.55 else 1.15
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(col)
                    p.drawEllipse(QPointF(px, py), rad, rad)

        def _paint_galaxy_particles(self, p: QPainter, view: QRectF) -> None:
            cy, sy = math.cos(self.yaw), math.sin(self.yaw)
            cp, sp = math.cos(0.95 + self.pitch * 0.5), math.sin(0.95 + self.pitch * 0.5)
            rot = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float32) @ np.array(
                [[1, 0, 0], [0, cp, -sp], [0, sp, cp]], dtype=np.float32
            )
            pts = self._gal_pts @ rot.T
            persp = 1.0 / (2.35 + pts[:, 2])
            scale = min(view.width(), view.height()) * 0.95
            xs = view.center().x() + pts[:, 0] * scale * persp
            ys = view.center().y() - pts[:, 1] * scale * persp

            p.setPen(Qt.PenStyle.NoPen)
            for i in range(0, len(xs), 2):
                x, y = float(xs[i]), float(ys[i])
                if not view.contains(QPointF(x, y)):
                    continue
                rad = float(self._gal_rad[i])
                if rad < 0.28:
                    col = QColor(255, 232, 175, 210)
                    sz = 1.8
                elif rad < 0.65:
                    col = QColor(125, 225, 255, 165)
                    sz = 1.4
                else:
                    col = QColor(185, 145, 255, 125)
                    sz = 1.1
                p.setBrush(col)
                p.drawEllipse(QPointF(x, y), sz, sz)

        def _paint_beyond_universe(self, p: QPainter, view: QRectF) -> None:
            cx, cy_pt = view.center().x(), view.center().y()
            scale = min(view.width(), view.height()) * 0.36
            cy, sy = math.cos(self.yaw * 0.8), math.sin(self.yaw * 0.8)
            cp, sp = math.cos(self.pitch), math.sin(self.pitch)
            rot = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float32) @ np.array(
                [[1, 0, 0], [0, cp, -sp], [0, sp, cp]], dtype=np.float32
            )

            # 1. Floating Multiverse Brane Bubbles OUTSIDE our universe
            for ang, elev, dist, brad, rgb, label in self._branes:
                a = ang + self.yaw * 0.32
                bx = cx + math.cos(a) * dist * scale * 1.45
                by = cy_pt + (math.sin(a) * 0.25 + elev) * dist * scale * 0.95
                depth_k = 0.72 + 0.28 * math.sin(a)
                rr = brad * depth_k
                if not view.adjusted(-40, -40, 40, 40).contains(QPointF(bx, by)):
                    continue
                grad = QRadialGradient(QPointF(bx - rr * 0.25, by - rr * 0.25), rr * 1.25)
                grad.setColorAt(0.0, QColor(255, 255, 255, int(210 * depth_k)))
                grad.setColorAt(0.45, QColor(rgb[0], rgb[1], rgb[2], int(150 * depth_k)))
                grad.setColorAt(1.0, QColor(rgb[0], rgb[1], rgb[2], 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(grad))
                p.drawEllipse(QPointF(bx, by), rr * 1.25, rr * 1.25)

                p.setPen(QPen(QColor(rgb[0], rgb[1], rgb[2], int(120 * depth_k)), 1.0))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(bx, by), rr * 0.78, rr * 0.78)
                p.setFont(hd_core._font(6.5))
                p.setPen(QColor(210, 235, 255, int(145 * depth_k)))
                p.drawText(QRectF(bx - 36, by + rr * 0.82, 72, 14), Qt.AlignmentFlag.AlignCenter, label)

            # 2. 3D Rotating Cosmic Web inside our Observable Universe
            pts = self._web_pts @ rot.T
            persp = 1.0 / (2.4 + pts[:, 2])
            xs = cx + pts[:, 0] * scale * 2.15 * persp
            ys = cy_pt - pts[:, 1] * scale * 2.15 * persp

            for i, j in self._web_edges:
                depth = float((pts[i, 2] + pts[j, 2]) * 0.5)
                alpha = int(np.clip(175 - depth * 90, 45, 210))
                p.setPen(QPen(QColor(70, 225, 255, alpha), 1.15))
                p.drawLine(QPointF(float(xs[i]), float(ys[i])), QPointF(float(xs[j]), float(ys[j])))

            p.setPen(Qt.PenStyle.NoPen)
            for i in range(len(xs)):
                alpha = int(np.clip(235 - float(pts[i, 2]) * 95, 80, 255))
                p.setBrush(QColor(255, 220, 125, alpha))
                p.drawEllipse(QPointF(float(xs[i]), float(ys[i])), 2.4, 2.4)

            p.setPen(QPen(QColor(0, 212, 255, 130), 1.2, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            hr = scale * 0.82
            p.drawEllipse(QPointF(cx, cy_pt), hr, hr)
            p.setFont(hd_core._font(7, True))
            p.setPen(QColor(0, 230, 255, 215))
            p.drawText(QRectF(cx - 110, cy_pt + hr + 5, 220, 16), Qt.AlignmentFlag.AlignCenter,
                       "OBSERVABLE UNIVERSE  ·  93 GLY")

        def _paint_hud_and_controls(self, p: QPainter, body: QRectF, view: QRectF) -> None:
            meta = SCENE_META.get(self.scene, SCENE_META["blackhole"])

            bar_h = 18.0
            p.fillRect(QRectF(view.left(), view.top(), view.width(), bar_h), QColor(0, 4, 10, 185))
            p.fillRect(QRectF(view.left(), view.bottom() - bar_h, view.width(), bar_h), QColor(0, 4, 10, 185))

            p.setFont(hd_core._font(7.5, True))
            p.setPen(hd_core.CYAN)
            p.drawText(QRectF(view.left() + 8, view.top(), view.width() * 0.55, bar_h),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, meta["act"])
            p.setFont(hd_core._font(7.0))
            p.setPen(hd_core.AMBER)
            p.drawText(QRectF(view.left() + view.width() * 0.45, view.top(), view.width() * 0.55 - 8, bar_h),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, meta["telemetry"])

            p.setFont(hd_core._font(7.5))
            p.setPen(hd_core.TEXT)
            p.drawText(QRectF(view.left() + 8, view.bottom() - bar_h, view.width() - 16, bar_h),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       f"{meta['title']}   ·   TWIST HAND TO ORBIT")

            if self.cinema:
                frac = min(1.0, max(0.0, self.act_t / ACT_DURATION))
                py = view.bottom() - 2.0
                p.setPen(QPen(QColor(0, 212, 255, 65), 2.0))
                p.drawLine(QPointF(view.left(), py), QPointF(view.right(), py))
                p.setPen(QPen(hd_core.CYAN, 2.2))
                p.drawLine(QPointF(view.left(), py), QPointF(view.left() + view.width() * frac, py))

            if self.warp_flash > 0.01:
                p.fillRect(view, QColor(180, 240, 255, int(160 * (self.warp_flash ** 2))))

            btn_y = view.bottom() + 8.0
            btn_h = max(24.0, body.bottom() - btn_y)
            buttons = (
                ("cinema", "▶ MOVIE"),
                ("space", "✦ SPACE"),
                ("galaxy", "🌀 GALAXY"),
                ("blackhole", "⚫ BLACK HOLE"),
                ("beyond", "🌌 BEYOND"),
                ("pause", "▶" if self.paused else "⏸"),
            )
            gap = 6.0
            pause_w = 38.0
            main_w = (body.width() - pause_w - gap * (len(buttons) - 1)) / (len(buttons) - 1)
            self._btn_rects = []
            x = body.left()
            for key, label in buttons:
                w = pause_w if key == "pause" else main_w
                r = QRectF(x, btn_y, w, btn_h)
                self._btn_rects.append((key, r))
                active = (key == "cinema" and self.cinema) or (key == self.scene and not self.cinema)
                col = hd_core.GREEN if active else hd_core.CYAN_DIM
                p.setPen(QPen(col, 1.6 if active else 1.0))
                p.setBrush(QColor(0, 255, 136, 48) if active else QColor(6, 26, 40, 155))
                p.drawRoundedRect(r, 6.0, 6.0)
                p.setPen(hd_core.TEXT if active else hd_core.TEXT_DIM)
                p.setFont(hd_core._font(7.5, active))
                p.drawText(r, Qt.AlignmentFlag.AlignCenter, label)
                x += w + gap

        def paint_body(self, p: QPainter, body: QRectF, t: float) -> None:
            if body.width() < 30 or body.height() < 30:
                return

            opt_scene = str(self.options.get("scene") or "").lower().strip()
            if opt_scene == "cinema" and not self.cinema:
                self.cinema = True
            elif opt_scene in SCENES and not self.options.get("cinema") and opt_scene != self.scene:
                self.set_mode(scene=opt_scene, cinema=False)

            view = QRectF(body.left(), body.top(), body.width(), body.height() - 36.0)
            p.save()
            clip = QPainterPath()
            clip.addRoundedRect(view, 8.0, 8.0)
            p.setClipPath(clip)

            img = self._get_shader_image(time.monotonic())
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            p.drawImage(view, img)

            self._paint_stars(p, view)
            if self.scene == "galaxy":
                self._paint_galaxy_particles(p, view)
            elif self.scene == "beyond":
                self._paint_beyond_universe(p, view)

            p.restore()

            p.setPen(QPen(QColor(0, 212, 255, 110), 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(view, 8.0, 8.0)
            self._paint_hud_and_controls(p, body, view)

        def tap(self, pt: QPointF) -> None:
            for key, rect in self._btn_rects:
                if rect.adjusted(-3, -3, 3, 3).contains(pt):
                    if key == "cinema":
                        self.set_mode(cinema=True, paused=False)
                    elif key == "pause":
                        self.paused = not self.paused
                    else:
                        self.set_mode(scene=key, cinema=False, paused=False)
                    return
            self.next_act()


    # Register as "antariksh" in Holo Desk (zero conflict with "cosmos")
    hd_core.register_panel(PANEL_KIND, "Antariksh", "✦", AntarikshPanel, in_dock=True)


# ── Live Holo Desk Control Helpers ───────────────────────────────────────────

def _find_desk():
    app = QApplication.instance()
    if app is None or hd_core is None:
        return None
    for w in app.topLevelWidgets():
        if isinstance(w, hd_core.HoloDesk) and w.isVisible():
            return w
    return None


def _ensure_holo_desk_open(player) -> bool:
    if hd_core is None:
        return False
    if hd_core.on_gui(lambda: _find_desk() is not None, timeout=3.0):
        return True
    if player is not None and callable(getattr(player, "run_tool", None)):
        args = {"action": "open"}
        try:
            catalog = player.tool_catalog() if callable(getattr(player, "tool_catalog", None)) else []
            spec = next((t for t in catalog if isinstance(t, dict) and t.get("name") == "holo_desk"), None)
            props = (spec or {}).get("parameters", {}).get("properties", {})
            if props and "action" not in props:
                first_key = next(iter(props))
                args = {first_key: "open"}
        except Exception:
            pass
        try:
            player.run_tool("holo_desk", args)
        except Exception:
            pass
        for _ in range(18):
            if hd_core.on_gui(lambda: _find_desk() is not None, timeout=2.0):
                return True
            time.sleep(0.15)
    return bool(hd_core.on_gui(lambda: _find_desk() is not None, timeout=2.0))


def _normalize_scene(raw: str) -> tuple[str, bool]:
    s = str(raw or "").lower().strip()
    if any(k in s for k in ("black", "hole", "gargantua", "singularity")):
        return "blackhole", False
    if any(k in s for k in ("beyond", "bahar", "outside", "multi", "web", "universe")):
        return "beyond", False
    if any(k in s for k in ("galaxy", "milky", "aakash", "spiral")):
        return "galaxy", False
    if any(k in s for k in ("space", "nebula", "planet", "star")):
        return "space", False
    return "blackhole", True


# ── Plugin Entry Point ───────────────────────────────────────────────────────

def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        if hd_core is None:
            return "Holo Desk core could not be loaded, so the Antariksh hologram is unavailable."

        params = parameters or {}
        action = str(params.get("action") or "show").lower().strip()
        raw_scene = str(params.get("scene") or "cinema").lower().strip()
        scene, cinema = _normalize_scene(raw_scene)

        if not _ensure_holo_desk_open(player):
            return (
                "The Antariksh hologram is registered in Holo Desk, but Holo Desk is not open yet. "
                "Open Holo Desk first, then tap the Antariksh icon in the dock or ask me again."
            )

        def _apply():
            desk = _find_desk()
            if desk is None:
                return "Holo Desk is not visible right now."

            if action == "close":
                live = [pn for pn in desk.panels if pn.kind == PANEL_KIND and not pn.closing]
                if not live:
                    return "The Antariksh hologram is already closed."
                for pn in live:
                    desk._close(pn)
                return "Closed the Antariksh hologram."

            pn = desk.show_kind(PANEL_KIND, scene=("cinema" if cinema else scene), cinema=cinema)
            if pn is None:
                return "Could not open the Antariksh panel inside Holo Desk."

            if action == "pause":
                pn.set_mode(paused=True)
                return "Paused the Antariksh simulation."
            if action == "resume":
                pn.set_mode(paused=False)
                return "Resumed the Antariksh simulation."
            if action == "next":
                nxt = pn.next_act()
                return f"Switched to {SCENE_META[nxt]['title']}."

            if cinema:
                pn.set_mode(scene="space", cinema=True, paused=False)
            else:
                pn.set_mode(scene=scene, cinema=False, paused=False)

            if action == "big" or cinema:
                pn.scale_target = min(hd_core.MAX_SCALE, max(pn.scale_target, 1.48))
                pn.tx, pn.ty = desk.width() * 0.5, desk.height() * 0.44

            if cinema:
                return "Antariksh cinematic movie mode is live on your Holo Desk — travelling from deep space and Milky Way through Gargantua black hole to beyond the universe."
            return f"Showing {SCENE_META[scene]['title']} on your Holo Desk. Twist your hand while holding it to orbit in 3D."

        result = hd_core.on_gui(_apply, timeout=6.0)
        return str(result or "Antariksh hologram updated on Holo Desk.")
    except Exception as exc:
        return f"Antariksh plugin encountered an error: {exc}"