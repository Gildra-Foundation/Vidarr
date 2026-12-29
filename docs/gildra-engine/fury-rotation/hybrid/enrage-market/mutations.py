"""Compile edits one by one and run the unmodified Rust integration tests."""

import csv
import os
from pathlib import Path
import re
import runpy
import subprocess as sp
import sys
import tempfile

BASE = Path(__file__).resolve().parent.parent

EDITS = [
    ("fallback", '"enrage" => Priority::Enrage', '"enrage" => Priority::Fixed'),
    (
        "default",
        "priority.unwrap_or(Priority::Fixed)",
        "priority.unwrap_or(Priority::Enrage)",
    ),
    (
        "wrong_tag",
        'frozen["priority_model"] = json!("enrage")',
        'frozen["priority_model"] = json!("fixed")',
    ),
    ("bad_score", '"priority":priority', '"priority":priority + 1.'),
    (
        "drop_tag",
        "if self.priority == Priority::Enrage",
        "if self.priority == Priority::Fixed",
    ),
    (
        "ignored",
        "market.streamed_with_priority(actor, workers, self.priority)",
        "market.streamed_stat_only(actor, workers)",
    ),
    (
        "ignore_audit",
        "                self.priority,",
        "                Priority::Fixed,",
    ),
    ("repeated", "&& priority.is_none()", ""),
    (
        "accept_unknown",
        'return Err(Error::other("expected fixed or enrage priority"))',
        "Priority::Fixed",
    ),
    (
        "allow_control",
        "mode != Mode::Control && priority.is_none()",
        "priority.is_none()",
    ),
]


def run(root):
    flags = runpy.run_path(str(BASE / "refine-workers/mutations.py"))["dependencies"]()
    exe = root / "market"
    test = root / "test"
    cmd = ["rustc", "--edition=2021", *flags]
    sp.run(
        [*cmd, "--test", "tests/priority.rs", "-o", test],
        check=True,
        env={**os.environ, "CARGO_BIN_EXE_retail-market": str(exe)},
    )
    text = Path("src/main.rs").read_text()
    report = csv.writer(sys.stdout, lineterminator="\n")
    report.writerow(["case", "exit", "tests", "failed"])
    for label, old, new in [("baseline", "", ""), *EDITS, ("restored", "", "")]:
        if old and text.count(old) != 1:
            raise ValueError((label, text.count(old)))
        sp.run(
            [*cmd, "-o", exe, "-"], input=text.replace(old, new), text=True, check=True
        )
        result = sp.run(
            [test, "--test-threads=1"], text=True, capture_output=True, timeout=120
        )
        rows = dict(re.findall(r"^test (\w+) \.\.\. (ok|FAILED)$", result.stdout, re.M))
        failed = sorted(k for k in rows if rows[k] == "FAILED")
        report.writerow([label, result.returncode, len(rows), " ".join(failed)])
        sys.stdout.flush()
        if (
            len(rows) != 2
            or (not old and failed)
            or result.returncode != (101 if failed else 0)
        ):
            raise RuntimeError(result.stdout + result.stderr)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        run(Path(root))
