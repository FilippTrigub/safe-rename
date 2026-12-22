# 08 · Dry run on a real folder

- **Type:** feature
- **Status:** in progress
- **Parent:** [Safe bulk renamer](../prd.md)
- **Blocked by:** 07

## What to build

A user can run `renamer FOLDER FROM TO [FROM TO]...` on a real folder and see the numbered plan, or the reason for a refusal. Nothing changes on disk.

The tool lists the folder, gets 8 random candidate names from the kernel, calls the proved planner and prints the result. The examples move out of the entry point but can still be run.

## Acceptance criteria

- [ ] The plan is printed as numbered steps, and a refusal names the reason and the request it concerns
- [ ] A dry run leaves names, file identities and contents unchanged, checked in a scratch folder
- [ ] `--apply` counts only as the first argument, and is accepted there with a clear message that it is not available yet
- [ ] An odd number of names is refused, and a file called `--apply` or `-x` works as a name
- [ ] Names with spaces, tabs, newlines and bytes that are not text work, and unusual bytes are printed escaped
- [ ] Existing names that start with `renamer-tmp-` are reported as possible leftovers
- [ ] An unreadable folder gives a clear error before any planning
- [ ] The usage text states the size limit for one invocation and that a batch must not be split
- [ ] `./rattle --proved renamer` still exits with 0, and issue 03's examples can still be run and pass
