"""
plugins/_holodex_window.py — Native Mark 59 Holo Desk Panel + Standalone Popout UV/Neon HUD.

Powered by plugins/_holodex_vfx.py for:
  • Procedural plasma lightning arcs, 3D hyper-warp starfield, hex matrix & laser scanline
  • Physics spark bursts, collision screen-shake, Stark targeting reticle
  • Synthesized Windows sci-fi SFX (toggleable), 3 cyber themes & live CPU/RAM/FPS telemetry
"""
from __future__ import annotations

from collections import deque
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from typing import Any, Callable

try:
    from core.paths import data_dir as _data_dir
except ImportError:
    _data_dir = lambda: Path(__file__).resolve().parent.parent

STATE_FILE = _data_dir() / "memory" / "holodex_state.json"

AGENT_SPECS: tuple[dict[str, str], ...] = (
    {"id": "jarvis_core", "name": "J.A.R.V.I.S.", "short": "JARVIS",  "role": "Master Orchestrator",    "voice": "British · Balanced",   "color": "#00F3FF"},
    {"id": "friday",      "name": "F.R.I.D.A.Y.", "short": "FRIDAY",  "role": "Tactical Automation",    "voice": "Crisp · Fast +7%",     "color": "#FF9500"},
    {"id": "edith",       "name": "E.D.I.T.H.",   "short": "EDITH",   "role": "Security & Diagnostics", "voice": "Calm · Analytical",    "color": "#9D00FF"},
    {"id": "ultron",      "name": "ULTRON",       "short": "ULTRON",  "role": "Deep Code & Logic",      "voice": "Bass -22% · Metallic", "color": "#FF003C"},
    {"id": "karen",       "name": "KAREN",        "short": "KAREN",   "role": "Telemetry & Health",     "voice": "Warm · Attentive",     "color": "#00FF9C"},
    {"id": "jocasta",     "name": "JOCASTA",      "short": "JOCASTA", "role": "Audit & Guardrails",     "voice": "Formal · Composed",    "color": "#DCE8FF"},
    {"id": "stark_ai",    "name": "STARK A.I.",   "short": "STARK",   "role": "Creative Engineering",   "voice": "Fast +8% · Witty",     "color": "#FFD700"},
)
SPEC_BY_ID: dict[str, dict[str, str]] = {s["id"]: s for s in AGENT_SPECS}


class _SharedHudState:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.mode: str = "orbital"
        self.mode_started_mono: float = time.monotonic()
        self.active_agent: str = "jarvis_core"
        self.processing_agent: str = ""
        self.select_ripple_mono: float = 0.0
        self.prime_query: str = ""
        self.status_text: str = "Click any 3D node or pill to lock · MIX ALL 7 for PRIME Fusion · [T] Theme · [M] SFX"
        self.synced_agents: dict[str, float] = {}
        self.last_latency: dict[str, float] = {}
        self.api_calls_today: int = 0
        self.api_saved_today: int = 0
        self._on_click_cb: Callable[[str], None] | None = None
        self._on_prime_cb: Callable[[], None] | None = None
        self._popout_proc: Any = None
        self._last_disk_mtime: float = 0.0
        self._load_disk_locked()

    def _load_disk_locked(self) -> None:
        if not STATE_FILE.is_file():
            return
        try:
            st = STATE_FILE.stat()
            self._last_disk_mtime = st.st_mtime
            raw = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return
            aid = str(raw.get("active_agent", ""))
            if aid in SPEC_BY_ID:
                self.active_agent = aid
            u = raw.get("api_usage")
            if isinstance(u, dict) and u.get("date") == time.strftime("%Y-%m-%d"):
                self.api_calls_today = int(u.get("calls", 0))
                self.api_saved_today = int(u.get("saved", 0))
            hud = raw.get("hud")
            if isinstance(hud, dict):
                m = str(hud.get("mode", "orbital"))
                if m in ("orbital", "fusing", "prime"):
                    self.mode = m
                self.prime_query = str(hud.get("prime_query", ""))
                if hud.get("status_text"):
                    self.status_text = str(hud["status_text"])
                if isinstance(hud.get("synced_agents"), dict):
                    self.synced_agents = {k: float(v) for k, v in hud["synced_agents"].items()}
        except Exception:
            pass

    def _write_disk_locked(self) -> None:
        try:
            STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
            data: dict[str, Any] = {}
            if STATE_FILE.is_file():
                try:
                    existing = json.loads(STATE_FILE.read_text(encoding="utf-8"))
                    if isinstance(existing, dict):
                        data = existing
                except Exception:
                    pass
            data["active_agent"] = self.active_agent
            data["hud"] = {
                "mode": self.mode,
                "mode_epoch": time.time(),
                "prime_query": self.prime_query,
                "processing_agent": self.processing_agent,
                "status_text": self.status_text,
                "synced_agents": self.synced_agents,
                "last_latency": self.last_latency,
            }
            tmp = STATE_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
            os.replace(tmp, STATE_FILE)
            self._last_disk_mtime = STATE_FILE.stat().st_mtime
        except Exception:
            pass

    def sync_from_disk_if_changed(self) -> None:
        if not STATE_FILE.is_file():
            return
        try:
            mtime = STATE_FILE.stat().st_mtime
            if mtime <= self._last_disk_mtime + 1e-6:
                return
            raw = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return
            with self._lock:
                self._last_disk_mtime = mtime
                u = raw.get("api_usage")
                if isinstance(u, dict) and u.get("date") == time.strftime("%Y-%m-%d"):
                    self.api_calls_today = int(u.get("calls", 0))
                    self.api_saved_today = int(u.get("saved", 0))
                else:
                    self.api_calls_today = 0
                    self.api_saved_today = 0
                aid = str(raw.get("active_agent", ""))
                if aid in SPEC_BY_ID and aid != self.active_agent:
                    self.active_agent = aid
                    self.select_ripple_mono = time.monotonic()
                hud = raw.get("hud")
                if isinstance(hud, dict):
                    new_mode = str(hud.get("mode", self.mode))
                    if new_mode in ("orbital", "fusing", "prime") and new_mode != self.mode:
                        self.mode = new_mode
                        self.mode_started_mono = time.monotonic()
                    self.prime_query = str(hud.get("prime_query", self.prime_query))
                    self.processing_agent = str(hud.get("processing_agent", ""))
                    if hud.get("status_text"):
                        self.status_text = str(hud["status_text"])
                    if isinstance(hud.get("synced_agents"), dict):
                        self.synced_agents = {k: float(v) for k, v in hud["synced_agents"].items()}
                    if isinstance(hud.get("last_latency"), dict):
                        self.last_latency.update({k: float(v) for k, v in hud["last_latency"].items()})
        except Exception:
            pass

    def set_callbacks(
        self,
        on_agent_clicked: Callable[[str], None] | None = None,
        on_prime_requested: Callable[[], None] | None = None,
    ) -> None:
        self._on_click_cb = on_agent_clicked
        self._on_prime_cb = on_prime_requested

    def open_orbital(self, active_agent: str | None = None, status: str = "") -> None:
        with self._lock:
            if active_agent and active_agent in SPEC_BY_ID:
                self.active_agent = active_agent
            self.mode = "orbital"
            self.mode_started_mono = time.monotonic()
            self.processing_agent = ""
            self.synced_agents.clear()
            spec = SPEC_BY_ID[self.active_agent]
            self.status_text = status or f"ORBITAL ROSTER :: Locked on {spec['name']} ({spec['role']})"
            self._write_disk_locked()

    def select_agent(self, agent_id: str, note: str = "", processing: bool = False, from_ui_click: bool = False) -> None:
        if agent_id not in SPEC_BY_ID:
            return
        with self._lock:
            self.active_agent = agent_id
            self.processing_agent = agent_id if processing else ""
            self.select_ripple_mono = time.monotonic()
            if self.mode != "orbital":
                self.mode = "orbital"
                self.mode_started_mono = time.monotonic()
            spec = SPEC_BY_ID[agent_id]
            self.status_text = note or f"NEURAL LOCK :: {spec['name']} ({spec['role']})"
            self._write_disk_locked()
            cb = self._on_click_cb
        if from_ui_click and cb is not None:
            threading.Thread(target=cb, args=(agent_id,), daemon=True).start()

    def report_latency(self, agent_id: str, latency_ms: float) -> None:
        with self._lock:
            self.last_latency[agent_id] = float(latency_ms)
            if self.processing_agent == agent_id:
                self.processing_agent = ""
            self._write_disk_locked()

    def start_prime(self, query: str = "", from_ui_click: bool = False) -> None:
        with self._lock:
            self.mode = "fusing"
            self.mode_started_mono = time.monotonic()
            self.processing_agent = "jarvis_prime"
            self.synced_agents.clear()
            self.prime_query = (query or "7-Core Parallel Swarm Directive").strip()[:105]
            self.status_text = "MIXING ALL 7 AGENTS -> HYPER-WARP SPIRAL FUSION ENGAGED..."
            self._write_disk_locked()
            cb = self._on_prime_cb
        if from_ui_click and cb is not None:
            threading.Thread(target=cb, args=(), daemon=True).start()

    def agent_synced(self, agent_id: str, latency_ms: float = 0.0) -> None:
        with self._lock:
            self.synced_agents[agent_id] = float(latency_ms)
            self.last_latency[agent_id] = float(latency_ms)
            self.status_text = f"SWARM CONVERGENCE :: {len(self.synced_agents)}/7 CORES SYNCHRONIZED"
            self._write_disk_locked()

    def finish_prime(self, summary: str = "") -> None:
        with self._lock:
            for spec in AGENT_SPECS:
                self.synced_agents.setdefault(spec["id"], 0.0)
            self.processing_agent = ""
            if self.mode != "fusing":
                self.mode = "prime"
            self.status_text = (summary or "J.A.R.V.I.S. PRIME :: ALL 7 AGENTS SYNCHRONIZED")[:110]
            self._write_disk_locked()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "mode": self.mode,
                "mode_started_mono": self.mode_started_mono,
                "active_agent": self.active_agent,
                "processing_agent": self.processing_agent,
                "select_ripple_mono": self.select_ripple_mono,
                "prime_query": self.prime_query,
                "status_text": self.status_text,
                "synced_agents": dict(self.synced_agents),
                "last_latency": dict(self.last_latency),
                "api_calls_today": self.api_calls_today,
                "api_saved_today": self.api_saved_today,
            }

    def launch_popout(self) -> bool:
        with self._lock:
            if self._popout_proc is not None and self._popout_proc.poll() is None:
                return True
            try:
                script = str(Path(__file__).resolve())
                self._popout_proc = subprocess.Popen(
                    [sys.executable, script],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return True
            except Exception:
                return False

    def close_popout(self) -> None:
        with self._lock:
            if self._popout_proc is not None:
                try:
                    self._popout_proc.terminate()
                except Exception:
                    pass
                self._popout_proc = None


HUD_STATE = _SharedHudState()


_QT_OK = False
try:
    try:
        from core.qt.QtCore import QPoint, QPointF, QRectF, Qt, QTimer
        from core.qt.QtGui import (
            QBrush,
            QColor,
            QFont,
            QKeyEvent,
            QLinearGradient,
            QMouseEvent,
            QPainter,
            QPainterPath,
            QPen,
            QRadialGradient,
        )
        from core.qt.QtWidgets import QApplication, QWidget
    except ImportError:
        from PyQt6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer
        from PyQt6.QtGui import (
            QBrush,
            QColor,
            QFont,
            QKeyEvent,
            QLinearGradient,
            QMouseEvent,
            QPainter,
            QPainterPath,
            QPen,
            QRadialGradient,
        )
        from PyQt6.QtWidgets import QApplication, QWidget

    _QT_OK = True
except Exception:
    _QT_OK = False

# Load dedicated VFX Helper (works both as package import and standalone script)
_VFX_MOD: Any = None
try:
    from plugins import _holodex_vfx as _VFX_MOD
except Exception:
    try:
        import _holodex_vfx as _VFX_MOD  # type: ignore
    except Exception:
        _VFX_MOD = None

VFX_OK = _VFX_MOD is not None


if _QT_OK:
    WHITE_CORE = QColor("#F5FCFF")

    def _alpha(c: QColor, a: int) -> QColor:
        out = QColor(c)
        out.setAlpha(max(0, min(255, int(a))))
        return out

    class _HolodexRenderer:
        def __init__(self, show_popout_btn: bool = True, show_close_btn: bool = False) -> None:
            self._show_popout_btn = show_popout_btn
            self._show_close_btn = show_close_btn
            self._vfx = _VFX_MOD.VfxEngine() if _VFX_MOD is not None else None
            self._trails: dict[str, deque[QPointF]] = {a["id"]: deque(maxlen=22) for a in AGENT_SPECS}
            self.node_hits: dict[str, tuple[QPointF, float]] = {}
            self.pill_rects: dict[str, QRectF] = {}
            self.btn_prime = QRectF()
            self.btn_orbit = QRectF()
            self.btn_theme = QRectF()
            self.btn_sfx = QRectF()
            self.btn_popout = QRectF()
            self.btn_close = QRectF()
            self.hovered_agent: str = ""
            self._last_mode: str = "orbital"
            self._boom_fired_for_start: float = -1.0
            self._last_center = QPointF(360.0, 230.0)

        def _colors(self) -> tuple[QColor, QColor, QColor]:
            if self._vfx is not None:
                return self._vfx.palette()
            return QColor("#9D00FF"), QColor("#00F3FF"), QColor("#FF003C")

        def paint(self, p: QPainter, area: QRectF, tt: float) -> None:
            snap = HUD_STATE.snapshot()
            mode = snap["mode"]
            start_mono = float(snap["mode_started_mono"])
            elapsed = max(0.0, tt - start_mono)
            active_id = snap["active_agent"]
            busy_id = snap["processing_agent"]
            synced = snap["synced_agents"]

            primary, secondary, accent = self._colors()

            w, h = float(area.width()), float(area.height())
            cx = area.left() + w * 0.5
            cy = area.top() + h * 0.44
            self._last_center = QPointF(cx, cy)
            scale_ref = min(w, h)

            fusion_prog = 0.0
            shock_progress = -1.0
            if mode == "fusing":
                if self._last_mode != "fusing":
                    for dq in self._trails.values():
                        dq.clear()
                    if self._vfx is not None:
                        self._vfx.sfx.play("charge")
                fusion_prog = min(1.0, elapsed / 1.55)
                if elapsed >= 1.55:
                    mode = "prime"
                    shock_progress = min(1.0, (elapsed - 1.55) / 0.85)
                    # Detonation event fired once per fusion cycle
                    if abs(self._boom_fired_for_start - start_mono) > 0.01:
                        self._boom_fired_for_start = start_mono
                        if self._vfx is not None:
                            self._vfx.trigger_shake(amplitude=10.5, duration=0.45)
                            self._vfx.trigger_burst(cx, cy, secondary, count=30, speed=330.0)
                            self._vfx.trigger_burst(cx, cy, primary, count=22, speed=260.0)
                            self._vfx.sfx.play("boom")
            elif mode == "prime":
                shock_progress = min(1.0, elapsed / 0.85) if elapsed < 0.85 else -1.0
            self._last_mode = snap["mode"]

            p.save()
            try:
                p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

                clip = QPainterPath()
                clip.addRoundedRect(area, 12.0, 12.0)
                p.setClipPath(clip)

                # Apply subtle damped screen-shake on collision impact
                if self._vfx is not None:
                    sx, sy = self._vfx.get_shake_offset(tt)
                    if sx != 0.0 or sy != 0.0:
                        p.translate(sx, sy)

                # 1. Background VFX (Hex Matrix + 3D Hyper-Warp Stars + Beams + Scanline)
                if self._vfx is not None:
                    self._vfx.paint_background(p, area, cx, cy, tt, mode, fusion_prog)
                else:
                    p.fillRect(area, QColor(8, 5, 20, 245))

                # 2. Arc-Reactor Rings + Lock-On Shock Ripple
                rx_base = min(w * 0.37, 275.0)
                ry_base = min(h * 0.25, 132.0)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(_alpha(primary, 125), 1.4, Qt.PenStyle.DashLine))
                p.drawEllipse(QPointF(cx, cy), rx_base, ry_base)

                p.save()
                p.translate(cx, cy)
                p.rotate(tt * 26.0)
                p.setPen(QPen(_alpha(secondary, 165), 2.1))
                arc_r = QRectF(-58.0, -58.0, 116.0, 116.0)
                for seg in range(4):
                    p.drawArc(arc_r, (seg * 90 + 12) * 16, 52 * 16)
                p.restore()

                rip_age = tt - float(snap["select_ripple_mono"])
                if 0.0 <= rip_age <= 0.72:
                    rf = 1.0 - (rip_age / 0.72)
                    rr = 36.0 + (1.0 - rf) * (rx_base * 0.85)
                    p.setPen(QPen(_alpha(secondary, int(235 * rf)), 2.6))
                    p.drawEllipse(QPointF(cx, cy), rr, rr * 0.56)

                # 3. Main Core: Orbital Nodes + Lightning OR J.A.R.V.I.S. PRIME Sphere
                self.node_hits.clear()
                if mode in ("orbital", "fusing"):
                    self._paint_orbital_or_vortex(p, cx, cy, rx_base, ry_base, tt, mode, fusion_prog, active_id, busy_id, primary, secondary)
                else:
                    self._paint_prime_sphere(p, cx, cy, scale_ref, tt, synced, snap["prime_query"], primary, secondary, accent)

                # 4. Detonation Shockwave Rings & Light Flash
                if 0.0 <= shock_progress < 1.0:
                    fade = 1.0 - shock_progress
                    sr = 22.0 + shock_progress * (scale_ref * 0.82)
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.setPen(QPen(_alpha(secondary, int(255 * fade)), 4.6))
                    p.drawEllipse(QPointF(cx, cy), sr, sr)
                    p.setPen(QPen(_alpha(primary, int(220 * fade)), 9.5))
                    p.drawEllipse(QPointF(cx, cy), sr * 0.79, sr * 0.79)
                    if shock_progress < 0.45:
                        fl = int(240 * (1.0 - shock_progress / 0.45))
                        fg = QRadialGradient(cx, cy, scale_ref * 0.58)
                        fg.setColorAt(0.0, _alpha(WHITE_CORE, fl))
                        fg.setColorAt(0.35, _alpha(secondary, int(fl * 0.65)))
                        fg.setColorAt(0.75, _alpha(primary, int(fl * 0.35)))
                        fg.setColorAt(1.0, QColor(0, 0, 0, 0))
                        p.fillRect(area, QBrush(fg))

                # 5. Foreground Physics Sparks + Live CPU/RAM/FPS Telemetry
                vitals_txt = self._vfx.paint_foreground(p, area, tt) if self._vfx is not None else "60 FPS"

                # 6. HUD Controls, Agent Pills & Telemetry Footer
                self._paint_controls(p, area, tt, mode, active_id, busy_id, snap, vitals_txt, primary, secondary, accent)
            finally:
                p.restore()

        def _paint_orbital_or_vortex(
            self,
            p: QPainter,
            cx: float,
            cy: float,
            rx_base: float,
            ry_base: float,
            tt: float,
            mode: str,
            fusion_prog: float,
            active_id: str,
            busy_id: str,
            primary: QColor,
            secondary: QColor,
        ) -> None:
            core_r = 28.0 + (fusion_prog * 48.0 if mode == "fusing" else 3.4 * math.sin(tt * 3.4))
            cg = QRadialGradient(cx, cy, core_r * 2.55)
            cg.setColorAt(0.0, _alpha(WHITE_CORE, 215))
            cg.setColorAt(0.32, _alpha(secondary, 175))
            cg.setColorAt(0.72, _alpha(primary, 110))
            cg.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(cg))
            p.drawEllipse(QPointF(cx, cy), core_r * 2.55, core_r * 2.55)

            ease = 1.0 - (fusion_prog ** 3) if mode == "fusing" else 1.0
            rx, ry = rx_base * ease, ry_base * ease
            spin_angle = tt * 0.58 + (fusion_prog ** 3) * 14.8

            nodes_draw: list[tuple[float, int, dict[str, str], QPointF, float]] = []
            for i, spec in enumerate(AGENT_SPECS):
                ang = spin_angle + i * (math.tau / len(AGENT_SPECS))
                pt = QPointF(cx + math.cos(ang) * rx, cy + math.sin(ang) * ry)
                z = math.sin(ang)
                scale = 0.78 + 0.34 * ((z + 1.0) * 0.5)
                if mode == "fusing":
                    self._trails[spec["id"]].append(pt)
                nodes_draw.append((z, i, spec, pt, scale))

            if mode == "orbital":
                pts_ring = [item[3] for item in nodes_draw]
                for i in range(len(pts_ring)):
                    p1, p2 = pts_ring[i], pts_ring[(i + 1) % len(pts_ring)]
                    p.setPen(QPen(_alpha(primary, 62), 1.0))
                    p.drawLine(p1, p2)
                    frac = (tt * 0.50 + i * 0.17) % 1.0
                    qp = QPointF(p1.x() + (p2.x() - p1.x()) * frac, p1.y() + (p2.y() - p1.y()) * frac)
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(_alpha(secondary, 195))
                    p.drawEllipse(qp, 2.2, 2.2)

            nodes_draw.sort(key=lambda item: item[0])
            center_pt = QPointF(cx, cy)

            for _z, idx, spec, pt, scale in nodes_draw:
                aid = spec["id"]
                col = QColor(spec["color"])
                is_active = aid == active_id
                is_hover = aid == self.hovered_agent
                is_busy = aid == busy_id
                rad = (23.5 if is_active else 18.0) * scale * (1.16 if is_hover else 1.0)
                self.node_hits[aid] = (pt, rad)

                if mode == "fusing":
                    trail_pts = list(self._trails[aid])
                    for k in range(1, len(trail_pts)):
                        frac = k / len(trail_pts)
                        p.setPen(QPen(_alpha(col, int(245 * frac)), 1.6 + 5.5 * frac))
                        p.drawLine(trail_pts[k - 1], trail_pts[k])
                    if self._vfx is not None:
                        self._vfx.paint_lightning(p, pt, center_pt, col, tt, intensity=0.9 + fusion_prog * 0.7, segments=7)
                    else:
                        p.setPen(QPen(_alpha(primary, 155), 1.9))
                        p.drawLine(pt, center_pt)
                else:
                    if (is_active or is_busy) and self._vfx is not None:
                        self._vfx.paint_lightning(p, center_pt, pt, col, tt, intensity=0.85 if is_busy else 0.55, segments=7)
                    else:
                        p.setPen(QPen(_alpha(col, 48), 1.0))
                        p.drawLine(center_pt, pt)

                ng = QRadialGradient(pt, rad * 2.4)
                ng.setColorAt(0.0, _alpha(WHITE_CORE, 248))
                ng.setColorAt(0.28, _alpha(col, 232))
                ng.setColorAt(0.68, _alpha(col, 85))
                ng.setColorAt(1.0, QColor(0, 0, 0, 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(ng))
                p.drawEllipse(pt, rad * 2.4, rad * 2.4)

                p.setBrush(_alpha(col, 242))
                p.drawEllipse(pt, rad * 0.56, rad * 0.56)

                # Stark Targeting Reticle on active or hovered node
                if (is_active or is_hover) and self._vfx is not None and mode == "orbital":
                    self._vfx.paint_targeting_reticle(p, pt, rad, WHITE_CORE if is_hover else col, tt, locked=is_active)

                if is_busy:
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.setPen(QPen(WHITE_CORE, 2.4))
                    rs = QRectF(pt.x() - rad * 1.55, pt.y() - rad * 1.55, rad * 3.1, rad * 3.1)
                    p.drawArc(rs, int((tt * 360.0) % 360) * 16, 115 * 16)

                if mode == "orbital":
                    p.setPen(_alpha(WHITE_CORE, 250 if (is_active or is_hover) else 210))
                    p.setFont(QFont("Segoe UI", 8 if is_active else 7, QFont.Weight.Bold))
                    p.drawText(QRectF(pt.x() - 58.0, pt.y() + rad + 5.0, 116.0, 16.0), Qt.AlignmentFlag.AlignCenter, f"[{idx + 1}] {spec['name']}")
                    p.setPen(_alpha(col, 210))
                    p.setFont(QFont("Segoe UI", 6))
                    p.drawText(QRectF(pt.x() - 68.0, pt.y() + rad + 19.0, 136.0, 14.0), Qt.AlignmentFlag.AlignCenter, spec["role"])

        def _paint_prime_sphere(
            self,
            p: QPainter,
            cx: float,
            cy: float,
            scale_ref: float,
            tt: float,
            synced: dict[str, float],
            prime_query: str,
            primary: QColor,
            secondary: QColor,
            accent: QColor,
        ) -> None:
            sr = min(scale_ref * 0.21, 120.0) * (1.0 + 0.055 * math.sin(tt * 4.5))
            center_pt = QPointF(cx, cy)

            aura = QRadialGradient(cx, cy, sr * 2.45)
            aura.setColorAt(0.0, _alpha(WHITE_CORE, 252))
            aura.setColorAt(0.24, _alpha(secondary, 232))
            aura.setColorAt(0.55, _alpha(primary, 178))
            aura.setColorAt(0.82, _alpha(accent, 68))
            aura.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(aura))
            p.drawEllipse(center_pt, sr * 2.45, sr * 2.45)

            p.setBrush(Qt.BrushStyle.NoBrush)
            for col, width, aspect, deg in (
                (secondary, 2.3, 0.34, tt * 62.0),
                (primary, 2.5, 0.62, -tt * 48.0),
                (accent, 1.9, 0.24, tt * 88.0),
            ):
                p.save()
                p.translate(cx, cy)
                p.rotate(deg)
                p.setPen(QPen(_alpha(col, 225), width))
                p.drawEllipse(QPointF(0.0, 0.0), sr * 1.24, sr * aspect)
                p.restore()

            # 7 Orbiting Synced Pips shooting live plasma lightning into PRIME core
            for i, spec in enumerate(AGENT_SPECS):
                ang = tt * 1.55 + i * (math.tau / len(AGENT_SPECS))
                px = cx + math.cos(ang) * (sr * 1.60)
                py = cy + math.sin(ang) * (sr * 0.78)
                pip_pt = QPointF(px, py)
                col = QColor(spec["color"])
                is_sync = spec["id"] in synced
                if is_sync and self._vfx is not None and (i % 2 == int(tt * 3) % 2):
                    self._vfx.paint_lightning(p, pip_pt, center_pt, col, tt, intensity=0.55, segments=6)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(_alpha(col, 255 if is_sync else 125))
                p.drawEllipse(pip_pt, 6.8 if is_sync else 4.2, 6.8 if is_sync else 4.2)
                p.setPen(_alpha(col, 230))
                p.setFont(QFont("Consolas", 7, QFont.Weight.Bold))
                ms = synced.get(spec["id"], 0.0)
                lbl = f"{spec['short']} {int(ms)}ms" if ms > 0 else spec["short"]
                p.drawText(QRectF(px - 48.0, py + 7.0, 96.0, 14.0), Qt.AlignmentFlag.AlignCenter, lbl)

            title_rect = QRectF(cx - 270.0, cy - 28.0, 540.0, 42.0)
            tf = QFont("Segoe UI", 24 if scale_ref < 560 else 29, QFont.Weight.Black)
            tf.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 5.2)
            p.setFont(tf)
            for dx, dy, col in ((-2, 0, primary), (2, 0, secondary), (0, 2, accent)):
                p.setPen(_alpha(col, 185))
                p.drawText(title_rect.translated(dx, dy), Qt.AlignmentFlag.AlignCenter, "J.A.R.V.I.S. PRIME")
            p.setPen(WHITE_CORE)
            p.drawText(title_rect, Qt.AlignmentFlag.AlignCenter, "J.A.R.V.I.S. PRIME")

            sf = QFont("Segoe UI", 9, QFont.Weight.Bold)
            sf.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 3.8)
            p.setFont(sf)
            p.setPen(secondary)
            p.drawText(QRectF(cx - 240.0, cy + 16.0, 480.0, 20.0), Qt.AlignmentFlag.AlignCenter, "7-CORE SWARM SYNCHRONIZED")

            if prime_query:
                p.setFont(QFont("Segoe UI", 8))
                p.setPen(_alpha(WHITE_CORE, 215))
                p.drawText(QRectF(cx - 290.0, cy + sr * 1.18, 580.0, 20.0), Qt.AlignmentFlag.AlignCenter, f"DIRECTIVE: {prime_query}")

        def _paint_controls(
            self,
            p: QPainter,
            area: QRectF,
            tt: float,
            mode: str,
            active_id: str,
            busy_id: str,
            snap: dict[str, Any],
            vitals_txt: str,
            primary: QColor,
            secondary: QColor,
            accent: QColor,
        ) -> None:
            top_y = area.top() + 10.0
            rx = area.right() - 12.0

            if self._show_close_btn:
                self.btn_close = QRectF(rx - 28.0, top_y, 28.0, 24.0)
                p.setPen(QPen(_alpha(accent, 220), 1.2))
                p.setBrush(_alpha(accent, 65))
                p.drawRoundedRect(self.btn_close, 5.0, 5.0)
                p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
                p.setPen(WHITE_CORE)
                p.drawText(self.btn_close, Qt.AlignmentFlag.AlignCenter, "×")
                rx -= 34.0
            else:
                self.btn_close = QRectF()

            if self._show_popout_btn:
                self.btn_popout = QRectF(rx - 76.0, top_y, 76.0, 24.0)
                p.setPen(QPen(_alpha(secondary, 195), 1.1))
                p.setBrush(_alpha(primary, 65))
                p.drawRoundedRect(self.btn_popout, 5.0, 5.0)
                p.setFont(QFont("Segoe UI", 7, QFont.Weight.Bold))
                p.setPen(WHITE_CORE)
                p.drawText(self.btn_popout, Qt.AlignmentFlag.AlignCenter, "⤢ POPOUT")
                rx -= 82.0
            else:
                self.btn_popout = QRectF()

            # SFX Toggle Button
            sfx_on = bool(self._vfx and self._vfx.sfx.enabled)
            self.btn_sfx = QRectF(rx - 62.0, top_y, 62.0, 24.0)
            p.setPen(QPen(_alpha(secondary if sfx_on else primary, 185), 1.1))
            p.setBrush(_alpha(secondary if sfx_on else primary, 55 if sfx_on else 22))
            p.drawRoundedRect(self.btn_sfx, 5.0, 5.0)
            p.setFont(QFont("Segoe UI", 7, QFont.Weight.Bold))
            p.setPen(WHITE_CORE if sfx_on else _alpha(WHITE_CORE, 150))
            p.drawText(self.btn_sfx, Qt.AlignmentFlag.AlignCenter, "🔊 SFX" if sfx_on else "🔇 MUTE")
            rx -= 68.0

            # Theme Cycle Button
            t_lbl = self._vfx.theme_name if self._vfx is not None else "UV-NEON"
            self.btn_theme = QRectF(rx - 88.0, top_y, 88.0, 24.0)
            p.setPen(QPen(_alpha(primary, 210), 1.2))
            p.setBrush(_alpha(primary, 65))
            p.drawRoundedRect(self.btn_theme, 5.0, 5.0)
            p.setPen(WHITE_CORE)
            p.drawText(self.btn_theme, Qt.AlignmentFlag.AlignCenter, f"◈ {t_lbl}")
            rx -= 94.0

            # Orbit Button
            self.btn_orbit = QRectF(rx - 72.0, top_y, 72.0, 24.0)
            p.setPen(QPen(_alpha(secondary, 215 if mode == "orbital" else 140), 1.2))
            p.setBrush(_alpha(secondary, 65 if mode == "orbital" else 28))
            p.drawRoundedRect(self.btn_orbit, 5.0, 5.0)
            p.setPen(WHITE_CORE)
            p.drawText(self.btn_orbit, Qt.AlignmentFlag.AlignCenter, "◎ ORBIT")
            rx -= 78.0

            # MIX ALL 7 (PRIME) Button
            self.btn_prime = QRectF(rx - 126.0, top_y, 126.0, 24.0)
            is_pm = mode in ("fusing", "prime")
            p.setPen(QPen(_alpha(accent if is_pm else primary, 240), 1.4))
            p.setBrush(_alpha(accent if is_pm else primary, 100))
            p.drawRoundedRect(self.btn_prime, 5.0, 5.0)
            p.setPen(WHITE_CORE)
            p.drawText(self.btn_prime, Qt.AlignmentFlag.AlignCenter, "⚡ MIX ALL 7 (PRIME)")

            # Top-Left Title + Live System Vitals Strip
            p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            p.setPen(secondary)
            p.drawText(QRectF(area.left() + 14.0, top_y - 2.0, 220.0, 15.0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "HOLODEX VFX // 7 STARK CORES")
            p.setFont(QFont("Consolas", 7))
            p.setPen(_alpha(WHITE_CORE, 190))
            p.drawText(QRectF(area.left() + 14.0, top_y + 13.0, 220.0, 14.0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, vitals_txt)
            ac = int(snap.get("api_calls_today", 0))
            asv = int(snap.get("api_saved_today", 0))
            arect = QRectF(area.left() + 14.0, top_y + 30.0, 182.0, 18.0)
            p.setPen(QPen(_alpha(secondary, 160), 1.0))
            p.setBrush(QColor(12, 6, 28, 190))
            p.drawRoundedRect(arect, 4.0, 4.0)
            p.setFont(QFont("Consolas", 7, QFont.Weight.Bold))
            p.setPen(_alpha(secondary, 235))
            p.drawText(arect, Qt.AlignmentFlag.AlignCenter, f"API TODAY: {ac} ? CACHED: {asv}")

            # Bottom Clickable 7-Agent Selector Dock
            pill_y = area.bottom() - 62.0
            gap = 6.0
            usable_w = area.width() - 24.0
            pill_w = (usable_w - gap * (len(AGENT_SPECS) - 1)) / len(AGENT_SPECS)
            self.pill_rects.clear()
            for i, spec in enumerate(AGENT_SPECS):
                aid = spec["id"]
                col = QColor(spec["color"])
                rect = QRectF(area.left() + 12.0 + i * (pill_w + gap), pill_y, pill_w, 24.0)
                self.pill_rects[aid] = rect
                sel = (aid == active_id) and (mode == "orbital")
                p.setPen(QPen(_alpha(col, 245 if sel else 135), 1.6 if sel else 1.0))
                p.setBrush(_alpha(col, 90 if sel else 28))
                p.drawRoundedRect(rect, 5.0, 5.0)
                p.setFont(QFont("Segoe UI", 7, QFont.Weight.Bold))
                p.setPen(WHITE_CORE if sel else _alpha(WHITE_CORE, 200))
                p.drawText(rect, Qt.AlignmentFlag.AlignCenter, spec["short"])

            # Bottom Status + Equalizer Telemetry Bar
            bar = QRectF(area.left() + 12.0, area.bottom() - 32.0, area.width() - 24.0, 22.0)
            p.setPen(QPen(_alpha(primary, 155), 1.0))
            p.setBrush(QColor(15, 8, 32, 205))
            p.drawRoundedRect(bar, 5.0, 5.0)
            p.setFont(QFont("Consolas", 8))
            p.setPen(_alpha(WHITE_CORE, 232))
            p.drawText(bar.adjusted(10.0, 0.0, -90.0, 0.0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, snap["status_text"])

            amp = 1.0 if (busy_id or mode != "orbital") else 0.36
            eq_x = bar.right() - 80.0
            eq_mid = bar.bottom() - 3.0
            act_col = QColor(SPEC_BY_ID.get(active_id, AGENT_SPECS[0])["color"])
            for b in range(10):
                bh = 3.0 + 13.0 * amp * (0.5 + 0.5 * math.sin(tt * (7.2 + b * 0.5) + b * 0.8))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(_alpha(act_col if b % 2 == 0 else primary, 230))
                p.drawRoundedRect(QRectF(eq_x + b * 7.2, eq_mid - bh, 4.5, bh), 1.5, 1.5)

        def handle_click(self, pt: QPointF) -> str:
            if self._show_close_btn and self.btn_close.contains(pt):
                return "close"
            if self._show_popout_btn and self.btn_popout.contains(pt):
                if self._vfx is not None:
                    self._vfx.sfx.play("click")
                HUD_STATE.launch_popout()
                return "popout"
            if self.btn_sfx.contains(pt):
                if self._vfx is not None:
                    self._vfx.toggle_sfx()
                return "sfx"
            if self.btn_theme.contains(pt):
                if self._vfx is not None:
                    tname = self._vfx.cycle_theme()
                    primary, _, _ = self._vfx.palette()
                    self._vfx.trigger_burst(pt.x(), pt.y(), primary, count=16, speed=180.0)
                    HUD_STATE.open_orbital(status=f"THEME SHIFTED :: {tname} VFX MATRIX ACTIVE")
                return "theme"
            if self.btn_prime.contains(pt):
                HUD_STATE.start_prime("Manual Holodex MIX-ALL-7 PRIME Fusion", from_ui_click=True)
                return "prime"
            if self.btn_orbit.contains(pt):
                if self._vfx is not None:
                    self._vfx.sfx.play("click")
                HUD_STATE.open_orbital()
                return "orbit"
            for aid, rect in self.pill_rects.items():
                if rect.contains(pt):
                    self._select_with_fx(aid, pt)
                    return f"select:{aid}"
            for aid, (center, rad) in self.node_hits.items():
                if math.hypot(pt.x() - center.x(), pt.y() - center.y()) <= rad + 14.0:
                    self._select_with_fx(aid, center)
                    return f"select:{aid}"
            return ""

        def _select_with_fx(self, aid: str, origin: QPointF) -> None:
            HUD_STATE.select_agent(aid, from_ui_click=True)
            if self._vfx is not None:
                col = QColor(SPEC_BY_ID[aid]["color"])
                self._vfx.trigger_burst(origin.x(), origin.y(), col, count=20, speed=210.0)
                self._vfx.sfx.play("lock")

        def update_hover(self, pt: QPointF) -> bool:
            found = ""
            for aid, rect in self.pill_rects.items():
                if rect.contains(pt):
                    found = aid
                    break
            if not found:
                for aid, (center, rad) in self.node_hits.items():
                    if math.hypot(pt.x() - center.x(), pt.y() - center.y()) <= rad + 14.0:
                        found = aid
                        break
            self.hovered_agent = found
            return bool(
                found
                or self.btn_prime.contains(pt)
                or self.btn_orbit.contains(pt)
                or self.btn_theme.contains(pt)
                or self.btn_sfx.contains(pt)
                or (self._show_popout_btn and self.btn_popout.contains(pt))
                or (self._show_close_btn and self.btn_close.contains(pt))
            )

    class StandaloneHolodexWindow(QWidget):
        def __init__(self) -> None:
            super().__init__(None)
            self.setWindowTitle("J.A.R.V.I.S. // UV-NEON HOLODEX PRO")
            self.setWindowFlags(
                Qt.WindowType.Window
                | Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
            )
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.setMouseTracking(True)
            self.resize(1040, 660)
            screen = QApplication.primaryScreen()
            if screen is not None:
                g = screen.availableGeometry()
                self.move(g.x() + (g.width() - self.width()) // 2, g.y() + (g.height() - self.height()) // 2)

            self._renderer = _HolodexRenderer(show_popout_btn=False, show_close_btn=True)
            self._drag_offset: QPoint | None = None
            self._poll_counter = 0

            self._timer = QTimer(self)
            self._timer.setInterval(16)
            self._timer.timeout.connect(self._tick)
            self._timer.start()

        def _tick(self) -> None:
            self._poll_counter += 1
            if self._poll_counter % 10 == 0:
                HUD_STATE.sync_from_disk_if_changed()
            self.update()

        def mouseMoveEvent(self, event: QMouseEvent) -> None:
            pos = event.position()
            if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
                self.move(event.globalPosition().toPoint() - self._drag_offset)
                return
            over = self._renderer.update_hover(pos)
            self.setCursor(Qt.CursorShape.PointingHandCursor if over else Qt.CursorShape.ArrowCursor)

        def mousePressEvent(self, event: QMouseEvent) -> None:
            if event.button() != Qt.MouseButton.LeftButton:
                return
            pos = event.position()
            act = self._renderer.handle_click(pos)
            if act == "close":
                self.close()
                return
            if not act and pos.y() <= 46.0:
                self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

        def mouseReleaseEvent(self, event: QMouseEvent) -> None:
            self._drag_offset = None

        def keyPressEvent(self, event: QKeyEvent) -> None:
            k = event.key()
            if k == Qt.Key.Key_Escape:
                self.close()
            elif k == Qt.Key.Key_Space:
                if HUD_STATE.snapshot()["mode"] == "orbital":
                    HUD_STATE.start_prime("Keyboard PRIME Fusion", from_ui_click=True)
                else:
                    HUD_STATE.open_orbital()
            elif k == Qt.Key.Key_T and self._renderer._vfx is not None:
                tname = self._renderer._vfx.cycle_theme()
                HUD_STATE.open_orbital(status=f"THEME SHIFTED :: {tname} VFX MATRIX ACTIVE")
            elif k == Qt.Key.Key_M and self._renderer._vfx is not None:
                self._renderer._vfx.toggle_sfx()
            elif Qt.Key.Key_1 <= k <= Qt.Key.Key_7:
                aid = AGENT_SPECS[int(k - Qt.Key.Key_1)]["id"]
                self._renderer._select_with_fx(aid, self._renderer._last_center)

        def paintEvent(self, _event) -> None:
            p = QPainter(self)
            area = QRectF(8.0, 8.0, float(self.width()) - 16.0, float(self.height()) - 16.0)
            self._renderer.paint(p, area, time.monotonic())
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            primary, secondary, accent = self._renderer._colors()
            bg = QLinearGradient(area.topLeft(), area.bottomRight())
            bg.setColorAt(0.0, primary)
            bg.setColorAt(0.5, secondary)
            bg.setColorAt(1.0, accent)
            p.setPen(QPen(QBrush(bg), 2.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(area, 12.0, 12.0)


HOLODESK_PANEL_OK = False
try:
    if _QT_OK:
        try:
            from plugins import _holo_desk_core as _D
        except ImportError:
            import _holo_desk_core as _D  # type: ignore

        class HolodexPanel(_D.Panel):
            kind = "holodex"
            title = "Holodex // 7-Core Stark Swarm"
            size = (760.0, 540.0)
            refresh = 3600.0

            def __init__(self, *args: Any, **kwargs: Any) -> None:
                super().__init__(*args, **kwargs)
                self._renderer = _HolodexRenderer(show_popout_btn=True, show_close_btn=False)

            def load(self) -> dict[str, Any]:
                return {}

            def describe(self) -> str:
                s = HUD_STATE.snapshot()
                return f"UV-Neon Holodex ({s['mode']}): active agent {s['active_agent']}."

            def tap(self, pt: Any) -> None:
                try:
                    self._renderer.handle_click(QPointF(float(pt.x()), float(pt.y())))
                except Exception:
                    pass

            def on_click(self, pt: Any) -> None:
                self.tap(pt)

            def paint_body(self, p: Any, body: Any, t: Any) -> None:
                try:
                    HUD_STATE.sync_from_disk_if_changed()
                    self._renderer.paint(p, body, time.monotonic())
                except Exception:
                    pass

        _D.register_panel("holodex", "Holodex", "✦", HolodexPanel)
        HOLODESK_PANEL_OK = True
except Exception as _reg_err:
    print(f"[Holodex] Holo Desk registration skipped: {_reg_err}")
    HOLODESK_PANEL_OK = False


def show_holodex_hud(player: Any = None, session_memory: Any = None, force_popout: bool = False) -> str:
    if force_popout:
        ok = HUD_STATE.launch_popout()
        return "Standalone UV/Neon Holodex popout window launched." if ok else "Could not launch popout window."

    if HOLODESK_PANEL_OK:
        try:
            try:
                from plugins import holo_desk as HD
            except ImportError:
                import holo_desk as HD  # type: ignore

            res = HD.run({"action": "show", "panel": "holodex"}, player, session_memory)
            if not (isinstance(res, str) and res.startswith("status=failed")):
                return "UV/Neon Holodex is now LIVE inside Mark 59 Holo Desk (click any node or MIX ALL 7)."
        except Exception:
            pass

    if HUD_STATE.launch_popout():
        return "UV/Neon Holodex launched in standalone fullscreen-style HUD window."
    return "Holodex state updated (no active GUI renderer found)."


if __name__ == "__main__":
    if not _QT_OK:
        print("PyQt6 not installed.")
        sys.exit(1)
    app = QApplication(sys.argv)
    win = StandaloneHolodexWindow()
    win.showNormal()
    win.raise_()
    win.activateWindow()
    sys.exit(app.exec())