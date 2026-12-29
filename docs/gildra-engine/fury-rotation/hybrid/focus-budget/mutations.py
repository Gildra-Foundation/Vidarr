"""Compile individual edits to the real Rust rule, always with the original tests."""

from pathlib import Path
import tempfile
import csv
import subprocess as sp
import sys
import re

EDITS = [
    ("implicit", "focus: false", "focus: true"),
    ("two_looks", "if self.last.is_none()", "if false"),
    ("no_focus", "focus: true", "focus: false"),
    ("no_opt_in", "if !self.focus", "if false"),
    ("no_enabled", "if !self.focus", "if self.focus"),
    ("narrow", "self.width(), [(lead, se)]", "3.2, [(lead, se)]"),
    ("swap", "[(lead, se)]", "[(se, lead)]"),
    ("no_noise", "[(lead, se)]", "[(lead, 0.)]"),
    ("no_lead", "[(lead, se)]", "[(0., se)]"),
    ("reverse", "[(lead, se)])?.is_some()", "[(lead, se)])?.is_none()"),
    ("bad_se", "[(lead, se)]", "[(lead, se.abs())]"),
    ("bad_lead", "[(lead, se)]", "[(lead.abs(), se)]"),
]


def run(root):
    (root / "check.rs").write_text("mod precision; mod rounds;\n")
    (root / "precision.rs").write_bytes(Path("selection/precision.rs").read_bytes())
    code, tests = Path("selection/rounds.rs").read_text().split("#[cfg(test)]")
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(["case", "exit", "failed"])
    for label, old, new in [("baseline", "", ""), *EDITS, ("restored", "", "")]:
        if old and code.count(old) != 1:
            raise ValueError(label)
        (root / "rounds.rs").write_text(code.replace(old, new) + "#[cfg(test)]" + tests)
        sp.run(
            [
                "rustc",
                "--edition=2021",
                "-A",
                "warnings",
                "--test",
                "check.rs",
                "-o",
                "check",
            ],
            cwd=root,
            check=True,
        )
        p = sp.run(
            ["./check", "--test-threads=1"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=30,
        )
        rows = re.findall(r"^test (\S+) \.\.\. (ok|FAILED)$", p.stdout, re.M)
        fail = [name for name, status in rows if status == "FAILED"]
        out.writerow([label, p.returncode, " ".join(fail)])
        if (
            len(rows) != 9
            or bool(fail) != bool(old)
            or p.returncode != (101 if fail else 0)
        ):
            raise RuntimeError(p.stdout)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        run(Path(work))
