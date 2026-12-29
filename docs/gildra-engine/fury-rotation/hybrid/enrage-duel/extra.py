"""Compile only the follow-up with the same pinned artifacts as check.rs."""

import os
from pathlib import Path
import runpy
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent


def build(tree):
    os.environ["CARGO_TARGET_DIR"] = str(tree / "target")
    os.chdir(tree / "tree/standalone/retail-market")
    deps = runpy.run_path(str(HERE.parent / "refine-workers/mutations.py"))[
        "dependencies"
    ]()
    with tempfile.TemporaryDirectory() as work:
        with (HERE / "extra.patch").open("rb") as patch:
            sp.run(
                ["patch", "-o", "extra.rs", HERE / "check.rs"],
                cwd=work,
                stdin=patch,
                check=True,
            )
        sp.run(
            [
                "rustc",
                "--edition=2021",
                "-O",
                *deps,
                Path(work) / "extra.rs",
                "-o",
                tree / "extra",
            ],
            check=True,
        )


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
