#!/usr/bin/env bash
# Creates a throwaway .env for CI from .env.example with random passwords.
# The values exist only for the lifetime of the CI runner and are never printed.
set -euo pipefail
cp .env.example .env
for name in POSTGRES_PASSWORD FORGE_APP_PASSWORD FORGE_READONLY_PASSWORD; do
  value=$(openssl rand -hex 24)
  [ -n "${GITHUB_ACTIONS:-}" ] && echo "::add-mask::$value"
  case $name in
    POSTGRES_PASSWORD) role=forge_owner ;;
    FORGE_APP_PASSWORD) role=forge_app ;;
    FORGE_READONLY_PASSWORD) role=forge_readonly ;;
  esac
  sed -i.bak -E "s#^$name=changeme\$#$name=$value#; s#($role):changeme@#\1:$value@#g" .env
done
rm -f .env.bak
chmod 600 .env
if grep -vE '^[[:space:]]*#' .env | grep -q changeme; then echo "ci-env: placeholder left in .env" >&2; exit 1; fi
echo "ci-env: .env created"
