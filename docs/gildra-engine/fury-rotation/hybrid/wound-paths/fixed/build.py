"""Build the same hybrid with only its health schedule fixed at the 15% band."""

import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

root = Path.cwd()
dest = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as work:
    crate = Path(work) / root.name
    shutil.copytree(
        root,
        crate,
        ignore=shutil.ignore_patterns("target", "__pycache__", "tests", "examples"),
    )
    schedule = crate / "fury/rotation/hybrid/health.rs"
    original = schedule.read_text()
    old = """        let t = u128::from(length);
        Ok(Self {
            length,
            at_35: (13 * t).div_ceil(20) as u64,
            below_35: (13 * t / 20 + 1) as u64,
            at_20: (4 * t).div_ceil(5) as u64,
        })"""
    if original.count(old) != 1:
        raise ValueError("unexpected health code")
    schedule.write_text(
        original.replace(
            old, "        Ok(Self { length, at_35:0, below_35:0, at_20:0 })"
        )
    )
    target = Path(work) / "target"
    sp.run(
        [
            "cargo",
            "build",
            "--offline",
            "--locked",
            "--lib",
            "--release",
            "--features",
            "slayer-audit",
        ],
        check=True,
        cwd=crate,
        env={**os.environ, "CARGO_TARGET_DIR": str(target)},
    )
    shutil.copyfile(target / "release/libretail_formulas.rlib", dest)
