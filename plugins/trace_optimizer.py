"""
plugins/trace_optimizer.py
Self-Tuning Trace Analyzer & Prompt/Memory Optimizer for Maheshwar (Mark 59).
Inspired by TraceEngine's `traces/analyzer.py`, `ace_optimizer.py`, and `prompt_diff.py`.

Capabilities:
- Scans `memory/conversations/*.jsonl` and `memory/tasks/*` for:
  1. Failed / unverified tool outcomes (`status: failed/unverified`, crashes, timeouts)
  2. Explicit user corrections ("no, use...", "wrong", "galat", "nahi", "instead")
  3. High-failure-rate tools & recurring error patterns
- Generates structured improvement proposals saved to `memory/trace_proposals.json`
  (using `core.gemini` when available, with 100% deterministic offline fallback).
- Safely applies approved proposals to `agents/*.md` and `memory/long_term.json`
  with mandatory `.bak` backups and instant one-command rollback.
- Supports a lightweight background monitoring thread (`start_background` / `stop_background`).
"""
from __future__ import annotations

import collections
import json
import re
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
CONVERSATIONS_DIR = ROOT_DIR / "memory" / "conversations"
TASKS_DIR = ROOT_DIR / "memory" / "tasks"
AGENTS_DIR = ROOT_DIR / "agents"
LONG_TERM_PATH = ROOT_DIR / "memory" / "long_term.json"
PROPOSALS_PATH = ROOT_DIR / "memory" / "trace_proposals.json"

FAILURE_MARKERS = (
    '"status": "failed"',
    '"status":"failed"',
    '"status": "unverified"',
    '"status":"unverified"',
    "outcome: failed",
    "outcome: unverified",
    "crashed during run()",
    "traceback (most recent call last)",
    "timed out",
    "not available",
    "failed:",
)

CORRECTION_PATTERNS = [
    re.compile(r"\b(no[, ]+use|wrong tool|that'?s wrong|don'?t do that|instead use|stop doing)\b", re.I),
    re.compile(r"\b(galat|nahi yaar|aisa mat|dusra tool|ye nahi)\b", re.I),
]

_BG_THREAD: threading.Thread | None = None
_BG_STOP = threading.Event()


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _iter_trace_records(max_files: int = 30) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []

    if CONVERSATIONS_DIR.exists():
        jsonl_files = sorted(CONVERSATIONS_DIR.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)[:max_files]
        for fp in jsonl_files:
            for line_no, line in enumerate(fp.read_text(encoding="utf-8", errors="ignore").splitlines(), start=1):
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                    if isinstance(obj, dict):
                        obj["_source_file"] = str(fp.relative_to(ROOT_DIR)).replace("\\", "/")
                        obj["_line"] = line_no
                        records.append(obj)
                except Exception:
                    continue

    if TASKS_DIR.exists():
        task_files = sorted(TASKS_DIR.glob("*.json*"), key=lambda p: p.stat().st_mtime, reverse=True)[:max_files]
        for fp in task_files:
            raw = fp.read_text(encoding="utf-8", errors="ignore").strip()
            if not raw:
                continue
            try:
                if fp.suffix == ".jsonl":
                    for ln, line in enumerate(raw.splitlines(), start=1):
                        if line.strip():
                            obj = json.loads(line)
                            if isinstance(obj, dict):
                                obj["_source_file"] = str(fp.relative_to(ROOT_DIR)).replace("\\", "/")
                                obj["_line"] = ln
                                records.append(obj)
                else:
                    obj = json.loads(raw)
                    if isinstance(obj, dict):
                        obj["_source_file"] = str(fp.relative_to(ROOT_DIR)).replace("\\", "/")
                        records.append(obj)
                    elif isinstance(obj, list):
                        for item in obj:
                            if isinstance(item, dict):
                                item["_source_file"] = str(fp.relative_to(ROOT_DIR)).replace("\\", "/")
                                records.append(item)
            except Exception:
                continue

    return records


def action_analyze(max_files: int = 30) -> dict[str, Any]:
    """Analyze conversation & task traces for tool failures and user corrections."""
    records = _iter_trace_records(max_files=max_files)
    failures: list[dict[str, Any]] = []
    corrections: list[dict[str, Any]] = []
    failing_tools: collections.Counter[str] = collections.Counter()

    for rec in records:
        blob = json.dumps(rec, ensure_ascii=False)
        blob_low = blob.lower()
        role = str(rec.get("role") or rec.get("speaker") or "").lower()
        text = str(rec.get("text") or rec.get("content") or rec.get("summary") or rec.get("message") or "")
        status = str(rec.get("status") or rec.get("outcome") or "").lower()
        tool = str(rec.get("tool") or rec.get("tool_name") or rec.get("plugin") or "")

        is_failure = status in ("failed", "unverified", "error") or any(m in blob_low for m in FAILURE_MARKERS)
        if is_failure:
            if not tool:
                m = re.search(r"plugin\s+'([\w-]+)'|tool\s+'([\w-]+)'", blob, re.I)
                tool = (m.group(1) or m.group(2)) if m else "unknown_tool"
            failing_tools[tool] += 1
            failures.append({
                "source": rec.get("_source_file", ""),
                "tool": tool,
                "status": status or "failed_marker",
                "snippet": (text or blob)[:220],
            })

        if role in ("user", "human", "") and text:
            if any(pat.search(text) for pat in CORRECTION_PATTERNS):
                corrections.append({
                    "source": rec.get("_source_file", ""),
                    "text": text[:220],
                })

    return {
        "ok": True,
        "analyzed_at": _now_iso(),
        "total_records": len(records),
        "failure_count": len(failures),
        "correction_count": len(corrections),
        "top_failing_tools": failing_tools.most_common(8),
        "recent_failures": failures[:15],
        "recent_corrections": corrections[:15],
    }


def action_propose(use_llm: bool = True, max_files: int = 30) -> dict[str, Any]:
    """Generate concrete prompt/memory optimization proposals from trace analysis."""
    report = action_analyze(max_files=max_files)
    proposals: list[dict[str, Any]] = []

    for tool_name, count in report["top_failing_tools"]:
        if tool_name and tool_name != "unknown_tool":
            proposals.append({
                "id": f"prop_tool_{tool_name}",
                "target": "agents/general.md",
                "kind": "agent_prompt_rule",
                "confidence": min(0.95, 0.55 + 0.1 * count),
                "rule": (
                    f"- When calling `{tool_name}` (failed {count}x in recent traces), "
                    "verify required parameters first and inspect the outcome before claiming success."
                ),
            })

    for idx, corr in enumerate(report["recent_corrections"][:5], start=1):
        proposals.append({
            "id": f"prop_corr_{idx}",
            "target": "memory/long_term.json",
            "kind": "memory_preference",
            "confidence": 0.72,
            "rule": f"User correction observed: {corr['text'][:160]}",
        })

    llm_note = ""
    if use_llm and (report["failure_count"] > 0 or report["correction_count"] > 0):
        try:
            from core import gemini
            prompt = (
                "Analyze these Mark 59 assistant failure traces and user corrections. "
                "Return JSON list of up to 3 concise improvement rules with keys "
                "'target' ('agents/general.md' or 'memory/long_term.json') and 'rule'.\n"
                f"Failures: {json.dumps(report['recent_failures'][:6])}\n"
                f"Corrections: {json.dumps(report['recent_corrections'][:6])}"
            )
            llm_data = gemini.as_json(prompt, tier=gemini.FAST)
            if isinstance(llm_data, list):
                for i, item in enumerate(llm_data[:3], start=1):
                    if isinstance(item, dict) and item.get("rule"):
                        proposals.append({
                            "id": f"prop_llm_{i}",
                            "target": str(item.get("target", "agents/general.md")),
                            "kind": "llm_synthesized_rule",
                            "confidence": 0.80,
                            "rule": str(item["rule"]).strip(),
                        })
                llm_note = "Enriched with core.gemini"
        except Exception as exc:
            llm_note = f"Offline deterministic mode ({exc})"

    payload = {
        "generated_at": _now_iso(),
        "summary": {
            "total_records": report["total_records"],
            "failure_count": report["failure_count"],
            "correction_count": report["correction_count"],
        },
        "llm_note": llm_note,
        "proposals": proposals,
    }
    PROPOSALS_PATH.parent.mkdir(parents=True, exist_ok=True)
    PROPOSALS_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"ok": True, **payload}


def action_apply(target: str = "agents/general.md", rule: str = "", dry_run: bool = False) -> dict[str, Any]:
    """
    Safely apply an optimization rule to `agents/*.md` or `memory/long_term.json`
    with automatic `.bak` backup and JSON validation rollback.
    """
    rule_text = rule.strip()
    if not rule_text and PROPOSALS_PATH.exists():
        saved = json.loads(PROPOSALS_PATH.read_text(encoding="utf-8"))
        matching = [p for p in saved.get("proposals", []) if p.get("target") == target]
        if matching:
            rule_text = str(matching[0].get("rule", "")).strip()
    if not rule_text:
        return {"ok": False, "error": "No rule provided and no saved proposal found for target."}

    allowed_targets = {"agents/general.md", "agents/researcher.md", "memory/long_term.json"}
    norm_target = target.replace("\\", "/").strip()
    if norm_target not in allowed_targets:
        return {"ok": False, "error": f"Target must be one of {sorted(allowed_targets)}"}

    target_path = ROOT_DIR / norm_target
    if not target_path.exists():
        return {"ok": False, "error": f"Target file does not exist: {norm_target}"}

    if dry_run:
        return {"ok": True, "dry_run": True, "target": norm_target, "would_add": rule_text}

    bak_path = target_path.with_suffix(target_path.suffix + ".bak")
    shutil.copy2(target_path, bak_path)

    try:
        if norm_target.endswith(".md"):
            existing = target_path.read_text(encoding="utf-8", errors="ignore")
            if rule_text in existing:
                return {"ok": True, "target": norm_target, "status": "already_present", "backup": bak_path.name}
            marker = "\n## Self-Tuned Trace Lessons\n"
            addition = f"- [{_now_iso()[:10]}] {rule_text.lstrip('- ').strip()}\n"
            updated = (existing.rstrip() + "\n" + addition) if "## Self-Tuned Trace Lessons" in existing else (existing.rstrip() + "\n" + marker + addition)
            target_path.write_text(updated, encoding="utf-8")
            return {"ok": True, "target": norm_target, "backup": bak_path.name, "applied": addition.strip()}

        raw_json = json.loads(target_path.read_text(encoding="utf-8"))
        if not isinstance(raw_json, dict):
            raise ValueError("long_term.json root is not a JSON object")
        lessons = raw_json.setdefault("trace_learned_rules", [])
        if not isinstance(lessons, list):
            raise ValueError("trace_learned_rules is not a list")
        entry = {"ts": _now_iso(), "rule": rule_text}
        if not any(isinstance(x, dict) and x.get("rule") == rule_text for x in lessons):
            lessons.append(entry)
        serialized = json.dumps(raw_json, indent=2, ensure_ascii=False)
        json.loads(serialized)
        target_path.write_text(serialized, encoding="utf-8")
        return {"ok": True, "target": norm_target, "backup": bak_path.name, "applied": entry}
    except Exception as exc:
        shutil.copy2(bak_path, target_path)
        return {"ok": False, "rolled_back": True, "error": str(exc)}


def action_rollback(target: str = "agents/general.md") -> dict[str, Any]:
    norm_target = target.replace("\\", "/").strip()
    target_path = ROOT_DIR / norm_target
    bak_path = target_path.with_suffix(target_path.suffix + ".bak")
    if not bak_path.exists():
        return {"ok": False, "error": f"No backup found: {bak_path.name}"}
    shutil.copy2(bak_path, target_path)
    return {"ok": True, "restored": norm_target, "from_backup": bak_path.name}


def _bg_worker(interval_sec: int) -> None:
    while not _BG_STOP.is_set():
        try:
            action_propose(use_llm=False)
        except Exception:
            pass
        _BG_STOP.wait(max(60, interval_sec))


def action_background(subaction: str = "status", interval_sec: int = 900) -> dict[str, Any]:
    global _BG_THREAD
    sub = subaction.lower().strip()
    if sub == "start":
        if _BG_THREAD and _BG_THREAD.is_alive():
            return {"ok": True, "status": "already_running"}
        _BG_STOP.clear()
        _BG_THREAD = threading.Thread(target=_bg_worker, args=(interval_sec,), name="Mark59TraceOptimizer", daemon=True)
        _BG_THREAD.start()
        return {"ok": True, "status": "started", "interval_sec": max(60, interval_sec)}
    if sub == "stop":
        _BG_STOP.set()
        return {"ok": True, "status": "stopping"}
    return {"ok": True, "running": bool(_BG_THREAD and _BG_THREAD.is_alive())}


PLUGIN = {
    "name": "trace_optimizer",
    "description": (
        "Self-tuning trace analyzer and prompt/memory optimizer for Mark 59. "
        "Analyzes memory/conversations/*.jsonl and memory/tasks/ for failed or unverified "
        "tool calls and user corrections, proposes improvements, and safely updates "
        "agents/*.md or memory/long_term.json with .bak auto-rollback."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "Action: 'analyze', 'propose', 'apply', 'rollback', 'start_background', 'stop_background', or 'status'.",
            },
            "target": {"type": "STRING", "description": "Target file for apply/rollback (agents/general.md, agents/researcher.md, memory/long_term.json)."},
            "rule": {"type": "STRING", "description": "Explicit optimization rule text to apply."},
            "dry_run": {"type": "BOOLEAN", "description": "Preview apply without modifying files."},
            "use_llm": {"type": "BOOLEAN", "description": "Whether propose should enrich via core.gemini (default: true)."},
            "interval_sec": {"type": "INTEGER", "description": "Interval in seconds for background trace audits."},
        },
        "required": ["action"],
    },
}


def run(parameters: dict[str, Any] | None = None, player=None, session_memory=None) -> str:
    params = parameters or {}
    action = str(params.get("action", "analyze")).strip().lower()

    if action == "analyze":
        res = action_analyze()
    elif action == "propose":
        res = action_propose(use_llm=bool(params.get("use_llm", True)))
    elif action == "apply":
        res = action_apply(
            target=str(params.get("target", "agents/general.md")),
            rule=str(params.get("rule", "")),
            dry_run=bool(params.get("dry_run", False)),
        )
    elif action == "rollback":
        res = action_rollback(target=str(params.get("target", "agents/general.md")))
    elif action in ("start_background", "stop_background", "status"):
        sub = action.replace("_background", "")
        res = action_background(subaction=sub, interval_sec=int(params.get("interval_sec", 900) or 900))
    else:
        res = {"ok": False, "error": f"Unknown action: {action}"}

    return json.dumps(res, indent=2, ensure_ascii=False)
