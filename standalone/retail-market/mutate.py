"""Compile directed mutations against the same Rust tests in a scratch tree."""

import csv
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


def mutate(module, sources, cases, count, skip="no_skips"):
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(("case", "before", "after", "exit", "status", "tests", "failed"))
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp)
        crate = base / "standalone/retail-market"
        (crate / "src").mkdir(parents=True)
        for link in [
            "apps",
            "packages",
            "standalone/retail-formulas",
            "standalone/fury-poc",
        ]:
            (base / link).symlink_to((Path("../..") / link).resolve())
        for name in ["Cargo.toml", "Cargo.lock", "captures.json"]:
            shutil.copy(name, crate)
        if Path("data").exists():
            (crate / "data").symlink_to(Path("data").resolve())
        (crate / "src/lib.rs").write_text(
            "".join(f"pub mod {src};\n" for src in sources)
        )
        for src in sources:
            shutil.copy(f"src/{src}.rs", crate / "src")
        path = crate / f"src/{module}.rs"
        code, tests = path.read_text().split("#[cfg(test)]", 1)
        expected = None
        survivors = []
        for name, old, new in [("baseline", "", ""), *cases, ("restored", "", "")]:
            if old and code.count(old) != 1:
                raise ValueError(f"{name}: ambiguous edit {old!r}")
            path.write_text(code.replace(old, new) + "#[cfg(test)]" + tests)
            run = subprocess.run(
                [
                    "cargo",
                    "test",
                    "--locked",
                    "--offline",
                    "--lib",
                    f"{module}::tests",
                    "--",
                    "--test-threads=1",
                    "--skip",
                    skip,
                ],
                cwd=crate,
                env=dict(
                    os.environ,
                    CARGO_TARGET_DIR=str(base / "target"),
                    CARGO_PROFILE_DEV_DEBUG="0",
                ),
                text=True,
                capture_output=True,
                timeout=300,
            )
            result = dict(
                re.findall(
                    rf"^test {module}::tests::(\w+) \.\.\. (ok|FAILED)$",
                    run.stdout,
                    re.M,
                )
            )
            failed = sorted(k for k in result if result[k] == "FAILED")
            if expected is None:
                expected = sorted(result)
            if (
                len(result) != count
                or sorted(result) != expected
                or run.returncode != (101 if failed else 0)
                or (not old and failed)
            ):
                raise RuntimeError(run.stdout + run.stderr)
            if old and not failed:
                survivors.append(name)
            status = "killed" if failed else ("survived" if old else "clean")
            out.writerow(
                (name, old, new, run.returncode, status, len(result), " ".join(failed))
            )
            sys.stdout.flush()
        if survivors:
            raise SystemExit(f"survivors: {survivors}")
