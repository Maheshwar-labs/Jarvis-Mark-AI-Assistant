from __future__ import annotations
import ctypes, sys

IS_WIN = sys.platform == "win32"
GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000

CLICK_THROUGH_EXSTYLE = (
    WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST
)

def apply_click_through(widget) -> bool:
    """Apply Win32 extended styles so the HUD never steals focus or intercepts clicks."""
    if not IS_WIN:
        return False
    try:
        hwnd = int(widget.winId())
        u32 = ctypes.windll.user32
        get_fn = getattr(u32, "GetWindowLongPtrW", u32.GetWindowLongW)
        set_fn = getattr(u32, "SetWindowLongPtrW", u32.SetWindowLongW)
        get_fn.argtypes = [ctypes.c_void_p, ctypes.c_int]
        get_fn.restype = ctypes.c_ssize_t
        set_fn.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
        set_fn.restype = ctypes.c_ssize_t
        old = get_fn(ctypes.c_void_p(hwnd), GWL_EXSTYLE)
        set_fn(ctypes.c_void_p(hwnd), GWL_EXSTYLE, old | CLICK_THROUGH_EXSTYLE)
        return True
    except Exception:
        return False
