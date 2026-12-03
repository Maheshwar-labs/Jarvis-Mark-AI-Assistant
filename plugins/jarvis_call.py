"""
plugins/jarvis_call.py — Real-Time Mobile Voice Call Plugin & Holo Desk HUD.

WHAT IT IS
    Thin, non-blocking JARVIS Mark LIX plugin wrapping plugins/_jarvis_call_engine.py
    and registering the live Holo Desk "Mobile Call" panel with:
      • Instant AI-voiced mobile calls via CallMeBot (zero hardcoded replies).
      • Restart-safe persistent scheduled calls ("15 min", "subah 6:30", "22:00").
      • Cooldown protection, automatic busy retries, call history, and JEE timer hook.

HOW TO USE IT
    1. Send /start to @CallMeBot_txtbot on Telegram & allow Calls in Telegram Privacy.
    2. Save _jarvis_call_engine.py and jarvis_call.py in plugins/ and restart JARVIS.
    3. Setup once: "Jarvis, call setup karo mera telegram @username hai"
    4. Call anytime: "Jarvis, abhi mere mobile par call karo" / "Jarvis, raat 9:30 par call karna"

WHAT IT DOES NOT DO
    • Never blocks the live voice thread or touches Qt widgets off-thread.
    • Never touches config/api_keys.json or installs extra pip packages.

WHAT TO KNOW BEFORE TRUSTING IT
    All settings, schedules, and bounded call history live in memory/nexus_call_config.json.
"""
from __future__ import annotations

import threading
from typing import Any

from plugins import _jarvis_call_engine as engine

PLUGIN = {
    "name": "jarvis_call",
    "tier": "core",
    "brief": "Real-time AI-voiced mobile calls via CallMeBot with persistent scheduling & HUD.",
    "description": (
        "Calls the user's mobile phone immediately or at a scheduled time (supports both "
        "relative delays like 15 minutes and clock times like 6:30 AM or 10 PM). Composes "
        "a fresh, context-aware voice script before every call with zero static replies."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["call_now", "schedule_call", "setup", "list_calls", "history", "cancel", "status"],
                "description": "Call action to perform.",
            },
            "context": {
                "type": "STRING",
                "description": "Live context or reason for the call (used to compose fresh spoken voice).",
            },
            "delay_minutes": {
                "type": "NUMBER",
                "description": "Minutes to wait before calling (optional with schedule_call).",
            },
            "at_time": {
                "type": "STRING",
                "description": "Natural clock or delay time such as 'subah 6:30', '22:00', or '20 min'.",
            },
            "telegram_user": {
                "type": "STRING",
                "description": "Telegram @username or +91 phone number (used with setup).",
            },
            "voice": {
                "type": "STRING",
                "enum": ["hindi", "hindi_f", "jarvis", "us"],
                "description": "TTS voice profile: hindi (Male), hindi_f (Female), jarvis (British Male), or us.",
            },
            "auto_timer": {
                "type": "BOOLEAN",
                "description": "Enable/disable automatic mobile call when JEE Mentor timer ends.",
            },
            "mp3_url": {
                "type": "STRING",
                "description": "Optional direct .mp3 URL to play on the call instead of TTS.",
            },
        },
        "required": ["action"],
    },
}

_PANEL_REGISTERED = False


def _register_panel() -> None:
    global _PANEL_REGISTERED
    if _PANEL_REGISTERED:
        return
    try:
        from PyQt6.QtCore import QPointF, QRectF, Qt
        from PyQt6.QtGui import QBrush, QColor, QPen
        from plugins import _holo_desk_core as hd

        def _c(base: QColor, alpha: int) -> QColor:
            q = QColor(base)
            q.setAlpha(max(0, min(255, int(alpha))))
            return q

        class JarvisMobileCallPanel(hd.Panel):
            kind = "jarvis_call"
            title = "J.A.R.V.I.S. // LIVE CALL ENGINE"
            size = (430.0, 265.0)
            refresh = -1.0

            def __init__(self, x: float = 0.0, y: float = 0.0, **options):
                super().__init__(x, y, **options)
                self._t = 0.0
                self._dial_rect = QRectF()
                self._auto_rect = QRectF()

            def step(self, dt: float) -> None:
                self._t += min(0.1, float(dt))

            def tap(self, pt: QPointF) -> None:
                if self._auto_rect.contains(pt):
                    engine.ENGINE.toggle_auto_timer()
                    return
                if self._dial_rect.contains(pt):
                    threading.Thread(
                        target=engine.ENGINE.execute_call,
                        kwargs={"context": "live spontaneous check-in"},
                        name="jarvis-panel-call",
                        daemon=True,
                    ).start()

            def describe(self) -> str:
                s = engine.ENGINE.status_snapshot()
                return f"JARVIS Call Engine: {s['status']} ({s['info']}), scheduled={len(s['scheduled'])}."

            def paint_body(self, p, body: QRectF, t: float) -> None:
                s = engine.ENGINE.status_snapshot()
                st = s["status"]
                cx = body.center().x()
                cy = body.top() + body.height() * 0.30
                r0 = 25.0

                col = (
                    hd.GREEN if st in ("composing", "dialing", "sent")
                    else (hd.AMBER if st == "cooldown" else (hd.RED if st == "failed" else hd.CYAN_DIM))
                )

                p.setBrush(Qt.BrushStyle.NoBrush)
                if st in ("composing", "dialing", "sent"):
                    for k in range(3):
                        pulse = (self._t * 1.15 + k * 0.33) % 1.0
                        rr = r0 + pulse * 38.0
                        p.setPen(QPen(_c(hd.GREEN, int(220 * (1.0 - pulse))), 1.8))
                        p.drawEllipse(QPointF(cx, cy), rr, rr)

                p.setBrush(QBrush(_c(col, 60)))
                p.setPen(QPen(_c(col, 235), 2.0))
                p.drawEllipse(QPointF(cx, cy), r0, r0)

                p.setFont(hd._font(9.0, bold=True))
                p.setPen(hd.TEXT)
                p.drawText(QRectF(cx - 28, cy - 10, 56, 20), Qt.AlignmentFlag.AlignCenter, "CALL")

                next_s = s["next_in_sec"]
                sched_tag = (
                    f"NEXT IN {next_s // 60}m {next_s % 60:02d}s"
                    if next_s >= 0 else f"{len(s['scheduled'])} SCHEDULED"
                )
                p.setFont(hd._font(8.4, bold=True))
                p.setPen(col)
                p.drawText(
                    QRectF(body.left() + 8, cy + 34, body.width() - 16, 18),
                    Qt.AlignmentFlag.AlignCenter,
                    f"{st.upper()}  ·  {sched_tag}  ·  LOG {s['total_calls']}",
                )

                spoken = s["last_spoken"] or "Live AI voice script composes automatically before dialing."
                p.setFont(hd._font(7.6))
                p.setPen(hd.TEXT)
                p.drawText(QRectF(body.left() + 10, cy + 54, body.width() - 20, 20), Qt.AlignmentFlag.AlignCenter, spoken[:62])
                p.setPen(hd.TEXT_DIM)
                p.drawText(QRectF(body.left() + 10, cy + 74, body.width() - 20, 18), Qt.AlignmentFlag.AlignCenter, str(s["info"])[:62])

                by = body.bottom() - 34.0
                bw = (body.width() - 28.0) * 0.5
                self._dial_rect = QRectF(body.left() + 10.0, by, bw, 24.0)
                self._auto_rect = QRectF(body.left() + 18.0 + bw, by, bw, 24.0)

                p.setFont(hd._font(7.6, bold=True))
                p.setPen(QPen(_c(hd.CYAN, 225), 1.2))
                p.setBrush(QBrush(_c(hd.CYAN, 48)))
                p.drawRoundedRect(self._dial_rect, 4, 4)
                p.setPen(hd.TEXT)
                p.drawText(self._dial_rect, Qt.AlignmentFlag.AlignCenter, "LIVE CALL NOW")

                auto_on = bool(s["auto_timer"])
                ac = hd.GREEN if auto_on else hd.CYAN_DIM
                p.setPen(QPen(_c(ac, 225 if auto_on else 130), 1.2))
                p.setBrush(QBrush(_c(ac, 60 if auto_on else 25)))
                p.drawRoundedRect(self._auto_rect, 4, 4)
                p.setPen(hd.TEXT if auto_on else hd.TEXT_DIM)
                p.drawText(self._auto_rect, Qt.AlignmentFlag.AlignCenter, f"AUTO TIMER: {'ON' if auto_on else 'OFF'}")

        hd.register_panel("jarvis_call", "Mobile Call", "📞", lambda x, y, **o: JarvisMobileCallPanel(x, y, **o))
        _PANEL_REGISTERED = True
    except Exception:
        pass


def run(parameters: dict, player=None, session_memory=None) -> str:
    """Fast non-blocking entry point. Never raises."""
    try:
        _register_panel()
        engine.ENGINE.set_player(player)
        engine.ENGINE.start_background_loop()

        params = dict(parameters or {})
        action = str(params.get("action") or "call_now").strip().lower()
        context = str(params.get("context") or params.get("message") or "").strip()[:180]
        voice = str(params.get("voice") or "").strip().lower()
        mp3_url = str(params.get("mp3_url") or "").strip()

        if action == "setup":
            auto_val = params["auto_timer"] if ("auto_timer" in params and params["auto_timer"] is not None) else None
            _, reply = engine.ENGINE.configure(
                telegram_user=str(params.get("telegram_user") or ""),
                voice=voice,
                auto_timer=auto_val,
            )
            return reply + " Ensure @CallMeBot_txtbot par /start aur Telegram Calls privacy Everybody set ho."

        if action == "cancel":
            n = engine.ENGINE.cancel_all()
            return f"{n} scheduled mobile call(s) cancel kar diye."

        if action == "list_calls":
            s = engine.ENGINE.status_snapshot()
            sched = s["scheduled"]
            if not sched:
                return "Abhi koi scheduled mobile call nahi hai."
            lines = [f"{i + 1}. {j['label']} — {j.get('context') or 'Live check-in'}" for i, j in enumerate(sched)]
            if player is not None and callable(getattr(player, "show_content", None)):
                player.show_content("SCHEDULED MOBILE CALLS", "\n".join(lines))
            return "Scheduled calls: " + "; ".join(lines[:4])

        if action == "history":
            s = engine.ENGINE.status_snapshot()
            hist = s["history"]
            if not hist:
                return "Abhi tak koi mobile call log nahi hua hai."
            lines = [f"[{h['ts']}] {h['status'].upper()}: {h['spoken'][:90]}" for h in reversed(hist)]
            if player is not None and callable(getattr(player, "show_content", None)):
                player.show_content("MOBILE CALL HISTORY", "\n".join(lines))
            return f"Total {s['total_calls']} calls logged. Last call ({hist[-1]['status']}): {hist[-1]['detail']}"

        if action == "status":
            s = engine.ENGINE.status_snapshot()
            return (
                f"Status: {s['status']} | Target: {s['telegram_user'] or 'not set'} | "
                f"Voice: {s['voice']} | Auto-Timer: {'ON' if s['auto_timer'] else 'OFF'} | "
                f"Scheduled: {len(s['scheduled'])} | Total logged: {s['total_calls']}."
            )

        if player is not None and callable(getattr(player, "run_tool", None)):
            try:
                player.run_tool("holo_desk", {"action": "add", "panel": "jarvis_call"})
            except Exception:
                pass

        if action == "schedule_call":
            _, reply = engine.ENGINE.schedule_call(
                context=context,
                delay_minutes=params.get("delay_minutes"),
                at_time=str(params.get("at_time") or ""),
                voice=voice,
                mp3_url=mp3_url,
            )
            return reply

        # Default: call_now
        threading.Thread(
            target=engine.ENGINE.execute_call,
            kwargs={"context": context, "voice_override": voice, "mp3_url": mp3_url},
            name="jarvis-live-call",
            daemon=True,
        ).start()
        return "Live context se voice line bana kar tumhare mobile par call laga raha hoon, abhi ring aayegi."
    except Exception as exc:
        return f"JARVIS Call error: {type(exc).__name__}: {exc}"