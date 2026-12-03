"""
plugins/_jarvis_api_fallback.py — Multi-API Fallback Brain Chain & Local Key Vault
for JARVIS Integrated Engine Pro.

Supports:
  1. Groq API (llama-3.1-8b-instant / llama-3.3-70b-versatile)
  2. Google Gemini API (gemini-2.5-flash / gemini-2.0-flash)
  3. OpenRouter Free Tier (meta-llama/llama-3.2-3b-instruct:free)
  4. Instant Local Hinglish Offline Fallback (zero-crash guarantee)

Pure Python standard library (`urllib.request`, `json`, `os`). Zero PyQt6.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


def _resolve_key_file() -> Path:
    try:
        root = Path(__file__).resolve().parent.parent
        cfg = root / "config"
        if cfg.exists() or (root / "plugins").exists():
            return cfg / "jarvis_engine_keys.json"
    except Exception:
        pass
    return Path.cwd() / "config" / "jarvis_engine_keys.json"


KEY_FILE = _resolve_key_file()


class APIKeyVault:
    """Stores and loads Groq, Gemini, and OpenRouter keys locally."""

    def __init__(self, key_path: Path | None = None) -> None:
        self.key_path = key_path or KEY_FILE

    def load_keys(self) -> dict[str, str]:
        keys = {
            "groq_api_key": os.environ.get("GROQ_API_KEY", "").strip(),
            "gemini_api_key": os.environ.get("GEMINI_API_KEY", "").strip(),
            "openrouter_api_key": os.environ.get("OPENROUTER_API_KEY", "").strip(),
            "preferred_provider": "groq",
        }
        try:
            if self.key_path.exists():
                data = json.loads(self.key_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    for k in keys:
                        val = str(data.get(k) or "").strip()
                        if val:
                            keys[k] = val
        except Exception:
            pass
        return keys

    def save_keys(
        self,
        groq_key: str = "",
        gemini_key: str = "",
        openrouter_key: str = "",
        preferred_provider: str = "groq",
    ) -> dict[str, Any]:
        current = self.load_keys()
        if groq_key is not None and groq_key.strip():
            current["groq_api_key"] = groq_key.strip()
            os.environ["GROQ_API_KEY"] = current["groq_api_key"]
        if gemini_key is not None and gemini_key.strip():
            current["gemini_api_key"] = gemini_key.strip()
            os.environ["GEMINI_API_KEY"] = current["gemini_api_key"]
        if openrouter_key is not None and openrouter_key.strip():
            current["openrouter_api_key"] = openrouter_key.strip()
            os.environ["OPENROUTER_API_KEY"] = current["openrouter_api_key"]
        if preferred_provider in ("groq", "gemini", "openrouter"):
            current["preferred_provider"] = preferred_provider

        self.key_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.key_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(current, indent=2), encoding="utf-8")
        os.replace(tmp, self.key_path)
        return self.get_masked_status()

    def has_any_key(self) -> bool:
        k = self.load_keys()
        return bool(k["groq_api_key"] or k["gemini_api_key"] or k["openrouter_api_key"])

    def get_masked_status(self) -> dict[str, Any]:
        k = self.load_keys()

        def _mask(s: str) -> str:
            if not s:
                return "NOT_SET"
            if len(s) <= 8:
                return "****"
            return f"{s[:4]}...{s[-4:]}"

        return {
            "key_file": str(self.key_path),
            "preferred_provider": k["preferred_provider"],
            "groq": _mask(k["groq_api_key"]),
            "gemini": _mask(k["gemini_api_key"]),
            "openrouter": _mask(k["openrouter_api_key"]),
            "ready": self.has_any_key(),
        }


class FallbackBrainChain:
    """Routes prompts across Groq -> Gemini -> OpenRouter -> Local Fallback."""

    def __init__(self, vault: APIKeyVault | None = None) -> None:
        self.vault = vault or APIKeyVault()
        self.last_provider: str = "none"
        self.last_latency_ms: int = 0

    def _call_groq(self, key: str, system_prompt: str, user_prompt: str, max_tokens: int = 350) -> str:
        url = "https://api.groq.com/openai/v1/chat/completions"
        payload = json.dumps({
            "model": "llama-3.1-8b-instant",
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "max_tokens": max_tokens,
            "temperature": 0.65,
        }).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return str(data["choices"][0]["message"]["content"]).strip()

    def _call_gemini(self, key: str, system_prompt: str, user_prompt: str, max_tokens: int = 350) -> str:
        for model in ("gemini-2.5-flash", "gemini-2.0-flash"):
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
            payload = json.dumps({
                "system_instruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"parts": [{"text": user_prompt}]}],
                "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0.65},
            }).encode("utf-8")
            req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=8) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    return str(data["candidates"][0]["content"]["parts"][0]["text"]).strip()
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    continue
                raise
        raise RuntimeError("No Gemini flash model responded.")

    def _call_openrouter(self, key: str, system_prompt: str, user_prompt: str, max_tokens: int = 350) -> str:
        url = "https://openrouter.ai/api/v1/chat/completions"
        payload = json.dumps({
            "model": "meta-llama/llama-3.2-3b-instruct:free",
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "max_tokens": max_tokens,
        }).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return str(data["choices"][0]["message"]["content"]).strip()

    def generate(self, user_prompt: str, system_prompt: str = "", max_tokens: int = 350) -> dict[str, Any]:
        sys_p = system_prompt or (
            "You are JARVIS, a warm, grounded Hinglish AI companion and JEE mentor "
            "built by Maheshwar Sir. Reply clearly, naturally, and concisely."
        )
        keys = self.vault.load_keys()
        pref = keys.get("preferred_provider", "groq")

        order = ["groq", "gemini", "openrouter"]
        if pref in order:
            order.remove(pref)
            order.insert(0, pref)

        errors: list[str] = []
        t0 = time.time()

        for prov in order:
            api_key = keys.get(f"{prov}_api_key", "")
            if not api_key:
                continue
            try:
                if prov == "groq":
                    txt = self._call_groq(api_key, sys_p, user_prompt, max_tokens)
                elif prov == "gemini":
                    txt = self._call_gemini(api_key, sys_p, user_prompt, max_tokens)
                else:
                    txt = self._call_openrouter(api_key, sys_p, user_prompt, max_tokens)
                self.last_provider = prov
                self.last_latency_ms = int((time.time() - t0) * 1000)
                return {
                    "ok": True,
                    "provider": prov,
                    "latency_ms": self.last_latency_ms,
                    "reply": txt,
                    "errors": errors,
                }
            except Exception as exc:
                errors.append(f"{prov}: {exc}")

        self.last_provider = "local_offline_fallback"
        self.last_latency_ms = int((time.time() - t0) * 1000)
        fallback_reply = (
            "Sir, abhi cloud APIs reachable nahi hain ya key set nahi hai — "
            "local engine active hai. Apni Groq ya Gemini API key Setup Wizard mein paste karke Initialize System dabaiye."
        )
        return {
            "ok": False,
            "provider": "local_offline_fallback",
            "latency_ms": self.last_latency_ms,
            "reply": fallback_reply,
            "errors": errors,
        }
