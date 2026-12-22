#!/usr/bin/env bash
# Runs the examples, which must all pass. Then changes what one example expects, and checks that
# the program reports that example and exits with 1.
#
# The examples are a program of their own. Rattle builds only src/main.rt, so this runs a copy in
# which src/examples.rt takes its place.
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
work=.cache/examples-check
count=26 # How many examples there are. One that is lost must not go unnoticed.
crate=$work/renamer
right='steps(&[("a", "t"), ("b", "a"), ("t", "b")]),'
wrong='steps(&[("b", "t"), ("a", "b"), ("t", "a")]),'
output=

fail() {
  echo "FAIL: $*" >&2
  [ -z "$output" ] || printf '%s\n' "$output" >&2
  exit 1
}

# Replaces the steps that the swap expects with another good plan for the same swap.
plant() {
  local file=$crate/src/main.rt text
  text=$(cat "$file")
  [ "$(grep -cF -- "$right" "$file")" = 1 ] || fail "the examples no longer have the text '$right' once"
  printf '%s\n' "${text/"$right"/"$wrong"}" > "$file"
}

cd "$root"
export RATTLE_MEMORY="${RATTLE_MEMORY:-4g}"
trap 'rm -rf "$work"' EXIT

rm -rf "$work"
mkdir -p "$crate"
cp -r renamer/src renamer/specs renamer/proofs "$crate/"
mv "$crate/src/examples.rt" "$crate/src/main.rt"

output=$(./rattle "$crate" 2>&1) || fail "an example fails"
passed=$(grep -c '^ok: ' <<< "$output") || true
[ "$passed" = "$count" ] || fail "$passed examples pass, and not $count"
echo "ok: all $count examples pass"

plant
status=0
output=$(./rattle "$crate" 2>&1) || status=$?
[ "$status" = 1 ] || fail "the program exits with $status, not 1, when an example fails"
[ "$(grep '^FAILED: ' <<< "$output")" = "FAILED: swap" ] || fail "the program does not report just the swap"
echo "ok: the program reports a broken example and exits with 1"
