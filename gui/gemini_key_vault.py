from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QFrame,QHBoxLayout,QLabel,QLineEdit,QPushButton,QScrollArea,QVBoxLayout,QWidget
from gui.style import hud_font
from gui.theme import C
from memory.config_manager import get_gemini_keys,save_gemini_keys
class GeminiKeyVaultOverlay(QFrame):
    _OW,_OH=560,520
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setObjectName("GeminiKeyVaultOverlay")
        self.setFixedSize(self._OW,self._OH)
        self.setStyleSheet(f"QFrame#GeminiKeyVaultOverlay{{background:rgba(10,16,30,0.97);border:1px solid {C.PRI};border-radius:12px;}}")
        lay=QVBoxLayout(self); lay.setContentsMargins(20,16,20,16); lay.setSpacing(10)
        hdr=QHBoxLayout(); t=QLabel("GEMINI KEY VAULT  (20 SLOTS)"); t.setFont(hud_font(12,QFont.Weight.Bold)); t.setStyleSheet(f"color:{C.PRI};border:none;background:transparent;")
        x=QPushButton("X"); x.setFixedSize(28,28); x.clicked.connect(self.close); hdr.addWidget(t); hdr.addStretch(); hdr.addWidget(x); lay.addLayout(hdr)
        ks=get_gemini_keys()
        self._cnt=QLabel(f"Active Pool: {len(ks)} / 20 key(s)"); self._cnt.setFont(hud_font(9,QFont.Weight.Bold)); self._cnt.setStyleSheet(f"color:{C.PRI};border:none;background:transparent;"); lay.addWidget(self._cnt)
        sc=QScrollArea(); sc.setWidgetResizable(True); sc.setStyleSheet("QScrollArea{border:none;background:transparent;}")
        box=QWidget(); box.setStyleSheet("background:transparent;"); bl=QVBoxLayout(box); bl.setContentsMargins(0,0,6,0); bl.setSpacing(6)
        self._inputs=[]
        for i in range(1,21):
            r=QHBoxLayout(); lb=QLabel(f"Gemini Key #{i}"); lb.setFixedWidth(105); lb.setFont(hud_font(9)); lb.setStyleSheet(f"color:{C.TEXT_DIM};border:none;background:transparent;")
            ed=QLineEdit(); ed.setPlaceholderText(f"Paste Gemini Key #{i} (AIzaSy...)"); ed.setText(ks[i-1] if i<=len(ks) else "")
            ed.setStyleSheet(f"QLineEdit{{background:rgba(6,10,20,0.96);color:{C.TEXT};border:1px solid {C.BORDER};border-radius:6px;padding:6px;font-family:Consolas;font-size:11px;}}")
            self._inputs.append(ed); r.addWidget(lb); r.addWidget(ed,1); bl.addLayout(r)
        sc.setWidget(box); lay.addWidget(sc,1)
        row=QHBoxLayout(); sb=QPushButton("SAVE ALL KEYS"); sb.setFixedHeight(34); sb.setStyleSheet(f"QPushButton{{background:rgba(0,210,255,0.18);color:{C.PRI};border:1px solid {C.PRI};border-radius:6px;font-weight:bold;}}"); sb.clicked.connect(self._save)
        cb=QPushButton("CLOSE"); cb.setFixedHeight(34); cb.clicked.connect(self.close); row.addWidget(sb,2); row.addWidget(cb,1); lay.addLayout(row)
    def _save(self):
        vals=[e.text().strip() for e in self._inputs if e.text().strip()]
        ks=save_gemini_keys(vals)
        for i,e in enumerate(self._inputs): e.setText(ks[i] if i<len(ks) else "")
        self._cnt.setText(f"Saved Pool: {len(ks)} / 20 key(s) OK")
