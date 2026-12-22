# Goal: a bulk renamer that provably never loses a file

We are building a small Rattle program that renames many files in one folder at
once. Rattle must prove that its plan never overwrites or loses a file, even
when names swap (`a -> b`, `b -> a`) or form longer cycles.

## Why

Renaming one by one goes wrong easily. With `a -> b` and `b -> a`, the first
rename destroys the original `b`. The fix is to order the steps carefully and
to break cycles with a temporary name. That logic is short, easy to get wrong,
and has a promise anyone can understand.

## Phase 1: the planner

A pure function. It does not touch the disk.

**Input**
- the names that exist in the folder now
- the renames the user wants, as `from -> to` pairs
- candidates for a temporary name, which the tool makes from random bytes

**Output**, one of:
- a list of single renames, in the order to run them
- a refusal with one reason, and the positions of the names or requests it concerns

**It refuses when**
- an existing name appears twice in the folder list
- an existing or requested name is invalid
- a `from` name does not exist
- the same `from` appears twice
- two requests share a `to` name
- a `to` name belongs to a file that is not being renamed
- none of the candidate temporary names is free

Problems with the folder list come first, then the first bad request in the
order given, then the temporary name. Which rule is shown for a request that
breaks two is left open.

A valid name has 1 to 255 bytes, no NUL, no `/`, and is not `.` or `..`.
Renaming a file to its own name is allowed and produces no step.

**Temporary names.** The tool generates 8 candidates of the form
`renamer-tmp-<16 hex digits>` from the kernel's random bytes. The planner uses
the first that is valid, not in the folder and nobody's target. It checks this
up front, even when there is no cycle.

### What we prove

For every input where the planner returns a plan, running its steps in order on
the starting folder means:

1. **Nothing is overwritten.** Each step's source exists and its target is free
   at that moment.
2. **Every request is met.** Each file ends up under the name asked for.
3. **Nothing else changes.** Files not mentioned keep their names, and no
   temporary names are left behind.

Further lines of the contract bound the steps in between:

- **Every step's source** is a file that was asked to be renamed.
- **Every step's target** is that file's requested name, or a name that was not
  in the folder and is nobody's target.
- Every name in every step is valid.
- After any part of the plan, at most one file is under the temporary name.
- If there is a plan, none of the reasons to refuse applies.

And for every input:

4. **No needless refusals.** It refuses only for a reason listed above, and the
   reason it gives is true. Without this, a planner that always refuses would
   pass.
5. **It always finishes** and never panics. Running out of memory is the
   exception, because Rattle cannot rule that out.

The specification models a folder as the list of its current names. A file's
position in the list is its identity, and a step replaces the name at one
position. It should be short enough to review by reading: see `specs/Lib.antt`,
and the contract of `plan` in `src/planner.rt`.

## Phase 2: the command-line tool

A thin program around the planner:

```
renamer [--apply] FOLDER FROM TO [FROM TO]...
```

- reads the folder, and takes the wanted renames from its arguments
- prints the plan by default, and renames only when given `--apply`
- uses Linux's no-overwrite rename (`renameat2` with `RENAME_NOREPLACE`), so a
  file that appears in the meantime is not overwritten
- prints the whole plan first, and then each step before it runs. If it can't
  print, it renames nothing more
- stops at the first error, without trying again. It reports which steps are
  done and which are not, and names a file that is left under a temporary name

Arguments go by position. `--apply` counts only as the first argument, and
everything after the folder is a name, taken as raw bytes. An odd number of names
is refused.

## What the proof does not cover

- Other programs changing the folder while we run. The no-overwrite rename
  protects their files, but the plan may then stop halfway.
- A crash or power cut between steps, which can leave a temporary name behind.
- Bugs in Rattle itself, which is an unaudited research preview. Try the tool
  on copies, not on files you care about.

## Not building

- Moving between folders, recursion, pattern or regex renaming, undo, and
  case-insensitive file systems.
- Reporting every problem in a batch at once. A refusal gives one reason.
- A journal or a `--resume` mode after an interrupted run.
- Reading renames from standard input or a file.

## Done when

**Phase 1**
- [x] `./rattle --proved renamer` succeeds, with no axioms allowed
- [x] the contract states all five promises above, and the lines that bound the
      steps in between
- [x] examples run correctly: simple rename, chain, swap, three-way cycle, a
      name mapped to itself, and each kind of refusal
- [x] breaking the planner on purpose makes the proof fail, for example by
      skipping the temporary name or always refusing

**Phase 2**
- [x] the tool passes the same examples on real files in a scratch folder
- [x] without `--apply`, it changes nothing
- [x] an existing file is never overwritten, even one created after planning
