#!/usr/bin/env python3
#
# gen_badge.py
#
# BX Minimal Sigil Badge Generator
#
# Creates a compact 13x13 badge with lots of whitespace
# and a unique symmetrical sigil derived from:
#
#   Badge Name
#   Phrase
#
# Designed for:
#   Termux
#   BitchX-style projects
#   ANSI terminals
#

import hashlib

SIZE = 13
CENTER = SIZE // 2

CORES = ["⌬", "◎", "◈", "◉"]

NODES = [
    "◢", "◣", "◤", "◥",
    "◎", "◈", "◉"
]

CONNECTORS = [
    "═", "║",
    "╱", "╲",
    "─", "│"
]


def digest(name, phrase):
    return hashlib.sha256(
        f"{name}|{phrase}".encode()
    ).digest()


def blank_grid():
    return [
        [" " for _ in range(SIZE)]
        for _ in range(SIZE)
    ]


def place(grid, x, y, char):
    if 0 <= x < SIZE and 0 <= y < SIZE:
        grid[y][x] = char


def draw_cross(grid, core):

    place(grid, CENTER, CENTER, core)

    place(grid, CENTER, CENTER - 2, "◎")
    place(grid, CENTER, CENTER + 2, "◎")

    place(grid, CENTER - 2, CENTER, "◎")
    place(grid, CENTER + 2, CENTER, "◎")

    place(grid, CENTER, CENTER - 1, "║")
    place(grid, CENTER, CENTER + 1, "║")

    place(grid, CENTER - 1, CENTER, "═")
    place(grid, CENTER + 1, CENTER, "═")


def draw_diamond(grid, core):

    place(grid, CENTER, CENTER, core)

    place(grid, CENTER, CENTER - 3, "◈")
    place(grid, CENTER, CENTER + 3, "◉")

    place(grid, CENTER - 3, CENTER, "◈")
    place(grid, CENTER + 3, CENTER, "◈")

    place(grid, CENTER - 1, CENTER - 1, "╱")
    place(grid, CENTER + 1, CENTER - 1, "╲")

    place(grid, CENTER - 1, CENTER + 1, "╲")
    place(grid, CENTER + 1, CENTER + 1, "╱")


def draw_reactor(grid, core):

    place(grid, CENTER, CENTER, core)

    place(grid, CENTER - 2, CENTER - 2, "◢")
    place(grid, CENTER + 2, CENTER - 2, "◣")

    place(grid, CENTER - 2, CENTER + 2, "◤")
    place(grid, CENTER + 2, CENTER + 2, "◥")

    place(grid, CENTER, CENTER - 2, "◎")
    place(grid, CENTER, CENTER + 2, "◎")

    place(grid, CENTER - 2, CENTER, "◎")
    place(grid, CENTER + 2, CENTER, "◎")


def draw_gate(grid, core):

    place(grid, CENTER, CENTER, core)

    for x in range(CENTER - 2, CENTER + 3):
        place(grid, x, CENTER - 2, "─")

    for x in range(CENTER - 2, CENTER + 3):
        place(grid, x, CENTER + 2, "─")

    place(grid, CENTER - 2, CENTER - 1, "│")
    place(grid, CENTER - 2, CENTER, "│")
    place(grid, CENTER - 2, CENTER + 1, "│")

    place(grid, CENTER + 2, CENTER - 1, "│")
    place(grid, CENTER + 2, CENTER, "│")
    place(grid, CENTER + 2, CENTER + 1, "│")


def generate_badge(name, phrase):

    d = digest(name, phrase)

    grid = blank_grid()

    core = CORES[d[0] % len(CORES)]

    style = d[1] % 4

    if style == 0:
        draw_cross(grid, core)

    elif style == 1:
        draw_diamond(grid, core)

    elif style == 2:
        draw_reactor(grid, core)

    else:
        draw_gate(grid, core)

    return grid, d


def render(grid):

    print("┌─────────────┐")

    for row in grid:
        print("│" + "".join(row) + "│")

    print("└─────────────┘")


def main():

    print()
    print("BX MINIMAL SIGIL")
    print()

    name = input("Badge Name : ").strip()
    phrase = input("Phrase     : ").strip()

    grid, d = generate_badge(name, phrase)

    print()
    render(grid)
    print()

    badge_id = hashlib.sha1(
        d
    ).hexdigest()[:8].upper()

    print(f"ID   : {badge_id}")
    print(f"NAME : {name}")
    print()


if __name__ == "__main__":
    main()
