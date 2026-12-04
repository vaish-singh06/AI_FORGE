# M1 exit review

Date: 2026-12-05 · Branches: `m1/p0-*` … `m1/p8-live-smoke` (stacked, local, not pushed) ·
Status: **Engineering complete locally except the real-call phase (P8); NOT yet closed.**
M1 closes (tag `v0.1.0-m1` on `main`) only when every AC-M1 row below is PASS and CI is green on GitHub.

## Acceptance criteria (roadmap)

| AC | Criterion | Status | Evidence |
|---|---|---|---|
| AC-M1.1 | Stub run Draft → Delivered with gates; every stage writes a schema-valid artifact | ✅ | TC-M1.1, AC-P3/P4 rows |
| AC-M1.2 | Worker killed mid-run resumes from last finished stage, no duplicates | ✅ | TC-M1.2 live (SIGKILL), AC-P4.2 |
| AC-M1.3 | Disallowed transitions rejected | ✅ | AC-P3.1, TC-M1.3 |
| AC-M1.4 | Every real LLM call writes a complete `llm_calls` row | 🟡 | Proven with a fake SDK client (AC-P5.1); **one real row needs the key (AC-P8.1)** |
| AC-M1.5 | Next call over the cap → Paused, reason `budget` | 🟡 | AC-P5.2 with fake client; **live TC-M1.4 needs the key** |
| AC-M1.6 | Replay reproduces outputs exactly, no network | 🟡 | AC-P5.3 with recorded fixture; **live TC-M1.5 needs the key** |
| AC-M1.7 | Run page shows stage change within 2 s without refresh | ✅ | SSE lag ≤ 0.19 s (AC-P6.2), Playwright with no reload |
| AC-M1.8 | A user cannot open another user's run | ✅ | 13-endpoint test, TC-M1.6 live |
| AC-M1.9 | JSON Schemas for every contract in `docs/schemas/` | ✅ | AC-P2.2 |
| AC-M1.10 | Pipeline and gateway coverage ≥ 70% | ✅ | pipeline 96–100%, gateway 97–100%, total 92% |

## Security
ASVS V2, V3 (cookies), V6 (partial: breached-password check deferred to self-signup), V7, V8 and V16
updated with evidence. Threat model adds T9 sessions, T10 SSE and T11 worker. See `docs/security/`.

## What blocks closing M1

| # | Item | Who | Unblocks |
|---|---|---|---|
| 1 | Anthropic key + budget in `.env` (Q10) | Team / owner | P8: run `cd backend && uv run --env-file ../.env python ../scripts/smoke_llm.py` → AC-M1.4–1.6, TC-M1.4/1.5, `measurements.md` |
| 2 | Push `m1/*` branches, open PR, green CI on GitHub | You (approval) | Tag `v0.1.0-m1` |
| 3 | Team review of this review, retro and security docs | Team | Closing M1 |
| 4 | Decide TC-M1.8 wording (3 attempts vs 3 retries) | Team | Test-log note |
