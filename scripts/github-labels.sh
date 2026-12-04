#!/usr/bin/env bash
# Creates the project's GitHub labels. Requires: gh CLI, logged in with repo access.
set -euo pipefail
REPO="${REPO:-vaish-singh06/AI_FORGE}"
mk() { gh label create "$1" --repo "$REPO" --color "$2" --force >/dev/null && echo "label: $1"; }
for i in $(seq 0 14); do mk "milestone:M$i" "0e8a16"; done
for t in feat fix docs chore security; do mk "type:$t" "1d76db"; done
for a in backend frontend infra eval docs; do mk "area:$a" "fbca04"; done
for p in 0 1 2 3; do mk "priority:P$p" "d93f0b"; done
mk "dependencies" "0366d6"
