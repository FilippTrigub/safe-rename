#!/usr/bin/env python3
"""Checks a rename plan by simulating it in memory. It touches no files and never plans anything.

    from check_plan import check_plan
    problems = check_plan(names, requests, steps)   # an empty list means the plan is good

`names` is the folder: a list of bytes. `requests` and `steps` are lists of (from, to) pairs of
bytes. Names are raw bytes and are never decoded, so every legal Linux name works. Each problem
is one line of printable ASCII.

It checks promises 1 to 3 of GOAL.md and the lines that bound the steps in between, as
specs/Lib.antt defines them. It is written from those definitions, not from the planner. Like
the specification, it accepts an empty plan on a folder list that has the same name twice.

Run this file to test the checker itself on hand-made plans. To import it, start Python with -B:
otherwise Python leaves a __pycache__ here, and everything in this folder is run as a check.
"""

import re
import unittest
from ast import literal_eval

QUOTED = r'"(?:[^"\\]|\\.)*"'


def is_valid(name):
    """A valid name has 1 to 255 bytes, no NUL, no `/`, and is not `.` or `..`."""
    return 1 <= len(name) <= 255 and not {0, ord("/")} & set(name) and name not in (b".", b"..")


def names_in(text):
    """The quoted names in what the program prints. Rattle escapes bytes as Python does."""
    return [literal_eval(f"b{name}") for name in re.findall(QUOTED, text)]


def check_plan(names, requests, steps):
    """Returns what is wrong with running `steps` on the folder `names`, or an empty list."""
    require_bytes(names, requests, steps)
    targets = {new for _, new in requests}

    def unclaimed(name):
        return name not in names and name not in targets

    problems = []
    if steps and len(set(names)) < len(names):
        return ["the folder list has a name twice"]

    # A file is its position in the list. `now` holds the current name of each file.
    now = list(names)
    for number, (old, new) in enumerate(steps, 1):
        step = f"step {number} ({old!r} -> {new!r})"
        problems += [f"{step}: invalid name {name!r}" for name in (old, new) if not is_valid(name)]
        if old not in now:
            return problems + [f"{step}: missing source"]
        if new in now:
            return problems + [f"{step}: overwrites a file"]
        file = now.index(old)
        wanted = [to for source, to in requests if source == names[file]]
        if not wanted:
            problems.append(f"{step}: moves {names[file]!r}, which nobody asked to rename")
        elif new not in wanted and not unclaimed(new):
            problems.append(f"{step}: the new name is neither the requested one nor unclaimed")
        now[file] = new
        if sum(map(unclaimed, now)) > 1:
            problems.append(f"{step}: two files are under temporary names")

    for source, target in requests:
        ends = [end for start, end in zip(names, now) if start == source]
        if not ends:
            problems.append(f"unmet request {source!r} -> {target!r}: no such file")
        problems += [f"unmet request {source!r} -> {target!r}: the file ends up as {end!r}"
                     for end in ends if end != target]
    sources = {source for source, _ in requests}
    problems += [f"{start!r} was not to be renamed but ends up as {end!r}"
                 for start, end in zip(names, now) if start not in sources and start != end]
    problems += [f"{start!r} is left under the temporary name {end!r}"
                 for start, end in zip(names, now) if unclaimed(end)]
    return problems


def require_bytes(names, requests, steps):
    """Text and bytes never compare equal, so a mix would give a wrong verdict."""
    pairs = [*requests, *steps]
    if not all(isinstance(name, bytes) for name in [*names, *(n for pair in pairs for n in pair)]):
        raise TypeError("every name must be bytes")


A, B, C, D, T, U = b"a", b"b", b"c", b"d", b"t", b"u"
SWAP = [(A, B), (B, A)]


class GoodPlans(unittest.TestCase):
    def accept(self, names, requests, steps):
        self.assertEqual(check_plan(names, requests, steps), [])

    def test_nothing_to_do(self):
        self.accept([], [], [])
        self.accept([A, B], [(A, A)], [])

    def test_chain(self):
        self.accept([A, B, C], [(A, B), (B, D)], [(B, D), (A, B)])

    def test_swap(self):
        self.accept([A, B], SWAP, [(A, T), (B, A), (T, B)])

    def test_two_swaps_share_the_temporary_name(self):
        self.accept([A, B, C, D], [*SWAP, (C, D), (D, C)],
                    [(A, T), (B, A), (T, B), (C, T), (D, C), (T, D)])

    def test_names_that_are_not_text(self):
        names = [b"\xff\xfe\n", b"--apply", b" ", b"x" * 255]
        rotated = list(zip(names, names[1:] + names[:1]))
        steps = [(names[0], b"\x80"), *reversed(rotated[1:]), (b"\x80", names[1])]
        self.accept(names, rotated, steps)


class BadPlans(unittest.TestCase):
    def reject(self, names, requests, steps, *expected):
        """The plan has exactly the expected problems: each line contains its expected text."""
        problems = check_plan(names, requests, steps)
        self.assertEqual(len(problems), len(expected), problems)
        for problem, text in zip(problems, expected):
            self.assertIn(text, problem)

    def test_overwrite(self):
        self.reject([A, B], SWAP, [(A, B), (B, A)], "step 1 (b'a' -> b'b'): overwrites")

    def test_step_onto_its_own_name(self):
        self.reject([A], [(A, A)], [(A, A)], "overwrites")

    def test_missing_source(self):
        self.reject([A], [(A, B)], [(C, B)], "missing source")

    def test_source_that_has_moved_away(self):
        self.reject([A], [(A, B)], [(A, B), (A, B)], "step 2 (b'a' -> b'b'): missing source")

    def test_unmet_request(self):
        self.reject([A, B], [(A, C), (B, D)], [(A, C)], "unmet request b'b' -> b'd'")

    def test_unmet_request_for_a_missing_file(self):
        self.reject([A], [(C, B)], [], "no such file")

    def test_two_targets_for_one_file(self):
        self.reject([A], [(A, B), (A, C)], [(A, B)], "unmet request b'a' -> b'c'")

    def test_leftover_temporary_name(self):
        self.reject([A, B], SWAP, [(A, T), (B, A)], "unmet request b'a'", "left under")

    def test_unrequested_file_moved_and_put_back(self):
        self.reject([A, C], [(A, B)], [(C, T), (T, C), (A, B)],
                    "step 1 (b'c' -> b't'): moves b'c', which nobody",
                    "step 2 (b't' -> b'c'): moves b'c', which nobody")

    def test_unrequested_file_moved_for_good(self):
        self.reject([A], [], [(A, T)], "nobody asked", "was not to be renamed", "left under")

    def test_file_passes_through_the_target_of_another(self):
        self.reject([A, B], [(A, C), (B, D)], [(A, D), (D, C), (B, D)], "neither")

    def test_two_temporary_names_at_once(self):
        self.reject([A, B], SWAP, [(A, T), (B, U), (T, B), (U, A)], "two files")

    def test_invalid_names(self):
        for bad in (b"", b".", b"..", b"../x", b"a\0", b"x" * 256):
            with self.subTest(bad=bad):
                self.reject([A], [(A, bad)], [(A, bad)], "invalid name")
                self.reject([bad], [(bad, A)], [(bad, A)], "invalid name")

    def test_folder_with_a_name_twice(self):
        self.reject([A, A], [(A, B)], [(A, B)], "has a name twice")

    def test_text_instead_of_bytes(self):
        for arguments in ((["a"], [], []), ([], [("a", B)], []), ([A], [(A, B)], [(A, "b")])):
            with self.subTest(arguments=arguments), self.assertRaises(TypeError):
                check_plan(*arguments)


if __name__ == "__main__":
    unittest.main()
