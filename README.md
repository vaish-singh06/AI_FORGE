# FORGE

[![CI](https://github.com/vaish-singh06/AI_FORGE/actions/workflows/ci.yml/badge.svg)](https://github.com/vaish-singh06/AI_FORGE/actions/workflows/ci.yml)

FORGE turns a raw project idea into researched, cited project documents and a
phase-by-phase implementation plan that a person or a coding agent can build from.

> **Status:** M0 — foundation and project setup, in progress.
> Roadmap: [`docs/FORGE-roadmap.html`](docs/FORGE-roadmap.html) ·
> M0 plan: [`docs/implementation/M0-foundation-plan.md`](docs/implementation/M0-foundation-plan.md)

## Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic |
| Frontend | React, Vite, TypeScript, React Router, TanStack Query |
| Data | PostgreSQL 16 |
| Local environment | Docker Compose |

## Quick start

**Prerequisites:** Git, [uv](https://docs.astral.sh/uv/), Node 24+ with pnpm
(`corepack enable`), Docker Desktop.

```bash
git clone https://github.com/vaish-singh06/AI_FORGE.git && cd AI_FORGE
make setup          # checks tools, creates .env, installs deps and git hooks
# edit .env: replace every `changeme` (e.g. `openssl rand -hex 24`), keep the
# passwords in the *_DATABASE_URL lines in sync
make dev            # builds and starts db, migrations, backend, frontend
```

| What | URL |
|---|---|
| App | http://localhost:5173 |
| API | http://localhost:8000/api/v1/health/ready |
| API docs (local only) | http://localhost:8000/docs |

Everyday commands (`make help` lists all):

| Command | Does |
|---|---|
| `make test` | backend (unit + integration) and frontend tests |
| `make lint` / `make typecheck` | Ruff + ESLint / mypy + tsc |
| `make e2e` | Playwright smoke tests against the running stack |
| `make dev-backend` / `make dev-frontend` | run one side locally with hot reload |
| `make migration name=...` / `make migrate` | create / apply a database migration |
| `make audit` | dependency and secret scans |

### Troubleshooting

- **Port already in use** (`5432`, `5173` or `8000`): another app is using it. For
  Postgres set `DB_PORT=55432` in `.env` and change `5432` to `55432` in the four
  `*_DATABASE_URL` lines.
- **Database passwords changed after first start:** the roles were created with the
  old ones. Run `make reset-db` (deletes local data), then `make dev`.
- **Docker out of memory:** give Docker Desktop at least 4 GB.

## Contributing

New here? Start with [`docs/ONBOARDING.md`](docs/ONBOARDING.md), then
[`docs/CONTRIBUTING.md`](docs/CONTRIBUTING.md). Decisions are recorded in [`docs/adr/`](docs/adr/).

## Security

See [`SECURITY.md`](SECURITY.md). Never commit secrets: use `.env` (ignored) and
`.env.example` (names only).

## Licence

Proprietary — see [`LICENSE`](LICENSE).
