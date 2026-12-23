"""Audit predictions against independent SimC samples, excluding base from errors."""

import csv
from itertools import combinations
import json
from math import hypot
from pathlib import Path
from statistics import mean

from trials import cases
from ring_check import rings
from gear_finalists import FINALS


def compare(rows, profile, group):
    base = rows["base"]

    def rank(engine):
        return sorted(rows, key=lambda k: rows[k][engine], reverse=True)

    sim = rank("simc")
    rust = rank("rust")

    def ci(a, b, engine="simc"):
        return 1.96 * hypot(rows[a][engine + "_se"], rows[b][engine + "_se"])

    def gap(a, b):
        return rows[a]["simc"] - rows[b]["simc"]

    valid = [(a, b) for a, b in combinations(sim, 2) if gap(a, b) > ci(a, b)]
    correct = sum(rust.index(a) < rust.index(b) for a, b in valid)
    for a, b in valid:
        if rust.index(a) > rust.index(b):
            print(profile, group, "reversed", a, b)
    errors = []
    for k in sim:
        if k == "base":
            continue
        r = rows[k]
        ds = gap(k, "base")
        dr = r["rust"] - base["rust"]
        gs = 100 * ds / base["simc"]
        gr = 100 * dr / base["rust"]
        errors.append(
            dict(
                profile=profile,
                group=group,
                case=k,
                simc_rank=sim.index(k) + 1,
                rust_rank=rust.index(k) + 1,
                simc_gain=ds,
                rust_gain=dr,
                delta_error=dr - ds,
                delta_error_ci95=hypot(ci(k, "base"), ci(k, "base", "rust")),
                simc_pct=gs,
                rust_pct=gr,
                error_pp=gr - gs,
                simc_clear=abs(ds) > ci(k, "base"),
                same_direction=dr * ds > 0,
            )
        )
    worst = max(errors, key=lambda e: abs(e["error_pp"]))
    print(
        profile,
        group,
        "top",
        sim[:2],
        rust[:2],
        "gap",
        round(gap(*sim[:2]), 2),
        "±",
        round(ci(*sim[:2]), 2),
        "regret",
        round(gap(sim[0], rust[0]), 2),
        "pairs",
        correct,
        len(valid),
        "MAE",
        round(mean(abs(e["delta_error"]) for e in errors), 2),
        round(mean(abs(e["error_pp"]) for e in errors), 4),
        "max",
        worst["case"],
        round(abs(worst["error_pp"]), 4),
    )
    return errors


def main():
    gear = json.loads(Path("gear_samples.json").read_text())
    extra = json.loads(Path("ring_samples.json").read_text())
    names = ("Elkardia", "MID1", "MID2")
    if set(gear) != {k for k, _ in cases() if k.split("-")[0] in names} or set(
        extra
    ) != set(dict(rings())):
        raise ValueError("Incomplete samples")
    results = []
    for name in names:

        def subset(data):
            return {
                k.split("-")[1]: v for k, v in data.items() if k.startswith(name + "-")
            }

        primary = subset(gear)
        more = subset(extra)
        results.extend(compare(primary, name, "gear"))
        results.extend(compare({"base": primary["base"], **more}, name, "rings"))
        compare({**primary, **more}, name, "all")
    with Path("gear_comparison.csv").open("w", newline="") as out:
        w = csv.DictWriter(out, fieldnames=results[0], lineterminator="\n")
        w.writeheader()
        for row in results:
            w.writerow(
                {k: round(v, 5) if isinstance(v, float) else v for k, v in row.items()}
            )
    for (a, b), (_, path) in FINALS.items():
        sample = json.loads(Path(path).read_text())
        for engine in ("simc", "rust"):
            diff = sample[a][engine] - sample[b][engine]
            half = 1.96 * hypot(sample[a][engine + "_se"], sample[b][engine + "_se"])
            print(a, b, engine, round(diff, 2), "±", round(half, 2))
    print("MAE pp", mean(abs(r["error_pp"]) for r in results))
    print("within 0.5", sum(abs(r["error_pp"]) <= 0.5 for r in results))
    print(
        "clear",
        sum(r["simc_clear"] for r in results),
        "correct",
        sum(r["same_direction"] for r in results),
    )


if __name__ == "__main__":
    main()
