# FORGE audit plan

Last updated: 2026-12-05 · Covers: the whole roadmap (`FORGE-roadmap.html`), M0–M14 and F1–F10 ·
Companion to: `docs/implementation/M*-plan.md`

This plan says **how we check that each milestone was built as planned, works, and is safe**, and
how we audit the project as a whole. Every milestone's implementation plan and its audit plan are
written together: when a new `docs/implementation/Mx-…-plan.md` is created, the milestone's
section here is expanded at the same time, before coding starts.

## Contents
1. How audits work (applies to every milestone)
2. Overall audit plan (the whole implementation)
3. Milestone audit plans: Part A, M0–M14
4. Milestone audit plans: Part B, F1–F10
5. Audit status tracker
6. Known deviations from the roadmap

---

## 1. How audits work

### 1.1 Audit types
| Type | When | Who | Output |
|---|---|---|---|
| **Phase check** | End of each implementation phase (P0, P1, …) | The author, plus one reviewer on the PR | Phase AC rows in `docs/mX/evidence.md` |
| **Milestone exit audit** | Before a milestone's tag (`v0.X.0-mX`) | Two team members, one of whom did not write the code | `docs/mX/exit-review.md` |
| **Security audit** | Every milestone exit; also any change to auth, keys, uploads, fetching or prompts | Security owner | Updated `THREAT-MODEL.md`, `ASVS-L1-checklist.md` |
| **Cross-milestone audit** | After M5, M10 and M14 | Whole team | Section in the next exit review |
| **Final audit** | Before submission (M14) | Whole team plus supervisor | Final audit report |

### 1.2 Exit audit checklist (every milestone)
A milestone closes only when every box is ticked and recorded.

1. **Plan conformance**: every objective (O1…) and deliverable in the roadmap and the
   implementation plan exists. Each deviation is written down with a reason and, if it changes a
   design, an ADR.
2. **Acceptance criteria**: every AC-Mx.n and every phase AC (AC-Pn.m) is PASS, with evidence that
   someone else can repeat: a test name, a command, a log or a screenshot. "OPEN" and "external" are
   allowed only with an owner and a date.
3. **Manual tests**: every TC-Mx.n was run by hand and recorded in `docs/mX/test-log.md`
   (date, who, steps, result, any deviation).
4. **Automated checks** (all green, locally and in GitHub CI):
   - backend: `pytest` (coverage targets met), `ruff check`, `ruff format --check`, `mypy`;
   - frontend: `pnpm test`, `pnpm lint`, `pnpm build`, Playwright e2e;
   - `make audit`: dependency vulnerabilities, bandit (`-ll`), licences, gitleaks over history;
   - Trivy in CI (`security.yml`).
5. **Security**: the threat-model rows the milestone touches are updated; new attack surface
   (endpoints, uploads, outbound fetches, model inputs) has a test; no secrets in logs, which is
   tested with logging at INFO, not WARNING.
6. **Data and migrations**: each new migration upgrades and downgrades cleanly on a database that
   holds data; contracts in `docs/schemas/` match the Pydantic models.
7. **Accessibility**: new pages score 100 on Lighthouse accessibility and work with the keyboard
   only.
8. **Honest reporting**: weak results (for example from small local models) are recorded as they
   are. Nothing is marked PASS on stub output alone when the AC asks for a real model.
9. **Docs**: README and ONBOARDING still work for a new member; a retrospective is written in
   `docs/mX/retro.md`.
10. **Release**: the branch is merged to `main` after review, CI is green on `main`, then the tag
    is made.

### 1.3 Severity of findings
| Severity | Meaning | Rule |
|---|---|---|
| Blocker | An AC fails, a security hole, data loss | The milestone cannot close |
| Major | Works, but a deviation without a decision, or missing evidence | Fix or record a team decision before the tag |
| Minor | Polish, docs, naming | Log it; fix within the next milestone |

---

## 2. Overall audit plan (the whole implementation)

### 2.1 What the overall audit proves
The roadmap's college success targets, checked across the whole system rather than per milestone:

| # | Target (roadmap) | How it is audited | Milestone that produces evidence |
|---|---|---|---|
| G1 | A run finishes end to end with no manual fixes for ≥ 90% of the 15-idea set | Batch run on `eval/ideas.yaml`, success rate with failures listed | M12, M13 |
| G2 | ≥ 90% of sampled claims are supported by the quoted source they cite | Random sample of claims; two raters check quote → claim | M4, M5, M13 |
| G3 | Every PRD requirement maps to ≥ 1 phase and ≥ 1 acceptance criterion in the plan | Automatic traceability check over the export package | M7, M8, M10 |
| G4 | Blind reviewers score FORGE above a single-prompt baseline | Blind review with the rubric (ADR-006) | M13 |
| G5 | ≥ 2 exported plans taken through a coding agent by hand, results reported | Hand-off report | M10, M13 |
| G6 | Median run under 45 minutes; median cost under the team's cap | `llm_calls` table and run timings | M1 (measured), M12, M13 |

### 2.2 Threads audited across every milestone
These run through all milestones. Each exit review has a short paragraph on each one.

1. **Traceability**: roadmap objective → implementation-plan phase → code → test → evidence row.
   Spot-check 3 objectives per milestone end to end.
2. **Security and privacy** (ADR-004, `SECURITY-BASELINE.md`, ASVS L1):
   - user isolation (one user can never read another's runs, keys or files);
   - user keys encrypted at rest, never logged, never sent to the browser after saving;
   - untrusted content (ideas, pages, PDFs, model output) is treated as data; prompt-injection
     canary tests on every agent that reads it;
   - outbound fetching blocks private network addresses (SSRF);
   - dependency and secret scanning in CI.
3. **Cost and budget** (ADR-001): every model call is logged; the budget cap pauses a run; costs are
   reported per stage.
4. **Reliability** (ADR-007, ADR-011): each stage saves before the next starts; a killed worker
   resumes without duplicates; replay mode reproduces outputs with no network.
5. **Provider neutrality** (ADR-012): every agent works through the gateway with any configured
   provider; no hard-coded vendor. Each milestone is tested with stubs and with at least one real
   model, and the model used is recorded.
6. **Contracts** (`docs/schemas/`): every stage's output is schema-valid; artifacts are versioned
   and never edited in place.
7. **Quality of generated content**: from M2 onwards, human-rated samples with two raters and
   agreement reported (Cohen's kappa).
8. **Documentation and decisions**: every design change has an ADR; deviations are listed in §6.

### 2.3 Cross-milestone audits
| After | Focus | Questions |
|---|---|---|
| **M5** (research half done) | Idea → brief → research → dossier | Does a real run reach Gate A on 3 ideas? Are citations real? Is the cost per run near the cap? Are the M2 open items closed? |
| **M10** (document half done) | Gate A → export package | Does the package pass the traceability check (G3)? Can a teammate who did not build it follow the runbook? |
| **M14** (final) | Everything | All targets G1–G6; full regression; full security review; release reproducible from a clean clone |

### 2.4 Final audit (before submission)
1. Fresh clone on a clean machine → `make setup` → full run, timed, following only the README.
2. Every milestone's exit review is complete; every OPEN item is closed or listed as a limitation
   in the report.
3. Full security pass: threat model, ASVS L1 checklist, `make audit`, gitleaks over full history,
   a manual check of the user isolation tests.
4. Evaluation numbers in the report match `eval/` outputs exactly (regenerated from raw data).
5. Every reference in the report is checked (the roadmap's own citations included; see §6).
6. The demo has a recorded backup; the tagged release `v1.0.0` matches the demo build.

---

## 3. Milestone audit plans: Part A (college scope)

Each section lists: what to audit, the ACs to check, specific checks beyond the generic list in
§1.2, and the evidence location. AC counts are from the roadmap.

### M0 — Foundation and project setup (W1–W2) · Status: **closed**
- **Audit**: repo layout, tooling, CI, ADR-001 to ADR-006, team agreements, college calendar, the
  evaluation set (15 ideas: 5 dev, 10 held out).
- **Specific checks**: CI runs on every PR; branch protection on `main`; `make setup` works from a
  clean clone; the held-out ideas are not used for tuning.
- **Evidence**: `docs/m0/evidence.md`, `exit-review.md`, `test-log.md`, `retro.md`.

### M1 — Platform skeleton, data model and contracts (W3–W5) · Status: **closed, on `main`**
- **Audit**: state machine, data model, contracts, worker, LLM gateway, budget cap, replay, SSE,
  login, user isolation, provider-neutral keys (ADR-012).
- **ACs**: AC-M1.1–M1.10 plus AC-P10.1–6, AC-P11.1–2.
- **Specific checks**: SIGKILL resume test; replay with sockets blocked; cross-user access test
  over every endpoint; coverage ≥ 70% on pipeline and gateway.
- **Audit finding (2026-12-05)**: the M1 test `test_no_secrets_in_logs` ran with logging at
  WARNING, so it saw no log lines and proved nothing. It was fixed in M2: the test now runs at INFO
  and first asserts that the logs were captured. Lesson for every milestone: a "nothing leaks" test
  must first prove that it sees the output.
- **Evidence**: `docs/m1/*`.

### M2 — Intake and clarification (W5–W6) · Status: **merged to `main`; quality ACs open (capable model + raters)**
- **Audit**: input handling (text, links, PDFs), the intake agent, clarifying questions, answers,
  size override, the idea brief and its edits, the idle sweeper, the React screens.
- **ACs**: AC-M2.1 onwards and the phase ACs (P0–P6) in `docs/m2/evidence.md`;
  TC-M2.1–M2.7.
- **Specific checks**:
  - uploads: magic-byte check, size and page limits, the parser in a resource-limited process;
  - links: SSRF block list, redirects re-checked, timeouts;
  - prompt injection: canary test (TC-M2.7) on stubs and on a real model;
  - provenance: every brief field is quoted from the inputs, assumed, or answered;
  - question quality: two raters, ≥ 80% useful, 0 duplicates (AC-M2.4/2.5) on the model the team
    chooses;
  - logs hold no idea, answer or brief text (tested at INFO).
- **Known open items**: the real-model half of AC-P2.1 (small local models fail the provenance
  rules); the two-rater evaluation (external to the code); the v1/v2 brief-version deviation
  from TC-M2.5 (see §6).
- **Evidence**: `docs/m2/evidence.md`, `eval/m2/runs/`, `test-log.md` and `retro.md` (to be written
  at exit).

### M3 — Retrieval layer (W7–W8) · ACs: 8 · Status: **built, exit review done** (`docs/m3/exit-review.md`); AC-M3.2 (two raters) and real-key runs open
- **Audit**: search over ≥ 2 providers with fallback, page extraction, cache, stable source IDs,
  snapshot storage.
- **Specific checks**:
  - SSRF and redirect checks reuse the M2 fetcher; no private addresses;
  - robots/terms respected; rate limits and backoff tested;
  - a stored page's text and ID never change once saved (hash check);
  - fallback works when the first provider is down (fault injection);
  - provider keys follow the bring-your-own-key rules (encrypted, never logged);
  - extracted HTML can't run scripts in the UI (sanitised rendering).
- **Evidence**: `docs/m3/*`; a cache-hit rate and fallback test log.
- **Result (2026-12-05)**: SSRF/redirects via the M2 fetcher plus pinned transport for provider,
  search and renderer calls (T13 closed); robots.txt (RFC 9309), ≤ 4 per host, search retries with
  backoff, fetch budget; hash check on every stored snapshot (DB constraint + tests); fallback by
  fault injection (503, 429, 401, timeout, empty, bad JSON) and live; keys encrypted, never logged
  (INFO capture proven); snapshot text rendered as text only. Cache hits are visible per source
  (`cached`, `run_sources.cached`); the rate is reported once M4 runs real research. Open: two
  raters (AC-M3.2), real Tavily/Brave/Jina keys.

### M4 — Research agents and evidence store (W8–W11) · ACs: 10 · Status: **built, exit review done** (`docs/m4/exit-review.md`); real-model measurements (AC-M4.1/3/10 live, G2 raters) open
- **Audit**: planner, scout agents, claim store, quoted-span citations, parallel agents within
  budget.
- **Specific checks**:
  - every claim's quote appears word for word in the stored source (automatic check, 100%);
  - G2 sample: two raters, ≥ 90% of claims supported;
  - injection canaries inside fetched pages never reach the outputs;
  - parallel agents respect the budget cap and resume after a crash without duplicate claims;
  - cost per research run recorded against the cap.
- **Evidence**: `docs/m4/*`, claim-sample rating sheet.
- **Plan**: `docs/implementation/M4-research-agents-plan.md` (P0–P8, ADR-015). How each check is
  met:
  - quote check → AC-P2.2 (100% of claims carry snapshot, paragraphs, quote) and AC-P3.1–P3.3.
    **Planned deviation D-12:** "word for word" is read as *after normalisation* (whitespace,
    curly quotes, dashes) with a fuzzy fallback ≥ 90 inside the cited paragraphs, as the roadmap
    checker specifies; anything below is kept but marked unverified, never cited by M5;
  - G2 → AC-P7.3 [external] (`eval/m4/claims_sample.py`, `eval/m4/rate.md`);
  - canaries → AC-P1.4, AC-P2.7, AC-P4.5, AC-P5.4 (canary page in the mock web);
  - budget and resume → AC-P2.4, AC-P2.5 (≤ 4 concurrent calls), AC-P5.3 (kill and restart, no
    duplicate claims);
  - cost per run → `research_missions` spend + `llm_calls`, AC-P7.2 (median < US$3, < 15 min).

### M5 — Synthesis, research dossier and Gate A (W11–W12) · ACs: 8 · Status: plan drafted (2026-12-06)
- **Audit**: dossier written only from verified claims, gap check, recommendation, Gate A
  (proceed / research deeper / stop).
- **Specific checks**: no uncited sentence states a fact (automatic and sampled); "research deeper"
  loops are bounded by budget; the gate decision is recorded and can't be skipped.
- **Plan**: `docs/implementation/M5-synthesis-dossier-plan.md` (P0–P8, ADR-016). How each check is
  met:
  - no uncited sentence states a fact → D6 rules in code (every sentence cited or labelled, numbers
    must match the cited claims, unverified claims never sent to the model): AC-P1.4–P1.7, AC-P2.3;
    sampled by two raters in AC-P7.3 (AC-M5.2, ≥ 95% of 20 sentences × 5 dossiers);
  - research-deeper loops bounded → D13 stop rules in code (`no_new_claims`, `budget_60`, `no_gaps`,
    `round_cap`): AC-P3.3, AC-P3.4;
  - the gate decision is recorded and cannot be skipped → AC-P4.1 (no later job before approval),
    AC-P4.5 (timeout pauses, never approves), AC-P4.8 (CSRF, owner-only, single write).
  **Planned deviations:** D-18 the 60% rule is measured on the whole run's spend, not the research
  stage alone; D-19 PDF footnotes are endnotes and the PDF comes from reportlab, not Pandoc; D-20
  `sources` and the contradiction list are written by code, and `open_questions` and `sources` are
  the sections allowed without model citations.
- **Then**: run the **cross-milestone audit after M5** (§2.3); planned as the last task of P8.

### M6 — Design panel and Gate B (W13–W14) · ACs: 8 · Status: planned
- **Audit**: 2–3 architect agents, judge with a fixed rubric, Gate B pick or combine.
- **Specific checks**: options really differ (main trade-off differs, checked by raters); judge
  scores are reproducible in replay; the judge does not favour its own provider's option (check
  with a swapped order); a combined design stays consistent.

### M7 — Document suite (W15–W18) · ACs: 10 · Status: planned
- **Audit**: PRD, architecture, data model and API, workflows and diagrams, NFR and security,
  ADRs, risk register.
- **Specific checks**: every requirement has an ID; cross-document consistency checker passes;
  every Mermaid diagram renders; documents are structured data first, then rendered from
  templates; G4 pilot (small blind comparison) before M13.

### M8 — Implementation planner (W18–W20) · ACs: 10 · Status: planned
- **Audit**: `plan.json` as a dependency graph, phase files, `must_not_touch`, acceptance test
  files.
- **Specific checks**: the graph has no cycles; G3 traceability (every requirement → phase → AC)
  is 100%; the generated test files at least run and fail for the right reason before anything is
  built; the plan validates against its schema.

### M9 — Service registry, setup runbook and Gate C (W20–W21) · ACs: 8 · Status: planned
- **Audit**: every external service and key listed; beginner-level setup steps; Gate C approval.
- **Specific checks**: a teammate who did not build it follows one runbook and records where they
  got stuck; no real secret values appear in generated files; links in the runbook are checked.

### M10 — Export package and hand-off (W21–W22) · ACs: 7 · Status: planned
- **Audit**: zip layout, `manifest.json`, PDF export, the hand-off.
- **Specific checks**: the manifest matches the zip contents (hashes); zip paths are safe (no
  `../`); G5: ≥ 2 packages taken through a coding agent by hand and reported.
- **Then**: run the **cross-milestone audit after M10** (§2.3).

### M11 — User experience completion (W22–W23) · ACs: 7 · Status: planned
- **Audit**: one consistent journey from onboarding to download; tests with real users.
- **Specific checks**: users new to FORGE complete the journey without help (record time and
  problems); Lighthouse accessibility 100 on every page; keyboard-only run of the whole journey.

### M12 — Hardening: reliability, safety and observability (W22–W24) · ACs: 9 · Status: planned
- **Audit**: recovery from common failures, untrusted-content safety, tracing.
- **Specific checks**: fault injection (worker kill, provider outage, database restart, full disk)
  with the recovery recorded; full prompt-injection suite across all agents; every run traceable
  from the UI to `llm_calls`; G1 dry run on the 5 tuning ideas; full ASVS L1 review.

### M13 — Evaluation (W23–W26) · ACs: 8 · Status: planned
- **Audit**: 5 research questions, baseline, blind review, statistics.
- **Specific checks**: only the 10 held-out ideas are used; the baseline is fair (same model and
  budget); reviewers are blind (no labels or file names); statistics are recomputed by a second
  member from raw data; weak results are reported.

### M14 — Report, presentation, demo and viva (W25–W28) · ACs: 7 · Status: planned
- **Audit**: report, references, demo and backup recording, slides, clean release, viva
  preparation.
- **Specific checks**: run the **final audit** (§2.4); every reference opened and checked; every
  number in the report traced to a file in `eval/`.

---

## 4. Milestone audit plans: Part B (future scope)

Part B adds code execution on users' machines, so the security audit is heavier. Each F
milestone gets a full plan when it starts; these are the minimum checks.

| Milestone | Audit focus | Must-pass checks |
|---|---|---|
| **F1** Local bridge to Claude Code (spike) | The bridge program, outbound-only connection, streaming | No port opened on the laptop; bridge authenticates to FORGE; the session can be stopped from the web app; the spike result (go/no-go) is written up |
| **F2** Build conductor | Phase loop, frozen tests, retries, asking the human | Retries are bounded; frozen tests can't be changed by the agent; every phase result is recorded; resume after a crash |
| **F3** Verification gates and guardrails | Hooks, layered checks | Edits to frozen tests and `must_not_touch` paths are blocked *before* they happen (tested with an agent trying); "done" only on independent checks |
| **F4** Sandbox and secrets | Dev container, network rules, secret injection | Only the project folder is mounted; network allow-list enforced; keys never reach the FORGE server or agent logs (log scan); container escape review |
| **F5** Reconciliation and living specifications | Drift detection, change propagation | A seeded drift is detected; a requirement change updates the right documents, phases and tests and nothing else |
| **F6** Coding-agent adapters | `CodingAgentDriver` interface, ≥ 2 agents | Same conductor tests pass for each driver; comparison uses the same plans and budget |
| **F7** Durable orchestration and multi-user platform | Workflow engine, accounts, billing, terms-compliant model access | Workflows survive days of waiting and restarts; tenant isolation tests; billing reconciles with `llm_calls`; legal/terms review (see §6, ToS item); penetration test before public launch |
| **F8** Existing codebases, parallel phases, team mode, distribution | Brownfield planning, concurrency | Parallel phases don't touch the same files; plans for an existing repo respect its tests; plugin distribution is signed |
| **F9** Deployment stage | Deploy files, approval, health check, rollback | No deploy without explicit user approval; a failed health check triggers rollback (tested); cloud credentials scoped to least privilege |
| **F10** Productisation | Users, pricing, support, legal, quality loop | Privacy policy and terms reviewed; pricing covers measured costs; a quality metric is tracked over releases |

---

## 5. Audit status tracker

| Milestone | Plan written | Phase checks | Manual tests | Security audit | Exit review | Tag |
|---|---|---|---|---|---|---|
| M0 | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| M1 | ✅ | ✅ | ✅ | ✅ | ✅ | pending team review |
| M2 | ✅ | P0–P6 ✅ | logged; real-model TCs fail (model) | ✅ updated | ✅ (open items listed) | waits for raters + review |
| M3 | ✅ | P0–P7 ✅ (AC-P6.2 external) | TC-M3.1–7 logged (mock + 2 real pages); real keys open | ✅ T15–T19, T13 closed | ✅ (open items listed) | waits for raters + review |
| M4 | ✅ | P0–P6 ✅; P7 tools ready (external) | TC-M4.1–4 logged on stubs + e2e; TC-M4.5–8 need a real model | ✅ T20–T24 | ✅ (open items listed) | waits for measurements, raters + review |
| M5–M14 | — | — | — | — | — | — |
| F1–F10 | — | — | — | — | — | — |

Update this table at every phase check and exit review.

---

## 6. Known deviations from the roadmap (audit register)

Each is a recorded decision, not a hidden change. New deviations are added here at every audit.

| # | Roadmap says | We do | Decision |
|---|---|---|---|
| D-1 | Next.js web app | React single-page app (see ADR-002) | ADR-002 |
| D-2 | Anthropic API only, server key | Provider-neutral, bring-your-own-key, any provider incl. local Ollama | ADR-012 |
| D-3 | TC-M2.5: "v1 saved with edits" | v1 is the model's proposed brief; the user's edits before confirming become v2 (artifacts are never edited in place) | To confirm at the M2 exit review |
| D-4 | Stage order as listed in one roadmap section | The other section's order; the mismatch is known | Resolve in the next roadmap revision |
| D-5 | Using a coding-agent subscription for automated runs (Part B) | Possible conflict with the provider's terms | Must be resolved before F1/F7 (legal check) |
| D-6 | Roadmap citations | Not all verified yet | Check every one before the report (M14) |
| D-7 | M3: "30 saved pages" for extraction | 30 synthetic pages modelled on real page types (generator committed); two real pages fetched live in TC-M3.3 | Avoids redistributing third-party pages; M3 exit review |
| D-8 | M3 ADR "ADR-005 (retrieval design)" | ADR-014 (ADR-005 is API conventions here) | ADR-014 |
| D-9 | M3 citations via one vendor's API (ADR-008) | Quotes verified in code against stored paragraphs, any model | ADR-008 amended by ADR-014 |
| D-10 | M3 plan: snapshots deleted with the run | Run links deleted with the run; the shared public page text after 7 days unused | M3 exit review (D17) |
| D-11 | M3 plan: renderer "Jina Reader or Firecrawl" | Jina Reader only | M3 exit review |
| D-13 | M4 plan D21: mock web pages served by the mock server | In-process mock web (`research/mockweb.py`), so stub runs need no network or search key | M4 exit review |
| D-14 | M4 plan AC-P3.7: a claim citing a foreign snapshot is `unverified: snapshot_not_in_run` | Scouts cite pages by short key (S1…); a key the call did not receive is **dropped and counted** (`dropped_claims`), and pages load only through the run's links. The reason value stays in the contract for later use | M4 exit review |
| D-15 | M4 plan D5: planner returns a `target_sources` per mission | Target pages per scout is a fixed table by size (S 5, M 6, L 8) in `contracts/research.py` | M4 exit review |
| D-16 | M4 plan D7: fuzzy match ≥ 90 is verified | Also requires the numbers in the quote to equal the numbers in the matched text (found in testing: one changed price scored ≥ 90) | M4 exit review |
| D-17 | M4 plan P6: reuse the M3 snapshot panel | The evidence viewer has its own quote panel (cited paragraphs ± 1, highlighted); the M3 panel is unchanged | M4 exit review |
