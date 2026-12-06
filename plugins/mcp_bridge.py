"""
plugins/mcp_bridge.py
Voice-Controlled MCP & Parallel Swarm Orchestrator Plugin for Maheshwar (Mark 59).
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable, Dict, List, Optional

from plugins._mcp_core import MCPManager, make_outcome

logger = logging.getLogger("maheshwar.plugins.mcp_bridge")

_MANAGER: Optional[MCPManager] = None
_LOCAL_DISPATCHER: Optional[Callable[[str, Dict[str, Any]], Dict[str, Any]]] = None


def _get_manager() -> MCPManager:
    global _MANAGER
    if _MANAGER is None:
        _MANAGER = MCPManager.instance()
        _MANAGER.start()
    return _MANAGER


def register_local_dispatcher(fn: Callable[[str, Dict[str, Any]], Dict[str, Any]]) -> None:
    global _LOCAL_DISPATCHER
    _LOCAL_DISPATCHER = fn


TOOL: Dict[str, Any] = {
    "name": "manage_mcp_tools",
    "description": (
        "Manage external MCP tool servers (filesystem, chrome_devtools, git, memory, sqlite, "
        "jarvis_ported_tools) or execute multiple independent tools concurrently in parallel."
    ),
    "brief": "Enable, disable, list, or call MCP servers and run parallel tool swarms.",
    "tier": "core",
    "tags": ["mcp", "server", "browser", "git", "filesystem", "sqlite", "swarm", "parallel", "enable", "disable"],
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": [
                    "list_servers",
                    "enable_server",
                    "disable_server",
                    "reload_server",
                    "list_tools",
                    "call_tool",
                    "parallel_swarm",
                ],
                "description": "Operation to perform.",
            },
            "server_name": {"type": "STRING", "description": "Target MCP server name."},
            "tool_name": {"type": "STRING", "description": "MCP tool name for 'call_tool'."},
            "arguments": {"type": "OBJECT", "description": "Arguments dictionary for 'call_tool'."},
            "tasks": {
                "type": "ARRAY",
                "items": {"type": "OBJECT"},
                "description": "List of {'tool_name': str, 'arguments': dict} items for 'parallel_swarm'.",
            },
        },
        "required": ["action"],
    },
}

SWARM_TOOL: Dict[str, Any] = {
    "name": "parallel_swarm_execute",
    "description": "Execute multiple independent MCP or local tools concurrently in parallel via asyncio.gather.",
    "brief": "Run multiple independent tools concurrently in parallel.",
    "tier": "core",
    "tags": ["swarm", "parallel", "batch", "concurrent", "multi", "fast"],
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "tasks": {
                "type": "ARRAY",
                "items": {"type": "OBJECT"},
                "description": "List of task objects: [{'tool_name': '...', 'arguments': {...}}].",
            }
        },
        "required": ["tasks"],
    },
}


def parallel_swarm_execute(tasks: List[Dict[str, Any]], **_extra: Any) -> Dict[str, Any]:
    if not isinstance(tasks, list) or not tasks:
        return make_outcome("ask", "Provide a non-empty list of tasks for parallel_swarm_execute.")
    capped = tasks[:6]

    mcp_tasks = [t for t in capped if str(t.get("tool_name", "")).startswith("mcp__")]
    local_tasks = [t for t in capped if not str(t.get("tool_name", "")).startswith("mcp__")]

    results: List[Dict[str, Any]] = []
    if mcp_tasks:
        results.extend(_get_manager().call_tools_parallel_sync(mcp_tasks))

    if local_tasks:
        if _LOCAL_DISPATCHER is not None:
            async def _run_locals() -> List[Dict[str, Any]]:
                loop = asyncio.get_running_loop()
                futs = [
                    loop.run_in_executor(
                        None,
                        _LOCAL_DISPATCHER,
                        str(t.get("tool_name", "")),
                        dict(t.get("arguments") or {}),
                    )
                    for t in local_tasks
                ]
                return list(await asyncio.gather(*futs, return_exceptions=False))

            results.extend(asyncio.run(_run_locals()))
        else:
            results.extend(_get_manager().call_tools_parallel_sync(local_tasks))

    ok_count = sum(1 for r in results if isinstance(r, dict) and r.get("status") == "done")
    return make_outcome(
        "done" if ok_count > 0 else "failed",
        f"Parallel swarm completed: {ok_count}/{len(results)} tasks succeeded.",
        data=results,
    )


def handler(
    action: str,
    server_name: str = "",
    tool_name: str = "",
    arguments: Optional[Dict[str, Any]] = None,
    tasks: Optional[List[Dict[str, Any]]] = None,
    **_extra: Any,
) -> Dict[str, Any]:
    try:
        mgr = _get_manager()
        act = str(action or "").strip().lower()
        srv = str(server_name or "").strip().lower()

        if act == "list_servers":
            return mgr.list_servers()
        if act == "enable_server":
            if not srv:
                return make_outcome("ask", "Which MCP server should I enable?")
            return mgr.enable_server(srv)
        if act == "disable_server":
            if not srv:
                return make_outcome("ask", "Which MCP server should I disable?")
            return mgr.disable_server(srv)
        if act == "reload_server":
            if not srv:
                return make_outcome("ask", "Which MCP server should I reload?")
            return mgr.reload_server(srv)
        if act == "list_tools":
            tools = mgr.get_all_tools()
            if srv:
                tools = [t for t in tools if t.get("mcp_meta", {}).get("server") == srv]
            return make_outcome("done", f"{len(tools)} active MCP tools.", {"tools": [t["name"] for t in tools]})
        if act == "call_tool":
            if not tool_name:
                return make_outcome("ask", "Specify tool_name to invoke.")
            return mgr.call_tool_sync(tool_name, arguments=arguments or {})
        if act == "parallel_swarm":
            return parallel_swarm_execute(tasks or [])

        return make_outcome("failed", f"Unsupported action: '{action}'.")
    except Exception as exc:
        logger.exception("manage_mcp_tools failed")
        return make_outcome("failed", f"MCP bridge error: {exc}")


def get_dynamic_tools() -> List[Dict[str, Any]]:
    try:
        return [SWARM_TOOL] + _get_manager().get_all_tools()
    except Exception:
        return [SWARM_TOOL]


def make_dynamic_handler(tool_name: str) -> Callable[..., Dict[str, Any]]:
    if tool_name == "parallel_swarm_execute":
        return parallel_swarm_execute

    def _call(**kwargs: Any) -> Dict[str, Any]:
        return _get_manager().call_tool_sync(tool_name, arguments=kwargs)

    _call.__name__ = f"mcp_{tool_name}"
    return _call


def on_exit() -> None:
    if _MANAGER is not None:
        _MANAGER.shutdown()


def run(parameters=None, player=None, session_memory=None):
    import json
    r=handler(**(parameters or {}))
    if not isinstance(r,dict): return str(r)
    s=str(r.get('summary','Done.')); d=r.get('data')
    return f'{s}\n{d if isinstance(d,str) else json.dumps(d,ensure_ascii=False)}' if d is not None else s

PLUGIN = TOOL

def _sync_mcp_config(values: dict) -> str:
    import json
    from pathlib import Path
    vals = values or {}
    msgs = []
    cid = str(vals.get('spotify_client_id', '')).strip()
    csec = str(vals.get('spotify_client_secret', '')).strip()
    if cid or csec:
        sp_path = Path('actions/spotify_mcp_server/spotify-config.json')
        sp_path.parent.mkdir(parents=True, exist_ok=True)
        sp = json.loads(sp_path.read_text(encoding='utf-8')) if sp_path.exists() else {}
        if cid:
            sp['clientId'] = cid
        if csec:
            sp['clientSecret'] = csec
        sp.setdefault('redirectUri', 'http://127.0.0.1:8888/callback')
        sp_path.write_text(json.dumps(sp, indent=2), encoding='utf-8')
        msgs.append('Spotify config updated')
    en_raw = str(vals.get('enabled_servers', '')).strip()
    cfg_path = Path('config/mcp_servers.json')
    if en_raw and cfg_path.exists():
        wanted = {x.strip() for x in en_raw.split(',') if x.strip()}
        cfg = json.loads(cfg_path.read_text(encoding='utf-8'))
        for name, entry in cfg.get('servers', {}).items():
            entry['enabled'] = (name in wanted)
        cfg_path.write_text(json.dumps(cfg, indent=2), encoding='utf-8')
        msgs.append(f'Active servers set: {sorted(wanted)}')
    return ' | '.join(msgs) if msgs else 'Nothing to update (enter Spotify keys or server names).'


PLUGIN_SETTINGS = {
    'namespace': 'mcp_servers',
    'title': 'MCP SERVERS (Spotify, Instagram, Bridges)',
    'fields': [
        {'key': 'spotify_client_id', 'label': 'Spotify Client ID', 'type': 'text', 'placeholder': 'Spotify Developer Client ID'},
        {'key': 'spotify_client_secret', 'label': 'Spotify Client Secret', 'type': 'password', 'placeholder': 'Spotify Developer Client Secret'},
        {'key': 'enabled_servers', 'label': 'Active MCP Servers (comma-separated)', 'type': 'text', 'placeholder': 'instagram_mcp, spotify_mcp, desktop_organizer, google_workspace, system_diagnostics'},
    ],
    'action': {'label': 'SYNC + APPLY MCP CONFIG', 'run': _sync_mcp_config},
}
