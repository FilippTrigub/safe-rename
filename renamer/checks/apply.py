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
import fcntl
import itertools
import os
import random
import re
import struct
import termios
import time
import unittest

import dry_run
from check_plan import QUOTED, check_plan, is_valid, names_in
from dry_run import (A, B, C, D, EVERY_BYTE, FAILED, LEFTOVERS, NOTHING_TO_DO, ODD_NAMES, PLANNED,
                     REFUSED, RENAMEAT2, ToolTest, X, Y, make_files, run, run_with_late_error,
                     snapshot, start)

STOPPED = 3  # The exit code if some steps are done, and then an error comes.
PAGE = 4096
TEMPORARY = re.compile(rb"renamer-tmp-[0-9a-f]{16}")
SEED = 20261222
RANDOM_BATCHES = 2000
FILE_EXISTS = "File exists (os error 17)"
NOT_FOUND = "No such file or directory (os error 2)"
INPUT_OUTPUT = "Input/output error (os error 5)"
BROKEN_PIPE = "can't write to standard output: Broken pipe (os error 32)"
NOT_SUPPORTED = ("Linux or the file system can't rename here without the risk of overwriting a file, "
                 "and this tool never takes that risk.\n")
BY_HAND = """\
To finish, carry out each step that is not done, in this order, as a command of its own:
  renamer --apply FOLDER FROM TO
It refuses a name that is taken, while a plain mv would overwrite that file. If a command is
refused, clear up the reason before you go on. Splitting the batch is safe here, because the steps
are already in a safe order. Don't run the same whole command again: it would start from the names
as they are now.
The quotes around the names above are not shell quotes. In bash, write $'...' around what is
between them.
"""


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


class Paused:
    """The tool, which hangs while it prints a step, so that the folder can be changed just then.

    Its standard output is a pipe of one page. That is filled up beforehand, so that all the text
    before the step fits exactly. Linux then holds the tool until the whole page is read. Nothing
    here depends on timing: the tool can't get past this point, however long it takes.
    """

    def __init__(self, folder, requests, number, **options):
        """`number` counts from 1. The one after the last step stands for the message at the end."""
        arguments = [folder, *itertools.chain(*requests)]
        plan = run(*arguments)[1].decode().removesuffix(dry_run.DRY_RUN)
        steps = plan.splitlines(keepends=True)[1:]
        before = plan + "".join(f"Step {at} of {len(steps)}: {step.partition('. ')[2]}"
                                for at, step in enumerate(steps[:number - 1], 1))
        self.names = {it[0][1][0]: name for name, it in files_in(folder).items()}
        self.folder = folder
        self.filled = PAGE - len(before)

        self.reader, writer = os.pipe()
        if fcntl.fcntl(writer, fcntl.F_SETPIPE_SZ, PAGE) != PAGE:
            raise RuntimeError("the pipe is not as small as it should be")
        os.write(writer, b"." * self.filled)
        self.tool = start("--apply", *arguments, stdout=writer, **options)
        os.close(writer)
        try:
            self.wait_for(renamed_names(self.names, [names_in(step) for step in steps[:number - 1]]))
            # Linux frees the page only when its last byte is read. So the tool still hangs.
            self.text = os.read(self.reader, PAGE - 1)
            self.steps = [tuple(names_in(line)) for line in self.shown().splitlines()[1:]
                          if not line.startswith("Step")][:len(steps)]
        except BaseException:
            self.tool.kill()
            self.tool.communicate()
            raise

    def shown(self):
        return self.text[self.filled:].decode()

    def wait_for(self, expected):
        """Waits until the page is full and the files have these names, but for temporary ones."""
        deadline = time.monotonic() + 20
        while True:
            full = struct.unpack("i", fcntl.ioctl(self.reader, termios.FIONREAD, b"\0" * 4)) == (PAGE,)
            now = {os.lstat(os.path.join(self.folder, name)).st_ino: name
                   for name in os.listdir(self.folder)} if full else {}
            if full and hide_temporary(now) == hide_temporary(expected):
                return
            if time.monotonic() > deadline or self.tool.poll() is not None:
                raise AssertionError(f"the tool does not hang where it should: {now} {expected}")
            time.sleep(0.001)

    def go_on(self):
        """Reads the rest. Returns the exit code, all of the standard output, and the error output."""
        while part := os.read(self.reader, PAGE):
            self.text += part
        return self.end()

    def lose_reader(self):
        """Closes the pipe instead, so that the text it waits to print can't be written."""
        return self.end()

    def end(self):
        os.close(self.reader)
        error = self.tool.communicate(timeout=60)[1]
        return self.tool.returncode, self.shown(), (error or b"").decode()


def renamed_names(names, steps):
    """The name of each file, by its number, after these steps."""
    for old, new in steps:
        names = {number: new if name == old else name for number, name in names.items()}
    return names


def hide_temporary(names):
    return {number: TEMPORARY.sub(b"temporary", name) for number, name in names.items()}


def report(steps, done, headline, tried, wanted, unsure=False):
    """What the tool has to say when it stops after `done` steps. `wanted` is the new name of each
    file that has one. With `unsure`, the step that failed may have been done."""
    def section(title, first, last):
        lines = [f'  {number}. "{old.decode()}" -> "{new.decode()}"\n'
                 for number, (old, new) in enumerate(steps, 1) if first <= number <= last]
        return f"{title}:\n{''.join(lines)}" if lines else f"{title}: none\n"

    text = headline + section("Done", 1, done)
    if tried:
        text += section("Failed", done + 1, done + 1)
    text += section("Not started", done + 1 + tried, len(steps))
    if done == 0 and not unsure:
        return text + "Nothing has been renamed.\n"

    def stranded(count):
        now = renamed_names({name: name for name, _ in steps}, steps[:count])
        return {(first, name) for first, name in now.items()
                if TEMPORARY.fullmatch(name) and not TEMPORARY.fullmatch(first)}

    before, after = stranded(done), stranded(done + unsure)
    if unsure:
        old, new = steps[done]
        text += (f"Step {done + 1} may have been done in spite of the error. Look for its file under "
                 f'both names:\n"{old.decode()}" and "{new.decode()}".\n')
    for first, name in before | after:
        start = "The tool"
        if (first, name) not in after:
            start = f"If step {done + 1} was not done, the tool"
        if (first, name) not in before:
            start = f"If step {done + 1} was done, the tool"
        text += (f'{start} left one file under a temporary name: "{name.decode()}". It was '
                 f'"{first.decode()}", and should be "{wanted[first].decode()}".\n')
    return text + BY_HAND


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


class OddFiles(ApplyTest):
    def rotate(self, names):
        self.assertEqual(len(self.apply(list(zip(names, names[1:] + names[:1])))), len(names) + 1)

    def test_odd_names_beside_files_that_nobody_mentions(self):
        self.make(*ODD_NAMES)
        self.rotate(ODD_NAMES)
        self.make(A, b".hidden", b"-X", b"new", b"x\n", b"\xff", b"n" * 254)
        self.rotate(ODD_NAMES)

    def test_every_byte(self):
        self.make(*EVERY_BYTE)
        self.rotate(EVERY_BYTE)

    def test_every_kind_of_entry(self):
        for name in (b"folder", b"empty"):
            os.mkdir(self.folder + b"/" + name)
        make_files(self.folder + b"/folder", [A, B])
        os.symlink("nowhere", self.folder + b"/dangling")
        os.symlink("folder", self.folder + b"/link to a folder")
        os.mkfifo(self.folder + b"/pipe")
        self.make(b".hidden", X)
        self.rotate([b"folder", b"dangling", b"empty", b"link to a folder", b"pipe", b".hidden"])

    def test_links_to_one_file(self):
        """A plain rename does nothing, and reports success, if both names are the same file."""
        self.make(A, C)
        os.link(self.folder + b"/a", self.folder + b"/b")
        self.assertEqual(len(self.apply([(A, B), (B, A)])), 3)
        self.apply([(A, D)])

    def test_folder_given_by_a_link_or_a_relative_path(self):
        self.make(A)
        link = self.folder + b"-link"
        os.symlink(self.folder, link)
        for path, old, new in ((link, A, B), (os.path.basename(self.folder), B, C)):
            self.assertEqual(run("--apply", path, old, new)[0], PLANNED)
            self.assertEqual(os.listdir(self.folder), [new])

    def test_leftover_that_is_put_back(self):
        left = b"renamer-tmp-0123456789abcdef"
        self.make(A, left)
        self.assertEqual(self.apply([(left, B)], f'{LEFTOVERS}  "{left.decode()}"\n'), [(left, B)])


class NothingToRename(ApplyTest):
    def assert_unchanged(self, requests, expected, **options):
        before = snapshot(self.folder)
        code, output, error = run("--apply", self.folder, *itertools.chain(*requests), **options)
        self.assertEqual((code, output.decode(), error.decode()), expected)
        self.assertEqual(snapshot(self.folder), before)

    def test_refusals(self):
        self.make(A, B, X)
        for requests, reason in (
                ([(A, C), (D, Y)], 'request 2 ("d" -> "y") renames a file that is not in the folder.'),
                ([(A, C), (B, C)], 'request 1 ("a" -> "c") and request 2 ("b" -> "c") ask for the '
                                   "same new name."),
                ([(A, C), (A, D)], 'request 1 ("a" -> "c") and request 2 ("a" -> "d") rename the '
                                   "same file."),
                ([(A, C), (B, X)], 'request 2 ("b" -> "x") would overwrite "x", which is in the '
                                   "folder and is not being renamed."),
                ([(A, C), (B, b"../b")], 'request 2 ("b" -> "../b") has an invalid name. A name has '
                                         '1 to 255 bytes and no slash, and is not "." or "..".')):
            with self.subTest(reason=reason):
                self.assert_unchanged(
                    requests, (REFUSED, "", f"Refused: {reason}\nNothing has been renamed.\n"))

    def test_plan_without_steps(self):
        self.make(A, B)
        self.assert_unchanged([(A, A), (B, B)], (PLANNED, NOTHING_TO_DO, ""))

    def test_wrong_use(self):
        self.make(A)
        self.assert_unchanged([(A, B), (C,)], (
            FAILED, "", 'Error: the number of names is odd: "c" has no new name.\n' + dry_run.HINT))


class RandomBatches(ApplyTest):
    NAMES = [A, B, C, D, X, b"--apply", b"-", b"new\nline", b" ", b"\xff", b'"', b"n" * 255]
    INVALID = [b"", b".", b"..", b"a/b", b"n" * 256]

    def batch(self, source):
        """A folder and requests. Most targets are taken from the sources, which gives cycles."""
        names = source.sample(self.NAMES, source.randint(1, 7))
        olds = source.sample(names, source.randint(1, len(names)))
        others = [name for name in self.NAMES if name not in names]
        free = source.sample(others, source.randint(0, 2))
        requests = list(zip(olds, source.sample(olds + free, len(olds))))
        if source.random() < 0.4:
            wrong = source.choice(self.NAMES + self.INVALID)
            at = source.randrange(len(requests))
            old, new = requests[at]
            requests[at:at + 1] = source.choice(
                [[(wrong, new)], [(old, wrong)], [(old, new), (old, wrong)]])
        return names, requests

    def is_safe(self, names, requests):
        """Whether the batch has to work, by GOAL.md's list of reasons to refuse."""
        sources, targets = ([pair[side] for pair in requests] for side in (0, 1))
        return (all(map(is_valid, sources + targets)) and set(sources) <= set(names)
                and len(set(sources)) == len(sources) and len(set(targets)) == len(targets)
                and not set(targets) & (set(names) - set(sources)))

    def run_batch(self, names, requests):
        """Runs one, and returns whether it was refused, and whether the plan had a cycle. `apply`
        compares the folder with what the requests ask for, and check_plan.py judges the plan that
        the tool printed. A refused batch must change nothing."""
        self.setUp()
        self.make(*names)
        if self.is_safe(names, requests):
            return False, any(TEMPORARY.fullmatch(new) for _, new in self.apply(requests))
        before = snapshot(self.folder)
        code, output, error = run("--apply", self.folder, *itertools.chain(*requests))
        self.assertEqual((code, output, error[:9]), (REFUSED, b"", b"Refused: "))
        self.assertEqual(snapshot(self.folder), before)
        return True, False

    def test_random_batches(self):
        source = random.Random(SEED)
        cycles = refusals = 0
        for number in range(RANDOM_BATCHES):
            names, requests = self.batch(source)
            try:
                refused, cycle = self.run_batch(names, requests)
            except (AssertionError, ValueError) as problem:
                self.fail(f"seed {SEED}, batch {number}: files {names}, requests {requests}: {problem}")
            refusals += refused
            cycles += cycle
        self.assertGreater(min(cycles, refusals), RANDOM_BATCHES // 10, (cycles, refusals))


THREE_WAY = [(A, B), (B, C), (C, A)]
BATCHES = {  # Each with the number of its steps. The files are the sources and `x`.
    "three-way cycle": (THREE_WAY, 4),
    "chain": ([(A, B), (B, C), (C, D)], 3),
    "two cycles, which use the temporary name in turn": ([(A, B), (B, A), (C, D), (D, C)], 6),
    "swap, then a rename": ([(A, B), (B, A), (C, Y)], 4),
}


class StopTest(ApplyTest):
    def at_every_step(self, check):
        """Has the tool hang before every step of every batch, each time in a folder of its own."""
        for title, (requests, count) in BATCHES.items():
            for number in range(1, count + 1):
                with self.subTest(batch=title, step=number):
                    self.setUp()
                    self.make(*(old for old, _ in requests), X)
                    paused = Paused(self.folder, requests, number)
                    self.assertEqual(len(paused.steps), count)
                    check(paused, dict(requests), number)

    def assert_stopped(self, answer, files, paused, done, headline, tried, wanted, unsure=False):
        """The tool stopped after `done` steps, and `files` were there before them."""
        code, output, error = answer
        self.assert_printable(output.encode(), error.encode())
        self.assertEqual(error, report(paused.steps, done, headline, tried, wanted, unsure))
        self.assertEqual(code, STOPPED if done else FAILED)
        steps, announced, rest = read_run(output)
        self.assertEqual((steps, announced, rest), (paused.steps, done + tried, ""))
        self.assertEqual(files_in(self.folder), renamed(files, steps[:done]))


class Races(StopTest):
    """Another program changes the folder after planning."""

    def test_file_that_is_created_at_a_target_survives(self):
        """At every step, also at the last of a cycle, where a file has only a temporary name."""
        def check(paused, wanted, number):
            old, new = paused.steps[number - 1]
            now = files_in(self.folder)
            with open(self.folder + b"/" + new, "xb") as file:
                file.write(b"precious")
            intruder = {new: files_in(self.folder)[new]}
            answer = paused.go_on()
            self.assertEqual(files_in(self.folder), {**now, **intruder})
            with open(self.folder + b"/" + new, "rb") as file:
                self.assertEqual(file.read(), b"precious")
            os.unlink(self.folder + b"/" + new)
            headline = (f'Error: step {number} of {len(paused.steps)} failed: "{old.decode()}" -> '
                        f'"{new.decode()}": {FILE_EXISTS}\n')
            self.assertEqual(files_in(self.folder), now)
            self.assert_stopped(answer, before_steps(now, paused.steps[:number - 1]), paused,
                                number - 1, headline, True, wanted)

        self.at_every_step(check)

    def test_whole_text_of_a_stop(self):
        self.make(A, B, C)
        paused = Paused(self.folder, THREE_WAY, 3)
        self.make(C)
        code, output, error = paused.go_on()
        name = TEMPORARY.search(output.encode())[0].decode()
        self.assertEqual((code, output, error), (3, f"""\
Plan with 4 steps:
1. "a" -> "{name}"
2. "c" -> "a"
3. "b" -> "c"
4. "{name}" -> "b"
Step 1 of 4: "a" -> "{name}"
Step 2 of 4: "c" -> "a"
Step 3 of 4: "b" -> "c"
""", f"""\
Error: step 3 of 4 failed: "b" -> "c": File exists (os error 17)
Done:
  1. "a" -> "{name}"
  2. "c" -> "a"
Failed:
  3. "b" -> "c"
Not started:
  4. "{name}" -> "b"
The tool left one file under a temporary name: "{name}". It was "a", and should be "b".
{BY_HAND}"""))

    def test_finishing_by_hand(self):
        """As the report says: each remaining step, with the names as printed, in its own command."""
        def check(paused, wanted, number):
            new = paused.steps[number - 1][1]
            before = before_steps(files_in(self.folder), paused.steps[:number - 1])
            self.make(new)
            _, _, error = paused.go_on()
            remaining = [tuple(names_in(line)) for line in
                         re.findall(r"^  \d+\. .*$", error.partition("Failed:\n")[2], re.MULTILINE)]
            self.assertEqual(remaining, paused.steps[number - 1:])

            now = snapshot(self.folder)
            code, output, error = run("--apply", self.folder, *remaining[0])
            self.assertEqual((code, output), (REFUSED, b""))
            self.assertIn(b"would overwrite", error)
            self.assertEqual(snapshot(self.folder), now)

            os.unlink(self.folder + b"/" + new)
            for step in remaining:
                self.assertEqual(run("--apply", self.folder, *step)[0], PLANNED)
            self.assertEqual(files_in(self.folder),
                             {wanted.get(name, name): it for name, it in before.items()})

        self.at_every_step(check)

    def test_folder_or_dangling_link_that_is_created_at_a_target(self):
        for create in (os.mkdir, lambda path: os.symlink("nowhere", path)):
            self.setUp()
            self.make(A, B, C)
            paused = Paused(self.folder, THREE_WAY, 2)
            create(self.folder + b"/" + paused.steps[1][1])
            now = files_in(self.folder)
            code, _, error = paused.go_on()
            self.assertEqual((code, files_in(self.folder)), (STOPPED, now))
            self.assertIn(FILE_EXISTS, error)

    def test_source_that_disappears(self):
        def check(paused, wanted, number):
            old, new = paused.steps[number - 1]
            before = before_steps(files_in(self.folder), paused.steps[:number - 1])
            away = self.folder + b"-away"
            os.rename(self.folder + b"/" + old, away)
            now = files_in(self.folder)
            answer = paused.go_on()
            self.assertEqual(files_in(self.folder), now)
            os.rename(away, self.folder + b"/" + old)
            headline = (f'Error: step {number} of {len(paused.steps)} failed: "{old.decode()}" -> '
                        f'"{new.decode()}": {NOT_FOUND}\n')
            self.assert_stopped(answer, before, paused, number - 1, headline, True, wanted,
                                unsure=True)

        self.at_every_step(check)

    def test_folder_that_is_replaced(self):
        """The renames go on in the folder that was listed, and never in another."""
        self.make(A, B, C, X)
        paused = Paused(self.folder, THREE_WAY, 2)
        moved = self.folder + b"-moved"
        os.rename(self.folder, moved)
        os.mkdir(self.folder)
        self.make(A, B, C, X)
        now = files_in(self.folder)
        self.assertEqual(paused.go_on()[0], PLANNED)
        self.assertEqual(files_in(self.folder), now)
        for name, was in ((A, C), (B, A), (C, B), (X, X)):
            with open(moved + b"/" + name, "rb") as file:
                self.assertEqual(file.read(), b"this was " + was)


class LostOutput(StopTest):
    def test_reader_that_goes_away_partway(self):
        """The step that can't be printed must not run."""
        def check(paused, wanted, number):
            before = before_steps(files_in(self.folder), paused.steps[:number - 1])
            code, output, error = paused.lose_reader()
            headline = (f"Error: stopped before step {number} of {len(paused.steps)}: "
                        f"{BROKEN_PIPE}\n")
            # The last byte of the page is never read.
            self.assert_stopped((code, output + "\n", error), before, paused, number - 1, headline,
                                False, wanted)

        self.at_every_step(check)

    def test_reader_that_goes_away_after_the_last_step(self):
        self.make(A, B, C)
        before = files_in(self.folder)
        paused = Paused(self.folder, THREE_WAY, 5)
        self.assertEqual(paused.lose_reader()[::2],
                         (STOPPED, f"Error: all 4 steps are done, but {BROKEN_PIPE}\n"))
        self.assertEqual(files_in(self.folder), renamed(before, paused.steps))

    def test_report_that_can_not_be_written(self):
        """The exit code still tells whether files were renamed."""
        with open("/dev/full", "wb") as full:
            for options in ({"stderr": full}, {"closed": [2]}):
                for number, expected in ((1, FAILED), (2, STOPPED), (4, STOPPED), (5, STOPPED)):
                    with self.subTest(options=options, number=number):
                        self.setUp()
                        self.make(A, B, C)
                        before = files_in(self.folder)
                        paused = Paused(self.folder, THREE_WAY, number, **options)
                        self.assertEqual(paused.lose_reader()[0], expected)
                        self.assertEqual(files_in(self.folder),
                                         renamed(before, paused.steps[:number - 1]))

    def assert_nothing_renamed(self, problem, **options):
        before = snapshot(self.folder)
        code, output, error = run("--apply", self.folder, A, B, B, A, **options)
        self.assertEqual(snapshot(self.folder), before)
        self.assertFalse(output)
        self.assertEqual(code, FAILED)
        if error is not None and 2 not in options.get("closed", ()):
            self.assertEqual(error.decode(), f"Error: {problem}. Nothing has been renamed.\n")

    def test_plan_that_can_not_be_written(self):
        self.make(A, B)
        with open("/dev/full", "wb") as full:
            self.assert_nothing_renamed("can't write to standard output: No space left on device "
                                        "(os error 28)", stdout=full)
        reader, writer = os.pipe()
        os.close(reader)
        self.addCleanup(os.close, writer)
        self.assert_nothing_renamed(BROKEN_PIPE, stdout=writer)
        # The folder may then get the number of a closed stream.
        for closed in ([1], [0, 1], [1, 2], [0, 1, 2]):
            with self.subTest(closed=closed):
                self.assert_nothing_renamed(
                    "can't write to standard output: Bad file descriptor (os error 9)",
                    closed=closed)

    def test_notes_that_can_not_be_written(self):
        self.make(A, B, b"renamer-tmp-0")
        with open("/dev/full", "wb") as full:
            self.assert_nothing_renamed("", stderr=full)
        self.assert_nothing_renamed("", closed=[2])


class SystemErrors(StopTest):
    def assert_first_step_fails(self, reason, hint="", unsure=False, **options):
        before = snapshot(self.folder)
        code, output, error = run("--apply", self.folder, A, B, C, D, **options)
        self.assertEqual(snapshot(self.folder), before)
        steps = [(A, B), (C, D)]
        self.assertEqual(read_run(output.decode()), (steps, 1, ""))
        headline = f'Error: step 1 of 2 failed: "a" -> "b": {reason}\n{hint}'
        self.assertEqual((code, error.decode()),
                         (FAILED, report(steps, 0, headline, True, {}, unsure)))

    def test_folder_without_write_permission(self):
        self.make(A, C)
        os.chmod(self.folder, 0o500)
        self.addCleanup(os.chmod, self.folder, 0o700)
        self.assert_first_step_fails("Permission denied (os error 13)")

    def test_rename_that_linux_refuses(self):
        """No retry and no other kind of rename: Linux would kill the tool for the second."""
        self.make(A, C)
        for number, reason, hint, unsure in (
                (errno.EPERM, "Operation not permitted (os error 1)", "", False),
                (errno.EACCES, "Permission denied (os error 13)", "", False),
                (errno.EEXIST, FILE_EXISTS, "", False),
                (errno.EINVAL, "Invalid argument (os error 22)", NOT_SUPPORTED, False),
                (errno.ENOSYS, "Function not implemented (os error 38)", NOT_SUPPORTED, False),
                (errno.ENOENT, NOT_FOUND, "", True),
                (errno.EINTR, "Interrupted system call (os error 4)", "", True),
                (errno.EIO, INPUT_OUTPUT, "", True),
                (errno.EROFS, "Read-only file system (os error 30)", "", True)):
            with self.subTest(reason=reason):
                self.assert_first_step_fails(reason, hint, unsure, answers={RENAMEAT2: number})


class LateErrors(ApplyTest):
    """Linux does the rename, and yet reports an error."""

    def stop_late(self, requests, number):
        """The step with this number is done, but fails. Returns the steps and the error output."""
        self.setUp()
        self.make(*(old for old, _ in requests), X)
        before = files_in(self.folder)
        code, output, error = run_with_late_error(
            number, errno.EIO, "--apply", self.folder, *itertools.chain(*requests))
        self.assert_printable(output, error)
        self.assertEqual(code, STOPPED if number > 1 else FAILED)
        steps, announced, rest = read_run(output.decode())
        self.assertEqual((announced, rest), (number, ""))
        self.assertEqual(files_in(self.folder), renamed(before, steps[:number]))
        return steps, error.decode()

    def test_at_every_step(self):
        for title, (requests, count) in BATCHES.items():
            for number in range(1, count + 1):
                with self.subTest(batch=title, step=number):
                    steps, error = self.stop_late(requests, number)
                    old, new = steps[number - 1]
                    headline = (f'Error: step {number} of {count} failed: "{old.decode()}" -> '
                                f'"{new.decode()}": {INPUT_OUTPUT}\n')
                    self.assertEqual(error, report(steps, number - 1, headline, True, dict(requests),
                                                   unsure=True))

    def test_sentences_for_two_swaps(self):
        """Steps 1 and 4 give a file the temporary name, and 3 and 6 take it away again."""
        left = ('he tool left one file under a temporary name: "TEMPORARY". It was "{}", and should '
                'be "{}".')
        for number, old, new, sentence in (
                (1, "a", "TEMPORARY", "If step 1 was done, t" + left.format("a", "b")),
                (2, "b", "a", "T" + left.format("a", "b")),
                (3, "TEMPORARY", "b", "If step 3 was not done, t" + left.format("a", "b")),
                (4, "c", "TEMPORARY", "If step 4 was done, t" + left.format("c", "d")),
                (5, "d", "c", "T" + left.format("c", "d")),
                (6, "TEMPORARY", "d", "If step 6 was not done, t" + left.format("c", "d"))):
            with self.subTest(step=number):
                _, error = self.stop_late([(A, B), (B, A), (C, D), (D, C)], number)
                self.assertNotIn("Nothing has been renamed", error)
                self.assertIn(f"Step {number} may have been done in spite of the error. Look for its "
                              f'file under both names:\n"{old}" and "{new}".\n{sentence}\n{BY_HAND}',
                              TEMPORARY.sub(b"TEMPORARY", error.encode()).decode())


def before_steps(files, steps):
    """The files before these steps, from the files after them."""
    return renamed(files, [(new, old) for old, new in reversed(steps)])


if __name__ == "__main__":
    dry_run.main("apply")
