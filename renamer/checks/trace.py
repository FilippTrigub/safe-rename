#!/usr/bin/env -S python3 -B
"""Builds the tool, and checks with strace which renames it makes. It takes no arguments and a few
seconds, and a minute the first time.

For each step there has to be one `renameat2`, in order, with the right names, in the folder that
was opened, and with RENAME_NOREPLACE. Each comes after the text that announces it, and there is
no other call that renames, links or removes anything. After an error there are no more renames.

strace runs in a small Docker image that this script builds the first time. Building it needs the
network, and running it doesn't: the container has none, and sees only this script's fresh scratch
folder in .cache/. Remove the image again with: docker rmi renamer-strace:09afc6087a44
"""

import itertools
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

import dry_run
from apply import STOPPED, ApplyTest, files_in, read_run, renamed
from dry_run import A, B, C, D, PLANNED, X, Y, require_scratch

ODD, LONG = "\u00e9\n".encode(), b"n" * 255

# debian:stable-slim on 2026-12-22. The image is named after it, so that another one is built anew.
BASE = "09afc6087a444deec19abd798c3329eb75ced50e45e37455e4fe638ef4bc84db"
IMAGE = f"renamer-strace:{BASE[:12]}"
DOCKERFILE = f"""\
FROM debian@sha256:{BASE}
RUN apt-get update && apt-get install -y --no-install-recommends strace && rm -rf /var/lib/apt/lists/*
"""
LINE = re.compile(r"(?:\d+ +)?(\w+)\((.*)\) += (-?\w+)(?: .*)?")
STRING = re.compile(r'"((?:\\x[0-9a-f]{2})*)"')
CHANGES = re.compile(r"rename|link|creat|mknod|mkdir|rmdir|truncate|chmod|chown")


def build_image():
    if subprocess.run(["docker", "image", "inspect", IMAGE], stdout=subprocess.DEVNULL,
                      stderr=subprocess.DEVNULL).returncode != 0:
        subprocess.run(["docker", "build", "--quiet", "--tag", IMAGE, "-"], check=True,
                       input=DOCKERFILE.encode(), stdout=subprocess.DEVNULL)


def calls_in(trace):
    """The system calls as (name, arguments, result). strace writes every byte of a string in hex."""
    calls = []
    for line in trace.splitlines():
        found = LINE.fullmatch(line)
        if found:
            calls.append((found[1], found[2], int(found[3], 0)))
        elif not re.search(r"\+\+\+ exited with \d+ \+\+\+$|exit_group\(\d+\) += \?$", line):
            raise ValueError(f"not a system call: {line}")
    return calls


def strings_in(arguments):
    return [bytes.fromhex(text.replace("\\x", "")) for text in STRING.findall(arguments)]


class Trace(ApplyTest):
    def trace(self, requests, *options):
        """Carries out the batch under strace. Returns the exit code, the output and the calls."""
        require_scratch(self.folder)
        name = os.path.basename(self.folder)
        with tempfile.NamedTemporaryFile(dir=dry_run.WORK) as file:
            done = subprocess.run(
                ["docker", "run", "--rm", "--network", "none", "--cap-drop", "ALL",
                 "--security-opt", "no-new-privileges", "--memory", "512m",
                 "--memory-swap", "512m", "--pids-limit", "64",
                 "--user", f"{os.getuid()}:{os.getgid()}", "--volume", f"{dry_run.WORK}:/scratch",
                 "--workdir", "/scratch", IMAGE,
                 "strace", "-f", "-xx", "-s", "65536", "-o", f"/scratch/{Path(file.name).name}",
                 *options, f"/scratch/{dry_run.TOOL.name}", "--apply", name,
                 *itertools.chain(*requests)],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
            calls = calls_in(Path(file.name).read_text())
        return done.returncode, done.stdout.decode(), done.stderr.decode(), calls

    def assert_calls(self, calls, output, results):
        """One rename for each result, after its announcement and with the names of its step."""
        steps, _, _ = read_run(output)
        [folder] = [result for name, arguments, result in calls
                    if name in ("open", "openat") and "O_DIRECTORY" in arguments]
        lines = output.splitlines(keepends=True)
        at = len(steps) + 1
        expected = [("write", "".join(lines[:at]).encode())]
        for (old, new), line, result in zip(steps, lines[at:], results):
            expected += [("write", line.encode()), ("renameat2", old, new, result)]
        expected += [("write", line.encode()) for line in lines[at + len(results):]]

        seen = []
        for name, arguments, result in calls:
            if name == "write" and arguments.startswith("1, "):
                [text] = strings_in(arguments)
                self.assertEqual(result, len(text))
                seen.append((name, text))
            elif CHANGES.search(name) and name != "readlink":
                self.assertRegex(arguments, rf'\A{folder}, "[^"]*", {folder}, "[^"]*", '
                                            r"RENAME_NOREPLACE\Z")
                seen.append((name, *strings_in(arguments), result))
        self.assertEqual(seen, expected)

    def test_one_rename_per_step(self):
        for names, requests, count in (
                ([A, X], [(A, B)], 1),
                ([A, B, C], [(A, B), (B, C), (C, D)], 3),
                ([A, B], [(A, B), (B, A)], 3),
                ([A, B, C, D, X], [(A, B), (B, A), (C, D), (D, C), (X, Y)], 7),
                # Docker passes only text on. apply.py has names with other bytes.
                ([b"--apply", ODD, LONG], [(b"--apply", ODD), (ODD, LONG), (LONG, b"--apply")], 4)):
            with self.subTest(requests=requests):
                self.setUp()
                self.make(*names)
                before = files_in(self.folder)
                code, output, error, calls = self.trace(requests)
                self.assertEqual((code, error), (PLANNED, ""))
                self.assert_calls(calls, output, [0] * count)
                self.assertEqual(files_in(self.folder), renamed(before, read_run(output)[0]))

    def test_nothing_after_an_error(self):
        """Not even another try after a signal, or another way if Linux can't do this one."""
        for error in ("EINTR", "EAGAIN", "EINVAL", "ENOSYS", "EEXIST"):
            with self.subTest(error=error):
                self.setUp()
                self.make(A, B)
                before = files_in(self.folder)
                code, output, _, calls = self.trace(
                    [(A, B), (B, A)], "-e", f"inject=renameat2:error={error}:when=2")
                self.assertEqual(code, STOPPED)
                self.assert_calls(calls, output, [0, -1])
                self.assertEqual(files_in(self.folder), renamed(before, read_run(output)[0][:1]))


if __name__ == "__main__":
    build_image()
    dry_run.main("trace")
