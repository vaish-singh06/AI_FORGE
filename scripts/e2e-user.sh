#!/usr/bin/env bash
# Creates a throwaway user in the running Compose stack for Playwright and prints
# `export E2E_EMAIL=… E2E_PASSWORD=…` lines (use with eval). Local/CI only.
set -euo pipefail
cd "$(dirname "$0")/.."
email="e2e-$(date +%s)-$RANDOM@example.com"
password="$(openssl rand -hex 16)"
printf '%s\n' "$password" | docker compose -f infra/docker-compose.yml --env-file .env \
  exec -T backend python -m forge.cli create-user "$email" "E2E Tester" >/dev/null
if [ -n "${GITHUB_ACTIONS:-}" ]; then echo "::add-mask::$password" >&2; fi
printf 'export E2E_EMAIL=%q E2E_PASSWORD=%q\n' "$email" "$password"
