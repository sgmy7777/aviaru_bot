from __future__ import annotations

import os
from dataclasses import dataclass, field


def _parse_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


# Все 7 категорий aviaru.net
AVIARU_FEED_URLS = [
    "https://www.aviaru.net/news/civil/",
    "https://www.aviaru.net/news/travel/",
    "https://www.aviaru.net/news/tech/",
    "https://www.aviaru.net/news/military/",
    "https://www.aviaru.net/news/space/",
    "https://www.aviaru.net/news/incident/",
    "https://www.aviaru.net/news/uav/",
]

CATEGORY_NAMES = {
    "civil":    "Гражданская авиация",
    "travel":   "Путешественникам",
    "tech":     "Техника/Технологии",
    "military": "ВВС/ПВО",
    "space":    "Космос",
    "incident": "Происшествия",
    "uav":      "Беспилотная авиация",
}


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    telegram_channel: str
    telegram_alert_chat_id: str
    llm_provider: str
    openrouter_api_key: str
    openrouter_model: str
    openrouter_base_url: str
    openrouter_site_url: str
    openrouter_app_name: str
    database_url: str
    poll_interval_minutes: int
    user_agent: str
    dry_run: bool
    max_publications_per_cycle: int
    date_window_days: int
    feed_urls: list[str]
    log_level: str
    json_logs: bool

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", ""),
            telegram_channel=os.getenv("TELEGRAM_CHANNEL", ""),
            telegram_alert_chat_id=os.getenv("TELEGRAM_ALERT_CHAT_ID", ""),
            llm_provider=os.getenv("LLM_PROVIDER", "openrouter").strip().lower(),
            openrouter_api_key=os.getenv("OPENROUTER_API_KEY", ""),
            openrouter_model=os.getenv("OPENROUTER_MODEL", "deepseek/deepseek-chat"),
            openrouter_base_url=os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
            openrouter_site_url=os.getenv("OPENROUTER_SITE_URL", "https://github.com/sgmy7777/aviaru_bot"),
            openrouter_app_name=os.getenv("OPENROUTER_APP_NAME", "aviaru_bot"),
            database_url=os.getenv("DATABASE_URL", "sqlite:///./data/aviaru.db"),
            poll_interval_minutes=int(os.getenv("POLL_INTERVAL_MINUTES", "15")),
            user_agent=os.getenv("USER_AGENT", "aviaru-bot/1.0 (+https://github.com/sgmy7777/aviaru_bot)"),
            dry_run=_parse_bool("DRY_RUN", False),
            max_publications_per_cycle=int(os.getenv("MAX_PUBLICATIONS_PER_CYCLE", "5")),
            date_window_days=int(os.getenv("DATE_WINDOW_DAYS", "3")),
            feed_urls=AVIARU_FEED_URLS,
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
            json_logs=_parse_bool("LOG_FORMAT_JSON", False),
        )
