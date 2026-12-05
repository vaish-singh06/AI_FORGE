# M4 evidence

One section per phase. Each AC lists the test or command that proves it and the result.

## P0 — Contracts, ADR-015, migration, prompt files (2026-12-06)

| AC | Evidence | Result |
|---|---|---|
| AC-P0.1 | `tests/unit/test_contracts_m4.py` (8 tests: valid plans for S/M/L; 2 or 7 queries, unknown mission, duplicate queries, extra fields refused; quote < 20 / > 400, empty or zero paragraphs, the 64-char hash as source key, unknown kind/mission refused; findings v1.0 refuses the M1 placeholder shape); 5 new schemas exported (`docs/schemas/ResearchPlan`, `ExtractedClaims`, `DedupVerdicts`, `ConflictList`, `ClaimOut`) and guarded by `test_committed_schemas_are_up_to_date` | pass |
| AC-P0.2 | `test_0008_downgrade_with_m4_rows` (down to 0007 with a mission, two claims, a claim source, a contradiction and an M4 event; M2/M3 rows survive; up again); `test_models_match_migrations` (autogenerate finds no drift) | pass |
| AC-P0.3 | `test_app_role_rights_on_m4_tables` (read/write on the four tables; `ALTER` and `DROP` refused); every M4 table has `run_id … ON DELETE CASCADE` (claims, missions, contradictions) or cascades through `claims` (claim sources); every new prompt carries the untrusted-data rule and the prompt canary checked by `leak_errors` | pass |

Full suite after P0: 635 passed, 5 skipped.

## P1–P5 — Planner, scouts, checks, deduplication, contradictions, stage (2026-12-06)

Tests: `tests/unit/test_research_units.py` (18), `tests/integration/test_research.py` (12).
The fake model (`tests/integration/research_helpers.py::FakeGateway`) runs the live-mode code
path on the in-process mock web: no network, no paid model.

| AC | Evidence | Result |
|---|---|---|
| AC-P1.1 | `test_planner_repair_and_failure`: an off-plan plan is repaired once (repair message names "not researched"); a second failure raises `AgentOutputError` | pass |
| AC-P1.2 | `test_valid_plans_for_each_size`, contract validators (3–6 queries, 2–5 questions); queries mentioning the domain are checked on real models in P7 | pass (stub) |
| AC-P1.3 | `test_assign_scouts_by_size` (S: A, C, D · M: A, B, C, D, EF · L: A1, A2, B, C1, C2, D, E, F; halves split queries 3/3), `test_scout_table_matches_the_roadmap`, `test_at_most_four_calls_at_once` (8 mission rows at L) | pass |
| AC-P1.4 | `test_planner_repair_and_failure`: the brief reaches the planner as a document; an injected extra mission is refused by the validator and never runs | pass |
| AC-P2.1 | `test_scouts_with_a_model`: ≤ 2 rounds (round 2 reached through follow-ups), pages ≤ each scout's share | pass |
| AC-P2.2 | `test_scouts_with_a_model` (every source has snapshot, paragraphs, quote), `test_triage_drops_unknown_sources_wrong_missions_and_injections` (S9, wrong mission dropped and counted) | pass |
| AC-P2.3 | `test_rank_prefers_good_tiers_and_t4_only_as_fallback` | pass |
| AC-P2.4 | `test_mission_budget_reached_others_finish` (TC-M4.6: D share 0 → `budget_reached` event and status; A and C done); `test_scout_budget_stops`, `test_split_budgets_normalises_and_overrides`. Run cap: unchanged M1 gateway check (`test_gateway.py`) | pass |
| AC-P2.5 | `test_at_most_four_calls_at_once` (size L, slow fake model: max in flight = 4), `test_call_limiter_caps_concurrency` | pass |
| AC-P2.6 | `test_anthropic_marks_the_shared_prefix_cacheable` (system + brief block `cache_control`), `test_scouts_with_a_model` (brief prefix byte-identical in every scout call; cache hit rate > 0), `research_done` log line carries `cache_hit_rate` | pass |
| AC-P2.7 | `test_scouts_with_a_model` (page text only in documents; a fake model that obeys the injection: canary in no claim, follow-up, artifact or event), `test_info_logs_hold_no_page_text_or_quotes` | pass |
| AC-P2.8 | `test_scouts_with_a_model`: `scout_progress` for all five scouts, round summaries "N sources read, M claims" | pass |
| AC-P3.1 | `test_exact_and_normalised_quotes_verify_with_offsets` (exact, whitespace, line-wrapped, curly quotes/dashes; offsets point at the quote) | pass |
| AC-P3.2 | `test_fake_and_misplaced_quotes_are_unverified` (planted fake, other snapshot, non-neighbour paragraph, short, long, missing paragraph; a fuzzy match that changes a number) | pass |
| AC-P3.3 | `test_property_spans_verify_and_mangled_spans_do_not` (150 random snapshots) | pass |
| AC-P3.4 | `test_stub_size_m_end_to_end`: unverified claims kept with reason; `ResearchFindings.totals.verified` excludes them | pass |
| AC-P3.5 | `test_stale_rules` (13-month pricing stale, 11-month statistic not, exactly 12 not, 37-month opinion stale, undated never stale) | pass |
| AC-P3.6 | `test_confidence_rules` | pass |
| AC-P3.7 | `test_cascade_and_other_runs_snapshot` (pages only through the run's own links); the checker is pure code over stored text (no I/O in `checker.py`) | pass |
| AC-P4.1 | `test_numbers_and_duplicates`, `test_borderline_pairs_merge_only_when_the_judge_agrees` (Splitwise 50M pair merges after the judge agrees; sources combined, no duplicate source row) | pass |
| AC-P4.2 | same test: judge "no" keeps both; one batched call; merging again changes nothing | pass |
| AC-P4.3 | `test_rule_conflicts` and `test_stub_size_m_end_to_end` (₹499 vs ₹599 found by the rule pass, both kept and flagged) | pass |
| AC-P4.4 | `test_judge_and_model_contradictions` (model adds the TallyNest pair; the price pair stays one `rule` row; ordered pairs) | pass |
| AC-P4.5 | same test: claims reach the judge only as documents; both calls go through the limiter and run cap | pass |
| AC-P5.1 | `test_stub_size_m_end_to_end` (5 scouts, every mission, ≥ 40 claims, valid v1.0 artifact); `test_worker_runs_stub_pipeline_to_delivered` (through the worker) | pass (stub) |
| AC-P5.2 | `test_stub_size_m_end_to_end`: an unverified, a stale, an undated, a merged and the planted contradiction | pass |
| AC-P5.3 | `test_resume_after_crash_without_duplicates`: crash after A and B; restart reruns only C, D, EF; idempotency keys unique; totals and statements equal an uninterrupted run | pass |
| AC-P5.4 | canary absent from claims, artifact, events and INFO logs (tests above); cancel: unchanged worker cancel watch (`test_cancel_stops_worker_and_writes_nothing`) | pass |

Deviation from the plan (recorded in ADR-015): the mock web is **in-process**
(`research/mockweb.py`, hosts under the reserved `.forge.test`) instead of pages on the mock
server, so stub runs need no network and no search key. Checker addition: a fuzzy match must
keep every number of the quote (found while testing: a one-word change scored ≥ 90).

## P6 — Evidence viewer (2026-12-06)

Tests: `backend/tests/integration/test_api_evidence.py` (4), `frontend/src/pages/evidence.test.tsx`
(7), `frontend/tests/e2e/research.spec.ts`.

| AC | Evidence | Result |
|---|---|---|
| AC-P6.1 | Playwright `research.spec.ts` on the stub run (TC-M4.1, 3, 4): the live log shows "scouts planned", "Scout A started", "N sources read, M claims"; claims grouped by mission; the unverified filter lists red cards with "Not verified: …"; the contradictions tab shows ₹499 and ₹599 side by side with two "View quote" buttons; the scouts tab lists three scouts. API: `test_claims_filters_detail_contradictions_missions` | pass |
| AC-P6.2 | e2e + Vitest: "View quote" opens the panel, the checked quote is a `<mark>` at the stored offsets, the panel heading takes focus; API test: `snapshot.text[start_char:end_char]` is the quote; an unverified quote is shown but not marked | pass |
| AC-P6.3 | Lighthouse accessibility **100** on the evidence page (signed in, 27 claims; first run scored 98 for heading order, fixed by making mission headings `h2`). Keyboard: every control is a native button/select; tabs have `role=tab` with `aria-selected`; status is words, not colour alone | pass (claims tab); other tabs scanned by hand |
| AC-P6.4 | `evidence.test.tsx` (`<img onerror>` in a claim and a quote stays literal, no `<img>`, no `<mark>` for an unverified quote), `test_other_user_and_signed_out` (all five evidence routes 401 signed out, 404 for another user, claim not reachable through another run's URL, PATCH 404), `test_filters_are_allow_listed_and_paged` (unknown status/tier/kind/mission, limit 101, offset −1 → 422) | pass |

Also: research budget shares (`GET/PATCH /runs/{id}/research`, D15/TC-M4.6): editable until research
starts, then 409 (`test_research_settings_before_and_after_start`).

Note: the first full Playwright run after rebuilding the stack failed once in `sources.spec.ts`
(M3, unrelated code); it passed alone and in two further full runs (9/9). Cause not found; likely
the first request after the image rebuild. Logged in the test log.

## P7 — Measurements on 5 dev ideas and the G2 sample (tools ready; external)

| AC | Evidence | Result |
|---|---|---|
| AC-P7.1 | `eval/m4/research.py` runs the five dev ideas through the API and writes `eval/m4/runs/<date>-<model>.{md,json}` (claims per mission, verified %, stale %, contradictions, cost, time). Summary logic tested in `test_eval_m4.py`. Real run needs a capable model key and a search key | **external** |
| AC-P7.2 | same tool: median cost and wall time for size M against US$3 and 15 min; cache hit rate from the worker's `research_done` line | **external** |
| AC-P7.3 | `eval/m4/claims_sample.py sample/score` + `eval/m4/rate.md`; scoring (share supported, agreement, kappa) tested in `test_eval_m4.py` | **external (two raters)** |
| AC-P7.4 | gitleaks clean over 59 commits; no recorded fixtures exist yet; INFO logs checked in `test_info_logs_hold_no_page_text_or_quotes` | pass for what exists |

## P8 — Exit

See `exit-review.md`, `test-log.md`, `retro.md`. Final numbers: backend 672 passed, 5 skipped, 95%
coverage (`research/` 93–100% per module, `api/v1/evidence.py` 100%); frontend 68 passed; Playwright
9/9; Lighthouse accessibility 100; `make audit` clean (pip-audit, pnpm audit, bandit, licences,
gitleaks).
