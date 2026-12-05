"""Site build: full archive, digest pages, structured digest rendering, Qrater shards.

Pins the 2026-12-05 changes:
  * post pages, archive, search index cover ALL published posts; the
    60-day window applies only to the home page / topics / feed;
  * /archive/ is year → month with counts, /archive/YYYY-MM.html lists
    the month, /archive/sources/<slug>.html lists one source;
  * /digests/ and /digests/YYYY-MM-DD.html exist and link to posts;
  * digest_format parses the structured shape, drops unknown refs,
    removes marketing words, and renders legacy prose as paragraphs;
  * Qrater writes data/index.json + data/articles-YYYY.json shards.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from quantum_curator import config, db, digest_format
from quantum_curator.models import CuratedPost, DailyDigest, PostStatus, RawArticle, Source, SourceType
from quantum_curator.site.builder import SiteBuilder
from quantum_curator.site.qrater_builder import QraterBuilder


@pytest.fixture
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    config.get_settings.cache_clear()
    settings = config.get_settings()
    monkeypatch.setattr(settings, "data_dir", tmp_path / "data")
    (tmp_path / "data").mkdir()
    db.init_db()
    yield tmp_path
    config.get_settings.cache_clear()


def _publish(src: Source, title: str, when: datetime, pid: str) -> CuratedPost:
    a = RawArticle(id=f"art-{pid}", source_id=src.id, source_name=src.name,
                   source_type=src.source_type, title=title, url=f"https://x.example/{pid}",
                   summary="quantum computing qubit result", published_at=when, curated=True)
    db.save_raw_article(a)
    p = CuratedPost(id=pid, article_id=a.id, title=title, original_url=a.url,
                    source_name=src.name, summary=a.summary, curator_commentary="c",
                    relevance_score=0.9, published_at=when, status=PostStatus.PUBLISHED)
    db.save_curated_post(p)
    return p


@pytest.fixture
def corpus(isolated_db):
    now = datetime.utcnow()
    arx = Source(name="arXiv Quantum Physics", source_type=SourceType.ARXIV, url="https://arxiv.org")
    tqi = Source(name="The Quantum Insider", source_type=SourceType.RSS, url="https://tqi.example")
    db.save_source(arx); db.save_source(tqi)
    recent = _publish(arx, "Recent arXiv result", now - timedelta(days=2), "aaaaaaaa-0000-0000-0000-000000000001")
    old = _publish(tqi, "Old news from last quarter", now - timedelta(days=120), "bbbbbbbb-0000-0000-0000-000000000002")
    ancient = _publish(arx, "Ancient paper from last year", now - timedelta(days=400), "cccccccc-0000-0000-0000-000000000003")
    digest = DailyDigest(
        date=(now - timedelta(days=2)).replace(hour=0, minute=0, second=0, microsecond=0),
        title="Quantum News Digest",
        summary=("LEAD: A recent arXiv preprint led the day.\n"
                 f"• Recent arXiv result — Authors report a result (preprint). {{ref:{recent.id[:8]}}}\n"
                 "• Unknown thing — A bullet with a ref the model invented {ref:deadbeef}\n"
                 "WATCH: Whether the preprint is replicated."),
        post_ids=[recent.id],
    )
    db.save_daily_digest(digest)
    return {"recent": recent, "old": old, "ancient": ancient, "digest": digest, "root": isolated_db}


# --- digest_format ------------------------------------------------------


def test_digest_parse_and_render_links_known_refs(corpus):
    doc = digest_format.parse(corpus["digest"].summary)
    assert doc is not None and doc.lead.startswith("A recent") and doc.watch.startswith("Whether")
    assert [it.title for it in doc.items] == ["Recent arXiv result", "Unknown thing"]
    html = digest_format.render_html(
        corpus["digest"].summary,
        lambda ref: f"/posts/{ref}.html" if ref == corpus["recent"].id[:8] else None,
    )
    assert f'href="/posts/{corpus["recent"].id[:8]}.html"' in html
    assert "deadbeef" not in html                   # unknown ref never leaks as a link
    assert "<strong>Unknown thing</strong>" in html  # but the item still renders
    assert '<p class="digest-watch">' in html


def test_digest_legacy_prose_renders_as_paragraphs():
    html = digest_format.render_html("First paragraph.\n\nSecond paragraph.")
    assert html == "<p>First paragraph.</p>\n<p>Second paragraph.</p>"
    assert digest_format.parse("Just prose, no bullets.") is None


def test_digest_scrub_and_drop_refs():
    txt = digest_format.scrub_marketing("A breakthrough that stole the spotlight, a staggering 40x gain.")
    assert "breakthrough" not in txt and "spotlight" not in txt and "staggering" not in txt
    assert "40x gain" in txt
    cleaned = digest_format.drop_unknown_refs("x {ref:aaaaaaaa} y {ref:deadbeef}", {"aaaaaaaa"})
    assert cleaned == "x {ref:aaaaaaaa} y"


# --- Crier build --------------------------------------------------------


def test_crier_build_archives_everything_but_home_stays_fresh(corpus):
    out = corpus["root"] / "public"
    SiteBuilder(out).build()
    for p in ("recent", "old", "ancient"):
        assert (out / "posts" / f"{corpus[p].id[:8]}.html").exists(), p
    index = (out / "index.html").read_text()
    assert "Recent arXiv result" in index
    assert "Ancient paper from last year" not in index          # 60-day window still rules the home page
    archive = (out / "archive" / "index.html").read_text()
    this_year = str(datetime.utcnow().year)
    assert f"<h2>{this_year}</h2>" in archive
    assert "3 articles across" in archive
    ancient_month = corpus["ancient"].published_at.strftime("%Y-%m")
    assert (out / "archive" / f"{ancient_month}.html").exists()
    assert (out / "archive" / "sources" / "the-quantum-insider.html").exists()
    assert "Old news from last quarter" in (out / "archive" / "sources" / "the-quantum-insider.html").read_text()
    assert (out / "archive" / "sources" / "index.html").exists()
    # search index covers the whole archive
    idx = json.loads((out / "data" / "search-index.json").read_text())
    assert {i["title"] for i in idx} == {"Recent arXiv result", "Old news from last quarter", "Ancient paper from last year"}
    assert all("date_iso" in i for i in idx)
    # digests
    day = corpus["digest"].date.strftime("%Y-%m-%d")
    assert (out / "digests" / "index.html").exists()
    page = (out / "digests" / f"{day}.html").read_text()
    assert f'/posts/{corpus["recent"].id[:8]}.html' in page
    assert "Watch:" in page
    # home page digest card is the structured render with a link
    assert '<ul class="digest-items">' in index and "/digests/" in index
    # nav
    assert "Summaries" in index


# --- Qrater shards ------------------------------------------------------


def test_qrater_writes_year_shards_and_index(corpus):
    out = corpus["root"] / "qrater"
    QraterBuilder(out).build()
    index = json.loads((out / "data" / "index.json").read_text())
    assert index["total"] == 3
    years = {y["year"]: y for y in index["years"]}
    assert len(years) >= 2
    for y in index["years"]:
        shard = json.loads((out / "data" / y["file"]).read_text())
        assert len(shard) == y["count"]
        assert all(a["date_iso"].startswith(y["year"]) for a in shard)
    assert not (out / "data" / "articles.json").exists()
