"""
actions/study_mindmap.py — Visual Concept Tree Engine
Generates 2D branching mindmaps for the Study Board in English (or match the user's language: English/Hindi/Hinglish), 
with full support for LaTeX math equations.
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict

try:
    from core import model_router as _router
except Exception:
    _router = None

try:
    from memory import study_cache as _cache
except Exception:
    _cache = None


def _fix_bangla_unicode(obj: Any) -> Any:
    """Safe NFC normalization without deleting spaces between English/Hindi words."""
    if isinstance(obj, str):
        if not obj:
            return ""
        text = unicodedata.normalize("NFC", obj)
        text = re.sub(r"[\u200b\u200e\u200f]", "", text)
        # Only collapse accidental space immediately around hasant ()
        text = re.sub(r"([\u0980-\u09FF])\s*\s*([\u0980-\u09FF])", r"\1\2", text)
        return text
    elif isinstance(obj, dict):
        return {k: _fix_bangla_unicode(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [_fix_bangla_unicode(item) for item in obj]
    return obj


def _safe_json_loads(raw: str) -> Any:
    """Robustly parse JSON strings from LLMs that may contain LaTeX formulas with unescaped backslashes."""
    if not raw:
        return None
    text = re.sub(r"^```(?:json)?\s*", "", raw.strip(), flags=re.I)
    text = re.sub(r"\s*```$", "", text.strip())

    try:
        return json.loads(text)
    except Exception:
        pass

    # Protect LaTeX keywords that collide with JSON escapes (\frac, \text, \tau, etc.)
    fixed = re.sub(r'\\(frac|text|tau|theta|tan|times|beta|bar|binom|bf)', r'\\\\\1', text)
    # Fix unescaped backslashes not followed by valid JSON escape characters
    fixed = re.sub(r'\\(?!["\\/bfnrt]|u[0-9a-fA-F]{4})', r'\\\\', fixed)
    try:
        return json.loads(fixed)
    except Exception:
        pass

    opens = sorted((fixed.find(a), a, b) for a, b in (("{", "}"), ("[", "]")) if a in fixed)
    for i, _a, b in opens:
        j = fixed.rfind(b)
        if i != -1 and j > i:
            try:
                return json.loads(fixed[i:j + 1])
            except Exception:
                pass

    return json.loads(fixed)


TOOL: Dict[str, Any] = {
    "name": "study_generate_mindmap",
    "description": (
        "Generates a 2D branching concept tree mindmap on the Study Board. "
        "Use this when the user wants a visual breakdown, mindmap, or overview of a topic."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "topic": {
                "type": "string",
                "description": "The academic topic or concept to map.",
            },
            "subject": {
                "type": "string",
                "enum": [
                    "physics",
                    "chemistry",
                    "higher_math",
                    "biology",
                    "ict",
                    "English/Hindi",
                    "english",
                    "general",
                ],
                "description": "Subject category.",
            },
            "force_refresh": {
                "type": "string",
                "enum": ["yes", "no"],
                "description": "Set to 'yes' to bypass cache.",
            },
        },
        "required": ["topic"],
    },
}

def study_generate_mindmap(parameters: Dict[str, Any], player: Any = None, **kwargs) -> str:
    topic = str(parameters.get("topic") or "").strip()
    if not topic:
        return "[STUDY_BOARD] Error: Topic parameter cannot be empty."

    subject = str(parameters.get("subject") or "general").strip().lower()
    force_refresh = str(parameters.get("force_refresh") or "no").lower() == "yes"

    try:
        if player and hasattr(player, "set_study_mode"):
            if not getattr(player, "study_mode_active", False):
                player.set_study_mode(True)

        cache_key = f"mindmap_bn_{subject}_{topic}"
        if not force_refresh and _cache and hasattr(_cache, "get_cached"):
            cached = _cache.get_cached("mindmap", query=cache_key)
            if cached and cached.get("tree"):
                c_title = _fix_bangla_unicode(cached.get("title", topic))
                c_tree = _fix_bangla_unicode(cached["tree"])
                if player and hasattr(player, "study_mindmap"):
                    player.study_mindmap(c_title, c_tree, subject)
                return (
                    f"[STUDY_BOARD] (Cached) Mindmap ready on Study Board: '{c_title}'\n"
                    f"Give a 1-2 sentence overview of the core branches in the user's language."
                )

        if player and hasattr(player, "study_status"):
            player.study_status(f"   ({topic})…")

        sys_prompt = (
            "You are an expert academic tutor for Bangladeshi HSC Science students.\n"
            "Build a structured 3-level visual concept mindmap that fits into a 2D branching tree template.\n\n"
            "CRITICAL English/Hindi TERMINOLOGY & FORMULA RULES:\n"
            "- The student is English/Hindi MEDIUM. The entire mindmap (root title, branch labels, leaf points, and formula labels) MUST be written in clean English/Hindi ().\n"
            "- Even if the topic was requested in English (e.g. 'Newtonian Mechanics'), translate everything to clean English/Hindi.\n"
            "- All formula names, scientific labels, and variable expansions MUST be in clean English/Hindi (e.g. $$\\frac{\\text{ }}{\\text{  }}$$, $$\\text{} = \\frac{\\text{}}{\\text{}}$$).\n"
            "- Strictly PREVENT raw English strings in formula titles, branch labels, or concept names.\n"
            "- Mathematical formulas and variables must be properly wrapped in KaTeX LaTeX ($...$ or $$...$$).\n\n"
            "Structure (Maximum 3 Levels):\n"
            "- Level 1 (root): Main Topic Title in clean English/Hindi\n"
            "- Level 2 (children of root): 3 to 5 Main Branches in clean English/Hindi (e.g., ,  ,  )\n"
            "- Level 3 (children of each branch): 2 to 4 concise key points, examples, or clean English/Hindi formulas per branch.\n\n"
            "Output Format:\n"
            "Return valid JSON ONLY with this exact nested structure (no markdown wrapping):\n"
            "{\n"
            '  "title": "  ",\n'
            '  "tree": {\n'
            '    "label": " ",\n'
            '    "children": [\n'
            '      {\n'
            '        "label": "  ( )",\n'
            '        "children": [{"label": " A ($$\\frac{\\text{ }}{\\text{  }}$$)"}, {"label": " B"}]\n'
            '      },\n'
            '      {\n'
            '        "label": "  ( )",\n'
            '        "children": [{"label": " A"}, {"label": " B"}]\n'
            '      }\n'
            '    ]\n'
            '  }\n'
            "}"
        )

        user_prompt = f"Subject: {subject}\nTopic: {topic}"

        raw_response = ""
        if _router and hasattr(_router, "call"):
            raw_response = _router.call(
                prompt=user_prompt,
                task="study_fast",
                system=sys_prompt,
                timeout=35,
                budget=80,
            )

        if not raw_response:
            try:
                from core import gemini as _gemini
                raw_response = _gemini.text(f"{sys_prompt}\n\n{user_prompt}", tier=_gemini.FAST)
            except Exception:
                pass

        try:
            data = _safe_json_loads(raw_response) or {}
            tree = data.get("tree") or (data if "label" in data else {})
        except Exception:
            if player and hasattr(player, "study_status"):
                player.study_status("    ।     ।")
            return "[STUDY_BOARD] Failed to parse mindmap JSON from the model."

        if not tree or not isinstance(tree, dict):
            if player and hasattr(player, "study_status"):
                player.study_status("   ।")
            return "[STUDY_BOARD] Invalid mindmap tree structure."

        title = _fix_bangla_unicode(str(data.get("title") or topic)[:60])
        tree = _fix_bangla_unicode(tree)
        
        if player and hasattr(player, "study_mindmap"):
            player.study_mindmap(title, tree, subject)

        if _cache and hasattr(_cache, "save_cache"):
            _cache.save_cache("mindmap", query=cache_key, payload={"title": title, "tree": tree})

        return (
            f"[STUDY_BOARD] Concept Mindmap for '{title}' is displayed on the board in a 2D branching tree layout. "
            f"Give a 1-2 sentence enthusiastic overview of the core branches in English (or match the user's language: English/Hindi/Hinglish)."
        )
    except Exception as e:
        if player and hasattr(player, "study_status"):
            player.study_status("   ।")
        return f"[STUDY_BOARD] Mindmap error: {e}"

TOOL["handler"] = study_generate_mindmap
