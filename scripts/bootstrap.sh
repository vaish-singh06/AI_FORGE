#!/usr/bin/env bash
# One-time developer setup. Safe to re-run. Never overwrites an existing .env.
set -euo pipefail
cd "$(dirname "$0")/.."

red() { printf "\033[31m%s\033[0m\n" "$*"; }
ok()  { printf "\033[32m✔\033[0m %s\n" "$*"; }

need() {
  command -v "$1" >/dev/null 2>&1 || { red "Missing tool: $1 — $2"; exit 1; }
  ok "$1 found"
}
need git    "install from https://git-scm.com"
need uv     "install: curl -LsSf https://astral.sh/uv/install.sh | sh"
need node   "install Node $(cat .nvmrc) (e.g. via nvm)"
need pnpm   "run: corepack enable"
need docker "install Docker Desktop"

node_major=$(node -p 'process.versions.node.split(".")[0]')
[ "$node_major" -ge "$(cat .nvmrc)" ] || { red "Node $(cat .nvmrc)+ required, found $node_major"; exit 1; }

if [ ! -f .env ]; then
  cp .env.example .env && ok "created .env from .env.example — edit the 'changeme' values"
else
  ok ".env already exists (left unchanged)"
fi
chmod 600 .env
if ! grep -qE '^CREDENTIAL_ENCRYPTION_KEY=.+' .env; then
  key=$(openssl rand -base64 32)
  if grep -q '^CREDENTIAL_ENCRYPTION_KEY=' .env; then
    sed -i.bak -E "s#^CREDENTIAL_ENCRYPTION_KEY=.*#CREDENTIAL_ENCRYPTION_KEY=$key#" .env && rm -f .env.bak
  else
    printf '\nCREDENTIAL_ENCRYPTION_KEY=%s\n' "$key" >> .env
  fi
  ok "generated CREDENTIAL_ENCRYPTION_KEY in .env (encrypts users' provider keys)"
fi

uv python install "$(cat .python-version)" >/dev/null && ok "Python $(cat .python-version)"
if [ -d backend ]; then (cd backend && uv sync --frozen) && ok "backend dependencies"; fi
if [ -d frontend ]; then (cd frontend && pnpm install --frozen-lockfile) && ok "frontend dependencies"; fi

command -v pre-commit >/dev/null 2>&1 || uv tool install pre-commit
pre-commit install --install-hooks >/dev/null && ok "git hooks installed"

echo
echo "Next: make dev   (then open http://localhost:5173)"
