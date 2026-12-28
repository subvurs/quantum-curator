"""qday_export selects by publication window, not by fetch order.

Before 2026-12-27 the export returned the ``limit`` most recently
*fetched* rows (``ORDER BY fetched_at DESC LIMIT ?``). At ~17 rows/day
that made the Q-day Clock's horizon ~6 months, moving with intake rate
and outage backfills, while the clock's own StaleSignalGate promised 18
months of full weight. These tests pin the replacement: every row
published inside the window is a candidate; ``limit`` is a safety cap
that drops the oldest-published refs and warns.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from quantum_curator import config, db
from quantum_curator.models import ContentTopic, RawArticle, Source, SourceType
from quantum_curator.qday_export import DEFAULT_WINDOW_DAYS, _build_article_refs, build_manifest

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    config.get_settings.cache_clear()
    settings = config.get_settings()
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    db.init_db()
    yield tmp_path
    config.get_settings.cache_clear()


def _source() -> Source:
    src = Source(
        name="Test Wire",
        source_type=SourceType.RSS,
        url="https://example.com/feed",
        feed_url="https://example.com/feed.xml",
    )
    db.save_source(src)
    return src


def _insert(
    src: Source,
    slug: str,
    *,
    published_days_ago: int | None,
    fetched_days_ago: int = 0,
    topics: list[ContentTopic] | None = None,
) -> RawArticle:
    art = RawArticle(
        source_id=src.id,
        source_name=src.name,
        source_type=src.source_type,
        title=f"Article {slug}",
        url=f"https://example.com/{slug}",
        summary="s",
        published_at=(NOW - timedelta(days=published_days_ago)) if published_days_ago is not None else None,
        fetched_at=(NOW - timedelta(days=fetched_days_ago)).replace(tzinfo=None),
        relevance_score=0.9,
        detected_topics=topics if topics is not None else [ContentTopic.HARDWARE],
    )
    outcome, _ = db.save_article(art)
    assert outcome == "inserted"
    return art


def test_default_window_is_the_clock_stale_floor() -> None:
    assert DEFAULT_WINDOW_DAYS == 36 * 30 + 15


def test_window_selects_by_publication_date_not_fetch_order(isolated_db) -> None:
    src = _source()
    # Published long ago but fetched yesterday (a backfill): inside the
    # window, must be kept.
    _insert(src, "backfilled-old", published_days_ago=900, fetched_days_ago=1)
    # Published recently: kept.
    _insert(src, "recent", published_days_ago=10)
    # Published outside the window: dropped regardless of fetch date.
    _insert(src, "ancient", published_days_ago=DEFAULT_WINDOW_DAYS + 5, fetched_days_ago=0)
    refs = _build_article_refs(min_relevance=0.0, limit=5000, now=NOW)
    slugs = [r["url"].rsplit("/", 1)[-1] for r in refs]
    assert slugs == ["backfilled-old", "recent"]  # published_at ascending


def test_rows_without_publication_date_are_excluded(isolated_db) -> None:
    src = _source()
    _insert(src, "undated", published_days_ago=None)
    _insert(src, "dated", published_days_ago=3)
    refs = _build_article_refs(min_relevance=0.0, limit=5000, now=NOW)
    assert [r["url"].rsplit("/", 1)[-1] for r in refs] == ["dated"]


def test_topic_filter_still_applies(isolated_db) -> None:
    src = _source()
    _insert(src, "sensing-only", published_days_ago=5, topics=[ContentTopic.SENSING])
    _insert(src, "crypto", published_days_ago=5, topics=[ContentTopic.CRYPTOGRAPHY])
    refs = _build_article_refs(min_relevance=0.0, limit=5000, now=NOW)
    assert [r["url"].rsplit("/", 1)[-1] for r in refs] == ["crypto"]
    assert refs[0]["topics"] == ["cryptography"]


def test_limit_is_a_cap_that_drops_oldest_and_warns(isolated_db, capsys) -> None:
    src = _source()
    for days in (400, 300, 200, 100):
        _insert(src, f"d{days}", published_days_ago=days)
    refs = _build_article_refs(min_relevance=0.0, limit=2, now=NOW)
    assert [r["url"].rsplit("/", 1)[-1] for r in refs] == ["d200", "d100"]
    err = capsys.readouterr().err
    assert "WARNING --limit 2 is below the 4 articles" in err


def test_build_manifest_passes_window_through(isolated_db) -> None:
    src = _source()
    _insert(src, "in", published_days_ago=50)
    _insert(src, "out", published_days_ago=120)
    body = build_manifest(min_relevance=0.0, limit=5000, window_days=90)
    assert [a["url"].rsplit("/", 1)[-1] for a in body["articles"]] == ["in"]
    assert body["db_row_counts"]["raw_articles"] == 2
