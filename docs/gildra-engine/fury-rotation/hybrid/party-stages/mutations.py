"""Compile one diagnostic edit at a time and verify successful market invocations."""

import csv
import os
from pathlib import Path
import re
import runpy
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
dependencies = runpy.run_path(str(HERE.parent / "refine-workers/mutations.py"))[
    "dependencies"
]
edits = [
    (
        "premature_check",
        'Mode::Plate if shared.grouped => "frozen"',
        'Mode::Plate if shared.grouped => "checked"',
    ),
    ("lost_batch", "batch {slot} checked", "job {slot} checked"),
    ("lost_refinement", "job {i} refined", "job {i} checked"),
    ("false_control", 'Mode::Control => "control"', 'Mode::Control => "audit"'),
    (
        "non_finite",
        "{stage} workers {share} elapsed_ms {:.3}",
        "{stage} workers {share} elapsed_ms NaN{:.3}",
    ),
]
source = Path("src/main.rs").read_text()
writer = csv.writer(sys.stdout, lineterminator="\n")
writer.writerow(["case", "exit", "tests", "failed"])
with tempfile.TemporaryDirectory() as work:
    exe = Path(work) / "retail-market"
    test = Path(work) / "test"
    cmd = ["rustc", "--edition=2021", *dependencies()]
    sp.run(
        [*cmd, "--test", "tests/market.rs", "-o", test],
        check=True,
        env={**os.environ, "CARGO_BIN_EXE_retail-market": str(exe)},
    )
    known = None
    for name, old, new in [("baseline", "", ""), *edits, ("restored", "", "")]:
        if old and source.count(old) != 1:
            raise ValueError(name)
        sp.run(
            [*cmd, "-o", exe, "-"],
            input=source.replace(old, new),
            text=True,
            check=True,
        )
        run = sp.run(
            [test, "--test-threads=1"], text=True, capture_output=True, timeout=120
        )
        rows = dict(re.findall(r"^test (\w+) \.\.\. (ok|FAILED)$", run.stdout, re.M))
        if known is None:
            known = set(rows)
        failed = sorted(k for k in rows if rows[k] == "FAILED")
        writer.writerow([name, run.returncode, len(rows), " ".join(failed)])
        sys.stdout.flush()
        if (
            len(rows) != 3
            or set(rows) != known
            or bool(failed) != bool(old)
            or run.returncode != (101 if failed else 0)
        ):
            raise ValueError(run.stdout + run.stderr)
