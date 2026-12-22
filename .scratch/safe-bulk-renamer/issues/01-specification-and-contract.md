# 01 · Write the specification and contract for review

- **Type:** feature
- **Status:** done
- **Parent:** [Safe bulk renamer](../prd.md)
- **Blocked by:** none

## What to build

The owner can read about a page and judge whether it says what they mean, before any proof is built on it. The proof takes this page on trust.

`GOAL.md` is updated to match the PRD: the refusal reasons, the two contract lines that bound the steps in between, the random temporary names, the input format, and "report every problem at once" under "Not building". The specification defines a folder, a step, running steps, a valid name and each refusal reason. The planner's contract states the five promises in terms of those definitions. (See PRD reference: Rattle guide, reference and skill.)

This issue has a checkpoint. After the work is merged into the phase branch, its status is `in review` until the owner approves the page, and only then `done`. Issues 02 and 03 don't wait for that.

## Acceptance criteria

- [x] `GOAL.md` agrees with the PRD
- [x] The specification and the contract cover all five promises, with one plain sentence next to each formal line
- [x] The page lists what the model leaves out: other programs changing the folder, crashes, and bugs in Rattle
- [x] About ten small facts about the specification are checked by Rattle, most of them negative, such as renaming onto an existing name failing. The unfinished planner may be left out of that build
- [x] Changing the definition of running a step so that it ignores a taken target makes at least one fact fail
- [x] No axioms are used
- [x] The owner has approved the page

## Comments

### 2026-12-22: Ready for the owner's review

Please read `renamer/specs/Lib.antt` and the contract of `plan` in `renamer/src/planner.rt`. `plan` is an unfinished stub that panics, so `./rattle --proved renamer` fails until issue 06.

**Checks.** `./rattle renamer` exits with 0. `renamer/checks/facts.sh` exits with 0: Rattle proves all 15 facts with no axioms, and rejects fact 1 once running a step ignores a taken target. A proved build of the whole crate leaves only the goals about the stub's panic open, so the contract is well formed.

**One contract line goes beyond the PRD's sketch: `every_request_met`.** The PRD says that one equation covers promises 1 to 3. It misses part of promise 2. With `c -> b` and no file `c`, or with both `a -> b` and `a -> c`, a plan could satisfy the equation and silently ignore a request. The extra line states promise 2 for each request.

**Choices where the PRD was silent**

- The order in which problems are reported is not in the public contract. The PRD's five promises ask only for a true reason. Issue 04 proves the order on the inner checks.
- "At most one file under the temporary name" counts every file whose name was not in the folder and is nobody's target. The plan doesn't say which name is the temporary one.
- `DuplicateExisting` names the earlier position first. `SourceTwice` and `TargetTwice` only need two different positions.
- `run` checks for duplicates before each step, as in the PRD's pseudocode. So an empty plan runs on any list.

**What the contract leaves open**, because the PRD doesn't promise it:

- A plan may be returned, though a refusal reason applies, in four cases: the folder has a duplicate or invalid name that no step has to touch, the same request is given twice, or no candidate is free and none is needed.
- A temporary name need not be one of the candidates.
- A file mapped to its own name could be moved to a temporary name and back. Any other requested file could take a similar detour before it ends up under its new name.
- With no free candidate, every batch may be refused, as the PRD asks.

### 2026-12-22: The review of the page is closed

The owner saw the whole page and left the open decisions to the agent ("examine the pros and cons and decide yourself"). Decided:

- **`every_request_met` stays.** The PRD's equation alone can hold while a request is ignored.
- **`no_reason_to_refuse` is new in the contract of `plan`:** if there is a plan, no refusal reason applies. Without it, a planner that accepts the same request twice would keep the contract. `specs/Lib.antt` is unchanged. Fact 14 already shows that a plain swap satisfies the line.

From here on, a change to the specification or the contract stops the work until the owner has seen the difference.
