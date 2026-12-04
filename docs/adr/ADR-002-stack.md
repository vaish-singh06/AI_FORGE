# ADR-002: Technology stack

- **Status:** Accepted (M0 plan approval)
- **Date:** 2026-12-05

## Context
The roadmap proposed Next.js for the web app. The team asked for a Python FastAPI backend
and a React.js frontend, with a stack a student team can learn and that runs on one machine.

## Options considered
1. **Next.js (roadmap)** — one framework for pages and server code; but a second server
   runtime next to FastAPI, and SSR features FORGE does not need.
2. **React + Vite SPA, FastAPI API** — clear split: Python owns all logic and the AI
   tooling; the frontend is static files behind Nginx.

## Decision
Option 2: **Python 3.12 + FastAPI + Pydantic v2 + SQLAlchemy 2 (async) + Alembic**;
**React 19 + Vite + TypeScript (strict) + React Router + TanStack Query + Tailwind**;
**PostgreSQL 16**; **Docker Compose** for local development; Nginx serves the built frontend.

## Consequences
- All model calls stay in Python; the browser never holds an API key.
- The frontend talks to the API through an OpenAPI-generated client (ADR-005).
- Changes from the roadmap's Next.js references are read as "React + Vite" from now on.
