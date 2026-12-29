"""Compile one source substitution at a time in a throwaway retail-market tree."""

import csv
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

BIT = "1u64 << wearer.index()"
VISITS = [
    ("wrap_cache", "intake", BIT, "1u64 << (wearer.index() % 16)"),
    ("low_bits", "intake", BIT, "1u64 << (wearer.index() % 15)"),
    ("last_alias", "intake", BIT, "1u64 << wearer.index().min(30)"),
    ("replace", "intake", "c.seen |= bit;", "c.seen = bit;"),
    ("repeat", "intake", "c.seen & bit == 0", "true"),
    ("lost_visit", "intake", "c.seen & bit == 0", "false"),
    ("empty_marks", "intake", "c.seen |= bit;", "c.seen |= 0;"),
    (
        "reject_only",
        "intake",
        "c.seen & bit == 0",
        "c.result.is_ok() && c.seen & bit == 0",
    ),
]


def run(edits):
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        crate = root / "standalone/retail-market"
        shutil.copytree("src", crate / "src")
        for f in ("Cargo.toml", "Cargo.lock", "captures.json"):
            shutil.copy(f, crate)
        (crate / "data").symlink_to(Path("data").resolve())
        for item in (
            "apps",
            "packages",
            "standalone/fury-poc",
            "standalone/retail-formulas",
        ):
            (root / item).symlink_to((Path("../..") / item).resolve())
        out = csv.writer(sys.stdout, lineterminator="\n")
        out.writerow("case source before after exit status tests failed".split())
        expected = None
        survivors = []
        for case, module, old, new in [
            ("baseline", "", "", ""),
            *edits,
            ("restored", "", "", ""),
        ]:
            if module:
                path = crate / f"src/{module}.rs"
                original = path.read_text()
                code, tests = original.split("#[cfg(test)]", 1)
                if code.count(old) != 1:
                    raise ValueError(f"{case}: bad edit")
                path.write_text(code.replace(old, new) + "#[cfg(test)]" + tests)
            p = subprocess.run(
                [
                    "cargo",
                    "test",
                    "--locked",
                    "--offline",
                    "--lib",
                    "identities::",
                    "--",
                    "--test-threads=1",
                ],
                cwd=crate,
                text=True,
                capture_output=True,
                timeout=300,
            )
            if module:
                path.write_text(original)
            results = dict(
                re.findall(
                    r"^test ((?:intake|catalog)::identities::\w+) \.\.\. (ok|FAILED)$",
                    p.stdout,
                    re.M,
                )
            )
            if expected is None:
                expected = results.keys()
            failed = sorted(k for k, v in results.items() if v == "FAILED")
            if (
                len(results) != 5
                or results.keys() != expected
                or p.returncode != (101 if failed else 0)
                or (not old and failed)
            ):
                raise RuntimeError(p.stdout + p.stderr)
            if old and not failed:
                survivors.append(case)
            status = "killed" if failed else "survived" if old else "clean"
            out.writerow(
                [
                    case,
                    module,
                    old,
                    new,
                    p.returncode,
                    status,
                    len(results),
                    " ".join(failed),
                ]
            )
            sys.stdout.flush()
        if survivors:
            raise ValueError(survivors)


if __name__ == "__main__":
    run(VISITS)
