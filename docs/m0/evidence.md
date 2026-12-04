# M0 — Evidence log

One entry per acceptance criterion. A phase is closed only when all its rows say PASS.

| AC | Result | Evidence | Date | By |
|---|---|---|---|---|
| AC-P0.4 | PASS | `git check-ignore -v .env` → `.gitignore:2:.env` | 2026-12-05 | Claude |
| AC-P0.5 | PASS (files) | SECURITY.md, LICENSE, CODEOWNERS, PR + issue templates committed; render check pending on GitHub | 2026-12-05 | Claude |
| AC-P0.1/2/3/6 | PENDING — admin | Needs repo-owner settings, see `scripts/github-setup.md` | | |
| AC-P1.2 | PASS | `detect-private-key` blocks a file with a PEM key header | 2026-12-05 | Claude |
| AC-P1.3 | PASS | "updated stuff" rejected (exit 1); "chore: add tooling" accepted | 2026-12-05 | Claude |
| AC-P1.5 | PASS | `make help` lists every target | 2026-12-05 | Claude |
| AC-P1.1, AC-P1.4 | PENDING | Re-checked once backend and frontend exist (end of P3) | | |
| AC-P2.1 | PASS | live curl: 200 + all security headers; test `test_live_returns_ok_with_security_headers` | 2026-12-05 | Claude |
| AC-P2.2 | PASS | startup without DATABASE_URL → "database_url · Field required" | 2026-12-05 | Claude |
| AC-P2.3 | PASS | test: 500 is problem+json with request_id, no trace, security headers present | 2026-12-05 | Claude |
| AC-P2.4 | PASS | test: foreign origin gets no CORS allow header | 2026-12-05 | Claude |
| AC-P2.5 | PASS | tests: redaction by key, by value pattern, and in rendered JSON log | 2026-12-05 | Claude |
| AC-P2.6 | PASS | `/docs` 200 local, 404 production (parametrised test) | 2026-12-05 | Claude |
| AC-P2.7 | PASS | ruff clean, mypy --strict clean, 24 tests pass, coverage 91% | 2026-12-05 | Claude |
| AC-P2.8 | PASS | tests: declared and streamed bodies over limit → 413 | 2026-12-05 | Claude |
| AC-P1.1 | PASS (macOS) | Fresh clone → `make setup` all ✔; both test suites pass in the clone. Windows/Linux pending a team member | 2026-12-05 | Claude |
| AC-P1.4 | PASS | unused `import os` makes `ruff check` fail | 2026-12-05 | Claude |
| AC-P3.1 | PASS | Playwright: home shows "Backend: healthy" against the Compose stack; unit tests cover the unavailable state | 2026-12-05 | Claude |
| AC-P3.2 | PASS | lint 0 warnings, tsc clean, 12 Vitest tests, 100% lines | 2026-12-05 | Claude |
| AC-P3.3 | PENDING | `pnpm check:api` drift check exists; enforced when CI runs it (P6) | | |
| AC-P3.4 | PASS | Nginx returns CSP, nosniff, DENY, no-referrer; Playwright saw 0 CSP violations | 2026-12-05 | Claude |
| AC-P3.5 | PASS | a component using dangerouslySetInnerHTML fails `pnpm lint` | 2026-12-05 | Claude |
| AC-P3.6 | PASS | Lighthouse accessibility 100 (best practices 96) | 2026-12-05 | Claude |
| AC-P3.7 | PASS | DB passwords from .env found in 0 bundle files; build has no source maps | 2026-12-05 | Claude |
| AC-P4.1 | PASS | `alembic upgrade head` → `0001_baseline (head)`; test `test_migrated_to_baseline` | 2026-12-05 | Claude |
| AC-P4.2 | PASS | test: upgrade → downgrade base → upgrade | 2026-12-05 | Claude |
| AC-P4.3 | PASS | test: forge_app CREATE TABLE / DROP EXTENSION → InsufficientPrivilege | 2026-12-05 | Claude |
| AC-P4.4 | PASS | db stopped → ready 503 in 0.14 s; restarted → 200 within 1 s | 2026-12-05 | Claude |
| AC-P4.5 | PASS | guard refuses `forge` (non-_test) database | 2026-12-05 | Claude |
| AC-P5.1 | PASS | `make dev` brings db, migrate (exit 0), backend, frontend to healthy | 2026-12-05 | Claude |
| AC-P5.2 | PASS | backend uid 10001, frontend uid 101 | 2026-12-05 | Claude |
| AC-P5.3 | PASS | all ports bound to 127.0.0.1 (55432, 8000, 5173) | 2026-12-05 | Claude |
| AC-P5.4 | PASS | 0 .env files in either image; no secrets in `docker history` | 2026-12-05 | Claude |
| AC-P5.5 | PENDING | needs a team member to follow the README alone | | |
| AC-P5.6 | PASS | image content size backend 71 MB, frontend 23 MB (Docker Desktop lists 331/82 MB: compressed + unpacked layers) | 2026-12-05 | Claude |
| AC-P6.1 | PENDING | Needs the workflows on GitHub plus branch protection (owner). Locally every CI step fails on a lint, type or test error | | |
| AC-P6.2 | PENDING | Needs a GitHub run. All CI steps ran locally in a clean worktree in ~3 min | | |
| AC-P6.3 | PASS | `scripts/check-action-pins.sh` runs in CI (job "Workflow hygiene"); fails on `actions/checkout@v5` | 2026-12-05 | Claude |
| AC-P6.4 | PASS | both workflows: top-level `permissions: contents: read`; no write-all (same script) | 2026-12-05 | Claude |
| AC-P6.5 | PASS (local) | CI's e2e steps run locally: `compose up --build --wait` with a CI-generated .env, then Playwright 2/2. GitHub run pending | 2026-12-05 | Claude |
| AC-P7.1 | PASS (local) | Every security.yml step ran locally with the same pinned images: gitleaks (full history) 0 leaks, pip-audit 0, pnpm audit 0, bandit 0, licences OK (224+14 packages), Trivy fs 0. GitHub run pending | 2026-12-05 | Claude |
| AC-P7.2 | PASS (local) | `requests==2.19.0` → pip-audit exit 1 (19 advisories) | 2026-12-05 | Claude |
| AC-P7.3 | PASS (local) | fake AWS key committed with `--no-verify` in a scratch repo → gitleaks exit 1 (2 leaks) | 2026-12-05 | Claude |
| AC-P7.4 | PASS | First scan found backend 7 HIGH, frontend 70 HIGH + 1 CRITICAL (stale base OS packages). Fixed: nginx 1.29→1.31 digest, `apt-get upgrade` / `apk upgrade` in runtime stages. Rescan: 0 fixable HIGH/CRITICAL in both; still uid 10001 / 101 | 2026-12-05 | Claude |
| AC-P7.5 | PASS (local) | Syft CycloneDX SBOM of backend image: 2865 components; CI uploads `sbom` artifact (GitHub run pending) | 2026-12-05 | Claude |
| AC-P7.6 | PENDING | Baseline, threat model, ASVS checklist need approval by 2 team members in the PR | | |
| AC-P7.7 | PENDING | Dependabot config for uv, npm, github-actions, docker; runs once on GitHub | | |
| AC-P8.1 | PASS | `validate_ideas.py`: 15 ideas, dev 5, held-out 10, S/M/L 5/6/4, 12 domains, 8 already exist, 1 vague (idea-04); runs in CI. Broken file (all held-out) → exit 1 | 2026-12-05 | Claude |
| AC-P8.2 | PENDING | Tag `eval-v1` after the team approves the ideas in the PR | | |
| AC-P8.3 | BLOCKED | Needs Q10: Anthropic eval key and budget. Dry run: worst case US$1.20 for 3 ideas (cap US$2) | | |
| AC-P8.4 | PASS (so far) | No key in repo or .env; script reads key only at call time, never prints or stores it; meta.json has no key field. Re-check after the real run | 2026-12-05 | Claude |
| AC-P8.5 | PASS | `--max-usd 0.001` → "ABORTED … No API call was made", exit 2 (checked before the key is read or the SDK is imported). Also refuses held-out ideas and CI | 2026-12-05 | Claude |
| AC-P9.1 | PENDING | ADR-000 template + ADR-001…008 written. ADR-002…005 Accepted (plan approval); ADR-001 Proposed (budget Q10); ADR-006 targets, ADR-007, ADR-008 Proposed until the team confirms / spike runs. Merge needed | | |
| AC-P9.2 | PENDING | `docs/ONBOARDING.md` written; needs a new team member to follow it | | |
| AC-P9.3 | PENDING | `docs/college-calendar.md` template; real dates needed from the college/guide | | |
| Roadmap gap | FIXED | Roadmap AC-M0.3/AC-M0.4 were missing from the M0 plan: added `scripts/check_keys.py` (no-cost key check, names missing variable) and `spikes/citation_spike.py`; both need the Anthropic key | 2026-12-05 | Claude |
| AC-P10.x | IN PROGRESS | Full local verification passed on final commit; open items listed in `exit-review.md` | 2026-12-05 | Claude |
