"""Jarvis Mark LIX — Turbo Brain Worker (v5.1: 0ms Fast-Path + Groq Turbo STT/LLM + Auto Web Search)."""
from __future__ import annotations

import json
import os
import re
import sys
import traceback
import urllib.request
import xml.etree.ElementTree as ET
from collections import deque
from pathlib import Path
from typing import Any, Iterator

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT_DIR / ".env", override=True)
except Exception:
    pass

INDIA_NEWS_RSS = (
    "https://news.google.com/rss?hl=hi&gl=IN&ceid=IN:hi",
    "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en",
)

# 0ms Instant Fast-Path: in baaton ke liye LLM ka wait hi nahi hoga
FAST_REPLIES: dict[str, str] = {
    "hello": "Haan sir, boliye?",
    "hello jarvis": "Haan sir, Jarvis bol raha hoon. Boliye?",
    "hi": "Haan sir, boliye?",
    "hi jarvis": "Haan sir, boliye kya kaam hai?",
    "hey jarvis": "Ji sir, sun raha hoon.",
    "jarvis": "Ji sir, boliye?",
    "namaste": "Namaste sir, bataiye kya karna hai?",
    "haan": "Ji sir, boliye?",
    "sun rahe ho": "Haan sir, bilkul saaf sun raha hoon. Boliye?",
    "awaz aa rahi hai": "Haan sir, aawaz bilkul clear aa rahi hai.",
    "kaise ho": "Main bilkul badhiya hoon sir, aap bataiye kya kaam hai?",
    "thank you": "Welcome sir, aur kuch karna hai?",
    "thanks": "Welcome sir.",
}

WEB_SEARCH_TRIGGERS = (
    "search", "google", "web", "weather", "mausam", "temperature", "score",
    "match", "cricket", "ipl", "price", "rate", "stock", "bitcoin", "gold",
    "latest", "today", "aaj", "current", "live", "result", "who is", "live score",
    "kaun hai", "aaj ka mausam", "kitna hai", "kab hai", "kahan hai",
)


def split_sentences(text: str) -> list[str]:
    cleaned = " ".join((text or "").split()).strip()
    if not cleaned:
        return []
    parts = re.split(r"(?<=[।.!?])\s+", cleaned)
    out: list[str] = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if len(p) > 150:
            clauses = [c.strip() for c in re.split(r"[,;:]\s+", p) if c.strip()]
            out.extend(clauses if clauses else [p])
        else:
            out.append(p)
    return out


def _match_fast_reply(text: str) -> str | None:
    norm = re.sub(r"[^a-z0-9\s]", "", (text or "").lower()).strip()
    norm = " ".join(norm.split())
    return FAST_REPLIES.get(norm)


def needs_web_search(text: str) -> bool:
    low = (text or "").lower()
    return any(k in low for k in WEB_SEARCH_TRIGGERS)


def fast_web_search(query: str, max_results: int = 3) -> str:
    q = " ".join((query or "").split()).strip()
    if not q:
        return ""
    try:
        try:
            from ddgs import DDGS
        except ImportError:
            from duckduckgo_search import DDGS

        snippets: list[str] = []
        with DDGS() as ddgs:
            for item in ddgs.text(q, max_results=max_results):
                title = str(item.get("title") or "").strip()
                body = str(item.get("body") or item.get("snippet") or "").strip()
                if title or body:
                    snippets.append(f"{title}: {body[:160]}")
        return " | ".join(snippets)
    except Exception as exc:
        sys.stderr.write(f"[WARN] Web search failed: {exc}\n")
        return ""


def fetch_top_india_news(limit: int = 5) -> list[str]:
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
        except Exception as exc:
            sys.stderr.write(f"[WARN] RSS news error ({url}): {exc}\n")
            continue
    return []


def build_news_reply() -> str:
    headlines = fetch_top_india_news(limit=5)
    if not headlines:
        return "Namaste sir, abhi news fetch nahi ho paayi, par main call par taiyaar hoon. Boliye?"
    spoken_items = [f"{i}. {h[:90]}." for i, h in enumerate(headlines, 1)]
    return "Namaste sir, aaj ki top 5 khabrein: " + " ".join(spoken_items)


def _get_groq_client() -> Any:
    api_key = (os.getenv("GROQ_API_KEY") or "").strip()
    if not api_key:
        return None
    try:
        from groq import Groq

        return Groq(api_key=api_key, timeout=6.0)
    except Exception as exc:
        sys.stderr.write(f"[WARN] Groq init failed: {exc}\n")
        return None


def transcribe_wav(wav_path: str, language: str = "hi-IN", groq_client: Any = None) -> str:
    """Turbo STT: Groq Whisper-large-v3-turbo (~300ms) -> Google SpeechRecognition fallback."""
    if not wav_path or not Path(wav_path).exists():
        return ""

    if groq_client is not None:
        try:
            with open(wav_path, "rb") as f:
                res = groq_client.audio.transcriptions.create(
                    file=(Path(wav_path).name, f.read()),
                    model="whisper-large-v3-turbo",
                    language="hi",
                                        prompt="Hello Jarvis, Maheshwar sir, Hinglish, Hindi, English, call, news, open, search",
                )
            text = str(getattr(res, "text", "") or "").strip()
            if text:
                return text
        except Exception as exc:
            sys.stderr.write(f"[WARN] Groq Whisper fallback: {exc}\n")

    import speech_recognition as sr

    recognizer = sr.Recognizer()
    recognizer.dynamic_energy_threshold = False
    recognizer.energy_threshold = 140
    with sr.AudioFile(wav_path) as source:
        audio = recognizer.record(source)
    try:
        return recognizer.recognize_google(audio, language=language).strip()
    except sr.UnknownValueError:
        return ""
    except Exception as exc:
        sys.stderr.write(f"[WARN] Google STT error: {exc}\n")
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
        self.groq = _get_groq_client()
        self.tool_names: list[str] = []
        self._boot()

    def _boot(self) -> None:
        try:
            import core.gemini as g

            self.gemini = g
        except Exception as exc:
            sys.stderr.write(f"[WARN] core.gemini load failed: {exc}\n")
            self.gemini = None

        try:
            from core.plugin_loader import discover_plugins

            plugins_dir = _resolve_plugins_dir()
            self.registry = discover_plugins(plugins_dir, set())
            self.tool_names = _extract_tool_names(self.registry)
        except Exception as exc:
            sys.stderr.write(f"[WARN] plugin_loader failed: {exc}\n")
            self.registry = None

        try:
            from core.intent_dispatcher import get_intent_dispatcher

            self.dispatcher = get_intent_dispatcher()
        except Exception as exc:
            sys.stderr.write(f"[WARN] intent_dispatcher failed: {exc}\n")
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
        except Exception as exc:
            sys.stderr.write(f"[WARN] intent_dispatcher resolve error: {exc}\n")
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

    def _ask_fast_llm(self, prompt: str) -> str:
        if self.groq is not None:
            try:
                comp = self.groq.chat.completions.create(
                    model="qwen/qwen3.8-27b",
                    reasoning_effort="none",
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=140,
                    temperature=0.3,
                )
                txt = (comp.choices[0].message.content or "").strip()
                if txt:
                    return txt
            except Exception as exc:
                sys.stderr.write(f"[WARN] Groq LLM fallback: {exc}\n")

        if self.gemini is not None:
            return str(self.gemini.text(prompt, timeout_ms=7000) or "")
        return ""

    def process_text(self, user_text: str) -> dict[str, Any]:
        cleaned = " ".join(user_text.split()).strip()
        if not cleaned:
            return {"ok": True, "reply": "", "sentences": [], "tool": None}

        # 1. 0ms Instant Fast-Path (Hello / Jarvis / Kaise ho)
        instant = _match_fast_reply(cleaned)
        if instant:
            self.history.append((cleaned, instant))
            return {"ok": True, "reply": instant, "sentences": [instant], "tool": "instant_fast_path"}

        low = cleaned.lower()
        if any(k in low for k in ("news", "samachar", "khabar", "khabrein", "headlines", "समाचार", "खबर", "खबरें")):
            reply = build_news_reply()
            self.history.append((cleaned, reply))
            return {"ok": True, "reply": reply, "sentences": split_sentences(reply), "tool": "rss_india_news"}

        # 2. Instant Local PC Automation
        fast_tool, fast_out = self._try_intent_dispatcher(cleaned)
        if fast_tool and fast_out:
            reply = f"Haan sir, ho gaya. {fast_out[:160]}"
            self.history.append((cleaned, reply))
            return {"ok": True, "reply": reply, "sentences": split_sentences(reply), "tool": fast_tool}

        # 3. Auto Web Search
        web_ctx = ""
        used_web = False
        if needs_web_search(cleaned):
            web_ctx = fast_web_search(cleaned, max_results=3)
            used_web = bool(web_ctx)

        if self.groq is None and self.gemini is None:
            reply = f"Haan sir, web par yeh mila: {web_ctx[:180]}" if web_ctx else "Haan sir, sun raha hoon. Bataiye?"
            return {"ok": True, "reply": reply, "sentences": split_sentences(reply), "tool": "web_search" if used_web else None}

        history_lines = " | ".join(f"U:{u} -> J:{a[:60]}" for u, a in list(self.history)[-3:])
        tools_preview = ", ".join(self.tool_names[:45]) if self.tool_names else "none"
        web_block = f"\nLIVE_WEB_RESULTS: {web_ctx[:480]}" if web_ctx else ""

        prompt = (
            "You are JARVIS on a live phone call with Maheshwar sir. Reply INSTANTLY in 1-2 short natural sentences in the exact same language the user spoke.\n"
            "If PC action/plugin is needed, return JSON: "
            '{"tool": "<exact_tool_or_null>", "args": {}, "reply": "<short spoken reply>"}\n'
            f"TOOLS: {tools_preview}\nCTX: {history_lines or 'none'}{web_block}\nSAID: {cleaned}\nJSON only:"
        )

        try:
            raw = self._ask_fast_llm(prompt)
        except Exception as exc:
            err_reply = "Sir, network thoda slow hai, phir se boliye."
            return {"ok": False, "reply": err_reply, "sentences": [err_reply], "tool": None, "error": str(exc)}

        parsed = self._extract_json_block(str(raw))
        if not parsed:
            spoken = re.sub(r"[*_`#]+", "", str(raw)).strip()[:220] or "Haan sir, boliye?"
            self.history.append((cleaned, spoken))
            return {"ok": True, "reply": spoken, "sentences": split_sentences(spoken), "tool": "web_search" if used_web else None}

        tool_name = parsed.get("tool")
        tool_args = parsed.get("args") if isinstance(parsed.get("args"), dict) else {}
        reply = str(parsed.get("reply") or "").strip()

        if tool_name and isinstance(tool_name, str) and self.registry and self.registry.has(tool_name):
            tool_out = self._run_plugin_safely(tool_name, tool_args)
            if not reply:
                reply = tool_out[:120] if (tool_out and "=" not in tool_out) else "Haan sir, kar diya."
            elif not reply:
                reply = "Haan sir, kar diya."
            self.history.append((cleaned, reply))
            return {"ok": True, "reply": reply, "sentences": split_sentences(reply), "tool": tool_name}

        reply = reply or "Haan sir, boliye?"
        self.history.append((cleaned, reply))
        return {"ok": True, "reply": reply, "sentences": split_sentences(reply), "tool": "web_search" if used_web else None}

    def stream_text_events(self, user_text: str) -> Iterator[dict[str, Any]]:
        res = self.process_text(user_text)
        sents = res.get("sentences") or split_sentences(str(res.get("reply") or ""))
        for idx, sent in enumerate(sents):
            yield {"event": "sentence", "index": idx, "text": sent, "tool": res.get("tool")}
        yield {
            "event": "done",
            "ok": bool(res.get("ok", True)),
            "reply": str(res.get("reply") or ""),
            "tool": res.get("tool"),
        }


def _emit(obj: dict[str, Any]) -> None:
    print(json.dumps(obj, ensure_ascii=False), flush=True)


def main() -> None:
    brain = JarvisBrain()
    _emit(
        {
            "event": "ready",
            "plugins_count": len(brain.tool_names),
            "has_groq": brain.groq is not None,
            "has_gemini": brain.gemini is not None,
            "has_dispatcher": brain.dispatcher is not None,
        }
    )

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            cmd = req.get("cmd")
            if cmd == "ping":
                _emit({"ok": True, "pong": True, "plugins_count": len(brain.tool_names)})
            elif cmd == "news":
                reply = build_news_reply()
                brain.history.append(("news", reply))
                _emit({"ok": True, "reply": reply, "sentences": split_sentences(reply), "tool": "rss_india_news"})
            elif cmd == "text":
                _emit(brain.process_text(str(req.get("text") or "")))
            elif cmd == "text_stream":
                for ev in brain.stream_text_events(str(req.get("text") or "")):
                    _emit(ev)
            elif cmd == "audio":
                wav_path = str(req.get("wav_path") or "")
                transcript = transcribe_wav(wav_path, groq_client=brain.groq)
                if not transcript:
                    _emit({"ok": True, "transcript": "", "reply": "", "sentences": [], "tool": None})
                else:
                    out = brain.process_text(transcript)
                    out["transcript"] = transcript
                    _emit(out)
            elif cmd == "audio_stream":
                wav_path = str(req.get("wav_path") or "")
                transcript = transcribe_wav(wav_path, groq_client=brain.groq)
                _emit({"event": "transcript", "transcript": transcript})
                if not transcript:
                    _emit({"event": "done", "ok": True, "reply": "", "tool": None})
                else:
                    for ev in brain.stream_text_events(transcript):
                        _emit(ev)
            elif cmd == "shutdown":
                _emit({"ok": True, "bye": True})
                break
            else:
                _emit({"ok": False, "error": f"Unknown cmd: {cmd}"})
        except Exception as exc:
            _emit({"event": "done", "ok": False, "error": str(exc), "trace": traceback.format_exc()[-300:]})


if __name__ == "__main__":
    main()