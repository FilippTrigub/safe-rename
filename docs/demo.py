#!/usr/bin/env -S python3 -B
"""Draws docs/demo.svg, the terminal at the top of the README. It takes no arguments.

It builds the tool and runs the commands below for real, in a fresh scratch folder in .cache/, so
the picture shows only what the tool prints. Run it again when that output changes.
"""

import os
import subprocess
import tempfile
from pathlib import Path
from textwrap import wrap
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
PHOTOS = {"1.jpg": "dog", "2.jpg": "cat", "3.jpg": "owl"}
COMMANDS = (
    "grep . photos/*",
    "renamer --apply photos 1.jpg 2.jpg 2.jpg 3.jpg 3.jpg 1.jpg",
    "grep . photos/*",
    "renamer --apply photos 1.jpg 3.jpg",
)
COLUMNS, CHAR, LINE, EDGE, BAR = 84, 8.43, 20, 20, 36
GREEN, RED, DIM, TEXT = "#7ee787", "#ff7b72", "#8b949e", "#e6edf3"
STYLE = """\
text { font: 14px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; white-space: pre }
.line { opacity: 0; animation: show .01s forwards }
@keyframes show { to { opacity: 1 } }
@media (prefers-reduced-motion: reduce) { .line { opacity: 1; animation: none } }"""


def run_commands():
    """Each command with the lines that it printed."""
    (ROOT / ".cache").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="demo.", dir=ROOT / ".cache") as scratch:
        tool = Path(scratch, "renamer")
        env = {"RATTLE_MEMORY": "4g", **os.environ}
        subprocess.run(["./rattle", "--build-only", "-o", tool.relative_to(ROOT), "renamer"],
                       cwd=ROOT, env=env, check=True)
        photos = Path(scratch, "photos")
        photos.mkdir()
        for name, animal in PHOTOS.items():
            (photos / name).write_text(animal + "\n")
        env = {"PATH": f"{scratch}:/usr/bin:/bin", "LC_ALL": "C"}
        return [(command, subprocess.run(["sh", "-c", command], cwd=scratch, env=env, text=True,
                                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                 .stdout.splitlines()) for command in COMMANDS]


def color_of(line):
    if line.startswith("Done"):
        return GREEN
    if line.startswith(("Refused", "Nothing")):
        return RED
    return DIM if line.startswith("Step") else TEXT


def rows_of(runs):
    """The rows as (seconds until it shows, color, text). An empty text is a gap."""
    rows, now = [], 0.0
    for at, (command, output) in enumerate(runs):
        # The first command shows at once with its output, so the picture never starts empty.
        typing, printing = (0.6, 0.1) if at else (0.0, 0.0)
        rows.append((now, TEXT, "$ " + command))
        now += typing
        for line in output:
            for part in wrap(line, COLUMNS, subsequent_indent="  ", drop_whitespace=False) or [""]:
                rows.append((now, color_of(line), part))
            now += printing
        rows.append((now, TEXT, ""))
        now += 0.8
    return rows[:-1]


def draw(rows):
    width, height = round(COLUMNS * CHAR + 2 * EDGE), BAR + len(rows) * LINE + EDGE
    dots = "".join(f'<circle cx="{20 + 18 * i}" cy="18" r="5.5" fill="{color}"/>'
                   for i, color in enumerate(("#ff5f57", "#febc2e", "#28c840")))
    lines = "\n".join(
        f'<text class="line" x="{EDGE}" y="{BAR + LINE * i + 15}" fill="{color}"'
        f' style="animation-delay:{start:.2f}s">{escape(text)}</text>'
        for i, (start, color, text) in enumerate(rows) if text)
    return f"""\
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" role="img" \
aria-label="renamer rotates the names of three files, then refuses to overwrite one">
<style>
{STYLE}
</style>
<rect width="{width}" height="{height}" rx="10" fill="#0d1117" stroke="#30363d"/>
{dots}
{lines}
</svg>
"""


if __name__ == "__main__":
    (ROOT / "docs/demo.svg").write_text(draw(rows_of(run_commands())))
