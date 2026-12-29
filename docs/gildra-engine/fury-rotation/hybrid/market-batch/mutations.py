"""Run from standalone/retail-market. Mutate a temporary executable only."""

import csv
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

CASES = [
    ("profile_index", "&actors[i % count]", "&actors[0]"),
    ("market_index", "&jobs[i / count]", "&jobs[i % jobs.len()]"),
    ("omit_extra", "profiles.push(value)", "{ let _ = value; }"),
    ("profile_limit", "profile.len() as u64 > MAX", "false"),
    ("confirmation_budget", "Mode::Plate { 5 }", "Mode::Plate { 4 }"),
    ("default_budget", ".unwrap_or(256)", ".unwrap_or(128)"),
    (
        "queue_budget",
        "mode == Mode::Control, workers, limit",
        "mode == Mode::Control, workers, limit.saturating_mul(2)",
    ),
    (
        "serial",
        "        resident,\n        |i, share|",
        "        usize::min(resident, 1),\n        |i, share|",
    ),
    (
        "trace",
        "if self.mode == Mode::Audit {\n            traced",
        "if false {\n            traced",
    ),
    (
        "key",
        "self.markets[&(job.snapshot, job.realm, job.budget)]",
        "self.markets[&(job.snapshot, job.realm, 12500000)]",
    ),
    ("preparations", "preparations += 1", "preparations += count"),
    (
        "retained",
        "retained += prepared.retained_bytes()",
        "retained += 0 * prepared.retained_bytes()",
    ),
]
out = csv.writer(sys.stdout, lineterminator="\n")
out.writerow(("name", "exit", "tests", "failed"))
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    work = root / "standalone/retail-market"
    work.mkdir(parents=True)
    shutil.copytree(
        "../retail-formulas",
        work.parent / "retail-formulas",
        ignore=shutil.ignore_patterns("target", "tests", "examples", "__pycache__"),
    )
    for link in [
        "apps",
        "docs",
        "packages",
        "standalone/fury-poc",
        "standalone/retail-market/data",
    ]:
        (root / link).symlink_to((Path("../..") / link).resolve())
    for name in ["Cargo.toml", "Cargo.lock", "captures.json"]:
        shutil.copy(name, work)
    for name in ["tests", "src"]:
        shutil.copytree(name, work / name)
    source = work / "src/main.rs"
    base = source.read_text()
    expected = None
    for name, old, new in [("baseline", "", ""), *CASES, ("restored", "", "")]:
        if old and base.count(old) != 1:
            raise ValueError(f"{name}: ambiguous edit")
        source.write_text(base.replace(old, new))
        result = subprocess.run(
            "cargo test --locked --offline --release --test market_batch -- --test-threads=1".split(),
            cwd=work,
            env=dict(
                os.environ,
                CARGO_TARGET_DIR=str(root / "target"),
                CARGO_PROFILE_RELEASE_INCREMENTAL="true",
            ),
            text=True,
            capture_output=True,
            timeout=300,
        )
        cases = dict(
            re.findall(r"^test (\w+) \.\.\. (ok|FAILED)$", result.stdout, re.M)
        )
        if expected is None:
            expected = set(cases)
        failed = sorted(k for k in cases if cases[k] == "FAILED")
        out.writerow([name, result.returncode, len(cases), " ".join(failed)])
        sys.stdout.flush()
        if (
            len(cases) != 5
            or expected != set(cases)
            or bool(old) != bool(failed)
            or result.returncode != (101 if failed else 0)
        ):
            raise RuntimeError(result.stdout + result.stderr)
