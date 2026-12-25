"""Cross-check cached weapon inputs against the original per-actor market pages."""

import argparse
from collections import Counter
import csv
from pathlib import Path
from .market_donors import identity, load_raw
from .market_effects import digest
from .market_metadata import COVERAGE, reconcile


def outcome(row, cached):
    if cached is None:
        return "missing"
    level, quality, weapon = cached
    if row["itemLevel"] != level or row["quality"] != quality:
        return "conflict"
    # Historical M49 pages contain tooltip endpoints but no combat DPS.
    tooltip = {k: v for k, v in weapon.items() if k != "combatDps"}
    if row.get("weapon") is not None:
        return "matched" if row["weapon"] == tooltip else "conflict"
    if (
        weapon["minDamage"] == weapon["maxDamage"] == weapon["dps"] == 0
        and weapon["speedSeconds"] > 0
        and 0 < weapon["combatDps"] * weapon["speedSeconds"] < 0.5
    ):
        return "rounded"
    return "conflict"


def run(source, old, controls, blades, new, output, partial):
    def collect(name, req, row):
        if row["itemClassId"] == 2:
            return row["itemLevel"], row["quality"], row["weapon"]

    cache = load_raw(
        blades, source, controls, digest(new), False, collect, weapons=True
    )
    stats = {}

    def profile(name, plan):
        counts = stats[name] = Counter()

        def visit(req, row, status):
            if req["itemClassId"] != 2:
                return
            key = (
                outcome(row, cache.get(identity(req)))
                if status == "native_resolved"
                else "unresolved"
            )
            counts[key] += 1
            counts[key + "_lots"] += sum(n for _, n in req["lots"])

        return visit

    with COVERAGE.open() as f:
        results = reconcile(source, digest(old), csv.DictReader(f), partial, profile)
    if len(results) != 80 or len(stats) != 80:
        raise ValueError("incomplete market")
    columns = ["matched", "rounded", "unresolved", "missing", "conflict"]
    columns += [k + "_lots" for k in columns]
    tmp = output.with_suffix(".tmp")
    with tmp.open("w") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(["snapshot", "spec", "pendingAllItems", *columns])
        for r in results:
            out.writerow(
                [
                    *r["key"].split("."),
                    r["variants"]["pending"],
                    *[stats[r["key"]][k] for k in columns],
                ]
            )
    tmp.replace(output)
    totals = sum(stats.values(), Counter())
    print(totals, "pending all items", sum(r["variants"]["pending"] for r in results))
    if totals["conflict"] or totals["missing"]:
        raise ValueError("weapon cache cannot substitute native rows")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("source", "old", "controls", "blades", "new", "output"):
        p.add_argument(arg, type=Path)
    p.add_argument("--partial", action="store_true")
    run(**vars(p.parse_args()))
