"""gui/telegram_call_overlay.py - Telegram Two-Way Voice Call configuration & built-in console."""
import json
import os
import sys
from pathlib import Path

from PyQt6.QtCore import QProcess, QProcessEnvironment
from PyQt6.QtGui import QTextCursor
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
DOWNLOADS_DIR = Path.home() / "Downloads"
CONFIG_PATH = DOWNLOADS_DIR / "telegram_call_config.json"
BRIDGE_SCRIPT = ROOT_DIR / "jarvis_call_bridge.py"


def _find_bridge_python() -> str:
    """Prefer the user's venv python if present, else fall back to current sys.executable."""
    candidates = (
        ROOT_DIR / ".venv" / "Scripts" / "python.exe",
        Path.home() / "venv" / "Scripts" / "python.exe",
        ROOT_DIR / "venv" / "Scripts" / "python.exe",
        ROOT_DIR / ".venv" / "bin" / "python",
        Path.home() / "venv" / "bin" / "python",
        ROOT_DIR / "venv" / "bin" / "python",
    )
    for c in candidates:
        if c.exists():
            return str(c)
    return sys.executable


class TelegramCallOverlay(QDialog):
    """Settings, auto-phone login, OTP box & live console for Jarvis Telegram Voice Calls."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._proc: QProcess | None = None
        self._auto_phone_sent = False
        self.setWindowTitle("Telegram Voice Call - Jarvis")
        self.setMinimumWidth(520)
        self.setStyleSheet(
            """
            QDialog { background-color: #0b111b; color: #e6f1ff; }
            QLabel { color: #cfe6ff; font-size: 12px; }
            QLineEdit, QComboBox {
                background-color: #121c2b; color: #ffffff;
                border: 1px solid #24405c; border-radius: 6px; padding: 6px 8px;
            }
            QTextEdit {
                background-color: #070c14; color: #9be9a8;
                border: 1px solid #24405c; border-radius: 6px; padding: 6px;
                font-family: Consolas, monospace; font-size: 11px;
            }
            QPushButton {
                background-color: #16304b; color: #e6f1ff;
                border: 1px solid #2e6da4; border-radius: 6px; padding: 7px 12px;
                font-weight: bold;
            }
            QPushButton:hover { background-color: #1e4268; }
            """
        )
        self._build_ui()
        self._load_config()

    def _build_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setSpacing(8)
        lay.setContentsMargins(18, 14, 18, 14)

        title = QLabel("TELEGRAM VOICE CALL")
        title.setStyleSheet("font-size: 15px; font-weight: bold; color: #5ad7ff;")
        lay.addWidget(title)

        sub = QLabel(f"Config saved locally in: {CONFIG_PATH}")
        sub.setStyleSheet("font-size: 11px; color: #7f9bb8;")
        lay.addWidget(sub)

        lay.addWidget(QLabel("Telegram API ID (numbers only, from my.telegram.org):"))
        self.api_id_in = QLineEdit()
        self.api_id_in.setPlaceholderText("e.g. 12345678")
        lay.addWidget(self.api_id_in)

        lay.addWidget(QLabel("Telegram API Hash:"))
        self.api_hash_in = QLineEdit()
        self.api_hash_in.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_hash_in.setPlaceholderText("Your api_hash")
        lay.addWidget(self.api_hash_in)

        lay.addWidget(QLabel("Your Main Phone Number (jis par call aayega, with +91):"))
        self.phone_in = QLineEdit()
        self.phone_in.setPlaceholderText("e.g. +918171568632")
        lay.addWidget(self.phone_in)

        # Block 1: Jarvis Caller Number
        lay.addWidget(QLabel("Jarvis Caller Phone Number (jis account se call jayega, with +91):"))
        self.caller_phone_in = QLineEdit()
        self.caller_phone_in.setPlaceholderText("e.g. +9170175296XX")
        lay.addWidget(self.caller_phone_in)

        lay.addWidget(QLabel("Voice Language:"))
        self.lang_box = QComboBox()
        self.lang_box.addItems(["hi", "en"])
        lay.addWidget(self.lang_box)

        self.status_lbl = QLabel("Status: Ready")
        self.status_lbl.setStyleSheet("color: #7ee787; font-size: 12px;")
        lay.addWidget(self.status_lbl)

        row1 = QHBoxLayout()
        save_btn = QPushButton("Save Config")
        save_btn.clicked.connect(self._save_config)
        row1.addWidget(save_btn)

        standby_btn = QPushButton("Start Standby")
        standby_btn.clicked.connect(lambda: self._start_bridge("standby"))
        row1.addWidget(standby_btn)
        lay.addLayout(row1)

        row2 = QHBoxLayout()
        call_btn = QPushButton("Call Me Now")
        call_btn.clicked.connect(lambda: self._start_bridge("call"))
        row2.addWidget(call_btn)

        news_btn = QPushButton("News Call")
        news_btn.clicked.connect(lambda: self._start_bridge("news"))
        row2.addWidget(news_btn)

        stop_btn = QPushButton("Stop")
        stop_btn.clicked.connect(self._stop_bridge)
        row2.addWidget(stop_btn)
        lay.addLayout(row2)

        # Block 2: Auto-appearing OTP / Login Verification Box
        self.otp_frame = QFrame()
        self.otp_frame.setStyleSheet(
            "QFrame { background-color: #132238; border: 1px solid #5ad7ff; border-radius: 8px; padding: 6px; }"
        )
        otp_lay = QVBoxLayout(self.otp_frame)
        otp_lay.setContentsMargins(8, 6, 8, 6)
        otp_lay.setSpacing(6)

        self.otp_lbl = QLabel("Telegram Login OTP (Telegram app mein aaya code daalo):")
        self.otp_lbl.setStyleSheet("color: #5ad7ff; font-weight: bold; border: none;")
        otp_lay.addWidget(self.otp_lbl)

        otp_row = QHBoxLayout()
        self.otp_in = QLineEdit()
        self.otp_in.setPlaceholderText("5-digit OTP code yahan likho aur Enter dabao")
        self.otp_in.returnPressed.connect(self._send_otp)
        otp_row.addWidget(self.otp_in)

        otp_btn = QPushButton("Submit OTP")
        otp_btn.clicked.connect(self._send_otp)
        otp_row.addWidget(otp_btn)
        otp_lay.addLayout(otp_row)
        self.otp_frame.hide()
        lay.addWidget(self.otp_frame)

        lay.addWidget(QLabel("Live Bridge Console:"))
        self.log_box = QTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setMinimumHeight(130)
        self.log_box.setPlaceholderText("Logs aur errors yahan dikhenge...")
        lay.addWidget(self.log_box)

    def _append_log(self, text: str) -> None:
        self.log_box.moveCursor(QTextCursor.MoveOperation.End)
        self.log_box.insertPlainText(text)
        self.log_box.moveCursor(QTextCursor.MoveOperation.End)

    def _load_config(self) -> None:
        if not CONFIG_PATH.exists():
            return
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if data.get("api_id"):
                self.api_id_in.setText(str(data["api_id"]))
            if data.get("api_hash"):
                self.api_hash_in.setText(str(data["api_hash"]))
            if data.get("target_phone"):
                self.phone_in.setText(str(data["target_phone"]))
            if data.get("caller_phone"):
                self.caller_phone_in.setText(str(data["caller_phone"]))
            lang = str(data.get("default_lang") or "hi")
            idx = self.lang_box.findText(lang)
            if idx >= 0:
                self.lang_box.setCurrentIndex(idx)
        except Exception as exc:
            self.status_lbl.setText(f"Config read warning: {exc}")

    def _save_config(self) -> bool:
        api_id_raw = self.api_id_in.text().strip()
        api_hash = self.api_hash_in.text().strip()
        phone = self.phone_in.text().strip()
        caller_phone = self.caller_phone_in.text().strip()

        if not api_id_raw.isdigit() or int(api_id_raw) <= 0:
            self.status_lbl.setText("Error: API ID must be a positive number.")
            return False
        if len(api_hash) < 10:
            self.status_lbl.setText("Error: Enter a valid API Hash.")
            return False
        if not phone.startswith("+") or len(phone) < 10:
            self.status_lbl.setText("Error: Main Phone must include country code (e.g. +91...).")
            return False
        if caller_phone and (not caller_phone.startswith("+") or len(caller_phone) < 10):
            self.status_lbl.setText("Error: Jarvis Caller Phone must include country code (e.g. +91...).")
            return False

        payload = {
            "api_id": int(api_id_raw),
            "api_hash": api_hash,
            "target_phone": phone,
            "caller_phone": caller_phone,
            "default_lang": self.lang_box.currentText(),
        }
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = CONFIG_PATH.with_name(CONFIG_PATH.name + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        os.replace(tmp, CONFIG_PATH)
        self.status_lbl.setText("Saved cleanly to telegram_call_config.json.")
        return True

    def _start_bridge(self, mode: str) -> None:
        if not self._save_config():
            return
        if not BRIDGE_SCRIPT.exists():
            self.status_lbl.setText("Error: jarvis_call_bridge.py not found.")
            return

        self._stop_bridge()
        self.log_box.clear()
        self.otp_frame.hide()
        self._auto_phone_sent = False

        args = [str(BRIDGE_SCRIPT)]
        if mode == "call":
            args.append("--call")
        elif mode == "news":
            args.append("--news")

        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUNBUFFERED", "1")
        env.insert("PYTHONIOENCODING", "utf-8")
        proc.setProcessEnvironment(env)
        proc.setWorkingDirectory(str(ROOT_DIR))
        proc.readyReadStandardOutput.connect(self._on_process_output)
        proc.finished.connect(self._on_process_finished)
        proc.errorOccurred.connect(self._on_process_error)

        py_exe = _find_bridge_python()
        self._append_log(f"[UI] Starting: {py_exe} {' '.join(args)}\n")
        self._proc = proc
        proc.start(py_exe, args)
        self.status_lbl.setText(f"Running Telegram Bridge ({mode} mode)...")

    def _on_process_output(self) -> None:
        if self._proc is None:
            return
        raw = bytes(self._proc.readAllStandardOutput()).decode("utf-8", errors="replace")
        if not raw:
            return
        self._append_log(raw)
        low = raw.lower()

        if "enter your phone" in low and not self._auto_phone_sent:
            caller = self.caller_phone_in.text().strip()
            if caller:
                self._auto_phone_sent = True
                self._append_log(f"[UI] Auto-sending Jarvis Caller Number: {caller}\n")
                self._proc.write((caller + "\n").encode("utf-8"))
            else:
                self.otp_lbl.setText("Jarvis Caller Number daalo (+91...):")
                self.otp_in.setPlaceholderText("+9170175296XX")
                self.otp_frame.show()
                self.otp_in.setFocus()

        if "enter the code" in low or "code you received" in low:
            self.otp_lbl.setText("Telegram Login OTP (Telegram app mein aaya code daalo):")
            self.otp_in.setPlaceholderText("5-digit OTP code yahan likho aur Enter dabao")
            self.otp_frame.show()
            self.otp_in.setFocus()
            self.status_lbl.setText("Waiting for Telegram OTP...")

    def _on_process_finished(self, exit_code: int, _exit_status) -> None:
        self._append_log(f"\n[UI] Bridge stopped (exit code {exit_code}).\n")
        self.status_lbl.setText(f"Bridge stopped (code {exit_code}).")
        self.otp_frame.hide()

    def _on_process_error(self, err) -> None:
        self._append_log(f"\n[UI] Process error: {err}\n")
        self.status_lbl.setText(f"Launch error: {err}")

    def _send_otp(self) -> None:
        text = self.otp_in.text().strip()
        if not text:
            return
        if self._proc is None or self._proc.state() == QProcess.ProcessState.NotRunning:
            self._append_log("[UI] Bridge abhi chal nahi raha hai.\n")
            return
        self.otp_in.clear()
        self._append_log("[UI] Submitted login input.\n")
        self._proc.write((text + "\n").encode("utf-8"))
        self.otp_frame.hide()

    def _stop_bridge(self) -> None:
        if self._proc is not None and self._proc.state() != QProcess.ProcessState.NotRunning:
            self._proc.terminate()
            if not self._proc.waitForFinished(1500):
                self._proc.kill()
                self._proc.waitForFinished(1000)
            self._proc = None
            self.status_lbl.setText("Bridge stopped.")
        self.otp_frame.hide()

    def closeEvent(self, event) -> None:
        self._stop_bridge()
        super().closeEvent(event)
