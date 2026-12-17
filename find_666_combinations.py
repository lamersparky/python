#!/usr/bin/env python3
"""Build disjoint groups of JSON entries whose values sum to a target.

GLOBAL USE RULE:
    A JSON key may appear in only ONE output group across the entire run.

The solver repeatedly finds an exact-sum subset, consumes those keys, and then
searches the remaining keys. Entries are grouped by numeric value internally,
which makes the bounded subset-sum search fast even for large dictionaries.

The program produces one disjoint packing, not every mathematically possible
packing. It continues until no further group can be made from the unused keys.
If it reaches floor(sum(usable_values) / target) groups, that packing is
provably maximum-sized.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any


def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Reject repeated JSON keys rather than silently overwriting them."""
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key in input: {key!r}")
        result[key] = value
    return result


def load_entries(path: Path) -> list[tuple[str, int]]:
    try:
        with path.open("r", encoding="utf-8") as source:
            data = json.load(source, object_pairs_hook=reject_duplicate_keys)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"invalid JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}"
        ) from exc

    if not isinstance(data, dict):
        raise ValueError("the JSON top level must be an object of name: value pairs")

    entries: list[tuple[str, int]] = []
    for name, value in data.items():
        if not isinstance(name, str):
            raise ValueError(f"JSON key {name!r} is not a string")
        # bool is a subclass of int in Python, so reject it explicitly.
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"value for {name!r} must be an integer; got {value!r}")
        if value <= 0:
            raise ValueError(
                f"value for {name!r} must be positive; got {value}. "
                "Only positive values are supported."
            )
        entries.append((name, value))

    if not entries:
        raise ValueError("the JSON object contains no entries")
    return entries


def find_one_group(
    buckets: dict[int, list[str]],
    counts: dict[int, int],
    target: int,
    values_descending: list[int],
) -> dict[str, int] | None:
    """Find one exact-sum group using bounded subset sum and key each item once.

    Repeated equal values are represented as bounded chunks (binary splitting).
    A bitset tracks reachable totals; parent links reconstruct the chosen
    quantity of each value. Larger values are considered first for a stable,
    effective packing on the supplied word/value data.
    """
    reachable = 1  # Bit zero: sum 0 is reachable.
    target_mask = (1 << (target + 1)) - 1
    # parent[sum] = (previous_sum, value_used, number_of_keys_used)
    parent: list[tuple[int, int, int] | None] = [None] * (target + 1)
    target_bit = 1 << target

    for value in values_descending:
        available = counts.get(value, 0)
        if available <= 0:
            continue

        chunk_size = 1
        while available > 0:
            take = min(chunk_size, available)
            available -= take
            shift = value * take

            if shift <= target:
                # Newly reachable totals use this chunk exactly once.
                new_totals = ((reachable << shift) & target_mask) & ~reachable
                pending = new_totals
                while pending:
                    lowest_bit = pending & -pending
                    subtotal = lowest_bit.bit_length() - 1
                    parent[subtotal] = (subtotal - shift, value, take)
                    pending ^= lowest_bit

                reachable |= new_totals
                if reachable & target_bit:
                    # Follow parent links backwards to recover quantities.
                    chosen: dict[int, int] = defaultdict(int)
                    subtotal = target
                    while subtotal:
                        link = parent[subtotal]
                        if link is None:
                            raise RuntimeError(
                                f"internal reconstruction error at subtotal {subtotal}"
                            )
                        previous, used_value, used_count = link
                        chosen[used_value] += used_count
                        subtotal = previous

                    # Consume actual names now. They cannot be selected again.
                    group: dict[str, int] = {}
                    for used_value, used_count in chosen.items():
                        names = buckets[used_value]
                        if used_count > len(names):
                            raise RuntimeError("internal error: selected more keys than available")
                        selected_names = names[:used_count]
                        del names[:used_count]
                        counts[used_value] -= used_count
                        for name in selected_names:
                            group[name] = used_value

                    if sum(group.values()) != target:
                        raise RuntimeError("internal error: reconstructed group has wrong total")
                    return group

            chunk_size *= 2

    return None


def build_disjoint_groups(
    entries: list[tuple[str, int]], target: int
) -> tuple[list[dict[str, int]], list[tuple[str, int]], int]:
    """Build groups until the unused entries cannot make another target sum."""
    buckets_mutable: dict[int, list[str]] = defaultdict(list)
    for name, value in entries:
        if value <= target:
            buckets_mutable[value].append(name)

    # Keep a normal dict for predictable key/value handling.
    buckets = dict(buckets_mutable)
    counts = {value: len(names) for value, names in buckets.items()}
    values_descending = sorted(buckets, reverse=True)

    usable_sum = sum(value * count for value, count in counts.items())
    theoretical_upper_bound = usable_sum // target

    groups: list[dict[str, int]] = []
    used_names: set[str] = set()

    while True:
        group = find_one_group(buckets, counts, target, values_descending)
        if group is None:
            break

        # A defensive assertion for the global one-use rule.
        overlap = used_names.intersection(group)
        if overlap:
            raise RuntimeError(f"internal error: key reused across groups: {next(iter(overlap))!r}")
        used_names.update(group)
        groups.append(group)

    unused: list[tuple[str, int]] = []
    for value, names in buckets.items():
        unused.extend((name, value) for name in names)
    # Values larger than the target can never belong to a positive-valued group.
    unused.extend((name, value) for name, value in entries if value > target)

    return groups, unused, theoretical_upper_bound


def write_groups(
    path: Path,
    groups: list[dict[str, int]],
    overwrite: bool,
    output_format: str,
    target: int,
) -> None:
    """Write groups as a readable report or machine-readable JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = "w" if overwrite else "x"
    try:
        with path.open(mode, encoding="utf-8", newline="\n") as output:
            if output_format == "jsonl":
                for group in groups:
                    output.write(
                        json.dumps(group, ensure_ascii=False, separators=(",", ":"))
                    )
                    output.write("\n")
            elif output_format == "json":
                json.dump(
                    {"target": target, "global_key_limit": 1, "groups": groups},
                    output,
                    ensure_ascii=False,
                    indent=2,
                )
                output.write("\n")
            else:
                used_keys = sum(len(group) for group in groups)
                title = f"{target:,} DISJOINT COMBINATION REPORT"
                output.write("═" * max(72, len(title)) + "\n")
                output.write(title.center(max(72, len(title))) + "\n")
                output.write("═" * max(72, len(title)) + "\n\n")
                output.write("GLOBAL KEY RULE: Each name is used in one list only.\n")
                output.write(f"LISTS CREATED : {len(groups):,}\n")
                output.write(f"KEYS CONSUMED : {used_keys:,}\n")
                output.write(f"TARGET / LIST : {target:,}\n\n")

                for number, group in enumerate(groups, start=1):
                    output.write(f"┌─ LIST {number:04d} ─────────────────────────────────────────\n")
                    name_width = max((len(name) for name in group), default=4)
                    for name, value in group.items():
                        output.write(f"│ {name:<{name_width}}   {value:>4,}\n")
                    output.write("├" + "─" * 55 + "\n")
                    output.write(f"│ {'TOTAL':<{name_width}}   {sum(group.values()):>4,}\n")
                    output.write("└" + "─" * 55 + "\n\n")

                output.write("END OF REPORT\n")
                output.write(f"Lists: {len(groups):,} | Keys consumed: {used_keys:,} | Sum per list: {target:,}\n")
    except FileExistsError as exc:
        raise ValueError(
            f"output file already exists: {path} (use --overwrite to replace it)"
        ) from exc


def write_unused(path: Path, unused: list[tuple[str, int]], overwrite: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = "w" if overwrite else "x"
    try:
        with path.open(mode, encoding="utf-8", newline="\n") as output:
            json.dump(dict(unused), output, ensure_ascii=False, indent=2)
            output.write("\n")
    except FileExistsError as exc:
        raise ValueError(
            f"unused-entries file already exists: {path} (use --overwrite to replace it)"
        ) from exc


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Build disjoint groups of JSON keys whose values sum to the target. "
            "Each key is consumed globally and can appear in only one group."
        )
    )
    parser.add_argument("json_file", type=Path, help="input JSON object containing name: integer pairs")
    parser.add_argument("--target", type=int, default=666, help="target sum (default: 666)")
    parser.add_argument("--output", type=Path, help="write all disjoint groups to a report file")
    parser.add_argument(
        "--format",
        choices=("pretty", "json", "jsonl"),
        default="pretty",
        help="output format: readable report (default), indented JSON, or compact JSONL",
    )
    parser.add_argument("--unused-output", type=Path, help="optionally save all keys not used in a group as JSON")
    parser.add_argument("--overwrite", action="store_true", help="allow replacing output files")
    parser.add_argument("--count-only", action="store_true", help="print the group count and do not write groups")
    args = parser.parse_args()

    if args.target <= 0:
        parser.error("--target must be a positive integer")
    if args.count_only and args.output is not None:
        parser.error("--count-only cannot be combined with --output")
    if args.overwrite and args.output is None and args.unused_output is None:
        parser.error("--overwrite requires --output and/or --unused-output")
    if args.output is not None and args.unused_output == args.output:
        parser.error("--unused-output and --output must be different files")
    return args


def main() -> int:
    args = parse_args()
    try:
        entries = load_entries(args.json_file)
        groups, unused, upper_bound = build_disjoint_groups(entries, args.target)
        used_keys = sum(len(group) for group in groups)
        usable_sum = sum(value for _, value in entries if value <= args.target)
        used_sum = len(groups) * args.target
        unused_usable_sum = sum(value for _, value in unused if value <= args.target)

        print(f"Input keys: {len(entries):,}", file=sys.stderr)
        print(f"Target per group: {args.target}", file=sys.stderr)
        print(f"Disjoint groups found: {len(groups):,}", file=sys.stderr)
        print(f"Keys used: {used_keys:,}", file=sys.stderr)
        print(f"Keys unused: {len(unused):,}", file=sys.stderr)
        print(f"Usable value total: {usable_sum:,}", file=sys.stderr)
        print(f"Value used in groups: {used_sum:,}", file=sys.stderr)
        print(f"Usable value left over: {unused_usable_sum:,}", file=sys.stderr)
        print(f"Theoretical maximum groups: {upper_bound:,}", file=sys.stderr)

        if len(groups) == upper_bound:
            print("OPTIMAL: reached the mathematical upper bound.", file=sys.stderr)
        else:
            print(
                "NOTE: this is a maximal disjoint packing, but the greedy order "
                "does not prove that no larger packing exists.",
                file=sys.stderr,
            )

        if args.output is not None:
            write_groups(args.output, groups, args.overwrite, args.format, args.target)
            print(f"Wrote groups to: {args.output}", file=sys.stderr)
        if args.unused_output is not None:
            write_unused(args.unused_output, unused, args.overwrite)
            print(f"Wrote unused keys to: {args.unused_output}", file=sys.stderr)

        if args.count_only or args.output is None:
            print(len(groups))
        return 0

    except (OSError, ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
