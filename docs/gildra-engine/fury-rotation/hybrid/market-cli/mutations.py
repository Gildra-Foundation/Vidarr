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
    (
        "scope",
        '"complete_market":false,"jobs":results',
        '"complete_market":true,"jobs":results',
    ),
    ("seed", "seed: self.seed,", "seed: self.seed + 1,"),
    ("budget", "budget > intake::MAX_COPPER", "budget > u64::MAX"),
    ("identity", "m.id(r.index)", "r.index"),
    ("freeze", '"frozen.json"', '"other.json"'),
    ("refinement", "let refined = check.unresolved();", "let refined = false;"),
    ("groups", ".checked_mul(4)", ".checked_mul(2)"),
    ("purchase", "leader==0", "leader!=0"),
    (
        "profile",
        "load_static(&profile)",
        'load_static(include_str!("../../fury-poc/hero.simc"))',
    ),
]
out = csv.writer(sys.stdout, lineterminator="\n")
out.writerow(("name", "exit", "tests", "failed"))
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    work = root / "standalone/retail-market"
    work.mkdir(parents=True)
    for link in [
        "apps",
        "packages",
        "standalone/retail-formulas",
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
            "cargo test --locked --offline --release --test market -- --test-threads=1".split(),
            cwd=work,
            env=dict(os.environ, CARGO_TARGET_DIR=str(root / "target")),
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
            len(cases) != 3
            or expected != set(cases)
            or bool(old) != bool(failed)
            or result.returncode != (101 if failed else 0)
        ):
            raise RuntimeError(result.stdout + result.stderr)
