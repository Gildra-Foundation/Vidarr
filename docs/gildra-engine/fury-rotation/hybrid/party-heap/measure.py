"""One fresh process per maximum-size stat-only verification batch."""

from pathlib import Path
import runpy
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent
PARTS = HERE.parent
dependencies = runpy.run_path(str(PARTS / "refine-workers/mutations.py"))[
    "dependencies"
]
METER = (PARTS / "reservations/probe.rs").read_text().split("fn main() {")[0]
PROFILES = {
    "Elkardia": "../fury-poc/hero.simc",
    "MID1": "../fury-poc/inputs/MID1.simc",
    "MID2": "../fury-poc/inputs/MID2.simc",
}

with tempfile.TemporaryDirectory() as work:
    exe = Path(work) / "probe"
    sp.run(
        [
            "rustc",
            "-O",
            "-A",
            "unused-imports",
            "--edition=2021",
            *dependencies(),
            "-o",
            exe,
            "-",
        ],
        input=METER + (HERE / "solver.rs").read_text(),
        text=True,
        check=True,
    )
    print(
        "actor,workers,groups,candidates,solver_peak_bytes,solver_live_bytes",
        flush=True,
    )
    for workers, groups in [(1, 64), (8, 64), (8, 4096)]:
        for actor, profile in PROFILES.items():
            sp.run([exe, actor, str(workers), str(groups), profile], check=True)
