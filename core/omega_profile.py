"""core/omega_profile.py — Atomic persistent profile for JARVIS OMEGA v17.

Stores learned Clap & Chutki acoustic templates, sensitivity, and rejection
counters in a single JSON file using temp-file + os.replace() for crash safety.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np


class OmegaProfile:
    """Crash-safe persistent profile for OMEGA v17."""

    FEATURE_KEYS = (
        "peak", "crest", "kurtosis", "centroid_khz",
        "flatness", "zcr", "hf_ratio", "attack", "decay_ratio",
    )

    DEFAULTS: dict = {
        "clap_template": None,
        "snap_template": None,
        "trigger_count": 0,
        "bartan_reject_count": 0,
        "typing_reject_count": 0,
        "noise_reject_count": 0,
        "clap_enabled": True,
        "chutki_enabled": True,
        "voice_wake_enabled": True,
        "standby_preload": False,      # OFF by default -> 100% Windows clipboard-safe!
        "voice_threshold": 0.34,
        "voice_gain": 2.2,
        "night_stealth_enabled": True,
        "hud_pill_enabled": True,
        "chime_enabled": True,
        "adaptive_enabled": True,
    }

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.data: dict = dict(self.DEFAULTS)
        self.load()

    def load(self) -> None:
        """Read saved JSON safely, merging onto DEFAULTS."""
        try:
            if self.path.exists():
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    for k in self.DEFAULTS:
                        if k in raw:
                            self.data[k] = raw[k]
        except Exception:
            pass

    def save(self) -> None:
        """Write JSON atomically via temp file replacement."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)
        except Exception:
            pass

    def update_template(self, feats_list: list[dict[str, float]], kind: str) -> None:
        """Update learned clap or chutki template with 80/20 EMA smoothing."""
        if not self.data.get("adaptive_enabled", True) or not feats_list:
            return
        if kind not in ("clap", "snap", "chutki"):
            return
        slot = "snap_template" if kind in ("snap", "chutki") else "clap_template"
        med = {
            k: round(float(np.median([float(f.get(k, 0.0)) for f in feats_list])), 4)
            for k in self.FEATURE_KEYS
        }
        old = self.data.get(slot)
        if isinstance(old, dict):
            self.data[slot] = {
                k: round(0.80 * float(old.get(k, med[k])) + 0.20 * med[k], 4)
                for k in self.FEATURE_KEYS
            }
        else:
            self.data[slot] = med
        self.data["trigger_count"] = int(self.data.get("trigger_count", 0)) + 1
        self.save()

    def bump_reject(self, category: str) -> None:
        """Increment rejection counters in memory (no disk spam)."""
        key = {
            "bartan": "bartan_reject_count",
            "typing": "typing_reject_count",
        }.get(category, "noise_reject_count")
        self.data[key] = int(self.data.get(key, 0)) + 1

    def total_rejected(self) -> int:
        return (
            int(self.data.get("bartan_reject_count", 0))
            + int(self.data.get("typing_reject_count", 0))
            + int(self.data.get("noise_reject_count", 0))
        )

    def reset_templates(self) -> None:
        """Reset learned acoustic templates and counters."""
        self.data["clap_template"] = None
        self.data["snap_template"] = None
        self.data["trigger_count"] = 0
        self.data["bartan_reject_count"] = 0
        self.data["typing_reject_count"] = 0
        self.data["noise_reject_count"] = 0
        self.save()
