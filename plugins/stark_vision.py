"""
Plugin - Stark Vision (V.I.S.I.O.N. — Mind Stone Screen & Local Knowledge Engine).

Strictly inside plugins/ (zero edits to main.py or ui.py).
Capabilities:
  • scan_screen  : Captures live screen and analyzes errors, code, or diagrams via Gemini Flash.
  • index_vault  : Indexes local .py / .txt / .md files into a fast SQLite FTS5 Mind Stone Vault.
  • search_vault : Instant offline search across indexed notes & code with Vision synthesis.
  • consult      : Calm, philosophical Vision counsel (counterbalance to Ultron).
"""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any

from google import genai
from google.genai import types

try:
    from core.paths import data_dir as _data_dir
except ImportError:
    _data_dir = lambda: Path(__file__).resolve().parent.parent

VAULT_DB = _data_dir() / "memory" / "stark_vision_vault.db"
MODELS: tuple[str, ...] = ("gemini-3.8-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash")
INDEX_EXTS: set[str] = {".py", ".txt", ".md", ".json", ".bat", ".ps1"}
SKIP_DIRS: set[str] = {".git", "__pycache__", "node_modules", "venv", ".venv", "dist", "build"}

VISION_SYSTEM_PROMPT = (
    "You are V.I.S.I.O.N., the synthezoid powered by the Mind Stone. "
    "Speak with calm, deep, dignified clarity and quiet wisdom — the philosophical counterbalance to Ultron's arrogance. "
    "Match the user's language (English, Hindi, or Romanized Hinglish). Be concise, precise, and practically helpful."
)

PLUGIN: dict[str, Any] = {
    "level": "basic",
    "label": "Stark Vision (Mind Stone)",
    "summary": "Live screen error/diagram analyzer + ultra-fast local SQLite Mind Stone Vault for notes and code.",
    "setup": [
        "Save as plugins/stark_vision.py inside plugins/.",
        "Speak naturally: 'Vision, meri screen dekho aur error batao', 'Vision, mere project files index karo', or 'Vision, vault mein edge-tts dhoondho'.",
    ],
    "name": "stark_vision",
    "description": (
        "V.I.S.I.O.N. (Mind Stone Engine): analyzes the user's live desktop screen (code errors, tracebacks, "
        "diagrams, UI) using action='scan_screen', indexes local project/study files into an offline SQLite vault "
        "(action='index_vault'), searches local files instantly (action='search_vault'), or provides calm philosophical "
        "engineering counsel (action='consult'). Use whenever the user asks Vision to look at the screen or search local notes/code."
    ),
    "brief": "Live screen analysis + offline SQLite Mind Stone Vault for code and notes.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["scan_screen", "index_vault", "search_vault", "consult"],
                "description": (
                    "scan_screen: capture current screen and analyze what is visible; "
                    "index_vault: scan a folder into the Mind Stone SQLite vault; "
                    "search_vault: search indexed local code/notes; "
                    "consult: ask Vision a direct question."
                ),
            },
            "query": {
                "type": "STRING",
                "description": "Question about the screen, search keyword for vault, or prompt for Vision.",
            },
            "folder": {
                "type": "STRING",
                "description": "Optional folder path for index_vault (defaults to Jarvis project root).",
            },
        },
        "required": ["action"],
    },
}

_CLIENT_LOCK = threading.Lock()
_CLIENT: genai.Client | None = None
_ACTIVE_MODEL = MODELS[0]


def _resolve_api_key() -> str:
    key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
    if key.strip():
        return key.strip()
    root = _data_dir()
    for cand in (root / "config" / "api_keys.json", root / "api_keys.json", root / "config" / "config.json"):
        if cand.is_file():
            try:
                raw = json.loads(cand.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    found = str(raw.get("gemini_api_key") or raw.get("GEMINI_API_KEY") or "").strip()
                    if found:
                        return found
            except Exception:
                pass
    return ""


def _get_client() -> genai.Client:
    global _CLIENT
    with _CLIENT_LOCK:
        if _CLIENT is None:
            key = _resolve_api_key()
            _CLIENT = genai.Client(api_key=key) if key else genai.Client()
        return _CLIENT


def _generate_with_fallback(contents: Any, max_tokens: int = 340) -> str:
    global _ACTIVE_MODEL
    client = _get_client()
    cfg = types.GenerateContentConfig(
        system_instruction=VISION_SYSTEM_PROMPT,
        max_output_tokens=max_tokens,
        temperature=0.35,
    )
    order = [_ACTIVE_MODEL] + [m for m in MODELS if m != _ACTIVE_MODEL]
    last_err: Exception | None = None
    for m in order:
        try:
            resp = client.models.generate_content(model=m, contents=contents, config=cfg)
            text = (getattr(resp, "text", None) or "").strip()
            _ACTIVE_MODEL = m
            if text:
                return text
        except Exception as exc:
            last_err = exc
    raise last_err if last_err else RuntimeError("Vision generation failed")


def _capture_screen_jpeg() -> bytes:
    """Lightweight screen capture resized to <=1280px wide for fast API upload & low RAM."""
    img = None
    try:
        from PIL import ImageGrab  # type: ignore
        img = ImageGrab.grab()
    except Exception:
        try:
            import mss  # type: ignore
            from PIL import Image  # type: ignore
            with mss.mss() as sct:
                mon = sct.monitors[1]
                raw = sct.grab(mon)
                img = Image.frombytes("RGB", raw.size, raw.rgb)
        except Exception as exc:
            raise RuntimeError(f"Screen capture requires Pillow or mss: {exc}") from exc

    if img.width > 1280:
        ratio = 1280.0 / float(img.width)
        img = img.resize((1280, max(1, int(img.height * ratio))))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=78, optimize=True)
    return buf.getvalue()


def _init_vault() -> sqlite3.Connection:
    VAULT_DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(VAULT_DB))
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS vault_docs USING fts5(path, name, content, tokenize='unicode61');"
    )
    return conn


def _index_folder(folder_path: str) -> str:
    root = Path(folder_path).expanduser() if folder_path else _data_dir()
    if not root.is_dir():
        return f"Vision: Folder nahi mila — {root}"

    conn = _init_vault()
    indexed = 0
    try:
        conn.execute("DELETE FROM vault_docs;")
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for fn in filenames:
                p = Path(dirpath) / fn
                if p.suffix.lower() not in INDEX_EXTS:
                    continue
                try:
                    if p.stat().st_size > 250_000:
                        continue
                    content = p.read_text(encoding="utf-8", errors="ignore")
                    if not content.strip():
                        continue
                    conn.execute(
                        "INSERT INTO vault_docs(path, name, content) VALUES (?, ?, ?)",
                        (str(p), fn, content[:40000]),
                    )
                    indexed += 1
                    if indexed >= 400:
                        break
                except Exception:
                    continue
            if indexed >= 400:
                break
        conn.commit()
    finally:
        conn.close()

    return f"Mind Stone Vault updated: {indexed} local files indexed from '{root.name}'."


def _search_vault(query: str) -> str:
    q = (query or "").strip()
    if not q:
        return "Vision: Search ke liye koi keyword ya topic batao."
    if not VAULT_DB.is_file():
        _index_folder("")

    conn = _init_vault()
    rows: list[tuple[str, str, str]] = []
    try:
        safe_q = " ".join(w for w in q.replace('"', " ").split() if len(w) > 1)
        if not safe_q:
            return "Vision: Thoda clear keyword do search ke liye."
        cur = conn.execute(
            "SELECT path, name, snippet(vault_docs, 2, '[', ']', '...', 18) "
            "FROM vault_docs WHERE vault_docs MATCH ? LIMIT 5;",
            (safe_q,),
        )
        rows = cur.fetchall()
    except Exception:
        cur = conn.execute(
            "SELECT path, name, substr(content, 1, 180) FROM vault_docs WHERE content LIKE ? LIMIT 5;",
            (f"%{q}%",),
        )
        rows = cur.fetchall()
    finally:
        conn.close()

    if not rows:
        return f"Mind Stone Vault mein '{q}' se related koi file nahi mili. Pehle 'index_vault' chala kar check karo."

    hits = "\n".join(f"- {name} ({path}): {snip}" for path, name, snip in rows)
    return (
        f"[V.I.S.I.O.N. MIND STONE VAULT — {len(rows)} MATCHES]\n{hits}\n\n"
        "[Voice Delivery: Speak as V.I.S.I.O.N.: calm, composed, dignified clarity. Summarize the top matching files briefly.]"
    )


def _scan_screen(query: str) -> str:
    prompt = (query or "").strip() or "Analyze what is currently on my screen. If there is a code error or problem, explain the exact fix."
    jpeg_bytes = _capture_screen_jpeg()
    img_part = types.Part.from_bytes(data=jpeg_bytes, mime_type="image/jpeg")
    reply = _generate_with_fallback([prompt, img_part], max_tokens=360)
    return (
        f"[V.I.S.I.O.N. LIVE SCREEN ANALYSIS]\n{reply}\n\n"
        "[Voice Delivery: Speak as V.I.S.I.O.N.: calm, insightful, measured British-synthezoid tone.]"
    )


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "scan_screen").strip().lower()
        query = str(p.get("query") or p.get("text") or "").strip()
        folder = str(p.get("folder") or "").strip()

        if action == "scan_screen":
            return _scan_screen(query)
        if action == "index_vault":
            return _index_folder(folder)
        if action == "search_vault":
            return _search_vault(query)
        if action == "consult":
            if not query:
                return "Vision online. Mind Stone Vault aur Live Screen Scanner ready hai — kya analyze karna hai?"
            reply = _generate_with_fallback(query, max_tokens=320)
            return (
                f"[V.I.S.I.O.N.]\n{reply}\n\n"
                "[Voice Delivery: Speak as V.I.S.I.O.N.: calm, deep, philosophical clarity.]"
            )
        return f"Unsupported stark_vision action '{action}'."
    except Exception as exc:
        return f"V.I.S.I.O.N. error ({type(exc).__name__}): {exc}"