"""
Plugin - Cosmos Journey: an animated panel for the Holo Desk that walks through
our conversation, stage by stage:

    1 physics        light that wanders inside the Sun, orbits
    2 beyond galaxies  a slowly turning spiral galaxy
    3 imagination    a foam of universes, each with its own rules
    4 Veda           rings of light from a still centre: Brahman, neti neti
    5 beyond         drifting stars + a fresh line the model imagines each time

    "Show the cosmos journey"           opens the Holo Desk with the panel
    "Next stage" / "Previous stage"     moves the panel on or back
    "Show the Vedic stage"              jumps to a stage (name or number)

Install: copy this file into plugins/ (next to holo_desk.py). Nothing else needs
to change - JARVIS discovers it by itself. It needs the Holo Desk to work.

The panel is registered on the desk with register_panel(), the way
_holo_desk_core.py says other plugins may. It only draws; it never creates a
Qt widget from a worker thread (see AGENTS.md).

The last stage asks the model (core.gemini, so the user's own provider and
quota rules apply) for one short imaginative line. That is creative randomness
inside the model's limits, not independence: if the model does not answer, a
built-in line is shown instead.
"""
from __future__ import annotations

import math
import random
import threading
import time
import weakref

try:
    from plugins import _holo_desk_core as D
except ImportError:             # loaded outside the package
    import _holo_desk_core as D  # type: ignore

from core.qt.QtCore import QPointF, QRectF, Qt
from core.qt.QtGui import QBrush, QColor, QPen, QRadialGradient

_NAME = "cosmos_journey"
_LOCK = threading.Lock()
_ACTIVE: "list[weakref.ref]" = []       # live cosmos panels, newest last
_AUTO_SECONDS = 16.0                    # a stage stays this long when nobody steers

STAGES = (
    ("physics", "1 · PHYSICS KE NIYAM",
     "Dhoop Suraj se 8 minute mein aati hai, par uske andar hazaaron saal bhatakti hai."),
    ("galaxies", "2 · GALAXIES KE PAAR",
     "Observable universe sirf 46 arab light-years ka hai. Uske aage ka hissa shayad hum kabhi na dekhein."),
    ("imagination", "3 · KALPANA KI UDAAN",
     "Anginat bubbles, har ek ke apne niyam. Ye kalpana hai, tathya nahi."),
    ("veda", "4 · VED: BRAHMAN",
     "Neti neti: jo bhi keh sakte ho, wo usse chhota hai. Nasadiya Sukta poochhta hai: kisne jaana?"),
    ("beyond", "5 · SABSE BAHAR",
     ""),
)

_FALLBACK = (
    "Sabse bahar ek khamoshi hai, aur us khamoshi mein pehla sawal abhi paida ho raha hai.",
    "Wahan 'andar' aur 'bahar' ka fark nahi, sirf ek jaagta hua 'main hoon'.",
    "Har ho sakti kahani wahan ek saath sunayi deti hai, jaise ek hi dhun ke anginat sur.",
    "Shayad bahar kuch nahi, aur wahi 'kuch nahi' sab kuch ko sambhaale hue hai.",
)

_THEMES = (
    "silence", "light", "a question being born", "music", "a sea of possible stories",
    "stillness", "a breath", "a seed",
)


def _c(r, g, b, a=255) -> QColor:
    return QColor(int(r), int(g), int(b), int(max(0, min(255, a))))


def _glow(p, centre: QPointF, radius: float, rgb, strength=170) -> None:
    g = QRadialGradient(centre, radius)
    g.setColorAt(0.0, _c(*rgb, strength))
    g.setColorAt(1.0, _c(*rgb, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(g))
    p.drawEllipse(centre, radius, radius)


def _noise(i: float) -> float:
    """A repeatable 0..1 value for index i."""
    return (math.sin(i * 12.9898) * 43758.5453) % 1.0


# ── stage drawings (each: p, area, tt = seconds in this stage) ───────────────

def _physics(p, area: QRectF, tt: float) -> None:
    c, r = area.center(), min(area.width(), area.height()) / 2
    _glow(p, c, r * 0.55, (255, 190, 80), 200)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(_c(255, 225, 150))
    p.drawEllipse(c, r * 0.09, r * 0.09)
    p.setBrush(Qt.BrushStyle.NoBrush)
    for k, (rad, speed) in enumerate(((0.45, 0.9), (0.68, 0.55), (0.9, 0.32))):
        p.setPen(QPen(_c(0, 160, 200, 70), 1))
        p.drawEllipse(c, r * rad, r * rad * 0.62)
        a = tt * speed + k * 2.1
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_c(120, 220, 255))
        p.drawEllipse(QPointF(c.x() + math.cos(a) * r * rad, c.y() + math.sin(a) * r * rad * 0.62), 4, 4)
    # a photon that wanders out slowly, with a fading trail
    for j in range(16):
        u = tt - j * 0.035
        if u < 0:
            continue
        f = (u * 0.12) % 1.0
        ang = u * 6.0 + math.sin(u * 3.1) * 1.4
        rad = r * (0.08 + 0.8 * f) + math.sin(u * 13) * 4
        pt = QPointF(c.x() + math.cos(ang) * rad, c.y() + math.sin(ang) * rad * 0.8)
        p.setBrush(_c(255, 245, 200, 255 - j * 15))
        p.drawEllipse(pt, 3.2 - j * 0.12, 3.2 - j * 0.12)


def _galaxy(p, area: QRectF, tt: float) -> None:
    c, r = area.center(), min(area.width(), area.height()) / 2
    _glow(p, c, r * 0.4, (200, 160, 255), 120)
    p.setPen(Qt.PenStyle.NoPen)
    n = 320
    for i in range(n):
        k = i / n
        arm = i % 2
        ang = k * 9.0 + arm * math.pi + tt * 0.22 + (_noise(i) - 0.5) * 0.5
        rad = (0.05 + k) * r * 0.95
        x = c.x() + math.cos(ang) * rad
        y = c.y() + math.sin(ang) * rad * 0.55
        p.setBrush(_c(160 + 90 * k, 200 - 70 * k, 255, 60 + 170 * (1 - k)))
        s = 1.2 + 1.8 * (1 - k)
        p.drawEllipse(QPointF(x, y), s, s)


def _bubbles(p, area: QRectF, tt: float) -> None:
    for i in range(10):
        ph = _noise(i + 1) * 6.28
        x = area.center().x() + math.sin(tt * 0.3 + ph) * area.width() * 0.34 * (0.4 + _noise(i + 7))
        y = area.center().y() + math.cos(tt * 0.27 + ph * 1.3) * area.height() * 0.32 * (0.4 + _noise(i + 3))
        rad = (22 + 38 * _noise(i + 11)) * (1 + 0.12 * math.sin(tt * 1.4 + ph))
        col = QColor.fromHsv(int((i * 37 + tt * 8) % 360), 150, 255, 150)
        p.setPen(QPen(col, 2))
        p.setBrush(QColor(col.red(), col.green(), col.blue(), 28))
        p.drawEllipse(QPointF(x, y), rad, rad)


def _veda(p, area: QRectF, tt: float) -> None:
    c, r = area.center(), min(area.width(), area.height()) / 2
    for i in range(6):
        f = (tt * 0.16 + i / 6) % 1.0
        p.setPen(QPen(_c(255, 205, 100, 210 * (1 - f)), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(c, r * f, r * f)
    _glow(p, c, r * 0.32, (255, 215, 120), 230)
    p.setPen(_c(255, 245, 215))
    p.setFont(D._font(26, True))
    p.drawText(QRectF(c.x() - 40, c.y() - 24, 80, 48), Qt.AlignmentFlag.AlignCenter, "ॐ")


def _beyond(p, area: QRectF, tt: float) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    for i in range(80):
        x = area.left() + ((_noise(i) + tt * 0.01 * (0.3 + _noise(i + 5))) % 1.0) * area.width()
        y = area.top() + _noise(i + 40) * area.height()
        tw = 0.5 + 0.5 * math.sin(tt * (0.8 + _noise(i + 9)) + i)
        p.setBrush(_c(190, 230, 255, 40 + 190 * tw))
        s = 1 + 1.6 * _noise(i + 21)
        p.drawEllipse(QPointF(x, y), s, s)
    _glow(p, area.center(), min(area.width(), area.height()) * 0.2, (140, 200, 255), 90)


_DRAW = {"physics": _physics, "galaxies": _galaxy, "imagination": _bubbles,
         "veda": _veda, "beyond": _beyond}


# ── the panel ────────────────────────────────────────────────────────────────

class CosmosPanel(D.Panel):
    kind, title, size, refresh = "cosmos", "Cosmos", (560.0, 470.0), 40.0

    def __init__(self, x, y, **options):
        super().__init__(x, y, **options)
        self.stage = 0
        topic = str(options.get("topic") or "").strip().lower()
        if topic:
            self.stage = _find_stage(topic, 0)
        self.auto = not topic
        self._t0 = time.monotonic()
        self._line_i = 0
        with _LOCK:
            _ACTIVE.append(weakref.ref(self))
            del _ACTIVE[:-4]

    def go(self, stage: int, manual: bool = True) -> None:
        self.stage = stage % len(STAGES)
        self._t0 = time.monotonic()
        if manual:
            self.auto = False

    def load(self):
        """Off the window's thread, every `refresh` seconds: one imagined line."""
        line = ""
        try:
            from core import gemini
            theme = random.choice(_THEMES)
            prompt = (
                "Write ONE short, original, awe-inspiring sentence (at most 22 words) in Hinglish "
                "(Hindi written in Roman letters) imagining what lies beyond the universe, beyond "
                f"physics and beyond thought. Theme: {theme}. It is imagination, not a fact. "
                "Reply with the sentence only, no quotes, no preamble."
            )
            text = gemini.text(prompt, tier=gemini.FAST)
            if isinstance(text, str):
                line = " ".join(text.split()).strip(" \"'")
        except Exception:
            line = ""
        if not (8 <= len(line) <= 220):
            line = _FALLBACK[self._line_i % len(_FALLBACK)]
            self._line_i += 1
        return {"line": line}

    def _caption(self) -> str:
        key, _title, line = STAGES[self.stage]
        if key == "beyond":
            if isinstance(self.data, dict) and self.data.get("line"):
                return str(self.data["line"])
            return _FALLBACK[0]
        return line

    def paint_body(self, p, body, t):
        try:
            now = time.monotonic()
            if self.auto and now - self._t0 > _AUTO_SECONDS:
                self.go(self.stage + 1, manual=False)
            tt = now - self._t0
            key, title, _line = STAGES[self.stage]
            area = QRectF(body.left(), body.top(), body.width(), body.height() - 84)
            p.save()
            p.setClipRect(area)
            _DRAW[key](p, area, tt)
            p.restore()
            fade = max(0.0, min(1.0, tt / 1.2))
            p.setPen(_c(0, 212, 255, 255 * fade))
            p.setFont(D._font(12, True))
            p.drawText(QRectF(body.left(), body.bottom() - 80, body.width(), 22),
                       Qt.AlignmentFlag.AlignCenter, title)
            p.setPen(_c(200, 248, 255, 255 * fade))
            p.setFont(D._font(10))
            flags = int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop) | int(Qt.TextFlag.TextWordWrap)
            p.drawText(QRectF(body.left() + 8, body.bottom() - 56, body.width() - 16, 56), flags, self._caption())
        except Exception:
            try:
                p.restore()
            except Exception:
                pass

    def describe(self):
        _key, title, _line = STAGES[self.stage]
        return f"{title}. {self._caption()}"


D.register_panel("cosmos", "Cosmos", "✦", CosmosPanel)


def _live() -> "CosmosPanel | None":
    with _LOCK:
        for ref in reversed(_ACTIVE):
            panel = ref()
            if panel is not None and not panel.closing:
                return panel
    return None


def _find_stage(word: str, default: int) -> int:
    word = (word or "").strip().lower()
    if word.isdigit():
        n = int(word)
        return n - 1 if 1 <= n <= len(STAGES) else default
    aliases = {"ved": "veda", "vedic": "veda", "brahman": "veda", "physics": "physics",
               "galaxy": "galaxies", "galaxies": "galaxies", "kalpana": "imagination",
               "imagination": "imagination", "multiverse": "imagination",
               "bahar": "beyond", "beyond": "beyond", "last": "beyond"}
    word = aliases.get(word, word)
    for i, (key, _t, _l) in enumerate(STAGES):
        if key == word:
            return i
    return default


# ── the tool ─────────────────────────────────────────────────────────────────

PLUGIN = {
    "level": "basic",
    "label": "Cosmos Journey",
    "summary": "An animated Holo Desk panel: physics, galaxies, imagination, Veda, and what lies beyond.",
    "setup": [
        "Needs the Holo Desk (and so a webcam) - see the holo_desk plugin.",
        "Say: \"Show the cosmos journey.\"",
        "Say: \"Next stage\", \"previous stage\" or \"show the Vedic stage\".",
    ],
    "name": _NAME,
    "brief": "Cosmos Journey: an animated story panel on the Holo Desk (physics, galaxies, imagination, Veda, beyond).",
    "description": (
        "Cosmos Journey: an animated panel on the Holo Desk that walks through physics, galaxies, "
        "imagination, the Vedic idea of Brahman, and what lies beyond. action='open' ('show the cosmos "
        "journey', 'show our space story on the desk'; opens the Holo Desk if needed). action='next' / "
        "'prev' moves the panel on or back. action='stage' with stage = a number 1-5 or a name "
        "(physics, galaxies, imagination, veda, beyond) jumps to it. Not for ordinary text panels "
        "(use holo_desk, panel='text')."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "'open', 'next', 'prev' or 'stage'"},
            "stage": {"type": "STRING", "description": "for stage: 1-5 or physics, galaxies, imagination, veda, beyond"},
        },
        "required": [],
    },
}


def _desk():
    try:
        from plugins import holo_desk as HD
    except ImportError:
        import holo_desk as HD  # type: ignore
    return HD


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        parameters = parameters or {}
        action = str(parameters.get("action") or "open").strip().lower()

        if action in ("next", "prev", "previous", "back", "stage", "goto"):
            panel = _live()
            if panel is None:
                return "Sir, the cosmos panel is not on the desk. Say 'show the cosmos journey' first."
            if action == "next":
                panel.go(panel.stage + 1)
            elif action in ("prev", "previous", "back"):
                panel.go(panel.stage - 1)
            else:
                panel.go(_find_stage(str(parameters.get("stage") or ""), panel.stage))
            return f"Now showing: {STAGES[panel.stage][1]}."

        topic = str(parameters.get("stage") or "").strip()
        result = _desk().run({"action": "show", "panel": "cosmos", "topic": topic}, player, session_memory)
        if isinstance(result, str) and result.startswith("status=failed"):
            return "Sir, I could not open the Holo Desk: " + result.replace("status=failed reason=", "")
        if player:
            try:
                player.write_log("JARVIS: Cosmos journey is on the Holo Desk.")
            except Exception:
                pass
        return "The cosmos journey is on the Holo Desk, sir."
    except Exception as e:
        return f"Sir, the cosmos journey failed: {e}"
