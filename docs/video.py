#!/usr/bin/env -S python3 -B
"""Makes docs/video.gif and docs/video.mp4, which show files moving while the tool runs.

It needs rsvg-convert, ffmpeg, Pillow, and the fonts Noto Sans Mono and Noto Color Emoji. Like demo.py, it
builds the tool and runs every command for real, in a fresh scratch folder in .cache/. The video shows
what the commands print, and moves the files as they say. It checks the end of each scene against
the real folder. Run it again when the tool's output changes.
"""

import base64
import io
import os
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from textwrap import wrap
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
PHOTOS = {"1.jpg": "🐶", "2.jpg": "🐱", "3.jpg": "🦉"}
EMOJI_FONT = "/usr/share/fonts/noto/NotoColorEmoji.ttf"
TEMPORARY = "temporary name"
# Title, command, what to say at the end, and its color.
GREEN, RED, DIM, TEXT = "#7ee787", "#ff7b72", "#8b949e", "#e6edf3"
SCENES = (
    ("mv overwrites without asking", "mv photos/1.jpg photos/2.jpg", "The cat is gone.", RED),
    ("renamer finds a safe order for the whole batch",
     "renamer --apply photos 1.jpg 2.jpg 2.jpg 3.jpg 3.jpg 1.jpg",
     "Every file has its new name, and none is lost.", GREEN),
    ("If a file would be lost, renamer refuses", "renamer --apply photos 1.jpg 3.jpg",
     "Nothing has changed.", GREEN),
)
FPS, WIDTH, HEIGHT, WORKERS = 20, 960, 640, 6
COLUMNS, LINE, TERMINAL = 90, 23, 296
TYPING, MOVE, PAUSE, READ = 1.4, 0.7, 0.35, 2.6  # Seconds.
SLOTS = {"1.jpg": 150, "2.jpg": 370, "3.jpg": 590, TEMPORARY: 810}


def files_in(photos):
    return {path.name: path.read_text() for path in photos.iterdir()}


def run_scenes():
    """For each scene, the lines that the command printed and the files afterwards."""
    (ROOT / ".cache").mkdir(exist_ok=True)
    results = []
    with tempfile.TemporaryDirectory(prefix="video.", dir=ROOT / ".cache") as scratch:
        tool = Path(scratch, "renamer")
        subprocess.run(["./rattle", "--build-only", "-o", tool.relative_to(ROOT), "renamer"],
                       cwd=ROOT, env={"RATTLE_MEMORY": "4g", **os.environ}, check=True)
        env = {"PATH": f"{scratch}:/usr/bin:/bin", "LC_ALL": "C"}
        for number, (_, command, _, _) in enumerate(SCENES):
            folder = Path(scratch, str(number))
            photos = folder / "photos"
            photos.mkdir(parents=True)
            for name, picture in PHOTOS.items():
                (photos / name).write_text(picture)
            output = subprocess.run(["sh", "-c", command], cwd=folder, env=env, text=True,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout
            results.append((output.splitlines(), files_in(photos)))
    return results


def moves_in(command, output):
    """The renames of a scene, each with the number of the line that announces it."""
    if command.startswith("mv "):
        return [(-1, *(Path(name).name for name in command.split()[1:]))]
    steps = [(at, re.match(r'Step \d+ of \d+: "(.*)" -> "(.*)"$', line))
             for at, line in enumerate(output)]
    place = lambda name: TEMPORARY if name.startswith("renamer-tmp-") else name
    return [(at, place(step[1]), place(step[2])) for at, step in steps if step]


def timeline(command, output, files):
    """When each line shows, when each rename starts and what it moves, and when the scene ends."""
    moves = {at: move for at, *move in moves_in(command, output)}
    now, lines, motions = 0.6 + TYPING + PAUSE, [], []
    state = dict(PHOTOS)
    for at in range(-1, len(output)):
        if at >= 0:
            lines.append((now, output[at]))
            now += 0.08
        if at in moves:
            source, target = moves[at]
            motions.append((now, state[source], source, target, state.get(target)))
            state[target] = state.pop(source)
            now += MOVE + PAUSE
        elif at >= 0 and output[at].startswith("Plan"):
            now += 0.3
        elif at + 1 in moves:
            now += 1.0  # Time to read the plan.
    if state != files:
        raise ValueError(f"the video would show {state}, but the folder has {files}")
    return lines, motions, now


def text(x, y, words, size, color, anchor="middle", family="sans-serif", weight=400, opacity=1.0):
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{anchor}" '
            f'font-family="{family}" font-weight="{weight}" opacity="{opacity:.3f}" '
            f'xml:space="preserve">{escape(words)}</text>')


def image_of(emoji):
    """The emoji in color, for an SVG. rsvg-convert would draw the letter itself in black."""
    image = Image.new("RGBA", (136, 128))
    font = ImageFont.truetype(EMOJI_FONT, 109)  # The only size that this font has.
    ImageDraw.Draw(image).text((0, 0), emoji, font=font, embedded_color=True)
    image = image.crop(image.getbbox())
    data = io.BytesIO()
    image.save(data, "PNG")
    return "data:image/png;base64," + base64.b64encode(data.getvalue()).decode()


IMAGES = {picture: image_of(picture) for picture in PHOTOS.values()}


def card(x, y, picture, opacity=1.0):
    return (f'<g opacity="{opacity:.3f}"><rect x="{x - 52:.1f}" y="{y - 52:.1f}" width="104" height="104" '
            f'rx="12" fill="#f6f8fa"/>'
            f'<image x="{x - 38:.1f}" y="{y - 38:.1f}" width="76" height="76" href="{IMAGES[picture]}"/></g>')


def smooth(part):
    part = min(1.0, max(0.0, part))
    return part * part * (3 - 2 * part)


def folder_at(time, motions):
    """The places with their names, and each picture where it is at this time."""
    parts, center, places = [], 152, {picture: name for name, picture in PHOTOS.items()}
    lost, moving = {}, None
    for start, picture, source, target, victim in motions:
        part = (time - start) / MOVE
        if part <= 0:
            break
        if victim:
            lost[victim] = (target, 1 - smooth((part - 0.6) / 0.4))
            places.pop(victim)
        places[picture] = target
        if part < 1:
            moving = (picture, source, target, smooth(part))
    for name, x in SLOTS.items():
        used = name != TEMPORARY or TEMPORARY in places.values() or (moving and TEMPORARY in moving)
        parts.append(f'<rect x="{x - 62}" y="{center - 62}" width="124" height="124" rx="16" fill="none" '
                     f'stroke="{"#6e7681" if used else "#30363d"}" stroke-width="2" '
                     f'stroke-dasharray="{"6 6" if name == TEMPORARY else "none"}"/>')
        parts.append(text(x, center + 90, name, 18, TEXT if used else "#6e7681",
                          family="Noto Sans Mono"))
    for picture, (name, opacity) in lost.items():
        parts.append(card(SLOTS[name], center, picture, opacity))
    for picture, name in sorted(places.items(), key=lambda item: moving is not None and item[0] == moving[0]):
        x, y = SLOTS[name], center
        if moving and moving[0] == picture:
            _, source, target, part = moving
            x = SLOTS[source] + (SLOTS[target] - SLOTS[source]) * part
            y = center - 28 * 4 * part * (1 - part)
        parts.append(card(x, y, picture))
    return parts


def color_of(line):
    if line.startswith("Done"):
        return GREEN
    if line.startswith(("Refused", "Nothing")):
        return RED
    return DIM if line.startswith("Step") else TEXT


def frame(time, scene, lines, motions, end):
    title, command, verdict, color = scene
    typed = command[:round(len(command) * min(1.0, max(0.0, (time - 0.6) / TYPING)))]
    rows = [("$ " + typed + ("█" if time < 0.6 + TYPING else ""), TEXT)]
    for start, line in lines:
        if time >= start:
            rows += [(part, color_of(line)) for part in
                     wrap(line, COLUMNS, subsequent_indent="  ", drop_whitespace=False) or [""]]
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}">',
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="#0d1117"/>',
        text(WIDTH / 2, 48, title, 27, TEXT, weight=700),
        *folder_at(time, motions),
        f'<rect x="24" y="{TERMINAL - 22}" width="{WIDTH - 48}" height="{HEIGHT - TERMINAL - 26}" rx="10" '
        f'fill="#161b22" stroke="#30363d"/>',
    ]
    parts += [text(42, TERMINAL + 8 + LINE * at, row, 16, ink, "start", "Noto Sans Mono")
              for at, (row, ink) in enumerate(rows)]
    if time >= end:
        parts.append(text(WIDTH / 2, HEIGHT - 16, verdict, 21, color, weight=700,
                          opacity=smooth((time - end) / 0.3)))
    return "\n".join([*parts, "</svg>"])


def frames():
    for scene, (output, files) in zip(SCENES, run_scenes()):
        lines, motions, end = timeline(scene[1], output, files)
        for number in range(round((end + READ) * FPS)):
            yield frame(number / FPS, scene, lines, motions, end)


def main():
    with tempfile.TemporaryDirectory(prefix="video.", dir=ROOT / ".cache") as scratch:
        def draw(job):
            number, picture = job
            subprocess.run(["rsvg-convert", "-o", f"{scratch}/{number:04}.png"], input=picture.encode(),
                           check=True)
        with ThreadPoolExecutor(WORKERS) as pool:
            count = len(list(pool.map(draw, enumerate(frames()))))
        make = ["ffmpeg", "-y", "-loglevel", "error", "-threads", "4", "-framerate", str(FPS),
                "-i", f"{scratch}/%04d.png"]
        subprocess.run([*make, "-c:v", "libx264", "-crf", "20", "-preset", "slow", "-pix_fmt", "yuv420p",
                        "-movflags", "+faststart", ROOT / "docs/video.mp4"], check=True)
        subprocess.run([*make, "-filter_complex", "split[a][b];[a]palettegen=stats_mode=diff[p];"
                        "[b][p]paletteuse=dither=none:diff_mode=rectangle", ROOT / "docs/video.gif"],
                       check=True)
    print(f"{count} frames, {count / FPS:.1f} seconds")


if __name__ == "__main__":
    main()
