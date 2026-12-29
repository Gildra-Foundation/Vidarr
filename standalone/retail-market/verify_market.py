"""Audit one reproducible market report series. Optionally replay all raw auctions."""

import argparse
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
REPORTS = ROOT.parents[1] / "docs/gildra-engine/fury-rotation/hybrid"
AUDIT = REPORTS / "lot-audit"
COLD = REPORTS / "cold"
SUITES = {
    "requests": (10, 10),
    "snapshot": (13, 3),
    "catalog": (10, 3),
    "plate": (10, 4),
    "dbc": (15, 4),
    "levels": (8, 4),
    "market-intake": (10, 2),
    "market-cli": (9, 3),
    "market-batch": (12, 5),
    "reservations": (15, 4),
    "prepared": (13, 2),
    "byte-budget": (14, 4),
}


def campaigns():
    for name, spec in SUITES.items():
        yield name, REPORTS / name / "mutations.csv", spec
    for part, spec in (("snapshot", (9, 2)), ("catalog", (3, 3))):
        name = f"input-bounds/{part}"
        yield name, REPORTS / f"{name}.csv", spec


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def campaign(rows, count, tests):
    names = [row.get("case", row.get("mutation", row.get("name"))) for row in rows]
    require(
        len(names) == len(set(names)) == count + 2 and all(names),
        "mutation count or identity",
    )
    require(names[0] == "baseline" and names[-1] == "restored", "missing controls")
    for name, row in zip(names, rows, strict=True):
        changed = name not in {"baseline", "restored"}
        require(int(row["tests"]) == tests, "test set size")
        require(int(row["exit"]) == (101 if changed else 0), name)
        # Rust test names use either spaces or commas in these three harnesses.
        if changed:
            failed = row["failed"].replace(",", " ").split()
            require(0 < len(failed) == len(set(failed)) <= tests, name)
        else:
            require(row["failed"] == "", name)
        if "status" in row:
            require(row["status"] == ("killed" if changed else "clean"), name)
    return count


def python(script, *args):
    return subprocess.check_output([sys.executable, "-B", script, *args], cwd=ROOT)


def measurements():
    level = REPORTS / "level-market"
    builds = REPORTS / "market-builds"
    # The benchmark's no-argument mode only reads existing results.
    for expected, command in (
        (COLD / "check.txt", (COLD / "check.py",)),
        (level / "check.txt", (COLD / "check.py", level)),
        (level / "changes.csv", (level / "compare.py",)),
        (builds / "check.txt", (builds / "benchmark.py",)),
    ):
        require(python(*command) == expected.read_bytes(), f"changed {expected}")


def archived():
    total = 0
    for name, path, spec in campaigns():
        with path.open() as f:
            rows = list(csv.DictReader(f))
        total += campaign(rows, *spec)
        print(name, *spec)
    print("detected", total)
    measurements()
    print(
        "cold path, 14 requests, 5 exhaustive rankings and 1 close comparison verified"
    )
    print(
        "level-bound path, same 14 requests, 5 exhaustive rankings and 1 close comparison verified"
    )
    print("four builds, serial, parallel and separate process results verified")


def replay(exe):
    jobs = python(AUDIT / "check.py", "--jobs").decode().splitlines()
    require(len(jobs) == len(set(jobs)) == 14, "wrong replay list")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "jobs"
        tables = Path(tmp) / "tables"
        subprocess.run(
            [
                exe,
                "audit",
                "data",
                "../../apps/web/tests/auction/completion/fixtures",
                "../fury-poc/hero.simc",
                "8",
                "2",
                "56113",
                "4096",
                path,
                *jobs,
            ],
            cwd=ROOT,
            check=True,
        )
        require(
            json.loads((path / "complete.json").read_text())
            == {
                "complete_market": False,
                "jobs": [{"stage": "frozen"}] * len(jobs),
                "scope": "elkardia_plain_head_chest",
            },
            "incomplete audit",
        )
        python(AUDIT / "check.py", path, tables)
        for f in (AUDIT / "results").glob("*.csv"):
            require(f.read_bytes() == (tables / f.name).read_bytes(), f.name)
        for i in range(len(jobs)):
            result = json.loads((COLD / f"runs/plate-{i}.json").read_text())
            for key in ["audit", "frozen"]:
                actual = json.loads((path / str(i) / f"{key}.json").read_text())
                require(
                    result[key] == actual,
                    f"{i} {key} differs between audit and prediction",
                )
    print("replayed all raw lots and matched every frozen purchase")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", type=Path, metavar="BINARY")
    args = parser.parse_args()
    archived()
    if args.replay:
        replay(args.replay.resolve())
