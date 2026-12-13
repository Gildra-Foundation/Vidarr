"""Score every legal plain axe placement for the unmodified rogue preset."""
import argparse
import json
from pathlib import Path
from statistics import mean

from calibrate import digest
from loot_sources import locations
from market_jobs import demos
from player_gear import Worn
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import require
from verify_ironweave_ranking import inputs
from verify_rogue_axes import ITEMS,SPEC


def measure(database,bundle,report):
    catalog = MarketCatalog.load(database)
    count = 0
    with Reference(bundle/"score") as scorer, report.open("x") as out:
        for i in ITEMS:
            zone, = [k for k,z in locations().items() if any(item["id"]==i for item in z["drops"])]
            p,book = inputs(SPEC,catalog,lambda spec:dict(profile=demos()[spec],locations=[zone]))
            for index in p.eligible_slots(catalog.items[i]):
                gear = list(p.original)
                gear[index] = Worn.from_item({"id":i})
                require(p.valid(tuple(gear)) and p.receipt(tuple(gear),book,0)==(0,()),"Invalid rogue route")
                trial = p.fight(scorer,tuple(gear))
                require(len(trial)==750 and min(trial)>0,"Changed trial")
                out.write(json.dumps(dict(id=i,index=index,zone=zone,sha=digest(trial),dps=mean(trial)))+"\n")
                count += 1
        require(count==9,"Missing primary trials")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
