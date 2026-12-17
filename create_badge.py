#!/usr/bin/env python3
"""
generate_badge.py

BX Sigil Badge Generator
------------------------

Generates a 29x29 symmetrical badge from:

    Badge Name
    Phrase
    Device Fingerprint
    Timestamp

The badge is mirrored horizontally and vertically and
always contains a fixed border and center core.

Designed for:
    Termux
    BitchX-style projects
    ANSI terminals
"""

import hashlib
import json
import platform
import socket
import getpass
from datetime import datetime


GLYPHS = [
    "◈", "◎", "◉", "⌬",
    "┌", "┐", "└", "┘",
    "├", "┤", "┬", "┴", "┼",
    "╱", "╲",
    "═", "║",
    "◢", "◣", "◤", "◥"
]

SIZE = 29
CENTER = SIZE // 2


def collect_device_data():
    return {
        "user": getpass.getuser(),
        "host": socket.gethostname(),
        "machine": platform.machine(),
        "system": platform.system(),
        "release": platform.release(),
    }


def build_seed(name, phrase):
    payload = {
        "name": name,
        "phrase": phrase,
        "timestamp": datetime.utcnow().isoformat(),
        "device": collect_device_data(),
    }

    raw = json.dumps(payload, sort_keys=True).encode()

    return hashlib.sha256(raw).digest(), payload


def digest_stream(seed, length):
    output = b""
    counter = 0

    while len(output) < length:
        output += hashlib.sha256(
            seed + counter.to_bytes(4, "big")
        ).digest()

        counter += 1

    return output[:length]


def generate_matrix(seed):
    matrix = [[" " for _ in range(SIZE)] for _ in range(SIZE)]

    half = (SIZE // 2) + 1

    needed = half * half

    stream = digest_stream(seed, needed)

    idx = 0

    for y in range(half):
        for x in range(half):

            glyph = GLYPHS[stream[idx] % len(GLYPHS)]

            matrix[y][x] = glyph

            idx += 1

    #
    # Mirror left -> right
    #
    for y in range(SIZE):
        for x in range(half):
            matrix[y][SIZE - 1 - x] = matrix[y][x]

    #
    # Mirror top -> bottom
    #
    for y in range(half):
        matrix[SIZE - 1 - y] = matrix[y][:]

    #
    # Core
    #
    matrix[CENTER][CENTER] = "⌬"

    return matrix


def render(matrix):
    width = SIZE

    top = "┌" + ("─" * width) + "┐"
    bottom = "└" + ("─" * width) + "┘"

    print(top)

    for row in matrix:
        print("│" + "".join(row) + "│")

    print(bottom)


def render_info(name, payload):
    print()
    print("BX SIGIL BADGE")
    print("==============")
    print(f"Name : {name}")
    print(f"User : {payload['device']['user']}")
    print(f"Host : {payload['device']['host']}")
    print(f"Time : {payload['timestamp']}")


def main():

    print()
    print("BX SIGIL GENERATOR")
    print("==================")
    print()

    name = input("Badge Name : ").strip()
    phrase = input("Phrase     : ").strip()

    seed, payload = build_seed(name, phrase)

    matrix = generate_matrix(seed)

    print()
    render(matrix)
    print()

    render_info(name, payload)


if __name__ == "__main__":
    main()
