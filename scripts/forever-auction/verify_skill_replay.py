"""Reconcile the seven DEV searches with exhaustive WoWSims trials and native replays."""
import argparse
import json
from pathlib import Path

from native_loot import compare
from player_gear import SLOTS
from variants import MarketCatalog
from verify_dev_gear import check, preset, require
from verify_skill_reference import inputs
from verify_skill_search import CASES

PREVIOUS = "ff5a7081bccb5d22a786390defeb00357e97a907"


def reconcile(folder,database,bundle,revision):
    catalog = MarketCatalog.load(database)
    reference = json.loads((folder/"reference.json").read_bytes())
    proof = {}
    for ident,(spec,index,zone) in CASES.items():
        key = str(ident)
        old = json.loads((folder/"before"/(key+".json")).read_bytes())
        case = reference["cases"][key]
        winner, = [r for r in case["rows"] if r["id"]==case["winner"]]
        best = old["bestDps"]
        check(best,old)
        change, = best["changes"]
        require(old["revision"]==PREVIOUS and old["mode"]=="full" and old["domainExhausted"]
                and old["engineRevision"]==reference["reference"] and old["source"]=="loot"
                and old["budgetCopper"]==0 and old["slots"]==[index] and old["locations"]==[zone]
                and old["visited"]==int(old["domainSize"])==old["scored"]+len(case["rejected"])
                and old["scored"]==len(case["rows"])+1 and old["simulationFights"]==750*old["scored"],
                "Unexpected search domain")
        require(change["slot"]==SLOTS[index] and change["oldItem"]=={} and change["acquisition"]=="loot"
                and change["item"]=={"id":winner["id"]} and sorted(s["npcId"] for s in change["sources"])==winner["npcs"]
                and abs(old["baselineDps"]-case["baseline"])<1e-8 and abs(best["dps"]-winner["dps"])<1e-8
                and abs(best["gain"]-winner["dpsPerUnit"])<1e-8
                and abs(best["gainStandardError"]-winner["standardError"])<1e-8,"Wrong primary result")
        player,book = inputs(ident,catalog)
        if winner["id"]==ident:
            require(old["native"]=={"unsupported":True},"Already supported")
            native = compare(bundle,spec,player,book,[change],winner=best,slots=[index],verify=True)
            preset(old | dict(native=native),spec,"bestDps","native")
        else:
            require(ident==18505 and winner["id"]==18451 and old["native"]=={"unsupported":True},
                    "Different Dire Maul alternative")
            try:
                compare(bundle,spec,player,book,[change],winner=best,slots=[index],verify=True)
            except ValueError as exc:
                require(str(exc)=="Unverified bonus armor placement","Wrong reason for excluding the belt")
            else:
                raise ValueError("Unexpected bonus armor result")
            native = old["native"]
        if revision:
            now = json.loads((folder/"after"/(key+".json")).read_bytes())
            require(revision!=PREVIOUS and now==old | {"revision":revision,"native":native},"Changed DEV result")
        proof[key] = native
        print(key,case["winner"],best["gain"],native.get("gain"),flush=True)
    (folder/("replay.json" if revision else "preview.json")).write_text(json.dumps(proof,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--revision")
    reconcile(**vars(parser.parse_args()))
