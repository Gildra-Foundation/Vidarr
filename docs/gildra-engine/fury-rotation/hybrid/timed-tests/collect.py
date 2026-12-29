"""Normalize complete Rust test inventories and count compiled mutation failures."""

import csv
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "confirmation-tests"))
from extract import parse

expected = {"formulas": 794, "testall": 86, "ignored": 1}
suites = {
    "view-boundary": 8,
    "racial-basis": 12,
    "racial-priority": 11,
    "racial-clock": 13,
    "blood-fury": 13,
    "racial-haste-market": 10,
}


def check(ok, key):
    if not ok:
        raise ValueError(key)


def inventory(logs):
    for suite in expected:
        for record in parse(logs / (suite + ".log")):
            yield (suite, *record)


def validate(rows):
    check(len(set(rows)) == len(rows), "duplicate test")
    check(set(r[0] for r in rows) == expected.keys(), "unknown suite")
    for suite, n in expected.items():
        check(
            sum(group == suite and state == "ok" for group, _, _, state in rows) == n,
            suite,
        )
    pending = {(target, name) for group, target, name, state in rows if state != "ok"}
    check(
        pending
        == {
            (target, name)
            for group, target, name, state in rows
            if group == "ignored" and state == "ok"
        }
        and len(pending) == 1,
        "unmatched ignored test",
    )
    for group, _, _, state in rows:
        check(state == "ok" or (group == "testall" and state == "ignored"), state)
    return sum(expected.values())


def mutants():
    for suite, goal in suites.items():
        with (here.parent / suite / "mutations.csv").open() as f:
            report = list(csv.DictReader(f))
        check(len(report) == goal + 2, suite)
        names = [next(iter(row.values())) for row in report]
        check(
            names[0] == "baseline"
            and names[-1] == "restored"
            and len(set(names)) == len(names),
            suite,
        )
        for i, row in enumerate(report):
            clean = i in [0, len(report) - 1]
            check(int(row["tests"]) > 0 and row["tests"] == report[0]["tests"], row)
            check(
                (row["status"], row["exit"], bool(row["failed"]))
                == (("clean", "0", False) if clean else ("killed", "101", True)),
                row,
            )
        yield suite, goal


if __name__ == "__main__":
    if len(sys.argv) > 1:
        rows = list(inventory(Path(sys.argv[1])))
        validate(rows)
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(["suite", "target", "test", "status"])
        writer.writerows(rows)
    else:
        with (here / "tests.csv").open() as f:
            table = csv.reader(f)
            check(next(table) == ["suite", "target", "test", "status"], "header")
            print("passed", validate([tuple(r) for r in table]))
        for suite, n in mutants():
            print(suite, n)
        print("killed", sum(suites.values()))
