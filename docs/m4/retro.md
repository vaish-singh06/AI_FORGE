# M4 retrospective

## What went well
- The plan's decision table (D1–D22, each with a proving test) meant almost nothing was found at
  exit; the exit check is a table lookup.
- Making the checker, freshness, similarity and budget rules pure functions made them cheap to
  test hard (a 150-snapshot property test, rule tables) without a database or a model.
- The in-process mock web let every check run end to end in CI and Playwright. It also earned its
  keep: it exercised an unverified, a stale, an undated, a merged and a contradicting claim in one
  run.
- A fake gateway that **obeys injections** proved the defences work in code, not in the prompt.

## What went badly or surprised us
- A fuzzy citation match of ≥ 90 let one changed price through ("₹499" → "₹399"). Caught by the
  planted-quote test; fixed by requiring equal numbers (deviation D-16).
- The shared `AsyncSession` in `RunRetriever` held the run row's lock (budget update) across a
  network fetch, which would block the gateway's cost updates for parallel scouts. Added a
  `commit_each` mode so the lock lives for one statement.
- Idempotency under crash needed the scout's round and its checkpoint in **one** transaction; the
  first sketch wrote them separately.
- The first Lighthouse run scored 98 (heading order). Fixed in minutes, but it is the third
  milestone where an accessibility detail slipped past the Vitest tests.
- Pre-commit auto-fixes made two commits fail once each (ruff), costing re-commits. Run
  `ruff check --fix` before committing.

## Changes for M5
- M5 must read claims from the tables by ID, **verified only by default**, and cite quote and claim
  together (the checker proves words exist, G2 measures meaning).
- Before M5 the team should run `eval/m4/research.py` with a real model and key: its numbers decide
  whether the verified rate (≥ 90%) and cost (< US$3) hold, and may change budget shares (D15).
- Add the "research deeper" loop on top of the existing scouts and `unanswered` lists, bounded by
  the same budgets.
