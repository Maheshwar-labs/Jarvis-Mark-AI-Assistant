"""Jarvis Mark LIX — Fast Persistent Brain Worker (v3, runs in global Python).

Fixes plugin discovery by passing `plugins_dir` and `core_tool_names` properly
to `discover_plugins(plugins_dir, core_tool_names)` and extracting tool names cleanly.
"""
import json
import re
import sys
import traceback
import urllib.request
import xml.etree.ElementTree as ET
from collections import deque
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

INDIA_NEWS_RSS = (
    "https://news.google.com/rss?hl=hi&gl=IN&ceid=IN:hi",
    "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en",
)


def fetch_top_india_news(limit: int = 5) -> list[str]:
    """Fetch top India headlines quickly using pure Python RSS (0 LLM API calls)."""
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    for url in INDIA_NEWS_RSS:
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=4.0) as resp:
                xml_bytes = resp.read()
            root = ET.fromstring(xml_bytes)
            titles: list[str] = []
            for item in root.findall(".//item/title"):
                raw = (item.text or "").strip()
                clean = re.sub(r"\s+-\s+[^-]+$", "", raw).strip()
                if clean and clean not in titles:
                    titles.append(clean)
                if len(titles) >= limit:
                    return titles
            if titles:
                return titles
        except Exception:
            continue
    return []


def build_news_reply() -> str:
    headlines = fetch_top_india_news(limit=5)
    if not headlines:
        return "नमस्ते सर, अभी न्यूज़ फ़ीड कनेक्ट नहीं हो पाई, पर मैं कॉल पर तैयार हूँ। बोलिए, क्या काम करना है?"
    spoken_items = [f"{i}. {h[:90]}।" for i, h in enumerate(headlines, 1)]
    return "नमस्ते सर, भारत की टॉप 5 खबरें: " + " ".join(spoken_items)


def transcribe_wav(wav_path: str, language: str = "hi-IN") -> str:
    """Fast speech recognition on incoming WAV utterance."""
    if not wav_path or not Path(wav_path).exists():
        return ""
    import speech_recognition as sr

    recognizer = sr.Recognizer()
    recognizer.dynamic_energy_threshold = False
    recognizer.energy_threshold = 150
    with sr.AudioFile(wav_path) as source:
        audio = recognizer.record(source)
    for lang in (language, "en-IN"):
        try:
            text = recognizer.recognize_google(audio, language=lang).strip()
            if text:
                return text
        except sr.UnknownValueError:
            continue
        except Exception:
            break
    return ""


def _resolve_plugins_dir() -> Path:
    plugins_dir = ROOT_DIR / "plugins"
    main_py = ROOT_DIR / "main.py"
    if main_py.exists():
        txt = main_py.read_text(encoding="utf-8", errors="ignore")
        m = re.search(r"PLUGINS_DIR\s*=\s*([^\r\n]+)", txt)
        if m and "plugins" in m.group(1):
            return plugins_dir
    return plugins_dir


def _extract_tool_names(registry: Any) -> list[str]:
    names: list[str] = []
    for method_name in ("get_tool_declarations", "list_for_ui"):
        fn = getattr(registry, method_name, None)
        if not callable(fn):
            continue
        try:
            items = fn() or []
        except Exception:
            continue
        if isinstance(items, dict):
            for k in items.keys():
                if k and str(k) not in names:
                    names.append(str(k))
            continue
        for item in items:
            if isinstance(item, dict):
                cand = item.get("name") or item.get("tool") or item.get("id")
            else:
                cand = getattr(item, "name", None) or getattr(item, "tool_name", None) or getattr(item, "id", None)
            if cand and str(cand) not in names:
                names.append(str(cand))
        if names:
            return names
    return names


class JarvisBrain:
    def __init__(self) -> None:
        self.history: deque[tuple[str, str]] = deque(maxlen=6)
        self.registry = None
        self.dispatcher = None
        self.gemini = None
        self.tool_names: list[str] = []
        self._boot()

    def _boot(self) -> None:
        try:
            import core.gemini as g

            self.gemini = g
        except Exception:
            self.gemini = None

        try:
            from core.plugin_loader import discover_plugins

            plugins_dir = _resolve_plugins_dir()
            self.registry = discover_plugins(plugins_dir, set())
            self.tool_names = _extract_tool_names(self.registry)
        except Exception:
            self.registry = None

        try:
            from core.intent_dispatcher import get_intent_dispatcher

            self.dispatcher = get_intent_dispatcher()
        except Exception:
            self.dispatcher = None

    def _run_plugin_safely(self, tool_name: str, args: dict[str, Any]) -> str:
        if not self.registry or not self.registry.has(tool_name):
            return ""
        try:
            out = self.registry.run(tool_name, args or {})
            return str(out).strip() if out is not None else "Done."
        except Exception as exc:
            return f"Plugin error ({tool_name}): {exc}"

    def _try_intent_dispatcher(self, text: str) -> tuple[str | None, str | None]:
        if not self.dispatcher or not self.registry:
            return None, None
        try:
            res = self.dispatcher.resolve(text)
            if not res:
                return None, None
            tool = getattr(res, "tool", None) or getattr(res, "action", None) or getattr(res, "intent", None)
            args = getattr(res, "args", None) or getattr(res, "params", None) or {}
            if tool and isinstance(tool, str) and self.registry.has(tool):
                out = self._run_plugin_safely(tool, args if isinstance(args, dict) else {})
                return tool, out
        except Exception:
            pass
        return None, None

    def _extract_json_block(self, raw: str) -> dict[str, Any] | None:
        match = re.search(r"\{[\s\S]*\}", raw)
        if not match:
            return None
        try:
            obj = json.loads(match.group(0))
            return obj if isinstance(obj, dict) else None
        except Exception:
            return None

    def process_text(self, user_text: str) -> dict[str, Any]:
        cleaned = " ".join(user_text.split()).strip()
        if not cleaned:
            return {"ok": True, "reply": "", "tool": None}

        low = cleaned.lower()
        if any(k in low for k in ("news", "समाचार", "खबर", "खबरें", "न्यूज़", "न्यूज", "headlines")):
            reply = build_news_reply()
            self.history.append((cleaned, reply))
            return {"ok": True, "reply": reply, "tool": "rss_india_news"}

        fast_tool, fast_out = self._try_intent_dispatcher(cleaned)
        if fast_tool and fast_out:
            reply = f"जी सर, हो गया। {fast_out[:180]}"
            self.history.append((cleaned, reply))
            return {"ok": True, "reply": reply, "tool": fast_tool}

        if self.gemini is None:
            return {"ok": True, "reply": "जी सर, सुन रहा हूँ। बताइए क्या करना है?", "tool": None}

        history_lines = " | ".join(f"U:{u} -> J:{a[:60]}" for u, a in list(self.history)[-3:])
        tools_preview = ", ".join(self.tool_names[:50]) if self.tool_names else "none"

        prompt = (
            "You are JARVIS on a live phone call with Maheshwar sir. Reply fast in 1-2 short natural Hindi/Hinglish sentences.\n"
            "If PC action/plugin is requested, return JSON: "
            '{"tool": "<exact_tool_or_null>", "args": {}, "reply": "<short spoken reply>"}\n'
            f"TOOLS: {tools_preview}\nCTX: {history_lines or 'none'}\nSAID: {cleaned}\nJSON only:"
        )

        try:
            raw = self.gemini.text(prompt, timeout_ms=8000) or ""
        except Exception as exc:
            return {"ok": False, "reply": "सर, थोड़ा नेटवर्क लैग है, फिर से बोलिए।", "error": str(exc)}

        parsed = self._extract_json_block(str(raw))
        if not parsed:
            spoken = re.sub(r"[*_`#]+", "", str(raw)).strip()[:220]
            self.history.append((cleaned, spoken))
            return {"ok": True, "reply": spoken, "tool": None}

        tool_name = parsed.get("tool")
        tool_args = parsed.get("args") if isinstance(parsed.get("args"), dict) else {}
        reply = str(parsed.get("reply") or "").strip()

        if tool_name and isinstance(tool_name, str) and self.registry and self.registry.has(tool_name):
            tool_out = self._run_plugin_safely(tool_name, tool_args)
            if tool_out and len(tool_out) < 140 and tool_out.lower() != "done.":
                reply = f"{reply}। {tool_out}" if reply else tool_out
            elif not reply:
                reply = "जी सर, कर दिया।"
            self.history.append((cleaned, reply))
            return {"ok": True, "reply": reply, "tool": tool_name}

        reply = reply or "जी सर, बोलिए?"
        self.history.append((cleaned, reply))
        return {"ok": True, "reply": reply, "tool": None}


def main() -> None:
    brain = JarvisBrain()
    print(
        json.dumps(
            {
                "event": "ready",
                "plugins_count": len(brain.tool_names),
                "has_gemini": brain.gemini is not None,
                "has_dispatcher": brain.dispatcher is not None,
            },
            ensure_ascii=False,
        ),
        flush=True,
    )

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            cmd = req.get("cmd")
            if cmd == "ping":
                resp = {"ok": True, "pong": True, "plugins_count": len(brain.tool_names)}
            elif cmd == "news":
                reply = build_news_reply()
                brain.history.append(("news", reply))
                resp = {"ok": True, "reply": reply, "tool": "rss_india_news"}
            elif cmd == "text":
                resp = brain.process_text(str(req.get("text") or ""))
            elif cmd == "audio":
                wav_path = str(req.get("wav_path") or "")
                transcript = transcribe_wav(wav_path)
                if not transcript:
                    resp = {"ok": True, "transcript": "", "reply": "", "tool": None}
                else:
                    out = brain.process_text(transcript)
                    out["transcript"] = transcript
                    resp = out
            elif cmd == "shutdown":
                print(json.dumps({"ok": True, "bye": True}), flush=True)
                break
            else:
                resp = {"ok": False, "error": f"Unknown cmd: {cmd}"}
        except Exception as exc:
            resp = {"ok": False, "error": str(exc), "trace": traceback.format_exc()[-300:]}
        print(json.dumps(resp, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()