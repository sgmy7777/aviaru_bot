from __future__ import annotations

import sys
import types

import pytest

# Mock httpx before importing collector
httpx_stub = types.ModuleType("httpx")
httpx_stub.HTTPStatusError = Exception


class _FakeClient:
    def __init__(self, **kw):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


httpx_stub.Client = _FakeClient
sys.modules["httpx"] = httpx_stub

from app.collector.aviaru import AviaruCollector  # noqa: E402


FEED_HTML = """
<html><body>
<a href="//www.aex.ru/news/2026/2/27/292932/">Завод ГАСКАР создал дрон Сибирячок-5</a>
Столичный завод ГАСКАР создал первый российский дрон.
18:22 27.02.2026

<a href="//www.aex.ru/news/2026/2/27/292929/">Белавиа презентовала ливрею Airbus А330</a>
Накануне 30-летия авиакомпания представила новый дизайн.
17:54 27.02.2026

<a href="//www.forumavia.ru">Форум</a>
<a href="/about/">О сайте</a>
<a href="//www.aex.ru/news/2026/2/27/292910/">Третья новость про авиацию в России</a>
Подробности об авиационной отрасли.
16:00 27.02.2026
</body></html>
"""

ARTICLE_HTML = """
<html><body>
<h1>Завод ГАСКАР создал дрон Сибирячок-5</h1>
<div class="newstext">
Столичный завод ГАСКАР по производству комплексных беспилотных решений создал
российский аналог DJI Mavic — дрон Сибирячок-5. Компания планирует наращивать
серийное производство. Это первый российский дрон столь высокого качества,
производство локализовано в стране на 85-90 процентов.
</div>
</body></html>
"""


class TestFeedParser:
    def setup_method(self):
        self.collector = AviaruCollector("test-agent/1.0", [])

    def test_parses_correct_number_of_articles(self):
        articles = self.collector._parse_feed(FEED_HTML, "uav")
        assert len(articles) == 3

    def test_filters_non_news_links(self):
        articles = self.collector._parse_feed(FEED_HTML, "uav")
        urls = [a.source_url for a in articles]
        assert all("aex.ru/news" in u for u in urls)
        assert not any("forumavia" in u for u in urls)
        assert not any("/about/" in u for u in urls)

    def test_normalizes_protocol_relative_urls(self):
        articles = self.collector._parse_feed(FEED_HTML, "uav")
        assert all(a.source_url.startswith("https://") for a in articles)

    def test_sets_correct_category(self):
        articles = self.collector._parse_feed(FEED_HTML, "civil")
        assert all(a.category == "civil" for a in articles)

    def test_extracts_title(self):
        articles = self.collector._parse_feed(FEED_HTML, "uav")
        assert articles[0].title == "Завод ГАСКАР создал дрон Сибирячок-5"

    def test_extracts_date(self):
        articles = self.collector._parse_feed(FEED_HTML, "uav")
        assert articles[0].published_at == "18:22 27.02.2026"

    def test_generates_stable_article_id(self):
        articles1 = self.collector._parse_feed(FEED_HTML, "uav")
        articles2 = self.collector._parse_feed(FEED_HTML, "uav")
        assert articles1[0].article_id == articles2[0].article_id

    def test_article_id_differs_per_url(self):
        articles = self.collector._parse_feed(FEED_HTML, "uav")
        ids = [a.article_id for a in articles]
        assert len(set(ids)) == len(ids)


class TestCategoryExtraction:
    @pytest.mark.parametrize("url,expected", [
        ("https://www.aviaru.net/news/civil/", "civil"),
        ("https://www.aviaru.net/news/uav/", "uav"),
        ("https://www.aviaru.net/news/military/", "military"),
        ("https://www.aviaru.net/news/space/", "space"),
        ("https://www.aviaru.net/news/incident/", "incident"),
        ("https://www.aviaru.net/news/tech/", "tech"),
        ("https://www.aviaru.net/news/travel/", "travel"),
    ])
    def test_all_categories(self, url, expected):
        assert AviaruCollector._url_to_category(url) == expected

    def test_unknown_url_returns_unknown(self):
        assert AviaruCollector._url_to_category("https://example.com/") == "unknown"


class TestDateExtraction:
    @pytest.mark.parametrize("text,expected", [
        ("18:22 27.02.2026 текст", "18:22 27.02.2026"),
        ("текст 09:05 01.01.2025 конец", "09:05 01.01.2025"),
        ("текст без даты", ""),
        ("", ""),
    ])
    def test_date_extraction(self, text, expected):
        assert AviaruCollector._extract_date(text) == expected


class TestFullTextParser:
    def setup_method(self):
        self.collector = AviaruCollector("test-agent/1.0", [])

    def test_extracts_newstext_div(self):
        text = self.collector._parse_full_text(ARTICLE_HTML)
        assert "ГАСКАР" in text
        assert "Сибирячок" in text
        assert len(text) > 50
