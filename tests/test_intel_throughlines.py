"""Tests for the monthly archive throughline reader (intel/throughlines.py).

No LLM calls: ``llm`` is injected. Pins:
  1. select_items() honours the published_at window and status='published'.
  2. make_chunks() groups by primary topic, splits at max_items_per_chunk,
     merges small topics into "mixed", and never drops or duplicates items.
  3. format_item()/build_read_prompt() carry id prefix, date, source,
     evidence class and truncated summary.
  4. run_throughlines() writes reads/, SYNTHESIS.md, MANIFEST.json,
     items.jsonl, LATEST.md; a failing chunk is recorded (not hidden) and
     the run continues; the previous run's synthesis is fed into the next
     synthesis prompt (accumulation); dry_run makes no LLM call and writes
     nothing.
  5. build_email_message() carries both plain and HTML parts.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from quantum_curator import config, db
from quantum_curator.intel import throughlines as tl
from quantum_curator.models import RawArticle, Source, SourceType


@pytest.fixture
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    config.get_settings.cache_clear()
    settings = config.get_settings()
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "llm_backend", "router")  # llm_available → True
    db.init_db()
    yield tmp_path
    config.get_settings.cache_clear()


_SRC: dict[Path, str] = {}


def _source(data_dir: Path) -> str:
    sid = _SRC.get(data_dir)
    if sid:
        return sid
    src = Source(name="Test Source", source_type=SourceType.RSS,
                 url="https://example.com/feed", feed_url="https://example.com/feed.xml")
    db.save_source(src)
    _SRC[data_dir] = src.id
    return src.id


def _post(data_dir: Path, *, title: str, published: datetime, topics: list[str],
          status: str = "published", source_name: str = "Test Source", ev: str | None = "hardware") -> str:
    pid, aid = str(uuid4()), str(uuid4())
    article = RawArticle(id=aid, source_id=_source(data_dir), source_name=source_name, source_type=SourceType.RSS,
                         title=title, url=f"https://example.com/{pid}", summary="x" * 500,
                         fetched_at=datetime.now(timezone.utc))
    db.save_raw_article(article)
    rep = json.dumps({"evidence_class": ev}) if ev else None
    conn = db.get_connection()
    try:
        conn.execute(
            """INSERT INTO curated_posts (id, article_id, title, original_url, summary, source_name,
               topics, status, curated_at, published_at, subvurs_impact_report)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (pid, aid, title, article.url, "Summary " * 80, source_name, json.dumps(topics), status,
             datetime.now(timezone.utc).isoformat(), published.isoformat(), rep),
        )
        conn.commit()
    finally:
        conn.close()
    return pid


NOW = datetime(2026, 12, 6, 18, 0, tzinfo=timezone.utc)


def _seed(data_dir: Path, n_hw: int = 12, n_alg: int = 5, n_sens: int = 1):
    for i in range(n_hw):
        _post(data_dir, title=f"HW {i}", published=NOW - timedelta(days=1 + i), topics=["hardware", "research"])
    for i in range(n_alg):
        _post(data_dir, title=f"ALG {i}", published=NOW - timedelta(days=2 + i), topics=["algorithms"], ev="theory")
    for i in range(n_sens):
        _post(data_dir, title=f"SENS {i}", published=NOW - timedelta(days=3), topics=["sensing"], ev=None)
    _post(data_dir, title="OLD", published=NOW - timedelta(days=60), topics=["hardware"])
    _post(data_dir, title="DRAFT", published=NOW - timedelta(days=1), topics=["hardware"], status="draft")


def test_select_items_window_and_status(isolated_db):
    _seed(isolated_db)
    items = tl.select_items(NOW - timedelta(days=35), NOW)
    titles = {i["title"] for i in items}
    assert "OLD" not in titles and "DRAFT" not in titles
    assert len(items) == 18
    assert items == sorted(items, key=lambda r: r["published_at"])
    hw = next(i for i in items if i["title"] == "HW 0")
    assert hw["evidence_class"] == "hardware" and hw["topics_list"] == ["hardware", "research"]
    sens = next(i for i in items if i["title"] == "SENS 0")
    assert sens["evidence_class"] == "unknown"


def test_make_chunks_groups_splits_and_merges(isolated_db):
    _seed(isolated_db)
    items = tl.select_items(NOW - timedelta(days=35), NOW)
    chunks = tl.make_chunks(items, max_items_per_chunk=8)
    labels = [c.label for c in chunks]
    # hardware (12) splits into 8 + 4; algorithms (5) ≥ 8//4=2 stays its own; sensing (1) → mixed
    assert labels == ["hardware_1", "hardware_2", "algorithms", "mixed"]
    assert [len(c.items) for c in chunks] == [8, 4, 5, 1]
    flat = [i["id"] for c in chunks for i in c.items]
    assert len(flat) == len(set(flat)) == 18
    assert chunks[0].date_from <= chunks[0].date_to
    assert tl.make_chunks([], 10) == []


def test_format_item_and_read_prompt():
    item = {"id": "abcdef1234567890", "published_at": "2026-11-03T10:00:00", "source_name": "arXiv",
            "evidence_class": "noisy_sim", "topics_list": ["hardware", "qec"], "title": "A title",
            "summary": "word " * 200}
    line = tl.format_item(item)
    assert line.startswith("[abcdef12] 2026-11-03 | arXiv | ev=noisy_sim | hardware,qec\n  A title\n  ")
    assert len(line.split("\n")[2]) <= tl.SUMMARY_CHARS + 2
    chunk = tl.Chunk(label="hardware", items=[item])
    prompt = tl.build_read_prompt(chunk)
    assert "Archive slice: hardware — 1 items" in prompt and "[abcdef12]" in prompt
    assert "### Throughlines (3-8)" in prompt


def _fake_llm(log: list[dict], fail_label: str | None = None):
    def llm(*, system, user, model, max_tokens, temperature=0.0, allow_escalation=True, settings):
        log.append({"system": system[:40], "user": user, "max_tokens": max_tokens})
        if system.startswith("You synthesise"):
            return "## Verdict\nSignal.\n## Throughlines, ranked\n**T** NEW [abcdef12]\n"
        label = user.split("Archive slice: ")[1].split(" —")[0]
        if label == fail_label:
            raise RuntimeError("router timed out after 1500.0s")
        return f"### Throughlines (3-8)\n**X-{label}** — pattern; ids [deadbeef]\n### Items to read in full\ndeadbeef\n"
    return llm


def test_run_writes_outputs_records_failure_and_accumulates(isolated_db, tmp_path: Path):
    _seed(isolated_db)
    out = tmp_path / "tl"
    log: list[dict] = []
    res = tl.run_throughlines(days=35, out_dir=out, max_items_per_chunk=8, llm=_fake_llm(log, fail_label="algorithms"), now=NOW)
    assert res.n_items == 18 and res.n_chunks == 4
    assert res.failed == ["algorithms"]
    assert res.run_dir == out / "2026-12-06"
    assert {p.name for p in res.read_paths} == {"hardware_1.md", "hardware_2.md", "algorithms.md", "mixed.md"}
    assert "READ FAILED" in (out / "2026-12-06" / "reads" / "algorithms.md").read_text()
    assert "router timed out" in (out / "2026-12-06" / "reads" / "algorithms.md").read_text()
    syn = res.synthesis_path.read_text()
    assert syn.startswith("# Archive throughlines — ") and "3 of 4 slices read (FAILED: algorithms)" in syn
    assert (out / "LATEST.md").read_text() == syn
    man = json.loads((out / "2026-12-06" / "MANIFEST.json").read_text())
    assert man["failed"] == ["algorithms"] and man["n_items"] == 18 and man["previous_synthesis_used"] is False
    assert man["llm_backend"] == "router"
    assert len((out / "2026-12-06" / "items.jsonl").read_text().splitlines()) == 18
    # 4 reads attempted + 1 synthesis
    assert len(log) == 5
    synth_call = log[-1]
    assert "(none — first run)" in synth_call["user"]
    assert "### Slice `hardware_1`" in synth_call["user"] and "### Slice `algorithms`" not in synth_call["user"]

    # Second run a month later: previous synthesis must be in the prompt.
    log2: list[dict] = []
    later = NOW + timedelta(days=30)
    for i in range(3):
        _post(isolated_db, title=f"NEW {i}", published=later - timedelta(days=1 + i), topics=["hardware"])
    res2 = tl.run_throughlines(days=35, out_dir=out, max_items_per_chunk=50, llm=_fake_llm(log2), now=later)
    assert res2.failed == []
    assert "## Verdict\nSignal." in log2[-1]["user"]
    assert json.loads((res2.run_dir / "MANIFEST.json").read_text())["previous_synthesis_used"] is True
    assert (out / "LATEST.md").read_text() == res2.synthesis_path.read_text()


def test_dry_run_makes_no_llm_call_and_writes_nothing(isolated_db, tmp_path: Path):
    _seed(isolated_db)
    out = tmp_path / "tl"
    log: list[dict] = []
    res = tl.run_throughlines(days=35, out_dir=out, max_items_per_chunk=8, llm=_fake_llm(log), dry_run=True, now=NOW)
    assert res.dry_run and res.n_items == 18 and res.n_chunks == 4
    assert log == [] and not out.exists()


def test_empty_window_is_a_clean_noop(isolated_db, tmp_path: Path):
    log: list[dict] = []
    res = tl.run_throughlines(days=35, out_dir=tmp_path / "tl", llm=_fake_llm(log), now=NOW)
    assert res.n_items == 0 and res.run_dir is None and log == []


def test_all_reads_failing_skips_synthesis(isolated_db, tmp_path: Path):
    _seed(isolated_db, n_hw=3, n_alg=0, n_sens=0)
    out = tmp_path / "tl"

    def llm(**kw):
        raise RuntimeError("down")

    res = tl.run_throughlines(days=35, out_dir=out, max_items_per_chunk=50, llm=llm, now=NOW)
    assert res.synthesis_path is None
    assert res.failed[-1].startswith("SYNTHESIS")
    assert not (out / "LATEST.md").exists()


def test_build_email_message_has_plain_and_html():
    msg = tl.build_email_message(subject="S", markdown="# T\n<b>x</b>", sender="a@x", recipient="b@x")
    parts = msg.get_payload()
    assert [p.get_content_subtype() for p in parts] == ["plain", "html"]
    assert "&lt;b&gt;" in parts[1].get_payload(decode=True).decode()
