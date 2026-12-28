"""Measure the same cold Rust shortlist and full jobs on all three static profiles."""

import csv
from hashlib import sha256
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from measure_fury_storm_wounds import following_seed
from measure_hybrid_scaling import measure, PARAMS

ROOT = Path(__file__).resolve().parents[2] / "docs/gildra-engine/fury-rotation/hybrid"
SLAYER = ROOT / "slayer-haste/sources/verify"
THANE = ROOT / "thane-selection/verify"
HEADER = ["profile", "mode", "trial", "workers", "seed", *PARAMS, "sha256"]


def jobs():
    for trial, (slayer, thane) in enumerate(
        zip((511307, 616393, 717427), (545033, 545063, 545087)), 1
    ):
        for profile in ("MID1", "MID2", "Elkardia"):
            seed = thane if profile == "Elkardia" else slayer
            for mode in (("pick", "full") if trial % 2 else ("full", "pick")):
                yield [
                    profile,
                    mode,
                    trial,
                    4,
                    following_seed(seed, 512) if mode == "full" else seed,
                ]


def run(binary, output):
    with output.open("x", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(HEADER)
        for job in jobs():
            profile, mode, trial, workers, seed = job
            full = mode == "full"
            with TemporaryDirectory() as work:
                if profile == "Elkardia":
                    command = [
                        binary / "fury_thane_verify",
                        "full" if full else "paired",
                        str(seed),
                        str(workers),
                    ]
                    data, stats = measure(
                        command + (["4096"] if full else ["512", "4096"])
                    )
                else:
                    dest = Path(work) / "rows"
                    command = [
                        binary / "fury_slayer_verify",
                        profile,
                        str(seed),
                        str(workers),
                        dest,
                    ]
                    _, stats = measure(
                        command + (["full"] if full else []) + ["haste", "distributed"]
                    )
                    names = ["full.tsv"] if full else ["screen.tsv", "verify.tsv"]
                    data = b"".join((dest / name).read_bytes() for name in names)
            writer.writerow(
                [*job, *(stats[k] for k in PARAMS), sha256(data).hexdigest()]
            )
            out.flush()
            print(*job, stats["wall_s"], flush=True)


def check(output):
    from math import isfinite

    hashes = {}
    for mode in ("full", "pick"):
        path = SLAYER / (
            "full-measurements.csv" if mode == "full" else "measurements.csv"
        )
        with path.open() as src:
            for r in csv.DictReader(src):
                if r["trial"] in ("1", "2", "3"):
                    hashes[r["profile"], mode, r["trial"]] = r["sha256"]
        for i in ("1", "2", "3"):
            name = "full" if mode == "full" else "paired"
            hashes["Elkardia", mode, i] = sha256(
                (THANE / f"{name}-{i}.tsv").read_bytes()
            ).hexdigest()
    stats = {}
    with output.open() as src:
        reader = csv.reader(src)
        if next(reader) != HEADER:
            raise ValueError("header")
        for job, row in zip(jobs(), reader, strict=True):
            if (
                len(row) != len(HEADER)
                or row[:5] != list(map(str, job))
                or row[-1] != hashes[tuple(row[:3])]
            ):
                raise ValueError(job)
            wall, user, sys_cpu, rss = map(float, row[5:-1])
            if (
                not all(isfinite(x) and x >= 0 for x in (wall, user, sys_cpu, rss))
                or min(wall, user + sys_cpu, rss) <= 0
            ):
                raise ValueError(job)
            stats.setdefault(tuple(job[:2]), []).append(
                (wall, user + sys_cpu, rss / 1024)
            )
    for job, rows in stats.items():
        w, c, m = zip(*rows)
        print(*job, median(w), median(c), max(m))
    for profile in ("MID1", "MID2", "Elkardia"):
        print(
            profile,
            "median paired speedup",
            median(
                f[0] / p[0]
                for f, p in zip(stats[profile, "full"], stats[profile, "pick"])
            ),
        )


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--run":
        run(Path(sys.argv[2]).resolve(strict=True), Path(sys.argv[3]))
    elif len(sys.argv) != 3 or sys.argv[1] != "--check":
        raise SystemExit("--run BINARY_FOLDER NEW_CSV or --check CSV")
    check(Path(sys.argv[-1]))
