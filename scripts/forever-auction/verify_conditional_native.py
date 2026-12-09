"""Cross-check each translated slot with the live scorer, event meter and independent stat injection."""
import argparse
from copy import copy, deepcopy
import json
from pathlib import Path
from statistics import mean

from auctions import EquipLimits, with_gear
from calibrate import digest, Scorer
from native_armor import ARMOR, BONUS
from native_hands import translate
from native_justice import PATCH
from native_loot import catalog_data, validate_set_change
from native_mobs import targeted
from native_regen import REVISIONS
from native_utility import ENCOUNTER
from variants import MarketCatalog
from verify_conditional_events import ITEMS, SPECS
from verify_dev_gear import require
from verify_native_drops import controls, neutral_data
from verify_native_hands import check_state

MELEE = tuple(i for i in ITEMS if i not in (11750,17780))


def project(catalog, ident, spec):
    item = deepcopy(catalog.items[ident])
    for key in ("itemEffects","procRate","creatureFamilies","mobTypes","setId","setName"):
        item.pop(key,None)
    scaling = item["scalingOptions"]["0"]
    if "mobTypeStats" in scaling:
        require(ident==10805 and scaling.pop("mobTypeStats")==[{"mobTypes":[8],"stats":{"14":15,"15":15}}],
                "Unexpected creature stats")
    stats = scaling.get("stats",{})
    if str(BONUS) in stats:
        require(ident==17943 and stats.pop(str(BONUS))==40, "Unexpected bonus armor")
        if spec!="priest-shadow":
            stats[str(ARMOR)] = 40
    plain = copy(catalog)
    plain.items = catalog.items | {ident:item}
    return translate(plain,ident,"spec",ident)


def measure(database,bundle,probe,output):
    for folder in (bundle,probe):
        require((folder/"FOREVERSIMS-REVISION").read_text().strip()==REVISIONS["native"],"Wrong native revision")
    require((bundle/"JUSTICE-REVISION").read_text().strip()==PATCH,"Wrong native patch")
    catalog = MarketCatalog.load(database)
    with output.open("x") as stream:
        def emit(row):
            stream.write(json.dumps(row,allow_nan=False)+"\n")
            stream.flush()
        for spec,(engine,profile,original,player) in controls(bundle,catalog):
            if spec not in SPECS:
                continue
            require(engine=="spec" and not set(original.values()).intersection(MELEE)
                    and digest(player.request["encounter"])==ENCOUNTER,"Unexpected preset")
            profile.update(iterations=750,seed=3241701,duration=120)
            items = {i:project(catalog,i,spec) for i in MELEE if 14 in player.eligible_slots(catalog.items[i])}
            with (catalog_data(bundle,engine,set(items),list(items.values())) as data,
                  neutral_data(data,set(items)) as blank,Scorer(bundle,data) as direct,
                  Scorer(bundle,blank) as neutral,Scorer(probe,data) as counted):
                for i,row in items.items():
                    item = catalog.items[i]
                    if original.get("off_hand") and item["handType"]==4:
                        emit(dict(spec=spec,id=i,excluded="occupied off-hand"))
                        continue
                    gear = validate_set_change(catalog,original,{"main_hand":i})
                    require(EquipLimits(catalog.items).valid(gear),"Invalid native control")
                    config = targeted(profile,engine,3) if item.get("mobTypes") else profile
                    trial = with_gear(engine,config,gear)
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
                            "Different injection or incomplete trials")
                    emit(dict(spec=spec,id=i,item=digest(item),row=digest(row),trial=digest(trial),
                              after=digest(actual),restored=digest(restored),observed=digest(observed),
                              starts=starts,attempts=attempts,dps=mean(actual["scores"])))
                    print(spec,i,starts,attempts,flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","probe","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
