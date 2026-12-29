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
        "actor inputs shape workers trial method pilot short long short_models long_models union prepared vector_groups ratios contrasts positive_se pilot_peak pilot_live peak_bytes live_bytes rss_kib cpu_ns wall_ns pilot_sha256 ranking_sha256".split()
    )
    known = {}
    trial_workers = [(1, 2), (1, 1), (2, 2), (3, 2)]
    for trial, workers in trial_workers:
        for mode in ["varied", "tied"]:
            for name, path in PROFILES.items():
                for j, shape in enumerate(["alternating", "halves"]):
                    methods = ["shared", "split"]
                    if (trial + j + workers) % 2 == 0:
                        methods.reverse()
                    for method in methods:
                        raw = root / "rows.txt"
                        line = sp.check_output(
                            [exe, name, str(workers), mode, path, raw, shape, method],
                            text=True,
                        ).strip()
                        ratings = raw.read_bytes().splitlines(keepends=True)
                        raw.unlink()
                        if len(ratings) != 384 or "\n" in line:
                            raise ValueError((name, mode, workers, shape, method))
                        hashes = []
                        for key, rows in [
                            ((name, mode, "pilot"), ratings[:192]),
                            ((name, mode, shape), ratings[192:]),
                        ]:
                            data = b"".join(rows)
                            if known.setdefault(key, data) != data:
                                raise ValueError(
                                    (
                                        "changed ranking bytes",
                                        key,
                                        workers,
                                        trial,
                                        method,
                                    )
                                )
                            hashes.append(sha256(data).hexdigest())
                        writer.writerow(
                            [
                                name,
                                mode,
                                shape,
                                workers,
                                trial,
                                method,
                                *line.split(","),
                                *hashes,
                            ]
                        )
                        sys.stdout.flush()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        run(Path(work), Path(sys.argv[1]).resolve())
