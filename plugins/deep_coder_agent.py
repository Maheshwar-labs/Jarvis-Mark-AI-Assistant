"""
Mark 59 Plugin: Deep Coder Agent (OpenHands-inspired + Safe Sandbox).
Inspects workspace files, runs sandboxed commands, and performs auto-backed-up,
syntax-verified edits with automatic rollback on errors.
"""
from __future__ import annotations
from pathlib import Path
from core import safe_sandbox

ROOT = Path(__file__).resolve().parent.parent

PLUGIN = {
    "name": "deep_coder_agent",
    "description": (
        "Sandboxed multi-file coding agent. Inspects project files, runs safe shell "
        "commands with 10s timeout, and edits Python files with automatic .bak backup "
        "and syntax-check rollback."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "Action: inspect, run_cmd, edit, or auto_fix.",
            },
            "file_path": {
                "type": "STRING",
                "description": "Relative path inside Mark 59 workspace (for inspect, edit, auto_fix).",
            },
            "content": {
                "type": "STRING",
                "description": "New file content (for edit) or shell command (for run_cmd).",
            },
            "instruction": {
                "type": "STRING",
                "description": "Fix instruction (for auto_fix).",
            },
        },
        "required": ["action"],
    },
}


def run(parameters=None, player=None, session_memory=None) -> str:
    params = parameters or {}
    action = str(params.get("action", "")).lower().strip()
    rel_path = str(params.get("file_path", "")).strip()
    content = str(params.get("content", ""))
    instruction = str(params.get("instruction", "")).strip()

    if action == "inspect":
        if not rel_path:
            return "Sir, provide file_path to inspect."
        target = (ROOT / rel_path).resolve()
        if not target.exists():
            return f"File not found: {rel_path}"
        text = target.read_text(encoding="utf-8", errors="ignore")
        return f"=== {rel_path} ({len(text.splitlines())} lines) ===\n{text[:2500]}"

    if action == "run_cmd":
        res = safe_sandbox.run_sandboxed_command(content)
        if res.get("blocked"):
            return f"Sandbox blocked command: {res['stderr']}"
        out = res["stdout"].strip() or res["stderr"].strip() or "(no output)"
        return f"Exit {res['returncode']}:\n{out[:1500]}"

    if action == "edit":
        if not rel_path:
            return "Sir, provide file_path to edit."
        res = safe_sandbox.safe_write_python(ROOT / rel_path, content)
        if res.get("ok"):
            return f"Safely updated {rel_path} (backup: {res.get('backup')})."
        return f"Edit failed: {res.get('error')}"

    if action == "auto_fix":
        if not rel_path or not instruction:
            return "Sir, provide both file_path and instruction for auto_fix."
        target = (ROOT / rel_path).resolve()
        if not target.exists():
            return f"File not found: {rel_path}"
        old_code = target.read_text(encoding="utf-8", errors="ignore")
        try:
            from core import gemini as g_mod
            tier = getattr(g_mod, "PRO", getattr(g_mod, "FAST", "fast"))
            prompt = (
                "Return ONLY the complete fixed Python code (no markdown fences). "
                f"Task: {instruction}\n\nCurrent code:\n{old_code}"
            )
            fixed = g_mod.text(prompt, tier=tier).strip().strip("`")
            if fixed.startswith("python"):
                fixed = fixed[6:].strip()
            res = safe_sandbox.safe_write_python(target, fixed)
            if res.get("ok"):
                return f"Deep Coder auto-fixed and verified {rel_path}."
            return f"Auto-fix rejected and rolled back: {res.get('error')}"
        except Exception as e:
            return f"Deep Coder auto_fix error: {e}"

    return f"Unsupported Deep Coder action: {action}"
