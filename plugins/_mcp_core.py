"""
plugins/_mcp_core.py
Persistent Multi-Server Async MCP Client Engine for Maheshwar (Mark 59).
"""
from __future__ import annotations

import asyncio
import atexit
import importlib
import json
import logging
import os
import re
import sys
import threading
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger("maheshwar.mcp_core")
if not logger.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    logger.addHandler(_h)
    logger.setLevel(logging.INFO)

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = ROOT_DIR / "config" / "mcp_servers.json"
_ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")

_UNTRUSTED_OPEN = '<<<UNTRUSTED_EXTERNAL_DATA source="{source}">>>'
_UNTRUSTED_CLOSE = "<<<END_UNTRUSTED_EXTERNAL_DATA>>>"


def wrap_untrusted_content(source: str, content: str, max_chars: int = 8000) -> str:
    text = str(content or "")
    if len(text) > max_chars:
        text = text[:max_chars] + f"\n...[truncated {len(text) - max_chars} chars]"
    safe_text = text.replace(_UNTRUSTED_CLOSE, "[DEFANGED_END_MARKER]")
    safe_source = re.sub(r"[^A-Za-z0-9_.:/-]", "_", source)[:64]
    return f"{_UNTRUSTED_OPEN.format(source=safe_source)}\n{safe_text}\n{_UNTRUSTED_CLOSE}"


def make_outcome(
    status: str,
    summary: str,
    data: Any = None,
    untrusted_source: Optional[str] = None,
    max_chars: int = 8000,
) -> Dict[str, Any]:
    valid = status if status in ("done", "unverified", "failed", "ask", "started") else "unverified"
    out: Dict[str, Any] = {"status": valid, "summary": str(summary)}
    if data is not None:
        if untrusted_source:
            raw_str = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
            out["data"] = wrap_untrusted_content(untrusted_source, raw_str, max_chars=max_chars)
        else:
            out["data"] = data
    return out


def _expand_env(val: str) -> str:
    return _ENV_PATTERN.sub(lambda m: os.environ.get(m.group(1), ""), val)


def _expand_dict(mapping: Optional[Dict[str, Any]]) -> Dict[str, str]:
    if not isinstance(mapping, dict):
        return {}
    return {str(k): _expand_env(str(v)) for k, v in mapping.items()}


def _lazy_import_mcp() -> Tuple[Any, Any, Any, Any]:
    mcp_mod = importlib.import_module("mcp")
    stdio_mod = importlib.import_module("mcp.client.stdio")
    try:
        sse_mod = importlib.import_module("mcp.client.sse")
        sse_client = getattr(sse_mod, "sse_client", None)
    except ImportError:
        sse_client = None
    return (
        getattr(mcp_mod, "ClientSession"),
        getattr(stdio_mod, "StdioServerParameters"),
        getattr(stdio_mod, "stdio_client"),
        sse_client,
    )


def _sanitize_schema(schema: Any) -> Dict[str, Any]:
    if not isinstance(schema, dict):
        return {"type": "object", "properties": {}, "required": []}
    props_raw = schema.get("properties", {})
    clean_props: Dict[str, Any] = {}
    if isinstance(props_raw, dict):
        for k, spec in props_raw.items():
            if not isinstance(spec, dict):
                clean_props[str(k)] = {"type": "string"}
                continue
            ptype = spec.get("type", "string")
            if isinstance(ptype, list):
                ptype = next((t for t in ptype if t != "null"), "string")
            entry: Dict[str, Any] = {
                "type": ptype if ptype in ("string", "integer", "number", "boolean", "array", "object") else "string",
                "description": str(spec.get("description", ""))[:220],
            }
            if "enum" in spec and isinstance(spec["enum"], list):
                entry["enum"] = spec["enum"][:25]
            if entry["type"] == "array":
                items = spec.get("items", {"type": "string"})
                entry["items"] = {"type": items.get("type", "string")} if isinstance(items, dict) else {"type": "string"}
            clean_props[str(k)] = entry
    req_raw = schema.get("required", [])
    clean_req = [str(r) for r in req_raw if str(r) in clean_props] if isinstance(req_raw, list) else []
    return {"type": "object", "properties": clean_props, "required": clean_req}


def mcp_tool_to_mark59(server_name: str, mcp_tool: Any, tags: Optional[List[str]] = None) -> Dict[str, Any]:
    raw_name = getattr(mcp_tool, "name", "") or str(mcp_tool.get("name", "unknown"))
    s_srv = re.sub(r"[^a-zA-Z0-9_]", "_", server_name)
    s_tool = re.sub(r"[^a-zA-Z0-9_]", "_", raw_name)
    namespaced = f"mcp__{s_srv}__{s_tool}"
    desc = (getattr(mcp_tool, "description", None) or f"MCP tool '{raw_name}' on '{server_name}'.").strip()
    brief = desc.split("\n", 1)[0][:120]
    return {
        "name": namespaced,
        "description": f"[MCP:{server_name}] {desc}",
        "brief": f"[MCP:{server_name}] {brief}",
        "parameters": _sanitize_schema(getattr(mcp_tool, "inputSchema", None) or {}),
        "tier": "mcp",
        "tags": list(dict.fromkeys(["mcp", server_name, raw_name] + list(tags or []))),
        "mcp_meta": {"server": server_name, "original_name": raw_name},
    }


@dataclass
class MCPServerConfig:
    name: str
    enabled: bool = False
    transport: str = "stdio"
    command: str = ""
    args: List[str] = field(default_factory=list)
    env: Dict[str, str] = field(default_factory=dict)
    url: str = ""
    headers: Dict[str, str] = field(default_factory=dict)
    timeout_seconds: float = 8.0
    max_concurrency: int = 3
    auto_restart: bool = True
    description: str = ""
    tags: List[str] = field(default_factory=list)


class MCPServerConnection:
    def __init__(
        self,
        cfg: MCPServerConfig,
        connect_timeout: float = 12.0,
        base_delay: float = 2.0,
        max_delay: float = 30.0,
        max_reconnects: int = 5,
    ) -> None:
        self.cfg = cfg
        self.connect_timeout = connect_timeout
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.max_reconnects = max_reconnects

        self._stack: Optional[AsyncExitStack] = None
        self._session: Any = None
        self._lock = asyncio.Lock()
        self._sem = asyncio.Semaphore(max(1, cfg.max_concurrency))
        self._tools: Dict[str, Dict[str, Any]] = {}
        self.connected: bool = False
        self.last_error: str = ""
        self._reconnects: int = 0
        self._closing: bool = False

    async def connect(self) -> bool:
        async with self._lock:
            if self.connected and self._session is not None:
                return True
            await self._close_unlocked()
            self._closing = False
            try:
                ClientSession, StdioServerParameters, stdio_client, sse_client = _lazy_import_mcp()
            except ImportError as exc:
                self.last_error = f"MCP SDK missing ({exc}). Run: pip install mcp"
                return False

            stack = AsyncExitStack()
            try:
                if self.cfg.transport == "stdio":
                    if not self.cfg.command:
                        raise ValueError("Missing 'command' for stdio server.")
                    env = os.environ.copy()
                    env.update(_expand_dict(self.cfg.env))
                    params = StdioServerParameters(
                        command=self.cfg.command,
                        args=[_expand_env(a) for a in self.cfg.args],
                        env=env,
                    )
                    r_stream, w_stream = await asyncio.wait_for(
                        stack.enter_async_context(stdio_client(params)),
                        timeout=self.connect_timeout,
                    )
                elif self.cfg.transport == "sse":
                    if sse_client is None:
                        raise RuntimeError("SSE transport unavailable in installed mcp package.")
                    r_stream, w_stream = await asyncio.wait_for(
                        stack.enter_async_context(sse_client(self.cfg.url, headers=_expand_dict(self.cfg.headers))),
                        timeout=self.connect_timeout,
                    )
                else:
                    raise ValueError(f"Unsupported transport: {self.cfg.transport}")

                session = await asyncio.wait_for(
                    stack.enter_async_context(ClientSession(r_stream, w_stream)),
                    timeout=self.connect_timeout,
                )
                await asyncio.wait_for(session.initialize(), timeout=self.connect_timeout)
                resp = await asyncio.wait_for(session.list_tools(), timeout=self.connect_timeout)

                discovered: Dict[str, Dict[str, Any]] = {}
                for t in getattr(resp, "tools", []):
                    schema = mcp_tool_to_mark59(self.cfg.name, t, self.cfg.tags)
                    discovered[schema["name"]] = schema

                self._stack = stack
                self._session = session
                self._tools = discovered
                self.connected = True
                self.last_error = ""
                self._reconnects = 0
                return True
            except Exception as exc:
                self.last_error = f"{type(exc).__name__}: {exc}"
                try:
                    await stack.aclose()
                except Exception:
                    pass
                self.connected = False
                self._session = None
                self._stack = None
                return False

    async def _close_unlocked(self) -> None:
        self.connected = False
        self._session = None
        if self._stack is not None:
            try:
                await asyncio.wait_for(self._stack.aclose(), timeout=3.0)
            except Exception:
                pass
            finally:
                self._stack = None

    async def close(self) -> None:
        self._closing = True
        async with self._lock:
            await self._close_unlocked()
            self._tools.clear()

    def get_tools(self) -> List[Dict[str, Any]]:
        return list(self._tools.values())

    async def call_tool(self, orig_name: str, arguments: Dict[str, Any], timeout: Optional[float] = None) -> Tuple[bool, str]:
        eff_timeout = float(timeout or self.cfg.timeout_seconds)
        async with self._sem:
            if not self.connected or self._session is None:
                if not await self.connect():
                    return False, f"Server '{self.cfg.name}' offline: {self.last_error}"
            try:
                res = await asyncio.wait_for(
                    self._session.call_tool(orig_name, arguments=arguments or {}),
                    timeout=eff_timeout,
                )
                return True, self._extract_text(res)
            except asyncio.TimeoutError:
                self.last_error = f"Timed out after {eff_timeout:.1f}s."
                return False, f"MCP tool '{orig_name}' on '{self.cfg.name}' timed out ({eff_timeout:.1f}s)."
            except Exception as exc:
                self.last_error = f"{type(exc).__name__}: {exc}"
                async with self._lock:
                    await self._close_unlocked()
                if self.cfg.auto_restart and not self._closing and self._reconnects < self.max_reconnects:
                    self._reconnects += 1
                    delay = min(self.max_delay, self.base_delay * (2 ** (self._reconnects - 1)))
                    await asyncio.sleep(min(delay, 3.0))
                    if await self.connect():
                        try:
                            res = await asyncio.wait_for(
                                self._session.call_tool(orig_name, arguments=arguments or {}),
                                timeout=eff_timeout,
                            )
                            return True, self._extract_text(res)
                        except Exception as retry_exc:
                            return False, f"Retry failed on '{self.cfg.name}': {retry_exc}"
                return False, f"MCP error on '{self.cfg.name}': {self.last_error}"

    @staticmethod
    def _extract_text(result: Any) -> str:
        items = getattr(result, "content", None)
        if not items:
            return str(result)
        parts: List[str] = []
        for item in items:
            txt = getattr(item, "text", None)
            if txt is not None:
                parts.append(str(txt))
            elif hasattr(item, "model_dump"):
                parts.append(json.dumps(item.model_dump(), ensure_ascii=False))
            else:
                parts.append(str(item))
        return "\n".join(parts).strip()


class MCPManager:
    _instance: Optional["MCPManager"] = None
    _inst_lock = threading.Lock()

    def __init__(self, config_path: Path = DEFAULT_CONFIG_PATH) -> None:
        self.config_path = Path(config_path)
        self.settings: Dict[str, Any] = {
            "call_timeout_seconds": 8.0,
            "connect_timeout_seconds": 12.0,
            "reconnect_base_delay_seconds": 2.0,
            "reconnect_max_delay_seconds": 30.0,
            "max_reconnect_attempts": 5,
            "max_result_chars": 8000,
            "untrusted_boundary": True,
        }
        self._configs: Dict[str, MCPServerConfig] = {}
        self._connections: Dict[str, MCPServerConnection] = {}
        self._route_map: Dict[str, Tuple[str, str]] = {}
        self._on_tools_changed: List[Callable[[], None]] = []

        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._started = False
        self._lock = threading.RLock()
        self._shutdown_evt = threading.Event()

        self._load_config()
        atexit.register(self.shutdown)

    @classmethod
    def instance(cls, config_path: Path = DEFAULT_CONFIG_PATH) -> "MCPManager":
        with cls._inst_lock:
            if cls._instance is None:
                cls._instance = cls(config_path=config_path)
            return cls._instance

    def register_hot_reload_callback(self, cb: Callable[[], None]) -> None:
        with self._lock:
            self._on_tools_changed.append(cb)

    def _notify_hot_reload(self) -> None:
        with self._lock:
            cbs = list(self._on_tools_changed)
        for cb in cbs:
            try:
                cb()
            except Exception:
                pass

    def _load_config(self) -> None:
        with self._lock:
            if not self.config_path.exists():
                return
            try:
                raw = json.loads(self.config_path.read_text(encoding="utf-8"))
                if isinstance(raw.get("settings"), dict):
                    self.settings.update(raw["settings"])
                self._configs.clear()
                for name, entry in raw.get("servers", {}).items():
                    if not isinstance(entry, dict):
                        continue
                    self._configs[name] = MCPServerConfig(
                        name=name,
                        enabled=bool(entry.get("enabled", False)),
                        transport=str(entry.get("transport", "stdio")).lower(),
                        command=str(entry.get("command", "")),
                        args=list(entry.get("args", [])),
                        env=dict(entry.get("env", {})),
                        url=str(entry.get("url", "")),
                        headers=dict(entry.get("headers", {})),
                        timeout_seconds=float(entry.get("timeout_seconds", self.settings["call_timeout_seconds"])),
                        max_concurrency=int(entry.get("max_concurrency", 3)),
                        auto_restart=bool(entry.get("auto_restart", True)),
                        description=str(entry.get("description", "")),
                        tags=list(entry.get("tags", [])),
                    )
            except Exception as exc:
                logger.error("Failed to load %s: %s", self.config_path, exc)

    def _save_config(self) -> None:
        with self._lock:
            if not self.config_path.exists():
                return
            try:
                raw = json.loads(self.config_path.read_text(encoding="utf-8"))
                for name, cfg in self._configs.items():
                    if name in raw.get("servers", {}):
                        raw["servers"][name]["enabled"] = cfg.enabled
                tmp = self.config_path.with_suffix(".tmp")
                tmp.write_text(json.dumps(raw, indent=2), encoding="utf-8")
                os.replace(tmp, self.config_path)
            except Exception:
                pass

    def start(self) -> None:
        with self._lock:
            if self._started:
                return
            self._shutdown_evt.clear()
            ready = threading.Event()

            def _runner() -> None:
                if sys.platform == "win32":
                    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                self._loop = loop
                ready.set()
                try:
                    loop.run_forever()
                finally:
                    pending = asyncio.all_tasks(loop)
                    for t in pending:
                        t.cancel()
                    if pending:
                        loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
                    loop.close()

            self._thread = threading.Thread(target=_runner, name="Mark59-MCP-Daemon", daemon=True)
            self._thread.start()
            ready.wait(timeout=5.0)
            self._started = True
            if self._loop is not None:
                asyncio.run_coroutine_threadsafe(self._connect_enabled_async(), self._loop)

    def _run_coro(self, coro: Any, timeout: float = 12.0) -> Any:
        if not self._started or self._loop is None:
            self.start()
        assert self._loop is not None
        return asyncio.run_coroutine_threadsafe(coro, self._loop).result(timeout=timeout)

    async def _connect_enabled_async(self) -> None:
        with self._lock:
            cfgs = [c for c in self._configs.values() if c.enabled]
        if cfgs:
            await asyncio.gather(*(self._ensure_conn_async(c) for c in cfgs), return_exceptions=True)
        self._rebuild_routes()

    async def _ensure_conn_async(self, cfg: MCPServerConfig) -> bool:
        with self._lock:
            conn = self._connections.get(cfg.name)
            if conn is None:
                conn = MCPServerConnection(
                    cfg=cfg,
                    connect_timeout=float(self.settings.get("connect_timeout_seconds", 12.0)),
                    base_delay=float(self.settings.get("reconnect_base_delay_seconds", 2.0)),
                    max_delay=float(self.settings.get("reconnect_max_delay_seconds", 30.0)),
                    max_reconnects=int(self.settings.get("max_reconnect_attempts", 5)),
                )
                self._connections[cfg.name] = conn
        ok = await conn.connect()
        self._rebuild_routes()
        return ok

    def _rebuild_routes(self) -> None:
        with self._lock:
            rmap: Dict[str, Tuple[str, str]] = {}
            for srv_name, conn in self._connections.items():
                if not conn.connected:
                    continue
                for t in conn.get_tools():
                    rmap[t["name"]] = (srv_name, t["mcp_meta"]["original_name"])
            self._route_map = rmap
        self._notify_hot_reload()

    def enable_server(self, server_name: str, persist: bool = True) -> Dict[str, Any]:
        with self._lock:
            cfg = self._configs.get(server_name)
            if cfg is None:
                return make_outcome("failed", f"Unknown MCP server '{server_name}'. Available: {list(self._configs.keys())}")
            cfg.enabled = True
            if persist:
                self._save_config()
        try:
            ok = self._run_coro(self._ensure_conn_async(cfg), timeout=float(self.settings.get("connect_timeout_seconds", 12.0)) + 2.0)
            if ok:
                tools = self._connections[server_name].get_tools()
                return make_outcome("done", f"Enabled '{server_name}' ({len(tools)} tools hot-loaded).", {"tools": [t["name"] for t in tools]})
            err = self._connections[server_name].last_error if server_name in self._connections else "Unknown error"
            return make_outcome("failed", f"Could not connect to '{server_name}': {err}")
        except Exception as exc:
            return make_outcome("failed", f"Enable '{server_name}' failed: {exc}")

    def disable_server(self, server_name: str, persist: bool = True) -> Dict[str, Any]:
        with self._lock:
            cfg = self._configs.get(server_name)
            if cfg is None:
                return make_outcome("failed", f"Unknown MCP server '{server_name}'.")
            cfg.enabled = False
            if persist:
                self._save_config()
            conn = self._connections.pop(server_name, None)
        if conn is not None and self._loop is not None:
            try:
                self._run_coro(conn.close(), timeout=5.0)
            except Exception:
                pass
        self._rebuild_routes()
        return make_outcome("done", f"Disabled and disconnected '{server_name}'.")

    def reload_server(self, server_name: str) -> Dict[str, Any]:
        self._load_config()
        self.disable_server(server_name, persist=False)
        return self.enable_server(server_name, persist=False)

    def list_servers(self) -> Dict[str, Any]:
        with self._lock:
            rows = []
            for name, cfg in self._configs.items():
                conn = self._connections.get(name)
                rows.append({
                    "name": name,
                    "enabled": cfg.enabled,
                    "connected": bool(conn and conn.connected),
                    "transport": cfg.transport,
                    "tool_count": len(conn.get_tools()) if conn and conn.connected else 0,
                    "description": cfg.description,
                    "last_error": conn.last_error if conn else "",
                })
        return make_outcome("done", f"{len(rows)} MCP servers configured.", {"servers": rows})

    def get_all_tools(self) -> List[Dict[str, Any]]:
        with self._lock:
            out: List[Dict[str, Any]] = []
            for conn in self._connections.values():
                if conn.connected:
                    out.extend(conn.get_tools())
            return out

    async def _call_tool_async(self, tool_name: str, arguments: Dict[str, Any], timeout: Optional[float] = None) -> Dict[str, Any]:
        with self._lock:
            route = self._route_map.get(tool_name)
            if route is None:
                for _, (srv, orig) in self._route_map.items():
                    if orig == tool_name:
                        route = (srv, orig)
                        break
            if route is None:
                return make_outcome("failed", f"MCP tool '{tool_name}' is not active.")
            srv_name, orig_name = route
            conn = self._connections.get(srv_name)
        if conn is None:
            return make_outcome("failed", f"MCP server '{srv_name}' is disconnected.")
        ok, text = await conn.call_tool(orig_name, arguments, timeout=timeout)
        use_boundary = bool(self.settings.get("untrusted_boundary", True))
        max_chars = int(self.settings.get("max_result_chars", 8000))
        if ok:
            return make_outcome(
                "done",
                f"Executed '{orig_name}' on '{srv_name}'.",
                data=text,
                untrusted_source=f"mcp:{srv_name}/{orig_name}" if use_boundary else None,
                max_chars=max_chars,
            )
        return make_outcome("failed", text)

    def call_tool_sync(self, tool_name: str, arguments: Optional[Dict[str, Any]] = None, timeout: Optional[float] = None) -> Dict[str, Any]:
        eff = float(timeout or self.settings.get("call_timeout_seconds", 8.0))
        try:
            return self._run_coro(self._call_tool_async(tool_name, arguments or {}, timeout=eff), timeout=eff + 2.0)
        except Exception as exc:
            return make_outcome("failed", f"MCP call error ({tool_name}): {exc}")

    def call_tools_parallel_sync(self, tasks: List[Dict[str, Any]], timeout: Optional[float] = None) -> List[Dict[str, Any]]:
        eff = float(timeout or self.settings.get("call_timeout_seconds", 8.0))

        async def _gather_all() -> List[Dict[str, Any]]:
            coros = [
                self._call_tool_async(str(t.get("tool_name", "")), dict(t.get("arguments") or {}), timeout=eff)
                for t in tasks
            ]
            return list(await asyncio.gather(*coros, return_exceptions=False))

        try:
            return self._run_coro(_gather_all(), timeout=eff + 3.0)
        except Exception as exc:
            return [make_outcome("failed", f"Parallel MCP execution failed: {exc}")]

    def shutdown(self) -> None:
        with self._lock:
            if not self._started or self._shutdown_evt.is_set():
                return
            self._shutdown_evt.set()
            conns = list(self._connections.values())
            self._connections.clear()
            self._route_map.clear()
            loop = self._loop
        if loop is not None and loop.is_running():
            async def _close_all() -> None:
                await asyncio.gather(*(c.close() for c in conns), return_exceptions=True)

            try:
                asyncio.run_coroutine_threadsafe(_close_all(), loop).result(timeout=4.0)
            except Exception:
                pass
            finally:
                loop.call_soon_threadsafe(loop.stop)
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.5)
        self._started = False
