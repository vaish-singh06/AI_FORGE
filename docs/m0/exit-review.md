# M0 exit review

Date: 2026-12-05 · Branch: `m0/p9-docs` (stacked P0→P9) · Status: **Engineering complete locally; NOT yet closed.**
M0 closes (tag `v0.0.1-m0`) only when every row below is PASS (AC-P10.1).

## Final local verification (2026-12-05, fresh image build from the final commit)

Stack healthy (`/version` → `21d610f`), Nginx CSP present · `make lint` ✔ · `make typecheck` ✔ ·
backend 33 tests, 91.95% coverage ✔ · frontend 12 tests ✔ · Playwright 2/2 ✔ ·
ideas validator ✔ · action pins ✔ · `pre-commit run --all-files` ✔ · Trivy 0 fixable HIGH/CRITICAL ✔ ·
gitleaks full history 0 ✔ · pip-audit / pnpm audit / bandit / licences ✔.

## Objectives (plan §2)

| Objective | Status | Evidence / what is left |
|---|---|---|
| O1 Repo, conventions, protections | 🟡 | Conventions and hooks done. **Branch protection, private visibility, labels: repo owner** (`scripts/github-setup.md`) |
| O2 Backend skeleton | ✅ | P2, P4 rows in `evidence.md` |
| O3 Frontend skeleton | ✅ | P3 rows |
| O4 One-command environment | ✅ | P5 rows (fresh-person run pending, AC-P5.5) |
| O5 CI pipeline | 🟡 | All jobs pass locally; **needs first GitHub run** |
| O6 Security baseline | 🟡 | Docs + scanners done; **2 team approvals** of docs needed |
| O7 Eval set + baseline | 🟡 | Set + validator done; **tag `eval-v1` after approval; baseline needs Anthropic key/budget (Q10)** |
| O8 Decisions, process, onboarding | 🟡 | ADRs and docs written; **ADR merge, roles, real calendar dates** needed |

## What blocks closing M0

| # | Item | Who | Unblocks |
|---|---|---|---|
| 1 | Push branches and open PRs (needs your go-ahead) | You / Claude | AC-P6.1, 6.2, 6.5, P7.1, 7.5, 7.7 |
| 2 | Repo settings: private, branch protection with required checks, push protection, labels | Repo owner | AC-P0.1–0.3, 0.6, P6.1, TC-M0.2 |
| 3 | Q10: Anthropic eval key + monthly budget → fill ADR-001 | Budget holder | AC-P8.3, TC-M0.3/0.4, ADR-008 |
| 4 | Run `run_baseline.py` and `citation_spike.py`; fill `eval/baseline/NOTES.md` | Any member with the key | AC-P8.3, AC-M0.4, AC-M0.6 |
| 5 | Team review: ideas (then tag `eval-v1`), security docs (2 approvals), ADRs, success targets | Team | AC-P7.6, P8.2, P9.1, TC-M0.5 |
| 6 | Fresh-clone run by a teammate on another laptop (incl. Windows/WSL) | Teammate | AC-P1.1, P5.5, P9.2, P10.3, TC-M0.1 |
| 7 | Roles R1–R4, team agreements, college dates | Team + guide | AC-M0.8, AC-P9.3 |
| 8 | Demo, retro sign-off, tag `v0.0.1-m0` on `main` | Team | AC-P10.5 |
