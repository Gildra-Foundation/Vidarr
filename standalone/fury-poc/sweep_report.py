"""Evaluate the fixed grid separately from the fresh finalist comparison."""

import csv
from itertools import combinations
import json
from math import hypot
from pathlib import Path
from statistics import mean

from sweep import grid
from sweep_final import finalists, outliers


def evaluate(keys, ref, model):
    base = keys[0]

    def delta(k, values):
        return 100 * (values[k]["dps"] / values[base]["dps"] - 1)

    def clear(a, b):
        return abs(ref[a]["dps"] - ref[b]["dps"]) > 1.96 * hypot(
            ref[a]["se"], ref[b]["se"]
        )

    def same(a, b):
        return (ref[a]["dps"] - ref[b]["dps"]) * (model[a]["dps"] - model[b]["dps"]) > 0

    pairs = [(a, b) for a, b in combinations(keys, 2) if clear(a, b)]
    sim = sorted(keys, key=lambda k: ref[k]["dps"], reverse=True)
    rust = sorted(keys, key=lambda k: model[k]["dps"], reverse=True)
    rows = []
    for k in keys[1:]:
        ds = delta(k, ref)
        dr = delta(k, model)
        rows.append(
            dict(
                name=k,
                simc_pct=ds,
                rust_pct=dr,
                error_pp=dr - ds,
                simc_rank=sim.index(k) + 1,
                rust_rank=rust.index(k) + 1,
                clear=clear(k, base),
                same=same(k, base),
            )
        )
    errors = [abs(r["error_pp"]) for r in rows]
    print(
        base,
        "MAE",
        round(mean(errors), 4),
        "max",
        round(max(errors), 4),
        "within",
        sum(v <= 0.5 for v in errors),
        "sign",
        sum(r["same"] for r in rows),
        "clear",
        sum(r["clear"] for r in rows),
        "correct",
        sum(r["clear"] and r["same"] for r in rows),
        "pairs",
        sum(same(a, b) for a, b in pairs),
        len(pairs),
    )
    print(
        "top",
        sim[:2],
        rust[:2],
        "loss",
        round(ref[sim[0]]["dps"] - ref[rust[0]]["dps"], 2),
    )
    print("base error", 100 * (model[base]["dps"] / ref[base]["dps"] - 1))
    return rows


def weapon_errors(group, ref, model):
    # Hold the ring fixed to separate the weapon effect from the ring swap.
    errors = []
    for k in group:
        ring, hand = k.rsplit("-", 1)
        if hand == "base":
            continue
        base = ring + "-base"
        sim = ref[k]["dps"] / ref[base]["dps"]

        def value(key, old):
            return (model[key]["before"] if old else model[key])["dps"]

        before, after = [
            100 * (value(k, old) / value(base, old) - sim) for old in (True, False)
        ]
        errors.append(
            dict(
                name=k,
                base=base,
                simc_pct=100 * (sim - 1),
                before_pp=before,
                after_pp=after,
            )
        )
    with Path("sweep_weapons.csv").open("w", newline="") as out:
        w = csv.DictWriter(out, fieldnames=errors[0], lineterminator="\n")
        w.writeheader()
        for row in errors:
            w.writerow(
                {k: round(v, 5) if isinstance(v, float) else v for k, v in row.items()}
            )
    for label, subset in [
        ("all", errors),
        ("plain", [r for r in errors if not r["name"].endswith("_ench")]),
        ("enchanted", [r for r in errors if r["name"].endswith("_ench")]),
    ]:
        print(
            "matched",
            label,
            len(subset),
            *[
                round(mean(abs(r[c]) for r in subset), 4)
                for c in ("before_pp", "after_pp")
            ],
        )


def main():
    ref, model = [
        json.loads(Path(f"sweep_{e}.json").read_text()) for e in ("simc", "rust")
    ]
    keys = list(dict(grid()))
    if len(keys) != 351 or set(keys) != set(ref) or set(keys) != set(model):
        raise ValueError("Incomplete grid")
    rows = []
    for name in ("Elkardia", "MID1", "MID2"):
        group = [k for k in keys if k.startswith(name + "-")]
        current = evaluate(group, ref, model)
        if name == "MID2":
            weapon_errors(group, ref, model)
            old = evaluate(group, ref, {k: model[k]["before"] for k in group})
            for a, b in zip(current, old, strict=True):
                a["before_pp"] = b["error_pp"]
            for subset in ["all weapons", "no enchant", "enchanted", "ring only"]:

                def include(k):
                    hand = k.split("-")[2]
                    return {
                        "all weapons": hand != "base",
                        "no enchant": hand != "base" and not hand.endswith("_ench"),
                        "enchanted": hand.endswith("_ench"),
                        "ring only": hand == "base",
                    }[subset]

                sample = [r for r in current if include(r["name"])]
                print(
                    subset,
                    len(sample),
                    *[
                        round(mean(abs(r[c]) for r in sample), 4)
                        for c in ("before_pp", "error_pp")
                    ],
                )
        rows.extend(current)
    print("total", len(rows), mean(abs(r["error_pp"]) for r in rows))
    with Path("sweep.csv").open("w", newline="") as out:
        w = csv.DictWriter(out, fieldnames=rows[-1].keys(), lineterminator="\n")
        w.writeheader()
        for row in rows:
            w.writerow(
                {k: round(v, 5) if isinstance(v, float) else v for k, v in row.items()}
            )
    check = json.loads(Path("sweep_outliers.json").read_text())
    if set(check) != set(outliers(ref, model)):
        raise ValueError("Missing outliers")
    for k in check:
        base = k.split("-")[0] + "-base-base"
        if k != base:
            ds, dr = [
                100 * (check[k][e] / check[base][e] - 1) for e in ("simc", "rust")
            ]
            print("repeat", k, round(ds, 4), round(dr, 4), round(dr - ds, 4))
    final = json.loads(Path("sweep_final.json").read_text())
    if set(final) != set(finalists(ref, model)):
        raise ValueError("Missing finalists")
    for profile in ("Elkardia", "MID1", "MID2"):
        selected = [k for k in final if k.startswith(profile + "-")]
        for engine in ("simc", "rust"):
            order = sorted(selected, key=lambda k: final[k][engine], reverse=True)
            a, b = order[:2]
            print(
                engine,
                a,
                b,
                round(final[a][engine] - final[b][engine], 2),
                "±",
                round(
                    1.96 * hypot(final[a][engine + "_se"], final[b][engine + "_se"]), 2
                ),
            )
    for k in ("MID2-base-249671_344", "MID2-base-251117_344"):
        print(
            k,
            *(
                100 * (final[k][e] / final["MID2-base-base"][e] - 1)
                for e in ("simc", "rust")
            ),
        )


if __name__ == "__main__":
    main()
