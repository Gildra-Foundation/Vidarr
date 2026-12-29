"""Audit archived evidence locally without running the combat model.

Use --mutate to also rebuild the original fury and gear mutation suites.
Run from standalone/retail-formulas on Linux.
"""

import argparse
from contextlib import redirect_stdout
from io import StringIO
import csv
from itertools import product
from math import isfinite
from pathlib import Path
import subprocess
import sys
import tempfile

import audit_fury_hybrid_coverage as coverage
from measure_fury_profiles import check as check_profiles
from measure_fury_stream import check as check_stream
from measure_fury_combined import check as check_combined
from measure_fury_static_screen import MARKETS, check as check_market, checked, require
from measure_gear_pairs import check as check_pairs
from mutate_fury import ROOT, SUITES, replace

REPORTS = coverage.HYBRID
MUTANTS = REPORTS / "mutations"
PIN_FILTERS = ("loadout::tests::",)
# Level-specific rank bounds moved the candidate parser into decode_bound.
# Keep the original campaign immutable and bind its edits to named live sites.
PIN_GUARDS = (
    ("skip_hash", "loadout.rs", "candidate.hash != expected", "false"),
    ("accept_unknown", "loadout.rs", "expected == [0; 16]", "false"),
    ("reject_archive", "loadout.rs", "if text == reference", "if false"),
)
ARCHIVED_PADDING = (
    "legacy_padding",
    "loadout.rs",
    "parse(candidate, false)",
    "parse(candidate, true)",
)
BOUND_PADDING = (
    "legacy_padding",
    "loadout.rs",
    "parse_bound(candidate, false, limit)",
    "parse_bound(candidate, true, limit)",
)
BOUND_PIN = (
    *PIN_GUARDS,
    BOUND_PADDING,
    (
        "equal_padding",
        "loadout.rs",
        "parse_bound(h, false, limit)",
        "parse_bound(h, true, limit)",
    ),
    ("reference_padding", "loadout.rs", "parse(source, false)", "parse(source, true)"),
)
# The priority formula now obtains the same dwarf multiplier through Fury's
# checked racial policy. Both archived campaigns predate that change.
ARCHIVED_RACE = (
    "race_crit",
    "fury/static_priority.rs",
    "CriticalDamage::mountain()",
    "CriticalDamage::default()",
)
BOUND_RACE = (
    "race_crit",
    "fury/static_priority.rs",
    "self.racial_critical(race)?",
    "crate::critical::CriticalDamage::default()",
)
# Gear validation moved out of the generic field checker. Its old comparison
# still exists for metadata, where mutating it would no longer test an item.
PROFILE_BINDINGS = {
    "optional_slot": (
        ("check(key, value, true)", "check(key, value, false)"),
        ("None => issues.push(Issue::Missing(key)),", "None => (),"),
    ),
    "partial_variant": (
        ("value != expected", "!value.starts_with(expected)"),
        (
            "Some(actual) if actual == value",
            "Some(actual) if actual.starts_with(value)",
        ),
    ),
    "hide_omnium": (
        ("omnium,\n                });", "omnium: vec![],\n                });"),
        ("omnium,\n                    },", "omnium: vec![],\n                    },"),
    ),
}


def mutation_counts(report, suite):
    prefixes, changes = SUITES[suite]
    if suite != "fury":
        return check_mutations(report, prefixes, changes)
    require([c for c in changes if c[0] == "race_crit"] == [BOUND_RACE], "race_crit")
    archived = [ARCHIVED_RACE if c == BOUND_RACE else c for c in changes]
    return check_mutations(
        report, prefixes, archived, migrated={ARCHIVED_RACE: BOUND_RACE}
    )


def check_replay(report, archive, suite):
    expected = archive.read_bytes()
    if suite == "fury":
        # These four unquoted CSV fields form a unique line prefix. Preserve
        # every byte of the recorded exit code, verdict and test identities.
        old, new = (
            ("\n" + ",".join(edit) + ",").encode()
            for edit in (ARCHIVED_RACE, BOUND_RACE)
        )
        require(expected.count(old) == 1, archive)
        expected = expected.replace(old, new)
    require(report.read_bytes() == expected, f"mutation drift: {suite}")


def check_mutations(report, prefixes, changes, *, migrated=None):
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
            # Match the entire archived edit before translating a known site.
            _, path, before, after = (migrated or {}).get(expected, expected)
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


def pin_mutations():
    archive = REPORTS / "tree-hash/mutations.csv"
    replay = REPORTS / "bound-verification/mutations.csv"
    previous = check_mutations(
        archive,
        PIN_FILTERS,
        (*PIN_GUARDS, ARCHIVED_PADDING),
        migrated={ARCHIVED_PADDING: BOUND_PADDING},
    )
    require(previous == (4, 4), archive)
    current = check_mutations(replay, PIN_FILTERS, BOUND_PIN)
    require(current == (6, 6), replay)
    return previous[0], current[0]


def intake_mutations():
    # Keep the archived count separate from the current replay.
    archived, _ = pin_mutations()
    counts = {"preflight": 5, "profile": 9, "stream": 6, "combined": 5}
    for suite, count in counts.items():
        with (REPORTS / suite / "mutations.csv").open() as f:
            rows = list(csv.DictReader(f))
        require(
            len(rows) == count + 2 and len({r["mutation"] for r in rows}) == len(rows),
            suite,
        )
        if suite == "profile":
            require(PROFILE_BINDINGS.keys() <= {r["mutation"] for r in rows}, suite)
        require(
            len({r["tests"] for r in rows}) == 1 and int(rows[0]["tests"]) > 0, suite
        )
        controls = (
            ("before", "after") if suite == "preflight" else ("baseline", "restored")
        )
        for r, label in zip((rows[0], rows[-1]), controls):
            require(
                (r["mutation"], r["exit"], r["status"], r["failed"])
                == (label, "0", "clean", ""),
                suite,
            )
        for r in rows[1:-1]:
            require(
                r["exit"] == "101" and r["status"] == "killed" and r["failed"], suite
            )
            if suite == "profile" and r["mutation"] in PROFILE_BINDINGS:
                previous, current = PROFILE_BINDINGS[r["mutation"]]
                require(
                    (r.get("source"), r.get("before"), r.get("after"))
                    == ("fury/profile.rs", *previous),
                    r,
                )
                replace((ROOT / "fury/profile.rs").read_text(), *current)
            elif "source" in r:
                replace((ROOT / r["source"]).read_text(), r["before"], r["after"])
    with (REPORTS / "pairs/after.csv").open() as f:
        rows = list(csv.DictReader(f))
    require(len(rows) == 9 and len({r["before"] for r in rows}) == 9, "pairs")
    for r in rows:
        require(
            r["compile"] == "0"
            and r["exit"] == "101"
            and r["failed"].startswith("tests::"),
            "pairs",
        )
        replace((ROOT / "selection/pairs.rs").read_text(), r["before"], r["after"])
    return archived + sum(counts.values()) + len(rows)


def intake():
    for path in (
        "profile/inputs.sha256",
        "profile/choices/inputs.sha256",
        "intake/evidence.sha256",
    ):
        for line in (REPORTS / path).read_text().splitlines():
            digest, name = line.split("  ", 1)
            checked(ROOT / name, digest)
    print("profile and streaming mutations detected", intake_mutations())
    check_profiles(REPORTS / "profile/runs")
    for directory, audit in (
        ("stream-market", check_stream),
        ("combined", check_combined),
    ):
        out = StringIO()
        with redirect_stdout(out):
            audit(REPORTS / directory / "runs")
        require(
            out.getvalue() == (REPORTS / directory / "summary.txt").read_text(),
            directory,
        )
        print(out.getvalue(), end="")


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
                check_replay(report, directory / "after.csv", name)
    for realm, (fixture, *_) in MARKETS.items():
        check_market(fixture.parent, realm)
    check_pairs(REPORTS / "gear-selection/pairs")
    intake()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mutate",
        action="store_true",
        help="also rebuild the original fury and gear mutant suites",
    )
    verify(parser.parse_args().mutate)
