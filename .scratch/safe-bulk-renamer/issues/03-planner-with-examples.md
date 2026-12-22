# 03 · Planner runs every example, unproved

- **Type:** feature
- **Status:** done
- **Parent:** [Safe bulk renamer](../prd.md)
- **Blocked by:** 02

## What to build

Running the program shows the planner solving every kind of batch, with no proofs yet.

The planner takes existing names, requests and candidate temporary names, and returns ordered steps or one refusal, as laid out in the PRD's Design Guidelines. The program's entry point runs the examples and reports each as passed or failed. The candidates in the examples are fixed, not random.

This issue does not wait for the owner's approval of issue 01, but it follows that contract as written.

## Acceptance criteria

- [x] Examples pass for a simple rename, a chain given in either order, a swap, a three-way cycle, two separate cycles, and a name mapped to itself
- [x] Every refusal reason in the PRD has an example that breaks exactly that one rule
- [x] A target such as `../x` is refused as invalid
- [x] The program exits with 0 when all examples pass and with another code when one fails, checked by breaking one on purpose
- [x] Two cycles in one batch use the same temporary name, one after the other

## Comments

### 2026-12-22: The planner solves every example, unproved

`./rattle renamer` runs 26 examples, all pass, and it exits with 0. `renamer/checks/examples.sh` also breaks the swap example in a copy, and checks that the program reports just that one and exits with 1. The contract, the specification and `model.rt` are unchanged.

**Extra check, not committed.** On 2,945,375 small inputs the built planner gave the same steps as the sketch from issue 02. Every plan passed `check_plan.py`, and every refusal was true. The reason differed from the sketch's only where a request breaks both `SourceTwice` and `TargetTwice`, which the PRD leaves open. The inputs were: up to 3 files with up to 2 requests, and up to 2 files with 3 requests, over 6 names; 3 files with 3 requests over 4 names; and 4 files with 4 requests, over 6 targets.

**One limit of the examples.** An invalid source can't break exactly one rule: if it is not in the folder it is also missing, and if it is, the folder list is invalid. So the examples of `InvalidRequest` all use an invalid target.

**For the proofs (04 to 06)**

- `./rattle --proved renamer` fails with open goals only, 105 of them in 17 functions. `same`, `is_valid`, `main` and `examples.rt` have none.
- No inner function has an `ensures` yet. Callers see only contracts, so 04 and 05 have to add them.
- These inner functions have a `requires`: `classify`, `order`, `mark`, `walk`, `emit` and `emit_backwards`. Each caller has to prove it. `walk` needs "no request blocks two others", because otherwise it could enter a cycle in the middle and never end.
- `walk` does not require that its start is not done, though `order` makes sure of it. 05 needs that to prove that walks share no request.
- In a trial with `auto` as the default tactic, and only bounds and measures as invariants, Rattle closed every goal of the search loops, `classify`, `blockers` and `emit`. Left were `plan`, `order`, `walk` and `emit_backwards`, which had no invariant, and one bound in `mark`, which needs the invariant that the length stays the same.
