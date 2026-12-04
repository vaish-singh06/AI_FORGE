# M1 evidence

| AC | Result | Evidence | Date | By |
|---|---|---|---|---|
| AC-P0.1 | PASS | `0002_core_schema` creates all 21 tables (`test_all_tables_exist`); downgrade→upgrade cycle test passes | 2026-12-05 | Claude |
| AC-P0.2 | PASS | forge_app inserts rows (`test_app_role_can_write_rows`); `ALTER TABLE` → "must be owner" | 2026-12-05 | Claude |
| AC-P0.3 | PASS | bad state → `ck_runs_state_valid`; orphan FK → `fk_runs_project_id_projects`; duplicate email (case) and duplicate active job rejected; project delete cascades | 2026-12-05 | Claude |
| AC-P0.4 | PASS | `docs/architecture/data-model.md`, ADR-009 | 2026-12-05 | Claude |
