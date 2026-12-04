# M0 — Foundation and Project Setup: Implementation Plan

**Status:** DRAFT — waiting for review. Nothing in this plan is implemented until it is approved.
**Milestone:** M0 (roadmap weeks W1–W2)
**Stack (changed from the roadmap):** Python 3.12 + FastAPI backend, React (Vite + TypeScript) frontend, PostgreSQL 16, Docker Compose.
**Repository:** https://github.com/vaish-singh06/AI_FORGE

---

## 0. How this plan works

1. M0 is split into **11 phases (P0–P10)**, done in order.
2. Each phase has a goal, tasks, the files it creates, and **acceptance criteria (AC)**. Each phase also has a **verification** section with exact commands or steps.
3. **Gate rule:** a phase is closed only when every one of its ACs passes and the evidence is recorded in `docs/m0/evidence.md` (command output, screenshot or link). The next phase starts only after that.
4. **Milestone rule:** M0 is closed only when every phase is closed **and** every M0 objective in §2 is checked off in the exit review (P10). M1 does not start before that.
5. Each phase is a separate branch and pull request (`m0/p<n>-<slug>`). From P0 onward the PR must pass CI and get one review before merge.
6. Anything this plan does not cover goes into `docs/m0/open-questions.md` and is decided before the phase that needs it. It is not improvised.

### Change from the roadmap

The roadmap's stack table said Next.js. This plan uses **React with Vite (single-page app)** as requested. The reasoning is recorded in ADR-002 (P9). Effects:

- There is no server-side rendering. The FastAPI backend is the only server, and the React build is static files.
- Routing uses React Router. Data fetching uses TanStack Query.
- The API client is generated from FastAPI's OpenAPI schema, so frontend and backend types stay in sync.

---

## 1. Decisions to confirm during review

These are my recommended defaults. Confirm or change each one before P0 starts.

| # | Decision | Recommended default | Why |
|---|---|---|---|
| Q1 | Python package manager | **uv** (lockfile `uv.lock`) | Fast, reproducible, one tool for venv + deps + Python version |
| Q2 | Node version / package manager | **Node 22 LTS + pnpm 9** (lockfile `pnpm-lock.yaml`) | Strict dependency resolution, fast, small disk use |
| Q3 | Frontend language | **TypeScript (strict)**, not plain JavaScript | Type safety; required for the generated API client |
| Q4 | Repo shape | **Monorepo**: `backend/`, `frontend/`, `infra/` … in one repo | One PR can change API + UI together |
| Q5 | Database access | **SQLAlchemy 2.0 (async) + asyncpg + Alembic** | Standard, typed, migration support |
| Q6 | Branch model | `main` protected; short-lived feature branches; squash merge | Simple, clean history |
| Q7 | Commit style | **Conventional Commits** (`feat:`, `fix:`, `chore:` …) enforced in CI | Readable history, automatic changelog later |
| Q8 | Licence | **Proprietary / all rights reserved** until college and Navikenz ownership is confirmed | Avoid publishing rights you may not hold (roadmap risk R-13) |
| Q9 | Repo visibility | **Private** | Company-standard default; the repo is currently public, so confirm |
| Q10 | Anthropic API key owner and monthly budget | One project key owned by the team lead; budget set in ADR-001 | Needed for the baseline task in P8 |
| Q11 | Search provider for later milestones | Decide in M3; M0 only reserves env var names | Not needed yet |
| Q12 | Team size and GitHub usernames | Needed for CODEOWNERS and branch protection | — |

**Admin access needed:** branch protection, secret scanning, Dependabot and repo visibility need **admin rights on the GitHub repo**. The repo owner (`vaish-singh06`) must either do those steps or grant admin access.

---

## 2. M0 objectives (from the roadmap) and where each is met

| Objective | Met in phase |
|---|---|
| O1 Repository with agreed structure, conventions and protections | P0, P1 |
| O2 Backend skeleton that runs, is tested and is secure by default | P2, P4 |
| O3 Frontend skeleton that runs, is tested and talks to the backend | P3 |
| O4 One-command local environment (Docker Compose) | P5 |
| O5 Automated quality and security pipeline (CI) | P6, P7 |
| O6 Security baseline documented and enforced | P7 (applies across all phases) |
| O7 Evaluation idea set and single-prompt baseline captured | P8 |
| O8 Decisions, budget, team process and onboarding documented | P9 |
| Exit | All of the above verified | P10 |

---

## 3. Target repository layout (end of M0)

```
AI_FORGE/
├── .github/
│   ├── workflows/            ci.yml, security.yml, codeql.yml, commitlint.yml
│   ├── ISSUE_TEMPLATE/       bug.yml, feature.yml, task.yml
│   ├── pull_request_template.md
│   ├── CODEOWNERS
│   └── dependabot.yml
├── backend/
│   ├── src/forge/
│   │   ├── __init__.py
│   │   ├── main.py           app factory
│   │   ├── core/             config.py, logging.py, security.py, errors.py, middleware.py
│   │   ├── api/              router.py, v1/health.py
│   │   ├── db/               base.py, session.py
│   │   └── models/           (empty until M1)
│   ├── migrations/           alembic env + versions/
│   ├── tests/                unit/, integration/, conftest.py
│   ├── alembic.ini
│   ├── pyproject.toml
│   ├── uv.lock
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── main.tsx, App.tsx
│   │   ├── routes/           Home, NotFound
│   │   ├── api/              generated client + query hooks
│   │   ├── components/       Layout, ErrorBoundary
│   │   ├── lib/              config.ts, http.ts
│   │   └── styles/
│   ├── tests/                unit (Vitest), e2e (Playwright)
│   ├── index.html
│   ├── package.json, pnpm-lock.yaml
│   ├── vite.config.ts, tsconfig*.json, eslint.config.js
│   ├── nginx.conf
│   └── Dockerfile
├── infra/
│   ├── docker-compose.yml
│   ├── docker-compose.override.example.yml
│   └── postgres/init.sql
├── prompts/                  (empty + README; versioned prompts start in M1)
├── eval/
│   ├── ideas.yaml
│   ├── baseline/             baseline outputs + run metadata
│   └── scripts/run_baseline.py
├── scripts/                  bootstrap.sh, check-env.sh, backup.sh (stub)
├── docs/
│   ├── FORGE-roadmap.html    (exists)
│   ├── implementation/       this plan
│   ├── adr/                  ADR-000 template, 001–006
│   ├── security/             SECURITY-BASELINE.md, THREAT-MODEL.md, ASVS-L1-checklist.md
│   ├── m0/                   evidence.md, open-questions.md, test-log.md
│   ├── CONTRIBUTING.md
│   └── ONBOARDING.md
├── .editorconfig  .gitattributes  .gitignore  .env.example
├── .pre-commit-config.yaml  .gitleaks.toml  commitlint.config.cjs
├── Makefile
├── README.md
├── SECURITY.md
└── LICENSE
```

---

## 4. Phases

### P0 — Repository governance and conventions

**Goal:** the repo is safe to collaborate in before any code lands.

**Tasks**

1. **Branch protection on `main`** (needs admin):
   - require a pull request with ≥1 approving review; dismiss stale approvals on new commits;
   - require status checks to pass (added in P6: `backend`, `frontend`, `security`, `commitlint`);
   - require branches to be up to date; require conversation resolution;
   - block force pushes and branch deletion; apply to admins too;
   - require linear history (squash merge only); enable "automatically delete head branches".
2. **GitHub security features** (needs admin): secret scanning + push protection, Dependabot alerts + security updates, private vulnerability reporting, and CodeQL default setup or the workflow added in P6.
3. **Repo visibility** per Q9.
4. Root files:
   - `.gitignore`: Python, Node, OS and editor files, `.env*` except `.env.example`, `*.pem`, `*.key`, coverage output, `eval/baseline/raw/` if it is large.
   - `.gitattributes`: `* text=auto eol=lf`; mark lockfiles `linguist-generated`.
   - `.editorconfig`: UTF-8, LF, 4 spaces for Python, 2 for TS/JSON/YAML, final newline.
   - `LICENSE` per Q8.
   - `SECURITY.md`: how to report a vulnerability privately, response time (acknowledge within 3 working days), supported versions.
   - `README.md` skeleton: what FORGE is, status, quick start (filled in P5), links to docs.
5. `.github/CODEOWNERS`: `backend/` → R1, `frontend/` → R4, `eval/ prompts/` → R2, `docs/` → R3, `.github/ infra/` → lead.
6. `.github/pull_request_template.md` with:
   - what and why;
   - linked issue or milestone ID (e.g. `AC-M0.3`);
   - how it was tested;
   - a security checklist: no secrets, input validated, deps reviewed, logs contain no personal data;
   - screenshots for UI changes.
7. Issue templates: bug, feature, task (YAML forms with milestone and AC fields).
8. GitHub labels: `milestone:M0`…`M14`, `type:feat|fix|chore|docs|security`, `area:backend|frontend|infra|eval`, `priority:P0–P3`.
9. GitHub project board: columns Backlog → Ready → In progress → Review → Done, with one card per P0–P10 phase.
10. Conventional commits: `commitlint.config.cjs` (enforced in CI in P6).

**Acceptance criteria**

| ID | Criterion |
|---|---|
| AC-P0.1 | A direct `git push` to `main` is rejected by GitHub |
| AC-P0.2 | A PR cannot be merged without an approval and (from P6) green checks |
| AC-P0.3 | Secret scanning push protection blocks a test commit containing a fake GitHub token pattern |
| AC-P0.4 | `.gitignore` excludes `.env` (verified with `git check-ignore -v .env`) |
| AC-P0.5 | SECURITY.md, LICENSE, CODEOWNERS, PR and issue templates exist and render on GitHub |
| AC-P0.6 | Labels and project board exist, with P0–P10 cards |

**Verification:** try `git push origin main` from a scratch commit (expect rejection); open a draft PR and see the template; screenshot the branch protection settings into evidence.

---

### P1 — Developer toolchain and pre-commit

**Goal:** every developer gets the same tools and versions, and problems are caught before commit.

**Tasks**

1. Pin versions in the repo: `.python-version` (3.12), `.nvmrc` (22), `packageManager` field in `frontend/package.json` (pnpm 9.x); document how to install `uv` and `corepack enable`.
2. `.pre-commit-config.yaml` with pinned hook revisions:
   - general: `trailing-whitespace`, `end-of-file-fixer`, `check-yaml`, `check-toml`, `check-json`, `check-merge-conflict`, `check-added-large-files` (limit 500 KB), `detect-private-key`, `no-commit-to-branch --branch main`;
   - Python: `ruff` (lint + fix), `ruff-format`, `mypy` (backend only);
   - frontend: ESLint + Prettier through local hooks that call `pnpm`;
   - secrets: `gitleaks` with a repo `.gitleaks.toml` (allowlist only `.env.example` placeholder values);
   - commit message: `commitlint` (commit-msg stage).
3. `Makefile` targets (thin wrappers, documented by `make help`):
   - `setup`: install backend and frontend deps and the pre-commit hooks;
   - `dev`: start the full stack;
   - `lint`, `format`, `typecheck`, `test`, `test-backend`, `test-frontend`, `e2e`;
   - `migrate`, `migration name=...`;
   - `audit`: dependency and secret scans;
   - `clean`.
4. `scripts/bootstrap.sh`: checks the tool versions, copies `.env.example` → `.env` if missing (never overwrites), installs hooks, and prints next steps. It exits non-zero with a clear message if a tool is missing.
5. VS Code recommendations (`.vscode/extensions.json`, `settings.json` with format-on-save using Ruff and Prettier). These are optional for developers.

**Acceptance criteria**

| ID | Criterion |
|---|---|
| AC-P1.1 | On a clean clone, `make setup` finishes without errors on macOS, and on Windows (WSL2) or Linux if a team member has one |
| AC-P1.2 | A commit containing a file with a PEM private-key header (BEGIN … PRIVATE KEY) is blocked by pre-commit |
| AC-P1.3 | A commit with message `updated stuff` is rejected; `chore: add tooling` is accepted |
| AC-P1.4 | A Python file with an unused import fails `make lint` |
| AC-P1.5 | `make help` lists every target with a one-line description |

---

### P2 — Backend scaffold (FastAPI)

**Goal:** a running, typed, tested FastAPI service that is secure by default. It has no business features yet.

**Tasks**

1. `backend/pyproject.toml` (managed by uv):
   - runtime deps: `fastapi`, `uvicorn[standard]`, `pydantic>=2`, `pydantic-settings`, `sqlalchemy[asyncio]>=2`, `asyncpg`, `alembic`, `structlog`, `httpx`, `anthropic` (used in P8);
   - dev deps: `pytest`, `pytest-asyncio`, `pytest-cov`, `ruff`, `mypy`, `pip-audit`, `bandit`;
   - Ruff rules: `E,F,I,B,UP,S` (S = security/bandit), `SIM`, `RUF`; line length 100;
   - mypy `strict = true` for `src/`.
2. **App factory** `src/forge/main.py`: `create_app(settings)` builds the app; no global side effects on import. OpenAPI docs (`/docs`, `/openapi.json`) are on only when `APP_ENV != production`.
3. **Configuration** `core/config.py`:
   - a `pydantic-settings` class reading env vars;
   - fields: `APP_ENV` (`local|test|staging|production`), `LOG_LEVEL`, `DATABASE_URL` (as `SecretStr`), `CORS_ALLOWED_ORIGINS` (list), `ANTHROPIC_API_KEY` (`SecretStr`, optional in M0), `RUN_COST_CAP_USD`, `TRUSTED_HOSTS`;
   - the app fails at startup with a clear message if a required var is missing or invalid;
   - secrets never appear in `repr()` or logs (`SecretStr`).
4. **Logging** `core/logging.py`:
   - structlog JSON logs in non-local environments and pretty logs locally;
   - every line carries `request_id`, `method`, `path`, `status` and `duration_ms`;
   - a redaction processor removes keys matching `authorization|cookie|password|secret|token|api_key` and masks values that look like keys.
5. **Middleware** `core/middleware.py`, in this order:
   1. request-ID: accept an incoming `X-Request-ID` if it is a valid UUID, otherwise generate one; echo it back;
   2. `TrustedHostMiddleware` (hosts from settings);
   3. CORS: only the explicit origins from settings (the Vite dev origin locally), never `*` with credentials; methods and headers restricted;
   4. security headers on every response:
      - `X-Content-Type-Options: nosniff`;
      - `X-Frame-Options: DENY`;
      - `Referrer-Policy: no-referrer`;
      - `Permissions-Policy: camera=(), microphone=(), geolocation=()`;
      - `Cross-Origin-Opener-Policy: same-origin`;
      - `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'` for API responses;
      - `Strict-Transport-Security` only when `APP_ENV` is staging or production;
   5. a request body size limit (default 1 MB; adjustable per route later for uploads);
   6. access logging.
6. **Errors** `core/errors.py`:
   - one error format for every failure, following RFC 9457 problem details: `{type, title, status, detail, request_id}`;
   - handlers for validation errors (422), HTTP errors, and unhandled exceptions;
   - unhandled exceptions return a generic 500 message; the stack trace goes only to the logs, never to the response.
7. **Health endpoints** `api/v1/health.py`:
   - `GET /api/v1/health/live` always returns 200 `{status:"ok"}`;
   - `GET /api/v1/health/ready` checks the database with `SELECT 1` and a 2-second timeout; it returns 200 or 503 and never exposes connection details;
   - `GET /api/v1/version` returns the app version and git SHA (set at build time).
8. API versioning: all routes under `/api/v1`. The router is assembled in `api/router.py`.
9. Tests:
   - unit tests for config validation, the redaction processor, the error format and security headers;
   - an integration test for `ready` against the test database (P4);
   - `pytest` in strict asyncio mode; coverage target ≥80% for `src/forge/core` and `api`.
10. Run command: `uv run uvicorn forge.main:app --reload`, wrapped by `make dev-backend`.

**Acceptance criteria**

| ID | Criterion |
|---|---|
| AC-P2.1 | `GET /api/v1/health/live` returns 200 with JSON and all listed security headers |
| AC-P2.2 | The app refuses to start without `DATABASE_URL`, with a readable error naming the variable |
| AC-P2.3 | An unhandled exception returns a problem-details 500 with `request_id` and no stack trace; the log has the trace |
| AC-P2.4 | A request from an origin not on the list gets no CORS allow headers |
| AC-P2.5 | Logging a dict with `api_key` or `Authorization` prints `[REDACTED]` (unit test) |
| AC-P2.6 | `/docs` is reachable when `APP_ENV=local` and returns 404 when `APP_ENV=production` |
| AC-P2.7 | `ruff`, `mypy --strict` and `pytest` pass; coverage of `core` and `api` ≥80% |
| AC-P2.8 | A request body over 1 MB returns 413 |

**Verification:** `curl -i localhost:8000/api/v1/health/live`; `curl -i -H "Origin: https://evil.example" ...`; run `pytest --cov`; save output to evidence.

---

### P3 — Frontend scaffold (React + Vite + TypeScript)

**Goal:** a running React app that shows the backend's health status through a typed client, with tests and security hardening.

**Tasks**

1. Create with Vite's `react-ts` template under `frontend/`, then:
   - set `tsconfig` to `strict: true`, `noUncheckedIndexedAccess`, `noImplicitOverride`;
   - add the path alias `@/` → `src/`.
2. Libraries:
   - `react-router-dom` for routing;
   - `@tanstack/react-query` for server state;
   - `zod` to validate env and config at startup;
   - styling: Tailwind CSS (confirm, or use plain CSS modules).
3. Tooling:
   - ESLint flat config: `typescript-eslint` strict, `eslint-plugin-react`, `react-hooks`, `jsx-a11y`, `eslint-plugin-security`, plus a `no-restricted-syntax` rule that bans `dangerouslySetInnerHTML` outside a reviewed allowlist;
   - Prettier;
   - Vitest with jsdom and React Testing Library;
   - Playwright for one smoke test.
4. **API client:**
   - generate TypeScript types from the backend's `/openapi.json` with `openapi-typescript`, and call the API through `openapi-fetch`;
   - `pnpm gen:api` regenerates the client; CI fails if the generated file is out of date (P6);
   - `lib/http.ts` sends `credentials: 'include'` for later cookie auth, a 10-second timeout, and an `X-Request-ID` header; it parses problem-details errors into one `ApiError` type.
5. **Config:** only `VITE_API_BASE_URL` is read, validated with zod at startup. Rule, in a code comment and CONTRIBUTING: **no secrets in `VITE_*` variables**, because everything in the frontend bundle is public.
6. **Pages:**
   - `Layout` with a header and main area;
   - `Home` shows "Backend: healthy / unavailable" from `/health/ready`, plus the version;
   - `NotFound`;
   - a top-level `ErrorBoundary` that shows a friendly message and logs to the console in development only.
7. **Dev proxy:** Vite proxies `/api` → `http://localhost:8000`, so local development is same-origin and avoids CORS problems.
8. **Production serving:** an Nginx config for the built files:
   - SPA fallback to `index.html`;
   - long cache for hashed assets and `no-cache` for `index.html`;
   - `server_tokens off`;
   - security headers, including a strict CSP: `default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'`.
9. Accessibility baseline: `lang` attribute, page titles per route, visible focus styles, `jsx-a11y` lint clean.
10. Tests:
    - unit tests for the health widget's states (loading, healthy, unavailable) with a mocked client;
    - a Playwright smoke test: load `/` and see "Backend: healthy" with the full stack up.

**Acceptance criteria**

| ID | Criterion |
|---|---|
| AC-P3.1 | `pnpm dev` serves the app; the home page shows "Backend: healthy" when the backend is up and "unavailable" when it is stopped |
| AC-P3.2 | `pnpm lint`, `pnpm typecheck`, `pnpm test` pass with zero warnings |
| AC-P3.3 | Changing a backend response model without regenerating the client makes the CI drift check fail |
| AC-P3.4 | The production build served by Nginx returns the CSP and other security headers, and the browser console shows no CSP violations |
| AC-P3.5 | Using `dangerouslySetInnerHTML` in a component fails lint |
| AC-P3.6 | Lighthouse accessibility score ≥90 on the home page |
| AC-P3.7 | `grep` of the production bundle finds no value from `.env` other than `VITE_API_BASE_URL` |

---

### P4 — Database and migrations baseline

**Goal:** Postgres is connected safely, migrations work, and tests use an isolated database. Tables come in M1.

**Tasks**

1. `db/session.py`: an async engine and a session factory, with `pool_pre_ping`, pool size from settings, `statement_timeout` 15 s and `lock_timeout` 5 s set on connect. The `get_session` dependency commits or rolls back per request.
2. `db/base.py`:
   - a declarative base with a naming convention for constraints, so migrations are stable;
   - mixins for UUID primary keys (`uuid4`, server default `gen_random_uuid()`) and `created_at`/`updated_at` timestamps in UTC.
3. Alembic:
   - async `env.py` reading `DATABASE_URL` from settings, never from `alembic.ini`;
   - first revision `0001_baseline` enables `pgcrypto` and creates nothing else;
   - `make migration name=...` and `make migrate`.
4. **Least-privilege database roles** (`infra/postgres/init.sql`):
   - `forge_owner` owns the schema and is used only by migrations;
   - `forge_app` has read and write on tables only, with no `CREATE`, `DROP` or superuser rights; the app runs as this role;
   - `forge_readonly` is for debugging and later reporting;
   - set default privileges so new tables grant the right rights automatically.
5. Test database:
   - a separate `forge_test` database;
   - a pytest fixture runs migrations once per session and wraps each test in a transaction that is rolled back;
   - tests never touch the dev database (guard: abort if the database name does not end in `_test`).
6. A migration check in CI: upgrade to head, downgrade to base, then upgrade again on an empty database.

**Acceptance criteria**

| ID | Criterion |
|---|---|
| AC-P4.1 | `make migrate` on an empty database succeeds; `alembic current` shows `0001_baseline` |
| AC-P4.2 | The CI upgrade → downgrade → upgrade cycle passes |
| AC-P4.3 | Connected as `forge_app`, `CREATE TABLE x(id int)` fails with permission denied |
| AC-P4.4 | `/health/ready` returns 503 within 3 s when Postgres is stopped, and 200 again after it restarts |
| AC-P4.5 | The test suite refuses to run against a database whose name does not end in `_test` |

---

### P5 — Local environment (Docker Compose)

**Goal:** one command brings up the whole stack, the same way on every laptop.

**Tasks**

1. `infra/docker-compose.yml` services:
   - `db`: `postgres:16-alpine` pinned by digest; named volume; health check `pg_isready`; port bound to `127.0.0.1:5432` only; credentials from `.env`;
   - `backend`: built from `backend/Dockerfile`; waits for `db` to be healthy; runs migrations as a one-off `migrate` service first;
   - `frontend`: dev mode with the Vite dev server, or prod mode with the Nginx image, selected by Compose profile;
   - `mailpit`: local email catcher, needed from M11 but cheap to add now (profile `extras`);
   - `minio` is **not** added yet (YAGNI); it is reserved for when M3 or M10 needs object storage.
2. **Backend Dockerfile** (multi-stage):
   - builder stage with uv installs locked deps into a venv;
   - runtime `python:3.12-slim` pinned by digest; copies only the venv and `src`;
   - **runs as a non-root user** (`uid 10001`) with a read-only root filesystem where possible;
   - `HEALTHCHECK` on `/health/live`; no build tools or secrets in the final image;
   - `PYTHONDONTWRITEBYTECODE=1` and `PYTHONUNBUFFERED=1`.
3. **Frontend Dockerfile:** a Node builder runs `pnpm install --frozen-lockfile && pnpm build`; the runtime is `nginxinc/nginx-unprivileged` (non-root) serving `dist/` with `nginx.conf`.
4. `.dockerignore` files exclude `.env`, `.git`, `node_modules`, `__pycache__`, tests and docs from build contexts.
5. `.env.example`:
   - every variable, grouped by service, with a comment saying what it is and where it comes from;
   - placeholder values only (`changeme`); `scripts/check-env.sh` refuses to start if any `changeme` remains in `.env` when `APP_ENV` is not `local`.
6. `make dev` (= `docker compose up --build`), `make down`, `make logs`, `make psql`, `make reset-db` (asks for confirmation).
7. Write the README quick start: prerequisites, `make setup`, `make dev`, URLs, how to run tests, troubleshooting (ports in use, Docker memory).

**Acceptance criteria**

| ID | Criterion |
|---|---|
| AC-P5.1 | On a clean clone, `cp .env.example .env && make dev` brings the stack up; the home page shows "Backend: healthy" in under 5 minutes (first build) |
| AC-P5.2 | `docker compose exec backend id -u` prints a non-zero UID; same for the frontend container |
| AC-P5.3 | Postgres is not reachable from another machine on the network (bound to 127.0.0.1) |
| AC-P5.4 | `docker history` / image inspection shows no `.env` file and no secrets in image layers |
| AC-P5.5 | A team member who did not write it follows only the README and reaches a running stack |
| AC-P5.6 | Backend image under 300 MB; frontend image under 60 MB |

---

### P6 — Continuous integration

**Goal:** every PR is checked automatically, and a red check blocks the merge.

**Tasks**

1. `.github/workflows/ci.yml`, triggered on PRs and pushes to `main`:
   - **backend job:** set up uv with cache → `ruff check` → `ruff format --check` → `mypy` → `pytest --cov` with a Postgres 16 service container → migration cycle check → upload coverage;
   - **frontend job:** set up pnpm with cache → `pnpm install --frozen-lockfile` → lint → typecheck → `vitest --coverage` → build → API client drift check (regenerate from the backend's OpenAPI and `git diff --exit-code`);
   - **e2e job** (after both): start the stack with Compose and run the Playwright smoke test; upload traces on failure;
   - **docker job:** build both images (no push), to prove the Dockerfiles work.
2. `commitlint.yml` checks PR titles and commits against Conventional Commits.
3. **Workflow hardening** (company standard):
   - `permissions: contents: read` at the top of each workflow; extra rights granted per job only when needed;
   - every third-party action **pinned to a full commit SHA** with a version comment;
   - `concurrency` groups cancel superseded runs;
   - no `pull_request_target` with checkout of PR code;
   - timeouts on every job (15 min);
   - secrets are never echoed, and the Anthropic key is **not** available to CI at all in M0.
4. Add the required status checks to branch protection (P0 task 1).
5. A CI status badge in the README.

**Acceptance criteria**

| ID | Criterion |
|---|---|
| AC-P6.1 | A PR with a lint error, a failing test or a type error shows a red check and cannot be merged |
| AC-P6.2 | A clean PR goes green in under 10 minutes |
| AC-P6.3 | Every `uses:` line references a 40-character commit SHA (checked by a script or Dependabot config) |
| AC-P6.4 | Every workflow declares `permissions`; none grants `write-all` |
| AC-P6.5 | The e2e job passes against the Compose stack |

---

### P7 — Security baseline and supply-chain security

**Goal:** the project meets a documented security baseline that is checked automatically, not just written down.

**Tasks**

1. **`docs/security/SECURITY-BASELINE.md`**, the rules every later milestone follows:
   - **Secrets:**
     - never committed; local `.env` only; CI and production secrets live in a secret store (GitHub Actions secrets now, a cloud manager later);
     - rotate any secret that leaks;
     - the Anthropic key is per-environment, with a spend limit set in the Anthropic console.
   - **Input:**
     - every API input is validated by Pydantic models with explicit types, length limits and enums;
     - no raw SQL string building, only SQLAlchemy bound parameters;
     - file uploads (M2) get size, type (magic bytes) and page limits.
   - **Output:**
     - problem-details errors with no stack traces;
     - Markdown and model output is sanitised before rendering (M5+);
     - no `dangerouslySetInnerHTML` without review.
   - **Auth (built in M1, rules set now):**
     - Argon2id password hashing;
     - session cookies `HttpOnly; Secure; SameSite=Lax`, with CSRF protection on state-changing requests;
     - login rate limiting and account lockout with backoff;
     - an authorisation check on every resource (ownership), with deny by default.
   - **Transport:** HTTPS everywhere outside local; HSTS; TLS ≥1.2.
   - **Logging and privacy:**
     - structured logs with redaction; no idea text, prompts or personal data in logs at INFO level;
     - retention rules; a delete-project feature (M11) removes the data.
   - **LLM-specific:**
     - all model calls go through one gateway (M1);
     - fetched or uploaded content is untrusted data and is never treated as instructions;
     - agents get no tools that act on the world;
     - per-run cost caps.
   - **Dependencies:** lockfiles committed; automated updates; high or critical vulnerabilities fixed before merge.
   - **Containers:** non-root, pinned base images by digest, minimal images, image scanning.
2. **`docs/security/THREAT-MODEL.md`:**
   - a STRIDE pass over the M0–M14 architecture: browser, API, worker, Postgres, Anthropic API, search APIs, fetched web pages;
   - a data-flow diagram in Mermaid;
   - top threats with mitigations and the milestone that implements each: prompt injection, cost abuse, SSRF in the fetcher, XSS from model output, IDOR between users, secret leakage.
3. **`docs/security/ASVS-L1-checklist.md`:** the OWASP ASVS Level 1 requirements, each marked applicable or not, with the milestone that satisfies it. M0 items are marked done with evidence.
4. **`.github/workflows/security.yml`**, on every PR plus a weekly schedule:
   - `gitleaks` over the full git history;
   - `pip-audit` on `uv.lock` (export) and `pnpm audit --prod --audit-level=high`;
   - `bandit` on the backend (in addition to Ruff `S` rules);
   - **Trivy** scan of both built images and the repo filesystem (fail on HIGH/CRITICAL with a fix available);
   - **SBOM** generation (CycloneDX via Syft) uploaded as an artifact;
   - licence check: fail on copyleft licences (GPL/AGPL) in production dependencies unless approved in an ADR.
5. `codeql.yml` for Python and JavaScript/TypeScript (if not using default setup).
6. `.github/dependabot.yml`: weekly updates for `pip`/uv, `npm`, `github-actions` and `docker`; grouped minor and patch updates; at most 5 open PRs.
7. **SSRF and egress note** for M3: the rule to block private IP ranges is recorded now in the baseline, so it is not forgotten.
8. Incident basics in SECURITY.md: who to tell, how to rotate the Anthropic key, how to revoke a leaked GitHub token.

**Acceptance criteria**

| ID | Criterion |
|---|---|
| AC-P7.1 | `security.yml` runs on a PR and passes on the clean codebase |
| AC-P7.2 | Adding a dependency with a known HIGH vulnerability (in a test branch) fails the security check |
| AC-P7.3 | A fake secret committed in a test branch is caught by gitleaks in CI, even if pre-commit was skipped |
| AC-P7.4 | Trivy reports zero fixable HIGH/CRITICAL issues in both images |
| AC-P7.5 | An SBOM artifact is attached to the workflow run |
| AC-P7.6 | Security baseline, threat model and ASVS checklist are reviewed and approved in a PR by at least 2 team members |
| AC-P7.7 | Dependabot opens its first update PRs (or shows "up to date") for all four ecosystems |

---

### P8 — Evaluation idea set and baseline

**Goal:** create the fixed evaluation inputs and the "single prompt" baseline that FORGE will be compared against in M13. This must be done before any FORGE prompts exist.

**Tasks**

1. `eval/ideas.yaml` with ≥15 ideas using the roadmap template:
   - fields: `id, title, idea_text, difficulty, domain, expected_services, already_exists, split, notes`;
   - variety: at least 3 each of S, M and L; at least 5 domains; ≥2 ideas that already exist for free; ≥1 deliberately vague idea;
   - split: 5 `dev`, the rest `held-out`.
2. A schema check `eval/scripts/validate_ideas.py`: required fields, unique IDs, counts per split and difficulty. It runs in CI.
3. Tag the commit `eval-v1` once ideas are approved. **Nobody tunes prompts on held-out ideas** (rule written into CONTRIBUTING).
4. `eval/scripts/run_baseline.py`:
   - uses the Anthropic Python SDK with model `claude-opus-5-5`, streaming, and the key from `ANTHROPIC_API_KEY` in the local `.env`;
   - prompt: "Write a PRD with market research and an architecture for this idea: …";
   - runs only the **3 dev ideas** named in the roadmap (held-out ideas are baselined in M13);
   - saves the output Markdown plus `meta.json` (model, date, input and output tokens, cost, stop reason, script git SHA) to `eval/baseline/<idea-id>/`;
   - refuses to run if the estimated cost is above a `--max-usd` flag (default US$2) and prints the actual cost after each call;
   - **runs locally only**, never in CI.
5. Spot-check the 3 outputs by hand and note obvious problems (made-up statistics, missing sections) in `eval/baseline/NOTES.md`. This is useful evidence for the M13 report.

**Acceptance criteria**

| ID | Criterion |
|---|---|
| AC-P8.1 | `ideas.yaml` passes validation: ≥15 ideas, 5 dev, ≥2 already-exist, ≥1 vague, all difficulties covered |
| AC-P8.2 | Git tag `eval-v1` exists on the approved ideas commit |
| AC-P8.3 | Three baseline outputs with complete `meta.json` exist; the total recorded cost is within the agreed budget |
| AC-P8.4 | The API key appears in no committed file, log or `meta.json` (gitleaks plus manual grep) |
| AC-P8.5 | `run_baseline.py` aborts before calling the API when `--max-usd 0.001` is passed |

---

### P9 — Decisions, budget, process and onboarding documentation

**Goal:** everything a new team member or the college guide needs to understand how the project is run.

**Tasks**

1. ADRs in `docs/adr/` (template ADR-000: context, options, decision, consequences, status, date):
   - **ADR-001** — per-run cost cap (default US$15, revisited in M1 after measuring) and the monthly team API budget; who can raise it;
   - **ADR-002** — stack: FastAPI + React/Vite (records the change from Next.js), Postgres, Compose;
   - **ADR-003** — monorepo and tooling (uv, pnpm, pre-commit, Conventional Commits);
   - **ADR-004** — security baseline adoption (ASVS L1 target, scanners chosen);
   - **ADR-005** — API conventions: `/api/v1`, problem-details errors, OpenAPI-generated client, UUID IDs, UTC timestamps;
   - **ADR-006** — evaluation protocol: dev/held-out split, baseline frozen before FORGE prompts exist.
   - (The roadmap's later ADR numbers shift up; ADR numbering in the roadmap is indicative.)
2. `docs/CONTRIBUTING.md`:
   - branch naming, commit style, PR size guidance (under about 400 changed lines);
   - review checklist and Definition of Done (copied from the roadmap's cross-cutting standards);
   - how to add a dependency (justify it, check its licence and maintenance);
   - the "no secrets in VITE_* vars" rule; the held-out evaluation rule.
3. `docs/ONBOARDING.md`: day-one steps from zero (install tools, clone, `make setup`, `make dev`, run tests, open a first PR), plus who owns what.
4. `docs/m0/test-log.md`: the table format for manual test results (from the roadmap appendix A5).
5. Team working agreements: stand-up cadence, fortnightly demo, how decisions are made, and response time for reviews (within 1 working day).
6. Record the college calendar mapping: replace roadmap week numbers with real dates for the reviews.

**Acceptance criteria**

| ID | Criterion |
|---|---|
| AC-P9.1 | ADR-001 to ADR-006 are merged, each with status "Accepted" |
| AC-P9.2 | A team member (or classmate) who has never seen the repo follows ONBOARDING.md and opens a passing PR in under 1 hour |
| AC-P9.3 | Real dates for every college checkpoint are recorded and agreed with the guide |

---

### P10 — M0 exit review

**Goal:** prove M0 is complete before M1 starts.

**Tasks**

1. Run every roadmap M0 manual test (TC-M0.1–TC-M0.6) and every AC in this plan on a **fresh clone on a different laptop**. Record the results in `docs/m0/test-log.md`.
2. Fill the objective checklist in §2 with evidence links.
3. Security sign-off:
   - all scanners green;
   - no open HIGH/CRITICAL Dependabot alerts;
   - branch protection screenshot.
4. Demo to the team (and guide if available): clean clone → `make setup` → `make dev` → health page → push a PR → CI green.
5. Retrospective: what slowed us down, and what to change for M1. Note it in `docs/m0/retro.md`.
6. Tag `v0.0.1-m0` on `main`.

**Acceptance criteria (= M0 done)**

| ID | Criterion |
|---|---|
| AC-P10.1 | Every AC in P0–P9 is marked pass with evidence |
| AC-P10.2 | Every roadmap AC-M0.x and TC-M0.x is passed and logged |
| AC-P10.3 | A fresh clone on a second machine reaches a green stack and green CI with no undocumented step |
| AC-P10.4 | No open HIGH/CRITICAL security findings |
| AC-P10.5 | Tag `v0.0.1-m0` exists; M1 is unblocked |

---

## 5. Security requirements summary (applies to every phase)

| Area | Requirement in M0 | Enforced by |
|---|---|---|
| Secrets | Never in git, images, logs, frontend bundle or CI for M0 | gitleaks (pre-commit + CI), GitHub push protection, `.dockerignore`, log redaction, bundle grep |
| Dependencies | Locked; scanned; auto-updated; licence-checked | uv.lock, pnpm-lock, pip-audit, pnpm audit, Trivy, Dependabot, licence check |
| Code | Static analysis for security bugs | Ruff `S`, bandit, eslint-plugin-security, CodeQL |
| HTTP | Security headers, strict CORS, CSP, body size limit, trusted hosts, no stack traces | Middleware + tests (AC-P2.x, AC-P3.4) |
| Data | Least-privilege database roles, timeouts, no raw SQL | init.sql, AC-P4.3 |
| Containers | Non-root, pinned digests, minimal, scanned | Dockerfiles, Trivy, AC-P5.2 |
| CI/CD | Least-privilege tokens, SHA-pinned actions, no untrusted triggers | Workflow review, AC-P6.3/6.4 |
| Repo | Protected `main`, reviews, signed-off security docs | Branch protection, CODEOWNERS |
| Process | SECURITY.md, threat model, ASVS L1 checklist, incident steps | P7 docs |

---

## 6. Estimated effort and order

| Phase | Effort (person-days) | Can overlap with |
|---|---|---|
| P0 Governance | 0.5 | — |
| P1 Toolchain | 1 | — |
| P2 Backend | 2 | P3 |
| P3 Frontend | 2 | P2 |
| P4 Database | 1 | P3 |
| P5 Compose | 1 | — |
| P6 CI | 1.5 | P8 |
| P7 Security | 2 | P8, P9 |
| P8 Eval + baseline | 1.5 | P6, P7 |
| P9 Docs | 1 | P7 |
| P10 Exit | 0.5 | — |
| **Total** | **≈14 person-days** (about 2 weeks for a team of 2–4) | |

Phases may overlap only where this table says so. The gate rule still applies: a phase's ACs must pass before work that **depends** on it merges.

---

## 7. What I will do once you approve

1. Apply your answers to §1 and update this plan (v1.1).
2. Implement P0 → P10 in order. Each phase gets its own branch and PR, with evidence recorded, and I report back at every phase gate.
3. Steps that need **your** action are listed in each phase: GitHub admin settings, the Anthropic API key, choosing ideas, team names and dates. I'll ask for each one when its phase starts.

**Reply "yes" (with any changes to §1) to start implementation.**
