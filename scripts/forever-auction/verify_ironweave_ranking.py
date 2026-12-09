"""Enumerate every legal single-slot option for each Ironweave control directly in WoWSims."""
import argparse
import json
from pathlib import Path
from statistics import mean

from auctions import Buyouts
from calibrate import digest, paired
from inventory import WOWSIMS
from loot_sources import add_drops
from market_jobs import import_request
from player_gear import PlayerGear, Worn
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import require
from verify_ironweave_search import CASES, body


def inputs(key,catalog,make_body=body):
    request = make_body(key)
    profile = import_request(request["profile"])
    profile["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
    player = PlayerGear(profile,catalog)
    book = Buyouts([])
    add_drops(book,request["locations"],player.faction)
    return player,book


def measure(database,bundle,report,cases=CASES,make_body=body,baseline=0):
    require((bundle/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Unexpected WoWSims")
    catalog = MarketCatalog.load(database)
    results = {}
    with Reference(bundle/"score") as direct:
        for key,(_,slot,_,count) in cases.items():
            player,book = inputs(key,catalog,make_body)
            require(player.valid(player.original) and player.original[slot].base==(22311 if key=="lost4" else baseline),"Bad baseline")
            base = player.fight(direct,player.original)
            rows = []
            for v,sources in book.drops.items():
                if v.base==player.original[slot].base or slot not in player.eligible_slots(catalog.items[v.base]):
                    continue
                gear = list(player.original)
                gear[slot] = Worn(v.base,v.suffix)
                require(not v.suffix and player.valid(gear) and player.receipt(gear,book,0)==(0,()),"Unexpected loot")
                scores = player.fight(direct,gear)
                require(len(scores)==len(base)==750 and min(scores+base)>0,"Invalid scores")
                row = dict(id=v.base,npcs=sorted(s["npcId"] for s in sources),samples=digest(scores),
                           dps=mean(scores),**paired(base,scores,1))
                print(key,v.base,row["dpsPerUnit"],flush=True)
                rows.append(row)
            require(len(rows)==count-1,"Changed domain")
            winner = max((x for x in rows if x["dpsPerUnit"]>1.96*x["standardError"]),key=lambda x:x["dps"])
            results[key] = dict(rows=rows,winner=winner["id"],baseline=mean(base),samples=digest(base))
    report.write_text(json.dumps(dict(reference=WOWSIMS,cases=results),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--stoneflower",action="store_true")
    args = vars(parser.parse_args())
    if args.pop("stoneflower"):
        import verify_stoneflower_search as staff
        args.update(cases=staff.CASES,make_body=staff.body,baseline=6220)
    measure(**args)
