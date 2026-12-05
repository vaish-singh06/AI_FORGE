# M4 exit review

Date: 2026-12-06 · Branch: `m4/plan` (P0–P8, local) · Status: **built; every phase AC passes except
the ones that need a real model, search keys or raters (listed below).** Tag `v0.4.0-m4` waits for
those and for team review.

## Acceptance criteria (roadmap)

| AC | Criterion | Status | Evidence |
|---|---|---|---|
| AC-M4.1 | Size M run: claims for every mission, ≥ 40 in total | ✅ stub (≥ 40 claims, six missions) · ⏳ real model | AC-P5.1, `test_stub_size_m_end_to_end`; `eval/m4/research.py` |
| AC-M4.2 | 100% of claims have snapshot ID, paragraph ID, quoted text | ✅ | AC-P2.2 (DB constraints: non-empty paragraphs and quote; tests) |
| AC-M4.3 | ≥ 90% of claims pass the checker on the 5 dev ideas | ⏳ external | `eval/m4/research.py` (verified %) |
| AC-M4.4 | Planted fake quote marked unverified | ✅ | AC-P3.2, TC-M4.3 |
| AC-M4.5 | Near-duplicates merged, sources combined | ✅ | AC-P4.1, AC-P4.2 |
| AC-M4.6 | Known contradiction (two prices) detected, both kept | ✅ | AC-P4.3, TC-M4.4 |
| AC-M4.7 | Stale under the 12- and 36-month rules | ✅ | AC-P3.5 |
| AC-M4.8 | Scout counts S 3, M 5, L 8 | ✅ | AC-P1.3 |
| AC-M4.9 | ≤ 4 calls at once; cache hit rate logged and > 0 after the first call | ✅ fake provider · ⏳ real provider | AC-P2.5, AC-P2.6, `research_done` log line |
| AC-M4.10 | Size M research < US$3 and < 15 min (median of 5 dev ideas) | ⏳ external | `eval/m4/research.py` |

Phase ACs: P0–P6 all PASS; P7 tools tested, runs external; P8 this review. Details in
`evidence.md`; manual runs in `test-log.md`.

## Design decisions checked against the code (every D-row of the plan)
D1–D4, D6–D14, D16–D20, D22 are implemented as planned. Deviations are recorded in
`docs/AUDIT-PLAN.md` §6: D-13 (in-process mock web, not mock-server pages), D-14 (a foreign page
key is dropped and counted rather than stored as `unverified`), D-15 (target pages per scout is a
size table, not a planner field), D-16 (fuzzy matches must keep the quote's numbers), D-17 (own
quote panel in the viewer).

## Open items

| Item | Needs | Owner | By |
|---|---|---|---|
| AC-M4.1 / 3 / 10 on a real model (5 dev ideas) | A capable model key (the 3B/7B local models failed the M2 rules) and a Tavily or Brave key; run `eval/m4/research.py` | Team | Before M5 |
| G2: ≥ 90% of sampled claims supported | Two raters; `claims_sample.py sample/score`, `rate.md` | Two team members | Before tag |
| TC-M4.5 cost comparison, TC-M4.7 real `llm_calls`, TC-M4.8 "to-do list app" | Same keys | Team | Before M5 |
| Budget share defaults (D15) | Review after the measurements | Team | After first live run |
| ADR-015 review | Team accepts ADR-015 and the deviations | Team | Review meeting |

## Security
Threat model: T1 extended; new T20 (injection into the claim store), T21 (quote vs claim), T22
(research cost), T23 (claim-store integrity and resume), T24 (viewer XSS and IDOR); M4 accepted
risks listed. ASVS V1, V2, V8, V14 updated. Found and fixed during M4: a fuzzy quote match that
changed a number; the retriever holding the run row lock across a fetch; a heading-order
accessibility finding. `make audit` clean.
