# 02 · Check the algorithm on every small case

- **Type:** refinement
- **Status:** in progress
- **Parent:** [Safe bulk renamer](../prd.md)
- **Blocked by:** none

## What to build

A design mistake in the ordering shows up before any proof work, because redoing proofs is the largest avoidable cost.

A short Python checker takes a folder, the wanted renames and a plan, simulates the plan, and checks promises 1 to 3. It is not a second planner. A throwaway sketch of the PRD's algorithm (check, walk, emit) is run through it on every possible input up to about four files and four requests.

The checker stays, because issue 09 uses it on the real tool. The sketch does not.

## Acceptance criteria

- [ ] The checker rejects hand-made bad plans: an overwrite, a missing source, an unmet request, a leftover temporary name, and an unrequested file that is moved and put back
- [ ] The sketch passes the checker on every input up to about four files and four requests, in about a minute or less
- [ ] For every input that the sketch refuses, the reason it gives is true
- [ ] Any change the check forces on the algorithm is written in this issue's comments, and the sketch is not committed as part of the program
