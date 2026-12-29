"""Opportunity gate — deterministic trigger behaviour on synthetic articles.

Pins the pre-registration (docs/OPPORTUNITY_GATE_PREREGISTRATION.md v0):
GAP needs two independent sources and no supply; COLLISION needs two
source kinds, a shared concept pair, and a trailing baseline that has not
seen the pair; the baseline never looks forward; verdicts are never set
by code.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from quantum_curator.intel.opportunity_gate import (
    Article,
    article_from_row,
    detect_collisions,
    detect_gaps,
    run_backtest,
    source_kind,
)

T0 = datetime(2026, 10, 1, tzinfo=timezone.utc)


def _a(i: str, title: str, summary: str, source: str, day: int, rel: float = 0.9) -> Article:
    return Article(id=i, title=title, summary=summary, source=source, published_at=T0 + timedelta(days=day), relevance=rel)


# A shared "ambient" vocabulary so TF-IDF cosines are well-defined and the
# collision vocabulary (df >= 3) is populated.
def _ambient(n: int = 12) -> list[Article]:
    out = []
    for k in range(n):
        out.append(
            _a(
                f"amb{k}",
                f"Quantum processor update number {k}",
                "superconducting transmon qubits gate fidelity readout calibration cryostat control electronics roadmap",
                "arXiv Quantum Physics",  # one kind only: ambient docs must not collide with each other
                day=-120 + 7 * k,
                rel=0.6,
            )
        )
    return out


def test_source_kind_map() -> None:
    assert source_kind("arXiv Quantum Physics") == "research"
    assert source_kind("IACR ePrint") == "research"
    assert source_kind("NIST News") == "policy"
    assert source_kind("IonQ Blog") == "vendor"
    assert source_kind("Google Research Blog") == "vendor"
    assert source_kind("Quantum Computing Report") == "press"
    assert source_kind("The Quantum Insider") == "press"


def test_article_from_row_requires_publication_date() -> None:
    assert article_from_row({"id": "x", "title": "t", "published_at": None}) is None
    a = article_from_row({"post_id": "p", "title": "t", "summary": "s", "source": "NIST News", "published_at": "2026-12-01T00:00:00+00:00", "relevance_score": 0.7})
    assert a is not None and a.kind == "policy" and a.relevance == 0.7


GAP_TEXT = "Operators report there is no standard tool for inventorying cryptographic assets across hybrid cloud estates"


def test_gap_fires_on_two_sources_without_supply() -> None:
    arts = _ambient() + [
        _a("g1", "Cryptographic inventory gap", GAP_TEXT, "The Quantum Insider", day=0),
        _a("g2", "Survey: firms lack of cryptographic asset inventory tooling", "Firms report a lack of tooling for cryptographic asset inventory across cloud estates, the standard tool does not exist", "Quantum Computing Report", day=9),
    ]
    fires, supp = detect_gaps(arts)
    assert len(fires) == 1 and not supp
    f = fires[0]
    assert f.trigger == "GAP" and f.verdict is None
    assert {x["id"] for x in f.articles} == {"g1", "g2"}
    assert f.fired_at == (T0 + timedelta(days=9)).date().isoformat()


def test_gap_needs_a_second_independent_source() -> None:
    arts = _ambient() + [
        _a("g1", "Cryptographic inventory gap", GAP_TEXT, "The Quantum Insider", day=0),
        _a("g2", "Cryptographic inventory gap, again", GAP_TEXT, "The Quantum Insider", day=3),  # same source
    ]
    fires, _ = detect_gaps(arts)
    assert fires == []


def test_gap_is_suppressed_by_matching_supply() -> None:
    arts = _ambient() + [
        _a("g1", "Cryptographic inventory gap", GAP_TEXT, "The Quantum Insider", day=0),
        _a("g2", "Survey: firms lack of cryptographic asset inventory tooling", "Firms report a lack of tooling for cryptographic asset inventory across cloud estates, the standard tool does not exist", "Quantum Computing Report", day=9),
        _a("s1", "Vendor launches cryptographic asset inventory tool", "Vendor launches a cryptographic asset inventory tool for hybrid cloud estates, now available", "Inside Quantum Technology", day=12),
    ]
    fires, supp = detect_gaps(arts)
    assert fires == [] and len(supp) == 1
    assert supp[0].reason == "supply present in window"
    assert supp[0].articles[-1]["id"] == "s1"


def test_gap_window_is_enforced() -> None:
    arts = _ambient() + [
        _a("g1", "Cryptographic inventory gap", GAP_TEXT, "The Quantum Insider", day=0),
        _a("g2", "Survey: firms lack of cryptographic asset inventory tooling", GAP_TEXT, "Quantum Computing Report", day=45),
    ]
    assert detect_gaps(arts)[0] == []
    assert len(detect_gaps(arts, window_days=60)[0]) == 1


def _collision_corpus(with_baseline: bool) -> list[Article]:
    amb = _ambient()
    # vocabulary seeding so "ytterbium" and "tokenization" each have df >= 3
    seed = [
        _a("v1", "Ytterbium clock progress", "ytterbium atoms lattice clock stability", "arXiv Quantum Physics", day=-100, rel=0.6),
        _a("v2", "Ytterbium arrays", "ytterbium tweezer arrays loading", "arXiv Quantum Physics", day=-90, rel=0.6),
        _a("v3", "Tokenization pilots", "tokenization settlement pilots banks", "The Quantum Insider", day=-80, rel=0.6),
        _a("v4", "Tokenization rules", "tokenization regulators custody rules", "The Quantum Insider", day=-70, rel=0.6),
    ]
    if with_baseline:
        seed += [
            _a("b1", "Ytterbium tokenization note", "ytterbium tokenization joint note", "Phys.org Quantum", day=-60, rel=0.6),
            _a("b2", "Ytterbium tokenization again", "ytterbium tokenization second note", "Phys.org Quantum", day=-50, rel=0.6),
        ]
    pair = [
        _a("r1", "Ytterbium qubit tokenization scheme", "We propose a tokenization scheme for ytterbium qubit resources", "arXiv Quantum Physics", day=0),
        _a("p1", "Bank tests tokenization on ytterbium machine", "A bank tests tokenization workloads on a ytterbium machine", "Quantum Computing Report", day=5),
    ]
    return amb + seed + pair


def test_collision_fires_on_rare_cross_kind_pair() -> None:
    fires, echoes = detect_collisions(_collision_corpus(with_baseline=False))
    assert len(fires) == 1 and not echoes
    f = fires[0]
    assert f.trigger == "COLLISION" and f.verdict is None
    assert {x["id"] for x in f.articles} == {"r1", "p1"}
    assert {x["kind"] for x in f.articles} == {"research", "press"}
    terms = {tuple(r["terms"]) for r in f.evidence["rare_pairs"]}
    assert ("tokenization", "ytterbium") in terms


def test_collision_does_not_fire_when_baseline_has_seen_the_pair() -> None:
    fires, _ = detect_collisions(_collision_corpus(with_baseline=True))
    assert fires == []
    assert len(detect_collisions(_collision_corpus(with_baseline=True), baseline_max=3)[0]) == 1


def test_collision_baseline_never_looks_forward() -> None:
    arts = _collision_corpus(with_baseline=False) + [
        _a("f1", "Ytterbium tokenization later", "ytterbium tokenization later note", "Phys.org Quantum", day=20, rel=0.6),
        _a("f2", "Ytterbium tokenization later two", "ytterbium tokenization later note two", "Phys.org Quantum", day=21, rel=0.6),
    ]
    fires, _ = detect_collisions(arts)
    assert len(fires) == 1 and fires[0].evidence["rare_pairs"][0]["baseline_docs_180d"] == 0


def test_collision_requires_different_kinds_and_relevance() -> None:
    arts = _collision_corpus(with_baseline=False)
    same_kind = [a if a.id != "p1" else Article(a.id, a.title, a.summary, "arXiv Condensed Matter", a.published_at, a.relevance) for a in arts]
    assert detect_collisions(same_kind)[0] == []
    low_rel = [a if a.id != "p1" else Article(a.id, a.title, a.summary, a.source, a.published_at, 0.3) for a in arts]
    assert detect_collisions(low_rel)[0] == []


def test_backtest_report_shape_and_band() -> None:
    rep = run_backtest(_collision_corpus(with_baseline=False))
    assert rep["preregistration_version"] == "2026-12-28.1"  # v0.1 added CONVERGENCE
    assert rep["primary"]["collision_fires"] == 1 and rep["primary"]["gap_fires"] == 0
    assert rep["primary"]["acceptance_band_5_40"] == "REJECT_TOO_TIGHT"
    assert all(f["verdict"] is None for f in rep["fires"])
    assert any(s["trigger"] == "GAP" for s in rep["sweep"]) and any(s["trigger"] == "COLLISION" for s in rep["sweep"])


# ---------------------------------------------------------------------------
# Trigger 3 (v0.1): CONVERGENCE — pre-registration §10
# ---------------------------------------------------------------------------

from quantum_curator.intel.opportunity_gate import (  # noqa: E402
    PREREGISTRATION_VERSION,
    detect_convergence,
    extract_organisations,
    standards_in,
)


def test_preregistration_version_bumped_for_third_trigger() -> None:
    assert PREREGISTRATION_VERSION == "2026-12-28.1"


def test_extract_organisations_splits_and_normalises() -> None:
    assert extract_organisations("IQM and MQSC Demonstrate Open-Source Slurm 26.11 QPU Scheduling", "Quantum Computing Report") == ["iqm", "mqsc"]
    assert extract_organisations("Alice & Bob Details QRMI and Slurm Integration", "Quantum Computing Report") == ["alice & bob"]
    assert extract_organisations("EuroHPC Joint Undertaking Selects 13 European QPU Startups", "Quantum Computing Report") == ["eurohpc"]
    assert extract_organisations("IQM Quantum Computers Reports Q3 2026 Results", "The Quantum Insider") == ["iqm"]
    assert extract_organisations("IonQ | IonQ Achieves Record 1 kHz Quantum Interconnect Speed", "IonQ Blog") == ["ionq"]
    # vendor blog with an unparseable title still yields the vendor
    assert extract_organisations("Using AI agents with Amazon Braket", "AWS Quantum Computing Blog") == ["aws"]
    # no announcement verb → nothing
    assert extract_organisations("Quantum computers keep breaking records", "The Quantum Insider") == []


def test_standards_vocabulary_is_whole_word() -> None:
    assert standards_in("QPUs scheduled via Slurm 26.11 HRES plugins") == ["slurm", "hres"]
    assert standards_in("a new threshold for decoders") == []  # 'hres' inside 'threshold' must not match
    assert standards_in("supports ML-KEM-768 hybrid key exchange") == []  # ml-kem-768 is a different token
    assert standards_in("supports ML-KEM in TLS 1.3") == ["ml-kem", "tls 1.3"]


def _press(i: str, title: str, day: int, source: str = "Quantum Computing Report", rel: float = 0.7) -> Article:
    return _a(i, title, "summary", source, day, rel)


def test_convergence_fires_on_three_orgs_in_window_and_dedups_followers() -> None:
    arts = _ambient() + [
        _press("c1", "VendorA Integrates Processors Into Slurm 26.11 Scheduling", day=0),
        _press("c2", "VendorB Details QRMI and Slurm Integration for Cat Qubits", day=3),
        _press("c3", "VendorC Demonstrates Slurm HRES Plugin for Neutral Atoms", day=9),
        _press("c4", "VendorD Joins Slurm QPU Scheduling Effort", day=20),  # inside dedup window → echo
    ]
    fires, echoes = detect_convergence(arts)
    slurm = [f for f in fires if f.evidence["term"] == "slurm"]
    assert len(slurm) == 1
    f = slurm[0]
    assert f.fired_at == (T0 + timedelta(days=9)).date().isoformat()
    assert f.evidence["n_organisations"] == 3 and set(f.evidence["organisations"]) == {"vendora", "vendorb", "vendorc"}
    assert any(e.evidence["term"] == "slurm" for e in echoes)


def test_convergence_needs_three_distinct_orgs_within_window() -> None:
    two = _ambient() + [
        _press("c1", "VendorA Integrates Processors Into Slurm Scheduling", day=0),
        _press("c2", "VendorA Expands Slurm Integration", day=2),  # same org twice
        _press("c3", "VendorB Details Slurm Integration", day=3),
    ]
    assert detect_convergence(two)[0] == []
    spread = _ambient() + [
        _press("c1", "VendorA Integrates Processors Into Slurm Scheduling", day=0),
        _press("c2", "VendorB Details Slurm Integration", day=10),
        _press("c3", "VendorC Demonstrates Slurm Plugin", day=25),  # third org outside 14 d of the first
    ]
    assert detect_convergence(spread)[0] == []
    assert len(detect_convergence(spread, window_days=30)[0]) == 1


def test_convergence_ignores_research_and_low_relevance() -> None:
    arts = _ambient() + [
        _press("c1", "VendorA Integrates Processors Into Slurm Scheduling", day=0),
        _press("c2", "VendorB Details Slurm Integration", day=3),
        _a("r1", "VendorC Demonstrates Slurm Plugin", "summary", "arXiv Quantum Physics", 5, 0.9),  # research kind
        _press("c4", "VendorD Announces Slurm Support", day=6, rel=0.2),  # below relevance floor
    ]
    assert detect_convergence(arts)[0] == []


def test_backtest_report_carries_convergence_fields() -> None:
    rep = run_backtest(_collision_corpus(with_baseline=False))
    assert "convergence_fires" in rep["primary"] and "convergence_band_3_25" in rep["primary"]
    assert any(s["trigger"] == "CONVERGENCE" for s in rep["sweep"])
