"""Enumerate legal Terrace replacements directly and replay the four winning changes."""
import argparse
import json
from pathlib import Path

from native_loot import compare
from variants import MarketCatalog
from verify_armor_swaps import control
from verify_dev_gear import require
from verify_ironweave_ranking import inputs, measure

ZONE = "shapers-terrace"
CASES = {"hands":("hunter-marksmanship",6,ZONE,2),"chest":("paladin-retribution",4,ZONE,3),
         "wand":("mage-fire",16,ZONE,2),"trinket":("mage-fire",12,ZONE,2)}


def body(key):
    spec,slot,zone,_ = CASES[key]
    return dict(profile=control(spec,slot),locations=[zone])


def replay(database, native, folder):
    catalog = MarketCatalog.load(database)
    results = {}
    for key,(spec,slot,_,_) in CASES.items():
        player,book = inputs(key,catalog,body)
        row = json.loads((folder/"before"/f"{slot}-loot.json").read_bytes())
        winner = row["bestDps"]
        changes = json.loads(json.dumps(winner["changes"]))
        change, = changes
        change["sources"] = next(routes for v,routes in book.drops.items() if v.base==change["item"]["id"])
        current = winner | dict(changes=changes)
        try:
            result = compare(native,spec,player,book,changes,winner=current,budget=0,slots=[slot],verify=True)
        except ValueError as exc:
            if key!="trinket" or str(exc)!="Conditional effect or set":
                raise
            print("Declined",str(exc),flush=True)
            result = {"unsupported":True}
        require(json.loads(json.dumps(result))==row["native"],"Different secondary result")
        results[key] = result
        print(key,result.get("gain","declined"),flush=True)
    (folder/"native.json").write_text(json.dumps(results,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","reference","native","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    args = parser.parse_args()
    replay(args.database,args.native,args.folder)
    measure(args.database,args.reference,args.folder/"ranking.json",CASES,body)
