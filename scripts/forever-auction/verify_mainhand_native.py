"""Verify equipped IDs, swing counters and independently injected stats for six native rotations."""
import argparse
import json
from pathlib import Path
from statistics import mean

from auctions import EquipLimits, with_gear
from calibrate import digest, Scorer
from native_justice import PATCH
from native_loot import catalog_data, validate_set_change
from native_mainhand_events import project
from native_regen import REVISIONS
from native_utility import ENCOUNTER
from variants import MarketCatalog
from verify_dev_gear import require
from verify_mainhand_events import ITEMS, SPECS, registrations
from verify_native_drops import controls, neutral_data
from verify_native_hands import check_state


def run(database,checkout,remaining,bundle,probe,part,report):
    for folder in (bundle,probe):
        require((folder/"FOREVERSIMS-REVISION").read_text().strip()==REVISIONS["native"],"Wrong native revision")
    require((bundle/"JUSTICE-REVISION").read_text().strip()==PATCH,"Wrong native patch")
    catalog = MarketCatalog.load(database)
    registry = registrations(checkout,catalog,remaining)
    items = {i:project(catalog,i,r["spell"],r["ppm"]) for i,r in registry.items()}
    with (catalog_data(bundle,"spec",set(items),list(items.values())) as data,
          neutral_data(data,set(items)) as blank,Scorer(bundle,data) as direct,
          Scorer(bundle,blank) as neutral,Scorer(probe,data) as counted,report.open("x") as stream):
        def emit(obj):
            stream.write(json.dumps(obj,separators=(",",":"),allow_nan=False)+"\n")
            stream.flush()
        emit(dict(**REVISIONS,patch=PATCH,part=part,encounter=ENCOUNTER))
        for spec,(engine,profile,original,player) in controls(bundle,catalog):
            if spec not in SPECS and spec!="rogue-combat":
                continue
            require(engine=="spec" and not set(original.values()).intersection(items),"Unexpected native baseline")
            profile.update(iterations=750,seed=3241701,duration=120)
            for i in ITEMS[part::2]:
                positive = spec=="rogue-combat"
                if positive and i!=12590:
                    continue
                item = catalog.items[i]
                if 14 not in player.eligible_slots(item):
                    continue
                row = items[i]
                gear = validate_set_change(catalog,original,{"main_hand":i})
                require(EquipLimits(catalog.items).valid(gear) and not (gear.get("off_hand") and item["handType"]==4),
                        "Invalid native control")
                trial = with_gear(engine,profile,gear)
                try:
                    actual = direct.score(engine,trial)
                except ValueError as exc:
                    if not str(exc).startswith(f"Item {i} cannot be equipped in Main Hand by "):
                        raise
                    emit(dict(spec=spec,id=i,excluded=str(exc)))
                    print("REJECT",spec,i,exc,flush=True)
                    continue
                observed = counted.score(engine,trial)
                starts,attempts = observed.pop("starts"),observed.pop("attempts")
                check_state(engine,gear,"main_hand",row,item,actual,observed)
                bonus = dict(slot="Main Hand",changes=row["stats"]) if row["stats"] else None
                restored = neutral.score(engine,trial,bonus)
                require(restored==actual and starts==len(actual["scores"])==750 and min(actual["scores"])>0,
                        "Native replay or injection mismatch")
                if positive:
                    require(attempts>0,"Inactive melee control")
                emit(dict(spec=spec,id=i,positive=positive,item=digest(item),row=digest(row),trial=digest(trial),
                          after=digest(actual),restored=digest(restored),observed=digest(observed),starts=starts,
                          attempts=attempts,dps=mean(actual["scores"])))
                print(spec,i,starts,attempts,flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","checkout","remaining","bundle","probe","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--part",type=int,choices=(0,1),required=True)
    run(**vars(parser.parse_args()))
