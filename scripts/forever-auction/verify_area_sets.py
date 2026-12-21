"""Verify area-dependent sets with one piece, using both pinned engines."""
import argparse
import json
from copy import deepcopy
from pathlib import Path

from auctions import EquipLimits, with_gear
from calibrate import Scorer, SLOTS, digest
from inventory import FOREVERSIMS, WOWSIMS
from market_jobs import import_request
from native_loot import NATIVE_SLOTS, combat_data, engine_id
from native_sets import AREA_PIECES, isolated
from player_gear import PlayerGear
from reference_calibrate import Reference
from variants import CATALOG_SHA256, MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls, neutral_data

# Independent reading of the individual rows, before any set bonus.
VECTORS = {
    271207: dict(stamina=5, armor=35, mp5=4),
    271214: dict(stamina=7, healingPower=15, spellPower=5, armor=29),
    275005: dict(strength=10, stamina=10, defense=13, armor=490),
    275006: dict(strength=19, stamina=10, spirit=10, armor=398),
    276741: dict(stamina=13, attackPower=28, meleeCrit=.5, spellCrit=.5, armor=115),
}


def vector(ident, engine):
    stats = VECTORS[ident].copy()
    if ident == 271214 and engine == "spec":
        stats["spellDamageOnly"] = 5
    if ident == 276741:
        # Shared engine adds melee AP to both channels.
        if engine == "spec":
            stats["rangedCrit"] = .5
        else:
            stats["rangedAttackPower"] = 28
    return stats


def primary(ref, catalog, player, index, item):
    request = import_request(deepcopy(player.request))
    request["simOptions"] = dict(iterations=64, randomSeed="3241701", useLabeledRands=True)
    gear = request["raid"]["parties"][0]["players"][0]["equipment"]["items"]
    gear[index] = {"id": item["id"]}
    equipped = PlayerGear(request, catalog)
    require(equipped.valid(equipped.original), "Illegal WoWSims loadout")
    isolated(catalog, item["id"], [x.base for x in equipped.original])
    regions = item["areaTypes"]
    variants = [[], [1], *[[a] for a in regions]]
    if len(regions) > 1:
        variants.append(regions)
    samples = []
    for areas in variants:
        request["encounter"]["areaTypes"] = areas
        scores = ref.score(request)
        require(min(scores) > 0, "Empty reference samples")
        samples.append(dict(areas=areas, scores=digest(scores)))
    require(len({x["scores"] for x in samples}) == 1, "Area changes solo DPS")
    return samples


def verify(database, native, reference, report):
    require((reference/"WOWSIMS-REVISION").read_text().strip() == WOWSIMS, "Wrong WoWSims")
    require(AREA_PIECES.keys() == VECTORS.keys(), "Unexpected item list")
    catalog = MarketCatalog.load(database)
    rows = []
    with Reference(reference/"score") as ref:
        for spec, (engine, profile, original, player) in controls(native, catalog):
            if spec.endswith("-orc-control"):
                continue
            profile.update(iterations=750, seed=3241701, duration=120)
            for ident in VECTORS:
                item = catalog.items[ident]
                for index in player.eligible_slots(item):
                    slot, mapped = NATIVE_SLOTS[index], engine_id(engine, ident)
                    trial = original | {slot: ident}
                    require(ident not in original.values() and EquipLimits(catalog.items).valid(trial),
                            "Invalid native loadout")
                    areas = primary(ref, catalog, player, index, item)
                    expected = vector(ident, engine)
                    equipped = with_gear(engine, profile, original | {slot: mapped})
                    with combat_data(native, engine, catalog, {ident}, {ident: trial.values()},
                                     placement=(spec, slot)) as data, neutral_data(data, {mapped}) as blank, \
                            Scorer(native, data) as direct, Scorer(native, blank) as probe:
                        entry, = [x for x in json.loads((data/"items.json").read_bytes())["items"]
                                  if x["id"] == mapped]
                        require(entry["stats"] == expected and entry["effects"] == [] and
                                entry["equipSlots"] == [slot], "Incorrect native item")
                        actual = direct.score(engine, equipped)
                        check = probe.score(engine, equipped, dict(
                            slot=slot if engine == "paladin" else SLOTS[slot], changes=expected))
                        require(actual == check and len(actual["scores"]) == 750 and min(actual["scores"]) > 0,
                                "Native item differs from stat probe")
                    rows.append(dict(spec=spec, id=ident, slot=slot, setId=item["setId"], item=digest(item),
                                     areas=areas, stats=expected, direct=digest(actual), probe=digest(check)))
            print(spec, len(rows), flush=True)
    require(len(rows) == 28, "Missing area-set controls")
    result = dict(catalog=CATALOG_SHA256, reference=WOWSIMS, native=FOREVERSIMS, referenceIterations=64,
                  nativeIterations=750, seed=3241701, rows=rows)
    report.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database", "native", "reference", "report"):
        parser.add_argument("--"+key, type=Path, required=True)
    verify(**vars(parser.parse_args()))
