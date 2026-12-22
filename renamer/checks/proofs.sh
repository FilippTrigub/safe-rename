#!/usr/bin/env bash
# Has Rattle check every proof in the program, with no axioms. Any open goal or other error fails.
# That a broken program fails is a separate check: planted_bugs.py.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/../.."
export RATTLE_MEMORY="${RATTLE_MEMORY:-4g}"

output=$(./rattle --proved --build-only renamer 2>&1) || {
  printf '%s\n' "$output" "FAIL: Rattle does not prove the program" >&2
  exit 1
}
echo "ok: Rattle proves the whole program, with no axioms"
