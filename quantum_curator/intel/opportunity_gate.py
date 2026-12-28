"""Opportunity gate — deterministic MUST-REVIEW triggers over the archive.

Pre-registered in ``docs/OPPORTUNITY_GATE_PREREGISTRATION.md`` (v0,
2026-12-28). Two triggers, both computed from counts, dates and sources;
no LLM is consulted to decide whether anything fires:

* ``GAP`` — a stated need ("no tool exists", "lack of a standard") made by
  two independent sources within a window, with no supply-side article
  matching the same concept in that window.
* ``COLLISION`` — two articles from different source kinds, in the same
  fortnight, sharing a concept pair the trailing archive has (almost)
  never seen together.

Text handling is the concept ledger's (``_tokens``, ``_tf_vector``,
``_tfidf``, ``_cosine``) so calibration is inherited. Everything here is
pure functions over :class:`Article`; the backtest runner in
``scripts/opportunity_backtest.py`` feeds it a JSON corpus.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from itertools import combinations
from typing import Any, Iterable

from .concept_ledger import _cosine, _df, _tf_vector, _tfidf, _tokens

PREREGISTRATION_VERSION = "2026-12-28.0"

# --- Pre-registered thresholds (§4, §5 of the pre-registration) ----------

GAP_WINDOW_DAYS = 30
GAP_COSINE = 0.35  # == concept_ledger.MATCH_THRESHOLD
GAP_TOP_K = 10

COLLISION_WINDOW_DAYS = 14
COLLISION_BASELINE_DAYS = 180
COLLISION_BASELINE_MAX = 1
COLLISION_TOP_K = 8
COLLISION_MIN_SHARED = 2
COLLISION_MIN_RELEVANCE = 0.5
COLLISION_DF_MIN = 3
COLLISION_DF_MAX_FRAC = 0.02
COLLISION_DEDUP_DAYS = 30
#: Small-corpus guard: below this many documents the upper df cap is not
#: applied (2 % of 18 docs is 0). Exists so the unit tests can exercise the
#: default path; the archive is thousands of rows and never hits it.
COLLISION_SMALL_CORPUS = 200

GAP_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bno (?:(?:existing|current|standard|commercial|practical|publicly available|widely accepted) )?"
        r"(?:tools?|frameworks?|standards?|benchmarks?|methods?|metrics?|way|means|mechanisms?|"
        r"solutions?|evaluation frameworks?|test ranges?|datasets?)\b",
        r"\black(?:s|ing)? of\b",
        r"\babsence of\b",
        r"\bthere is no\b",
        r"\bdoes not (?:yet )?exist\b",
        r"\bremains? (?:an? )?open (?:problem|question)\b",
        r"\bunmet need\b",
        r"\bstruggl(?:e|es|ing) to\b",
        r"\bgap (?:in|between)\b",
        r"\bnot yet (?:available|possible|standardi[sz]ed)\b",
        r"\bno (?:standardi[sz]ed|agreed|accepted)\b",
    )
)

SUPPLY_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\blaunch(?:es|ed)?\b",
        r"\bannounc(?:es|ed)\b",
        r"\breleas(?:es|ed)\b",
        r"\bintroduc(?:es|ed)\b",
        r"\bunveil(?:s|ed)?\b",
        r"\bnow available\b",
        r"\bgeneral availability\b",
        r"\bships?\b",
        r"\brolls? out\b",
        r"\bcommercially available\b",
        r"\bopen[- ]sourc(?:es|ed)\b",
    )
)

_RESEARCH_PREFIXES = ("arxiv", "iacr", "prx", "quantum journal", "nature", "physical review", "science")
_POLICY_MARKERS = ("nist", "nsa", "cisa", "etsi", "ncsc", "bsi", "enisa", "white house", "oncd")
_VENDOR_MARKERS = ("ionq", "aws", "microsoft", "google", "ibm", "infleqtion", "quantinuum")


def source_kind(name: str) -> str:
    """Pre-registered source-kind map (§3). Order matters: a vendor blog
    named "Google Research Blog" is vendor, not research."""
    n = (name or "").strip().lower()
    if n.endswith("blog") or n.endswith("newsroom") or any(m in n for m in _VENDOR_MARKERS):
        return "vendor"
    if any(n.startswith(p) for p in _RESEARCH_PREFIXES):
        return "research"
    if any(m in n for m in _POLICY_MARKERS):
        return "policy"
    return "press"


@dataclass(frozen=True)
class Article:
    id: str
    title: str
    summary: str
    source: str
    published_at: datetime
    relevance: float = 0.0

    @property
    def text(self) -> str:
        return f"{self.title}\n{self.summary or ''}"

    @property
    def kind(self) -> str:
        return source_kind(self.source)


@dataclass
class Fire:
    trigger: str  # "GAP" | "COLLISION"
    fired_at: str  # ISO date of the later article (when the gate could have fired)
    key: str
    articles: list[dict[str, Any]]
    evidence: dict[str, Any]
    verdict: str | None = None  # OPPORTUNITY | KNOWN | NOISE — human only
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Suppression:
    trigger: str
    reason: str
    articles: list[dict[str, Any]]
    evidence: dict[str, Any] = field(default_factory=dict)


def _to_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def article_from_row(row: dict[str, Any]) -> Article | None:
    """Build an Article from a manifest ref or a raw_articles dump row.
    Rows without a publication date return None (cannot be windowed)."""
    pub = row.get("published_at")
    if not pub:
        return None
    dt = _to_utc(datetime.fromisoformat(str(pub).replace("Z", "+00:00")))
    return Article(
        id=str(row.get("post_id") or row.get("id")),
        title=row.get("title") or "",
        summary=row.get("summary") or "",
        source=row.get("source") or row.get("source_name") or "",
        published_at=dt,
        relevance=float(row.get("relevance_score") or 0.0),
    )


def _ref(a: Article, **extra: Any) -> dict[str, Any]:
    d = {
        "id": a.id,
        "title": a.title,
        "source": a.source,
        "kind": a.kind,
        "published_at": a.published_at.date().isoformat(),
        "relevance": a.relevance,
    }
    d.update(extra)
    return d


def _first_match(patterns: Iterable[re.Pattern[str]], text: str) -> str | None:
    for p in patterns:
        m = p.search(text)
        if m:
            return m.group(0)
    return None


# --- Shared vectors -----------------------------------------------------


def _vectors(articles: list[Article]) -> tuple[list[dict[str, float]], Counter, int]:
    tfs = [_tf_vector(a.text) for a in articles]
    df = _df(tfs)
    n = len(tfs)
    return [_tfidf(tf, df, n) for tf in tfs], df, n


# --- Trigger 1: GAP ------------------------------------------------------


def detect_gaps(
    articles: list[Article],
    *,
    window_days: int = GAP_WINDOW_DAYS,
    cosine: float = GAP_COSINE,
) -> tuple[list[Fire], list[Suppression]]:
    arts = sorted(articles, key=lambda a: (a.published_at, a.id))
    vecs, _df_, _n = _vectors(arts)
    gap_phrase = [_first_match(GAP_PATTERNS, a.text) for a in arts]
    supply_phrase = [_first_match(SUPPLY_PATTERNS, a.text) for a in arts]
    gap_idx = [i for i, g in enumerate(gap_phrase) if g]
    window = timedelta(days=window_days)

    fires: list[Fire] = []
    suppressions: list[Suppression] = []
    consumed: set[int] = set()

    for i in gap_idx:
        if i in consumed:
            continue
        a = arts[i]
        # independent confirmation: another gap statement, different source, within window
        confirm: tuple[int, float] | None = None
        for j in gap_idx:
            if j == i or j in consumed or arts[j].source == a.source:
                continue
            if abs(arts[j].published_at - a.published_at) > window:
                continue
            c = _cosine(vecs[i], vecs[j])
            if c >= cosine and (confirm is None or c > confirm[1]):
                confirm = (j, c)
        if confirm is None:
            continue
        j, cj = confirm
        # supply check within +-window of the first statement
        supplier: tuple[int, float] | None = None
        for k, sp in enumerate(supply_phrase):
            if not sp or k in (i, j):
                continue
            if abs(arts[k].published_at - a.published_at) > window:
                continue
            c = _cosine(vecs[i], vecs[k])
            if c >= cosine and (supplier is None or c > supplier[1]):
                supplier = (k, c)
        later = max(a.published_at, arts[j].published_at)
        pair = [
            _ref(a, gap_phrase=gap_phrase[i]),
            _ref(arts[j], gap_phrase=gap_phrase[j], cosine=round(cj, 3)),
        ]
        if supplier is not None:
            k, ck = supplier
            suppressions.append(
                Suppression(
                    trigger="GAP",
                    reason="supply present in window",
                    articles=pair + [_ref(arts[k], supply_phrase=supply_phrase[k], cosine=round(ck, 3))],
                )
            )
            consumed.update({i, j})
            continue
        shared = sorted(set(vecs[i]) & set(vecs[j]), key=lambda t: -(vecs[i][t] + vecs[j][t]))[:8]
        fires.append(
            Fire(
                trigger="GAP",
                fired_at=later.date().isoformat(),
                key=f"GAP:{a.id}:{arts[j].id}",
                articles=pair,
                evidence={"cosine": round(cj, 3), "shared_terms": shared, "window_days": window_days},
            )
        )
        consumed.update({i, j})
    return fires, suppressions


# --- Trigger 2: COLLISION ------------------------------------------------


def detect_collisions(
    articles: list[Article],
    *,
    window_days: int = COLLISION_WINDOW_DAYS,
    baseline_days: int = COLLISION_BASELINE_DAYS,
    baseline_max: int = COLLISION_BASELINE_MAX,
    top_k: int = COLLISION_TOP_K,
    min_shared: int = COLLISION_MIN_SHARED,
    min_relevance: float = COLLISION_MIN_RELEVANCE,
    df_min: int = COLLISION_DF_MIN,
    df_max_frac: float = COLLISION_DF_MAX_FRAC,
    dedup_days: int = COLLISION_DEDUP_DAYS,
) -> tuple[list[Fire], list[Suppression]]:
    arts = sorted(articles, key=lambda a: (a.published_at, a.id))
    vecs, df, n = _vectors(arts)
    tokens = [set(_tokens(a.text)) for a in arts]
    df_max = n if n < COLLISION_SMALL_CORPUS else max(df_min, int(df_max_frac * n))
    vocab = {t for t, c in df.items() if df_min <= c <= df_max}
    concept = [
        frozenset(sorted((t for t in v if t in vocab), key=lambda t: -v[t])[:top_k]) for v in vecs
    ]
    by_term: dict[str, list[int]] = defaultdict(list)
    for i, terms in enumerate(concept):
        for t in terms:
            by_term[t].append(i)

    window = timedelta(days=window_days)
    baseline_span = timedelta(days=baseline_days)
    dedup = timedelta(days=dedup_days)

    def baseline(t1: str, t2: str, before: datetime) -> int:
        start = before - baseline_span
        count = 0
        for k in range(n):
            d = arts[k].published_at
            if d >= before:
                break
            if d < start:
                continue
            if t1 in tokens[k] and t2 in tokens[k]:
                count += 1
        return count

    seen_pairs: set[tuple[int, int]] = set()
    last_fire_for_pair: dict[tuple[str, str], datetime] = {}
    fires: list[Fire] = []
    echoes: list[Suppression] = []

    for t, members in by_term.items():
        for i, j in combinations(members, 2):
            if (i, j) in seen_pairs:
                continue
            a, b = arts[i], arts[j]
            if a.kind == b.kind:
                continue
            if a.relevance < min_relevance or b.relevance < min_relevance:
                continue
            if abs(a.published_at - b.published_at) > window:
                continue
            shared = sorted(concept[i] & concept[j])
            if len(shared) < min_shared:
                continue
            seen_pairs.add((i, j))
            earlier = min(a.published_at, b.published_at)
            later = max(a.published_at, b.published_at)
            rare: list[tuple[str, str, int]] = []
            for t1, t2 in combinations(shared, 2):
                c = baseline(t1, t2, earlier)
                if c <= baseline_max:
                    rare.append((t1, t2, c))
            if not rare:
                continue
            rare.sort(key=lambda r: (r[2], r[0], r[1]))
            key_pair = (rare[0][0], rare[0][1])
            prev = last_fire_for_pair.get(key_pair)
            refs = [_ref(a, concept_terms=sorted(concept[i])), _ref(b, concept_terms=sorted(concept[j]))]
            pair_cosine = round(_cosine(vecs[i], vecs[j]), 3)
            ev = {
                "shared_terms": shared,
                "rare_pairs": [{"terms": [r[0], r[1]], "baseline_docs_180d": r[2]} for r in rare],
                "window_days": window_days,
                "pair_cosine": pair_cosine,
                # Information for the human judge, NOT a filter (pre-registration
                # §6: the trigger is not changed after seeing the data). Corpus A
                # showed most fires are one story told twice; these two markers
                # pick those out: the pair shares >= 3 concept terms, or its
                # overall cosine clears the ledger match threshold.
                "echo_hint": bool(len(shared) >= 3 or pair_cosine >= GAP_COSINE),
            }
            if prev is not None and later - prev <= dedup:
                echoes.append(Suppression("COLLISION", "echo of a pair fired within dedup window", refs, ev))
                continue
            last_fire_for_pair[key_pair] = later
            fires.append(
                Fire(
                    trigger="COLLISION",
                    fired_at=later.date().isoformat(),
                    key=f"COLLISION:{key_pair[0]}+{key_pair[1]}:{later.date().isoformat()}",
                    articles=refs,
                    evidence=ev,
                )
            )
    fires.sort(key=lambda f: (f.fired_at, f.key))
    return fires, echoes


# --- Backtest ------------------------------------------------------------


def weekly_counts(fires: list[Fire]) -> dict[str, int]:
    out: Counter = Counter()
    for f in fires:
        d = datetime.fromisoformat(f.fired_at)
        out[f"{d.isocalendar()[0]}-W{d.isocalendar()[1]:02d}"] += 1
    return dict(sorted(out.items()))


def run_backtest(articles: list[Article]) -> dict[str, Any]:
    """Primary thresholds plus the pre-registered sensitivity sweep (§6).
    The sweep is reported, never chosen from."""
    gap_fires, gap_supp = detect_gaps(articles)
    col_fires, col_echo = detect_collisions(articles)
    span_days = (
        max(a.published_at for a in articles) - min(a.published_at for a in articles)
    ).days or 1
    weeks = span_days / 7.0
    total = len(gap_fires) + len(col_fires)
    band = "ACCEPT" if 5 <= total <= 40 else ("REJECT_TOO_LOOSE" if total > 80 else "REJECT_TOO_TIGHT" if total < 5 else "OUTSIDE_BAND")
    sweep: list[dict[str, Any]] = []
    for c in (0.25, 0.35, 0.45):
        for w in (14, 30, 60):
            f, s = detect_gaps(articles, window_days=w, cosine=c)
            sweep.append({"trigger": "GAP", "cosine": c, "window_days": w, "fires": len(f), "suppressed": len(s)})
    for bm in (0, 1, 3):
        for w in (7, 14, 30):
            for ms in (2, 3):
                f, e = detect_collisions(articles, window_days=w, baseline_max=bm, min_shared=ms)
                sweep.append({"trigger": "COLLISION", "baseline_max": bm, "window_days": w, "min_shared": ms, "fires": len(f), "echoes": len(e)})
    return {
        "preregistration_version": PREREGISTRATION_VERSION,
        "n_articles": len(articles),
        "span_days": span_days,
        "weeks": round(weeks, 1),
        "primary": {
            "gap_fires": len(gap_fires),
            "gap_suppressed_by_supply": len(gap_supp),
            "collision_fires": len(col_fires),
            "collision_echoes": len(col_echo),
            "total_fires": total,
            "fires_per_week": round(total / weeks, 2),
            "acceptance_band_5_40": band,
        },
        "weekly": weekly_counts(gap_fires + col_fires),
        "fires": [f.to_dict() for f in sorted(gap_fires + col_fires, key=lambda f: (f.fired_at, f.trigger, f.key))],
        "gap_suppressions": [asdict(s) for s in gap_supp],
        "sweep": sweep,
    }
