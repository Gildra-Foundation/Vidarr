"""Audit archived evidence locally without running the combat model.

Use --mutate to also rebuild the isolated mutants and compare their results.
Run from standalone/retail-formulas on Linux.
"""

import argparse
import csv
from itertools import product
from math import isfinite
from pathlib import Path
import subprocess
import sys
import tempfile

import audit_fury_hybrid_coverage as coverage
from measure_fury_static_screen import MARKETS, check as check_market, checked, require
from measure_gear_pairs import check as check_pairs
from mutate_fury import ROOT, SUITES, replace

REPORTS = coverage.HYBRID
MUTANTS = REPORTS / "mutations"


def mutation_counts(report, suite):
    prefixes, changes = SUITES[suite]
    cases = [("baseline", "", "", ""), *changes, ("restored", "", "", "")]
    total = None
    detected = 0
    with report.open() as src:
        reader = csv.reader(src)
        require(
            next(reader, None)
            == "mutation source before after exit status tests failed".split(),
            report,
        )
        for expected, row in zip(cases, reader, strict=True):
            require(len(row) == 8 and tuple(row[:4]) == expected, (report, expected))
            _, path, before, after = expected
            code, status, count, failed = row[4:]
            if total is None:
                total = int(count)
            require(int(count) == total and total > 0, "test inventory")
            if path:
                replace((ROOT / path).read_text(), before, after)
            if path and status == "killed":
                names = failed.split(",")
                require(
                    code == "101"
                    and 0 < len(names) <= total
                    and names == sorted(set(names))
                    and all(n.startswith(prefixes) for n in names),
                    row,
                )
                detected += 1
            else:
                require(
                    code == "0"
                    and not failed
                    and status == ("survived" if path else "clean"),
                    row,
                )
    return detected, len(changes)


def parallel_controls():
    with (REPORTS / "parallel-budget/measurements.csv").open() as src:
        rows = csv.DictReader(src)
        keys = set()
        for row in rows:
            realm, workers, mode = int(row["realm"]), int(row["workers"]), row["mode"]
            key = realm, workers, mode
            require(key not in keys, key)
            keys.add(key)
            fields = [
                float(row[k]) for k in ("wall_s", "user_s", "sys_s", "max_rss_kib")
            ]
            require(
                all(isfinite(v) and v >= 0 for v in fields)
                and min(fields[0], fields[1] + fields[2], fields[3]) > 0,
                key,
            )
            expected = {"curve": "curve.tsv", "pick": "pick1.tsv"}[mode]
            checked(MARKETS[realm][0].parent / expected, row["sha256"])
        require(
            keys == set(product(MARKETS, (1, 2), ("curve", "pick"))),
            "parallel coverage",
        )
    return len(keys)


def verify(rebuild):
    records = coverage.audit(coverage.inputs())
    require(coverage.render(records) == coverage.REPORT.read_bytes(), "rank evidence")
    print(
        "ranks",
        len(records),
        "substitution targets",
        sum(row["probe_profiles"] > 0 for row in records),
    )
    print("parallel replay digests", parallel_controls())
    for name in SUITES:
        directory = MUTANTS if name == "fury" else MUTANTS / name
        before = mutation_counts(directory / "before.csv", name)
        after = mutation_counts(directory / "after.csv", name)
        print(name, "detected/total before", before, "after", after, flush=True)
        require(after[0] == after[1], f"survivors in {name}")
        if rebuild:
            with tempfile.TemporaryDirectory() as work:
                report = Path(work) / "after.csv"
                subprocess.run(
                    [
                        sys.executable,
                        "-B",
                        ROOT / "mutate_fury.py",
                        "--suite",
                        name,
                        report,
                    ],
                    check=True,
                )
                require(
                    report.read_bytes() == (directory / "after.csv").read_bytes(),
                    f"mutation drift: {name}",
                )
    for realm, (fixture, *_) in MARKETS.items():
        check_market(fixture.parent, realm)
    check_pairs(REPORTS / "gear-selection/pairs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mutate",
        action="store_true",
        help="run fresh isolated mutation tests in addition to the archive audit",
    )
    verify(parser.parse_args().mutate)
