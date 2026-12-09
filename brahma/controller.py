from __future__ import annotations
import time
from brahma.core.config import NeuralAirConfig
from brahma.fusion.pointer_fsm import NeuralPointerFSM, PointerOutput
from brahma.io.inject import WinInputInjector
from brahma.fusion.ui_magnet import UIAutomationMagnet
from brahma.hud.radial_menu import StarkRadialSelector

class BrahmaNeuralController:
    """High-level runtime connecting NeuralPointerFSM, SendInput, Undo Stack & Stark Reticle."""

    def __init__(self, use_reticle: bool = True, dry_run: bool = False):
        self.cfg = NeuralAirConfig.load()
        self.injector = WinInputInjector(dry_run=dry_run)
        self.magnet = UIAutomationMagnet(radius_px=getattr(self.cfg, "magnet_radius_px", 42.0), strength=getattr(self.cfg, "magnet_strength", 0.28))
        self.radial = StarkRadialSelector()
        self.fsm = NeuralPointerFSM(self.cfg, self.injector.screen_w, self.injector.screen_h)
        self._had_hand = False
        self.reticle = None
        if use_reticle:
            try:
                from brahma.hud.reticle import StarkCursorReticle
                self.reticle = StarkCursorReticle()
            except Exception as exc:
                print(f"[JARVIS] Reticle unavailable: {exc}")

    def sync_to_os_cursor(self) -> None:
        self.fsm.sync_cursor(*self.injector.get_cursor_pos())

    def set_invert_x(self, val: bool) -> None:
        self.cfg.invert_x = bool(val)

    def toggle_pointer_mode(self) -> str:
        self.cfg.pointer_mode = "absolute" if self.cfg.pointer_mode == "relative" else "relative"
        self.cfg.save()
        self.sync_to_os_cursor()
        return self.cfg.pointer_mode

    def apply_magnetic_snap(self, x: float, y: float, now: float | None = None) -> tuple[float, float, bool]:
        return self.magnet.snap(x, y, now=now, enabled=bool(getattr(self.cfg, "magnet_enabled", True)))

    def undo_last(self) -> str:
        return self.injector.undo_last()

    def open_radial_menu(self, x: float | None = None, y: float | None = None) -> None:
        if x is None or y is None:
            x, y = self.injector.get_cursor_pos()
        self.radial.open_at(x, y)

    def close_radial_menu(self) -> None:
        self.radial.close()

    def step_air_pointer(self, x: float, y: float, magnetic: bool = True, radial_active: bool = False) -> tuple[float, float, str | None]:
        tx, ty = float(x), float(y)
        if magnetic and hasattr(self, 'magnet') and self.magnet is not None:
            for fn_name in ('apply_magnetic_snap', 'snap', 'apply_snap', 'snap_point', 'resolve'):
                fn = getattr(self.magnet, fn_name, None)
                if callable(fn):
                    res = fn(tx, ty)
                    if isinstance(res, (tuple, list)) and len(res) >= 2:
                        tx, ty = float(res[0]), float(res[1])
                    break
        hovered = None
        if radial_active and hasattr(self, 'radial') and self.radial is not None:
            for r_name in ('resolve_direction', 'update_hover', 'resolve'):
                r_fn = getattr(self.radial, r_name, None)
                if callable(r_fn):
                    hovered = r_fn(tx, ty)
                    break
        return tx, ty, hovered

    def trigger_radial_action(self, direction: str | None) -> dict | None:
        if not direction or not hasattr(self, 'radial') or self.radial is None:
            return None
        action = self.radial.actions.get(direction) if hasattr(self.radial, 'actions') else None
        if not action:
            return {'direction': direction, 'executed': False}
        hotkey = action.get('hotkey') if isinstance(action, dict) else getattr(action, 'hotkey', None)
        label = action.get('label') if isinstance(action, dict) else getattr(action, 'label', direction)
        ran = False
        if hotkey and not getattr(self, 'dry_run', True):
            try:
                import pyautogui
                keys = [k.strip() for k in str(hotkey).split('+') if k.strip()]
                if keys:
                    pyautogui.hotkey(*keys)
                    ran = True
            except Exception:
                ran = False
        return {'direction': direction, 'label': label, 'hotkey': hotkey, 'executed': ran}

    def sync_radial_overlay(self, x: float, y: float, active_dir: str | None = None, show: bool = False) -> None:
        ov = getattr(self, 'radial_overlay', None)
        if ov is None:
            return
        if show and hasattr(ov, 'show_at'):
            ov.show_at(x, y)
        if hasattr(ov, 'update_hover'):
            ov.update_hover(x, y)
        if active_dir is not None and hasattr(ov, 'active_dir'):
            ov.active_dir = active_dir
            if hasattr(ov, 'update'):
                ov.update()

    def shutdown(self) -> None:
        for ev, _ in self.fsm.on_hand_lost():
            if ev == "drag_end":
                self.injector.left_up()
        self._had_hand = False
        if self.reticle is not None:
            self.reticle.hide_reticle()

    def process(self, landmarks, world_landmarks=None, confidence: float = 0.9, away_blocked: bool = False) -> tuple[PointerOutput, str]:
        now = time.perf_counter()
        has_hand = bool(landmarks and len(landmarks) >= 21 and not away_blocked)
        if has_hand and not self._had_hand:
            self.sync_to_os_cursor()
        self._had_hand = has_hand

        out = self.fsm.step(landmarks, now, world_landmarks=world_landmarks, det_confidence=confidence, away_blocked=away_blocked)
        pill = ""
        for ev, data in out.events:
            if ev == "move":
                self.injector.move_abs(data["x"], data["y"])
            elif ev == "left_click":
                self.injector.left_click(data["x"], data["y"])
                pill = "CLICK"
            elif ev == "double_click":
                self.injector.double_click(data["x"], data["y"])
                pill = "DOUBLE CLICK"
            elif ev == "right_click":
                self.injector.right_click(data["x"], data["y"])
                pill = "RIGHT CLICK"
            elif ev == "drag_start":
                self.injector.left_down(data["x"], data["y"])
                pill = "DRAG"
            elif ev == "drag_end":
                self.injector.left_up()
                pill = "DROP"
            elif ev == "dial_start":
                pill = "VOL DIAL"
            elif ev == "dial_step":
                st = int(data["steps"])
                self.injector.volume_step(st)
                pill = f"VOL {'+' if st > 0 else ''}{st}"
            elif ev == "clutch_toggle":
                pill = "PAUSED" if data["paused"] else "ACTIVE"

        if self.reticle is not None:
            if has_hand:
                self.reticle.update_state(out.cursor_x, out.cursor_y, out.state, out.analog_pinch, pill=pill)
            elif pill:
                self.reticle.update_state(out.cursor_x, out.cursor_y, out.state, 0.0, pill=pill)
        return out, pill
