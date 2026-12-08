"""Reproduce the two DEV Scholomance wrist controls, including the native refusal."""
import argparse
from copy import deepcopy
import json
import math
from pathlib import Path
import statistics

from auctions import Buyouts
from inventory import WOWSIMS
from loot_sources import add_drops
from market_jobs import demos, import_request
from native_loot import compare
from player_gear import PlayerGear
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import check, preset, require


def verify(database,reference,native,reports):
    catalog=MarketCatalog.load(database)
    runs=json.loads((reports/"forever-set-dev.json").read_bytes())
    rows=[]
    require([r["companion"] for r in runs]==[None,14626],"Missing second control")
    with Reference(reference/"score") as engine:
        for run in runs:
            control=import_request(demos()["mage-fire"])
            gear=control["raid"]["parties"][0]["players"][0]["equipment"]["items"]
            gear[5]={}
            if run["companion"]:
                gear[4]={"id":14626}
            player=PlayerGear(control,catalog)
            require(player.valid(player.original),"Invalid control")
            require(run["engineRevision"]==WOWSIMS and run["locations"]==["scholomance"] and
                    run["slots"]==[5] and run["mode"]=="full" and run["domainExhausted"],"Changed control")
            winner=run["bestDps"]
            check(winner,run)
            change,=winner["changes"]
            require(change["slot"]=="Wrist" and change["item"]=={"id":14629} and change["oldItem"]=={}
                    and change["acquisition"]=="loot" and not winner["lots"],"Unexpected wrist replacement")
            control["simOptions"]=dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
            trial=deepcopy(control)
            trial["raid"]["parties"][0]["players"][0]["equipment"]["items"][5]={"id":14629}
            equipped=PlayerGear(trial,catalog)
            members=[i.base for i in equipped.original if i.base and catalog.items[i.base].get("setId")==122]
            require(equipped.valid(equipped.original) and members==([14626,14629] if run["companion"] else [14629]),
                    "Unexpected set membership")
            before,after=engine.score(control),engine.score(trial)
            delta=[a-b for b,a in zip(before,after,strict=True)]
            values=[statistics.mean(before),statistics.mean(after),statistics.mean(delta),
                    statistics.stdev(delta)/math.sqrt(len(delta))]
            actual=[run["baselineDps"],winner["dps"],winner["gain"],winner["gainStandardError"]]
            require(len(delta)==750 and all(math.isclose(a,b,abs_tol=1e-8,rel_tol=0)
                    for a,b in zip(values,actual,strict=True)),"WoWSims mismatch")
            book=Buyouts([])
            add_drops(book,run["locations"],player.faction)
            try:
                result=compare(native,"mage-fire",player,book,winner["changes"],winner=winner,
                               budget=0,slots=[5],verify=True)
            except ValueError as exc:
                if not run["companion"] or str(exc)!="Set bonus cannot be excluded":
                    raise
                result={"unsupported":True}
            else:
                require(not run["companion"],"Unexpected native result for active set")
                preset(run,"mage-fire","bestDps","native")
            require(json.loads(json.dumps(result))==run["native"],"Native result differs")
            rows.append(dict(spec="mage-fire",goal="bestDps",members=members,changes={5:change["item"]},
                             baseline=values[0],dps=values[1],gain=values[2],standardError=values[3],presetCheck=result))
            print(members,values[2],result.get("gain","set bonus rejected"),flush=True)
    (reports/"forever-set-replay.json").write_text(json.dumps(dict(revision=runs[0]["revision"],
        engine=WOWSIMS,iterations=750,seed=3241701,rows=rows),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("database","reference","native","reports"):
        parser.add_argument("--"+key,type=Path,required=True)
    verify(**vars(parser.parse_args()))
