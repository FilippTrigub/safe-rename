#!/usr/bin/env bash
# Has Rattle check the facts in proofs/Facts.antt against specs/Lib.antt, with no axioms.
# Then plants a mistake in a copy of the specification, so that running a step ignores a taken
# target, and checks that Rattle no longer accepts the facts.
#
# The copies leave out the planner, whose own proof is a separate matter.
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
work=.cache/facts-check
crate=$work/renamer # The folder's name is the crate's name, which the specification imports.
rule=' && not (contains folder step.to)'
output=

fail() {
  echo "FAIL: $*" >&2
  [ -z "$output" ] || printf '%s\n' "$output" >&2
  exit 1
}

# Copies the types and the specification, and the proof modules named as arguments.
assemble() {
  local module
  rm -rf "$crate"
  mkdir -p "$crate/src" "$crate/proofs"
  cp -r renamer/specs "$crate/specs"
  cp renamer/src/model.rt "$crate/src/model.rt"
  printf '#![targets("x86_64-linux")]\n\nmod model;\n\nfn main() {}\n' > "$crate/src/main.rt"
  : > "$crate/proofs/Lib.antt"
  for module in "$@"; do
    cp "renamer/proofs/$module.antt" "$crate/proofs/$module.antt"
    echo "pub mod $module" >> "$crate/proofs/Lib.antt"
  done
}

# Removes the rule about taken targets from the copy, and nothing else.
plant() {
  local file=$crate/specs/Lib.antt text
  text=$(cat "$file")
  [ "$(grep -cF -- "$rule" "$file")" = 1 ] || fail "may_run no longer has the text '$rule' once"
  printf '%s\n' "${text/"$rule"/}" > "$file"
}

proves() {
  output=$(./rattle --proved "$crate" 2>&1)
}

cd "$root"
export RATTLE_MEMORY="${RATTLE_MEMORY:-4g}"
trap 'rm -rf "$work"' EXIT

assemble Facts
proves || fail "Rattle does not accept the facts"
echo "ok: Rattle proves every fact, with no axioms"

assemble
plant
proves || fail "the planted specification does not even build without the facts"

assemble Facts
plant
if proves; then fail "every fact still holds when a taken target is ignored"; fi
# An open goal, not a syntax or build error: the specification built above, and Rattle names
# the fact whose proof it lost.
[[ $output == *"found no proof"*"proofs/Facts.antt"*"taken_target_fails"* ]] ||
  fail "the planted copy fails for another reason than the fact about taken targets"
echo "ok: Rattle rejects the fact taken_target_fails when a step ignores a taken target"
