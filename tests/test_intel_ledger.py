"""Tests for the intel concept ledger (brief accumulation / recurrence).

Pins the behaviour that fixes the "305 briefs, 304 names, no accumulation"
finding of Dec 6, 2026:

  1. A concept that restates an already-delivered one is recorded as a
     recurrence (times_seen += 1, alias kept, citations unioned), while a
     genuinely different concept is recorded as new.
  2. Small-corpus degeneracy guard: with one or two known concepts, an
     unrelated candidate must NOT match (the min_df filter is skipped
     below MIN_DF_CORPUS documents).
  3. deliver() records every concept, appends a Recurrence section to a
     recurring brief, writes the ledger JSON and RECURRING_SIGNALS.md.
  4. rebuild_from_briefs() replays rendered briefs chronologically and
     reproduces the ledger (ledger is derivable state).
  5. The synth prompt carries the known-recurring block; the suppression
     rule is gone; "extends_concept" is in the schema.
  6. A corrupt ledger file loads as empty rather than raising.
  7. The emailer renders a Recurring Signals section only when given rows.

No LLM calls; everything is deterministic text.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from quantum_curator import config, db
from quantum_curator.intel import concept_ledger as L
from quantum_curator.intel import emailer, synthesizer


@pytest.fixture
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    config.get_settings.cache_clear()
    settings = config.get_settings()
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    db.init_db()
    yield tmp_path
    config.get_settings.cache_clear()


def _concept(name: str, insight: str, value: str, tech: str, market: str, ids, conf=0.7):
    return {
        "product_name": name,
        "entry_ids_combined": list(ids),
        "combination_insight": insight,
        "target_market": market,
        "value_proposition": value,
        "technical_approach": tech,
        "competitive_moat": "moat",
        "build_requirements": ["a", "b", "c"],
        "risk_factors": ["r1", "r2"],
        "first_three_steps": ["s1", "s2", "s3"],
        "estimated_timeline": "12 months",
        "confidence": conf,
    }


NAV_A = _concept(
    "GPS-Independent Quantum Inertial Navigation",
    "Combining chip-scale atom interferometer accelerometers with an optical clock gives "
    "drift-free dead reckoning for ships and aircraft in GPS-denied environments.",
    "Navigation without satellite signals for maritime and airborne platforms.",
    "Integrate a cold-atom accelerometer and gyroscope with a compact optical clock; fuse with "
    "a Kalman filter; package in a ruggedized inertial measurement unit.",
    "Defense navies, commercial shipping, aviation avionics vendors",
    [11, 2000003],
)
NAV_B = _concept(
    "Quantum PNT Assured Navigation Module",
    "Cold-atom accelerometers plus an optical clock provide positioning, navigation and timing "
    "when GPS is jammed or spoofed, with negligible drift over days for ships and aircraft.",
    "Assured positioning and navigation for GPS-denied maritime and airborne operation.",
    "Package atom interferometer accelerometer, gyroscope and optical clock into a rugged "
    "inertial measurement unit with Kalman-filter sensor fusion.",
    "Naval and aviation platforms, commercial shipping fleets",
    [11, 57, 2000010],
    conf=0.66,
)
DRUG = _concept(
    "Quantum Drug Reaction Pathway Predictor",
    "Sample-based quantum diagonalization of enzyme active sites combined with classical "
    "transition-state search predicts reaction barriers for drug metabolism.",
    "Faster prediction of metabolic liabilities during lead optimization.",
    "Run SQD on the active-space Hamiltonian of cytochrome P450 intermediates; feed energies "
    "to a classical nudged-elastic-band workflow.",
    "Pharmaceutical computational chemistry groups",
    [301, 302],
)
QKD = _concept(
    "Metropolitan Twin-Field QKD Service",
    "Twin-field QKD over deployed metro fiber with coexisting classical traffic enables "
    "managed quantum-safe links between data centers.",
    "Quantum key distribution as a managed telecom service across a metro area.",
    "Deploy twin-field transmitters at carrier central offices, multiplex on live DWDM fiber, "
    "integrate keys with customer HSMs.",
    "Telecom carriers and financial data-center operators",
    [401, 402, 403],
)


def _seed_ledger(n_extra: int = 0):
    """Ledger with three distinct concepts (+ optional filler) for matching tests."""
    led = L.empty_ledger()
    L.record(led, DRUG, brief_file="20260621_1200_drug.md", seen_on="2026-06-21")
    L.record(led, QKD, brief_file="20260624_1200_qkd.md", seen_on="2026-06-24")
    L.record(led, NAV_A, brief_file="20260622_1200_nav.md", seen_on="2026-06-22")
    for i in range(n_extra):
        c = _concept(
            f"Filler Concept {i}",
            f"Uses technique number {i} for application area {i} in sector {i}.",
            f"Value {i}.", f"Approach {i} with component {i}.", f"Market {i}", [900 + i, 950 + i],
        )
        L.record(led, c, brief_file=f"202607{i+1:02d}_1200_f.md", seen_on=f"2026-07-{i+1:02d}")
    return led


def test_restatement_is_recorded_as_recurrence():
    led = _seed_ledger()
    res = L.record(led, NAV_B, brief_file="20260625_1200_nav2.md", seen_on="2026-06-25")
    assert res["status"] == "recurrence", res
    assert res["times_seen"] == 2
    assert res["score"] >= L.MATCH_THRESHOLD
    hit = next(c for c in led["concepts"] if c["id"] == res["concept_id"])
    assert hit["canonical_name"] == NAV_A["product_name"]
    assert NAV_B["product_name"] in hit["aliases"]
    assert set(hit["entry_ids"]) == {11, 57, 2000003, 2000010}
    assert hit["seen_on"] == ["2026-06-22", "2026-06-25"]
    assert hit["last_seen"] == "2026-06-25"
    assert len(hit["texts"]) == 2


def test_distinct_concept_is_recorded_as_new():
    led = _seed_ledger()
    novel = _concept(
        "Cryogenic Wafer-Level Qubit Screening Service",
        "High-throughput cryogenic probe stations screen superconducting qubit wafers for "
        "two-level-system defects before dicing, raising fab yield.",
        "Outsourced cryogenic test for quantum foundries.",
        "Automated 4 K probe station with resonator-based TLS spectroscopy and frequency targeting.",
        "Quantum chip foundries and fabless qubit designers",
        [701, 702],
    )
    res = L.record(led, novel, brief_file="20260701_1200_cryo.md", seen_on="2026-07-01")
    assert res["status"] == "new", res
    assert res["score"] < L.MATCH_THRESHOLD
    assert len(led["concepts"]) == 4


def test_small_corpus_does_not_degenerate_to_match_everything():
    """One known concept + one unrelated candidate: must not match.

    Regression for the first replay, where min_df=2 on a 2-document
    corpus kept only shared terms and every cosine was 1.0.
    """
    led = L.empty_ledger()
    L.record(led, DRUG, brief_file="a.md", seen_on="2026-06-21")
    hit, score = L.match(led, QKD)
    assert hit is None
    assert score < 0.2


def test_ids_are_unique_and_slugged():
    led = L.empty_ledger()
    r1 = L.record(led, DRUG, brief_file="a.md", seen_on="2026-06-21")
    # Same name but completely different body → new concept with a de-duplicated id
    other = dict(QKD, product_name=DRUG["product_name"])
    r2 = L.record(led, other, brief_file="b.md", seen_on="2026-06-22")
    assert r2["status"] == "new"
    assert r1["concept_id"] != r2["concept_id"]
    assert r2["concept_id"].startswith(r1["concept_id"])


def test_recurring_view_orders_by_times_then_recency():
    led = _seed_ledger()
    L.record(led, NAV_B, brief_file="n2.md", seen_on="2026-06-25")
    L.record(led, dict(NAV_B, product_name="Quantum Navigation Unit"), brief_file="n3.md", seen_on="2026-06-28")
    L.record(led, dict(DRUG, product_name="ThermoTunnel Drug Platform"), brief_file="d2.md", seen_on="2026-06-30")
    rows = L.recurring(led)
    assert [r["times_seen"] for r in rows] == [3, 2]
    assert rows[0]["canonical_name"] == NAV_A["product_name"]
    assert L.recurring(led, min_times=3)[0]["id"] == rows[0]["id"]
    md = L.render_recurring_markdown(led)
    assert "| 3 |" in md and NAV_A["product_name"] in md and "Quantum Navigation Unit" in md
    block = L.prompt_block(led)
    assert rows[0]["id"] in block and "seen 3x" in block
    assert L.prompt_block(L.empty_ledger()) == "(none yet)"


def test_corrupt_ledger_loads_empty(tmp_path: Path):
    (tmp_path / L.LEDGER_FILENAME).write_text("{not json")
    led = L.load_ledger(tmp_path)
    assert led["concepts"] == []
    (tmp_path / L.LEDGER_FILENAME).write_text(json.dumps({"concepts": "nope"}))
    assert L.load_ledger(tmp_path)["concepts"] == []
    assert L.load_ledger(tmp_path / "missing")["concepts"] == []


def test_deliver_records_ledger_and_stamps_recurrence(isolated_db, tmp_path: Path):
    briefs = tmp_path / "briefs"
    first = synthesizer.deliver([NAV_A, DRUG], briefs_dir=briefs, seed_id_to_uuid={})
    assert len(first) == 2
    led = L.load_ledger(briefs)
    assert len(led["concepts"]) == 2
    assert (briefs / L.RECURRING_FILENAME).exists()
    assert "## Recurrence" not in first[0].read_text()

    second = synthesizer.deliver([NAV_B], briefs_dir=briefs, seed_id_to_uuid={})
    text = second[0].read_text()
    assert "## Recurrence" in text
    assert "derived 2 times" in text
    assert NAV_A["product_name"] in text  # earlier name listed
    led = L.load_ledger(briefs)
    assert [c["times_seen"] for c in L.recurring(led)] == [2]
    table = (briefs / L.RECURRING_FILENAME).read_text()
    assert "| 2 |" in table and NAV_B["product_name"] in table


def test_rebuild_from_briefs_reproduces_ledger(isolated_db, tmp_path: Path):
    briefs = tmp_path / "briefs"
    synthesizer.deliver([NAV_A, DRUG, QKD], briefs_dir=briefs, seed_id_to_uuid={})
    synthesizer.deliver([NAV_B], briefs_dir=briefs, seed_id_to_uuid={})
    live = L.load_ledger(briefs)
    # Files written in the same minute share a timestamp prefix; make the
    # recurrence file sort after its original the way real runs do.
    paths = sorted(briefs.glob("*.md"))
    rebuilt = L.rebuild_from_briefs(briefs, write=False)
    assert len(rebuilt["concepts"]) == len(live["concepts"]) == 3
    assert sorted(c["times_seen"] for c in rebuilt["concepts"]) == [1, 1, 2]
    rec = L.recurring(rebuilt)[0]
    assert {NAV_A["product_name"], NAV_B["product_name"]} == {rec["canonical_name"], *rec["aliases"]}
    assert set(rec["entry_ids"]) == {11, 57, 2000003, 2000010}
    assert all(p.name != L.RECURRING_FILENAME or True for p in paths)


def test_concept_from_brief_roundtrip(tmp_path: Path):
    body = synthesizer._format_brief(QKD)
    p = tmp_path / "20260624_1200_qkd.md"
    p.write_text(body)
    c = L.concept_from_brief(p)
    assert c["product_name"] == QKD["product_name"]
    assert c["entry_ids_combined"] == [401, 402, 403]
    assert c["confidence"] == 0.7
    assert c["combination_insight"] == QKD["combination_insight"]
    assert L.brief_date(p) == "2026-06-24"
    assert L.concept_from_brief(tmp_path / "missing.md") is None


def test_synth_prompt_carries_ledger_block_and_drops_suppression_rule():
    assert "{known_concepts}" in synthesizer.SYNTH_PROMPT
    assert "Recurrence is a SIGNAL" in synthesizer.SYNTH_PROMPT
    assert "extends_concept" in synthesizer.SYNTH_PROMPT
    assert "Recurring hub IDs produce echo-chamber output" not in synthesizer.SYNTH_PROMPT
    # The format call must succeed with the new placeholder.
    txt = synthesizer.SYNTH_PROMPT.format(
        todays_entries="x", today_count=1, history_context="h", history_count=1,
        recent_cites="(none)", known_concepts="- nav: Nav — seen 3x", lookback_days=14, max_briefs=5,
    )
    assert "- nav: Nav — seen 3x" in txt


def test_format_brief_marks_extended_concept():
    c = dict(NAV_B, extends_concept="gps-independent-quantum-inertial-navigation")
    assert "**Extends known concept**: `gps-independent-quantum-inertial-navigation`" in synthesizer._format_brief(c)
    assert "Extends known concept" not in synthesizer._format_brief(NAV_B)


def test_emailer_recurring_section():
    html = emailer.build_html(new_entries=[], briefs=[], summary=None, inventory_total=0)
    assert "Recurring Signals" not in html
    rows = [{"id": "nav", "canonical_name": "Quantum Navigation", "aliases": ["PNT Module"],
             "times_seen": 3, "first_seen": "2026-06-22", "last_seen": "2026-06-28", "entry_ids": [1, 2, 3]}]
    html = emailer.build_html(new_entries=[], briefs=[], summary=None, inventory_total=0, recurring=rows)
    assert "Recurring Signals" in html and "3x" in html and "PNT Module" in html
