# M2 exit review

Date: 2026-12-05 · Branch: `m2/p0-contracts` (P0–P6) · Status: **built and merged; quality
criteria that need a capable model or human raters are open (owners below).** The tag
`v0.2.0-m2` waits for those and for team review.

## Acceptance criteria (roadmap)

| AC | Criterion | Status | Evidence |
|---|---|---|---|
| AC-M2.1 | Text, link and PDF inputs each produce a schema-valid draft brief | ✅ stubs · ⚠️ real model | AC-P1.1, AC-P2.1 (stubs); qwen2.5:7b briefs refused by FORGE's rules |
| AC-M2.2 | M/L ideas get 8–15 questions; S gets 3–5 | ✅ rule enforced · ⚠️ sizing on real ideas | AC-P2.2 validators; size override AC-P3.3 |
| AC-M2.3 | Every question names its decision and has a default | ✅ | `Question` contract, AC-P0.1, AC-P2.2 |
| AC-M2.4 | ≥ 80% of questions useful (two raters, 10 ideas) | ⏳ external | AC-P5.1 tooling ready; needs a capable model + 2 raters |
| AC-M2.5 | No question repeats the input (0 across 10 ideas) | ⏳ external | `score.py` duplicate flags + rater review |
| AC-M2.6 | Unstated facts only under assumptions / open questions | ✅ enforced in code | AC-P2.3 provenance check (real model refused when it breaks it) |
| AC-M2.7 | Confirmed brief is a version; editing creates v2, keeps v1 | ✅ (deviation noted) | AC-P3.2, TC-M2.5, ADR-013 §10 |
| AC-M2.8 | "Skip all, use defaults" gives a confirmed brief in one click | ✅ | Gap found at exit, fixed (migration 0006), TC-M2.4b |

Phase ACs: all P0–P4 PASS; AC-P5.1 PASS; AC-P5.4 PASS (scripted `injection_check.py` on qwen2.5:7b: no canary); AC-P2.1 real-model half OPEN;
AC-P5.2/P5.3 external. Details in `evidence.md`; manual runs in `test-log.md`.

## Open items

| Item | Needs | Owner | By |
|---|---|---|---|
| AC-P2.1 real model, AC-M2.1/2.2/2.6 on real ideas | A capable model (hosted key or larger local model); run `scripts/record_intake.py` to record fixtures | Team (model choice) | Before M3 research work |
| AC-M2.4 / AC-P5.2 usefulness ≥ 80% | `eval/m2/questions.py` on that model, then two raters (`eval/m2/rate.md`) | Two team members | Before tag |
| AC-M2.5 / AC-P5.3 0 duplicates | Same run, `score.py` flags reviewed | Raters | Before tag |
| TC-M2.5 wording (v1 vs v2) | Team agrees to ADR-013 §10 | Team | Review meeting |
| qwen2.5:7b question-set eval | Finish and record (`eval/m2/runs/`). Lead: the 7B model nests `provenance` inside features; a tolerant model-facing shape may let it pass | Claude | Follow-up commit |

## Security
Threat model rows T1 (injection), T3 (SSRF), T13, T14 (uploads) and accepted risks updated; ASVS
V1, V2, V5, V13 updated. New in P6: the M1 "no secrets in logs" test had been passing without
seeing any logs; it now runs at INFO and proves capture. `make audit` clean.

## Final verification
Backend 418 passed (94%), frontend 53 passed, Playwright 7/7, Lighthouse accessibility 100, lint
and types clean, audit clean.
