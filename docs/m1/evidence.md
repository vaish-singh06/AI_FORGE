# M1 evidence

| AC | Result | Evidence | Date | By |
|---|---|---|---|---|
| AC-P0.1 | PASS | `0002_core_schema` creates all 21 tables (`test_all_tables_exist`); downgrade→upgrade cycle test passes | 2026-12-05 | Claude |
| AC-P0.2 | PASS | forge_app inserts rows (`test_app_role_can_write_rows`); `ALTER TABLE` → "must be owner" | 2026-12-05 | Claude |
| AC-P0.3 | PASS | bad state → `ck_runs_state_valid`; orphan FK → `fk_runs_project_id_projects`; duplicate email (case) and duplicate active job rejected; project delete cascades | 2026-12-05 | Claude |
| AC-P0.4 | PASS | `docs/architecture/data-model.md`, ADR-009 | 2026-12-05 | Claude |
| AC-P1.1 | PASS | `test_login_sets_secure_cookies_and_stores_only_hash`: HttpOnly + SameSite=Lax; DB holds 64-char SHA-256 ≠ token. `Secure` on outside local/test (`cookie_secure`) | 2026-12-05 | Claude |
| AC-P1.2 | PASS | `test_throttle_after_five_failures`: 6th → 429 + Retry-After; correct password still 429 | 2026-12-05 | Claude |
| AC-P1.3 | PASS | `test_csrf_required_on_unsafe_requests`: no token / wrong token / foreign Origin → 403 | 2026-12-05 | Claude |
| AC-P1.4 | PASS | `test_logout_revokes_server_side`: old cookie → 401; idle-expired session → 401 | 2026-12-05 | Claude |
| AC-P1.5 | PASS | `$argon2id$` hashes (unit test); `test_no_secrets_in_logs`: password, wrong password and token absent from logs | 2026-12-05 | Claude |
| P1 fix | DONE | Nginx appended client-supplied X-Forwarded-For while uvicorn trusted `*` → per-IP throttle spoofable. Nginx now overwrites with `$remote_addr` | 2026-12-05 | Claude |
| AC-P2.1 | PASS | `test_contracts.py`: all 8 contracts validate minimal content with `schema_version` "0.1"; unknown fields, wrong version, bad IDs rejected | 2026-12-05 | Claude |
| AC-P2.2 | PASS | `docs/schemas/` has 8 JSON Schemas; `test_committed_schemas_are_up_to_date` fails CI if stale (`make schemas`) | 2026-12-05 | Claude |
| AC-P3.1 | PASS | `test_states.py`: happy path allowed; 8 disallowed pairs raise incl. Planning before Gate B; `test_planning_before_gate_b_is_illegal` against DB | 2026-12-05 | Claude |
| AC-P3.2 | PASS | `test_gate_blocks_without_decision`: leaving AwaitingGateA without a decision → GateDecisionRequiredError; wrong gate refused | 2026-12-05 | Claude |
| AC-P3.3 | PASS | `test_checkpoint_is_atomic`: invalid content and a crash after the artifact insert both leave 0 artifact versions, job still running, state unchanged | 2026-12-05 | Claude |
| (AC-M1.1 service level) | PASS | `test_full_stub_path_to_delivered`: Draft → Delivered with 3 approvals, 8 schema-valid artifact versions | 2026-12-05 | Claude |
| AC-P4.1 | PASS | `test_two_workers_never_claim_the_same_job`: 6 concurrent claimers, 3 jobs → 3 distinct claims (SKIP LOCKED) | 2026-12-05 | Claude |
| AC-P4.2 | PASS | `test_crash_mid_stage_resumes_without_duplicates`: worker A dies holding Researching; B releases the stale job (event `resumed`), finishes; exactly 1 version per artifact, attempts=2 | 2026-12-05 | Claude |
| AC-P4.3 | PASS | `test_failing_stage_retried_then_failed_then_retry`: 3 attempts, 2 `retrying` events, run Failed with error; retry → completes | 2026-12-05 | Claude |
| AC-P4.4 | PASS | `test_cancel_stops_worker_and_writes_nothing`: cancel during a 5 s stub → worker stops < 5 s, 0 artifacts, job cancelled | 2026-12-05 | Claude |
| Compose | PASS | `worker` service: uid 10001, read-only/hardened, SIGTERM → `worker_stopped` | 2026-12-05 | Claude |
| AC-P5.1 | PASS (fake client) | `test_live_call_logs_everything_and_charges_run`: llm_calls row with model, prompt version, tokens, cost 0.0135, latency, stop reason; run cost and `cost_update` event updated. Real call: P8 | 2026-12-05 | Claude |
| AC-P5.2 | PASS | `test_budget_pause_makes_no_request` (0 requests, `budget` row) and `test_worker_pauses_run_on_budget` (run Paused, reason budget). Found & fixed: the budget row was rolled back with the raise | 2026-12-05 | Claude |
| AC-P5.3 | PASS | `test_record_then_replay_offline`: socket.connect patched to fail; replay returns identical text and usage, cost 0; missing fixture → ReplayMissingError; fixture has no key/headers | 2026-12-05 | Claude |
| AC-P5.4 | PASS | Ruff TID251: `import anthropic` in `forge/api` → "Only forge.gateway may call the Anthropic SDK" | 2026-12-05 | Claude |
| SDK check | DONE | `thinking`, `output_config.effort/format`, Usage cache fields and stop reasons verified against installed anthropic 2.17 | 2026-12-05 | Claude |
| AC-P6.1 | PASS | `test_other_user_gets_404_everywhere`: 13 endpoints (incl. SSE, gates, cancel/resume/retry) → 404 for user B; B's project list empty | 2026-12-05 | Claude |
| AC-P6.2 | PASS | Live via Nginx (Compose, 2 s stub stages): 8 events, max delivery lag 0.19 s. `test_sse_stream_and_resume_without_duplicates`: Last-Event-ID / `after` resume returns only later events | 2026-12-05 | Claude |
| AC-P6.3 | PASS | 20+ operations in OpenAPI with request/response models; client regenerated (`openapi.json`, `schema.d.ts`), typecheck green | 2026-12-05 | Claude |
| Coverage fix | DONE | `concurrency = ["greenlet","thread"]` — SQLAlchemy async lines after awaits were reported unrun; total now 92% | 2026-12-05 | Claude |
| AC-P7.1 | PASS | Playwright `run.spec.ts` (TC-M1.1): sign in → new idea → approve Gates A/B/C → Delivered → plan artifact opens; 4/4 e2e pass (6.3 s), throwaway user via `scripts/e2e-user.sh` | 2026-12-05 | Claude |
| AC-P7.2 | PASS | Same test has no reload: every state change arrives over SSE (AC-P6.2 lag ≤0.19 s); `useRunEvents` falls back to 3 s polling after 3 stream errors (unit-tested) | 2026-12-05 | Claude |
| AC-P7.3 | PASS | Lighthouse 12 accessibility 100 on /login, /, /new, /runs/:id (run page was 95: `role="log"` on `<ol>` broke list semantics — moved to wrapper). Zero CSP violations in Playwright; the only console error is the expected 401 from `/auth/me` while signed out. Frontend unit: 34 tests, 97.9% lines | 2026-12-05 | Claude |
| CI fix | DONE | TID251 (P5) also fired on the M0 standalone tools (`scripts/check_keys.py`, `eval/scripts/`, `spikes/`) in the workflow-hygiene job; scoped exemption added, CI lint command green | 2026-12-05 | Claude |
| AC-P8.1 | BLOCKED | `scripts/smoke_llm.py` written, lint/mypy clean; exits 2 with a clear message because `ANTHROPIC_API_KEY` is empty (Q10). Run once a key exists | 2026-12-05 | Claude |
| AC-P8.2 | PARTIAL | TC-M1.4 (cap → Paused, no request) and TC-M1.5 (replay offline) pass in `tests/integration/test_gateway.py` with a fake SDK client; real-call confirmation waits on the key | 2026-12-05 | Claude |
| AC-P9 tests | DONE | `docs/m1/test-log.md`: TC-M1.1/.2/.3/.6/.7/.8 pass live; TC-M1.4/.5 blocked on key | 2026-12-05 | Claude |
| AC-P9 security | DONE | ASVS V2/V3/V6(partial)/V7/V8/V16 and threat model T9–T11 updated with evidence | 2026-12-05 | Claude |
| AC-P9 exit | OPEN | `docs/m1/exit-review.md`: AC-M1.4–1.6 wait on the key; tag after push + team review | 2026-12-05 | Claude |
| AC-P10.1 | PASS | `test_add_key_validates_lists_models_and_hides_key`, `test_bad_keys_and_urls_store_nothing` (wrong key → 422 "rejected", nothing stored) | 2026-12-05 | Claude |
| AC-P10.2 | PASS | AES-256-GCM with user+provider bound AAD (`test_ciphertext_is_bound_to_its_context`); DB bytes contain no plaintext; API returns only last-4 hint; no master key → 503, never plaintext | 2026-12-05 | Claude |
| AC-P10.3 | PASS | Same `smoke` agent through Anthropic (fake SDK) and xAI (mock HTTP): stop reasons → end/max_tokens/refusal, usage and cost normalised; documents delimited for non-Anthropic; schema fallback when no native mode | 2026-12-05 | Claude |
| AC-P10.4 | PASS | Live mode without model → 422; unknown price → 422; run snapshots provider/model/prices; budget pause with xAI prices sends no request; worker → Paused(budget) | 2026-12-05 | Claude |
| AC-P10.5 | PASS | Custom URL to 10.x / 169.254.x / http-public refused; DNS to private → refused; user B gets 404 on A's credential and cannot start a run with it | 2026-12-05 | Claude |
| AC-P10.6 | PASS | Ruff TID251: `anthropic`/`openai` banned outside `forge/gateway/providers/` | 2026-12-05 | Claude |
| P10 suite | PASS | Backend 203 tests, 93% coverage; migration 0003 up/down/up clean | 2026-12-05 | Claude |
| AC-P11.1 | PASS | Playwright `providers.spec.ts` (TC-M1.9) against the stack + mock OpenAI-compatible provider: bad key refused, good key → models listed, key field cleared and never shown, run started with chosen model + entered price, key deleted. 5/5 e2e pass | 2026-12-05 | Claude |
| AC-P11.2 | PASS | Lighthouse a11y 100 on /settings/providers, /new, /runs/:id; Vitest 40 tests, 98% lines | 2026-12-05 | Claude |
| Bug fix | DONE | Header stayed signed out after login until reload (`qc.clear()` detached its subscription). Regression test fails before the fix, passes after | 2026-12-05 | Claude |
| Audit | PASS | pip-audit found 7 CVEs in cryptography 46.0.7 (pinned in P10); upgraded to 51.0.1 → 0 known vulnerabilities; pnpm audit, bandit, licences, gitleaks (26 commits) clean; 203 tests pass | 2026-12-05 | Claude |
| AC-P8.1 | PASS | Real call through the gateway to a local open model (Ollama 0.12.3, qwen2.5:0.5b, `openai_compatible` adapter): `llm_calls` row provider/model/prompt version/tokens 40-24/cost 0/latency 3283 ms/stop `end`/attempts 1. No vendor key (ADR-012) | 2026-12-05 | Claude |
| AC-P8.2 | PASS | TC-M1.4 (cap refuses before any request) and TC-M1.5 (record → replay with sockets blocked, identical) pass live; see `measurements.md` | 2026-12-05 | Claude |
