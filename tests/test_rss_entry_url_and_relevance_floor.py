"""Per-entry URLs for single-link Atom feeds, and per-source relevance floors.

Both exist for Pre-Q-Day Watch (added 2026-12-28) and are generic:

* Every entry of its Atom feed shares one <link> (the tracker page) and is
  distinguished only by an <id> with a date fragment. save_article keys on
  URL, so without _entry_url the archive would keep a single row that is
  overwritten daily.
* Its entries score ~0.2 on the keyword relevance model, under the 0.3
  fetch floor. A source may declare metadata["min_relevance"]; the stored
  score stays honest, only the drop threshold for that source changes.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from feedparser.util import FeedParserDict

from quantum_curator import config
from quantum_curator.aggregator import relevance_floor_for
from quantum_curator.models import Source, SourceType
from quantum_curator.sources.registry import register_builtin_sources
from quantum_curator.sources.rss import RSSFetcher

PAGE = "https://spies-at-tamu.github.io/pre-q-day-watch/"


@pytest.fixture
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from quantum_curator import db

    config.get_settings.cache_clear()
    settings = config.get_settings()
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    db.init_db()
    yield tmp_path
    config.get_settings.cache_clear()


def _source(**metadata) -> Source:
    return Source(
        name="Pre-Q-Day Watch",
        source_type=SourceType.RSS,
        url=PAGE,
        feed_url=PAGE + "feed.xml",
        metadata=metadata,
    )


def test_entry_url_prefers_id_that_extends_shared_link() -> None:
    assert RSSFetcher._entry_url(PAGE, PAGE + "#2026-12-27") == PAGE + "#2026-12-27"


def test_entry_url_keeps_link_when_id_is_not_a_url_or_unrelated() -> None:
    link = "https://example.org/post/42"
    assert RSSFetcher._entry_url(link, "tag:example.org,2026:42") == link
    assert RSSFetcher._entry_url(link, "https://other.example/42") == link
    assert RSSFetcher._entry_url(link, link) == link
    assert RSSFetcher._entry_url(link, "") == link


def test_parse_entry_gives_each_day_its_own_url() -> None:
    fetcher = RSSFetcher(timeout=1)
    src = _source(min_relevance=0.0)
    days = ("2026-12-26", "2026-12-27")
    arts = [
        fetcher._parse_entry(
            FeedParserDict(
                title=f"{d}: 49 sites moved off P-256 CAs",
                link=PAGE,
                id=f"{PAGE}#{d}",
                updated=f"{d}T12:00:00Z",
                updated_parsed=(int(d[:4]), int(d[5:7]), int(d[8:10]), 12, 0, 0, 0, 0, 0),
                content=[{"value": "<p>Switched on post-quantum key exchange: a.example</p>"}],
            ),
            src,
        )
        for d in days
    ]
    assert [a.url for a in arts] == [f"{PAGE}#{d}" for d in days]
    assert [a.published_at.day for a in arts] == [26, 27]
    assert arts[0].summary.startswith("Switched on") or arts[0].content.startswith("Switched on")


def test_relevance_floor_default_and_override() -> None:
    assert relevance_floor_for(None, 0.3) == 0.3
    assert relevance_floor_for(_source(), 0.3) == 0.3
    assert relevance_floor_for(_source(min_relevance=0.0), 0.3) == 0.0
    assert relevance_floor_for(_source(min_relevance=0.5), 0.3) == 0.5
    # Non-numeric or boolean values do not count as a floor.
    assert relevance_floor_for(_source(min_relevance="0"), 0.3) == 0.3
    assert relevance_floor_for(_source(min_relevance=True), 0.3) == 0.3


def test_register_syncs_builtin_metadata_onto_existing_row(isolated_db) -> None:
    """A box whose sources table predates the floor must receive it on the
    next `init` (the daily run calls init first)."""
    from quantum_curator import db

    stale = _source()  # same name, no metadata — as a pre-Dec-28 DB row
    db.save_source(stale)
    registered = {s.name: s for s in register_builtin_sources()}
    row = registered["Pre-Q-Day Watch"]
    assert row.id == stale.id  # updated in place, not duplicated
    assert row.metadata["min_relevance"] == 0.0
    assert row.metadata["kind"] == "measurement_tracker"
