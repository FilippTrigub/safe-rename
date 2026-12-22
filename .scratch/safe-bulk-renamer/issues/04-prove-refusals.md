# 04 · Prove the refusals

- **Type:** feature
- **Status:** in progress
- **Parent:** [Safe bulk renamer](../prd.md)
- **Blocked by:** 01, 03

## What to build

Rattle confirms that the planner never refuses without cause and never lets a bad request through.

This covers the checks that run before any ordering: the folder list, the classification of a single request, and the choice of a free temporary name. Start only when the owner has approved issue 01.

## Acceptance criteria

- [ ] Rattle proves that every refusal the checks return is true, with positions that are in range
- [ ] Rattle proves that classifying a request returns a problem exactly when the request has one
- [ ] Rattle proves that the refusal concerns the first bad request in the order given
- [ ] Rattle proves that the chosen temporary name is valid, is not in the folder and is nobody's target, and that refusing over it means none of the candidates was free
- [ ] The proved parts always finish and never panic
- [ ] No axioms are used, and the contract from issue 01 is unchanged, or the owner has approved the difference
