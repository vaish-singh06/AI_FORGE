# Contributing to FORGE

## Workflow

1. Pick or open an issue; assign yourself.
2. Branch from `main`: `<type>/<issue>-<slug>`, e.g. `feat/42-intake-form`, `fix/57-health-timeout`.
3. Commit with **Conventional Commits**: `type(scope): summary` — types `feat fix docs chore
   refactor test ci build perf security revert`. The commit hook and CI check this.
4. Keep PRs small: **under ~400 changed lines** (lockfiles and generated files excluded).
   Split larger work into stacked PRs.
5. Open a PR using the template; CI must be green; **1 approval** (CODEOWNERS for
   security-relevant paths). Reviews are answered **within 1 working day**.
6. Squash-merge. The PR title becomes the commit message, so it must also be a Conventional Commit.

## Definition of Done (from the roadmap's cross-cutting standards)

- [ ] Every acceptance criterion passes, checked by someone other than the author.
- [ ] Manual test cases run and logged in [`m0/test-log.md`](m0/test-log.md) (or the milestone's log) with evidence.
- [ ] Automated tests for new code pass in CI; coverage stays ≥ 80% backend.
- [ ] Prompts touched are versioned, and their evaluation effect is noted in the PR.
- [ ] README and setup steps still work on a clean clone.
- [ ] Any significant design choice has an ADR in [`adr/`](adr/).
- [ ] No open P1 bug (blocks a run or corrupts data).
- [ ] If the pipeline changed: cost and time per run re-measured and recorded.
- [ ] Demonstrated to the guide or mentor (milestone end).

## Review checklist

- Does it do what the issue asks, and nothing surprising beyond it?
- Tests: new behaviour tested, including failure paths; no flaky sleeps.
- Security ([baseline](security/SECURITY-BASELINE.md)): input validated (`RequestModel`),
  ownership checked, no secrets, no raw SQL, no `dangerouslySetInnerHTML`, errors leak nothing,
  untrusted content never treated as instructions.
- API changes: `make gen-api` run and the client committed; ADR-005 followed.
- Migrations: reversible; tested up and down.
- Logs: no idea text, prompts or personal data at INFO.

## Adding a dependency

State in the PR: **why** (what it saves us), **licence** (no GPL/AGPL/SSPL — CI checks),
**maintenance** (recent releases, open issues), **size**, and alternatives considered.
Prefer the standard library or an existing dependency.

## Rules that are easy to break by accident

- **Never put a secret in a `VITE_*` variable.** Everything `VITE_*` is public in the browser bundle.
- **Never commit `.env`.** If a secret leaks, revoke it first ([SECURITY.md](../SECURITY.md)).
- **Never tune prompts on held-out evaluation ideas** (ADR-006). Use `dev` ideas only.
- Never edit `eval/ideas.yaml` after the `eval-v1` tag.
- Never weaken a CI or security check to get a PR green; fix the cause or write an ADR.
