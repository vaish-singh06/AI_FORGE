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
  runs ||--o{ research_missions : "scouts (M4)"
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
| `runs` | One pipeline execution | `state` (CHECK, incl. M2 `AwaitingAnswers`/`Briefing`/`AwaitingBrief`), `resume_state`, `paused_reason` (`budget`/`user`/`error`/`idle`), `last_user_activity_at` (idle pause, M2), `size_override` (S/M/L, the user's size, M2), `auto_confirm_brief` ("Skip all" confirms the brief when built, M2), `fetch_budget` (default 150, 0–1000) / `fetches_used` (M3), `cost_usd`/`cost_cap_usd` NUMERIC, `version` |
| `run_inputs` | What the user gave for the idea (M2, ADR-013) | kind `text`/`link`/`file`, name, URL, media type, size, SHA-256, **extracted text only** (raw files are not kept), status `ready`/`refused`, error, truncated flag. Reached only through its run (FK cascade) |
| `run_events` | Append-only log streamed over SSE | bigint identity id = total order, `Last-Event-ID` |
| `jobs` | Worker queue | partial unique index: one queued/running job per run+stage |
| `artifacts` → `artifact_versions` | Stage outputs | versions immutable JSONB + `schema_version` + SHA-256 |
| `gate_decisions` | Human approvals | leaving a gate state requires a row |
| `snapshots` → `snapshot_paragraphs` | Clean page text (M3, ADR-014) | `id` = SHA-256 of `text` (CHECK hex-64), `word_count`; paragraphs `(snapshot_id, n)` with char offsets: what citations point to (`<sha>#p7`) |
| `sources` | One fetch of a public page: a **shared cache**, not owned by a run (M3) | URL, `normalised_url`, final URL, `fetched_at`, status `ok`/`unavailable` + reason, title, author, `published_at` + `date_source` (or `unknown`), extractor, tier `T1`–`T4` + matching rule, snapshot. Reused for 7 days. Never holds uploads or M2 inputs |
| `run_sources` | A run uses a source (M3) | unique `(run_id, normalised_url)`: one fetch per URL per run; `cached` flag. A user reaches sources and snapshots only through their own runs |
| `search_calls` | Search cost ledger (M3) | user, run (optional), provider, **query hash only**, result count, latency, cost, ok, fallback reason |
| `claims`, `claim_sources`, `contradictions` | Evidence store (M4, ADR-015) | claim: mission, kind, status, confidence, best tier, stale/undated/contradicted flags, `merged_into`, idempotency key; source: `snapshot_id` (SHA) + `paragraphs[]` + quote + match offsets/score; contradiction: ordered pair, reason, rule or model |
| `research_missions` | One row per scout (M4) | plan (questions, queries), budget and spend (USD, pages, tokens), status, last committed round (resume checkpoint) |
| `plans`, `phases`, `acceptance_criteria`, `service_requirements`, `exports` | Plan structure and export (M8–M10) | |
| `llm_calls` | Every gateway call | provider, model, tokens, cost, latency, stop reason, mode, outcome |
| `provider_credentials` | A user's own provider key (ADR-012) | `kind` (`model`/`search`/`extract`, M3), provider, label, base URL, AES-GCM key ciphertext, last-4 hint, status, model list. `runs` snapshot `provider`, `model` and prices |

Deleting a project cascades to everything under it (M11 delete-project feature).
