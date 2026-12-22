# 06 · Prove the whole plan

- **Type:** feature
- **Status:** done
- **Parent:** [Safe bulk renamer](../prd.md)
- **Blocked by:** 04, 05

## What to build

The planner is fully proved: for every input, all five promises hold.

This joins the proved checks and the proved walk. It shows that the emitted steps run without a clash, and that they turn the starting folder into exactly the folder the user asked for. This is the hardest issue. If it proves too large, say so and propose a split instead of weakening anything.

## Acceptance criteria

- [x] `./rattle --proved renamer` exits with 0, with no axioms
- [x] The planner's contract states all five promises, unchanged from issue 01, or the owner has approved the difference
- [x] Rattle proves that no step touches an unrequested file, that every name in every step is valid, and that at most one file sits under the temporary name at any point
- [x] All examples from issue 03 still pass

## Comments

### 2026-12-22: The whole plan is proved

`./rattle --proved renamer` exits with 0 and runs the 26 examples. No axioms are used. The contract of `plan`, `specs/Lib.antt` and `model.rt` are unchanged, and so is every function body.

**Where each criterion is met**

| Criterion | Where |
|---|---|
| Full verdict, no axioms | `renamer/checks/proofs.sh` demands exit code 0 and has no list of open goals any more |
| The contract is unchanged | `git diff 90c7f2e -- renamer/specs renamer/src/model.rt` is empty, and `plan` has no changed line |
| Requested files, valid names, one temporary file | `only_requested_moves`, `only_valid_names` and `at_most_one_temporary` of `plan`, from `steps_run` of `order` |
| Examples | `renamer/checks/examples.sh` |

**How the proof goes**

- `Runs` in `proofs/Runs.antt` joins all that the contract says of the steps in one predicate over the list of steps: each step may run, moves a requested file, has valid names, and leaves at most one file under an unclaimed name. `runs_append` puts two such lists together. So no lemma about `run` over `++` or `take` was needed.
- `place` in `proofs/Spots.antt` gives the folder on the way: a file has its target if its request is done, and its old name otherwise. `spot` is the same, but the files that `aside` picks have the temporary name.
- `target_free` in `proofs/Emits.antt` is the core: a request's target is free if the request that blocks it is done.
- `proofs/WalkSteps.antt` has the chain (`chain_runs`), the cycle (`cycle_runs`) and one turn of the loop (`turn_runs`). In a cycle, the first request counts as done from the start. While its file is aside, that has no effect, and the rest of the cycle is then an ordinary chain.

**Contracts that changed**

- `order` has two new `requires`, `requests_valid` and `temporary_valid`, and `plan` proves both. The folder is in its one `ensures`, `steps_run`, which holds for every folder that meets four conditions. `plan` proves the four for its own folder.
- `emit` has `chain` and `cycle`, and `emit_backwards` has `appended`: the exact steps that they add.

**A ghost parameter does not work here.** `order` could take the folder as `ghost names: { .. }`, but a caller whose parameters are all references can only pass a constant for it. So the clause is quantified instead.

**For 07**

- In a proved program, most planted bugs break an answer in `proofs/`, which shows as a type error and not as an open goal. `proofs.sh` handles both.
- A failing proof shows only that the proof no longer fits, not that the contract is broken. One example: if `order` does not skip a request for a file's own name, the proof fails, but the plan moves that file to the temporary name and back, which the contract allows (see the comments of 01). Choose bugs that break a promise, and check that with `check_plan.py` or an example.
- These bugs were also tried in throwaway copies, and Rattle rejected each: `order` starts at a request that is done, `emit` leaves out the last step of a cycle, `order` returns no steps, `order` does not call `mark`, `plan` always refuses.

**For 08**

- The planner's promises hold for the folder list that it is given. The tool has to list the folder completely.
- `plan` has no `requires`, so the tool can pass anything.
