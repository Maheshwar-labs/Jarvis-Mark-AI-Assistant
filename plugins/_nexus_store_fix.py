# plugins/_nexus_store_fix.py
from __future__ import annotations

import json
from typing import Any


def _fits_cap(obj: Any, cap_bytes: int) -> bool:
    pretty = json.dumps(obj, indent=2, ensure_ascii=False).encode("utf-8")
    if len(pretty) <= cap_bytes:
        return True
    compact = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return len(compact) <= cap_bytes


def enforce_size_cap(data: Any, cap_bytes: int) -> Any:
    if _fits_cap(data, cap_bytes):
        return data
    if isinstance(data, list):
        trimmed = list(data)
        while trimmed and not _fits_cap(trimmed, cap_bytes):
            trimmed.pop(0)
        return trimmed
    if isinstance(data, dict):
        copy_d = dict(data)
        for key in ("entries", "items", "history", "scenes", "decisions", "records", "cache"):
            val = copy_d.get(key)
            if isinstance(val, list):
                trimmed = list(val)
                while trimmed and not _fits_cap(copy_d, cap_bytes):
                    trimmed.pop(0)
                    copy_d[key] = trimmed
            elif isinstance(val, dict):
                keys = list(val.keys())
                while keys and not _fits_cap(copy_d, cap_bytes):
                    val.pop(keys.pop(0), None)
        return copy_d
    return data


def apply_patch(core_mod) -> None:
    def patched_save_json(stem: str, data: Any) -> bool:
        path = core_mod._nexus_path(stem)
        cap = core_mod._max_bytes()
        payload = enforce_size_cap(data, cap)
        pretty = json.dumps(payload, indent=2, ensure_ascii=False)
        if len(pretty.encode("utf-8")) <= cap:
            text = pretty
        else:
            compact = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
            if len(compact.encode("utf-8")) > cap:
                core_mod.log_event(f"save_json({path.name}) refused: exceeds {cap} byte cap after pruning")
                return False
            text = compact
        with core_mod._FILE_LOCK:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix(".json.tmp")
                tmp.write_text(text, encoding="utf-8")
                tmp.replace(path)
                return True
            except Exception as exc:
                core_mod.log_event(f"save_json({path.name}) error: {type(exc).__name__}")
                return False

    core_mod._enforce_size_cap = enforce_size_cap
    core_mod.save_json = patched_save_json