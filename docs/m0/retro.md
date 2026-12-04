# M0 retrospective (draft — complete with the team)

## What slowed us down
- **Version drift between tools.** FastAPI 0.165 broke with opentelemetry-api 1.46; typescript-eslint,
  jsx-a11y and openapi-typescript forced TypeScript 5.9 / ESLint 9. → Pin upper bounds when a
  combination is known-good; let Dependabot propose upgrades one group at a time.
- **Stale base images.** Digest pinning froze OS packages with 70+ HIGH CVEs until Trivy ran. →
  Images now upgrade OS packages at build; Dependabot bumps digests weekly.
- **Local environment collisions.** A developer's own Postgres on 5432. → `DB_PORT` in `.env`, documented.
- **Plan vs roadmap gaps.** The M0 plan missed `check_keys.py`, the citation spike and two ADRs. →
  Before closing a milestone, diff its plan against the roadmap's AC/TC list.

## What worked
- Phase gates with written evidence caught real problems (500s without security headers,
  wrong 413 status, unpinned images) before they spread.
- Negative tests for every guard (lint, secrets, vulnerable dependency, cost cap) proved the checks bite.

## Change for M1
- Get external dependencies (keys, budget, repo admin) settled at kickoff, not at the end.
- Run CI on GitHub from the first phase so "pending GitHub" rows don't pile up.

## To add as a team
- What was hard to understand? What would you do differently?
