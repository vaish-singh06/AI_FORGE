# M1 exit review

Date: 2026-12-05 · Branches: `m1/p0-*` … `m1/p10-providers` (stacked) ·
Status: **All M1 acceptance criteria pass.** Closing needs only a green GitHub CI run and team review
before the tag `v0.1.0-m1`.

## Scope change during M1
FORGE is now **provider-neutral with bring-your-own-key** (ADR-012, phases P10 and P11). Any
provider works: Anthropic, OpenAI, xAI Grok, Gemini, Groq, Mistral, DeepSeek, OpenRouter, Together,
a local Ollama model, or any OpenAI-compatible endpoint. A user adds their own key. FORGE validates
it, lists the models it can use, stores it encrypted, and runs with the model the user chooses. There
is no server-wide model key. That removed the M1 blocker on an Anthropic key: the real-call phase
(P8) ran against a real local open model.

## Acceptance criteria (roadmap)

| AC | Criterion | Status | Evidence |
|---|---|---|---|
| AC-M1.1 | Stub run Draft → Delivered with gates; every stage writes a schema-valid artifact | ✅ | TC-M1.1 |
| AC-M1.2 | Worker killed mid-run resumes from last finished stage, no duplicates | ✅ | TC-M1.2 (SIGKILL, live) |
| AC-M1.3 | Disallowed transitions rejected | ✅ | AC-P3.1, TC-M1.3 |
| AC-M1.4 | Every real LLM call writes a complete `llm_calls` row | ✅ | AC-P8.1 (real local model), AC-P10.3 |
| AC-M1.5 | Next call over the cap → Paused, reason `budget` | ✅ | TC-M1.4 live; worker test |
| AC-M1.6 | Replay reproduces outputs exactly, no network | ✅ | TC-M1.5 live (sockets blocked) |
| AC-M1.7 | Run page shows stage change within 2 s without refresh | ✅ | SSE lag ≤ 0.19 s; Playwright with no reload |
| AC-M1.8 | A user cannot open another user's run | ✅ | 13-endpoint test, TC-M1.6; credentials too (AC-P10.5) |
| AC-M1.9 | JSON Schemas for every contract in `docs/schemas/` | ✅ | AC-P2.2 |
| AC-M1.10 | Pipeline and gateway coverage ≥ 70% | ✅ | pipeline 96–100%, gateway 82–100%, total 93% |

Added ACs (P10, P11): AC-P10.1–6 and AC-P11.1–2 all pass (`evidence.md`).

## Final verification (2026-12-05)
- Backend: 203 tests pass, 93% coverage. Frontend: 40 tests pass, 98% lines. Playwright: 5/5 pass.
- Lighthouse accessibility: 100 on every page.
- `make audit`: 0 known vulnerabilities after upgrading `cryptography` to 51.0.1; bandit clean;
  licences OK; gitleaks 0 leaks in history.
- Lint and type checks are green.
- Trivy runs in CI (`security.yml`); it is not installed locally.

## Security
- ASVS: V2, V3 (cookies), V6 (partial: breached-password check deferred to self-signup), V7, V8,
  V11 (AES-GCM key storage), V13 (partial: custom provider URLs) and V16.
- Threat model: T9–T13 (sessions, SSE, worker, stored provider keys, SSRF via provider URL).

## What remains before the tag

| # | Item | Who |
|---|---|---|
| 1 | Green CI on GitHub for the pushed branch | Automatic after push |
| 2 | Team review of the exit review, retrospective, ADR-012 and security docs | Team |
| 3 | Decide TC-M1.8 wording (3 attempts vs 3 retries) | Team |
| 4 | Measure cost per call on a capable cloud model when someone adds a key (`smoke_llm.py`); revisit ADR-001's cap after M4 | Team (not blocking) |
