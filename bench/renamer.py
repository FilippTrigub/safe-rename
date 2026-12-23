"""The renamer in Python: the same steps, output and renames as ../renamer/src.

With HASHED=1 in the environment it uses a dict. Otherwise it scans lists from the start, as the
proved planner does. For benchmarks only: it leaves out the long report if a step fails.
"""

import os
import sys

PREFIX = b"renamer-tmp-"
CANDIDATES = 8
RENAME_NOREPLACE = 1
ESCAPES = {9: "\\t", 13: "\\r", 10: "\\n", 39: "\\'", 34: '\\"', 92: "\\\\"}
ESCAPED = [ESCAPES.get(byte) or (chr(byte) if 32 <= byte < 127 else f"\\x{byte:02x}")
           for byte in range(256)]


class Scanned:
    """Finds the first position of a name in a list."""

    def __init__(self, names):
        self.names = names

    def find(self, name, start=0):
        try:
            return self.names.index(name, start)
        except ValueError:
            return None

    def find_other(self, name, but):
        at = self.find(name)
        return self.find(name, but + 1) if at == but else at


class Hashed:
    """The same with a dict of the first position, and one of the second."""

    def __init__(self, names):
        self.first, self.second = {}, {}
        for at, name in enumerate(names):
            if self.first.setdefault(name, at) != at:
                self.second.setdefault(name, at)

    def find(self, name):
        return self.first.get(name)

    def find_other(self, name, but):
        at = self.first.get(name)
        return self.second.get(name) if at == but else at


Index = Hashed if os.environ.get("HASHED") else Scanned


def is_valid(name):
    return 1 <= len(name) <= 255 and b"/" not in name and b"\0" not in name and name not in (b".", b"..")


def quoted(name):
    return '"' + "".join([ESCAPED[byte] for byte in name]) + '"'


def renaming(pair):
    return f"{quoted(pair[0])} -> {quoted(pair[1])}"


class Refused(Exception):
    pass


def plan(names, requests, candidates):
    def ask(at):
        return f"request {at + 1} ({renaming(requests[at])})"

    folder = Index(names)
    for i, name in enumerate(names):
        if not is_valid(name):
            raise Refused(f"the folder lists {quoted(name)}, which is not a valid name.")
        if folder.find(name) < i:
            raise Refused(f"the folder lists {quoted(name)} twice. Another program may be changing it. "
                          "Try again.")

    sources = Index([source for source, _ in requests])
    targets = Index([target for _, target in requests])
    for at, (source, target) in enumerate(requests):
        if not is_valid(source) or not is_valid(target):
            raise Refused(f"{ask(at)} has an invalid name. A name has 1 to 255 bytes and no slash, "
                          'and is not "." or "..".')
        if folder.find(source) is None:
            raise Refused(f"{ask(at)} renames a file that is not in the folder.")
        if (other := sources.find_other(source, at)) is not None:
            raise Refused(f"{ask(at)} and {ask(other)} rename the same file.")
        if (other := targets.find_other(target, at)) is not None:
            raise Refused(f"{ask(at)} and {ask(other)} ask for the same new name.")
        if (holder := folder.find(target)) is not None and sources.find(target) is None:
            raise Refused(f"{ask(at)} would overwrite {quoted(names[holder])}, which is in the folder "
                          "and is not being renamed.")

    temporary = next((name for name in candidates if is_valid(name) and folder.find(name) is None
                      and targets.find(name) is None), None)
    if temporary is None:
        raise Refused("none of the random temporary names is free. Try again.")

    blocked_by = [sources.find(target) for _, target in requests]
    done = [False] * len(requests)
    steps = []
    for start, (source, target) in enumerate(requests):
        if done[start] or source == target:
            continue
        path, closed = [start], False
        while (blocker := blocked_by[path[-1]]) is not None and not done[blocker]:
            if blocker == start:
                closed = True
                break
            path.append(blocker)
        if closed:
            steps.append((source, temporary))
        steps.extend(requests[at] for at in reversed(path[closed:]))
        if closed:
            steps.append((temporary, target))
        for at in path:
            done[at] = True
    return steps


def write(descriptor, text):
    data = text.encode()
    while data:
        data = data[os.write(descriptor, data):]


def main():
    arguments = [os.fsencode(argument) for argument in sys.argv[1:]]
    apply = arguments[:1] == [b"--apply"]
    path, *rest = arguments[apply:] or [None]
    if not rest or len(rest) % 2:
        write(2, "Usage: renamer [--apply] FOLDER FROM TO [FROM TO]...\n")
        return 2
    requests = list(zip(rest[::2], rest[1::2]))
    folder = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    names = os.listdir(path)
    candidates = [PREFIX + os.urandom(8).hex().encode() for _ in range(CANDIDATES)]

    leftovers = "".join([f"  {quoted(name)}\n" for name in names if name.startswith(PREFIX)])
    if leftovers:
        write(2, "Note: an earlier run that was interrupted may have left these temporary names:\n"
              + leftovers)
    try:
        steps = plan(names, requests, candidates)
    except Refused as why:
        write(2, f"Refused: {why}\nNothing has been renamed.\n")
        return 1

    count = len(steps)
    lines = ["Nothing to do: every file already has the requested name.\n" if not count else
             "Plan with 1 step:\n" if count == 1 else f"Plan with {count} steps:\n"]
    lines += [f"{number}. {renaming(step)}\n" for number, step in enumerate(steps, 1)]
    if not apply:
        lines.append("Dry run: nothing has been renamed.\n")
    write(1, "".join(lines))
    if not apply or not count:
        return 0

    import ctypes  # Python has no function of its own for a rename that never overwrites.
    renameat2 = ctypes.CDLL(None).renameat2
    for number, step in enumerate(steps, 1):
        write(1, f"Step {number} of {count}: {renaming(step)}\n")
        if renameat2(folder, step[0], folder, step[1], RENAME_NOREPLACE):
            write(2, f"Error: step {number} failed\n")
            return 2 if number == 1 else 3
    write(1, "Done: 1 rename.\n" if count == 1 else f"Done: {count} renames.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
