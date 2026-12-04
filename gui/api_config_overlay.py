import gui.theme as _t
globals().update({k:v for k,v in vars(_t).items() if k.startswith("_") and not k.startswith("__")})
if "_rgba" not in globals():
    from PyQt6.QtGui import QColor as _QC
    def _rgba(c, a): q=_QC(c); return f"rgba({q.red()},{q.green()},{q.blue()},{a})"

import json
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import *
from gui.theme import *
from gui.overlays import _HudOverlay

from PyQt6.QtGui import QFont as _QF
import gui.look as _lk, gui.widgets as _wg
for _m in (_lk, _wg):
    globals().update({k:v for k,v in vars(_m).items() if not k.startswith("__")})
if "_f" not in globals():
    def _f(sz=11, bold=False, mono=False): return _QF("Consolas" if mono else "Segoe UI", int(sz), _QF.Weight.Bold if bold else _QF.Weight.Normal)
for _k,_v in (("_FS_MICRO",9),("_FS_SMALL",10),("_FS_LABEL",11),("_FS_DATA",12),("_FS_MONO",11),("_FS_TITLE",14)): globals().setdefault(_k,_v)

globals().setdefault('_FS_BODY', 11)
globals().setdefault('_FS_CAPTION', 11)
globals().setdefault('_FS_DATA', 11)
globals().setdefault('_FS_LABEL', 11)
globals().setdefault('_FS_MICRO', 11)
globals().setdefault('_FS_MONO', 11)
globals().setdefault('_FS_SMALL', 11)
globals().setdefault('_FS_TITLE', 11)

class _CShim:
    _FB={"GLASS":"#0b121c","BG":"#090e16","CARD":"#101926","SURFACE":"#101926","BORDER":"#1c3344","TEXT":"#e6f4ff","TEXT_DIM":"#7f9bb3","MUTED":"#7f9bb3","ACCENT":"#00d4ff","CYAN":"#00d4ff","OK":"#22c55e","WARN":"#f59e0b","ERR":"#ef4444","RED":"#ef4444"}
    def __getattr__(self, k): return getattr(_t.C, k, self._FB.get(k, "#0d1520"))
C = _CShim()

import gui.style as _st, gui.overlays as _ov
for _m in (_st, _ov):
    globals().update({k:v for k,v in vars(_m).items() if k.startswith("_") and not k.startswith("__")})
if "_glass_border" not in globals():
    def _glass_border(bright=False): return _rgba(C.ACCENT, 0.45 if bright else 0.22)

def _api_field_qss(error: bool = False) -> str:
    """One look for every key input in the API overlay."""
    edge = C.RED if error else "rgba(255, 255, 255, 0.12)"
    focus = C.RED if error else C.PRI
    return f"""
        QLineEdit {{
            background: rgba(0, 0, 0, 0.30); color: {C.TEXT};
            border: 1px solid {edge}; border-radius: 6px; padding: 0 8px;
            selection-background-color: {_rgba(C.PRI, 0.45)};
        }}
        QLineEdit:focus {{ border: 1px solid {focus}; }}
    """

def _section_label(text: str) -> QLabel:
    """Section heading: Title Case, bold, primary text — always the same look."""
    l = QLabel(text)
    l.setFont(_f(_FS_BODY, True))
    l.setStyleSheet(f"color: {C.TEXT}; background: transparent; border: none; "
                    f"padding: 2px 0 1px 0;")
    return l

class GeminiKeyRow(QWidget):
    """One Gemini key field with its own ✕ button."""

    remove_requested = pyqtSignal(object)      # emits the row itself
    _H = 32

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self.setFixedHeight(self._H)
        self._err = False

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        self.edit = QLineEdit(text)
        self.edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.edit.setPlaceholderText("AIza…")
        self.edit.setFont(_f(_FS_BODY))
        self.edit.setFixedHeight(self._H)
        self.edit.setStyleSheet(_api_field_qss())
        self.edit.textChanged.connect(lambda _t: self.set_error(False))
        lay.addWidget(self.edit, 1)

        self._x = QPushButton("✕")
        self._x.setFixedSize(self._H, self._H)
        self._x.setFont(_f(_FS_BODY, True))
        self._x.setCursor(Qt.CursorShape.PointingHandCursor)
        self._x.setToolTip("Remove this key")
        self._x.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {C.TEXT_MED};
                border: 1px solid rgba(255, 255, 255, 0.10); border-radius: 6px; }}
            QPushButton:hover {{ color: #ffffff; background: rgba(255, 51, 85, 0.25);
                border-color: rgba(255, 51, 85, 0.6); }}
        """)
        self._x.clicked.connect(lambda: self.remove_requested.emit(self))
        lay.addWidget(self._x)

    def text(self) -> str:
        return self.edit.text().strip()

    def set_reveal(self, on: bool) -> None:
        self.edit.setEchoMode(QLineEdit.EchoMode.Normal if on
                              else QLineEdit.EchoMode.Password)

    def set_error(self, on: bool) -> None:
        if on != self._err:
            self._err = on
            self.edit.setStyleSheet(_api_field_qss(on))


class GeminiKeyList(QWidget):
    """Dynamic list of Gemini key fields.

    `+` adds a row, `✕` on a row removes it. The last row is never deleted —
    its ✕ just clears it — so there is always somewhere to type.
    Up to _VISIBLE rows show at once; more scroll inside the list.
    """

    changed = pyqtSignal()           # row count changed → host may resize
    _SP = 6
    _VISIBLE = 4

    def __init__(self, keys=(), parent=None):
        super().__init__(parent)
        self._rows: list[GeminiKeyRow] = []
        self._reveal = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        head = QHBoxLayout()
        head.setSpacing(6)
        head.addWidget(_section_label("Gemini API Keys"), 1)
        self._add_btn = QPushButton("+")
        self._add_btn.setFixedSize(28, 28)
        self._add_btn.setFont(_f(_FS_DATA, True))
        self._add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_btn.setToolTip("Add another Gemini key")
        self._add_btn.setStyleSheet(f"""
            QPushButton {{ background: {_rgba(C.PRI, 0.12)}; color: {C.TEXT};
                border: 1px solid {_rgba(C.PRI, 0.45)}; border-radius: 6px; }}
            QPushButton:hover {{ background: {_rgba(C.PRI, 0.28)}; border-color: {C.PRI}; }}
            QPushButton:pressed {{ background: {_rgba(C.PRI, 0.40)}; }}
        """)
        self._add_btn.clicked.connect(lambda: self.add_row())
        head.addWidget(self._add_btn)
        lay.addLayout(head)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet(f"""
            QScrollArea {{ background: transparent; border: none; }}
            QScrollArea > QWidget > QWidget {{ background: transparent; }}
            QScrollBar:vertical {{ background: transparent; width: 6px; margin: 0; }}
            QScrollBar::handle:vertical {{ background: {_rgba(C.PRI, 0.30)};
                border-radius: 3px; min-height: 20px; }}
            QScrollBar::handle:vertical:hover {{ background: {_rgba(C.PRI, 0.5)}; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
        """)
        self._host = QWidget()
        self._host.setObjectName("geminiKeyHost")
        self._host.setStyleSheet("QWidget#geminiKeyHost { background: transparent; }")
        self._v = QVBoxLayout(self._host)
        self._v.setContentsMargins(0, 0, 0, 0)
        self._v.setSpacing(self._SP)
        self._v.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._scroll.setWidget(self._host)
        lay.addWidget(self._scroll)

        for k in (list(keys) or [""]):
            self.add_row(k, focus=False)

    # ── rows ───────────────────────────────────────────────────────────────
    def add_row(self, text: str = "", focus: bool = True) -> GeminiKeyRow:
        row = GeminiKeyRow(text, self._host)
        row.set_reveal(self._reveal)
        row.remove_requested.connect(self.remove_row)
        self._v.addWidget(row)
        self._rows.append(row)
        self._fit()
        if focus:
            row.edit.setFocus()
            QTimer.singleShot(0, self._scroll_to_end)
        return row

    def remove_row(self, row: GeminiKeyRow) -> None:
        if row not in self._rows:
            return
        if len(self._rows) == 1:               # keep one field alive: just clear it
            row.edit.clear()
            row.edit.setFocus()
            return
        self._rows.remove(row)
        self._v.removeWidget(row)
        row.hide()
        row.deleteLater()
        self._fit()

    def _fit(self) -> None:
        n = max(1, len(self._rows))
        h = n * GeminiKeyRow._H + (n - 1) * self._SP
        cap = self._VISIBLE * GeminiKeyRow._H + (self._VISIBLE - 1) * self._SP
        self._scroll.setFixedHeight(min(h, cap) + 2)
        self.changed.emit()

    def _scroll_to_end(self) -> None:
        bar = self._scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    # ── data ───────────────────────────────────────────────────────────────
    def keys(self) -> list[str]:
        """Non-empty, de-duplicated, in order. A field holding several keys
        separated by commas/spaces (pasted list) is split, like the setup box."""
        out: list[str] = []
        for r in self._rows:
            for k in r.text().replace(",", " ").split():
                if k not in out:
                    out.append(k)
        return out

    def set_reveal(self, on: bool) -> None:
        self._reveal = on
        for r in self._rows:
            r.set_reveal(on)

    def flag_empty(self) -> None:
        """Mark the first field red and focus it (nothing was entered)."""
        if self._rows:
            self._rows[0].set_error(True)
            self._rows[0].edit.setFocus()


class ApiConfigOverlay(_HudOverlay):          # _HudOverlay is a QWidget
    """Glass popup: Gemini key list + OpenRouter key + Groq key.

    [APPLY & SAVE] writes config/api_keys.json (read-modify-write, so every
    other setting survives) and calls core.gemini.api_keys(refresh=True).
    Gemini schema matches SetupOverlay: first key → "gemini_api_key",
    the rest → "gemini_api_keys". Empty OpenRouter/Groq field removes its key.
    """

    saved  = pyqtSignal()
    closed = pyqtSignal()

    _OW = 440
    _OPENROUTER_FIELD = "openrouter_api_key"
    _GROQ_FIELD       = "groq_api_key"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("apiConfig")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(self._OW)
        self.setStyleSheet(f"""
            QWidget#apiConfig {{
                background: {_rgba(C.GLASS, 0.86)};
                border: 1px solid {_glass_border(True)};
                border-radius: 14px;
            }}
            QWidget#apiConfig QLabel {{ background: transparent; border: none; }}
        """)

        cfg = _read_full_config()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 16, 22, 18)
        lay.setSpacing(8)

        # ── title bar ──
        bar = QHBoxLayout()
        bar.setSpacing(6)
        title = QLabel("◈  API CONFIGURATION")
        title.setFont(_f(_FS_DATA + 1, True))
        title.setStyleSheet(f"color: {C.TEXT};")
        bar.addWidget(title, 1)

        small = f"""
            QPushButton {{ background: transparent; color: {C.TEXT_MED};
                border: 1px solid rgba(255, 255, 255, 0.10); border-radius: 6px; }}
            QPushButton:hover {{ color: #ffffff; background: {_rgba(C.PRI, 0.14)};
                border-color: {_rgba(C.PRI, 0.5)}; }}
            QPushButton:checked {{ color: {C.TEXT}; background: {_rgba(C.PRI, 0.22)};
                border-color: {C.PRI}; }}
        """
        self._eye = QPushButton("👁")
        self._eye.setCheckable(True)
        self._eye.setFixedSize(28, 28)
        self._eye.setCursor(Qt.CursorShape.PointingHandCursor)
        self._eye.setToolTip("Show / hide keys")
        self._eye.setStyleSheet(small)
        self._eye.toggled.connect(self._set_reveal)
        bar.addWidget(self._eye)

        xbtn = QPushButton("✕")
        xbtn.setFixedSize(28, 28)
        xbtn.setFont(_f(_FS_BODY, True))
        xbtn.setCursor(Qt.CursorShape.PointingHandCursor)
        xbtn.setToolTip("Close without saving  [Esc]")
        xbtn.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {C.TEXT_MED};
                border: 1px solid rgba(255, 255, 255, 0.10); border-radius: 6px; }}
            QPushButton:hover {{ color: #ffffff; background: rgba(255, 51, 85, 0.25);
                border-color: rgba(255, 51, 85, 0.6); }}
        """)
        xbtn.clicked.connect(self._do_close)
        bar.addWidget(xbtn)
        lay.addLayout(bar)

        sub = QLabel("Stored locally in config/api_keys.json")
        sub.setFont(_f(_FS_CAPTION))
        sub.setStyleSheet(f"color: {C.TEXT_DIM};")
        lay.addWidget(sub)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"color: {_glass_border()};")
        lay.addWidget(sep)

        # ── Gemini (dynamic) ──
        self._gemini = GeminiKeyList(self._saved_gemini_keys(cfg))
        self._gemini.changed.connect(self._refit)
        lay.addWidget(self._gemini)
        lay.addSpacing(4)

        # ── OpenRouter / Groq ──
        self._or_edit   = self._key_field(cfg.get(self._OPENROUTER_FIELD, ""), "sk-or-…")
        self._groq_edit = self._key_field(cfg.get(self._GROQ_FIELD, ""), "gsk_…")
        lay.addWidget(_section_label("OpenRouter API Key"))
        lay.addWidget(self._or_edit)
        lay.addSpacing(2)
        lay.addWidget(_section_label("Groq API Key"))
        lay.addWidget(self._groq_edit)

        # ── status + buttons ──
        self._status = QLabel("")
        self._status.setFont(_f(_FS_CAPTION))
        self._status.setWordWrap(True)
        self._status.setMinimumHeight(16)
        lay.addWidget(self._status)

        row = QHBoxLayout()
        row.setSpacing(8)
        cancel = QPushButton("CANCEL")
        cancel.setFixedHeight(34)
        cancel.setFont(_f(_FS_BODY, True))
        cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.setStyleSheet(f"""
            QPushButton {{ background: rgba(255, 255, 255, 0.04); color: {C.TEXT_MED};
                border: 1px solid rgba(255, 255, 255, 0.10); border-radius: 6px; }}
            QPushButton:hover {{ color: {C.TEXT}; background: {_rgba(C.PRI, 0.08)};
                border-color: {_rgba(C.PRI, 0.4)}; }}
        """)
        cancel.clicked.connect(self._do_close)
        row.addWidget(cancel, 1)

        apply_btn = QPushButton("APPLY && SAVE")     # && = literal & (no mnemonic)
        apply_btn.setFixedHeight(34)
        apply_btn.setFont(_f(_FS_BODY, True))
        apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        apply_btn.setStyleSheet(f"""
            QPushButton {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 {_rgba(C.PRI, 0.30)}, stop:1 {_rgba(C.PRI, 0.12)});
                color: {C.TEXT}; border: 1px solid {_rgba(C.PRI, 0.6)}; border-radius: 6px; }}
            QPushButton:hover {{ border-color: {C.PRI}; background: {_rgba(C.PRI, 0.34)}; }}
            QPushButton:pressed {{ background: {_rgba(C.PRI, 0.46)}; }}
        """)
        apply_btn.clicked.connect(self._apply)
        row.addWidget(apply_btn, 2)
        lay.addLayout(row)

    # ── helpers ────────────────────────────────────────────────────────────
    @staticmethod
    def _key_field(text: str, placeholder: str) -> QLineEdit:
        e = QLineEdit(str(text or ""))
        e.setEchoMode(QLineEdit.EchoMode.Password)
        e.setPlaceholderText(placeholder)
        e.setFont(_f(_FS_BODY))
        e.setFixedHeight(32)
        e.setStyleSheet(_api_field_qss())
        return e

    @staticmethod
    def _saved_gemini_keys(cfg: dict) -> list[str]:
        out: list[str] = []
        for v in (cfg.get("gemini_api_key"), cfg.get("gemini_api_keys")):
            for item in (v if isinstance(v, (list, tuple)) else [v]):
                for k in str(item or "").replace(",", " ").split():
                    if k not in out:
                        out.append(k)
        return out

    def _set_reveal(self, on: bool) -> None:
        self._gemini.set_reveal(on)
        mode = QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password
        self._or_edit.setEchoMode(mode)
        self._groq_edit.setEchoMode(mode)

    def _say(self, msg: str, error: bool = False) -> None:
        self._status.setStyleSheet(f"color: {C.RED if error else C.GREEN};")
        self._status.setText(msg)

    def _refit(self) -> None:
        """Rows were added/removed: resize and keep the panel centred."""
        # Qt passes a child's size-hint change upward through a *posted* event,
        # so at this point our own layout still holds the old hint. Refresh
        # bottom-up by hand, then resize.
        self._gemini.layout().invalidate()
        self._gemini.layout().activate()
        self._gemini.updateGeometry()
        lay = self.layout()
        lay.invalidate()
        lay.activate()
        self.adjustSize()
        p = self.parentWidget()
        if p is not None:
            self.move(max(0, (p.width()  - self.width())  // 2),
                      max(0, (p.height() - self.height()) // 2))

    # ── save ───────────────────────────────────────────────────────────────
    @classmethod
    def _write(cls, gemini: list[str], openrouter: str, groq: str) -> None:
        os.makedirs(CONFIG_DIR, exist_ok=True)
        data = _read_full_config()                # keep every other setting
        data["gemini_api_key"] = gemini[0]
        if len(gemini) > 1:
            data["gemini_api_keys"] = gemini[1:]
        else:
            data.pop("gemini_api_keys", None)
        for field, val in ((cls._OPENROUTER_FIELD, openrouter),
                           (cls._GROQ_FIELD, groq)):
            if val:
                data[field] = val
            else:
                data.pop(field, None)
        tmp = API_FILE.with_name(API_FILE.name + ".tmp")
        tmp.write_text(json.dumps(data, indent=4), encoding="utf-8")
        os.replace(tmp, API_FILE)                 # never leaves a half-written file

    def _apply(self) -> None:
        gemini = self._gemini.keys()
        if not gemini:
            self._gemini.flag_empty()
            self._say("Add at least one Gemini key.", error=True)
            return
        try:
            self._write(gemini,
                        self._or_edit.text().strip(),
                        self._groq_edit.text().strip())
        except Exception as e:                    # noqa: BLE001 - shown, not fatal
            self._say(f"Save failed — {e}", error=True)
            return
        try:                                      # key list is cached; reload it now
            from core import gemini as _g
            _g.api_keys(refresh=True)
        except Exception as e:                    # noqa: BLE001
            print(f"[UI] gemini.api_keys(refresh=True) failed: {e}")
        self.saved.emit()
        self._do_close()

    def _do_close(self) -> None:
        self.hide()
        self.closed.emit()


