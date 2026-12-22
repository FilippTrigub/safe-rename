#!/usr/bin/env -S python3 -B
"""Builds the tool, and checks --apply on real files. It takes no arguments and less than a minute.

Every run is checked for all of this, whether it ends well or stops partway:

- Every file is still there exactly once, with its inode number and content, whatever its name is.
- The files have the names that the steps lead to which the tool reports as done.
- The tool makes no system call that could overwrite or remove a file. Linux kills it otherwise.
- It prints the full plan first, and only printable ASCII.

--apply runs only in fresh folders inside this script's own scratch folder in .cache/. The helper
`start` in dry_run.py refuses every other folder.
"""

import errno
import itertools
import os
import re
import stat

import dry_run
from check_plan import check_plan
from dry_run import (A, B, C, D, FAILED, LEFTOVERS, NOTHING_TO_DO, PLANNED, QUOTED, REFUSED,
                     RENAMEAT2, ToolTest, X, Y, make_files, names_in, run, snapshot, start)

STOPPED = 3  # The exit code if some steps are done, and then an error comes.


def files_in(folder):
    """What each entry is, by name. A rename keeps all of it."""
    whole = snapshot(folder)
    entries = {}
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        # Linux notes a rename in a file's change time. Reading may note the time of access.
        entries[name] = [(inner[len(path):], it[:5], it[7]) for inner, it in whole.items()
                         if inner == path or inner.startswith(path + b"/")]
    return entries


def renamed(files, steps):
    """The files after these steps. Fails if a step has no source, or would overwrite."""
    files = dict(files)
    for old, new in steps:
        if new in files:
            raise ValueError(f"{old!r} -> {new!r} overwrites a file")
        files[new] = files.pop(old)
    return files


def read_run(text):
    """The steps of the plan, how many of them were announced, and the text after them."""
    lines = text.splitlines(keepends=True)
    count = len(re.findall(rf"^\d+\. {QUOTED} -> {QUOTED}$", text, re.MULTILINE))
    if lines[:1] != [f"Plan with {count} step{'s' if count > 1 else ''}:\n"]:
        raise ValueError(f"not a plan: {text}")
    shown = [line.partition(". ") for line in lines[1:count + 1]]
    if [number for number, _, _ in shown] != [str(number) for number in range(1, count + 1)]:
        raise ValueError(f"the steps are not numbered: {text}")
    announced = 0
    for line, (number, _, step) in zip(lines[count + 1:], shown):
        if line != f"Step {number} of {count}: {step}":
            break
        announced += 1
    return [tuple(names_in(step)) for _, _, step in shown], announced, "".join(
        lines[count + 1 + announced:])


class ApplyTest(ToolTest):
    def assert_printable(self, *texts):
        for text in texts:
            self.assertRegex(text, rb"\A[ -~\n]*\Z")

    def apply(self, requests, notes=""):
        """Carries out a batch, which has to work, and returns the steps."""
        before = files_in(self.folder)
        code, output, error = run("--apply", self.folder, *itertools.chain(*requests))
        self.assert_printable(output, error)
        self.assertEqual((code, error.decode()), (PLANNED, notes))
        after = files_in(self.folder)

        # What the user asked for, worked out from the requests alone.
        wanted = dict(requests)
        self.assertEqual(after, {wanted.get(name, name): it for name, it in before.items()})
        if output.decode() == NOTHING_TO_DO:
            return []
        steps, announced, rest = read_run(output.decode())
        count = len(steps)
        self.assertEqual((announced, rest),
                         (count, f"Done: {count} rename{'s' if count > 1 else ''}.\n"))
        self.assertEqual(check_plan(list(before), requests, steps), [])
        return steps

    def make(self, *names):
        make_files(self.folder, names)


class Examples(ApplyTest):
    """The examples of src/examples.rt."""

    def test_simple_rename(self):
        self.make(A, X)
        self.assertEqual(self.apply([(A, B)]), [(A, B)])

    def test_chain_first_link_first(self):
        self.make(A, B, C)
        self.assertEqual(self.apply([(A, B), (B, C), (C, D)]), [(C, D), (B, C), (A, B)])

    def test_chain_last_link_first(self):
        self.make(A, B, C)
        self.assertEqual(self.apply([(C, D), (B, C), (A, B)]), [(C, D), (B, C), (A, B)])

    def test_chain_onto_a_request_that_is_already_done(self):
        self.make(A, B)
        self.assertEqual(self.apply([(A, C), (B, A)]), [(A, C), (B, A)])

    def test_swap(self):
        self.make(A, B)
        self.assertEqual(len(self.apply([(A, B), (B, A)])), 3)

    def test_three_way_cycle(self):
        self.make(A, B, C)
        self.assertEqual(len(self.apply([(A, B), (B, C), (C, A)])), 4)

    def test_two_cycles(self):
        self.make(A, B, C, D)
        self.assertEqual(len(self.apply([(A, B), (C, D), (B, A), (D, C)])), 6)

    def test_name_mapped_to_itself(self):
        self.make(A)
        before = snapshot(self.folder)
        self.assertEqual(self.apply([(A, A)]), [])
        self.assertEqual(snapshot(self.folder), before)

    def test_swap_beside_a_rename(self):
        self.make(A, B, X, Y)
        self.assertEqual(len(self.apply([(A, B), (B, A), (X, b"z")])), 4)

    def test_longest_name(self):
        self.make(A)
        self.apply([(A, b"n" * 255)])

    def test_names_with_a_dash_a_space_or_a_newline(self):
        self.make(b"--apply", b" ")
        self.apply([(b"--apply", b"a\nb"), (b" ", b"...")])


if __name__ == "__main__":
    dry_run.main("apply")
