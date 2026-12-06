from __future__ import annotations

import ast
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

_BLOCKED = re.compile(
    r"\b(format|diskpart|cipher\s+/w|bcdedit|reg\s+delete|rd\s+/s\s+/q\s+c:\\|remove-item\s+.*-recurse.*c:\\|shutdown\s+/[srph])\b",
    re.IGNORECASE,
)


def run_sandboxed_command(command: str, timeout: float = 15.0) -> dict[str, Any]:
    cmd = (command or "").strip()
    if not cmd:
        return {"blocked": True, "stdout": "", "stderr": "Empty command.", "returncode": 1}
    if _BLOCKED.search(cmd):
        return {"blocked": True, "stdout": "", "stderr": "Destructive command blocked.", "returncode": 1}
    try:
        proc = subprocess.run(
            ["cmd.exe", "/d", "/s", "/c", cmd],
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return {
            "blocked": False,
            "stdout": proc.stdout or "",
            "stderr": proc.stderr or "",
            "returncode": proc.returncode,
        }
    except Exception as exc:
        return {"blocked": False, "stdout": "", "stderr": str(exc), "returncode": 1}


def safe_write_python(target: Path | str, content: str) -> dict[str, Any]:
    path = Path(target)
    try:
        ast.parse(content, filename=str(path))
    except SyntaxError as exc:
        return {"ok": False, "backup": None, "error": f"SyntaxError line {exc.lineno}: {exc.msg}"}

    backup_path = path.with_suffix(path.suffix + ".bak")
    had_original = path.exists()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if had_original:
            shutil.copy2(path, backup_path)
        path.write_text(content, encoding="utf-8")
        return {"ok": True, "backup": str(backup_path) if had_original else None, "error": None}
    except Exception as exc:
        if had_original and backup_path.exists():
            shutil.copy2(backup_path, path)
        return {"ok": False, "backup": str(backup_path) if had_original else None, "error": str(exc)}