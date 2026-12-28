"""Source registry hygiene and the publisher test-post filter (2026-12-05).

* Builtin source names are unique (register_builtin_sources keys on name).
* Sources retired in code carry ``enabled: False`` and ``init`` applies
  it to an existing DB row (otherwise a dead feed keeps erroring daily).
* The Dec 5 additions are present with the probed feed URLs.
* ``is_publisher_test_post`` catches the Nov 21 "TQI linking test v15
  (delete me)" / ``__trashed`` post and leaves real articles alone.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from quantum_curator import config, db
from quantum_curator.aggregator import is_publisher_test_post
from quantum_curator.models import RawArticle, Source, SourceType
from quantum_curator.sources.registry import BUILTIN_SOURCES, register_builtin_sources


@pytest.fixture
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    config.get_settings.cache_clear()
    settings = config.get_settings()
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    db.init_db()
    yield tmp_path
    config.get_settings.cache_clear()


def test_builtin_source_names_unique():
    names = [s["name"] for s in BUILTIN_SOURCES]
    assert len(names) == len(set(names))


def test_retired_sources_are_disabled_in_code():
    by_name = {s["name"]: s for s in BUILTIN_SOURCES}
    for name in ("Quantinuum Blog", "Quantum News (NewsAPI)", "Quanta Magazine", "Wired Science"):
        assert by_name[name].get("enabled") is False, name


def test_dec_2026_sources_registered_with_probed_feeds():
    by_name = {s["name"]: s for s in BUILTIN_SOURCES}
    assert by_name["Microsoft Quantum Blog"]["feed_url"] == "https://azure.microsoft.com/en-us/blog/quantum/feed/"
    assert by_name["Quantum journal"]["feed_url"] == "https://quantum-journal.org/feed/"
    assert by_name["NIST News"]["feed_url"] == "https://www.nist.gov/news-events/news/rss.xml"
    assert by_name["IACR ePrint"]["feed_url"] == "https://eprint.iacr.org/rss/rss.xml"
    assert by_name["Infleqtion Newsroom"]["feed_url"] == "https://infleqtion.com/newsroom/feed/"
    assert by_name["Inside Quantum Technology"]["feed_url"] == "https://www.insidequantumtechnology.com/feed/"
    assert by_name["arXiv CS (cs.CR, cs.ET)"]["arxiv_categories"] == ["cs.CR", "cs.ET"]


def test_pre_q_day_watch_source_registered_with_relevance_floor():
    """Added 2026-12-28: a measurement tracker whose terse daily entries score
    ~0.2 on the keyword model; it declares its own fetch-time floor."""
    by_name = {s["name"]: s for s in BUILTIN_SOURCES}
    src = by_name["Pre-Q-Day Watch"]
    assert src["feed_url"] == "https://spies-at-tamu.github.io/pre-q-day-watch/feed.xml"
    assert src["metadata"]["min_relevance"] == 0.0
    assert src["metadata"]["kind"] == "measurement_tracker"
    assert src.get("enabled", True) is True


def test_register_applies_enabled_flag_and_feed_update_to_existing_rows(isolated_db):
    # Pre-existing rows as the K11 DB had them on Dec 5.
    db.save_source(Source(name="Microsoft Quantum Blog", source_type=SourceType.RSS,
                          url="https://cloudblogs.microsoft.com/quantum/",
                          feed_url="https://cloudblogs.microsoft.com/quantum/feed/", enabled=True))
    db.save_source(Source(name="Quanta Magazine", source_type=SourceType.RSS,
                          url="https://www.quantamagazine.org",
                          feed_url="https://www.quantamagazine.org/feed/", enabled=True))
    register_builtin_sources()
    rows = {s.name: s for s in db.list_sources()}
    assert rows["Microsoft Quantum Blog"].feed_url == "https://azure.microsoft.com/en-us/blog/quantum/feed/"
    assert rows["Microsoft Quantum Blog"].enabled is True
    assert rows["Quanta Magazine"].enabled is False
    assert rows["NIST News"].enabled is True
    enabled = [s for s in db.list_sources(enabled=True)]
    assert all(s.name not in ("Quanta Magazine", "Wired Science", "Quantinuum Blog",
                              "Quantum News (NewsAPI)") for s in enabled)


def _art(title: str, url: str) -> RawArticle:
    return RawArticle(source_id="s", source_name="The Quantum Insider",
                      source_type=SourceType.RSS, title=title, url=url)


def test_publisher_test_post_filter():
    assert is_publisher_test_post(_art("TQI linking test v15 (delete me)",
                                       "https://thequantuminsider.com/2026/11/21/__trashed-5/"))
    assert is_publisher_test_post(_art("Some headline", "https://x.example/2026/__trashed-2/"))
    assert is_publisher_test_post(_art("Lorem ipsum dolor", "https://x.example/p"))
    assert not is_publisher_test_post(_art("Benchmarking test suites for quantum compilers",
                                           "https://arxiv.org/abs/2612.00001"))
    assert not is_publisher_test_post(_art("IonQ Completes Acquisition of Elisity",
                                           "https://ionq.com/news/x"))
