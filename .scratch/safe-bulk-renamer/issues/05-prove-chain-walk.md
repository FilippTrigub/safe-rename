# 05 · Prove the chain walk

- **Type:** feature
- **Status:** done
- **Parent:** [Safe bulk renamer](../prd.md)
- **Blocked by:** 01, 03

## What to build

Rattle confirms the key argument behind the ordering: following "who blocks me" from any request always ends, and ends in one of only two ways.

After the checks pass, each request is blocked by at most one other and blocks at most one. So a walk either reaches a free target name or comes back to its own start, never into the middle of its path. Start only when the owner has approved issue 01.

## Acceptance criteria

- [x] Rattle proves that a walk always finishes
- [x] Rattle proves that a walk ends at a free target name or at its own starting request
- [x] Rattle proves that the path has no repeats, and that each request on it is blocked by the next
- [x] Rattle proves that walks from different starts never share a request
- [x] No axioms are used, and the contract from issue 01 is unchanged, or the owner has approved the difference

## Comments

### 2026-12-22: The walk is proved

Rattle proves every goal of `walk`, `blockers` and `mark`, with no axioms. No function body changed. The contract of `plan`, `specs/Lib.antt` and `model.rt` are unchanged.

**Where each criterion is stated**

| Criterion | Clause or lemma |
|---|---|
| A walk always finishes | `#[total]` on `walk`. The measure is the number of requests minus the length of the path, and `at_most` in `proofs/Paths.antt` shows that a path without repeats is never longer than that number |
| It ends at a free target or at its own start | `free_end` and `cycle` of `walk`, one for each value of the flag |
| No repeats, and each request is blocked by the next | `no_repeats` and `each_blocks_next` of `walk` |
| Walks from different starts share no request | `walks_share_nothing` in `proofs/Paths.antt`, from `none_done` of `walk` and `marks` of `mark` |

**Walks that share nothing.** `walks_share_nothing` is about any number of walks, one after another, where `mark` follows each. Its two assumptions have the text of the two clauses. It is not applied inside `order`, whose proof is issue 06. In a throwaway copy, a function that called `walk`, `mark` and `walk` was proved to return two paths with no common request, and the proof failed without the `mark`. `walks_never_meet` is the version without `done`: two walks over the same requests, where neither start is on the other path, share nothing.

**Contracts that changed**

- `walk` has a new `requires start_not_done`, and seven `ensures`. `order` has to prove the new line, and its `if` tests just that.
- `blockers` has `same_length`, `blocked` and `not_blocked`: the blocker of a request is a request whose source is its target, and there is none only if no source is.
- `mark` has `same_length`, `marks` and `marks_no_other`: a request is done afterwards exactly if it was before or is on the path.

**Checks.** `checks/refusals.sh` is now `checks/proofs.sh`, since it covers more than the refusals. It plants six more bugs: four in `walk`, one in `blockers` and one in `mark`. A copy of the program without `plan`, `order` and the two `emit` functions got Rattle's full verdict, with exit code 0.

**What is still open:** 25 goals, in `planner-order` (14), `order-emit_backwards` (6) and the five clauses of `plan` about its steps.

**For 06**

- The `requires` of `walk` in `order`: `blocks_at_most_one` follows from `blocked` and `targets_differ`, and `blockers_exist` from `blocked` and `same_length`. The invariant needs the length of `done`.
- `order` knows nothing about the folder yet. It needs `names` as a ghost or in its clauses, that every source is in the folder, that a target in the folder is also a source, and that the temporary name is unclaimed.
- The folder after some steps: each file has its target if its request is done, and its old name otherwise. In a cycle, the first file has the temporary name meanwhile.
- Why a target is free: only one request has that name as its target, and it has not run yet. The file that had the name is gone, because its request is done, is later on the path, or never existed.
- The contract leaves a cycle of one request possible: a request for its own name. `order` skips those. No other request on a path can block itself, by `blocks_at_most_one` with `no_repeats` or `none_done`.
- `at_extended` and `each_extended` in `proofs/Paths.antt` say what stands in a list after a `push`. They hold for any list, so also for the steps.
- A pair that a function returns is `result.0` and `result.1` in a clause.
- To use a fact about a `Vec` after a `push`, prove it for `old ++ [ new ]` and move it with `subst` and `sym known.push.ensures.value`.
- In a `for` loop over a slice, `grind_qf` proves `known.LOOP.ITERATOR ≡ known.in-Some.field-0.now ∷ known.borrow-next.new`.
