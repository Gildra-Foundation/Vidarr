"""Compile and run the actual decision rule once per isolated source edit."""

import csv
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile

EDITS = [
    ("single", "initial < 2", "initial < 1"),
    ("offset", "initial.checked_mul(5)", "initial.checked_mul(4)"),
    ("short", "n <= 4 * initial", "n <= 2 * initial"),
    ("equal", "n <= 4 * initial", "n < 4 * initial"),
    ("lose_last", "last.unwrap_or(0)", "0"),
    ("capacity", "u32::try_from(total)", "u32::try_from(0)"),
    ("wrong_width", "3.3", "3.2"),
    ("changed_legacy", "3.2", "3.3"),
    ("no_check", "observed == n", "true"),
    ("all_depths", "observed == 2 * n || observed == 4 * n", "true"),
    ("no_short", "observed == 2 * n || ", ""),
    ("lost_final_check", "self.last == Some(observed)", "true"),
    ("too_many", "count > 5", "count > 6"),
    ("ignored_rivals", "margins.into_iter()", "margins.into_iter().take(1)"),
    ("always_refine", "Round::Check => projected", "Round::Check => Some(2 * n)"),
    ("stop_early", "if unresolved => self.last", "if unresolved => None"),
    ("always_final", "if unresolved => self.last", "if true => self.last"),
    ("loop", "_ => None", "_ => self.last"),
    ("claim_clear", "projected.is_some()", "false"),
]


def run():
    source = Path("selection/rounds.rs").read_text()
    before, tests = source.split("#[cfg(test)]")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow("case before after exit tests failed".split())
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        (root / "precision.rs").write_text(Path("selection/precision.rs").read_text())
        (root / "main.rs").write_text("mod precision; mod rounds;\n")
        for label, old, new in [("baseline", "", ""), *EDITS, ("restored", "", "")]:
            if old and before.count(old) != 1:
                raise ValueError(label)
            (root / "rounds.rs").write_text(
                before.replace(old, new) + "#[cfg(test)]" + tests
            )
            sp.run(
                [
                    "rustc",
                    "--edition=2021",
                    "-A",
                    "warnings",
                    "--test",
                    "main.rs",
                    "-o",
                    "run",
                ],
                cwd=root,
                check=True,
            )
            test = sp.run(
                ["./run", "--test-threads=1"],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=60,
            )
            rows = re.findall(r"^test (\S+) \.\.\. (ok|FAILED)$", test.stdout, re.M)
            failed = [name for name, state in rows if state == "FAILED"]
            writer.writerow(
                [label, old, new, test.returncode, len(rows), " ".join(failed)]
            )
            if (
                len(rows) != 7
                or bool(old) != bool(failed)
                or test.returncode != (101 if old else 0)
            ):
                raise ValueError((label, test.stdout))


if __name__ == "__main__":
    run()
