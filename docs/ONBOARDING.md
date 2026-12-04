# Onboarding — day one

Goal: from nothing to a merged first PR in **under 1 hour** (AC-P9.2). If any step here is
wrong or missing, fixing this file is your first PR.

## 1. Install tools (15 min)

| Tool | macOS | Windows (WSL 2 Ubuntu) / Linux |
|---|---|---|
| Git | `xcode-select --install` | `sudo apt install git` |
| uv | `curl -LsSf https://astral.sh/uv/install.sh \| sh` | same |
| Node 24 + pnpm | `brew install node@24 && corepack enable` | install via [nvm](https://github.com/nvm-sh/nvm): `nvm install 24 && corepack enable` |
| Docker | Docker Desktop (≥ 4 GB memory) | Docker Desktop with WSL integration / Docker Engine |
| gitleaks | `brew install gitleaks` | release binary from GitHub |

On Windows, clone and work **inside WSL**, not on `C:\`.

## 2. Get access

Ask the team lead for: GitHub repo access, the team chat channel, the meeting calendar.
You do **not** need an Anthropic key to work on M0/M1 code; keys are given per person later
(ADR-001), never shared in chat.

## 3. Run it (10 min)

```bash
git clone https://github.com/vaish-singh06/AI_FORGE.git && cd AI_FORGE
make setup        # checks tools, creates .env, installs deps and git hooks
# edit .env: replace every `changeme` with `openssl rand -hex 24` output (same value
# in the matching *_DATABASE_URL lines)
make dev          # wait until frontend is healthy
```

Open <http://localhost:5173>: it should say **Backend: healthy**. Problems → README "Troubleshooting".

## 4. Run the checks (5 min)

In a second terminal: `make lint typecheck test e2e`. All green.

## 5. Read (15 min)

1. [`README.md`](../README.md) and `make help`
2. [`CONTRIBUTING.md`](CONTRIBUTING.md) — workflow, Definition of Done, rules
3. [`security/SECURITY-BASELINE.md`](security/SECURITY-BASELINE.md)
4. ADRs in [`adr/`](adr/) — why things are the way they are
5. The roadmap: [`FORGE-roadmap.html`](FORGE-roadmap.html) — your milestone

## 6. First PR (15 min)

Pick an issue labelled `good first issue` (or fix something in this file), branch
`docs/<issue>-<slug>`, commit `docs(onboarding): ...`, push, open a PR, ask for review.

## Who owns what

| Area | Owner | Backup |
|---|---|---|
| Backend / pipeline | R1: ___ | ___ |
| Frontend | R2: ___ | ___ |
| Retrieval, evaluation | R3: ___ | ___ |
| Infra, CI, security | R4: ___ | ___ |
| Budget and API keys | ___ | ___ |

Roles R1–R4 are assigned at kickoff (roadmap AC-M0.8); fill in the names in the first team meeting.
