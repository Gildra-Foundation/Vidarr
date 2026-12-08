"""Recompute the two faction controls without the search service or an auction snapshot."""
import argparse
from copy import deepcopy
import json
from math import sqrt
from pathlib import Path
from statistics import mean,stdev

from loot_sources import locations
from market_jobs import demos,import_request
from player_gear import PlayerGear
from reference_calibrate import Reference
from variants import MarketCatalog


def replay(database,bundle):
    catalog=MarketCatalog.load(database)
    source=locations()["uldaman"]["drops"]
    rows=[]
    with Reference(bundle/"score") as engine:
        for race,faction,side in (("RaceOrc",2,"horde"),("RaceHuman",1,"alliance")):
            demo=deepcopy(demos()["rogue-combat"])
            player=demo["raid"]["parties"][0]["players"][0]
            player["race"]=race
            player["equipment"]["items"][15]={}
            profile=import_request(demo)
            profile["simOptions"]=dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
            gear=PlayerGear(profile,catalog)
            if gear.faction!=faction:
                raise ValueError("Wrong faction")
            allowed={d["id"] for d in source if side not in d.get("friendly",[])
                     and 15 in gear.eligible_slots(catalog.items[d["id"]])}
            if allowed!=({9401} if faction==2 else set()):
                raise ValueError(f"Unexpected eligible alternatives {allowed}")
            before=engine.score(profile)
            after=before
            if allowed:
                trial=deepcopy(profile)
                trial["raid"]["parties"][0]["players"][0]["equipment"]["items"][15]={"id":9401}
                equipped=PlayerGear(trial,catalog)
                if not equipped.valid(equipped.original):
                    raise ValueError("Invalid replacement")
                after=engine.score(trial)
            delta=[a-b for a,b in zip(after,before,strict=True)]
            if len(delta)!=750:
                raise ValueError("Incomplete simulation")
            rows.append(dict(race=race,faction=faction,slot=15,allowed=sorted(allowed),iterations=len(delta),
                             baseline=mean(before),dps=mean(after),gain=mean(delta),error=stdev(delta)/sqrt(len(delta))))
    return rows


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","out"):
        parser.add_argument("--"+name,type=Path,required=True)
    args=parser.parse_args()
    rows=replay(args.database,args.bundle)
    (args.out/"forever-counts-replay.json").write_text(json.dumps(rows,indent=2)+"\n")
    print(rows)
