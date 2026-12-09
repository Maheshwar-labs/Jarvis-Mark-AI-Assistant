from __future__ import annotations
from collections import deque
from dataclasses import dataclass
import ctypes, sys, time

IS_WIN = sys.platform == "win32"
INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
ME_MOVE, ME_LDOWN, ME_LUP, ME_RDOWN, ME_RUP, ME_WHEEL, ME_ABS = 0x0001, 0x0002, 0x0004, 0x0008, 0x0010, 0x0800, 0x8000
KE_UP, VK_CTRL, VK_Z, VK_VDOWN, VK_VUP = 0x0002, 0x11, 0x5A, 0xAE, 0xAF

if IS_WIN:
    ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong
    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("mouseData", ctypes.c_ulong), ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("dwExtraInfo", ULONG_PTR)]
    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort), ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("dwExtraInfo", ULONG_PTR)]
    class _IU(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]
    class INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", ctypes.c_ulong), ("u", _IU)]
    _u32 = ctypes.windll.user32

@dataclass(slots=True)
class UndoEntry:
    kind: str
    t: float
    meta: dict

class ActionUndoStack:
    def __init__(self, maxlen: int = 20):
        self._stack: deque[UndoEntry] = deque(maxlen=maxlen)
    def push(self, kind: str, **meta) -> None:
        self._stack.append(UndoEntry(kind, time.monotonic(), meta))
    def pop_recent(self, max_age_s: float = 30.0) -> UndoEntry | None:
        now = time.monotonic()
        while self._stack:
            e = self._stack.pop()
            if (now - e.t) <= max_age_s:
                return e
        return None

class WinInputInjector:
    def __init__(self, dry_run: bool = False):
        self.dry_run = dry_run or (not IS_WIN)
        self.undo = ActionUndoStack()
        self.screen_w, self.screen_h = self._query_screen()

    def _query_screen(self) -> tuple[int, int]:
        if IS_WIN:
            try:
                w, h = int(_u32.GetSystemMetrics(0)), int(_u32.GetSystemMetrics(1))
                if w > 0 and h > 0:
                    return w, h
            except Exception:
                pass
        return 1920, 1080

    def get_cursor_pos(self) -> tuple[float, float]:
        if IS_WIN and not self.dry_run:
            class PT(ctypes.Structure):
                _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
            pt = PT()
            if _u32.GetCursorPos(ctypes.byref(pt)):
                return float(pt.x), float(pt.y)
        return self.screen_w * 0.5, self.screen_h * 0.5

    def _m(self, flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> None:
        if self.dry_run:
            return
        inp = INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(dx=dx, dy=dy, mouseData=data, dwFlags=flags, time=0, dwExtraInfo=0))
        _u32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))

    def _k(self, vk: int, up: bool = False) -> None:
        if self.dry_run:
            return
        inp = INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=KE_UP if up else 0, time=0, dwExtraInfo=0))
        _u32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))

    def move_abs(self, x: float, y: float) -> None:
        nx = max(0, min(65535, int(round(x * 65535.0 / max(1, self.screen_w - 1)))))
        ny = max(0, min(65535, int(round(y * 65535.0 / max(1, self.screen_h - 1)))))
        self._m(ME_MOVE | ME_ABS, dx=nx, dy=ny)

    def left_click(self, x: float | None = None, y: float | None = None) -> None:
        if x is not None and y is not None:
            self.move_abs(x, y)
        self._m(ME_LDOWN); self._m(ME_LUP)
        self.undo.push("click", x=x, y=y)

    def double_click(self, x: float | None = None, y: float | None = None) -> None:
        if x is not None and y is not None:
            self.move_abs(x, y)
        self._m(ME_LDOWN); self._m(ME_LUP); self._m(ME_LDOWN); self._m(ME_LUP)
        self.undo.push("double_click", x=x, y=y)

    def right_click(self, x: float | None = None, y: float | None = None) -> None:
        if x is not None and y is not None:
            self.move_abs(x, y)
        self._m(ME_RDOWN); self._m(ME_RUP)

    def left_down(self, x: float | None = None, y: float | None = None) -> None:
        if x is not None and y is not None:
            self.move_abs(x, y)
        self._m(ME_LDOWN)

    def left_up(self) -> None:
        self._m(ME_LUP)
        self.undo.push("drag")

    def scroll(self, delta: int) -> None:
        self._m(ME_WHEEL, data=ctypes.c_ulong(delta).value)

    def volume_step(self, steps: int) -> None:
        vk = VK_VUP if steps > 0 else VK_VDOWN
        for _ in range(abs(steps)):
            self._k(vk, False); self._k(vk, True)
        self.undo.push("volume", steps=steps)

    def undo_last(self) -> str:
        e = self.undo.pop_recent()
        if e is None:
            return "Nothing recent to undo"
        if e.kind == "volume":
            s = int(e.meta.get("steps", 0))
            if s:
                vk = VK_VDOWN if s > 0 else VK_VUP
                for _ in range(abs(s)):
                    self._k(vk, False); self._k(vk, True)
            return f"Reverted volume ({-s:+d})"
        if e.kind in ("drag", "click", "double_click"):
            self._k(VK_CTRL, False); self._k(VK_Z, False); self._k(VK_Z, True); self._k(VK_CTRL, True)
            return f"Sent Ctrl+Z for {e.kind}"
        return "Undo complete"
