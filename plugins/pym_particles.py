"""
Plugin - Pym Particles (Ant-Man Storage Shrinker & Giant-Man Space Radar).

Strictly inside plugins/ (zero edits to main.py or ui.py).
Non-destructive by design: never deletes original files; saves compressed outputs in Pym_Shrunk/.

Capabilities:
  • giant_radar   : Finds the top largest files eating up SSD space (read-only).
  • shrink_images : Compresses heavy PNG/JPG/BMP images into lightweight WebP/JPEG (60-85% smaller).
  • shrink_folder : Compresses a folder or file into a high-compression Quantum Realm ZIP archive.
  • disk_vitals   : Reports exact free/used GB on system drives.
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import time
from typing import Any
import zipfile

IMAGE_EXTS: set[str] = {".png", ".jpg", ".jpeg", ".bmp", ".tiff"}
SKIP_DIRS: set[str] = {".git", "__pycache__", "node_modules", "venv", ".venv", "$recycle.bin", "pym_shrunk"}

VOICE_CUE = (
    "[Voice Delivery: Speak as Scott Lang (Ant-Man) / Hank Pym — upbeat, witty quantum-tech energy "
    "('Pym Particles engaged!', 'Shrunk it down to the Quantum Realm!'). "
    "Match the user's language (English, Hindi, or Hinglish) concisely.]"
)

PLUGIN: dict[str, Any] = {
    "level": "basic",
    "label": "Pym Particles (Storage Shrinker)",
    "summary": "Giant-Man largest-file radar, non-destructive image shrinker (WebP/JPEG), Quantum ZIP archiver, and SSD disk vitals.",
    "setup": [
        "Save as plugins/pym_particles.py inside plugins/.",
        "Speak naturally: 'Pym Particles, mere PC ki sabse badi files dikhao', 'Pym, disk vitals batao', or 'Pym, Downloads ki images shrink karo'.",
    ],
    "name": "pym_particles",
    "description": (
        "Pym Particles (Ant-Man storage optimizer): scans for the largest space-hogging files "
        "(action='giant_radar'), compresses heavy PNG/JPG images into smaller WebP/JPEG copies without "
        "deleting originals (action='shrink_images'), compresses a folder/file into a ZIP archive "
        "(action='shrink_folder'), or checks SSD free/used space (action='disk_vitals')."
    ),
    "brief": "Largest-file SSD radar, image shrinker, folder ZIP compressor, and disk vitals.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["giant_radar", "shrink_images", "shrink_folder", "disk_vitals"],
                "description": "Pym Particles operation to execute.",
            },
            "target": {
                "type": "STRING",
                "description": "Target folder or file path ('downloads', 'desktop', 'documents', or full path).",
            },
            "quality": {
                "type": "INTEGER",
                "description": "Compression quality 40-95 for shrink_images (default: 78).",
            },
            "limit": {
                "type": "INTEGER",
                "description": "Max files to list in giant_radar (default: 8).",
            },
        },
        "required": ["action"],
    },
}


def _resolve_target(target: str) -> Path:
    t = (target or "downloads").strip()
    low = t.lower()
    if low in ("downloads", "download"):
        return Path.home() / "Downloads"
    if low == "desktop":
        return Path.home() / "Desktop"
    if low == "documents":
        return Path.home() / "Documents"
    return Path(t).expanduser()


def _fmt_bytes(num: int) -> str:
    if num >= 1024 * 1024 * 1024:
        return f"{num / (1024 ** 3):.2f} GB"
    if num >= 1024 * 1024:
        return f"{num / (1024 ** 2):.1f} MB"
    return f"{max(1, num // 1024)} KB"


def _disk_vitals() -> str:
    drives: list[str] = []
    for letter in ("C", "D", "E", "F"):
        root = f"{letter}:\\"
        if os.path.exists(root):
            try:
                usage = shutil.disk_usage(root)
                pct = (usage.used / usage.total) * 100.0 if usage.total else 0.0
                drives.append(
                    f"- Drive {letter}: {_fmt_bytes(usage.free)} FREE / {_fmt_bytes(usage.total)} Total ({pct:.0f}% used)"
                )
            except Exception:
                continue
    if not drives:
        return f"Pym Particles: Disk vitals read nahi ho paye.\n{VOICE_CUE}"
    return "[PYM PARTICLES :: SSD DISK VITALS]\n" + "\n".join(drives) + f"\n{VOICE_CUE}"


def _giant_radar(target: str, limit: int = 8) -> str:
    roots: list[Path] = []
    if target:
        p = _resolve_target(target)
        if not p.is_dir():
            return f"Pym Particles: Folder nahi mila — {p}\n{VOICE_CUE}"
        roots = [p]
    else:
        home = Path.home()
        roots = [d for d in (home / "Downloads", home / "Desktop", home / "Documents") if d.is_dir()]

    found: list[tuple[int, str, str]] = []
    scanned = 0
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIRS]
            for fn in filenames:
                fp = Path(dirpath) / fn
                try:
                    sz = fp.stat().st_size
                    scanned += 1
                    if sz >= 5 * 1024 * 1024:  # >= 5 MB
                        found.append((sz, fn, str(fp)))
                except Exception:
                    continue

    if not found:
        return (
            f"[GIANT-MAN SPACE RADAR]\n"
            f"Scanned {scanned} files: Koi bhi file 5 MB se badi nahi mili. SSD clean hai!\n{VOICE_CUE}"
        )

    found.sort(key=lambda x: x[0], reverse=True)
    top = found[: max(1, min(15, limit))]
    total_top = sum(x[0] for x in top)
    lines = [f"- {_fmt_bytes(sz):>9} | {name} -> {path}" for sz, name, path in top]
    return (
        f"[GIANT-MAN SPACE RADAR :: TOP {len(top)} LARGEST FILES ({_fmt_bytes(total_top)} combined)]\n"
        + "\n".join(lines)
        + f"\n(Read-only scan across {scanned} files.)\n{VOICE_CUE}"
    )


def _shrink_images(target: str, quality: int = 78) -> str:
    try:
        from PIL import Image  # type: ignore
    except ImportError:
        return f"Pym Particles: Image shrinking ke liye Pillow (PIL) install nahi hai.\n{VOICE_CUE}"

    src = _resolve_target(target)
    if not src.exists():
        return f"Pym Particles: Path nahi mila — {src}\n{VOICE_CUE}"

    q = max(40, min(95, int(quality or 78)))
    targets: list[Path] = []
    if src.is_file() and src.suffix.lower() in IMAGE_EXTS:
        targets = [src]
        out_dir = src.parent / "Pym_Shrunk"
    elif src.is_dir():
        targets = [p for p in src.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS][:50]
        out_dir = src / "Pym_Shrunk"
    else:
        return f"Pym Particles: Valid image file ya folder do.\n{VOICE_CUE}"

    if not targets:
        return f"Pym Particles: '{src.name}' mein koi PNG/JPG image nahi mili.\n{VOICE_CUE}"

    out_dir.mkdir(exist_ok=True)
    orig_bytes = 0
    new_bytes = 0
    shrunk_cnt = 0

    for img_path in targets:
        try:
            ob = img_path.stat().st_size
            with Image.open(img_path) as im:
                if im.mode in ("RGBA", "P"):
                    out_path = out_dir / f"{img_path.stem}.webp"
                    im.save(out_path, format="WEBP", quality=q, method=4)
                else:
                    out_path = out_dir / f"{img_path.stem}.webp"
                    im.convert("RGB").save(out_path, format="WEBP", quality=q, method=4)
            nb = out_path.stat().st_size
            orig_bytes += ob
            new_bytes += nb
            shrunk_cnt += 1
        except Exception:
            continue

    saved = max(0, orig_bytes - new_bytes)
    pct = (saved / orig_bytes * 100.0) if orig_bytes else 0.0
    return (
        f"[PYM SHRINK RAY COMPLETE :: {shrunk_cnt} IMAGES]\n"
        f"Before: {_fmt_bytes(orig_bytes)} -> After: {_fmt_bytes(new_bytes)} (Saved {_fmt_bytes(saved)} / {pct:.1f}%)\n"
        f"Saved safely in: {out_dir} (Originals untouched.)\n{VOICE_CUE}"
    )


def _shrink_folder(target: str) -> str:
    src = _resolve_target(target)
    if not src.exists():
        return f"Pym Particles: Path nahi mila — {src}\n{VOICE_CUE}"

    out_dir = src.parent / "Pym_Shrunk"
    out_dir.mkdir(exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    zip_path = out_dir / f"{src.stem}_quantum_{stamp}.zip"

    orig_bytes = 0
    file_cnt = 0
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        if src.is_file():
            orig_bytes = src.stat().st_size
            zf.write(src, arcname=src.name)
            file_cnt = 1
        else:
            for root, dirs, files in os.walk(src):
                dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS]
                for fn in files:
                    fp = Path(root) / fn
                    try:
                        orig_bytes += fp.stat().st_size
                        zf.write(fp, arcname=str(fp.relative_to(src)))
                        file_cnt += 1
                    except Exception:
                        continue

    new_bytes = zip_path.stat().st_size
    saved = max(0, orig_bytes - new_bytes)
    pct = (saved / orig_bytes * 100.0) if orig_bytes else 0.0
    return (
        f"[QUANTUM REALM ARCHIVE COMPLETE]\n"
        f"Compressed {file_cnt} file(s): {_fmt_bytes(orig_bytes)} -> {_fmt_bytes(new_bytes)} (Saved {pct:.1f}%)\n"
        f"Archive: {zip_path}\n{VOICE_CUE}"
    )


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "disk_vitals").strip().lower()
        target = str(p.get("target") or "").strip()
        try:
            quality = int(p.get("quality") or 78)
        except Exception:
            quality = 78
        try:
            limit = int(p.get("limit") or 8)
        except Exception:
            limit = 8

        if action == "disk_vitals":
            return _disk_vitals()
        if action == "giant_radar":
            return _giant_radar(target=target, limit=limit)
        if action == "shrink_images":
            return _shrink_images(target=target or "downloads", quality=quality)
        if action == "shrink_folder":
            return _shrink_folder(target=target or "downloads")

        return f"Pym Particles: Unknown action '{action}'.\n{VOICE_CUE}"
    except Exception as exc:
        return f"Pym Particles error ({type(exc).__name__}): {exc}"