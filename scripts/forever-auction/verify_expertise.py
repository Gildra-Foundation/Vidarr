"""Measure expertise separately from dagger skill, including two-handed replacements."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import subprocess

from calibrate import digest, paired
from inventory import WOWSIMS
from loot_sources import locations
from market_jobs import demos, import_request
from player_gear import PlayerGear, Worn
from reference_calibrate import Reference, perturb
from variants import CATALOG_SHA256, MarketCatalog
from verify_bonus_armor import read_stats
from verify_dev_gear import require

RATING = 21
ITEMS = {18392:5,13163:10,280059:20}


def trials(catalog):
    for spec,raw in sorted(demos().items()):
        request = import_request(deepcopy(raw))
        request["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
        player = PlayerGear(request,catalog)
        for ident,amount in ITEMS.items():
            item = catalog.items[ident]
            require(item["scalingOptions"]["0"]["stats"]["21"]==amount,"Wrong expertise")
            for slot in player.eligible_slots(item):
                require(slot==(15 if ident==18392 else 14),"Wrong placement")
                gear = list(player.original)
                gear[slot] = Worn(ident)
                if slot==14:
                    require(item["handType"]==4,"Not a two-hand swap")
                    gear[15] = Worn()
                if not player.valid(gear):
                    require((spec,ident)==("hunter-marksmanship",18392),"Unexpected exclusion")
                    continue
                q = deepcopy(request)
                items = q["raid"]["parties"][0]["players"][0]["equipment"]["items"]
                items[slot] = {"id":ident}
                clear = slot==14 and bool(player.original[15].base)
                if clear:
                    items[15] = {}
                trial = PlayerGear(q,catalog)
                require(tuple(gear)==tuple(trial.original),"Unexpected gear change")
                yield spec,ident,amount,slot,clear,q


def run(database,bundle,report):
    require((bundle/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Unexpected WoWSims")
    catalog = MarketCatalog.load(database)
    rows = []
    with (subprocess.Popen([bundle/"stats"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as proc,
          Reference(bundle/"score") as direct, Reference(bundle/"score") as independent):
        for spec,ident,amount,slot,clear,q in trials(catalog):
            removed = perturb(q,RATING,-amount,slot)
            restored = perturb(removed,RATING,amount)
            a,b,c = [read_stats(proc,x) for x in (q,removed,restored)]
            require(a==c and a[RATING]-b[RATING]==amount,"Different restored stats")
            scores = direct.score(q)
            reduced = direct.score(removed)
            replay = independent.score(restored)
            require(scores==replay and len(scores)==len(reduced)==750 and min(scores+reduced)>0,"Different fights")
            sources = [[k,d["npcId"]] for k,z in locations().items() for d in z["drops"] if d["id"]==ident]
            require(sources,"No dungeon source")
            row = dict(spec=spec,id=ident,slot=slot,clearOffHand=clear,sources=sources,rating=amount,
                       request=digest(q),full=digest(scores),removed=digest(reduced),restored=digest(replay),
                       **paired(reduced,scores,1))
            rows.append(row)
            print(spec,ident,clear,row["dpsPerUnit"],row["standardError"],flush=True)
        proc.stdin.close()
    require(proc.returncode==0 and len(rows)==9 and sum(r["clearOffHand"] for r in rows)==2,
            "Incomplete legal swaps")
    report.write_text(json.dumps(dict(reference=WOWSIMS,catalog=CATALOG_SHA256,iterations=750,rows=rows),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    run(**vars(parser.parse_args()))
