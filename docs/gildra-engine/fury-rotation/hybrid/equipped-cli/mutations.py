"""Build an isolated market CLI for each edit and run real subprocess tests."""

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
EDITS = [
    ("lose_receipts", "sources: r.sources,", "sources: Vec::new(),"),
    (
        "consume",
        'metadata["consumes_market_stock"] = json!(false);',
        'metadata["consumes_market_stock"] = json!(true);',
    ),
    ("shift_hash", "zip(hashes)", "zip(hashes.into_iter().rev())"),
    (
        "drop_hash",
        'format!("{:x}", Sha256::digest(profile.as_bytes()))',
        "String::new()",
    ),
    ("wrong_actor", "&actors[i % count]", "&actors[0]"),
    (
        "remove_exclusion",
        "Actor::request(s, exclude_omnium)",
        "Actor::request(s, false)",
    ),
    (
        "stock_or_copy",
        'metadata["owned_variants"] = json!(input.sources);',
        'metadata["owned_variants"] = json!([]);',
    ),
]


def run(test_path, edits, count):
    source = Path("src/main.rs").read_text()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["case", "exit", "tests", "failed"])
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / "retail-market"
        test = Path(work) / "test"
        cmd = ["rustc", "--edition=2021", *dependencies()]
        sp.run(
            [*cmd, "--test", test_path, "-o", test],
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
            rows = dict(
                re.findall(r"^test (\w+) \.\.\. (ok|FAILED)$", run.stdout, re.M)
            )
            if known is None:
                known = set(rows)
            failed = sorted(k for k in rows if rows[k] == "FAILED")
            writer.writerow([name, run.returncode, len(rows), " ".join(failed)])
            sys.stdout.flush()
            if (
                len(rows) != count
                or set(rows) != known
                or bool(failed) != bool(old)
                or run.returncode != (101 if failed else 0)
            ):
                raise ValueError(run.stdout + run.stderr)


if __name__ == "__main__":
    run("tests/equipment.rs", EDITS, 2)
