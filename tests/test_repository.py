from __future__ import annotations

import sys
import tempfile
import types

import pytest

httpx_stub = types.ModuleType("httpx")
httpx_stub.HTTPStatusError = Exception
sys.modules.setdefault("httpx", httpx_stub)

from app.domain.models import Article
from app.storage.repository import ArticleRepository, MAX_RETRY_ATTEMPTS


def make_article(n: int) -> Article:
    return Article(
        article_id=f"test_id_{n:04d}",
        title=f"Тестовая статья {n}",
        summary="Краткое содержание",
        full_text="",
        source_url=f"https://aex.ru/news/2026/1/1/{n}/",
        category="civil",
        published_at="10:00 01.01.2026",
    )


@pytest.fixture
def repo(tmp_path):
    return ArticleRepository(f"sqlite:///{tmp_path}/test.db")


class TestBasicFlow:
    def test_new_article_not_exists(self, repo):
        a = make_article(1)
        assert not repo.exists(a.article_id)

    def test_discovered_not_exists(self, repo):
        a = make_article(2)
        repo.save_discovered(a)
        assert not repo.exists(a.article_id)

    def test_published_exists(self, repo):
        a = make_article(3)
        repo.save_discovered(a)
        repo.mark_published(a.article_id, "текст поста")
        assert repo.exists(a.article_id)

    def test_skipped_exists(self, repo):
        a = make_article(4)
        repo.save_discovered(a)
        repo.mark_skipped(a.article_id, "dry_run")
        assert repo.exists(a.article_id)

    def test_save_discovered_idempotent(self, repo):
        a = make_article(5)
        repo.save_discovered(a)
        repo.save_discovered(a)  # второй раз — не должно упасть
        assert not repo.exists(a.article_id)


class TestRetryLogic:
    def test_failed_below_max_retries_not_exists(self, repo):
        a = make_article(10)
        repo.save_discovered(a)
        for _ in range(MAX_RETRY_ATTEMPTS - 1):
            repo.mark_failed(a.article_id, "ошибка")
            assert not repo.exists(a.article_id)

    def test_failed_at_max_retries_exists(self, repo):
        a = make_article(11)
        repo.save_discovered(a)
        for _ in range(MAX_RETRY_ATTEMPTS):
            repo.mark_failed(a.article_id, "ошибка")
        assert repo.exists(a.article_id)


class TestStats:
    def test_stats_keys(self, repo):
        a1, a2, a3 = make_article(20), make_article(21), make_article(22)
        repo.save_discovered(a1)
        repo.mark_published(a1.article_id, "пост")
        repo.save_discovered(a2)
        repo.mark_skipped(a2.article_id, "dry_run")
        repo.save_discovered(a3)

        stats = repo.get_stats()
        assert stats.get("published") == 1
        assert stats.get("skipped") == 1
        assert stats.get("discovered") == 1
