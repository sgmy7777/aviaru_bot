from __future__ import annotations
from dataclasses import dataclass


@dataclass
class Article:
    article_id: str       # sha256[:24] от source_url
    title: str            # Оригинальный заголовок
    summary: str          # Краткое содержание / лид
    full_text: str        # Полный текст статьи
    source_url: str       # Ссылка на оригинал
    category: str         # civil / travel / tech / military / space / incident / uav
    published_at: str     # Дата публикации (строка из источника)
