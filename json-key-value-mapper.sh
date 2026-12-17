#!/usr/bin/env bash
set -euo pipefail

exec python3 - "$@" <<'PY'
#!/usr/bin/env python3

import json
import os
import re
import sys
import tempfile
from pathlib import Path

CHUNK_SIZE = 64 * 1024
TRACK_WIDTH = 18
ACTIVE_WIDTH = 5
INTEGER_PATTERN = re.compile(r"[+-]?[0-9]+\Z")
WORD_PATTERN = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)*")


class ProgressBar:
    """Fixed-width, single-line byte counter written only to stderr."""

    def __init__(self, total_bytes):
        self.total = total_bytes
        self.enabled = sys.stderr.isatty()
        self.counter_width = len(f"{total_bytes:,}")
        self.finished = False

    def update(self, processed_bytes):
        if not self.enabled:
            return

        fraction = (
            min(processed_bytes / self.total, 1.0)
            if self.total else 1.0
        )
        travel = TRACK_WIDTH - ACTIVE_WIDTH
        position = round(fraction * travel)
        bar = (
            "─" * position
            + "━" * ACTIVE_WIDTH
            + "─" * (travel - position)
        )
        counter = (
            f"{processed_bytes:>{self.counter_width},}"
            f"/{self.total:,}"
        )

        sys.stderr.write(
            f"\r[{bar}] {counter} bytes ({fraction * 100:5.1f}%)"
        )
        sys.stderr.flush()

    def finish(self):
        if self.enabled and not self.finished:
            sys.stderr.write("\n")
            sys.stderr.flush()
        self.finished = True


def read_input(path):
    """Read the source in chunks and count every byte read."""
    chunks = []
    processed = 0

    with path.open("rb") as source:
        total = os.fstat(source.fileno()).st_size
        progress = ProgressBar(total)

        try:
            progress.update(0)

            while True:
                chunk = source.read(CHUNK_SIZE)
                if not chunk:
                    break
                chunks.append(chunk)
                processed += len(chunk)
                progress.update(processed)

            progress.update(processed)

        finally:
            progress.finish()

    try:
        return b"".join(chunks).decode("utf-8-sig"), processed
    except UnicodeDecodeError as error:
        raise ValueError(
            f"input is not valid UTF-8 near byte {error.start}"
        ) from error


def is_word_integer_file(text):
    """Return True only when every nonblank line is 'word integer'."""
    found_record = False

    for line in text.splitlines():
        fields = line.split()
        if not fields:
            continue
        if len(fields) != 2 or not INTEGER_PATTERN.fullmatch(fields[1]):
            return False
        found_record = True

    return found_record


def add_unique(records, normalized_keys, word, value):
    """Store one key per word, ignoring capitalization differences."""
    identity = word.casefold()

    if identity in normalized_keys:
        return False

    normalized_keys.add(identity)
    records[word] = value
    return True


def convert_word_integer_file(text):
    """Convert an existing 'word integer' list to a JSON object."""
    records = {}
    normalized_keys = set()
    duplicates = 0

    for line_number, line in enumerate(text.splitlines(), 1):
        fields = line.split()
        if not fields:
            continue

        if len(fields) != 2 or not INTEGER_PATTERN.fullmatch(fields[1]):
            raise ValueError(
                f"line {line_number}: expected 'word integer'"
            )

        word, number_text = fields

        if not add_unique(
            records, normalized_keys, word, int(number_text, 10)
        ):
            duplicates += 1

    return records, duplicates, "word-integer"


def alphabetical_value(word):
    """Calculate A=1 ... Z=26; apostrophes contribute zero."""
    total = 0

    for character in word.casefold():
        if "a" <= character <= "z":
            total += ord(character) - ord("a") + 1

    return total


def convert_text_file(text):
    """Extract unique words and assign each its A1Z26 letter sum."""
    records = {}
    normalized_keys = set()
    duplicates = 0

    for match in WORD_PATTERN.finditer(text):
        word = match.group(0)
        value = alphabetical_value(word)

        if not add_unique(records, normalized_keys, word, value):
            duplicates += 1

    return records, duplicates, "alphabetical-word-values"


def write_json_atomic(output_path, records):
    """Write indented JSON safely, replacing the destination atomically."""
    output_dir = output_path.parent
    temp_path = None

    current_umask = os.umask(0)
    os.umask(current_umask)
    output_mode = 0o666 & ~current_umask

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=output_dir,
            prefix=f".{output_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temp_path = Path(temporary.name)
            json.dump(
                records,
                temporary,
                ensure_ascii=False,
                indent=4,
            )
            temporary.write("\n")
            temporary.flush()
            os.fsync(temporary.fileno())

        os.chmod(temp_path, output_mode)
        os.replace(temp_path, output_path)
        temp_path = None

    finally:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass


def main():
    if len(sys.argv) != 3:
        print(
            f"Usage: {Path(sys.argv[0]).name} input.txt output.json",
            file=sys.stderr,
        )
        return 2

    input_path = Path(sys.argv[1])
    output_path = Path(sys.argv[2])

    try:
        resolved_input = input_path.resolve(strict=True)
        resolved_output = output_path.resolve(strict=False)

        if resolved_input == resolved_output:
            raise ValueError("input and output must be different files")

        if not resolved_input.is_file():
            raise ValueError(f"input is not a regular file: {input_path}")

        if not output_path.parent.is_dir():
            raise ValueError(
                f"output directory does not exist: {output_path.parent}"
            )

        text, byte_count = read_input(resolved_input)

        if is_word_integer_file(text):
            records, duplicates, mode = convert_word_integer_file(text)
        else:
            records, duplicates, mode = convert_text_file(text)

        if not records:
            raise ValueError("no words or word/integer records found")

        write_json_atomic(output_path, records)

        print(
            f"Created {output_path}: {len(records):,} unique keys; "
            f"{duplicates:,} repeated words ignored; "
            f"{byte_count:,} bytes processed; mode={mode}.",
            file=sys.stderr,
        )
        return 0

    except (OSError, ValueError) as error:
        print(f"{Path(sys.argv[0]).name}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
PY
