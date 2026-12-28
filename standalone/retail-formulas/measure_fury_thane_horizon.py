"""Cold wall, CPU, RSS and byte-for-byte checks on Thane controls."""

import argparse
import csv
from hashlib import sha256
from math import isfinite
from pathlib import Path

from measure_hybrid_scaling import PARAMS, measure
from measure_fury_storm_horizon import require

HEADER = ["job", "workers", "args", *PARAMS, "sha256"]


def jobs():
    for name in ("base", "mix"):
        for mode, seconds, budget, seed in (
            ("exact", 8, 240000, 0),
            ("sample", 8, 32768, 52007),
            ("exact", 120, 150000, 0),
        ):
            yield f"{name}-{mode}-{seconds}", 4, f"{name} distributed {mode} {seconds*10**6} {budget} {seed}"
    yield "clocks", 4, "base timing charge 120000000 8192 52031"
    yield "series", 4, "series distributed charge 120000000 8192 52043"
    for workers in (4, 1):
        yield f"single-{workers}", workers, "base distributed charge 120000000 8192 52043"
    for i, worker in enumerate((4, 4, 4, 1), 1):
        for method in (("batch", "variable") if i % 2 else ("variable", "batch")):
            if worker == 4 or method == "batch":
                yield f"catalog-{method}-{i}", worker, method


def run(binary, folder):
    folder.mkdir()
    with (folder / "measurements.csv").open("x", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(HEADER)
        for job, workers, args in jobs():
            if job.startswith("catalog"):
                cmd = [binary / "fury_thane_catalog", str(workers), "1024", args]
                path = folder / "catalog.tsv"
            else:
                cmd = [binary / "fury_thane_horizon", *args.split(), str(workers)]
                path = folder / (job + ".tsv")
            data, stats = measure(cmd)
            if path.exists():
                require(data == path.read_bytes(), job)
            else:
                path.write_bytes(data)
            w.writerow(
                [
                    job,
                    workers,
                    args,
                    *(stats[p] for p in PARAMS),
                    sha256(data).hexdigest(),
                ]
            )
            out.flush()
            print(job, stats["wall_s"], flush=True)


def read_tsv(path):
    with path.open(newline="") as src:
        rows = list(csv.DictReader(src, delimiter="\t", strict=True))
    require(
        rows and all(None not in row and None not in row.values() for row in rows), path
    )
    return rows


def check(folder):
    with (folder / "measurements.csv").open(newline="") as src:
        reader = csv.reader(src, strict=True)
        require(next(reader, None) == HEADER, "timing header")
        for (job, n, args), row in zip(jobs(), reader, strict=True):
            require(len(row) == len(HEADER) and row[:3] == [job, str(n), args], job)
            wall, user, sys, rss = map(float, row[3:-1])
            require(
                all(isfinite(v) and v >= 0 for v in (wall, user, sys, rss))
                and min(wall, user + sys, rss) > 0,
                job,
            )
            catalog = job.startswith("catalog")
            file = folder / (("catalog" if catalog else job) + ".tsv")
            require(row[-1] == sha256(file.read_bytes()).hexdigest(), job)
            if catalog:
                continue
            variant, clock, mode, us, budget, seed = args.split()
            variants = (
                "base wild1 wild2 enrage frenzy surge cold mix".split()
                if variant == "series"
                else [variant]
            )
            clocks = (
                "lattice ideal fixed distributed".split()
                if clock == "timing"
                else [clock]
            )
            actual = read_tsv(file)
            require(len(actual) == len(variants) * len(clocks), job)
            for r, (v, c) in zip(
                actual, ((v, c) for v in variants for c in clocks), strict=True
            ):
                require(
                    list(r.values())[:7]
                    == [
                        v,
                        c,
                        mode,
                        us,
                        budget,
                        seed,
                        "" if mode == "charge" else "50000",
                    ],
                    job,
                )
                if job.endswith("exact-120"):
                    require(
                        r["status"] == "limit"
                        and r["work"] == "-"
                        and not any(list(r.values())[8:-1]),
                        job,
                    )
                    continue
                require(
                    r["status"] == "ok"
                    and all(map(isfinite, map(float, list(r.values())[8:]))),
                    job,
                )
                require(
                    float(r["dps"]) > float(r["lightning"]) > 0
                    and (
                        float(r["se"]) == 0 if mode == "exact" else float(r["se"]) > 0
                    ),
                    job,
                )
                require((float(r["gushing"]) > 0) == (v in ("mix", "cold")), job)
                require(
                    abs(
                        float(r["gain_pct"])
                        - 100 * (float(r["dps"]) / float(actual[0]["dps"]) - 1)
                    )
                    < 1e-8,
                    job,
                )
                if mode == "exact":
                    require(0 < int(r["work"]) <= int(budget), job)
    inventory = read_tsv(folder / "catalog.tsv")
    blocked = {(r["entry"], r["status"]) for r in inventory if r["status"] != "ok"}
    require(
        len(inventory) == len({(r["entry"], r["rank"]) for r in inventory}) == 46,
        "inventory",
    )
    require(
        blocked
        == {
            ("112205", "unsupported_117402"),
            ("112285", "unsupported_117402"),
            ("117382", "unsupported_117402"),
            ("118833", "unsupported_118833"),
        },
        "coverage",
    )
    for r in inventory:
        values = list(r.values())[6:-1]
        if r["status"] == "ok":
            require(
                values[:2] == ["510071", "1024"]
                and all(map(isfinite, map(float, values)))
                and float(r["dps"]) > 0,
                r["entry"],
            )
        else:
            require(not any(values), r["entry"])
    require(
        read_tsv(folder / "single-1.tsv")
        == read_tsv(folder / "single-4.tsv")
        == read_tsv(folder / "series.tsv")[:1],
        "worker/batch mismatch",
    )
    for variant in ("base", "mix"):
        exact, sample = [
            read_tsv(folder / f"{variant}-{mode}-8.tsv")[0]
            for mode in ("exact", "sample")
        ]
        z = (float(sample["dps"]) - float(exact["dps"])) / float(sample["se"])
        print(variant, "sample minus exact in SE", z)
        require(abs(z) < 4, variant)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--run", type=Path, nargs=2, metavar=("EXAMPLES", "NEW_DIRECTORY")
    )
    mode.add_argument("--check", type=Path, metavar="DIRECTORY")
    args = p.parse_args()
    if args.run:
        b, d = args.run
        run(b.resolve(), d)
        check(d)
    else:
        check(args.check)
