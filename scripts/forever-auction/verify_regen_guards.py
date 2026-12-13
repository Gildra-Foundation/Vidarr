"""Mutation checks using the pinned trial, translated stats and raw score record."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from auctions import with_gear
from calibrate import Scorer, digest
from native_loot import catalog_data, passive_row
from native_regen import check, verify
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls


def guards(bundle, database):
    catalog = MarketCatalog.load(database)
    spec, ident, slot = "hunter-marksmanship", 276734, "finger1"
    engine, profile, gear, _ = dict(controls(bundle, catalog))[spec]
    profile.update(iterations=750, duration=120, seed=3241701)
    item = catalog.items[ident]
    trial = with_gear(engine, profile, gear | {slot:ident})
    expected_row, expected_result = check(spec, ident, slot, item, trial)
    plain = deepcopy(item)
    plain["scalingOptions"]["0"].pop("hp5")
    row = passive_row(MarketCatalog([plain],[]), ident, engine, [ident], spec=spec, slot=slot)
    verify(row, expected_row)
    with catalog_data(bundle,engine,{ident},[row]) as data, Scorer(bundle,data) as scorer:
        actual = scorer.score(engine, trial)
    verify(actual, expected_result)
    rejected = []

    def reject(name, fn, *args):
        try:
            fn(*args)
        except ValueError as exc:
            rejected.append(dict(field=name, reason=str(exc)))
        else:
            raise ValueError(f"Accepted {name}")

    for field in ("seed", "iterations", "duration"):
        reject(field, check, spec, ident, slot, item, trial | {field:trial[field]+1})
    companion = with_gear(engine, profile, gear | {slot:ident, "neck":0})
    require(digest(companion)!=digest(trial), "Missing control companion")
    reject("companion", check, spec, ident, slot, item, companion)
    reject("race", check, spec, ident, slot, item, trial | {"race":"Orc"})
    reject("slot", check, spec, ident, "finger2", item, trial)
    reject("spec", check, "warlock-destruction", ident, slot, item, trial)
    reject("item", check, spec, ident, slot, plain, trial)
    reject("effect", check, spec, ident, slot, item | {"itemEffects":[{}]}, trial)
    reject("stats", verify, row | {"stats":{}}, expected_row)
    reject("samples", verify, actual | {"scores":actual["scores"][:-1]}, expected_result)
    reject("score", verify, actual | {"scores":[actual["scores"][0]+1,*actual["scores"][1:]]}, expected_result)
    return rejected


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database", "bundle"):
        parser.add_argument("--"+key, type=Path, required=True)
    print(json.dumps(guards(**vars(parser.parse_args())),indent=2))
