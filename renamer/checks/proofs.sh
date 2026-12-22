#!/usr/bin/env bash
# Has Rattle check every proof in the program, with no axioms. Any open goal or other error fails.
#
# Then plants a bug in each of a few copies of the program, and checks that Rattle rejects each.
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
work=.cache/proofs-check

fail() {
  echo "FAIL: $*" >&2
  exit 1
}

# Proves a crate, and writes what Rattle says to a file, with the exit code as its last line.
prove() {
  local status=0
  ./rattle --proved --build-only "$1" > "$2" 2>&1 || status=$?
  echo "exit $status" >> "$2"
}

# Reads that file, and prints a line `FUNCTION GOAL` for each open goal, or `! TEXT` for any
# other error, and for output that is not complete.
open_goals() {
  awk '
    /^error/ { errors++; name = "" }
    /^error: `[^`]+` has goals that (proofs\/ doesn.t answer|its tactic doesn.t prove)$/ {
      split($0, part, "`"); name = part[2]; next
    }
    /^error/ { print "! " $0 }
    /^    goal / && name != "" { sub(/,.*/, "", $2); print name, $2; goals++ }
    /^found [0-9]+ errors?$/ { total = $2 }
    /^exit [0-9]+$/ { status = $2 }
    END {
      if (errors != total) print "! Rattle reports " total + 0 " errors and prints " errors + 0
      if ((status == 0) != (errors == 0)) print "! Rattle exits with " status
      if (errors > 0 && goals == 0) print "! no open goal is named"
    }' "$1"
}

# For each error in a file of proofs/, prints the name of the answer or lemma that has it.
broken_answers() {
  local file line
  sed -nE 's|^ *--> /work/(.*/proofs/[^:]*):([0-9]+):.*|\1 \2|p' "$1" | while read -r file line; do
    head -n "$line" "$file" | sed -nE 's/^pub ([^ ]+).*/\1/p' | tail -n 1
  done
}

# plant BUG FUNCTION OLD NEW: replaces the text OLD, which must occur once in the file of FUNCTION,
# in a copy of the program. FUNCTION is a name as Rattle prints it, such as `order-walk` for `walk`
# in order.rt. BUG says what is then wrong. The copy must still build, so that only a proof can
# fail. Then a goal of that function must be open, or its answer in proofs/ must no longer fit, and
# nothing else may fail.
plant() {
  local crate=$work/renamer output=$work/output bug=$1 function=$2 old=$3 new=$4
  local file=${function%%-*}.rt text rest wrong
  rm -rf "$crate"
  mkdir -p "$crate"
  cp -r renamer/src renamer/specs renamer/proofs "$crate/"
  text=$(cat "$crate/src/$file")
  rest=${text#*"$old"}
  [[ $rest != "$text" && $rest != *"$old"* ]] || fail "$file no longer has the text '$old' once"
  printf '%s\n' "${text/"$old"/"$new"}" > "$crate/src/$file"
  ./rattle --build-only "$crate" > "$output" 2>&1 ||
    fail "the program does not build if $bug:"$'\n'"$(cat "$output")"
  prove "$crate" "$output"
  # The names of the answers that no longer fit say more than these two lines of `open_goals`.
  wrong=$(open_goals "$output" | grep -vE '^! (error: |no open goal is named$)' || true; broken_answers "$output")
  [ -n "$wrong" ] || fail "Rattle accepts that $bug"
  ! grep -v "^$function[ -]" <<< "$wrong" || fail "something outside $function fails too if $bug"
  echo "ok: Rattle rejects the program if $bug"
}

cd "$root"
rm -rf "$work"
mkdir -p "$work"
trap 'rm -rf "$work"' EXIT

prove renamer "$work/output"
wrong=$(open_goals "$work/output")
[ -z "$wrong" ] || fail "goals are open or errors exist:"$'\n'"$wrong"
[ "$(tail -n 1 "$work/output")" = "exit 0" ] || fail "Rattle does not exit with 0"
echo "ok: Rattle proves the whole program, with no axioms"

# One at a time, since each run takes about 2 GB of memory.
plant 'classify returns a wrong position' \
  planner-classify 'Some(Refusal::TargetTwice { at, other })' \
  'Some(Refusal::TargetTwice { at: other, other: at })'
plant 'classify misses a target that is taken' \
  planner-classify 'if request_from(requests, &request.to).is_none() {' 'if false {'
plant 'first_problem looks at no request' \
  planner-first_problem 'let mut at = 0;' 'let mut at = requests.len();'
plant 'free_candidate accepts a name that is a target' \
  planner-free_candidate '&& request_to(requests, candidate).is_none()' ''
plant 'folder_problem misses a name that occurs twice' \
  planner-folder_problem 'if first < i {' 'if false {'
plant 'blockers looks for the source instead of the target' \
  planner-blockers 'blocked_by.push(request_from(requests, &request.to));' \
  'blocked_by.push(request_from(requests, &request.from));'
plant 'mark forgets the requests on the path' \
  planner-mark 'done[i] = true;' 'done[i] = false;'
plant 'walk enters requests that are done' \
  order-walk 'if done[blocker] {' 'if false {'
plant 'walk does not stop at its start' \
  order-walk 'if blocker == start {' 'if false {'
plant 'walk reports a chain as a cycle' \
  order-walk $'if done[blocker] {\n            return (path, false);' \
  $'if done[blocker] {\n            return (path, true);'
plant 'walk reports a cycle as a chain' \
  order-walk 'return (path, true);' 'return (path, false);'
plant 'emit does not use the temporary name' \
  order-emit 'if !closed {' 'if true {'
