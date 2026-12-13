"""Reproduce the exact Uldaman DEV ring winner and compare the injected stat vector."""
import argparse
import json
import math
from pathlib import Path
import statistics

from auctions import Buyouts
from inventory import WOWSIMS
from loot_sources import add_drops
from market_jobs import demos, import_request
from player_gear import PlayerGear
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_suffix_drops import injected


def replay(bundle, database, reports):
    run=json.loads((reports/"forever-roll-dev.json").read_bytes())
    if (run["engineRevision"]!=WOWSIMS or run["slots"]!=[10] or run["locations"]!=["uldaman"] or
        run["source"]!="loot" or not run["randomProperties"] or run["observedRates"]):
        raise ValueError("Wrong search scope or unexpected roll estimate")
    catalog=MarketCatalog.load(database)
    profile=import_request(demos()["mage-fire"])
    profile["simOptions"]=dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
    items=profile["raid"]["parties"][0]["players"][0]["equipment"]["items"]
    items[10]={}
    player=PlayerGear(profile,catalog)
    winner=run["bestDps"]
    change,=winner["changes"]
    if (change["slot"]!="Finger1" or change["oldItem"]!={} or change["acquisition"]!="loot" or
        winner["purchases"] or winner["copper"]):
        raise ValueError("Unexpected purchase or slot")
    items[10]=change["item"]
    gear=PlayerGear(profile,catalog).original
    variant=gear[10].variant
    if variant.base!=11118 or not variant.suffix or gear[10].enchant:
        raise ValueError("Expected a specific roll on Archaedic Stone")
    book=Buyouts([])
    add_drops(book,["uldaman"],player.faction)
    if player.receipt(gear,book,0) is not None:
        raise ValueError("A conditional drop was charged as fixed loot")
    add_drops(book,["uldaman"],player.faction,random_properties=True)
    if player.receipt(gear,book,0)!=(0,()) or book.drops[variant]!=change["sources"] or catalog.name(variant)!=change["name"]:
        raise ValueError("Incorrect source or property")
    with Reference(bundle/"score") as engine, Reference(bundle/"score") as manual:
        before=player.fight(engine,player.original)
        scores=player.fight(engine,gear)
        control=manual.score(injected(player.request,10,variant,catalog))
    if scores!=control:
        raise ValueError("Equipped and independently injected stats disagree")
    delta=[a-b for a,b in zip(scores,before,strict=True)]
    proof=dict(baseline=statistics.mean(before),dps=statistics.mean(scores),gain=statistics.mean(delta),
               error=statistics.stdev(delta)/math.sqrt(len(delta)))
    actual=[run["baselineDps"],winner["dps"],winner["gain"],winner["gainStandardError"]]
    if len(delta)!=750 or any(not math.isclose(x,y,abs_tol=1e-8,rel_tol=0) for x,y in zip(proof.values(),actual)):
        raise ValueError("DEV winner did not reproduce")
    proof.update(engine=WOWSIMS,item=change["item"],samples=len(scores),directMatchesInjected=True,availableByDefault=False)
    (reports/"forever-roll-winner.json").write_text(json.dumps(proof,indent=2)+"\n")
    print("PASS",proof)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    for name in ("database","bundle","reports"):
        parser.add_argument("--"+name,required=True,type=Path)
    replay(**vars(parser.parse_args()))
