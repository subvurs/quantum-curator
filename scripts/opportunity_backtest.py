#!/usr/bin/env python3
"""Run the pre-registered opportunity-gate backtest over a JSON corpus.

Corpus: either a signed Curator manifest (``{"articles": [...]}`` with
``post_id/title/summary/source/published_at/relevance_score``) or a raw
``raw_articles`` dump (list of rows with ``id/title/summary/source_name/
published_at/relevance_score``). Writes ``<out>.json`` (full report, every
fire with ``verdict: null``) and ``<out>.md`` (review sheet with a blank
Verdict column for the human judge).

    python scripts/opportunity_backtest.py corpus.json --out results/opportunity_backtest_A

No LLM, no network, no database writes.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from quantum_curator.intel.opportunity_gate import article_from_row, run_backtest  # noqa: E402


def load_corpus(path: Path) -> list:
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = data["articles"] if isinstance(data, dict) else data
    arts = [a for a in (article_from_row(r) for r in rows) if a is not None]
    return arts


def review_sheet(report: dict, corpus_label: str, provisional: dict | None = None) -> str:
    p = report["primary"]
    lines = [
        f"# Opportunity gate backtest — {corpus_label}",
        "",
        f"Pre-registration {report['preregistration_version']}. {report['n_articles']} articles over "
        f"{report['span_days']} days ({report['weeks']} weeks).",
        "",
        f"* GAP fires: {p['gap_fires']} (suppressed by supply: {p['gap_suppressed_by_supply']})",
        f"* COLLISION fires: {p['collision_fires']} (echoes within dedup window: {p['collision_echoes']}; "
        f"echo-hinted: {sum(1 for f in report['fires'] if f['evidence'].get('echo_hint'))})",
        f"* CONVERGENCE fires (v0.1): {p.get('convergence_fires', 0)} (echoes: {p.get('convergence_echoes', 0)}) "
        f"→ own band 3–25: **{p.get('convergence_band_3_25', 'n/a')}**",
        f"* total: {p['total_fires']} = {p['fires_per_week']} / week → acceptance band 5–40: **{p['acceptance_band_5_40']}**",
        "",
        "Verdict column is for the human judge: OPPORTUNITY / KNOWN / NOISE, judged as",
        '"would I have wanted this flagged that week", not "did it pan out".',
        "",
        "Echo hint (information only, not a filter): the pair shares ≥ 3 concept terms or its",
        "overall cosine ≥ 0.35 — on Corpus A that marked one story told twice (paper + its",
        "write-up, vendor blog + press release). Judge those too; they are listed last.",
        "",
        "| # | Fired | Trigger | Echo hint | Articles (date · source · kind · title) | Evidence | Claude (provisional) | Verdict |",
        "|---|---|---|---|---|---|---|---|",
    ]
    ordered = sorted(report["fires"], key=lambda f: (bool(f["evidence"].get("echo_hint")), f["fired_at"]))
    for i, f in enumerate(ordered, 1):
        hint = "echo?" if f["evidence"].get("echo_hint") else ""
        if f["trigger"] == "CONVERGENCE" and f["evidence"].get("term") in ("slurm", "hres", "qdmi", "qrmi"):
            hint = "CALIBRATION"  # pre-registration §10: the case that motivated the trigger is excluded from precision
        arts = "<br>".join(
            f"{a['published_at']} · {a['source']} · {a['kind']} · {a['title'][:110]}"
            + (f" · _gap: \"{a['gap_phrase']}\"_" if a.get("gap_phrase") else "")
            + (f" · _orgs: {', '.join(a['organisations'])}_" if a.get("organisations") else "")
            for a in f["articles"]
        )
        ev = f["evidence"]
        if f["trigger"] == "GAP":
            evs = f"cosine {ev['cosine']}; shared: {', '.join(ev['shared_terms'][:6])}"
        elif f["trigger"] == "CONVERGENCE":
            evs = f"term **{ev['term']}** named by {ev['n_organisations']} organisations: {', '.join(ev['organisations'])}"
        else:
            rp = ev["rare_pairs"][0]
            evs = f"rare pair {rp['terms'][0]} + {rp['terms'][1]} (baseline {rp['baseline_docs_180d']} docs/180 d); pair cosine {ev.get('pair_cosine', '?')}; shared: {', '.join(ev['shared_terms'][:6])}"
        prov = (provisional or {}).get(f["key"])
        ptxt = f"{prov['read']} — {prov['why']}" if prov else ""
        lines.append(f"| {i} | {f['fired_at']} | {f['trigger']} | {hint} | {arts} | {evs} | {ptxt} |  |")
    lines += ["", "## Weekly fire counts", "", "| week | fires |", "|---|---|"]
    lines += [f"| {w} | {c} |" for w, c in report["weekly"].items()]
    lines += ["", "## Sensitivity sweep (reported, never chosen from)", "", "| trigger | params | fires | suppressed/echoes |", "|---|---|---|---|"]
    for s in report["sweep"]:
        params = ", ".join(f"{k}={v}" for k, v in s.items() if k not in ("trigger", "fires", "suppressed", "echoes"))
        lines.append(f"| {s['trigger']} | {params} | {s['fires']} | {s.get('suppressed', s.get('echoes'))} |")
    if report["gap_suppressions"]:
        lines += ["", f"## GAP suppressions ({len(report['gap_suppressions'])}) — need stated, supply present", ""]
        for s in report["gap_suppressions"][:40]:
            lines.append("* " + " ⟷ ".join(f"{a['published_at']} {a['source']}: {a['title'][:80]}" for a in s["articles"]))
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("corpus", type=Path)
    ap.add_argument("--out", type=Path, required=True, help="Output path stem (writes .json and .md)")
    ap.add_argument("--label", default=None)
    ap.add_argument("--provisional", type=Path, default=None, help="JSON {fire key: {read, why}} merged into a 'Claude (provisional)' column; never a filter")
    args = ap.parse_args()
    arts = load_corpus(args.corpus)
    report = run_backtest(arts)
    report["corpus"] = str(args.corpus)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    Path(str(args.out) + ".json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    provisional = json.loads(args.provisional.read_text(encoding="utf-8")) if args.provisional else None
    Path(str(args.out) + ".md").write_text(review_sheet(report, args.label or args.corpus.name, provisional), encoding="utf-8")
    p = report["primary"]
    print(
        f"{len(arts)} articles, {report['weeks']} weeks: GAP {p['gap_fires']} (+{p['gap_suppressed_by_supply']} suppressed), "
        f"COLLISION {p['collision_fires']} (+{p['collision_echoes']} echoes), CONVERGENCE {p['convergence_fires']} "
        f"(+{p['convergence_echoes']} echoes, band {p['convergence_band_3_25']}), total {p['total_fires']} = {p['fires_per_week']}/wk -> {p['acceptance_band_5_40']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
