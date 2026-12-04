#!/usr/bin/env bash
# Fails if a production dependency uses a strong copyleft licence (GPL/AGPL/SSPL).
# LGPL is allowed. Exceptions need an ADR and an entry in ALLOW below.
set -euo pipefail
ALLOW="${LICENSE_ALLOW:-}"   # space-separated package names approved in an ADR
deny='(^|[^L])(A?GPL|GNU General Public|GNU Affero|SSPL)'
status=0
root=$(cd "$(dirname "$0")/.." && pwd)

backend=$(cd "$root/backend" && uv run --frozen --no-dev --with pip-licenses -q \
  pip-licenses --from=mixed --format=csv --with-system 2>/dev/null | tail -n +2)
frontend=$(cd "$root/frontend" && pnpm licenses list --prod --json | python3 -c '
import csv,json,sys
w=csv.writer(sys.stdout)
for lic,pkgs in json.load(sys.stdin).items():
    for p in pkgs: w.writerow([p["name"],(p.get("versions") or [""])[0],lic])')

while IFS= read -r line; do
  [ -z "$line" ] && continue
  name=$(echo "$line" | cut -d, -f1 | tr -d '"')
  if echo "$line" | cut -d, -f3- | grep -qE "$deny"; then
    case " $ALLOW " in *" $name "*) echo "allowed by ADR: $line" ;; *) echo "DENIED: $line"; status=1 ;; esac
  fi
done <<< "$backend"$'\n'"$frontend"

echo "check-licenses: $(echo "$backend" | grep -c .) backend, $(echo "$frontend" | grep -c .) frontend packages checked"
exit $status
