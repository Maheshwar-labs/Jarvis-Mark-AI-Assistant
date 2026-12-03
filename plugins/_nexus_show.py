"""
plugins/_nexus_show.py — Wing 5 (SHOW) Holo Desk panels for JARVIS NEXUS.

WHAT IT IS
    Registers three interactive Holo Desk panels via plugins._holo_desk_core:
      1. nexus_hub   — Rotating 3D 5-wing constellation with wing selection
                       and one-tap Offline Demo launch.
      2. nexus_storm — Live neural network showing in-flight model calls as
                       glowing neurons that pulse while thinking and fire on return.
      3. nexus_fuel  — Arc-reactor style gauge of ESTIMATED local quota usage
                       (cyan -> amber -> red) with tap controls for Eco/Balanced/Overdrive.

HOW TO USE IT
    Registered automatically when plugins/nexus.py loads (or on first call).
    Open via Holo Desk dock or by asking JARVIS to show Nexus Hub / Storm / Fuel.

WHAT IT DOES NOT DO
    • Never makes any model or network call inside paint_body() or step().
    • Never creates Qt widgets off the Qt main thread.
    • Never displays Fuel Gauge numbers as official Google account quota.

WHAT TO KNOW BEFORE TRUSTING IT
    Targets ~30 fps on ordinary laptops using precomputed geometry, capped
    star/synapse counts, and automatic detail reduction if a frame exceeds 22 ms.
"""
from __future__ import annotations

import math
import time
from typing import Any, Optional

from plugins import _nexus_core as core

# ── Precomputed Static Geometry (zero per-frame heap churn) ──────────────────

_WINGS = (
    ("THINK", "Council · Futures · Debate · Premortem · Blindspot", (0.0, 0.92, 0.20)),
    ("CREATE", "Idea-to-Pitch · Story Engine · Idea Galaxy", (0.88, 0.28, 0.35)),
    ("PERCEIVE", "Object Whisperer · Screen Coach · Whiteboard", (0.55, -0.78, -0.25)),
    ("GROW", "Mission Planner · Skill Tree · Decision Diary", (-0.55, -0.78, 0.30)),
    ("SHOW", "Nexus Hub · Neural Storm · Fuel Gauge · Show-Off", (-0.88, 0.28, -0.35)),
)

_CONSTELLATION_EDGES = ((0, 1), (1, 2), (2, 3), (3, 4), (4, 0), (0, 2), (1, 4))

# 28 deterministic idle shimmer stars in normalized [-1, 1] panel coords
_STARS = tuple(
    (
        ((i * 73 + 19) % 100) / 100.0,
        ((i * 41 + 37) % 100) / 100.0,
        (i % 7) * 0.9,
        1.0 + (i % 3) * 0.5,
    )
    for i in range(28)
)

# Precomputed 14-neuron neural storm topology in normalized [0..1] coords
_STORM_NET = (
    (0.14, 0.28), (0.14, 0.52), (0.14, 0.76),
    (0.38, 0.20), (0.38, 0.42), (0.38, 0.64), (0.38, 0.84),
    (0.64, 0.24), (0.64, 0.50), (0.64, 0.76),
    (0.86, 0.36), (0.86, 0.64),
    (0.50, 0.50), (0.26, 0.50),
)

_STORM_LINKS = (
    (0, 3), (0, 4), (1, 4), (1, 5), (1, 13), (2, 5), (2, 6),
    (3, 7), (4, 7), (4, 8), (4, 12), (5, 8), (5, 9), (6, 9),
    (7, 10), (8, 10), (8, 11), (9, 11), (12, 8), (13, 4), (13, 5),
)

_REGISTERED = False
_PANEL_CLASSES: dict[str, Any] = {}


def _project_point(x: float, y: float, z: float, yaw: float, pitch: float) -> tuple[float, float, float]:
    cy, sy = math.cos(yaw), math.sin(yaw)
    cp, sp = math.cos(pitch), math.sin(pitch)
    x1 = x * cy + z * sy
    z1 = -x * sy + z * cy
    y2 = y * cp - z1 * sp
    z2 = y * sp + z1 * cp
    persp = 2.8 / (2.8 + z2)
    return x1 * persp, y2 * persp, z2


def _build_panels():
    """Lazily construct Panel subclasses bound to plugins._holo_desk_core."""
    global _PANEL_CLASSES
    if _PANEL_CLASSES:
        return _PANEL_CLASSES

    from PyQt6.QtCore import QPointF, QRectF, Qt
    from PyQt6.QtGui import QBrush, QColor, QPen
    from plugins import _holo_desk_core as hd

    PanelBase = hd.Panel
    _font = hd._font
    CYAN = hd.CYAN
    CYAN_DIM = hd.CYAN_DIM
    TEXT = hd.TEXT
    TEXT_DIM = hd.TEXT_DIM
    GREEN = hd.GREEN
    AMBER = hd.AMBER
    RED = hd.RED

    def _c(col: QColor, alpha: int) -> QColor:
        q = QColor(col)
        q.setAlpha(max(0, min(255, int(alpha))))
        return q

    class _AdaptivePanel(PanelBase):
        """Base for NEXUS panels: throttles simulation to ~30 fps and drops
        secondary visual effects if paint time exceeds 22 ms."""

        refresh = -1.0  # disable Holo Desk auto-load threads; panels read fast memory snapshots

        def __init__(self, x: float, y: float, **options):
            super().__init__(x, y, **options)
            self._acc_dt = 0.0
            self._anim_t = 0.0
            self._low_detail = False
            self._closed = False
            self._hit_boxes: list[tuple[QRectF, str]] = []

        def step(self, dt: float) -> None:
            if self._closed:
                return
            self._acc_dt += dt
            if self._acc_dt >= (1.0 / 30.0):
                self._anim_t += min(0.1, self._acc_dt)
                self._acc_dt = 0.0

        def close(self) -> None:
            self._closed = True
            self._hit_boxes.clear()
            super().close()

        def _measure_quality(self, t0: float) -> None:
            ms = (time.perf_counter() - t0) * 1000.0
            if ms > 22.0:
                self._low_detail = True
            elif ms < 10.0:
                self._low_detail = False

    # ── 15. NEXUS HUB (3D 5-Wing Constellation) ──────────────────────────────

    class NexusHubPanel(_AdaptivePanel):
        kind = "nexus_hub"
        title = "NEXUS HUB"
        size = (440.0, 320.0)

        def __init__(self, x: float, y: float, **options):
            super().__init__(x, y, **options)
            self._yaw = 0.25
            self._pitch = 0.28
            self._selected = 0
            self._hover_idx = -1
            self._node_pts: list[tuple[float, float, int]] = []
            self._demo_chip = QRectF()

        def step(self, dt: float) -> None:
            prev = self._anim_t
            super().step(dt)
            if self._anim_t != prev:
                self._yaw += (self._anim_t - prev) * 0.32

        def twist(self, angle: float) -> None:
            self._yaw += float(angle) * 0.04

        def point_at(self, pt: Optional[QPointF]) -> None:
            if pt is None:
                self._hover_idx = -1
                return
            best, best_d = -1, 30.0
            for nx, ny, idx in self._node_pts:
                d = math.hypot(pt.x() - nx, pt.y() - ny)
                if d < best_d:
                    best, best_d = idx, d
            self._hover_idx = best

        def tap(self, pt: QPointF) -> None:
            if self._demo_chip.contains(pt):
                trigger_offline_demo(None)
                return
            for nx, ny, idx in self._node_pts:
                if math.hypot(pt.x() - nx, pt.y() - ny) <= 30.0:
                    self._selected = idx
                    return

        def state(self) -> dict:
            return {"selected": int(self._selected)}

        def describe(self) -> str:
            wname, desc, _ = _WINGS[self._selected]
            return f"Nexus Hub focusing on {wname} wing: {desc}."

        def paint_body(self, p, body: QRectF, t: float) -> None:
            t0 = time.perf_counter()
            cx = body.left() + body.width() * 0.50
            cy = body.top() + body.height() * 0.43
            scale = min(body.width(), body.height()) * 0.34

            # Idle star shimmer (skipped in adaptive low-detail mode)
            if not self._low_detail:
                p.setPen(Qt.PenStyle.NoPen)
                for sx, sy, phase, sr in _STARS:
                    a = int(40 + 75 * (0.5 + 0.5 * math.sin(self._anim_t * 1.8 + phase)))
                    p.setBrush(QBrush(_c(CYAN, a)))
                    px = body.left() + sx * body.width()
                    py = body.top() + sy * (body.height() - 62.0)
                    p.drawEllipse(QPointF(px, py), sr, sr)

            # Project 5 wing coordinates
            proj: list[tuple[float, float, float]] = []
            for _nm, _d, (wx, wy, wz) in _WINGS:
                px, py, pz = _project_point(wx, wy, wz, self._yaw, self._pitch)
                proj.append((cx + px * scale, cy - py * scale, pz))

            # Constellation lines
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(_c(CYAN_DIM, 130), 1.3))
            for a_i, b_i in _CONSTELLATION_EDGES:
                ax, ay, _ = proj[a_i]
                bx, by, _ = proj[b_i]
                p.drawLine(QPointF(ax, ay), QPointF(bx, by))

            # Draw nodes back-to-front
            order = sorted(range(len(_WINGS)), key=lambda i: -proj[i][2])
            self._node_pts = []
            p.setFont(_font(10.0, bold=True))
            for idx in order:
                nx, ny, nz = proj[idx]
                self._node_pts.append((nx, ny, idx))
                sel = (idx == self._selected)
                hov = (idx == self._hover_idx)
                rad = 12.0 if sel else (10.0 if hov else 8.0)
                col = GREEN if sel else (AMBER if hov else CYAN)
                if not self._low_detail:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QBrush(_c(col, 55 if sel else 32)))
                    p.drawEllipse(QPointF(nx, ny), rad * 1.9, rad * 1.9)
                p.setBrush(QBrush(_c(col, 215)))
                p.setPen(QPen(_c(TEXT, 230), 1.4 if sel else 1.0))
                p.drawEllipse(QPointF(nx, ny), rad, rad)
                p.setPen(_c(TEXT if sel else CYAN, 240))
                p.drawText(QRectF(nx - 46, ny + rad + 2, 92, 16), Qt.AlignmentFlag.AlignCenter, _WINGS[idx][0])

            # Footer card for selected wing + Offline Demo chip
            wname, wdesc, _ = _WINGS[self._selected]
            fy = body.bottom() - 56.0
            p.setPen(QPen(_c(CYAN_DIM, 140), 1.0))
            p.setBrush(QBrush(QColor(8, 18, 28, 180)))
            p.drawRoundedRect(QRectF(body.left() + 8, fy, body.width() - 16, 48), 6, 6)

            p.setFont(_font(10.5, bold=True))
            p.setPen(CYAN)
            p.drawText(QRectF(body.left() + 16, fy + 4, body.width() - 125, 18),
                       Qt.AlignmentFlag.AlignLeft, f"WING: {wname}")
            p.setFont(_font(9.0))
            p.setPen(TEXT_DIM)
            p.drawText(QRectF(body.left() + 16, fy + 24, body.width() - 125, 20),
                       Qt.AlignmentFlag.AlignLeft, wdesc)

            self._demo_chip = QRectF(body.right() - 104, fy + 9, 88, 30)
            p.setPen(QPen(_c(GREEN, 200), 1.2))
            p.setBrush(QBrush(_c(GREEN, 42)))
            p.drawRoundedRect(self._demo_chip, 5, 5)
            p.setFont(_font(9.0, bold=True))
            p.setPen(TEXT)
            p.drawText(self._demo_chip, Qt.AlignmentFlag.AlignCenter, "DEMO")

            self._measure_quality(t0)

    # ── 16. NEURAL STORM (Live In-Flight Thinking Visualizer) ────────────────

    class NeuralStormPanel(_AdaptivePanel):
        kind = "nexus_storm"
        title = "NEURAL STORM"
        size = (440.0, 300.0)

        def describe(self) -> str:
            snap = core.STORM.snapshot()
            return f"Neural Storm: {snap['in_flight']} active call(s), task '{snap['task'] or 'idle'}'."

        def paint_body(self, p, body: QRectF, t: float) -> None:
            t0 = time.perf_counter()
            snap = core.STORM.snapshot()
            fuel = core.GOVERNOR.estimate_fuel()
            in_flight = snap["in_flight"]
            nodes = snap["nodes"]

            # Top telemetry header
            hdr = QRectF(body.left() + 10, body.top() + 4, body.width() - 20, 24)
            p.setFont(_font(9.5, bold=True))
            p.setPen(GREEN if in_flight > 0 else CYAN)
            left_lbl = f"DEPTH: {fuel['depth']}  ·  ACTIVE: {in_flight}"
            p.drawText(hdr, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, left_lbl)
            p.setPen(AMBER if in_flight > 0 else TEXT_DIM)
            right_lbl = f"{snap['elapsed']:.1f}s" if in_flight > 0 else "IDLE"
            p.drawText(hdr, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, right_lbl)

            # Graph region
            area = QRectF(body.left() + 14, body.top() + 34, body.width() - 28, body.height() - 88)
            pts = [(area.left() + nx * area.width(), area.top() + ny * area.height()) for nx, ny in _STORM_NET]

            # Synaptic links + travelling signal sparks
            for idx, (a_i, b_i) in enumerate(_STORM_LINKS):
                ax, ay = pts[a_i]
                bx, by = pts[b_i]
                alpha = 115 if in_flight > 0 else 50
                p.setPen(QPen(_c(CYAN, alpha), 1.2))
                p.drawLine(QPointF(ax, ay), QPointF(bx, by))
                if in_flight > 0 and not self._low_detail and (idx % 2 == 0):
                    prog = (self._anim_t * (1.2 + (idx % 3) * 0.35) + idx * 0.21) % 1.0
                    sx = ax + (bx - ax) * prog
                    sy = ay + (by - ay) * prog
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QBrush(_c(GREEN, 220)))
                    p.drawEllipse(QPointF(sx, sy), 2.8, 2.8)

            # Map recent/active model calls onto network neurons
            active_slots: dict[int, dict[str, Any]] = {}
            for pos, call_node in enumerate(nodes[-len(pts):]):
                active_slots[pos % len(pts)] = call_node

            p.setFont(_font(8.0, bold=True))
            for i, (px, py) in enumerate(pts):
                info = active_slots.get(i)
                if info is not None:
                    st = info["status"]
                    if st == "thinking":
                        pulse = 0.5 + 0.5 * math.sin(self._anim_t * 7.5 + i)
                        col = AMBER if info.get("demo") else GREEN
                        r = 7.5 + 3.0 * pulse
                    elif st == "done":
                        col = CYAN
                        r = 7.0
                    else:
                        col = RED
                        r = 6.5
                else:
                    col = CYAN_DIM
                    r = 4.5

                if not self._low_detail and info is not None:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QBrush(_c(col, 55)))
                    p.drawEllipse(QPointF(px, py), r * 1.9, r * 1.9)
                p.setPen(QPen(_c(TEXT, 200 if info else 90), 1.1))
                p.setBrush(QBrush(_c(col, 225 if info else 110)))
                p.drawEllipse(QPointF(px, py), r, r)

                if info is not None and (info["status"] == "thinking" or i >= len(pts) - 5):
                    p.setPen(_c(TEXT, 220))
                    p.drawText(QRectF(px - 36, py + r + 1, 72, 13),
                               Qt.AlignmentFlag.AlignCenter, info["role"][:10])

            # Footer status bar
            foot = QRectF(body.left() + 10, body.bottom() - 42, body.width() - 20, 34)
            p.setPen(QPen(_c(CYAN_DIM, 130), 1.0))
            p.setBrush(QBrush(QColor(8, 18, 28, 170)))
            p.drawRoundedRect(foot, 5, 5)
            task_lbl = snap["task"] or "Waiting for NEXUS task (or run Demo)"
            p.setFont(_font(9.0))
            p.setPen(TEXT)
            p.drawText(foot.adjusted(8, 0, -8, 0),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, task_lbl[:46])

            self._measure_quality(t0)

    # ── 17. FUEL GAUGE (Arc-Reactor Estimated Quota Meter) ───────────────────

    class FuelGaugePanel(_AdaptivePanel):
        kind = "nexus_fuel"
        title = "NEXUS FUEL"
        size = (340.0, 300.0)

        def __init__(self, x: float, y: float, **options):
            super().__init__(x, y, **options)
            self._mode_rects: list[tuple[QRectF, str]] = []

        def tap(self, pt: QPointF) -> None:
            for r, m in self._mode_rects:
                if r.contains(pt):
                    core.GOVERNOR.set_mode(m)
                    return

        def describe(self) -> str:
            f = core.GOVERNOR.estimate_fuel()
            return (
                f"Estimated Nexus fuel: {f['pct_remaining']:.0f}% remaining "
                f"({f['used_today']}/{f['daily_limit']} local daily cap, mode {f['mode']})."
            )

        def paint_body(self, p, body: QRectF, t: float) -> None:
            t0 = time.perf_counter()
            f = core.GOVERNOR.estimate_fuel()
            pct = float(f["pct_remaining"])
            zone = f["zone"]
            col = CYAN if zone == "cyan" else (AMBER if zone == "amber" else RED)

            cx = body.left() + body.width() * 0.50
            cy = body.top() + body.height() * 0.42
            rad = min(body.width(), body.height() - 80.0) * 0.38
            arc_r = QRectF(cx - rad, cy - rad, rad * 2.0, rad * 2.0)

            # Outer reactor track + segmented arc
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(_c(CYAN_DIM, 85), 10.0))
            p.drawArc(arc_r, -50 * 16, 280 * 16)

            span = int(280.0 * (pct / 100.0) * 16.0)
            p.setPen(QPen(_c(col, 235), 10.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(arc_r, 230 * 16 - span, span)

            # Inner rotating arc-reactor ring
            if not self._low_detail:
                ir = rad * 0.72
                in_r = QRectF(cx - ir, cy - ir, ir * 2.0, ir * 2.0)
                spin = int((self._anim_t * 36.0) % 360.0) * 16
                p.setPen(QPen(_c(col, 115), 2.0))
                for k in range(0, 360, 90):
                    p.drawArc(in_r, k * 16 + spin, 48 * 16)

            # Center numeric readout (explicitly marked ESTIMATED)
            p.setFont(_font(22.0, bold=True))
            p.setPen(TEXT)
            p.drawText(QRectF(cx - 60, cy - 22, 120, 30), Qt.AlignmentFlag.AlignCenter, f"{pct:.0f}%")
            p.setFont(_font(8.5, bold=True))
            p.setPen(col)
            p.drawText(QRectF(cx - 70, cy + 8, 140, 16), Qt.AlignmentFlag.AlignCenter, "ESTIMATED FUEL")
            p.setFont(_font(8.0))
            p.setPen(TEXT_DIM)
            p.drawText(QRectF(cx - 90, cy + 25, 180, 16), Qt.AlignmentFlag.AlignCenter,
                       f"DAY {f['used_today']}/{f['daily_limit']} · RPM {f['rpm_used']}/{f['rpm_limit']}")

            # Mode switch chips (ECO / BALANCED / OVERDRIVE)
            self._mode_rects = []
            my = body.bottom() - 58.0
            bw = (body.width() - 36.0) / 3.0
            p.setFont(_font(8.5, bold=True))
            for idx, m in enumerate(("eco", "balanced", "overdrive")):
                r = QRectF(body.left() + 10.0 + idx * (bw + 8.0), my, bw, 28.0)
                self._mode_rects.append((r, m))
                active = (f["mode"] == m)
                p.setPen(QPen(_c(col if active else CYAN_DIM, 220 if active else 120), 1.3))
                p.setBrush(QBrush(_c(col, 55) if active else QColor(8, 18, 28, 160)))
                p.drawRoundedRect(r, 5, 5)
                p.setPen(TEXT if active else TEXT_DIM)
                p.drawText(r, Qt.AlignmentFlag.AlignCenter, m.upper())

            # Honest footer note
            p.setFont(_font(7.5))
            p.setPen(TEXT_DIM)
            p.drawText(QRectF(body.left() + 8, body.bottom() - 22, body.width() - 16, 18),
                       Qt.AlignmentFlag.AlignCenter, "Estimated local count · adjust limits in settings")

            self._measure_quality(t0)

    _PANEL_CLASSES = {
        "nexus_hub": NexusHubPanel,
        "nexus_storm": NeuralStormPanel,
        "nexus_fuel": FuelGaugePanel,
    }
    return _PANEL_CLASSES


def register_panels() -> bool:
    """Register Nexus Hub, Neural Storm, and Fuel Gauge with Holo Desk once."""
    global _REGISTERED
    if _REGISTERED:
        return True
    try:
        from plugins import _holo_desk_core as hd
        classes = _build_panels()
        hd.register_panel("nexus_hub", "Nexus Hub", "✦", lambda x, y, **o: classes["nexus_hub"](x, y, **o))
        hd.register_panel("nexus_storm", "Neural Storm", "⚡", lambda x, y, **o: classes["nexus_storm"](x, y, **o))
        hd.register_panel("nexus_fuel", "Nexus Fuel", "◎", lambda x, y, **o: classes["nexus_fuel"](x, y, **o))
        _REGISTERED = True
        return True
    except Exception as exc:
        core.log_event(f"Holo Desk panel registration deferred: {type(exc).__name__}")
        return False


def open_panel(kind: str, player=None) -> str:
    """Ask Holo Desk to show a NEXUS panel safely (never builds Qt widgets on worker thread)."""
    register_panels()
    if player is not None and callable(getattr(player, "run_tool", None)):
        try:
            res = str(player.run_tool("holo_desk", {"action": "add", "panel": kind}) or "").strip()
            if res and not res.lower().startswith(("unknown", "error", "failed")):
                return res
        except Exception:
            pass
    try:
        from plugins import _holo_desk_core as hd
        inst = getattr(hd, "_DESK", None) or getattr(hd, "DESK", None)
        if inst is not None and callable(getattr(inst, "show_kind", None)):
            hd.on_gui(lambda: inst.show_kind(kind), timeout=5.0)
            return f"Opened {kind} on Holo Desk."
    except Exception:
        pass
    return f"Panel '{kind}' is registered in Holo Desk. Open Holo Desk and tap it from the dock."


def trigger_offline_demo(player=None, topic: str = "Phase 1 Visual Check") -> str:
    """Run a 0-quota simulated 4-expert + Judge Neural Storm sequence."""
    core.GOVERNOR.reset_cancel()
    core.STORM.start_task(f"DEMO: {topic[:30]}")

    def _job():
        tasks = [
            {"role": "Strategist", "prompt": topic, "expect_json": True, "required_keys": ["summary"]},
            {"role": "Skeptic", "prompt": topic, "expect_json": True, "required_keys": ["summary"]},
            {"role": "RiskOfficer", "prompt": topic, "expect_json": True, "required_keys": ["summary"]},
            {"role": "Realist", "prompt": topic, "expect_json": True, "required_keys": ["summary"]},
        ]
        results = core.call_parallel(tasks, demo=True)
        judge = core.call_model(topic, role="Judge", expect_json=True, required_keys=["summary"], demo=True)
        ok_n = sum(1 for r in results if r.get("ok"))
        fuel = core.GOVERNOR.estimate_fuel()
        lines = [
            f"OFFLINE DEMO COMPLETE (0 real API calls spent)",
            f"Simulated parallel experts: {ok_n}/4 · Judge: {'OK' if judge.get('ok') else 'CANCELLED'}",
            f"Estimated Fuel: {fuel['pct_remaining']:.0f}% remaining ({fuel['used_today']}/{fuel['daily_limit']})",
            "",
            "Watch Neural Storm neurons fire and Fuel Gauge stay untouched.",
        ]
        core.ui_content(player, "NEXUS OFFLINE DEMO", "\n".join(lines))
        core.ui_say(
            player,
            "[NEXUS DEMO COMPLETE] Simulated 4 parallel experts and a Judge finished with zero Gemini quota used. "
            "Report this briefly in the user's language.",
        )

    core.submit_background("offline-demo", _job)
    return "Starting NEXUS offline demo now; zero Gemini quota will be used."