"""Cross-check only rotations without melee rolls and without a measurable expertise contribution."""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from statistics import mean

from auctions import EquipLimits, with_gear
from calibrate import digest, Scorer, SLOTS
from inventory import FOREVERSIMS
from native_hands import translate
from native_justice import PATCH
from native_loot import catalog_data
from native_regen import REVISIONS
from native_utility import ENCOUNTER
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls
from verify_native_hands import check_state

PRIMARY = "5017e903e03449597a0fa103658bfa765815bdd51b3b6d9da72049c97473a354"


def measure(database,bundle,diagnostic,primary,report):
    require(hashlib.sha256(primary.read_bytes()).hexdigest()==PRIMARY,"Wrong primary data")
    for folder in (bundle,diagnostic):
        require((folder/"FOREVERSIMS-REVISION").read_text().strip()==FOREVERSIMS,"Unknown simulator")
    require((bundle/"JUSTICE-REVISION").read_text().strip()==PATCH and not (diagnostic/"JUSTICE-REVISION").exists(),
            "Invalid simulator builds")
    catalog = MarketCatalog.load(database)
    presets = dict(controls(bundle,catalog))
    rows = []
    for source in json.loads(primary.read_bytes())["rows"]:
        spec,ident = source["spec"],source["id"]
        if spec not in {"druid-balance","hunter-marksmanship"}:
            continue
        require(source["slot"]==14 and source["identicalFights"]==750 and not source["clearOffHand"]
                and source["full"]==source["removed"]==source["restored"],"Active primary effect")
        engine,profile,original,player = presets[spec]
        profile.update(iterations=750,seed=3241701,duration=120)
        gear = original | dict(main_hand=ident)
        require(engine=="spec" and not original.get("off_hand") and EquipLimits(catalog.items).valid(gear)
                and digest(player.request["encounter"])==ENCOUNTER,"Different profile")
        item = deepcopy(catalog.items[ident])
        require(item["scalingOptions"]["0"]["stats"].pop("21")==source["rating"],"Wrong rating")
        record = translate(MarketCatalog([item],[]),ident,engine,ident)
        control = with_gear(engine,profile,original)
        trial = with_gear(engine,profile,gear)
        with (catalog_data(bundle,engine,{ident},[record]) as data,
              catalog_data(bundle,engine,{ident},[record | dict(stats={})]) as neutral,
              Scorer(bundle,data) as direct, Scorer(diagnostic,data) as observed,
              Scorer(bundle,neutral) as injected):
            before = direct.score(engine,control)
            if spec=="druid-balance":
                try:
                    direct.score(engine,trial)
                except ValueError as exc:
                    require(str(exc)=="Item 280059 cannot be equipped in Main Hand by Druid.","Unknown refusal")
                    print("Druid polearm is not supported by this native engine",flush=True)
                    continue
                raise ValueError("Recheck druid polearm eligibility")
            after = direct.score(engine,trial)
            check = observed.score(engine,trial)
            starts,attempts = check.pop("starts"),check.pop("attempts")
            print(spec,ident,starts,attempts,flush=True)
            require(starts==750 and attempts==0,"Active native melee attacks")
            check_state(engine,gear,"main_hand",record,item,after,check)
            restored = injected.score(engine,trial,dict(slot=SLOTS["main_hand"],changes=record["stats"]))
            require(restored==after and len(after["scores"])==len(before["scores"])==750
                    and min(after["scores"]+before["scores"])>0,"Different native replay")
            rows.append(dict(spec=spec,id=ident,rating=source["rating"],item=digest(catalog.items[ident]),
                             row=digest(record),starts=starts,attempts=attempts,control=digest(control),
                             trial=digest(trial),before=digest(before),after=digest(after),restored=digest(restored),
                             gain=mean(after["scores"])-mean(before["scores"])))
    require(len(rows)==2,"Missing cases")
    report.write_text(json.dumps(dict(**REVISIONS,patch=PATCH,primary=PRIMARY,encounter=ENCOUNTER,rows=rows),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","diagnostic","primary","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
