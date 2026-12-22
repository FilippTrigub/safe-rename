# 07 · Planted bugs make the proof fail

- **Type:** feature
- **Status:** todo
- **Parent:** [Safe bulk renamer](../prd.md)
- **Blocked by:** 06

## What to build

The owner can see that the contract has teeth: breaking the planner on purpose makes Rattle refuse it.

One command plants each bug in a copy of the program, never in the working files, and confirms that the proof fails. It runs on demand, not on every build. This completes phase 1.

## Acceptance criteria

- [ ] Each of these is refused: skipping the temporary name in a cycle, always refusing, emitting a chain in the wrong order, treating a walk that re-enters the middle of its path as a cycle, leaving the temporary name behind, and giving a false reason
- [ ] The script checks that each failure is an unproved goal and not a syntax or build error
- [ ] The script confirms that the unbroken copy proves
- [ ] The script reports each bug as caught or missed, and exits with an error if one is missed
- [ ] The working files are the same before and after a run
