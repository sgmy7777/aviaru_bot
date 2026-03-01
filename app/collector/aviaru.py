from __future__ import annotations

import hashlib
import logging
import re
import time
from datetime import date, datetime, timedelta

from bs4 import BeautifulSoup
import httpx

from app.domain.models import Article

logger = logging.getLogger(__name__)

REQUEST_DELAY = 1.0


class AviaruCollector:
    """
    Парсит список новостей с aviaru.net и читает полный текст с aex.ru.

    Структура:
      aviaru.net/news/civil/  ->  список ссылок на aex.ru/news/...
      aex.ru/news/...         ->  полный текст статьи
    """

    def __init__(self, user_agent: str, feed_urls: list[str], date_window_days: int = 3) -> None:
        self._headers = {
            "User-Agent": user_agent,
            "Accept-Language": "ru-RU,ru;q=0.9",
        }
        self._feed_urls = feed_urls
        self._date_window_days = date_window_days

    def _cutoff_date(self) -> date:
        """Возвращает самую раннюю допустимую дату публикации."""
        return date.today() - timedelta(days=self._date_window_days - 1)

    def _is_within_window(self, published_at: str) -> bool:
        """
        Проверяет что статья попадает в окно date_window_days.
        Формат даты: 'HH:MM DD.MM.YYYY'
        Если дату распарсить не удалось — пропускаем статью на всякий случай.
        """
        if not published_at:
            return False
        m = re.search(r"(\d{2}\.\d{2}\.\d{4})", published_at)
        if not m:
            return False
        try:
            article_date = datetime.strptime(m.group(1), "%d.%m.%Y").date()
            return article_date >= self._cutoff_date()
        except ValueError:
            return False

    # ──────────────────────────────────────────────
    # Публичный API
    # ──────────────────────────────────────────────

    def fetch_articles(self) -> list[Article]:
        """Собирает свежие статьи со всех категорий за последние date_window_days дней."""
        articles: list[Article] = []
        seen_urls: set[str] = set()
        skipped_date = 0

        with httpx.Client(headers=self._headers, timeout=20.0, follow_redirects=True) as client:
            for feed_url in self._feed_urls:
                category = self._url_to_category(feed_url)
                try:
                    items = self._fetch_feed_page(client, feed_url, category)
                    logger.info("feed fetched | url=%s items=%d", feed_url, len(items))
                except Exception as exc:  # noqa: BLE001
                    logger.warning("feed error | url=%s error=%s", feed_url, exc)
                    continue

                for item in items:
                    if item.source_url in seen_urls:
                        continue

                    # Фильтр по дате
                    if not self._is_within_window(item.published_at):
                        skipped_date += 1
                        continue

                    seen_urls.add(item.source_url)
                    articles.append(item)
                    time.sleep(REQUEST_DELAY)

        logger.info(
            "total fetched | count=%d skipped_date=%d cutoff=%s",
            len(articles), skipped_date, self._cutoff_date().strftime("%d.%m.%Y"),
        )
        return articles

    def fetch_full_text(self, article: Article) -> str:
        """Загружает полный текст статьи с aex.ru."""
        try:
            with httpx.Client(headers=self._headers, timeout=20.0, follow_redirects=True) as client:
                resp = client.get(article.source_url)
                resp.raise_for_status()
                return self._parse_full_text(resp.text)
        except Exception as exc:  # noqa: BLE001
            logger.warning("full text error | url=%s error=%s", article.source_url, exc)
            return article.summary

    # ──────────────────────────────────────────────
    # Парсинг списка статей
    # ──────────────────────────────────────────────

    def _fetch_feed_page(
        self, client: httpx.Client, feed_url: str, category: str
    ) -> list[Article]:
        resp = client.get(feed_url)
        resp.raise_for_status()
        return self._parse_feed(resp.text, category)

    def _parse_feed(self, html: str, category: str) -> list[Article]:
        soup = BeautifulSoup(html, "lxml")
        articles: list[Article] = []

        # Каждая новость на aviaru.net — это <a href="//www.aex.ru/news/...">заголовок</a>
        # с кратким текстом и датой внутри родительского блока
        for link in soup.find_all("a", href=True):
            href = link["href"]

            # Фильтруем только ссылки на aex.ru/news/
            if "aex.ru/news/" not in href:
                continue

            # Нормализуем URL
            if href.startswith("//"):
                href = "https:" + href
            elif not href.startswith("http"):
                continue

            title = link.get_text(strip=True)
            if not title or len(title) < 10:
                continue

            # Ищем краткое описание — следующий текстовый узел или соседний тег
            summary = ""
            parent = link.parent
            if parent:
                # Берём весь текст родителя минус заголовок
                full = parent.get_text(" ", strip=True)
                summary = full.replace(title, "").strip()
                # Убираем дату из начала/конца
                summary = re.sub(r"^\d{1,2}:\d{2}\s+\d{2}\.\d{2}\.\d{4}", "", summary).strip()
                summary = re.sub(r"\d{1,2}:\d{2}\s+\d{2}\.\d{2}\.\d{4}$", "", summary).strip()

            # Дата из текста рядом с ссылкой
            published_at = self._extract_date(parent.get_text(" ", strip=True) if parent else "")

            article_id = hashlib.sha256(href.encode()).hexdigest()[:24]

            articles.append(Article(
                article_id=article_id,
                title=title,
                summary=summary[:500],
                full_text="",
                source_url=href,
                category=category,
                published_at=published_at,
            ))

        return articles

    # ──────────────────────────────────────────────
    # Парсинг полного текста aex.ru
    # ──────────────────────────────────────────────

    def _parse_full_text(self, html: str) -> str:
        soup = BeautifulSoup(html, "lxml")

        # aex.ru хранит текст статьи в нескольких возможных контейнерах
        candidates = [
            soup.find("div", class_="newstext"),
            soup.find("div", class_="news-text"),
            soup.find("div", class_="article-text"),
            soup.find("div", id="newstext"),
            soup.find("td", class_="newstext"),
        ]

        for container in candidates:
            if container:
                # Убираем рекламные блоки и навигацию
                for tag in container.find_all(["script", "style", "ins", "iframe"]):
                    tag.decompose()
                text = container.get_text(" ", strip=True)
                text = re.sub(r"\s{2,}", " ", text).strip()
                if len(text) >= 100:
                    return text

        # Fallback — собираем все параграфы достаточной длины
        parts = []
        for p in soup.find_all("p"):
            t = p.get_text(" ", strip=True)
            if len(t) >= 40:
                parts.append(t)
        return " ".join(parts[:10]).strip()

    # ──────────────────────────────────────────────
    # Утилиты
    # ──────────────────────────────────────────────

    @staticmethod
    def _url_to_category(url: str) -> str:
        """Извлекает категорию из URL: /news/civil/ -> civil"""
        m = re.search(r"/news/(\w+)/?", url)
        return m.group(1) if m else "unknown"

    @staticmethod
    def _extract_date(text: str) -> str:
        """Извлекает дату вида 'HH:MM DD.MM.YYYY' из текста."""
        m = re.search(r"(\d{1,2}:\d{2}\s+\d{2}\.\d{2}\.\d{4})", text)
        return m.group(1) if m else ""
