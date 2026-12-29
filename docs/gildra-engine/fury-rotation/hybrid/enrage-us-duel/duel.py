"""Build the dwarf test on the pinned Enrage experiment, or run it once."""

import os
from pathlib import Path
import runpy
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "enrage-duel"
sys.path.insert(0, str(BASE))
import pair


def build(tree):
    os.environ["CARGO_TARGET_DIR"] = str(tree / "target")
    os.chdir(tree / "tree/standalone/retail-market")
    deps = runpy.run_path(str(HERE.parent / "refine-workers/mutations.py"))[
        "dependencies"
    ]()
    with tempfile.TemporaryDirectory() as work:
        with (HERE / "dwarf.patch").open("rb") as patch:
            sp.run(
                ["patch", "-o", "dwarf.rs", BASE / "check.rs"],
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
                Path(work) / "dwarf.rs",
                "-o",
                tree / "dwarf",
            ],
            check=True,
        )


if __name__ == "__main__":
    if sys.argv[1] == "--build":
        build(Path(sys.argv[2]).resolve())
    else:
        pair.PROFILE = (
            HERE.parent / "independent-market/inputs/Independent-90-dwarf.simc"
        )
        pair.run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
