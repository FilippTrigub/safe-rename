# 09 · Rename for real with --apply

- **Type:** feature
- **Status:** in progress
- **Parent:** [Safe bulk renamer](../prd.md)
- **Blocked by:** 08

## What to build

A user can add `--apply` and have the plan carried out, without ever losing a file, even if another program interferes.

One function is the only place that renames, always without overwriting. It stops at the first error, never retries and never falls back to a plain rename. The Python checker from issue 02 confirms the result on real files. `--apply` is only ever run in freshly created scratch folders during this work.

## Acceptance criteria

- [ ] All examples from issue 03 give the right result on real files, with every file still present once and its content unchanged
- [ ] The full plan is printed before the first rename, and each step before it runs
- [ ] A file created at a target after planning survives with its content, and the tool stops there
- [ ] A stop reports the steps done, the step that failed and why, the steps remaining, and any file under a temporary name with the name it should have. The tool then exits with an error
- [ ] If the output cannot be written, no further rename happens
- [ ] A system-call trace shows one `renameat2` per step, in order, each with the no-overwrite flag, and no other rename call
- [ ] The program has a single rename call site, and a check fails if a second one appears
- [ ] The Python checker passes on many random small batches run through the real tool
- [ ] `./rattle --proved renamer` still exits with 0
