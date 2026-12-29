"""Compile isolated CLI edits against pinned release artifacts, then run real jobs."""

import csv
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile


def dependencies():
    data = sp.check_output(
        "cargo build --offline --locked --release --message-format=json".split()
    )
    libs = {}
    for line in data.splitlines():
        obj = json.loads(line)
        if obj["reason"] == "compiler-artifact":
            for path in obj["filenames"]:
                if path.endswith((".rlib", ".so", ".dylib", ".dll")):
                    libs[obj["target"]["name"]] = Path(path)
    flags = []
    for folder in sorted({p.parent for p in libs.values()}):
        flags += ["-L", f"dependency={folder}"]
    for name in ("serde_json", "sha2", "retail_formulas", "retail_market"):
        flags += ["--extern", f"{name}={libs[name]}"]
    return flags


def run(root):
    flags = dependencies()
    exe = root / "market"
    test = root / "test"
    cmd = ["rustc", "--edition=2021", *flags]
    sp.run(
        [*cmd, "--test", "tests/market.rs", "-o", test],
        check=True,
        env={**os.environ, "CARGO_BIN_EXE_retail-market": str(exe)},
    )
    edits = [
        ("skip", "let refined = check.unresolved();", "let refined = false;"),
        ("refine_all", "let refined = check.unresolved();", "let refined = true;"),
        (
            "wrong_output",
            "refinement_workers[i] = share;",
            "refinement_workers[i] = grants[i];",
        ),
        (
            "lost_worker",
            "workers,\n            resident,\n            |slot, share|",
            "1,\n            resident,\n            |slot, share|",
        ),
        (
            "half_reservation",
            "memory.request_bytes[*i]",
            "memory.request_bytes[*i] / 2",
        ),
        ("wrong_result", "results[i] = value;", "results[0] = value;"),
        ("reuse_first", "&pending[slot]", "&pending[0]"),
        ("pilot_size", ".checked_mul(4)", ".checked_mul(1)"),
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
            len(rows) != 3
            or set(rows) != known
            or bool(failed) != bool(old)
            or result.returncode != (101 if failed else 0)
        ):
            raise RuntimeError(result.stdout + result.stderr)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        run(Path(root))
