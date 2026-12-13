"""Reconcile Dire Maul DEV searches with all legal alternatives and native controls."""
import argparse
import json
from pathlib import Path

from player_gear import SLOTS
from native_loot import compare
from variants import MarketCatalog
from verify_dev_gear import check, require
from verify_ironweave_ranking import inputs
from verify_stoneflower_search import CASES, body

PREVIOUS = "854530453240106e7df097669da7ef4bcb2775c1"


def verify(database,folder,bundle,revision):
    catalog = MarketCatalog.load(database)
    reference = json.loads((folder/"complete.json").read_bytes())
    proof = {}
    for key,(spec,slot,zone,count) in CASES.items():
        old = json.loads((folder/"before"/(key+".json")).read_bytes())
        case = reference["cases"][key]
        best = old["bestDps"]
        check(best,old)
        change, = best["changes"]
        winner, = [r for r in case["rows"] if r["id"]==case["winner"]]
        player,book = inputs(key,catalog,body)
        require(not old.get("setEffects") and any(r["id"]==18353 and r["npcs"]==[11489]
                for r in case["rows"]),"Unexpected staff source or set")
        require(old["revision"]==PREVIOUS and old["engineRevision"]==reference["reference"]
                and old["domainExhausted"] and old["locations"]==[zone] and old["slots"]==[slot]
                and old["source"]=="loot" and old["mode"]=="full" and old["budgetCopper"]==0
                and old["visited"]==int(old["domainSize"])==old["scored"]==count==1+len(case["rows"])
                and old["simulationFights"]==750*count,"Wrong domain")
        require(change["slot"]==SLOTS[slot] and change["item"]=={"id":winner["id"]}
                and change["oldItem"]=={"id":6220} and change["acquisition"]=="loot"
                and sorted(s["npcId"] for s in change["sources"])==winner["npcs"]
                and abs(old["baselineDps"]-case["baseline"])<1e-8 and abs(best["dps"]-winner["dps"])<1e-8
                and abs(best["gain"]-winner["dpsPerUnit"])<1e-8
                and abs(best["gainStandardError"]-winner["standardError"])<1e-8,"Wrong primary result")
        staff = dict(slot=SLOTS[slot],item={"id":18353})
        try:
            compare(bundle,spec,player,book,[staff],empty=True)
        except ValueError as exc:
            require(str(exc)=="Unverified empty native baseline","Wrong exclusion")
        else:
            raise ValueError("Unsafe empty comparison")
        native = compare(bundle,spec,player,book,[staff],verify=True)
        require(native["unmodeledHealthPer5"]==18 and native["changes"]=={"main_hand":18353}
                and native["iterations"]==750 and not native["emptySlots"],"Incorrect staff example")
        if winner["id"]==18353:
            require(old["native"]=={"unsupported":True},"Already supported")
            old["native"] = native
        else:
            require(key=="hunter" and winner["id"]==18520 and old["native"]["changes"]=={"main_hand":18520},
                    "Changed hunter control")
        if revision:
            now = json.loads((folder/"after"/(key+".json")).read_bytes())
            require(revision!=PREVIOUS and now==old | dict(revision=revision),"Changed ranking")
        proof[key] = dict(winner=winner["id"],gain=best["gain"],native=native,count=count)
        print(key,winner["id"],native["gain"],flush=True)
    (folder/("replay.json" if revision else "preview.json")).write_text(json.dumps(proof,indent=2)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("database","folder","bundle"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--revision")
    verify(**vars(parser.parse_args()))
