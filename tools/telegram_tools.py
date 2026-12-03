"""telegram_tools.py — Dispatches messages (with optional inline buttons) via Telegram Bot API."""

import os
from pathlib import Path
import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")


def _creds():
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if token in ("", "your_bot_token_here"):
        token = ""
    if chat_id in ("", "your_chat_id_here"):
        chat_id = ""
    return token, chat_id


def api(method: str, payload: dict) -> dict:
    token, _ = _creds()
    if not token:
        return {"ok": False, "description": "no token"}
    try:
        return requests.post(f"https://api.telegram.org/bot{token}/{method}", json=payload, timeout=20).json()
    except Exception as e:
        return {"ok": False, "description": str(e)}


def keyboard(rows: list) -> dict:
    """rows: [[(label, callback_data), ...], ...] -> Telegram inline_keyboard."""
    return {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in rows]}


def send_telegram(message: str, buttons: list = None, chat_id: str = None,
                  parse_mode: str = "Markdown") -> str:
    """Send a message to Telegram via Bot API.

    Args:
        message: Text to send (Markdown by default, or HTML with parse_mode="HTML").
        buttons: Optional inline buttons as rows of (label, callback_data).
        chat_id: Target chat; defaults to TELEGRAM_CHAT_ID.
    """
    token, default_chat = _creds()
    chat_id = chat_id or default_chat

    if not token or not chat_id:
        return (
            "✓ [TELEGRAM TEST MODE] Message simulated (token/chat id not configured):\n"
            f"-----------------------------------------\n{message}\n"
            + (f"[buttons] {buttons}\n" if buttons else "")
            + "-----------------------------------------"
        )

    payload = {
        "chat_id": chat_id,
        "text": message[:4096],
        "parse_mode": parse_mode,
        "disable_web_page_preview": True,
    }
    if buttons:
        payload["reply_markup"] = keyboard(buttons)

    resp = api("sendMessage", payload)
    if resp.get("ok"):
        return "✓ Message delivered to Telegram successfully!"

    # Formatting errors are common with LLM text: retry as plain text
    payload.pop("parse_mode", None)
    resp = api("sendMessage", payload)
    if resp.get("ok"):
        return "✓ Message delivered (plain text fallback)!"
    return f"Telegram API Error: {resp.get('description')}"


def answer_callback(callback_id: str, text: str = ""):
    api("answerCallbackQuery", {"callback_query_id": callback_id, "text": text})


def send_typing(chat_id: str):
    api("sendChatAction", {"chat_id": chat_id, "action": "typing"})
