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
        [*cmd, "--test", "tests/party.rs", "-o", test],
        check=True,
        env={**os.environ, "CARGO_BIN_EXE_retail-market": str(exe)},
    )
    edits = [
        (
            "hidden_runes",
            "!actor.excluded_omnium().is_empty() && !exclude_omnium",
            "false",
        ),
        (
            "wrong_audit",
            "self.traced(job, catalog, input.wearer, path)",
            "self.traced(job, catalog, Wearer::BloodElf81, path)",
        ),
        ("always_first", "&actors[i % count]", "&actors[0]"),
        ("first_market", ".find(|m| m.wearer() == input.wearer)", ".next()"),
        (
            "lost_runes",
            '"excluded_omnium":actor.excluded_omnium()',
            '"excluded_omnium":[]',
        ),
        (
            "drop_bonus_armor",
            "s.strength,s.armor,s.bonus_armor,",
            "s.strength,s.armor,0.,",
        ),
        (
            "force_thane",
            "branch: actor.branch(),",
            "branch: retail_formulas::fury::priority::Branch::Thane,",
        ),
        ("reuse_budget", "job.realm, input.wearer)", "job.realm, Wearer::BloodElf81)"),
        (
            "duplicate_flag",
            '== "--exclude-omnium" && !exclude_omnium',
            '== "--exclude-omnium"',
        ),
        ("skip_full", "market.exhaustive_stat_only(", "market.streamed_stat_only("),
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
