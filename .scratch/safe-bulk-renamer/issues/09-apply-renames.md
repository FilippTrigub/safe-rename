# 09 · Rename for real with --apply

- **Type:** feature
- **Status:** done
- **Parent:** [Safe bulk renamer](../prd.md)
- **Blocked by:** 08

## What to build

A user can add `--apply` and have the plan carried out, without ever losing a file, even if another program interferes.

One function is the only place that renames, always without overwriting. It stops at the first error, never retries and never falls back to a plain rename. The Python checker from issue 02 confirms the result on real files. `--apply` is only ever run in freshly created scratch folders during this work.

## Acceptance criteria

- [x] All examples from issue 03 give the right result on real files, with every file still present once and its content unchanged
- [x] The full plan is printed before the first rename, and each step before it runs
- [x] A file created at a target after planning survives with its content, and the tool stops there
- [x] A stop reports the steps done, the step that failed and why, the steps remaining, and any file under a temporary name with the name it should have. The tool then exits with an error
- [x] If the output cannot be written, no further rename happens
- [x] A system-call trace shows one `renameat2` per step, in order, each with the no-overwrite flag, and no other rename call
- [x] The program has a single rename call site, and a check fails if a second one appears
- [x] The Python checker passes on many random small batches run through the real tool
- [x] `./rattle --proved renamer` still exits with 0

## Comments

### 2026-12-22: The tool renames with --apply

`renamer --apply FOLDER FROM TO...` prints the whole plan, then each step before it runs, and then `Done: 4 renames.` The planner, its contracts, the specification and the proofs are unchanged, and `./rattle --proved renamer` exits with 0, with no axioms.

`Folder::rename_if_free` in `src/folder.rt` is the only place that renames. It makes one `renameat2` call with `RENAME_NOREPLACE`, in the folder that was listed, and every error is final. Rattle proves that both names it gives to Linux end at their first zero byte. A name for which that fails a check at run time stops the tool.

**After an error** the tool lists the steps done, the one that failed and those not started. If a file sits under the temporary name, it says what the file was called, is called now and should be called. It also warns against running the same command again, which could undo a swap that is already done.

**Choices where the PRD was silent**

- Exit code 3 means an error after files were renamed. Exit code 2 now always means that nothing was renamed. If all steps are done and only the last message can't be printed, the code is 3.
- The plan and the steps go to standard output, and the report goes to standard error.
- If Linux answers `EINVAL` or `ENOSYS`, the report adds that Linux or the file system can't rename without the risk of overwriting.
- An empty plan prints `Nothing to do` and exits with 0.

**The checks**

| Script | What it does | Time |
|---|---|---|
| `apply.py` | Real files: the examples, odd names, races, lost output, errors, and 2000 random batches with a fixed seed | 5 s |
| `trace.py` | `strace` in a small Docker image, also with errors that strace injects | 2 s, longer the first time |
| `one_rename.py` | Reads `src/`, and fails if any other code names a function that renames, links or removes | 1 s |

- `start` in `dry_run.py` refuses `--apply` for any folder outside the script's own scratch folder. In each run it starts, Linux kills the tool if it makes a rename that could overwrite.
- The races don't depend on timing. The tool's output is a pipe of one page that is already nearly full, so the tool hangs exactly while it prints the chosen step.
- 21 mistakes planted by hand in throwaway copies were each caught, such as dropping the flag, going on after an error, and printing a step after it runs. With the flag dropped and the limit on system calls lifted, the race tests alone catch the overwrite too.
- Remove the image with `docker rmi renamer-strace:local`. Docker passes only text as arguments, so `trace.py` has no names with other bytes. `apply.py` does.

**Not tested:** a kill or a power cut in the middle of a run, a file system that really lacks the no-overwrite rename (the error is simulated), and network file systems, where an error may come after the rename took place.
