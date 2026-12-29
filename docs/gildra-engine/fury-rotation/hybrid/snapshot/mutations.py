"""Run from standalone/retail-market. Only a temporary module is changed."""

import csv
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

cases = [
    ("manifest", "sha256(raw) != trusted", "false"),
    (
        "source_time",
        "file.source_updated_at != manifest.files[0].source_updated_at",
        "false",
    ),
    ("source_id", "!ids.insert(file.id)", "(!ids.insert(file.id) && false)"),
    ("limit", "as u64 > limit", "as u64 >= limit"),
    ("realm", "sha256(&bytes) != info.digest", "false"),
    ("count", "auctions.len() != info.rows", "false"),
    ("unique", "!seen.insert(row.id)", "(!seen.insert(row.id) && false)"),
    ("quantity", "self.quantity > 0", "true"),
    ("buyout", "self.buyout != Some(0)", "true"),
    ("item", "i.id > 0", "true"),
    ("bonus", "(1..=1_000_000)", "(0..=1_000_000)"),
    ("modifier", "m.value >= 0", "true"),
    (
        "filter",
        "for auction in auctions {",
        "for auction in auctions.into_iter().skip(1) {",
    ),
]
out = csv.writer(sys.stdout, lineterminator="\n")
out.writerow(("case", "before", "after", "exit", "status", "tests", "failed"))
src = Path("src/snapshot.rs")
original = src.read_text()
prefix, tests = original.split("#[cfg(test)]")
with tempfile.TemporaryDirectory() as root:
    build = Path(root) / "standalone/retail-market"
    (build / "src").mkdir(parents=True)
    (Path(root) / "apps").symlink_to(Path("../../apps").resolve())
    (build.parent / "retail-formulas").symlink_to(Path("../retail-formulas").resolve())
    for name in ("Cargo.toml", "Cargo.lock"):
        shutil.copy(name, build / name)
    (build / "src/lib.rs").write_text("pub mod snapshot;\n")
    expected = None
    for name, old, new in [("baseline", "", ""), *cases, ("restored", "", "")]:
        if old and prefix.count(old) != 1:
            raise RuntimeError(old)
        (build / src).write_text(prefix.replace(old, new) + "#[cfg(test)]" + tests)
        run = subprocess.run(
            "cargo test --locked --offline --release --lib snapshot::tests -- --test-threads=1".split(),
            cwd=build,
            env=dict(
                os.environ, TMPDIR=root, CARGO_TARGET_DIR=str(Path(root) / "target")
            ),
            text=True,
            capture_output=True,
            timeout=240,
        )
        results = dict(
            re.findall(
                r"^test snapshot::tests::(\w+) \.\.\. (ok|FAILED)$", run.stdout, re.M
            )
        )
        failed = sorted(k for k in results if results[k] == "FAILED")
        if expected is None:
            expected = sorted(results)
        if (
            len(results) != 3
            or expected != sorted(results)
            or run.returncode != (101 if failed else 0)
            or (not old and failed)
        ):
            raise RuntimeError(run.stdout + run.stderr)
        status = "killed" if failed else ("survived" if old else "clean")
        out.writerow(
            (name, old, new, run.returncode, status, len(results), " ".join(failed))
        )
        sys.stdout.flush()
