#!/usr/bin/env -S python3 -B
"""Draws the median times that bench.py measured, from results.json:

results.svg    every version, ranked for each load
languages.svg  the languages on one load
rattle.svg     Rattle alone, on every load
table.svg      all numbers
"""

import json
import math
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
RATTLE, C, RUST, JAVASCRIPT, PYTHON = "#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"
VERSIONS = {
    "rattle-default": ("Rattle, README build", RATTLE), "rattle": ("Rattle, --release", RATTLE),
    "c": ("C", C), "rust": ("Rust", RUST), "javascript": ("JavaScript", JAVASCRIPT),
    "python": ("Python", PYTHON), "c-hashed": ("C, hash table", C),
    "rust-hashed": ("Rust, hash table", RUST),
    "javascript-hashed": ("JavaScript, hash table", JAVASCRIPT),
    "python-hashed": ("Python, hash table", PYTHON),
}
SAME_ALGORITHM = [version for version in VERSIONS if not version.endswith("-hashed")]
# Within 3% or 0.05 ms is noise, and shares a rank.
TIE, TIE_MS = 1.03, 0.05

INK, SOFT, LINE, WASH = "#191919", "#666666", "#c2c2c2", "#fff4d6"
WIDTH, MARGIN, GAP, TOP = 1240, 32, 24, 124
PANEL_WIDTH, PANEL_HEIGHT, ROW = (WIDTH - 2 * MARGIN - GAP) / 2, 372, 28
BAR_LEFT, BAR_ROOM = 214, 290
SMALL, PALE, ONE_LOAD = 900, "#84b9f3", "40,000 files, swap 2"


def text(x, y, words, size=14, color=INK, weight=400, anchor="start"):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}" '
            f'text-anchor="{anchor}">{words}</text>')


def star(x, y, filled):
    points = "0,-7 2.1,-2.3 7,-2.1 3.1,1 4.5,6 0,3.1 -4.5,6 -3.1,1 -7,-2.1 -2.1,-2.3"
    return (f'<polygon points="{points}" transform="translate({x:.1f} {y:.1f})" '
            f'fill="{"#f2a600" if filled else "none"}" stroke="#9a6a00" stroke-width="1.2"/>')


def bar(x, y, width, color):
    round_by = min(4, width)
    return (f'<path d="M{x} {y}h{width - round_by:.1f}q{round_by:.1f} 0 {round_by:.1f} {round_by:.1f}'
            f'v{16 - 2 * round_by:.1f}q0 {round_by:.1f} -{round_by:.1f} {round_by:.1f}'
            f'h-{width - round_by:.1f}z" fill="{color}"/>')


def show(time):
    return f"{time:,.0f} ms" if time >= 100 else f"{time:.1f} ms" if time >= 2 else f"{time:.2f} ms"


def ties(time, best):
    return time <= max(best * TIE, best + TIE_MS)


def leaders(times, among):
    best = min(times[i] for i in among)
    return [i for i in among if ties(times[i], best)]


def panel(left, top, title, times):
    winners = leaders(times, times)
    same = leaders(times, SAME_ALGORITHM)
    names = lambda chosen: (VERSIONS[chosen[0]][0] if len(chosen) == 1 else
                            f"{len(chosen)}-way tie")
    parts = [text(left, top + 16, title, 17, weight=650),
             star(left + 7, top + 36, True),
             text(left + 20, top + 41, f"Winner: {names(winners)}", weight=600),
             star(left + 257, top + 36, False),
             text(left + 270, top + 41, f"Best with the same algorithm: {names(same)}", color=SOFT)]
    order = sorted(times, key=times.get)
    # A row shares the rank of the fastest one that it ties with.
    ranks, start = [], 0
    for place, i in enumerate(order):
        if not ties(times[i], times[order[start]]):
            start = place
        ranks.append(start + 1)
    rows = top + 56
    for place, i in enumerate(order):
        y, middle = rows + place * ROW, rows + place * ROW + 19
        name, color = VERSIONS[i]
        won = i in winners
        if won:
            parts.append(f'<rect x="{left}" y="{y + 1}" width="{PANEL_WIDTH}" height="{ROW - 2}" '
                         f'rx="4" fill="{WASH}"/>')
        if won or i in same:
            parts.append(star(left + 12, y + 14, won))
        rank = f"{ranks[place]}{'=' if ranks.count(ranks[place]) > 1 else ''}"
        parts.append(text(left + 26, middle, rank, weight=700))
        parts.append(text(left + 54, middle, name, weight=600 if won else 400))
        width = max(1.5, times[i] / max(times.values()) * BAR_ROOM)
        parts.append(bar(left + BAR_LEFT, y + 6, width, color))
        parts.append(text(left + BAR_LEFT + width + 8, middle, show(times[i]), 13,
                          weight=600 if won else 400))
    parts.append(f'<path d="M{left + BAR_LEFT - .5} {rows}v{ROW * len(times)}" stroke="{LINE}"/>')
    return parts


def draw_ranking(loads):
    height = TOP + 3 * PANEL_HEIGHT + 34
    parts = [
        text(MARGIN, 44, "On larger folders the hash table wins; with the same algorithm, "
                         "Rattle --release leads", 23, weight=700),
        text(MARGIN, 68, "Median time per run, shorter is better. Each panel has its own scale. "
                         "Times within 3% or 0.05 ms share a rank (=).", 14, SOFT),
    ]
    x = MARGIN
    for name, color in [("Rattle", RATTLE), ("C", C), ("Rust", RUST),
                        ("JavaScript", JAVASCRIPT), ("Python", PYTHON)]:
        parts += [f'<rect x="{x}" y="86" width="12" height="12" rx="2" fill="{color}"/>',
                  text(x + 18, 97, name)]
        x += 18 + 9 * len(name) + 24
    parts += [star(x + 7, 92, True), text(x + 20, 97, "Fastest overall"), star(x + 155, 92, False),
              text(x + 168, 97, "Fastest without a hash table (same algorithm)")]
    for number, (title, times) in enumerate(loads.items()):
        parts += panel(MARGIN + number % 2 * (PANEL_WIDTH + GAP), TOP + number // 2 * PANEL_HEIGHT,
                       title, times)
    parts.append(text(MARGIN, height - 18, "Ryzen 9 9950X. C calls the library's memcmp for each pair of names. "
                      "With an inline comparison it took 515 ms on 40,000 files and beat Rattle.", 13, SOFT))
    save("results", WIDTH, height, "Bulk renamer in five languages: median times, ranked for each load",
         parts)


def save(name, width, height, title, parts):
    start = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" '
             f'height="{height}" font-family="system-ui, -apple-system, \'Segoe UI\', sans-serif" '
             f'role="img">\n<title>{title}</title>\n'
             f'<rect width="{width}" height="{height}" fill="#ffffff"/>')
    (HERE / f"{name}.svg").write_text("\n".join([start, *parts, "</svg>\n"]), encoding="utf-8")


def draw_languages(loads):
    times = loads[ONE_LOAD]
    fastest = min(times[version] for version in SAME_ALGORITHM)
    parts = [text(MARGIN, 44, "Same algorithm: Rattle --release is ahead of C, Rust, JavaScript and Python",
                  22, weight=700),
             text(MARGIN, 68, "40,000 files, swap 2. Median time per run, shorter is better.", 14, SOFT)]
    y = 92
    groups = [("Same algorithm in every language", SAME_ALGORITHM),
              ("With a hash table instead (not built in Rattle)",
               [version for version in VERSIONS if version not in SAME_ALGORITHM])]
    for title, group in groups:
        parts.append(text(MARGIN, y + 18, title, 15, weight=650))
        y += 30
        top = y
        for version in sorted(group, key=times.get):
            name, color = VERSIONS[version]
            first = times[version] == min(times[other] for other in group)
            if first:
                parts.append(f'<rect x="{MARGIN - 8}" y="{y + 1}" width="{SMALL - 2 * MARGIN + 16}" '
                             f'height="{ROW}" rx="4" fill="{WASH}"/>')
                parts.append(star(MARGIN + 6, y + 15, True))
            weight = 600 if first else 400
            parts.append(text(MARGIN + 22, y + 20, name.removesuffix(", hash table"), weight=weight))
            width = max(1.5, times[version] / max(times.values()) * 560)
            parts.append(bar(MARGIN + 190, y + 7, width, color))
            parts.append(text(MARGIN + 198 + width, y + 20, show(times[version]), 13, weight=weight))
            y += ROW + 2
        parts.append(f'<path d="M{MARGIN + 189.5} {top}V{y}" stroke="{LINE}"/>')
        y += 14
    parts.append(text(MARGIN, y + 12, "C calls the library's memcmp for each pair of names. With an inline "
                      f"comparison it took 515 ms and beat Rattle's {fastest:.0f} ms.", 13, SOFT))
    save("languages", SMALL, y + 32, "Bulk renamer in five languages, 40,000 files", parts)


def draw_rattle(loads):
    left, right, top, step = 270, SMALL - 120, 140, 46
    place = lambda time: left + (math.log10(time) + 1) / 5 * (right - left)  # From 0.1 to 10,000 ms.
    bottom = top + step * len(loads)
    parts = [text(MARGIN, 44, "Rattle alone: instant up to 1,000 files, slow for very full folders", 22,
                  weight=700),
             text(MARGIN, 68, "Median time per run, on a logarithmic scale: each line is 10 times the one before. "
                  "Right: the gain from --release.", 14, SOFT)]
    for x, name, color in [(MARGIN + 6, "--release", RATTLE), (MARGIN + 116, "README build", PALE)]:
        parts += [f'<circle cx="{x}" cy="93" r="6" fill="{color}"/>', text(x + 13, 98, name)]
    for power in range(-1, 5):
        x = place(10 ** power)
        parts.append(f'<path d="M{x:.1f} {top - 8}V{bottom}" stroke="#e7e7e7"/>')
        parts.append(text(x, 124, f"{10 ** power:,g} ms", 12, SOFT, anchor="middle"))
    for row, (title, times) in enumerate(loads.items()):
        y = top + row * step + 18
        fast, slow = times["rattle"], times["rattle-default"]
        parts += [text(MARGIN, y + 5, title),
                  f'<path d="M{place(fast):.1f} {y}H{place(slow):.1f}" stroke="{LINE}" stroke-width="2"/>']
        for time, color, anchor, shift in [(slow, PALE, "start", 12), (fast, RATTLE, "end", -12)]:
            parts.append(f'<circle cx="{place(time):.1f}" cy="{y}" r="7" fill="{color}" '
                         'stroke="#ffffff" stroke-width="2"/>')
            parts.append(text(place(time) + shift, y + 5, show(time), 13, anchor=anchor))
        parts.append(text(right + 24, y + 5, "tie" if ties(slow, fast) else f"{slow / fast:.1f}× faster",
                          weight=600))
    save("rattle", SMALL, bottom + 24, "Bulk renamer in Rattle: median times for each load", parts)


def draw_table(loads):
    first, column, row = 236, 156, 32
    width = 2 * MARGIN + first + column * len(loads)
    parts = [text(MARGIN, 44, "All median times in milliseconds", 22, weight=700),
             star(MARGIN + 7, 63, True), text(MARGIN + 20, 68, "Fastest overall", 14, SOFT),
             star(MARGIN + 147, 63, False),
             text(MARGIN + 160, 68, "Fastest without a hash table. Times within 3% or 0.05 ms count as equal.",
                  14, SOFT)]
    for at, title in enumerate(loads):
        size, work = title.split(", ", 1)
        x = MARGIN + first + column * (at + 1) - 12
        parts += [text(x, 104, size, 14, weight=650, anchor="end"), text(x, 123, work, 13, SOFT, anchor="end")]
    y = 134
    for version, (name, color) in VERSIONS.items():
        if version in (SAME_ALGORITHM[0], "c-hashed"):
            parts.append(f'<path d="M{MARGIN} {y}H{width - MARGIN}" stroke="{LINE}"/>')
        parts += [f'<rect x="{MARGIN}" y="{y + 10}" width="12" height="12" rx="2" fill="{color}"/>',
                  text(MARGIN + 20, y + 21, name)]
        for at, times in enumerate(loads.values()):
            x = MARGIN + first + column * at
            won, best = version in leaders(times, times), version in leaders(times, SAME_ALGORITHM)
            if won:
                parts.append(f'<rect x="{x + 6}" y="{y + 3}" width="{column - 6}" height="{row - 6}" '
                             f'rx="4" fill="{WASH}"/>')
            if won or best:
                parts.append(star(x + 22, y + 16, won))
            parts.append(text(x + column - 12, y + 21, show(times[version]).removesuffix(" ms"),
                              weight=700 if won or best else 400, anchor="end"))
        y += row
    save("table", width, y + 20, "Bulk renamer in five languages: all median times", parts)


def main():
    loads = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
    draw_ranking(loads)
    draw_languages(loads)
    draw_rattle(loads)
    draw_table(loads)


if __name__ == "__main__":
    main()
