from __future__ import annotations

import logging

import httpx

logger = logging.getLogger(__name__)


class TelegramPublisher:
    def __init__(self, bot_token: str, channel: str, alert_chat_id: str = "") -> None:
        self._bot_token = bot_token
        self._channel = channel
        self._alert_chat_id = alert_chat_id

    def publish(self, text: str, photo_url: str | None = None) -> None:
        if not self._bot_token:
            raise RuntimeError("TELEGRAM_BOT_TOKEN is empty")
        if not self._channel:
            raise RuntimeError("TELEGRAM_CHANNEL is empty")
        if photo_url:
            self._send_photo(self._channel, text, photo_url)
        else:
            self._send_text(self._channel, text)

    def send_alert(self, message: str) -> None:
        if not self._alert_chat_id:
            logger.warning("ALERT (no alert chat): %s", message)
            return
        try:
            self._send_text(self._alert_chat_id, f"🚨 aviaru_bot ALERT\n\n{message}")
        except Exception as exc:  # noqa: BLE001
            logger.error("alert send failed: %s", exc)

    def _send_photo(self, chat_id: str, caption: str, photo_url: str) -> None:
        """Отправляет фото с подписью. При ошибке — fallback на текст."""
        url = f"https://api.telegram.org/bot{self._bot_token}/sendPhoto"
        # Telegram caption ограничен 1024 символами
        if len(caption) > 1024:
            caption = caption[:1020] + "..."
        payload = {
            "chat_id": chat_id,
            "photo": photo_url,
            "caption": caption,
            "parse_mode": "Markdown",
        }
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(url, json=payload)
            if resp.is_success:
                return
            logger.warning(
                "sendPhoto failed (status=%s), falling back to text | error=%s",
                resp.status_code, self._error(resp),
            )
            # Fallback — публикуем без фото
            self._send_text(chat_id, caption, client=client)

    def _send_text(
        self,
        chat_id: str,
        text: str,
        client: httpx.Client | None = None,
    ) -> None:
        url = f"https://api.telegram.org/bot{self._bot_token}/sendMessage"
        payload = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "Markdown",
            "disable_web_page_preview": True,
        }

        def _post(c: httpx.Client) -> httpx.Response:
            return c.post(url, json=payload)

        def _post_no_parse(c: httpx.Client) -> httpx.Response:
            p = dict(payload)
            p.pop("parse_mode")
            return c.post(url, json=p)

        if client is not None:
            resp = _post(client)
            if resp.is_success:
                return
            if resp.status_code == 400 and "can't parse entities" in self._error(resp).lower():
                resp = _post_no_parse(client)
                if resp.is_success:
                    return
        else:
            with httpx.Client(timeout=20.0) as c:
                resp = _post(c)
                if resp.is_success:
                    return
                if resp.status_code == 400 and "can't parse entities" in self._error(resp).lower():
                    resp = _post_no_parse(c)
                    if resp.is_success:
                        return

        raise RuntimeError(f"Telegram error {resp.status_code}: {self._error(resp)}")

    @staticmethod
    def _error(resp: httpx.Response) -> str:
        try:
            return resp.json().get("description", "") or resp.text.strip()
        except Exception:  # noqa: BLE001
            return resp.text.strip() or "unknown"
