"""Monthly archive throughline reader (K11, outside the daily pipeline).

What this is
------------
A scheduled, LLM-backed reading of the *whole* recent curated archive —
not today's twenty posts against a frozen inventory — that looks for
cross-source throughlines: the same need or mechanism appearing in ≥3
items from ≥2 independent sources, solution–problem pairs nobody has
connected, underused resources, and anomalies. It is the automated,
smaller version of the Dec 6 2026 nine-agent review
(`subvurs/commercialization/ARCHIVE_THROUGHLINES_20261206.md`), which the
daily synthesizer cannot do by construction (its history side is the
frozen 1,216-entry 2025 inventory).

Shape of a run (``run_throughlines``)
-------------------------------------
1. Select published ``curated_posts`` in the window (default last 35 days).
2. Group by primary topic, chunk to ``max_items_per_chunk`` (default 150,
   ≈ 12–15k prompt tokens: sized for the K11 local model's prefill, not
   for a cloud context window).
3. One LLM "read" per chunk with the reader brief → markdown report.
4. One LLM "synthesis" over all chunk reports + the previous month's
   synthesis + the concept ledger's recurring-signals table → markdown.
   Feeding the previous synthesis back in is what makes months
   accumulate instead of restarting.
5. Write ``<out_dir>/<run-date>/{items.jsonl, reads/*.md, SYNTHESIS.md,
   MANIFEST.json}`` and refresh ``<out_dir>/LATEST.md``; optionally email
   the synthesis.

Honesty notes
-------------
* Under ``LLM_BACKEND=router`` (the K11 default) the reader is the local
  gpt-oss model with the router's capped cloud escalation. It is weaker
  than the Claude agents that produced the Dec 6 review. Every output is
  a *lead list*: items are cited by 8-char id so a human can resolve and
  read them; the MANIFEST records which backend ran.
* A failed chunk read is recorded in its report file and in the manifest
  and the run continues; synthesis needs at least one successful read.
  Nothing is retried silently.
* Evidence tags (``evidence_class``) come from the Curator's classifier and
  are known to be unreliable (Dec 6 review §5.3); the prompt says so.
"""

from __future__ import annotations

import json
import smtplib
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import Any, Callable

from .. import db
from ..config import get_settings
from ..llm_client import llm_complete
from . import concept_ledger

DEFAULT_DAYS = 35
DEFAULT_MAX_ITEMS_PER_CHUNK = 150
SUMMARY_CHARS = 320
READ_MAX_TOKENS = 4096
SYNTH_MAX_TOKENS = 6000
PREVIOUS_SYNTHESIS_CHARS = 12000
TOPIC_ORDER = [
    "hardware", "error_correction", "algorithms", "simulation", "machine_learning",
    "sensing", "cryptography", "networking", "policy", "industry", "research", "general",
]

LLMFn = Callable[..., str]


# --- Prompts ------------------------------------------------------------

READ_SYSTEM = (
    "You read slices of a curated quantum-technology archive (arXiv, trade press, "
    "vendor blogs, journals) and find THROUGHLINES: the same underlying need or "
    "mechanism appearing in several items from independent sources, often under "
    "different vocabulary; solution-problem pairs where one item removes a "
    "bottleneck another item states; underused resources; anomalies. You are "
    "not matching items to any company's products. You cite item ids for every "
    "claim, weigh hardware-demonstrated evidence above simulation above theory, "
    "use no marketing language, and label speculation as speculation. If a "
    "slice yields few genuine throughlines, you say so rather than padding."
)

READ_PROMPT = """\
# Archive slice: {label} — {n} items, {date_from} to {date_to}

Each item: [id] date | source | ev=<evidence tag: hardware|theory|noisy_sim|noiseless_sim|classical_sim|unknown> | topics
  Title
  Summary (truncated)
The ev= tag is machine-assigned and sometimes wrong; judge evidence from the text when they disagree.

{items}

# Task
Read every item above. Then write Markdown with exactly these sections:

### Throughlines (3-8)
For each: **Name** — the pattern in one sentence; supporting item ids with date and source (at least 3 items from at least 2 different sources); why it looks unnoticed; viability (evidence class, maturity, what is missing); who would plausibly pay and for what; what would falsify it.
### Solution-problem pairs (0-5)
Problem item(s) -> solution item(s), with ids. One paragraph each.
### Underused resources (0-5)
Datasets, open tools, access programs, standards, funding vehicles that appear once or twice and apply far more widely.
### Anomalies worth flagging (0-5)
Contradictions between items, retractions, suspiciously strong claims, press outrunning evidence.
### Items to read in full (up to 10 ids)

Rules: cite ids for every claim; at most 1500 words; no marketing language; say explicitly if the slice is thin.
"""

SYNTH_SYSTEM = (
    "You synthesise several slice reports of a curated quantum-technology archive "
    "into one cross-slice reading. A throughline is kept only if it appears in at "
    "least two slice reports, or in one report with at least three independent "
    "sources and hardware-class evidence. You preserve item ids, weigh hardware "
    "evidence above simulation above theory, use no marketing language, label "
    "speculation, and you explicitly compare against the previous month's "
    "synthesis so that findings accumulate: say what is new, what strengthened, "
    "what weakened or was contradicted."
)

SYNTH_PROMPT = """\
# Window: {date_from} to {date_to} ({n_items} items in {n_chunks} slices)

## Slice reports
{reports}

## Previous synthesis (for accumulation; may be empty)
{previous}

## Recurring concepts from the daily synthesizer's concept ledger (may be empty)
{recurring}

# Task
Write Markdown with exactly these sections:

## Verdict
Three to six sentences: is there signal this month, and where.
## Throughlines, ranked
For each kept throughline: **Name**; the pattern; which slices saw it; supporting ids (date, source); evidence class; why unnoticed; who would pay; falsifier. Mark each as NEW, STRENGTHENED, UNCHANGED, or WEAKENED relative to the previous synthesis (NEW if there was no previous synthesis).
## Solution-problem pairs
## Underused resources
## Anomalies
## Dropped or contradicted since last month
Throughlines from the previous synthesis that this month's slices contradict or no longer support, with the contradicting ids.
## Pipeline observations
Mis-tagged evidence, feed noise, duplicated press, anything the Curator should fix.
## Items to read in full (up to 15 ids)

Rules: cite ids for every claim; at most 2500 words; no marketing language; no invented numbers.
"""


# --- Data selection -----------------------------------------------------


def select_items(since: datetime, until: datetime) -> list[dict]:
    """Published curated_posts with ``published_at`` in [since, until)."""
    conn = db.get_connection()
    try:
        rows = conn.execute(
            """
            SELECT id, title, original_url, summary, source_name, published_at,
                   curated_at, topics, subvurs_impact_report
              FROM curated_posts
             WHERE status = 'published'
               AND published_at >= ? AND published_at < ?
             ORDER BY published_at
            """,
            (since.isoformat(), until.isoformat()),
        ).fetchall()
    finally:
        conn.close()
    out: list[dict] = []
    for r in rows:
        d = {k: r[k] for k in r.keys()}
        try:
            rep = json.loads(d.pop("subvurs_impact_report") or "{}")
        except (json.JSONDecodeError, TypeError):
            rep = {}
        d["evidence_class"] = rep.get("evidence_class") or "unknown"
        d["topics_list"] = _topics(d.get("topics"))
        out.append(d)
    return out


def _topics(raw: Any) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, list):
        return [str(t) for t in raw if t]
    try:
        v = json.loads(raw) if str(raw).strip().startswith("[") else [x.strip() for x in str(raw).split(",")]
    except (json.JSONDecodeError, TypeError):
        return [str(raw)]
    return [str(t) for t in v if t]


def primary_topic(item: dict) -> str:
    ts = item.get("topics_list") or _topics(item.get("topics"))
    return ts[0] if ts else "general"


def format_item(item: dict) -> str:
    sm = " ".join((item.get("summary") or "").split())[:SUMMARY_CHARS]
    return (
        f"[{(item.get('id') or '')[:8]}] {(item.get('published_at') or '')[:10]} | "
        f"{item.get('source_name') or '?'} | ev={item.get('evidence_class') or 'unknown'} | "
        f"{','.join(item.get('topics_list') or _topics(item.get('topics')))}\n"
        f"  {item.get('title') or ''}\n  {sm}\n"
    )


@dataclass
class Chunk:
    label: str
    items: list[dict] = field(default_factory=list)

    @property
    def date_from(self) -> str:
        return (self.items[0].get("published_at") or "")[:10] if self.items else ""

    @property
    def date_to(self) -> str:
        return (self.items[-1].get("published_at") or "")[:10] if self.items else ""


def make_chunks(items: list[dict], max_items_per_chunk: int = DEFAULT_MAX_ITEMS_PER_CHUNK) -> list[Chunk]:
    """Group by primary topic (stable order), split each topic into ≤N-item chunks.

    Small topics (fewer than a quarter of a chunk) are merged into one
    "mixed" chunk so a 7-item topic does not cost a whole LLM call.
    """
    by_topic: dict[str, list[dict]] = {}
    for it in items:
        by_topic.setdefault(primary_topic(it), []).append(it)
    order = [t for t in TOPIC_ORDER if t in by_topic] + sorted(t for t in by_topic if t not in TOPIC_ORDER)
    chunks: list[Chunk] = []
    mixed: list[dict] = []
    small_cut = max(1, max_items_per_chunk // 4)
    for t in order:
        rows = sorted(by_topic[t], key=lambda r: r.get("published_at") or "")
        if len(rows) < small_cut:
            mixed.extend(rows)
            continue
        for i in range(0, len(rows), max_items_per_chunk):
            part = rows[i:i + max_items_per_chunk]
            n = i // max_items_per_chunk + 1
            chunks.append(Chunk(label=f"{t}_{n}" if len(rows) > max_items_per_chunk else t, items=part))
    if mixed:
        mixed.sort(key=lambda r: r.get("published_at") or "")
        for i in range(0, len(mixed), max_items_per_chunk):
            part = mixed[i:i + max_items_per_chunk]
            n = i // max_items_per_chunk + 1
            chunks.append(Chunk(label=f"mixed_{n}" if len(mixed) > max_items_per_chunk else "mixed", items=part))
    return chunks


# --- LLM steps ----------------------------------------------------------


def build_read_prompt(chunk: Chunk) -> str:
    return READ_PROMPT.format(
        label=chunk.label, n=len(chunk.items), date_from=chunk.date_from, date_to=chunk.date_to,
        items="".join(format_item(it) for it in chunk.items),
    )


def read_chunk(chunk: Chunk, *, settings: Any, llm: LLMFn = llm_complete) -> str:
    """One reader call. Raises on LLM failure (caller records it)."""
    return llm(
        system=READ_SYSTEM,
        user=build_read_prompt(chunk),
        model=getattr(settings, "claude_model", "claude-sonnet-4-5"),
        max_tokens=READ_MAX_TOKENS,
        temperature=0.3,
        allow_escalation=True,
        settings=settings,
    )


def build_synthesis_prompt(
    reports: list[tuple[str, str]], *, previous: str | None, recurring: str | None,
    date_from: str, date_to: str, n_items: int,
) -> str:
    rep_text = "\n\n".join(f"### Slice `{label}`\n{text}" for label, text in reports)
    prev = (previous or "").strip()
    if len(prev) > PREVIOUS_SYNTHESIS_CHARS:
        prev = prev[:PREVIOUS_SYNTHESIS_CHARS] + "\n[... previous synthesis truncated ...]"
    return SYNTH_PROMPT.format(
        date_from=date_from, date_to=date_to, n_items=n_items, n_chunks=len(reports),
        reports=rep_text, previous=prev or "(none — first run)",
        recurring=(recurring or "").strip() or "(none)",
    )


def synthesize(
    reports: list[tuple[str, str]], *, previous: str | None, recurring: str | None,
    date_from: str, date_to: str, n_items: int, settings: Any, llm: LLMFn = llm_complete,
) -> str:
    return llm(
        system=SYNTH_SYSTEM,
        user=build_synthesis_prompt(
            reports, previous=previous, recurring=recurring,
            date_from=date_from, date_to=date_to, n_items=n_items,
        ),
        model=getattr(settings, "claude_model", "claude-sonnet-4-5"),
        max_tokens=SYNTH_MAX_TOKENS,
        temperature=0.3,
        allow_escalation=True,
        settings=settings,
    )


# --- Run ----------------------------------------------------------------


@dataclass
class ThroughlinesResult:
    run_dir: Path | None
    synthesis_path: Path | None
    read_paths: list[Path]
    n_items: int
    n_chunks: int
    failed: list[str]
    emailed: bool
    dry_run: bool
    elapsed_sec: float


def previous_synthesis(out_dir: Path, exclude: Path | None = None) -> str | None:
    """Most recent prior run's SYNTHESIS.md, if any."""
    if not out_dir.exists():
        return None
    runs = sorted(
        (p for p in out_dir.iterdir() if p.is_dir() and (p / "SYNTHESIS.md").exists() and p != exclude),
        key=lambda p: p.name,
    )
    if not runs:
        return None
    try:
        return (runs[-1] / "SYNTHESIS.md").read_text()
    except OSError:
        return None


def run_throughlines(
    *,
    days: int = DEFAULT_DAYS,
    out_dir: Path | None = None,
    max_items_per_chunk: int = DEFAULT_MAX_ITEMS_PER_CHUNK,
    email: bool = False,
    dry_run: bool = False,
    limit: int | None = None,
    llm: LLMFn | None = None,
    now: datetime | None = None,
) -> ThroughlinesResult:
    t0 = time.monotonic()
    settings = get_settings()
    llm = llm or llm_complete
    now = now or datetime.now(timezone.utc)
    until = now
    since = now - timedelta(days=days)
    out_dir = out_dir or (settings.data_dir / "throughlines")

    items = select_items(since, until)
    if limit:
        items = items[:limit]
    chunks = make_chunks(items, max_items_per_chunk=max_items_per_chunk)
    date_from = (items[0].get("published_at") or "")[:10] if items else since.date().isoformat()
    date_to = (items[-1].get("published_at") or "")[:10] if items else until.date().isoformat()

    if dry_run:
        print(f"[throughlines] dry-run: {len(items)} items → {len(chunks)} chunks: "
              + ", ".join(f"{c.label}({len(c.items)})" for c in chunks))
        return ThroughlinesResult(None, None, [], len(items), len(chunks), [], False, True, time.monotonic() - t0)

    if not items:
        print(f"[throughlines] no published items in the last {days} days — nothing to read")
        return ThroughlinesResult(None, None, [], 0, 0, [], False, False, time.monotonic() - t0)

    if not settings.llm_available:
        raise RuntimeError("throughlines needs an LLM backend (anthropic key or LLM_BACKEND=router)")

    run_dir = out_dir / now.strftime("%Y-%m-%d")
    reads_dir = run_dir / "reads"
    reads_dir.mkdir(parents=True, exist_ok=True)
    with (run_dir / "items.jsonl").open("w") as fh:
        for it in items:
            fh.write(json.dumps({k: it.get(k) for k in (
                "id", "title", "original_url", "source_name", "published_at", "evidence_class", "topics_list")}) + "\n")

    reports: list[tuple[str, str]] = []
    read_paths: list[Path] = []
    failed: list[str] = []
    timings: dict[str, float] = {}
    for chunk in chunks:
        tc = time.monotonic()
        path = reads_dir / f"{chunk.label}.md"
        try:
            text = read_chunk(chunk, settings=settings, llm=llm)
            if not text or not text.strip():
                raise RuntimeError("empty reply")
            reports.append((chunk.label, text))
            path.write_text(f"# Slice `{chunk.label}` — {len(chunk.items)} items, "
                            f"{chunk.date_from} to {chunk.date_to}\n\n{text}\n")
            print(f"[throughlines] read {chunk.label}: {len(chunk.items)} items in {time.monotonic() - tc:.0f}s")
        except Exception as exc:  # noqa: BLE001 — recorded, never hidden; run continues
            failed.append(chunk.label)
            path.write_text(f"# Slice `{chunk.label}` — READ FAILED\n\n{type(exc).__name__}: {exc}\n")
            print(f"[throughlines] read {chunk.label} FAILED: {exc}")
        read_paths.append(path)
        timings[chunk.label] = round(time.monotonic() - tc, 1)

    synthesis_path: Path | None = None
    if reports:
        prev = previous_synthesis(out_dir, exclude=run_dir)
        ledger = concept_ledger.load_ledger(settings.data_dir / "intel_briefs")
        recurring_md = concept_ledger.render_recurring_markdown(ledger) if ledger.get("concepts") else None
        ts = time.monotonic()
        try:
            synth = synthesize(
                reports, previous=prev, recurring=recurring_md,
                date_from=date_from, date_to=date_to, n_items=len(items), settings=settings, llm=llm,
            )
            header = (
                f"# Archive throughlines — {date_from} to {date_to}\n\n"
                f"*{len(items)} items, {len(reports)} of {len(chunks)} slices read"
                + (f" (FAILED: {', '.join(failed)})" if failed else "")
                + f"; backend `{getattr(settings, 'llm_backend', 'anthropic')}`; generated "
                f"{now.strftime('%Y-%m-%d %H:%M UTC')}. Leads, not findings — resolve ids against "
                "curated_posts and read the items before acting.*\n\n"
            )
            synthesis_path = run_dir / "SYNTHESIS.md"
            synthesis_path.write_text(header + synth.strip() + "\n")
            (out_dir / "LATEST.md").write_text(synthesis_path.read_text())
            print(f"[throughlines] synthesis written in {time.monotonic() - ts:.0f}s → {synthesis_path}")
        except Exception as exc:  # noqa: BLE001 — recorded in manifest; exit code reflects it
            failed.append("SYNTHESIS")
            (run_dir / "SYNTHESIS_FAILED.md").write_text(f"{type(exc).__name__}: {exc}\n")
            print(f"[throughlines] synthesis FAILED: {exc}")
    else:
        failed.append("SYNTHESIS(no successful reads)")
        print("[throughlines] no successful chunk reads — synthesis skipped")

    emailed = False
    if email and synthesis_path is not None:
        emailed = send_markdown_email(
            subject=f"Archive throughlines — {date_from} to {date_to} ({len(items)} items)",
            markdown=synthesis_path.read_text(), settings=settings,
        )

    elapsed = time.monotonic() - t0
    manifest = {
        "generated_at": now.isoformat(), "window_days": days, "since": since.isoformat(), "until": until.isoformat(),
        "date_from": date_from, "date_to": date_to, "n_items": len(items), "n_chunks": len(chunks),
        "chunks": {c.label: len(c.items) for c in chunks}, "failed": failed, "read_seconds": timings,
        "llm_backend": getattr(settings, "llm_backend", "anthropic"),
        "model_hint": getattr(settings, "claude_model", None) if getattr(settings, "llm_backend", "") != "router" else "router-owned",
        "previous_synthesis_used": bool(reports and previous_synthesis(out_dir, exclude=run_dir)),
        "emailed": emailed, "elapsed_seconds": round(elapsed, 1),
    }
    (run_dir / "MANIFEST.json").write_text(json.dumps(manifest, indent=1))
    return ThroughlinesResult(run_dir, synthesis_path, read_paths, len(items), len(chunks), failed, emailed, False, elapsed)


# --- Email --------------------------------------------------------------

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465
SMTP_TIMEOUT_SEC = 60


def build_email_message(*, subject: str, markdown: str, sender: str, recipient: str) -> MIMEMultipart:
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = recipient
    msg.attach(MIMEText(markdown, "plain", "utf-8"))
    esc = markdown.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    msg.attach(MIMEText(
        '<html><body style="background:#0f172a;color:#e2e8f0;font-family:-apple-system,Segoe UI,Roboto,sans-serif;padding:20px">'
        f'<pre style="white-space:pre-wrap;font-family:inherit;font-size:14px;max-width:820px;margin:0 auto">{esc}</pre>'
        "</body></html>", "html", "utf-8"))
    return msg


def send_markdown_email(*, subject: str, markdown: str, settings: Any, recipient: str | None = None) -> bool:
    if not getattr(settings, "has_email", False):
        print("[throughlines] smtp_email / smtp_app_password not configured — not emailing")
        return False
    msg = build_email_message(subject=subject, markdown=markdown, sender=settings.smtp_email,
                              recipient=recipient or settings.smtp_email)
    try:
        with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=SMTP_TIMEOUT_SEC) as server:
            server.sock.settimeout(SMTP_TIMEOUT_SEC)
            server.login(settings.smtp_email, settings.smtp_app_password)
            server.send_message(msg)
        return True
    except Exception as exc:  # noqa: BLE001 — surface, don't crash the monthly unit
        print(f"[throughlines] email send failed: {exc}")
        return False
