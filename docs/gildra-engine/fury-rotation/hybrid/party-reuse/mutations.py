"""Compile isolated CLI edits against pinned release artifacts, then run real jobs."""

import csv
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile


import runpy

dependencies = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "refine-workers/mutations.py")
)["dependencies"]


def run(root):
    flags = dependencies()
    exe = root / "market"
    test = root / "test"
    cmd = ["rustc", "--edition=2021", *flags]
    sp.run(
        [*cmd, "--test", "tests/reuse.rs", "-o", test],
        check=True,
        env={**os.environ, "CARGO_BIN_EXE_retail-market": str(exe)},
    )
    edits = [
        ("solo", "jobs.len() > 1", "jobs.len() > 99"),
        ("five", "SCREENS: usize = 6", "SCREENS: usize = 5"),
        ("mix", "block + actor..end", "block..end"),
        ("wrong_slot", "batches[slot]", "batches[0]"),
        (
            "wrong_order",
            "rows.into_iter().zip(checks)",
            "rows.into_iter().rev().zip(checks)",
        ),
        ("reuse_first", "outcomes[i] = outcome;", "outcomes[0] = outcome;"),
        ("drop_equipped", "1 + s.predictions().len()", "s.predictions().len()"),
        ("wrong_unique", '"candidates":unique', '"candidates":before'),
        ("small_allowance", "charge.max(memory.request_bytes[i])", "32 * 1024 * 1024"),
        (
            "wrong_seed",
            "config.workers = share;",
            "config.workers = share; config.seed += 1;",
        ),
        (
            "wrong_width",
            "::verify_many(screens, config, 2.)",
            "::verify_many(screens, config, 0.)",
        ),
    ]
    text = Path("src/main.rs").read_text()
    report = csv.writer(sys.stdout, lineterminator="\n")
    report.writerow(["case", "exit", "tests", "failed"])
    known = None
    for name, old, new in [("baseline", "", ""), *edits, ("restored", "", "")]:
        if old and text.count(old) != 1:
            raise ValueError(f"{name} site")
        sp.run(
            [*cmd, "-o", exe, "-"], input=text.replace(old, new), text=True, check=True
        )
        result = sp.run(
            [test, "--test-threads=1"], text=True, capture_output=True, timeout=120
        )
        rows = dict(re.findall(r"^test (\w+) \.\.\. (ok|FAILED)$", result.stdout, re.M))
        if known is None:
            known = set(rows)
        failed = sorted(k for k in rows if rows[k] == "FAILED")
        report.writerow([name, result.returncode, len(rows), " ".join(failed)])
        sys.stdout.flush()
        if (
            len(rows) != 1
            or set(rows) != known
            or bool(failed) != bool(old)
            or result.returncode != (101 if failed else 0)
        ):
            raise RuntimeError(result.stdout + result.stderr)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        run(Path(root))
