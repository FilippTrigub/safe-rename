#!/usr/bin/env -S python3 -B
"""Plants bugs in copies of the program, one at a time, and checks that Rattle refuses each.

People run this on demand, to see that the contract has teeth. It is not part of a build, and it
takes no arguments and about 100 seconds. It exits with 0 if every bug is caught, and with 1 if one
is missed or if anything else goes wrong. The plain verdict on the program itself is proofs.sh.

What `caught` means. The copy with the bug builds and runs, and then both of these hold:

1. A goal of the changed function stays open. A bug often breaks an answer in proofs/ first: the
   answer cites a step that is gone, which is a type error and shows only that the text no longer
   fits. So the answers that no longer fit are left out of the copy, until Rattle has nothing left
   to report but goals that it can't close. Every one of them must belong to the changed function.
2. The copy gives a wrong answer to one of the examples: a plan or a refusal that breaks what
   GOAL.md promises, or no answer at all.

Why the second part is needed. Leaving out an answer opens its goal in the unbroken program too, so
an open goal alone says little. But a wrong answer shows that a contract is false. All goals
together would prove it, and Rattle closed every goal but the open ones. So at least one of those
can't be proved, and no answer could have closed them all.

One bug breaks the contract of an inner function, but no promise: every answer is still right, if
not the one that the examples expect. For that one, the second part is replaced: a goal must be
open that Rattle closes in the unbroken program with the same answers left out.

Harmless changes are planted too, and must be missed. They show that this script can tell.

The copies are in .cache/, and are gone afterwards. Rattle runs one at a time, since a run takes
about 2 GB of memory. An endless walk fills the memory of its container, which is small.
"""

import hashlib
import os
import re
import shutil
import signal
import subprocess
import sys
from ast import literal_eval
from pathlib import Path
from typing import NamedTuple

from check_plan import check_plan, is_valid

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / ".cache/planted-bugs"
CRATE = WORK / "renamer"  # The folder's name is the crate's name, which the proofs import.
# The files whose definitions answer goals. The lemmas in the others don't depend on the code.
ANSWERS = ("Refusals.antt", "Walks.antt", "Order.antt", "Plan.antt")
PROOF_MEMORY = os.environ.get("RATTLE_MEMORY", "4g")
RUN_MEMORY = "512m"
NO_WRONG = "every answer is right"


class Change(NamedTuple):
    what: str
    function: str  # As Rattle prints it: `order-walk` is `walk` in order.rt.
    old: str  # Occurs once in the file of the function.
    new: str


# Each breaks a promise. The first six are those that issue 07 names.
BUGS = [
    Change("emit skips the temporary name in a cycle", "order-emit", "if !closed {", "if true {"),
    Change("plan always refuses", "planner-plan",
           "Ok(order(requests, &candidates[chosen]))", "Err(Refusal::NoFreeTemporary)"),
    Change("emit_backwards emits a chain in the wrong order", "order-emit_backwards",
           "&requests[path[left]]", "&requests[path[path.len() - 1 - left + stop]]"),
    Change("walk ignores that a request is already done", "order-walk",
           "if done[blocker] {", "if false {"),
    Change("emit leaves the temporary name behind", "order-emit",
           "steps.push(Step { from: temporary.to_vec(), to: first.to.to_vec() });", ""),
    Change("classify gives a false reason", "planner-classify",
           "Some(Refusal::TargetTaken { at, holder })", "Some(Refusal::SourceMissing { at })"),
    Change("classify misses a target that is taken", "planner-classify",
           "if request_from(requests, &request.to).is_none() {", "if false {"),
    Change("first_problem looks at no request", "planner-first_problem",
           "let mut at = 0;", "let mut at = requests.len();"),
    Change("free_candidate accepts a name that is a target", "planner-free_candidate",
           "&& request_to(requests, candidate).is_none()", ""),
    Change("folder_problem misses a name that occurs twice", "planner-folder_problem",
           "if first < i {", "if false {"),
    Change("blockers looks for the source instead of the target", "planner-blockers",
           "blocked_by.push(request_from(requests, &request.to));",
           "blocked_by.push(request_from(requests, &request.from));"),
    Change("mark forgets the requests on the path", "planner-mark",
           "done[i] = true;", "done[i] = false;"),
    Change("walk does not stop at its start", "order-walk",
           "if blocker == start {", "if false {"),
    Change("walk reports a cycle as a chain", "order-walk",
           "return (path, true);", "return (path, false);"),
    Change("classify swaps the two positions of a target wanted twice", "planner-classify",
           "Some(Refusal::TargetTwice { at, other })",
           "Some(Refusal::TargetTwice { at: other, other: at })"),
]

# This breaks the contract of `walk`, but no promise. A chain only takes a detour: its first file
# goes to its new name by way of the temporary name.
INNER_BUGS = [
    Change("walk reports a chain as a cycle", "order-walk",
           "if done[blocker] {\n            return (path, false);",
           "if done[blocker] {\n            return (path, true);"),
]

# Each changes nothing that the program does.
HARMLESS = [
    Change("order swaps two independent statements", "planner-order",
           "let mut steps = Vec::new();\n    let mut start = 0;",
           "let mut start = 0;\n    let mut steps = Vec::new();"),
    Change("walk calls a variable by another name", "order-walk",
           "if blocker == start {\n            return (path, true);\n        }\n"
           "        path.push(blocker);",
           "let next = blocker;\n        if next == start {\n            return (path, true);\n"
           "        }\n        path.push(next);"),
]

# In the copies, each example also prints its input and the answer.
QUIET = "    let answer = plan(&names(folder), &asks(requests), &names(candidates));\n"
LOUD = r"""    let (listed, asked, offered) = (names(folder), asks(requests), names(candidates));
    print!("folder:");
    for name in &listed {
        print!(" \"{}\"", name.escape_ascii());
    }
    print!("\nrequests:");
    for request in &asked {
        print!(" \"{}\" \"{}\"", request.from.escape_ascii(), request.to.escape_ascii());
    }
    print!("\ncandidates:");
    for name in &offered {
        print!(" \"{}\"", name.escape_ascii());
    }
    println!("");
    let answer = plan(&listed, &asked, &offered);
    println!("answer: {}", describe(&answer));
"""


class Failure(Exception):
    """Something other than a missed bug went wrong."""


def rattle(*arguments, memory):
    """Runs Rattle on the copy, and returns its exit code and what it prints."""
    process = subprocess.Popen(
        ["./rattle", *arguments, str(CRATE.relative_to(ROOT))],
        cwd=ROOT, env={**os.environ, "RATTLE_MEMORY": memory},
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        output, _ = process.communicate()
    except BaseException:
        # The container may outlive a signal for some seconds. It must not write to a new copy.
        process.terminate()
        process.communicate()
        raise
    return process.returncode, output.decode(errors="replace")


# COPIES

def replace_once(file, old, new):
    text = file.read_text()
    if text.count(old) != 1:
        raise Failure(f"{file.name} no longer has this text once: {old}")
    file.write_text(text.replace(old, new))


def copy_program(change=None):
    """Makes a fresh copy, whose examples print more, with the change if there is one."""
    shutil.rmtree(WORK, ignore_errors=True)
    for part in ("src", "specs", "proofs"):
        shutil.copytree(ROOT / "renamer" / part, CRATE / part)
    replace_once(CRATE / "src/examples.rt", QUIET, LOUD)
    if change:
        module = change.function.split("-")[0]
        replace_once(CRATE / f"src/{module}.rt", change.old, change.new)


def leave_out(file, name):
    """Removes an answer or a helper from a file of answers, and the import of the answer's goal."""
    path = CRATE / "proofs" / file
    goal = rf"(?<![\w-]){re.escape(name)}-goal(?![\w-])"
    head, rule, rest = path.read_text().partition("\npub ")
    head = re.sub(rf"{goal},\s*|,\s*{goal}", "", head)
    kept, inside = [], False
    for line in (head + rule + rest).splitlines(keepends=True):
        if re.match(r"\S", line):
            inside = re.match(rf"(pub )?{re.escape(name)} ", line) is not None
        if not inside:
            kept.append(line)
    path.write_text("".join(kept))


# PROOFS

def errors_of(status, output):
    """Returns the open goals, as (function, goal), and other errors, as (title, file, line)."""
    goals, others = set(), []
    parts = re.split(r"^(?=error|found \d+ errors?$)", output, flags=re.M)[1:]
    errors = [part for part in parts if part.startswith("error")]
    for error in errors:
        title = error.splitlines()[0]
        is_open = re.fullmatch(
            r"error: `([^`]+)` has goals that (?:proofs/ doesn.t answer|its tactic doesn.t prove)",
            title)
        named = re.findall(r"^    goal ([^ ,]+)", error, flags=re.M)
        if is_open and named:
            goals |= {(is_open[1], goal) for goal in named}
        else:
            place = re.search(r"^ *--> /work/(.*):(\d+):\d+$", error, flags=re.M)
            others.append((title, place and place[1], place and int(place[2])))
    total = re.search(r"^found (\d+) errors?$", output, flags=re.M)
    if len(errors) != (int(total[1]) if total else 0) or (status == 0) != (not errors):
        raise Failure(f"what Rattle says is not complete; it exits with {status}:\n{output}")
    return goals, others


def broken_definition(title, path, line):
    """The answer or helper that an error is about, as (file, name)."""
    file = path and Path(path).name
    if file in ANSWERS:
        # The code has no such goal any more, so the file can't import it.
        if gone := re.search(r" has no `([^`]+)-goal`", title):
            return file, gone[1]
        before = (CRATE / "proofs" / file).read_text().splitlines()[:line]
        names = [found[1] for text in before if (found := re.match(r"(?:pub )?(\S+) .*:", text))]
        if names:
            return file, names[-1]
    raise Failure(f"an error that is not about an answer: {title} ({path}:{line})")


def prove(left_out=()):
    """Has Rattle prove the copy without the answers that no longer fit, or without the given ones.
    Returns the goals that stay open, and what is left out, as (file, name)."""
    left_out = list(left_out)
    for definition in left_out:
        leave_out(*definition)
    while True:
        goals, others = errors_of(*rattle("--proved", "--build-only", memory=PROOF_MEMORY))
        if not others:
            return goals, left_out
        # First find them all, since leaving one out moves the lines of the others.
        broken = list(dict.fromkeys(broken_definition(*error) for error in others))
        for definition in broken:
            if definition in left_out:
                raise Failure(f"{definition} is left out, but still has an error: {others}")
            leave_out(*definition)
            left_out.append(definition)


# ANSWERS OF THE PLANNER

def true_reasons(names, requests, candidates):
    """Every refusal that is true, as `Justified` in specs/Lib.antt says: the reason and its
    positions."""
    sources, targets = [old for old, _ in requests], [new for _, new in requests]

    def pairs(names):
        return [(i, j) for i, one in enumerate(names) for j, other in enumerate(names)
                if i != j and one == other]

    reasons = [("DuplicateExisting", i, j) for i, j in pairs(names) if i < j]
    reasons += [("InvalidExisting", i) for i, name in enumerate(names) if not is_valid(name)]
    for at, (old, new) in enumerate(requests):
        if not (is_valid(old) and is_valid(new)):
            reasons.append(("InvalidRequest", at))
        if old not in names:
            reasons.append(("SourceMissing", at))
        if new not in sources:
            reasons += [("TargetTaken", at, i) for i, name in enumerate(names) if name == new]
    reasons += [("SourceTwice", *pair) for pair in pairs(sources)]
    reasons += [("TargetTwice", *pair) for pair in pairs(targets)]
    if not any(is_valid(name) and name not in names + targets for name in candidates):
        reasons.append(("NoFreeTemporary",))
    return reasons


def problems_of(names, requests, candidates, answer):
    """What is wrong with an answer of the planner, or an empty list."""
    reasons = true_reasons(names, requests, candidates)
    if answer.startswith("steps"):
        problems = check_plan(names, requests, pairs_in(answer))
        return problems + [f"a plan, although this is true: {reason}" for reason in reasons]
    kind, *positions = answer.removeprefix("refusal ").split(", ")
    reason = (kind, *(int(position.split()[1]) for position in positions))
    if reason not in reasons:
        return [f"the reason is false: {reason}"]
    not_about_requests = ("DuplicateExisting", "InvalidExisting", "NoFreeTemporary")
    if kind not in not_about_requests:
        first = min(at for other, at, *_ in reasons if other not in not_about_requests)
        if reason[1] != first:
            return [f"{reason}, but the first bad request is {first}"]
    return []


def names_in(text):
    """The quoted names in what an example prints. Rattle escapes bytes as Python does."""
    return [literal_eval(f"b{name}") for name in re.findall(r'"(?:[^"\\]|\\.)*"', text)]


def pairs_in(text):
    names = names_in(text)
    return list(zip(names[::2], names[1::2], strict=True))


def wrong_answers():
    """Runs the examples of the copy. Returns what is wrong with their answers: a line for each."""
    status, output = rattle(memory=RUN_MEMORY)
    examples = re.findall(r"^folder:(.*)\nrequests:(.*)\ncandidates:(.*)\n(?:answer: (.*)\n)?",
                          output, flags=re.M)
    if not examples:
        raise Failure(f"the copy does not build or run:\n{output}")
    wrong = []
    for folder, requests, candidates, answer in examples:
        names, pairs = names_in(folder), pairs_in(requests)
        problems = ["no answer"]
        if answer:
            problems = problems_of(names, pairs, names_in(candidates), answer)
        if problems:
            asked = ", ".join(f"{old!r} -> {new!r}" for old, new in pairs) or "none"
            wrong.append(f"folder {names}, requests {asked}: {problems[0]}")
    if status not in (0, 1) and examples[-1][3]:
        raise Failure(f"the copy answers every example that it starts, but exits with {status}")
    return wrong


# THE CHECK

def examine(change, inner=False):
    """Plants a change, and returns whether it is caught, and the lines that say why. With `inner`,
    the change must break no promise, and is compared with the unbroken program instead."""
    copy_program(change)
    wrong = wrong_answers()
    goals, left_out = prove()
    if outside := {goal for goal in goals if goal[0] != change.function}:
        raise Failure(f"something outside {change.function} fails too if {change.what}: {outside}")
    report = [f"left out, no longer fits: {name}" for _, name in left_out]
    report += [f"open: {function} {goal}" for function, goal in sorted(goals)] or ["no open goal"]
    if not inner:
        return bool(goals and wrong), [*report, f"wrong answer: {wrong[0]}" if wrong else NO_WRONG]
    if wrong:
        raise Failure(f"a promise breaks if {change.what}: {wrong[0]}")
    copy_program()
    new = goals - prove(left_out)[0]
    report += [f"closed in the unbroken program: {goal}" for _, goal in sorted(new)]
    return bool(new), [*report, NO_WRONG]


def fingerprint():
    """A checksum of each file in the repository, except in .git/ and .cache/, with its mode."""
    files = (path for path in ROOT.rglob("*")
             if path.relative_to(ROOT).parts[0] not in (".git", ".cache") and path.is_file())
    return {path: (path.stat().st_mode, hashlib.sha256(path.read_bytes()).digest())
            for path in files}


def check():
    """Returns whether each change gets the verdict that it should."""
    copy_program()
    if wrong := wrong_answers():
        raise Failure(f"the unbroken program gives a wrong answer: {wrong[0]}")
    if (found := prove()) != (set(), []):
        raise Failure(f"Rattle does not prove the unbroken program: {found}")
    print("ok: Rattle proves the unbroken copy, and every answer is right", flush=True)

    as_expected = True
    for changes, inner, is_bug, title in (
            (BUGS, False, True, "bug"),
            (INNER_BUGS, True, True, "bug that breaks no promise"),
            (HARMLESS, True, False, "harmless change")):
        for change in changes:
            caught, report = examine(change, inner)
            as_expected &= caught == is_bug
            verdict = "ok" if caught == is_bug else "FAIL"
            print(f"{verdict}: {'caught' if caught else 'missed'} a {title}: {change.what}")
            print("".join(f"    {line}\n" for line in report), end="", flush=True)
    return as_expected


def main():
    # Python then cleans up, as it does after Ctrl-C.
    for number in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, lambda number, _: sys.exit(128 + number))
    before = fingerprint()
    good = False
    try:
        good = check()
    except Failure as failure:
        print(f"FAIL: {failure}")
    finally:
        shutil.rmtree(WORK, ignore_errors=True)
        unchanged = fingerprint() == before
        print("ok: the working files are unchanged" if unchanged else "FAIL: working files changed")
    if not (good and unchanged):
        sys.exit("FAIL: see above")
    print(f"ok: all {len(BUGS) + len(INNER_BUGS)} bugs are caught")


if __name__ == "__main__":
    main()
