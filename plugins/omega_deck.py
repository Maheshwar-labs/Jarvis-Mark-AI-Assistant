"""
plugins/omega_deck.py — MAHESHWAR OMEGA COMMAND DECK (5-in-1 Futuristic Stark HUD)
for JARVIS Mark LIX.

Single drop-in plugin file (`plugins/omega_deck.py`), zero new dependencies,
strictly lazy-imported so JARVIS startup stays instant:
  1. 3D Exploding Arc Reactor Lab     (3D numpy projection, explode/assemble, overdrive, plasma arcs)
  2. E.D.I.T.H. Friend Face Scanner   (Local YuNet + SFace neural recognition, AR dossier, voice announce)
  3. 3D Holographic Digital Twin      (468-vertex head mesh, 4 cyber styles, optional live head mirror)
  4. Global War-Room & House Party    (3D Holo Earth, orbital arcs, live PC radar, Red Alert protocol)
  5. Live Sound-Reactive Cyber Core   (64-band circular FFT visualizer with safe mic auto-release)

Follows AGENTS.md:
  • All Qt UI runs on the Qt main thread via `plugins._live_panels_core` (`lb._gui` / `lb._open`).
  • Camera/AI inference and audio capture run on dedicated daemon threads and release cleanly on close.
  • Never touches `config/api_keys.json`; stores E.D.I.T.H. embeddings in `memory/omega_edith_profiles.json`.
"""
from __future__ import annotations

import atexit
import json
import math
import os
import sys
import threading
import time
import wave
from pathlib import Path
from typing import Any, Optional

# ── Plugin Declaration (auto-discovered by core/plugin_loader.py) ────────────

PLUGIN = {
    "name": "omega_deck",
    "tier": 1,
    "brief": (
        "Maheshwar Omega Command Deck: 3D Exploding Arc Reactor, E.D.I.T.H. friend "
        "face scanner, 3D Holo Twin, Global War-Room (House Party Protocol), & Audio Visualizer."
    ),
    "description": (
        "Opens and controls the futuristic 'Maheshwar Omega Command Deck' full-HUD interface. "
        "Use when the user asks to open Omega Deck / Stark Lab, show the 3D exploding Arc Reactor, "
        "run E.D.I.T.H. biometric face scan or enroll a friend's face, show the 3D holographic "
        "digital twin (Hologram / Mark-85 / Terminator / Glitch), launch the Global War-Room or "
        "House Party Protocol / Red Alert, or open the live sound-reactive cyber visualizer."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": (
                    "open | close | tab | explode | assemble | overdrive | "
                    "edith_scan | enroll | list_profiles | delete_profile | "
                    "twin_style | house_party | red_alert | normal_ops | theme"
                ),
            },
            "tab": {
                "type": "STRING",
                "description": "Module tab: reactor | edith | twin | warroom | audio.",
            },
            "theme": {
                "type": "STRING",
                "description": "HUD theme: cyan | gold | red.",
            },
            "style": {
                "type": "STRING",
                "description": "For twin_style: hologram | mark85 | terminator | glitch.",
            },
            "name": {
                "type": "STRING",
                "description": "Person's real name for E.D.I.T.H. enroll or delete_profile.",
            },
            "codename": {
                "type": "STRING",
                "description": "Cool codename for E.D.I.T.H. dossier (e.g. 'CTO ALPHA', 'SHADOW-01').",
            },
            "clearance": {
                "type": "STRING",
                "description": "Clearance level (e.g. 'LEVEL 10 // FOUNDER', 'LEVEL 8 // ALLY').",
            },
            "note": {
                "type": "STRING",
                "description": "Short funny or epic dossier note shown on the AR HUD.",
            },
        },
        "required": [],
    },
}

# ── Paths & Themes ───────────────────────────────────────────────────────────

_BASE_DIR = Path(__file__).resolve().parents[1]
_PROFILE_FILE = _BASE_DIR / "memory" / "omega_edith_profiles.json"
_SFX_DIR = _BASE_DIR / "cache" / "omega_sfx"
_PROFILE_LOCK = threading.Lock()

_THEMES: dict[str, tuple[int, int, int]] = {
    "cyan": (0, 218, 255),
    "gold": (255, 192, 56),
    "red": (255, 68, 88),
}

_TABS = (
    ("reactor", "1. ARC REACTOR"),
    ("edith", "2. E.D.I.T.H. SCAN"),
    ("twin", "3. 3D HOLO TWIN"),
    ("warroom", "4. WAR ROOM"),
    ("audio", "5. CYBER AUDIO"),
)

_TWIN_STYLES = ("hologram", "mark85", "terminator", "glitch")
_DETECTOR_FILE = "face_detection_yunet_2023mar.onnx"
_RECOGNIZER_FILE = "face_recognition_sface_2021dec_int8.onnx"
_SFACE_MATCH_THRESHOLD = 0.38


# ── Synthesized Sci-Fi Sound Engine (Zero External Audio Files) ──────────────

class _SciFiSounds:
    """Generates crisp sci-fi WAV sound effects once in cache/omega_sfx/ and
    plays them asynchronously via Windows stdlib winsound (zero mic conflict)."""

    RATE = 44100

    def __init__(self) -> None:
        self.enabled = True
        self._ready = False
        self._files: dict[str, Path] = {}
        self._lock = threading.Lock()

    def _ensure(self) -> None:
        if self._ready or not self.enabled:
            return
        with self._lock:
            if self._ready:
                return
            try:
                import numpy as np
                _SFX_DIR.mkdir(parents=True, exist_ok=True)
                waves = self._build_waves(np)
                for name, arr in waves.items():
                    p = _SFX_DIR / f"{name}.wav"
                    if not p.is_file():
                        pcm = (np.clip(arr, -1.0, 1.0) * 29000.0).astype("<i2").tobytes()
                        with wave.open(str(p), "wb") as wf:
                            wf.setnchannels(1)
                            wf.setsampwidth(2)
                            wf.setframerate(self.RATE)
                            wf.writeframes(pcm)
                    self._files[name] = p
                self._ready = True
            except Exception as exc:
                print(f"[OmegaDeck] SFX init skipped: {exc}")
                self._ready = True

    def _sweep(self, np, f0: float, f1: float, secs: float, decay: float, noise: float = 0.0):
        n = int(self.RATE * secs)
        t = np.arange(n, dtype=np.float64) / self.RATE
        freqs = f0 * ((f1 / max(1.0, f0)) ** (t / max(1e-4, secs)))
        phase = 2.0 * math.pi * np.cumsum(freqs) / self.RATE
        w = np.sin(phase) + 0.35 * np.sin(phase * 2.0)
        if noise > 0.0:
            w = w + noise * np.random.default_rng(7).normal(0.0, 1.0, n)
        env = np.minimum(1.0, t / 0.012) * np.exp(-t / max(0.02, decay))
        return w / max(1e-9, float(np.abs(w).max())) * env

    def _build_waves(self, np) -> dict[str, Any]:
        return {
            "powerup": self._sweep(np, 140.0, 980.0, 0.42, 0.22),
            "explode": self._sweep(np, 620.0, 180.0, 0.30, 0.14, noise=0.45),
            "assemble": self._sweep(np, 210.0, 740.0, 0.28, 0.13),
            "click": self._sweep(np, 1280.0, 1760.0, 0.055, 0.022),
            "confirm": np.concatenate([
                self._sweep(np, 880.0, 880.0, 0.09, 0.06),
                self._sweep(np, 1320.0, 1320.0, 0.16, 0.09),
            ]),
            "alert": np.concatenate([
                self._sweep(np, 420.0, 260.0, 0.22, 0.15),
                np.zeros(int(self.RATE * 0.06)),
                self._sweep(np, 420.0, 260.0, 0.24, 0.16),
            ]),
        }

    def play(self, name: str) -> None:
        if not self.enabled or sys.platform != "win32":
            return

        def _go():
            try:
                self._ensure()
                p = self._files.get(name)
                if p is not None and p.is_file():
                    import winsound
                    winsound.PlaySound(str(p), winsound.SND_FILENAME | winsound.SND_ASYNC)
            except Exception:
                pass

        threading.Thread(target=_go, name="omega-sfx", daemon=True).start()


_SFX = _SciFiSounds()


# ── E.D.I.T.H. Friend Biometric Profile Store ────────────────────────────────

def _face_model_path(name: str) -> Path:
    try:
        from core.paths import resource
        p = Path(resource("models", "face", name))
        if p.is_file():
            return p
    except Exception:
        pass
    return _BASE_DIR / "models" / "face" / name


def _load_profiles() -> list[dict[str, Any]]:
    with _PROFILE_LOCK:
        try:
            if _PROFILE_FILE.is_file():
                data = json.loads(_PROFILE_FILE.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return data
        except Exception as exc:
            print(f"[OmegaDeck] profile load fallback: {exc}")
        return []


def _save_profiles(items: list[dict[str, Any]]) -> None:
    with _PROFILE_LOCK:
        try:
            _PROFILE_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = _PROFILE_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(_PROFILE_FILE)
        except Exception as exc:
            print(f"[OmegaDeck] profile save error: {exc}")


# ── Background Workers (Camera + Neural Vision, Audio FFT, System Telemetry) ─

class _TelemetryWorker:
    """Polls psutil off the Qt thread so painting never stalls."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.data: dict[str, Any] = {
            "cpu": 0.0,
            "ram": 0.0,
            "disk": 0.0,
            "bat": None,
            "net_down_kb": 0.0,
            "net_up_kb": 0.0,
            "net_hist": [0.0] * 36,
            "top_procs": [],
        }
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="omega-telemetry", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            return dict(self.data)

    def _loop(self) -> None:
        try:
            import psutil
        except Exception:
            return

        last_net = psutil.net_io_counters()
        last_t = time.monotonic()
        drive = (os.environ.get("SystemDrive") or "C:") + "\\" if os.name == "nt" else "/"

        while not self._stop.is_set():
            try:
                now = time.monotonic()
                dt = max(0.2, now - last_t)
                cpu = float(psutil.cpu_percent(interval=None))
                ram = float(psutil.virtual_memory().percent)
                try:
                    disk = float(psutil.disk_usage(drive).percent)
                except Exception:
                    disk = 0.0
                bat_obj = psutil.sensors_battery()
                bat = int(bat_obj.percent) if bat_obj is not None else None

                cur_net = psutil.net_io_counters()
                down_kb = max(0.0, (cur_net.bytes_recv - last_net.bytes_recv) / 1024.0 / dt)
                up_kb = max(0.0, (cur_net.bytes_sent - last_net.bytes_sent) / 1024.0 / dt)
                last_net, last_t = cur_net, now

                procs = []
                for p in psutil.process_iter(["name", "memory_percent"]):
                    try:
                        mp = float(p.info.get("memory_percent") or 0.0)
                        nm = str(p.info.get("name") or "")
                        if nm and mp >= 0.4:
                            procs.append((mp, nm))
                    except Exception:
                        continue
                procs.sort(reverse=True)

                with self.lock:
                    hist = list(self.data["net_hist"][1:]) + [down_kb + up_kb]
                    self.data = {
                        "cpu": cpu,
                        "ram": ram,
                        "disk": disk,
                        "bat": bat,
                        "net_down_kb": down_kb,
                        "net_up_kb": up_kb,
                        "net_hist": hist,
                        "top_procs": procs[:6],
                    }
            except Exception:
                pass
            self._stop.wait(1.0)


class _CameraVisionWorker:
    """Runs webcam + local YuNet + SFace neural face recognition on a daemon thread.
    Shares `plugins._hands.SERVICE` if Holo Desk / Gestures already holds the camera."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.frame_rgb = None
        self.frame_seq = 0
        self.faces: list[dict[str, Any]] = []
        self.head_yaw = 0.0
        self.head_pitch = 0.0
        self.error = ""
        self.fps = 0.0

        # Enrollment & announcement state
        self._enroll_req: Optional[dict[str, Any]] = None
        self.enroll_progress = 0.0
        self.enroll_status = ""
        self.announce_enabled = True
        self._announced_at: dict[str, float] = {}
        self._seen_streak: dict[str, float] = {}
        self._player = None
        self._profiles = _load_profiles()

    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive() and not self._stop.is_set())

    def reload_profiles(self) -> None:
        with self.lock:
            self._profiles = _load_profiles()

    def start(self, player=None) -> None:
        with self.lock:
            if player is not None:
                self._player = player
            if self.running():
                return
            self._stop.clear()
            self.error = ""
            self._profiles = _load_profiles()
            self._thread = threading.Thread(target=self._loop, name="omega-edith-cam", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        with self.lock:
            self.frame_rgb = None
            self.faces = []
            self._enroll_req = None

    def request_enroll(self, name: str, codename: str = "", clearance: str = "", note: str = "") -> None:
        with self.lock:
            self._enroll_req = {
                "name": name.strip() or "Agent",
                "codename": (codename.strip() or f"AGENT-{name.strip()[:6].upper()}").upper(),
                "clearance": (clearance.strip() or "LEVEL 8 // ALLY").upper(),
                "note": note.strip() or "Verified Stark Network contact.",
                "vecs": [],
                "started": time.monotonic(),
            }
            self.enroll_progress = 0.0
            self.enroll_status = f"SCANNING {name.strip().upper()}..."

    def _open_cam(self):
        try:
            from plugins import _hands as H
            if H.SERVICE.running():
                return None, True, ""
        except Exception:
            pass
        try:
            from core import cameras
            try:
                cam = cameras.Camera(cameras.chosen(), fast=True, want=(640, 480, 24))
            except TypeError:
                cam = cameras.Camera(cameras.chosen())
            if not cam.open():
                holder = ""
                try:
                    holder = cameras.in_use_by() or ""
                except Exception:
                    pass
                return None, False, (f"Camera busy ({holder})" if holder else "No webcam detected")
            return cam, False, ""
        except Exception as exc:
            return None, False, f"Camera error: {type(exc).__name__}"

    def _match_feature(self, np, feat) -> Optional[tuple[dict[str, Any], float]]:
        with self.lock:
            profiles = list(self._profiles)
        best_prof = None
        best_sim = 0.0
        for prof in profiles:
            vecs = prof.get("vectors") or []
            if not vecs:
                continue
            arr = np.asarray(vecs, dtype=np.float32)
            norms = np.maximum(np.linalg.norm(arr, axis=1, keepdims=True), 1e-9)
            sim = float(np.max((arr / norms) @ feat))
            if sim > best_sim:
                best_sim = sim
                best_prof = prof
        if best_prof is not None and best_sim >= _SFACE_MATCH_THRESHOLD:
            return best_prof, best_sim
        return None

    def _loop(self) -> None:
        import cv2
        import numpy as np

        det_p = _face_model_path(_DETECTOR_FILE)
        rec_p = _face_model_path(_RECOGNIZER_FILE)
        det = rec = None
        try:
            if det_p.is_file():
                det = cv2.FaceDetectorYN.create(str(det_p), "", (320, 240), 0.75, 0.3, 8)
            if rec_p.is_file():
                rec = cv2.FaceRecognizerSF.create(str(rec_p), "")
        except Exception as exc:
            print(f"[OmegaDeck] face models warning: {exc}")

        cam, shared, err = self._open_cam()
        if cam is None and not shared:
            with self.lock:
                self.error = err
            return

        det_size = (0, 0)
        n_frames = 0
        t_fps = time.monotonic()

        try:
            while not self._stop.is_set():
                t0 = time.monotonic()
                frame = None
                if shared:
                    try:
                        from plugins import _hands as H
                        if H.SERVICE.running():
                            _, fr, _ = H.SERVICE.latest()
                            if fr is not None:
                                frame = fr.copy()
                    except Exception:
                        pass
                elif cam is not None:
                    fr = cam.read()
                    if fr is not None:
                        frame = cv2.flip(fr, 1)

                if frame is None:
                    self._stop.wait(0.06)
                    continue

                h, w = frame.shape[:2]
                if w > 640:
                    frame = cv2.resize(frame, (640, int(h * 640 / w)), interpolation=cv2.INTER_AREA)
                    h, w = frame.shape[:2]

                detected_list: list[dict[str, Any]] = []
                yaw = pitch = 0.0
                if det is not None:
                    if (w, h) != det_size:
                        det.setInputSize((w, h))
                        det_size = (w, h)
                    _, rows = det.detect(frame)
                    if rows is not None and len(rows) > 0:
                        rows = sorted(rows, key=lambda r: float(r[2]) * float(r[3]), reverse=True)
                        for idx, row in enumerate(rows[:4]):
                            fx, fy, fw, fh = (float(v) for v in row[:4])
                            pts = row[4:14].reshape(5, 2)
                            if idx == 0:
                                e0, e1 = (pts[0], pts[1]) if pts[0][0] <= pts[1][0] else (pts[1], pts[0])
                                ed = max(8.0, float(math.hypot(e1[0] - e0[0], e1[1] - e0[1])))
                                yaw = float(((pts[2][0] - e0[0]) / ed) - 0.5)
                                emy = 0.5 * (float(e0[1]) + float(e1[1]))
                                pitch = float(((pts[2][1] - emy) / max(12.0, fh)) - 0.22)

                            match_info = None
                            if rec is not None:
                                try:
                                    crop = rec.alignCrop(frame, row)
                                    feat = rec.feature(crop).reshape(-1).astype(np.float32)
                                    feat /= max(float(np.linalg.norm(feat)), 1e-9)

                                    # Active enrollment capture (collects 6 clean vectors)
                                    if idx == 0:
                                        with self.lock:
                                            req = self._enroll_req
                                        if req is not None:
                                            req["vecs"].append(feat.tolist())
                                            prog = min(1.0, len(req["vecs"]) / 6.0)
                                            with self.lock:
                                                self.enroll_progress = prog
                                            if len(req["vecs"]) >= 6:
                                                self._finish_enroll(req)

                                    match_info = self._match_feature(np, feat)
                                except Exception:
                                    pass

                            if match_info is not None:
                                prof, sim = match_info
                                detected_list.append({
                                    "box": (fx / w, fy / h, fw / w, fh / h),
                                    "known": True,
                                    "name": prof["name"],
                                    "codename": prof["codename"],
                                    "clearance": prof["clearance"],
                                    "note": prof["note"],
                                    "sim": sim,
                                })
                                self._maybe_announce(prof, t0)
                            else:
                                detected_list.append({
                                    "box": (fx / w, fy / h, fw / w, fh / h),
                                    "known": False,
                                    "name": "UNKNOWN SUBJECT",
                                    "codename": f"UNID-{idx + 1:02d}",
                                    "clearance": "UNVERIFIED",
                                    "note": "No biometric match in Stark database.",
                                    "sim": float(row[14]),
                                })

                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                n_frames += 1
                now = time.monotonic()
                if now - t_fps >= 1.0:
                    fps_val = n_frames / max(0.01, now - t_fps)
                    n_frames, t_fps = 0, now
                else:
                    fps_val = self.fps

                with self.lock:
                    self.frame_rgb = rgb
                    self.frame_seq += 1
                    self.faces = detected_list
                    self.head_yaw = 0.65 * self.head_yaw + 0.35 * yaw
                    self.head_pitch = 0.65 * self.head_pitch + 0.35 * pitch
                    self.fps = round(fps_val, 1)

                self._stop.wait(max(0.02, 0.075 - (time.monotonic() - t0)))
        except Exception as exc:
            with self.lock:
                self.error = f"Vision loop: {type(exc).__name__}"
            print(f"[OmegaDeck] camera worker error: {exc}")
        finally:
            if cam is not None:
                try:
                    cam.release()
                except Exception:
                    pass

    def _finish_enroll(self, req: dict[str, Any]) -> None:
        profs = [p for p in _load_profiles() if p.get("name", "").lower() != req["name"].lower()]
        entry = {
            "name": req["name"],
            "codename": req["codename"],
            "clearance": req["clearance"],
            "note": req["note"],
            "vectors": req["vecs"],
            "enrolled_at": time.strftime("%Y-%m-%d %H:%M"),
        }
        profs.append(entry)
        _save_profiles(profs)
        with self.lock:
            self._profiles = profs
            self._enroll_req = None
            self.enroll_progress = 1.0
            self.enroll_status = f"ENROLLED: {req['name'].upper()} ({req['codename']})"
            player = self._player
        _SFX.play("confirm")
        if player is not None and callable(getattr(player, "write_log", None)):
            try:
                player.write_log(f"SYS: E.D.I.T.H. biometric profile saved for {req['name']} ({req['codename']}).")
            except Exception:
                pass

    def _maybe_announce(self, prof: dict[str, Any], now: float) -> None:
        with self.lock:
            if not self.announce_enabled or self._enroll_req is not None:
                return
            player = self._player
        name = prof["name"]
        first = self._seen_streak.setdefault(name, now)
        if now - first < 0.7:
            return
        last_said = self._announced_at.get(name, -1e9)
        if now - last_said < 28.0:
            return
        self._announced_at[name] = now
        _SFX.play("confirm")
        if player is not None and callable(getattr(player, "request_say", None)):
            try:
                player.request_say(
                    f"[E.D.I.T.H. BIOMETRIC LOCK] Identity confirmed: {name}, codename {prof['codename']}, "
                    f"clearance {prof['clearance']}. Dossier note: {prof['note']}. "
                    "Announce this dramatically in 1-2 short Jarvis-style sentences in the user's language."
                )
            except Exception:
                pass


class _AudioSpectrumWorker:
    """Optional live FFT microphone visualizer — only runs while the AUDIO tab
    is open and MIC is enabled, releasing the mic immediately when switching away."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.bins = [0.0] * 64
        self.wave = [0.0] * 128
        self.level = 0.0
        self.peak_hz = 0
        self.source = "STANDBY"
        self._stream = None
        self._active = False

    def start(self) -> None:
        with self.lock:
            if self._active:
                return
            self._active = True
        try:
            import numpy as np
            import sounddevice as sd

            def _cb(indata, frames, time_info, status):
                try:
                    x = indata[:, 0].astype(np.float32)
                    rms = float(np.sqrt(np.mean(x * x) + 1e-12))
                    lvl = min(1.0, max(0.0, (rms - 0.004) * 9.5))
                    win = np.hanning(len(x))
                    mag = np.abs(np.fft.rfft(x * win))
                    freqs = np.fft.rfftfreq(len(x), 1.0 / 16000.0)
                    # Compress FFT into 64 crisp log-spaced spectrum bands
                    edges = np.geomspace(1, max(2, len(mag) - 1), 65).astype(int)
                    bands = []
                    for i in range(64):
                        a, b = int(edges[i]), max(int(edges[i]) + 1, int(edges[i + 1]))
                        v = float(np.mean(mag[a:b])) * 0.42
                        bands.append(min(1.0, v))
                    peak_idx = int(np.argmax(mag[1:]) + 1) if len(mag) > 2 else 0
                    pk = int(freqs[peak_idx]) if peak_idx < len(freqs) else 0
                    step = max(1, len(x) // 128)
                    wv = [float(v) for v in x[::step][:128]]
                    with self.lock:
                        self.bins = [0.55 * o + 0.45 * n for o, n in zip(self.bins, bands)]
                        self.wave = wv
                        self.level = 0.6 * self.level + 0.4 * lvl
                        self.peak_hz = pk
                        self.source = "LIVE MIC FFT"
                except Exception:
                    pass

            st = sd.InputStream(samplerate=16000, channels=1, dtype="float32", blocksize=1024, callback=_cb)
            st.start()
            with self.lock:
                self._stream = st
                self.source = "LIVE MIC FFT"
        except Exception as exc:
            print(f"[OmegaDeck] mic FFT fallback to telemetry pulse: {exc}")
            with self.lock:
                self._stream = None
                self.source = "TELEMETRY PULSE"

    def stop(self) -> None:
        with self.lock:
            st, self._stream = self._stream, None
            self._active = False
            self.source = "STANDBY"
        if st is not None:
            try:
                st.stop()
                st.close()
            except Exception:
                pass

    def snapshot(self, t: float, cpu_pct: float) -> tuple[list[float], list[float], float, int, str]:
        with self.lock:
            if self._stream is not None:
                return list(self.bins), list(self.wave), self.level, self.peak_hz, self.source
        # Smooth telemetry-driven harmonic fallback when mic is off/unavailable
        energy = 0.25 + 0.65 * min(1.0, cpu_pct / 100.0)
        bins = [
            max(0.05, min(1.0, energy * (0.45 + 0.55 * abs(math.sin(t * 2.8 + i * 0.28))) * (1.0 - 0.35 * (i / 64.0))))
            for i in range(64)
        ]
        wv = [0.35 * energy * math.sin(t * 7.0 + i * 0.22) * math.cos(i * 0.06) for i in range(128)]
        return bins, wv, energy * 0.7, int(180 + cpu_pct * 8), "TELEMETRY PULSE"


_TELEMETRY = _TelemetryWorker()
_CAM = _CameraVisionWorker()
_AUDIO_VIS = _AudioSpectrumWorker()

atexit.register(_TELEMETRY.stop)
atexit.register(_CAM.stop)
atexit.register(_AUDIO_VIS.stop)


# ── Lazy Board Class Factory (Zero PyQt6 Import at Startup!) ─────────────────

_BOARD_CLS = None


def _get_board_class():
    global _BOARD_CLS
    if _BOARD_CLS is not None:
        return _BOARD_CLS

    import numpy as np
    from PyQt6.QtCore import QLineF, QPointF, QRectF, Qt
    from PyQt6.QtGui import (
        QBrush, QColor, QImage, QLinearGradient, QPainter, QPainterPath,
        QPen, QPolygonF, QRadialGradient,
    )
    from plugins import _live_panels_core as lb

    _q, _mix = lb._q, lb._mix
    BG, TEXT, DIM, WARN, HOT = lb.BG, lb.TEXT, lb.DIM, lb.WARN, lb.HOT

    class OmegaDeckBoard(lb.Board):
        """5-in-1 Stark Omega Command Deck rendered on the 1600x1000 Live Panel canvas."""

        def __init__(self, acc, parent=None):
            super().__init__(acc, parent)
            self.idle_ms = 33
            self.player = None
            self.tab = "reactor"
            self.theme_name = "cyan"
            self.acc = _THEMES["cyan"]

            # 3D orbit shared across Reactor / Twin / War-Room
            self.yaw = 0.0
            self.pitch = 0.26
            self._drag = False
            self._drag_last = QPointF()

            # Module 1: Arc Reactor state
            self.exploded = False
            self.explode_val = 0.0
            self.overdrive = False
            self.surge_t = 0.0

            # Module 2: E.D.I.T.H. state
            self._cached_qimg: Optional[QImage] = None
            self._cached_seq = -1

            # Module 3: 3D Holo Twin state
            self.twin_style = "hologram"
            self.twin_cam_mirror = False
            self.twin_autospin = True
            self._head_verts = None
            self._head_edges = None
            self._head_loading = False

            # Module 4: War-Room / House Party Protocol state
            self.house_party = False
            self.house_party_t = 0.0
            self._earth_pts = self._build_earth_points(np)
            self._hubs = [
                ("NEW DELHI", 28.6, 77.2),
                ("MUMBAI", 19.0, 72.8),
                ("NEW YORK", 40.7, -74.0),
                ("LONDON", 51.5, -0.1),
                ("TOKYO", 35.7, 139.7),
                ("SYDNEY", -33.9, 151.2),
                ("MALIBU LAB", 34.0, -118.8),
            ]

            # Module 5: Audio Visualizer state
            self.audio_mic_on = True
            self._shocks: list[dict[str, float]] = []
            self._last_shock_t = 0.0

            # Precompute 3D ring unit circle
            ang = np.linspace(0.0, 2.0 * math.pi, 48, endpoint=False)
            self._circle_xy = np.column_stack([np.cos(ang), np.sin(ang)]).astype(np.float32)

        @staticmethod
        def _build_earth_points(np_mod):
            """Procedural 3D globe landmass-clustered point cloud (zero external files)."""
            rng = np_mod.random.default_rng(85)
            # Approximate continent centers (lat, lon, spread, count)
            clusters = (
                (22, 79, 14, 70),    # India / South Asia
                (45, 95, 22, 110),   # Eurasia
                (50, 12, 12, 65),    # Europe
                (5, 20, 20, 95),     # Africa
                (42, -98, 18, 95),   # North America
                (-16, -58, 16, 65),  # South America
                (-25, 134, 11, 45),  # Australia
            )
            pts = []
            for lat0, lon0, sp, cnt in clusters:
                lats = np_mod.deg2rad(np_mod.clip(rng.normal(lat0, sp * 0.65, cnt), -75, 78))
                lons = np_mod.deg2rad(rng.normal(lon0, sp, cnt))
                x = np_mod.cos(lats) * np_mod.cos(lons)
                y = np_mod.sin(lats)
                z = np_mod.cos(lats) * np_mod.sin(lons)
                pts.append(np_mod.column_stack([x, y, z]))
            return np_mod.vstack(pts).astype(np_mod.float32)

        def _ensure_head_mesh(self) -> None:
            if self._head_verts is not None or self._head_loading:
                return
            self._head_loading = True

            def _load():
                try:
                    from core import avatar_mesh
                    m = avatar_mesh.get_head_mesh()
                    v = np.asarray(m["verts"], dtype=np.float32)
                    e = np.asarray(m["edges"], dtype=np.int32)
                    v = v - v.mean(axis=0)
                    v = v / max(1e-6, float(np.abs(v).max()))
                    if len(e) > 2200:
                        idx = np.linspace(0, len(e) - 1, 2200).astype(int)
                        e = e[idx]
                    self._head_verts, self._head_edges = v, e
                except Exception:
                    # Clean procedural 3D cyber-head fallback
                    rings = 14
                    segs = 20
                    vs, es = [], []
                    for r in range(rings):
                        phi = -math.pi * 0.44 + (math.pi * 0.88) * r / (rings - 1)
                        rad = math.cos(phi) * (0.76 if phi < 0 else 0.86)
                        y = math.sin(phi) * 1.05
                        for s in range(segs):
                            th = 2.0 * math.pi * s / segs
                            vs.append([rad * math.cos(th), y, rad * math.sin(th) * 0.88])
                    for r in range(rings):
                        for s in range(segs):
                            i0 = r * segs + s
                            i1 = r * segs + (s + 1) % segs
                            es.append([i0, i1])
                            if r + 1 < rings:
                                es.append([i0, (r + 1) * segs + s])
                    self._head_verts = np.asarray(vs, dtype=np.float32)
                    self._head_edges = np.asarray(es, dtype=np.int32)
                finally:
                    self._head_loading = False

            threading.Thread(target=_load, name="omega-mesh", daemon=True).start()

        # ── Lifecycle & Hardware Hygiene ─────────────────────────────────────

        def on_open(self) -> None:
            _TELEMETRY.start()
            self._sync_hardware()
            _SFX.play("powerup")

        def on_close(self) -> None:
            _CAM.stop()
            _AUDIO_VIS.stop()
            _TELEMETRY.stop()

        def animating(self) -> bool:
            return True

        def _sync_hardware(self) -> None:
            need_cam = (self.tab == "edith") or (self.tab == "twin" and self.twin_cam_mirror)
            if need_cam:
                _CAM.start(self.player)
            else:
                _CAM.stop()

            if self.tab == "audio" and self.audio_mic_on:
                _AUDIO_VIS.start()
            else:
                _AUDIO_VIS.stop()

            if self.tab == "twin":
                self._ensure_head_mesh()

        def set_tab(self, tab: str) -> None:
            if tab in dict(_TABS):
                self.tab = tab
                self._sync_hardware()
                _SFX.play("click")

        def set_theme(self, name: str) -> None:
            if name in _THEMES:
                self.theme_name = name
                self.acc = _THEMES[name]
                _SFX.play("click")

        def trigger_house_party(self, enable: bool = True) -> None:
            self.house_party = bool(enable)
            self.house_party_t = time.monotonic()
            if enable:
                self.tab = "warroom"
                self.theme_name = "red"
                self.acc = _THEMES["red"]
                self.overdrive = True
                self._sync_hardware()
                _SFX.play("alert")
                if self.player is not None and callable(getattr(self.player, "request_say", None)):
                    try:
                        self.player.request_say(
                            "[HOUSE PARTY PROTOCOL INITIATED] All 12 Iron Legion units deploying, "
                            "Omega War-Room switched to Red Alert combat telemetry. "
                            "Deliver a badass 1-sentence Stark JARVIS confirmation in the user's language."
                        )
                    except Exception:
                        pass
            else:
                self.theme_name = "cyan"
                self.acc = _THEMES["cyan"]
                self.overdrive = False
                _SFX.play("assemble")

        # ── Mouse Drag to Orbit 3D Views ─────────────────────────────────────

        def mousePressEvent(self, e) -> None:
            try:
                if e.button() == Qt.MouseButton.LeftButton:
                    pt = self.mouse
                    if QRectF(60, 210, 1020, 730).contains(pt) and self.tab in ("reactor", "twin", "warroom"):
                        self._drag = True
                        self._drag_last = QPointF(pt)
            except Exception:
                pass
            super().mousePressEvent(e)

        def mouseMoveEvent(self, e) -> None:
            super().mouseMoveEvent(e)
            if self._drag:
                dx = self.mouse.x() - self._drag_last.x()
                dy = self.mouse.y() - self._drag_last.y()
                self.yaw += dx * 0.0085
                self.pitch = max(-1.1, min(1.1, self.pitch + dy * 0.0065))
                self._drag_last = QPointF(self.mouse)

        def mouseReleaseEvent(self, e) -> None:
            self._drag = False
            super().mouseReleaseEvent(e)

        # ── Title & Button Clicks ────────────────────────────────────────────

        def title(self):
            tel = _TELEMETRY.snapshot()
            mode_tag = "RED ALERT // HOUSE PARTY" if self.house_party else f"OMEGA DECK // {self.tab.upper()}"
            return (
                "Maheshwar Omega Command Deck",
                f"{mode_tag}  ·  CPU {tel['cpu']:.0f}%  ·  RAM {tel['ram']:.0f}%  ·  {time.strftime('%H:%M:%S')}",
            )

        def clicked(self, key: str) -> None:
            if key.startswith("tab:"):
                self.set_tab(key.split(":", 1)[1])
            elif key.startswith("theme:"):
                self.set_theme(key.split(":", 1)[1])
            elif key == "sfx:toggle":
                _SFX.enabled = not _SFX.enabled
                if _SFX.enabled:
                    _SFX.play("click")
            elif key == "reactor:explode":
                self.exploded = not self.exploded
                _SFX.play("explode" if self.exploded else "assemble")
            elif key == "reactor:overdrive":
                self.overdrive = not self.overdrive
                _SFX.play("powerup" if self.overdrive else "click")
            elif key == "reactor:surge":
                self.surge_t = time.monotonic()
                _SFX.play("powerup")
            elif key == "warroom:houseparty":
                self.trigger_house_party(not self.house_party)
            elif key == "edith:cam":
                if _CAM.running():
                    _CAM.stop()
                else:
                    _CAM.start(self.player)
            elif key == "edith:announce":
                _CAM.announce_enabled = not _CAM.announce_enabled
                _SFX.play("click")
            elif key == "edith:quick_enroll":
                if not _CAM.running():
                    _CAM.start(self.player)
                cnt = len(_load_profiles()) + 1
                _CAM.request_enroll(f"Agent {cnt}", f"VIP-{cnt:02d}", "LEVEL 9 // GUEST", "Quick-enrolled via Omega Deck.")
                _SFX.play("click")
            elif key.startswith("edith:del:"):
                target = key.split(":", 2)[2]
                profs = [p for p in _load_profiles() if p.get("name") != target]
                _save_profiles(profs)
                _CAM.reload_profiles()
                _SFX.play("explode")
            elif key.startswith("twin:style:"):
                self.twin_style = key.split(":", 2)[2]
                _SFX.play("click")
            elif key == "twin:mirror":
                self.twin_cam_mirror = not self.twin_cam_mirror
                self._sync_hardware()
                _SFX.play("click")
            elif key == "twin:spin":
                self.twin_autospin = not self.twin_autospin
                _SFX.play("click")
            elif key == "audio:mic":
                self.audio_mic_on = not self.audio_mic_on
                self._sync_hardware()
                _SFX.play("click")

        # ── Main Frame Paint ─────────────────────────────────────────────────

        def draw(self, p: QPainter, dt: float, now: float) -> None:
            tel = _TELEMETRY.snapshot()

            # Smooth animation updates
            target_exp = 1.0 if self.exploded else 0.0
            self.explode_val += (target_exp - self.explode_val) * min(1.0, dt * 5.2)

            if not self._drag:
                spin_rate = 1.15 if (self.tab == "reactor" and self.overdrive) else 0.34
                if self.tab == "twin" and not self.twin_autospin:
                    spin_rate = 0.0
                self.yaw += dt * spin_rate

            # Top Navigation Bar (Tabs + Themes + SFX)
            self._draw_nav(p)

            # Dispatch active module
            if self.tab == "reactor":
                self._draw_reactor(p, now, tel)
            elif self.tab == "edith":
                self._draw_edith(p, now, tel)
            elif self.tab == "twin":
                self._draw_twin(p, now, tel)
            elif self.tab == "warroom":
                self._draw_warroom(p, now, tel)
            elif self.tab == "audio":
                self._draw_audio(p, now, tel)

        def _draw_nav(self, p: QPainter) -> None:
            x = 64.0
            y = 152.0
            h = 42.0
            for key, label in _TABS:
                w = 204.0
                r = QRectF(x, y, w, h)
                active = (self.tab == key)
                over = self.hit(r, f"tab:{key}")
                self.panel(p, r, 0.34 if active else (0.18 if over else 0.08), active=active)
                self.text(p, r.center().x(), r.center().y(), label, self.font("display", 15),
                          TEXT if (active or over) else DIM, align="c", valign="mid", glow=active)
                x += w + 10.0

            # Right side theme & SFX controls
            rx = 1170.0
            for tkey, tlbl in (("cyan", "CYAN"), ("gold", "MK-85"), ("red", "ALERT")):
                r = QRectF(rx, y, 86.0, h)
                active = (self.theme_name == tkey)
                over = self.hit(r, f"theme:{tkey}")
                self.panel(p, r, 0.35 if active else (0.18 if over else 0.08), active=active)
                self.text(p, r.center().x(), r.center().y(), tlbl, self.font("mono", 13),
                          _THEMES[tkey] if (active or over) else DIM, align="c", valign="mid")
                rx += 94.0

            rsfx = QRectF(1456.0, y, 84.0, h)
            over_s = self.hit(rsfx, "sfx:toggle")
            self.panel(p, rsfx, 0.25 if _SFX.enabled else (0.16 if over_s else 0.07), active=_SFX.enabled)
            self.text(p, rsfx.center().x(), rsfx.center().y(), "SFX ON" if _SFX.enabled else "SFX OFF",
                      self.font("mono", 12), self.acc if _SFX.enabled else DIM, align="c", valign="mid")

        # ── 3D Projection Helper ─────────────────────────────────────────────

        def _proj3d(self, pts, cx: float, cy: float, scale: float, yaw: float, pitch: float):
            cy_, sy_ = math.cos(yaw), math.sin(yaw)
            cp_, sp_ = math.cos(pitch), math.sin(pitch)
            rot = np.array([[cy_, 0, sy_], [0, 1, 0], [-sy_, 0, cy_]], dtype=np.float32) @ np.array(
                [[1, 0, 0], [0, cp_, -sp_], [0, sp_, cp_]], dtype=np.float32
            )
            v = pts @ rot.T
            persp = 2.6 / (2.6 + v[:, 2])
            xs = cx + v[:, 0] * scale * persp
            ys = cy - v[:, 1] * scale * persp
            return xs, ys, v[:, 2]

        # ═════════════════════════════════════════════════════════════════════
        # MODULE 1: 3D EXPLODING ARC REACTOR LAB
        # ═════════════════════════════════════════════════════════════════════

        def _draw_reactor(self, p: QPainter, now: float, tel: dict[str, Any]) -> None:
            stage = QRectF(64, 212, 1020, 730)
            self.panel(p, stage, 0.09)
            cx, cy = stage.center().x(), stage.center().y() + 10.0

            load_factor = min(1.0, (tel["cpu"] + tel["ram"]) / 160.0)
            surge = max(0.0, 1.0 - (now - self.surge_t) / 1.4)
            power = (0.85 if self.overdrive else 0.45) + 0.25 * load_factor + 0.45 * surge
            pulse = 0.5 + 0.5 * math.sin(now * (8.0 if self.overdrive else 3.2))
            exp = self.explode_val
            sc = 250.0

            # Radial plasma backlight
            core_col = HOT if self.overdrive else self.acc
            rad_g = QRadialGradient(QPointF(cx, cy), 330.0)
            rad_g.setColorAt(0.0, _q(core_col, int(90 + 70 * pulse + 60 * surge)))
            rad_g.setColorAt(0.45, _q(self.acc, int(35 + 25 * pulse)))
            rad_g.setColorAt(1.0, _q(BG, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(rad_g))
            p.drawEllipse(QPointF(cx, cy), 330.0, 330.0)

            # 6 layered 3D rings that separate along Z-axis when exploded!
            layers = [
                ("CONTAINMENT SHELL", 1.05, -0.55 * exp, 3.0, self.acc, 1.0),
                ("TOROIDAL COIL RING", 0.88, -0.28 * exp, 2.5, (255, 196, 86), -1.4),
                ("PLASMA ACCELERATOR", 0.72, 0.00, 3.2, core_col, 2.2),
                ("GYRO STABILIZER A", 0.56, 0.26 * exp, 2.2, TEXT, -2.8),
                ("VIBRANIUM TRI-CORE", 0.40, 0.48 * exp, 3.0, core_col, 3.4),
                ("QUANTUM EMITTER", 0.22, 0.68 * exp, 2.5, TEXT, -4.2),
            ]

            for idx, (lname, rad, zoff, thick, col, spd) in enumerate(layers):
                spin = self.yaw * (1.0 + 0.2 * idx) + now * spd * (0.9 if self.overdrive else 0.35)
                cs, sn = math.cos(spin), math.sin(spin)
                cxy = self._circle_xy
                pts = np.column_stack([
                    (cxy[:, 0] * cs - cxy[:, 1] * sn) * rad,
                    (cxy[:, 0] * sn + cxy[:, 1] * cs) * rad,
                    np.full(len(cxy), zoff, dtype=np.float32),
                ])
                xs, ys, _zs = self._proj3d(pts, cx, cy, sc, self.yaw * 0.45, self.pitch)
                poly = QPolygonF([QPointF(float(x), float(y)) for x, y in zip(xs, ys)])
                poly.append(QPointF(float(xs[0]), float(ys[0])))

                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(_q(col, 65), thick + 4.0))
                p.drawPolyline(poly)
                p.setPen(QPen(_q(col, 235), thick))
                p.drawPolyline(poly)

                # 10 Copper/Gold Electromagnetic Coils on Layer 1
                if idx == 1:
                    for k in range(0, 48, 5):
                        x1, y1 = float(xs[k]), float(ys[k])
                        x2, y2 = float(xs[(k + 2) % 48]), float(ys[(k + 2) % 48])
                        p.setPen(QPen(_q((255, 190, 64), 230), 6.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                        p.drawLine(QPointF(x1, y1), QPointF(x2, y2))

                # Mark-6 Glowing Triangle Core on Layer 4
                if idx == 4:
                    tri_pts = np.array([
                        [0.0, 0.44, zoff],
                        [-0.38, -0.24, zoff],
                        [0.38, -0.24, zoff],
                        [0.0, 0.44, zoff],
                    ], dtype=np.float32)
                    tx, ty, _ = self._proj3d(tri_pts, cx, cy, sc, self.yaw * 0.45, self.pitch)
                    tpoly = QPolygonF([QPointF(float(x), float(y)) for x, y in zip(tx, ty)])
                    p.setPen(QPen(_q(core_col, 110), 8.0))
                    p.drawPolyline(tpoly)
                    p.setPen(QPen(_q(TEXT, 245), 2.8))
                    p.drawPolyline(tpoly)

                # Engineering callout labels when exploded
                if exp > 0.35:
                    ex_pt = QPointF(float(xs[6]), float(ys[6]))
                    side_x = stage.left() + 26.0 if idx % 2 == 0 else stage.right() - 26.0
                    lbl_y = stage.top() + 90.0 + idx * 96.0
                    p.setPen(QPen(_q(col, int(140 * exp)), 1.2, Qt.PenStyle.DashLine))
                    p.drawLine(ex_pt, QPointF(side_x + (150.0 if idx % 2 == 0 else -150.0), lbl_y))
                    self.text(p, side_x, lbl_y - 10, f"L{idx + 1} · {lname}", self.font("mono", 12),
                              col, align=("l" if idx % 2 == 0 else "r"))

            # Animated Electric Plasma Arcs (jumping around the plasma ring)
            n_arcs = 6 if (self.overdrive or surge > 0.2) else 3
            for a_i in range(n_arcs):
                base_a = now * (3.5 + a_i) + a_i * 2.1
                arc_pts = QPolygonF()
                for step in range(8):
                    ang = base_a + step * 0.14
                    jitter = 14.0 * math.sin(now * 35.0 + step * 3.7 + a_i * 5.0) * (1.5 if self.overdrive else 1.0)
                    r_a = (145.0 + jitter) * (0.95 + 0.12 * exp)
                    arc_pts.append(QPointF(cx + math.cos(ang) * r_a, cy + math.sin(ang) * r_a * 0.78))
                p.setPen(QPen(_q(TEXT, 190), 2.0))
                p.drawPolyline(arc_pts)

            self.text(p, stage.left() + 22, stage.bottom() - 32,
                      "DRAG TO ORBIT 3D CORE  ·  CLICK EXPLODE FOR LAYERED DISASSEMBLY",
                      self.font("mono", 13), DIM)

            # Right Control & Telemetry Column
            rx, rw = 1112.0, 428.0
            c1 = QRectF(rx, 212, rw, 230)
            self.panel(p, c1, 0.12)
            gj = 3.2 + power * 8.6
            self.ring(p, rx + 96, 326, 72, min(100.0, power * 82.0), "OUTPUT", f"{gj:.1f} GJ")
            self.text(p, rx + 190, 248, "MARK LXXXV CORE", self.font("display", 22), TEXT, glow=True)
            self.text(p, rx + 190, 286, f"STATUS: {'OVERDRIVE' if self.overdrive else 'NOMINAL'}",
                      self.font("mono", 15), HOT if self.overdrive else self.acc)
            self.text(p, rx + 190, 316, f"ASSEMBLY: {'EXPLODED' if self.exploded else 'LOCKED'}",
                      self.font("mono", 15), WARN if self.exploded else TEXT)
            self.text(p, rx + 190, 346, f"TEMP: {int(3100 + power * 4200)} K", self.font("mono", 15), DIM)
            self.text(p, rx + 190, 376, f"CPU/RAM: {tel['cpu']:.0f}% / {tel['ram']:.0f}%", self.font("mono", 15), DIM)

            # Interactive Action Buttons
            btns = [
                ("reactor:explode", "ASSEMBLE CORE" if self.exploded else "EXPLODE 3D LAYERS", self.exploded),
                ("reactor:overdrive", "DISENGAGE OVERDRIVE" if self.overdrive else "ENGAGE 100% OVERDRIVE", self.overdrive),
                ("reactor:surge", "TRIGGER PLASMA SURGE", surge > 0.1),
                ("warroom:houseparty", "HOUSE PARTY PROTOCOL", self.house_party),
            ]
            by = 466.0
            for bkey, blbl, b_act in btns:
                r = QRectF(rx, by, rw, 64.0)
                over = self.hit(r, bkey)
                self.panel(p, r, 0.36 if b_act else (0.22 if over else 0.10), active=(b_act or over))
                self.text(p, r.center().x(), r.center().y(), blbl, self.font("display", 19),
                          HOT if (bkey == "warroom:houseparty" and (b_act or over)) else (TEXT if (b_act or over) else self.acc),
                          align="c", valign="mid", glow=b_act)
                by += 78.0

            # Bottom Specs Box
            c2 = QRectF(rx, 784, rw, 158)
            self.panel(p, c2, 0.10)
            self.text(p, rx + 20, 804, "CORE VOICE COMMANDS", self.font("mono", 14), self.acc)
            self.text(p, rx + 20, 836, "• 'Arc Reactor explode karo'", self.font("mono", 14), TEXT)
            self.text(p, rx + 20, 864, "• 'Overdrive 100 percent karo'", self.font("mono", 14), TEXT)
            self.text(p, rx + 20, 892, "• 'House Party Protocol chalu karo'", self.font("mono", 14), TEXT)

        # ═════════════════════════════════════════════════════════════════════
        # MODULE 2: E.D.I.T.H. FRIEND BIOMETRIC SCANNER
        # ═════════════════════════════════════════════════════════════════════

        def _draw_edith(self, p: QPainter, now: float, tel: dict[str, Any]) -> None:
            view = QRectF(64, 212, 1000, 730)
            self.panel(p, view, 0.09)
            inner = view.adjusted(14, 14, -14, -14)

            with _CAM.lock:
                seq = _CAM.frame_seq
                fr_rgb = _CAM.frame_rgb
                faces = list(_CAM.faces)
                cam_err = _CAM.error
                fps = _CAM.fps
                enr_prog = _CAM.enroll_progress
                enr_stat = _CAM.enroll_status
                enrolling = _CAM._enroll_req is not None

            if fr_rgb is not None and seq != self._cached_seq:
                h, w, ch = fr_rgb.shape
                self._cached_qimg = QImage(fr_rgb.data, w, h, ch * w, QImage.Format.Format_RGB888).copy()
                self._cached_seq = seq

            if self._cached_qimg is not None and not self._cached_qimg.isNull():
                # Aspect-fit camera image inside viewport
                iw, ih = self._cached_qimg.width(), self._cached_qimg.height()
                s = min(inner.width() / max(1, iw), inner.height() / max(1, ih))
                dw, dh = iw * s, ih * s
                dst = QRectF(inner.center().x() - dw / 2, inner.center().y() - dh / 2, dw, dh)
                p.drawImage(dst, self._cached_qimg)

                # Subtle dark AR tint + sweeping laser scanner line
                p.fillRect(dst, _q(BG, 55))
                sweep_y = dst.top() + dst.height() * (0.5 + 0.5 * math.sin(now * 2.2))
                lg = QLinearGradient(0, sweep_y - 26, 0, sweep_y + 26)
                lg.setColorAt(0.0, _q(self.acc, 0))
                lg.setColorAt(0.5, _q(self.acc, 165))
                lg.setColorAt(1.0, _q(self.acc, 0))
                p.fillRect(QRectF(dst.left(), sweep_y - 26, dst.width(), 52), QBrush(lg))

                # Draw E.D.I.T.H. Target-Lock Rings + Floating Dossier Cards
                for f in faces:
                    fx, fy, fw, fh = f["box"]
                    bx = dst.left() + fx * dst.width()
                    by = dst.top() + fy * dst.height()
                    bw = fw * dst.width()
                    bh = fh * dst.height()
                    col = (80, 255, 140) if f["known"] else WARN

                    # Corner brackets
                    p.setPen(QPen(_q(col, 240), 3.0))
                    n = max(16.0, min(bw, bh) * 0.22)
                    for cx0, cy0, dx, dy in ((bx, by, 1, 1), (bx + bw, by, -1, 1),
                                             (bx, by + bh, 1, -1), (bx + bw, by + bh, -1, -1)):
                        p.drawLine(QPointF(cx0, cy0), QPointF(cx0 + dx * n, cy0))
                        p.drawLine(QPointF(cx0, cy0), QPointF(cx0, cy0 + dy * n))

                    # Rotating targeting reticle
                    rcx, rcy = bx + bw / 2, by + bh / 2
                    rr = max(bw, bh) * 0.64
                    spin = int((now * 70) % 360 * 16)
                    p.setPen(QPen(_q(col, 160), 2.0))
                    for k in range(0, 360, 60):
                        p.drawArc(QRectF(rcx - rr, rcy - rr, 2 * rr, 2 * rr), k * 16 + spin, 30 * 16)

                    # Floating AR Dossier Callout beside face
                    card_w, card_h = 270.0, 118.0
                    cx_card = bx + bw + 24.0
                    if cx_card + card_w > dst.right() - 8:
                        cx_card = max(dst.left() + 8, bx - card_w - 24.0)
                    cy_card = max(dst.top() + 10, min(dst.bottom() - card_h - 10, by))
                    p.setPen(QPen(_q(col, 210), 1.8))
                    p.drawLine(QPointF(bx + bw if cx_card > bx else bx, by + 26),
                               QPointF(cx_card if cx_card > bx else cx_card + card_w, cy_card + 22))
                    p.setBrush(_q(BG, 220))
                    p.drawRoundedRect(QRectF(cx_card, cy_card, card_w, card_h), 6, 6)
                    self.text(p, cx_card + 12, cy_card + 10, f["name"].upper(), self.font("display", 18), col, glow=True)
                    self.text(p, cx_card + 12, cy_card + 36, f"CODENAME: {f['codename']}", self.font("mono", 12), TEXT)
                    self.text(p, cx_card + 12, cy_card + 56, f"CLEARANCE: {f['clearance']}", self.font("mono", 12), self.acc)
                    conf = int(f["sim"] * 100)
                    self.text(p, cx_card + 12, cy_card + 76,
                              f"{'MATCH CONFIDENCE' if f['known'] else 'FACE SCORE'}: {conf}%",
                              self.font("mono", 12), DIM)
                    self.text(p, cx_card + 12, cy_card + 95, f["note"][:32], self.font("mono", 11), TEXT)

                # Enrollment progress bar overlay
                if enrolling:
                    er = QRectF(dst.center().x() - 200, dst.bottom() - 62, 400, 38)
                    p.setPen(QPen(_q(self.acc, 230), 2.0))
                    p.setBrush(_q(BG, 230))
                    p.drawRoundedRect(er, 6, 6)
                    p.fillRect(QRectF(er.left() + 4, er.top() + 4, (er.width() - 8) * enr_prog, er.height() - 8),
                               _q((80, 255, 140), 160))
                    self.text(p, er.center().x(), er.center().y(), f"{enr_stat} ({int(enr_prog * 100)}%)",
                              self.font("display", 15), TEXT, align="c", valign="mid")

                self.text(p, dst.left() + 14, dst.top() + 12,
                          f"E.D.I.T.H. OPTICAL FEED  ·  {fps:.0f} FPS  ·  TARGETS: {len(faces)}",
                          self.font("mono", 14), self.acc)
            else:
                msg = cam_err or ("INITIALIZING E.D.I.T.H. OPTICS..." if _CAM.running() else "CAMERA STANDBY")
                self.text(p, inner.center().x(), inner.center().y(), msg, self.font("display", 32),
                          HOT if cam_err else self.acc, align="c", valign="mid", glow=True)

            # Right Dossier & Profiles Column
            rx, rw = 1090.0, 450.0
            c1 = QRectF(rx, 212, rw, 210)
            self.panel(p, c1, 0.12)
            self.text(p, rx + 20, 230, "E.D.I.T.H. NEURAL CONTROL", self.font("display", 18), self.acc)
            if enr_stat:
                self.text(p, rx + 20, 260, enr_stat[:36], self.font("mono", 13), (80, 255, 140))

            ebtns = [
                ("edith:cam", "STOP OPTICS" if _CAM.running() else "START OPTICS", _CAM.running()),
                ("edith:quick_enroll", "3s QUICK ENROLL", enrolling),
                ("edith:announce", "VOICE ANNOUNCE: ON" if _CAM.announce_enabled else "VOICE ANNOUNCE: OFF",
                 _CAM.announce_enabled),
            ]
            ey = 290.0
            for k, lbl, act in ebtns:
                r = QRectF(rx + 18, ey, rw - 36, 38.0)
                ov = self.hit(r, k)
                self.panel(p, r, 0.30 if act else (0.18 if ov else 0.08), active=(act or ov))
                self.text(p, r.center().x(), r.center().y(), lbl, self.font("mono", 14),
                          TEXT if (act or ov) else DIM, align="c", valign="mid")
                ey += 44.0

            # Enrolled Friends Database
            c2 = QRectF(rx, 442, rw, 500)
            self.panel(p, c2, 0.10)
            profs = _load_profiles()
            self.text(p, rx + 20, 462, f"BIOMETRIC DATABASE ({len(profs)})", self.font("display", 17), TEXT)
            if not profs:
                self.text(p, rx + 20, 506, "No friends enrolled yet.", self.font("mono", 14), DIM)
                self.text(p, rx + 20, 536, "Say to JARVIS:", self.font("mono", 14), self.acc)
                self.text(p, rx + 20, 566, "\"E.D.I.T.H. mein Divyansh ko enroll karo\"", self.font("mono", 13), TEXT)
                self.text(p, rx + 20, 594, "or press 3s QUICK ENROLL above.", self.font("mono", 13), DIM)
            else:
                py = 502.0
                for prof in profs[:7]:
                    row_r = QRectF(rx + 16, py, rw - 32, 54.0)
                    self.panel(p, row_r, 0.10)
                    self.text(p, row_r.left() + 12, row_r.top() + 8,
                              f"{prof['name'].upper()}  [{prof['codename']}]", self.font("display", 15), TEXT)
                    self.text(p, row_r.left() + 12, row_r.top() + 30,
                              f"{prof['clearance']}  ·  {prof['note'][:24]}", self.font("mono", 11), DIM)
                    del_r = QRectF(row_r.right() - 42, row_r.top() + 10, 32, 32)
                    ov_d = self.hit(del_r, f"edith:del:{prof['name']}")
                    self.panel(p, del_r, 0.30 if ov_d else 0.10, active=ov_d)
                    self.text(p, del_r.center().x(), del_r.center().y(), "×", self.font("display", 18),
                              HOT if ov_d else DIM, align="c", valign="mid")
                    py += 60.0

        # ═════════════════════════════════════════════════════════════════════
        # MODULE 3: 3D HOLOGRAPHIC DIGITAL TWIN
        # ═════════════════════════════════════════════════════════════════════

        def _draw_twin(self, p: QPainter, now: float, tel: dict[str, Any]) -> None:
            stage = QRectF(64, 212, 1020, 730)
            self.panel(p, stage, 0.09)
            cx, cy = stage.center().x(), stage.center().y()

            if self._head_verts is None:
                self._ensure_head_mesh()
                self.text(p, cx, cy, "LOADING 468-VERTEX HOLOGRAM MESH...",
                          self.font("display", 26), self.acc, align="c", valign="mid", glow=True)
                return

            # Pick style palette
            if self.twin_style == "mark85":
                c_near, c_far = (255, 204, 68), (150, 95, 20)
            elif self.twin_style == "terminator":
                c_near, c_far = (255, 58, 74), (130, 22, 32)
            elif self.twin_style == "glitch":
                c_near, c_far = (0, 240, 255), (255, 48, 170)
            else:
                c_near, c_far = self.acc, _mix(BG, self.acc, 0.45)

            # Live webcam head mirroring when active
            if self.twin_cam_mirror and _CAM.running():
                with _CAM.lock:
                    hy, hp = _CAM.head_yaw, _CAM.head_pitch
                yaw = hy * 2.4
                pitch = -hp * 1.8
            else:
                yaw, pitch = self.yaw, self.pitch * 0.55

            sc = 285.0
            xs, ys, zs = self._proj3d(self._head_verts, cx, cy, sc, yaw, pitch)
            edges = self._head_edges

            # Depth split for crisp near/far holographic glow (batched QLineF draw!)
            z_mid = (zs[edges[:, 0]] + zs[edges[:, 1]]) * 0.5
            med_z = float(np.median(z_mid))
            near_mask = z_mid <= med_z

            def _lines_for(mask, dx_off: float = 0.0):
                e_sub = edges[mask]
                x0 = xs[e_sub[:, 0]] + dx_off
                y0 = ys[e_sub[:, 0]]
                x1 = xs[e_sub[:, 1]] + dx_off
                y1 = ys[e_sub[:, 1]]
                return [QLineF(float(a), float(b), float(c), float(d)) for a, b, c, d in zip(x0, y0, x1, y1)]

            if self.twin_style == "glitch":
                shift = 9.0 * math.sin(now * 24.0) if (math.sin(now * 9.0) > 0.35) else 2.5
                p.setPen(QPen(_q((255, 40, 150), 130), 1.3))
                p.drawLines(_lines_for(near_mask, dx_off=-shift))
                p.setPen(QPen(_q((0, 245, 255), 210), 1.5))
                p.drawLines(_lines_for(near_mask, dx_off=shift))
            else:
                p.setPen(QPen(_q(c_far, 85), 1.0))
                p.drawLines(_lines_for(~near_mask))
                p.setPen(QPen(_q(c_near, 210), 1.45))
                p.drawLines(_lines_for(near_mask))

            # Orbital hologram halo rings around head
            for r_off, sp in ((295.0, 0.7), (325.0, -0.45)):
                ang0 = int((now * 45 * sp) % 360 * 16)
                p.setPen(QPen(_q(c_near, 95), 1.6))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawArc(QRectF(cx - r_off, cy - r_off, 2 * r_off, 2 * r_off), ang0, 120 * 16)
                p.drawArc(QRectF(cx - r_off, cy - r_off, 2 * r_off, 2 * r_off), ang0 + 180 * 16, 95 * 16)

            # Vertical holographic scan beam
            band_y = stage.top() + 30 + (stage.height() - 60) * ((now * 0.28) % 1.0)
            g = QLinearGradient(0, band_y - 36, 0, band_y + 6)
            g.setColorAt(0.0, _q(c_near, 0))
            g.setColorAt(1.0, _q(c_near, 90))
            p.fillRect(QRectF(stage.left() + 20, band_y - 36, stage.width() - 40, 42), QBrush(g))

            self.text(p, stage.left() + 24, stage.top() + 20,
                      f"DIGITAL TWIN  ·  {len(self._head_verts)} VERTICES  ·  STYLE: {self.twin_style.upper()}",
                      self.font("mono", 14), c_near)
            self.text(p, stage.left() + 24, stage.bottom() - 32,
                      "DRAG TO ORBIT  ·  TOGGLE CAM MIRROR TO SYNC WITH YOUR LIVE HEAD MOVEMENT",
                      self.font("mono", 13), DIM)

            # Right Control Column
            rx, rw = 1112.0, 428.0
            c1 = QRectF(rx, 212, rw, 356)
            self.panel(p, c1, 0.12)
            self.text(p, rx + 20, 232, "HOLOGRAM RENDER STYLE", self.font("display", 18), self.acc)
            sy = 274.0
            for st_key, st_lbl in (
                ("hologram", "JARVIS HOLOGRAM CYAN"),
                ("mark85", "MARK-85 GOLD ARMOR"),
                ("terminator", "TERMINATOR T-800 RED"),
                ("glitch", "CYBER GLITCH CHROMATIC"),
            ):
                r = QRectF(rx + 18, sy, rw - 36, 56.0)
                act = (self.twin_style == st_key)
                ov = self.hit(r, f"twin:style:{st_key}")
                self.panel(p, r, 0.34 if act else (0.18 if ov else 0.08), active=(act or ov))
                self.text(p, r.center().x(), r.center().y(), st_lbl, self.font("display", 16),
                          TEXT if (act or ov) else DIM, align="c", valign="mid", glow=act)
                sy += 68.0

            # Tracking toggles
            c2 = QRectF(rx, 592, rw, 350)
            self.panel(p, c2, 0.10)
            self.text(p, rx + 20, 612, "MOTION & BIOMETRICS", self.font("display", 18), TEXT)
            for idx, (k, lbl, act) in enumerate((
                ("twin:mirror", "LIVE CAM MIRROR: ON" if self.twin_cam_mirror else "LIVE CAM MIRROR: OFF",
                 self.twin_cam_mirror),
                ("twin:spin", "AUTO-ORBIT: ON" if self.twin_autospin else "AUTO-ORBIT: OFF", self.twin_autospin),
            )):
                r = QRectF(rx + 18, 658 + idx * 72, rw - 36, 56.0)
                ov = self.hit(r, k)
                self.panel(p, r, 0.34 if act else (0.18 if ov else 0.08), active=(act or ov))
                self.text(p, r.center().x(), r.center().y(), lbl, self.font("mono", 15),
                          self.acc if act else (TEXT if ov else DIM), align="c", valign="mid")
            self.text(p, rx + 20, 822, f"YAW: {math.degrees(yaw):+.1f}°   PITCH: {math.degrees(pitch):+.1f}°",
                      self.font("mono", 14), DIM)
            self.text(p, rx + 20, 854, "Source: core/face_model.obj (468 pts)", self.font("mono", 13), DIM)

        # ═════════════════════════════════════════════════════════════════════
        # MODULE 4: GLOBAL WAR-ROOM & HOUSE PARTY PROTOCOL
        # ═════════════════════════════════════════════════════════════════════

        def _draw_warroom(self, p: QPainter, now: float, tel: dict[str, Any]) -> None:
            stage = QRectF(64, 212, 990, 730)
            self.panel(p, stage, 0.09)
            cx, cy = stage.center().x(), stage.center().y()
            sc = 285.0
            col = HOT if self.house_party else self.acc

            # Atmospheric globe halo
            rg = QRadialGradient(QPointF(cx, cy), sc * 1.18)
            rg.setColorAt(0.0, _q(col, 45))
            rg.setColorAt(0.75, _q(col, 24))
            rg.setColorAt(1.0, _q(BG, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(rg))
            p.drawEllipse(QPointF(cx, cy), sc * 1.18, sc * 1.18)

            # Globe outer horizon ring
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(_q(col, 160), 2.0))
            p.drawEllipse(QPointF(cx, cy), sc * 0.99, sc * 0.99)

            # Latitude wireframe rings
            for lat_deg in (-60, -30, 0, 30, 60):
                lr = math.radians(lat_deg)
                r_lat = math.cos(lr)
                y_lat = math.sin(lr)
                ring_pts = np.column_stack([
                    self._circle_xy[:, 0] * r_lat,
                    np.full(len(self._circle_xy), y_lat, dtype=np.float32),
                    self._circle_xy[:, 1] * r_lat,
                ])
                xs, ys, zs = self._proj3d(ring_pts, cx, cy, sc, self.yaw * 0.65, self.pitch * 0.5)
                for i in range(len(xs)):
                    j = (i + 1) % len(xs)
                    if zs[i] < 0.25:
                        p.setPen(QPen(_q(col, 85 if lat_deg == 0 else 45), 1.3 if lat_deg == 0 else 1.0))
                        p.drawLine(QPointF(float(xs[i]), float(ys[i])), QPointF(float(xs[j]), float(ys[j])))

            # 3D Landmass point cloud (depth-culled)
            xs, ys, zs = self._proj3d(self._earth_pts, cx, cy, sc, self.yaw * 0.65, self.pitch * 0.5)
            p.setPen(Qt.PenStyle.NoPen)
            for x, y, z in zip(xs, ys, zs):
                if z < 0.15:
                    a = int(max(50, min(230, (0.3 - float(z)) * 260)))
                    p.setBrush(_q(col, a))
                    p.drawEllipse(QPointF(float(x), float(y)), 2.2, 2.2)

            # Global Tech Hub Nodes + Orbital Laser Arcs
            hub_3d = []
            for _nm, lat, lon in self._hubs:
                la, lo = math.radians(lat), math.radians(lon)
                hub_3d.append([math.cos(la) * math.cos(lo), math.sin(la), math.cos(la) * math.sin(lo)])
            hxs, hys, hzs = self._proj3d(np.asarray(hub_3d, dtype=np.float32), cx, cy, sc,
                                         self.yaw * 0.65, self.pitch * 0.5)
            for i, (hname, _la, _lo) in enumerate(self._hubs):
                if hzs[i] < 0.18:
                    hx, hy = float(hxs[i]), float(hys[i])
                    p.setBrush(_q(WARN if self.house_party else TEXT, 240))
                    p.setPen(Qt.PenStyle.NoPen)
                    p.drawEllipse(QPointF(hx, hy), 4.5, 4.5)
                    self.text(p, hx + 8, hy - 8, hname, self.font("mono", 11), TEXT)

            # Animated orbital laser arcs between hubs
            for a_i, b_i in ((0, 2), (0, 3), (0, 4), (2, 6), (3, 5)):
                if hzs[a_i] < 0.25 and hzs[b_i] < 0.25:
                    pa = QPointF(float(hxs[a_i]), float(hys[a_i]))
                    pb = QPointF(float(hxs[b_i]), float(hys[b_i]))
                    ctrl = QPointF((pa.x() + pb.x()) * 0.5, (pa.y() + pb.y()) * 0.5 - 75.0)
                    path = QPainterPath(pa)
                    path.quadTo(ctrl, pb)
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.setPen(QPen(_q(WARN if self.house_party else col, 150), 1.8, Qt.PenStyle.DashLine))
                    p.drawPath(path)

            # House Party Protocol: 12 Iron Legion Units Orbiting + Alert Banner
            if self.house_party:
                elapsed = now - self.house_party_t
                for u in range(12):
                    ua = elapsed * (1.2 + (u % 3) * 0.35) + u * (2.0 * math.pi / 12.0)
                    ur = sc * (1.06 + 0.12 * math.sin(elapsed * 2.5 + u))
                    ux = cx + math.cos(ua) * ur
                    uy = cy + math.sin(ua) * ur * 0.62
                    p.setPen(QPen(_q(HOT, 230), 2.0))
                    p.setBrush(_q(WARN, 210))
                    p.drawEllipse(QPointF(ux, uy), 4.2, 4.2)
                    self.text(p, ux + 7, uy - 7, f"MK-{42 + u}", self.font("mono", 10), WARN)

                pulse = 0.5 + 0.5 * math.sin(now * 6.0)
                self.text(p, cx, stage.top() + 34, "⚠  HOUSE PARTY PROTOCOL ACTIVE — IRON LEGION DEPLOYED  ⚠",
                          self.font("display", 22), _mix(HOT, WARN, pulse), align="c", glow=True)
            else:
                self.text(p, stage.left() + 22, stage.top() + 20,
                          "GLOBAL STARK SATELLITE NETWORK  ·  ORBITAL TELEMETRY", self.font("mono", 14), col)

            # Right Column: Real System Telemetry + Top Processes + Protocol Button
            rx, rw = 1080.0, 460.0
            c1 = QRectF(rx, 212, rw, 178)
            self.panel(p, c1, 0.12)
            self.ring(p, rx + 82, 300, 56, tel["cpu"], "CPU", f"{tel['cpu']:.0f}%")
            self.ring(p, rx + 230, 300, 56, tel["ram"], "RAM", f"{tel['ram']:.0f}%")
            self.ring(p, rx + 378, 300, 56, tel["disk"], "DISK", f"{tel['disk']:.0f}%")

            # Live Network Sparkline
            c2 = QRectF(rx, 408, rw, 140)
            self.panel(p, c2, 0.12)
            self.text(p, rx + 18, 422,
                      f"NET TRAFFIC  ·  ↓ {tel['net_down_kb']:.1f} KB/s   ↑ {tel['net_up_kb']:.1f} KB/s",
                      self.font("mono", 13), col)
            hist = tel["net_hist"]
            vmax = max(10.0, max(hist))
            poly = QPolygonF()
            for i, v in enumerate(hist):
                nx = rx + 18 + (rw - 36) * i / max(1, len(hist) - 1)
                ny = 532.0 - (v / vmax) * 76.0
                poly.append(QPointF(nx, ny))
            p.setPen(QPen(_q(col, 220), 2.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPolyline(poly)

            # Top Live Running Processes
            c3 = QRectF(rx, 566, rw, 272)
            self.panel(p, c3, 0.10)
            self.text(p, rx + 18, 582, "ACTIVE SYSTEM PROCESSES (RAM)", self.font("mono", 14), DIM)
            py = 616.0
            for mp, pname in tel["top_procs"][:6]:
                self.text(p, rx + 18, py, pname[:26], self.font("mono", 14), TEXT)
                self.text(p, rx + rw - 18, py, f"{mp:.1f}%", self.font("mono", 14), col, align="r")
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(_q(_mix(BG, col, 0.25)))
                p.drawRect(QRectF(rx + 18, py + 22, rw - 36, 4))
                p.setBrush(_q(col))
                p.drawRect(QRectF(rx + 18, py + 22, (rw - 36) * min(1.0, mp / 35.0), 4))
                py += 35.0

            # House Party Protocol Big Button
            hp_r = QRectF(rx, 858, rw, 84)
            ov = self.hit(hp_r, "warroom:houseparty")
            self.panel(p, hp_r, 0.40 if self.house_party else (0.24 if ov else 0.12), active=(self.house_party or ov))
            self.text(p, hp_r.center().x(), hp_r.center().y(),
                      "STAND DOWN — NORMAL OPS" if self.house_party else "INITIATE HOUSE PARTY PROTOCOL",
                      self.font("display", 20), HOT if (not self.house_party or ov) else TEXT,
                      align="c", valign="mid", glow=True)

        # ═════════════════════════════════════════════════════════════════════
        # MODULE 5: LIVE SOUND-REACTIVE CYBER CORE (64-BAND FFT)
        # ═════════════════════════════════════════════════════════════════════

        def _draw_audio(self, p: QPainter, now: float, tel: dict[str, Any]) -> None:
            stage = QRectF(64, 212, 1476, 730)
            self.panel(p, stage, 0.09)
            cx, cy = stage.center().x(), stage.center().y() - 32.0

            bins, wv, lvl, peak_hz, src = _AUDIO_VIS.snapshot(now, tel["cpu"])

            # Spawn expanding shockwaves on strong audio beats
            if lvl > 0.42 and (now - self._last_shock_t) > 0.32:
                self._last_shock_t = now
                self._shocks.append({"t": now, "power": lvl})
            self._shocks = [s for s in self._shocks if (now - s["t"]) < 1.1]

            for sh in self._shocks:
                k = (now - sh["t"]) / 1.1
                rad = 110.0 + k * 280.0
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(_q(self.acc, int(200 * (1.0 - k))), 2.5))
                p.drawEllipse(QPointF(cx, cy), rad, rad)

            # Central glowing beat-reactive core
            core_r = 96.0 + lvl * 42.0
            rg = QRadialGradient(QPointF(cx, cy), core_r * 1.4)
            rg.setColorAt(0.0, _q(TEXT, int(110 + 120 * lvl)))
            rg.setColorAt(0.45, _q(self.acc, int(90 + 110 * lvl)))
            rg.setColorAt(1.0, _q(BG, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(rg))
            p.drawEllipse(QPointF(cx, cy), core_r * 1.4, core_r * 1.4)

            p.setBrush(_q(BG, 225))
            p.setPen(QPen(_q(self.acc, 230), 2.6))
            p.drawEllipse(QPointF(cx, cy), core_r * 0.72, core_r * 0.72)

            # 64-band circular neon spectrum rays
            base_r = core_r * 0.85
            for i, val in enumerate(bins):
                ang = (i / 64.0) * 2.0 * math.pi - math.pi / 2.0 + now * 0.18
                bar_len = 16.0 + val * 185.0
                x1, y1 = cx + math.cos(ang) * base_r, cy + math.sin(ang) * base_r
                x2, y2 = cx + math.cos(ang) * (base_r + bar_len), cy + math.sin(ang) * (base_r + bar_len)
                col = HOT if val > 0.78 else (WARN if val > 0.52 else self.acc)
                p.setPen(QPen(_q(col, 235), 4.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(x1, y1), QPointF(x2, y2))

            self.text(p, cx, cy - 12, f"{int(lvl * 100)}%", self.font("display", 38), TEXT, align="c", valign="mid", glow=True)
            self.text(p, cx, cy + 26, f"{peak_hz} Hz", self.font("mono", 15), self.acc, align="c", valign="mid")

            # Bottom twin oscilloscope waveform
            wy = stage.bottom() - 88.0
            wx0, ww = stage.left() + 48.0, stage.width() - 96.0
            poly = QPolygonF()
            for i, v in enumerate(wv):
                px = wx0 + ww * i / max(1, len(wv) - 1)
                py = wy - max(-1.0, min(1.0, v * 3.2)) * 46.0
                poly.append(QPointF(px, py))
            p.setPen(QPen(_q(self.acc, 215), 2.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPolyline(poly)

            # Top-left source readout + top-right MIC toggle button
            self.text(p, stage.left() + 24, stage.top() + 22,
                      f"AUDIO SPECTRUM ENGINE  ·  SOURCE: {src}", self.font("mono", 15), self.acc)
            mr = QRectF(stage.right() - 210, stage.top() + 14, 190, 40)
            ov = self.hit(mr, "audio:mic")
            self.panel(p, mr, 0.32 if self.audio_mic_on else (0.18 if ov else 0.08), active=self.audio_mic_on)
            self.text(p, mr.center().x(), mr.center().y(),
                      "MIC INPUT: ON" if self.audio_mic_on else "MIC INPUT: OFF",
                      self.font("mono", 14), TEXT if (self.audio_mic_on or ov) else DIM, align="c", valign="mid")

    _BOARD_CLS = OmegaDeckBoard
    return _BOARD_CLS


# ── Thread-Safe Open / Control Helpers ───────────────────────────────────────

def _open_deck(player, setup_fn=None) -> bool:
    from plugins import _live_panels_core as lb
    cls = _get_board_class()

    def _init(b):
        b.player = player
        if setup_fn is not None:
            setup_fn(b)

    return bool(lb._gui(lambda: lb._open(player, "omega_deck", cls, _init), timeout=8.0))


def _close_deck() -> bool:
    from plugins import _live_panels_core as lb

    def _do():
        b = lb._boards.get("omega_deck")
        if b is not None:
            b.close_view()
            return True
        return False

    return bool(lb._gui(_do, timeout=4.0))


# ── Main Plugin Entry Point ──────────────────────────────────────────────────

def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "open").lower().strip()
        tab = str(params.get("tab") or "").lower().strip()
        theme = str(params.get("theme") or "").lower().strip()
        style = str(params.get("style") or "").lower().strip()
        name = str(params.get("name") or "").strip()
        codename = str(params.get("codename") or "").strip()
        clearance = str(params.get("clearance") or "").strip()
        note = str(params.get("note") or "").strip()

        # Profile management works even without GUI (player=None)
        if action == "list_profiles":
            profs = _load_profiles()
            if not profs:
                return "No biometric profiles are saved in E.D.I.T.H. yet."
            lines = [f"• {p['name']} [{p['codename']}] — {p['clearance']}: {p['note']}" for p in profs]
            if player is not None and callable(getattr(player, "show_content", None)):
                player.show_content("E.D.I.T.H. PROFILES", "\n".join(lines))
            return f"{len(profs)} E.D.I.T.H. profile(s) stored: " + ", ".join(p["name"] for p in profs) + "."

        if action == "delete_profile":
            if not name:
                return "Tell me whose E.D.I.T.H. profile to delete."
            profs = _load_profiles()
            kept = [p for p in profs if p.get("name", "").lower() != name.lower()]
            if len(kept) == len(profs):
                return f"No E.D.I.T.H. profile named '{name}' was found."
            _save_profiles(kept)
            _CAM.reload_profiles()
            return f"Deleted {name} from the E.D.I.T.H. biometric database."

        if player is None:
            return "Omega Command Deck requires the desktop HUD to display its live 3D panels."

        if action == "close":
            return "Omega Command Deck closed." if _close_deck() else "Omega Command Deck is already closed."

        if action in ("house_party", "red_alert"):
            ok = _open_deck(player, lambda b: b.trigger_house_party(True))
            return "House Party Protocol initiated. Omega War-Room is live on Red Alert." if ok else "Could not open Omega Deck."

        if action == "normal_ops":
            ok = _open_deck(player, lambda b: b.trigger_house_party(False))
            return "Standing down to normal operations." if ok else "Could not update Omega Deck."

        if action == "explode":
            ok = _open_deck(player, lambda b: (b.set_tab("reactor"), setattr(b, "exploded", True), _SFX.play("explode")))
            return "Disassembling the 3D Arc Reactor into exploded holographic layers." if ok else "Could not open Arc Reactor."

        if action == "assemble":
            ok = _open_deck(player, lambda b: (b.set_tab("reactor"), setattr(b, "exploded", False), _SFX.play("assemble")))
            return "Reassembling the 3D Arc Reactor core." if ok else "Could not update Arc Reactor."

        if action == "overdrive":
            ok = _open_deck(player, lambda b: (b.set_tab("reactor"), setattr(b, "overdrive", True), _SFX.play("powerup")))
            return "Arc Reactor overdrive engaged at 100 percent." if ok else "Could not engage overdrive."

        if action == "edith_scan":
            ok = _open_deck(player, lambda b: b.set_tab("edith"))
            return "E.D.I.T.H. biometric scanner is live. Point the camera at a face to run identity lock." if ok else "Could not open E.D.I.T.H."

        if action == "enroll":
            if not name:
                return "Tell me the person's name to enroll in E.D.I.T.H."
            def _setup(b):
                b.set_tab("edith")
                _CAM.request_enroll(name, codename=codename, clearance=clearance, note=note)
            ok = _open_deck(player, _setup)
            return (
                f"E.D.I.T.H. biometric enrollment started for {name}. Have them look at the camera for three seconds."
                if ok else "Could not open E.D.I.T.H. for enrollment."
            )

        if action == "twin_style":
            st = style if style in _TWIN_STYLES else "hologram"
            ok = _open_deck(player, lambda b: (b.set_tab("twin"), setattr(b, "twin_style", st)))
            return f"3D Holographic Digital Twin switched to {st} mode." if ok else "Could not open Digital Twin."

        if action == "theme":
            th = theme if theme in _THEMES else "cyan"
            ok = _open_deck(player, lambda b: b.set_theme(th))
            return f"Omega Command Deck theme set to {th}." if ok else "Could not change theme."

        # Default: open / switch tab
        def _open_setup(b):
            if theme in _THEMES:
                b.set_theme(theme)
            if tab in dict(_TABS):
                b.set_tab(tab)
            if style in _TWIN_STYLES:
                b.twin_style = style

        ok = _open_deck(player, _open_setup)
        if not ok:
            return "Omega Command Deck could not open on the HUD right now."
        target_lbl = tab or "reactor"
        return f"Maheshwar Omega Command Deck is online ({target_lbl} module). All 5 Stark systems are ready."
    except Exception as exc:
        return f"Omega Deck encountered an error: {exc}"