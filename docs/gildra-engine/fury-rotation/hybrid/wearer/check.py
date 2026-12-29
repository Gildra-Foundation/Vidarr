"""Recompute the aggregate table from stored probe and compilation records."""

import csv
from pathlib import Path
from statistics import median
import sys

from compare import audit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[4] / "standalone/retail-market"))
from verify_market import require, campaign


def read(name):
    with (HERE / f"{name}.csv").open() as f:
        return list(csv.DictReader(f))


audit((HERE / "counts.csv").read_bytes())
counts = read("counts")
for wearer in ("BloodElf81", "Pandaren90", "Dwarf90"):
    rows = [r for r in counts if r["wearer"] == wearer]
    print(
        wearer,
        *(
            sum(int(r[k]) for r in rows)
            for k in ("rows", "accepted", "race", "faction")
        ),
    )

cases = read("time")
catalogs = {r["capture"] for r in counts}
for key, data, names in [
    ("time", cases, {None}),
    ("memory", read("memory"), catalogs),
]:
    expected = {
        (str(i), m, n) for i in [1, 2, 3] for m in ["shared", "separate"] for n in names
    }
    require(
        len(data) == len(expected)
        and expected == {(r["repeat"], r["mode"], r.get("capture")) for r in data},
        key,
    )
    if key == "memory":
        require(
            all(
                0 < int(r["retained"]) <= 2 << 20
                and int(r["retained"]) <= int(r["load_peak"]) <= 32 << 20
                for r in data
            ),
            "allocation",
        )
        print(
            "peak",
            max(int(r["load_peak"]) for r in data),
            "retained",
            max(int(r["retained"]) for r in data),
        )

times = {}
for mode in ("shared", "separate"):
    rows = [r for r in cases if r["mode"] == mode]
    wall = [float(r["wall_s"]) for r in rows]
    cpu = [float(r["user_s"]) + float(r["sys_s"]) for r in rows]
    peak = max(int(r["peak_kib"]) for r in rows) / 1024
    times[mode] = median(wall)
    print(
        f"{mode} {times[mode]:.3f} [{min(wall):.3f}, {max(wall):.3f}] CPU {median(cpu):.3f} RSS {peak:.2f} MiB"
    )
print(f"speedup {times['separate'] / times['shared']:.3f}")
print("detected", campaign(read("mutations"), 17, 3))
