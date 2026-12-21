"""Audit the entire old-to-new result crosswalk before publishing it."""
import argparse
from collections import Counter
import json
from pathlib import Path
import math

from auctions import with_gear
from calibrate import Scorer, digest
from native_justice import ITEM, ITEM_HASH, PATCH, REVISIONS
from variants import MarketCatalog
from verify_justice import trials
from verify_native_drops import controls


def verify_stats(old, bundle, engine, profile, gear):
    profile.update(iterations=2, seed=3241701, duration=120)
    trial = with_gear(engine, profile, gear)
    slot = "trinket1" if engine == "paladin" else "Trinket 1"
    with Scorer(old) as legacy, Scorer(bundle) as current:
        previous = legacy.score(engine, trial)["stats"]
        corrected = current.score(engine, trial)["stats"]
        restored = current.score(engine, trial, dict(slot=slot, stat="attackPower", amount=8))["stats"]
        removed = current.score(engine, with_gear(engine, profile, gear | {"trinket1": 0}))["stats"]
    stat = "attack_power" if engine == "paladin" else "attackPower"
    if (previous != restored or not math.isclose(corrected[stat] - removed[stat], 12, abs_tol=1e-8)
            or not math.isclose(previous[stat] - corrected[stat], 8, abs_tol=1e-8)):
        raise ValueError("Unexpected attack power")
    return dict(previous=previous[stat], current=corrected[stat], removed=removed[stat])


def export(args):
    catalog = MarketCatalog.load(args.database)
    if (digest(catalog.items[ITEM]) != ITEM_HASH
            or (args.bundle / "JUSTICE-REVISION").read_text().strip() != PATCH):
        raise ValueError("Unexpected inputs")
    rows, summary = [], {}
    limits = {}
    for kind, field, size in (("regen", "losses", 51), ("passive-ranged", "attempts", 7)):
        checks = json.loads((args.limits / (kind + ".json")).read_bytes())[field]
        if len(checks) != size:
            raise ValueError("Missing controls")
        for spec, ident, slot, trial, result, starts, events in checks:
            if starts != 750 or events != 0:
                raise ValueError(("Unexpected " + field, spec, ident, slot))
            limits[kind, spec, ident, slot] = (trial, result)
    counts = Counter()
    for spec, (engine, profile, gear, _) in controls(args.bundle, catalog):
        active = ITEM in gear.values()
        profile.update(iterations=750, duration=120, seed=3241701)
        expected = [("base", 0, "", with_gear(engine, profile, gear), None)]
        if active:
            expected.append(("removed", 0, "", with_gear(engine, profile, gear | {"trinket1": 0}), None))
            expected.extend((kind, ident, slot, trial, old) for kind, ident, slot, trial, _, old
                            in trials(spec, engine, profile, gear, catalog))
        records = json.loads((args.report / (spec + ".json")).read_bytes())
        totals = Counter()
        for row, (kind, ident, slot, trial, old) in zip(records, expected, strict=True):
            retained = active and kind != "removed" and slot != "trinket1"
            events = [row[k] for k in ("rolls", "hits", "blocked")]
            if ((row["kind"], row["id"], row["slot"], row["trial"]) != (kind, ident, slot, digest(trial))
                    or (old and old != row["previous"]) or retained != (row["previous"] != row["current"])
                    or len(bytes.fromhex(row["current"])) != 32
                    or any(type(n) is not int or n < 0 for n in events)
                    or (retained and not 0 < row["hits"] < row["rolls"]) or (not retained and any(events))
                    or not all(math.isfinite(row[k]) and row[k] > 0 for k in ("oldDps", "newDps"))):
                raise ValueError((spec, kind, ident, slot))
            # Swaps reuse the same 750 seeds for paired comparisons. Pooling
            # those correlated draws would understate sampling uncertainty.
            n = row["rolls"]
            if retained and (n < 10000 or abs(row["hits"] - n * .01) > 5 * math.sqrt(n * .0099)):
                raise ValueError(("Unexpected proc rate", spec, ident, slot))
            if kind in ("regen", "passive-ranged"):
                if limits.pop((kind, spec, ident, slot), None) != (row["trial"], row["current"]):
                    raise ValueError(("Control mismatch", spec, ident, slot))
            totals.update(dict(zip(("rolls", "hits", "blocked"), events)))
            if ident:
                counts[kind] += 1
                rows.append([spec, ident, slot, row["trial"], old, row["current"]])
        info = dict(trials=len(records), oldDps=records[0]["oldDps"], newDps=records[0]["newDps"], **totals)
        if active:
            info["attackPower"] = verify_stats(args.old, args.bundle, engine, profile, gear)
        summary[spec] = info
    if (limits or counts != dict(utility=76, regen=51, piercing=51, **{"passive-ranged": 7})
            or len({tuple(row[:3]) for row in rows}) != 185 or len(summary) != 10
            or sum(r["blocked"] for r in summary.values()) == 0):
        raise ValueError("Incomplete controls")
    args.summary.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(dict(revisions=REVISIONS | {"patch": PATCH, "item": ITEM_HASH}, rows=sorted(rows)),
                     separators=(",", ":")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ("database", "bundle", "old", "report", "summary", "limits"):
        parser.add_argument("--" + key, type=Path, required=True)
    export(parser.parse_args())
