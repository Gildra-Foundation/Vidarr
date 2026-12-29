"""Run from standalone/retail-formulas with PYTHONPATH=. and Python 3."""

import csv
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from mutate_fury import ROOT, classify, replace

HORIZON = "fury/rotation/hybrid/horizon.rs"
SLAYER = "fury/rotation/hybrid/horizon/slayer.rs"
CASES = (
    ("thane_clock", HORIZON, "self.thane_talents(true)", "self.thane_talents(false)"),
    (
        "slayer_clock",
        HORIZON,
        "slayer::talents(self, true)",
        "slayer::talents(self, false)",
    ),
    ("no_dominance", SLAYER, "b.entry(117411).ok_or(Error::Entry)?;", ""),
    (
        "fixed_haste",
        SLAYER,
        "let reck = talents(b, variable)?;",
        "let reck = talents(b, true)?;",
    ),
    ("skip_rank", SLAYER, "reck && b.berserker_rank().is_ok()", "reck"),
)


def run(crate):
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(("mutation", "exit", "status", "tests", "failed"))
    baseline = None
    for name, path, old, new in [("before", "", "", ""), *CASES, ("after", "", "", "")]:
        if path:
            source = (crate / path).read_text()
            (crate / path).write_text(replace(source, old, new))
        result = subprocess.run(
            [
                "cargo",
                "test",
                "--locked",
                "--offline",
                "--test",
                "fury_variable_preflight",
                "--",
                "--test-threads=1",
            ],
            cwd=crate,
            env=dict(os.environ, CARGO_TARGET_DIR=str(crate.parent / "target")),
            text=True,
            stdout=subprocess.PIPE,
        )
        if path:
            (crate / path).write_text(source)
        state, tests = classify(
            result.returncode,
            result.stdout,
            baseline,
            ("every_", "the_guard_", "variable_support_"),
        )
        if name == "after" and state == "survived":
            state = "clean"
        failed = sorted(k for k, v in tests.items() if v == "FAILED")
        out.writerow((name, result.returncode, state, len(tests), ",".join(failed)))
        if state != ("killed" if path else "clean"):
            raise RuntimeError(result.stdout)
        if baseline is None:
            baseline = tests


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        dest = Path(work) / ROOT.name
        if ROOT in dest.parents:
            raise ValueError("use a temporary directory outside the source tree")
        shutil.copytree(
            ROOT, dest, ignore=shutil.ignore_patterns("target", "__pycache__")
        )
        for fixture in ("hero.simc", "inputs/MID1.simc", "inputs/MID2.simc"):
            path = Path("fury-poc") / fixture
            (dest.parent / path.parent).mkdir(exist_ok=True, parents=True)
            shutil.copyfile(ROOT.parent / path, dest.parent / path)
        run(dest)
