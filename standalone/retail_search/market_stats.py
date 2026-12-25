"""Stream the raw attributes and independent 46-field oracle from native pages."""

import argparse
from collections import Counter
import csv
from hashlib import file_digest
import json
from pathlib import Path
from .hybrid_stats import actors
from .market_metadata import COVERAGE, reconcile
from .market_projection import NAMES, socket_id
from .market_donors import identity, load_raw

LEGACY = ("spell_power", "attack_power", "dodge_rating", "parry_rating")
EXTRA = (
    "stamina",
    "crit_rating",
    "haste_rating",
    "mastery_rating",
    "versatility_rating",
    "leech_rating",
    "speed_rating",
    "avoidance_rating",
    "bonus_armor",
) + LEGACY
GEAR = ("itemLevel", "quality", "itemClassId", "itemSubclassId", "inventoryType")


def vector(row):
    raw = row["stats"]
    if set(raw).difference(NAMES + EXTRA):
        raise ValueError("unmodeled stat (including explicit armor)")
    native = row["appliedStatsV1"]
    inputs = (
        [row[name] for name in GEAR]
        + [socket_id(row)]
        + [raw.get(key, 0) for key in NAMES + EXTRA]
    )
    if len(native) != 46 or any(
        type(v) not in (int, float) or not 0 <= v <= 4294967295 or v != int(v)
        for v in inputs + native
    ):
        raise ValueError("invalid bare stat input or oracle")
    return tuple(map(int, inputs + native))


def export(root, build, out, partial, donors, controls, donor_out):
    specs = {slug: i for i, slug, *_ in actors()}

    def collect(name, req, row):
        values = vector(row)
        print(specs[name.split(".")[1]], name, req["key"], *values, file=donor_out)
        return values[:-46]

    cache = load_raw(donors, root, controls, build, partial, collect)
    counts = {}

    def profile(name, plan):
        spec = specs[plan["spec"]]
        totals = counts[name] = Counter()

        def visit(request, row, status):
            if status != "native_resolved":
                return
            inputs = cache.get(identity(request))
            if inputs is None:
                totals["missing"] += 1
                return
            values = vector(row)
            # M49's Go decoder predates the four raw legacy fields.
            if values[: -46 - len(LEGACY)] != inputs[: -len(LEGACY)] or any(
                k in row["stats"] and row["stats"][k] != v
                for k, v in zip(LEGACY, inputs[-len(LEGACY) :], strict=True)
            ):
                totals["conflict"] += 1
                return
            totals["projected"] += 1
            print(spec, name, row["key"], *inputs, *values[-46:], file=out)

        return visit

    with COVERAGE.open() as f:
        rows = reconcile(root, build, csv.DictReader(f), partial, profile)
    if len(rows) != 80:
        raise ValueError("incomplete coverage")
    for row in rows:
        counts_row = counts[row["key"]]
        if sum(counts_row.values()) != row["variants"]["native_resolved"]:
            raise ValueError("unaccounted native result")
        row["reuse"] = counts_row
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("binary", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("donors", type=Path)
    p.add_argument("controls", type=Path)
    p.add_argument("--partial", action="store_true")
    args = p.parse_args()
    with args.binary.open("rb") as f:
        build = file_digest(f, "sha256").hexdigest()
    temp = args.output.with_suffix(".tmp")
    other = args.output.with_suffix(".donors.tmp")
    with temp.open("w") as out, other.open("w") as donor_out:
        rows = export(
            args.root, build, out, args.partial, args.donors, args.controls, donor_out
        )
    other.replace(args.output.with_suffix(".donors.txt"))
    temp.replace(args.output)
    args.output.with_suffix(".json").write_text(
        json.dumps(dict(build=build, partial=args.partial, rows=rows), indent=2) + "\n"
    )
    print(sum((r["variants"] for r in rows), Counter()))
    print(sum((r["reuse"] for r in rows), Counter()))
