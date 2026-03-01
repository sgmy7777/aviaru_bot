from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Generator

from app.domain.models import Article

MAX_RETRY_ATTEMPTS = 3


class ArticleRepository:
    def __init__(self, database_url: str) -> None:
        if database_url.startswith("postgres://"):
            database_url = database_url.replace("postgres://", "postgresql://", 1)
        self._url = database_url
        self._is_pg = database_url.startswith("postgresql://")
        if self._is_pg:
            try:
                import psycopg2  # noqa: F401
            except ImportError as exc:
                raise RuntimeError("Add 'psycopg2-binary' to requirements.txt") from exc
            self._pg_url = self._url
        else:
            if not self._url.startswith("sqlite:///"):
                raise ValueError(f"Unsupported DATABASE_URL: {self._url}")
            self._db_path = Path(self._url.removeprefix("sqlite:///"))
            self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_schema()

    @contextmanager
    def _conn(self) -> Generator[Any, None, None]:
        if self._is_pg:
            import psycopg2
            conn = psycopg2.connect(self._pg_url)
            conn.autocommit = False
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
        else:
            conn = sqlite3.connect(self._db_path)
            conn.row_factory = sqlite3.Row
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _ph(self) -> str:
        return "%s" if self._is_pg else "?"

    def _fetchone(self, cur: Any) -> dict | None:
        row = cur.fetchone()
        if row is None:
            return None
        if self._is_pg:
            return dict(zip([d[0] for d in cur.description], row))
        return dict(row)

    def _fetchall(self, cur: Any) -> list[dict]:
        rows = cur.fetchall()
        if self._is_pg:
            cols = [d[0] for d in cur.description]
            return [dict(zip(cols, r)) for r in rows]
        return [dict(r) for r in rows]

    def _ensure_schema(self) -> None:
        with self._conn() as conn:
            cur = conn.cursor()
            cur.execute("""
                CREATE TABLE IF NOT EXISTS articles (
                    article_id      TEXT PRIMARY KEY,
                    title           TEXT NOT NULL,
                    source_url      TEXT,
                    category        TEXT,
                    published_at    TEXT,
                    rewrite_text    TEXT,
                    status          TEXT NOT NULL,
                    first_seen_at   TEXT NOT NULL,
                    sent_at         TEXT,
                    retry_count     INTEGER NOT NULL DEFAULT 0,
                    last_error      TEXT
                )
            """)
            if not self._is_pg:
                for col, defn in [("retry_count", "INTEGER NOT NULL DEFAULT 0"), ("last_error", "TEXT")]:
                    try:
                        cur.execute(f"ALTER TABLE articles ADD COLUMN {col} {defn}")
                    except sqlite3.OperationalError:
                        pass

    def exists(self, article_id: str) -> bool:
        ph = self._ph()
        with self._conn() as conn:
            cur = conn.cursor()
            cur.execute(
                f"SELECT status, retry_count FROM articles WHERE article_id = {ph} LIMIT 1",
                (article_id,),
            )
            row = self._fetchone(cur)
        if row is None:
            return False
        if row["status"] in ("published", "skipped"):
            return True
        if row["status"] == "failed":
            return (row.get("retry_count") or 0) >= MAX_RETRY_ATTEMPTS
        return False

    def save_discovered(self, article: Article) -> None:
        ph = self._ph()
        conflict = "ON CONFLICT (article_id) DO NOTHING" if self._is_pg else ""
        or_ignore = "" if self._is_pg else "OR IGNORE"
        with self._conn() as conn:
            cur = conn.cursor()
            cur.execute(
                f"""INSERT {or_ignore} INTO articles
                    (article_id, title, source_url, category, published_at,
                     rewrite_text, status, first_seen_at, sent_at, retry_count, last_error)
                    VALUES ({ph},{ph},{ph},{ph},{ph},{ph},{ph},{ph},{ph},{ph},{ph})
                    {conflict}""",
                (
                    article.article_id, article.title, article.source_url,
                    article.category, article.published_at,
                    "", "discovered", datetime.now(timezone.utc).isoformat(),
                    None, 0, None,
                ),
            )

    def mark_published(self, article_id: str, rewrite_text: str) -> None:
        ph = self._ph()
        with self._conn() as conn:
            cur = conn.cursor()
            cur.execute(
                f"""UPDATE articles SET rewrite_text={ph}, status={ph}, sent_at={ph}, last_error=NULL
                    WHERE article_id={ph}""",
                (rewrite_text, "published", datetime.now(timezone.utc).isoformat(), article_id),
            )

    def mark_skipped(self, article_id: str, reason: str) -> None:
        ph = self._ph()
        with self._conn() as conn:
            cur = conn.cursor()
            cur.execute(
                f"UPDATE articles SET status={ph}, rewrite_text={ph} WHERE article_id={ph}",
                ("skipped", reason, article_id),
            )

    def mark_failed(self, article_id: str, error: str) -> None:
        ph = self._ph()
        with self._conn() as conn:
            cur = conn.cursor()
            cur.execute(
                f"""UPDATE articles
                    SET status='failed', retry_count=retry_count+1, last_error={ph}
                    WHERE article_id={ph}""",
                (error, article_id),
            )

    def get_stats(self) -> dict[str, int]:
        with self._conn() as conn:
            cur = conn.cursor()
            cur.execute("SELECT status, COUNT(*) as cnt FROM articles GROUP BY status")
            return {r["status"]: r["cnt"] for r in self._fetchall(cur)}
