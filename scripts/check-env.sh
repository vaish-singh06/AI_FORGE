#!/usr/bin/env bash
# Refuses to start with placeholder secrets outside local development,
# and warns about them locally.
set -euo pipefail
ENV_FILE="${1:-.env}"
[ -f "$ENV_FILE" ] || { echo "Missing $ENV_FILE - run: make setup"; exit 1; }

app_env=$(grep -E '^APP_ENV=' "$ENV_FILE" | cut -d= -f2- || true)
placeholders=$(grep -E '=changeme$' "$ENV_FILE" | cut -d= -f1 || true)

if [ -n "$placeholders" ]; then
  if [ "${app_env:-local}" != "local" ]; then
    echo "ERROR: placeholder values in $ENV_FILE with APP_ENV=$app_env:"
    echo "$placeholders"
    exit 1
  fi
  echo "WARNING: placeholder 'changeme' values in $ENV_FILE (acceptable for local only):"
  echo "$placeholders" | sed 's/^/  - /'
fi

perm=$(stat -f '%Lp' "$ENV_FILE" 2>/dev/null || stat -c '%a' "$ENV_FILE")
if [ "$perm" != "600" ]; then
  echo "WARNING: $ENV_FILE should be private: chmod 600 $ENV_FILE"
fi
exit 0
