"""
Mark 59 Plugin: On-Demand Omnichannel Hub (OpenClaw-inspired, zero 24/7 server).
Supports Telegram Bot API, Discord Webhook, Slack Webhook, and direct WhatsApp open.
"""
from __future__ import annotations
import json
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "channels.json"

DEFAULT_CONFIG = {
    "telegram_bot_token": "",
    "telegram_chat_id": "",
    "discord_webhook_url": "",
    "slack_webhook_url": "",
}

PLUGIN = {
    "name": "omnichannel_hub",
    "description": (
        "On-demand Omnichannel messaging hub. Send messages or broadcast to "
        "Telegram, Discord, Slack, or open WhatsApp directly. Use action='status' to check setup."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "Action: send, broadcast, whatsapp_open, or status.",
            },
            "channel": {
                "type": "STRING",
                "description": "Target channel for send: telegram, discord, slack, or whatsapp.",
            },
            "message": {
                "type": "STRING",
                "description": "Message text to send or broadcast.",
            },
        },
        "required": ["action"],
    },
}


def _load_config() -> dict:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not CONFIG_PATH.exists():
        CONFIG_PATH.write_text(json.dumps(DEFAULT_CONFIG, indent=2), encoding="utf-8")
        return dict(DEFAULT_CONFIG)
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return dict(DEFAULT_CONFIG)


def _post_json(url: str, payload: dict) -> tuple[bool, str]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", "User-Agent": "Mark59-Omnichannel"})
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            return True, f"HTTP {resp.status}"
    except Exception as e:
        return False, str(e)


def _send_channel(ch: str, msg: str, cfg: dict) -> str:
    ch = ch.lower().strip()
    if ch == "telegram":
        tok, cid = cfg.get("telegram_bot_token", "").strip(), cfg.get("telegram_chat_id", "").strip()
        if not tok or not cid:
            return "Telegram not configured in config/channels.json."
        ok, info = _post_json(f"https://api.telegram.org/bot{tok}/sendMessage", {"chat_id": cid, "text": msg})
        return f"Telegram: {'Sent' if ok else 'Failed'} ({info})"
    if ch == "discord":
        url = cfg.get("discord_webhook_url", "").strip()
        if not url:
            return "Discord webhook not configured in config/channels.json."
        ok, info = _post_json(url, {"content": msg})
        return f"Discord: {'Sent' if ok else 'Failed'} ({info})"
    if ch == "slack":
        url = cfg.get("slack_webhook_url", "").strip()
        if not url:
            return "Slack webhook not configured in config/channels.json."
        ok, info = _post_json(url, {"text": msg})
        return f"Slack: {'Sent' if ok else 'Failed'} ({info})"
    if ch == "whatsapp":
        webbrowser.open("https://web.whatsapp.com")
        return "WhatsApp opened directly."
    return f"Unknown channel: {ch}"


def run(parameters=None, player=None, session_memory=None) -> str:
    params = parameters or {}
    action = str(params.get("action", "status")).lower().strip()
    channel = str(params.get("channel", "")).lower().strip()
    message = str(params.get("message", "")).strip()
    cfg = _load_config()

    if action == "status":
        ready = []
        if cfg.get("telegram_bot_token") and cfg.get("telegram_chat_id"):
            ready.append("telegram")
        if cfg.get("discord_webhook_url"):
            ready.append("discord")
        if cfg.get("slack_webhook_url"):
            ready.append("slack")
        ready.append("whatsapp (direct)")
        return f"Omnichannel Hub active. Ready channels: {', '.join(ready)}. Config: config/channels.json"

    if action == "whatsapp_open":
        return _send_channel("whatsapp", message, cfg)

    if action == "send":
        if not channel:
            return "Sir, please specify a channel (telegram, discord, slack, or whatsapp)."
        if channel != "whatsapp" and not message:
            return "Sir, please provide a message to send."
        return _send_channel(channel, message, cfg)

    if action == "broadcast":
        if not message:
            return "Sir, please provide a message to broadcast."
        results = []
        if cfg.get("telegram_bot_token") and cfg.get("telegram_chat_id"):
            results.append(_send_channel("telegram", message, cfg))
        if cfg.get("discord_webhook_url"):
            results.append(_send_channel("discord", message, cfg))
        if cfg.get("slack_webhook_url"):
            results.append(_send_channel("slack", message, cfg))
        return " | ".join(results) if results else "No webhook/bot channels configured yet in config/channels.json."

    return f"Unsupported Omnichannel action: {action}"
