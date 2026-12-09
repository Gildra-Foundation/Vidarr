"""Reproduce the old locked scores and cross-check the proc fix in two separate builds."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
from statistics import mean

from auctions import with_gear
from calibrate import Scorer, digest
from native_loot import NATIVE_SLOTS, catalog_data, engine_id, passive_row, translate
import native_piercing
import native_ranged
import native_regen
import native_utility
from variants import MarketCatalog
from verify_native_drops import controls


def trials(spec, engine, profile, original, catalog):
    for kind in ("utility", "regen", "piercing", "passive-ranged"):
        table = Path(__file__).with_name(f"native-{kind}.json")
        for key, ident, *record in json.loads(table.read_bytes())["rows"]:
            if key != spec:
                continue
            if kind == "passive-ranged":
                slot = "ranged"
                item_hash, row_hash, trial_hash, old = record
            else:
                slot, item_hash, trial_hash, row_hash, old = record
            gear = original | {slot: ident}
            translated = engine_id(engine, ident)
            trial = with_gear(engine, profile, original | {slot: translated})
            if kind == "utility":
                row, locked = native_utility.checked_row(catalog, spec, engine, gear, slot, trial,
                                                        profile_encounter(spec))
            elif kind == "piercing":
                row, locked = native_piercing.checked_row(catalog, spec, gear, slot, trial)
            elif kind == "regen":
                item = deepcopy(catalog.items[ident])
                _, locked = native_regen.check(spec, ident, slot, item, trial)
                item["scalingOptions"]["0"].pop("hp5")
                plain = MarketCatalog([item], [])
                row = (translate(plain, ident, engine, translated) if NATIVE_SLOTS.index(slot) >= 14
                       else passive_row(plain, ident, engine, [ident], spec=spec, slot=slot))
            else:
                row = native_ranged.stat_row(catalog, ident)
                locked = old
            if (ident in original.values() or locked != old or digest(catalog.items[ident]) != item_hash
                    or digest(trial) != trial_hash or digest(row) != row_hash):
                raise ValueError((spec, ident, slot, kind))
            yield kind, ident, slot, trial, row, old


def profile_encounter(spec):
    from market_jobs import demos
    return demos()[spec]["encounter"]


def measure(args, catalog, spec, engine, profile, original):
    profile.update(iterations=750, duration=120, seed=3241701)
    rows = {}
    tasks = [("base", 0, "", with_gear(engine, profile, original), None)]
    affected = 11815 in original.values()
    if affected:
        if original["trinket1"] != 11815:
            raise ValueError(spec)
        tasks.append(("removed", 0, "", with_gear(engine, profile, original | {"trinket1": 0}), None))
        for kind, ident, slot, trial, row, old in trials(spec, engine, profile, original, catalog):
            if rows.setdefault(ident, row) != row:
                raise ValueError(("conflicting conversion", spec, ident))
            tasks.append((kind, ident, slot, trial, old))
    print(spec, len(tasks), flush=True)
    records = []
    with (catalog_data(args.bundle, engine, set(rows), list(rows.values())) as data,
          Scorer(args.old, data) as legacy, Scorer(args.bundle, data) as current,
          Scorer(args.probe, data) as instrumented):
        for kind, ident, slot, trial, locked in tasks:
            before = legacy.score(engine, trial)
            after = current.score(engine, trial)
            check = instrumented.score(engine, trial)
            rolls, hits, blocked = check.pop("justice")
            active = affected and kind != "removed" and slot != "trinket1"
            if (after != check or (locked and digest(before) != locked)
                    or (active and (not rolls or not hits or after == before))
                    or (not active and (any((rolls, hits, blocked)) or after != before))):
                raise ValueError((spec, kind, ident, slot, rolls, hits, blocked, digest(before), locked))
            records.append(dict(kind=kind, id=ident, slot=slot, trial=digest(trial),
                                previous=digest(before), current=digest(after), rolls=rolls,
                                hits=hits, blocked=blocked, oldDps=mean(before["scores"]),
                                newDps=mean(after["scores"])))
            if len(records) % 10 == 0:
                print(spec, len(records), "verified", flush=True)
    return records


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ("database", "bundle", "old", "probe", "report"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("specs", nargs="*")
    args = parser.parse_args()
    catalog = MarketCatalog.load(args.database)
    for spec, (engine, profile, original, _) in controls(args.bundle, catalog):
        if not args.specs or spec in args.specs:
            result = measure(args, catalog, spec, engine, profile, original)
            (args.report / (spec + ".json")).write_text(json.dumps(result, indent=2) + "\n")
