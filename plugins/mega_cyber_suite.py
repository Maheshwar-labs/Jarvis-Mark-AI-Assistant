"""
Plugin — JARVIS Mega Cyber Suite (`mega_cyber_suite`).

Delivers 3,610+ organized defensive security, OSINT, inspection, and hardening
capabilities across 3 modular helper catalogs:
  • 520 OSINT capabilities (`_mega_osint_catalog.py`)
  • 1,050 Inspection checks (`_mega_inspection_catalog.py`)
  • 2,040 Extra defensive/engineering modules (`_mega_extra_catalog.py`)

Strictly follows AGENTS.md:
  • Zero PyQt6 / Qt imports.
  • Non-blocking background threads for network/disk/port scans.
  • 100% defensive & authorized scope only.
"""
from __future__ import annotations

import json
import threading
from typing import Any

from plugins._mega_extra_catalog import (
    evaluate_password,
    generate_sample_wordlist,
    search_extra_features,
    total_extra_features,
)
from plugins._mega_inspection_catalog import (
    inspect_codebase,
    inspect_localhost_ports,
    inspect_token_or_hash,
    search_inspection_features,
    total_inspection_features,
)
from plugins._mega_osint_catalog import (
    quick_host_recon,
    search_osint_features,
    total_osint_features,
)

PLUGIN = {
    "level": "advanced",
    "label": "Mega Cyber Suite",
    "summary": (
        "3,610+ defensive security capabilities: 520 OSINT checks, 1,050 inspection checks, "
        "and 2,040 extra defensive/hardening modules, optimized for Core i3."
    ),
    "setup": [
        "Pure Python standard library; zero heavy dependencies.",
        "Use strictly on authorized targets, localhost labs, and your own codebases.",
    ],
    "name": "mega_cyber_suite",
    "description": (
        "Comprehensive defensive cybersecurity & OSINT suite with 3,610+ capabilities "
        "(520+ OSINT, 1,050+ inspection checks, 2,040+ extra defensive features). Actions: "
        "'catalog_summary', 'search_osint', 'search_inspections', 'search_extra', "
        "'host_recon', 'code_scan', 'token_hash_check', 'localhost_audit', "
        "'password_audit', 'sample_wordlist'."
    ),
    "brief": (
        "3,610+ defensive OSINT, inspection & extra security modules for authorized audits."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "Operation to perform.",
                "enum": [
                    "catalog_summary",
                    "search_osint",
                    "search_inspections",
                    "search_extra",
                    "host_recon",
                    "code_scan",
                    "token_hash_check",
                    "localhost_audit",
                    "password_audit",
                    "sample_wordlist",
                ],
            },
            "query": {"type": "STRING", "description": "Keyword, domain, IP, path, token, or password."},
            "category": {"type": "STRING", "description": "Optional domain/track filter."},
            "output_file": {"type": "STRING", "description": "Optional output .txt path for sample_wordlist."},
        },
        "required": ["action"],
    },
}


def _log(player: Any, msg: str) -> None:
    if player is None:
        return
    try:
        player.write_log(f"JARVIS: {msg}")
    except Exception:
        pass


def _show(player: Any, title: str, text: str) -> None:
    if player is None:
        return
    try:
        player.show_content(title, text)
    except Exception:
        pass


def catalog_summary() -> dict[str, Any]:
    o_cnt = total_osint_features()
    i_cnt = total_inspection_features()
    e_cnt = total_extra_features()
    return {
        "osint_features": o_cnt,
        "inspection_features": i_cnt,
        "extra_features": e_cnt,
        "total_features": o_cnt + i_cnt + e_cnt,
    }


def _bg_run(action: str, query: str, category: str, output_file: str, player: Any) -> None:
    try:
        if action == "host_recon":
            data = quick_host_recon(query)
        elif action == "code_scan":
            data = inspect_codebase(query)
        elif action == "localhost_audit":
            data = inspect_localhost_ports()
        else:
            data = {"error": f"Unknown bg action: {action}"}
        txt = json.dumps(data, indent=2, ensure_ascii=False)
        _log(player, f"Mega Cyber Suite '{action}' complete.")
        _show(player, f"MEGA CYBER SUITE — {action.upper()}", txt)
    except Exception as e:
        msg = f"Mega Cyber Suite ({action}) notice: {e}"
        _log(player, msg)
        _show(player, "MEGA CYBER SUITE — NOTICE", msg)


def run(parameters: dict, player: Any = None, session_memory: Any = None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else {}
        action = str(p.get("action") or "catalog_summary").strip().lower()
        query = str(p.get("query") or "").strip()
        category = str(p.get("category") or "").strip()
        out_file = str(p.get("output_file") or "sample_policy_list.txt").strip()

        if action == "catalog_summary":
            s = catalog_summary()
            msg = (
                f"Total features: {s['total_features']} "
                f"(OSINT: {s['osint_features']}, Inspections: {s['inspection_features']}, Extra: {s['extra_features']})."
            )
            _log(player, msg)
            _show(player, "MEGA CYBER SUITE — CATALOG SUMMARY", json.dumps(s, indent=2))
            return msg

        if action == "search_osint":
            res = search_osint_features(query, category, limit=40)
            _show(player, "MEGA CYBER SUITE — OSINT CATALOG", json.dumps(res, indent=2))
            return f"Matched {res['matched_count']} of {res['total_osint_capabilities']} OSINT features."

        if action == "search_inspections":
            res = search_inspection_features(query, category, limit=40)
            _show(player, "MEGA CYBER SUITE — INSPECTION CATALOG", json.dumps(res, indent=2))
            return f"Matched {res['matched_count']} of {res['total_inspection_capabilities']} inspection features."

        if action == "search_extra":
            res = search_extra_features(query, category, limit=40)
            _show(player, "MEGA CYBER SUITE — EXTRA CATALOG", json.dumps(res, indent=2))
            return f"Matched {res['matched_count']} of {res['total_extra_capabilities']} extra features."

        if action == "token_hash_check":
            res = inspect_token_or_hash(query)
            _show(player, "MEGA CYBER SUITE — TOKEN/HASH CHECK", json.dumps(res, indent=2))
            return f"Inspected input as {res.get('type')}."

        if action == "password_audit":
            res = evaluate_password(query)
            _show(player, "MEGA CYBER SUITE — PASSWORD AUDIT", json.dumps(res, indent=2))
            return f"Rating: {res['rating']} ({res['entropy_bits']} bits)."

        if action == "sample_wordlist":
            res = generate_sample_wordlist(query, out_file)
            _show(player, "MEGA CYBER SUITE — SAMPLE WORDLIST", json.dumps(res, indent=2))
            return f"Generated {res['count']} entries -> {res['output_file']}."

        if action in ("host_recon", "code_scan", "localhost_audit"):
            if action in ("host_recon", "code_scan") and not query:
                return f"Please provide 'query' for {action}."
            t = threading.Thread(
                target=_bg_run,
                args=(action, query, category, out_file, player),
                name=f"jarvis-mega-{action}",
                daemon=True,
            )
            t.start()
            return f"Running '{action}' in background."

        return f"Unknown action '{action}'."
    except Exception as e:
        return f"Mega Cyber Suite error: {e}"
