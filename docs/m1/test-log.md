# M1 manual test log

Format from the roadmap appendix A5. One row per execution; failed runs stay in the log.
Live runs used the Compose stack through Nginx (`localhost:5173`) with throwaway users from
`scripts/e2e-user.sh`. TC-M1.2 shortened the stale-job timeout to 15 s with a Compose override, used only for that test.

| ID | Linked AC | Preconditions | Steps | Expected result | Actual result | Status | Evidence | Tester and date |
|---|---|---|---|---|---|---|---|---|
| TC-M1.1 | AC-M1.1 | Stack up, stub agents | Sign in, type "test idea", start the run, approve Gates A, B, C | Delivered; every stage shows an artifact link | Playwright `run.spec.ts`: Delivered, plan artifact opens, no CSP violations; 4/4 e2e pass | Pass | `make e2e` output | Claude, 2026-12-05 |
| TC-M1.2 | AC-M1.2 | `STUB_STAGE_DELAY_S=10`, stale after 15 s | Start run; during stage 3 (Synthesising) `docker compose kill -s SIGKILL worker`; restart | Continues from last finished stage; "resumed" event | Events: Clarifying ✓, Researching ✓, Synthesising attempt 1 → `resumed` "Worker lost during Synthesising" → attempt 2 ✓ → AwaitingGateA. Artifacts each at version 1 (no duplicates) | Pass | driver output | Claude, 2026-12-05 |
| TC-M1.3 | AC-M1.3 | Stub agents | Start a run; leave Gate A unanswered 2 min | Stays AwaitingGateA; no later stage | After 120 s: AwaitingGateA, 0 new events | Pass | driver output | Claude, 2026-12-05 |
| TC-M1.4 | AC-M1.5 | Real model (Ollama, qwen2.5:0.5b) | Cap US$0.01, next call priced US$10/50 per M tokens (`smoke_llm.py` step 3) | Refused before any request; cost matches `llm_calls` | "Next call (up to US$0.101010) would exceed the cap: spent US$0.000000 of US$0.010000"; adapter never called; run cost unchanged; worker → Paused(budget) in `test_worker_pauses_run_on_budget` | Pass | smoke output, `measurements.md` | Claude, 2026-12-05 |
| TC-M1.5 | AC-M1.6 | Real model (Ollama) | `smoke_llm.py`: record a real call; block all sockets; replay | Same output, no network error | Real call 3.3 s, 40/24 tokens, stop `end`; replay with `socket.connect` disabled returned identical text, cost US$0 | Pass | smoke output | Claude, 2026-12-05 |
| TC-M1.6 | AC-M1.8 | Users A and B | A creates a run; B opens its URLs and tries cancel | Not found / forbidden | B: GET run, events, artifacts → 404 "Not found"; POST cancel → 404; A's run unaffected (Clarifying) | Pass | driver output; `test_other_user_gets_404_everywhere` | Claude, 2026-12-05 |
| TC-M1.7 | AC-P4.4 | `STUB_STAGE_DELAY_S=10` | Start a run; press Cancel during Researching | Cancelled within 5 s; worker stops | Cancelled 0.02 s after the request; 0 new events and no new artifacts in the next 15 s | Pass | driver output | Claude, 2026-12-05 |
| TC-M1.8 | AC-P4.3 | `STUB_FAIL_STAGES=Researching` | Start a run; then clear the failure and press Retry | Retries logged, then Failed with the error; Retry resumes from that stage | Researching attempts 1–3 (2 `retrying` events, backoff 2 s, 9 s), then Failed: "AgentError: stub_researching: forced failure". Retry → Researching attempt 1 → Synthesising → AwaitingGateA; Clarifying not rerun | Pass (see note) | driver output | Claude, 2026-12-05 |
| TC-M1.9 (added, ADR-012) | AC-P11.1 | Stack + mock OpenAI-compatible provider | Add a provider key in the UI (bad key, then good key), see models, start a run with the chosen model, delete the key | Bad key refused; models listed; key never shown; run shows the model | Playwright `providers.spec.ts` passed; key field cleared, page never contains the key | Pass | `make e2e` (5/5) | Claude, 2026-12-05 |

Note on TC-M1.8: the roadmap says "3 retries". The worker makes **3 attempts** (1 try + 2 retries,
`JOB_MAX_ATTEMPTS=3`), as AC-P4.3 specifies. If the team means 3 retries after the first try, set `JOB_MAX_ATTEMPTS=4`.

## Automated suites (same day)

| Suite | Result |
|---|---|
| Backend pytest (unit + integration) | 203 passed; coverage 93% total; `pipeline/` 96–100%, `gateway/` 82–100%, `worker/` 92–100% (excl. `__main__`) |
| Frontend Vitest | 40 passed; 98% lines |
| Playwright e2e | 5 passed |
| Lighthouse 12 | Accessibility 100 on /login, /, /new, /runs/:id, /settings/providers |
| Audit | pip-audit / pnpm audit 0 vulnerabilities (after cryptography 51.0.1), bandit clean, licences OK, gitleaks 0 |
