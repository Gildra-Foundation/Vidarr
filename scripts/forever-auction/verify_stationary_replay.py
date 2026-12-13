"""Reconcile stationary DEV searches with all legal alternatives and native controls."""
import argparse
import json
from pathlib import Path

from player_gear import SLOTS
from native_loot import compare
from variants import MarketCatalog
from verify_dev_gear import check, require
from verify_ironweave_ranking import inputs
from verify_stationary_search import CASES, ITEMS, body

PREVIOUS = "0ec7fc705c921525e20425efa4efbcdb50553e6f"


def verify(database,folder,bundle,revision,*,cases=CASES,items=ITEMS,request=body,previous=PREVIOUS,excluded=0):
    catalog = MarketCatalog.load(database)
    reference = json.loads((folder/"complete.json").read_bytes())
    proof = {}
    for key,(spec,slot,zone,count) in cases.items():
        skipped = excluded[key] if isinstance(excluded,dict) else excluded
        old = json.loads((folder/"before"/(key+".json")).read_bytes())
        case = reference["cases"][key]
        best = old["bestDps"]
        check(best,old)
        change, = best["changes"]
        winner, = [r for r in case["rows"] if r["id"]==case["winner"]]
        player,book = inputs(key,catalog,request)
        item = items[key]
        require(not old.get("setEffects") and any(r["id"]==item and r["npcs"]
                for r in case["rows"]),"Missing candidate or unexpected set")
        require(old["revision"]==previous and old["engineRevision"]==reference["reference"]
                and old["domainExhausted"] and old["locations"]==[zone] and old["slots"]==[slot]
                and old["source"]=="loot" and old["mode"]=="full" and old["budgetCopper"]==0
                and old["visited"]==int(old["domainSize"])==count+skipped and old["scored"]==count==1+len(case["rows"])
                and old["simulationFights"]==750*count,"Wrong domain")
        require(change["slot"]==SLOTS[slot] and change["item"]=={"id":winner["id"]}
                and change["oldItem"]=={} and change["acquisition"]=="loot"
                and sorted(s["npcId"] for s in change["sources"])==winner["npcs"]
                and abs(old["baselineDps"]-case["baseline"])<1e-8 and abs(best["dps"]-winner["dps"])<1e-8
                and abs(best["gain"]-winner["dpsPerUnit"])<1e-8
                and abs(best["gainStandardError"]-winner["standardError"])<1e-8,"Wrong primary result")
        swap = dict(slot=SLOTS[slot],item={"id":item})
        native = compare(bundle,spec,player,book,[swap],empty=True,verify=True)
        require(native["iterations"]==750 and list(native["changes"].values())==[item]
                and native["emptySlots"]==list(native["changes"]),"Wrong stationary example")
        if winner["id"]==item:
            require(old["native"]=={"unsupported":True},"Already supported")
            old["native"] = native
        if revision:
            now = json.loads((folder/"after"/(key+".json")).read_bytes())
            require(revision!=previous and now==old | dict(revision=revision),"Changed ranking")
        proof[key] = dict(winner=winner["id"],gain=best["gain"],native=native,count=count)
        print(key,winner["id"],native and native["gain"],flush=True)
    (folder/("replay.json" if revision else "preview.json")).write_text(json.dumps(proof,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","folder","bundle"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--revision")
    parser.add_argument("--reactive",action="store_true")
    parser.add_argument("--wind",action="store_true")
    parser.add_argument("--defensive",action="store_true")
    parser.add_argument("--swine",action="store_true")
    args = vars(parser.parse_args())
    if args.pop("swine"):
        import verify_swine_dev as gloves
        args.update(cases=gloves.CASES,items=gloves.ITEMS,request=gloves.body,
                    previous="0a206cf1597e211b25ceb94dc75ff3b18b5a0fb4")
    if args.pop("defensive"):
        import verify_defensive_search as armor
        args.update(cases=armor.CASES,items=armor.ITEMS,request=armor.body,
                    excluded={k:int(c[1] in (10,12)) for k,c in armor.CASES.items()},
                    previous="7ff03ac110b980aca1dcedcce8aaa80899cbaf7d")
    if args.pop("wind"):
        import verify_wind_search as wind
        args.update(cases=wind.CASES,items=wind.ITEMS,request=wind.body,excluded=1,
                    previous="c2e78d9dcd97424443ccc92b050ac49f34a88181")
    if args.pop("reactive"):
        import verify_reactive_search as reactive
        args.update(cases=reactive.CASES,items=reactive.ITEMS,request=reactive.body,
                    previous="451872973b899383ba4077ff451015baa3d4c431")
    verify(**args)
