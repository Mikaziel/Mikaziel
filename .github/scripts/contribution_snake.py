"""Render animated GIFs from the public GitHub contribution calendar."""

import argparse
from collections import deque
from datetime import date, timedelta
from html.parser import HTMLParser
from itertools import islice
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
    if not days:
        raise ValueError("GitHub returned no contribution dates")

    first, last = min(days), max(days)
    day_count = (last - first).days + 1
    # A year can include padding from the weeks at either end of the grid.
    if not 365 <= day_count <= 366 + 2 * (HEIGHT - 1) or len(days) != day_count:
        raise ValueError(
            f"Expected a contiguous year of contributions, got {len(days)} dates "
            f"from {first} through {last} ({day_count}-day span)"
        )

    sunday = first - timedelta(days=(first.weekday() + 1) % HEIGHT)
    last_offset = (last - sunday).days
    board = {}
    for day, level in days.items():
        offset = (day - sunday).days
        board[divmod(offset, HEIGHT)] = level
    return board, last_offset // HEIGHT + 1


def shortest_paths(start, targets, occupied, width, can_advance=None):
    """Yield routes to reachable targets in order of distance."""
    frontier = deque([start])
    parents = {start: None}
    remaining = set(targets)
    while frontier and remaining:
        point = frontier.popleft()
        if point in remaining:
            remaining.remove(point)
            route = []
            cursor = point
            while cursor != start:
                route.append(cursor)
                cursor = parents[cursor]
            yield route[::-1]
            continue
        x, y = point
        for neighbor in ((x + 1, y), (x, y + 1), (x - 1, y), (x, y - 1)):
            nx, ny = neighbor
            if (-START_LENGTH <= nx < width and 0 <= ny < HEIGHT
                    and neighbor not in occupied and neighbor not in parents
                    and (can_advance is None or can_advance(point, neighbor))):
                parents[neighbor] = point
                frontier.append(neighbor)


def direct_route(start, food, width):
    """Take the shortest route to a dot that leaves space to move again."""
    body = list(start)
    pending = set(food)
    seen = set()
    while pending:
        head, tail = body[-1], body[0]
        occupied = set(body[1:])
        for route in shortest_paths(head, pending, occupied, width):
            # The body advances along every cell except the meal at the end.
            # Search must stop at that meal, so it never grows twice per route.
            next_body = (body + route)[-len(body) - 1:]
            escapes = shortest_paths(route[-1], {next_body[0]}, set(next_body[1:]), width)
            if len(pending) == 1 or next(escapes, None):
                break
        else:
            state = tuple(body)
            if state in seen:
                return
            seen.add(state)
            route_to_tail = next(shortest_paths(head, {tail}, occupied, width), None)
            if not route_to_tail:
                return
            step = route_to_tail[0]
            if step in pending:
                pending.remove(step)
                body = body + [step]
                seen.clear()
            else:
                body = body[1:] + [step]
            yield step
            continue

        pending.remove(route[-1])
        body = next_body
        seen.clear()
        yield from route


def ordered_route(start, food, width):
    """Use shortcuts along a fixed safe order when the nearest-dot plan stalls."""
    order = [start]
    for x in range(width):
        rows = range(HEIGHT) if x % 2 == 0 else range(HEIGHT - 1, -1, -1)
        order.extend((x, y) for y in rows)
    rank = {point: i for i, point in enumerate(order)}
    head = start
    for target in sorted(food, key=rank.__getitem__):
        limit = rank[target]

        def can_advance(point, neighbor):
            return rank[point] < rank.get(neighbor, -1) <= limit

        yield from next(shortest_paths(head, {target}, (), width, can_advance))
        head = target


def play(board, width):
    start = [(x, 0) for x in range(-START_LENGTH, 0)]
    food = {point for point, level in board.items() if level}
    # Bound the search and GIF size to a single calendar traversal.
    route = list(islice(direct_route(start, food, width), width * HEIGHT))
    if food.difference(route):
        route = list(ordered_route(start[-1], food, width))
    path = start + route
    tail = 0
    eaten = {}
    frames = [(tail, START_LENGTH - 1)]
    for head, point in enumerate(route, START_LENGTH):
        if point in food:
            food.remove(point)
            eaten[point] = len(frames)
        else:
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
