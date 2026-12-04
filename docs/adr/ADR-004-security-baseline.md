# ADR-004: Security baseline adoption

- **Status:** Accepted (M0 plan approval); the documents themselves need 2 reviewers (AC-P7.6)
- **Date:** 2026-12-05

## Decision
- Target **OWASP ASVS 5.0 Level 1**, tracked in `docs/security/ASVS-L1-checklist.md`.
- Rules in `docs/security/SECURITY-BASELINE.md`; threats in `docs/security/THREAT-MODEL.md`.
- Automated checks, all blocking: gitleaks (pre-commit + CI full history), pip-audit,
  pnpm audit (high+), bandit + Ruff `S`, eslint-plugin-security, CodeQL (security-extended),
  Trivy (images + filesystem, fixable HIGH/CRITICAL), licence check (no GPL/AGPL/SSPL),
  SBOM via Syft, Dependabot weekly.
- Scanners run from **digest-pinned official images**, actions are **SHA-pinned**.

## Consequences
Some PRs will be blocked by new advisories unrelated to their change; fixing them first is
expected. Baseline changes need a new ADR.
