"""Reconcile WoWSims rankings, held items and secondary hunter or shaman trials."""
import argparse
import json
from pathlib import Path

from native_loot import compare
from variants import MarketCatalog
from verify_dev_gear import check, require
from verify_ironweave_ranking import inputs
from verify_mainhand_search import CASES, TARGETS, body

PREVIOUS = "eebca937d778bcfd9cf55eed2c35d3bfd7e6b173"


def verify(database,folder,bundle,revision,*,caseset=CASES,targets=TARGETS,request=body,previous=PREVIOUS):
    catalog = MarketCatalog.load(database)
    reference = json.loads((folder/"complete.json").read_bytes())
    cases = dict(reference["cases"])
    if caseset is CASES:
        cases["paired"] = json.loads((folder/"paired.json").read_bytes())
    require(set(reference["cases"])==set(caseset),"Incomplete search matrix")
    proof = {}
    for key,case in cases.items():
        spec,slot,zone,count = caseset["ripsaw" if key=="paired" else key]
        target = targets["ripsaw" if key=="paired" else key]
        old = json.loads((folder/"before"/(key+".json")).read_bytes())
        best = old["bestDps"]
        check(best,old)
        change, = best["changes"]
        winner = max(case["rows"],key=lambda r:r["dps"])
        player,book = inputs(key,catalog,request)
        require(not old.get("setEffects") and any(r["id"]==target for r in case["rows"]),"Missing candidate")
        require(old["revision"]==previous and old["engineRevision"]==reference["reference"]
                and old["domainExhausted"] and old["locations"]==[zone] and old["slots"]==[slot]
                and old["source"]=="loot" and old["mode"]=="full" and old["budgetCopper"]==0
                and old["visited"]==int(old["domainSize"])==(9 if key=="paired" else count)
                and old["scored"]==1+len(case["rows"]) and old["simulationFights"]==750*old["scored"],"Wrong domain")
        require(change["slot"]=="MainHand" and change["item"]=={"id":winner["id"]} and case["winner"]==winner["id"]
                and change["oldItem"]=={"id":6220} and change["acquisition"]=="loot"
                and sorted(s["npcId"] for s in change["sources"])==winner["npcs"]
                and abs(old["baselineDps"]-case["baseline"])<1e-8 and abs(best["dps"]-winner["dps"])<1e-8
                and abs(best["gain"]-winner["dpsPerUnit"])<1e-8
                and abs(best["gainStandardError"]-winner["standardError"])<1e-8,"Wrong primary result")
        swap = dict(slot="MainHand",item={"id":target})
        try:
            compare(bundle,spec,player,book,[swap],empty=True)
        except ValueError as exc:
            require(str(exc)=="Unverified empty native baseline","Wrong exclusion")
        else:
            raise ValueError("Missing main hand accepted")
        native = compare(bundle,spec,player,book,[swap],verify=True)
        require(native["iterations"]==750 and native["changes"]=={"main_hand":target}
                and native["noMeleeAttacks"] and not native["emptySlots"],"Wrong example")
        if key=="paired":
            require(player.original[15].base==18463 and target==winner["id"] and old["native"]=={"unsupported":True},
                    "Wrong locked choice")
            old["native"] = native
        if revision:
            now = json.loads((folder/"after"/(key+".json")).read_bytes())
            require(revision!=previous and now==old | dict(revision=revision),"Changed ranking")
        proof[key] = dict(winner=winner["id"],gain=best["gain"],native=native,count=old["scored"])
        print(key,winner["id"],native["gain"],flush=True)
    (folder/("replay.json" if revision else "preview.json")).write_text(json.dumps(proof,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","folder","bundle"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--revision")
    parser.add_argument("--triggers",action="store_true")
    parser.add_argument("--additional",action="store_true")
    args = vars(parser.parse_args())
    additional = args.pop("additional")
    if args.pop("triggers") or additional:
        import verify_trigger_search as triggers
        if additional:
            triggers = triggers.Additional
        args.update(caseset=triggers.CASES,targets=triggers.TARGETS,request=triggers.body,previous=triggers.PREVIOUS)
    verify(**args)
