# ADR-003: Monorepo and tooling

- **Status:** Accepted (M0 plan approval)
- **Date:** 2026-12-05

## Decision
- **One repository** with `backend/`, `frontend/`, `eval/`, `infra/`, `docs/`, `scripts/`.
- **uv** for Python (lockfile `uv.lock`), **pnpm** for Node (`pnpm-lock.yaml`); both frozen in CI.
- **Ruff + mypy (strict)** for Python; **ESLint 9 (typescript-eslint strict, jsx-a11y,
  security) + Prettier + tsc** for TypeScript.
- **pre-commit** runs formatters, linters, gitleaks and the commit-message check locally.
- **Conventional Commits** (`type(scope): summary`), enforced locally and in CI;
  squash-merge PRs so `main` history is one commit per PR.
- A **Makefile** is the single entry point (`make help`).

## Consequences
One PR can change API and UI together, and the API client drift check (ADR-005) catches
mismatches. New tools need a justification in the PR (CONTRIBUTING).
