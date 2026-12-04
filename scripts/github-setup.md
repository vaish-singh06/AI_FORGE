# GitHub settings that need a repo admin (M0 · P0)

These cannot be set from code. The repo owner applies them once in
**Settings** on https://github.com/vaish-singh06/AI_FORGE.

## 1. Visibility (Q9)
Settings → General → Danger zone → Change visibility → **Private**.

## 2. Pull requests
Settings → General → Pull Requests:
- [x] Allow squash merging (default message: PR title) — untick merge commits and rebase merging
- [x] Always suggest updating pull request branches
- [x] Automatically delete head branches

## 3. Branch protection for `main`
Settings → Rules → Rulesets → New branch ruleset, target `main`, enforcement **Active**, no bypass list:
- [x] Restrict deletions
- [x] Require linear history
- [x] Require a pull request before merging — 1 approval, dismiss stale approvals,
      require review from Code Owners, require conversation resolution
- [x] Require status checks to pass (add after P6): `backend`, `frontend`, `e2e`, `docker`,
      `security`, `commitlint` — and require branches to be up to date
- [x] Block force pushes

Note: on a free plan, rulesets on a **private** repo need GitHub Pro/Team or a
GitHub Education account. Students can get GitHub Pro free through GitHub Education.

## 4. Security
Settings → Code security:
- [x] Private vulnerability reporting
- [x] Dependency graph, Dependabot alerts, Dependabot security updates
- [x] Secret scanning + **Push protection**
- [x] Code scanning → CodeQL (the workflow is added in P7)

## 5. Labels and project board
Labels: `milestone:M0` … `milestone:M14`, `type:feat|fix|docs|chore|security`,
`area:backend|frontend|infra|eval|docs`, `priority:P0|P1|P2|P3`.
Project (Projects → New → Board): Backlog → Ready → In progress → Review → Done,
one card per M0 phase P0–P10.

With the GitHub CLI installed and logged in (`brew install gh && gh auth login`),
`scripts/github-labels.sh` creates the labels.
