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
import json
from hashlib import sha256

TESTS = {"retail-formulas": (37, 714), "retail-market": (8, 62)}
CAMPAIGNS = {
    "profile-input": (12, 3),
    "equipped-budget": (15, 9),
    "equipped-import": (11, 3),
    "equipped-cli": (7, 2),
    "equipped-contract": (10, 3),
    "racial-paths": (15, 10),
    "wound-paths": (13, 4),
    "shared-confirm": (17, 2),
    "market-confirm": (10, 3),
    "cancel-retry": (7, 4),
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
        folder = ROOT / "equipped-market"
        report(
            "equipped-market/check.txt",
            folder / "validate.py",
            folder / "runs",
            result,
            cwd=market,
        )
        require(
            (folder / "accuracy.csv").read_bytes() == result.read_bytes(),
            "alternate accuracy",
        )
        folder = ROOT / "market-retry"
        report(
            "market-retry/check.txt",
            folder / "verify.py",
            folder / "runs",
            result,
            cwd=market,
        )
        require(
            (folder / "changes.csv").read_bytes() == result.read_bytes(),
            "retry changes",
        )
    for folder, suffix in [
        ("shared-confirm", "check.txt"),
        ("racial-paths", "check.txt"),
        ("cancel-retry", "summary.csv"),
        ("wound-paths", "check.csv"),
        ("wound-paths/fixed", "check.csv"),
    ]:
        report(folder + "/" + suffix, ROOT / folder / "check.py")
    report(
        "market-confirm/check.txt",
        ROOT / "market-confirm/verify.py",
        ROOT / "market-confirm",
        cwd=market,
    )
    report(
        "close-purchases/check.txt",
        ROOT / "close-purchases/verify.py",
        ROOT / "close-purchases/result.json",
        cwd=market,
    )
    report("market-retry/clock.txt", ROOT / "market-retry/clock_runs.py", cwd=market)
    first = json.loads((HERE / "initial.jsonl").read_bytes())
    original = ROOT / "party-market/runs"
    digest = sha256(next(original.glob("plate-0+*.json")).read_bytes()).hexdigest()
    baseline = json.loads((original / "resources.jsonl").read_text().splitlines()[0])
    require(
        first["complete"] == baseline["complete"] and first["digest"] == digest,
        "unchanged profiles",
    )
    require(first["resources"]["limit_bytes"] == 160 * 2**20, "limit")
    t = first["timing"]
    print(
        f"unchanged jobs 42 wall {float(t['wall_s']):.3f} CPU {float(t['user_s'])+float(t['sys_s']):.3f} peak_MiB {t['max_rss_kib']/1024:.3f}"
    )


if __name__ == "__main__":
    main()
