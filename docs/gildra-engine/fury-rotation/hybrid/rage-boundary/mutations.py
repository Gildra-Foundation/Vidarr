"""Compile the production timer-grid math in isolated Rust test modules."""

import csv
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile

EDITS = [
    ("old_unbounded", "hi > cap.points()", "false"),
    ("zero_span", "hi > cap.points()", "hi >= cap.points()"),
    ("clip_unadjusted", "(rage.points() - lo) / (cap.points() - lo)", "x.fract()"),
    ("ignore_fraction", "(rage.points() - lo)", "(rage.points().floor() - lo)"),
    ("reverse_weights", "(lo)?, 1. - upper", "(lo)?, upper"),
    ("uncapped_weight", "(cap.points() - lo)", "(hi - lo)"),
    ("wrong_step", "Self::Two => 2.", "Self::Two => 1."),
    (
        "cache_ignores_cap",
        "grid.uniform(Rage::from_units(t), cap)",
        "grid.uniform(Rage::from_units(t), Rage::from_units(3000))",
    ),
    ("missing_last", "table.push([(cap, 1.)", "table.push([(Rage::default(), 1.)"),
    (
        "cache_loses_last",
        "(0..=max)\n                    .map",
        "(0..max)\n                    .map",
    ),
]


def run(root):
    # No combat inputs are required. The only omitted crate import is Error,
    # whose two variants are the constructor rejections used by Rage and Grid.
    rage = (
        Path("fury/rage.rs")
        .read_text()
        .split("/// One unit")[1]
        .split("#[derive(Clone, Copy, Debug, PartialEq, Eq)]")[0]
    )
    rage = "/// One unit" + rage
    rotation = Path("fury/rotation.rs").read_text()
    grid = rotation[
        rotation.index("/// Linear probability projection") : rotation.index(
            "#[derive(Hash,", rotation.index("impl Grid {")
        )
    ]
    projection = Path("fury/rotation/projection.rs").read_text()
    production, tests = projection.split("#[cfg(test)]")
    before = grid + "\nmod projection {\n" + production
    sources = ["#[derive(Debug)] enum Error {Stats, Entry}"]
    for label, old, new in [("baseline", "", ""), *EDITS, ("restored", "", "")]:
        if old and before.count(old) != 1:
            raise ValueError((label, old, before.count(old)))
        sources.append(
            "mod "
            + label
            + " { use super::Error;\n"
            + rage
            + before.replace(old, new)
            + "#[cfg(test)]"
            + tests
            + "\n} }"
        )
    path = root / "tests.rs"
    path.write_text("\n".join(sources))
    exe = root / "test"
    sp.run(
        ["rustc", "--edition=2021", "-A", "warnings", "--test", path, "-o", exe],
        check=True,
    )
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow("label old new status failures".split())
    for label, old, new in [("baseline", "", ""), *EDITS, ("restored", "", "")]:
        result = sp.run(
            [exe, label + "::", "--test-threads=1"],
            capture_output=True,
            text=True,
            timeout=20,
        )
        states = re.findall(
            r"^test " + label + r"::projection::tests::(\w+) \.\.\. (ok|FAILED)$",
            result.stdout,
            re.M,
        )
        failed = [name for name, state in states if state == "FAILED"]
        if (
            len(states) != 4
            or result.returncode != (101 if failed else 0)
            or (not old and failed)
        ):
            raise ValueError((label, result.stdout))
        writer.writerow(
            [
                label,
                old,
                new,
                "caught" if failed else "survived" if old else "pass",
                " ".join(failed),
            ]
        )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        run(Path(work))
