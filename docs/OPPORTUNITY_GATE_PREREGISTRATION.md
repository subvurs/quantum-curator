# Opportunity gate — pre-registration (v0, 2026-12-28)

**Status:** pre-registered, not wired. Nothing in this document reaches the
daily email until the backtest below has been run, every fire has a human
verdict, and the precision gate in §7 is met. Written before any detector
was executed on the archive; the thresholds in §4–§5 were fixed here first.

## 1. What this is for

Mark receives intel briefs daily. He wants a separate, rare, emphatic
"MUST REVIEW" line for items the Curator can see because it reads 27
sources across communities that do not read each other — simple
opportunities others are not seeing. The gate's job is to force the look,
not to be right about the business.

## 2. What it is not

- Not an LLM judgement. An LLM asked "is this a major opportunity?" says
  yes; the Dec 6, 2026 archive pass nominated four throughlines and the
  adversarial review killed all four as standalone businesses
  (`commercialization/ARCHIVE_THROUGHLINES_20261206_ADVERSARIAL.md`). The
  LLM writes the explanation *after* a deterministic trigger fires; it
  never causes the fire.
- Not a "low coverage" detector. Measured 2026-12-28 on the live manifest
  (articles since Nov 15): of 126 trade-press items with relevance ≥ 0.9,
  102 were echoed by no other source within 7 days; of 82 research items
  at relevance 1.0, 80 had no press echo. Unseen is the baseline state of
  this corpus, so it cannot be the trigger.
- Not a replacement for subvurs_impact scoring or the concept ledger. It
  reads asymmetries those do not: a stated need with no supply, and a
  rare concept pair appearing across communities.

## 3. Corpus and vocabulary (shared by both triggers)

- Unit: one `raw_articles` row (title + summary). Tokeniser and TF-IDF:
  `quantum_curator.intel.concept_ledger._tokens`, `_tf_vector`, `_tfidf`,
  `_cosine` — the ledger's, unchanged, so calibration is inherited.
- IDF is computed over the whole corpus being scanned. This is a declared
  simplification: it leaks only term *weights* from the future, never
  events. The collision baseline (§5) is strictly trailing.
- Source kinds (pre-registered map, `opportunity_gate.source_kind`):
  `research` — names starting "arXiv", "IACR", "PRX", "Quantum journal",
  "Nature", "Physical Review", "Science"; `policy` — "NIST", "NSA",
  "CISA", "ETSI", "NCSC", "BSI", "ENISA", "White House", "ONCD";
  `vendor` — names ending "Blog" or "Newsroom", or containing "IonQ",
  "AWS", "Microsoft", "Google", "IBM", "Infleqtion", "Quantinuum"; `press`
  — everything else (Quantum Computing Report, The Quantum Insider,
  Phys.org, Physics World, Inside Quantum Technology, Ars Technica, MIT
  Technology Review, Science Daily, New Scientist …). A source not in the
  manifest roster of 2026-12-28 is classified by the same rules.

## 4. Trigger 1 — stated gap with no supply (`GAP`)

The shape Qwashed came from: several independent voices say a thing does
not exist, and nobody is shipping it.

- **Gap statement:** title+summary matches any `GAP_PATTERNS` regex
  (`no (existing|standard|commercial|practical|publicly available)? tool|
  framework|standard|benchmark|method|metric|way|means|mechanism|
  solution|evaluation framework|test range|dataset`; `lack(s|ing)? of`;
  `absence of`; `there is no`; `does not (yet )?exist`; `remains an open
  (problem|question)`; `unmet need`; `struggl(e|es|ing) to`; `gap (in|
  between)`; `not yet (available|possible|standardi[sz]ed)`; `no
  (standardi[sz]ed|agreed|accepted)`). The matched phrase is recorded.
- **Independent confirmation:** a second gap statement from a *different
  source*, published within **30 days** of the first, whose TF-IDF cosine
  with the first is **≥ 0.35** (ledger `MATCH_THRESHOLD`).
- **Supply check:** any article within ±30 days of the first whose text
  matches `SUPPLY_PATTERNS` (`launch(es|ed)`, `announc(es|ed)`,
  `releas(es|ed)`, `introduc(es|ed)`, `unveil(s|ed)`, `now available`,
  `general availability`, `ships`, `rolls out`, `commercially available`,
  `open-sourc(es|ed)`) and has cosine ≥ 0.35 with the first gap statement
  **suppresses** the fire. Suppressions are recorded with the supplier,
  not discarded.
- **Fire:** confirmation present, supply absent. One fire per first
  statement; the confirming article is consumed (cannot seed another fire
  in the same window).

## 5. Trigger 2 — collision (`COLLISION`)

Mark's rule "collision not topic", made mechanical: two communities say
the same two things in the same fortnight, and the archive has never seen
those two things together.

- **Vocabulary:** terms with document frequency ≥ 3 and ≤ 2 % of the
  corpus (informative, not noise, not ubiquitous). Small-corpus guard:
  below 200 documents the upper cap is not applied; it exists for the
  unit tests and never applies to the archive.
- **Concept terms per article:** top **8** TF-IDF terms within that
  vocabulary.
- **Candidate pair:** two articles of *different source kinds*, both
  relevance ≥ **0.5**, published within **14 days**, sharing ≥ **2**
  concept terms.
- **Baseline:** for the shared term pair (t1, t2), the number of articles
  published in the **180 days before the earlier article** whose full token
  set contains both. Strictly trailing: nothing after the earlier article
  counts.
- **Fire:** at least one shared pair with baseline ≤ **1**. One fire per
  term pair per 30 days (later repeats recorded as echoes, not fires).

## 6. Backtest protocol

- Corpus A (available now): the 2026-12-28 Curator manifest — 4,142
  articles published 2026-04-22 → 2026-12-28, topic-filtered to the four
  Q-day topics. Limitation: industry / policy / sensing / ML-topic rows are
  absent, which biases *against* GAP (demand statements live in trade
  press) and is recorded as such.
- Corpus B (when K11 is reachable): the full `raw_articles` dump, 6,265
  rows, all topics. The primary result is Corpus B; Corpus A is the
  rehearsal and its numbers are reported regardless.
- **Fire-rate acceptance band (primary thresholds above):** 5–40 fires
  total over the ~36-week span (≈ ≤ 1/week). > 80 fires: thresholds
  rejected as too loose; 0–4: rejected as too tight. Either rejection is
  reported, and any re-threshold is a new pre-registration version, not an
  edit to this one.
- **Sensitivity sweep (reported, never chosen from):** GAP cosine ∈
  {0.25, 0.35, 0.45}, window ∈ {14, 30, 60}; COLLISION baseline_max ∈
  {0, 1, 3}, window ∈ {7, 14, 30}, min_shared ∈ {2, 3}.
- **Verdicts:** every fire gets one of `OPPORTUNITY` / `KNOWN` / `NOISE`
  from Mark, judged as "would I have wanted this flagged that week", not
  "did it pan out". Claude may add a provisional read, labelled as such.
  The review sheet ships with the Verdict column blank.

## 7. Go-live gate and kill rule

- Wire into the daily email only if backtest precision (OPPORTUNITY /
  fires) ≥ **25 %** on Corpus B with ≥ 8 fires judged.
- Live: every fire is logged with its verdict. At **8 weeks**, if live
  precision < 25 % or a trigger has fired on ≥ 5 consecutive NOISE
  verdicts, that trigger is retired. Retirement is recorded in
  `QUANTUM_CURATOR_OVERVIEW.md` with the same prominence as the launch.
- The email line is deterministic: "MUST REVIEW — <trigger>: <evidence>".
  The LLM brief, if any, is attached below it and cannot promote an item.

## 8. Known weaknesses, stated up front

- Hindsight: the backtest is judged by a person who knows what happened
  since. The "that week" framing mitigates, it does not remove.
- Regex gap phrases will fire on review-paper boilerplate ("remains an
  open problem"). The supply check does not help there; the verdict ledger
  will show whether research-kind gap statements are worth keeping.
- 27 public sources cannot see what is not public. The only asymmetry the
  gate can detect is between communities that do not read each other.
- Corpus A under-represents demand statements (see §6).

## 9. Backtest record — v0 thresholds, run 2026-12-28 (results, not pre-registration)

Everything above this line was fixed before the first run. This section
reports what happened. Review sheets with blank Verdict columns:
`docs/opportunity_backtest/backtest_corpusA.md` and `backtest_corpusB.md`
(JSON beside each). Corpora kept locally, not committed:
`data/backtest_corpora/curator_manifest_20261228.json` (A, 4,142 rows) and
`raw_articles_dump_20261228.json` (B, 6,265 rows, read-only dump of
`raw_articles` on K11 taken 2026-12-28).

| | Corpus A (Q-day topics) | Corpus B (all topics, primary) |
|---|---|---|
| Articles / weeks | 4,142 / 35.6 | 6,265 / 35.9 |
| GAP fires at pre-registered cosine 0.35 | 0 | 0 |
| GAP fires at cosine 0.25 (sweep) | 2 | 1 |
| GAP suppressions (need stated, supply present) | 0 | 0 |
| COLLISION fires | 47 | 73 |
| COLLISION fires per week | 1.32 | 2.04 |
| Echo-hinted collision fires (shared ≥ 3 or pair cosine ≥ 0.35) | 21 | 38 |
| Acceptance band 5–40 | outside (too loose) | outside (too loose) |

**Trigger 1 (GAP) — null result at the pre-registered threshold.** 138 of
4,142 Corpus A articles contain a gap phrase (122 research, 16 press; top
phrases "absence of" 36, "gap between" 29, "gap in" 19, "lack of" 18,
"there is no" 15), but no two from different sources align at cosine
≥ 0.35 within 30 days — on either corpus. The extra trade press in Corpus B
(+~550 rows) changed nothing. At 0.25 the only fires are two genuine
cross-community pairs on A (cross-platform benchmarking gap, arXiv +
Quantum Computing Report, Nov 2026; PQC industry transition + "companies
struggle to identify cryptographic assets", arXiv cs.CR + The Quantum
Insider, Dec 2026) and one on B. Reading: gap statements exist but are
phrased too differently across communities for a unigram cosine to pair
them; the threshold is REJECTED as too tight per §6. Candidate v0.1 (not
applied): pair on the gap *object* (the noun phrase after the gap verb)
rather than on whole-text cosine.

**Trigger 2 (COLLISION) — fires, but mostly on the wrong thing.** Both
corpora exceed the band. 38 of 73 Corpus B fires carry the echo hint, and
reading the sheet confirms what the hint approximates: the trigger finds
*one story told in two communities* — an arXiv paper and its trade-press
write-up (MegaQuOp decoder, QROM dense encoding, skyrmion transfer, Mamba
decoder, BBM92 QKD), or a vendor blog and the press release about it
(25 of the 34 press↔vendor fires are IonQ Blog +
IonQ coverage). That is attention *forming*, the opposite of "others are
not seeing it". The rare-pair statistic measures topic novelty, not the
conjunction of two different things. A second failure mode is lexical:
rare pairs made of inflections and calendar words ("skyrmion+skyrmions",
"dem+dems", "engine+engines", "december+reports", "mou+signs",
"florida+secures").

Among the 35 non-hinted Corpus B fires a handful read, provisionally
(Claude, not a verdict), as genuine collisions of different events: Lean 4
code discovery (Google DeepMind) ⟷ "Specifying & Verifying Quantum
Error-Correcting Codes" (formal verification of QEC, Nov 2026);
"Realization Divergence in Multi-Provider Quantum Computing" ⟷ Open
Quantum's multi-provider Qrisp launch (cross-provider divergence meets a
cross-provider product, Oct 2026); Riverlane DEM augmentation ⟷ "Non-Binary
Detector Error Models"; eigenkit provider-neutral library ⟷ EigenOrbit
12-backend comparison; QC Design Plaquette + CUDA-Q ⟷ FTQC compiler design;
Fermilab TLS origins ⟷ second-scale TLS lifetimes. Several of these sit
next to the verification-house direction. Whether they were worth a
MUST REVIEW that week is Mark's call on the sheet.

**Disposition.** v0 is not wired, by its own rule (§7: precision gate
unmet; fire rate outside band). Proposed v0.1, to be pre-registered as a
new version before any re-run: (a) merge singular/plural forms and drop
month names, weekday names and a short generic-verb list from the
collision vocabulary; (b) exclude pairs whose two titles name the same
organisation; (c) exclude echo pairs by rule (shared ≥ 3 or pair cosine
≥ 0.35) so the trigger is defined as "rare pair, otherwise dissimilar";
(d) GAP pairs on the gap object. Expected effect from the sweep and hint
counts: COLLISION on B falls to roughly 35, before (a) and (b) remove
the lexical and same-organisation cases — inside the band if those
account for a third or more, which the sheet suggests. None of this is
applied until the v0 verdicts are in.

## 10. Pre-registration v0.1 (2026-12-28) — third trigger: convergence (`CONVERGENCE`)

Written before the first run of this trigger. Triggers 1 and 2 are
unchanged; their v0 results stand in §9 and their verdicts are still
pending. This section adds a third trigger whose shape came from the manual
read of the Nov–Dec corpus (recorded in
`commercialization/OPPORTUNITY_PATHS_20261228.txt` in the Subvurs tree):
Slurm 26.11 shipped QPU scheduling in mid-November and five organisations
(IQM with MQSC, Alice & Bob, Pasqal, Quantinuum, IBM with NVIDIA) announced
integrations against it within ten days. The honest caveat is stated up
front: the trigger is informed by that one case, so the Slurm case cannot
count as evidence for it; the backtest's other fires can.

- **What it counts.** Distinct organisations whose own announcements name
  the same standard, interface or platform within a **14-day** window.
  **Fire when ≥ 3** distinct organisations do. Fire date = the third
  organisation's article. One fire per term per **30 days**; later
  organisations joining inside that window are recorded as echoes.
- **Articles considered.** Non-research kinds only (press, vendor, policy)
  with relevance ≥ 0.3. A preprint does not announce an organisation's
  commitment.
- **Organisation extraction (deterministic).** The leading capitalised
  phrase of the title up to the first announcement verb (Announces,
  Launches, Integrates, Demonstrates, Partners, Joins, Deploys, …), split
  on "and", "&" and commas, each part normalised (lower-case; trailing
  "Quantum Computers", "Quantum", "Computing", "Technologies", "Inc",
  "Ltd", "Corp" removed), at most 3 organisations and 6 tokens per phrase.
  Vendor-blog sources map to their organisation (IonQ Blog → ionq, AWS
  Quantum Computing Blog → aws, Microsoft Quantum Blog → microsoft, Google
  Research Blog → google, Infleqtion Newsroom → infleqtion). Titles with
  no extractable phrase contribute nothing. Measured on the 2,181 press
  rows of the archive the rule extracts a phrase from 54 %; known noise:
  headline fragments ("Magnet-Free Structured Light Control Could") are
  treated as organisations and matter only if they also name a term.
- **Vocabulary (pre-registered, closed list, whole-word, case-insensitive;
  multi-word terms matched as phrases).** HPC/scheduling and runtime
  interfaces: `slurm`, `hres`, `qdmi`, `qrmi`, `openqse`, `cuda-q`,
  `nvqlink`, `cuda-q qec`, `qir`, `openqasm`, `openpulse`, `qiskit
  functions`, `quantum functions catalog`, `pennylane`, `cirq`, `braket`,
  `qecx`, `mqt`, `qhal`. Cryptography standards: `ml-kem`, `ml-dsa`,
  `slh-dsa`, `fn-dsa`, `fips 203`, `fips 204`, `fips 205`, `fips 140-3`,
  `cnsa 2.0`, `cnsa 1.0`, `x25519mlkem768`, `nist ir 8547`, `sp 800-227`,
  `etsi gs qkd 016`, `qkd 016`, `common criteria`, `eucc`, `emvco`,
  `tls 1.3`, `ipsec`, `wpa3`, `hybrid tls`. Facilities and sector
  standards: `en 50600`, `iso/iec 22237`, `open compute`, `ocp`, `do-160`,
  `iec 62443`, `pci dss`. Programmes that function as a shared interface
  for vendors: `proqure`, `eurohpc`, `quantum+x`, `genesis mission`. The
  list is closed for v0.1; additions are a v0.2.
- **Acceptance band for this trigger alone:** 3–25 fires over the ~36-week
  archive. Sweep reported, never chosen from: min_orgs ∈ {3, 4}, window ∈
  {7, 14, 30}.
- **Verdicts and gate:** as §6–§7. The Slurm fire, if it appears, is
  marked `CALIBRATION` on the sheet and excluded from the precision count.

## 11. Backtest record — v0.1 CONVERGENCE, run 2026-12-28 (results)

Run immediately after §10 was written. Two extraction rules were amended
after the first run and are disclosed here as **v0.1.1**, with before and
after: (a) "&" now joins a name — the first run split "Alice & Bob" into
two organisations and manufactured a three-organisation NVQLink fire on
2026-10-22 from what were two; (b) "Joint Undertaking" and "Module" are
stripped from organisation names — "EuroHPC Joint Undertaking" had counted
separately from "EuroHPC". Corpus B fires 12 → 11; the Oct 22 NVQLink
fire is the one removed. Triggers 1 and 2 are untouched.

| | Corpus A | Corpus B (primary) |
|---|---|---|
| CONVERGENCE fires (min_orgs 3, window 14 d) | 6 | 11 |
| Echoes (organisations joining inside 30 d) | 18 | 34 |
| Own band 3–25 | ACCEPT | ACCEPT |
| Sweep (min_orgs, window) → fires, B | | (3,7) 10 · (3,14) 11 · (3,30) 15 · (4,7) 5 · (4,14) 6 · (4,30) 9 |

The eleven Corpus B fires, by term: `braket` (Jun 24: AWS, Classiq, Hatch),
`fips 140-3` (Aug 21), `eurohpc` (Sep 8: EuroHPC, QUDORA, Sparrow), `cuda-q`
(Sep 15: Infleqtion, NVIDIA, Quandela), `nvqlink` (Sep 15: Anyon, NVIDIA,
Quandela), `quantum functions catalog` (Nov 14: Q-CTRL, Kipu, JIJ — three
vendors onto IBM's catalogue in three days), `hres` and `slurm` (Nov 17 —
**CALIBRATION**, the case that motivated the trigger, excluded from
precision), `cuda-q` (Nov 21: NVIDIA, Quantum Machines, Quantum Motion,
QUDORA), `proqure` (Dec 5: Aegiq, Diraq, IonQ — six more join as echoes),
`nvqlink` (Dec 13: Qblox, Quantinuum, Quantum Machines).

Reading, provisional (Claude, not a verdict): the trigger finds what it was
meant to find — organisations converging on a shared interface — and the
dominant story in the archive is NVIDIA's NVQLink/CUDA-Q becoming the de
facto QPU-to-GPU interface across control-electronics and QPU vendors (three
fires, Sep–Dec). One fire is an extractor false positive: `fips 140-3`
counts "Crypto4A" and "Crypto4A QASM" as two organisations, so that fire
has two real organisations, not three; left in place as precision data
rather than tuned away. Known limits unchanged from §10: 54 % title
coverage, headline fragments treated as organisations, closed vocabulary.
Combined fire rate with COLLISION's 73 is 2.3/week, so the gate as a whole
is still outside its band until COLLISION's v0.1 echo exclusion is
pre-registered and run. Review sheets regenerated with CONVERGENCE rows
(tagged CALIBRATION where applicable); no verdicts had been entered, so
nothing was overwritten. Tests 11 → 18.
