"""Cross-check raw stat injection, effective armor, placement and every paired fight."""
import argparse
import hashlib
import json
from pathlib import Path

from auctions import EquipLimits, with_gear
from calibrate import digest, Scorer, SLOTS
from inventory import FOREVERSIMS
from native_ironweave import project
from native_justice import PATCH
from native_loot import catalog_data
from native_regen import REVISIONS
from native_utility import ENCOUNTER
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls

PRIMARY = "e4c38226e190638e4e397310b18463a9840b5345adeea5616e9839eb852e0ece"


def measure(database,bundle,diagnostic,primary,report):
    require(hashlib.sha256(primary.read_bytes()).hexdigest()==PRIMARY,"Wrong primary data")
    for path in (bundle,diagnostic):
        require((path/"FOREVERSIMS-REVISION").read_text().strip()==FOREVERSIMS,"Unknown revision")
    require((bundle/"JUSTICE-REVISION").read_text().strip()==PATCH and
            not (diagnostic/"JUSTICE-REVISION").exists(),"Wrong regular or diagnostic build")
    catalog = MarketCatalog.load(database)
    presets = dict(controls(bundle,catalog))
    rows = []
    for source in json.loads(primary.read_bytes())["rows"]:
        spec,ident,slot = (source[k] for k in ("spec","id","slot"))
        engine,profile,original,player = presets[spec]
        profile.update(iterations=750,duration=120,seed=3241701)
        gear = original | {slot:ident}
        require(engine=="spec" and digest(player.request["encounter"])==ENCOUNTER
                and EquipLimits(catalog.items).valid(gear) and source["item"]==digest(catalog.items[ident])
                and source["full"]==source["removed"],"Unexpected control")
        trial = with_gear(engine,profile,gear)
        row = project(catalog,ident,spec,slot,gear)
        print(spec,ident,slot,flush=True)
        with (catalog_data(bundle,engine,{ident},[row]) as data,
              catalog_data(bundle,engine,{ident},[row | dict(stats={})]) as neutral,
              Scorer(bundle,data) as direct, Scorer(diagnostic,data) as observed,
              Scorer(bundle,neutral) as injected):
            actual = direct.score(engine,trial)
            check = observed.score(engine,trial)
            starts,losses = check.pop("starts"),check.pop("losses")
            placement = check.pop("placement")
            check.pop("skill")
            require(starts==750 and placement["ids"]==[x for x in gear.values() if x] and actual==check,
                    "Unexpected placement or diagnostic replay")
            restored = injected.score(engine,trial,dict(slot=SLOTS[slot],changes=row["stats"]))
            merged = row["stats"].copy()
            merged["armor"] += source["rating"]
            changed = injected.score(engine,trial,dict(slot=SLOTS[slot],changes=merged))
            require(actual==restored and actual["scores"]==changed["scores"] and len(actual["scores"])==750
                    and min(actual["scores"])>0 and changed["stats"]["armor"]-actual["stats"]["armor"]==source["rating"],
                    "Changed DPS or unexpected armor")
            rows.append(dict(spec=spec,id=ident,slot=slot,item=source["item"],trial=digest(trial),row=digest(row),
                             direct=digest(actual),restored=digest(restored),starts=starts,losses=losses,
                             armor=actual["stats"]["armor"],converted=changed["stats"]["armor"],
                             scores=digest(actual["scores"]),convertedScores=digest(changed["scores"])))
    require(len(rows)==12,"Incomplete controls")
    report.write_text(json.dumps(dict(**REVISIONS,patch=PATCH,primary=PRIMARY,encounter=ENCOUNTER,rows=rows),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","diagnostic","primary","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
