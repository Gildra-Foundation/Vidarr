"""Audit the standalone, oracle-free output against independent M49 exports."""

import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path
from .hybrid_stats import actors


def check(req, answer, native, levels, weapons):
    if (
        len(req) < 10
        or len(req) != 10 + int(req[9])
        or req[:3] != answer[:3]
        or req[:3] != native[:3]
        or req[3:] != native[5 : 5 + len(req) - 3]
        or req[1:3] != levels[:2]
        or levels[15:18] != req[3:6]
        or levels[19:] != req[10:]
        or native[3:5] != levels[2:4]
    ):
        raise ValueError("case identity drift")
    status = native[3]
    if status == "invalid_level":
        n = int(native[4])
        if n >= 2**31:
            n -= 2**32
        if 1 <= n <= 1000 or answer[3:] != ["fallback", f"OutOfRange({n})"]:
            raise ValueError("wrong signed rejection")
        return "invalid"
    if status == "native_error":
        if req[5] != "6919" or answer[3:] != ["fallback", "UnknownTuning"]:
            raise ValueError("unexplained native error")
        return "tuning"
    values = native[len(req) + 2 :]
    if (
        status != "native_resolved"
        or len(values) != 72
        or answer[3:10] != ["stats", *levels[3:9]]
        or values[:5] != levels[3:4] + levels[5:9]
        or answer[10:11] != values[5:6]
        or answer[11:57] != values[26:]
    ):
        raise ValueError("attribute mismatch")
    if levels[6] != "2":
        if len(answer) != 57:
            raise ValueError("unexpected weapon")
        return "armor"
    if len(answer) != 62 or not 0 < float(answer[61]) < float("inf"):
        raise ValueError("invalid combat DPS")
    if tuple(map(float, answer[57:])) != weapons.get((req[2], req[3])):
        raise ValueError("M53 weapon mismatch")
    if levels[10:15] == ["-"] * 5:
        if (
            answer[57:59] != ["0", "0"]
            or float(answer[60]) != 0
            or not 0 < float(answer[59]) * float(answer[61]) < 0.5
        ):
            raise ValueError("missing weapon reference")
        return "rounded"
    # M49 predates combatDps. All five fields were compared to M53 above.
    for measured, expected in zip(answer[57:61], levels[10:14], strict=True):
        if float(measured) != float(expected):
            raise ValueError("weapon mismatch")
    return "weapon"


def report(requests, answers, native, levels, combat, output):
    weapons = {}
    with combat.open() as f:
        for line in f:
            parts = line.split()
            values = tuple(map(float, parts[-5:]))
            if (
                len(parts) != 17
                or weapons.setdefault((parts[1], parts[2]), values) != values
            ):
                raise ValueError("conflicting M53 combat records")
    totals = defaultdict(Counter)
    specs = {slug: str(ident) for ident, slug, *_ in actors()}
    seen = set()
    previous = None
    with requests.open() as a, answers.open() as b, native.open() as c, levels.open() as d:
        for i, lines in enumerate(zip(a, b, c, d, strict=True), 1):
            req, answer, row, level = [line.split() for line in lines]
            name = req[1]
            if name != previous:
                region, slug = name.split(".")
                if (
                    region not in ("eu-20261225-0622", "us-20261225-0018")
                    or name in totals
                    or specs[slug] != req[0]
                ):
                    raise ValueError("actor drift")
                previous = name
                seen.clear()
            if req[2] in seen:
                raise ValueError("repeated variant")
            seen.add(req[2])
            try:
                totals[name][check(req, answer, row, level, weapons)] += 1
            except ValueError as e:
                raise ValueError(f"{name} row {i} {req[2]}") from e
    combined = sum(totals.values(), Counter())
    if len(totals) != 80 or combined.total() != 425145:
        raise ValueError("incomplete M49 replay")
    keys = ["armor", "weapon", "rounded", "invalid", "tuning"]
    with output.open("w") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(["snapshot", "spec", "requests", *keys])
        for name, counters in sorted(totals.items()):
            out.writerow(
                [*name.split("."), counters.total(), *[counters[k] for k in keys]]
            )
    print(combined)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("requests", "answers", "native", "levels", "combat", "output"):
        p.add_argument(arg, type=Path)
    report(**vars(p.parse_args()))
