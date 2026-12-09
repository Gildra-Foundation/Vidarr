"""Measure non-shooting rotations with a positive hunter control."""
import argparse
from copy import copy, deepcopy
import json
from pathlib import Path

from auctions import EquipLimits, with_gear
from calibrate import digest, Scorer, SLOTS
from native_hands import translate
from native_loot import catalog_data
from native_ranged import stat_row
from native_regen import REVISIONS
from native_utility import ENCOUNTER
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls, neutral_data
from verify_native_hands import check_state
from verify_passive_ranged import hunter, without_damage

ITEMS = (3078,9412,18388,274425)


def project(catalog,i):
    item = deepcopy(catalog.items[i])
    del item["itemEffects"],item["procRate"]
    if i==18388:
        require(item.pop("creatureFamilies")==[4] and item.pop("pseudoStats")==[0]*24+[1]+[0]*15,
                "Unexpected creature or skill")
    plain = copy(catalog)
    plain.items = catalog.items | {i:item}
    return stat_row(plain,i) if i==274425 else translate(plain,i,"spec",i)


def measure(database,bundle,probe,folder):
    catalog = MarketCatalog.load(database)
    for path in (bundle,probe):
        require((path/"FOREVERSIMS-REVISION").read_text().strip()==REVISIONS["native"],"Different engine")
    with (folder/"native.jsonl").open("x") as stream:
        for spec,(engine,profile,original,player) in controls(bundle,catalog):
            if spec.endswith("-orc-control"):
                continue
            profile.update(iterations=750,duration=120,seed=3241701)
            if spec=="hunter-marksmanship":
                result = hunter(bundle,probe,profile,original)
                (folder/"hunter.json").write_text(json.dumps(result,indent=2)+"\n")
                continue
            records = {i:project(catalog,i) for i in ITEMS if 16 in player.eligible_slots(catalog.items[i])}
            if not records:
                continue
            require(engine=="spec" and not original.get("ranged") and digest(player.request["encounter"])==ENCOUNTER,
                    "Unexpected starting state")
            with (catalog_data(bundle,engine,set(records),list(records.values())) as data,
                  catalog_data(bundle,engine,set(records),[without_damage(r) for r in records.values()]) as altered,
                  neutral_data(data,set(records)) as blank,
                  Scorer(bundle,data) as direct, Scorer(probe,data) as counter,
                  Scorer(bundle,blank) as neutral, Scorer(bundle,altered) as stripped):
                for i,row in records.items():
                    gear = original | {"ranged":i}
                    require(EquipLimits(catalog.items).valid(gear),"Illegal placement")
                    trial = with_gear(engine,profile,gear)
                    actual = direct.score(engine,trial)
                    observed = counter.score(engine,trial)
                    starts, attempts = observed.pop("starts"), observed.pop("attempts")
                    item = catalog.items[i]
                    check_state(engine,gear,"ranged",row,item,actual,observed)
                    bonus = dict(slot=SLOTS["ranged"],changes=row["stats"]) if row["stats"] else None
                    restored = neutral.score(engine,trial,bonus)
                    weak = stripped.score(engine,trial)
                    require(starts==len(actual["scores"])==750 and attempts==0 and actual==restored==weak
                            and min(actual["scores"])>0,"Different ranged contribution")
                    result = dict(spec=spec,id=i,starts=starts,attempts=attempts,trial=digest(trial),item=digest(item),
                                  row=digest(row),full=digest(actual),restored=digest(restored),weak=digest(weak))
                    stream.write(json.dumps(result)+"\n")
                    stream.flush()
                    print(spec,i,starts,attempts,flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","probe","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
