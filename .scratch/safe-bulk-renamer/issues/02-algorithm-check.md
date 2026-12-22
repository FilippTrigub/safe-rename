# 02 · Check the algorithm on every small case

- **Type:** refinement
- **Status:** done
- **Parent:** [Safe bulk renamer](../prd.md)
- **Blocked by:** none

## What to build

A design mistake in the ordering shows up before any proof work, because redoing proofs is the largest avoidable cost.

A short Python checker takes a folder, the wanted renames and a plan, simulates the plan, and checks promises 1 to 3. It is not a second planner. A throwaway sketch of the PRD's algorithm (check, walk, emit) is run through it on every possible input up to about four files and four requests.

The checker stays, because issue 09 uses it on the real tool. The sketch does not.

## Acceptance criteria

- [x] The checker rejects hand-made bad plans: an overwrite, a missing source, an unmet request, a leftover temporary name, and an unrequested file that is moved and put back
- [x] The sketch passes the checker on every input up to about four files and four requests, in about a minute or less
- [x] For every input that the sketch refuses, the reason it gives is true
- [x] Any change the check forces on the algorithm is written in this issue's comments, and the sketch is not committed as part of the program

## Comments

### 2026-12-22: The algorithm holds on every small case, with one rule made explicit

**One change to the PRD's pseudocode: `walk` must stop at a request that is already done.** The pseudocode passes `walk` only `blocked_by`. Read literally, it fails on the chain `a -> c`, `b -> a`, given in that order. The first walk emits `a -> c`. The second starts at `b`, finds `a` as its blocker, and emits `a -> c` again. A blocker that is done has already moved away, so its old name is a free end. Issue 03 must build it this way. Nothing else changed.

**Result.** The sketch gave the right answer on all 38,635,612 input patterns (53,387,452 planner runs). It took 19 s on 32 processes, which is about 6 min 40 s of processor time.

For each input the run checked:

- The answer is a plan exactly when no refusal reason applies. The reasons were written separately, from `Justified` in the specification.
- A plan passes `renamer/checks/check_plan.py`, touches no file mapped to its own name, and uses only the first valid and free candidate as a temporary name.
- The reason for a refusal is true. A folder problem comes first, then the first bad request, then the temporary name.

**Bounds.** An input pattern stands for all inputs that differ only by renaming the names one to one, valid names to valid names. That is safe because the planner only asks whether two names are equal and whether a name is valid. Folder order and request order are not reduced.

| Part | Files, requests | Candidate lists | Patterns | Runs |
|---|---|---|---|---|
| Folder valid, no name twice | 0 to 4, 0 to 4 | If only the temporary name can fail: every list of up to 3. Otherwise three lists: a free one, none, and the first request's target followed by a free one | 5,867,148 | 20,618,988 |
| Folder with an invalid or repeated name | 0 to 4, 0 to 4 | One free candidate | 27,654,933 | 27,654,933 |
| All names mixed, with several different invalid names | 0 to 4, 0 to 4, with files + 2 × requests + candidates at most 9 | Every list of up to 2 | 5,113,531 | 5,113,531 |

The first two parts use one invalid name, and any number of names outside the folder. The parts overlap. So four files with four requests are covered for every request pattern, but not with every candidate list or with different invalid names at once.

**Planted bugs.** The run caught 16 of 17, among them: no temporary name, steps emitted forwards, the temporary name left behind, a false reason, and a walk that ignores done requests.

One cannot be caught: treating a walk that re-enters the middle of its path as a cycle. To re-enter at a request in the middle, two requests must have that request's old name as their target. The planner refuses that first, as `TargetTwice`. The sketch asserts that it never happens, and the assertion never failed. **This matters for issue 07,** which plants the same bug: the changed planner still keeps the contract, so a failing proof would only show that the proof script no longer fits.

**The checker.** `check_plan(names, requests, steps)` returns a list of problems, empty if the plan is good. Names are bytes, and requests and steps are pairs. Run directly, the file tests itself on hand-made good and bad plans. Its verdict matched a line-by-line transcription of the contract on 4,549,909 arbitrary small plans, 887 of them good. Removing or weakening any of its rules, 19 ways in all, made its own tests fail. Import it with `python3 -B`, or Python leaves a `__pycache__` in `renamer/checks/`.

The sketch and the exhaustive run are not in the repository.
