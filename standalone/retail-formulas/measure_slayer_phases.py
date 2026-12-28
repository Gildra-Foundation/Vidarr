"""Measure how retaining weapon phase changes both sides of the talent comparison.

A fresh run writes four prediction files before reading the previously saved
controls. No reference executable is launched by this tool.
"""

import argparse
from pathlib import Path
from statistics import mean

from compare_fury_demise import changes, compare, extended, show
from measure_fury_rotation import measure
from measure_fury_slayer import predictions, write
from measure_fury_sudden import manifest

SERIES = Path(__file__).resolve().parents[2] / "docs/gildra-engine/fury-rotation"
BUILDS = ("demise", "baseline")
PHASES = (15, 100)


def run(folder, binary):
    folder.mkdir(parents=True, exist_ok=False)
    records = []
    for name in BUILDS:
        for health in PHASES:
            flags = ["--slayer-only", "--heroes", "--sudden", "--bins=2"]
            if health == 15:
                flags.append("--execute")
            if name == "demise":
                flags.append("--demise")
            records.append(
                measure(
                    [binary.resolve(), "5", *flags], folder / f"{name}-{health}.csv"
                )
            )
    with (folder / "measurements.csv").open("x", newline="") as stream:
        write(stream, records)


def evaluate(folder, series=SERIES):
    paths = [folder / f"{b}-{h}.csv" for b in BUILDS for h in PHASES]
    times = manifest(folder, paths[:-1], paths[-1].name)
    bundles = [series / "slayer-sudden", series / "demise"]
    compare(*bundles)
    samples = extended(series / "demise-change", bundles)
    results = []
    for name, sample in zip(reversed(BUILDS), samples, strict=True):
        forecast = predictions(folder, name == "demise", prefix=name, bins=2)
        variants = {}
        for pair, entry in forecast.items():
            variants[pair] = {
                **{k: v for k, v in sample[pair].items() if k.startswith("simc_")},
                **{
                    k: float(v)
                    for k, v in entry.items()
                    if k not in ("profile", "branch", "grid", "prediction_sha256")
                },
            }
        results.append(variants)
    first, second = results
    return times, results, {p: changes(first[p], second[p]) for p in first}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "--binary", type=Path, help="measure a fresh prediction set in a new folder"
    )
    args = parser.parse_args()
    if args.binary:
        run(args.folder, args.binary)
    times, results, delta = evaluate(args.folder)
    for record in times:
        print(record["file"], record["seconds"], record["max_rss_kib"])
    for name, group in zip(reversed(BUILDS), results, strict=True):
        errors = []
        for (health, profile), r in group.items():
            error = 100 * (r["dps"] / r["simc_dps"] - 1)
            errors.append(abs(error))
            print(
                name,
                health,
                profile,
                f"{error:+.5f}%",
                f"Rampage/1000с {1000*r['rampage_per_s']:.5f}/{1000*r['simc_rampage_per_s']:.5f}",
            )
        print(
            f"Средняя абсолютная ошибка {mean(errors):.5f}%, максимум {max(errors):.5f}%"
        )
    show(delta)
