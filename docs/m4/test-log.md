# M4 manual test log

Format from the roadmap appendix A5. Stub rows ran through the Compose stack (`localhost:5173`,
rebuilt at the P6 commit) with throwaway users from `scripts/e2e-user.sh`: stub mode runs the
whole research pipeline on the in-process mock web (no network, no model, no search key). The team
has no capable model key and no search key yet, so rows that need real research are open.

| ID | Linked AC | Preconditions | Steps | Expected result | Actual result | Status | Evidence | Tester and date |
|---|---|---|---|---|---|---|---|---|
| TC-M4.1 | AC-M4.1, AC-P6.1 | Stub run, "Hostel bill split" | Answer with defaults and confirm; watch the live log; open Evidence | Scouts in the live log; the viewer fills with claims across missions | Stub idea is size S: log shows "3 scouts planned", "Scout A started", "N sources read, M claims"; 27 claims, missions A, C, D. Size M (5 scouts, six missions, ≥ 40 claims) proven by `test_stub_size_m_end_to_end` | **Pass (stub)**; real-model size M open | Playwright `research.spec.ts`; integration test | Claude, 2026-12-06 |
| TC-M4.2 | AC-M4.2, AC-P6.2 | Same run | Open claims | Each opens the quote highlighted and the quote supports the claim | Quote opens with a `<mark>` at the stored offsets; 10 random claims not clicked by hand: the API test proves `snapshot.text[start:end]` is the quote for the verified claims | **Pass (stub, mechanics)**; "supports the claim" is G2 (raters) | e2e; `test_claims_filters_detail_contradictions_missions` | Claude, 2026-12-06 |
| TC-M4.3 | AC-M4.4, AC-P6.1 | Same run | Filter status = unverified | Unverified claims in red with a reason | Red card, "Unverified", "Not verified: the quote was not found in the page." (the planted misquote) | **Pass** | e2e; `evidence.test.tsx` | Claude, 2026-12-06 |
| TC-M4.4 | AC-M4.6, AC-P6.1 | Same run | Contradictions tab | Both claims and sources side by side | ₹499 vs ₹599 for the same plan, both claims kept and flagged, two "View quote" buttons | **Pass** | e2e; `test_stub_size_m_end_to_end` | Claude, 2026-12-06 |
| TC-M4.5 | AC-M4.8 | Size S idea, then size M | Compare scouts and cost | 3 scouts for S; research costs less than M | 3 scouts (S), 5 (M), 8 (L) proven in tests; cost comparison needs real calls (stubs cost nothing) | Scouts **pass**; cost open (model) | `test_assign_scouts_by_size` | Claude, 2026-12-06 |
| TC-M4.6 | AC-M4.9 / D15 | Mission D share set very low | Start research | D stops with "budget reached"; others finish | Share 0 for D: D `budget_reached` (event and status), A and C done, claims only for A and C. Through the API; the Scouts tab form edits the share | **Pass (fake model)** | `test_mission_budget_reached_others_finish`, `test_research_settings_before_and_after_start` | Claude, 2026-12-06 |
| TC-M4.7 | AC-M4.9 | A real run | Read `llm_calls` after a run | Cached-token counts on later calls; total cost matches the UI | Fake gateway reports cache reads after the first call: hit rate > 0, request prefix identical (`test_scouts_with_a_model`); Anthropic request carries `cache_control` (`test_anthropic_marks_the_shared_prefix_cacheable`). Real `llm_calls` rows need a live provider | Mechanics **pass**; live open (model) | tests | Claude, 2026-12-06 |
| TC-M4.8 | AC-M4.1 | Real model + search key | "a to-do list app" | Mission A lists well-known competitors with pricing and citations | Not run: no model and search keys | **Open (keys)** | — | — |

Run on the stack: one full Playwright run after the rebuild failed once in `sources.spec.ts`
(M3 code, unrelated); it passed alone and in two further full runs. Kept here, not hidden.

## Automated suites (2026-12-06)

| Suite | Result |
|---|---|
| Backend pytest | 672 passed, 5 skipped (3 real-model replay fixtures not recorded; 2 Linux-only limits); 95% coverage; `research/` 93–100% per module |
| Frontend Vitest | 68 passed; 91.6% statements, 94.4% lines |
| Playwright e2e | 9 passed (new `research.spec.ts`) |
| Lighthouse | Accessibility 100 on the Evidence page (signed in, claims loaded) |
| Audit | pip-audit and pnpm audit 0 vulnerabilities; bandit `-ll` clean; licences OK; gitleaks no leaks |

## What the results mean
The research pipeline (planner, scouts, checker, deduplication, contradictions, freshness, budgets,
concurrency, caching headers, resume, viewer, security) works end to end on the mock web and with a
fake model. Whether a real model reaches ≥ 40 claims, ≥ 90% verified, and stays under US$3 and 15
minutes is not yet measured: that needs the team's model and search keys (`eval/m4/research.py`).
