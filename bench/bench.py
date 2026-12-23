#!/usr/bin/env -S python3 -B
"""Times every version in versions.py, and prints Markdown tables. Takes a few minutes, most of it
for the slowest versions on 40,000 files.

The versions take turns, so that other load on the computer hits them alike.
Each figure is the median. The output goes to /dev/null. --apply runs only in fresh folders in
.cache/, one for each version, and rotates names, so the next run finds the same names again.
"""

import json
import multiprocessing
import os
import random
import statistics
import subprocess
import tempfile

from versions import BUILT, HERE, VERSIONS

NAMES = list(VERSIONS)
# Two each, because Node also works on a second thread.
CORES, OTHER_CORES = {4, 5}, {12, 13}
# Title, files, renames, --apply, rounds.
LOADS = [
    ("10 files, swap 2", 10, 2, False, 100),
    ("1,000 files, swap 2", 1000, 2, False, 60),
    ("10,000 files, swap 2", 10000, 2, False, 15),
    ("40,000 files, swap 2", 40000, 2, False, 5),
    ("5,000 files, rename all", 5000, 5000, False, 15),
    ("5,000 files, rename all, --apply", 5000, 5000, True, 9),
]


def rotation(files, count):
    """Requests that pass `count` names on in one cycle, in a random order."""
    chosen = random.Random(1).sample(files, count)
    requests = list(zip(chosen, chosen[1:] + chosen[:1]))
    random.Random(2).shuffle(requests)
    return [name for request in requests for name in request]


def measure(version, arguments):
    command, env = VERSIONS[version]
    run = subprocess.run([BUILT / "measure", *command, *arguments], check=True,
                         capture_output=True, text=True, env=env)
    return [float(number) for number in run.stderr.split()]


def time_load(title, size, count, apply, rounds, cores):
    """The figures of every run, by version."""
    os.sched_setaffinity(0, cores)
    files = [f"IMG_{number:06}.jpg" for number in range(size)]
    requests = rotation(files, count)
    results = {version: [] for version in NAMES}
    with tempfile.TemporaryDirectory(dir=BUILT) as scratch:
        folders = {}
        for version in NAMES if apply else ["shared"]:
            folders[version] = os.path.join(scratch, version)
            os.mkdir(folders[version])
            for name in files:
                open(os.path.join(folders[version], name), "wb").close()
        for number in range(rounds + 1):
            for version in NAMES[number % len(NAMES):] + NAMES[:number % len(NAMES)]:
                folder = folders[version if apply else "shared"]
                result = measure(version, (["--apply"] if apply else []) + [folder, *requests])
                if number > 0:  # The first round warms the caches.
                    results[version].append(result)
    return title, results


def show(title, results):
    print(f"\n### {title} ({len(results[NAMES[0]])} rounds)\n")
    print("| Version | Time, ms | Fastest | Slowest | In the program | In Linux | Memory, MB |")
    print("|---|---|---|---|---|---|---|")
    for version, runs in results.items():
        time, program, linux, memory = map(list, zip(*runs))
        middle = lambda numbers: statistics.median(numbers) / 1000
        print(f"| {version} | {middle(time):.2f} | {min(time) / 1000:.2f} | "
              f"{max(time) / 1000:.2f} | {middle(program):.2f} | {middle(linux):.2f} | "
              f"{middle(memory):.1f} |", flush=True)


def main():
    # The slowest load runs beside the others, on cores that don't share a cache with theirs.
    with multiprocessing.Pool(1) as one, multiprocessing.Pool(1) as other:
        jobs = [(other if load[1] == 40000 else one).apply_async(
                    time_load, (*load, OTHER_CORES if load[1] == 40000 else CORES)) for load in LOADS]
        measured = [job.get() for job in jobs]
    for title, results in measured:
        show(title, results)
    # chart.py draws this file.
    medians = {title: {version: statistics.median(run[0] for run in runs) / 1000
                       for version, runs in results.items()} for title, results in measured}
    (HERE / "results.json").write_text(json.dumps(medians, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
