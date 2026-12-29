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
* ``CONVERGENCE`` (v0.1, pre-registration §10) — three or more distinct
  organisations whose own announcements name the same standard, interface
  or platform within a fortnight.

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

PREREGISTRATION_VERSION = "2026-12-28.1"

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

CONVERGENCE_WINDOW_DAYS = 14
CONVERGENCE_MIN_ORGS = 3
CONVERGENCE_MIN_RELEVANCE = 0.3
CONVERGENCE_DEDUP_DAYS = 30
CONVERGENCE_MAX_ORGS_PER_TITLE = 3
CONVERGENCE_MAX_PHRASE_TOKENS = 6

#: Pre-registered, closed vocabulary (§10). Whole-word, case-insensitive;
#: multi-word terms are matched as phrases. Additions are a v0.2.
STANDARDS_VOCABULARY: tuple[str, ...] = (
    # HPC / scheduling / runtime interfaces
    "slurm", "hres", "qdmi", "qrmi", "openqse", "cuda-q", "nvqlink", "cuda-q qec",
    "qir", "openqasm", "openpulse", "qiskit functions", "quantum functions catalog",
    "pennylane", "cirq", "braket", "qecx", "mqt", "qhal",
    # cryptography standards
    "ml-kem", "ml-dsa", "slh-dsa", "fn-dsa", "fips 203", "fips 204", "fips 205",
    "fips 140-3", "cnsa 2.0", "cnsa 1.0", "x25519mlkem768", "nist ir 8547",
    "sp 800-227", "etsi gs qkd 016", "qkd 016", "common criteria", "eucc", "emvco",
    "tls 1.3", "ipsec", "wpa3", "hybrid tls",
    # facilities / sector standards
    "en 50600", "iso/iec 22237", "open compute", "ocp", "do-160", "iec 62443", "pci dss",
    # programmes that act as a shared interface for vendors
    "proqure", "eurohpc", "quantum+x", "genesis mission",
)
_VOCAB_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (term, re.compile(r"(?<![\w-])" + re.escape(term) + r"(?![\w-])", re.IGNORECASE))
    for term in STANDARDS_VOCABULARY
)

_ANNOUNCE_VERBS = (
    r"(Announces?|Launch(?:es)?|Integrates?|Demonstrates?|Partners?|Joins?|Releases?|"
    r"Deploys?|Unveils?|Details?|Reports?|Secures?|Wins?|Signs?|Introduces?|Adds?|"
    r"Brings?|Supports?|Selects?|Expands?|Opens?|Completes?|Achieves?|Validates?|"
    r"Publishes?|Benchmarks?|Debuts?|Outlines?|Establishes?|Raises?|Acquires?|Sells?|"
    r"Delivers?|Commissions?|Ships?|Builds?|Installs?|Extends?|Advances?|Develops?|"
    r"Enters?|Agrees?|Plans?|Files?|Appoints?|Receives?|Awarded|Earns?|Executes?|Cuts?|"
    r"Lists?|Tests?|Begins?|Uses?|Sets?|Urges?|Calls?|Backs?|Moves?|Accelerates?|"
    r"Updates?|Reruns?|Targets?|Commits?|Proposes?|Contracts?|Implements?|Certif(?:ies|y))\b"
)
# Non-greedy: stop at the FIRST announcement verb ("IQM and MQSC Demonstrate
# Open-Source …" must yield "IQM and MQSC", not run on to "Open").
_LEAD_PHRASE = re.compile(
    r"^((?:[A-Z][\w&'’.\-]*|and|&|,|\d+)(?:\s+(?:[A-Z][\w&'’.\-]*|and|&|,|\d+))*?)\s+" + _ANNOUNCE_VERBS
)
_ORG_STRIP = re.compile(
    r"\s+(quantum computers|quantum computing|quantum technologies|quantum|computing|"
    r"technologies|technology|systems|inc\.?|ltd\.?|corp\.?|corporation|company|labs?|"
    r"research|group|ag|sa|gmbh|plc|joint undertaking|module)$"
)
_VENDOR_SOURCE_ORG = {
    "ionq blog": "ionq",
    "aws quantum computing blog": "aws",
    "microsoft quantum blog": "microsoft",
    "google research blog": "google",
    "infleqtion newsroom": "infleqtion",
}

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


# --- Trigger 3: CONVERGENCE (v0.1) -----------------------------------------


def normalise_org(name: str) -> str:
    n = re.sub(r"[’']", "'", name.strip().lower())
    n = re.sub(r"\s+", " ", n)
    prev = None
    while prev != n:
        prev = n
        n = _ORG_STRIP.sub("", n).strip()
    return n


def extract_organisations(title: str, source: str) -> list[str]:
    """Pre-registered organisation rule (§10): the leading capitalised phrase
    of the title up to the first announcement verb, split on and/&/comma,
    normalised, at most 3 organisations and 6 tokens; vendor-blog sources
    map to their organisation. Returns [] when nothing is extractable."""
    vendor = _VENDOR_SOURCE_ORG.get((source or "").strip().lower())
    m = _LEAD_PHRASE.match(title or "")
    orgs: list[str] = []
    if m:
        phrase = m.group(1)
        if len(phrase.split()) <= CONVERGENCE_MAX_PHRASE_TOKENS:
            # vendor blogs prefix the title with "IonQ | ..." — drop the prefix
            phrase = phrase.split("|")[-1]
            # v0.1.1: "&" joins a name ("Alice & Bob"); only "and" and commas separate
            for part in re.split(r"\s+and\s+|,\s*", phrase):
                org = normalise_org(part)
                if org and org not in orgs and org not in ("and", "&"):
                    orgs.append(org)
    if vendor and vendor not in orgs:
        orgs.insert(0, vendor)
    return orgs[:CONVERGENCE_MAX_ORGS_PER_TITLE]


def standards_in(text: str) -> list[str]:
    return [term for term, pat in _VOCAB_PATTERNS if pat.search(text or "")]


def detect_convergence(
    articles: list[Article],
    *,
    window_days: int = CONVERGENCE_WINDOW_DAYS,
    min_orgs: int = CONVERGENCE_MIN_ORGS,
    min_relevance: float = CONVERGENCE_MIN_RELEVANCE,
    dedup_days: int = CONVERGENCE_DEDUP_DAYS,
) -> tuple[list[Fire], list[Suppression]]:
    arts = sorted(
        (a for a in articles if a.kind != "research" and a.relevance >= min_relevance),
        key=lambda a: (a.published_at, a.id),
    )
    window = timedelta(days=window_days)
    dedup = timedelta(days=dedup_days)
    # term -> chronological list of (article index, orgs)
    mentions: dict[str, list[tuple[int, list[str]]]] = defaultdict(list)
    for i, a in enumerate(arts):
        orgs = extract_organisations(a.title, a.source)
        if not orgs:
            continue
        for term in standards_in(a.text):
            mentions[term].append((i, orgs))

    fires: list[Fire] = []
    echoes: list[Suppression] = []
    for term, rows in mentions.items():
        last_fire: datetime | None = None
        for k, (i, orgs_i) in enumerate(rows):
            # After a fire, every further mention of the term inside the dedup
            # window is an echo (an organisation joining), not a new fire.
            if last_fire is not None and arts[i].published_at - last_fire <= dedup:
                echoes.append(
                    Suppression(
                        "CONVERGENCE",
                        "organisation joined inside dedup window",
                        [_ref(arts[i], organisations=orgs_i)],
                        {"term": term, "organisations": orgs_i, "window_days": window_days},
                    )
                )
                continue
            # window ending at article i: distinct orgs among mentions within the window
            start = arts[i].published_at - window
            seen: dict[str, int] = {}
            for j, orgs_j in rows[: k + 1]:
                if arts[j].published_at < start:
                    continue
                for o in orgs_j:
                    seen.setdefault(o, j)
            if len(seen) < min_orgs:
                continue
            # the article that brought the count to min_orgs must be this one
            if not any(seen[o] == i for o in seen):
                continue
            idxs = sorted(set(seen.values()))
            refs = [_ref(arts[j], organisations=extract_organisations(arts[j].title, arts[j].source)) for j in idxs]
            ev = {"term": term, "organisations": sorted(seen), "n_organisations": len(seen), "window_days": window_days}
            last_fire = arts[i].published_at
            fires.append(
                Fire(
                    trigger="CONVERGENCE",
                    fired_at=arts[i].published_at.date().isoformat(),
                    key=f"CONVERGENCE:{term}:{arts[i].published_at.date().isoformat()}",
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
    conv_fires, conv_echo = detect_convergence(articles)
    span_days = (
        max(a.published_at for a in articles) - min(a.published_at for a in articles)
    ).days or 1
    weeks = span_days / 7.0
    total = len(gap_fires) + len(col_fires) + len(conv_fires)
    band = "ACCEPT" if 5 <= total <= 40 else ("REJECT_TOO_LOOSE" if total > 80 else "REJECT_TOO_TIGHT" if total < 5 else "OUTSIDE_BAND")
    conv_band = "ACCEPT" if 3 <= len(conv_fires) <= 25 else ("REJECT_TOO_LOOSE" if len(conv_fires) > 25 else "REJECT_TOO_TIGHT")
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
    for mo in (3, 4):
        for w in (7, 14, 30):
            f, e = detect_convergence(articles, window_days=w, min_orgs=mo)
            sweep.append({"trigger": "CONVERGENCE", "min_orgs": mo, "window_days": w, "fires": len(f), "echoes": len(e)})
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
            "convergence_fires": len(conv_fires),
            "convergence_echoes": len(conv_echo),
            "convergence_band_3_25": conv_band,
            "total_fires": total,
            "fires_per_week": round(total / weeks, 2),
            "acceptance_band_5_40": band,
        },
        "weekly": weekly_counts(gap_fires + col_fires + conv_fires),
        "fires": [f.to_dict() for f in sorted(gap_fires + col_fires + conv_fires, key=lambda f: (f.fired_at, f.trigger, f.key))],
        "gap_suppressions": [asdict(s) for s in gap_supp],
        "sweep": sweep,
    }
