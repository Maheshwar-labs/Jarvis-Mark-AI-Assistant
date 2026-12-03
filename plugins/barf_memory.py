"""
Plugin - B.A.R.F. (Binarily Augmented Retro-Framing — Clipboard & Thought Time-Machine).

Strictly inside plugins/ (zero edits to main.py or ui.py).
100% Python 3.13 stdlib (Win32 ctypes clipboard + SQLite FTS5 WAL — ultra-light on CPU/RAM).

Capabilities:
  • start_watch : Starts lightweight background clipboard recorder (auto-tags URL, CODE, PATH, TEXT).
  • stop_watch  : Stops the background clipboard recorder.
  • capture     : Immediately snapshots current clipboard or saves a spoken thought/note.
  • recent      : Lists the most recent captured clipboard items & thoughts.
  • recall      : Searches saved memories by keyword or tag (URL/CODE/PATH/TEXT/NOTE).
  • restore     : Loads a specific memory ID back into the Windows clipboard (Ctrl+V ready).
"""
from __future__ import annotations

import ctypes
import hashlib
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import threading
import time
from typing import Any

try:
    from core.paths import data_dir as _data_dir
except ImportError:
    _data_dir = lambda: Path(__file__).resolve().parent.parent

ROOT_DIR = _data_dir()
DB_PATH = ROOT_DIR / "memory" / "barf_memories.db"

VOICE_CUE = (
    "[Voice Delivery: Speak with sleek Stark Industries holographic-lab polish — like Tony Stark "
    "running B.A.R.F. memory playback ('Memory reconstructed.', 'Restored to clipboard, Sir.'). "
    "Match the user's language (English, Hindi, or Hinglish) concisely.]"
)

PLUGIN: dict[str, Any] = {
    "level": "basic",
    "label": "B.A.R.F. (Clipboard Time-Machine)",
    "summary": "Infinite auto-tagged clipboard history & thought vault with instant FTS5 recall and 1-command clipboard restore.",
    "setup": [
        "Save as plugins/barf_memory.py inside plugins/.",
        "Speak naturally: 'BARF recorder start karo', 'BARF, recent copies dikhao', 'BARF, github link recall karo', or 'BARF, memory 3 restore karo'.",
    ],
    "name": "barf_memory",
    "description": (
        "B.A.R.F. (Clipboard & Thought Time-Machine): records clipboard history in the background "
        "(action='start_watch' / 'stop_watch'), captures current clipboard or a spoken note (action='capture'), "
        "lists recent memories (action='recent'), searches past copies/notes by keyword or tag (action='recall'), "
        "or restores a memory ID back to the Windows clipboard (action='restore')."
    ),
    "brief": "Infinite clipboard history, auto-tagging, instant keyword recall, and 1-command restore.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["start_watch", "stop_watch", "capture", "recent", "recall", "restore"],
                "description": "B.A.R.F. memory operation to execute.",
            },
            "query": {
                "type": "STRING",
                "description": "Keyword to search (for recall) or text/note to save (for capture).",
            },
            "memory_id": {
                "type": "INTEGER",
                "description": "Numeric memory ID to load back into clipboard (for restore).",
            },
            "limit": {
                "type": "INTEGER",
                "description": "Max items to show for recent/recall (default: 6).",
            },
        },
        "required": ["action"],
    },
}

# ── Fast Win32 Clipboard Helpers (Zero Subprocess Overhead for Polling) ──────

CF_UNICODETEXT = 13


def _read_clipboard_fast() -> str:
    if os.name != "nt":
        return ""
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.GetClipboardData.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]

    if not user32.OpenClipboard(None):
        return ""
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return ""
        try:
            return ctypes.wstring_at(ptr) or ""
        finally:
            kernel32.GlobalUnlock(handle)
    except Exception:
        return ""
    finally:
        user32.CloseClipboard()


def _write_clipboard(text: str) -> bool:
    if os.name != "nt":
        return False
    try:
        env = dict(os.environ)
        env["BARF_CLIP"] = text
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value $env:BARF_CLIP"],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=3,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return True
    except Exception:
        return False


# ── SQLite FTS5 Vault ────────────────────────────────────────────────────────

def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS memories ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "sha TEXT UNIQUE, tag TEXT, content TEXT, created_at REAL);"
    )
    conn.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5("
        "mem_id UNINDEXED, tag, content, tokenize='unicode61');"
    )
    return conn


def _classify(text: str, is_note: bool = False) -> str:
    if is_note:
        return "NOTE"
    s = text.strip()
    if re.match(r"^https?://\S+$", s, re.IGNORECASE):
        return "URL"
    if re.match(r"^[a-zA-Z]:\\[^\n]+$", s):
        return "PATH"
    if any(tok in s for tok in ("def ", "import ", "class ", "function ", "const ", "{", "=>", "SELECT ", "powershell")):
        return "CODE"
    return "TEXT"


def _store_memory(text: str, is_note: bool = False) -> tuple[int, str, bool]:
    clean = (text or "").strip()
    if not clean:
        return 0, "", False
    trimmed = clean[:20000]
    sha = hashlib.sha256(trimmed.encode("utf-8", errors="ignore")).hexdigest()
    tag = _classify(trimmed, is_note=is_note)
    now = time.time()

    conn = _connect()
    try:
        cur = conn.execute("SELECT id, tag FROM memories WHERE sha = ?;", (sha,))
        row = cur.fetchone()
        if row:
            conn.execute("UPDATE memories SET created_at = ? WHERE id = ?;", (now, row[0]))
            conn.commit()
            return int(row[0]), str(row[1]), False

        cur = conn.execute(
            "INSERT INTO memories(sha, tag, content, created_at) VALUES (?, ?, ?, ?);",
            (sha, tag, trimmed, now),
        )
        mid = int(cur.lastrowid or 0)
        conn.execute(
            "INSERT INTO memories_fts(mem_id, tag, content) VALUES (?, ?, ?);",
            (mid, tag, trimmed),
        )
        # Keep vault lean (max 1000 recent memories)
        conn.execute(
            "DELETE FROM memories WHERE id NOT IN (SELECT id FROM memories ORDER BY created_at DESC LIMIT 1000);"
        )
        conn.commit()
        return mid, tag, True
    finally:
        conn.close()


# ── Background Watcher ───────────────────────────────────────────────────────

_WATCH_LOCK = threading.Lock()
_WATCH_STOP: threading.Event | None = None
_WATCH_THREAD: threading.Thread | None = None


def _start_watch() -> str:
    global _WATCH_STOP, _WATCH_THREAD
    with _WATCH_LOCK:
        if _WATCH_THREAD is not None and _WATCH_THREAD.is_alive():
            return f"[B.A.R.F. RECORDER ALREADY ACTIVE]\nBackground clipboard memory capture chal raha hai.\n{VOICE_CUE}"

        stop_ev = threading.Event()
        _WATCH_STOP = stop_ev

        def _loop() -> None:
            last_sha = ""
            while not stop_ev.is_set():
                try:
                    txt = _read_clipboard_fast().strip()
                    if txt:
                        sha = hashlib.sha256(txt[:20000].encode("utf-8", errors="ignore")).hexdigest()
                        if sha != last_sha:
                            last_sha = sha
                            _store_memory(txt, is_note=False)
                except Exception:
                    pass
                stop_ev.wait(1.5)

        t = threading.Thread(target=_loop, name="barf-clipboard-watcher", daemon=True)
        _WATCH_THREAD = t
        t.start()

    return (
        f"[B.A.R.F. MEMORY RECORDER ONLINE]\n"
        f"Background clipboard capture active (1.5s Win32 poll, ~0% CPU). Har Ctrl+C ab auto-save hoga.\n{VOICE_CUE}"
    )


def _stop_watch() -> str:
    global _WATCH_STOP, _WATCH_THREAD
    with _WATCH_LOCK:
        if _WATCH_STOP is not None:
            _WATCH_STOP.set()
        _WATCH_STOP = None
        _WATCH_THREAD = None
    return f"[B.A.R.F. RECORDER PAUSED]\nBackground clipboard watcher safely stopped.\n{VOICE_CUE}"


def _preview(text: str, width: int = 85) -> str:
    one_line = " ".join(text.splitlines()).strip()
    return (one_line[:width] + "...") if len(one_line) > width else one_line


def _capture(query: str) -> str:
    if query:
        mid, tag, is_new = _store_memory(query, is_note=True)
        status = "Saved" if is_new else "Updated"
        return f"[B.A.R.F. THOUGHT {status.upper()} :: #{mid} ({tag})]\n\"{_preview(query)}\"\n{VOICE_CUE}"

    clip = _read_clipboard_fast().strip()
    if not clip:
        return f"B.A.R.F.: Clipboard abhi khaali hai aur koi note bhi nahi diya gaya.\n{VOICE_CUE}"
    mid, tag, is_new = _store_memory(clip, is_note=False)
    status = "Captured" if is_new else "Already in Vault"
    return f"[B.A.R.F. CLIPBOARD {status.upper()} :: #{mid} ({tag})]\n\"{_preview(clip)}\"\n{VOICE_CUE}"


def _recent(limit: int = 6) -> str:
    conn = _connect()
    try:
        cur = conn.execute(
            "SELECT id, tag, content, created_at FROM memories ORDER BY created_at DESC LIMIT ?;",
            (max(1, min(15, limit)),),
        )
        rows = cur.fetchall()
    finally:
        conn.close()

    if not rows:
        return f"B.A.R.F.: Vault abhi khaali hai. 'BARF recorder start karo' ya 'capture' chalao.\n{VOICE_CUE}"

    lines = [
        f"- #{mid} [{tag}] ({time.strftime('%H:%M', time.localtime(ts))}): {_preview(cnt)}"
        for mid, tag, cnt, ts in rows
    ]
    return f"[B.A.R.F. RECENT MEMORIES — TOP {len(rows)}]\n" + "\n".join(lines) + f"\n{VOICE_CUE}"


def _recall(query: str, limit: int = 6) -> str:
    q = (query or "").strip()
    if not q:
        return _recent(limit=limit)

    conn = _connect()
    rows: list[tuple[int, str, str, float]] = []
    try:
        safe_q = " ".join(w for w in q.replace('"', " ").split() if len(w) > 1)
        if safe_q:
            try:
                cur = conn.execute(
                    "SELECT m.id, m.tag, m.content, m.created_at "
                    "FROM memories_fts f JOIN memories m ON m.id = f.mem_id "
                    "WHERE memories_fts MATCH ? ORDER BY m.created_at DESC LIMIT ?;",
                    (safe_q, max(1, min(15, limit))),
                )
                rows = cur.fetchall()
            except Exception:
                pass
        if not rows:
            cur = conn.execute(
                "SELECT id, tag, content, created_at FROM memories "
                "WHERE lower(content) LIKE ? OR lower(tag) = ? "
                "ORDER BY created_at DESC LIMIT ?;",
                (f"%{q.lower()}%", q.lower(), max(1, min(15, limit))),
            )
            rows = cur.fetchall()
    finally:
        conn.close()

    if not rows:
        return f"B.A.R.F.: '{q}' se related koi saved memory nahi mili.\n{VOICE_CUE}"

    lines = [
        f"- #{mid} [{tag}] ({time.strftime('%d %b %H:%M', time.localtime(ts))}): {_preview(cnt)}"
        for mid, tag, cnt, ts in rows
    ]
    return f"[B.A.R.F. MEMORY RECALL :: '{q}' ({len(rows)} HITS)]\n" + "\n".join(lines) + f"\n{VOICE_CUE}"


def _restore(memory_id: int) -> str:
    if memory_id <= 0:
        return f"B.A.R.F.: Valid memory ID batao (e.g. memory_id=1).\n{VOICE_CUE}"
    conn = _connect()
    try:
        cur = conn.execute("SELECT tag, content FROM memories WHERE id = ?;", (memory_id,))
        row = cur.fetchone()
    finally:
        conn.close()

    if not row:
        return f"B.A.R.F.: Memory #{memory_id} vault mein nahi mili.\n{VOICE_CUE}"

    tag, content = str(row[0]), str(row[1])
    ok = _write_clipboard(content)
    if not ok:
        return f"B.A.R.F.: Memory #{memory_id} mil gayi, par clipboard par write fail hua.\n{VOICE_CUE}"
    return f"[B.A.R.F. RESTORED :: #{memory_id} ({tag})]\nClipboard par load ho gaya (Ctrl+V ready): \"{_preview(content)}\"\n{VOICE_CUE}"


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "recent").strip().lower()
        query = str(p.get("query") or p.get("text") or "").strip()
        try:
            memory_id = int(p.get("memory_id") or 0)
        except Exception:
            memory_id = 0
        try:
            limit = int(p.get("limit") or 6)
        except Exception:
            limit = 6

        if action == "start_watch":
            return _start_watch()
        if action == "stop_watch":
            return _stop_watch()
        if action == "capture":
            return _capture(query)
        if action == "recent":
            return _recent(limit=limit)
        if action == "recall":
            return _recall(query=query, limit=limit)
        if action == "restore":
            return _restore(memory_id=memory_id)

        return f"B.A.R.F.: Unknown action '{action}'.\n{VOICE_CUE}"
    except Exception as exc:
        return f"B.A.R.F. error ({type(exc).__name__}): {exc}"