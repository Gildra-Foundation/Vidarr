"""Run one targeted first-order mutant at a time in a throwaway crate."""

import argparse
from contextlib import suppress
import csv
import os
from pathlib import Path
import re
import shutil
import signal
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
    (
        "race_crit",
        PRIORITY,
        "self.racial_critical(race)?",
        "crate::critical::CriticalDamage::default()",
    ),
    ("exact_remaining", PROJECTION, "[(remaining, 1.)", "[(Rage::default(), 1.)"),
    (
        "uniform",
        PROJECTION,
        "grid.uniform(Rage::from_units(t), cap)",
        "Grid::One.uniform(Rage::from_units(t), cap)",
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

SELECTION = "selection.rs"
GEAR = "fury/rotation/hybrid/gear.rs"
GEAR_MUTATIONS = [
    (
        "ties",
        SELECTION,
        "prev.priority >= choice.priority",
        "prev.priority > choice.priority",
    ),
    ("unbounded", SELECTION, "LIMIT: usize = 5", "LIMIT: usize = usize::MAX"),
    ("infinite_score", SELECTION, "!priority.is_finite()", "priority.is_nan()"),
    ("market_id", GEAR, "finalists[row.standing.index].0", "row.standing.index"),
    ("reference_id", GEAR, "*id = finalists[*id].0;", "*id += 0;"),
    ("pair_score", GEAR, "pairs[standing.index]", "pairs[0]"),
    (
        "batch_limit",
        GEAR,
        "self.compare_to_pick(inputs, slot)?",
        "Comparison { batch_size: inputs.len(), ..*self }.compare_to_pick(inputs, slot)?",
    ),
    (
        "repeat_seed",
        GEAR,
        "Stream::following_seed(self.origin, self.reserved, groups)",
        "Stream::following_seed(self.origin, self.reserved, groups).map(|_| self.origin)",
    ),
    ("same_count", GEAR, "groups <= self.groups()", "groups < self.groups()"),
    ("zero_width", GEAR, "width < 0.", "width <= 0."),
    ("strict_tie", GEAR, "gain.standard_error_pp >= 0.", "gain.standard_error_pp > 0."),
    (
        "ignore_error",
        GEAR,
        "gain.percent + self.width * gain.standard_error_pp",
        "gain.percent",
    ),
]
SUITES = {
    "fury": (FILTERS, MUTATIONS),
    "gear": (
        ("selection::tests::", "fury::rotation::hybrid::gear::tests::"),
        GEAR_MUTATIONS,
    ),
}


def replace(source, old, new):
    production, split, tests = source.partition("#[cfg(test)]")
    if old == new or production.count(old) != 1:
        raise ValueError(f"mutation does not have one unique production site: {old}")
    return production.replace(old, new) + split + tests


def classify(code, output, baseline, filters=FILTERS):
    tests = dict(re.findall(r"^test (\S+) \.\.\. (ok|FAILED)$", output, re.M))
    failed = sorted(name for name, result in tests.items() if result == "FAILED")
    if (
        not all(any(name.startswith(prefix) for name in tests) for prefix in filters)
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


def cargo_test(crate, filters, timeout=180):
    # Cargo runs rustc and libtest as children. A timeout on Cargo alone
    # can leave a mutant consuming CPU after the throwaway crate is gone.
    cmd = [
        "cargo",
        "test",
        "--locked",
        "--offline",
        "--lib",
        "--",
        "--test-threads=1",
        *filters,
    ]
    with subprocess.Popen(
        cmd,
        env=dict(os.environ, CARGO_TARGET_DIR=str(crate.parent / "target")),
        cwd=crate,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    ) as proc:
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as cause:
            with suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            stdout, stderr = proc.communicate()
            if isinstance(cause, KeyboardInterrupt):
                raise
            return subprocess.CompletedProcess(
                cmd, -signal.SIGKILL, stdout, f"{cause}\n{stderr}"
            )
        return subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)


def run(crate, writer, suite="fury"):
    filters, mutations = SUITES[suite]
    originals = {path: (crate / path).read_text() for _, path, _, _ in mutations}
    baseline = None
    success = True
    for name, path, old, new in [
        ("baseline", "", "", ""),
        *mutations,
        ("restored", "", "", ""),
    ]:
        if path:
            (crate / path).write_text(replace(originals[path], old, new))
        result = cargo_test(crate, filters)
        if path:
            (crate / path).write_text(originals[path])
        state, tests = classify(result.returncode, result.stdout, baseline, filters)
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
    parser.add_argument("--suite", choices=SUITES, default="fury")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="fury-mutants-") as work:
        crate = Path(work) / ROOT.name
        if ROOT in crate.parents:
            raise ValueError("use a temporary directory outside the source tree")
        # A Rust module can live in a nested tests/ directory. Cargo's
        # --lib already excludes integration and example targets.
        shutil.copytree(
            ROOT, crate, ignore=shutil.ignore_patterns("target", "__pycache__")
        )
        fixture = Path("fury-poc/hero.simc")
        (crate.parent / fixture.parent).mkdir()
        shutil.copyfile(ROOT.parent / fixture, crate.parent / fixture)
        with args.report.open("x", newline="") as out:
            writer = csv.writer(out, lineterminator="\n")
            writer.writerow(
                "mutation source before after exit status tests failed".split()
            )
            return 0 if run(crate, writer, args.suite) else 1


if __name__ == "__main__":
    raise SystemExit(main())
