"""
plugins/_gui_verifier.py
Shared Closed-Loop GUI Perceptual Verification & Auto-Retry Driver for Mark 59.
(Prefixed with '_' so plugin_loader.py skips registering it as a standalone tool.)

Implements ClosedLoopVision's closed-loop reflection pattern:
  1. Capture BEFORE screenshot
  2. Execute click/type/scroll action at grounded (x, y)
  3. Capture AFTER screenshot after settle delay
  4. Compute perceptual 64-bit Difference Hash (dHash) + global pixel delta
     + Region-of-Interest (ROI) delta around (x, y) via lazy-loaded PIL & numpy
  5. If UI did not respond (delta below threshold), automatically retry with
     re-grounding or micro-offset coordinate adjustments!
"""
from __future__ import annotations

import io
import time
from typing import Any, Callable


def _lazy_pil_numpy():
    from PIL import Image  # type: ignore
    import numpy as np  # type: ignore
    return Image, np


def compute_dhash(img, hash_size: int = 8) -> int:
    """Compute 64-bit perceptual difference hash (dHash) for fast screen-state comparison."""
    Image, np = _lazy_pil_numpy()
    resample = getattr(Image, "Resampling", Image).LANCZOS
    gray = img.convert("L").resize((hash_size + 1, hash_size), resample)
    arr = np.asarray(gray, dtype=np.int16)
    diff = arr[:, 1:] > arr[:, :-1]
    bits = 0
    for val in diff.flatten():
        bits = (bits << 1) | int(bool(val))
    return bits


def hamming_distance(h1: int, h2: int) -> int:
    return int((h1 ^ h2).bit_count())


def compare_screen_bytes(
    before_png: bytes,
    after_png: bytes,
    click_x: int | None = None,
    click_y: int | None = None,
    roi_radius: int = 90,
    pixel_threshold: int = 12,
) -> dict[str, Any]:
    """
    Compare before/after PNG screenshots using:
      - 64-bit perceptual dHash Hamming distance
      - Global mean pixel change ratio (%)
      - Local ROI pixel change ratio (%) centered at (click_x, click_y)
    """
    Image, np = _lazy_pil_numpy()

    img1 = Image.open(io.BytesIO(before_png)).convert("RGB")
    img2 = Image.open(io.BytesIO(after_png)).convert("RGB")
    if img1.size != img2.size:
        img2 = img2.resize(img1.size)

    dhash1 = compute_dhash(img1)
    dhash2 = compute_dhash(img2)
    dhash_dist = hamming_distance(dhash1, dhash2)

    a1 = np.asarray(img1, dtype=np.int16)
    a2 = np.asarray(img2, dtype=np.int16)
    abs_diff = np.abs(a1 - a2).mean(axis=2)
    global_changed_pct = float(np.mean(abs_diff >= pixel_threshold) * 100.0)

    roi_changed_pct = global_changed_pct
    h, w = abs_diff.shape
    if click_x is not None and click_y is not None and 0 <= click_x < w and 0 <= click_y < h:
        x0 = max(0, int(click_x) - roi_radius)
        x1 = min(w, int(click_x) + roi_radius)
        y0 = max(0, int(click_y) - roi_radius)
        y1 = min(h, int(click_y) + roi_radius)
        roi = abs_diff[y0:y1, x0:x1]
        if roi.size > 0:
            roi_changed_pct = float(np.mean(roi >= pixel_threshold) * 100.0)

    ui_responded = (dhash_dist >= 2) or (global_changed_pct >= 0.35) or (roi_changed_pct >= 1.25)

    return {
        "ui_responded": ui_responded,
        "dhash_distance": dhash_dist,
        "global_changed_pct": round(global_changed_pct, 3),
        "roi_changed_pct": round(roi_changed_pct, 3),
        "screen_size": [w, h],
    }


def execute_with_closed_loop(
    capture_fn: Callable[[], tuple[bytes, int, int]],
    ground_fn: Callable[[str, bytes, int, int], dict[str, Any]],
    exec_fn: Callable[..., dict[str, Any]],
    instruction: str,
    action_override: str = "",
    text_override: str = "",
    dry_run: bool = False,
    max_retries: int = 2,
    settle_sec: float = 0.45,
) -> dict[str, Any]:
    """
    Closed-loop execution engine:
      - Captures BEFORE screenshot
      - Grounds target coordinates
      - Executes action (unless dry_run=True)
      - Captures AFTER screenshot and verifies UI state change
      - If UI did not respond, retries with adjusted micro-offsets + re-grounding
    """
    coord_offsets = [(0, 0), (8, 0), (-8, 0), (0, 8), (0, -8)]
    attempt_logs: list[dict[str, Any]] = []

    before_png, w, h = capture_fn()
    grounded = ground_fn(instruction, before_png, w, h)
    if not grounded.get("ok"):
        return {"ok": False, "status": "failed", "error": f"Grounding failed: {grounded.get('error')}"}

    g = grounded.get("grounding", {})
    act = action_override or g.get("action", "click")
    txt = text_override or g.get("text", "")
    base_x = int(g.get("x", w // 2))
    base_y = int(g.get("y", h // 2))

    if dry_run:
        return {
            "ok": True,
            "status": "done",
            "dry_run": True,
            "action": act,
            "coordinates": [base_x, base_y],
            "screen_size": [w, h],
            "grounding": g,
        }

    total_attempts = 1 + max(0, min(int(max_retries), 4))
    last_diff: dict[str, Any] = {}

    for attempt in range(total_attempts):
        dx, dy = coord_offsets[attempt % len(coord_offsets)]
        tx = max(0, min(w - 1, base_x + dx))
        ty = max(0, min(h - 1, base_y + dy))

        if attempt > 0:
            before_png, w, h = capture_fn()
            re_g = ground_fn(f"{instruction} (retry #{attempt}, previous click did not activate UI)", before_png, w, h)
            if re_g.get("ok") and isinstance(re_g.get("grounding"), dict):
                rg = re_g["grounding"]
                tx = max(0, min(w - 1, int(rg.get("x", base_x)) + dx))
                ty = max(0, min(h - 1, int(rg.get("y", base_y)) + dy))

        exec_res = exec_fn(action=act, x=tx, y=ty, text=txt, dry_run=False)
        time.sleep(max(0.15, settle_sec))
        after_png, _, _ = capture_fn()

        diff = compare_screen_bytes(before_png, after_png, click_x=tx, click_y=ty)
        last_diff = diff
        attempt_logs.append({
            "attempt": attempt + 1,
            "coords": [tx, ty],
            "exec_res": exec_res,
            "diff": diff,
        })

        if diff["ui_responded"]:
            return {
                "ok": True,
                "status": "done",
                "verified": True,
                "action": act,
                "coordinates": [tx, ty],
                "attempts": attempt + 1,
                "verification": diff,
                "history": attempt_logs,
            }

    return {
        "ok": False,
        "status": "unverified",
        "verified": False,
        "action": act,
        "coordinates": [base_x, base_y],
        "attempts": total_attempts,
        "verification": last_diff,
        "note": "Action executed but perceptual screen diff detected no UI state change after retries.",
        "history": attempt_logs,
    }
