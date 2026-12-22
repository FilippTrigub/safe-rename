# 07 · Planted bugs make the proof fail

- **Type:** feature
- **Status:** in progress
- **Parent:** [Safe bulk renamer](../prd.md)
- **Blocked by:** 06

## What to build

The owner can see that the contract has teeth: breaking the planner on purpose makes Rattle refuse it.

One command plants each bug in a copy of the program, never in the working files, and confirms that the proof fails. It runs on demand, not on every build. This completes phase 1.

## Acceptance criteria

- [ ] Each of these is refused: skipping the temporary name in a cycle, always refusing, emitting a chain in the wrong order, a walk that ignores requests that are already done, leaving the temporary name behind, and giving a false reason
- [ ] The script checks that each failure is an unproved goal and not a syntax or build error
- [ ] The script confirms that the unbroken copy proves
- [ ] The script reports each bug as caught or missed, and exits with an error if one is missed
- [ ] The working files are the same before and after a run

## Comments

### 2026-12-22: One planted bug replaced

The list had "treating a walk that re-enters the middle of its path as a cycle". Issue 02 showed that this cannot happen: it needs two requests with the same target, which the planner refuses first. A planner with that bug keeps every promise, so a failing proof would say nothing about the contract. "A walk that ignores requests that are already done" gives wrong plans, and replaces it. The owner left this decision to the agent.
