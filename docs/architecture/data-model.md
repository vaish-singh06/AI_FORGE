# Data model (M1 `0002_core_schema`; M1 `0003_provider_credentials`; M2 `0004_intake`)

Trimmed from the blueprint's §10 to what M1–M10 need. Decisions in [ADR-009](../adr/ADR-009-data-model.md).

```mermaid
erDiagram
  users ||--o{ sessions : has
  users ||--o{ projects : owns
  projects ||--o{ runs : has
  runs ||--o{ run_events : logs
  runs ||--o{ run_inputs : "idea text, links, files"
  runs ||--o{ jobs : schedules
  runs ||--o{ artifacts : produces
  artifacts ||--o{ artifact_versions : "immutable versions"
  runs ||--o{ gate_decisions : "A / B / C"
  runs ||--o{ llm_calls : costs
  users ||--o{ provider_credentials : owns
  provider_credentials |o--o{ runs : "used by"
  runs ||--o{ sources : cites
  sources ||--o{ snapshots : "fetched text"
  runs ||--o{ claims : makes
  claims ||--o{ claim_sources : "quoted span"
  snapshots ||--o{ claim_sources : contains
  runs ||--o{ contradictions : finds
  runs ||--o{ plans : plans
  plans ||--o{ phases : "ordered"
  phases ||--o{ acceptance_criteria : "testable"
  runs ||--o{ service_requirements : needs
  runs ||--o{ exports : packages
```

| Table | Purpose | Notes |
|---|---|---|
| `users`, `sessions`, `login_attempts` | Accounts, server-side sessions, throttling | email unique case-insensitively; only token hashes stored |
| `projects` | One idea owned by one user | ownership root for authorisation |
| `runs` | One pipeline execution | `state` (CHECK, incl. M2 `AwaitingAnswers`/`Briefing`/`AwaitingBrief`), `resume_state`, `paused_reason` (`budget`/`user`/`error`/`idle`), `last_user_activity_at` (idle pause, M2), `size_override` (S/M/L, the user's size, M2), `auto_confirm_brief` ("Skip all" confirms the brief when built, M2), `cost_usd`/`cost_cap_usd` NUMERIC, `version` |
| `run_inputs` | What the user gave for the idea (M2, ADR-013) | kind `text`/`link`/`file`, name, URL, media type, size, SHA-256, **extracted text only** (raw files are not kept), status `ready`/`refused`, error, truncated flag. Reached only through its run (FK cascade) |
| `run_events` | Append-only log streamed over SSE | bigint identity id = total order, `Last-Event-ID` |
| `jobs` | Worker queue | partial unique index: one queued/running job per run+stage |
| `artifacts` → `artifact_versions` | Stage outputs | versions immutable JSONB + `schema_version` + SHA-256 |
| `gate_decisions` | Human approvals | leaving a gate state requires a row |
| `sources`, `snapshots`, `claims`, `claim_sources`, `contradictions` | Evidence store (M3–M5) | citations point into stored snapshot text |
| `plans`, `phases`, `acceptance_criteria`, `service_requirements`, `exports` | Plan structure and export (M8–M10) | |
| `llm_calls` | Every gateway call | provider, model, tokens, cost, latency, stop reason, mode, outcome |
| `provider_credentials` | A user's own provider key (ADR-012) | provider, label, base URL, AES-GCM key ciphertext, last-4 hint, status, model list. `runs` snapshot `provider`, `model` and prices |

Deleting a project cascades to everything under it (M11 delete-project feature).
