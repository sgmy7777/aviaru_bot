from __future__ import annotations

import logging

import httpx

logger = logging.getLogger(__name__)


class TelegramPublisher:
    def __init__(self, bot_token: str, channel: str, alert_chat_id: str = "") -> None:
        self._bot_token = bot_token
        self._channel = channel
        self._alert_chat_id = alert_chat_id

    def publish(self, text: str) -> None:
        if not self._bot_token:
            raise RuntimeError("TELEGRAM_BOT_TOKEN is empty")
        if not self._channel:
            raise RuntimeError("TELEGRAM_CHANNEL is empty")
        self._send(self._channel, text)

    def send_alert(self, message: str) -> None:
        if not self._alert_chat_id:
            logger.warning("ALERT (no alert chat): %s", message)
            return
        try:
            self._send(self._alert_chat_id, f"🚨 aviaru_bot ALERT\n\n{message}")
        except Exception as exc:  # noqa: BLE001
            logger.error("alert send failed: %s", exc)

    def _send(self, chat_id: str, text: str) -> None:
        url = f"https://api.telegram.org/bot{self._bot_token}/sendMessage"
        payload = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "Markdown",
            "disable_web_page_preview": True,
        }
        with httpx.Client(timeout=20.0) as client:
            resp = client.post(url, json=payload)
            if resp.is_success:
                return
            # Fallback без parse_mode
            details = self._error(resp)
            if resp.status_code == 400 and "can't parse entities" in details.lower():
                payload.pop("parse_mode")
                resp2 = client.post(url, json=payload)
                if resp2.is_success:
                    return
                details = self._error(resp2)
        raise RuntimeError(f"Telegram error {resp.status_code}: {details}")

    @staticmethod
    def _error(resp: httpx.Response) -> str:
        try:
            return resp.json().get("description", "") or resp.text.strip()
        except Exception:  # noqa: BLE001
            return resp.text.strip() or "unknown"
