"""Add the Enrage prefilter to a clean copy of the documented engine revision."""

from pathlib import Path
import runpy
import subprocess as sp
import sys
import os

HERE = Path(__file__).resolve().parent
REV = "c6de255016b775cbb3b573ae227f44c2b0eb9ac1"


def prepare(work):
    tree = work / "tree"
    tree.mkdir(parents=True)
    root = Path("../..").resolve()
    archive = sp.check_output(
        [
            "git",
            "archive",
            REV,
            "standalone/retail-formulas",
            "standalone/retail-market",
            "standalone/fury-poc",
            "packages/gear-core/mid2_sets.rs",
            "packages/gear-core/retail_equip.rs",
        ],
        cwd=root,
    )
    sp.run(["tar", "-xf", "-", "-C", tree], input=archive, check=True)


def build(work):
    os.environ["CARGO_TARGET_DIR"] = str(work / "target")
    method = Path("../retail-formulas/fury/static_priority/enrage.rs").read_bytes()
    os.chdir(work / "tree/standalone/retail-market")
    src = Path("../retail-formulas/fury/static_priority.rs")
    src.write_bytes(
        sp.check_output(
            [
                "git",
                "show",
                REV + ":standalone/retail-formulas/fury/static_priority.rs",
            ],
            cwd=HERE,
        )
        + b"\nmod enrage;\n"
    )
    src.with_suffix("").mkdir(exist_ok=True)
    (src.with_suffix("") / "enrage.rs").write_bytes(method)
    deps = runpy.run_path(str(HERE.parent / "refine-workers/mutations.py"))[
        "dependencies"
    ]()
    sp.run(
        [
            "rustc",
            "--edition=2021",
            "-O",
            *deps,
            HERE / "compare.rs",
            "-o",
            work / "compare",
        ],
        check=True,
    )


if __name__ == "__main__":
    work = Path(sys.argv[1]).resolve()
    if not (work / "tree").exists():
        prepare(work)
    build(work)
