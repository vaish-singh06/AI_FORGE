# M1 — Platform skeleton, data model and contracts: implementation plan

Status: **Approved to implement directly (user instruction, 2026-12-05).** Defaults in §1 apply
unless the team changes them with an ADR.
Roadmap: M1 (W3–W5). Depends on: M0 (on `main`, `e9464e0`).

**Goal (roadmap):** a run can be created, pass through every pipeline stage using stub agents,
survive a restart and show live progress in the browser. Every LLM call goes through one
gateway that logs cost and supports replay.

## 0. How this plan works

Same rules as M0:
- Phases run in order. **A phase starts only when every acceptance criterion (AC) of the
  previous phase passes**, with evidence in `docs/m1/evidence.md`.
- Every phase ends green on `make lint typecheck test` (and `make e2e` from P7), with backend
  coverage ≥ 80% overall and **≥ 70% on `pipeline/` and `gateway/`** (AC-M1.10).
- Security baseline (`docs/security/SECURITY-BASELINE.md`) applies to every line; §5 lists what M1 adds.
- One commit (or small stack) per phase: `type(scope): … (M1 Pn)`.
- Items needing people or money (real API call, team review) are marked **[external]** and do not
  block later engineering phases; they block only the M1 exit (P9).

## 1. Decisions (defaults, recorded as ADRs in P0)

| # | Question | Default | Why |
|---|---|---|---|
| D1 | Sessions | **Server-side sessions** in a `sessions` table; opaque random token (256-bit) in cookie `forge_session` (`HttpOnly; Secure`* `; SameSite=Lax; Path=/`), only its SHA-256 hash stored | Revocable at logout; no JWT pitfalls (ASVS V7). *`Secure` off only for `APP_ENV=local` over http |
| D2 | CSRF | **Double-submit token**: cookie `forge_csrf` (readable) + `X-CSRF-Token` header on every unsafe method; compared in constant time; plus `SameSite=Lax` and Origin check | Works with SPA + same-origin API |
| D3 | Accounts | **No public sign-up in M1.** Users created by CLI `python -m forge.cli create-user` (admin) | Smallest attack surface; sign-up is an M11 feature |
| D4 | Password hashing | **Argon2id** (`argon2-cffi`, library defaults), min length 12, max 128; rehash on login if parameters change | Baseline §4 |
| D5 | Login throttling | Per-account and per-IP counters in Postgres (`login_attempts`), exponential backoff after 5 failures, generic error | No Redis needed |
| D6 | Worker | Separate process `python -m forge.worker`, new Compose service; jobs claimed with `SELECT … FOR UPDATE SKIP LOCKED` | Roadmap; no broker |
| D7 | Live events | **SSE** endpoint reading `run_events` with `id > last_event_id` every 0.5 s (supports `Last-Event-ID`); frontend falls back to polling every 3 s | Roadmap risk fallback; simple, restart-safe |
| D8 | Contracts location | `backend/src/forge/contracts/` (roadmap says `backend/models/contracts/`; adapted to the M0 package layout) | One package |
| D9 | Prompts | `prompts/<agent>.md`, YAML front matter (`version`, `max_tokens`, `effort`). **Superseded in part by ADR-012:** prompts no longer name a model | Roadmap |
| D10 | Gateway modes | `LLM_MODE = live \| record \| replay \| stub`; default **stub** locally and in CI; `replay` in CI tests; `live`/`record` only with a user's provider key (ADR-012) | No key needed to develop; CI never calls a provider |
| D11 | Money | `Decimal` everywhere, stored as `NUMERIC(12,6)` USD; prices per run (catalogue or user-entered, ADR-012) | No float rounding in cost caps |
| D12 | ADR numbers | Roadmap's "ADR-004 (data model)" becomes **ADR-009**; auth = ADR-010; gateway = ADR-011 | M0 used 001–008 |

## 2. M1 objectives → phases

| Objective (roadmap) | Phase |
|---|---|
| O1 Database schema for all core entities | P0 |
| O2 Pydantic contracts with `schema_version`, exported as JSON Schema | P2 |
| O3 State machine with checkpoints and blocking gates | P3 |
| O4 Worker: retries, stale-job recovery, resume after restart | P4 |
| O5 LLM gateway: logging, cost cap, safe retries, record/replay | P5 |
| O6 API: login, runs, live events, artifacts, gates, cancellation | P1 (auth), P6 |
| O7 Web shell: login, project list, new-idea form, live run page | P7 |
| O8 First measurement of cost and time per LLM call | P8 (revised: local open model, no vendor key) |
| Added: provider-neutral gateway, bring-your-own-key (ADR-012) | P10, P11 |

## 3. Target layout added in M1

```
backend/src/forge/
  auth/            passwords.py, sessions.py, csrf.py, throttle.py, deps.py
  contracts/       base.py, intake.py, research.py, dossier.py, design.py, documents.py,
                   plan.py, services.py, export.py, events.py, registry.py
  db/models/       users.py, projects.py, runs.py, jobs.py, artifacts.py, evidence.py,
                   gates.py, planning.py, exports.py, llm.py
  pipeline/        states.py (transition table), stages.py, service.py (run ops),
                   events.py, checkpoints.py
  worker/          __main__.py, loop.py, jobs.py
  gateway/         client.py, prompts.py, pricing.py, cost.py, fixtures.py, errors.py
  agents/stubs/    one stub per stage
  api/v1/          auth.py, projects.py, runs.py, events.py (SSE), artifacts.py, gates.py
  cli.py           create-user, export-schemas
prompts/           <agent>.md  (front matter + prompt)
fixtures/llm/      <request-hash>.json  (recorded responses, committed)
docs/schemas/      <Contract>.schema.json
frontend/src/
  pages/           Login, Dashboard, NewIdea, Run
  features/auth, features/runs  (hooks, api calls)
```

## 4. Phases

### P0 — Data model and migration v1

**Tasks**
1. ER diagram (Mermaid) in `docs/architecture/data-model.md`, trimmed from blueprint §10; ADR-009.
2. SQLAlchemy models for: `users, sessions, login_attempts, projects, runs, run_events, jobs,
   artifacts, artifact_versions, sources, snapshots, claims, claim_sources, contradictions,
   gate_decisions, plans, phases, acceptance_criteria, service_requirements, exports, llm_calls`.
   - UUID PKs, `created_at/updated_at` UTC, FKs with explicit `ON DELETE` (project delete cascades — M11),
     `CHECK` constraints for enums (stored as text + check, not PG enums, to keep migrations simple),
     indexes on every FK and on `(run_id, id)` for events, partial index on runnable jobs.
   - `runs`: `state`, `paused_reason`, `failed_reason`, `cost_usd NUMERIC(12,6)`, `cost_cap_usd`,
     `current_stage`, `version` (optimistic lock).
   - `artifacts` (one per run+kind) → `artifact_versions` (immutable JSONB content, `schema_version`,
     `content_sha256`).
   - `jobs`: `id, run_id, stage, status, attempts, max_attempts, run_after, locked_at, locked_by, error`;
     unique `(run_id, stage)` for active jobs → no duplicate stage execution.
   - `llm_calls`: run, agent, model, prompt_version, request_hash, input/output/cache-read/cache-write
     tokens, cost, latency_ms, stop_reason, mode, error.
3. Migration `0002_core_schema` (autogenerate, then reviewed by hand); grants for `forge_app`
   (DML only) and `forge_readonly` (SELECT) via default privileges from M0.
4. Integration tests: upgrade/downgrade cycle; constraint tests (bad state rejected, cascade works).

**Acceptance criteria**
| ID | Criterion |
|---|---|
| AC-P0.1 | `alembic upgrade head` creates all tables listed; downgrade → upgrade cycle passes |
| AC-P0.2 | `forge_app` can SELECT/INSERT/UPDATE/DELETE the new tables but cannot ALTER/DROP them |
| AC-P0.3 | Invalid enum values and orphan FKs are rejected by the database (tests) |
| AC-P0.4 | ER diagram and ADR-009 committed |

### P1 — Authentication and authorisation

**Tasks**
1. `auth/passwords.py` (Argon2id, length rules, `needs_rehash`), `auth/sessions.py` (create, look up by
   hash, rotate on login, revoke, idle 12 h / absolute 7 d), `auth/csrf.py`, `auth/throttle.py`.
2. Endpoints: `POST /api/v1/auth/login`, `POST /api/v1/auth/logout`, `GET /api/v1/auth/me`.
   Generic "invalid email or password"; same timing for unknown users (dummy hash).
3. Dependency `current_user` (401 problem details if missing/expired); CSRF dependency on all unsafe methods.
4. Authorisation helper `get_owned_or_404(model, id, user)` — **404, not 403**, for other users' resources
   (no existence leak). Used by every resource endpoint from P6.
5. CLI `create-user` (prompts for password, never as an argument).
6. Tests: hash/verify/rehash, login success/failure/lockout, cookie flags, CSRF missing/wrong → 403,
   session expiry, logout revokes server-side.

**Acceptance criteria**
| ID | Criterion |
|---|---|
| AC-P1.1 | Login sets `forge_session` with `HttpOnly`, `SameSite=Lax` (and `Secure` outside local); only a hash is stored |
| AC-P1.2 | 6th wrong password within the window → 429 with `Retry-After`; correct password then still delayed |
| AC-P1.3 | Unsafe request without a valid CSRF token → 403 |
| AC-P1.4 | After logout the old cookie gets 401 |
| AC-P1.5 | Passwords stored only as Argon2id hashes; no password or token in logs (test) |

### P2 — Contracts and JSON Schemas

**Tasks**
1. `contracts/base.py`: `Contract` base (`schema_version: Literal["x.y"]`, `extra="forbid"`, frozen).
2. One contract per stage artifact: `IntakeBrief` (Clarifying), `ResearchFindings` (Researching),
   `ResearchDossier` (Synthesising), `DesignOptions` (Designing), `DocumentSuite` (Documenting),
   `ImplementationPlan` (Planning), `ServiceRunbook` (Provisioning), `ExportManifest` (Exporting),
   plus `RunEvent` and `GateDecision`. Fields follow the roadmap/blueprint at skeleton depth; later
   milestones bump `schema_version`.
3. `contracts/registry.py`: stage → contract class; `validate_artifact(kind, data)`.
4. `python -m forge.cli export-schemas` → `docs/schemas/*.schema.json`; CI drift check like the API client.

**Acceptance criteria**
| ID | Criterion |
|---|---|
| AC-P2.1 | Every contract has `schema_version` and rejects unknown fields (tests) |
| AC-P2.2 | `docs/schemas/` has one JSON Schema per contract; CI fails if out of date (AC-M1.9) |

### P3 — Pipeline state machine and run service

**Tasks**
1. `pipeline/states.py`: `RunState` enum; **one transition table**; `assert_transition(a, b)` raises
   `IllegalTransition`. Pause/resume, cancel from any non-terminal state, fail from any active stage.
2. Stage order: Clarifying → Researching → Synthesising → **AwaitingGateA** → Designing → **AwaitingGateB**
   → Documenting → Planning → Provisioning → **AwaitingGateC** → Exporting → Delivered.
3. `pipeline/service.py`: `create_run`, `start_run`, `complete_stage` (**artifact version + checkpoint +
   next state + next job + event in one transaction**, row-locked with `SELECT … FOR UPDATE`),
   `decide_gate` (approve → next stage; reject → back to the stage before with feedback),
   `pause`, `resume`, `cancel`, `fail`, `retry_from_failed`.
4. Gate rule: leaving `AwaitingGateX` requires a `gate_decisions` row for that gate and run.
5. Events: `stage_started, progress, stage_completed, gate_waiting, gate_decided, cost_update,
   paused, resumed, cancelled, error, retrying`.
6. Unit tests over the whole table (every allowed and a sample of disallowed pairs); integration test of
   the transactional checkpoint.

**Acceptance criteria**
| ID | Criterion |
|---|---|
| AC-P3.1 | Every transition not in the table raises; e.g. Planning before Gate B → error (AC-M1.3) |
| AC-P3.2 | A gate state cannot advance without a decision row |
| AC-P3.3 | Artifact, checkpoint and next state are committed together or not at all (failure-injection test) |

### P4 — Job worker

**Tasks**
1. `worker/jobs.py`: `claim_next()` with `FOR UPDATE SKIP LOCKED` on `status='queued' AND run_after<=now()`;
   heartbeat updates `locked_at`; `release_stale(older_than=10 min)` puts them back with an event `resumed`.
2. `worker/loop.py`: poll loop, graceful shutdown on SIGTERM/SIGINT (finish current call, then stop),
   checks run state before and after each stage (cancelled/paused → stop without writing).
3. Retries: 3 attempts, backoff 2 s / 8 s / 30 s with jitter; after the last → run `Failed` with error.
4. Idempotency: `complete_stage` refuses if the run is no longer in that stage (stale worker) → no duplicate output.
5. Compose service `worker` (same image, different command, non-root, read-only); `make worker`.
6. Stub delay setting `STUB_STAGE_DELAY_S` for TC-M1.2.

**Acceptance criteria**
| ID | Criterion |
|---|---|
| AC-P4.1 | Two workers never run the same job (concurrency test) |
| AC-P4.2 | Kill -9 the worker mid-stage, restart → run resumes from the last finished stage, one artifact version per stage (AC-M1.2) |
| AC-P4.3 | A stage that throws is retried 3 times, then the run is Failed with the error; retry endpoint resumes it (TC-M1.8) |
| AC-P4.4 | Cancel → state Cancelled within 5 s; worker writes nothing more for that run (TC-M1.7) |

### P5 — LLM gateway and stub agents

**Tasks**
1. `gateway/prompts.py`: load `prompts/<agent>.md`, validate front matter (model allow-list, `max_tokens`, `effort`).
2. `gateway/pricing.py` + `cost.py`: `Decimal` prices per MTok for input / output / cache write / cache read;
   pre-call worst-case estimate (input estimate + `max_tokens`) and post-call actual.
3. `gateway/client.py` `call(agent, run_id, messages, documents=None, output_schema=None)`:
   - **budget check before every call**: `run.cost_usd + estimate > run.cost_cap_usd` → raise `BudgetExceeded`
     → run `Paused` with reason `budget` (AC-M1.5);
   - live: Anthropic SDK, streaming, `thinking: adaptive`, timeouts; SDK retries off, own retry (3, backoff)
     on 429/5xx/connection errors only;
   - `stop_reason` `refusal` / `max_tokens` → explicit `LLMRefused` / `LLMTruncated` errors;
   - writes `llm_calls` row (success or error) and adds cost to the run atomically, emits `cost_update`;
   - output schema → validate the JSON output; invalid → `LLMSchemaError` (one repair retry max).
4. `gateway/fixtures.py`: request hash = SHA-256 of canonical JSON (model, prompt version, system, messages,
   documents, schema, max_tokens); **record** writes `fixtures/llm/<hash>.json` (no key, no headers);
   **replay** reads it and **raises if missing**; replay sets a socket guard in tests (no network).
5. Only `gateway/` may import `anthropic` — enforced by a Ruff banned-import rule (`TID251`) elsewhere.
6. `agents/stubs/`: one per stage, returns schema-valid fake content, optional delay / forced failure.
7. Prompts for each stage agent at version `0.1.0` (placeholders until M2+).
8. Tests: cost maths (table-driven), budget pause, retry policy, refusal/truncation, record→replay determinism,
   replay-missing error, no-network replay.

**Acceptance criteria**
| ID | Criterion |
|---|---|
| AC-P5.1 | Every gateway call writes an `llm_calls` row with model, prompt version, tokens, cost, latency, stop reason (AC-M1.4; real call in P8) |
| AC-P5.2 | Next call over the cap → run Paused, reason `budget`, no API request made (AC-M1.5) |
| AC-P5.3 | Replay reproduces recorded output byte-for-byte with networking disabled; missing fixture fails loudly (AC-M1.6) |
| AC-P5.4 | `anthropic` imported outside `gateway/` fails lint |

### P6 — API endpoints

**Tasks** (all under `/api/v1`, all require a session, all ownership-checked, all problem-details errors)
- `GET/POST /projects`, `GET /projects/{id}`
- `POST /projects/{id}/runs` (idea text 20–4000 chars), `GET /runs/{id}`, `GET /projects/{id}/runs`
- `GET /runs/{id}/events` (**SSE**, `Last-Event-ID`, heartbeat comment every 15 s) and `GET /runs/{id}/events?after=` (JSON, polling fallback)
- `GET /runs/{id}/artifacts`, `GET /runs/{id}/artifacts/{kind}` (latest version)
- `POST /runs/{id}/gates/{A|B|C}` `{decision: approve|reject, comment}`
- `POST /runs/{id}/cancel`, `POST /runs/{id}/resume`, `POST /runs/{id}/retry`
- Rate limit on run creation (5 per user per hour, settings-driven).
- Nginx: SSE location with `proxy_buffering off`.
- Regenerate OpenAPI + TS client.

**Acceptance criteria**
| ID | Criterion |
|---|---|
| AC-P6.1 | User B gets 404 for every endpoint on user A's project/run (parametrised test) (AC-M1.8) |
| AC-P6.2 | SSE delivers a new event within 2 s; reconnect with `Last-Event-ID` gets no duplicates |
| AC-P6.3 | OpenAPI page lists every endpoint with request/response schemas; client regenerated, drift check green |

### P7 — Web shell

**Tasks**
1. Routing with auth guard; pages: Sign in, Dashboard (projects + recent runs), New idea, Run.
2. HTTP client: `credentials: 'same-origin'`, CSRF header from cookie on unsafe methods, 401 → sign-in.
3. Run page: stage stepper (12 stages + gates), live event log (SSE with polling fallback),
   cost counter, artifact links (JSON viewer, escaped), gate buttons (approve/reject with comment),
   Cancel / Resume / Retry buttons by state.
4. Accessible (labels, focus, live region for events), no `dangerouslySetInnerHTML`, CSP unchanged.
5. Vitest for hooks/components; Playwright e2e: sign in → new idea → approve A/B/C → Delivered (TC-M1.1).

**Acceptance criteria**
| ID | Criterion |
|---|---|
| AC-P7.1 | e2e: stub run reaches Delivered through the UI with gates approved (AC-M1.1, TC-M1.1) |
| AC-P7.2 | Stage change appears on the run page within 2 s without refresh (AC-M1.7) |
| AC-P7.3 | Lighthouse accessibility ≥ 95 on all four pages; no CSP violations |

### P8 — Real-call measurement **[external: Anthropic key]**

1. `scripts/smoke_llm.py`: one real call to `claude-opus-5-5` through the gateway in `record` mode; prints
   cost and latency from the `llm_calls` row; then the same in `replay` with networking off (TC-M1.5).
2. TC-M1.4 with cap US$0.01.
3. Record results in `docs/m1/measurements.md` (O8) and revisit ADR-001's per-run cap.

**Acceptance criteria:** AC-P8.1 one real `llm_calls` row recorded with all fields; AC-P8.2 TC-M1.4 and TC-M1.5 pass.

### P10 — Provider-neutral gateway and bring-your-own-key (backend) [added 2026-12-05, ADR-012]

Reason: the product must not depend on one model or provider. This replaces the Anthropic-only gateway
before any M2 agent makes a real call.

**Tasks**
1. `gateway/providers/`: neutral `LLMRequest` / `ProviderResponse`; adapters `anthropic` (SDK) and
   `openai_compatible` (httpx); preset catalogue (Anthropic, OpenAI, xAI, Gemini, Groq, Mistral, DeepSeek,
   OpenRouter, Together, Ollama, custom); known prices marked `verify`.
2. `core/secrets.py`: AES-256-GCM encryption bound to user + provider; `CREDENTIAL_ENCRYPTION_KEY` setting.
3. Migration `0003_provider_credentials`: `provider_credentials` table; run snapshot columns
   (`credential_id`, `provider`, `model`, prices); `llm_calls.provider`.
4. Gateway refactor: target resolved from the run (or passed explicitly); budget and cost use run prices;
   prompts lose `model`; fixtures keyed by provider + model; remove `ANTHROPIC_API_KEY`.
5. API: `GET /providers`, `GET/POST /credentials`, `POST /credentials/{id}/refresh`,
   `DELETE /credentials/{id}`; `POST /projects/{id}/runs` takes `credential_id`, `model` and optional prices
   (required in live/record mode); `RunOut` shows provider and model.
6. SSRF guard for custom base URLs (`CUSTOM_PROVIDER_HOSTS`, https otherwise, no redirects).

**Acceptance criteria**

| ID | Criterion |
|---|---|
| AC-P10.1 | Saving a credential validates it by listing models; a bad key → 422 and nothing stored |
| AC-P10.2 | Keys are encrypted at rest (no plaintext in DB), bound to user + provider, never returned by the API |
| AC-P10.3 | The same agent call works through both adapters (tests with mocked HTTP); stop reasons and usage normalised |
| AC-P10.4 | Live/record run without a model → 422; run cost uses the run's price snapshot; cap still pauses before any request |
| AC-P10.5 | Custom base URL to a non-allowed host or private address → refused; a user cannot use another user's credential (404) |
| AC-P10.6 | No vendor SDK imported outside `gateway/providers/` (lint) |

### P11 — Model providers UI

**Tasks**: "Model providers" page (add key → validate → see models; refresh; delete); New idea page:
choose provider credential and model, enter a price if unknown; run page shows provider and model.

**Acceptance criteria**

| ID | Criterion |
|---|---|
| AC-P11.1 | A user adds a provider key in the UI, sees its models, and starts a run with a chosen model (e2e) |
| AC-P11.2 | Lighthouse accessibility ≥ 95 on the new page; unit coverage stays ≥ 80% |

### P8 (revised) — Real-call measurement without a vendor key

A real model runs locally (Ollama, Compose profile `local-llm`) behind the `openai_compatible` adapter. This
proves a real end-to-end call with no vendor account. A vendor key, when the team has one, uses the same script.
`scripts/smoke_llm.py` takes the provider, model, key and base URL from the environment.

### P9 — M1 exit review

1. Run TC-M1.1–TC-M1.8, log in `docs/m1/test-log.md`; fill evidence; coverage report for `pipeline/` and `gateway/` ≥ 70%.
2. Update threat model (sessions, SSE, worker) and ASVS checklist rows V6/V7/V8 to ✅ with evidence.
3. Retro; tag `v0.1.0-m1` on `main` after review.

**Acceptance criteria:** every AC above and AC-M1.1–AC-M1.10 passed and logged.

## 5. Security additions in M1

| Area | Requirement | Enforced by |
|---|---|---|
| Auth | Argon2id, throttling, generic errors, server-side sessions, rotation, logout revocation | P1 tests |
| CSRF | Double-submit + SameSite + Origin check | P1 tests |
| Authorisation | Ownership on every resource; 404 for others' | P6 parametrised test |
| LLM | Single gateway (lint-enforced), cost cap before every call, fixtures contain no secrets, untrusted content as documents | P5 tests, Ruff TID251 |
| Worker | Non-root container, no extra privileges, DB role `forge_app` | Compose, Trivy |
| Logs | No idea text / prompts / outputs at INFO; LLM payloads only in fixtures and DB | redaction tests |
| DoS | Body limit (M0), run-creation rate limit, SSE connection idle timeout | P6 tests |

## 6. Order and effort

P0 (1 d) → P1 (1.5 d) → P2 (0.5 d) → P3 (1.5 d) → P4 (1.5 d) → P5 (2 d) → P6 (1.5 d) → P7 (2.5 d) → P8 (0.5 d) → P9 (1 d). Added after P9's first pass: P10 (2 d) → P11 (1.5 d) → P8 revised (0.5 d) → P9 refresh.
