"""Measure the exact Silksand Star off-hand on each compatible ForeverSims preset."""
import argparse
import json
from pathlib import Path
from statistics import mean

from auctions import with_gear
from calibrate import digest, Scorer, SLOTS
from inventory import FOREVERSIMS, WOWSIMS
from native_loot import catalog_data
from variants import CATALOG_SHA256, MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls, neutral_data
from verify_native_hands import candidates, check_state, prepared

ITEM = 15964
SPECS = {"mage-fire", "rogue-combat", "warlock-destruction", "warrior-fury"}


def measure(database, bundle, diagnostic, report):
    for folder in (bundle, diagnostic):
        require((folder/"FOREVERSIMS-REVISION").read_text().strip() == FOREVERSIMS, "Wrong engine")
    catalog = MarketCatalog.load(database)
    item = catalog.items[ITEM]
    routes = candidates(catalog)
    require(routes[ITEM] == [["zul-farrak", 7272, True]] and item["weaponSpeed"] == 2 and
            item["weaponType"] == 5 and item["handType"] == 3 and
            item["scalingOptions"]["0"]["stats"] == {"2": 2, "13": 9}, "Unexpected held item")
    # The WoWSims test verifies that this field does not cause a swing.
    translated = MarketCatalog([dict(item)], [])
    translated.items[ITEM].pop("weaponSpeed")
    translated.items = catalog.items | translated.items
    measured = []
    for spec, (engine, profile, original, player) in controls(bundle, catalog):
        if spec.endswith("-orc-control"):
            continue
        for ident, slot, row in prepared(engine, original, player, translated, {ITEM: routes[ITEM]}):
            require(slot == "off_hand" and row["subclass"] is None and engine == "spec", "Wrong slot")
            profile.update(seed=3241701, duration=120, iterations=750)
            gear = original | {slot: ident}
            trial = with_gear(engine, profile, gear)
            with (catalog_data(bundle, engine, {ident}, [row]) as data,
                  neutral_data(data, {ident}) as neutral,
                  Scorer(bundle, data) as scorer, Scorer(bundle, neutral) as probe,
                  Scorer(diagnostic, data) as inspect):
                actual = scorer.score(engine, trial)
                observed = inspect.score(engine, trial)
                require(observed.pop("starts") == 750, "Missing encounters")
                observed.pop("attempts")
                check_state(engine, gear, slot, row, item, actual, observed)
                replay = probe.score(engine, trial, {"slot": SLOTS[slot], "changes": {"stamina": 2, "spirit": 9}})
                require(replay == actual and len(actual["scores"]) == 750 and min(actual["scores"]) > 0,
                        "Stat probe or combat mismatch")
                measured.append([spec, digest(row), digest(trial), digest(actual)])
                print(spec, mean(actual["scores"]), flush=True)
    require(len(measured) == len(SPECS) and {r[0] for r in measured} == SPECS, "Unverified placement domain")
    report.write_text(json.dumps(dict(catalog=CATALOG_SHA256, native=FOREVERSIMS, reference=WOWSIMS,
                                      item=digest(item), rows=measured), indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database", "bundle", "diagnostic", "report"):
        parser.add_argument("--"+name, type=Path, required=True)
    measure(**vars(parser.parse_args()))
