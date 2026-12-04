#!/usr/bin/env bash
# Fails if any workflow uses a third-party action not pinned to a full commit SHA,
# or a workflow lacks a top-level permissions block or grants write-all.
set -euo pipefail
status=0
bad=$(grep -rnE '^\s*-?\s*uses:\s' .github/workflows | grep -vE 'uses:\s+\./' | grep -vE '@[0-9a-f]{40}(\s|$)' || true)
if [ -n "$bad" ]; then echo "Actions not pinned to a commit SHA:"; echo "$bad"; status=1; fi
for f in .github/workflows/*.yml; do
  grep -qE '^permissions:' "$f" || { echo "$f: missing top-level permissions"; status=1; }
  if grep -qE 'write-all' "$f"; then echo "$f: grants write-all"; status=1; fi
done
[ $status -eq 0 ] && echo "check-action-pins: OK"
exit $status
