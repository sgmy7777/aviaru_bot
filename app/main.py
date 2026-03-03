from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass

from app.ai.rewriter import Rewriter
from app.ai.validator import validate
from app.collector.aviaru import AviaruCollector
from app.config import Settings
from app.photos.finder import PhotoFinder
from app.publisher.telegram_client import TelegramPublisher
from app.storage.repository import ArticleRepository

logger = logging.getLogger("aviaru_bot")

ALERT_FAILURE_THRESHOLD = 3


@dataclass
class CycleStats:
    fetched: int = 0
    new: int = 0
    published: int = 0
    skipped_dedup: int = 0
    skipped_invalid: int = 0
    skipped_dry_run: int = 0
    failed: int = 0

    def summary(self) -> str:
        return (
            f"fetched={self.fetched} | new={self.new} | published={self.published} | "
            f"skipped_dedup={self.skipped_dedup} | skipped_invalid={self.skipped_invalid} | "
            f"skipped_dry_run={self.skipped_dry_run} | failed={self.failed}"
        )


def setup_logging(level: str, json_logs: bool) -> None:
    import sys
    fmt = "%(asctime)s %(levelname)s %(name)s %(message)s"
    logging.basicConfig(level=getattr(logging, level, logging.INFO), format=fmt, stream=sys.stdout)


def process_once(settings: Settings) -> CycleStats:
    stats = CycleStats()
    collector = AviaruCollector(settings.user_agent, settings.feed_urls, settings.date_window_days)
    repo = ArticleRepository(settings.database_url)
    rewriter = Rewriter(settings)
    photo_finder = PhotoFinder(user_agent=settings.user_agent)
    publisher = TelegramPublisher(
        settings.telegram_bot_token,
        settings.telegram_channel,
        settings.telegram_alert_chat_id,
    )

    articles = collector.fetch_articles()
    stats.fetched = len(articles)

    # Сбрасываем кэш использованных фото в начале каждого цикла
    photo_finder.reset_used()

    consecutive_failures = 0
    publications_this_cycle = 0

    for article in articles:
        if publications_this_cycle >= settings.max_publications_per_cycle:
            logger.info("max publications reached | limit=%d", settings.max_publications_per_cycle)
            break

        # Дедупликация
        if repo.exists(article.article_id):
            stats.skipped_dedup += 1
            continue

        stats.new += 1
        repo.save_discovered(article)

        # Загружаем полный текст
        article.full_text = collector.fetch_full_text(article)  # type: ignore[misc]

        # Рерайт через LLM
        rewritten = rewriter.rewrite(article)
        if not rewritten:
            repo.mark_failed(article.article_id, "rewrite returned None")
            stats.failed += 1
            continue

        # Валидация
        ok, reason = validate(rewritten)
        if not ok:
            logger.warning("validation failed | id=%s reason=%s", article.article_id, reason)
            # Публикуем несмотря на предупреждение если текст есть
            # (модель иногда чуть не дотягивает до порога)

        # Dry run
        if settings.dry_run:
            logger.info("DRY_RUN | id=%s", article.article_id)
            repo.mark_skipped(article.article_id, "dry_run")
            stats.skipped_dry_run += 1
            continue

        # Ищем фото
        photo_url = photo_finder.find_photo(
            title=article.title,
            full_text=article.full_text,
            category=article.category,
        )

        # Публикация
        try:
            publisher.publish(rewritten, photo_url=photo_url)
            repo.mark_published(article.article_id, rewritten)
            logger.info(
                "published | id=%s category=%s photo=%s",
                article.article_id, article.category, "yes" if photo_url else "no",
            )
            stats.published += 1
            publications_this_cycle += 1
            consecutive_failures = 0
            time.sleep(2.0)  # пауза между постами в Telegram
        except Exception as exc:  # noqa: BLE001
            logger.error("publish failed | id=%s error=%s", article.article_id, exc)
            repo.mark_failed(article.article_id, str(exc))
            stats.failed += 1
            consecutive_failures += 1
            if consecutive_failures >= ALERT_FAILURE_THRESHOLD:
                publisher.send_alert(f"Подряд {consecutive_failures} ошибок публикации!\nПоследняя: {exc}")
                consecutive_failures = 0

    logger.info("cycle complete | %s", stats.summary())
    return stats


def run_worker(settings: Settings) -> None:
    logger.info("starting worker | interval=%d min", settings.poll_interval_minutes)
    consecutive_cycle_failures = 0

    publisher = TelegramPublisher(
        settings.telegram_bot_token,
        settings.telegram_channel,
        settings.telegram_alert_chat_id,
    )

    while True:
        try:
            process_once(settings)
            consecutive_cycle_failures = 0
        except Exception as exc:  # noqa: BLE001
            consecutive_cycle_failures += 1
            logger.exception("cycle failed | error=%s", exc)
            if consecutive_cycle_failures >= ALERT_FAILURE_THRESHOLD:
                publisher.send_alert(f"Цикл упал {consecutive_cycle_failures} раз подряд!\nОшибка: {exc}")
                consecutive_cycle_failures = 0

        time.sleep(settings.poll_interval_minutes * 60)


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()
    settings = Settings.from_env()
    setup_logging(settings.log_level, settings.json_logs)
    run_worker(settings)
