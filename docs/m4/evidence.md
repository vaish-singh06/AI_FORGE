# M4 evidence

One section per phase. Each AC lists the test or command that proves it and the result.

## P0 — Contracts, ADR-015, migration, prompt files (2026-12-06)

| AC | Evidence | Result |
|---|---|---|
| AC-P0.1 | `tests/unit/test_contracts_m4.py` (8 tests: valid plans for S/M/L; 2 or 7 queries, unknown mission, duplicate queries, extra fields refused; quote < 20 / > 400, empty or zero paragraphs, the 64-char hash as source key, unknown kind/mission refused; findings v1.0 refuses the M1 placeholder shape); 5 new schemas exported (`docs/schemas/ResearchPlan`, `ExtractedClaims`, `DedupVerdicts`, `ConflictList`, `ClaimOut`) and guarded by `test_committed_schemas_are_up_to_date` | pass |
| AC-P0.2 | `test_0008_downgrade_with_m4_rows` (down to 0007 with a mission, two claims, a claim source, a contradiction and an M4 event; M2/M3 rows survive; up again); `test_models_match_migrations` (autogenerate finds no drift) | pass |
| AC-P0.3 | `test_app_role_rights_on_m4_tables` (read/write on the four tables; `ALTER` and `DROP` refused); every M4 table has `run_id … ON DELETE CASCADE` (claims, missions, contradictions) or cascades through `claims` (claim sources); every new prompt carries the untrusted-data rule and the prompt canary checked by `leak_errors` | pass |

Full suite after P0: 635 passed, 5 skipped.
