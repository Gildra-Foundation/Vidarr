"""Compile independent temporary copies of the Rust audit fixture builder."""

import csv
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile

from run import compiler, HERE

MUTATIONS = [
    ("race", "fields[..3] == [-1, -1, -1]", "true"),
    ("faction", "fields[9] & 3 == 0", "fields[9] & 1 == 0"),
    ("missing_skill", "fields[3..8] == [0; 5]", "true"),
    ("set", "fields[10..12] == [0, 0]", "true"),
    ("class_versions", "pair[0] != pair[1]", "false"),
    ("field_versions", "f[0] != f[1]", "false"),
    ("stack", "    quantity == 1", "    quantity != 0"),
    ("plate", "[4, 4, 1 | 3 | 5..=10 | 20]", "[4, _, 1 | 3 | 5..=10 | 20]"),
    ("one_hand", "6 | 8, 17]", "6 | 8, 13 | 17]"),
    ("no_strength", "17] => stats[0] > 0", "17] => true"),
    ("repeated_id", "!ids.contains(&t.id)", "true"),
    ("double_stock", "!lots.contains(&t.lot)", "true"),
    (
        "unstable",
        "(t.price, u64::MAX - t.level, t.lot)",
        "(t.price, u64::MAX - t.level, 0)",
    ),
    (
        "wrong_priority",
        "(u64::MAX - t.level, t.price, t.lot)",
        "(t.level, t.price, t.lot)",
    ),
]


def run(root):
    prefix, tests = (HERE / "scan.rs").read_text().split("#[cfg(test)]")
    cmd = compiler()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow("mutation exit tests failed".split())
    known = None
    for case, old, new in [("baseline", "", ""), *MUTATIONS, ("restored", "", "")]:
        if old and prefix.count(old) != 1:
            raise ValueError(old)
        code = prefix.replace(old, new) + "#[cfg(test)]" + tests
        src = root / "scan.rs"
        exe = root / "test"
        src.write_text(code)
        sp.run([*cmd, "--test", src, "-o", exe], check=True, timeout=60)
        result = sp.run(
            [exe, "--test-threads=1"], capture_output=True, text=True, timeout=20
        )
        rows = dict(re.findall(r"^test (\S+) \.\.\. (ok|FAILED)$", result.stdout, re.M))
        if known is None:
            known = set(rows)
        failed = " ".join(sorted(k for k in rows if rows[k] == "FAILED"))
        writer.writerow([case, result.returncode, len(rows), failed])
        if (
            len(rows) != 3
            or set(rows) != known
            or result.returncode != (101 if old else 0)
            or bool(failed) != bool(old)
        ):
            raise ValueError(result.stdout + result.stderr)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        run(Path(work))
