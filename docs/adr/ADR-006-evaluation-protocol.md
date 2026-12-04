# ADR-006: Evaluation protocol and success targets

- **Status:** Accepted for the protocol; success targets **Proposed** until the team confirms them
- **Date:** 2026-12-05

## Decision — protocol
- `eval/ideas.yaml`: 15 ideas, **5 dev / 10 held-out**, S/M/L 5/6/4, ≥2 that already exist,
  ≥1 deliberately vague; validated in CI; frozen by tag **`eval-v1`**.
- **Nobody tunes prompts on held-out ideas.** Held-out ideas are run only in M13 under the
  frozen tag `eval-final`.
- The **single-prompt baseline** on 3 dev ideas (idea-01, idea-03, idea-05) is captured in
  M0, **before any FORGE prompt exists**, with model, date, tokens, cost and git SHA recorded.
- Ideas are never edited after `eval-v1`; changes go in a new versioned file.

## Success targets (from the roadmap; confirm as a team)
1. A run finishes end to end with no manual fixes for ≥ 90% of the 15 ideas.
2. ≥ 90% of sampled claims are supported by the quoted source they cite.
3. Every PRD requirement maps to ≥ 1 phase and ≥ 1 acceptance criterion in the plan.
4. Blind reviewers score FORGE above the single-prompt baseline on the rubric.
5. ≥ 2 exported plans are taken through Claude Code by hand and the result reported.
6. Median run time < 45 min; median run cost under the cap set after M1 (ADR-001).

## Consequences
Results are honest by construction; a missed target is reported, not dropped (AC-M13.7).
