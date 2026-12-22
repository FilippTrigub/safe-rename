# 08 · Dry run on a real folder

- **Type:** feature
- **Status:** done
- **Parent:** [Safe bulk renamer](../prd.md)
- **Blocked by:** 07

## What to build

A user can run `renamer FOLDER FROM TO [FROM TO]...` on a real folder and see the numbered plan, or the reason for a refusal. Nothing changes on disk.

The tool lists the folder, gets 8 random candidate names from the kernel, calls the proved planner and prints the result. The examples move out of the entry point but can still be run.

## Acceptance criteria

- [x] The plan is printed as numbered steps, and a refusal names the reason and the request it concerns
- [x] A dry run leaves names, file identities and contents unchanged, checked in a scratch folder
- [x] `--apply` counts only as the first argument, and is accepted there with a clear message that it is not available yet
- [x] An odd number of names is refused, and a file called `--apply` or `-x` works as a name
- [x] Names with spaces, tabs, newlines and bytes that are not text work, and unusual bytes are printed escaped
- [x] Existing names that start with `renamer-tmp-` are reported as possible leftovers
- [x] An unreadable folder gives a clear error before any planning
- [x] The usage text states the size limit for one invocation and that a batch must not be split
- [x] `./rattle --proved renamer` still exits with 0, and issue 03's examples can still be run and pass

## Comments

### 2026-12-22: The dry run works on real folders

`renamer FOLDER FROM TO [FROM TO]...` prints the plan or the reason for a refusal. `./rattle --proved renamer` proves the tool memory-safe with no axioms, and no new proof was needed. The planner, its contracts, the specification and the proofs are unchanged.

| File | Contents |
|---|---|
| `src/tool.rt` | Usage text, arguments, `answer()`, output, exit codes |
| `src/folder.rt` | `Folder`: opened once, lists every entry |
| `src/temporary.rt` | The 8 random candidates, and which names look like leftovers |
| `src/report.rt` | The text of plans, refusals and leftovers |

**Choices where the PRD was silent**

- Exit codes: 0 for a printed plan, 1 for a refusal, 2 for wrong usage or a system error.
- The plan goes to standard output. Refusals, leftovers and errors go to standard error.
- Without arguments, the tool prints its usage and exits with 0. `./rattle renamer` needs that.
- A folder without any names after it is wrong usage. `--apply` with correct arguments exits with 2 and never opens the folder.
- Each byte that is a quote (`"` or `'`), a backslash or not printable ASCII is escaped, so `é` shows as `\xc3\xa9`.

**The examples** are now a program of their own. Rattle builds only `src/main.rt`, so `examples.sh` and `planted_bugs.py` put `src/examples.rt` in its place in a copy. `planted_bugs.py` examines two copies at once if 12 GB of memory are available, and then takes 60 seconds instead of 98.

**The check** is `renamer/checks/dry_run.py`, which takes about 2 seconds. In every run of the tool it compares names, inode numbers, kinds, contents and times. Linux also kills the tool if it makes a system call that is not on a short list, or opens a file other than to read it. `check_plan.py` judges the plans as printed. Eight mistakes planted by hand in the tool each made the check fail, such as reading only the first part of a long folder list or skipping hidden files.

**Not tested:** the texts for `DuplicateExisting`, `InvalidExisting` and `NoFreeTemporary`. Real folders and random names don't lead to them.

**For 09**

- Rattle's `io::stdout()` and `println!` report success when standard output is closed. The tool writes with `io::write_all` instead, through `print` and `warn` in `tool.rt`. With `println!`, renames would go on without any output.
- If the reader of a pipe is gone, as after `| head`, the tool gets an error and is not killed. So 09 can still report where it stopped.
- `Folder::names` works once, because the handle is then at the end of the list. A rename can use the same handle through `as_raw_fd`.
- `strace` is not installed on this machine. `gdb` is, and so is seccomp, which `dry_run.py` already uses.
- `check_plan.py` is far too slow for a plan with thousands of steps.
