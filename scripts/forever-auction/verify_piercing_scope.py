"""Cross-check every measured placement, the exclusions and changed controls."""
import argparse
from copy import copy, deepcopy
import json
from pathlib import Path

from auctions import EquipLimits, with_gear
from calibrate import digest
from loot_sources import locations
from native_loot import engine_id, NATIVE_SLOTS
from native_piercing import checked_row, measurements, STAT, RESISTS, validate_target
from variants import MarketCatalog, Variant
from verify_dev_gear import require
from verify_native_drops import controls


def refuse(action,*args):
    try:
        action(*args)
    except ValueError:
        return
    raise ValueError("An unmeasured input was accepted")


def verify(database,bundle):
    catalog = MarketCatalog.load(database)
    domain = sorted({d["id"] for z in locations().values() for d in z["drops"]
                     if catalog.raw_stats(Variant(d["id"])).get(STAT)})
    allowed = measurements()
    seen, conflicts = [], []
    limits = EquipLimits(catalog.items)
    mutations = excluded = target_changes = 0
    for spec,(engine,profile,original,player) in controls(bundle,catalog):
        if spec.endswith("-orc-control"):
            continue
        profile.update(seed=3241701,duration=120,iterations=750)
        encounter = player.request["encounter"]
        validate_target(encounter)
        for k in RESISTS:
            altered = deepcopy(encounter)
            altered["targets"][0]["stats"][k] = 1
            refuse(validate_target,altered)
            target_changes += 1
        for i in domain:
            item = catalog.items[i]
            valid = player.eligible_slots(item)
            for index,slot in enumerate(NATIVE_SLOTS):
                key = spec,i,slot
                gear = original | {slot:i}
                trial = with_gear(engine,profile,original | {slot:engine_id(engine,i)})
                if index not in valid or not limits.valid(gear):
                    if index in valid:
                        conflicts.append(key)
                    require(key not in allowed,"Invalid native placement")
                    refuse(checked_row,catalog,spec,gear,slot,trial)
                    excluded += 1
                    continue
                row,result = checked_row(catalog,spec,gear,slot,trial)
                require(row["id"]==engine_id(engine,i) and slot in row["equipSlots"] and
                        allowed[key]==[digest(item),digest(trial),digest(row),result],"Changed placement")
                seen.append(key)
                for change in (dict(seed=3241702),dict(duration=121),dict(iterations=749),dict(race="Orc")):
                    refuse(checked_row,catalog,spec,gear,slot,trial | change)
                    mutations += 1
                changed = deepcopy(item)
                changed["scalingOptions"]["0"]["stats"][str(STAT)] += 1
                altered = copy(catalog)
                altered.items = catalog.items | {i:changed}
                refuse(checked_row,altered,spec,gear,slot,trial)
                mutations += 1
    require(len(domain)==19 and set(seen)==set(allowed) and len(seen)==149 and
            len(conflicts)==7 and excluded==2758 and mutations==745 and target_changes==45,
            "Incomplete piercing placement matrix")
    return dict(allowed=seen,conflicts=conflicts,excluded=excluded,mutations=mutations,targets=target_changes)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database","bundle"):
        parser.add_argument("--"+key,type=Path,required=True)
    print(json.dumps(verify(**vars(parser.parse_args())),indent=2))
