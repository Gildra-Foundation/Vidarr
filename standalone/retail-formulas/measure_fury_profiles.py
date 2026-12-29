"""Record six cold stat-only inputs, then compare the three unchanged Rust controls."""

import argparse
import csv
from hashlib import sha256
from math import isfinite
from pathlib import Path
from measure_hybrid_scaling import measure, PARAMS
from measure_fury_static_screen import require

ROOT = Path(__file__).resolve().parent
HYBRID = ROOT.parents[1] / "docs/gildra-engine/fury-rotation/hybrid"
ACTORS = ROOT.parent / "fury-poc"
CASES = {
    "Elkardia": ACTORS / "hero.simc",
    "MID1": ACTORS / "inputs/MID1.simc",
    "MID2": ACTORS / "inputs/MID2.simc",
    **{f"build{i}": HYBRID / f"profile/choices/build{i}.simc" for i in range(1, 4)},
}
RUNS = ("case", "workers", "input_sha256", "output_sha256", *PARAMS)


def actor(case):
    return case if case.startswith("MID") else "Elkardia"


def seed(case):
    return "510071" if actor(case) == "Elkardia" else "510061"


def record(exe, folder):
    exe = exe.resolve(strict=True)
    folder.mkdir()
    with (folder / "timings.csv").open("x", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(RUNS)
        for workers in (1, 8):
            for case, path in CASES.items():
                data, usage = measure(
                    [exe, actor(case), path, str(workers), seed(case), "1024"]
                )
                saved = folder / f"{case}.tsv"
                if workers == 1:
                    saved.write_bytes(data)
                require(saved.read_bytes() == data, ("parallel drift", case))
                writer.writerow(
                    [
                        case,
                        workers,
                        sha256(path.read_bytes()).hexdigest(),
                        sha256(data).hexdigest(),
                        *(usage[k] for k in PARAMS),
                    ]
                )


def check(folder):
    with (folder / "timings.csv").open() as f:
        rows = csv.DictReader(f)
        require(tuple(rows.fieldnames) == RUNS, "columns")
        schedule = [(str(n), key) for n in (1, 8) for key in CASES]
        for (workers, key), row in zip(schedule, rows, strict=True):
            require((row["case"], row["workers"]) == (key, workers), key)
            require(
                row["input_sha256"] == sha256(CASES[key].read_bytes()).hexdigest(), key
            )
            require(
                row["output_sha256"]
                == sha256((folder / f"{key}.tsv").read_bytes()).hexdigest(),
                key,
            )
            require(
                all(isfinite(float(row[k])) and float(row[k]) >= 0 for k in PARAMS)
                and int(row["max_rss_kib"]) > 0
                and float(row["wall_s"]) > 0,
                key,
            )
    controls = {}
    for path in ("thane-thunder", "slayer-choices"):
        with (HYBRID / path / "catalog.tsv").open() as f:
            for row in csv.DictReader(f, delimiter="\t"):
                if row["entry"] == "0":
                    controls[row["profile"]] = row
    require(set(controls) == {"Elkardia", "MID1", "MID2"}, "controls")
    for key in CASES:
        with (folder / f"{key}.tsv").open() as f:
            (row,) = csv.DictReader(f, delimiter="\t")
        mid = key.startswith("MID")
        require(
            (row["profile"], row["seed"], row["groups"])
            == (actor(key), seed(key), "1024"),
            key,
        )
        require(
            (row["entries"], row["branch"], row["level"])
            == (("75", "Slayer", "90") if mid else ("70", "Thane", "81")),
            key,
        )
        require(
            row["excluded_omnium"]
            == (
                "136822@1,136823@1,136817@1,136818@1,136814@1" if key == "MID2" else ""
            ),
            key,
        )
        require(row["item_effects"] == row["sets"] == "off", key)
        require(
            all(isfinite(float(row[k])) and float(row[k]) > 0 for k in ("dps", "se")),
            key,
        )
        if key in controls:
            for col in ("entries", "seed", "groups", "dps", "se"):
                require(row[col] == controls[key][col], (key, col))
        print(key, row["dps"], row["se"], "matched" if key in controls else "choice")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--record", type=Path, metavar="FURY_PROFILE")
    args = parser.parse_args()
    if args.record:
        record(args.record, args.folder)
    check(args.folder)
