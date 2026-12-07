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


def render(board, width, theme):
    snake_color, dots = THEMES[theme]
    path, frames, eaten = play(board, width)

    def center(point):
        x, y = point
        return (x + START_LENGTH) * CELL + CELL // 2, y * CELL + CELL // 2

    frames = [frames[0]] + frames + [frames[-1]] * 20
    last_frame = len(frames) - 1
    duration = f"{last_frame * 0.055:.3f}"
    times = ";".join(f"{i / last_frame:.7f}" for i in range(len(frames)))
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

    route = "M " + " L ".join(f"{x} {y}" for x, y in map(center, path))
    route_length = (len(path) - 1) * CELL

    def dash(frame):
        tail, head = frame
        return f"0 {tail * CELL} {(head - tail) * CELL} {route_length}"

    dashes = ";".join(map(dash, frames))
    svg.append(
        f'<path d="{route}" fill="none" stroke="{snake_color}" stroke-width="9" '
        f'stroke-linejoin="round" stroke-dasharray="{dash(frames[0])}">'
        f'{animate("stroke-dasharray", dashes, times, duration)}</path>'
    )

    centers = [center(path[head]) for _, head in frames]
    x, y = centers[0]
    xs, ys = (";".join(str(point[axis]) for point in centers) for axis in (0, 1))
    svg.append(
        f'<circle cx="{x}" cy="{y}" r="6" fill="{snake_color}">'
        f'{animate("cx", xs, times, duration)}{animate("cy", ys, times, duration)}</circle>'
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
