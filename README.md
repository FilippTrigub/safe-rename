# safe-rename

**Rename many files at once, with a machine-checked proof that the plan never overwrites or loses one.**

Written in [Rattle](https://github.com/anthropics/rattle), Anthropic's Rust-like language with proofs.
AFAIK, it is the first bulk renamer in Rattle.

> [!WARNING]
> Not ready for deployment. This tool is only as trustworthy as Rattle, a research preview. The
> [official Rattle repo](https://github.com/anthropics/rattle#readme) warns: "Rattle is not security
> audited, so it should not be used for deployment or verification of untrusted or malicious code."

Try to swap two files with `mv` and one of them is gone:

```sh
mv a b    # destroys b
mv b a    # too late
```

`renamer` takes the whole batch, puts the steps in a safe order, and breaks cycles with a temporary
name. If no safe order exists, it says why and touches nothing.

[![Three files in a folder. mv overwrites one of them. renamer rotates all three names through a temporary name, then refuses a rename that would lose a file](docs/video.gif)](docs/video.mp4)

The part that decides the order isn't only tested on many folders: its promises are proved for
**every** folder and **every** list of renames.

## The theorem

From [`planner.rt`](renamer/src/planner.rt), the first line of the planner's contract:

```rust
#[total]
pub fn plan(names: &[Name], requests: &[Request], candidates: &[Name])
    -> Result<Vec<Step>, Refusal>
    ensures reaches_goal {
        (steps : List Move) → result ≡ Ok steps →
          specs.run steps names.now ≡ Some (specs.renamed requests.now names.now)
    }
```

In words: if you get a plan, then every step can run without hitting an existing name, and the
folder ends up exactly as you asked. `run` fails as soon as one step would overwrite something, so
a plan that loses a file can't satisfy this line.

Six more lines close the loopholes:

| Contract line | What it promises |
|---|---|
| `every_request_met` | Each file you named existed, and ends up under the name you gave it |
| `only_requested_moves` | No other file is touched |
| `only_valid_names` | No step uses an invalid name, such as `../x` |
| `at_most_one_temporary` | At most one file is under a temporary name at any moment |
| `no_reason_to_refuse` | You only get a plan if none of the eight reasons to refuse applies |
| `justified` | If it refuses, the reason it gives is true |

`#[total]` adds that the planner always finishes and never panics, unless memory runs out. The
contract has no preconditions, and the proof uses no axioms.

## But does the proof prove the right thing?

That is the question to ask of any verified program. A proof only shows that the code matches its
specification, and a specification can be wrong too. So this repo gives you ways to check:

- **Read it.** The [specification](renamer/specs/Lib.antt) is 165 lines, with a plain English
  sentence above each definition.
- **15 facts about the specification**, also proved. For example: swapping two names without a
  temporary name fails, and a planner that always refuses is wrong.
- **16 planted bugs.** A script breaks the code in 16 ways and checks that Rattle rejects each one.
  It also makes two harmless changes, which have to pass.

The planner is about 600 lines of Rattle. Its proof is about 2,500 lines.

## What is not proved

- **Reading the folder and doing the renames.** That code is proved memory-safe, and the rest is
  tested: 2,000 random batches on real files, and a trace of its system calls. Each step is a
  single `renameat2` call with `RENAME_NOREPLACE`, so Linux itself refuses to overwrite, even if
  another program creates a file halfway through.
- **A crash or power cut** between two steps. This isn't tested either, and neither are network
  drives.
- **Rattle itself.** It is a research preview that asks not to be used in production. This repo
  installs an [unofficial prebuilt compiler](https://github.com/mikamika06/rattleup). Its checksum
  matches [independent builds](https://github.com/anthropics/rattle/issues/13), but its prebuilt
  library proofs are taken on trust.

So treat this as a careful experiment, and keep backups of files you care about.

## Try it

You need x86-64 Linux, a processor with AVX2, Docker, about 12 GB of free disk space for the install,
and about 3 GB of free memory for the proof.

```sh
git clone https://github.com/FilippTrigub/safe-rename
cd safe-rename
./setup.sh                                          # downloads Rattle, about 0.9 GB
./rattle --build-only -o .cache/renamer renamer     # builds the tool
.cache/renamer                                      # prints the full usage text
```

The result is one static binary of about 230 KB. Copy it to wherever you keep your tools.

To check the proof yourself, which takes a few seconds:

```sh
./rattle --proved --build-only renamer && echo proved
```

## Usage

```
renamer [--apply] FOLDER FROM TO [FROM TO]...
```

Without `--apply` it only shows the plan. Swap two files:

```sh
renamer photos a.jpg b.jpg b.jpg a.jpg            # look first
renamer --apply photos a.jpg b.jpg b.jpg a.jpg    # then do it
```

The whole output, for three files that swap names in a circle, and for a batch that it refuses:

![renamer rotates the names of three files, then refuses to overwrite one](docs/demo.svg)

Put all renames that belong together in one command, because each run knows only its own. If a step
fails partway, the tool stops, lists what is done and what isn't, and tells you how to finish safely.

| Exit code | Meaning |
|---|---|
| 0 | Plan shown, or carried out in full |
| 1 | Refused, nothing renamed |
| 2 | Wrong usage or an error, nothing renamed. In rare cases the first rename may have happened, and the message says so |
| 3 | Stopped after some files were renamed |

It works on one folder at a time and has no patterns: you give it the exact names. Very full folders
are slow, about 2 seconds for 40,000 files.

## How fast is it?

We wrote the same tool in C, Rust, JavaScript and Python, and checked that all versions give the same
answers on 1,500 random batches. With the same algorithm, Rattle keeps up well:

![Time for 40,000 files with the same algorithm: Rattle --release 672 ms, Rust 962, C 1,054, JavaScript 1,116, Rattle as built above 1,595, Python 3,542. With a hash table instead: C 4.2 ms, Rust 4.6, Python 25.8, JavaScript 33.9](bench/languages.svg)

The algorithm matters more than the language. The proved planner compares each name with all names
before it, while a hash table finds it at once. You won't notice in a normal folder:

![Rattle's time for six loads, from 0.15 ms for 10 files to 672 ms for 40,000 files with --release, and 1,595 ms with the README's build](bench/rattle.svg)

"README build" is the build command above. For the faster one, add `--release` to it. The
[full table](bench/table.svg) has all versions and loads, and [`bench/`](bench) has the code.

## Find your way around

| Path | What is in it |
|---|---|
| [`renamer/specs/`](renamer/specs/Lib.antt) | The specification. Start here |
| [`renamer/src/planner.rt`](renamer/src/planner.rt), [`order.rt`](renamer/src/order.rt) | The proved planner |
| [`renamer/proofs/`](renamer/proofs) | The proofs |
| [`renamer/src/tool.rt`](renamer/src/tool.rt), [`folder.rt`](renamer/src/folder.rt) | The command-line tool around it |
| [`renamer/checks/`](renamer/checks) | Every check of the tool mentioned above, each one a script you can run |
| [`bench/`](bench) | The same tool in four other languages, and the speed comparison |

Found a folder where it does the wrong thing, or a hole in the specification? Please
[open an issue](https://github.com/FilippTrigub/safe-rename/issues). The second kind is the more
interesting one.

## License

Copyright 2026 Filipp Trigub. Licensed under the [Apache License 2.0](LICENSE).

Not affiliated with Anthropic.
