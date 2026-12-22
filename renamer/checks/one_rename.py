#!/usr/bin/env python3
"""Checks that the program has a single place that renames. It takes no arguments and no time.

That place is the one call of `renameat2` in src/folder.rt, with RENAME_NOREPLACE. In all of src/,
no other code may name a function that renames, links or removes files, whether it is called,
imported or given another name. Code that could make a system call in a way that this can't see,
such as `unsafe` or `asm`, is not allowed at all. Comments and quoted texts don't count.

This reads the source. trace.py looks at the calls that the built tool makes.
"""

import re
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "src"
HOME = "folder.rt"
CALL = "linux::renameat2(folder, &from, folder, &to, RENAME_NOREPLACE)"
FLAG = "const RENAME_NOREPLACE: u32 = 1;"

NOT_CODE = re.compile(
    r"""//[^\n]* | /\*.*?\*/ | b?r(\#*)".*?"\1 | b?"(?:[^"\\]|\\.)*" | b?'(?:[^'\\]|\\[^\n']+|\\')'""",
    re.VERBOSE | re.DOTALL)
FORBIDDEN = re.compile(
    r"\b(\w*rename\w*|\w*link\w*|remove\w*|copy|swap_files|\w*syscall\w*|system_call|unsafe|extern"
    r"|asm|global_asm|include|macro_rules|io_uring\w*)\b", re.IGNORECASE)
# Our own names, which are not calls to Linux.
OWN = {"RENAME_NOREPLACE", "rename_if_free", "is_linux_string", "Rename", "renamer", "renamed"}


def problems_in(sources):
    """What is wrong with these files: a dict from their names to their texts."""
    problems, calls = [], 0
    for name, text in sources.items():
        code = NOT_CODE.sub(lambda found: re.sub(r"[^\n]", " ", found[0]), text)
        if name == HOME:
            calls = code.count(CALL)
            code = code.replace(CALL, " " * len(CALL))
            if code.count(FLAG) != 1:
                problems.append(f"{name}: expected this once: {FLAG}")
        for number, line in enumerate(code.splitlines(), 1):
            problems += [f"{name}:{number}: {word}" for word in FORBIDDEN.findall(line)
                         if word not in OWN]
    if calls != 1:
        problems.append(f"{HOME}: expected one call, found {calls}: {CALL}")
    return problems


def program():
    return {str(path.relative_to(SOURCE)): path.read_text()
            for path in sorted(SOURCE.rglob("*")) if path.is_file()}


class SingleRename(unittest.TestCase):
    def test_the_program(self):
        self.assertEqual(problems_in(program()), [])

    def test_a_second_call_is_found(self):
        """In every file, and in every way to write one."""
        ways = [CALL + ";", "linux::renameat2(folder, &from, folder, &to, 0);",
                "linux::renameat(folder, &from, folder, &to);", "linux::rename(&from, &to);",
                "fs::rename(from, to)?;", "std::fs::File::rename(from, to)?;",
                "use std::os::linux::renameat2 as other;", "use std::fs::{File, rename};",
                "linux::link(&from, &to);", "linux::linkat(1, &from, 1, &to, 0);",
                "fs::hard_link(from, to)?;", "linux::symlink(&from, &to);", "linux::unlink(&from);",
                "linux::unlinkat(1, &from, 0);", "fs::remove_file(from)?;", "File::remove(from)?;",
                "fs::copy(from, to)?;", "unsafe { raw(316) }", 'extern "C" { fn call(); }',
                '#[system_call = "renameat2"]', "linux::syscall(316);", "asm fn call() {}",
                'f("//"); fs::rename(from, to)?;', "f('\"'); fs::rename(from, to)?; f('\"');"]
        for name in program():
            for way in ways:
                with self.subTest(file=name, way=way):
                    changed = program()
                    changed[name] += f"\nfn planted() {{\n    {way}\n}}\n"
                    self.assertNotEqual(problems_in(changed), [])

    def test_a_changed_call_is_found(self):
        for old, new in ((", RENAME_NOREPLACE)", ", 0)"), (FLAG, FLAG.replace("1", "0")),
                         ("folder, &to", "other, &to"), (CALL, "0")):
            with self.subTest(new=new):
                changed = program()
                self.assertIn(old, changed[HOME])
                changed[HOME] = changed[HOME].replace(old, new)
                self.assertNotEqual(problems_in(changed), [])

    def test_comments_and_texts_do_not_count(self):
        more = {"more.rt": '// rename\n/* unlink\n */\nfn f() { g("rename \\" link", b\'"\', "x"); }'}
        self.assertEqual(problems_in({**program(), **more}), [])


if __name__ == "__main__":
    unittest.main()
