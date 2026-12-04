# ADR-009: Core data model

- **Status:** Accepted (M1 plan); team review of the ER diagram at M1 exit
- **Date:** 2026-12-05
- Roadmap calls this "ADR-004 (data model)"; renumbered because M0 used 001–008.

## Decision
- 21 tables as in `docs/architecture/data-model.md`, one migration `0002_core_schema`.
- **UUID keys** (DB-generated) everywhere except `run_events`, which uses a **bigint identity** so events
  have a total order for SSE resume.
- **Enums as text + CHECK constraints**, not native PG enums: adding a value is a simple migration.
- **Money as `NUMERIC(12,6)` USD** and `Decimal` in Python; never floats.
- **Artifacts are versioned and immutable**: `artifacts` holds the latest pointer, `artifact_versions`
  holds JSONB content with its `schema_version` and SHA-256.
- **One active job per run and stage**, enforced by a partial unique index, so a stage cannot run twice.
- **All child rows cascade on project delete.** The app role `forge_app` has DML only.

## Consequences
Evidence and planning tables exist early (empty until M3/M8) so later milestones add columns, not tables.
Schema changes are reviewed migrations; autogenerate output is always read by hand.
