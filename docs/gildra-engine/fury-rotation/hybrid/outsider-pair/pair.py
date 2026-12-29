"""Compile or measure the six-way diagnostic or the independent duel."""

from pathlib import Path
import runpy
import subprocess as sp
import sys
import csv
from hashlib import sha256

HERE = Path(__file__).resolve().parent
PROFILE = HERE.parent / "independent-market/inputs/Independent-81-blood_elf.simc"
sys.path.insert(0, str(Path("../retail-formulas").resolve()))
from measure_hybrid_scaling import measure


def build(exe, duel):
    deps = runpy.run_path(str(HERE.parent / "refine-workers/mutations.py"))[
        "dependencies"
    ]()
    sp.run(
        [
            "rustc",
            "--edition=2021",
            "-O",
            *deps,
            *(["--cfg", "duel"] if duel else []),
            str(HERE / "check.rs"),
            "-o",
            str(exe),
        ],
        check=True,
    )


def run(exe, out):
    out.mkdir()
    raw, cost = measure(
        [
            str(exe),
            str(Path("data").resolve()),
            str(Path("../../apps/web/tests/auction/completion/fixtures").resolve()),
            str(PROFILE),
            "8",
        ]
    )
    (out / "rows.jsonl").write_bytes(raw)
    with (out / "time.csv").open("x") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow("workers wall_s user_s sys_s rss_kib digest".split())
        writer.writerow([8, *cost.values(), sha256(raw).hexdigest()])


if __name__ == "__main__":
    exe = Path(sys.argv[1]).resolve()
    if len(sys.argv) == 2 or sys.argv[2] == "--duel":
        build(exe, len(sys.argv) > 2)
    else:
        run(exe, Path(sys.argv[2]))
