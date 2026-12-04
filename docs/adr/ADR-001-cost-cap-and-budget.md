# ADR-001: Per-run cost cap and team API budget

- **Status:** Proposed — monthly budget and key owner are open (M0 question Q10)
- **Date:** 2026-12-05
- **Deciders:** team; needs the budget holder's sign-off

## Context
Every FORGE run makes many model calls. Without limits a bug, a retry loop or abuse can
spend the team's budget in hours (threat T2). The real cost per run is unknown until M1
measures it.

## Options considered
1. **No cap, watch the bill** — simplest; unacceptable risk for a student budget.
2. **Console spend limit only** — protects the account but stops *everyone* at once, with no per-run control.
3. **Per-run cap in the gateway + monthly console limit per key** — two layers; needs code in M1.

## Decision
Option 3.
- **Per-run cap: US$15** by default (`RUN_COST_CAP_USD`). The gateway (M1) stops a run that
  would exceed it and marks it `stopped: cost cap`. Revisit after M1 measures real costs.
- **Separate Anthropic keys** for `dev` and `eval`, each with a **monthly spend limit set in
  the Anthropic Console**. Amounts: **dev US$___ / month, eval US$___ / month — to be
  filled in when Q10 is decided.**
- **Who can raise limits:** only the budget holder (named here: ___), recorded as a
  change to this ADR.
- M0 baseline runs are capped by `run_baseline.py --max-usd` (default US$2).

## Consequences
- The gateway must estimate cost before each call and track actuals (M1).
- Each run records its cost; the median is reported in M12/M13.
- If the cap stops good runs too often, raise it via this ADR, not by editing code silently.
