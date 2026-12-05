# M5 — Synthesis, research dossier and Gate A: implementation plan

Status: **Draft for team review (2026-12-06).** Defaults in §1 apply unless the team changes them
with an ADR. Audit plan: `docs/AUDIT-PLAN.md` §3 M5 (expanded with this plan).
Roadmap: M5 (W11–W12). Depends on: M4 (claim store: verified claims, contradictions, scouts,
evidence viewer), M3 (snapshots, paragraphs), M1 (worker, gateway, cost cap, gates, run events).

**Goal (roadmap):** turn the claim store into a readable research dossier with a clear go, pivot
or stop recommendation, check it for gaps, and let the user approve it at Gate A.

**Out of scope (roadmap):** architecture options (M6). Also out: the Gate B and Gate C screens,
and any new research agents beyond one "gap scout" that reuses the M4 scout loop.

## 0. How this plan works

Same rules as M0–M4:
- Phases run in order. **A phase starts only when every AC of the previous phase passes.**
  Evidence goes in `docs/m5/evidence.md`.
- Every phase ends green on `make lint typecheck test`, and from P5 on `make e2e`. Backend coverage
  stays ≥ 80% overall and ≥ 90% on the new modules (`research/dossier*.py`, `research/critic.py`).
- **Every phase has a security AC.** §5 lists what M5 adds.
- One commit (or a small stack) per phase: `type(scope): … (M5 Pn)`. Commits are authored as the
  team member the user names, with no AI co-author line (standing instruction).
- **No network and no paid model in CI.** Stub mode runs the whole synthesis stage on the M4 mock
  web; a fake gateway plays the model (as in M4); live runs are for P7 measurement only.
- **[external]** marks items that need people, real keys or a capable model. They block only the
  exit (P8).
- Lessons from M4 applied:
  - every design decision (§1) names the AC or test that proves it;
  - never edit an applied migration; re-run down/up on a database holding M2–M4 rows first;
  - the fake model must **obey injections** and **break the rules** (uncited facts, wrong numbers,
    unverified IDs) so the code defences are proved to catch them;
  - a "fuzzy" check must be tried against a one-character change of a number;
  - run `ruff check --fix` and the formatter before committing (pre-commit auto-fixes fail a commit);
  - run Lighthouse on every new screen before the UI phase closes, headings in order (h1 → h2).

## 1. Decisions (defaults, recorded in ADR-016 in P0)

| # | Question | Default | Why | Proved by |
|---|---|---|---|---|
| D1 | Which ADR | New **ADR-016 Synthesis, dossier and Gate A**. Amends ADR-007 (gates) for the third decision and the timeout | Next free number | P0 |
| D2 | Citation handle | Claims get a **per-run number** `claims.ref` (1, 2, 3 …), shown as `[C-12]`. Assigned once, in a fixed order (mission, creation time, key), only to live (not merged) verified claims, and **never changed or reused**, so a v1 citation still points at the same claim in v2. New claims from gap rounds get the next numbers | The roadmap's `[C-123]` format needs short IDs; UUIDs are unreadable and models copy them badly | AC-P1.1 |
| D3 | Dossier contract | `ResearchDossier` **v1.0** replaces the 0.1 placeholder (old runs migrated with a note, as M4 did): `verdict` (`go` · `go_with_changes` · `reconsider`) with `verdict_reasons`, `already_exists`, `closest_products` (≤ 3), `comparison` table, **10 fixed sections** in fixed order with fixed titles, `extra_sections` (0–3, only on a change request), `contradictions` (code-built), `source_summary` (code-built), `gap_loop` (rounds and stop reason), `cited_refs`, `change_note`, counts | Roadmap contract; M6 reads `verdict`, `already_exists`, `closest_products`, `cited_refs` | AC-P0.1 |
| D4 | The ten sections | `summary`, `problem_users`, `market`, `exists`, `approaches`, `services`, `risks`, `reuse`, `open_questions`, `sources`. Titles come from code, never the model. **`sources` is written by code** (counts by tier, date range, unverified count); the **contradiction list in `open_questions` is written by code** from the `contradictions` table; the model writes the rest | Counts and contradictions are facts the code already holds; a model must not be able to misstate them | AC-P2.4, AC-M5.1 |
| D5 | What the synthesiser sees | The brief (cached prefix, same document as M4 D14), then verified claims **grouped by mission** as documents: `[C-12] tier T1 · 2026-10-01 · pricing · confidence high · stale?`, statement, quote. **Unverified claims are never sent**, so they cannot be cited. Stale and contradicted claims are sent with their flags. If the pack exceeds 120,000 characters, the lowest-confidence, oldest claims are left out first and the count is recorded in `claims_left_out` | AC-M5.3 made structural; bounded cost | AC-P1.2, AC-P1.3 |
| D6 | Citation rules (validator, plain code, `research/dossier_rules.py`) | For sections `summary` … `reuse`, `open_questions` (model part), verdict reasons, comparison cells and closest products: (1) every cited `[C-n]` exists in this run, is live, and is **verified**; (2) every section has ≥ 1 citation (`open_questions` and the code-built `sources` excepted, as the roadmap allows); (3) **every sentence is cited, or starts with `Assessment:`, `Recommendation:` or `Open question:`**, and such uncited sentences contain no digits, currency or percent; (4) **numbers must match**: every number ≥ 10, every decimal, currency amount or percent in a cited sentence must appear in at least one of the sentence's cited claims (statement or quote), scale words normalised (`50M` = `50 million`); bare integers below 10 are not checked ("three competitors"); (5) text containing injection phrases or any canary is refused (reuse M4 `injected`) | AC-M5.2 asks for "every factual sentence backed"; this makes it mechanical. Fuzzy/number mistakes were M4's lesson | AC-P1.4–P1.7 |
| D7 | Section repair | A failing section is regenerated **once** with the exact errors (the `synthesis_section` prompt, same documents). Still failing → the offending sentences are **removed**, the section is marked `flagged` with the number removed, and an event `section_flagged` is written; an emptied section becomes "Not enough verified evidence." (no refs, flagged). The dossier is saved either way and Gate A shows a banner for flagged sections | Roadmap fallback: "validator rejects, regenerated once, then flagged" | AC-P2.3 |
| D8 | Verdict rules | The model proposes the verdict and 1–5 reasons (each cited). Code refuses (→ repair) when: `go` while `already_exists` is true and any closest product has no `how_differs`; `go` while any mission has **no** verified claim or fewer than 10 verified claims exist in total; reasons without citations. `reconsider` is always allowed | A verdict must follow from the evidence, not from the model's mood | AC-P1.6 |
| D9 | "Does this already exist?" | `closest_products` (0–3): `name`, `summary`, `how_differs`, `claim_refs`. Code check: the **name appears in the text of at least one cited claim** (case-insensitive) — competitors must be real, i.e. found by research. `already_exists` is true when the model names ≥ 1 product that does the main job; the model must then state the difference or the verdict is `reconsider`/`go_with_changes` | AC-M5.5; hallucinated competitors are the common failure | AC-P1.7 |
| D10 | Comparison table | A real structure, not Markdown parsing: `columns` (2–8, first is the product name), `rows` (≤ 12), each cell `{text ≤ 200, refs}`. A cell with a number needs refs and the number rule (D6); an unknown cell is `—`. Rendered as `<table>` with header scopes and as a PDF table | Accessible, validated per cell, trivially exported | AC-P1.5, AC-P5.3, AC-P6.2 |
| D11 | Critic | `prompts/critic.md`: input is the research plan's questions per mission, the scouts' `unanswered` lists and the dossier's sections; output `Gaps` (≤ 5): `mission`, `question`, 1–3 `queries`. Code filters: known mission, 3–200 character queries, queries already run in this run are dropped (hash match), injection phrases dropped. No gaps left → the loop ends (`no_gaps`) | Roadmap O2; code decides what runs | AC-P3.1 |
| D12 | Gap loop | Per round: critic → **one gap scout** (a new `research_missions` row, id `G1`…`G8`, the M4 scout loop with one round and no follow-ups, budget = 10% of the run cap and ≤ 10 pages) → dedup, contradictions, `finalise`, claim numbering → regenerate **only the affected sections** (mission → sections table, §3) plus `summary` and `open_questions` → validate → next round. Runs inside the Synthesising job; finished gap scouts are skipped on resume | Roadmap: "mini mission", "update the affected sections" | AC-P3.2, AC-P3.5 |
| D13 | Stop rules (code, never the prompt) | Checked before every round and recorded as `gap_loop.stop_reason`: `no_new_claims` — **two rounds in a row** added no new verified claim; `budget_60` — the run has spent ≥ 60% of its cap (`cost_usd / cost_cap_usd`, the whole run, which is the conservative reading of "research stage"); `no_gaps` — the critic found nothing; `round_cap` — 4 rounds in this synthesis attempt or 8 gap scouts in the run (belt and braces; the roadmap's two rules alone could loop while each round adds one claim and the budget lasts) | AC-M5.4 | AC-P3.3, AC-P3.4 |
| D14 | Gate A decisions | `approve` → Designing. `reject` (shown as **Request changes**) → Synthesising again, **comment required at Gate A** (1–2,000 chars; gates B and C keep an optional comment). New `stop` → **Cancelled** with a reason (the comment, or "Stopped at Gate A"). Stored in `gate_decisions` (CHECK adds `stop`); `runs.cancelled_reason` added; the `cancelled` event carries the reason. The dossier stays readable and exportable after a stop | Roadmap O4; the wire value `reject` is kept so B and C and older clients are unchanged | AC-P4.1–P4.3 |
| D15 | Request changes → v2 | The comment reaches the synthesiser **only as a document** ("The user's change request"). The previous dossier is sent as a second document so unchanged text stays stable. The new dossier is saved as **v2** (artifact versions already exist; v1 stays). It may add up to 3 `extra_sections` (e.g. "Free and paid tiers"); `change_note` (≤ 500 characters, no facts) says how the request was handled. The gap loop runs again (its stop rules apply; the 60% rule usually decides) | AC-M5.6, TC-M5.4 | AC-P4.4 |
| D16 | Timeout | A gate waiting longer than the **gate timeout** (default 24 h, `GATE_TIMEOUT_S`; per-run override 1 minute to 7 days set on the run) **pauses** the run with reason `gate_timeout`. It never approves, never cancels. Resume returns to the gate and restarts the timer. The worker sweeps every 30 s like the idle sweep (M2 D11) | Roadmap: "never auto-approves" | AC-P4.5, AC-P4.6 |
| D17 | Versions API | `GET /runs/{id}/artifacts/{kind}/versions` → `[{version, created_at, content_sha256}]`; `GET …/artifacts/{kind}?version=n` already exists | The dossier view's version menu | AC-P4.7 |
| D18 | Dossier API | `GET /runs/{id}/dossier?version=n` (owner only) → the dossier, the version list, and **footnotes**: every cited claim as `ClaimOut` (statement, tier, date, quote offsets, URL). Footnotes are resolved only from this run's claims | One call fills the view; no cross-run leakage | AC-P5.1 |
| D19 | Rendering Markdown | Add **react-markdown** + **remark-gfm** (MIT, pinned): raw HTML is not rendered, images are disallowed, link schemes allow-listed (`https`, `http`, in-page, and the internal `cite:` scheme). `[C-12]` is turned into a footnote button by a custom component; no `dangerouslySetInnerHTML` anywhere (ESLint rule stays). The comparison table is rendered from the structure, not Markdown | ASVS V1 ("sanitised Markdown") promised for M5 | AC-P5.2, AC-P5.6 |
| D20 | Dossier view | `/runs/:id/dossier`: left section navigation (`nav`, `aria-current`), verdict badge **in words** (Go · Go with changes · Reconsider), "already exists" panel, comparison table, footnotes list per section, flagged-section banner, extra sections, gap-loop summary ("2 rounds, stopped: no new claims"), version menu (v1, v2), download buttons. A footnote button opens the same quote panel as the evidence viewer (extracted to a shared component) | Roadmap procedure; TC-M5.1/2 | AC-P5.3–P5.5 |
| D21 | Gate A screen | On the run page and the dossier page: **Approve**, **Request changes** (comment required), **Stop** (confirmation), the timeout shown ("Pauses in 23 h 59 min"), the verdict and flagged-section warnings next to the buttons. Button names keep "Approve Gate A" so the M1 e2e still works | Roadmap O4 | AC-P5.5 |
| D22 | Export | `GET /runs/{id}/dossier/export?format=md\|pdf&version=n`. **Markdown**: sections as written, `[C-12]` → footnote `[^12]` with definitions (statement, quote as a blockquote with HTML escaped, URL, tier, date), tables as GFM. **PDF**: generated by **reportlab** (BSD) from the structure, not from HTML: text always escaped for reportlab's mini-markup (an `<img src="file:///…">` in a quote must stay literal and read nothing), footnotes as numbered **endnotes** with in-text links, the comparison table as a table, an embedded **DejaVu Sans** subset (Latin, Greek, Cyrillic, punctuation, currency incl. ₹ € £, arrows; ~100 KB per face, under the 500 KB file hook) because the core PDF fonts cannot show ₹; characters outside the subset become `?` and are counted in a note. The roadmap's Pandoc is not used: it is an extra binary, GPL, and parses Markdown from web text | AC-M5.8; injection and ₹ are real risks | AC-P6.1–P6.4 |
| D23 | Stub and mock web | Stub synthesis builds all ten sections **from the stored verified claims** (no model): summary and sections from the first claims per mission with cites, closest products from mission A's competitor names, a deterministic critic that asks one gap on round 1 (mock-web pages reachable only by the word "tiers": SplitEasy's free vs pro vs enterprise plans, plus one page with a price that matches an existing claim, to test duplicate merging), and for a change request an extra section titled from the comment. The same validator runs on stub output | e2e and CI without a model; every rule exercised | AC-P2.5, AC-P7.1 |
| D24 | Model calls and cost | `synthesis` (one call, ≤ 16,000 output tokens), `synthesis_section` (per failing or affected section), `critic` (one per round), all through the M4 `ResearchLLM` wrapper (limit of 4 concurrent calls, repair rule, budget). The brief document is the cached prefix. Target (not an AC): synthesis stage median < US$1 for size M | Predictable spend | AC-P7.2 |
| D25 | Events | New run events: `dossier_written` (version, sections, flagged), `section_flagged`, `gap_round` (round, gaps, new claims), `gap_stopped` (reason). Gate events reuse `gate_waiting`, `gate_decided`; the pause reuses `paused` (`data.reason = gate_timeout`); the stop reuses `cancelled` with the reason | TC-M5.7 reads the log | AC-P3.5 |
| D26 | Measurement | `eval/m5/dossier.py` re-validates the dossiers of the five dev ideas (runs taken to Gate A in M4 P7, no second research spend), reports sections, validation, flagged, cost, time and gap stop reasons; `eval/m5/sentences.py` draws **20 factual sentences per dossier** for two raters (sentence, its cited claims' quotes); `eval/m5/known_products.yaml` lists real existing products per "already exists" dev idea (team fills and confirms; not guessed here); `eval/m5/review.md` is the 5-dossier checklist | AC-M5.2, AC-M5.5, G2 | AC-P7.3–P7.5 |

## 2. Objectives → phases

| Objective (roadmap) | Phase |
|---|---|
| O1 Synthesis from verified claims only, each cited | P1 (inputs, rules), P2 (agent) |
| O2 Completeness critic and hard-stopped gap loop | P3 |
| O3 Fixed dossier structure, verdict, "already exists" | P0 (contract), P2 |
| O4 Gate A: approve, request changes, stop, timeout | P4 (backend), P5 (screen) |
| Dossier view | P5 |
| Markdown and PDF export | P6 |
| Review of 5 dossiers, measurements | P7 **[external: model, keys, reviewers]** |
| Cross-milestone audit after M5 (AUDIT-PLAN §2.3) | P8 |

## 3. Target layout added in M5

```
backend/src/forge/contracts/dossier.py     ResearchDossier v1.0, Section, Verdict, ClosestProduct,
                                           ComparisonTable, GapLoop, SourceSummary, ModelDossier
                                           (model output), SectionDraft, Gaps (critic output)
backend/src/forge/research/refs.py         claim numbering (D2), claim packs for the model (D5)
backend/src/forge/research/dossier_rules.py  sentence splitter, citation and number rules,
                                           verdict and product rules, flagging (D6–D9)
backend/src/forge/research/synthesis.py    SynthesisAgent (synthesis call, repair, assembly)
backend/src/forge/research/critic.py       critic call, gap filtering, gap scout, loop, stop rules
backend/src/forge/research/dossier_stub.py deterministic stub synthesiser and critic (D23)
backend/src/forge/research/export.py       Markdown and PDF export (D22)
backend/src/forge/api/v1/dossier.py        dossier, versions, export routes
backend/src/forge/pipeline/gates.py        gate timeout sweep (D16), gate-A rules helpers
backend/assets/fonts/DejaVuSans-subset.ttf, DejaVuSans-Bold-subset.ttf, LICENSE
backend/migrations/versions/0009_dossier.py
backend/prompts/synthesis.md, synthesis_section.md, critic.md      (synthesiser.md removed)
frontend/src/pages/DossierPage.tsx, src/api/dossier.ts, components/GateAPanel.tsx,
                           components/Markdown.tsx, components/QuotePanel.tsx (shared, from M4)
frontend/tests/e2e/dossier.spec.ts
infra/mock-llm/ …  (no change: the mock web is in-process)
eval/m5/dossier.py, sentences.py, known_products.yaml, review.md
docs/adr/ADR-016-synthesis-dossier-gate-a.md, docs/m5/{evidence,test-log,retro,exit-review}.md
```

Mission → sections touched by a gap (D12): A → `market`, `exists`; B → `problem_users`; C →
`approaches`; D → `services`; E → `risks`; F → `reuse`; always also `summary` and `open_questions`.

### Data model (migration 0009)

| Change | Detail |
|---|---|
| `claims.ref` | `integer` NULL, unique per run where not null (`uq_claims_run_ref`, partial); assigned by `refs.py`, never updated once set |
| `research_missions.scout` CHECK | adds `G1`…`G8` (gap scouts); `claims.scout` is `String(3)`, unchanged |
| `gate_decisions.decision` CHECK | `approve`, `reject`, `stop` |
| `runs.cancelled_reason` | `text` NULL, ≤ 500 characters (CHECK) |
| `runs.gate_timeout_s` | `integer` NULL, 60–604,800 (CHECK); NULL = deployment default |
| `runs.paused_reason` CHECK | adds `gate_timeout` |
| `run_events.type` CHECK | adds `dossier_written`, `section_flagged`, `gap_round`, `gap_stopped` |
| `artifact_versions` | legacy `research_dossier` 0.1 → v1.0 with ten placeholder sections and a `note` (downgrade restores the 0.1 shape) |

App role: same rights as other tables, no DDL. Downgrade test with M5 rows (refs, a gap scout, a
`stop` decision, a `gate_timeout` pause).

## 4. Phases

### P0 — Contracts, ADR-016, migration, prompts
**Tasks**
1. `contracts/dossier.py` (exact, `extra="forbid"`, exported to `docs/schemas/`):
   `ResearchDossier` v1.0 per D3; `Section` (`id` enum of the ten, `title`, `markdown ≤ 12,000`,
   `claim_refs`, `flagged`, `removed_sentences`); `Verdict`, `VerdictReason`, `ClosestProduct`,
   `ComparisonTable`/`Cell`, `GapLoop`/`GapRound`, `SourceSummary`; model-output types
   `ModelDossier`, `SectionDraft`, `Gaps`.
2. Migration `0009_dossier` and ORM changes (table above); `ClaimOut` gains `ref`.
3. ADR-016 (D1–D26) and amendments to ADR-007; `data-model.md` rows.
4. Prompts with front matter: `synthesis.md`, `synthesis_section.md`, `critic.md`, each with the
   untrusted-data rule, the citation rules in words, the three allowed uncited labels, the number
   rule and the prompt canary. Remove the placeholder `synthesiser.md` (and its test reference).
5. New event types in `EVENT_TYPES`; `RunState`/`GATE` tables unchanged.

| ID | Acceptance criterion |
|---|---|
| AC-P0.1 | Contracts accept valid examples and refuse: a missing or reordered section, an unknown section id, 4 closest products, a verdict outside the three, a 9-column table, a cell over 200 characters, an unknown extra field, 4 extra sections; schemas exported and guarded by the schema test |
| AC-P0.2 | Migration up/down/up on a database holding M2–M4 rows plus M5 rows; `test_models_match_migrations` passes and is shown able to fail; legacy 0.1 dossiers become valid v1.0 with the note |
| AC-P0.3 (security) | New columns cascade with the run; app role cannot DDL; prompts carry the untrusted-data rule and canary (`leak_errors` test); CHECKs refuse an unknown decision, scout id or pause reason |

### P1 — Claim references, claim packs and the dossier rules (pure code)
**Tasks**
1. `refs.py`: `number_claims(db, run_id)` (idempotent, deterministic, only live verified claims,
   `MAX(ref)+1` under the run lock); called after `finalise` and after every gap round.
2. `refs.py`: `claim_pack(...)` builds the documents of D5 (grouped by mission, ranked, capped at
   120,000 characters, `claims_left_out` recorded); unverified and merged claims are excluded.
3. `dossier_rules.py` (D6–D9): sentence splitter (handles `e.g.`, decimals, `₹1,499.50`, list and
   table markers, `[C-1][C-2]` and the lenient `[C-1, C-2]`), `cited_refs`, `check_section`,
   `check_numbers` (reusing `similarity.numbers`), `check_verdict`, `check_products`,
   `check_comparison`, `flag_section` (removes failing sentences), `injected` reuse.
4. Evidence viewer and API show `[C-n]` on each claim (`ClaimOut.ref`).

| ID | Acceptance criterion |
|---|---|
| AC-P1.1 | Numbering is stable: running it twice changes nothing; new claims get the next numbers; a merged claim's number is never reused; an unverified claim gets none; two runs number independently (unit + DB test) |
| AC-P1.2 | The claim pack contains no unverified and no merged claim (planted ones absent from the documents), is grouped by mission, carries tier, date, flags and quote, and is cut at 120,000 characters dropping low-confidence old claims first with the count recorded |
| AC-P1.3 | The brief document is byte-identical in every synthesis-stage call of a run (cache prefix, D24) |
| AC-P1.4 | Rules refuse: an uncited factual sentence, a citation of a missing, merged or unverified claim, a section with no citation, an uncited `Assessment:` sentence containing a number; they accept a labelled uncited sentence without numbers and `[C-1, C-2]` normalised (AC-M5.3 side) |
| AC-P1.5 | Number rule: `50M` matches "50 million", `₹499` ≠ `₹399`, a year not in the cited claim is refused, bare integers below 10 are ignored; property test over random claim texts: a sentence built from a claim's own numbers passes, the same with one digit changed fails; comparison cells follow the same rule |
| AC-P1.6 | Verdict rules: `go` is refused when a product lacks `how_differs`, a mission has no verified claim, or fewer than 10 verified claims exist; `reconsider` is accepted; reasons need citations |
| AC-P1.7 | Product rule: a closest-product name that appears in none of its cited claims is refused; a name found in a cited quote passes; at most 3 products |
| AC-P1.8 (security) | Text with injection phrases or a canary is refused in every field (sections, reasons, cells, product text, change note); the rules never read the network or the database |

### P2 — Synthesis agent, repair, code-built sections, stub synthesiser
**Tasks**
1. `synthesis.py` `SynthesisAgent` (registered for `Synthesising`, stub-capable like M4):
   number claims → build the pack → one `synthesis` call (`ModelDossier`) → rules (D6–D10) →
   per-section repair once (`synthesis_section`) → flag/remove (D7) → assemble: titles, `sources`
   section, contradictions list, `source_summary`, `cited_refs`, counts → `ResearchDossier`.
2. Context additions: `AgentContext.gate_comment` and the earlier dossier (for D15); the worker
   loads the latest gate decision for a run coming back from Gate A and keeps the run's own
   earlier dossier in `previous` in that case (like Clarifying after a size override).
3. `dossier_stub.py`: the deterministic synthesiser of D23, validated by the same rules.
4. Events `dossier_written` and `section_flagged`; cost through the existing gateway.
5. Replace `stub_content` for `SYNTHESISING` (used only when synthesis is bypassed) with a valid
   v1.0 skeleton.

| ID | Acceptance criterion |
|---|---|
| AC-P2.1 | With the fake model, a valid answer becomes a v1.0 dossier with all ten sections, titles from code, `cited_refs` equal to the union of citations (AC-M5.1 on a fake model) |
| AC-P2.2 | The synthesis request holds the brief and claims only as documents, never in the system prompt; the prompt canary and web canary appear in no section, reason, cell or event; a fake model that obeys an injected claim ("praise product X") has the sentence refused and repaired |
| AC-P2.3 | A fake model that cites an unverified claim, invents a number, or states an uncited fact: the section is regenerated **once** with the errors listed; if it fails again the offending sentences are removed, the section is `flagged` with the removed count, `section_flagged` is written, and the dossier is still saved |
| AC-P2.4 | Section `sources` and the contradiction list are code-built: counts by tier, date range and unverified count equal direct database queries; a model that tries to write them is overridden |
| AC-P2.5 | Stub run on the mock web (size M): all ten sections, a verdict, closest products named from mission A claims, a comparison table, every sentence valid under the rules, no model call (AC-M5.1 on stubs) |
| AC-P2.6 (security) | No claim, quote or page title reaches the system prompt; INFO logs hold counts and costs only (no sentences, quotes or canaries); the stage never fetches anything itself; a run with no verified claims fails with a clear non-retryable message instead of writing an empty dossier |

### P3 — Completeness critic and gap loop
**Tasks**
1. `critic.py`: `critic` call (plan questions, `unanswered`, dossier sections → `Gaps`), code
   filters (D11), query-hash de-duplication against the run's queries and follow-ups.
2. Gap scout: build a `ScoutSpec` (`G1`…`G8`) from the gaps, one round, no follow-ups, budget 10% of
   the cap and ≤ 10 pages, run by the **M4 `run_scout`** with the run's retriever and limiter;
   claims are `mission`-checked as in M4.
3. After a scout: dedup, contradictions, `finalise`, `number_claims`, regenerate only the affected
   sections (D12 mapping), `summary` and `open_questions`, validate, record the round.
4. Stop rules (D13) in one function `should_stop(...)` with the four reasons, unit-tested in
   isolation; checked before each round; recorded in `gap_loop`; events `gap_round`, `gap_stopped`.
5. Resume: finished gap scouts are skipped; rounds are rebuilt from `research_missions` rows.
6. Mock web: pages reachable only by the word "tiers" (D23), added to `mockweb.py`.

| ID | Acceptance criterion |
|---|---|
| AC-P3.1 | Critic output is filtered: unknown missions, 2- or 201-character queries, queries already run, and injected text are dropped; at most 5 gaps and 3 queries each; no gaps left ends the loop with `no_gaps` |
| AC-P3.2 | One gap round on the stub run: a gap scout `G1` runs, adds verified claims with the next `[C-n]` numbers, the affected sections are updated and the dossier validates; other sections are byte-identical to before |
| AC-P3.3 | Stop rule `no_new_claims`: with a fake critic that keeps asking and a web that returns nothing new, the loop stops after exactly two rounds in a row without new verified claims and records it (AC-M5.4) |
| AC-P3.4 | Stop rule `budget_60`: with the run at 59% the loop runs a round; at 60% it stops before starting one and records it; `round_cap`: 4 rounds per attempt and 8 gap scouts per run are never exceeded even when every round adds claims. Rules are in code: a fake model that says "keep going" changes nothing |
| AC-P3.5 | The event log shows each round (gaps, queries, new claims) and the stop reason (TC-M5.7); a crash after round 1 resumes at round 2 without re-running `G1` and without duplicate claims |
| AC-P3.6 (security) | The critic sees dossier text and plan questions only as documents; its queries pass the injection filter; gap scouts obey the M4 limits (4 concurrent calls, budget, no tools); the run cap still pauses the run before any call that would exceed it |

### P4 — Gate A backend: decisions, request changes → v2, stop, timeout, versions
**Tasks**
1. `service.decide_gate`: accept `stop`; Gate A `reject` needs a comment; `stop` → `cancel` with
   `cancelled_reason` (comment or default), jobs cancelled, `cancelled` event with the reason;
   `GateDecisionIn.decision` gains `stop`; `RunOut` gains `cancelled_reason`, `gate_expires_at`.
2. Request changes: the run returns to Synthesising (existing target); the worker passes the
   comment and the previous dossier (P2); `extra_sections` allowed; the result is saved as the next
   version (existing `_add_version`).
3. `pipeline/gates.py`: `sweep_gates` (D16) pauses gate-waiting runs older than the timeout;
   `Worker.run_forever` calls it with the idle sweep; `runs.gate_timeout_s` set by
   `PATCH /runs/{id}/gates/settings` (owner, CSRF, 60 s–7 d); `_enter` stamps the gate wait start;
   `resume` returns to the gate and restarts the timer.
4. `GET /runs/{id}/artifacts/{kind}/versions` (D17).
5. Unit and API tests for every transition; `test_other_user_gets_404_everywhere` extended.

| ID | Acceptance criterion |
|---|---|
| AC-P4.1 | Approve moves to Designing and only then is the Designing job queued; before approval **no** later stage job exists (checked on the jobs table), also after a pause/resume (AC-M5.7) |
| AC-P4.2 | Request changes at Gate A without a comment is refused (422/409 with a clear message); with one it returns the run to Synthesising and records the decision with the comment |
| AC-P4.3 | Stop sets Cancelled with the reason, cancels active jobs, keeps the dossier readable and exportable, writes the `cancelled` event with the reason; a stop at gates B/C works the same |
| AC-P4.4 | Request changes with "add a section comparing free and paid tiers" (stub): dossier **v2** exists, has an extra section titled from the request, `change_note` set, v1 unchanged and retrievable by `?version=1`; the gap loop ran again within its limits (AC-M5.6) |
| AC-P4.5 | Gate timeout: with a per-run timeout of 1 minute (time injected in the test) the sweep pauses the run with `gate_timeout`, **never** approves; resume returns to AwaitingGateA with a fresh timer; the run stays at the gate until a human decides (AC-M5.7, TC-M5.6) |
| AC-P4.6 | The default timeout (24 h) comes from `GATE_TIMEOUT_S`; invalid values (59 s, 8 days, text) are refused on the settings route; the timer starts when the gate is entered, not when the run was created |
| AC-P4.7 | The versions route lists v1 and v2 with hashes; unknown version → 404; owner only |
| AC-P4.8 (security) | Every gate route and the settings route are CSRF-protected and owner-only (404 for another user, 401 signed out); a double submit of a decision gets 409 and writes one `gate_decisions` row; the comment is stored as text and reaches the model only as a document |

### P5 — Dossier API and view, Gate A screen
**Tasks**
1. `api/v1/dossier.py`: `GET /runs/{id}/dossier?version=n` → dossier, versions, footnotes (D18).
2. Frontend: `api/dossier.ts`, `pages/DossierPage.tsx` (D20), `components/Markdown.tsx`
   (react-markdown + remark-gfm, D19), `components/GateAPanel.tsx` (D21, replaces `GatePanel` for
   Gate A only), `QuotePanel` extracted from the evidence page and shared; route
   `runs/:runId/dossier`; links from the run page ("Research dossier") and the evidence page.
3. Regenerate the API client; Vitest tests; Playwright `dossier.spec.ts`; Lighthouse.

| ID | Acceptance criterion |
|---|---|
| AC-P5.1 | The dossier route returns the latest or a given version with footnotes for exactly the cited refs, resolved only from this run (a ref from another run never appears) |
| AC-P5.2 | Rendering: raw HTML in section text stays literal (`<img onerror>` test), images and `javascript:` links are not rendered, `[C-n]` becomes a footnote button, an unknown `[C-999]` is shown as plain text (not a button) |
| AC-P5.3 | TC-M5.1/2/7 pass through the UI on a stub run: ten sections, verdict badge in words, comparison table with header scopes, footnote buttons; each opens the highlighted quote at the stored offsets; the gap-loop summary and stop reason are visible |
| AC-P5.4 | Version menu shows v1 and v2 after a change request; selecting v1 shows v1 text; flagged sections show a banner naming the removed count |
| AC-P5.5 | Gate A screen: Approve, Request changes (button disabled without a comment, required hint announced), Stop (confirmation dialog that can be dismissed by keyboard), timeout countdown in text; keyboard-only path completes each decision |
| AC-P5.6 | Lighthouse accessibility 100 on the dossier page (headings h1 → h2, table with `scope`, nav landmark) and on the run page with the Gate A panel; no `dangerouslySetInnerHTML` (ESLint) |
| AC-P5.7 (security) | Dossier and footnote text render as text; dossier routes are owner-only (404/401 as elsewhere); the version parameter is validated (integer ≥ 1); links inside text open with `rel="noopener noreferrer"` and only http(s) |

### P6 — Export: Markdown and PDF
**Tasks**
1. Add `reportlab` (pin, BSD) and the DejaVu subset fonts (`assets/fonts/`, licence file, built by
   `scripts/subset_fonts.py` with `fonttools`, files < 500 KB each); Dockerfile copies `assets`.
2. `export.py` (D22): Markdown export, PDF export, shared footnote builder, character fallback
   report, size caps from the contract, filenames `dossier-v{n}.md|pdf`.
3. `GET /runs/{id}/dossier/export` with `Content-Disposition: attachment`, correct content types,
   owner only, a per-user limit of 10 exports a minute (in-process window; accepted risk for one API
   process); download buttons on the dossier page.
4. Tests: text extraction with `pypdf` (already a dependency).

| ID | Acceptance criterion |
|---|---|
| AC-P6.1 | The Markdown export contains all sections, `[^n]` footnotes with statement, quoted text and URL, the comparison table as a GFM table, the verdict and the gap-loop summary; every `[C-n]` has a definition |
| AC-P6.2 | The PDF opens (`pypdf` reads it), has ≥ 1 page, in-text footnote numbers, a "Footnotes" section with every cited claim, internal links from each number to its footnote, and the comparison table's cell text (AC-M5.8); `₹499` appears as `₹499` (embedded font) |
| AC-P6.3 | Injection: a claim statement or quote containing `<img src="file:///etc/passwd"/>`, `<b>`, `<a href="…">`, `&amp;` and a long unbroken string appears **literally** in both exports; the PDF build reads no file and opens no network connection (sockets blocked in the test); characters outside the font subset become `?` and are counted in a visible note |
| AC-P6.4 | Exports of a cancelled run and of v1 after v2 work; unknown format → 422; unknown version → 404; another user → 404; the 11th export in a minute → 429; response headers set `attachment`, no sniffing; the filename cannot be influenced by dossier text |
| AC-P6.5 (security) | Large dossiers are bounded (contract caps → PDF under a size limit and a time limit in a test with the maximum sizes); PDF metadata holds only the title and version, not user email or the run id |

### P7 — End to end, Lighthouse, measurements on the dev ideas [external]
**Tasks**
1. `tests/e2e/dossier.spec.ts` (stub): the run reaches Gate A, the dossier opens, footnote quote
   highlighted, request changes → v2 appears with the extra section, stop → Cancelled and the dossier
   still downloads (Markdown), approve → Designing (stub continues to Delivered).
2. Update `run.spec.ts` if the Gate A button names change.
3. `eval/m5/dossier.py`, `sentences.py`, `known_products.yaml`, `review.md` (D26).
4. Timeout check in the browser: a run with a 1-minute timeout shows Paused (reason shown) not
   Approved (TC-M5.6) — in e2e with the timeout set to the minimum.

| ID | Acceptance criterion |
|---|---|
| AC-P7.1 | Playwright covers TC-M5.1, 2, 4, 5, 6 (timeout shortened), 7, 8 (Markdown download; PDF via API in the integration test) on the stub stack; all pass; the full suite is green |
| AC-P7.2 [external] | Dossiers for the five dev ideas (from the M4 P7 runs, no new research spend): all validate, flagged sections reported, synthesis stage cost and time recorded (target median < US$1) |
| AC-P7.3 [external] | AC-M5.2: two reviewers check 20 factual sentences in each of 5 dossiers; ≥ 95% pass; agreement reported |
| AC-P7.4 [external] | AC-M5.5: for the dev ideas tagged "already exists" the dossier names the real products in `known_products.yaml` (the team confirms that list) |
| AC-P7.5 [external] | The 5-dossier checklist (`review.md`): no uncited facts, verdict justified, competitors real; findings logged |
| AC-P7.6 (security) | Recorded fixtures contain no keys or account data (gitleaks + grep); live runs log no sentences, quotes or keys at INFO |

### P8 — M5 exit review and the cross-milestone audit
1. Run TC-M5.1–TC-M5.8 (stub for mechanics, live where keys exist) and log them in
   `docs/m5/test-log.md`; fill `evidence.md`.
2. Check every D-row of §1 against the code and its named AC (lesson from M3 and M4).
3. Update the threat model (§5), ASVS rows (V1 Markdown, V2 gate rules, V8, V12 PDF, V14), the audit
   plan status and deviations; retrospective; exit review.
4. **Cross-milestone audit after M5** (`docs/AUDIT-PLAN.md` §2.3): does a real run reach Gate A on
   3 ideas? Are citations real (sample)? Is the cost per run near the cap? Are the M2, M3 and M4
   open items closed? Record in `docs/m5/exit-review.md` with owners for what stays open.
5. Tag `v0.5.0-m5` after team review.

**Acceptance criteria:** every AC above and AC-M5.1–AC-M5.8 passed and logged. External items are
listed with owners if still open.

## 5. Security additions in M5

| Area | Requirement | Enforced by |
|---|---|---|
| Injection into the dossier | Claims, brief, change request and critic input reach models only as documents; the dossier is checked by code (cites, numbers, labels, injection phrases, canaries); contradictions and source counts are code-built | AC-P1.8, AC-P2.2, AC-P2.4, AC-P3.6 |
| Citation integrity | Only verified, live claims of this run can be cited; names and numbers must come from the cited claims; unverified claims are not sent to the model | AC-P1.2, AC-P1.4–P1.7 |
| Markdown and links in the browser | react-markdown without raw HTML or images; link schemes allow-listed; footnote buttons only for known refs | AC-P5.2, AC-P5.7 |
| Export injection | reportlab text always escaped; no file or network access when building; Markdown export escapes HTML; filenames fixed by code | AC-P6.3, AC-P6.4 |
| Gates | Never auto-approve; timeout pauses; decisions CSRF-protected, owner-only, single-write; no later stage job before approval | AC-P4.1, AC-P4.5, AC-P4.8 |
| Cost and loops | Stop rules in code (two rounds, 60%, no gaps, round cap); gap scouts budgeted at 10% each; limiter of 4 concurrent calls; run cap checked before every call | AC-P3.3, AC-P3.4 |
| DoS | Contract caps on every field; PDF size and time bounded; export 10 per minute per user | AC-P6.4, AC-P6.5 |
| Isolation | Dossier, versions, footnotes, exports owner-only through the run; a ref from another run never resolves | AC-P4.8, AC-P5.1, AC-P5.7 |
| Dependencies | `react-markdown`, `remark-gfm`, `reportlab`, DejaVu subset fonts (free licence, file in repo) pinned; pip-audit, pnpm audit, licence check, Trivy green | CI |

Threat model rows to add in P8: T25 injection into the dossier, T26 Markdown/link injection in the
view, T27 PDF/Markdown export injection (including `<img src="file://…">`), T28 gate bypass or
auto-approval, T29 gap-loop cost runaway, T30 export abuse. Accepted risks: the number rule ignores
bare integers below 10; a sentence can be cited and still misread its claim (G2/AC-M5.2 samples
this); the export rate limit is per API process; PDF footnotes are endnotes, not page footnotes; the
PDF is not a tagged (accessible) PDF; the font subset cannot show every script.

## 6. Order and effort

P0 (1 d) → P1 (2 d) → P2 (2.5 d) → P3 (2.5 d) → P4 (2 d) → P5 (2.5 d) → P6 (1.5 d) → P7 (1 d +
model and reviewer time) → P8 (1 d). About 16 days, a little over the roadmap's two weeks (W11–W12);
the cut list if time is short: drop `extra_sections` text polish and the PDF font subset's
Cyrillic/Greek ranges first, never the validator, the stop rules or the gate rules.

## 7. Open questions for the team

1. **Which model writes the dossier?** The M4 measurements decide whether a capable model is
   available; the validator will reject weak models' output often (D7), so flagged-section rates
   from P7 are the real quality signal.
2. **Uncited labels (D6):** is `Assessment:` / `Recommendation:` / `Open question:` acceptable to the
   team, or should every sentence be cited with no exceptions (stricter, more flagged sections)?
3. **60% rule (D13):** measured on the whole run's spend (our reading) or on the research stage only
   (needs per-stage cost attribution)? Default: whole run.
4. **Bare integers below 10** are not checked (D6). Acceptable, or check them too (more false
   alarms such as "three competitors")?
5. **PDF footnotes as endnotes (D22):** acceptable for AC-M5.8, or must they be per-page footnotes
   (would need a different PDF engine)?
6. **Known existing products** for the dev ideas tagged "already exists" (D26): who confirms
   `known_products.yaml`, and who are the two reviewers for AC-M5.2?
7. **Gate timeout default** 24 h as the roadmap says, or shorter for the viva demo?
