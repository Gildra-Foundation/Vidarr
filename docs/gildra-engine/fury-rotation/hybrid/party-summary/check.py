"""Reconcile the current Rust test suites, real mutations and cold-start runs."""

import csv
from pathlib import Path
import re
import runpy
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OLD = runpy.run_path(str(ROOT / "level-summary/check.py"))
counts = OLD["counts"]
report = OLD["report"]
require = OLD["require"]
campaign = OLD["campaign"]
market = OLD["MARKET"]
TESTS = {"retail-formulas": (37, 695), "retail-market": (7, 49)}
CAMPAIGNS = {
    "actor-scaling": (9, 5),
    "levels90": (9, 4),
    "profile-plate": (17, 6),
    "wearer": (17, 3),
    "party-intake": (9, 4),
    "party-prepared": (11, 3),
    "party-memory": (10, 5),
    "party-cli": (10, 3),
    "shared-picks": (13, 4),
    "party-reuse": (11, 1),
    "party-stages": (5, 3),
}


def validate(rows):
    for crate, (suites, passed) in TESTS.items():
        subset = [r for r in rows if r[0] == crate]
        require(len(subset) == len({r[1] for r in subset}) == suites, crate)
        require(sum(int(r[2]) for r in subset) == passed, crate)
        require(all(r[3:] == ["0"] * 4 for r in subset), crate)
    require(len(rows) == sum(s for s, _ in TESTS.values()), "unknown suite")


def main():
    if len(sys.argv) == 3:
        rows = [
            r
            for crate, log in zip(TESTS, sys.argv[1:], strict=True)
            for r in counts(crate, Path(log))
        ]
        validate(rows)
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(OLD["FIELDS"])
        writer.writerows(rows)
        return
    require(len(sys.argv) == 1, "expected no args or two logs")
    with (HERE / "tests.csv").open() as stream:
        reader = csv.reader(stream)
        require(next(reader) == OLD["FIELDS"], "tests header")
        validate(list(reader))
    for crate, (_, n) in TESTS.items():
        print(crate, n)
    total = 0
    for name, spec in CAMPAIGNS.items():
        with (ROOT / name / "mutations.csv").open() as stream:
            total += campaign(list(csv.DictReader(stream)), *spec)
        print(name, *spec)
    print("detected", total)
    report("intake/evidence.txt", OLD["FORMULAS"] / "verify_fury_reports.py")
    report("level-verification/check.txt", market / "verify_market.py", cwd=market)
    require(
        (HERE / "replay.txt").read_bytes()
        == (ROOT / "level-summary/replay.txt").read_bytes(),
        "raw replay",
    )
    ids = []
    for line in (HERE / "jobs.txt").read_text().splitlines():
        m = re.fullmatch(r"job (\d+) audit workers 4 elapsed_ms (\d+\.\d+)", line)
        require(m and float(m[2]) > 0, "replay timing")
        ids.append(int(m[1]))
    require(sorted(ids) == list(range(14)), "replay jobs")
    print("verified 14 raw jobs")
    with tempfile.TemporaryDirectory() as work:
        result = Path(work) / "accuracy.csv"
        folder = ROOT / "party-market"
        report(
            "party-market/check.txt",
            folder / "check.py",
            folder / "runs",
            result,
            cwd=market,
        )
        require(
            (folder / "accuracy.csv").read_bytes() == result.read_bytes(), "accuracy"
        )
    folder = ROOT / "party-reuse"
    report(
        "party-reuse/check.txt",
        folder / "compare.py",
        folder / "runs.jsonl",
        cwd=market,
    )

    report("party-stages/check.txt", ROOT / "party-stages/check.py", cwd=market)
    with (ROOT / "party-heap/allocations.csv").open() as stream:
        samples = list(csv.DictReader(stream))
    require(len(samples) == 9, "heap count")
    for row, (w, g, actor) in zip(
        samples,
        [
            (w, g, actor)
            for w, g in [(1, 64), (8, 64), (8, 4096)]
            for actor in ["Elkardia", "MID1", "MID2"]
        ],
        strict=True,
    ):
        require(
            (int(row["workers"]), int(row["groups"]), row["actor"]) == (w, g, actor),
            "heap case",
        )
        require(
            int(row["candidates"]) == 31
            and 0
            < int(row["solver_live_bytes"])
            <= int(row["solver_peak_bytes"])
            <= 32 * 2**20,
            "heap sample",
        )
    print("verified 9 heap samples")


if __name__ == "__main__":
    main()
