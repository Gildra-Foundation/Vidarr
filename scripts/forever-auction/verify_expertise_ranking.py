"""Enumerate the two hunter main-hand pools directly and compare them to the DEV receipts."""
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
from verify_expertise_search import body


def measure(database,bundle,report):
    require((bundle/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Unexpected WoWSims")
    catalog = MarketCatalog.load(database)
    profile = import_request(body()["profile"])
    profile["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
    player = PlayerGear(profile,catalog)
    results = {}
    with Reference(bundle/"score") as direct:
        base = player.fight(direct,player.original)
        for zone,count in (("blackmaw-hold",3),("blackrock-spire",9)):
            book = Buyouts([])
            add_drops(book,[zone],player.faction)
            rows = []
            for v,sources in book.drops.items():
                if 14 not in player.eligible_slots(catalog.items[v.base]):
                    continue
                gear = list(player.original)
                gear[14] = Worn(v.base,v.suffix)
                require(not v.suffix and player.valid(gear) and player.receipt(gear,book,0)==(0,()),"Unexpected loot")
                scores = player.fight(direct,gear)
                require(len(scores)==len(base)==750 and min(scores+base)>0,"Invalid scores")
                row = dict(id=v.base,npcs=sorted(s["npcId"] for s in sources),samples=digest(scores),
                           dps=mean(scores),**paired(base,scores,1))
                print(zone,v.base,row["dpsPerUnit"],flush=True)
                rows.append(row)
            require(len(rows)==count,"Changed hunter domain")
            winner = max((x for x in rows if x["dpsPerUnit"]>1.96*x["standardError"]),key=lambda x:x["dps"])
            results[zone] = dict(rows=rows,winner=winner["id"])
    report.write_text(json.dumps(dict(reference=WOWSIMS,baseline=mean(base),samples=digest(base),zones=results),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
