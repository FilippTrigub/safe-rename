# 05 · Prove the chain walk

- **Type:** feature
- **Status:** in progress
- **Parent:** [Safe bulk renamer](../prd.md)
- **Blocked by:** 01, 03

## What to build

Rattle confirms the key argument behind the ordering: following "who blocks me" from any request always ends, and ends in one of only two ways.

After the checks pass, each request is blocked by at most one other and blocks at most one. So a walk either reaches a free target name or comes back to its own start, never into the middle of its path. Start only when the owner has approved issue 01.

## Acceptance criteria

- [ ] Rattle proves that a walk always finishes
- [ ] Rattle proves that a walk ends at a free target name or at its own starting request
- [ ] Rattle proves that the path has no repeats, and that each request on it is blocked by the next
- [ ] Rattle proves that walks from different starts never share a request
- [ ] No axioms are used, and the contract from issue 01 is unchanged, or the owner has approved the difference
