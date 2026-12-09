"""Enumerate legal single-slot drops directly from the zone catalogue and run WoWSims."""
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
from variants import CATALOG_SHA256, MarketCatalog
from verify_dev_gear import require
from verify_skill_search import CASES, body


def inputs(ident,catalog):
    request = import_request(body(ident)["profile"])
    request["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
    player = PlayerGear(request,catalog)
    book = Buyouts([])
    add_drops(book,[CASES[ident][2]],player.faction)
    return player,book


def measure(database, reference, report):
    require((reference/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Different WoWSims")
    catalog = MarketCatalog.load(database)
    results = {}
    with Reference(reference/"score") as direct:
        for ident,(_,index,_) in CASES.items():
            player,book = inputs(ident,catalog)
            require(not player.original[index].base and player.valid(player.original),"Wrong baseline")
            rejected = []
            for own in player.owned:
                if index in player.eligible_slots(catalog.items[own.base]):
                    gear = list(player.original)
                    gear[index] = own
                    require(ident==280068 and own==player.original[14] and own.base==22384
                            and not player.valid(gear) and player.receipt(gear,book,0) is None,
                            "Unexpected owned alternative")
                    rejected.append(own.base)
            require(rejected==([22384] if ident==280068 else []),"Changed inventory")
            base = player.fight(direct,player.original)
            require(len(base)==750 and min(base)>0,"Invalid baseline scores")
            rows = []
            for v,sources in book.drops.items():
                if index not in player.eligible_slots(catalog.items[v.base]):
                    continue
                gear = list(player.original)
                gear[index] = Worn(v.base,v.suffix)
                if not player.valid(gear) or player.receipt(gear,book,0)!=(0,()):
                    continue
                scores = player.fight(direct,gear)
                require(not v.suffix and len(scores)==750 and min(scores)>0,"Unexpected candidate")
                row = dict(id=v.base,samples=digest(scores),dps=mean(scores),npcs=sorted(s["npcId"] for s in sources),
                           **paired(base,scores,1))
                rows.append(row)
                print(ident,v.base,row["dpsPerUnit"],flush=True)
            require(ident in {r["id"] for r in rows},"Missing skill item")
            best = max((r for r in rows if r["dpsPerUnit"]>1.96*r["standardError"]),key=lambda r:r["dps"],default=None)
            results[ident] = dict(rows=rows,rejected=rejected,winner=best["id"] if best else None,baseline=mean(base),samples=digest(base))
    report.write_text(json.dumps(dict(reference=WOWSIMS,catalog=CATALOG_SHA256,cases=results),indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","reference","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
