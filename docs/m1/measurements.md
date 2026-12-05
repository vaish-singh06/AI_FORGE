# M1 measurements (O8): cost and time per LLM call

Date: 2026-12-05 · Gateway: provider-neutral (ADR-012) · Mode: `record` / `live`

## Real call without a vendor key (P8 revised)

| Item | Value |
|---|---|
| Provider / adapter | Ollama 0.12.3 (local, Compose profile `local-llm`) / `openai_compatible` |
| Model | `qwen2.5:0.5b` (397 MB open model) on the developer laptop (Apple silicon, Docker) |
| Agent / prompt | `smoke` v0.1.0, `max_tokens` 2000, one short question |
| First call (cold model) | 3,283 ms · 40 input / 24 output tokens · stop `end` · US$0 |
| Five warm calls | 996, 1915, 2526, 1982, 773 ms (median **1.9 s**) · 24–56 output tokens |
| Replay of the recorded call | identical text, sockets blocked, US$0 |
| Budget check (cap US$0.01, priced US$10/50 per M tokens) | refused before any request: worst case US$0.101 > cap |

The `llm_calls` row has every field AC-M1.4 needs: provider, model, prompt version, tokens, cost,
latency, stop reason, attempts and outcome.

## What this does and does not tell us
- It proves a **real model call end to end** through the same code path every provider uses: request,
  normalised response, cost, `llm_calls` row, fixture, offline replay and the pre-call budget check.
- A 0.5B local model is fast but **not good enough for FORGE's research and document stages**. Its
  sample answer was factually wrong. Output quality depends on the model the user picks.
- **Cost per run is not measured yet.** Local models cost US$0. Cloud costs depend on the user's
  provider and model. Measure with the first capable model a team member adds (same script:
  `SMOKE_PROVIDER=… SMOKE_MODEL=… SMOKE_API_KEY=…`). Then revisit ADR-001's default per-run cap
  (US$15) once M4 gives realistic token counts per run.
