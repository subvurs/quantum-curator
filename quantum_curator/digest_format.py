"""Structured daily-digest format: generation helpers and HTML rendering.

Until 2026-12-05 the Quantum Crier "Daily Summary" was two or three
paragraphs of LLM prose (~2,300 characters) that covered only the ten
highest-relevance posts, used marketing language ("stole the spotlight",
"breakthrough", "staggering"), and linked to nothing. It was hard to
scan and impossible to verify from the page itself.

The digest is now a plain-text document with a fixed shape that both
the LLM and this module understand::

    LEAD: one sentence naming the most consequential item and its evidence kind.
    • <post title> — <one plain sentence> {ref:<id8>}
    • ...
    WATCH: one sentence on what to verify or follow next.

``{ref:<id8>}`` is the first eight characters of the curated post id,
which is also the post's URL slug, so the renderer can link each bullet
to the post page. Refs the model did not receive are dropped at
generation time (never invented), and marketing words are removed.

The storage schema is unchanged: ``DailyDigest.summary`` holds the text.
Old prose digests still render (as paragraphs) via :func:`render_html`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

LEAD_PREFIX = "LEAD:"
WATCH_PREFIX = "WATCH:"
BULLET = "•"

REF_RE = re.compile(r"\{ref:([0-9a-fA-F]{8})\}")
_BULLET_LINE_RE = re.compile(r"^\s*(?:[•\-\*]|\d+[.)])\s+(.*)$")
# "Title — sentence" ; accept em dash, en dash, or " - " as the separator.
_TITLE_SPLIT_RE = re.compile(r"\s+[—–]\s+|\s+-\s+")

# Words that add heat, not information. Removed (not masked) so public
# prose reads cleanly. Phrases map to a neutral replacement or "".
MARKETING_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    ("stole the spotlight", "led the day"),
    ("steals the spotlight", "leads the day"),
    ("holy grail", "long-sought goal"),
    ("paradigm shift", "shift"),
    ("paradigm-shifting", ""),
    ("game-changing", ""),
    ("game changing", ""),
    ("revolutionary", ""),
    ("groundbreaking", ""),
    ("breakthrough", "result"),
    ("unprecedented", "first reported"),
    ("first-ever", "first"),
    ("staggering", ""),
    ("stunning", ""),
    ("blockbuster", ""),
    ("landmark", ""),
    ("world-first", "first"),
    ("industry-leading", ""),
    ("cutting-edge", ""),
    ("state-of-the-art", "current"),
)


@dataclass
class DigestItem:
    title: str
    text: str
    ref: str | None = None


@dataclass
class DigestDoc:
    lead: str = ""
    items: list[DigestItem] = field(default_factory=list)
    watch: str = ""


def scrub_marketing(text: str) -> str:
    """Remove or neutralise marketing words; collapse the whitespace left behind."""
    out = text
    for phrase, repl in MARKETING_REPLACEMENTS:
        out = re.sub(rf"\b{re.escape(phrase)}\b", repl, out, flags=re.IGNORECASE)
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r" ([,.;:])", r"\1", out)
    out = re.sub(r"\ba\s+(?=[aeiouAEIOU])", "an ", out)  # "a [removed] experiment" -> "an experiment"
    return out.strip()


def drop_unknown_refs(text: str, valid_refs: set[str]) -> str:
    """Remove ``{ref:...}`` tokens whose id was not offered to the model."""
    def _sub(m: re.Match) -> str:
        return m.group(0) if m.group(1).lower() in valid_refs else ""
    out = REF_RE.sub(_sub, text)
    return re.sub(r"[ \t]{2,}", " ", out).strip()


def parse(summary: str) -> DigestDoc | None:
    """Parse the structured format. Returns None for legacy prose digests."""
    if not summary:
        return None
    doc = DigestDoc()
    for raw in summary.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.upper().startswith(LEAD_PREFIX):
            doc.lead = line[len(LEAD_PREFIX):].strip()
            continue
        if line.upper().startswith(WATCH_PREFIX):
            doc.watch = line[len(WATCH_PREFIX):].strip()
            continue
        m = _BULLET_LINE_RE.match(line)
        if not m:
            continue
        body = m.group(1).strip()
        ref_m = REF_RE.search(body)
        ref = ref_m.group(1).lower() if ref_m else None
        body = REF_RE.sub("", body).strip()
        parts = _TITLE_SPLIT_RE.split(body, maxsplit=1)
        if len(parts) == 2:
            title, text = parts[0].strip(), parts[1].strip()
        else:
            title, text = "", body
        doc.items.append(DigestItem(title=title, text=text, ref=ref))
    if not doc.items:
        return None
    return doc


def _escape(s: str) -> str:
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
             .replace('"', "&quot;"))


def _legacy_paragraphs(text: str) -> str:
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"(?<!\w)\*(.+?)\*(?!\w)", r"\1", text)
    text = re.sub(r"^#{1,6}\s+", "", text, flags=re.MULTILINE)
    paragraphs = [p.strip() for p in text.strip().split("\n\n") if p.strip()]
    return "\n".join(f"<p>{_escape(p)}</p>" for p in paragraphs) if paragraphs else ""


def render_html(summary: str, post_url_for: Callable[[str], str | None] | None = None) -> str:
    """Render a digest as HTML: structured list when parseable, paragraphs otherwise.

    ``post_url_for(ref)`` returns a URL for a post slug or None when the
    post is not part of the site (unpublished / outside the build).
    """
    doc = parse(summary)
    if doc is None:
        return _legacy_paragraphs(summary or "")
    out: list[str] = []
    if doc.lead:
        out.append(f'<p class="digest-lead">{_escape(doc.lead)}</p>')
    out.append('<ul class="digest-items">')
    for it in doc.items:
        url = post_url_for(it.ref) if (post_url_for and it.ref) else None
        if it.title and url:
            title_html = f'<a href="{_escape(url)}">{_escape(it.title)}</a>'
        elif it.title:
            title_html = f"<strong>{_escape(it.title)}</strong>"
        else:
            title_html = ""
        sep = " — " if (title_html and it.text) else ""
        out.append(f"<li>{title_html}{_escape(sep)}{_escape(it.text)}</li>")
    out.append("</ul>")
    if doc.watch:
        out.append(f'<p class="digest-watch"><strong>Watch:</strong> {_escape(doc.watch)}</p>')
    return "\n".join(out)


def render_text(summary: str) -> str:
    """Plain-text form with refs removed (email / fallback surfaces)."""
    doc = parse(summary)
    if doc is None:
        return summary or ""
    lines = []
    if doc.lead:
        lines.append(doc.lead)
    for it in doc.items:
        head = f"{it.title} — " if it.title else ""
        lines.append(f"{BULLET} {head}{it.text}")
    if doc.watch:
        lines.append(f"Watch: {doc.watch}")
    return "\n".join(lines)
