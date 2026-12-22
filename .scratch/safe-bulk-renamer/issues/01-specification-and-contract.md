# 01 · Write the specification and contract for review

- **Type:** feature
- **Status:** in progress
- **Parent:** [Safe bulk renamer](../prd.md)
- **Blocked by:** none

## What to build

The owner can read about a page and judge whether it says what they mean, before any proof is built on it. The proof takes this page on trust.

`GOAL.md` is updated to match the PRD: the refusal reasons, the two contract lines that bound the steps in between, the random temporary names, the input format, and "report every problem at once" under "Not building". The specification defines a folder, a step, running steps, a valid name and each refusal reason. The planner's contract states the five promises in terms of those definitions. (See PRD reference: Rattle guide, reference and skill.)

This issue has a checkpoint. After the work is merged into the phase branch, its status is `in review` until the owner approves the page, and only then `done`. Issues 02 and 03 don't wait for that.

## Acceptance criteria

- [ ] `GOAL.md` agrees with the PRD
- [ ] The specification and the contract cover all five promises, with one plain sentence next to each formal line
- [ ] The page lists what the model leaves out: other programs changing the folder, crashes, and bugs in Rattle
- [ ] About ten small facts about the specification are checked by Rattle, most of them negative, such as renaming onto an existing name failing. The unfinished planner may be left out of that build
- [ ] Changing the definition of running a step so that it ignores a taken target makes at least one fact fail
- [ ] No axioms are used
- [ ] The owner has approved the page
