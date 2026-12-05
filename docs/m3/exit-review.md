# M3 exit review

Date: 2026-12-05 · Branch: `m3/plan` (P0–P7, local) · Status: **built; every phase AC passes
except the external two-rater judgement (AC-P6.2 / AC-M3.2); real-provider runs wait for team
keys.** Tag `v0.3.0-m3` waits for those and for team review.

## Acceptance criteria (roadmap)

| AC | Criterion | Status | Evidence |
|---|---|---|---|
| AC-M3.1 | ≥ 5 results from the primary; fallback when disabled | ✅ mock + integration · ⏳ real keys | AC-P1.1, AC-P1.2, TC-M3.1/3.2 (live, mock), AC-P5.1 |
| AC-M3.2 | ≥ 90% of 30 saved pages give clean main text (by hand) | ⏳ external | AC-P6.2: sheet + scorer ready; automatic text checks 30/30 |
| AC-M3.3 | Same URL twice → one fetch, one snapshot | ✅ | AC-P3.1 (HTTP requests counted), TC-M3.4 live |
| AC-M3.4 | Snapshot ID = SHA-256 of stored text | ✅ | AC-P3.2 (random pages, DB check constraint) |
| AC-M3.5 | Date correct or unknown on ≥ 85% of 30 pages; none invented | ✅ | AC-P6.1: 30/30, 0 invented, 15/15 dated pages found; TC-M3.6 live |
| AC-M3.6 | Private IPs, `file://`, robots-disallowed refused and logged | ✅ | AC-P2.1, P3 `fetch_refused` events, TC-M3.5 live |
| AC-M3.7 | Budget used up → refused, run continues | ✅ | AC-P3.3, TC-M3.7 live |
| AC-M3.8 | Numbered paragraphs retrievable by ID | ✅ | AC-P3.4, D11 fix at exit, API `…/paragraphs/{n}` |

Phase ACs: P0–P5 all PASS; AC-P6.1 and AC-P6.3 PASS; AC-P6.2 external. Details in `evidence.md`;
manual runs in `test-log.md`.

## Deviations (recorded in `docs/AUDIT-PLAN.md` §6)
1. The 30 pages are **synthetic** (modelled on real page types) instead of saved real pages, so the
   repository does not redistribute third-party content. Two real pages were fetched live (TC-M3.3).
2. API names: the console is `POST /search` (plan: `/search/test`); the snapshot list is
   `GET /runs/{id}/sources`; a `POST /runs/{id}/sources` fetch route and `GET/PATCH
   /runs/{id}/retrieval` settings were added for the debug screen.
3. Renderer: Jina Reader only (D6 named Firecrawl as an alternative).
4. Snapshots are a shared cache of public pages: deleting a run removes its links at once, the page
   text itself after 7 days unused (D17 said "deleted with the run").
5. Tier rule order is host+path → exact → suffix (D14 wording changed; ADR-014 §6).

## Open items

| Item | Needs | Owner | By |
|---|---|---|---|
| AC-M3.2 / AC-P6.2 clean text ≥ 90% | Two people rate `eval/m3/runs/2026-12-05-extraction.html`; run `extraction.py score` | Two team members | Before tag |
| TC-M3.1/3.2 with real providers | A Tavily or Brave key (free tier); run `eval/m3/live_check.py` after adding it | Team | M4 kickoff |
| TC-M3.3 live renderer | A Jina Reader key; opt in on a run; fetch a JS app | Team | M4 kickoff |
| ADR-014 review | Team accepts ADR-014 and the deviations above | Team | Review meeting |

## Security
Threat model: T1 (hidden-text stripping), T2 (search cost, fetch budget), T3 (research fetcher),
T13 **closed** (pinned transport), new T15 search keys, T16 renderer, T17 shared-cache isolation,
T18 crawler politeness, T19 hidden-text injection; M3 accepted risks listed. ASVS V1, V2, V8, V11,
V12, V13, V14 updated. Found and fixed during M3: renderer keys refused by the add route; hidden
and `<noscript>` text leaking into snapshots; a linked-source result reporting the stored URL
instead of the requested one. `make audit` clean.

## Final verification
Backend 625 passed, 5 skipped (94%); frontend Vitest 61 (94% lines); Playwright 8/8 on the rebuilt
stack; Lighthouse accessibility 100 (Sources, Run, Model providers); ruff, mypy, ESLint, tsc,
Prettier clean; OpenAPI and generated types in sync; pip-audit, pnpm audit, bandit, licences,
gitleaks clean.
