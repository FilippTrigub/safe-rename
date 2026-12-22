# Issue tracker: Local Markdown

Issues and PRDs for this repo live as markdown files in `.scratch/`.

## Conventions

- One feature per directory: `.scratch/<feature-slug>/`
- The PRD is `.scratch/<feature-slug>/prd.md`
- Implementation issues are one file per ticket at `.scratch/<feature-slug>/issues/<NN>-<slug>.md`, numbered from `01`
- Comments and conversation history append to the bottom of the file under a `## Comments` heading

## When a skill says "publish to the issue tracker"

Write a markdown file in the appropriate `.scratch/` directory.

## When a skill says "fetch the relevant ticket"

Read the markdown file from `.scratch/`.

## Metadata

This is a solo project, so PRDs and issues carry only these fields, in a short list under the title:

- **Type** — one of the types in `labels.md`
- **Status** — `todo`, `in progress`, `in review` or `done`
- **Blocked by** — issue numbers, or `none` (issues only)
- **Parent** — the PRD (issues only)

There is no project, initiative, assignee, due date, estimate or cycle. A PRD without them is planning-complete, and no `.bdc-skill-settings.md` is needed.

Blocking relations are the **Blocked by** lines. An issue can start when every issue it names is `done`.

## Building a PRD from these files

`bdc-implement-prd` and `bdc-implement-issue` are written for Linear and GitHub. This repo has neither: no remote, no pull requests and no CI. Follow those skills, with these replacements:

| The skill says | Do this here |
|---|---|
| Read the Linear issue, its parent and its blockers | Read the markdown file and its **Parent** and **Blocked by** lines |
| `gitBranchName` | `prd/<feature-slug>` for the PRD, `issue/<NN>-<slug>` for an issue |
| Pull from or push to `origin` | Skip it |
| Open a pull request and wait for green checks | Run the check commands below and report their output |
| Merge an issue's pull request into the phase branch | `git merge --no-ff issue/<NN>-<slug>` on the phase branch, never a squash, and only if the checks pass and every acceptance criterion is met |
| Set a Linear status | Edit the **Status** line and commit it |
| Post a Linear comment | Append it under `## Comments` in the same file and commit it |
| Compare with `origin/main` | Compare with `main` |
| Open the final pull request | Leave the phase branch unmerged, set the PRD to `in review`, and tell the owner. Only the owner merges into `main` |
| `bdc-prove` | Record the output of the check commands and the real-file tests under `## Proof` in the PRD. There is no web app, prototype or dev environment |

Commit messages carry no Claude attribution, co-author trailer or session link.

## Check commands

Run these from the repository root. `./rattle` runs the compiler in a container; `./setup.sh` builds that container once.

- **Until issue 06 lands:** `./rattle renamer` must build and exit with 0. It checks no proofs. Issues 01, 04 and 05 also name the proofs they must pass.
- **From issue 06 on:** `./rattle --proved renamer` must exit with 0. Never use `--axiom`.
- **Always:** every script under `renamer/checks/` that exists at that point must pass.

`rattle-run` neither proves nor runs `#[test]` functions, so a passing build says nothing about them.
