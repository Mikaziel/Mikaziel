"""Render an animated snake from the public GitHub contribution calendar."""

import argparse
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

CELL = 16
HEIGHT = 7
START_LENGTH = 3
THEMES = {
    "light": ("#312E81", ("#E6EDF3", "#E9D5FF", "#C084FC", "#7C3AED", "#312E81")),
    "dark": ("#C084FC", ("#161B22", "#312E81", "#5B21B6", "#7C3AED", "#A855F7")),
}


class Calendar(HTMLParser):
    def __init__(self):
        super().__init__()
        self.days = {}

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if tag == "td" and "data-date" in attrs and "data-level" in attrs:
            day = date.fromisoformat(attrs["data-date"])
            level = int(attrs["data-level"])
            if not 0 <= level <= 4:
                raise ValueError(f"Unexpected contribution level: {level}")
            self.days[day] = level


def board_from_html(html):
    calendar = Calendar()
    calendar.feed(html)
    days = calendar.days
    if not days or (max(days) - min(days)).days not in (364, 365, 366):
        raise ValueError("GitHub did not return a full contribution calendar")

    first = min(days)
    sunday = first - timedelta(days=(first.weekday() + 1) % HEIGHT)
    last = (max(days) - sunday).days
    board = {}
    for day, level in days.items():
        offset = (day - sunday).days
        board[divmod(offset, HEIGHT)] = level
    return board, last // HEIGHT + 1


def play(board, width):
    """Walk adjacent cells without revisiting them. Hold the tail when eating."""
    path = [(x, 0) for x in range(-START_LENGTH, 0)]
    for y in range(HEIGHT):
        columns = range(width) if y % 2 == 0 else range(width - 1, -1, -1)
        path.extend((x, y) for x in columns)

    tail = 0
    eaten = {}
    frames = []
    for head, point in enumerate(path[START_LENGTH - 1:], START_LENGTH - 1):
        if board.get(point, 0):
            eaten[point] = len(frames)
        elif frames:
            tail += 1
        frames.append((tail, head))
    return path, frames, eaten


def animate(attribute, values, times, duration, mode="linear"):
    return (f'<animate attributeName="{attribute}" calcMode="{mode}" '
            f'values="{values}" keyTimes="{times}" dur="{duration}s" repeatCount="indefinite"/>')


def keyframes(attribute, values, duration, mode="linear"):
    last = len(values) - 1
    if mode == "discrete":
        changes = [i for i in range(1, last) if values[i] != values[i - 1]]
    else:
        changes = [
            i for i in range(1, last)
            if values[i] - values[i - 1] != values[i + 1] - values[i]
        ]
    if not changes and values[0] == values[-1]:
        return ""
    indices = [0, *changes, last]
    times = ";".join(f"{i / last:.7f}" for i in indices)
    return animate(attribute, ";".join(str(values[i]) for i in indices), times, duration, mode)


def body_elements(centers, frames, color, duration):
    """Draw only the occupied portion of each straight run."""
    steps = [(x2 - x1, y2 - y1) for (x1, y1), (x2, y2) in zip(centers, centers[1:])]
    corners = [i for i in range(1, len(steps)) if steps[i - 1] != steps[i]]
    breaks = [0, *corners, len(centers) - 1]
    elements = [f'<g class="snake-body" stroke="{color}" stroke-width="9">']
    for start, end in zip(breaks, breaks[1:]):
        x, y = centers[start]
        angle = {(CELL, 0): 0, (-CELL, 0): 180, (0, CELL): 90}[steps[start]]
        left, right = (
            [max(0, min(frame[endpoint], end) - start) * CELL for frame in frames]
            for endpoint in (0, 1)
        )
        elements.append(
            f'<line x1="{left[0]}" x2="{right[0]}" y1="0" y2="0" '
            f'transform="translate({x} {y}) rotate({angle})">'
            f'{keyframes("x1", left, duration)}{keyframes("x2", right, duration)}</line>'
        )
    for corner in corners:
        x, y = centers[corner]
        visible = [int(tail < corner <= head) for tail, head in frames]
        elements.append(
            f'<circle cx="{x}" cy="{y}" r="4.5" fill="{color}" stroke="none" opacity="{visible[0]}">'
            f'{keyframes("opacity", visible, duration, "discrete")}</circle>'
        )
    elements.append('</g>')
    return elements


def render(board, width, theme):
    snake_color, dots = THEMES[theme]
    path, frames, eaten = play(board, width)

    def center(point):
        x, y = point
        return (x + START_LENGTH) * CELL + CELL // 2, y * CELL + CELL // 2

    frames = [frames[0]] + frames + [frames[-1]] * 20
    last_frame = len(frames) - 1
    duration = f"{last_frame * 0.055:.3f}"
    view_width = (width + START_LENGTH) * CELL
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{view_width}" height="{HEIGHT * CELL}" '
        f'viewBox="0 0 {view_width} {HEIGHT * CELL}" role="img" aria-labelledby="title">',
        '<title id="title">GitHub contribution snake growing with each contribution day it eats</title>',
    ]
    for point, level in sorted(board.items()):
        x, y = center(point)
        fade = ""
        if point in eaten:
            time = (eaten[point] + 1) / last_frame
            fade = animate("opacity", "1;0;0", f"0;{time:.7f};1", duration, "discrete")
        svg.append(f'<rect x="{x - 5}" y="{y - 5}" width="10" height="10" rx="2" fill="{dots[level]}">{fade}</rect>')

    centers = list(map(center, path))
    svg.extend(body_elements(centers, frames, snake_color, duration))
    xs, ys = zip(*(centers[head] for _, head in frames))
    svg.append(
        f'<circle class="snake-head" cx="{xs[0]}" cy="{ys[0]}" r="6" fill="{snake_color}">'
        f'{keyframes("cx", xs, duration)}{keyframes("cy", ys, duration)}</circle>'
    )
    svg.append('</svg>')
    return "\n".join(svg) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("user")
    parser.add_argument("output", type=Path)
    parser.add_argument("--calendar", type=Path, help="Use a saved contribution page")
    args = parser.parse_args()
    if args.calendar:
        html = args.calendar.read_text(encoding="utf-8")
    else:
        username = quote(args.user, safe="")
        request = Request(f"https://github.com/users/{username}/contributions",
                          headers={"User-Agent": "github-profile-snake"})
        with urlopen(request, timeout=30) as response:
            html = response.read().decode("utf-8")
    board, width = board_from_html(html)
    args.output.mkdir(parents=True, exist_ok=True)
    for theme in THEMES:
        (args.output / f"snake-{theme}.svg").write_text(render(board, width, theme), encoding="utf-8")


if __name__ == "__main__":
    main()
