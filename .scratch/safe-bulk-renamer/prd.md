# Safe bulk renamer: a proved planner and a thin command-line tool

- **Type:** feature
- **Status:** done

## Goal

A Linux command-line tool renames many files in one folder at once. Rattle proves that the plan it follows never overwrites or loses a file, even when names swap or form longer cycles.

It is done when:

- `./rattle --proved renamer` succeeds with no axioms, and the planner's contract states all five promises listed under Implementation Decisions.
- The planted bugs each make the proof fail.
- The tool passes the examples and the Python checker on real files in scratch folders.
- Without `--apply` the tool changes nothing, and with it an existing file is never overwritten, even one created after planning.

## Why

Renaming files one by one goes wrong easily: with `a -> b` and `b -> a`, the first rename destroys the original `b`. The logic that avoids this is short, easy to get wrong, and has a promise anyone can understand. That makes it a good first project for learning Rattle, and our idea search found no existing Rattle version.

## Scope

- **Planner (phase 1):** a pure function from existing names, wanted renames and candidate temporary names to either an ordered list of single renames or a refusal with a reason.
- **Tool (phase 2):** `renamer [--apply] FOLDER FROM TO [FROM TO]...`. It lists the folder, calls the planner, prints the plan, and runs it only with `--apply`.
- **Checks:** examples, facts about the specification, planted bugs, and a Python checker.

## Out of Scope

- Moving between folders, recursion, pattern or regex renaming, undo, and case-insensitive file systems.
- Reporting every problem in a batch at once. A refusal gives one reason. The design allows adding this later without waste.
- A journal or a `--resume` mode after an interrupted run.
- Proving which system calls the tool makes. This is tested instead.
- Reading renames from standard input or a file.
- Protection against a crash or power cut between steps, and against bugs in Rattle itself, which is an unaudited research preview.

## User Stories

1. As a user, I want to rename many files with one command, so that I don't have to do it one by one.
2. As a user, I want to swap two names, so that neither file is lost.
3. As a user, I want to rotate three or more names, so that longer cycles work too.
4. As a user, I want chains such as `a -> b`, `b -> c` to work in any order I type them, so that I don't have to think about ordering.
5. As a user, I want a file mapped to its own name to be accepted and left alone, so that generated batches don't fail.
6. As a user, I want to see the plan before anything changes, so that I can catch my own mistakes.
7. As a user, I want renames to happen only with `--apply`, so that I can't change files by accident.
8. As a user, I want the whole batch refused if any part of it is unsafe, so that I never get a half-applied mistake.
9. As a user, I want a refusal to name one true reason and the request it concerns, so that I can fix it.
10. As a user, I want a refusal when a source file does not exist, so that a typo is caught.
11. As a user, I want a refusal when the same source appears twice, so that an ambiguous request is caught.
12. As a user, I want a refusal when two files would get the same name, so that one doesn't replace the other.
13. As a user, I want a refusal when a target name belongs to a file I'm not renaming, so that it is not overwritten.
14. As a user, I want invalid names refused, so that `../x` can't move a file out of the folder.
15. As a user, I want files I didn't mention left untouched at every moment, so that even an interrupted run can't affect them.
16. As a user, I want every legal Linux name to work, including names with spaces, newlines or non-text bytes, so that no file is out of reach.
17. As a user, I want a file named `--apply` treated as a name when it appears where a name belongs, so that odd names are safe.
18. As a user, I want unusual bytes escaped when names are printed, so that a hostile file name can't disturb my terminal.
19. As a user, I want a file that another program creates in the meantime to survive, so that a race can't cost data.
20. As a user, I want the run to stop at the first error and list what was done and what remains, so that I can finish by hand.
21. As a user, I want to be told which file sits under a temporary name after a stop, so that I can put it back.
22. As a user, I want leftover temporary names from an earlier run pointed out, so that a stranded file is not forgotten.
23. As a reviewer, I want a specification of about a page in plain terms, so that I can judge it by reading.
24. As a reviewer, I want planted bugs to fail the proof, so that I know the contract has teeth.
25. As the developer, I want the algorithm checked over every small case before proving it, so that proofs aren't redone after a design mistake.

## Implementation Decisions

**The five promises.** Where the planner returns a plan, running it means:

1. Nothing is overwritten: each step's source exists and its target is free at that moment.
2. Every request is met.
3. Nothing else changes, and no temporary name is left behind.

For every input:

4. No needless refusals: it refuses only for a listed reason, and the reason is true.
5. It always finishes and never panics, except when memory runs out.

**Specification**

- A folder is the list of its current names. A file's position in the list is its identity.
- A step replaces the entry at the position of `from` with `to`. Running steps fails if `from` is absent, `to` is present, or the list has duplicates.
- Promises 1 to 3 are one equation: running the plan on the starting list gives the starting list with each requested name replaced by its target.
- Two further contract lines bound the steps in between. Every step's source is a file that was asked to be renamed. Every step's target is that file's requested name, or a name that was not in the folder and is nobody's target.
- After any part of the plan, at most one file sits under the temporary name.
- Names are byte strings. A valid name has 1 to 255 bytes, no NUL, no `/`, and is not `.` or `..`. Every name in every step is valid.

**Refusal reasons**

- An existing name appears twice (two positions).
- An existing or requested name is invalid.
- A source does not exist.
- The same source appears twice.
- Two requests share a target.
- A target belongs to a file that is not being renamed.
- None of the candidate temporary names is free.

Problems with the folder list come first, then the first bad request in the order given, then the temporary name. Which rule is shown for a request that breaks two is left open.

**Planner**

- The public function checks everything. An inner function assumes distinct names and does the ordering.
- One function classifies a single request: it returns a problem exactly when the request has one.
- Names are turned into positions once, by plain scans. Ordering then works on numbers.
- Chains are walked to their free end and emitted backwards. A cycle goes through the temporary name. A cycle's steps are never mixed with others.
- The tool generates 8 candidates of the form `renamer-tmp-<16 hex digits>` from kernel random bytes. The planner uses the first that is valid and free, and refuses if none is. It checks this up front, even without a cycle. The planner cannot generate them itself, because proved-terminating code does no IO.

**Tool**

- The grammar goes by position: `--apply` counts only as the first argument. Everything after the folder is a name, taken as raw bytes. An odd number of names is refused. One invocation holds about 2 MB of names.
- One function is the only caller of the kernel's rename. It always uses `renameat2` with `RENAME_NOREPLACE`, never retries, and never falls back to a plain rename.
- The folder is opened once, and the same handle serves the listing and every rename. The listing includes every entry except `.` and `..`, and a read error stops the tool before planning.
- With `--apply` it prints the full numbered plan first, then each step before running it. If output cannot be written, it stops before the next rename.
- Rattle proves the tool memory-safe, and nothing more.

## Design Guidelines

This is pseudocode in Rattle's style. It has not been compiled.

```text
renamer/
  GOAL.md
  src/main.rt        # phase 1: runs the examples; phase 2: the tool's entry point
  src/planner.rt     # plan(): checks, then the inner planner
  src/order.rt       # walk() and emit()
  src/examples.rt    # examples with expected results
  src/tool.rt        # phase 2: arguments, listing, printing, execute()
  specs/Lib.antt     # the page to review: folder, step, run, valid name, refusals
  proofs/            # invariants, lemmas, facts about the specification
  checks/            # Python checker, planted bugs, tests on real files
```

```text
struct Request { from: Name, to: Name }      // Name = Vec<u8>
struct Step    { from: Name, to: Name }

enum Refusal {
    DuplicateExisting { first, second },     // positions in the folder list
    InvalidExisting   { at },
    InvalidRequest    { at },                // positions in the request list
    SourceMissing     { at },
    SourceTwice       { at, other },
    TargetTwice       { at, other },
    TargetTaken       { at, holder },
    NoFreeTemporary,
}
```

```text
#[total]
pub fn plan(names: &[Name], requests: &[Request], candidates: &[Name])
    -> Result<Vec<Step>, Refusal>
  ensures  Ok(steps)  => run(steps, names) = Some(renamed(requests, names))
  ensures  Ok(steps)  => every step touches only requested files,
                         uses only valid names, and at most one file
                         is under the temporary name at any point
  ensures  Err(why)   => justified(why, names, requests, candidates)

// specs
run([], folder)            = Some(folder)
run(step :: rest, folder)  = if distinct(folder) and step.from in folder
                                and step.to not in folder
                             then run(rest, folder with step.from replaced by step.to)
                             else None
```

```text
plan(names, requests, candidates):
  refuse if a name in names is invalid or repeated
  refuse at the first request where classify(request) finds a problem
  temporary = first valid, free candidate, else refuse
  blocked_by = for each request, the request whose file holds its target, if any
  for each request not done and not mapped to itself:
    (path, closed) = walk(request, blocked_by)
    steps += emit(path, closed, temporary)

emit(path, closed, temporary):
  if closed: first move path[0] to temporary
  emit the rest of the path from its end backwards
  if closed: finally move temporary to path[0].to

execute(folder_handle, steps):               // the only caller of renameat2
  for each step: print it, rename without overwriting, stop on any error
  return how many succeeded, and the error if any
```

## Testing Decisions

A good test here checks what happens to files, not how the planner works inside. There are two seams, plus checks on the specification:

- **The planner's public function.** The proof covers every input. Examples run through `main`: simple rename, chain, swap, three-way cycle, self-rename, and each kind of refusal. Each refusal example breaks exactly one rule, but for the one that shows which of two bad requests is reported.
- **The built tool on real files,** in freshly created scratch folders only. Tests cover the same examples; names with a leading dash, newline, tab or space, a 255-byte name, and a file called `--apply`; a file created at a target after planning; and a dry run that changes nothing. An `strace` check confirms one no-overwrite rename per step.
- **The specification itself.** About ten tiny facts, mostly negative, such as "renaming onto an existing name fails". The proof takes the specification on trust, so nothing else checks it.
- **Planted bugs,** on a copy of the crate and run on demand. They include skipping the temporary name, always refusing, and a walk that ignores requests that are already done.
- **The Python checker** simulates a plan and checks promises 1 to 3. It is not a second planner. It first runs on a throwaway sketch of the algorithm, over every case up to about four files and four requests, before proof work starts. Later it runs on the real tool.

`rattle-run` neither proves nor runs `#[test]` functions: we confirmed that a false assertion in one did not fail the build. That is why the examples live in `main`.

## References

- `renamer/GOAL.md`: the original goal. The decisions here extend it, and it has been updated to match.
- Rattle at commit `3237c1496bb7566637d2bacf51c67d8c984d4e56`: `rattle/docs/GUIDE.md`, `rattle/docs/REFERENCE.md` and `skills/rattle/SKILL.md` in `github.com/anthropics/rattle`.

## Further Notes

- **Checkpoint:** work stops once, after the specification and contract, for the owner's review with a plain sentence per line. Only the proofs wait. The checker, the sketch and the unproved planner go on.
- **Later changes** to the specification or contract stop the work until the owner has seen the difference.
- Because candidates are random, a dry run and the following `--apply` run show different temporary names. The steps are otherwise the same if the folder has not changed.
- If a proof can't be finished, say which goal is open. Never weaken the contract, add an assumption or allow an axiom to get a pass.

## Comments

### 2026-12-22: Kickoff

Work happens on the phase branch `prd/safe-bulk-renamer`. Each issue gets its own branch `issue/<NN>-<slug>`, merged into the phase branch with `--no-ff` once its checks pass. The owner merges the phase branch into `main`.

The issues are built one at a time, in number order:

| Issue | Blocked by |
|---|---|
| 01 Specification and contract | none |
| 02 Algorithm check | none |
| 03 Planner with examples | 02 |
| 04 Prove the refusals | 01, 03 |
| 05 Prove the chain walk | 01, 03 |
| 06 Prove the whole plan | 04, 05 |
| 07 Planted bugs | 06 |
| 08 Dry-run tool | 07 |
| 09 Apply renames | 08 |

Issue 01 stays `in review` after its merge until the owner approves the specification. Issues 02 and 03 go on meanwhile, and 04 waits for the approval.

### 2026-12-22: Decisions after issues 01 to 03

The owner left these to the agent; the reasons are in the comments of issues 01, 02 and 07.

- The contract has two lines more than this PRD lists: `every_request_met` and `no_reason_to_refuse`.
- `walk` treats a request that is already done as a free end. The pseudocode above leaves that out.
- One planted bug is replaced, because it could never happen.

### 2026-12-22: All nine issues are merged into the phase branch

| Issue | Merge | What it added |
|---|---|---|
| 01 | `0039cca` | The specification, the contract of `plan`, and 15 proved facts about them |
| 02 | `b98e180` | `check_plan.py`; the algorithm held on 53 million small cases |
| 03 | `cfe1bc9` | The planner and 26 examples |
| 04 | `4ae0805` | Proof of the refusals |
| 05 | `90c7f2e` | Proof of the chain walk |
| 06 | `5abdc9b` | Proof of the whole plan |
| 07 | `b4edbe0` | 16 planted bugs, all caught |
| 08 | `f61e787` | The tool, with a dry run |
| 09 | `5a999f1` | `--apply` |

All checks pass on the merged branch: `./rattle --proved renamer`, with no axioms, and every script in `renamer/checks/`. Next come a code review and its fixes.

Known gaps:

- The contract does not say in which order reasons are reported. Only the code of `plan` puts folder problems first and the temporary name last. "First bad request" is proved, but in the contract of the inner `first_problem`.
- The contract would allow a file mapped to its own name to take a detour. Examples and tests show that the planner makes no step for it.
- The contract would also allow three more things that the planner doesn't do: a temporary name that is not one of the candidates, the steps of a cycle mixed with others, and a needless detour of a requested file through a temporary name.
- Three refusals (a repeated name in the folder list, an invalid existing name, no free temporary name) can't be provoked with real files. The planner's examples cover them, but nothing tests the text that the tool prints for them.
- Not tested: a kill or a power cut during a run, network file systems, and a file system that really lacks the no-overwrite flag. That last error is simulated.

### 2026-12-22: Code review done, ready for the owner

The review of `main...HEAD` found nothing critical and no way for the tool itself to overwrite or lose a file. Every finding that keeps to this plan is fixed (`fe8ad4e` to `cb8ef6a`). The main ones were in the text after a stop: it is now true even if an error arrives after the rename took place, and it no longer leads the user to a plain `mv`.

Open, for the owner to decide:

- **S1, S2:** the proved code changes lists in place, against a general style rule, and has five similar scans. Recommended: leave it, since a change reopens finished proofs.
- **`rattle`:** its memory limit allows the same amount again in swap, and its container can write the whole repository.
- **`setup.sh`:** its Debian base images are not pinned by digest. The compiler comes from an unofficial build, whose library proofs are taken on trust.

### 2026-12-22: The owner decided

- **S1, S2:** the proved code stays as it is.
- **`rattle`:** the memory limit now includes swap, and the container can write only to `.cache/`.
- **`setup.sh`:** the Debian base image is pinned by digest. The unofficial compiler stays, and the README says so.

## Proof

Run on `cb8ef6a`, 2026-12-22. Open rows come first.

| Claim | Result | Evidence |
|---|---|---|
| A kill or power cut during a run | **Not tested** | Out of scope above |
| Network file systems, and one that lacks the no-overwrite flag | **Not tested** | Both errors are only simulated. On an SMB share, a "permission denied" might arrive after a rename took place, and the report would then be wrong |
| The printed text for `DuplicateExisting`, `InvalidExisting` and `NoFreeTemporary` | **Not tested** | Real folders don't lead to them. The planner's examples cover the refusals themselves |
| All five promises hold for every input, with no axioms | Passed | `./rattle --proved renamer`, exit 0; `proofs.sh` |
| The specification means what it says | Passed | `facts.sh`: 15 facts, and one fails when a taken target is ignored |
| Planted bugs make the proof fail | Passed | `planted_bugs.py`: 16 of 16 caught, 2 harmless changes let through |
| The planner's examples | Passed | `examples.sh`: 26 of 26 |
| The plan checker rejects bad plans | Passed | `check_plan.py`: 20 tests |
| Without `--apply` nothing changes | Passed | `dry_run.py`: 41 tests on real files |
| `--apply` gives the right folder, never overwrites, and stops with a true report | Passed | `apply.py`: 36 tests, with 2,000 random batches and a foreign file at each of 17 steps |
| One no-overwrite rename per step, and no other | Passed | `trace.py`, with strace |
| A single place in the code renames | Passed | `one_rename.py`: 4 tests |

A three-way cycle, run by hand in a fresh scratch folder, where each file held its old name:

```
Plan with 4 steps:
1. "a" -> "renamer-tmp-8998170709983eee"
2. "c" -> "a"
3. "b" -> "c"
4. "renamer-tmp-8998170709983eee" -> "b"
Step 1 of 4: "a" -> "renamer-tmp-8998170709983eee"
Step 2 of 4: "c" -> "a"
Step 3 of 4: "b" -> "c"
Step 4 of 4: "renamer-tmp-8998170709983eee" -> "b"
Done: 4 renames.
```

Afterwards `a` held "was c", `b` held "was a" and `c` held "was b".
