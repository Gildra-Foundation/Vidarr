"""Run in standalone/retail-formulas with PYTHONPATH=. and at least three CPUs."""

import csv
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from mutate_fury import ROOT, classify, replace

SOURCE = "selection/requests.rs"
CASES = [
    ("empty", "self.request_bytes.is_empty()", "false"),
    ("zero_limit", "self.limit_bytes == 0", "false"),
    ("shared", ".checked_sub(self.shared_bytes)", ".checked_sub(0)"),
    ("zero_job", "required == 0", "false"),
    ("exact_fit", "required > available", "required >= available"),
    ("oversize", "required > available", "required > self.limit_bytes"),
    (
        "first_error",
        "self.request_bytes.iter().enumerate()",
        "self.request_bytes.iter().enumerate().rev()",
    ),
    ("preflight", "memory.validate().map_err(BoundedError::Memory)?;", ""),
    ("shared_in_wave", "self.limit_bytes - self.shared_bytes", "self.limit_bytes"),
    ("overflow", "left.checked_sub(cost)", "Some(left.wrapping_sub(cost))"),
    ("running_total", "left = rest;", "let _ = rest;"),
    ("wave_start", "[start..start + lanes]", "[..lanes]"),
    ("last_job", "memory.request_bytes.len(),", "memory.request_bytes.len() - 1,"),
    ("execution_id", "index: start,", "index: start + 1,"),
]


def run(folder):
    for name in (
        SOURCE,
        "markov/parallel.rs",
        "markov/parallel/properties.rs",
        "markov/sample.rs",
        "tests/request_budget.rs",
    ):
        dest = folder / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, dest)
    (folder / "runner.rs").write_text(
        "extern crate self as retail_formulas;\n"
        "pub mod markov {pub mod parallel; pub mod sample;}\n"
        "pub mod selection {pub mod requests;}\n"
        '#[path="tests/request_budget.rs"] mod weighted;\n'
    )
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow("mutation source before after exit status tests failed".split())
    baseline = None
    original = (ROOT / SOURCE).read_text()
    for name, old, new in [("baseline", "", ""), *CASES, ("restored", "", "")]:
        (folder / SOURCE).write_text(replace(original, old, new) if old else original)
        subprocess.run(
            [
                "rustc",
                "--edition=2021",
                "--test",
                "-Awarnings",
                "runner.rs",
                "-o",
                "trial",
            ],
            cwd=folder,
            check=True,
            timeout=60,
        )
        result = subprocess.run(
            ["./trial", "--test-threads=1", "weighted::"],
            cwd=folder,
            text=True,
            capture_output=True,
            timeout=30,
        )
        status, tests = classify(
            result.returncode, result.stdout, baseline, ("weighted::",)
        )
        if name == "restored" and status == "survived":
            status = "clean"
        failed = sorted(k for k, v in tests.items() if v == "FAILED")
        out.writerow(
            [
                name,
                SOURCE if old else "",
                old,
                new,
                result.returncode,
                status,
                len(tests),
                ",".join(failed),
            ]
        )
        sys.stdout.flush()
        if status != ("killed" if old else "clean") or len(tests) != 4:
            raise RuntimeError(result.stdout + result.stderr)
        if baseline is None:
            baseline = tests


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        run(Path(work))
