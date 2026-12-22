# 06 · Prove the whole plan

- **Type:** feature
- **Status:** in progress
- **Parent:** [Safe bulk renamer](../prd.md)
- **Blocked by:** 04, 05

## What to build

The planner is fully proved: for every input, all five promises hold.

This joins the proved checks and the proved walk. It shows that the emitted steps run without a clash, and that they turn the starting folder into exactly the folder the user asked for. This is the hardest issue. If it proves too large, say so and propose a split instead of weakening anything.

## Acceptance criteria

- [ ] `./rattle --proved renamer` exits with 0, with no axioms
- [ ] The planner's contract states all five promises, unchanged from issue 01, or the owner has approved the difference
- [ ] Rattle proves that no step touches an unrequested file, that every name in every step is valid, and that at most one file sits under the temporary name at any point
- [ ] All examples from issue 03 still pass
