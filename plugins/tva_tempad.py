"""
Plugin - TVA TemPad (Sacred Timeline Version Control, Nexus Detector & Instant Branch Pruner).

Strictly inside plugins/ (zero edits to main.py or ui.py).
Zero extra pip dependencies (100% Python stdlib).

Capabilities:
  • save_timeline  : Saves a SHA-256 verified Sacred Timeline snapshot of a file (or all plugins).
  • detect_nexus   : Scans plugins via Python AST for SyntaxErrors (Nexus Events) & file drift.
  • diff_branch    : Shows exact line-by-line unified diff between live file and Sacred Timeline.
  • prune_branch   : Instantly rolls a file back to its Sacred Timeline (with auto pre-prune safety backup).
  • list_timelines : Lists saved Sacred Timelines from memory/tva_vault/.
"""
from __future__ import annotations

import ast
import difflib
import hashlib
import json
import os
from pathlib import Path
import shutil
import time
from typing import Any

try:
    from core.paths import data_dir as _data_dir
except ImportError:
    _data_dir = lambda: Path(__file__).resolve().parent.parent

ROOT_DIR = _data_dir()
PLUGINS_DIR = ROOT_DIR / "plugins"
VAULT_DIR = ROOT_DIR / "memory" / "tva_vault"
SNAP_DIR = VAULT_DIR / "snapshots"
INDEX_FILE = VAULT_DIR / "timeline_index.json"

VOICE_CUE = (
    "[Voice Delivery: Speak as Miss Minutes from the TVA (Loki) — cheerful, retro-futuristic, "
    "slightly mischievous time-keeper energy ('Hey y'all!', 'Sacred Timeline secured!'), "
    "matching the user's language (English, Hindi, or Hinglish) concisely.]"
)

PLUGIN: dict[str, Any] = {
    "level": "basic",
    "label": "TVA TemPad (Time Control)",
    "summary": "Sacred Timeline snapshots, AST Nexus Event (syntax error) detector, branch diffing, and 1-second code rollback.",
    "setup": [
        "Save as plugins/tva_tempad.py inside plugins/.",
        "Speak naturally: 'TVA, holodex_hub ka Sacred Timeline save karo', 'TVA, Nexus Event scan chalao', or 'TVA, holodex_hub ki branch prune kar do'.",
    ],
    "name": "tva_tempad",
    "description": (
        "TVA TemPad (Time Variance Authority code time-machine): saves verified Sacred Timeline snapshots "
        "of any plugin/file (action='save_timeline'), scans plugins for syntax errors or file drift "
        "(action='detect_nexus'), compares live code against a saved timeline (action='diff_branch'), "
        "instantly rolls back a broken file to a working snapshot (action='prune_branch'), or lists saved "
        "timelines (action='list_timelines')."
    ),
    "brief": "Code snapshots (Sacred Timeline), AST error detector (Nexus Events), diffs, and 1-second rollback.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["save_timeline", "detect_nexus", "diff_branch", "prune_branch", "list_timelines"],
                "description": "TVA TemPad operation to execute.",
            },
            "file": {
                "type": "STRING",
                "description": "Target plugin name (e.g. 'holodex_hub.py' or 'stark_vision') or full file path. Leave empty to target all custom plugins on detect_nexus.",
            },
            "timeline_id": {
                "type": "STRING",
                "description": "Optional specific Timeline ID (e.g. 'TL-001') for prune_branch or diff_branch (defaults to latest).",
            },
            "note": {
                "type": "STRING",
                "description": "Optional short label for save_timeline (e.g. 'working audio debate').",
            },
        },
        "required": ["action"],
    },
}


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _resolve_target_file(raw: str) -> Path | None:
    s = (raw or "").strip()
    if not s:
        return None
    p = Path(s).expanduser()
    if p.is_file():
        return p.resolve()
    # Try inside plugins/ directly or with .py extension
    for cand in (
        PLUGINS_DIR / s,
        PLUGINS_DIR / f"{s}.py",
        ROOT_DIR / s,
        ROOT_DIR / f"{s}.py",
    ):
        if cand.is_file():
            return cand.resolve()
    return None


def _load_index() -> dict[str, Any]:
    if INDEX_FILE.is_file():
        try:
            raw = json.loads(INDEX_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("timelines"), list):
                return raw
        except Exception:
            pass
    return {"counter": 0, "timelines": []}


def _save_index(idx: dict[str, Any]) -> None:
    VAULT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = INDEX_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(idx, indent=2), encoding="utf-8")
    os.replace(tmp, INDEX_FILE)


def _save_single_file(target: Path, note: str, idx: dict[str, Any]) -> dict[str, Any]:
    raw_bytes = target.read_bytes()
    digest = _sha256_bytes(raw_bytes)
    lines = raw_bytes.decode("utf-8", errors="ignore").splitlines()

    # Check if latest snapshot for this exact file already has the same hash
    existing = [t for t in idx["timelines"] if t.get("path") == str(target)]
    if existing and existing[-1].get("sha256") == digest:
        return {"status": "unchanged", "entry": existing[-1]}

    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    idx["counter"] = int(idx.get("counter", 0)) + 1
    tl_id = f"TL-{idx['counter']:03d}"
    snap_name = f"{tl_id}_{target.name}.snap"
    snap_path = SNAP_DIR / snap_name
    snap_path.write_bytes(raw_bytes)

    entry = {
        "id": tl_id,
        "file": target.name,
        "path": str(target),
        "snap": snap_name,
        "sha256": digest,
        "lines": len(lines),
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "note": (note or "Sacred Timeline checkpoint")[:100],
    }
    idx["timelines"].append(entry)
    # Keep index compact (last 200 entries)
    idx["timelines"] = idx["timelines"][-200:]
    return {"status": "saved", "entry": entry}


def _save_timeline(file_arg: str, note: str) -> str:
    idx = _load_index()
    if file_arg:
        target = _resolve_target_file(file_arg)
        if target is None:
            return f"TVA TemPad: File '{file_arg}' nahi mili (plugins/ ya project root mein check kiya).\n{VOICE_CUE}"
        res = _save_single_file(target, note, idx)
        _save_index(idx)
        e = res["entry"]
        if res["status"] == "unchanged":
            return (
                f"[TVA SACRED TIMELINE — ALREADY SYNCED]\n"
                f"{e['file']} mein koi naya change nahi hai. Latest checkpoint: {e['id']} ({e['timestamp']}).\n{VOICE_CUE}"
            )
        return (
            f"[TVA SACRED TIMELINE LOCKED :: {e['id']}]\n"
            f"File: {e['file']} ({e['lines']} lines) | SHA: {e['sha256'][:10]} | Note: {e['note']}\n{VOICE_CUE}"
        )

    # No specific file -> snapshot key Stark/Marvel plugins
    targets = sorted(PLUGINS_DIR.glob("*.py")) if PLUGINS_DIR.is_dir() else []
    saved_cnt = 0
    unchanged_cnt = 0
    for p in targets:
        if p.name.startswith("test_"):
            continue
        r = _save_single_file(p, note or "Batch Sacred Timeline", idx)
        if r["status"] == "saved":
            saved_cnt += 1
        else:
            unchanged_cnt += 1
    _save_index(idx)
    return (
        f"[TVA BATCH TIMELINE LOCKED]\n"
        f"New Snapshots: {saved_cnt} | Already Synced: {unchanged_cnt} | Total Vault Checkpoints: {len(idx['timelines'])}\n{VOICE_CUE}"
    )


def _detect_nexus(file_arg: str) -> str:
    idx = _load_index()
    latest_by_path: dict[str, dict[str, Any]] = {}
    for e in idx["timelines"]:
        latest_by_path[str(e.get("path", ""))] = e

    targets: list[Path] = []
    if file_arg:
        t = _resolve_target_file(file_arg)
        if t is None:
            return f"TVA TemPad: File '{file_arg}' nahi mili.\n{VOICE_CUE}"
        targets = [t]
    elif PLUGINS_DIR.is_dir():
        targets = sorted(PLUGINS_DIR.glob("*.py"))

    syntax_errors: list[str] = []
    drifted: list[str] = []

    for p in targets:
        try:
            raw_bytes = p.read_bytes()
            text = raw_bytes.decode("utf-8", errors="ignore")
            try:
                ast.parse(text, filename=p.name)
            except SyntaxError as se:
                syntax_errors.append(f"- CRITICAL NEXUS: {p.name} (line {se.lineno}: {se.msg})")

            snap = latest_by_path.get(str(p.resolve()))
            if snap is not None:
                live_hash = _sha256_bytes(raw_bytes)
                if live_hash != snap.get("sha256"):
                    drifted.append(f"- BRANCH DRIFT: {p.name} (diverged from {snap['id']})")
        except Exception:
            continue

    if not syntax_errors and not drifted:
        return (
            f"[TVA NEXUS SCAN — SACRED TIMELINE STABLE]\n"
            f"Scanned {len(targets)} files: 0 syntax errors, 0 unrecorded branches. All clear!\n{VOICE_CUE}"
        )

    parts = [f"[TVA NEXUS EVENT RADAR — {len(targets)} FILES SCANNED]"]
    if syntax_errors:
        parts.append("Syntax Errors (Prune Recommended):\n" + "\n".join(syntax_errors[:8]))
    if drifted:
        parts.append("Modified Branches Since Last Snapshot:\n" + "\n".join(drifted[:8]))
    return "\n".join(parts) + f"\n{VOICE_CUE}"


def _find_entry(idx: dict[str, Any], target: Path, timeline_id: str) -> dict[str, Any] | None:
    if timeline_id:
        tid = timeline_id.strip().upper()
        for e in reversed(idx["timelines"]):
            if str(e.get("id", "")).upper() == tid:
                return e
        return None
    for e in reversed(idx["timelines"]):
        if e.get("path") == str(target) or e.get("file", "").lower() == target.name.lower():
            return e
    return None


def _diff_branch(file_arg: str, timeline_id: str) -> str:
    idx = _load_index()
    target = _resolve_target_file(file_arg)
    if target is None:
        return f"TVA TemPad: Diff ke liye valid file naam do (e.g. 'holodex_hub.py').\n{VOICE_CUE}"

    entry = _find_entry(idx, target, timeline_id)
    if entry is None:
        return f"TVA TemPad: '{target.name}' ka koi Sacred Timeline snapshot nahi mila. Pehle save_timeline chalao.\n{VOICE_CUE}"

    snap_path = SNAP_DIR / str(entry["snap"])
    if not snap_path.is_file():
        return f"TVA TemPad: Snapshot file missing hai ({entry['id']}).\n{VOICE_CUE}"

    old_lines = snap_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    new_lines = target.read_text(encoding="utf-8", errors="ignore").splitlines()
    diff = list(difflib.unified_diff(old_lines, new_lines, fromfile=f"{entry['id']} ({entry['file']})", tofile=f"LIVE ({target.name})", n=2))

    if not diff:
        return f"[TVA DIFF :: {target.name}]\nZero differences from {entry['id']} — Sacred Timeline intact.\n{VOICE_CUE}"

    added = sum(1 for ln in diff if ln.startswith("+") and not ln.startswith("+++"))
    removed = sum(1 for ln in diff if ln.startswith("-") and not ln.startswith("---"))
    preview = "\n".join(diff[:28])
    return (
        f"[TVA BRANCH DIFF :: {target.name} vs {entry['id']}]\n"
        f"Changes: +{added} lines / -{removed} lines\n{preview}\n{VOICE_CUE}"
    )


def _prune_branch(file_arg: str, timeline_id: str) -> str:
    idx = _load_index()
    target = _resolve_target_file(file_arg)
    if target is None and not timeline_id:
        return f"TVA TemPad: Prune karne ke liye file naam ya Timeline ID do.\n{VOICE_CUE}"

    entry = _find_entry(idx, target, timeline_id) if target else _find_entry(idx, Path(""), timeline_id)
    if entry is None:
        return f"TVA TemPad: Matching Sacred Timeline nahi mila.\n{VOICE_CUE}"

    dest = target or Path(str(entry["path"]))
    snap_path = SNAP_DIR / str(entry["snap"])
    if not snap_path.is_file():
        return f"TVA TemPad: Snapshot data missing hai ({entry['id']}).\n{VOICE_CUE}"

    # Double-Safety Lock: save pre-prune copy of live file before restoring
    if dest.is_file():
        pre_dir = VAULT_DIR / "pre_prune_backups"
        pre_dir.mkdir(parents=True, exist_ok=True)
        pre_file = pre_dir / f"{dest.stem}_{int(time.time())}{dest.suffix}.bak"
        shutil.copy2(dest, pre_file)

    dest.write_bytes(snap_path.read_bytes())
    return (
        f"[TVA BRANCH PRUNED :: RESTORED TO {entry['id']}]\n"
        f"File: {dest.name} restored to checkpoint from {entry['timestamp']} ('{entry['note']}').\n"
        f"(Safety pre-prune backup saved in memory/tva_vault/pre_prune_backups/.)\n{VOICE_CUE}"
    )


def _list_timelines(file_arg: str) -> str:
    idx = _load_index()
    items = idx.get("timelines", [])
    if file_arg:
        low = file_arg.strip().lower()
        items = [e for e in items if low in str(e.get("file", "")).lower()]

    if not items:
        return f"TVA TemPad: Abhi koi Sacred Timeline saved nahi hai.\n{VOICE_CUE}"

    recent = items[-10:]
    lines = "\n".join(
        f"- {e['id']} | {e['file']} ({e['lines']} lines) | {e['timestamp']} | {e['note']}"
        for e in reversed(recent)
    )
    return f"[TVA SACRED TIMELINE ARCHIVE — SHOWING {len(recent)} OF {len(items)}]\n{lines}\n{VOICE_CUE}"


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "detect_nexus").strip().lower()
        file_arg = str(p.get("file") or "").strip()
        timeline_id = str(p.get("timeline_id") or "").strip()
        note = str(p.get("note") or "").strip()

        if action == "save_timeline":
            return _save_timeline(file_arg=file_arg, note=note)
        if action == "detect_nexus":
            return _detect_nexus(file_arg=file_arg)
        if action == "diff_branch":
            return _diff_branch(file_arg=file_arg, timeline_id=timeline_id)
        if action == "prune_branch":
            return _prune_branch(file_arg=file_arg, timeline_id=timeline_id)
        if action == "list_timelines":
            return _list_timelines(file_arg=file_arg)

        return f"TVA TemPad: Unknown action '{action}'.\n{VOICE_CUE}"
    except Exception as exc:
        return f"TVA TemPad error ({type(exc).__name__}): {exc}"