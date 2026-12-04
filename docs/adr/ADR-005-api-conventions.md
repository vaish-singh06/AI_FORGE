# ADR-005: API conventions

- **Status:** Accepted (M0 plan approval)
- **Date:** 2026-12-05

## Decision
- All endpoints under **`/api/v1`**; breaking changes go to `/api/v2`.
- Errors are **RFC 9457 problem details** (`application/problem+json`) with `type`,
  `title`, `status`, `detail`, `instance` and the request ID; never stack traces.
- Request bodies inherit `forge.api.schemas.RequestModel` (unknown fields rejected).
- IDs are **UUIDs** (generated in the database); timestamps are **UTC, ISO 8601**.
- The OpenAPI schema is exported from the backend and the **TypeScript client is generated**
  from it (`make gen-api`); CI fails if the committed client is out of date.
- Every response carries `X-Request-ID`; clients may send one.
- Lists are paginated with `limit` (max 100) and an opaque `cursor` (from M1).

## Consequences
Frontend types never drift silently from the API. Error handling in the UI is uniform.
