"""
Plugin - DUM-E Workshop Automator (Stark Lab Robotic Assistant).

Strictly inside plugins/ (zero edits to main.py or ui.py).
Zero extra pip dependencies (100% Python stdlib).

Capabilities:
  • organize         : Auto-sorts Downloads/Desktop into clean categories (supports dry_run).
  • undo_organize    : Reverts the last organize run cleanly using memory/dume_undo_log.json.
  • scaffold_project : Generates starter project folders (python, flask, web, mark59_plugin).
  • backup_plugins   : Creates a timestamped ZIP backup of all Mark 59 plugins.
  • find_duplicates  : Fast size + SHA-256 duplicate file scanner (read-only safe).
  • fire_extinguisher: Classic DUM-E lab cleanup of stray .tmp files in memory/.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import time
from typing import Any
import zipfile

try:
    from core.paths import data_dir as _data_dir
except ImportError:
    _data_dir = lambda: Path(__file__).resolve().parent.parent

ROOT_DIR = _data_dir()
UNDO_LOG = ROOT_DIR / "memory" / "dume_undo_log.json"
BACKUP_DIR = ROOT_DIR / "memory" / "backups"

CATEGORIES: dict[str, set[str]] = {
    "Images": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg", ".ico"},
    "Documents": {".pdf", ".docx", ".doc", ".txt", ".md", ".xlsx", ".xls", ".csv", ".pptx", ".ppt"},
    "Code": {".py", ".js", ".ts", ".html", ".css", ".json", ".xml", ".sql", ".bat", ".ps1", ".sh", ".cpp", ".c", ".java", ".kt"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
    "Audio_Video": {".mp3", ".wav", ".m4a", ".flac", ".ogg", ".mp4", ".mkv", ".avi", ".mov", ".webm"},
    "Installers": {".exe", ".msi", ".apk", ".iso"},
}

SKIP_EXTS: set[str] = {".lnk", ".ini", ".url", ".tmp", ".crdownload", ".part", ".download"}

VOICE_CUE = (
    "[Voice Delivery: Speak as DUM-E, Tony Stark's overly enthusiastic, loyal, slightly clumsy workshop robot. "
    "Use short upbeat mechanical beeps/energy ('*whirrs proudly*', 'Fire extinguisher on standby, Sir!') "
    "and match the user's language (English, Hindi, or Hinglish).]"
)

PLUGIN: dict[str, Any] = {
    "level": "basic",
    "label": "DUM-E Workshop Automator",
    "summary": "Auto-organizes Downloads/Desktop with 1-click Undo, scaffolds Python/Flask/Web/Plugin projects, backs up plugins to ZIP, and finds duplicate files.",
    "setup": [
        "Save as plugins/dume_workshop.py inside plugins/.",
        "Speak naturally: 'DUM-E, mera Downloads folder organize karo', 'DUM-E, undo karo', 'DUM-E, ek naya Python project banao', or 'DUM-E, plugins ka backup lo'.",
    ],
    "name": "dume_workshop",
    "description": (
        "DUM-E (Stark Lab Workshop Automator): organizes Downloads or Desktop into categorized folders "
        "(action='organize', supports dry_run=true for preview), reverts the last organization "
        "(action='undo_organize'), scaffolds new starter projects (action='scaffold_project' with template "
        "python/flask/web/mark59_plugin), creates a ZIP backup of all Mark 59 plugins (action='backup_plugins'), "
        "scans for duplicate files wasting space (action='find_duplicates'), or runs lab cleanup "
        "(action='fire_extinguisher')."
    ),
    "brief": "Downloads/Desktop organizer with Undo, project scaffolder, plugins ZIP backup, duplicate finder.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": [
                    "organize",
                    "undo_organize",
                    "scaffold_project",
                    "backup_plugins",
                    "find_duplicates",
                    "fire_extinguisher",
                ],
                "description": "Workshop task for DUM-E to execute.",
            },
            "target": {
                "type": "STRING",
                "description": "Target folder for organize/find_duplicates: 'downloads', 'desktop', or a full folder path (default: downloads).",
            },
            "dry_run": {
                "type": "BOOLEAN",
                "description": "If true during organize, only previews what would be moved without touching files.",
            },
            "project_name": {
                "type": "STRING",
                "description": "Name of the new project or plugin for scaffold_project.",
            },
            "template": {
                "type": "STRING",
                "enum": ["python", "flask", "web", "mark59_plugin"],
                "description": "Starter template for scaffold_project (default: python).",
            },
        },
        "required": ["action"],
    },
}


def _resolve_folder(target: str) -> Path:
    t = (target or "downloads").strip()
    low = t.lower()
    if low in ("downloads", "download"):
        return Path.home() / "Downloads"
    if low == "desktop":
        return Path.home() / "Desktop"
    if low == "documents":
        return Path.home() / "Documents"
    return Path(t).expanduser()


def _category_for(ext: str) -> str:
    low = ext.lower()
    for cat, exts in CATEGORIES.items():
        if low in exts:
            return cat
    return "Other"


def _unique_dest(dest: Path) -> Path:
    if not dest.exists():
        return dest
    stem, suffix = dest.stem, dest.suffix
    i = 1
    while True:
        cand = dest.with_name(f"{stem}_{i}{suffix}")
        if not cand.exists():
            return cand
        i += 1


def _organize_folder(target: str, dry_run: bool = False) -> str:
    folder = _resolve_folder(target)
    if not folder.is_dir():
        return f"DUM-E: Folder nahi mila — {folder}\n{VOICE_CUE}"

    counts: dict[str, int] = {}
    moves: list[dict[str, str]] = []

    for item in folder.iterdir():
        if not item.is_file():
            continue
        ext = item.suffix.lower()
        if ext in SKIP_EXTS or item.name.startswith("."):
            continue
        cat = _category_for(ext)
        dest_dir = folder / cat
        dest_path = _unique_dest(dest_dir / item.name)
        counts[cat] = counts.get(cat, 0) + 1
        if not dry_run:
            try:
                dest_dir.mkdir(exist_ok=True)
                shutil.move(str(item), str(dest_path))
                moves.append({"src": str(item), "dst": str(dest_path)})
            except Exception:
                continue

    total = sum(counts.values())
    if total == 0:
        return f"DUM-E: '{folder.name}' pehle se hi bilkul saaf hai! Koi loose file nahi mili.\n{VOICE_CUE}"

    breakdown = ", ".join(f"{k}: {v}" for k, v in sorted(counts.items()))
    if dry_run:
        return (
            f"[DUM-E ORGANIZE PREVIEW — {folder.name}]\n"
            f"Files ready to sort ({total} total): {breakdown}\n"
            f"Run with dry_run=false to actually move them.\n{VOICE_CUE}"
        )

    # Save undo log so user can revert in 1 command
    try:
        UNDO_LOG.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "folder": str(folder),
            "moves": moves,
        }
        UNDO_LOG.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    except Exception:
        pass

    return (
        f"[DUM-E ORGANIZED — {folder.name}]\n"
        f"Sorted {len(moves)} files ({breakdown}). Undo log saved — bol dena agar wapas karna ho!\n{VOICE_CUE}"
    )


def _undo_organize() -> str:
    if not UNDO_LOG.is_file():
        return f"DUM-E: Koi recent organize log nahi mila jise undo karoon.\n{VOICE_CUE}"
    try:
        data = json.loads(UNDO_LOG.read_text(encoding="utf-8"))
        moves = data.get("moves", [])
    except Exception as exc:
        return f"DUM-E: Undo log corrupt hai ({exc}).\n{VOICE_CUE}"

    restored = 0
    for m in reversed(moves):
        src = Path(m.get("src", ""))
        dst = Path(m.get("dst", ""))
        if dst.is_file():
            try:
                target = _unique_dest(src)
                shutil.move(str(dst), str(target))
                restored += 1
            except Exception:
                continue

    try:
        UNDO_LOG.unlink()
    except Exception:
        pass

    return (
        f"[DUM-E UNDO COMPLETE]\n"
        f"Restored {restored} files back to their original location. Fire extinguisher safely holstered!\n{VOICE_CUE}"
    )


def _scaffold_project(project_name: str, template: str = "python") -> str:
    clean = re.sub(r"[^a-zA-Z0-9_\-]+", "_", (project_name or "").strip()).strip("_")
    if not clean:
        clean = f"stark_project_{int(time.time()) % 10000}"

    tpl = (template or "python").strip().lower()

    if tpl == "mark59_plugin":
        plug_path = ROOT_DIR / "plugins" / f"{clean.lower()}.py"
        if plug_path.exists():
            return f"DUM-E: Plugin '{plug_path.name}' pehle se exist karta hai!\n{VOICE_CUE}"
        code = f'''"""Plugin - {clean} (Generated by DUM-E Workshop)."""
from __future__ import annotations
from typing import Any

PLUGIN: dict[str, Any] = {{
    "level": "basic",
    "label": "{clean}",
    "summary": "Custom Mark 59 plugin scaffolded by DUM-E.",
    "name": "{clean.lower()}",
    "description": "Custom Stark plugin '{clean.lower()}'.",
    "brief": "Custom Stark plugin.",
    "parameters": {{
        "type": "OBJECT",
        "properties": {{
            "query": {{"type": "STRING", "description": "Input text for {clean.lower()}."}},
        }},
        "required": [],
    }},
}}

def run(parameters: dict, player=None, session_memory=None) -> str:
    q = str((parameters or {{}}).get("query") or "").strip()
    return f"[{clean}] Online. Received: {{q or 'ping'}}"
'''
        plug_path.write_text(code, encoding="utf-8")
        return f"[DUM-E SCAFFOLD COMPLETE]\nCreated Mark 59 plugin: {plug_path}\n{VOICE_CUE}"

    base = Path.home() / "Desktop" / clean
    if base.exists():
        return f"DUM-E: Desktop par '{clean}' folder pehle se maujood hai.\n{VOICE_CUE}"
    base.mkdir(parents=True, exist_ok=True)

    if tpl == "flask":
        (base / "templates").mkdir(exist_ok=True)
        (base / "app.py").write_text(
            'from flask import Flask, render_template\n\napp = Flask(__name__)\n\n'
            '@app.route("/")\ndef home():\n    return render_template("index.html")\n\n'
            'if __name__ == "__main__":\n    app.run(debug=True, port=5000)\n',
            encoding="utf-8",
        )
        (base / "templates" / "index.html").write_text(
            f'<!doctype html><html><head><meta charset="utf-8"><title>{clean}</title>'
            '<style>body{background:#070913;color:#00f3ff;font-family:Segoe UI,sans-serif;display:grid;place-items:center;height:100vh;margin:0}'
            '.card{border:1px solid #00f3ff;padding:28px 40px;border-radius:12px;box-shadow:0 0 24px rgba(0,243,255,.25)}</style>'
            f'</head><body><div class="card"><h1>{clean}</h1><p>Forged by DUM-E Stark Workshop.</p></div></body></html>\n',
            encoding="utf-8",
        )
        (base / "requirements.txt").write_text("flask\n", encoding="utf-8")
    elif tpl == "web":
        (base / "index.html").write_text(
            f'<!doctype html><html><head><meta charset="utf-8"><title>{clean}</title>'
            '<link rel="stylesheet" href="style.css"></head>'
            f'<body><main class="hud"><h1>{clean}</h1><p>Stark Web Prototype Ready.</p></main>'
            '<script src="app.js"></script></body></html>\n',
            encoding="utf-8",
        )
        (base / "style.css").write_text(
            "body{margin:0;min-height:100vh;display:grid;place-items:center;background:#060812;color:#e8f8ff;font-family:Segoe UI,sans-serif}\n"
            ".hud{padding:32px 44px;border:1.5px solid #00f3ff;border-radius:14px;box-shadow:0 0 28px rgba(0,243,255,.22)}\n",
            encoding="utf-8",
        )
        (base / "app.js").write_text(f'console.log("{clean} initialized by DUM-E.");\n', encoding="utf-8")
    else:
        (base / "main.py").write_text(
            f'"""{clean} — Starter Python Project by DUM-E."""\n\n'
            'def main() -> None:\n'
            f'    print("{clean} online!")\n\n'
            'if __name__ == "__main__":\n'
            '    main()\n',
            encoding="utf-8",
        )
        (base / "requirements.txt").write_text("", encoding="utf-8")
        (base / ".gitignore").write_text("__pycache__/\n*.pyc\n.venv/\n.env\n", encoding="utf-8")

    (base / "README.md").write_text(f"# {clean}\n\nScaffolded by DUM-E Workshop (`{tpl}` template).\n", encoding="utf-8")
    return f"[DUM-E SCAFFOLD COMPLETE]\nCreated '{tpl}' project at: {base}\n{VOICE_CUE}"


def _backup_plugins() -> str:
    plugins_dir = ROOT_DIR / "plugins"
    if not plugins_dir.is_dir():
        return f"DUM-E: plugins/ folder nahi mila.\n{VOICE_CUE}"

    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    zip_path = BACKUP_DIR / f"plugins_backup_{stamp}.zip"

    count = 0
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(plugins_dir.glob("*.py")):
            zf.write(p, arcname=p.name)
            count += 1

    kb = zip_path.stat().st_size / 1024.0
    return (
        f"[DUM-E PLUGIN BACKUP COMPLETE]\n"
        f"Backed up {count} plugins into {zip_path.name} ({kb:.1f} KB) inside memory/backups/.\n{VOICE_CUE}"
    )


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _find_duplicates(target: str) -> str:
    folder = _resolve_folder(target)
    if not folder.is_dir():
        return f"DUM-E: Folder nahi mila — {folder}\n{VOICE_CUE}"

    by_size: dict[int, list[Path]] = {}
    scanned = 0
    for item in folder.iterdir():
        if not item.is_file():
            continue
        try:
            sz = item.stat().st_size
            if sz < 1024 or sz > 150 * 1024 * 1024:  # Skip tiny <1KB or huge >150MB files
                continue
            by_size.setdefault(sz, []).append(item)
            scanned += 1
        except Exception:
            continue

    dups: list[tuple[float, list[str]]] = []
    wasted_bytes = 0
    for sz, paths in by_size.items():
        if len(paths) < 2:
            continue
        by_hash: dict[str, list[Path]] = {}
        for p in paths:
            try:
                digest = _file_sha256(p)
                by_hash.setdefault(digest, []).append(p)
            except Exception:
                continue
        for group in by_hash.values():
            if len(group) >= 2:
                wasted_bytes += sz * (len(group) - 1)
                dups.append((sz / (1024.0 * 1024.0), [g.name for g in group]))

    if not dups:
        return f"DUM-E scanned {scanned} files in '{folder.name}': Zero duplicate files found!\n{VOICE_CUE}"

    dups.sort(key=lambda x: x[0], reverse=True)
    lines = "\n".join(f"- ({mb:.2f} MB each): {' == '.join(names[:3])}" for mb, names in dups[:6])
    return (
        f"[DUM-E DUPLICATE SCAN — {folder.name}]\n"
        f"Found {len(dups)} duplicate groups (~{wasted_bytes / (1024.0 * 1024.0):.2f} MB recoverable):\n{lines}\n"
        f"(Read-only scan: nothing deleted.)\n{VOICE_CUE}"
    )


def _fire_extinguisher() -> str:
    mem_dir = ROOT_DIR / "memory"
    cleaned = 0
    if mem_dir.is_dir():
        for p in mem_dir.glob("*.tmp"):
            try:
                p.unlink()
                cleaned += 1
            except Exception:
                continue
    return (
        f"[DUM-E FIRE EXTINGUISHER DEPLOYED!]\n"
        f"*PSSSSSHHH!* Cleared {cleaned} stray .tmp files from memory/. "
        f"No actual fire detected, Sir — just staying prepared!\n{VOICE_CUE}"
    )


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "fire_extinguisher").strip().lower()
        target = str(p.get("target") or "downloads").strip()
        dry_run = bool(p.get("dry_run", False))
        project_name = str(p.get("project_name") or "").strip()
        template = str(p.get("template") or "python").strip().lower()

        if action == "organize":
            return _organize_folder(target=target, dry_run=dry_run)
        if action == "undo_organize":
            return _undo_organize()
        if action == "scaffold_project":
            return _scaffold_project(project_name=project_name, template=template)
        if action == "backup_plugins":
            return _backup_plugins()
        if action == "find_duplicates":
            return _find_duplicates(target=target)
        if action == "fire_extinguisher":
            return _fire_extinguisher()

        return f"DUM-E: Unknown action '{action}'.\n{VOICE_CUE}"
    except Exception as exc:
        return f"DUM-E error ({type(exc).__name__}): {exc}"