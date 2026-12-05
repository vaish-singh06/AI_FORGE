# ADR-011: Job worker and LLM gateway

- **Status:** Accepted (M1 plan); LLM gateway section superseded by ADR-012
- **Date:** 2026-12-05

## Worker
- Separate process `python -m forge.worker` (Compose service `worker`), same image as the API.
- Queue = `jobs` table. Claim with `SELECT … FOR UPDATE SKIP LOCKED`; heartbeat `locked_at` every 30 s;
  jobs without a heartbeat for 10 min are re-queued (event `resumed`). No message broker.
- 3 attempts with jittered backoff (2 s, 8 s, 30 s); then the run is `Failed` and can be retried.
- While an agent runs, the worker checks its job every second; cancel/pause marks the job cancelled and the
  worker abandons the stage. `complete_stage` refuses output for a stage the run has left.
- SIGTERM finishes the current job, then exits.

## LLM gateway
- `forge.gateway.client.Gateway` is the **only** code that imports `anthropic` (Ruff `TID251`).
- Prompts live in `backend/prompts/<agent>.md` with front matter `version, model, max_tokens, effort`
  (inside `backend/` so the image contains them). Models are allow-listed in `pricing.py`.
- Requests: streaming, `thinking: {type: adaptive}`, `output_config.effort` from the prompt, JSON schema via
  `output_config.format` (not combined with citations), documents as `document` blocks.
  Parameter names verified against the installed SDK (anthropic 2.17).
- **Budget check before every live/record call**: worst-case estimate (input chars/3 + `max_tokens`) added to
  the run's spend must stay ≤ cap, else `BudgetExceededError` → run `Paused` (reason `budget`), no request made.
- SDK retries off; the gateway retries 429 / 5xx / connection errors up to 3 times (honours `Retry-After`).
  `refusal` and `max_tokens` stop reasons are explicit errors.
- Every call, including failures and budget refusals, writes an `llm_calls` row; cost (Decimal) is added to the
  run atomically and a `cost_update` event is emitted.
- Modes (`LLM_MODE`): `stub` (default, no calls), `replay` (fixture or fail, never networks, costs 0),
  `record` (live + save fixture), `live`. CI uses stub/replay only and has no key.
- Fixtures `backend/fixtures/llm/<sha256>.json` are keyed by a hash of the whole request including the prompt
  version, hold only the response, and contain no key or headers.

## Consequences
Prompt edits invalidate fixtures by design (bump `version`, re-record). Prices must be kept current in one file.
