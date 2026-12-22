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

**Output**, one of:
- a list of single renames, in the order to run them
- a refusal that says why

**It refuses when**
- a `from` name does not exist
- the same `from` appears twice
- two files would get the same name
- a `to` name belongs to a file that is not being renamed

Renaming a file to its own name is allowed and produces no step.

### What we prove

For every input where the planner returns a plan, running its steps in order on
the starting folder means:

1. **Nothing is overwritten.** Each step's source exists and its target is free
   at that moment.
2. **Every request is met.** Each file ends up under the name asked for.
3. **Nothing else changes.** Files not mentioned keep their names, and no
   temporary names are left behind.

And for every input:

4. **No needless refusals.** It refuses only for a reason listed above, and the
   reason it gives is true. Without this, a planner that always refuses would
   pass.
5. **It always finishes** and never panics. Running out of memory is the
   exception, because Rattle cannot rule that out.

The specification models a folder as a map from names to files, and a step as
moving one entry. It should be short enough to review by reading.

## Phase 2: the command-line tool

A thin program around the planner:
- reads the folder and the wanted renames
- prints the plan by default, and renames only when given `--apply`
- uses Linux's no-overwrite rename (`renameat2` with `RENAME_NOREPLACE`), so a
  file that appears in the meantime is not overwritten
- stops at the first error and reports which steps were done

The input format is still open. We decide it at the start of this phase.

## What the proof does not cover

- Other programs changing the folder while we run. The no-overwrite rename
  protects their files, but the plan may then stop halfway.
- A crash or power cut between steps, which can leave a temporary name behind.
- Bugs in Rattle itself, which is an unaudited research preview. Try the tool
  on copies, not on files you care about.

## Not building

Moving between folders, recursion, pattern or regex renaming, undo, and
case-insensitive file systems.

## Done when

**Phase 1**
- [ ] `./rattle --proved renamer` succeeds, with no axioms allowed
- [ ] the contract states all five promises above
- [ ] examples run correctly: simple rename, chain, swap, three-way cycle, a
      name mapped to itself, and each kind of refusal
- [ ] breaking the planner on purpose makes the proof fail, for example by
      skipping the temporary name or always refusing

**Phase 2**
- [ ] the tool passes the same examples on real files in a scratch folder
- [ ] without `--apply`, it changes nothing
- [ ] an existing file is never overwritten, even one created after planning
