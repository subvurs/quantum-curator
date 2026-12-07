"""Concept ledger: make intel briefs accumulate instead of re-inventing.

Problem this solves (measured Dec 6, 2026 on the K11 brief corpus)
--------------------------------------------------------------------
305 briefs delivered Jun–Dec 2026 carried 304 distinct product names,
but a TF-IDF cosine clustering of their bodies showed ~65 of them were
restatements of a concept already delivered under another name — nine
concepts had been re-invented three or more times (drug-reaction
pathway prediction, GPS-independent quantum navigation, photonic
annealers, NV-magnetometry for semiconductor fabs, …). The synth prompt
actively *suppressed* this signal ("AVOID re-using the entry_ids …
Recurring hub IDs produce echo-chamber output"), so a concept that the
evidence kept pointing at looked like noise rather than the strongest
signal in the pipeline.

The ledger is the fix: a deterministic, LLM-free record of every
concept ever delivered, with aliases, citation union, and a recurrence
count. ``synthesizer.deliver`` records each new concept against it;
recurrences are stamped in the brief, surfaced in the daily email, and
rendered as ``RECURRING_SIGNALS.md`` so a repeatedly re-derived
concept is visible as such.

Design constraints
------------------
* Pure Python. The Curator's dependency list has no numpy/scikit-learn
  and this must run on the K11 under the daily unit. 305–3,000 concepts
  is tiny; a dict-based TF-IDF is plenty.
* Deterministic: same ledger + same concept → same match/score. No
  LLM call, no randomness. Replayable from the brief files on disk
  (``rebuild_from_briefs``), so the ledger is derivable state, not a
  second source of truth.
* Fail-closed on IO: a missing/corrupt ledger file is treated as empty
  and rewritten; recording never raises into the delivery path.

Threshold calibration
---------------------
Cosine over sublinear-TF, L2-normalised unigram TF-IDF (English stop
list, no min_df) of (product_name + combination_insight +
value_proposition + technical_approach + target_market); IDF over the
ledger's texts plus the candidate.

Reference (scikit-learn, average-linkage agglomerative clustering over
all 305 briefs at once, unigram+bigram, min_df=2, Dec 6 2026): thr 0.30
→ 240 distinct / 53 recurring / 9 seen ≥3; hand inspection of those
clusters found all to be true restatements.

Two variants were rejected on the sequential replay of the same 305
briefs: (a) unigram+bigram without min_df → 0 recurrences at 0.30
(singleton bigrams dominate the norms); (b) any min_df applied to
corpus+candidate → scores depend on corpus size (a fixed paraphrase pair
scored 0.29 against 3 known concepts and 0.98 against 43, because the
candidate's own vocabulary is dropped). The unigram / no-min_df variant
below is size-stable (same pair: 0.46 → 0.52; unrelated pairs ≈ 0.04)
and replays as:

    thr 0.30 → 212 distinct / 52 recurring / 19 seen ≥3 (max cluster 7)
    thr 0.35 → 262 distinct / 34 recurring /  8 seen ≥3 (max cluster 4)  ← default
    thr 0.40 → 289 distinct / 11 recurring /  4 seen ≥3 (max cluster 4)

0.35 is chosen as the conservative side of the reference point: a missed
recurrence costs one row in the table; a false merge mislabels a new
concept. ``MATCH_THRESHOLD`` is module-scope so a run can override it;
the ledger records the threshold it was built with.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

MATCH_THRESHOLD = 0.35
LEDGER_FILENAME = "intel_concept_ledger.json"
RECURRING_FILENAME = "RECURRING_SIGNALS.md"
LEDGER_VERSION = 1

# Glasgow/scikit-learn English stop list, embedded so the Curator stays
# numpy/scikit-learn free. Mirrors the list used for the Dec 6, 2026
# threshold calibration so that calibration transfers to this code.
_STOP = frozenset((
    "a", "about", "above", "across", "after", "afterwards", "again",
    "against", "all", "almost", "alone", "along", "already", "also",
    "although", "always", "am", "among", "amongst", "amoungst", "amount",
    "an", "and", "another", "any", "anyhow", "anyone", "anything", "anyway",
    "anywhere", "are", "around", "as", "at", "back", "be", "became",
    "because", "become", "becomes", "becoming", "been", "before",
    "beforehand", "behind", "being", "below", "beside", "besides", "between",
    "beyond", "bill", "both", "bottom", "but", "by", "call", "can", "cannot",
    "cant", "co", "con", "could", "couldnt", "cry", "de", "describe",
    "detail", "do", "done", "down", "due", "during", "each", "eg", "eight",
    "either", "eleven", "else", "elsewhere", "empty", "enough", "etc", "even",
    "ever", "every", "everyone", "everything", "everywhere", "except", "few",
    "fifteen", "fifty", "fill", "find", "fire", "first", "five", "for",
    "former", "formerly", "forty", "found", "four", "from", "front", "full",
    "further", "get", "give", "go", "had", "has", "hasnt", "have", "he",
    "hence", "her", "here", "hereafter", "hereby", "herein", "hereupon",
    "hers", "herself", "him", "himself", "his", "how", "however", "hundred",
    "i", "ie", "if", "in", "inc", "indeed", "interest", "into", "is", "it",
    "its", "itself", "keep", "last", "latter", "latterly", "least", "less",
    "ltd", "made", "many", "may", "me", "meanwhile", "might", "mill", "mine",
    "more", "moreover", "most", "mostly", "move", "much", "must", "my",
    "myself", "name", "namely", "neither", "never", "nevertheless", "next",
    "nine", "no", "nobody", "none", "noone", "nor", "not", "nothing", "now",
    "nowhere", "of", "off", "often", "on", "once", "one", "only", "onto",
    "or", "other", "others", "otherwise", "our", "ours", "ourselves", "out",
    "over", "own", "part", "per", "perhaps", "please", "put", "rather", "re",
    "same", "see", "seem", "seemed", "seeming", "seems", "serious", "several",
    "she", "should", "show", "side", "since", "sincere", "six", "sixty", "so",
    "some", "somehow", "someone", "something", "sometime", "sometimes",
    "somewhere", "still", "such", "system", "take", "ten", "than", "that",
    "the", "their", "them", "themselves", "then", "thence", "there",
    "thereafter", "thereby", "therefore", "therein", "thereupon", "these",
    "they", "thick", "thin", "third", "this", "those", "though", "three",
    "through", "throughout", "thru", "thus", "to", "together", "too", "top",
    "toward", "towards", "twelve", "twenty", "two", "un", "under", "until",
    "up", "upon", "us", "very", "via", "was", "we", "well", "were", "what",
    "whatever", "when", "whence", "whenever", "where", "whereafter",
    "whereas", "whereby", "wherein", "whereupon", "wherever", "whether",
    "which", "while", "whither", "who", "whoever", "whole", "whom", "whose",
    "why", "will", "with", "within", "without", "would", "yet", "you", "your",
    "yours", "yourself", "yourselves",
))

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9\-]+")


def _tokens(text: str) -> list[str]:
    """Unigrams only. Bigrams were tried: almost every bigram is unique to one
    brief, so they dominate the L2 norm and push all cosines toward zero
    (0 recurrences at any sane threshold on the 305-brief replay)."""
    return [t for t in _TOKEN_RE.findall((text or "").lower()) if t not in _STOP and len(t) > 2]


def concept_text(concept: dict) -> str:
    """The fields that identify *which* concept this is (not how confident)."""
    parts = [
        concept.get("product_name") or "",
        concept.get("combination_insight") or "",
        concept.get("value_proposition") or "",
        concept.get("technical_approach") or "",
        concept.get("target_market") or "",
    ]
    return " ".join(p for p in parts if p)


# --- Tiny TF-IDF ------------------------------------------------------


def _tf_vector(text: str) -> Counter:
    c = Counter(_tokens(text))
    return Counter({k: 1.0 + math.log(v) for k, v in c.items()})


def _df(docs: Iterable[Counter]) -> Counter:
    df: Counter = Counter()
    for d in docs:
        df.update(d.keys())
    return df


def _tfidf(tf: Counter, df: Counter, n_docs: int) -> dict[str, float]:
    vec = {}
    for term, w in tf.items():
        idf = math.log((1.0 + n_docs) / (1.0 + df.get(term, 0))) + 1.0
        vec[term] = w * idf
    norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
    return {k: v / norm for k, v in vec.items()}


def _cosine(a: dict[str, float], b: dict[str, float]) -> float:
    if len(a) > len(b):
        a, b = b, a
    return sum(w * b.get(t, 0.0) for t, w in a.items())


def best_group_match(
    candidate_text: str, groups: list[list[str]]
) -> tuple[int | None, float]:
    """Average-linkage match: index of the group whose texts have the highest
    *mean* cosine with ``candidate_text``, and that mean.

    IDF is computed over every text in every group plus the candidate so a
    brand-new vocabulary term is weighted correctly. Average linkage (not
    max) is deliberate: max-over-members chained related-but-distinct
    concepts into hub clusters on replay (a 16-member "QRAM / kernel / data
    loader" blob), while the Dec 6 calibration was done with
    average-linkage clustering. Returns ``(None, 0.0)`` for no groups.
    """
    flat = [t for g in groups for t in g]
    if not flat:
        return None, 0.0
    tfs = [_tf_vector(t) for t in flat]
    cand_tf = _tf_vector(candidate_text)
    df = _df(tfs + [cand_tf])
    n = len(tfs) + 1
    cand = _tfidf(cand_tf, df, n)
    sims = [_cosine(cand, _tfidf(tf, df, n)) for tf in tfs]
    best_i, best = None, 0.0
    pos = 0
    for gi, g in enumerate(groups):
        if not g:
            continue
        mean = sum(sims[pos:pos + len(g)]) / len(g)
        pos += len(g)
        if mean > best:
            best_i, best = gi, mean
    return best_i, best


# --- Ledger IO --------------------------------------------------------


def empty_ledger(threshold: float = MATCH_THRESHOLD) -> dict:
    return {
        "version": LEDGER_VERSION,
        "threshold": threshold,
        "updated_at": None,
        "concepts": [],
    }


def ledger_path(briefs_dir: Path) -> Path:
    return briefs_dir / LEDGER_FILENAME


def load_ledger(briefs_dir: Path) -> dict:
    """Load the ledger; a missing or unreadable file is an empty ledger.

    Corruption is reported on stdout (same channel the synthesizer uses)
    rather than raised: the ledger is derivable from the brief files, so
    losing it costs a rebuild, not data.
    """
    p = ledger_path(briefs_dir)
    if not p.exists():
        return empty_ledger()
    try:
        data = json.loads(p.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[intel.ledger] unreadable ledger {p}: {exc} — starting empty (rebuild with rebuild_from_briefs)")
        return empty_ledger()
    if not isinstance(data, dict) or not isinstance(data.get("concepts"), list):
        print(f"[intel.ledger] malformed ledger {p} — starting empty")
        return empty_ledger()
    data.setdefault("threshold", MATCH_THRESHOLD)
    data.setdefault("version", LEDGER_VERSION)
    return data


def save_ledger(ledger: dict, briefs_dir: Path) -> Path:
    briefs_dir.mkdir(parents=True, exist_ok=True)
    ledger["updated_at"] = datetime.now(timezone.utc).isoformat()
    p = ledger_path(briefs_dir)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(ledger, indent=1, sort_keys=True))
    tmp.replace(p)
    return p


# --- Core: match + record --------------------------------------------


def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (name or "concept").lower()).strip("-")
    return s[:60] or "concept"


def _texts(entry: dict) -> list[str]:
    texts = entry.get("texts")
    if isinstance(texts, list) and texts:
        return [t for t in texts if isinstance(t, str)]
    legacy = entry.get("text")
    return [legacy] if isinstance(legacy, str) and legacy else []


def match(ledger: dict, concept: dict, threshold: float | None = None) -> tuple[dict | None, float]:
    """Return ``(ledger_concept, score)`` if ``concept`` restates a known one, else ``(None, score)``.

    Each delivery's identifying text is kept separately; the candidate's
    score against a concept is the mean cosine over that concept's texts
    (average linkage, see ``best_group_match``).
    """
    thr = ledger.get("threshold", MATCH_THRESHOLD) if threshold is None else threshold
    known = ledger.get("concepts", [])
    idx, score = best_group_match(concept_text(concept), [_texts(k) for k in known])
    if idx is not None and score >= thr:
        return known[idx], score
    return None, score


def record(
    ledger: dict,
    concept: dict,
    *,
    brief_file: str,
    seen_on: str,
    threshold: float | None = None,
) -> dict:
    """Record a delivered concept; mutate ``ledger`` in place.

    Returns a result dict::

        {"status": "new"|"recurrence", "concept_id": str, "score": float,
         "times_seen": int, "first_seen": str, "aliases": [...]}

    ``seen_on`` is an ISO date (YYYY-MM-DD). ``concept["entry_ids_combined"]``
    is unioned into the ledger entry so the evidence base of a recurring
    concept grows across deliveries.
    """
    hit, score = match(ledger, concept, threshold)
    name = (concept.get("product_name") or "Untitled Concept").strip()
    ids = sorted({int(e) for e in concept.get("entry_ids_combined", []) if str(e).lstrip("-").isdigit()})
    conf = concept.get("confidence")
    try:
        conf = float(conf) if conf is not None else None
    except (TypeError, ValueError):
        conf = None

    if hit is None:
        cid = _slug(name)
        taken = {k["id"] for k in ledger["concepts"]}
        base, n = cid, 2
        while cid in taken:
            cid = f"{base}-{n}"
            n += 1
        entry = {
            "id": cid,
            "canonical_name": name,
            "aliases": [],
            "first_seen": seen_on,
            "last_seen": seen_on,
            "times_seen": 1,
            "seen_on": [seen_on],
            "entry_ids": ids,
            "confidences": [conf] if conf is not None else [],
            "brief_files": [brief_file],
            "texts": [concept_text(concept)],
        }
        ledger["concepts"].append(entry)
        return {"status": "new", "concept_id": cid, "score": round(score, 3),
                "times_seen": 1, "first_seen": seen_on, "aliases": []}

    hit["times_seen"] = int(hit.get("times_seen", 1)) + 1
    hit["last_seen"] = max(hit.get("last_seen") or seen_on, seen_on)
    hit.setdefault("seen_on", []).append(seen_on)
    if name != hit.get("canonical_name") and name not in hit.setdefault("aliases", []):
        hit["aliases"].append(name)
    hit["entry_ids"] = sorted(set(hit.get("entry_ids", [])) | set(ids))
    if conf is not None:
        hit.setdefault("confidences", []).append(conf)
    hit.setdefault("brief_files", []).append(brief_file)
    hit.setdefault("texts", _texts(hit)).append(concept_text(concept))
    hit.pop("text", None)
    return {"status": "recurrence", "concept_id": hit["id"], "score": round(score, 3),
            "times_seen": hit["times_seen"], "first_seen": hit.get("first_seen"),
            "canonical_name": hit.get("canonical_name"),
            "aliases": [a for a in hit.get("aliases", []) if a != name]}


# --- Views -------------------------------------------------------------


def recurring(ledger: dict, min_times: int = 2) -> list[dict]:
    """Concepts seen ``min_times``+ times, most-seen first, most-recent first on ties."""
    out = [c for c in ledger.get("concepts", []) if int(c.get("times_seen", 1)) >= min_times]
    out.sort(key=lambda c: (-int(c.get("times_seen", 1)), -_ord(c.get("last_seen")), c.get("id", "")))
    return out


def _ord(d: str | None) -> int:
    try:
        return int((d or "0000-00-00").replace("-", "")[:8])
    except ValueError:
        return 0


def render_recurring_markdown(ledger: dict, min_times: int = 2) -> str:
    rows = recurring(ledger, min_times=min_times)
    lines = [
        "# Recurring intel signals",
        "",
        f"Concepts the synthesizer has re-derived independently {min_times}+ times "
        f"(ledger threshold {ledger.get('threshold', MATCH_THRESHOLD)}, "
        f"{len(ledger.get('concepts', []))} concepts total). A concept that keeps "
        "re-emerging from new evidence is a stronger signal than any single brief.",
        "",
        "| Times | First | Last | Concept | Also delivered as | Distinct citations |",
        "|---:|---|---|---|---|---:|",
    ]
    for c in rows:
        aliases = "; ".join(c.get("aliases", [])[:4]) or "—"
        lines.append(
            f"| {c.get('times_seen', 1)} | {c.get('first_seen', '')} | {c.get('last_seen', '')} "
            f"| {c.get('canonical_name', c.get('id'))} | {aliases} | {len(c.get('entry_ids', []))} |"
        )
    if not rows:
        lines.append("| — | | | (no recurring concepts yet) | | |")
    lines.append("")
    return "\n".join(lines)


def prompt_block(ledger: dict, top_n: int = 12, min_times: int = 2) -> str:
    """Context block for the synth prompt: known recurring concepts by id."""
    rows = recurring(ledger, min_times=min_times)[:top_n]
    if not rows:
        return "(none yet)"
    out = []
    for c in rows:
        out.append(
            f"- {c['id']}: {c.get('canonical_name')} — seen {c.get('times_seen')}x "
            f"({c.get('first_seen')} → {c.get('last_seen')})"
        )
    return "\n".join(out)


# --- Rebuild from brief files -----------------------------------------

_SECTION_RE = re.compile(r"^## (.+?)\n(.*?)(?=^## |\Z)", re.S | re.M)
_FILENAME_DATE_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})_")
_CONF_RE = re.compile(r"\*\*Confidence\*\*:\s*([\d.]+)")
_IDS_RE = re.compile(r"Entry IDs:\s*\[([^\]]*)\]")


def concept_from_brief(path: Path) -> dict | None:
    """Reconstruct a concept dict from a brief rendered by ``synthesizer._format_brief``."""
    try:
        text = path.read_text()
    except OSError:
        return None
    first = text.split("\n", 1)[0]
    if not first.startswith("# "):
        return None
    sections = {m.group(1).strip(): m.group(2).strip() for m in _SECTION_RE.finditer(text)}
    ids_m = _IDS_RE.search(text)
    ids = []
    if ids_m:
        ids = [int(t) for t in ids_m.group(1).split(",") if t.strip().lstrip("-").isdigit()]
    conf_m = _CONF_RE.search(text)
    return {
        "product_name": first[2:].strip(),
        "combination_insight": sections.get("Combination Insight", ""),
        "value_proposition": sections.get("Value Proposition", ""),
        "technical_approach": sections.get("Technical Approach", ""),
        "target_market": sections.get("Target Market", ""),
        "entry_ids_combined": ids,
        "confidence": float(conf_m.group(1)) if conf_m else None,
    }


def brief_date(path: Path) -> str:
    m = _FILENAME_DATE_RE.match(path.name)
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else "0000-00-00"


def rebuild_from_briefs(briefs_dir: Path, threshold: float = MATCH_THRESHOLD, write: bool = True) -> dict:
    """Replay every brief in ``briefs_dir`` (chronological) into a fresh ledger.

    Skips ``RECURRING_SIGNALS.md`` and any file without a ``# Title`` first
    line. Writes the ledger (and the recurring-signals render) unless
    ``write=False``.
    """
    ledger = empty_ledger(threshold)
    files = sorted(
        (p for p in briefs_dir.glob("*.md") if p.name != RECURRING_FILENAME),
        key=lambda p: p.name,
    )
    for p in files:
        c = concept_from_brief(p)
        if c is None:
            continue
        record(ledger, c, brief_file=p.name, seen_on=brief_date(p), threshold=threshold)
    if write:
        save_ledger(ledger, briefs_dir)
        (briefs_dir / RECURRING_FILENAME).write_text(render_recurring_markdown(ledger))
    return ledger


def recurrence_note(result: dict) -> str:
    """Markdown block appended to a brief when it restates a known concept."""
    if result.get("status") != "recurrence":
        return ""
    names = [result.get("canonical_name") or ""] + list(result.get("aliases") or [])
    names = [n for n in names if n]
    alias_txt = f" Earlier delivered as: {'; '.join(names[:4])}." if names else ""
    return (
        "\n## Recurrence\n"
        f"This concept has now been derived {result['times_seen']} times since "
        f"{result.get('first_seen')} (ledger id `{result['concept_id']}`, "
        f"match {result['score']:.2f}).{alias_txt} Repeated independent "
        "derivation from new evidence is the accumulation signal — see "
        f"`{RECURRING_FILENAME}`.\n"
    )
