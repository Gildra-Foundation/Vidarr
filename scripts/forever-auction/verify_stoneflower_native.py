"""Cross-check raw stat injection, effective armor, placement and every paired fight."""
import argparse
import hashlib
import json
from pathlib import Path

from auctions import EquipLimits, with_gear
from calibrate import digest, Scorer, SLOTS
from inventory import FOREVERSIMS
from native_stoneflower import project, DELTAS
from verify_native_hands import check_state
from native_justice import PATCH
from native_loot import catalog_data
from native_regen import REVISIONS
from native_utility import ENCOUNTER
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls

PRIMARY = "1ad7d10c08b4fd531a250eb15222d619a193d2ef738cff312e6e8afce15b8d4b"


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
                and source["bonusDelta"]==DELTAS[spec],"Unexpected control")
        trial = with_gear(engine,profile,gear)
        row = project(catalog,spec,gear)
        print(spec,ident,slot,flush=True)
        with (catalog_data(bundle,engine,{ident},[row]) as data,
              catalog_data(bundle,engine,{ident},[row | dict(stats={})]) as neutral,
              Scorer(bundle,data) as direct, Scorer(diagnostic,data) as observed,
              Scorer(bundle,neutral) as injected):
            actual = direct.score(engine,trial)
            check = observed.score(engine,trial)
            starts,losses = check.pop("starts"),check.pop("losses")
            check.pop("skill")
            check_state(engine,gear,slot,row,catalog.items[ident],actual,check)
            require(starts==750 and losses==0,"Missing health checks or health loss")
            restored = injected.score(engine,trial,dict(slot=SLOTS[slot],changes=row["stats"]))
            plain = row["stats"].copy()
            plain.pop("armor",None)
            changed = injected.score(engine,trial,dict(slot=SLOTS[slot],changes=plain))
            require(actual==restored and actual["scores"]==changed["scores"] and len(actual["scores"])==750
                    and min(actual["scores"])>0 and
                    abs(actual["stats"]["armor"]-changed["stats"]["armor"]-DELTAS[spec])<1e-8,
                    "Changed DPS or unexpected armor")
            rows.append(dict(spec=spec,id=ident,slot=slot,item=source["item"],trial=digest(trial),row=digest(row),
                             direct=digest(actual),restored=digest(restored),starts=starts,losses=losses,
                             armor=actual["stats"]["armor"],stripped=changed["stats"]["armor"],
                             scores=digest(actual["scores"]),strippedScores=digest(changed["scores"])))
    require(len(rows)==4,"Incomplete controls")
    report.write_text(json.dumps(dict(**REVISIONS,patch=PATCH,primary=PRIMARY,encounter=ENCOUNTER,rows=rows),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","diagnostic","primary","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
