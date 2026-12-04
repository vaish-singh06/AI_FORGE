# ADR-007: Pipeline as a database-backed state machine

- **Status:** Proposed (roadmap decision D2; confirm in M1 design review)
- **Date:** 2026-12-05

## Context
A FORGE run has many stages that call slow, failure-prone APIs. Runs must survive restarts.

## Options considered
1. **Durable workflow engine (Temporal)** — robust, but heavy to run and learn.
2. **Agent framework graph (LangGraph)** — convenient, but state lives in the framework.
3. **Plain state machine in Postgres** — each stage saves its output before the next starts.

## Decision
Option 3. A crashed run resumes from the last finished stage. A durable engine is future scope (F7).

## Consequences
Stage code must be idempotent; stage outputs are versioned JSON in the database.
