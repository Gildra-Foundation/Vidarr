"""Probe off-hand identity, armor, block and zero-swing hunter controls."""
import argparse
import json
from pathlib import Path

from auctions import EquipLimits, with_gear
from calibrate import digest, Scorer, SLOTS
from native_conditional_events import project
from native_loot import catalog_data, validate_set_change
from native_regen import REVISIONS
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls, neutral_data
from verify_native_hands import check_state
from verify_shield_events import CLAW, SHIELDS


def measure(database,bundle,probe,folder):
    catalog = MarketCatalog.load(database)
    for path in (bundle,probe):
        require((path/"FOREVERSIMS-REVISION").read_text().strip()==REVISIONS["native"],"Different engine")
    examples = dict(controls(bundle,catalog))
    with (folder/"native.jsonl").open("x") as stream:
        for spec,ids in (("hunter-marksmanship",[CLAW]),("warrior-fury",list(SHIELDS))):
            engine,profile,original,player = examples[spec]
            profile.update(iterations=750,duration=120,seed=3241701)
            rows = {i:project(catalog,i,spec) for i in ids}
            with (catalog_data(bundle,engine,set(ids),list(rows.values())) as data,
                  neutral_data(data,set(ids)) as blank,Scorer(bundle,data) as direct,
                  Scorer(bundle,blank) as neutral,Scorer(probe,data) as counter):
                for i,row in rows.items():
                    gear = validate_set_change(catalog,original,{"off_hand":i})
                    require(EquipLimits(catalog.items).valid(gear) and 15 in player.eligible_slots(catalog.items[i]),
                            "Unexpected off hand")
                    trial = with_gear(engine,profile,gear)
                    actual = direct.score(engine,trial)
                    check = counter.score(engine,trial)
                    starts,attempts = check.pop("starts"),check.pop("attempts")
                    check_state(engine,gear,"off_hand",row,catalog.items[i],actual,check)
                    bonus = dict(slot=SLOTS["off_hand"],changes=row["stats"]) if row["stats"] else None
                    restored = neutral.score(engine,trial,bonus)
                    require(actual==restored and starts==len(actual["scores"])==750 and min(actual["scores"])>0
                            and (attempts==0)==(i==CLAW),"Inconsistent native controls")
                    result = dict(spec=spec,id=i,starts=starts,attempts=attempts,trial=digest(trial),
                                  item=digest(catalog.items[i]),row=digest(row),full=digest(actual),
                                  restored=digest(restored),observed=digest(check))
                    stream.write(json.dumps(result)+"\n")
                    stream.flush()
                    print(spec,i,starts,attempts,flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","probe","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
