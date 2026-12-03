"""
plugins/brahmand_vfx.py — Dynamic 3D Space VFX, Live Science Knowledge & Experiment Engine.

WHAT IT IS
    Single-entry JARVIS Mark LIX plugin + Holo Desk 3D cinema panel ("BRAHMAND 3D")
    unifying:
      • plugins/_brahmand_vault.py    (25 scientists, 100 landmark books, 50
                                       historic experiments, 1,000-run ExperimentLab,
                                       and exact Python PhysicsEngine math)
      • plugins/_brahmand_research.py (parallel live arXiv, Crossref, OpenLibrary,
                                       Wikipedia, circuit breaker & capped JSON KB)
      • plugins/_nexus_core.py        (quota-governed Gemini Director + JSON repair)

    Loophole hardening:
      • Race-free job_seq cancellation guard + GOVERNOR.is_cancelled() checks.
      • Full native Hindi, English, and Hinglish offline fallbacks (zero English
        leakage if quota runs out or internet drops).
      • 3-tier adaptive quality controller (Full -> Vector -> Lite) targeting ~30 fps.

HOW TO USE IT
    Place _brahmand_vault.py, _brahmand_research.py, and brahmand_vfx.py in plugins/
    and restart JARVIS. Ask any free-form space, physics, scientist, book, article,
    or experiment question in Hindi, English, or Hinglish.

WHAT IT DOES NOT DO
    • Never touches Qt widgets off the main thread or reads config/api_keys.json.
    • Never installs extra pip packages or controls the PC.

WHAT TO KNOW BEFORE TRUSTING IT
    Live scholarly articles come from public arXiv/Crossref/OpenLibrary APIs with
    strict timeouts; local vault + exact PhysicsEngine guarantee offline accuracy.
"""
from __future__ import annotations

import math
import threading
import time
from typing import Any

PLUGIN = {
    "name": "brahmand_vfx",
    "tier": "core",
    "brief": "Dynamic 3D science VFX with 25 scientists, 100 books, 1,050 experiments & live papers.",
    "description": (
        "Visualizes and narrates any space, physics, scientist, book, scholarly article, "
        "or experiment question in real-time 3D on Holo Desk. Supports free-form explore, "
        "deeper follow-ups, live physics experiments, KB stats, and Hindi/English/Hinglish switching."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "query": {
                "type": "STRING",
                "description": "Any space, astrophysics, scientist, book, article, or experiment question.",
            },
            "action": {
                "type": "STRING",
                "enum": ["explore", "deeper", "experiment", "switch_lang", "replay", "stats"],
                "description": "explore, go deeper, run a physics experiment, switch language, replay, or show stats.",
            },
            "language": {
                "type": "STRING",
                "enum": ["hinglish", "hindi", "english"],
                "description": "Preferred narration and HUD subtitle language.",
            },
        },
        "required": ["query"],
    },
}

# ── Precomputed Static 3D Geometry ───────────────────────────────────────────

_STARS = tuple(
    ((((i * 97 + 13) % 200) - 100) / 100.0, (((i * 53 + 29) % 200) - 100) / 100.0, 0.07 + ((i * 31) % 93) / 100.0)
    for i in range(60)
)
_DISK_PTS = tuple(((i / 52.0) * math.tau, 0.54 + (i % 6) * 0.095, 1.1 + (i % 4) * 0.50) for i in range(52))
_JET_PTS = tuple((((i * 37) % 100) / 100.0, (((i * 19) % 20) - 10) / 10.0, 1 if i % 2 == 0 else -1) for i in range(24))
_SWARM_PTS = tuple(((i / 40.0) * math.tau, 0.46 + (i % 3) * 0.30, 0.44 + (i % 3) * 0.10, i % 3) for i in range(40))
_ORBITS = (
    (0.38, 0.08, 0.42, 1.85, 3.8, 0.4),
    (0.64, 0.12, 0.36, 1.15, 5.2, 2.0),
    (0.92, 0.16, 0.46, 0.72, 6.0, 3.8),
    (1.16, 0.20, 0.32, 0.46, 4.5, 5.2),
)
_TESS_V = tuple(
    (-1.0 if (i & 1) else 1.0, -1.0 if (i & 2) else 1.0, -1.0 if (i & 4) else 1.0, -1.0 if (i & 8) else 1.0)
    for i in range(16)
)
_TESS_E = tuple((i, j) for i in range(16) for j in range(i + 1, 16) if bin(i ^ j).count("1") == 1)
_NEBULA = tuple(
    (math.cos(i * 1.15) * (0.20 + (i % 4) * 0.14), math.sin(i * 1.15) * (0.16 + (i % 3) * 0.12), 0.36 + (i % 4) * 0.14, i % 3)
    for i in range(12)
)

_ARCHETYPES = ("singularity", "spacetime_fabric", "orbital_system", "megastructure", "hyper_portal", "cosmic_nebula")
_PALETTES = ("cyber_cyan", "solar_gold", "void_violet", "plasma_crimson", "emerald_matrix")
_LANGS = ("hindi", "english", "hinglish")
_LANG_TAGS = ("HI", "EN", "HINGLISH")

_DIRECTOR_PROMPT = (
    "You are JARVIS's live 3D Science VFX Director and Astrophysics Narrator.\n"
    "Ground your response strictly in the SCIENTIST, EXPERIMENT, BOOK, LAB RUN, and ARXIV/CROSSREF pack below.\n"
    "Return ONLY one valid JSON object:\n"
    "{\n"
    '  "title": "Short cinematic uppercase title (max 42 chars)",\n'
    '  "archetype": "one of: singularity, spacetime_fabric, orbital_system, megastructure, hyper_portal, cosmic_nebula",\n'
    '  "palette": "one of: cyber_cyan, solar_gold, void_violet, plasma_crimson, emerald_matrix",\n'
    '  "energy": 0.76,\n'
    '  "formula": "Key verified equation or physical law (max 56 chars)",\n'
    '  "beats": [\n'
    '    {"stage": "HOOK", "subtitle": "1 vivid line (max 96 chars)", "narration": "1-2 gripping sentences"},\n'
    '    {"stage": "EVIDENCE", "subtitle": "1 line citing a scientist, book, or paper (max 96 chars)", "narration": "1-2 clear sentences"},\n'
    '    {"stage": "LAB", "subtitle": "1 line referencing the computed physics experiment (max 96 chars)", "narration": "1-2 sentences separating fact from open theory"}\n'
    "  ],\n"
    '  "hud_brief": "5-7 crisp bullets covering verified physics, citations, and open questions.",\n'
    '  "next_hook": "One short natural follow-up question to keep the conversation flowing."\n'
    "}\n"
    "Never invent fake numbers, fake papers, or claim speculation is proven fact."
)

# ── Thread-Safe State With Race-Free Job Generation Guard ────────────────────

_LOCK = threading.Lock()
_STATE: dict[str, Any] = {
    "job_seq": 0,
    "lang": "hinglish",
    "query": "",
    "history": [],
    "loading": False,
    "status_line": "READY",
    "blueprint": {
        "title": "BRAHMAND 3D // SCIENCE ENGINE",
        "archetype": "cosmic_nebula",
        "palette": "cyber_cyan",
        "energy": 0.58,
        "formula": "25 SCIENTISTS · 100 BOOKS · 1,050 EXPERIMENTS · LIVE PAPERS",
        "hud_metrics": ["VAULT: 25 SCI / 100 BKS", "LAB: 1,050 EXP READY", "LIVE: ARXIV + CROSSREF"],
        "citations": ["VAULT ONLINE", "ARXIV READY", "CROSSREF READY"],
        "beats": [
            {"stage": "STANDBY", "subtitle": "Ask any space, physics, scientist, book, or experiment question in HI / EN / HINGLISH.", "narration": ""}
        ],
        "hud_brief": "",
        "next_hook": "",
    },
    "beat_idx": 0,
    "beat_started": 0.0,
    "transition_at": 0.0,
    "speak_until": 0.0,
    "player": None,
}
_PANEL_REGISTERED = False


def _next_job() -> int:
    with _LOCK:
        _STATE["job_seq"] += 1
        return int(_STATE["job_seq"])


def _is_current_job(jid: int) -> bool:
    with _LOCK:
        return int(_STATE["job_seq"]) == jid


def _is_killed() -> bool:
    try:
        from plugins import _nexus_core as core
        return bool(core.GOVERNOR.is_cancelled())
    except Exception:
        return False


def _set(**kw: Any) -> None:
    with _LOCK:
        _STATE.update(kw)


def _get() -> dict[str, Any]:
    with _LOCK:
        s = dict(_STATE)
        s["blueprint"] = dict(_STATE["blueprint"])
        s["history"] = list(_STATE["history"])
        return s


def _detect_lang(explicit: str, text: str) -> str:
    ex = (explicit or "").strip().lower()
    if ex in _LANGS:
        return ex
    low = (text or "").lower()
    if "hinglish" in low:
        return "hinglish"
    if "hindi" in low or "हिंदी" in low or "हिन्दी" in low:
        return "hindi"
    if "english" in low:
        return "english"
    return str(_get()["lang"])


def _build_offline_blueprint(query: str, kb: dict[str, Any], lang: str, fallback_text: str) -> dict[str, Any]:
    """Full HI/EN/HINGLISH native fallback when offline or Gemini quota is exhausted."""
    from plugins import _brahmand_vault as vault

    local = kb["local"]
    arch = local["suggested_archetype"]
    metrics = vault.PhysicsEngine.compute_context_metrics(query, arch)
    sci = local["scientists"][0] if local["scientists"] else None
    lab = local["lab_run"]
    art = kb["live_articles"][0] if kb["live_articles"] else None
    book = (kb["live_books"] or local["books"] or [None])[0]

    title = (sci["name"] if sci else query)[:40].upper()
    formula = sci["equations"][0] if (sci and sci["equations"]) else f"{lab['id']} · EXACT PHYSICS"

    sci_name = sci["name"] if sci else query
    lab_str = f"{lab['id']}: {lab['input']} -> {lab['result']}"
    ref_str = art["title"][:65] if art else (book["title"][:65] if book else "Verified Physics Vault")

    if lang == "hindi":
        b1 = f"{sci_name}: {sci['breakthrough']}" if sci else f"'{query}' का लाइव 3डी वैज्ञानिक विश्लेषण तैयार है।"
        b2 = f"शोध संदर्भ: {ref_str}।"
        b3 = f"प्रयोग परिणाम ({lab_str})।"
        hook = "क्या आप इस विषय के समीकरणों या अगले प्रयोग में और गहराई से जाना चाहेंगे?"
    elif lang == "english":
        b1 = f"{sci_name} ({sci['era']}): {sci['breakthrough']}" if sci else (fallback_text or f"3D science breakdown for {query}.")
        b2 = f"Reference source: {ref_str}."
        b3 = f"Computed lab run ({lab_str})."
        hook = "Would you like to go deeper into the equations or run another physics experiment?"
    else:
        b1 = f"{sci_name}: {sci['breakthrough']}" if sci else f"'{query}' ka live 3D science aur physics breakdown ready hai."
        b2 = f"Reference source: {ref_str}."
        b3 = f"Exact Physics Lab run: {lab_str}."
        hook = "Kya is topic ke deep equations ya next live experiment par chalein?"

    return {
        "title": title or "BRAHMAND 3D",
        "archetype": arch,
        "palette": "solar_gold" if arch in ("singularity", "megastructure") else "cyber_cyan",
        "energy": 0.74,
        "formula": formula[:58],
        "hud_metrics": metrics,
        "citations": kb["citations"] or ["LOCAL VAULT"],
        "beats": [
            {"stage": "HOOK", "subtitle": b1[:108], "narration": b1[:260]},
            {"stage": "EVIDENCE", "subtitle": b2[:108], "narration": b2[:240]},
            {"stage": "LAB", "subtitle": b3[:108], "narration": b3[:240]},
        ],
        "hud_brief": kb["context_block"] or b1,
        "next_hook": hook,
    }


def _merge_blueprint(raw: Any, query: str, kb: dict[str, Any], lang: str, raw_text: str) -> dict[str, Any]:
    from plugins import _brahmand_vault as vault

    base = _build_offline_blueprint(query, kb, lang, raw_text)
    if not isinstance(raw, dict) or raw.get("_parsed") is False:
        return base

    arch = str(raw.get("archetype") or "").strip().lower()
    if arch not in _ARCHETYPES:
        arch = base["archetype"]
    pal = str(raw.get("palette") or "").strip().lower()
    if pal not in _PALETTES:
        pal = base["palette"]
    try:
        energy = max(0.32, min(1.0, float(raw.get("energy", 0.76))))
    except Exception:
        energy = 0.76

    beats_in = raw.get("beats") if isinstance(raw.get("beats"), list) else []
    beats: list[dict[str, str]] = []
    for idx, b in enumerate(beats_in[:3]):
        if isinstance(b, dict):
            sub = str(b.get("subtitle") or "").strip()
            nar = str(b.get("narration") or sub).strip()
            stg = str(b.get("stage") or f"BEAT {idx + 1}").strip().upper()[:12]
            if sub or nar:
                beats.append({"stage": stg, "subtitle": (sub or nar)[:110], "narration": nar[:340]})

    exact_metrics = vault.PhysicsEngine.compute_context_metrics(query, arch)
    return {
        "title": str(raw.get("title") or base["title"]).strip().upper()[:44],
        "archetype": arch,
        "palette": pal,
        "energy": energy,
        "formula": str(raw.get("formula") or base["formula"]).strip()[:60],
        "hud_metrics": exact_metrics,
        "citations": kb["citations"] or base["citations"],
        "beats": beats or base["beats"],
        "hud_brief": str(raw.get("hud_brief") or base["hud_brief"]).strip(),
        "next_hook": str(raw.get("next_hook") or base["next_hook"]).strip()[:140],
    }


def _narrate(bp: dict[str, Any], lang: str, player) -> None:
    if _is_killed():
        return
    beats = bp.get("beats") or []
    parts = [str(b.get("narration") or "").strip() for b in beats if str(b.get("narration") or "").strip()]
    hook = str(bp.get("next_hook") or "").strip()
    script = " ".join(parts) + (f" {hook}" if hook else "")
    if not script.strip():
        return

    now = time.monotonic()
    _set(beat_idx=0, beat_started=now, speak_until=now + max(8.5, len(beats) * 5.5))

    if player is None or not callable(getattr(player, "request_say", None)):
        return
    lang_instr = {
        "hindi": "Speak smoothly in natural, engaging Hindi like a top science documentary narrator.",
        "english": "Speak smoothly in crisp, cinematic English like a top science documentary narrator.",
        "hinglish": "Speak smoothly in natural Hinglish (Hindi flow with English scientific terms) like a top documentary narrator.",
    }[lang]
    try:
        player.request_say(
            f"[BRAHMAND 3D] {lang_instr} Deliver smoothly in 3-4 flowing sentences, ending with the follow-up question: {script[:780]}"
        )
    except Exception:
        pass


# ── Holo Desk 6-Engine 3D VFX Panel (3-Tier Adaptive Quality) ────────────────

def _register_vfx_panel() -> None:
    global _PANEL_REGISTERED
    if _PANEL_REGISTERED:
        return
    try:
        from PyQt6.QtCore import QPointF, QRectF, Qt
        from PyQt6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
        from plugins import _holo_desk_core as hd

        PALETTES: dict[str, tuple[QColor, QColor, QColor]] = {
            "cyber_cyan": (QColor(0, 224, 255), QColor(80, 255, 168), QColor(126, 146, 255)),
            "solar_gold": (QColor(255, 198, 68), QColor(255, 108, 38), QColor(0, 215, 255)),
            "void_violet": (QColor(168, 96, 255), QColor(0, 220, 255), QColor(255, 110, 196)),
            "plasma_crimson": (QColor(255, 76, 96), QColor(255, 178, 64), QColor(156, 110, 255)),
            "emerald_matrix": (QColor(64, 255, 152), QColor(0, 218, 255), QColor(255, 214, 92)),
        }
        DEEP_BG = QColor(4, 9, 18, 232)

        def _c(base: QColor, alpha: int) -> QColor:
            q = QColor(base)
            q.setAlpha(max(0, min(255, int(alpha))))
            return q

        def _additive(p, on: bool) -> None:
            if hasattr(p, "setCompositionMode") and hasattr(QPainter, "CompositionMode"):
                try:
                    p.setCompositionMode(
                        QPainter.CompositionMode.CompositionMode_Plus
                        if on
                        else QPainter.CompositionMode.CompositionMode_SourceOver
                    )
                except Exception:
                    pass

        class BrahmandMasterPanel(hd.Panel):
            kind = "brahmand_vfx"
            title = "BRAHMAND 3D SCIENCE ENGINE"
            size = (620.0, 415.0)
            refresh = -1.0

            def __init__(self, x: float = 0.0, y: float = 0.0, **options):
                super().__init__(x, y, **options)
                self._t = 0.0
                self._acc = 0.0
                self._quality = 2  # 2=Full Cinema, 1=Crisp Vector, 0=Ultra-Lite
                self._closed = False
                self._lang_chips: list[tuple[QRectF, str]] = []
                self._replay_chip = QRectF()
                self._deeper_chip = QRectF()
                self._exp_chip = QRectF()

            def close(self) -> None:
                self._closed = True
                super().close()

            def step(self, dt: float) -> None:
                if self._closed:
                    return
                self._acc += float(dt)
                if self._acc >= (1.0 / 30.0):
                    self._t += min(0.1, self._acc)
                    self._acc = 0.0
                st = _get()
                beats = st["blueprint"].get("beats") or []
                if len(beats) > 1 and st["beat_started"] > 0.0:
                    idx = min(len(beats) - 1, int((time.monotonic() - float(st["beat_started"])) // 5.5))
                    if idx != int(st["beat_idx"]):
                        _set(beat_idx=idx)

            def tap(self, pt: QPointF) -> None:
                st = _get()
                player = st.get("player")
                q = str(st.get("query") or "black hole relativity")
                if self._replay_chip.contains(pt):
                    _set(transition_at=time.monotonic())
                    _narrate(st["blueprint"], str(st["lang"]), player)
                    return
                if self._deeper_chip.contains(pt):
                    _launch_worker(q, "deeper", str(st["lang"]), player)
                    return
                if self._exp_chip.contains(pt):
                    _launch_worker(q, "experiment", str(st["lang"]), player)
                    return
                for rect, lk in self._lang_chips:
                    if rect.contains(pt):
                        _set(lang=lk)
                        _launch_worker(q, "switch_lang", lk, player)
                        return
                beats = st["blueprint"].get("beats") or []
                if len(beats) > 1:
                    nxt = (int(st["beat_idx"]) + 1) % len(beats)
                    _set(beat_idx=nxt, beat_started=time.monotonic() - nxt * 5.5)

            def describe(self) -> str:
                st = _get()
                bp = st["blueprint"]
                return f"Brahmand 3D rendering {bp['archetype']} for '{bp['title']}' in {st['lang']}."

            def _paint_stars(self, p, stage: QRectF, cx: float, cy: float, spd: float, col: QColor) -> None:
                p.setPen(Qt.PenStyle.NoPen)
                limit = 60 if self._quality == 2 else 28
                for sx, sy, depth in _STARS[:limit]:
                    z = ((depth - self._t * spd) % 1.0) + 0.05
                    px, py = cx + (sx / z) * (stage.width() * 0.28), cy + (sy / z) * (stage.height() * 0.28)
                    if stage.left() < px < stage.right() and stage.top() < py < stage.bottom():
                        p.setBrush(QBrush(_c(col, int(min(235, 45 + (1.0 - z) * 190)))))
                        rad = 0.8 + (1.0 - z) * 1.8
                        p.drawEllipse(QPointF(px, py), rad, rad)

            def _paint_singularity(self, p, cx: float, cy: float, r: float, en: float, c1: QColor, c2: QColor, c3: QColor) -> None:
                if self._quality >= 2:
                    _additive(p, True)
                    grad = QRadialGradient(cx, cy, r * 1.44)
                    grad.setColorAt(0.0, QColor(0, 0, 0, 255))
                    grad.setColorAt(0.38, _c(c1, 210))
                    grad.setColorAt(0.68, _c(c3, 90))
                    grad.setColorAt(1.0, QColor(0, 0, 0, 0))
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QBrush(grad))
                    p.drawEllipse(QPointF(cx, cy), r * 1.44, r * 1.44)
                    for off, spread, dr in _JET_PTS:
                        prog = (off + self._t * (0.7 + en * 0.7)) % 1.0
                        jy = cy + dr * (r * 0.50 + prog * r * 0.84)
                        jx = cx + spread * (1.0 + prog * 4.0) * math.sin(self._t * 4.5 + off * 9.0)
                        p.setBrush(QBrush(_c(c3, int(205 * (1.0 - prog)))))
                        p.drawEllipse(QPointF(jx, jy), 2.0, 2.0)

                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(_c(c1, 195), 2.2))
                p.drawArc(QRectF(cx - r * 0.70, cy - r * 0.72, r * 1.40, r * 1.44), 16 * 16, 148 * 16)
                p.drawArc(QRectF(cx - r * 0.70, cy - r * 0.72, r * 1.40, r * 1.44), 196 * 16, 148 * 16)

                step = 1 if self._quality >= 1 else 2
                for ang0, rm, sz in _DISK_PTS[::step]:
                    ang = ang0 + self._t * ((1.5 + en * 1.4) / rm)
                    ca, sa = math.cos(ang), math.sin(ang)
                    px, py = cx + ca * (r * rm * 1.50), cy + sa * (r * rm * 0.34)
                    col = hd.TEXT if ca < -0.35 else (c3 if ca < 0.2 else c2)
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QBrush(_c(col, 225)))
                    p.drawEllipse(QPointF(px, py), sz, sz * 0.60)

                _additive(p, False)
                p.setBrush(QBrush(QColor(2, 3, 6, 255)))
                p.setPen(QPen(_c(hd.TEXT, 240), 1.8))
                p.drawEllipse(QPointF(cx, cy), r * 0.48, r * 0.48)

            def _paint_spacetime(self, p, cx: float, cy: float, r: float, en: float, c1: QColor, c2: QColor, c3: QColor) -> None:
                if self._quality >= 2:
                    _additive(p, True)
                p.setBrush(Qt.BrushStyle.NoBrush)
                span = 5 if self._quality >= 1 else 3
                for row in range(-span, span + 1):
                    pts = []
                    for col in range(-7, 8):
                        gx, gy = col * (r * 0.21), row * (r * 0.14)
                        dist = math.hypot(gx, gy) + 10.0
                        well = (r * (0.45 + en * 0.22)) / (1.0 + (dist / (r * 0.44)) ** 2)
                        ripple = math.sin(dist * 0.11 - self._t * (3.0 + en * 2.4)) * 3.2
                        pts.append(QPointF(cx + gx, cy + gy * 0.64 + well + ripple))
                    p.setPen(QPen(_c(c1 if row % 2 == 0 else c3, 155), 1.15))
                    for k in range(len(pts) - 1):
                        p.drawLine(pts[k], pts[k + 1])

                for w_i in range(3):
                    wr = ((self._t * 0.48 + w_i * 0.33) % 1.0) * r * 1.35
                    p.setPen(QPen(_c(c2, int(185 * (1.0 - wr / (r * 1.35)))), 1.4))
                    p.drawEllipse(QPointF(cx, cy - r * 0.06), wr, wr * 0.46)

                for b_i in (0.0, math.pi):
                    bx = cx + math.cos(self._t * 4.8 + b_i) * 13.0
                    by = cy - r * 0.08 + math.sin(self._t * 4.8 + b_i) * 6.5
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QBrush(_c(c1 if b_i == 0 else hd.TEXT, 245)))
                    p.drawEllipse(QPointF(bx, by), 6.0, 6.0)
                _additive(p, False)

            def _paint_orbital(self, p, cx: float, cy: float, r: float, en: float, c1: QColor, c2: QColor, c3: QColor) -> None:
                if self._quality >= 2:
                    _additive(p, True)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(_c(c1, 235)))
                p.drawEllipse(QPointF(cx, cy), r * 0.22, r * 0.22)
                cols = (c1, c2, c3, hd.TEXT)
                for idx, (am, ecc, tilt, spd, pr, ph) in enumerate(_ORBITS):
                    rx, ry = r * am * 1.18, r * am * tilt * 1.18
                    ox = cx + rx * ecc * 0.4
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.setPen(QPen(_c(c1, 95), 1.0))
                    p.drawEllipse(QPointF(ox, cy), rx, ry)
                    ang = self._t * spd * (0.7 + en * 0.6) + ph
                    px, py = ox + math.cos(ang) * rx, cy + math.sin(ang) * ry
                    col = cols[idx % len(cols)]
                    p.setPen(QPen(_c(c2, 130), 1.0))
                    p.drawLine(QPointF(px, py), QPointF(px + (cx - px) * 0.25, py + (cy - py) * 0.25))
                    ds = 0.8 + 0.35 * (0.5 + 0.5 * math.sin(ang))
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QBrush(_c(col, 245)))
                    p.drawEllipse(QPointF(px, py), pr * ds, pr * ds)
                _additive(p, False)

            def _paint_megastructure(self, p, cx: float, cy: float, r: float, en: float, c1: QColor, c2: QColor, c3: QColor) -> None:
                if self._quality >= 2:
                    _additive(p, True)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(_c(c1, 240)))
                p.drawEllipse(QPointF(cx, cy), r * 0.24, r * 0.24)
                p.setBrush(Qt.BrushStyle.NoBrush)
                for idx, (m, col, tilt) in enumerate(((0.50, c2, 0.52), (0.82, c3, 0.62), (1.14, c1, 0.48)), start=1):
                    rr = r * m
                    rect = QRectF(cx - rr, cy - rr * tilt, rr * 2.0, rr * 2.0 * tilt)
                    p.setPen(QPen(_c(col, 200), 1.8))
                    rot = int(((self._t * (20.0 + en * 18.0) * idx) % 360.0) * 16)
                    for seg in range(0, 360, 60):
                        p.drawArc(rect, seg * 16 + rot, 36 * 16)
                pts = []
                for ang0, rm, tilt, tier in _SWARM_PTS:
                    ang = ang0 + self._t * (1.2 - tier * 0.25)
                    sx, sy = cx + math.cos(ang) * (r * rm), cy + math.sin(ang) * (r * rm * tilt)
                    pts.append((sx, sy))
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QBrush(_c((c2, c3, c1)[tier], 235)))
                    p.drawEllipse(QPointF(sx, sy), 2.3, 2.3)
                p.setPen(QPen(_c(c3, 115), 1.0))
                for i in range(0, len(pts) - 3, 3):
                    p.drawLine(QPointF(*pts[i]), QPointF(*pts[i + 3]))
                _additive(p, False)

            def _paint_hyper_portal(self, p, cx: float, cy: float, r: float, en: float, c1: QColor, c2: QColor, c3: QColor) -> None:
                if self._quality >= 2:
                    _additive(p, True)
                p.setBrush(Qt.BrushStyle.NoBrush)
                for k in range(-4, 5):
                    comp = 0.62 if k > 0 else 1.38
                    xp = cx + k * (r * 0.22) * comp + math.sin(self._t * 3.2 + k) * 4.0
                    h = r * (0.94 - abs(k) * 0.08)
                    p.setPen(QPen(_c(c2 if k > 0 else c1, 145), 1.3))
                    p.drawArc(QRectF(xp - 18, cy - h * 0.65, 36, h * 1.30), -75 * 16, 150 * 16)
                a, b = self._t * (0.85 + en * 0.6), self._t * 0.65
                ca, sa, cb, sb = math.cos(a), math.sin(a), math.cos(b), math.sin(b)
                proj = []
                for x, y, z, w in _TESS_V:
                    xw, ww = x * ca - w * sa, x * sa + w * ca
                    yz, zz = y * cb - z * sb, y * sb + z * cb
                    k4 = 2.35 / (2.35 - ww * 0.58)
                    x3, y3, z3 = xw * k4, yz * k4, zz * k4
                    k3 = 3.0 / (3.0 - z3 * 0.46)
                    proj.append((cx + x3 * k3 * (r * 0.43), cy + y3 * k3 * (r * 0.43)))
                p.setPen(QPen(_c(c1, 225), 1.4))
                for i, j in _TESS_E:
                    p.drawLine(QPointF(*proj[i]), QPointF(*proj[j]))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(_c(c2, 245)))
                for px, py in proj:
                    p.drawEllipse(QPointF(px, py), 2.8, 2.8)
                _additive(p, False)

            def _paint_nebula(self, p, cx: float, cy: float, r: float, en: float, c1: QColor, c2: QColor, c3: QColor) -> None:
                if self._quality >= 2:
                    _additive(p, True)
                    p.setPen(Qt.PenStyle.NoPen)
                    cols = (c1, c2, c3)
                    for ox, oy, cr, ci in _NEBULA:
                        ang = self._t * 0.25
                        rx, ry = ox * math.cos(ang) - oy * math.sin(ang), ox * math.sin(ang) + oy * math.cos(ang)
                        gx, gy, rad = cx + rx * r * 1.35, cy + ry * r * 1.15, r * cr
                        cg = QRadialGradient(gx, gy, rad)
                        cg.setColorAt(0.0, _c(cols[ci], 90))
                        cg.setColorAt(1.0, QColor(0, 0, 0, 0))
                        p.setBrush(QBrush(cg))
                        p.drawEllipse(QPointF(gx, gy), rad, rad * 0.78)
                p.setBrush(Qt.BrushStyle.NoBrush)
                for k in range(3):
                    pulse = (self._t * (0.38 + en * 0.35) + k * 0.33) % 1.0
                    pr = r * (0.20 + pulse * 1.22)
                    p.setPen(QPen(_c(c1 if k != 1 else c2, int(215 * (1.0 - pulse))), 1.7))
                    p.drawEllipse(QPointF(cx, cy), pr, pr * 0.64)
                ba = self._t * (1.4 + en)
                bx, by = math.cos(ba) * r * 1.30, math.sin(ba) * r * 1.30
                p.setPen(QPen(_c(hd.TEXT, 210), 2.0))
                p.drawLine(QPointF(cx - bx, cy - by), QPointF(cx + bx, cy + by))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(_c(hd.TEXT, 250)))
                p.drawEllipse(QPointF(cx, cy), 8.0, 8.0)
                _additive(p, False)

            def paint_body(self, p, body: QRectF, t: float) -> None:
                t0 = time.perf_counter()
                st = _get()
                bp = st["blueprint"]
                lang = str(st["lang"])
                now = time.monotonic()
                c1, c2, c3 = PALETTES.get(bp["palette"], PALETTES["cyber_cyan"])

                # Top Bar: Title + HI/EN/HINGLISH + LAB + DEEPER + REPLAY
                top_y = body.top() + 4.0
                p.setFont(hd._font(7.9, bold=True))
                p.setPen(c2 if st["loading"] else c1)
                hdr = st["status_line"] if st["loading"] else bp["title"]
                p.drawText(QRectF(body.left() + 8, top_y, 240, 20),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, str(hdr)[:30])

                self._lang_chips = []
                rx = body.right() - 8.0
                for lbl, kind, bw in (("REPLAY", "replay", 46.0), ("DEEPER", "deeper", 48.0), ("LAB", "exp", 34.0)):
                    rx -= bw
                    rc = QRectF(rx, top_y, bw, 20.0)
                    if kind == "replay":
                        self._replay_chip = rc
                    elif kind == "deeper":
                        self._deeper_chip = rc
                    else:
                        self._exp_chip = rc
                    col = c2 if kind != "replay" else c1
                    p.setPen(QPen(_c(col, 220), 1.1))
                    p.setBrush(QBrush(_c(col, 48)))
                    p.drawRoundedRect(rc, 4, 4)
                    p.setPen(hd.TEXT)
                    p.drawText(rc, Qt.AlignmentFlag.AlignCenter, lbl)
                    rx -= 4.0

                for lk, ll in reversed(list(zip(_LANGS, _LANG_TAGS))):
                    bw = 52.0 if lk == "hinglish" else 26.0
                    rx -= bw
                    rc = QRectF(rx, top_y, bw, 20.0)
                    self._lang_chips.append((rc, lk))
                    active = (lk == lang)
                    col = c2 if active else hd.CYAN_DIM
                    p.setPen(QPen(_c(col, 235 if active else 130), 1.2))
                    p.setBrush(QBrush(_c(col, 70) if active else DEEP_BG))
                    p.drawRoundedRect(rc, 4, 4)
                    p.setPen(hd.TEXT if active else hd.TEXT_DIM)
                    p.drawText(rc, Qt.AlignmentFlag.AlignCenter, ll)
                    rx -= 4.0

                # 3D Stage
                stage = QRectF(body.left() + 8, body.top() + 28, body.width() - 16, body.height() - 102)
                p.setPen(QPen(_c(c1, 130), 1.0))
                p.setBrush(QBrush(QColor(3, 6, 13, 222)))
                p.drawRoundedRect(stage, 6, 6)

                tr_age = now - float(st.get("transition_at") or 0.0)
                zoom = 0.72 + 0.28 * min(1.0, tr_age / 0.85) if 0.0 <= tr_age < 0.85 else 1.0
                cx = stage.left() + stage.width() * 0.39 + math.sin(self._t * 0.6) * 4.0
                cy = stage.center().y() + math.cos(self._t * 0.45) * 3.0
                rad = min(stage.width() * 0.66, stage.height()) * 0.42 * zoom
                en = float(bp.get("energy", 0.72))

                if self._quality >= 1:
                    self._paint_stars(p, stage, cx, cy, 0.16 + en * 0.28, c1)

                arch = bp["archetype"]
                if arch == "singularity":
                    self._paint_singularity(p, cx, cy, rad, en, c1, c2, c3)
                elif arch == "spacetime_fabric":
                    self._paint_spacetime(p, cx, cy, rad, en, c1, c2, c3)
                elif arch == "orbital_system":
                    self._paint_orbital(p, cx, cy, rad, en, c1, c2, c3)
                elif arch == "megastructure":
                    self._paint_megastructure(p, cx, cy, rad, en, c1, c2, c3)
                elif arch == "hyper_portal":
                    self._paint_hyper_portal(p, cx, cy, rad, en, c1, c2, c3)
                else:
                    self._paint_nebula(p, cx, cy, rad, en, c1, c2, c3)

                # Right Telemetry Column: Exact Physics Math + Live Citations
                card_w = 166.0
                card_x = stage.right() - card_w - 8.0
                p.setFont(hd._font(7.1, bold=True))
                for m_i, m_txt in enumerate((bp.get("hud_metrics") or [])[:3]):
                    mr = QRectF(card_x, stage.top() + 24.0 + m_i * 26.0, card_w, 22.0)
                    p.setPen(QPen(_c(c1, 150), 1.0))
                    p.setBrush(QBrush(QColor(6, 14, 24, 195)))
                    p.drawRoundedRect(mr, 4, 4)
                    p.setPen(hd.TEXT)
                    p.drawText(mr.adjusted(6, 0, -6, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, str(m_txt)[:25])

                for c_i, cit in enumerate((bp.get("citations") or [])[:4]):
                    cr = QRectF(card_x, stage.top() + 106.0 + c_i * 21.0, card_w, 17.5)
                    p.setPen(QPen(_c(c2, 130), 0.9))
                    p.setBrush(QBrush(QColor(8, 22, 30, 175)))
                    p.drawRoundedRect(cr, 3, 3)
                    p.setPen(_c(c2, 230))
                    p.drawText(cr.adjusted(5, 0, -5, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, str(cit)[:25])

                p.setFont(hd._font(7.2, bold=True))
                p.setPen(_c(c2, 215))
                p.drawText(QRectF(stage.left() + 10, stage.top() + 5, stage.width() - 20, 14),
                           Qt.AlignmentFlag.AlignLeft, bp["formula"])

                # Bottom Subtitle + Waveform + 3-Beat Flow Bar
                beats = bp.get("beats") or [{"stage": "LIVE", "subtitle": ""}]
                b_idx = min(len(beats) - 1, max(0, int(st["beat_idx"])))
                cur_beat = beats[b_idx]

                sub_box = QRectF(body.left() + 8, body.bottom() - 68.0, body.width() - 16, 36.0)
                p.setPen(QPen(_c(c1, 140), 1.0))
                p.setBrush(QBrush(DEEP_BG))
                p.drawRoundedRect(sub_box, 5, 5)

                speaking = now < float(st.get("speak_until") or 0.0)
                for b_i in range(7):
                    amp = (0.30 + 0.70 * abs(math.sin(self._t * (9.2 + b_i * 1.4) + b_i))) if speaking else 0.16
                    bh = 20.0 * amp
                    bx = sub_box.left() + 8 + b_i * 5.0
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QBrush(_c(c2 if speaking else hd.CYAN_DIM, 235)))
                    p.drawRect(QRectF(bx, sub_box.center().y() - bh * 0.5, 3.0, bh))

                p.setFont(hd._font(7.8))
                p.setPen(hd.TEXT)
                p.drawText(sub_box.adjusted(48, 2, -8, -2),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           str(cur_beat.get("subtitle") or "")[:112])

                bar_y = body.bottom() - 26.0
                gap = 5.0
                n_b = max(1, len(beats))
                bw = (body.width() - 16.0 - gap * (n_b - 1)) / float(n_b)
                p.setFont(hd._font(7.3, bold=True))
                for idx, b_obj in enumerate(beats):
                    br = QRectF(body.left() + 8.0 + idx * (bw + gap), bar_y, bw, 18.0)
                    active, done = (idx == b_idx), (idx < b_idx)
                    col = c2 if active else (c1 if done else hd.CYAN_DIM)
                    p.setPen(QPen(_c(col, 230 if active else 120), 1.1))
                    p.setBrush(QBrush(_c(col, 65 if active else (25 if done else 12))))
                    p.drawRoundedRect(br, 3, 3)
                    p.setPen(hd.TEXT if active else hd.TEXT_DIM)
                    p.drawText(br, Qt.AlignmentFlag.AlignCenter, f"{idx + 1}. {b_obj.get('stage', 'BEAT')}")

                # 3-Tier Adaptive Frame-Time Guard
                ms = (time.perf_counter() - t0) * 1000.0
                if ms > 24.0 and self._quality > 0:
                    self._quality -= 1
                elif ms < 9.0 and self._quality < 2:
                    self._quality += 1

        hd.register_panel(
            "brahmand_vfx",
            "Brahmand 3D",
            "✦",
            lambda x, y, **o: BrahmandMasterPanel(x, y, **o),
        )
        _PANEL_REGISTERED = True
    except Exception:
        pass


# ── Race-Free & Kill-Switch-Safe Background Worker ───────────────────────────

def _worker(jid: int, query: str, action: str, lang: str, player) -> None:
    from plugins import _brahmand_research as research

    if _is_killed() or not _is_current_job(jid):
        return
    st = _get()
    prior_hist = st["history"][-4:]
    prev_title = st["blueprint"].get("title", "")
    _set(loading=True, status_line="SCANNING VAULT + ARXIV + CROSSREF...", query=query, lang=lang, player=player)

    kb = research.gather_knowledge(
        query,
        player=player,
        allow_live=(action in ("explore", "deeper")),
        deep_batch=(action == "deeper"),
    )
    if _is_killed() or not _is_current_job(jid):
        _set(loading=False, status_line="STOPPED")
        return

    # Fast local path for pure physics experiment lab runs (0 Gemini quota spent!)
    if action == "experiment":
        bp = _build_offline_blueprint(query, kb, lang, "")
        lab = kb["local"]["lab_run"]
        bp["title"] = f"PHYSICS LAB // {lab['id']}"[:44]
        bp["formula"] = f"{lab['input']}  =>  {lab['result']}"[:58]
        now = time.monotonic()
        _set(loading=False, status_line="LAB DONE", blueprint=bp, transition_at=now, beat_idx=0, beat_started=now)
        if player is not None and callable(getattr(player, "show_content", None)):
            try:
                player.show_content(bp["title"], f"EXPERIMENT: {lab['id']}\n{lab['input']} -> {lab['result']}\n\n{kb['context_block']}"[:3950])
            except Exception:
                pass
        _narrate(bp, lang, player)
        return

    _set(status_line="DIRECTING 3D SCENE + PHYSICS...")
    lang_rule = {
        "hindi": "Write subtitle, narration, hud_brief, and next_hook strictly in natural Hindi (Devanagari).",
        "english": "Write subtitle, narration, hud_brief, and next_hook strictly in vivid English.",
        "hinglish": "Write subtitle, narration, hud_brief, and next_hook strictly in natural Hinglish (Romanized Hindi + English science terms).",
    }[lang]

    flow_note = ""
    if action == "deeper":
        flow_note = (
            f"CONTINUITY (GO DEEPER): Prior scene was '{prev_title}' (recent: {prior_hist}). "
            "Do NOT repeat basics; dive into deeper equations, experiments, or scholarly findings."
        )
    elif action == "switch_lang":
        flow_note = f"LANGUAGE SWITCH: Re-narrate '{query}' cleanly in {lang.upper()}."

    raw_data = None
    raw_text = ""
    try:
        from plugins import _nexus_core as core
        core.STORM.start_task(f"3D KB: {query[:26]}")
        prompt = (
            f"{_DIRECTOR_PROMPT}\n{core.build_system_rules(query)}\n{lang_rule}\n"
            f"{flow_note}\nUSER QUERY: {query}\n\n"
            f"GROUNDED KNOWLEDGE PACK:\n{kb['context_block']}"
        )
        res = core.call_model(
            prompt,
            role="BrahmandDirector",
            tier="SMART",
            expect_json=True,
            required_keys=["title", "archetype", "beats"],
            use_cache=(action != "deeper"),
        )
        raw_data = res.get("data")
        raw_text = str(res.get("text") or res.get("error") or "")
    except Exception as exc:
        raw_text = f"Local knowledge mode ({type(exc).__name__})."

    if _is_killed() or not _is_current_job(jid):
        _set(loading=False, status_line="STOPPED")
        return

    bp = _merge_blueprint(raw_data, query, kb, lang, raw_text)
    hist = (prior_hist + [bp["title"]])[-8:]
    now = time.monotonic()
    _set(loading=False, status_line="ONLINE", blueprint=bp, history=hist, transition_at=now, beat_idx=0, beat_started=now)

    if player is not None and callable(getattr(player, "show_content", None)):
        hud_lines = [
            f"ENGINE: {bp['archetype'].upper()}  |  LANG: {lang.upper()}  |  CACHED KB: {kb['kb_cached_total']}",
            f"FORMULA: {bp['formula']}",
            "EXACT MATH: " + "  ·  ".join(bp["hud_metrics"]),
            "",
            bp["hud_brief"],
        ]
        if bp["next_hook"]:
            hud_lines.extend(["", f"NEXT: {bp['next_hook']}"])
        try:
            player.show_content(bp["title"], "\n".join(hud_lines)[:3950])
        except Exception:
            pass

    _narrate(bp, lang, player)


def _launch_worker(query: str, action: str, lang: str, player) -> None:
    try:
        from plugins import _nexus_core as core
        core.GOVERNOR.reset_cancel()
    except Exception:
        pass
    jid = _next_job()
    threading.Thread(
        target=_worker,
        args=(jid, query, action, lang, player),
        name=f"brahmand-job-{jid}",
        daemon=True,
    ).start()


def run(parameters: dict, player=None, session_memory=None) -> str:
    """Fast non-blocking entry point. Never raises."""
    try:
        _register_vfx_panel()
        params = dict(parameters or {})
        st = _get()

        action = str(params.get("action") or "explore").strip().lower()
        if action not in ("explore", "deeper", "experiment", "switch_lang", "replay", "stats"):
            action = "explore"

        if action == "stats":
            from plugins import _brahmand_vault as vault
            from plugins import _brahmand_research as research
            cached = research.KB_CACHE.count()
            total_exp = vault.ExperimentLab.total_catalog_experiments()
            summary = (
                f"Offline Science Vault: {len(vault.SCIENTISTS)} scientists, "
                f"{len(vault.LANDMARK_BOOKS)} landmark books, {total_exp} experiments "
                f"({len(vault.LANDMARK_EXPERIMENTS)} historic + 1,000 computable physics lab runs).\n"
                f"Capped JSON Live Cache (memory/nexus_brahmand_kb.json): {cached} indexed items.\n"
                "Live Connectors: arXiv, Crossref (millions of scholarly articles), OpenLibrary, Wikipedia."
            )
            if player is not None and callable(getattr(player, "show_content", None)):
                player.show_content("BRAHMAND KNOWLEDGE STATS", summary)
            return f"Brahmand holds 25 scientists, 100 books, {total_exp} experiments, {cached} cached items, and live arXiv, Crossref, and OpenLibrary."

        query = str(params.get("query") or st.get("query") or "Einstein spacetime and black holes").strip()
        lang = _detect_lang(str(params.get("language") or ""), query)

        if player is not None and callable(getattr(player, "run_tool", None)):
            try:
                player.run_tool("holo_desk", {"action": "add", "panel": "brahmand_vfx"})
            except Exception:
                pass

        if action == "replay" and st.get("query"):
            _set(transition_at=time.monotonic(), player=player)
            _narrate(st["blueprint"], lang, player)
            return f"Replaying 3D visualization for {st['blueprint']['title']}."

        _set(lang=lang, player=player)
        _launch_worker(query, action, lang, player)
        if action == "deeper":
            return f"Diving deeper into {query} with live papers and books in {lang} mode."
        if action == "experiment":
            return f"Running exact physics lab simulation for {query} in {lang} mode."
        return f"Pulling scientific sources and directing 3D VFX for {query} in {lang} mode."
    except Exception as exc:
        return f"Brahmand 3D hit an error: {type(exc).__name__}: {exc}"