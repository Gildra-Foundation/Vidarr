"""Check placement, melee attempts, and separate stat injection on a ranged preset."""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from auctions import EquipLimits, with_gear
from calibrate import digest, Scorer, SLOTS
from inventory import FOREVERSIMS
from native_dire_offhand import CASES, SPEC, project
from native_justice import PATCH
from native_loot import catalog_data
from native_mobs import targeted
from native_regen import REVISIONS
from native_utility import ENCOUNTER
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls
from verify_native_hands import check_state

PRIMARY = "c66bf73ba2474938e1e0034dda923fb4d7867663ebad022313ac630df878a19d"


def measure(database,bundle,diagnostic,primary,report):
    require(hashlib.sha256(primary.read_bytes()).hexdigest()==PRIMARY,"Wrong primary data")
    for folder in (bundle,diagnostic):
        require((folder/"FOREVERSIMS-REVISION").read_text().strip()==FOREVERSIMS,"Unknown simulator")
    require((bundle/"JUSTICE-REVISION").read_text().strip()==PATCH and not (diagnostic/"JUSTICE-REVISION").exists(),
            "Invalid simulator builds")
    catalog = MarketCatalog.load(database)
    engine,base,original,player = dict(controls(bundle,catalog))[SPEC]
    require(engine=="spec" and not original.get("off_hand") and digest(player.request["encounter"])==ENCOUNTER,
            "Unexpected preset")
    base.update(iterations=750,seed=3241701,duration=120)
    rows = []
    for ident,target in CASES:
        gear = original | dict(off_hand=ident)
        encounter = deepcopy(player.request["encounter"])
        if target==4:
            encounter["targets"][0]["mobType"] = "MobTypeElemental"
        profile = targeted(base,engine,target) if target else base
        require(EquipLimits(catalog.items).valid(gear),"Illegal off hand")
        record = project(catalog,ident,target,gear)
        control = with_gear(engine,profile,original | dict(off_hand=0))
        trial = with_gear(engine,profile,gear)
        with (catalog_data(bundle,engine,{ident},[record]) as data,
              catalog_data(bundle,engine,{ident},[record | dict(stats={})]) as neutral,
              Scorer(bundle,data) as direct, Scorer(diagnostic,data) as observed,
              Scorer(bundle,neutral) as injected):
            before = direct.score(engine,control)
            after = direct.score(engine,trial)
            check = observed.score(engine,trial)
            starts,attempts = check.pop("starts"),check.pop("attempts")
            require(starts==750 and attempts==0,"Active native melee attacks")
            check_state(engine,gear,"off_hand",record,catalog.items[ident],after,check)
            restored = injected.score(engine,trial,dict(slot=SLOTS["off_hand"],changes=record["stats"]))
            require(restored==after and len(after["scores"])==len(before["scores"])==750
                    and min(after["scores"]+before["scores"])>0,"Different native replay")
            rows.append(dict(spec=SPEC,id=ident,target=target,encounter=digest(encounter),item=digest(catalog.items[ident]),
                             row=digest(record),starts=starts,attempts=attempts,control=digest(control),
                             trial=digest(trial),before=digest(before),after=digest(after),restored=digest(restored),
                             stats=record["stats"]))
            print(ident,target,record["stats"],flush=True)
    report.write_text(json.dumps(dict(**REVISIONS,patch=PATCH,primary=PRIMARY,rows=rows),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","diagnostic","primary","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
