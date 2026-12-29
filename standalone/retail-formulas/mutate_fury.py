"""Run one targeted first-order mutant at a time in a throwaway crate."""

import argparse
import csv
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
FILTERS = ("fury::static_priority::tests::", "fury::rotation::projection::tests::")
PRIORITY = "fury/static_priority.rs"
PROJECTION = "fury/rotation/projection.rs"
# A mutation must uniquely match production code. Keep additions explicit so
# a refactor cannot silently change which arithmetic or guard gets exercised.
MUTATIONS = [
    ("bt_spacing", PRIORITY, "gcds / 3.", "gcds / 2."),
    ("rb_opportunity", PRIORITY, "(cost + blow)", "cost"),
    ("spender_cap", PRIORITY, ".min(free)", ".max(free)"),
    ("bt_generation", PRIORITY, "white + b * blood", "white - b * blood"),
    (
        "refund",
        PRIORITY,
        "cost - rampage.refund_chance",
        "cost + rampage.refund_chance",
    ),
    ("bt_crit", PRIORITY, "1. + strikes.bt_crit", "1. - strikes.bt_crit"),
    ("rb_enrage", PRIORITY, "strikes.rb_mean[1]", "strikes.rb_mean[0]"),
    ("thorim", PRIORITY, "* thorim + p", "+ p"),
    ("double_auto", PRIORITY, "white.dps() + b", "2. * white.dps() + b"),
    ("haste", PRIORITY, "* speed.attack_haste", "/ speed.attack_haste"),
    ("race_crit", PRIORITY, "CriticalDamage::mountain()", "CriticalDamage::default()"),
    ("exact_remaining", PROJECTION, "[(remaining, 1.)", "[(Rage::default(), 1.)"),
    (
        "uniform",
        PROJECTION,
        "grid.uniform(Rage::from_units(t))",
        "Grid::One.uniform(Rage::from_units(t))",
    ),
    ("table_end", PROJECTION, "table.push([(cap, 1.)", "table.push([(cap, 0.)"),
    ("interpolation", PROJECTION, "lo), 1. - w", "lo), 1. + w"),
    ("strict_cap", PROJECTION, "boundary, boundary + 1", "boundary, boundary"),
    (
        "execute_max",
        PROJECTION,
        "execute.into_iter().flatten().map",
        "execute.into_iter().flatten().take(1).map",
    ),
    ("clap", PROJECTION, ".chain(clap.map(Rage::units))", ""),
    ("below_threshold", PROJECTION, "first - 1, first", "first, first"),
]


def replace(source, old, new):
    production, split, tests = source.partition("#[cfg(test)]")
    if old == new or production.count(old) != 1:
        raise ValueError(f"mutation does not have one unique production site: {old}")
    return production.replace(old, new) + split + tests


def classify(code, output, baseline):
    tests = dict(re.findall(r"^test (\S+) \.\.\. (ok|FAILED)$", output, re.M))
    failed = sorted(name for name, result in tests.items() if result == "FAILED")
    if (
        not all(any(name.startswith(prefix) for name in tests) for prefix in FILTERS)
        or (baseline is not None and tests.keys() != baseline.keys())
        or not re.search(
            rf"^test result: {'FAILED' if failed else 'ok'}\. {len(tests)-len(failed)} passed; {len(failed)} failed; 0 ignored;",
            output,
            re.M,
        )
        or code != (101 if failed else 0)
    ):
        # A build error can also return 101. Only a complete libtest report
        # with the original inventory can demonstrate a failing assertion.
        return "invalid", tests
    if baseline is None:
        return ("invalid" if failed else "clean"), tests
    return ("killed" if failed else "survived"), tests


def run(crate, writer):
    originals = {path: (crate / path).read_text() for _, path, _, _ in MUTATIONS}
    baseline = None
    success = True
    for name, path, old, new in [
        ("baseline", "", "", ""),
        *MUTATIONS,
        ("restored", "", "", ""),
    ]:
        if path:
            (crate / path).write_text(replace(originals[path], old, new))
        result = subprocess.run(
            [
                "cargo",
                "test",
                "--locked",
                "--offline",
                "--lib",
                "--",
                "--test-threads=1",
                *FILTERS,
            ],
            env=dict(os.environ, CARGO_TARGET_DIR=str(crate.parent / "target")),
            cwd=crate,
            capture_output=True,
            text=True,
            timeout=180,
        )
        if path:
            (crate / path).write_text(originals[path])
        state, tests = classify(result.returncode, result.stdout, baseline)
        if name == "restored" and tests == baseline and state == "survived":
            state = "clean"
        failed = sorted(n for n, v in tests.items() if v == "FAILED")
        writer.writerow(
            [
                name,
                path,
                old,
                new,
                result.returncode,
                state,
                len(tests),
                ",".join(failed),
            ]
        )
        print(name, state, *failed, flush=True)
        if state == "invalid" or (not path and state != "clean"):
            raise RuntimeError(result.stdout + result.stderr)
        if state == "survived":
            success = False
        if name == "baseline":
            baseline = tests
    return success


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="fury-mutants-") as work:
        crate = Path(work) / ROOT.name
        if ROOT in crate.parents:
            raise ValueError("use a temporary directory outside the source tree")
        shutil.copytree(
            ROOT,
            crate,
            ignore=shutil.ignore_patterns("target", "__pycache__", "tests", "examples"),
        )
        fixture = Path("fury-poc/hero.simc")
        (crate.parent / fixture.parent).mkdir()
        shutil.copyfile(ROOT.parent / fixture, crate.parent / fixture)
        with args.report.open("x", newline="") as out:
            writer = csv.writer(out, lineterminator="\n")
            writer.writerow(
                "mutation source before after exit status tests failed".split()
            )
            return 0 if run(crate, writer) else 1


if __name__ == "__main__":
    raise SystemExit(main())
