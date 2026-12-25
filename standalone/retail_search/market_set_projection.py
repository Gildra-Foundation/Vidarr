"""Cross-check Rust set contributions on every affordable M62 receipt."""

import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import math
from .market_equipment import ROOT

STATS = "Strength Agility Stamina Intellect Crit Haste Mastery Versatility Dodge Parry Armor FireResistance ShadowResistance ArcaneResistance MeleeCrit MeleeRangedCrit MeleeHaste MeleeRangedHit".split()


def receipts(path):
    with path.open() as f:
        for line in f:
            row = json.loads(line)
            gained = row["gained"]
            if (
                row["modelWarning"] != "set_bonus_unmodeled"
                or row["spell"] not in gained
                or len(gained) != len(set(gained))
            ):
                raise ValueError("unverified set receipt")
            yield row


def prepare(source, output):
    with output.open("w") as f:
        for r in receipts(source):
            print(90, *r["gained"], file=f)


def verify(row, line, effects):
    active, inactive, missing, *stats = line.split()
    counts = [0, 0, 0]
    totals = [0.0] * len(STATS)
    for spell in row["gained"]:
        kind, value = effects[row["setId"], spell]
        if kind in STATS:
            totals[STATS.index(kind)] += float(value)
            counts[0] += 1
        elif kind == "PvpOnly":
            counts[1] += 1
        else:
            counts[2] += 1
    if counts != list(map(int, [active, inactive, missing])) or any(
        not math.isclose(
            x, float(y), abs_tol=0.00000051 * len(row["gained"]), rel_tol=0.0
        )
        for x, y in zip(totals, stats, strict=True)
    ):
        raise ValueError("set projection mismatch")
    return counts


def report(source, answers, output):
    effects = {}
    with (ROOT / "docs/gildra-engine/market-set-spells-m63.csv").open() as f:
        for r in csv.DictReader(f):
            key = int(r["set_id"]), int(r["spell"])
            if key in effects:
                raise ValueError("ambiguous effect")
            effects[key] = r["category"], r["scaled_90"]
    groups = defaultdict(Counter)
    with answers.open() as f:
        for r, line in zip(receipts(source), f, strict=True):
            active, inactive, missing = verify(r, line, effects)
            group = groups[r["setId"], r["count"], r["spell"]]
            group.update(
                purchases=1,
                metadata_only=int(bool(r.get("metadataOnly"))),
                with_stats=int(active > 0),
                pvp_only=int(not active and not missing and inactive > 0),
                unresolved=int(missing > 0),
                lost_existing=int(bool(r["lost"])),
            )
    total = sum(groups.values(), Counter())
    if total["purchases"] != 58944 or total["metadata_only"] != 4217:
        raise ValueError("incomplete sample")
    print(total)
    with output.open("w") as f:
        writer = csv.writer(f, lineterminator="\n")
        columns = "purchases metadata_only with_stats pvp_only unresolved lost_existing".split()
        writer.writerow(["set_id", "pieces", "spell", *columns])
        for key, g in sorted(groups.items()):
            writer.writerow([*key, *(g[c] for c in columns)])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--answers", type=Path)
    args = p.parse_args()
    if args.answers:
        report(args.source, args.answers, args.output)
    else:
        prepare(args.source, args.output)
