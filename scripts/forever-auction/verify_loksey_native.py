"""Measure non-attacking slot 17 against each supported single-target encounter."""
import argparse
import json
from pathlib import Path
from statistics import mean

from auctions import EquipLimits, with_gear
from calibrate import digest, Scorer, SLOTS
from inventory import FOREVERSIMS, WOWSIMS
from native_justice import ITEM as JUSTICE, PATCH
from native_loot import catalog_data
from native_mobs import TYPES, targeted
from native_ranged import stat_row
from variants import CATALOG_SHA256, MarketCatalog
from verify_creature_slots import stripped
from verify_dev_gear import require
from verify_native_drops import controls, neutral_data
from verify_native_hands import candidates, check_state
from verify_passive_ranged import without_damage

ITEM = 274292


def measure(database,bundle,diagnostic,report):
    catalog = MarketCatalog.load(database)
    for folder in (bundle,diagnostic):
        require((folder/"FOREVERSIMS-REVISION").read_text().strip()==FOREVERSIMS, "Unexpected engine")
    # build-engine.sh emits this deployment marker only for the regular binary.
    # The instrumented binary must reproduce all 750 individual scores and stats.
    require((bundle/"JUSTICE-REVISION").read_text().strip()==PATCH and
            not (diagnostic/"JUSTICE-REVISION").exists(), "Wrong normal or diagnostic bundle")
    item = catalog.items[ITEM]
    require(candidates(catalog)[ITEM]==[["scarlet-monastery",3974,True]] and item["mobTypes"]==[1]
            and item["scalingOptions"]["0"]["mobTypeStats"]==[{"mobTypes":[1],"stats":{"14":9,"15":9}}],
            "Changed source or conditional bonus")
    eligible = {s:values for s,values in controls(bundle,catalog)
                if not s.endswith("-orc-control") and 16 in values[3].eligible_slots(item)}
    require(set(eligible)=={"rogue-combat","warrior-fury"},"Changed class restrictions")
    rows = []
    for active in (True,False):
        record = stat_row(stripped(catalog,ITEM,active),ITEM)
        stats = {"stamina":4,"attackPower":13 if active else 4}
        require(record["stats"]==stats,"Unexpected translation")
        with (catalog_data(bundle,"spec",{ITEM},[record]) as data,
              catalog_data(bundle,"spec",{ITEM},[without_damage(record)]) as passive,
              neutral_data(data,{ITEM}) as neutral,
              Scorer(bundle,data) as direct, Scorer(diagnostic,data) as observed,
              Scorer(bundle,neutral) as probe, Scorer(bundle,passive) as stripped_score):
            for spec,(engine,profile,original,_) in eligible.items():
                gear = original | {"ranged":ITEM}
                require(engine=="spec" and not original.get("ranged") and JUSTICE in original.values()
                        and EquipLimits(catalog.items).valid(gear),"Different starting equipment")
                profile.update(seed=3241701,duration=120,iterations=750)
                for target in TYPES:
                    if (target==1)!=active:
                        continue
                    preset = targeted(profile,engine,target)
                    trial = with_gear(engine,preset,gear)
                    baseline = with_gear(engine,preset,original)
                    before = direct.score(engine,baseline)
                    after = direct.score(engine,trial)
                    check = observed.score(engine,trial)
                    starts, attempts = check.pop("starts"),check.pop("attempts")
                    require(starts==750 and attempts==0,"Ranged attack in this rotation")
                    check_state(engine,gear,"ranged",record,item,after,check)
                    restored = probe.score(engine,trial,dict(slot=SLOTS["ranged"],changes=stats))
                    no_damage = stripped_score.score(engine,trial)
                    require(after==restored==no_damage and len(after["scores"])==len(before["scores"])==750
                            and min(after["scores"])>0 and min(before["scores"])>0,"Different passive contribution")
                    gain = mean(after["scores"])-mean(before["scores"])
                    rows.append(dict(spec=spec,target=target,stats=stats,row=digest(record),trial=digest(trial),
                                     control=digest(baseline),before=digest(before),after=digest(after),
                                     restored=digest(restored),passive=digest(no_damage),starts=starts,attempts=attempts,gain=gain))
                    print(spec,target,gain,flush=True)
    report.write_text(json.dumps(dict(catalog=CATALOG_SHA256,native=FOREVERSIMS,reference=WOWSIMS,
                                      patch=PATCH,item=digest(item),rows=rows),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","diagnostic","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
