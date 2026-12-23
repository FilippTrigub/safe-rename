#!/usr/bin/env -S python3 -B
"""Checks that every version in versions.py gives the same answer, on random batches.

Exit code, output and errors have to be the same bytes, apart from the random digits of a temporary
name. With --apply, the files also have to end up in the same places. Runs only in fresh folders in
.cache/.
"""

import collections
import multiprocessing
import os
import random
import re
import subprocess
import tempfile

from versions import BUILT, VERSIONS

WORKERS = 8
BATCHES = 1500
NAMES = [b"a", b"b", b"c", b"d", b"e", b"f", b"g h", b"\xff\n", b"\"'\\\t\r", b"x" * 255, "ü".encode(),
         b"renamer-tmp-0123456789abcdef"]
BAD = [b"", b".", b"..", b"x/y", b"y" * 256]


def batch(chance):
    """A folder, and requests that are often fine and sometimes break one of the rules."""
    files = chance.sample(NAMES, chance.randint(1, len(NAMES)))
    sources = chance.sample(files, chance.randint(1, len(files)))
    pool = sources if chance.random() < 0.5 else sources + [n for n in NAMES if n not in files]
    targets = chance.sample(pool, len(sources))
    if chance.random() < 0.4:
        side = chance.choice([sources, targets])
        side[chance.randrange(len(side))] = chance.choice(BAD + NAMES)
    return files, [name for pair in zip(sources, targets) for name in pair]


def answer(version, files, names, apply):
    with tempfile.TemporaryDirectory(dir=BUILT) as folder:
        for name in files:
            with open(os.path.join(os.fsencode(folder), name), "wb") as file:
                file.write(name)
        command, env = VERSIONS[version]
        run = subprocess.run([*command, *(["--apply"] if apply else []), folder, *names],
                             capture_output=True, check=False, env=env)
        after = {name: open(os.path.join(os.fsencode(folder), name), "rb").read()
                 for name in os.listdir(os.fsencode(folder))}
    hide = lambda text: re.sub(rb"renamer-tmp-(?!0123456789abcdef)[0-9a-f]{16}", b"TEMPORARY", text)
    return run.returncode, hide(run.stdout), hide(run.stderr), after


def compare(job):
    """What kind of answer all versions gave. Raises an error if they differ."""
    files, names, apply = job
    first, *others = VERSIONS
    expected = answer(first, files, names, apply)
    for version in others:
        got = answer(version, files, names, apply)
        if got != expected:
            raise ValueError(f"{version} differs on {files} {names}:\n{got}\n{expected}")
    code, output, errors, _ = expected
    refusal = re.search(rb"invalid name|not in the folder|rename the same file|same new name|"
                        rb"would overwrite", errors)
    return (code, refusal[0].decode() if refusal else "temporary" if b"TEMPORARY" in output
            else "nothing to do" if b"Nothing to do" in output else "plan")


def main():
    chance = random.Random(20261222)
    jobs = [(*batch(chance), number % 2 == 0) for number in range(BATCHES)]
    with multiprocessing.Pool(WORKERS) as pool:
        kinds = collections.Counter(pool.imap_unordered(compare, jobs, chunksize=10))
    print(f"{BATCHES} batches, {len(VERSIONS)} versions, all the same")
    for kind, count in sorted(kinds.items()):
        print(f"  exit {kind[0]}, {kind[1]}: {count}")


if __name__ == "__main__":
    main()
