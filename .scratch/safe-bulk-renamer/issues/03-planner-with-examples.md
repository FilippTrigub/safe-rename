# 03 · Planner runs every example, unproved

- **Type:** feature
- **Status:** in progress
- **Parent:** [Safe bulk renamer](../prd.md)
- **Blocked by:** 02

## What to build

Running the program shows the planner solving every kind of batch, with no proofs yet.

The planner takes existing names, requests and candidate temporary names, and returns ordered steps or one refusal, as laid out in the PRD's Design Guidelines. The program's entry point runs the examples and reports each as passed or failed. The candidates in the examples are fixed, not random.

This issue does not wait for the owner's approval of issue 01, but it follows that contract as written.

## Acceptance criteria

- [ ] Examples pass for a simple rename, a chain given in either order, a swap, a three-way cycle, two separate cycles, and a name mapped to itself
- [ ] Every refusal reason in the PRD has an example that breaks exactly that one rule
- [ ] A target such as `../x` is refused as invalid
- [ ] The program exits with 0 when all examples pass and with another code when one fails, checked by breaking one on purpose
- [ ] Two cycles in one batch use the same temporary name, one after the other
