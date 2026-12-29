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
    (
        "unmarked",
        'frozen["focus_final"] = json!(true)',
        'frozen["focus_final"] = json!(false)',
    ),
    ("skip", "round == Round::Refine && plan.focuses_final()", "false"),
    (
        "early",
        "round == Round::Refine && plan.focuses_final()",
        "round == Round::Check && plan.focuses_final()",
    ),
    (
        "local_id",
        "focused\n                .finalist_indices()\n                .map(|i| m.id(i))",
        "focused.finalist_indices()",
    ),
    (
        "excluded",
        ".filter(|id| !retained.contains(id))",
        ".filter(|id| retained.contains(id))",
    ),
    ("leader", '"leader":m.id(focused.ranking()[0].standing.index)', '"leader":0'),
    ("scope", 'json!("retained_finalists")', 'json!("all")'),
    (
        "summary",
        'outcome["retained_count"] = json!(check.ranking().len())',
        'outcome["retained_count"] = json!(6)',
    ),
    ("lost_charge", "c.finalist_indices().len()", "c.ranking().len()"),
    ("repeated", "mode != Mode::Plate || focus", "mode != Mode::Plate"),
    ("control", "mode != Mode::Plate || focus", "focus"),
    ("implicit", "plan.with_final_focus()", "Plan::new(groups, final_groups)"),
]


def run(root):
    flags = runpy.run_path(str(BASE / "refine-workers/mutations.py"))["dependencies"]()
    exe = root / "market"
    test = root / "test"
    cmd = ["rustc", "--edition=2021", *flags]
    sp.run(
        [*cmd, "--test", "tests/final.rs", "-o", test],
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
            [test, "focus_", "--test-threads=1"],
            text=True,
            capture_output=True,
            timeout=120,
        )
        rows = dict(re.findall(r"^test (\w+) \.\.\. (ok|FAILED)$", result.stdout, re.M))
        failed = sorted(k for k in rows if rows[k] == "FAILED")
        report.writerow([label, result.returncode, len(rows), " ".join(failed)])
        sys.stdout.flush()
        if (
            len(rows) != 2
            or bool(old) != bool(failed)
            or result.returncode != (101 if failed else 0)
        ):
            raise RuntimeError(result.stdout + result.stderr)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        run(Path(root))
