"""JARVIS v13 OMEGA PRO — Clean 4-Trigger Clipboard-Safe Launcher (clap_launcher.pyw).

Built on v13 OMEGA's proven acoustic & voice architecture, stripped of all bloat
(zero lock screen, zero volume/media keys, zero OS keyboard hooks, zero clipboard
interference).

ONLY 4 TRIGGERS TO LAUNCH JARVIS:
  1. 2x Hand Clap        -> Opens JARVIS
  2. 2x Chutki (Snap)    -> Opens JARVIS
  3. "Hey Jarvis"        -> Opens JARVIS (Offline openwakeword + parallel VAD)
  4. "Wake up Jarvis"    -> Opens JARVIS (Parallel speech-band VAD)
"""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
LOG_DIR = ROOT / "logs"
LOG_DIR.mkdir(exist_ok=True)
_LOG = LOG_DIR / "clap_launcher.log"
_PROFILE_PATH = ROOT / "config" / "clap_v13_omega_pro_profile.json"
_REARM_S = 6.0
_APP_ID = "JARVIS_ClapLauncher"

from core.v13_omega_engine import (
    BLOCK_SIZE,
    RATE,
    HybridV13VoiceWake,
    OmegaV13Profile,
    SupremeV13ProEngine,
)


def log(msg: str) -> None:
    """Append timestamped log entry safely."""
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}"
    try:
        with open(_LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass
    if sys.stdout is not None:
        try:
            print(line, flush=True)
        except Exception:
            pass


def is_night_stealth_hour() -> bool:
    """True during quiet hours (23:30 to 06:00)."""
    lt = time.localtime()
    return (lt.tm_hour == 23 and lt.tm_min >= 30) or (0 <= lt.tm_hour < 6)


def wake_display_only() -> None:
    """Reset Windows display sleep timer on launch without synthetic key/mouse events."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.kernel32.SetThreadExecutionState(0x00000003)
    except Exception:
        pass


def play_chime(kind: str = "clap", night_stealth: bool = True) -> None:
    """Play a brief non-blocking confirmation tone on Windows."""
    if sys.platform != "win32":
        return
    if night_stealth and is_night_stealth_hour():
        return

    def _tone() -> None:
        try:
            import winsound
            seq = ((784, 30), (1046, 30), (1568, 55)) if kind == "voice" else ((880, 32), (1320, 50))
            for freq, dur in seq:
                winsound.Beep(freq, dur)
        except Exception:
            pass

    threading.Thread(target=_tone, daemon=True).start()


def python_exe() -> str:
    exe = Path(sys.executable)
    if sys.platform == "win32":
        w = exe.with_name("pythonw.exe")
        if w.exists():
            return str(w)
    return str(exe)


def _no_window() -> dict:
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}


def jarvis_running(exclude=()) -> bool:
    """Return True if JARVIS main.py is currently active (excluding standby PID)."""
    import psutil
    main_py = os.path.normcase(str(ROOT / "main.py"))
    root_dir = os.path.normcase(str(ROOT))
    for p in psutil.process_iter(["name"]):
        try:
            if p.pid in exclude or not (p.info.get("name") or "").lower().startswith("python"):
                continue
            cmd = [os.path.normcase(str(c)) for c in p.cmdline()]
            if main_py in cmd:
                return True
            if any(c.endswith("main.py") for c in cmd) and os.path.normcase(p.cwd()) == root_dir:
                return True
        except Exception:
            continue
    return False


class Autostart:
    """Windows HKCU Run registry helper."""

    @classmethod
    def enabled(cls) -> bool:
        if sys.platform != "win32":
            return False
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
                winreg.QueryValueEx(k, _APP_ID)
                return True
        except Exception:
            return False

    @classmethod
    def set(cls, on: bool) -> None:
        if sys.platform != "win32":
            return
        import winreg
        script = str(ROOT / "clap_launcher.pyw")
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                            winreg.KEY_ALL_ACCESS) as k:
            if on:
                winreg.SetValueEx(k, _APP_ID, 0, winreg.REG_SZ, f'"{python_exe()}" "{script}"')
            else:
                try:
                    winreg.DeleteValue(k, _APP_ID)
                except FileNotFoundError:
                    pass


def open_file(path: Path) -> None:
    try:
        if sys.platform == "win32":
            os.startfile(str(path))  # type: ignore[attr-defined]
    except Exception as e:
        log(f"could not open {path.name}: {e!r}")


def _build_hud_pill_class():
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtGui import QFont
    from PyQt6.QtWidgets import QApplication, QLabel, QWidget

    class StarkHudPill(QWidget):
        """Translucent bottom-right toast that never steals focus or clipboard."""

        def __init__(self, profile: OmegaV13Profile) -> None:
            super().__init__()
            self._profile = profile
            self.setWindowFlags(
                Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
                | Qt.WindowType.Tool
                | Qt.WindowType.WindowTransparentForInput
                | Qt.WindowType.WindowDoesNotAcceptFocus
            )
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
            self.lbl = QLabel(self)
            self.lbl.setFont(QFont("Consolas", 10, QFont.Weight.Bold))
            self.lbl.setStyleSheet(
                "background-color: rgba(8, 16, 28, 235);"
                "color: #00F0FF;"
                "border: 1px solid #00D8FF;"
                "border-radius: 10px;"
                "padding: 7px 14px;"
            )
            self._hide_tmr = QTimer(self)
            self._hide_tmr.setSingleShot(True)
            self._hide_tmr.timeout.connect(self.hide)

        def flash(self, text: str, ms: int = 2200) -> None:
            if not self._profile.data.get("hud_pill_enabled", True):
                return
            self.lbl.setText(f"◈ {text}")
            self.lbl.adjustSize()
            self.resize(self.lbl.size())
            screen = QApplication.primaryScreen()
            if screen:
                geo = screen.availableGeometry()
                self.move(geo.right() - self.width() - 22, geo.bottom() - self.height() - 22)
            self.show()
            self._hide_tmr.start(ms)

    return StarkHudPill


class OmegaV13ProTrayApp:
    """Modular PyQt6 system-tray controller for JARVIS v13 OMEGA PRO."""

    def __init__(self, app) -> None:
        from PyQt6.QtCore import QObject, QTimer, pyqtSignal
        from PyQt6.QtGui import QAction, QIcon
        from PyQt6.QtNetwork import QLocalServer
        from PyQt6.QtWidgets import QSystemTrayIcon
        from core import clap_ipc
        from memory.config_manager import get_clap_launcher

        self.app = app
        self.settings = get_clap_launcher()
        if self.settings.get("sensitivity") not in ("low", "normal", "high"):
            self.settings["sensitivity"] = "normal"

        self.profile = OmegaV13Profile(_PROFILE_PATH)
        self.hud_pill = _build_hud_pill_class()(self.profile)

        class _Bridge(QObject):
            trigger = pyqtSignal(str)
            heard = pyqtSignal(str)
            running = pyqtSignal(bool)

        self.bridge = _Bridge()
        self.bridge.trigger.connect(self._on_trigger)
        self.bridge.heard.connect(self._on_heard)
        self.bridge.running.connect(self._apply_running)

        self.stream = None
        self.paused = False
        self.child = None
        self.launched_at = 0.0
        self.standby = None
        self.standby_at = 0.0
        self.standby_fails = 0
        self.running = False
        self.closed_at = 0.0
        self.learning = None
        self._busy_poll = False
        self._shown_reason = ""

        self.voice = self._make_voice()
        self.detector = self._make_detector()

        self.server = QLocalServer()
        QLocalServer.removeServer(clap_ipc.server_name())
        if not self.server.listen(clap_ipc.server_name()):
            log(f"control channel warning: {self.server.errorString()}")
        self.server.newConnection.connect(self._on_ipc_connection)

        icon_path = next((p for p in (ROOT / "config" / "jarvis.ico", ROOT / "config" / "jarvis.png")
                          if p.exists()), None)
        self.base_icon = (QIcon(str(icon_path)) if icon_path
                          else app.style().standardIcon(app.style().StandardPixmap.SP_MediaPlay))
        self.dim_icon = QIcon(self.base_icon.pixmap(64, 64, QIcon.Mode.Disabled))
        self.tray = QSystemTrayIcon(self.base_icon)
        self.a_status = QAction("")
        self.a_status.setEnabled(False)

        self._build_menu()
        self.tray.activated.connect(self._on_tray_activated)
        self.app.aboutToQuit.connect(self.stop_standby)
        self.tray.show()

        self.poll_tmr = QTimer()
        self.poll_tmr.timeout.connect(self._poll_jarvis)
        self.poll_tmr.start(2000)

        self.running = jarvis_running()
        if not self.running:
            self.open_mic()
            self.ensure_standby()
            self.hud_pill.flash("JARVIS v13 OMEGA PRO ONLINE (4 TRIGGERS)", 2500)
        self.refresh()

    def _make_voice(self) -> HybridV13VoiceWake:
        return HybridV13VoiceWake(
            on_wake=lambda kind: self.bridge.trigger.emit(kind),
            threshold=float(self.profile.data.get("voice_threshold", 0.35)),
            gain=float(self.profile.data.get("voice_gain", 2.5)),
            logger=log,
        )

    def _sync_voice(self) -> None:
        self.voice.stop()
        self.voice = self._make_voice()
        if self.profile.data.get("voice_wake_enabled", True):
            self.voice.start()

    def _make_detector(self) -> SupremeV13ProEngine:
        return SupremeV13ProEngine(
            profile=self.profile,
            sensitivity=self.settings.get("sensitivity", "normal"),
            clap_enabled=bool(self.profile.data.get("clap_enabled", True)),
            chutki_enabled=bool(self.profile.data.get("chutki_enabled", True)),
        )

    def status_text(self) -> str:
        if self.learning is not None:
            return f"Training {self.learning.learn_mode.upper()} (5x)..."
        if self.paused:
            return "Paused"
        if self.running:
            return "JARVIS Online (Mic Handed Over)"
        if self.stream is None:
            return "Microphone Unavailable"
        trig = int(self.profile.data.get("trigger_count", 0))
        blk = self.profile.total_rejected()
        return f"v13 PRO | {self.detector.room_condition()} | Voice:{self.voice.mode} | Hits:{trig} Blk:{blk}"

    def refresh(self) -> None:
        text = self.status_text()
        self.a_status.setText(("●  " if self.stream is not None else "○  ") + text)
        self.tray.setIcon(self.base_icon if self.stream is not None else self.dim_icon)
        self.tray.setToolTip(
            f"JARVIS v13 OMEGA PRO (Clipboard-Safe)\n{text}\n"
            "Triggers: 2x Clap | 2x Chutki | 'Hey Jarvis' | 'Wake up Jarvis'"
        )

    def notify(self, text: str, ms: int = 2400, critical: bool = False) -> None:
        from PyQt6.QtWidgets import QSystemTrayIcon
        self.tray.showMessage(
            "JARVIS v13 OMEGA PRO", text,
            QSystemTrayIcon.MessageIcon.Critical if critical else QSystemTrayIcon.MessageIcon.Information,
            ms,
        )

    def _audio_callback(self, indata, frames, time_info, status) -> None:
        try:
            mono = indata[:, 0]
            gest = self.detector.feed(mono)
            if self.learning is None and gest is None:
                self.voice.feed(mono)
            reason = self.detector.last_reason
            if reason and reason != self._shown_reason:
                self._shown_reason = reason
                log(f"acoustic: {reason}")
                self.bridge.heard.emit(reason)
            if gest:
                self._shown_reason = ""
                self.detector.last_reason = ""
                self.bridge.trigger.emit(gest)
        except Exception as e:
            log(f"audio callback error: {e!r}")

    def _find_input_device(self):
        import sounddevice as sd
        from memory.config_manager import get_input_device
        try:
            name = get_input_device()
            if name:
                devices = list(sd.query_devices())
                for test in (
                    lambda d: d["name"] == name,
                    lambda d: d["name"].startswith(name[:24]) or name.startswith(d["name"][:24]),
                ):
                    for i, d in enumerate(devices):
                        if d["max_input_channels"] > 0 and test(d):
                            return i
        except Exception:
            pass
        return None

    def open_mic(self) -> None:
        import sounddevice as sd
        if self.stream is not None or self.paused or self.running:
            self.refresh()
            return
        try:
            s = sd.InputStream(
                samplerate=RATE, channels=1, dtype="float32",
                blocksize=BLOCK_SIZE, device=self._find_input_device(),
                callback=self._audio_callback,
            )
            s.start()
            self.stream = s
            self.detector.reset()
            self._sync_voice()
            log(f"v13 OMEGA PRO listening (sens={self.settings.get('sensitivity')}, voice={self.voice.mode})")
        except Exception as e:
            log(f"could not open mic: {e!r}")
        self.refresh()

    def close_mic(self, reason: str) -> None:
        self.voice.stop()
        s, self.stream = self.stream, None
        if s is not None:
            try:
                s.stop()
                s.close()
            except Exception:
                pass
            log(f"mic released: {reason}")
        self.refresh()

    def _env(self, standby: bool, trigger: str = "double_clap") -> dict:
        env = dict(
            os.environ,
            JARVIS_WELCOME="1" if self.settings.get("greet", True) else "0",
            JARVIS_CLAP_GESTURE=trigger,
            PYTHONIOENCODING="utf-8",
            PYTHONUNBUFFERED="1",
        )
        env.pop("JARVIS_STANDBY", None)
        if standby:
            env["JARVIS_STANDBY"] = "1"
        return env

    def _out_log(self, source: str):
        out = open(LOG_DIR / "jarvis.log", "a", encoding="utf-8")
        out.write(f"\n===== {source} at {time.ctime()} =====\n")
        out.flush()
        return out

    def standby_alive(self) -> bool:
        return self.standby is not None and self.standby.poll() is None

    def ensure_standby(self) -> None:
        if (not self.profile.data.get("standby_preload", False) or self.standby_alive()
                or self.running or self.standby_fails >= 3):
            return
        if self.standby is not None and time.monotonic() - self.standby_at < 30:
            self.standby_fails += 1
            if self.standby_fails >= 3:
                return
        try:
            out = self._out_log("standby copy started")
            self.standby = subprocess.Popen(
                [python_exe(), str(ROOT / "main.py")], cwd=str(ROOT), env=self._env(True),
                stdin=subprocess.PIPE, stdout=out, stderr=subprocess.STDOUT, **_no_window(),
            )
            out.close()
            self.standby_at = time.monotonic()
            log(f"standby ready, pid {self.standby.pid}")
        except Exception as e:
            self.standby = None
            log(f"standby error: {e!r}")

    def stop_standby(self) -> None:
        sb, self.standby = self.standby, None
        if sb is not None and sb.poll() is None:
            try:
                sb.stdin.close()
                sb.wait(3)
            except Exception:
                try:
                    sb.kill()
                except Exception:
                    pass

    def launch(self, source: str, trigger: str = "double_clap") -> None:
        from PyQt6.QtCore import QTimer
        if time.monotonic() - self.launched_at < 5.0:
            return
        wake_display_only()
        if self.running:
            self.hud_pill.flash("JARVIS Already Online", 1600)
            return
        self.close_mic(f"launching JARVIS ({source})")
        if self.standby_alive():
            try:
                sb = self.standby
                sb.stdin.write(b"go\n")
                sb.stdin.flush()
                self.child, self.standby = sb, None
                self.launched_at = time.monotonic()
                self.running = True
                log(f"JARVIS woken from standby ({source}), pid {sb.pid}")
                self.refresh()
                QTimer.singleShot(4000, self._check_started)
                return
            except Exception:
                self.stop_standby()
        try:
            out = self._out_log(f"started by {source}")
            self.child = subprocess.Popen(
                [python_exe(), str(ROOT / "main.py")], cwd=str(ROOT),
                env=self._env(False, trigger=trigger),
                stdout=out, stderr=subprocess.STDOUT, **_no_window(),
            )
            out.close()
            self.launched_at = time.monotonic()
            self.running = True
            log(f"JARVIS started ({source}), pid {self.child.pid}")
            self.refresh()
            QTimer.singleShot(4000, self._check_started)
        except Exception as e:
            log(f"could not start JARVIS: {e!r}")
            self.notify(f"Could not start JARVIS: {e}", 4000, critical=True)
            self.open_mic()

    def _check_started(self) -> None:
        if self.child is not None and self.child.poll() is not None:
            log(f"JARVIS exited during startup (code {self.child.returncode})")
            self.child = None
            self.running = False
            self.launched_at = 0.0
            self.open_mic()
            self.ensure_standby()

    def _on_trigger(self, kind: str) -> None:
        labels = {
            "double_clap": ("2x CLAP", "clap"),
            "double_chutki": ("2x CHUTKI", "clap"),
            "hey_jarvis": ("HEY JARVIS", "voice"),
            "wake_up_jarvis": ("WAKE UP JARVIS", "voice"),
        }
        title, chime_kind = labels.get(kind, ("TRIGGER", "clap"))
        if self.profile.data.get("chime_enabled", True):
            play_chime(chime_kind, night_stealth=bool(self.profile.data.get("night_stealth_enabled", True)))
        self.hud_pill.flash(f"{title} — LAUNCHING JARVIS", 2200)
        log(f"trigger fired: {kind} -> launching JARVIS")
        self.launch(title, trigger=kind)

    def _on_heard(self, reason: str) -> None:
        if self.settings.get("notify_heard") and self.learning is None:
            self.hud_pill.flash(reason, 1100)

    def _poll_jarvis(self) -> None:
        if self._busy_poll:
            return
        self._busy_poll = True
        exclude = {self.standby.pid} if self.standby is not None else set()

        def _work() -> None:
            try:
                alive = jarvis_running(exclude)
            except Exception:
                alive = False
            self.bridge.running.emit(alive)

        threading.Thread(target=_work, daemon=True).start()

    def _apply_running(self, alive: bool) -> None:
        self._busy_poll = False
        was = self.running
        if alive:
            self.running = True
            if self.stream is not None:
                self.close_mic("JARVIS is running")
            self.refresh()
            return
        if time.monotonic() - self.launched_at < 10.0:
            return
        self.running = False
        if (was or (self.child is not None and self.child.poll() is not None)) and not self.closed_at:
            self.closed_at = time.monotonic()
            self.child = None
            self.ensure_standby()
        if time.monotonic() - (self.closed_at or 0.0) >= _REARM_S:
            self.closed_at = 0.0
            self.open_mic()
            self.ensure_standby()
        self.refresh()

    def _start_training(self, kind: str) -> None:
        from PyQt6.QtCore import QTimer
        if self.running or self.paused or self.stream is None:
            self.notify("Close JARVIS and un-pause first.", 3500)
            return
        self.learning = SupremeV13ProEngine(profile=self.profile, sensitivity="high", learn_mode=kind)
        self.detector = self.learning
        self.refresh()
        label = "HAND CLAP" if kind == "clap" else "CHUTKI (FINGER SNAP)"
        self.hud_pill.flash(f"TRAINING {label}: Do 5 times (1s apart)", 5500)
        QTimer.singleShot(9500, lambda: self._finish_training(kind))

    def _finish_training(self, kind: str) -> None:
        d, self.learning = self.learning, None
        if d and len(d.trained_samples) >= 3:
            self.profile.update_template(d.trained_samples, kind=kind)
            self.hud_pill.flash(f"{kind.upper()} SAVED ({len(d.trained_samples)} samples)", 2600)
        else:
            self.hud_pill.flash("Training incomplete — try closer to mic", 2600)
        self.detector = self._make_detector()
        self.refresh()

    def _test_mic(self) -> None:
        if self.stream is None:
            self.hud_pill.flash("MIC INACTIVE (JARVIS Running or Paused)", 2200)
            return
        pk = int(min(1.0, self.detector.last_peak) * 100)
        bars = "█" * max(1, pk // 10) + "░" * (10 - max(1, pk // 10))
        self.hud_pill.flash(
            f"MIC [{bars}] {pk}% | DSP {self.detector.ema_ms:.2f}ms | Voice:{self.voice.mode}", 2800
        )

    def _on_ipc_connection(self) -> None:
        from PyQt6.QtCore import QTimer
        sock = self.server.nextPendingConnection()
        if sock is None:
            return

        def _answer() -> None:
            line = bytes(sock.readAll()).decode("utf-8", "replace").strip().lower()
            if line == "status":
                reply = json.dumps({
                    "listening": self.stream is not None,
                    "paused": self.paused,
                    "jarvis": self.running,
                    "preloaded": self.standby_alive(),
                    "voice_mode": self.voice.mode,
                    "text": self.status_text(),
                })
            elif line == "show":
                self.hud_pill.flash(self.status_text(), 3000)
                reply = "ok"
            elif line == "quit":
                QTimer.singleShot(200, self.app.quit)
                reply = "ok"
            elif line == "ping":
                reply = "pong"
            else:
                reply = "?"
            sock.write((reply + "\n").encode("utf-8"))
            sock.flush()
            sock.disconnectFromServer()

        sock.readyRead.connect(_answer)

    def _on_tray_activated(self, reason) -> None:
        from PyQt6.QtWidgets import QSystemTrayIcon
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.launch("tray double-click", "manual")

    def _set_setting(self, key: str, value) -> None:
        from memory.config_manager import save_clap_launcher
        self.settings[key] = value
        try:
            save_clap_launcher(**{key: value})
        except Exception:
            pass
        if key == "sensitivity" and self.learning is None:
            self.detector = self._make_detector()
        if key == "greet" and self.profile.data.get("standby_preload", False):
            self.stop_standby()
            self.standby_fails = 0
            self.ensure_standby()
        self.refresh()

    def _toggle_profile(self, key: str, on: bool, rebuild_det: bool = False, rebuild_voice: bool = False) -> None:
        self.profile.data[key] = on
        self.profile.save()
        if rebuild_det:
            self.detector = self._make_detector()
        if rebuild_voice:
            self._sync_voice()
        if key == "standby_preload":
            self.stop_standby()
            self.standby_fails = 0
            self.ensure_standby()
        self.refresh()

    def _build_menu(self) -> None:
        from PyQt6.QtGui import QActionGroup
        from PyQt6.QtWidgets import QMenu

        menu = QMenu()
        menu.addAction(self.a_status)
        menu.addSeparator()
        menu.addAction("Start JARVIS now").triggered.connect(lambda: self.launch("tray menu", "manual"))
        menu.addAction("Test Mic & DSP Latency").triggered.connect(self._test_mic)

        a_pause = menu.addAction("Pause listening")
        a_pause.setCheckable(True)
        a_pause.toggled.connect(lambda on: (setattr(self, "paused", on),
                                            self.close_mic("paused") if on else self.open_mic()))
        menu.addSeparator()

        for label, key, r_det, r_voice in (
            ("Trigger 1: 2x Hand Clap", "clap_enabled", True, False),
            ("Trigger 2: 2x Chutki (Finger Snap)", "chutki_enabled", True, False),
            ("Trigger 3 & 4: 'Hey Jarvis' / 'Wake up Jarvis'", "voice_wake_enabled", False, True),
        ):
            act = menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(bool(self.profile.data.get(key, True)))
            act.toggled.connect(lambda on, k=key, rd=r_det, rv=r_voice: self._toggle_profile(k, on, rd, rv))

        m_sens = menu.addMenu("Clap / Chutki Sensitivity")
        g_sens = QActionGroup(m_sens)
        for key, label in (
            ("low", "Low (Loud Rooms)"),
            ("normal", "Normal (Balanced Default)"),
            ("high", "High (Soft Chutki / Far Mic)"),
        ):
            a = m_sens.addAction(label)
            a.setCheckable(True)
            a.setChecked(self.settings.get("sensitivity", "normal") == key)
            g_sens.addAction(a)
            a.triggered.connect(lambda _c=False, k=key: self._set_setting("sensitivity", k))

        m_vsens = menu.addMenu("Voice Wake Sensitivity")
        g_vsens = QActionGroup(m_vsens)
        cur_thr = float(self.profile.data.get("voice_threshold", 0.35))
        for thr, label in ((0.25, "High (Soft Voice)"), (0.35, "Balanced (Default)"), (0.50, "Strict (Noisy Room)")):
            a = m_vsens.addAction(label)
            a.setCheckable(True)
            a.setChecked(abs(cur_thr - thr) < 0.03)
            g_vsens.addAction(a)
            a.triggered.connect(lambda _c=False, v=thr: self._toggle_profile("voice_threshold", v, False, True))

        self._build_menu_footer(menu)
        self.tray.setContextMenu(menu)

    def _build_menu_footer(self, menu) -> None:
        menu.addSeparator()
        menu.addAction("Train Hand Clap (5x)...").triggered.connect(lambda: self._start_training("clap"))
        menu.addAction("Train Chutki / Finger Snap (5x)...").triggered.connect(lambda: self._start_training("chutki"))
        menu.addAction("Reset Learned Templates").triggered.connect(
            lambda: (self.profile.reset_templates(), setattr(self, "detector", self._make_detector()),
                     self.hud_pill.flash("Acoustic Templates Reset", 2200), self.refresh())
        )
        menu.addSeparator()

        for label, key in (
            ("Floating HUD Toast", "hud_pill_enabled"),
            ("Ignition Chime", "chime_enabled"),
            ("Night-Stealth Chimes (23:30–06:00)", "night_stealth_enabled"),
            ("Background Standby Preload (Optional)", "standby_preload"),
        ):
            act = menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(bool(self.profile.data.get(key, key != "standby_preload")))
            act.toggled.connect(lambda on, k=key: self._toggle_profile(k, on))

        a_dbg = menu.addAction("Live Debug HUD (Show Blocked/Heard)")
        a_dbg.setCheckable(True)
        a_dbg.setChecked(bool(self.settings.get("notify_heard", False)))
        a_dbg.toggled.connect(lambda on: self._set_setting("notify_heard", on))

        a_greet = menu.addAction("Greet Me When Started")
        a_greet.setCheckable(True)
        a_greet.setChecked(bool(self.settings.get("greet", True)))
        a_greet.toggled.connect(lambda on: self._set_setting("greet", on))

        a_auto = menu.addAction("Start When Windows Logs In")
        a_auto.setCheckable(True)
        a_auto.setChecked(Autostart.enabled())
        a_auto.toggled.connect(Autostart.set)

        menu.addSeparator()
        menu.addAction("Open Launcher Log").triggered.connect(lambda: open_file(_LOG))
        menu.addAction("Quit").triggered.connect(self.app.quit)

    def shutdown(self) -> None:
        self.close_mic("quitting")
        self.server.close()
        log("v13 OMEGA PRO stopped")


def main() -> int:
    from PyQt6.QtWidgets import QApplication
    from core import clap_ipc

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("JARVIS v13 OMEGA PRO")

    if "--replace" in sys.argv:
        clap_ipc.ask("quit")
        time.sleep(0.5)
    elif clap_ipc.ask("show") is not None:
        log("already running - told existing instance to show itself")
        return 0

    controller = OmegaV13ProTrayApp(app)
    code = app.exec()
    controller.shutdown()
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        log("launcher crashed:\n" + traceback.format_exc())
        raise
