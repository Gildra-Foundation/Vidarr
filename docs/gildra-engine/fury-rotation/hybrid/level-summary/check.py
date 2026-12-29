"""Reconcile the archived tests, purchases, talent matrix and mutation controls."""

import csv
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
REPORTS = HERE.parent
STANDALONE = HERE.parents[4] / "standalone"
FORMULAS = STANDALONE / "retail-formulas"
MARKET = STANDALONE / "retail-market"
sys.path.insert(0, str(MARKET))
from verify_market import campaign, require

EXTRA = {
    "tree-validation": (18, 3),
    "level-profile": (9, 3),
    "no-reck": (10, 2),
    "bound-verification": (6, 3),
    "confirmation": (5, 4),
    "refine-workers": (8, 3),
}
TESTS = {"retail-formulas": (36, 689), "retail-market": (5, 38)}
FIELDS = "crate suite passed failed ignored measured filtered".split()


def counts(crate, log):
    current = None
    for line in log.read_text().splitlines():
        if line.strip().startswith(("Running ", "Doc-tests ")):
            require(current is None, "unfinished suite")
            current = line.strip().removeprefix("Running ").split(" (")[0]
        if line.startswith("test result:"):
            match = re.fullmatch(
                r"test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored; "
                r"(\d+) measured; (\d+) filtered out; finished in [0-9.]+s",
                line,
            )
            require(current and match, line)
            yield [crate, current, *match.groups()]
            current = None
    require(current is None, "unfinished suite")


def check_tests(rows):
    for crate, (suites, passed) in TESTS.items():
        subset = [row for row in rows if row[0] == crate]
        require(len(subset) == len({row[1] for row in subset}) == suites, crate)
        require(sum(int(row[2]) for row in subset) == passed, crate)
        require(all(row[3:] == ["0"] * 4 for row in subset), crate)
    require(len(rows) == sum(v[0] for v in TESTS.values()), "unknown suite")


def report(expected, source, *args, cwd=FORMULAS):
    output = subprocess.check_output([sys.executable, "-B", source, *args], cwd=cwd)
    require(output == (REPORTS / expected).read_bytes(), expected)
    print("verified", expected)


def main():
    if len(sys.argv) == 3:
        rows = [
            row
            for crate, log in zip(TESTS, sys.argv[1:], strict=True)
            for row in counts(crate, Path(log))
        ]
        check_tests(rows)
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(FIELDS)
        writer.writerows(rows)
        return
    require(len(sys.argv) == 1, "expected no arguments or two cargo test logs")
    with (HERE / "tests.csv").open() as f:
        reader = csv.reader(f)
        require(next(reader) == FIELDS, "header")
        check_tests(list(reader))
    for crate, (_, passed) in TESTS.items():
        print(crate, passed)
    report("level-verification/check.txt", MARKET / "verify_market.py", cwd=MARKET)
    require(
        (HERE / "replay.txt").read_bytes()
        == (REPORTS / "level-verification/check.txt").read_bytes()
        + b"replayed all raw lots and matched every frozen purchase\n",
        "replay result",
    )
    jobs = []
    for line in (HERE / "jobs.txt").read_text().splitlines():
        match = re.fullmatch(r"job (\d+) check_workers 4 elapsed_ms (\d+\.\d+)", line)
        require(match and float(match[2]) > 0, "job report")
        jobs.append(int(match[1]))
    require(sorted(jobs) == list(range(14)), "job indices")
    print("verified replay log for 14 jobs")
    report(
        "refine-workers/check.txt",
        REPORTS / "market-builds/benchmark.py",
        REPORTS / "refine-workers/results",
        cwd=MARKET,
    )
    report("intake/evidence.txt", FORMULAS / "verify_fury_reports.py")
    report("path-coverage/ranks.csv", REPORTS / "path-coverage/audit.py")
    report("rank-scores/ranks.csv", REPORTS / "rank-scores/coverage.py")
    report("thane-grid/check.csv", REPORTS / "thane-grid/check.py")
    detected = 0
    for name, spec in EXTRA.items():
        with (REPORTS / name / "mutations.csv").open() as f:
            detected += campaign(list(csv.DictReader(f)), *spec)
        print(name, *spec)
    print("extra detected", detected)


if __name__ == "__main__":
    main()
