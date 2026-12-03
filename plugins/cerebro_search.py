"""
Plugin - X-Men Cerebro (Professor X Instant PC-Wide Telepathic File & Content Finder).

Strictly inside plugins/ (zero edits to main.py or ui.py).
100% Python stdlib (SQLite FTS5 + WAL mode — ultra-fast, lightweight on 8GB RAM).

Capabilities:
  • scan_mind : Indexes Desktop, Downloads, Documents, and Jarvis root into memory/cerebro_index.db.
  • locate    : Millisecond search by filename, extension, or text/code content.
  • recent    : Lists the most recently modified/downloaded files across indexed folders.
  • open_hit  : Locates and directly opens the top matching file on Windows.
"""
from __future__ import annotations

import os
from pathlib import Path
import sqlite3
import time
from typing import Any

try:
    from core.paths import data_dir as _data_dir
except ImportError:
    _data_dir = lambda: Path(__file__).resolve().parent.parent

ROOT_DIR = _data_dir()
DB_PATH = ROOT_DIR / "memory" / "cerebro_index.db"

TEXT_EXTS: set[str] = {".py", ".txt", ".md", ".json", ".html", ".css", ".js", ".bat", ".ps1", ".csv", ".xml"}
SKIP_DIRS: set[str] = {
    ".git", "__pycache__", "node_modules", "venv", ".venv", "dist", "build",
    "$recycle.bin", "appdata", "site-packages", ".vscode", ".idea",
}

VOICE_CUE = (
    "[Voice Delivery: Speak as Professor Charles Xavier using Cerebro — calm, telepathic, "
    "wise, and reassuring ('Cerebro is online.', 'I have located it.'). "
    "Match the user's language (English, Hindi, or Hinglish) concisely.]"
)

PLUGIN: dict[str, Any] = {
    "level": "basic",
    "label": "X-Men Cerebro (PC Search)",
    "summary": "Millisecond offline PC-wide file & code search across Desktop, Downloads, Documents, and Projects.",
    "setup": [
        "Save as plugins/cerebro_search.py inside plugins/.",
        "Speak naturally: 'Cerebro, mera PC scan karo', 'Cerebro, kimoyo file dhoondho', 'Cerebro, recent files dikhao', or 'Cerebro, holodex_hub kholo'.",
    ],
    "name": "cerebro_search",
    "description": (
        "X-Men Cerebro (Professor X instant PC-wide file & content finder): "
        "indexes Desktop, Downloads, Documents, and Jarvis folders into a fast SQLite FTS5 index (action='scan_mind'), "
        "searches files by name, extension, or content in milliseconds (action='locate'), "
        "shows most recently modified/downloaded files (action='recent'), "
        "or finds and directly opens the top matching file (action='open_hit')."
    ),
    "brief": "Instant offline PC-wide file, code, and recent-file finder.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["scan_mind", "locate", "recent", "open_hit"],
                "description": "Cerebro telepathic search operation.",
            },
            "query": {
                "type": "STRING",
                "description": "Filename, extension (e.g. 'pdf'), or keyword to locate/open.",
            },
            "limit": {
                "type": "INTEGER",
                "description": "Max results to return (default: 8).",
            },
        },
        "required": ["action"],
    },
}


def _default_roots() -> list[Path]:
    home = Path.home()
    cands = [
        home / "Desktop",
        home / "Downloads",
        home / "Documents",
        ROOT_DIR,
    ]
    seen: set[str] = set()
    out: list[Path] = []
    for p in cands:
        if p.is_dir():
            rp = str(p.resolve()).lower()
            if rp not in seen:
                seen.add(rp)
                out.append(p.resolve())
    return out


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS files ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "path TEXT UNIQUE, name TEXT, ext TEXT, size INTEGER, mtime REAL);"
    )
    conn.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS files_fts USING fts5("
        "path, name, ext, snippet, tokenize='unicode61');"
    )
    return conn


def _scan_mind() -> str:
    t0 = time.perf_counter()
    roots = _default_roots()
    conn = _connect()
    indexed = 0
    max_files = 4000

    try:
        conn.execute("DELETE FROM files;")
        conn.execute("DELETE FROM files_fts;")

        for root in roots:
            root_depth = len(root.parts)
            for dirpath, dirnames, filenames in os.walk(root):
                cur_p = Path(dirpath)
                # Keep depth <= 4 so scan stays super fast
                if len(cur_p.parts) - root_depth >= 4:
                    dirnames[:] = []
                else:
                    dirnames[:] = [d for d in dirnames if d.lower() not in SKIP_DIRS and not d.startswith(".")]

                for fn in filenames:
                    if fn.startswith("."):
                        continue
                    fp = cur_p / fn
                    try:
                        st = fp.stat()
                        ext = fp.suffix.lower()
                        snippet = ""
                        if ext in TEXT_EXTS and st.st_size <= 120_000:
                            snippet = fp.read_text(encoding="utf-8", errors="ignore")[:3000]

                        p_str = str(fp)
                        conn.execute(
                            "INSERT OR REPLACE INTO files(path, name, ext, size, mtime) VALUES (?, ?, ?, ?, ?)",
                            (p_str, fn, ext, int(st.st_size), float(st.st_mtime)),
                        )
                        conn.execute(
                            "INSERT INTO files_fts(path, name, ext, snippet) VALUES (?, ?, ?, ?)",
                            (p_str, fn, ext.lstrip("."), snippet),
                        )
                        indexed += 1
                        if indexed >= max_files:
                            break
                    except Exception:
                        continue
                if indexed >= max_files:
                    break
            if indexed >= max_files:
                break
        conn.commit()
    finally:
        conn.close()

    ms = int((time.perf_counter() - t0) * 1000)
    names = ", ".join(r.name for r in roots)
    return (
        f"[CEREBRO TELEPATHIC INDEX COMPLETE]\n"
        f"Mapped {indexed} files across [{names}] in {ms} ms.\n{VOICE_CUE}"
    )


def _fmt_size(sz: int) -> str:
    if sz >= 1024 * 1024:
        return f"{sz / (1024 * 1024):.1f} MB"
    return f"{max(1, sz // 1024)} KB"


def _search_rows(query: str, limit: int = 8) -> list[tuple[str, str, int, float]]:
    if not DB_PATH.is_file():
        _scan_mind()

    q = (query or "").strip()
    if not q:
        return []

    conn = _connect()
    rows: list[tuple[str, str, int, float]] = []
    try:
        # 1. Fast filename/path LIKE match first
        cur = conn.execute(
            "SELECT path, name, size, mtime FROM files "
            "WHERE lower(name) LIKE ? OR lower(ext) = ? "
            "ORDER BY mtime DESC LIMIT ?;",
            (f"%{q.lower()}%", f".{q.lower().lstrip('.')}", limit),
        )
        rows = cur.fetchall()

        # 2. If fewer than limit, expand via FTS5 content/snippet search
        if len(rows) < limit:
            seen = {r[0] for r in rows}
            safe_q = " ".join(w for w in q.replace('"', " ").split() if len(w) > 1)
            if safe_q:
                try:
                    fcur = conn.execute(
                        "SELECT f.path, f.name, f.size, f.mtime "
                        "FROM files_fts fts JOIN files f ON f.path = fts.path "
                        "WHERE files_fts MATCH ? LIMIT ?;",
                        (safe_q, limit),
                    )
                    for r in fcur.fetchall():
                        if r[0] not in seen:
                            rows.append(r)
                            seen.add(r[0])
                except Exception:
                    pass
    finally:
        conn.close()

    return rows[:limit]


def _locate(query: str, limit: int = 8) -> str:
    q = (query or "").strip()
    if not q:
        return f"Cerebro: Kis file ya keyword ko dhoondhna hai? Naam batao.\n{VOICE_CUE}"

    rows = _search_rows(q, limit=max(1, min(15, limit)))
    if not rows:
        return f"Cerebro: '{q}' se matching koi file nahi mili. Ek baar 'scan_mind' chala kar index refresh karo.\n{VOICE_CUE}"

    lines = [
        f"- {name} ({_fmt_size(sz)}) -> {path}"
        for path, name, sz, _mt in rows
    ]
    return (
        f"[CEREBRO LOCATED — {len(rows)} MATCHES FOR '{q}']\n"
        + "\n".join(lines)
        + f"\n{VOICE_CUE}"
    )


def _recent(limit: int = 8) -> str:
    if not DB_PATH.is_file():
        _scan_mind()
    conn = _connect()
    try:
        cur = conn.execute(
            "SELECT path, name, size, mtime FROM files ORDER BY mtime DESC LIMIT ?;",
            (max(1, min(15, limit)),),
        )
        rows = cur.fetchall()
    finally:
        conn.close()

    if not rows:
        return f"Cerebro: Index khaali hai. Pehle 'scan_mind' chalao.\n{VOICE_CUE}"

    lines = [
        f"- {name} ({_fmt_size(sz)}) | {time.strftime('%d %b %H:%M', time.localtime(mt))} -> {path}"
        for path, name, sz, mt in rows
    ]
    return f"[CEREBRO RECENT FILES — TOP {len(rows)}]\n" + "\n".join(lines) + f"\n{VOICE_CUE}"


def _open_hit(query: str) -> str:
    rows = _search_rows(query, limit=1)
    if not rows:
        return f"Cerebro: '{query}' open karne ke liye koi matching file nahi mili.\n{VOICE_CUE}"

    target = Path(rows[0][0])
    if not target.is_file():
        return f"Cerebro: File move ya delete ho chuki hai — {target.name}\n{VOICE_CUE}"

    try:
        os.startfile(str(target))  # type: ignore[attr-defined]
        return f"[CEREBRO TELEPATHIC LAUNCH]\nOpened: {target.name} ({target})\n{VOICE_CUE}"
    except Exception as exc:
        return f"Cerebro: File open nahi ho payi ({exc}).\n{VOICE_CUE}"


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "locate").strip().lower()
        query = str(p.get("query") or p.get("text") or "").strip()
        try:
            limit = int(p.get("limit") or 8)
        except Exception:
            limit = 8

        if action == "scan_mind":
            return _scan_mind()
        if action == "locate":
            return _locate(query=query, limit=limit)
        if action == "recent":
            return _recent(limit=limit)
        if action == "open_hit":
            return _open_hit(query=query)

        return f"Cerebro: Unknown action '{action}'.\n{VOICE_CUE}"
    except Exception as exc:
        return f"Cerebro error ({type(exc).__name__}): {exc}"