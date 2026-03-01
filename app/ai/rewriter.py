from __future__ import annotations

import logging

import httpx

from app.ai.prompt_templates import SYSTEM_PROMPT, build_user_prompt
from app.config import Settings
from app.domain.models import Article

logger = logging.getLogger(__name__)


class Rewriter:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._base_url = settings.openrouter_base_url
        self._api_key = settings.openrouter_api_key
        self._model = settings.openrouter_model
        self._extra_headers = {
            "HTTP-Referer": settings.openrouter_site_url,
            "X-Title": settings.openrouter_app_name,
        }

    def rewrite(self, article: Article) -> str | None:
        """
        Делает рерайт статьи через LLM.
        Возвращает готовый текст поста или None при ошибке.
        """
        prompt = build_user_prompt(article)
        try:
            text = self._call_api(prompt)
            if text:
                logger.info("rewrite ok | id=%s words=%d", article.article_id, len(text.split()))
            return text
        except Exception as exc:  # noqa: BLE001
            logger.warning("rewrite failed | id=%s error=%s", article.article_id, exc)
            return None

    def _call_api(self, prompt: str) -> str:
        url = f"{self._base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            **self._extra_headers,
        }
        payload = {
            "model": self._model,
            "max_tokens": 1000,
            "temperature": 0.7,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
        }

        with httpx.Client(timeout=30.0) as client:
            resp = client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()

        choices = data.get("choices", [])
        if not choices:
            raise RuntimeError("Empty choices in API response")
        return choices[0]["message"]["content"].strip()
