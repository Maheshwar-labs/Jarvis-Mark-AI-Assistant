from __future__ import annotations

import os
import re
import subprocess
import time
from typing import Any, Callable

import psutil

PLUGIN: dict[str, Any] = {
    "name": "windows_advanced",
    "description": (
        "Advanced Windows 10/11 system control for tasks NOT covered by computer_settings: "
        "run safe PowerShell (ps) or CMD (cmd) commands for any Windows setting/service/network/registry query, "
        "toggle Bluetooth, switch power plans (balanced/high/saver), terminate apps safely, "
        "or open any ms-settings: page and toggle a UI switch/button via UI Automation."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "ps | cmd | bluetooth | power_plan | kill_process | ui_toggle",
            },
            "command": {"type": "STRING", "description": "PowerShell or CMD command for 'ps' or 'cmd'."},
            "enabled": {"type": "BOOLEAN", "description": "True/False for 'bluetooth'."},
            "plan": {"type": "STRING", "description": "'balanced', 'high', 'saver', or power GUID for 'power_plan'."},
            "process": {"type": "STRING", "description": "App/process name (e.g. 'chrome', 'notepad') for 'kill_process'."},
            "uri": {"type": "STRING", "description": "Windows Settings URI (e.g. 'ms-settings:nightlight') for 'ui_toggle'."},
            "control_name": {"type": "STRING", "description": "UI control Name or AutomationId to toggle/click in 'ui_toggle'."},
        },
        "required": ["action"],
    },
}

_HANDLERS: dict[str, Callable[[dict[str, Any]], str]] = {}
_POWER_GUIDS = {
    "balanced": "381b4222-f694-41f0-9685-ff5bb260df2e",
    "high": "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c",
    "saver": "a1841308-3541-4fab-bc81-f71556f20b4a",
}
_PROTECTED = {"system", "idle", "csrss", "wininit", "services", "lsass", "svchost", "explorer", "python", "pythonw"}
_BLOCKED = re.compile(
    r"\b(format|diskpart|cipher\s+/w|bcdedit|reg\s+delete|rd\s+/s\s+/q\s+c:\\|remove-item\s+.*-recurse.*c:\\)\b",
    re.IGNORECASE,
)


def _register(name: str):
    def _wrap(fn: Callable[[dict[str, Any]], str]) -> Callable[[dict[str, Any]], str]:
        _HANDLERS[name] = fn
        return fn
    return _wrap


def _exec(argv: list[str], timeout: float = 12.0) -> tuple[bool, str]:
    proc = subprocess.run(
        argv, capture_output=True, text=True, timeout=timeout, creationflags=subprocess.CREATE_NO_WINDOW
    )
    return (proc.returncode == 0), (proc.stdout or proc.stderr or "").strip()


@_register("ps")
def _ps(p: dict[str, Any]) -> str:
    """Execute a safe PowerShell command silently."""
    cmd = str(p.get("command") or "").strip()
    if not cmd:
        return "No PowerShell command provided, sir."
    if _BLOCKED.search(cmd):
        return "Blocked destructive PowerShell command, sir."
    ok, out = _exec(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", cmd])
    return f"PowerShell {'done' if ok else 'error'}: {out[:220] or 'OK'}, sir."


@_register("cmd")
def _cmd(p: dict[str, Any]) -> str:
    """Execute a safe Command Prompt command silently."""
    cmd = str(p.get("command") or "").strip()
    if not cmd:
        return "No CMD command provided, sir."
    if _BLOCKED.search(cmd):
        return "Blocked destructive CMD command, sir."
    ok, out = _exec(["cmd.exe", "/d", "/s", "/c", cmd])
    return f"CMD {'done' if ok else 'error'}: {out[:220] or 'OK'}, sir."


@_register("bluetooth")
def _bluetooth(p: dict[str, Any]) -> str:
    """Toggle Bluetooth via WinRT Radio API, falling back to ms-settings UI Automation."""
    on = bool(p.get("enabled", True))
    state = "Enabled" if on else "Disabled"
    script = (
        "$null=[Windows.Devices.Radios.Radio,Windows.System.Devices,ContentType=WindowsRuntime];"
        "$m=[Windows.Foundation.AsyncOperation[Windows.Devices.Radios.RadioAccessStatus]];"
        "function A($o,$t){$x=[Windows.Foundation.WindowsRuntimeSystemExtensions].GetMethod('AsTask',@($t))"
        ".MakeGenericMethod(@()).Invoke($null,@($o));$x.Wait();$x.Result};"
        "$bt=(A ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) "
        "([Windows.Foundation.IAsyncOperation[Windows.Collections.IVectorView[Windows.Devices.Radios.Radio]]]))"
        "|?{$_.Kind -eq 'Bluetooth'}|select -First 1;"
        f"if(-not $bt){{exit 2}};if((A ($bt.SetStateAsync('{state}')) $m) -ne 'Allowed'){{exit 3}};'OK'"
    )
    ok, out = _exec(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], timeout=10.0)
    if ok and "OK" in out:
        return f"Bluetooth {'enabled' if on else 'disabled'}, sir."
    return _ui_toggle({"uri": "ms-settings:bluetooth", "control_name": "Bluetooth"})


@_register("power_plan")
def _power_plan(p: dict[str, Any]) -> str:
    """Switch active Windows power plan by alias or GUID."""
    key = str(p.get("plan") or "balanced").strip().lower()
    ok, out = _exec(["powercfg", "/setactive", _POWER_GUIDS.get(key, key)])
    return f"Power plan set to {key}, sir." if ok else f"Power plan failed: {out}, sir."


@_register("kill_process")
def _kill_process(p: dict[str, Any]) -> str:
    """Terminate user processes by name while protecting core Windows/Python processes."""
    raw = str(p.get("process") or "").strip()
    target = raw.lower().removesuffix(".exe")
    if not target:
        return "Specify a process name, sir."
    if target in _PROTECTED:
        return f"Refusing to terminate protected process '{target}', sir."
    killed = 0
    for proc in psutil.process_iter(["name"]):
        try:
            name = (proc.info.get("name") or "").lower().removesuffix(".exe")
            if name == target or target in name:
                proc.terminate()
                killed += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return f"Closed {killed} '{raw}' process(es), sir." if killed else f"'{raw}' is not running, sir."


@_register("ui_toggle")
def _ui_toggle(p: dict[str, Any]) -> str:
    """Open an ms-settings URI and toggle/click a control by Name or AutomationId."""
    import uiautomation as auto

    uri = str(p.get("uri") or "ms-settings:").strip()
    target = uri if uri.startswith("ms-settings:") else f"ms-settings:{uri}"
    os.startfile(target)  # type: ignore[attr-defined]
    q = str(p.get("control_name") or "").strip().lower()
    if not q:
        return f"Opened {target}, sir."
    time.sleep(1.0)
    win = auto.WindowControl(searchDepth=2, ClassName="ApplicationFrameWindow")
    if not win.Exists(maxSearchSeconds=2.0):
        return f"Opened {target}, sir."
    ctrl = next(
        (c for c, _ in auto.WalkControl(win, maxDepth=12)
         if q in (c.Name or "").lower() or q == (c.AutomationId or "").lower()),
        None,
    )
    if ctrl is None:
        return f"Opened {target}, but '{p.get('control_name')}' was not found, sir."
    for method in ("Toggle", "Invoke", "Click"):
        fn = getattr(ctrl, method, None)
        if callable(fn):
            fn()
            break
    return f"Toggled '{p.get('control_name')}' in {target}, sir."


def run(parameters: dict, player=None, session_memory=None) -> str:
    """Plugin entry point called by JARVIS on a worker thread; never raises."""
    p = parameters or {}
    act = str(p.get("action") or "").strip().lower()
    handler = _HANDLERS.get(act)
    try:
        out = handler(p) if handler else f"Unknown action '{act}', sir."
    except Exception as exc:
        out = f"windows_advanced error ({act}): {exc}"
    if player is not None and hasattr(player, "write_log"):
        try:
            player.write_log(f"[windows_advanced] {out}")
        except Exception:
            pass
    return out