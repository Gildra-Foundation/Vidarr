"""Measure non-mana profiles with a real item and an independently restatted twin."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
from statistics import mean

from auctions import EquipLimits, with_gear
from calibrate import digest, Scorer, SLOTS
from native_conditional_events import project
from native_loot import catalog_data, validate_set_change
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls, neutral_data
from verify_native_hands import check_state
from verify_utility import primary

ITEMS = {18321:(14,"main_hand"),273827:(14,"main_hand"),273137:(15,"off_hand")}


def measure(database,bundle,probe,reference,folder,spec,*,items=ITEMS,melee=True):
    catalog = MarketCatalog.load(database)
    engine,profile,original,player = dict(controls(bundle,catalog))[spec]
    profile.update(iterations=750,duration=120,seed=3241701)
    with (Reference(reference/"score") as direct,Reference(reference/"score-effect") as clean,
          (folder/f"{spec}-hands.jsonl").open("x") as stream):
        for i,(index,slot) in items.items():
            item = catalog.items[i]
            translated = project(catalog,i,spec)
            gear = validate_set_change(catalog,original,{slot:i})
            require(index in player.eligible_slots(item) and EquipLimits(catalog.items).valid(gear),"Illegal item")
            q = primary(player,index,i)
            q["simOptions"]["iterations"] = 750
            stripped = deepcopy(q)
            stripped["raid"]["parties"][0]["players"][0]["equipment"]["items"][index]["id"] += 82000000
            a = direct.score(q)
            b = clean.score(stripped)
            require(a==b and len(a)==750 and min(a)>0,"Unexpected primary gain")
            trial = with_gear(engine,profile,gear)
            with (catalog_data(bundle,engine,{i},[translated]) as data,
                  neutral_data(data,{i}) as blank,Scorer(bundle,data) as scorer,
                  Scorer(bundle,blank) as neutral,Scorer(probe,data) as diagnostic):
                actual = scorer.score(engine,trial)
                observed = diagnostic.score(engine,trial)
                starts,attempts = observed.pop("starts"),observed.pop("attempts")
                check_state(engine,gear,slot,translated,item,actual,observed)
                bonus = dict(slot=SLOTS[slot],changes=translated["stats"]) if translated["stats"] else None
                restored = neutral.score(engine,trial,bonus)
                require(restored==actual and starts==len(actual["scores"])==750 and (attempts>0)==melee and attempts>=0
                        and min(actual["scores"])>0,"Different native trial")
            row = dict(id=i,spec=spec,slot=slot,primary=digest(a),stripped=digest(b),request=digest(q),
                       item=digest(item),row=digest(translated),trial=digest(trial),after=digest(actual),
                       observed=digest(observed),restored=digest(restored),starts=starts,attempts=attempts,
                       dps=mean(actual["scores"]))
            stream.write(json.dumps(row)+"\n")
            stream.flush()
            print(spec,i,starts,attempts,flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","probe","reference","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--spec",choices=("rogue-combat","warrior-fury"),required=True)
    measure(**vars(parser.parse_args()))
