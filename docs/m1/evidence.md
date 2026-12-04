# M1 evidence

| AC | Result | Evidence | Date | By |
|---|---|---|---|---|
| AC-P0.1 | PASS | `0002_core_schema` creates all 21 tables (`test_all_tables_exist`); downgrade→upgrade cycle test passes | 2026-12-05 | Claude |
| AC-P0.2 | PASS | forge_app inserts rows (`test_app_role_can_write_rows`); `ALTER TABLE` → "must be owner" | 2026-12-05 | Claude |
| AC-P0.3 | PASS | bad state → `ck_runs_state_valid`; orphan FK → `fk_runs_project_id_projects`; duplicate email (case) and duplicate active job rejected; project delete cascades | 2026-12-05 | Claude |
| AC-P0.4 | PASS | `docs/architecture/data-model.md`, ADR-009 | 2026-12-05 | Claude |
| AC-P1.1 | PASS | `test_login_sets_secure_cookies_and_stores_only_hash`: HttpOnly + SameSite=Lax; DB holds 64-char SHA-256 ≠ token. `Secure` on outside local/test (`cookie_secure`) | 2026-12-05 | Claude |
| AC-P1.2 | PASS | `test_throttle_after_five_failures`: 6th → 429 + Retry-After; correct password still 429 | 2026-12-05 | Claude |
| AC-P1.3 | PASS | `test_csrf_required_on_unsafe_requests`: no token / wrong token / foreign Origin → 403 | 2026-12-05 | Claude |
| AC-P1.4 | PASS | `test_logout_revokes_server_side`: old cookie → 401; idle-expired session → 401 | 2026-12-05 | Claude |
| AC-P1.5 | PASS | `$argon2id$` hashes (unit test); `test_no_secrets_in_logs`: password, wrong password and token absent from logs | 2026-12-05 | Claude |
| P1 fix | DONE | Nginx appended client-supplied X-Forwarded-For while uvicorn trusted `*` → per-IP throttle spoofable. Nginx now overwrites with `$remote_addr` | 2026-12-05 | Claude |
| AC-P2.1 | PASS | `test_contracts.py`: all 8 contracts validate minimal content with `schema_version` "0.1"; unknown fields, wrong version, bad IDs rejected | 2026-12-05 | Claude |
| AC-P2.2 | PASS | `docs/schemas/` has 8 JSON Schemas; `test_committed_schemas_are_up_to_date` fails CI if stale (`make schemas`) | 2026-12-05 | Claude |
