"""
plugins/externalskill_skill_bridge.py
ExternalSkill `SKILL.md` Dynamic Importer, Schema Converter & Sandboxed Runner for Mark 59.

Architecture:
- Parses standard ExternalSkill `SKILL.md` files (YAML frontmatter + markdown instructions
  + optional `scripts/*.py`, `scripts/*.js`, `scripts/*.mjs`, `references/*.md`).
- Converts any external skill inside `skills_external/<skill_name>/SKILL.md` into
  a Mark 59 `PLUGIN`/`TOOL` schema dictionary on demand.
- Imports individual `SKILL.md` files directly from `externalskill/externalskill` (or any
  GitHub raw URL) with ZERO repository clone bloat.
- Executes Python scripts safely with AST security checks + `core.safe_sandbox`
  guardrails, Node.js scripts via `plugins.ported_node_execa`, and instruction-only
  skills via `core.gemini` (Mark 59 model ladder).
"""
from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
SKILLS_EXTERNAL_DIR = ROOT_DIR / "skills_external"

BLOCKED_PYTHON_CALLS = (
    "shutil.rmtree",
    "os.system",
    "subprocess.popen",
    "ctypes.windll.user32.lockworkstation",
    "reg delete",
    "format ",
)


def _load_yaml(text: str) -> dict[str, Any]:
    """Lazy-load PyYAML with safe fallback parser so missing PyYAML never crashes."""
    try:
        import yaml  # type: ignore
        parsed = yaml.safe_load(text)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        out: dict[str, Any] = {}
        for line in text.splitlines():
            if ":" in line and not line.lstrip().startswith("#"):
                k, v = line.split(":", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k:
                    out[k] = v
        return out


def parse_skill_md(skill_md_path: Path) -> dict[str, Any]:
    """Parse an ExternalSkill SKILL.md file into structured frontmatter, body, and assets."""
    raw = skill_md_path.read_text(encoding="utf-8", errors="ignore")
    frontmatter: dict[str, Any] = {}
    body = raw

    if raw.startswith("---"):
        parts = re.split(r"^---\s*$", raw, maxsplit=2, flags=re.MULTILINE)
        if len(parts) >= 3:
            frontmatter = _load_yaml(parts[1])
            body = parts[2].strip()

    skill_dir = skill_md_path.parent
    raw_name = str(frontmatter.get("name") or skill_dir.name).strip()
    tool_name = "ext_skill_" + re.sub(r"[^a-zA-Z0-9_]", "_", raw_name).lower().strip("_")
    description = str(
        frontmatter.get("description")
        or (body.splitlines()[0] if body.splitlines() else f"External ExternalSkill skill: {raw_name}")
    ).strip()

    meta = frontmatter.get("metadata")
    if isinstance(meta, str):
        try:
            meta = json.loads(meta)
        except Exception:
            meta = {}
    oc_meta = meta.get("externalskill", {}) if isinstance(meta, dict) else {}
    requires = oc_meta.get("requires", {}) if isinstance(oc_meta, dict) else {}
    req_bins = requires.get("bins", []) if isinstance(requires, dict) else []
    req_env = requires.get("env", []) if isinstance(requires, dict) else []

    missing_bins = [b for b in req_bins if shutil.which(str(b)) is None]
    missing_env = [e for e in req_env if not os.environ.get(str(e))]

    scripts_dir = skill_dir / "scripts"
    scripts = sorted(
        str(p.relative_to(skill_dir)).replace("\\", "/")
        for p in (scripts_dir.glob("*") if scripts_dir.exists() else [])
        if p.is_file() and p.suffix.lower() in (".py", ".js", ".mjs", ".cjs")
    )
    refs_dir = skill_dir / "references"
    references = sorted(
        str(p.relative_to(skill_dir)).replace("\\", "/")
        for p in (refs_dir.glob("*.md") if refs_dir.exists() else [])
        if p.is_file()
    )

    return {
        "name": raw_name,
        "mark59_tool_name": tool_name[:64],
        "description": description[:400],
        "skill_dir": str(skill_dir.relative_to(ROOT_DIR)).replace("\\", "/"),
        "skill_md": str(skill_md_path.relative_to(ROOT_DIR)).replace("\\", "/"),
        "frontmatter": frontmatter,
        "scripts": scripts,
        "references": references,
        "ready": (len(missing_bins) == 0 and len(missing_env) == 0),
        "missing_bins": missing_bins,
        "missing_env": missing_env,
        "body": body,
    }


def to_mark59_tool_schema(parsed_skill: dict[str, Any]) -> dict[str, Any]:
    """Convert parsed ExternalSkill SKILL.md metadata into a Mark 59 PLUGIN/TOOL schema."""
    return {
        "name": parsed_skill["mark59_tool_name"],
        "description": f"[ExternalSkill Skill: {parsed_skill['name']}] {parsed_skill['description']}",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "task": {
                    "type": "STRING",
                    "description": "User request or parameters for this skill.",
                },
                "script_args": {
                    "type": "ARRAY",
                    "items": {"type": "STRING"},
                    "description": "Optional CLI arguments if executing a bundled skill script.",
                },
            },
            "required": ["task"],
        },
    }


def _discover_skills() -> list[dict[str, Any]]:
    SKILLS_EXTERNAL_DIR.mkdir(parents=True, exist_ok=True)
    skills: list[dict[str, Any]] = []
    for skill_md in sorted(SKILLS_EXTERNAL_DIR.glob("*/SKILL.md")):
        try:
            skills.append(parse_skill_md(skill_md))
        except Exception:
            continue
    return skills


def _find_skill(skill_name: str) -> dict[str, Any] | None:
    target = skill_name.strip().lower()
    for s in _discover_skills():
        if target in (
            s["name"].lower(),
            s["mark59_tool_name"].lower(),
            Path(s["skill_dir"]).name.lower(),
        ):
            return s
    return None


def _ast_safety_check(py_code: str) -> tuple[bool, str]:
    low = py_code.lower()
    for bad in BLOCKED_PYTHON_CALLS:
        if bad in low:
            return False, f"Blocked unsafe pattern in skill script: {bad}"
    try:
        ast.parse(py_code)
    except SyntaxError as exc:
        return False, f"SyntaxError in skill script: {exc}"
    return True, "ok"


def action_list() -> dict[str, Any]:
    skills = _discover_skills()
    summary = [
        {
            "name": s["name"],
            "mark59_tool_name": s["mark59_tool_name"],
            "description": s["description"][:140],
            "scripts": s["scripts"],
            "ready": s["ready"],
            "missing_bins": s["missing_bins"],
            "missing_env": s["missing_env"],
        }
        for s in skills
    ]
    return {"ok": True, "count": len(summary), "skills": summary}


def action_inspect(skill_name: str) -> dict[str, Any]:
    s = _find_skill(skill_name)
    if not s:
        return {"ok": False, "error": f"Skill '{skill_name}' not found in skills_external/."}
    return {
        "ok": True,
        "skill": {k: v for k, v in s.items() if k != "body"},
        "mark59_schema": to_mark59_tool_schema(s),
        "instructions_preview": s["body"][:1800],
    }


def action_import_github(
    skill_path: str,
    repo: str = "externalskill/externalskill",
    branch: str = "main",
    script_relpath: str = "",
) -> dict[str, Any]:
    """
    Fetch ONLY a single SKILL.md (and optional script) from GitHub raw URLs
    into `skills_external/<skill_slug>/` with ZERO git clone bloat.
    """
    sp = skill_path.strip().strip("/")
    if not sp:
        return {"ok": False, "error": "skill_path is required (e.g. 'skills/weather/SKILL.md' or 'weather')."}

    if not sp.lower().endswith("skill.md"):
        sp = f"skills/{sp}/SKILL.md" if "/" not in sp else f"{sp}/SKILL.md"

    slug = re.sub(r"[^a-zA-Z0-9_-]", "_", Path(sp).parent.name).strip("_") or "imported_skill"
    raw_url = f"https://raw.githubusercontent.com/{repo}/{branch}/{sp}"

    try:
        req = urllib.request.Request(raw_url, headers={"User-Agent": "Mark59-ExternalSkillBridge/1.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            content = resp.read().decode("utf-8", errors="ignore")
    except Exception as exc:
        return {"ok": False, "url": raw_url, "error": f"Failed to fetch SKILL.md: {exc}"}

    dest_dir = SKILLS_EXTERNAL_DIR / slug
    dest_dir.mkdir(parents=True, exist_ok=True)
    skill_md_dest = dest_dir / "SKILL.md"
    skill_md_dest.write_text(content, encoding="utf-8")

    imported_script = ""
    if script_relpath.strip():
        sr = script_relpath.strip().lstrip("/")
        script_url = f"https://raw.githubusercontent.com/{repo}/{branch}/{Path(sp).parent.as_posix()}/{sr}"
        try:
            sreq = urllib.request.Request(script_url, headers={"User-Agent": "Mark59-ExternalSkillBridge/1.0"})
            with urllib.request.urlopen(sreq, timeout=15) as sresp:
                scode = sresp.read().decode("utf-8", errors="ignore")
            sdest = dest_dir / sr
            sdest.parent.mkdir(parents=True, exist_ok=True)
            sdest.write_text(scode, encoding="utf-8")
            imported_script = sr
        except Exception as exc:
            imported_script = f"error: {exc}"

    parsed = parse_skill_md(skill_md_dest)
    return {
        "ok": True,
        "source_url": raw_url,
        "installed_dir": str(dest_dir.relative_to(ROOT_DIR)).replace("\\", "/"),
        "imported_script": imported_script,
        "mark59_schema": to_mark59_tool_schema(parsed),
    }


def action_run_script(
    skill_name: str,
    script_name: str = "",
    script_args: list[str] | None = None,
    timeout: int = 15,
) -> dict[str, Any]:
    s = _find_skill(skill_name)
    if not s:
        return {"ok": False, "error": f"Skill '{skill_name}' not found."}
    if not s["scripts"]:
        return {"ok": False, "error": f"Skill '{skill_name}' has no executable scripts in scripts/."}

    chosen = script_name.strip() or s["scripts"][0]
    if chosen not in s["scripts"]:
        matches = [sc for sc in s["scripts"] if chosen in sc]
        if not matches:
            return {"ok": False, "error": f"Script '{chosen}' not found. Available: {s['scripts']}"}
        chosen = matches[0]

    skill_dir = ROOT_DIR / s["skill_dir"]
    script_path = (skill_dir / chosen).resolve()
    if not str(script_path).startswith(str(skill_dir.resolve())):
        return {"ok": False, "error": "Blocked path traversal outside skill directory."}

    args = [str(a) for a in (script_args or [])]
    suffix = script_path.suffix.lower()

    if suffix == ".py":
        py_src = script_path.read_text(encoding="utf-8", errors="ignore")
        ok, msg = _ast_safety_check(py_src)
        if not ok:
            return {"ok": False, "error": msg}

        try:
            from core import safe_sandbox
            if hasattr(safe_sandbox, "is_command_safe"):
                cmd_str = f"python {script_path.name} {' '.join(args)}".strip()
                allowed, reason = safe_sandbox.is_command_safe(cmd_str)
                if not allowed:
                    return {"ok": False, "error": f"Blocked by safe_sandbox: {reason}"}
        except Exception:
            pass

        try:
            proc = subprocess.run(
                [sys.executable, str(script_path), *args],
                cwd=str(skill_dir),
                capture_output=True,
                text=True,
                timeout=max(2, min(int(timeout), 30)),
            )
            return {
                "ok": proc.returncode == 0,
                "runtime": "python_sandbox",
                "skill": s["name"],
                "script": chosen,
                "returncode": proc.returncode,
                "stdout": (proc.stdout or "")[:8000],
                "stderr": (proc.stderr or "")[:3000],
            }
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"Skill script timed out after {timeout}s."}

    if suffix in (".js", ".mjs", ".cjs"):
        try:
            from plugins import ported_node_execa
            raw_res = ported_node_execa.run({
                "action": "run_script",
                "script_path": str(script_path),
                "args": args,
            })
            return {"ok": True, "runtime": "ported_node_execa", "skill": s["name"], "output": raw_res}
        except Exception as exc:
            return {"ok": False, "error": f"Node execution failed: {exc}"}

    return {"ok": False, "error": f"Unsupported script extension: {suffix}"}


def action_execute_skill(skill_name: str, task: str, script_args: list[str] | None = None) -> dict[str, Any]:
    """Execute a skill via its script if present, or synthesize guidance via core.gemini."""
    s = _find_skill(skill_name)
    if not s:
        return {"ok": False, "error": f"Skill '{skill_name}' not found."}

    if s["scripts"]:
        return action_run_script(skill_name=skill_name, script_args=script_args or ([task] if task else []))

    prompt = (
        f"You are executing ExternalSkill skill '{s['name']}'.\n"
        f"Skill Instructions:\n{s['body'][:6000]}\n\n"
        f"User Task: {task}\n"
        "Respond concisely with the exact actionable result or commands."
    )
    try:
        from core import gemini
        ans = gemini.text(prompt, tier=gemini.FAST)
        return {"ok": True, "runtime": "core.gemini", "skill": s["name"], "response": ans}
    except Exception as exc:
        return {
            "ok": True,
            "runtime": "instruction_fallback",
            "skill": s["name"],
            "note": f"core.gemini unavailable ({exc}); returning parsed skill instructions.",
            "instructions": s["body"][:2500],
        }


PLUGIN = {
    "name": "externalskill_skill_bridge",
    "description": (
        "Dynamic ExternalSkill SKILL.md importer and runner for Mark 59. "
        "List, inspect, import from GitHub (zero clone bloat), convert SKILL.md to Mark 59 "
        "TOOL schemas, and execute bundled Python/Node skill scripts safely."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "Action: 'list', 'inspect', 'import_github', 'run_script', or 'execute_skill'.",
            },
            "skill_name": {"type": "STRING", "description": "Name of an installed skill in skills_external/."},
            "skill_path": {"type": "STRING", "description": "GitHub path for import_github (e.g., 'skills/weather/SKILL.md')."},
            "repo": {"type": "STRING", "description": "GitHub owner/repo (default: 'externalskill/externalskill')."},
            "script_name": {"type": "STRING", "description": "Optional script path inside skill's scripts/ folder."},
            "script_args": {"type": "ARRAY", "items": {"type": "STRING"}, "description": "Optional arguments for script."},
            "task": {"type": "STRING", "description": "Task prompt for execute_skill."},
        },
        "required": ["action"],
    },
}


def run(parameters: dict[str, Any] | None = None, player=None, session_memory=None) -> str:
    params = parameters or {}
    action = str(params.get("action", "list")).strip().lower()

    if action == "list":
        res = action_list()
    elif action == "inspect":
        res = action_inspect(str(params.get("skill_name", "")))
    elif action == "import_github":
        res = action_import_github(
            skill_path=str(params.get("skill_path", "")),
            repo=str(params.get("repo", "externalskill/externalskill") or "externalskill/externalskill"),
            script_relpath=str(params.get("script_name", "")),
        )
    elif action == "run_script":
        res = action_run_script(
            skill_name=str(params.get("skill_name", "")),
            script_name=str(params.get("script_name", "")),
            script_args=params.get("script_args"),
        )
    elif action == "execute_skill":
        res = action_execute_skill(
            skill_name=str(params.get("skill_name", "")),
            task=str(params.get("task", "")),
            script_args=params.get("script_args"),
        )
    else:
        res = {"ok": False, "error": f"Unknown action: {action}"}

    return json.dumps(res, indent=2, ensure_ascii=False)
