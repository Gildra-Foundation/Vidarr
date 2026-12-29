"""One Linux process per profile, scenario and worker grant."""

import csv
from hashlib import sha256
from pathlib import Path
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
METER = (HERE.parent / "reservations/probe.rs").read_text().split("fn main() {")[0]
# This harness links only the formula library. Keep the allocator unchanged.
METER = "\n".join(
    line for line in METER.splitlines() if not line.startswith("use retail_market::")
)
PROFILES = {
    "Elkardia": "../fury-poc/hero.simc",
    "MID1": "../fury-poc/inputs/MID1.simc",
    "MID2": "../fury-poc/inputs/MID2.simc",
}


def run(root, lib):
    exe = root / "measure"
    sp.run(
        [
            "rustc",
            "-O",
            "-A",
            "unused-imports",
            "--edition=2021",
            "--extern",
            f"retail_formulas={lib}",
            "-o",
            exe,
            "-",
        ],
        input=METER + "\n" + (HERE / "solver.rs").read_text(),
        text=True,
        check=True,
    )
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        "actor inputs workers groups lists candidates rows ratios contrasts positive_se peak_bytes live_bytes sha256".split()
    )
    hashes = {}
    for workers in [1, 2]:
        for mode in ["varied", "tied"]:
            for name, path in PROFILES.items():
                raw = root / f"{name}-{workers}-{mode}.txt"
                lines = sp.check_output(
                    [exe, name, str(workers), mode, path, raw], text=True
                ).splitlines()
                ratings = raw.read_bytes().splitlines(keepends=True)
                if len(ratings) != 384 or len(lines) != 2:
                    raise ValueError(raw)
                for j, groups in enumerate([32, 256]):
                    rows = ratings[192 * j : 192 * (j + 1)]
                    if not all(row.startswith(f"{groups} ".encode()) for row in rows):
                        raise ValueError(groups)
                    digest = sha256(b"".join(rows)).hexdigest()
                    key = (name, mode, groups)
                    if hashes.setdefault(key, digest) != digest:
                        raise ValueError(("changed ratings", key))
                    writer.writerow([*lines[j].split(","), digest])
                    sys.stdout.flush()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        run(Path(work), Path(sys.argv[1]).resolve())
