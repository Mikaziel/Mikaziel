"""Render animated GIFs from the public GitHub contribution calendar."""

import argparse
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

from PIL import Image, ImageColor, ImageDraw

CELL = 16
HEIGHT = 7
START_LENGTH = 3
FRAME_MS = 60
BODY, OUTLINE = 6, 7
THEMES = {
    "light": ("#312E81", "#C084FC", ("#E6EDF3", "#E9D5FF", "#C084FC", "#7C3AED", "#312E81")),
    "dark": ("#C084FC", "#7C3AED", ("#161B22", "#312E81", "#5B21B6", "#7C3AED", "#A855F7")),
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


def center(point):
    x, y = point
    return (x + START_LENGTH) * CELL + CELL // 2, y * CELL + CELL // 2


def bounds(point, radius):
    x, y = point
    return x - radius, y - radius, x + radius, y + radius


def snake_frame(background, route, tail, head):
    frame = background.copy()
    drawing = ImageDraw.Draw(frame)
    body = route[tail:head + 1]
    for color, width in ((OUTLINE, 11), (BODY, 9)):
        drawing.line(body, fill=color, width=width, joint="curve")
        drawing.ellipse(bounds(body[0], width // 2), fill=color)
        drawing.ellipse(bounds(body[-1], width // 2 + 2), fill=color)
    return frame


def render_frames(board, width, theme):
    snake, outline, dots = THEMES[theme]
    palette = [*dots, snake, outline]
    background = Image.new("P", ((width + START_LENGTH) * CELL, HEIGHT * CELL))
    background.putpalette([0, 0, 0] + [channel for color in palette for channel in ImageColor.getrgb(color)])
    drawing = ImageDraw.Draw(background)
    for point, level in board.items():
        drawing.rounded_rectangle(bounds(center(point), 4), radius=2, fill=level + 1)

    path, steps, eaten = play(board, width)
    route = list(map(center, path))
    for frame, (tail, head) in enumerate(steps):
        if eaten.get(path[head]) == frame:
            drawing.rectangle(bounds(route[head], 4), fill=0)
        yield snake_frame(background, route, tail, head)


def save_gif(board, width, theme, output):
    frames = list(render_frames(board, width, theme))
    if len(frames) == 1:
        frames[0].save(output, transparency=0)
        return
    durations = [120] + [FRAME_MS] * (len(frames) - 2) + [1100]
    frames[0].save(
        output, save_all=True, append_images=frames[1:], duration=durations,
        loop=0, transparency=0, background=0, disposal=2,
    )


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
        save_gif(board, width, theme, args.output / f"snake-{theme}.gif")


if __name__ == "__main__":
    main()
