#!/usr/bin/env -S python3 -B
"""Builds the tool, and checks its dry run on real files. It takes no arguments and a few seconds.

Every run of the tool here is checked for all of this:

- It changes nothing: the names, inode numbers, kinds, contents and times are the same after it.
- It makes no system call but the few that SAFE_CALLS lists, and it opens files only to read them.
  Linux kills it otherwise.
- It prints only printable ASCII, whatever the names are.

A plan is read back from the printed text, and check_plan.py judges it. A refusal has to have
exactly the expected text.

The files are in a fresh folder in .cache/, which is gone afterwards. No other folder ever gets an
--apply: `start` refuses it. apply.py, which checks --apply, uses the helpers here.
"""

import ctypes
import errno
import itertools
import os
import re
import resource
import shutil
import signal
import stat
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from check_plan import QUOTED, check_plan, names_in

ROOT = Path(__file__).resolve().parents[2]
PLANNED, REFUSED, FAILED = 0, 1, 2  # The exit codes.
DRY_RUN = "Dry run: nothing has been renamed.\n"
NOTHING_TO_DO = "Nothing to do: every file already has the requested name.\n"
HINT = "Run renamer without arguments to see how to use it.\n"
LEFTOVERS = "Note: an earlier run that was interrupted may have left these temporary names:\n"

A, B, C, D, X, Y = b"a", b"b", b"c", b"d", b"x", b"y"
ODD_NAMES = [b"-x", b"--apply", b"--", b"new\nline", b"\n", b"tab\t", b" ", b"  ", b"...",
             b"\xff\xfe", "\u00e9\u202e".encode(), b"\x1b[31mred", b"\\n", b'"', b'" -> "', b"'",
             b"\\", b"n" * 255, b"\xff" * 255, b"*", b"$(x)", b"%s{}"]
EVERY_BYTE = [bytes([byte]) for byte in range(1, 256) if byte not in b"./"]

WORK = None  # The scratch folder, a Path.
TOOL = None  # The built program.


# SYSTEM CALLS

# Their numbers on x86-64.
OPEN, OPENAT, GETDENTS64, GETRANDOM, RENAMEAT2 = 2, 257, 217, 318, 316
RENAME_NOREPLACE = 1
SAFE_CALLS = {
    "write": 1, "close": 3, "mmap": 9, "rt_sigaction": 13, "rt_sigprocmask": 14, "mremap": 25,
    "madvise": 28, "execve": 59, "getrlimit": 97, "sysinfo": 99, "getdents64": GETDENTS64,
    "exit_group": 231, "getrandom": GETRANDOM,
}

# Linux's numbers for debuggers, and where a stopped process has the number of its call and the
# answer to it.
PTRACE_TRACEME, PTRACE_PEEKUSER, PTRACE_POKEUSER = 0, 3, 6
PTRACE_DETACH, PTRACE_SYSCALL, PTRACE_SETOPTIONS = 17, 24, 0x4200
PTRACE_O_TRACESYSGOOD, PTRACE_O_EXITKILL = 1, 1 << 20
ORIG_RAX, RAX = 15 * 8, 10 * 8


def limit_calls(answers, may_rename=False):
    """Has Linux kill this process if it makes another call than the safe ones. `answers` has calls
    that Linux must not run, each with the error number to answer. An error of 0 is an answer of 0.
    With `may_rename`, a rename is safe too, if it can't overwrite a file."""
    load, equal, any_bit, give = 0x20, 0x15, 0x45, 0x06
    allow, kill, error = 0x7FFF0000, 0x80000000, 0x00050000
    # Offsets in Linux's `struct seccomp_data`.
    number, architecture, second, third, fifth = 0, 4, 24, 32, 48
    program = [(load, 0, 0, architecture), (equal, 1, 0, 0xC000003E), (give, 0, 0, kill),
               (load, 0, 0, number)]
    for call, answer in answers.items():
        program += [(equal, 0, 1, call), (give, 0, 0, error | answer)]
    for call in SAFE_CALLS.values():
        program += [(equal, 0, 1, call), (give, 0, 0, allow)]
    may_change = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
    for call, flags in ((OPEN, second), (OPENAT, third)):
        program += [(equal, 0, 4, call), (load, 0, 0, flags), (any_bit, 0, 1, may_change),
                    (give, 0, 0, kill), (give, 0, 0, allow)]
    if may_rename:
        program += [(equal, 0, 3, RENAMEAT2), (load, 0, 0, fifth), (equal, 0, 1, RENAME_NOREPLACE),
                    (give, 0, 0, allow)]
    program += [(give, 0, 0, kill)]

    code = ctypes.create_string_buffer(b"".join(struct.pack("HBBI", *line) for line in program))
    filter_ = ctypes.create_string_buffer(
        struct.pack("HxxxxxxP", len(program), ctypes.addressof(code)))
    libc = ctypes.CDLL(None, use_errno=True)
    no_new_privileges, set_seccomp, by_filter = 38, 22, 2
    if (libc.prctl(no_new_privileges, 1, 0, 0, 0) != 0
            or libc.prctl(set_seccomp, by_filter, filter_, 0, 0) != 0):
        raise OSError(ctypes.get_errno(), "Linux refuses the limit on system calls")


def require_scratch(folder):
    """Fails unless the folder is inside the fresh scratch folder of this script."""
    scratch = os.path.realpath(WORK)
    path = os.path.realpath(os.path.join(os.fsencode(WORK), os.fsencode(folder)))
    if (os.path.dirname(scratch) != os.path.realpath(ROOT / ".cache")
            or not path.startswith(os.fsencode(scratch) + b"/")):
        raise RuntimeError(f"--apply must never run outside the scratch folder: {path!r}")


def ptrace(request, process, address=0, data=0):
    call = ctypes.CDLL(None, use_errno=True).ptrace
    call.restype = ctypes.c_long
    call.argtypes = [ctypes.c_long, ctypes.c_long, ctypes.c_void_p, ctypes.c_void_p]
    ctypes.set_errno(0)
    result = call(request, process, address, data)
    if ctypes.get_errno():
        raise OSError(ctypes.get_errno(), "ptrace fails")
    return result


def start(*arguments, answers=None, closed=(), traced=False, **options):
    """Starts the tool in the scratch folder. Only with --apply may it rename. With `traced`, it
    waits at its start for this process to act as its debugger."""
    apply = os.fsencode(arguments[0]) == b"--apply" if arguments else False
    if apply and len(arguments) > 1:
        require_scratch(arguments[1])

    def prepare():
        for descriptor in closed:
            os.close(descriptor)
        # A limit of 1 turns off core dumps, even if a program collects them. They take long.
        resource.setrlimit(resource.RLIMIT_CORE, (1, 1))
        if traced:
            ptrace(PTRACE_TRACEME, 0)
        limit_calls(answers or {}, may_rename=apply)

    streams = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, **options}
    return subprocess.Popen([TOOL, *arguments], cwd=WORK, stdin=subprocess.DEVNULL,
                            close_fds=False, preexec_fn=prepare, **streams)


def run(*arguments, **options):
    """Runs the tool in the scratch folder, and returns its exit code, standard output and error."""
    with start(*arguments, **options) as tool:
        try:
            output, error = tool.communicate(timeout=60)
        except BaseException:
            tool.kill()
            raise
    return tool.returncode, output, error


def run_with_late_error(number, error, *arguments):
    """Like `run`, but the rename with this number, counted from 1, is reported as failed with this
    error, although Linux has done it. A network file system can do that."""
    tool = start(*arguments, traced=True)
    try:
        os.waitpid(tool.pid, 0)
        ptrace(PTRACE_SETOPTIONS, tool.pid, 0, PTRACE_O_TRACESYSGOOD | PTRACE_O_EXITKILL)
        stops = 0
        while stops < 2 * number:  # Each call stops the tool twice: before and after it.
            ptrace(PTRACE_SYSCALL, tool.pid)
            _, status = os.waitpid(tool.pid, 0)
            if not os.WIFSTOPPED(status) or os.WSTOPSIG(status) != signal.SIGTRAP | 0x80:
                raise RuntimeError(f"the tool makes no rename {number}: {status}")
            stops += ptrace(PTRACE_PEEKUSER, tool.pid, ORIG_RAX) == RENAMEAT2
        if ptrace(PTRACE_PEEKUSER, tool.pid, RAX) != 0:
            raise RuntimeError(f"rename {number} really fails")
        ptrace(PTRACE_POKEUSER, tool.pid, RAX, -error)
        ptrace(PTRACE_DETACH, tool.pid)
        output, errors = tool.communicate(timeout=60)
    except BaseException:
        tool.kill()
        tool.communicate()
        raise
    return tool.returncode, output, errors


# FILES

def snapshot(folder):
    """All that a rename or a write would change, for the folder and everything in it."""
    def describe(path):
        it = os.lstat(path)
        content = None
        if stat.S_ISREG(it.st_mode):
            # Reading must not change the time of the last access, which is compared too.
            with open(os.open(path, os.O_RDONLY | os.O_NOATIME), "rb") as file:
                content = file.read()
        elif stat.S_ISLNK(it.st_mode):
            content = os.readlink(path)
        # Listing a folder may change when it was last accessed.
        accessed = None if stat.S_ISDIR(it.st_mode) else it.st_atime_ns
        return (it.st_ino, it.st_mode, it.st_nlink, it.st_size, it.st_mtime_ns, it.st_ctime_ns,
                accessed, content)

    def allow_unreadable(error):
        # One of the tests has a folder that nobody can list.
        if not isinstance(error, PermissionError):
            raise error

    paths = [folder]
    for parent, folders, files in os.walk(folder, onerror=allow_unreadable):
        paths += [os.path.join(parent, name) for name in folders + files]
    return {path: describe(path) for path in paths}


def make_files(folder, names):
    """Makes a file for each name. Its content says which file it is."""
    for name in names:
        with open(os.path.join(folder, name), "xb") as file:
            file.write(b"this was " + name)


# WHAT THE TOOL PRINTS

def steps_in(text):
    """The steps of a printed plan. Every character of the text has to be as it should."""
    if text == NOTHING_TO_DO + DRY_RUN:
        return []
    head, *lines, last = text.splitlines(keepends=True)
    if head != f"Plan with {len(lines)} step{'s' if len(lines) > 1 else ''}:\n" or last != DRY_RUN:
        raise ValueError(f"not a plan: {text}")
    steps = []
    for number, line in enumerate(lines, 1):
        if not re.fullmatch(rf"{number}\. {QUOTED} -> {QUOTED}\n", line):
            raise ValueError(f"not step {number}: {line}")
        steps.append(tuple(names_in(line)))
    return steps


class ToolTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(dir=os.fsencode(WORK), prefix=b"folder-")

    def ask(self, *arguments, **options):
        """Runs the tool, checks that nothing changed, and returns its exit code and its output."""
        before = snapshot(self.folder)
        code, output, error = run(*arguments, **options)
        self.assertEqual(snapshot(self.folder), before, "the dry run changed something")
        for text in (output or b"", error or b""):
            self.assertRegex(text, rb"\A[ -~\n]*\Z")
        return code, (output or b"").decode(), (error or b"").decode()

    def assert_plan(self, requests, notes=""):
        """The tool prints a good plan for the folder. Returns its steps."""
        code, output, error = self.ask(self.folder, *itertools.chain(*requests))
        self.assertEqual((code, error), (PLANNED, notes))
        steps = steps_in(output)
        names = os.listdir(self.folder)
        self.assertEqual(check_plan(names, requests, steps), [])
        targets = {new for _, new in requests}
        for _, new in steps:
            if new not in targets:
                self.assertRegex(new, rb"\Arenamer-tmp-[0-9a-f]{16}\Z")
        return steps

    def assert_refused(self, requests, reason, notes=""):
        answer = self.ask(self.folder, *itertools.chain(*requests))
        refusal = f"{notes}Refused: {reason}\nNothing has been renamed.\n"
        self.assertEqual(answer, (REFUSED, "", refusal))

    def assert_fails(self, arguments, problem, **options):
        self.assertEqual(self.ask(*arguments, **options), (FAILED, "", f"Error: {problem}\n"))


class Plans(ToolTest):
    def plan(self, names, requests):
        make_files(self.folder, names)
        return self.assert_plan(requests)

    def test_simple_rename(self):
        self.assertEqual(self.plan([A, X], [(A, B)]), [(A, B)])

    def test_chain_in_either_order(self):
        self.assertEqual(self.plan([A, B, C], [(A, B), (B, C), (C, D)]),
                         [(C, D), (B, C), (A, B)])
        self.assertEqual(self.assert_plan([(C, D), (B, C), (A, B)]), [(C, D), (B, C), (A, B)])

    def test_swap(self):
        (_, temporary), *rest = self.plan([A, B], [(A, B), (B, A)])
        self.assertEqual(rest, [(B, A), (temporary, B)])

    def test_three_way_cycle(self):
        self.assertEqual(len(self.plan([A, B, C], [(A, B), (B, C), (C, A)])), 4)

    def test_two_cycles(self):
        self.assertEqual(len(self.plan([A, B, C, D], [(A, B), (C, D), (B, A), (D, C)])), 6)

    def test_name_mapped_to_itself(self):
        self.assertEqual(self.plan([A], [(A, A)]), [])

    def test_name_mapped_to_itself_beside_a_rename(self):
        self.assertEqual(self.plan([A, B], [(A, A), (B, C)]), [(B, C)])

    def test_temporary_names_are_random(self):
        make_files(self.folder, [A, B])
        swap = [(A, B), (B, A)]
        self.assertEqual(len({self.assert_plan(swap)[0] for _ in range(20)}), 20)

    def test_every_kind_of_file(self):
        os.mkdir(self.folder + b"/folder")
        make_files(self.folder + b"/folder", [A])
        os.symlink("nowhere", self.folder + b"/link")
        os.mkfifo(self.folder + b"/pipe")
        make_files(self.folder, [b".hidden"])
        names = [b"folder", b"link", b"pipe", b".hidden"]
        self.assertEqual(len(self.assert_plan(list(zip(names, names[1:] + names[:1])))), 5)

    def test_folder_with_thousands_of_entries(self):
        """Linux gives them in many parts. If the list lacked one, its rename would be refused."""
        names = [b"%05d-" % number + b"n" * 90 for number in range(6000)]
        make_files(self.folder, names)
        first, *rest = zip(names, names[1:] + names[:1])
        code, output, _ = self.ask(self.folder, *itertools.chain(first, *rest))
        self.assertEqual(code, PLANNED)
        # check_plan.py would take hours. There is only one good plan, but for the temporary name.
        (source, temporary), *steps, last = steps_in(output)
        self.assertEqual(source, first[0])
        self.assertTrue(steps == rest[::-1] and last == (temporary, first[1]))


class OddNames(ToolTest):
    def test_odd_names(self):
        make_files(self.folder, ODD_NAMES)
        self.assert_plan(list(zip(ODD_NAMES, ODD_NAMES[1:] + ODD_NAMES[:1])))

    def test_every_byte(self):
        make_files(self.folder, EVERY_BYTE)
        self.assert_plan(list(zip(EVERY_BYTE, EVERY_BYTE[1:] + EVERY_BYTE[:1])))

    def test_printed_names_in_bash(self):
        """As the usage text says: $'...' around what is between the quotes gives the name back."""
        more = [b"$(id)", b"`id`", b"$HOME", b"a!b", b"\\x41", b"\\'", b"';id;'", b"a\\", b"#", b"~"]
        # A digit after an escaped byte must not count as part of it.
        names = ODD_NAMES + more + EVERY_BYTE + [byte + b"1f" for byte in EVERY_BYTE]
        names = list(dict.fromkeys(names))
        make_files(self.folder, names)
        code, output, _ = self.ask(self.folder, *itertools.chain(*zip(names, names[1:] + names[:1])))
        self.assertEqual(code, PLANNED)
        shown = re.findall(rf"^\d+\. ({QUOTED}) -> ", output, re.MULTILINE)
        # The first step takes the first name, and the others go backwards. The last name in the plan
        # is the temporary one.
        self.assertEqual(len(shown), len(names) + 1)
        script = "".join(f"printf '%s\\0' $'{name[1:-1]}'\n" for name in shown[:-1])
        for locale in ("C", "C.UTF-8"):
            with self.subTest(locale=locale):
                answer = subprocess.run(
                    ["bash", "--noprofile", "--norc"], input=script.encode(), check=True,
                    env={"PATH": os.environ["PATH"], "LC_ALL": locale},
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                self.assertEqual((answer.stdout.split(b"\0"), answer.stderr),
                                 ([names[0], *names[:0:-1], b""], b""))

    def test_escapes(self):
        name = b"\x1b[2J\t\n\r\x7f\xc3\xa9 \"'\\"
        make_files(self.folder, [name])
        _, output, _ = self.ask(self.folder, name, B)
        self.assertEqual(output.splitlines()[1],
                         r'''1. "\x1b[2J\t\n\r\x7f\xc3\xa9 \"\'\\" -> "b"''')


class Refusals(ToolTest):
    def setUp(self):
        super().setUp()
        make_files(self.folder, [A, B, X])

    def test_invalid_names(self):
        for bad, shown in ((b"../x", "../x"), (b"b/c", "b/c"), (b"/", "/"), (b"", ""), (b".", "."),
                           (b"..", ".."), (b"n" * 256, "n" * 256)):
            with self.subTest(bad=bad):
                self.assert_refused(
                    [(A, C), (B, bad)],
                    f'request 2 ("b" -> "{shown}") has an invalid name. A name has 1 to 255 bytes '
                    'and no slash, and is not "." or "..".')

    def test_source_missing(self):
        self.assert_refused([(A, D), (C, Y)],
                            'request 2 ("c" -> "y") renames a file that is not in the folder.')

    def test_source_twice(self):
        self.assert_refused([(X, Y), (A, C), (A, D)],
                            'request 2 ("a" -> "c") and request 3 ("a" -> "d") rename the same file.')

    def test_target_twice(self):
        self.assert_refused(
            [(X, Y), (A, C), (B, C)],
            'request 2 ("a" -> "c") and request 3 ("b" -> "c") ask for the same new name.')

    def test_target_taken(self):
        os.mkdir(self.folder + b"/.hid\n")
        for holder, shown in ((B, "b"), (b".hid\n", ".hid\\n")):
            with self.subTest(holder=holder):
                self.assert_refused(
                    [(X, Y), (A, holder)],
                    f'request 2 ("a" -> "{shown}") would overwrite "{shown}", which is in the '
                    "folder and is not being renamed.")

    def test_first_bad_request(self):
        self.assert_refused([(A, C), (D, Y), (B, b"..")],
                            'request 2 ("d" -> "y") renames a file that is not in the folder.')

    def test_dots_are_not_files(self):
        self.assert_refused([(b".", Y)],
                            'request 1 ("." -> "y") has an invalid name. A name has 1 to 255 bytes '
                            'and no slash, and is not "." or "..".')

    def test_empty_folder(self):
        shutil.rmtree(self.folder)
        os.mkdir(self.folder)
        self.assert_refused([(A, B)],
                            'request 1 ("a" -> "b") renames a file that is not in the folder.')


class Leftovers(ToolTest):
    def setUp(self):
        super().setUp()
        self.left = b"renamer-tmp-0123456789abcdef"
        make_files(self.folder, [A, self.left, b"renamer-tm", b"my-renamer-tmp-1"])
        self.notes = f'{LEFTOVERS}  "{self.left.decode()}"\n'

    def test_with_a_plan(self):
        self.assert_plan([(A, B)], self.notes)

    def test_with_a_refusal(self):
        self.assert_refused([(C, B)],
                            'request 1 ("c" -> "b") renames a file that is not in the folder.',
                            self.notes)

    def test_that_is_put_back(self):
        self.assertEqual(self.assert_plan([(self.left, B)], self.notes), [(self.left, B)])

    def test_several(self):
        make_files(self.folder, [b"renamer-tmp-", b"renamer-tmp-\n"])
        code, _, error = self.ask(self.folder, A, B)
        self.assertEqual((code, error[:len(LEFTOVERS)]), (PLANNED, LEFTOVERS))
        self.assertEqual(sorted(names_in(error)), [b"renamer-tmp-", b"renamer-tmp-\n", self.left])


class Arguments(ToolTest):
    def setUp(self):
        super().setUp()
        make_files(self.folder, [A, b"--apply"])

    def test_none(self):
        code, output, error = self.ask()
        self.assertEqual((code, error), (0, ""))
        self.assertIn("Usage: renamer [--apply] FOLDER FROM TO [FROM TO]...\n", output)
        self.assertIn("about 2 MB of names", output)
        self.assertIn("Don't split a batch", output)
        self.assertIn("Without --apply, it prints the plan and changes nothing.", output)
        self.assertNotIn("not available", output)
        plain = " ".join(output.split())
        for sentence in (
                "These are not shell quotes: a shell would run a part of a name like \"$(id)\".",
                "In bash, write $'...' around what is between the quotes.",
                "Refusals, errors and the note about leftover temporary names go to standard error, "
                "and everything else to standard output.",
                "2 wrong usage or an error, and nothing is renamed. The exception is a first rename "
                "that may have been done in spite of its error: standard error then says so",
                "If all steps are done and only the last message can't be printed, it says just "
                "that"):
            self.assertIn(sentence, plain)
        self.assertRegex(plain, r"A very full folder takes time: about \d seconds for 40,000 files")

    def test_apply_after_the_folder_is_a_name(self):
        self.assertEqual(self.assert_plan([(b"--apply", b"-x")]), [(b"--apply", b"-x")])
        self.assert_refused([(A, b"--apply")],
                            'request 1 ("a" -> "--apply") would overwrite "--apply", which is in '
                            "the folder and is not being renamed.")
        self.assert_fails([self.folder, A, B, "--apply"],
                          f'the number of names is odd: "--apply" has no new name.\n{HINT[:-1]}')

    def test_folder_that_is_called_apply(self):
        odd = Path(os.fsdecode(self.folder), "--apply-folder", "--apply")
        odd.mkdir(parents=True)
        make_files(os.fsencode(odd), [A])
        path = "./" + str(odd.relative_to(WORK))
        self.assertEqual(self.ask(path, A, B)[:2],
                         (PLANNED, f'Plan with 1 step:\n1. "a" -> "b"\n{DRY_RUN}'))

    def test_wrong_use(self):
        for arguments, problem in (
                (["--apply"], "the folder is missing."),
                ([self.folder], "there are no names after the folder."),
                (["--apply", self.folder], "there are no names after the folder."),
                ([self.folder, A], 'the number of names is odd: "a" has no new name.'),
                ([self.folder, A, B, b"\n"],
                 r'the number of names is odd: "\n" has no new name.'),
                (["--apply", self.folder, A], 'the number of names is odd: "a" has no new name.')):
            with self.subTest(arguments=arguments):
                self.assert_fails(arguments, f"{problem}\n{HINT[:-1]}")


class SystemErrors(ToolTest):
    def setUp(self):
        super().setUp()
        make_files(self.folder, [A, B])
        self.swap = [A, B, B, A]

    def test_folder_that_does_not_open(self):
        os.mkfifo(self.folder + b"/pipe")
        unreadable = self.folder + b"/no\nread"
        os.mkdir(unreadable, 0o300)
        self.addCleanup(os.rmdir, unreadable)  # Removing the scratch folder would fail on it.
        for name, reason in ((b"none", "No such file or directory (os error 2)"),
                             (A, "Not a directory (os error 20)"),
                             (b"pipe", "Not a directory (os error 20)"),
                             (b"no\nread", "Permission denied (os error 13)")):
            with self.subTest(name=name):
                path = self.folder + b"/" + name
                shown = path.decode().replace("\n", "\\n")
                self.assert_fails([path, *self.swap], f'can\'t open the folder "{shown}": {reason}')

    def test_empty_path(self):
        self.assert_fails(["", *self.swap],
                          'can\'t open the folder "": No such file or directory (os error 2)')

    def test_folder_that_does_not_list(self):
        """Even the error for a folder that is gone must not pass for the end of the list."""
        for number, reason in ((errno.EIO, "Input/output error (os error 5)"),
                               (errno.ENOENT, "No such file or directory (os error 2)")):
            with self.subTest(reason=reason):
                self.assert_fails([self.folder, *self.swap],
                                  f'can\'t list the folder "{self.folder.decode()}": {reason}',
                                  answers={GETDENTS64: number})

    def test_no_random_bytes(self):
        for number, reason in ((errno.ENOSYS, "Function not implemented (os error 38)"),
                               (0, "Linux gave too few")):
            with self.subTest(reason=reason):
                self.assert_fails([self.folder, *self.swap],
                                  f"can't get random bytes from Linux: {reason}",
                                  answers={GETRANDOM: number})

    def test_output_that_can_not_be_written(self):
        with open("/dev/full", "wb") as full:
            self.assert_fails([self.folder, *self.swap],
                              "can't write to standard output: No space left on device (os error 28)",
                              stdout=full)
            self.assertEqual(self.ask(self.folder, C, D, stderr=full)[0], FAILED)
        reader, writer = os.pipe()
        os.close(reader)
        self.addCleanup(os.close, writer)
        self.assert_fails([self.folder, *self.swap],
                          "can't write to standard output: Broken pipe (os error 32)",
                          stdout=writer)
        # The folder may then get the number of the closed stream.
        for closed in ([1], [0, 1]):
            with self.subTest(closed=closed):
                self.assert_fails([self.folder, *self.swap],
                                  "can't write to standard output: Bad file descriptor (os error 9)",
                                  closed=closed)
        self.assertEqual(self.ask(self.folder, C, D, closed=[2])[0], FAILED)


class TheChecksThemselves(ToolTest):
    def test_calls_that_change_files_are_killed(self):
        make_files(self.folder, [A])
        old, new = self.folder + b"/a", self.folder + b"/b"
        reads = [lambda: os.open(old, os.O_RDONLY)]
        changes = [lambda: os.rename(old, new), lambda: os.link(old, new), lambda: os.unlink(old),
                   lambda: os.mkdir(new), lambda: os.utime(old), lambda: os.chmod(old, 0),
                   lambda: os.open(old, os.O_WRONLY), lambda: os.open(old, os.O_RDWR),
                   lambda: os.open(new, os.O_RDONLY | os.O_CREAT)]
        before = snapshot(self.folder)
        self.assertEqual([self.end_of(call) for call in reads], [0])
        self.assertEqual({self.end_of(call) for call in changes}, {-signal.SIGSYS})
        self.assertEqual(snapshot(self.folder), before)

    def test_only_a_rename_that_can_not_overwrite_is_allowed_with_apply(self):
        make_files(self.folder, [A, B])
        libc = ctypes.CDLL(None)
        there, old, new = -100, self.folder + b"/a", self.folder + b"/new"

        def rename(flags):
            return lambda: libc.syscall(RENAMEAT2, there, old, there, new, flags)

        exchange = 2
        for call in (rename(0), rename(exchange), rename(RENAME_NOREPLACE | exchange),
                     lambda: os.rename(old, new), lambda: os.link(old, new)):
            self.assertEqual(self.end_of(call, may_rename=True), -signal.SIGSYS)
        self.assertEqual(self.end_of(rename(RENAME_NOREPLACE)), -signal.SIGSYS)
        self.assertEqual(sorted(os.listdir(self.folder)), [A, B])
        self.assertEqual(self.end_of(rename(RENAME_NOREPLACE), may_rename=True), 0)
        self.assertEqual(sorted(os.listdir(self.folder)), [B, b"new"])

    def test_folders_outside_the_scratch_folder_are_refused(self):
        os.symlink(ROOT, self.folder + b"/out")
        for folder in ("/", ".", "..", "", str(WORK), str(ROOT), str(WORK) + "-other", "../../src",
                       self.folder + b"/out", self.folder + b"/../.."):
            with self.subTest(folder=folder), self.assertRaises(RuntimeError):
                require_scratch(folder)
        require_scratch(self.folder)

    def test_start_refuses_apply_outside_the_scratch_folder(self):
        """No program can start here, even if `start` lets a folder pass."""
        with mock.patch("subprocess.Popen") as popen:
            for apply in ("--apply", b"--apply"):
                with self.assertRaises(RuntimeError):
                    start(apply, "/none", A, B)
            popen.assert_not_called()
            start("--apply", self.folder, A, B)
            popen.assert_called_once()

    def end_of(self, call, may_rename=False):
        """The exit code of a process that makes this call under the limit."""
        child = os.fork()
        if child == 0:
            try:
                limit_calls({}, may_rename)
                call()
                os._exit(0)
            finally:
                os._exit(1)
        return os.waitstatus_to_exitcode(os.waitpid(child, 0)[1])

    def test_snapshot_sees_a_rename_there_and_back(self):
        make_files(self.folder, [A])
        before = snapshot(self.folder)
        self.assertEqual(snapshot(self.folder), before)
        os.rename(self.folder + b"/a", self.folder + b"/b")
        os.rename(self.folder + b"/b", self.folder + b"/a")
        self.assertNotEqual(snapshot(self.folder), before)

    def test_text_that_is_not_a_plan(self):
        step = '1. "a" -> "b"\n'
        self.assertEqual(steps_in("Plan with 1 step:\n" + step + DRY_RUN), [(A, B)])
        for text in ("Plan with 2 steps:\n" + step + DRY_RUN, "Plan with 1 step:\n" + step,
                     "Plan with 1 step:\n2" + step[1:] + DRY_RUN,
                     'Plan with 1 step:\n1. "a" -> "b" \n' + DRY_RUN):
            with self.subTest(text=text), self.assertRaises(ValueError):
                steps_in(text)


def main(name="dry-run"):
    """Builds the tool in a fresh scratch folder, and runs the tests of the script that calls this."""
    global WORK, TOOL
    # Clean up after these as after Ctrl-C. The tests would catch another exception and go on.
    for number in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, signal.default_int_handler)
    os.environ.setdefault("RATTLE_MEMORY", "4g")
    (ROOT / ".cache").mkdir(exist_ok=True)
    WORK = Path(tempfile.mkdtemp(prefix=f"{name}-", dir=ROOT / ".cache"))
    try:
        TOOL = WORK / "renamer"
        subprocess.run(["./rattle", "--build-only", "-o", TOOL.relative_to(ROOT), "renamer"],
                       cwd=ROOT, check=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        unittest.main()
    finally:
        shutil.rmtree(WORK)


if __name__ == "__main__":
    main()
